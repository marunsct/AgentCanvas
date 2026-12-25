"""Workspaces without a shared volume (OPS-5b): `AGENTCANVAS_WORKSPACE_STORAGE=object`.

Each server keeps its own copy of a project's workspace (a git repository under `AGENTCANVAS_WORKSPACE_DIR`, an
`emptyDir` in Kubernetes); the blob store keeps the one that counts:

- **After every change** (a save, a delete, a move, a Copilot edit, a template's files), still under the workspace's
  lock (`locks.py`: a Postgres advisory lock, so one replica at a time), the new commit is written to the store as a
  git bundle, `workspaces/<project>/<commit>.bundle`, and `project.workspace_head` names it. A change whose bundle
  cannot be stored is undone here and refused (503): a save either reaches every server or none.
- **Before a read** (the workspace's API, a run's start, the palette, an event, an export) a server compares its
  copy's commit with `workspace_head` (asked at most once a second per project, as `Workspace.revision` caches its
  answer) and, when they differ, fetches that bundle and moves its copy to it (`git fetch` + `git reset --hard`). A
  server that never had the workspace (a new pod, a worker) starts from the bundle the same way.
- **Older bundles** are deleted after each change but the one before (a reader may be fetching it); the retention
  job's sweep deletes those of deleted projects.

Every change is made on top of the newest commit (the lock, then a catch-up, then the change), so history never
forks. A commit made on a server and not stored (a crash between the two) is dropped by the next catch-up there.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from sqlalchemy import select, update

from agentcanvas.errors import Unavailable
from agentcanvas.log import get_logger
from agentcanvas.storage import blob
from agentcanvas.workspace import locks
from agentcanvas.workspace.store import _REVISIONS, GIT_TIMEOUT_S, REVISION_TTL_S

log = get_logger(__name__)

PREFIX = "workspaces/"
PUBLISHED_REF = "refs/agentcanvas/published"  # where a fetched bundle's commit lands before the copy moves to it
HEAD_TTL_S = REVISION_TTL_S  # how long a server trusts the published commit it last read
_SHA = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
T = TypeVar("T")


def bundle_key(project_id: str, head: str) -> str:
    if not _SHA.match(head):
        raise ValueError(f"not a commit: {head[:80]!r}")
    return blob.check_key(f"{PREFIX}{project_id}/{head}.bundle")


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False, timeout=GIT_TIMEOUT_S,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )  # fmt: skip


def local_head(root: Path) -> str | None:
    """The commit of this server's copy (None: no copy, or a repository without a commit)."""
    if not (root / ".git").exists():
        return None
    done = _git(root, "rev-parse", "--verify", "-q", "HEAD")
    return done.stdout.strip() or None if done.returncode == 0 else None


def make_bundle(root: Path) -> bytes:
    """The workspace's history up to HEAD as one git bundle."""
    with tempfile.TemporaryDirectory(prefix="ac-bundle-") as tmp:
        out = Path(tmp) / "w.bundle"
        done = _git(root, "bundle", "create", "-q", str(out), "HEAD")
        if done.returncode != 0:
            raise RuntimeError(f"git bundle create: {done.stderr.strip()[:200]}")
        return out.read_bytes()


def apply_bundle(root: Path, data: bytes, head: str) -> None:
    """Move the copy at `root` (made when missing) to `head`, taken from the bundle `data`. Files the commit does not
    have go, ignored ones (`__pycache__`, `.venv`) stay."""
    root.mkdir(parents=True, exist_ok=True)
    if not (root / ".git").exists():
        _check(_git(root, "init", "-q"), "git init")
    with tempfile.TemporaryDirectory(prefix="ac-bundle-") as tmp:
        path = Path(tmp) / "w.bundle"
        path.write_bytes(data)
        _check(_git(root, "fetch", "-q", "--no-tags", str(path), f"+HEAD:{PUBLISHED_REF}"), "git fetch")
    got = _git(root, "rev-parse", PUBLISHED_REF).stdout.strip()
    if got != head:
        raise RuntimeError(f"the bundle of {head[:12]} holds {got[:12] or 'nothing'}")
    _check(_git(root, "reset", "-q", "--hard", head), "git reset")
    _check(_git(root, "clean", "-q", "-fd"), "git clean")
    _REVISIONS.pop(root.resolve(), None)  # the code changed: the next revision walks again


