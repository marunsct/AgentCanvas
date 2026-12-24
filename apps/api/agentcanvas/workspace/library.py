"""The organisation library (DEV-9b): custom blocks, tools and scripts an organisation shares between its projects.

A **version** of the library is a set of text files published under a tag (`v1`, `2.0.1`) and never changed after
(`library_version`, `services/library.py`):

    tools/<module>.py        `@tool` functions                  -> `org.tools.<module>:<function>`
    nodes/<module>.py        `@canvas_node` custom blocks       -> block type `org.<name>`
    scripts/<module>.py|.mjs Script steps (`run`)               -> `org.scripts.<module>:run`
    README.md                what it is
    requirements.txt         the Python packages its code needs (a project lists them in its own too)

A project **pins** a version: its files are copied into the project's workspace under `org/`, with `org/block.yaml`
naming the version (`block.yaml` is the package format the library and the gallery share: what a set of blocks is,
which version, and what it holds). From there the code works like the project's own: the palette lists it under
Organisation library, runs import it (in the sandbox when the project has one), exports carry it, and the copy is in
the workspace's git history, so a workflow's version keeps the code it ran with. A newer library version changes nothing
in a project until someone pins it there.

Library code imports the library as `org.…` or relatively (`from .helpers import x`), never a project's own code
(`scripts.…`, `tools.…`): which project's would that be? Pure functions over text: user code is parsed, never imported.
"""

from __future__ import annotations

import ast
import hashlib
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from agentcanvas.workspace.store import (
    HIDDEN,
    LIBRARY_DIR,
    LIBRARY_FILE,
    MAX_FILE_BYTES,
    TEXT_SUFFIXES,
    WORKFLOWS_DIR,
    WorkspaceError,
)

FORMAT = "agentcanvas.block/1"  # block.yaml's format
TAG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
FOLDERS = ("tools", "nodes", "scripts")  # where the library's code lives (events belong to projects)
ROOT_FILES = ("README.md", "requirements.txt", "__init__.py")
MAX_FILES = 200
MAX_BYTES = 2_000_000  # all files of one version together
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PROJECT_ROOTS = ("scripts", "tools", "nodes", "events", WORKFLOWS_DIR)  # a project's own packages


@dataclass(frozen=True)
class Pin:
    """What `org/block.yaml` says: the version of the library a project's workspace holds."""

    tag: str
    digest: str
    blocks: list[dict[str, Any]] = field(default_factory=list)


def check_tag(tag: str) -> str:
    tag = tag.strip()
    if not TAG.match(tag):
        raise WorkspaceError(
            f"'{tag[:80]}' cannot tag a library version: letters, digits, '.', '_' and '-', like v1 or 2.0.1"
        )
    return tag


def check_path(rel: str) -> str:
    """A library file's path, normalised: in tools/, nodes/ or scripts/ (an importable module name), or README.md or
    requirements.txt at its root."""
    raw = rel.strip().replace("\\", "/").lstrip("/")
    path = PurePosixPath(raw)
    parts = path.parts
    if not parts or "\x00" in raw or any(p in ("..", ".") or p.startswith(".") or p in HIDDEN for p in parts):
        raise WorkspaceError(f"'{rel[:200]}' is not a library file path")
    text = path.as_posix()
    if text in ROOT_FILES:
        return text
    if parts[0] not in FOLDERS or len(parts) < 2:
        raise WorkspaceError(
            f"'{text[:200]}': library files go in {', '.join(f'{f}/' for f in FOLDERS)} (or are "
            f"{' or '.join(ROOT_FILES)})"
        )
    if path.suffix not in TEXT_SUFFIXES:
        raise WorkspaceError(f"'{text[:200]}': only text files ({', '.join(sorted(TEXT_SUFFIXES))})")
    if path.suffix in (".py", ".mjs") and not all(IDENT.match(p) for p in (*parts[:-1], path.stem)):
        raise WorkspaceError(f"'{text[:200]}': a code file's folders and name must be Python names (a-z, 0-9, _)")
    return text


