"""Workspace storage (M5-T1): one directory per project, a git repository, a file API that cannot escape it.

S17: each workflow also has its own code folder, `flows/<workflow>/` with `scripts/`, `tools/` and `nodes/`
(imported as `flows.<workflow>.scripts.<module>:<name>`); the folders at the root are the project's shared
library, used by any workflow. Event handlers stay at the root: they start workflows, so they belong to the project.

DEV-9b: `org/` holds the version of the organisation's library the project pins (`workspace/library.py`), copied in
by the pin and imported as `org.tools.<module>:<name>`. Nobody edits it here: the next pin replaces it.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 1_000_000
MAX_NAME_BYTES = 255  # a file or folder name, on every common file system
MAX_PATH_BYTES = 1_000
CODE_DIRS = ("scripts", "tools", "nodes", "events")
WORKFLOWS_DIR = "flows"
WORKFLOW_CODE_DIRS = ("scripts", "tools", "nodes")
LIBRARY_DIR = "org"  # the organisation library's pinned copy (DEV-9b)
LIBRARY_FILE = "block.yaml"  # in LIBRARY_DIR: which version it is
_KEY = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
HIDDEN = {".git", "__pycache__", ".venv", ".agentcanvas", ".ruff_cache"}
TEXT_SUFFIXES = {".py", ".mjs", ".json", ".md", ".txt", ".toml", ".yaml", ".yml", ".jinja", ".j2", ".gitignore"}


REVISION_TTL_S = 1.0
GIT_TIMEOUT_S = 60.0  # a git that hangs (a full disk, a stuck network volume) is stopped, not waited for forever
_REVISIONS: dict[Path, tuple[float, str]] = {}  # workspace root -> (when, revision), see `Workspace.revision`


UNCHECKED = "unchecked"  # the code of the one item `Workspace.lint` gives when ruff could not check the file


def ruff_path() -> str:
    """ruff on the PATH, else the one installed next to this Python (a server started by its full path)."""
    beside = Path(sys.executable).parent / "ruff"
    return shutil.which("ruff") or (str(beside) if beside.is_file() else "ruff")


class WorkspaceError(ValueError):
    """Invalid path or content (mapped to 422 by the API)."""


SCAFFOLD: dict[str, str] = {
    "README.md": "# Workspace\n\nCode attached to this project's canvas:\n\n"
    "- `scripts/` — Python script nodes: `def run(state: dict) -> dict` (sync or async)\n"
    "- `tools/` — `@tool` functions; they appear in the palette under *Workspace tools*\n"
    "- `nodes/` — custom widgets: `@canvas_node(...)` from `agentcanvas.sdk`\n"
    '- `events/` — event handlers: `@on("type")` from `agentcanvas.sdk`; schemas in `events/schemas/`\n'
    "- `flows/<workflow>/` — code that belongs to one workflow (its own `scripts/`, `tools/`, `nodes/`); "
    "the folders above are shared by every workflow in the project\n",
    ".gitignore": "__pycache__/\n.venv/\n.agentcanvas/\n",
    "scripts/__init__.py": "",
    "scripts/example.py": '"""A script node: return the channels you want to update."""\n\n\n'
    "def run(state: dict) -> dict:\n"
    '    text = str(state.get("text") or "")\n'
    '    return {"text": text.strip()}\n',
    "tools/__init__.py": "",
    "nodes/__init__.py": "",
    "events/__init__.py": "",
    "events/schemas/.keep": "",
}


def workflow_key(wf_id: str) -> str:
    """The folder (and Python package) name of a workflow's own code: its id in lower case."""
    key = wf_id.lower()
    if not _KEY.match(key):
        raise WorkspaceError(f"'{wf_id}' cannot name a workflow folder")
    return key


def workflow_dir(wf_id: str) -> str:
    """`flows/<workflow>`, relative to the workspace root."""
    return f"{WORKFLOWS_DIR}/{workflow_key(wf_id)}"


