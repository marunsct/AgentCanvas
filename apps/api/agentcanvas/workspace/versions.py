"""The workspace files a saved version was made with, on this server, for its runs to load.

A version names a commit of its project's workspace. Its runs never read the live workspace: `CodeCache.lease` gives
them a folder that holds exactly the files of that commit, taken from the workspace's git objects.

- One folder per project and commit, `<cache>/<project>/<commit>`, built beside its place and renamed into it, so a
  half-written one is never seen; two servers building the same one at once end with one of them.
- Only plain files are written. A symlink, a submodule and a path git or this app keeps for itself (`.git`, `.venv`)
  are left out; a tree with a path that could leave the folder is refused. Files and folders are read-only.
- Each file is checked against its git object the first time a process uses the folder, and the folder's times and
  sizes at every later use: one that was changed is thrown away and built again.
- A run holds its folder with a shared file lock (seen by the other processes that use this cache) until it ends.
  Past `max_mb`, the folders used longest ago go, never one that is held. A version there is no room for (the disk is
  full, or the volume has a limit of its own, `volume_mb`) is refused: that run fails with the reason, and nothing else
  does.
- A commit the repository does not have (its history was rewritten, or restored from an older backup) is refused:
  `CodeMissing`. The live files are never used instead.

It holds copies only: every replica may have its own, and it can be deleted while the server is stopped.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from agentcanvas.errors import DomainError, Unavailable
from agentcanvas.log import get_logger
from agentcanvas.sandbox.deps import fingerprint, remove, seal
from agentcanvas.workspace.bundle import IMPORT_PATH
from agentcanvas.workspace.store import _REVISIONS, GIT_TIMEOUT_S, HIDDEN

log = get_logger(__name__)

MAX_FILES = 20_000
BLOCK = 4096  # what a file takes on most disks, at least
KEEP_FREE = 64 * 1024 * 1024  # left on the disk by these copies: other things write there too
FULL = (errno.ENOSPC, errno.EDQUOT)
NONE = "none"  # the empty folder of a version that uses no workspace code and whose commit is gone
_PROJECT = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_COMMIT = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_FILE_MODES = {"100644": 0o600, "100755": 0o700}


class CodeMissing(DomainError):
    """The files a version was made with are not in the workspace's history any more: its runs are refused."""

    status, title = 409, "Workspace code missing"
    type_ = "https://agentcanvas.dev/errors/workspace-code-missing"


def uses_code(ir: Any, builtin: set[str] | None = None) -> bool:
    """Whether a workflow's runs load files of the workspace: an import path anywhere in it, a custom block, or a
    connector that starts a program (it is started in the workspace). `ir`: the document, as a dict."""
    if IMPORT_PATH.search(json.dumps(ir)):
        return True
    if builtin is None:
        from agentcanvas.registry import default_registry

        builtin = {m.type for m in default_registry().all()}
    for n in _all(ir, "nodes"):
        inner = (n.get("config") or {}).get("workflow")  # a group of blocks (core.subgraph)
        if n.get("type") not in builtin or (isinstance(inner, dict) and uses_code(inner, builtin)):
            return True
    return any((r.get("config") or {}).get("transport") == "stdio" for r in _all(ir, "resources"))


def _all(ir: Any, name: str) -> list[dict[str, Any]]:
    return [x for x in (ir.get(name) or [] if isinstance(ir, dict) else []) if isinstance(x, dict)]


# ---------------------------------------------------------------------------------------------------- git ----
@dataclass(frozen=True)
class _Entry:
    path: str
    mode: int
    oid: str
    size: int


def _env() -> dict[str, str]:
    # refs/replace could give another object under the commit's name, and nothing here may reach a network
    return {**os.environ, "GIT_NO_REPLACE_OBJECTS": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1",
            "GIT_OPTIONAL_LOCKS": "0"}  # fmt: skip


def _git(repo: Path, *args: str) -> bytes | None:
    try:
        done = subprocess.run(
            ["git", *args], cwd=repo, capture_output=True, check=False, timeout=GIT_TIMEOUT_S, env=_env()
        )
    except subprocess.TimeoutExpired:
        raise Unavailable("the workspace's history could not be read in time: try again") from None
    except OSError:  # no such folder, no git
        return None
    return done.stdout if done.returncode == 0 else None