def _project_imports(text: str) -> list[str]:
    """Absolute imports of a project's own packages in a Python file."""
    out = []
    for node in ast.walk(ast.parse(text)):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            names = [node.module]
        out += [n for n in names if n.split(".")[0] in PROJECT_ROOTS]
    return out


def check_files(files: dict[str, str]) -> dict[str, str]:
    """The files of a version, checked and normalised, with the packages' `__init__.py` added: refused (WorkspaceError)
    when too many or too large, a path is not a library one, Python does not parse, or code imports a project's own
    packages."""
    out: dict[str, str] = {}
    for rel, text in files.items():
        path = check_path(rel)
        if path in out:
            raise WorkspaceError(f"'{path}' is given twice")
        if not isinstance(text, str):
            raise WorkspaceError(f"'{path}': text only")
        if len(text.encode()) > MAX_FILE_BYTES:
            raise WorkspaceError(f"'{path}' is larger than {MAX_FILE_BYTES // 1000} kB")
        out[path] = text
    for path in [p for p in out if p.endswith(".py")]:
        for i in range(1, len(PurePosixPath(path).parts)):  # the packages it lives in, so it imports everywhere
            out.setdefault(f"{'/'.join(PurePosixPath(path).parts[:i])}/__init__.py", "")
    if any(p.endswith(".py") for p in out):
        out.setdefault("__init__.py", "")
    if not any(p.split("/")[0] in FOLDERS for p in out):
        raise WorkspaceError("a library version needs code: files in tools/, nodes/ or scripts/")
    if len(out) > MAX_FILES:
        raise WorkspaceError(f"a library version holds at most {MAX_FILES} files")
    if sum(len(t.encode()) for t in out.values()) > MAX_BYTES:
        raise WorkspaceError(f"a library version holds at most {MAX_BYTES // 1_000_000} MB")
    for path, text in out.items():
        if not path.endswith(".py"):
            continue
        try:
            found = _project_imports(text)
        except SyntaxError as exc:
            raise WorkspaceError(f"'{path}' line {exc.lineno}: {exc.msg}") from None
        if found:
            raise WorkspaceError(
                f"'{path}' imports {', '.join(sorted(set(found)))}, a project's own code: library code imports the "
                f"library (`{LIBRARY_DIR}.tools.…`) or its neighbours relatively (`from .helpers import x`)"
            )
    return dict(sorted(out.items()))


def from_project(root: Path, paths: list[str]) -> dict[str, str]:
    """Files of a project's workspace, by their path there, keyed by their path in the library: `tools/x.py` and a
    workflow's `flows/<workflow>/tools/x.py` both become `tools/x.py`."""
    out: dict[str, str] = {}
    root = root.resolve()
    for rel in paths:
        parts = PurePosixPath(rel.strip().lstrip("/")).parts
        inner = parts[2:] if parts[:1] == (WORKFLOWS_DIR,) and len(parts) > 3 else parts
        if not inner or inner[0] not in FOLDERS or len(inner) < 2:
            raise WorkspaceError(f"'{rel[:200]}': only files in tools/, nodes/ or scripts/ go into the library")
        p = root.joinpath(*parts).resolve()
        if not p.is_relative_to(root) or any(x in HIDDEN for x in p.relative_to(root).parts):
            raise WorkspaceError(f"'{rel[:200]}' is outside the workspace")
        if not p.is_file():
            raise FileNotFoundError(rel)
        if p.stat().st_size > MAX_FILE_BYTES:
            raise WorkspaceError(f"'{rel[:200]}' is larger than {MAX_FILE_BYTES // 1000} kB")
        key = "/".join(inner)
        if key in out:
            raise WorkspaceError(f"two files would both be the library's '{key}'")
        out[key] = p.read_text(errors="replace")
    return out


def digest(files: dict[str, str]) -> str:
    h = hashlib.sha256()
    for path in sorted(files):
        h.update(path.encode() + b"\0" + files[path].encode() + b"\0")
    return f"sha256:{h.hexdigest()}"


