"""Which workspace files differ between two commits: what a release changes besides the workflow itself.

Only the files a version's runs could load are compared (`versions.entries`: plain files, no links, nothing of git's
own), by their git object ids. Reads the repository's objects, writes nothing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from agentcanvas.workspace import versions

SHOWN = 200  # files named; the counts are of all of them
MAX_BYTES = 256 * 1024  # of a file shown


class CodeFileChange(BaseModel):
    path: str
    change: Literal["added", "changed", "removed"]


class CodeChanges(BaseModel):
    added: int = 0
    changed: int = 0
    removed: int = 0
    files: list[CodeFileChange] = Field(default_factory=list, description=f"the first {SHOWN}, by path")
    unpinned: list[str] = Field(
        default_factory=list,
        description="of the two versions, those saved before a version kept its workspace files: their runs load the "
        "workspace as it is now, and that is what was compared",
    )
    missing: list[str] = Field(
        default_factory=list,
        description="of the two versions, those whose files are not in the workspace's history any more: nothing "
        "could be compared",
    )


class CodeFileDiff(BaseModel):
    path: str
    before: str | None = Field(description="none: not a file of the first version")
    after: str | None = Field(description="none: not a file of the second version")
    note: str | None = Field(None, description="why the text is left out (too large, not text)")


def between(repo: Path, before: str, after: str) -> CodeChanges | None:
    """What `after` changes against `before`; None: one of them is not in the repository."""
    if before == after:
        return CodeChanges() if versions.has_commit(repo, after) else None
    old, new = versions.entries(repo, before), versions.entries(repo, after)
    if old is None or new is None:
        return None
    was = {e.path: (e.oid, e.mode) for e in old}
    now = {e.path: (e.oid, e.mode) for e in new}
    out = CodeChanges()
    for path in sorted(was.keys() | now.keys()):
        if was.get(path) == now.get(path):
            continue
        change = "added" if path not in was else "removed" if path not in now else "changed"
        setattr(out, change, getattr(out, change) + 1)
        if len(out.files) < SHOWN:
            out.files.append(CodeFileChange(path=path, change=change))
    return out


def file_between(repo: Path, before: str, after: str, path: str) -> CodeFileDiff | None:
    """One file's text in both commits; None: in neither, or a commit is gone. `path` is only ever looked up among
    the commits' own files."""
    found: list[str | None] = []
    note = None
    for commit in (before, after):
        entry = next((e for e in versions.entries(repo, commit) or [] if e.path == path), None)
        text = None
        if entry is not None:
            data = versions.blob(repo, entry.oid) if entry.size <= MAX_BYTES else None
            try:
                text = data.decode() if data is not None and b"\0" not in data else None
            except UnicodeDecodeError:
                text = None
            if text is None:
                text, note = "", "too large to show" if entry.size > MAX_BYTES else "not a text file"
        found.append(text)
    if found == [None, None]:
        return None
    return CodeFileDiff(path=path, before=found[0], after=found[1], note=note)
