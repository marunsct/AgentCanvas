"""Which workspace files a run loads: those of the version it runs, or the live ones.

A run of a pinned version (`WorkflowVersion.code_pinned`), whatever started it, loads the files of the version's
workspace commit, from `workspace.versions.CodeCache`. So does what reads such a conversation's saved state. Drafts,
the editor's test runs and versions saved before code was pinned load the live workspace.

While a run starts, runs, or a conversation is read, `CURRENT` says which: `ProjectRegistry.for_workflow` and the
checks before a run read it. It is set for each of them, None included, so a run started by another run (a handler, a
workflow that calls a deployment) never takes the other's.

A version whose commit is gone from the workspace's history does not run: `CodeMissing`, with a `run_code_missing`
entry in the audit log. Only a version that uses no workspace code goes on, with no files at all.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Iterator
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from prometheus_client import Counter
from sqlalchemy import select

from agentcanvas.db.models import AuditLog, Deployment, Project, WorkflowRow, WorkflowVersion
from agentcanvas.db.repositories import AuditRepo
from agentcanvas.log import get_logger
from agentcanvas.workspace import changes, locks, remote, versions
from agentcanvas.workspace.versions import NONE, Code, CodeCache, CodeMissing, Lease, uses_code
from agentcanvas.workspace.versions import lease as take

log = get_logger(__name__)

ACTION = "run_code_missing"
MISSING = Counter(
    "agentcanvas_run_code_missing_total", "Runs refused: the workspace commit of their version is not in the history"
)
AUDIT_EVERY_S = 3600.0  # a deployment called every second leaves one entry an hour, not one a call
CURRENT: ContextVar[Code | None] = ContextVar("agentcanvas_version_code", default=None)


def scoped[**P, R](fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """A coroutine that sets `CURRENT` for what it does (the runner's `start`): it begins with none, and its
    caller's is back afterwards. Tasks it starts keep what it had set."""

    @functools.wraps(fn)
    async def kept(*args: P.args, **kwargs: P.kwargs) -> R:
        token = CURRENT.set(None)
        try:
            return await fn(*args, **kwargs)
        finally:
            CURRENT.reset(token)

    return kept


@contextlib.contextmanager
def live() -> Iterator[None]:
    """Load the live workspace inside the block, whatever runs around it: evaluators measure a version with the
    project's evaluators as they are (a release gate pins the hash of theirs), not with the version's own."""
    token = CURRENT.set(None)
    try:
        yield
    finally:
        CURRENT.reset(token)


def current(project_id: str) -> Code | None:
    """The version's files what runs now loads, when they are this project's."""
    code = CURRENT.get()
    return code if code is not None and code.project_id == project_id else None


def current_commit() -> str | None:
    """The commit whose files what runs now loads (None: the live workspace), for runs it starts to load the same."""
    code = CURRENT.get()
    return code.commit if code is not None else None


_USES: OrderedDict[str, bool] = OrderedDict()  # version id -> whether it uses workspace code (a version never changes)


def runs_live_code(v: Any) -> bool:
    """A version saved before a version kept its files, whose workflow uses some: its runs load the workspace as it is
    now, until the workflow is published again. The Live page, the release history and the Go-live list say so."""
    if v.code_pinned:
        return False
    if v.id not in _USES:
        _USES[v.id] = uses_code(v.ir)
        while len(_USES) > 5000:
            _USES.popitem(last=False)
    return _USES[v.id]


async def live_code_of(s: Any, version_ids: Iterable[str]) -> set[str]:
    """Of these versions, those `runs_live_code` is true of. Reads the workflow only of unpinned ones."""
    ids = set(version_ids)
    if not ids:
        return set()
    q = select(WorkflowVersion.id).where(WorkflowVersion.id.in_(ids), WorkflowVersion.code_pinned.is_(False))
    unpinned = list((await s.scalars(q)).all())
    if unknown := [i for i in unpinned if i not in _USES]:
        for v in (await s.scalars(select(WorkflowVersion).where(WorkflowVersion.id.in_(unknown)))).all():
            runs_live_code(v)
    return {i for i in unpinned if _USES.get(i)}


class VersionCode:
    def __init__(self, db: Any, projects: Any, cache: CodeCache):
        self.db, self.projects, self.cache = db, projects, cache
        self._audited: OrderedDict[tuple[str, str], float] = OrderedDict()

    async def commit_of(self, version_id: str | None, deployment_id: str | None = None) -> tuple[str, str] | None:
        """(project, commit) of a pinned version; None: its runs load the live workspace. `deployment_id`: of a run
        whose caller named no version."""
        async with self.db.sessionmaker() as s:
            if version_id is None and deployment_id is not None:
                version_id = await s.scalar(select(Deployment.version_id).where(Deployment.id == deployment_id))
            if version_id is None:
                return None
            row = (
                await s.execute(
                    select(WorkflowRow.project_id, WorkflowVersion.code_pinned, WorkflowVersion.workspace_commit)
                    .join(WorkflowRow, WorkflowRow.id == WorkflowVersion.workflow_id)
                    .where(WorkflowVersion.id == version_id)
                )
            ).first()
        if row is None or not row.code_pinned:
            return None
        return row.project_id, row.workspace_commit or ""

    async def lease(
        self,
        wf: Any,
        project_id: str | None,
        *,
        version_id: str | None = None,
        commit: str | None = None,
        deployment_id: str | None = None,
    ) -> Lease | None:
        """The files a run of `wf` loads, held until released; None: the live ones. `commit`: of a version about to be
        saved (a publish's tests and gate), when there is no version yet."""
        pinned = await self.commit_of(version_id, deployment_id)
        if pinned is not None:
            project_id, commit = pinned
        if commit is None or project_id is None:
            return None
        repo = Path(self.projects.settings.workspaces_dir) / project_id
        try:
            try:
                return await take(self.cache, repo, project_id, commit)
            except CodeMissing:
                # another server may have saved it a moment ago: this one's copy of the workspace is brought up to date
                if (sync := remote.current()) is None or not commit:
                    raise
                async with locks.held(sync.root(project_id), self.db):
                    await sync.catch_up(project_id)
                return await take(self.cache, repo, project_id, commit)
        except CodeMissing as exc:
            if not uses_code(wf.model_dump(mode="json")):
                return await take(self.cache, repo, project_id, NONE)
            MISSING.inc()
            log.error("run.code_missing", workflow_id=wf.id, version_id=version_id, commit=commit[:12])
            await self._audit(project_id, wf.id, version_id, deployment_id, commit, exc.detail)
            raise

    @contextlib.asynccontextmanager
    async def using(
        self, wf: Any, project_id: str | None, version_id: str | None, commit: str | None = None
    ) -> AsyncIterator[None]:
        """Load what `version_id` loads inside the block (a conversation's saved state read, a version checked)."""
        held = await self.lease(wf, project_id, version_id=version_id, commit=commit)
        token = CURRENT.set(held.code if held else None)
        try:
            yield
        finally:
            CURRENT.reset(token)
            if held is not None:
                held.release()

    async def forget_deleted(self) -> list[str]:
        """Remove the files kept here of projects that are gone: the server that deleted one removed its own only."""
        kept = await asyncio.to_thread(self.cache.projects)
        if not kept:
            return []
        async with self.db.sessionmaker() as s:
            there = set((await s.scalars(select(Project.id).where(Project.id.in_(kept)))).all())
        gone = [p for p in kept if p not in there]
        for project_id in gone:
            await self.projects.forget(project_id)
        return gone

    async def _repo(self, project_id: str, *commits: str) -> Path:
        """The project's repository, brought up to date first when another server saved one of `commits`."""
        repo = Path(self.projects.settings.workspaces_dir) / project_id
        sync = remote.current()
        if sync is not None and not all([await asyncio.to_thread(versions.has_commit, repo, c) for c in commits]):
            async with locks.held(sync.root(project_id), self.db):
                await sync.catch_up(project_id)
        return repo

    async def _commits(self, project_id: str, a: Any, b: Any) -> tuple[Path, str, str]:
        """The repository and what the two versions run (None or unpinned: the workspace as it is now)."""
        named = [v.workspace_commit or "" if v is not None and v.code_pinned else None for v in (a, b)]
        repo = await self._repo(project_id, *[c for c in named if c])
        head = ""
        if None in named:
            ws = self.projects.workspace(project_id)
            head = await asyncio.to_thread(ws.head) or ""
        before, after = (head if c is None else c for c in named)
        return repo, before, after

    async def changes(self, project_id: str, a: Any, b: Any, draft: Any = None) -> changes.CodeChanges | None:
        """The workspace files that differ between what version `a` runs and what `b` runs (a `WorkflowVersion`;
        None: the draft, whose document is `draft` and which runs the live workspace). None: neither uses workspace
        code."""
        if not any(uses_code(draft if v is None else v.ir) for v in (a, b)):
            return None
        repo, before, after = await self._commits(project_id, a, b)
        there = [bool(c) and await asyncio.to_thread(versions.has_commit, repo, c) for c in (before, after)]
        found = await asyncio.to_thread(changes.between, repo, before, after) if all(there) else None
        found = found or changes.CodeChanges()
        found.missing = [v.semver if v else "draft" for v, ok in zip((a, b), there, strict=True) if not ok]
        found.unpinned = [v.semver for v in (a, b) if v is not None and not v.code_pinned]
        return found

    async def file(self, project_id: str, a: Any, b: Any, path: str) -> changes.CodeFileDiff | None:
        """One file of `changes`, with its text in both."""
        repo, before, after = await self._commits(project_id, a, b)
        if not before or not after:
            return None
        return await asyncio.to_thread(changes.file_between, repo, before, after, path)

    async def _audit(
        self, project_id: str, wf_id: str, version_id: str | None, deployment_id: str | None, commit: str, why: str
    ) -> None:
        key, now = (version_id or wf_id, commit), time.monotonic()
        if key in self._audited and now - self._audited[key] < AUDIT_EVERY_S:
            return
        self._audited[key] = now
        while len(self._audited) > 1000:
            self._audited.popitem(last=False)
        try:
            async with self.db.sessionmaker() as s:
                org_id = await s.scalar(select(Project.org_id).where(Project.id == project_id))
                if org_id is None:
                    return
                detail = {"caller": "a run's start", "version_id": version_id, "deployment_id": deployment_id,
                          "commit": commit, "reason": why}  # fmt: skip
                row = AuditLog(org_id=org_id, actor_id=None, action=ACTION, target=f"wf_id={wf_id}",
                               detail={k: v for k, v in detail.items() if v})  # fmt: skip
                await AuditRepo(s).add(row)
        except asyncio.CancelledError:
            raise
        except Exception:  # the run is refused all the same, and its server log says why
            self._audited.pop(key, None)
            log.exception("run.code_missing_not_audited", workflow_id=wf_id)