def blocks(files: dict[str, str]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """What a version's files offer ({kind, name, import_path or type, description}) and what is wrong in them, as the
    palette will read them once pinned (the catalog's AST scan of the files laid out under `org/`)."""
    from agentcanvas.workspace.catalog import scan

    with tempfile.TemporaryDirectory(prefix="ac-library-") as tmp:
        root = Path(tmp)
        for path, text in files.items():
            p = root / LIBRARY_DIR / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        cat = scan(root)
    out: list[dict[str, Any]] = []
    out += [{"kind": "tool", "name": t["name"], "import_path": t["import_path"], "description": t["description"]}
            for t in cat.tools]  # fmt: skip
    out += [{"kind": "block", "name": m.label, "type": m.type, "import_path": m.impl or "",
             "description": m.description or ""} for m in cat.nodes]  # fmt: skip
    out += [{"kind": "script", "name": x["name"], "import_path": x["import_path"], "description": x["description"],
             **({"language": x["language"]} if x.get("language") else {})} for x in cat.scripts]  # fmt: skip
    problems = [{"path": p["path"].removeprefix(f"{LIBRARY_DIR}/"), "message": p["message"]} for p in cat.problems]
    return out, problems


def descriptor(tag: str, files_digest: str, found: list[dict[str, Any]], message: str = "") -> str:
    """`org/block.yaml`: the pinned version (the pin itself, read by `pinned`) and what it holds."""
    head = (
        "# The organisation library, pinned by this project. Its files under org/ change when another version is\n"
        "# pinned (Workspace > Organisation library), not by editing them here.\n"
    )
    doc = {
        "format": FORMAT, "library": tag, "digest": files_digest, **({"message": message} if message else {}),
        "blocks": found,
    }  # fmt: skip
    return head + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, default_flow_style=False, width=120)


def pinned(root: Path) -> Pin | None:
    """The library version a workspace pins (its `org/block.yaml`); None when it pins none or the file is not one."""
    path = root / LIBRARY_DIR / LIBRARY_FILE
    if not path.is_file():
        return None
    try:
        doc = yaml.safe_load(path.read_text(errors="replace")[:MAX_FILE_BYTES])
    except yaml.YAMLError:
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("library"), str):
        return None
    found = doc.get("blocks")
    return Pin(
        tag=doc["library"], digest=str(doc.get("digest") or ""),
        blocks=[b for b in found if isinstance(b, dict)] if isinstance(found, list) else [],
    )  # fmt: skip


def copy_files(tag: str, files: dict[str, str], found: list[dict[str, Any]], message: str = "") -> dict[str, str]:
    """What `org/` holds when `tag` is pinned: its files and `block.yaml`."""
    return {**files, LIBRARY_FILE: descriptor(tag, digest(files), found, message)}


def check_workflow(wf: Any, root: Path, cat: Any) -> list[Any]:
    """E150: a step or add-on that uses the organisation library's code (an `org.` import path, an `org.` custom
    block) the project does not have: it pins no version, or the version it pins has no such thing. `cat` is the
    project's catalog (`workspace/catalog.py`), which lists the pinned copy's code."""
    from agentcanvas.validation.engine import error

    known = {x["import_path"] for x in (*cat.tools, *cat.scripts) if x.get("library")}
    known |= {m.type for m in cat.nodes if m.type.startswith(f"{LIBRARY_DIR}.")}
    pin: Pin | None = None
    read = False
    out = []
    for el in [*wf.nodes, *wf.resources]:
        path = el.config.get("import_path") if isinstance(el.config, dict) else None
        uses = [(path, "config.import_path")] if isinstance(path, str) and path.startswith(f"{LIBRARY_DIR}.") else []
        if el.type.startswith(f"{LIBRARY_DIR}."):
            uses.append((el.type, "type"))
        for name, where in uses:
            if name in known:
                continue
            if not read:
                pin, read = pinned(root), True
            if pin is None:
                message = f"'{el.name}' uses '{name}' from the organisation library, but this project pins no version"
                hint = "pin a version of the library that has it (Workspace > Organisation library)"
            else:
                message = (
                    f"'{el.name}' uses '{name}', which the organisation library's version {pin.tag} (pinned here) "
                    "does not have"
                )
                hint = "pin a version that has it (Workspace > Organisation library), or pick another block"
            out.append(error("E150", message, node_id=el.id, path=where, hint=hint))
    return out
