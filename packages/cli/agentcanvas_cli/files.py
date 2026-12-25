"""A project's manifest on disk (docs/user-guide/projects-as-code.md): `agentcanvas.yaml`, `workflows/…`,
`prompts/…`, `knowledge/…`, `workspace/…` and `org/…`. Other files in the folder (a README, `.git`) are
never sent and never touched."""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

ROOT_FILE = "agentcanvas.yaml"
FOLDERS = (
    "workflows",
    "prompts",
    "knowledge",
    "workspace",
    "org",
)  # what the server's manifest holds besides ROOT_FILE
MAX_FILE = 16 * 1024 * 1024


class BadPath(ValueError):
    pass


def checked(path: str) -> str:
    """A path the server named, as a relative path inside the folder: nothing absolute, no `..`, no hidden part. The
    server is trusted no further than that: a manifest never writes outside its folder."""
    if not path or "\\" in path or "\0" in path or path.startswith("/") or ":" in path.split("/", 1)[0]:
        raise BadPath(f"the server sent a file this command line will not write: {path[:200]!r}")
    parts = PurePosixPath(path).parts
    if any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        raise BadPath(f"the server sent a file this command line will not write: {path[:200]!r}")
    if parts[0] != ROOT_FILE and parts[0] not in FOLDERS:
        raise BadPath(f"the server sent a file outside the manifest's files and folders: {path[:200]!r}")
    return "/".join(parts)


def _no_links(root: Path, path: str) -> None:
    """No part of the path inside the folder is a symbolic link (it could lead anywhere)."""
    at = root
    for part in PurePosixPath(path).parts:
        at = at / part
        if at.is_symlink():
            raise BadPath(f"{path}: {at.relative_to(root).as_posix()} is a symbolic link; not written")


def local(root: Path) -> dict[str, Path]:
    """The manifest's files in the folder, by their path in the manifest (hidden files and symbolic links left out)."""
    found: dict[str, Path] = {}
    top = root / ROOT_FILE
    if top.is_file() and not top.is_symlink():
        found[ROOT_FILE] = top
    for folder in FOLDERS:
        base = root / folder
        if not base.is_dir() or base.is_symlink():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and not (Path(dirpath) / d).is_symlink())
            for name in sorted(filenames):
                p = Path(dirpath) / name
                if name.startswith(".") or p.is_symlink():
                    continue
                found[p.relative_to(root).as_posix()] = p
    return found


def read(root: Path) -> dict[str, str]:
    """The manifest's files as text, for plan and apply."""
    if not (root / ROOT_FILE).is_file():
        raise FileNotFoundError(f"{root / ROOT_FILE}: not a project's folder (run `agentcanvas pull {root}` first)")
    out: dict[str, str] = {}
    for rel, p in local(root).items():
        if p.stat().st_size > MAX_FILE:
            raise ValueError(f"{rel}: larger than {MAX_FILE // (1024 * 1024)} MB")
        try:
            out[rel] = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise ValueError(f"{rel}: not UTF-8 text") from None
    return out


def write(root: Path, files: dict[str, str], clean: bool = False) -> tuple[list[str], list[str], list[str]]:
    """Write the server's files into the folder: (written, unchanged, stale). Stale files (in the folder, not in the
    manifest) are removed with `clean`, else listed."""
    for path in files:
        checked(path)
    root.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    unchanged: list[str] = []
    for path, text in sorted(files.items()):
        _no_links(root, path)
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        data = text.encode("utf-8")
        if target.is_file() and target.read_bytes() == data:
            unchanged.append(path)
            continue
        tmp = target.with_name(f".{target.name}.agentcanvas-tmp")
        tmp.write_bytes(data)
        os.replace(tmp, target)
        written.append(path)
    stale = sorted(set(local(root)) - set(files))
    if clean:
        for path in stale:
            (root / path).unlink()
        for folder in FOLDERS:  # folders left empty
            base = root / folder
            if base.is_dir():
                for dirpath, _, _ in os.walk(base, topdown=False):
                    d = Path(dirpath)
                    if d != root and not any(d.iterdir()):
                        d.rmdir()
    return written, unchanged, stale