@dataclass(frozen=True)
class FileInfo:
    path: str
    size: int
    modified: float


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()

    # ------------------------------------------------------------------ setup ----
    def ensure(self) -> Workspace:
        """Create the directory, the conventional layout and a git repository (idempotent)."""
        fresh = not self.root.exists()
        self.root.mkdir(parents=True, exist_ok=True)
        if fresh:
            for rel, text in SCAFFOLD.items():
                p = self.root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
        if not (self.root / ".git").exists():
            self._git("init", "-q")
            self._commit("create workspace")
        return self

    def ensure_workflow(self, wf_id: str) -> str:
        """Create `flows/<workflow>/` with its code folders (idempotent); returns its relative path."""
        rel = workflow_dir(wf_id)
        created = []
        for name in ("__init__.py", f"{rel}/__init__.py", *(f"{rel}/{d}/__init__.py" for d in WORKFLOW_CODE_DIRS)):
            p = self.root / (name if "/" in name else f"{WORKFLOWS_DIR}/{name}")
            if not p.exists():
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("")
                created.append(p)
        if created:
            self._commit(f"create {rel}")
        return rel

    # ------------------------------------------------------------------ paths ----
    def resolve(self, rel: str) -> Path:
        """An absolute path inside the workspace; anything escaping it (or touching .git) is refused."""
        rel = rel.strip().lstrip("/")
        if not rel or "\x00" in rel:
            raise WorkspaceError("a file path is required")
        if len(rel.encode()) > MAX_PATH_BYTES or any(len(p.encode()) > MAX_NAME_BYTES for p in rel.split("/")):
            raise WorkspaceError(f"the file path is too long: '{rel[:80]}…'")
        target = (self.root / rel).resolve()
        if target != self.root and self.root not in target.parents:
            raise WorkspaceError(f"'{rel}' is outside the workspace")
        if any(part in HIDDEN for part in target.relative_to(self.root).parts):
            raise WorkspaceError(f"'{rel}' is not editable")
        return target

    # ------------------------------------------------------------------ files ----
    def list(self) -> list[FileInfo]:
        out = []
        for p in sorted(self.root.rglob("*")):
            rel = p.relative_to(self.root)
            inside = p.resolve().is_relative_to(self.root)  # a symlink out of the workspace is not listed (S12)
            if inside and p.is_file() and not any(part in HIDDEN for part in rel.parts):
                st = p.stat()
                out.append(FileInfo(rel.as_posix(), st.st_size, st.st_mtime))
        return out

    def read(self, rel: str) -> str:
        p = self.resolve(rel)
        if not p.is_file():
            raise FileNotFoundError(rel)
        if p.stat().st_size > MAX_FILE_BYTES:
            raise WorkspaceError(f"'{rel}' is larger than {MAX_FILE_BYTES} bytes")
        return p.read_text(errors="replace")

    def check(self, rel: str, text: str) -> Path:
        """The file's path, when `text` may be saved there: an editable text file of an allowed size."""
        p = self.resolve(rel)
        self._not_library(p, always=True)
        if p.suffix not in TEXT_SUFFIXES and p.name not in TEXT_SUFFIXES:
            raise WorkspaceError(f"'{p.suffix or p.name}' files cannot be edited here")
        if len(text.encode()) > MAX_FILE_BYTES:
            raise WorkspaceError(f"files are limited to {MAX_FILE_BYTES} bytes")
        return p

    def write(self, rel: str, text: str, message: str | None = None) -> FileInfo:
        """Save a file as one commit; `message` says who changed it and why (default "edit <path>")."""
        p = self.check(rel, text)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        self._commit(message or f"edit {p.relative_to(self.root).as_posix()}", p)
        st = p.stat()
        return FileInfo(p.relative_to(self.root).as_posix(), st.st_size, st.st_mtime)

    def write_many(self, files: dict[str, str | None], message: str) -> None:
        """Save (or, with None, delete) several files as one commit. Every one is checked before any is written."""
        checked: list[tuple[Path, str | None]] = []
        for rel, text in files.items():
            if text is None:
                p = self.resolve(rel)
                self._not_library(p)
            else:
                p = self.check(rel, text)
                if p.is_dir():
                    raise WorkspaceError(f"'{rel}' is a folder")
            checked.append((p, text))
        for p, text in checked:
            if text is None:
                p.unlink(missing_ok=True)
        for p, text in checked:
            if text is not None:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
        self._commit(message)

    def delete(self, rel: str) -> None:
        p = self.resolve(rel)
        if not p.is_file():
            raise FileNotFoundError(rel)
        self._not_library(p)
        p.unlink()
        self._commit(f"delete {p.relative_to(self.root).as_posix()}", p)

    def move(self, rel: str, to: str) -> FileInfo:
        """Rename or move a file inside the workspace (never over another file)."""
        src, dst = self.resolve(rel), self.resolve(to)
        if not src.is_file():
            raise FileNotFoundError(rel)
        self._not_library(src)
        self._not_library(dst, always=True)
        if dst.exists():
            raise WorkspaceError(f"'{to}' already exists")
        if dst.suffix not in TEXT_SUFFIXES and dst.name not in TEXT_SUFFIXES:
            raise WorkspaceError(f"'{dst.suffix or dst.name}' files cannot be edited here")
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        self._commit(f"move {src.relative_to(self.root).as_posix()} to {dst.relative_to(self.root).as_posix()}")
        st = dst.stat()
        return FileInfo(dst.relative_to(self.root).as_posix(), st.st_size, st.st_mtime)

    def _not_library(self, p: Path, *, always: bool = False) -> None:
        """Refuse a change under `org/`: the organisation library's copy changes only by pinning a version. A file
        there is only written by the pin (`always`); one of an `org/` folder the project had before the library (no
        `org/block.yaml`) may still be deleted or moved out."""
        parts = p.relative_to(self.root).parts
        if not parts or parts[0] != LIBRARY_DIR or (len(parts) == 1 and p.is_dir()):
            return
        if always or (self.root / LIBRARY_DIR / LIBRARY_FILE).is_file():
            raise WorkspaceError(
                f"'{LIBRARY_DIR}/' holds the organisation library this project pins: it changes when you pin another "
                "version (Workspace > Organisation library), not by editing it here"
            )

    def replace_library(self, files: dict[str, str] | None, message: str) -> None:
        """Make `org/` hold exactly `files` (paths inside it; None: no `org/` at all) as one commit: the only way its
        files change. An `org/` folder the project had before the library is refused, not overwritten."""
        base = self.root / LIBRARY_DIR
        if base.is_symlink() or (base.exists() and not base.is_dir()):
            raise WorkspaceError(f"'{LIBRARY_DIR}' is not a folder: rename it before pinning the organisation library")
        if base.is_dir() and not (base / LIBRARY_FILE).is_file() and any(base.rglob("*")):
            raise WorkspaceError(
                f"the workspace has its own '{LIBRARY_DIR}/' folder: move its files elsewhere, then pin the "
                "organisation library"
            )
        targets = {}
        for rel, text in (files or {}).items():
            p = (base / rel).resolve()
            if not p.is_relative_to(base.resolve()) or any(part in HIDDEN for part in p.relative_to(self.root).parts):
                raise WorkspaceError(f"'{rel}' is outside the library folder")
            targets[p] = text
        shutil.rmtree(base, ignore_errors=True)
        for p, text in sorted(targets.items()):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        self._commit(message)

    def revision(self) -> str:
        """Changes whenever workspace code changes (graphs built from old code are rebuilt). Walking the folders
        costs a stat per file and every workflow read asks, so the answer is kept for a second: a change made
        here (every one commits) is seen at once, one made outside it within the second (FR-CN-01 allows 2 s)."""
        now = time.monotonic()
        kept = _REVISIONS.get(self.root)
        if kept is not None and now - kept[0] < REVISION_TTL_S:
            return kept[1]
        rev = self._walk()
        _REVISIONS[self.root] = (now, rev)
        return rev

    def _walk(self) -> str:
        h = hashlib.sha256()
        for d in (*CODE_DIRS, WORKFLOWS_DIR, LIBRARY_DIR):
            base = self.root / d
            if base.is_dir():
                for p in sorted(base.rglob("*")):
                    if p.suffix in (".py", ".mjs", ".json", ".yaml") and "__pycache__" not in p.parts:
                        st = p.stat()
                        h.update(f"{p}:{st.st_mtime_ns}:{st.st_size}".encode())
        return h.hexdigest()[:16]

    def lint(self, rel: str, text: str | None = None) -> list[dict[str, Any]]:
        """ruff diagnostics for a Python file (M5-T2): [{line, column, end_line, end_column, code, message}]. With
        `text`, that content is checked as if saved at `rel` (a proposed file not written yet). When ruff is missing
        or hangs, one item says so (`UNCHECKED`): the file is saved by then, so it is not a failure."""
        p = self.resolve(rel)
        if p.suffix != ".py":
            return []
        target = ["--stdin-filename", str(p), "-"] if text is not None else [str(p)]
        try:
            args = ["check", "--output-format=json", "--no-cache", "--isolated", "--select", "E,F,W,B", *target]
            proc = subprocess.run(
                [ruff_path(), *args],
                input=text,
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            why = "took too long" if isinstance(exc, subprocess.TimeoutExpired) else "is not installed on this server"
            at = {"line": 1, "column": 1, "end_line": 1, "end_column": 1}
            return [{**at, "code": UNCHECKED, "message": f"the code was not checked: ruff {why}"}]
        try:
            found = json.loads(proc.stdout or "[]")
        except json.JSONDecodeError:
            return []
        return [
            {
                "line": d["location"]["row"],
                "column": d["location"]["column"],
                "end_line": d["end_location"]["row"],
                "end_column": d["end_location"]["column"],
                "code": d.get("code") or "syntax",
                "message": d["message"],
            }
            for d in found
        ]

    # -------------------------------------------------------------------- git ----
    def head(self) -> str | None:
        """The commit of the current workspace code (recorded with each workflow version, M6-T1)."""
        proc = self._git("rev-parse", "HEAD")
        return proc.stdout.strip() or None if proc.returncode == 0 else None

    def snapshot(self) -> str | None:
        """The commit that holds the workspace as it is now, for a version to keep: files changed outside the app
        (on the volume, by a script) are committed first, so the version runs what is here and not what was here
        before. Files `.gitignore` names are not part of it. None: no repository could be read (no git)."""
        changed = self._git("status", "--porcelain", "-z")
        if changed.returncode == 0 and changed.stdout:
            self._commit("keep files changed outside the editor")
            left = self._git("status", "--porcelain", "-z")
            if left.returncode != 0 or left.stdout:
                raise WorkspaceError(
                    "the workspace has changed files that could not be saved with this version: check the disk space "
                    "and the files' permissions, then try again"
                )
        return self.head()

    def _git(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = {"GIT_AUTHOR_NAME": "AgentCanvas", "GIT_AUTHOR_EMAIL": "workspace@agentcanvas.local"}
        env |= {"GIT_COMMITTER_NAME": "AgentCanvas", "GIT_COMMITTER_EMAIL": "workspace@agentcanvas.local"}
        import os

        try:
            return subprocess.run(
                ["git", *args], cwd=self.root, capture_output=True, text=True, check=False, env={**os.environ, **env},
                timeout=GIT_TIMEOUT_S,
            )  # fmt: skip
        except subprocess.TimeoutExpired:
            from agentcanvas.log import get_logger

            log = get_logger(__name__)
            log.warning("workspace.git_timeout", command=args[0], seconds=GIT_TIMEOUT_S, root=str(self.root))
            return subprocess.CompletedProcess(["git", *args], 124, "", f"git {args[0]} timed out")

    def _commit(self, message: str, path: Path | None = None) -> None:
        """Best effort: every save is a commit (history, diffs and restore come in Sprint 8)."""
        _REVISIONS.pop(self.root, None)  # the code changed: the next revision walks again
        self._git("add", "-A", str(path.relative_to(self.root)) if path else ".")
        self._git("commit", "-q", "-m", message, "--allow-empty")