def reset_to(root: Path, head: str | None) -> None:
    """Undo a change that could not be stored: back to `head` (a copy that had no commit is removed)."""
    if head is None:
        shutil.rmtree(root, ignore_errors=True)
    else:
        _git(root, "reset", "-q", "--hard", head)
        _git(root, "clean", "-q", "-fd")
    _REVISIONS.pop(root.resolve(), None)


def _check(done: subprocess.CompletedProcess[str], what: str) -> None:
    if done.returncode != 0:
        raise RuntimeError(f"{what}: {done.stderr.strip()[:200]}")


class WorkspaceSync:
    """Brings each server's copies up to the published commit and publishes every change (module docstring)."""

    def __init__(self, db: Any, store: blob.BlobStore, workspaces_dir: str | Path, ttl_s: float = HEAD_TTL_S):
        self.db, self.store, self.dir, self.ttl_s = db, store, Path(workspaces_dir), ttl_s
        self._seen: dict[str, tuple[float, str | None]] = {}  # project -> (when read, published commit)

    def root(self, project_id: str) -> Path:
        """The project's folder, directly inside the workspaces folder (ValueError for an id that leads elsewhere)."""
        base = os.path.abspath(self.dir)
        path = os.path.normpath(os.path.join(base, project_id))
        if not path.startswith(os.path.join(base, "")) or os.path.basename(path) != project_id:
            raise ValueError(f"invalid project id {project_id[:80]!r}")
        return Path(path).resolve()

    async def published(self, project_id: str) -> str | None:
        from agentcanvas.db.models import Project

        async with self.db.sessionmaker() as s:
            head = await s.scalar(select(Project.workspace_head).where(Project.id == project_id))
        self._seen[project_id] = (time.monotonic(), head)
        return head

    # ------------------------------------------------------------------------------------------- reads ----
    async def fresh(self, project_id: str) -> None:
        """Before a read: this server's copy is the published commit (checked at most every `ttl_s` seconds)."""
        kept = self._seen.get(project_id)
        if kept is not None and time.monotonic() - kept[0] < self.ttl_s:
            head = kept[1]
        else:
            head = await self.published(project_id)
        if head is None:
            return
        root = self.root(project_id)
        if await asyncio.to_thread(local_head, root) == head:
            return
        async with locks.held(root, self.db):  # never while a change is half made here
            await self.catch_up(project_id)

    async def catch_up(self, project_id: str) -> str | None:
        """Under the workspace's lock: move this server's copy to the published commit. Returns that commit."""
        head = await self.published(project_id)
        if head is None:
            return None
        root = self.root(project_id)
        if await asyncio.to_thread(local_head, root) == head:
            return head
        try:
            data = await self.store.get(bundle_key(project_id, head))
        except blob.BlobMissing:  # a change replaced it since: read the newest once more
            head = await self.published(project_id)
            if head is None:
                return None
            data = await self._get(project_id, head)
        except blob.BlobError as exc:
            raise Unavailable(f"the workspace cannot be read from the blob store: {exc}") from exc
        try:
            await asyncio.to_thread(apply_bundle, root, data, head)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            log.warning("workspace.catch_up_failed", project_id=project_id, head=head, error=str(exc))
            raise Unavailable("the workspace could not be brought up to date: try again") from exc
        log.info("workspace.caught_up", project_id=project_id, head=head[:12])
        return head

    async def _get(self, project_id: str, head: str) -> bytes:
        try:
            return await self.store.get(bundle_key(project_id, head))
        except blob.BlobError as exc:
            raise Unavailable(f"the workspace cannot be read from the blob store: {exc}") from exc

    # ----------------------------------------------------------------------------------------- changes ----
    async def change(self, project_id: str, fn: Callable[[], T], *, first: bool = False) -> T:
        """Under the workspace's lock: catch up, make the change (`fn`, in a worker thread) and, when it committed,
        publish it. A change that cannot be published is undone and refused. `first`: publish a workspace nobody
        published yet although nothing changed (a version names its commit, and other servers must find it)."""
        published = await self.catch_up(project_id)
        root = self.root(project_id)
        before = await asyncio.to_thread(local_head, root)
        try:
            return await asyncio.to_thread(fn)
        finally:  # what a failing change committed before it failed is kept, as on a volume
            after = await asyncio.to_thread(local_head, root)
            if after is not None and (after != before or (first and published is None)):
                await self._publish(project_id, root, after, published, before)

    async def _publish(self, project_id: str, root: Path, head: str, published: str | None, before: str | None) -> None:
        from agentcanvas.db.models import Project

        try:
            data = await asyncio.to_thread(make_bundle, root)
            await self.store.put(bundle_key(project_id, head), data)
            # only on top of the commit this change was made on: another server's change in between (without the
            # advisory lock, on SQLite or when it timed out) makes this one fail, never lose the other
            was = Project.workspace_head == published if published else Project.workspace_head.is_(None)
            async with self.db.sessionmaker() as s:
                done = await s.execute(update(Project).where(Project.id == project_id, was).values(workspace_head=head))
                await s.commit()
            if getattr(done, "rowcount", 1) != 1:
                raise RuntimeError("another change was saved at the same time")
        except Exception as exc:
            await asyncio.to_thread(reset_to, root, before)
            log.warning("workspace.publish_failed", project_id=project_id, error=str(exc))
            raise Unavailable("the change could not be saved to the blob store, so it was not made: try again") from exc
        self._seen[project_id] = (time.monotonic(), head)
        await self._prune(project_id, keep={head, *([published] if published else [])})

    async def _prune(self, project_id: str, keep: set[str]) -> None:
        """Delete the project's bundles but `keep` (best effort: the sweep deletes what is left)."""
        with contextlib.suppress(Exception):
            old = [b.key async for b in self.store.list(f"{PREFIX}{project_id}/")]
            await blob.delete_quietly(
                self.store, [k for k in old if k.rsplit("/", 1)[-1].removesuffix(".bundle") not in keep]
            )

    async def publish_local(self, project_id: str, *, replace: bool = False) -> str | None:
        """Store this server's copy as the published workspace (moving a volume's workspaces into the store, a
        restore). Returns its commit, None when there is no copy. A workspace already published at another commit
        is left as it is (ValueError) unless `replace`."""
        root = self.root(project_id)
        async with locks.held(root, self.db):
            head = await asyncio.to_thread(local_head, root)
            if head is None:
                return None
            published = await self.published(project_id)
            if published not in (None, head) and not replace:
                raise ValueError(f"already published at {published[:12]}, not this folder's {head[:12]}")
            if published != head:
                await self._publish(project_id, root, head, published, head)
            return head

    async def forget(self, project_id: str) -> None:
        """A deleted project: its bundles go (its row, and so `workspace_head`, went with it)."""
        self._seen.pop(project_id, None)
        with contextlib.suppress(Exception):
            keys = [b.key async for b in self.store.list(f"{PREFIX}{project_id}/")]
            await blob.delete_quietly(self.store, keys)


# ------------------------------------------------------------------------------------------------ process ----
_sync: WorkspaceSync | None = None


def install(sync: WorkspaceSync | None) -> None:
    """Set at start-up when AGENTCANVAS_WORKSPACE_STORAGE=object; None: workspaces live on the (shared) volume."""
    global _sync  # noqa: PLW0603 - one per process, chosen by the server's settings
    _sync = sync


def current() -> WorkspaceSync | None:
    return _sync


async def fresh(project_id: str) -> None:
    """Bring this server's copy of the workspace up to date (nothing to do on a shared volume)."""
    if _sync is not None:
        await _sync.fresh(project_id)


async def forget(project_id: str) -> None:
    if _sync is not None:
        await _sync.forget(project_id)


async def named(db: Any, keys: list[str]) -> set[str]:
    """Of these bundle keys, those a project still names (or may: the one before its newest), for the sweep."""
    from agentcanvas.db.models import Project

    ids = {k.removeprefix(PREFIX).split("/", 1)[0] for k in keys}
    async with db.sessionmaker() as s:
        alive = set((await s.scalars(select(Project.id).where(Project.id.in_(ids)))).all())
    return {k for k in keys if k.removeprefix(PREFIX).split("/", 1)[0] in alive}