def has_commit(repo: Path, commit: str) -> bool:
    return (
        bool(_COMMIT.match(commit))
        and (repo / ".git").exists()
        and _git(repo, "cat-file", "-e", f"{commit}^{{commit}}") is not None
    )


def entries(repo: Path, commit: str) -> list[_Entry] | None:
    """The plain files of `commit` (None: the commit, or a folder of it, is not in the repository)."""
    out = _git(repo, "ls-tree", "-r", "-l", "-z", "--full-tree", commit) if _COMMIT.match(commit) else None
    if out is None:
        return None
    found, skipped = [], []
    for line in out.split(b"\0"):
        if not line:
            continue
        head, _, raw = line.partition(b"\t")
        mode, kind, oid, size = head.decode("ascii").split()
        try:
            path = raw.decode("utf-8")
        except UnicodeDecodeError:
            skipped.append(repr(raw))
            continue
        _check_path(path, commit)
        parts = {p.casefold() for p in path.split("/")}
        if kind != "blob" or mode not in _FILE_MODES or parts & HIDDEN:  # a link, a submodule, or ours
            skipped.append(path)
            continue
        found.append(_Entry(path, _FILE_MODES[mode], oid, int(size)))
    if skipped:
        log.info("workspace.version_skipped", commit=commit[:12], skipped=len(skipped), first=skipped[0][:200])
    return found


def blob(repo: Path, oid: str) -> bytes | None:
    """A file's content, by its git object id (from `entries`)."""
    return _git(repo, "cat-file", "blob", oid)


def _check_path(path: str, commit: str) -> None:
    parts = path.split("/")
    if path.startswith("/") or "\\" in path or "\0" in path or any(p in ("", ".", "..") for p in parts):
        log.warning("workspace.version_unsafe_path", commit=commit[:12], path=path[:200])
        raise CodeMissing("the version's workspace files cannot be used: one has a path outside the workspace")


def _oid(data: bytes, length: int) -> str:
    # git's own object ids: which hash it is, is the repository's choice
    # nosemgrep: insecure-hash-algorithm-sha1
    h = hashlib.sha1(usedforsecurity=False) if length == 40 else hashlib.sha256()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


def _write(repo: Path, commit: str, files: list[_Entry], into: Path) -> None:
    """The files, read as git stored them (no filters, no hooks, no checkout), with the commit's time: a folder built
    again is the same to everything that compares times."""
    when = _git(repo, "show", "-s", "--format=%ct", commit)
    at = int((when or b"0").split()[0] or 0) if when else 0
    proc = subprocess.Popen(
        ["git", "cat-file", "--batch"], cwd=repo, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, env=_env(),
    )  # fmt: skip
    watch = threading.Timer(GIT_TIMEOUT_S, proc.kill)
    watch.daemon = True
    watch.start()
    try:
        assert proc.stdin is not None and proc.stdout is not None
        for e in files:
            proc.stdin.write(e.oid.encode() + b"\n")
            proc.stdin.flush()
            head = proc.stdout.readline().split()
            if len(head) != 3 or head[1] != b"blob":
                raise CodeMissing("a file of the version is not in the workspace's history any more")
            data = proc.stdout.read(int(head[2]))
            proc.stdout.read(1)  # the line end after each object
            if _oid(data, len(e.oid)) != e.oid:
                raise CodeMissing("a file of the version is damaged in the workspace's history")
            target = into / e.path
            target.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, e.mode)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.utime(target, (at, at))
    except (BrokenPipeError, ValueError) as exc:
        raise Unavailable("the workspace's history could not be read: try again") from exc
    finally:
        watch.cancel()
        with contextlib.suppress(OSError):
            if proc.stdin is not None:
                proc.stdin.close()
        if proc.stdout is not None:
            proc.stdout.close()
        proc.kill()
        proc.wait()


def _intact(root: Path, files: list[_Entry]) -> bool:
    """The folder holds exactly these files, each as git has it."""
    want = {e.path: e for e in files}
    seen = 0
    for dirpath, dirs, names in os.walk(root):
        if any(os.path.islink(os.path.join(dirpath, d)) for d in dirs):
            return False
        for name in names:
            p = Path(dirpath) / name
            e = want.get(p.relative_to(root).as_posix())
            st = p.lstat()
            if e is None or not stat.S_ISREG(st.st_mode) or st.st_size != e.size:
                return False
            if _oid(p.read_bytes(), len(e.oid)) != e.oid:
                return False
            seen += 1
    return seen == len(want)


# -------------------------------------------------------------------------------------------------- cache ----
@dataclass(frozen=True)
class Code:
    """The files a run loads: `root` holds those of `commit` ("none": no files, for a version that uses none)."""

    project_id: str
    commit: str
    root: Path


@dataclass
class _Held:
    fd: int  # the lock file's, locked shared
    uses: int = 0


@dataclass
class Lease:
    """A run's hold on its version's files. `release` may be called more than once."""

    code: Code
    _cache: CodeCache = field(repr=False)
    _done: bool = field(default=False, repr=False)

    def release(self) -> None:
        if not self._done:
            self._done = True
            self._cache._release(self.code)


def default_dir(workspaces_dir: str | Path) -> Path:
    """This machine's temporary folder, one per workspaces folder: copies never land in a backup of the workspaces."""
    name = hashlib.sha256(str(Path(workspaces_dir).resolve()).encode()).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"agentcanvas-versions-{os.getuid()}-{name}"


class CodeCache:
    def __init__(self, root: Path, max_mb: int = 512, volume_mb: int = 0):
        # its own name is not followed (`_folder` refuses a link there), what leads to it is: modules are kept by path
        self.root = root.absolute().parent.resolve() / root.name
        self.max_bytes = max_mb * 1024 * 1024
        self.volume_bytes = volume_mb * 1024 * 1024  # the most its volume takes, when the disk does not say it (0)
        self._space = threading.Lock()  # one at a time looks for room
        self._coming = 0  # bytes of the folders being written now
        self._held: dict[tuple[str, str], _Held] = {}
        self._checked: dict[tuple[str, str], str] = {}  # what a folder looked like when this process checked it
        self._mutex = threading.Lock()  # the dicts above
        self._builds: dict[tuple[str, str], threading.Lock] = {}
        # told when a folder is gone from this process's point of view: (project, commit, its path)
        self.on_evict: list[Callable[[str, str, Path], None]] = []

    # ------------------------------------------------------------------------------------------ leases ----
    def lease(self, repo: Path, project_id: str, commit: str) -> Lease:
        """The files of `commit`, held until the lease is released. In a worker thread: it reads and writes files."""
        if not _PROJECT.match(project_id):
            raise ValueError(f"invalid project id '{project_id}'")
        if commit != NONE and not _COMMIT.match(commit):
            raise CodeMissing("the version names no commit of the workspace")
        key = (project_id, commit)
        with self._mutex:
            build = self._builds.setdefault(key, threading.Lock())
        path = self.root / project_id / commit
        with build:
            fd = -1
            with self._mutex:
                held = self._held.get(key)
                if held is not None:
                    held.uses += 1
            if held is None:
                try:
                    self._folder(project_id)
                    fd = _lock_shared(self._lockfile(project_id, commit))
                except OSError as exc:
                    raise self._unwritable(exc, project_id, commit) from exc
            try:
                self._ready(repo, key, path)
            except BaseException:
                if held is not None:
                    self._release(Code(project_id, commit, path))
                elif fd >= 0:
                    os.close(fd)
                raise
            with self._mutex:
                if held is None:
                    self._held[key] = _Held(fd, 1)
        with contextlib.suppress(OSError):
            os.utime(self._lockfile(project_id, commit))  # when it was last used, for the clean-up
        return Lease(Code(project_id, commit, path), self)

    def _release(self, code: Code) -> None:
        with self._mutex:
            held = self._held.get((code.project_id, code.commit))
            if held is None:
                return
            held.uses -= 1
            if held.uses > 0:
                return
            del self._held[code.project_id, code.commit]
            if held.fd >= 0:
                os.close(held.fd)

    def _ready(self, repo: Path, key: tuple[str, str], path: Path) -> None:
        """`path` holds the commit's files: it did already, or it is built now."""
        project_id, commit = key
        if path.is_dir() and not path.is_symlink():
            known = self._checked.get(key)
            if known is not None and known == fingerprint(path):
                return
            files = [] if commit == NONE else entries(repo, commit)
            if files is None:
                raise _missing(commit)
            if _intact(path, files):
                self._checked[key] = fingerprint(path)
                return
            log.warning("workspace.version_changed", project_id=project_id, commit=commit[:12])
        elif commit != NONE and not has_commit(repo, commit):
            raise _missing(commit)
        files = [] if commit == NONE else entries(repo, commit)
        if files is None:
            raise _missing(commit)
        size = sum(e.size for e in files)
        if len(files) > MAX_FILES or size > self.max_bytes:
            raise Unavailable(
                f"the version's workspace has {len(files)} files and {size // 1024 // 1024} MB: more than this server "
                "keeps for a version (AGENTCANVAS_VERSION_CODE_MAX_MB)"
            )
        need = sum(-(-e.size // BLOCK) * BLOCK for e in files)
        self._reserve(need, project_id, commit)
        try:
            try:
                self._build(repo, commit, files, path)
            except OSError as exc:
                # full after all (something else writes there): what no run uses goes, and it is tried once more
                if exc.errno not in FULL or not self.clean(room=self.max_bytes):
                    raise
                self._build(repo, commit, files, path)
        except OSError as exc:
            raise self._unwritable(exc, project_id, commit) from exc
        finally:
            with self._space:
                self._coming -= need
        _REVISIONS.pop(path, None)
        self._checked[key] = fingerprint(path)

    def _build(self, repo: Path, commit: str, files: list[_Entry], path: Path) -> None:
        part = path.parent / f".part-{uuid.uuid4().hex}"
        try:
            part.mkdir(mode=0o700)
            if files:
                _write(repo, commit, files, part)
            seal(part)
            if os.path.lexists(path):  # changed, or in the way
                gone = path.parent / f".part-{uuid.uuid4().hex}"
                os.rename(path, gone)
                remove(gone)
            try:
                os.rename(part, path)
            except OSError:  # another process put it there first
                if not path.is_dir() or not _intact(path, files):
                    raise
        finally:
            remove(part)

    # -------------------------------------------------------------------------------------------- room ----
    def _reserve(self, need: int, project_id: str, commit: str) -> None:
        """Room for `need` more bytes, which are counted as taken until the caller gives them back; Unavailable when
        there is none although every version no run uses went."""
        with self._space:
            self.clean(room=need)
            free = shutil.disk_usage(self.root).free - self._coming - KEEP_FREE
            if self.volume_bytes:  # past its limit the whole server would be stopped (a Kubernetes emptyDir)
                free = min(free, self.volume_bytes * 95 // 100 - self._used() - self._coming)
            if need > free:
                raise self._no_room(project_id, commit, need=need, free=max(free, 0))
            self._coming += need

    def _no_room(self, project_id: str, commit: str, **detail: Any) -> Unavailable:
        hint = "give AGENTCANVAS_VERSION_CODE_DIR a larger disk (Helm: versionCode.volumeMb)"
        log.error("workspace.version_no_room", project_id=project_id, commit=commit[:12], folder=str(self.root),
                  hint=hint, **detail)  # fmt: skip
        return Unavailable(
            "this server has no room for the version's workspace files now: try again once other runs have ended, or "
            "ask who runs the server for a larger disk for them (AGENTCANVAS_VERSION_CODE_DIR)"
        )

    def _unwritable(self, exc: OSError, project_id: str, commit: str) -> Unavailable:
        if exc.errno in FULL:
            return self._no_room(project_id, commit)
        log.error("workspace.version_unwritable", project_id=project_id, folder=str(self.root), error=str(exc))
        return Unavailable(f"the version's workspace files could not be written: {exc.strerror}")

    def _used(self) -> int:
        return sum(_size(path) for project in _dirs(self.root) for path in _dirs(project)
                   if not path.name.startswith("."))  # fmt: skip

    def problems(self) -> list[tuple[Literal["error", "warn"], str]]:
        """What is wrong with the place of these copies, for the server's start and the doctor (empty: nothing).
        "error": runs of published versions are refused."""
        try:
            self._folder()
            with tempfile.NamedTemporaryFile(dir=self.root, prefix=".doctor-"):
                pass
            disk = shutil.disk_usage(self.root)
            used = self._used()
        except Unavailable as exc:
            return [("error", exc.detail)]
        except OSError as exc:
            return [("error", f"{self.root} cannot be written ({exc.strerror}): runs of published versions are refused "
                     "(AGENTCANVAS_VERSION_CODE_DIR)")]  # fmt: skip
        out: list[str] = []
        mb, cap = 1024 * 1024, self.max_bytes
        most = min(disk.total, self.volume_bytes or disk.total)
        if cap > most * 9 // 10:
            out.append(
                f"AGENTCANVAS_VERSION_CODE_MAX_MB ({cap // mb}) does not fit the disk of {self.root} ({most // mb} MB "
                "in all): give it a larger one, or lower the setting to less than nine tenths of it"
            )
        elif cap > used + disk.free:
            out.append(
                f"{self.root} has {disk.free // mb} MB free and may come to need {(cap - used) // mb} MB more "
                f"(AGENTCANVAS_VERSION_CODE_MAX_MB {cap // mb}): free some room, or lower the setting"
            )
        if _in_memory(self.root):
            out.append(
                f"{self.root} is kept in memory (tmpfs): up to {cap // mb} MB of the server's memory go to copies of "
                "workspace files. Point AGENTCANVAS_VERSION_CODE_DIR at a folder on a disk"
            )
        return [("warn", text) for text in out]

    # ----------------------------------------------------------------------------------------- folders ----
    def _folder(self, project_id: str | None = None) -> None:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        st = self.root.lstat()
        # the default lies in a folder others can write to: one somebody else made there is not used
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o022:
            raise Unavailable(
                f"'{self.root}' cannot hold the versions' workspace files: it belongs to another user, or others may "
                "write to it (AGENTCANVAS_VERSION_CODE_DIR names another folder)"
            )
        if project_id is not None:
            (self.root / project_id).mkdir(mode=0o700, exist_ok=True)

    def _lockfile(self, project_id: str, commit: str) -> Path:
        return self.root / project_id / f".{commit}.lock"

    def _drop(self, path: Path) -> bool:
        """Remove a version's folder unless someone holds it."""
        project_id, commit = path.parent.name, path.name
        key = (project_id, commit)
        with self._mutex:
            build = self._builds.setdefault(key, threading.Lock())
        if not build.acquire(blocking=False):  # being taken right now
            return False
        try:
            with self._mutex:
                if key in self._held:
                    return False
            lock = self._lockfile(project_id, commit)
            try:
                fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            except OSError:
                return False
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return False  # another process's run
                except OSError:  # no locks here: only what nobody can still be running goes
                    if time.time() - os.fstat(fd).st_mtime < 86_400:
                        return False
                gone = path.parent / f".part-{uuid.uuid4().hex}"
                with contextlib.suppress(OSError):
                    os.rename(path, gone)
                    remove(gone)
                with contextlib.suppress(OSError):
                    os.unlink(lock)
            finally:
                os.close(fd)
            self._checked.pop(key, None)
        finally:
            build.release()
        for told in self.on_evict:
            told(project_id, commit, path)
        return True

    def clean(self, room: int = 0) -> int:
        """Past the size limit (with `room` bytes more): remove the versions used longest ago, never one a run holds.
        Returns how many went."""
        found: list[tuple[float, int, Path]] = []
        now = time.time()
        for project in _dirs(self.root):
            for path in _dirs(project):
                if path.name.startswith(".part-"):  # left by a server that was killed while it built one
                    with contextlib.suppress(OSError):
                        if now - path.stat().st_mtime > 3600 or now - path.stat().st_ctime > 3600:
                            remove(path)
                    continue
                try:
                    used = self._lockfile(project.name, path.name).stat().st_mtime
                except OSError:
                    used = 0.0
                found.append((used, _size(path), path))
        total, gone = sum(size for _, size, _ in found), 0
        for _, size, path in sorted(found, key=lambda f: f[0]):
            if total + room <= self.max_bytes:
                break
            if self._drop(path):
                total -= size
                gone += 1
        if gone:
            log.info("workspace.versions_cleaned", removed=gone, kept_mb=total // 1024 // 1024)
        return gone

    def projects(self) -> list[str]:
        """The projects some of whose versions' files are kept here."""
        return [p.name for p in _dirs(self.root) if _PROJECT.match(p.name)]

    def forget(self, project_id: str) -> None:
        """A deleted project: every version's files go, also those a run still held (its project is gone)."""
        if not _PROJECT.match(project_id):
            return
        base = self.root / project_id
        names = [p for p in _dirs(base) if not p.name.startswith(".")]
        remove(base)
        with self._mutex:
            keys = {k for k in (*self._checked, *self._held) if k[0] == project_id}
            for k in keys:
                self._checked.pop(k, None)
            for k in [k for k in self._builds if k[0] == project_id and not self._builds[k].locked()]:
                del self._builds[k]
        for commit in {p.name for p in names} | {k[1] for k in keys}:
            for told in self.on_evict:
                told(project_id, commit, base / commit)

    def holds(self, code: Code) -> bool:
        with self._mutex:
            return (code.project_id, code.commit) in self._held


def cache_of(settings: Any) -> CodeCache:
    """The cache the server's settings name."""
    root = Path(settings.version_code_dir or default_dir(settings.workspaces_dir))
    return CodeCache(root, settings.version_code_max_mb, settings.version_code_volume_mb)


def _missing(commit: str) -> CodeMissing:
    return CodeMissing(
        f"the workspace files this version was made with (commit {commit[:12]}) are not in the project's history any "
        "more, so it cannot run: publish the workflow again, or restore the workspace from a backup that has them",
        commit=commit,
    )


def _dirs(root: Path) -> list[Path]:
    try:
        with os.scandir(root) as found:
            return [Path(e.path) for e in found if e.is_dir(follow_symlinks=False)]
    except OSError:
        return []


def _size(root: Path) -> int:
    total = 0
    for dirpath, _, names in os.walk(root):
        for name in names:
            with contextlib.suppress(OSError):
                st = os.lstat(os.path.join(dirpath, name))
                total += max(st.st_size, st.st_blocks * 512)  # what it takes on the disk: small files take a block
    return total


def _in_memory(path: Path) -> bool:
    """Whether `path` lies on a file system kept in memory (Linux; False where that cannot be read)."""
    try:
        lines = Path("/proc/self/mountinfo").read_text().splitlines()
    except (OSError, UnicodeDecodeError):
        return False
    best, kind = "", ""
    for line in lines:
        left, _, right = line.partition(" - ")
        at = left.split()[4] if len(left.split()) > 4 else ""
        inside = at == "/" or str(path) == at or str(path).startswith(at + "/")
        if at and inside and len(at) >= len(best):  # the last mount on a folder is the one that is seen
            best, kind = at, right.split()[0] if right else ""
    return kind in ("tmpfs", "ramfs")


def _lock_shared(path: Path) -> int:
    """A shared lock on `path`, of the file that is there now (the clean-up deletes the lock file with the folder)."""
    deadline = time.monotonic() + GIT_TIMEOUT_S
    while True:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            if os.fstat(fd).st_ino == os.stat(path).st_ino:
                return fd
        except BlockingIOError:
            pass  # it is being removed
        except FileNotFoundError:
            pass
        except OSError:  # a folder without locks: `_drop` then keeps what was used in the last day
            return fd
        os.close(fd)
        if time.monotonic() > deadline:
            raise Unavailable("the version's workspace files are being cleaned up: try again")
        time.sleep(0.02)


async def lease(cache: CodeCache, repo: Path, project_id: str, commit: str) -> Lease:
    """`CodeCache.lease` off the event loop; a cancelled caller leaves no hold behind."""
    work = asyncio.ensure_future(asyncio.to_thread(cache.lease, repo, project_id, commit))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        work.add_done_callback(lambda t: t.result().release() if not t.cancelled() and t.exception() is None else None)
        raise
