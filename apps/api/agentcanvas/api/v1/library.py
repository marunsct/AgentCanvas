"""/v1 the organisation's block library (DEV-9b, `workspace/library.py`, `services/library.py`).

- the organisation's versions: list them, read one with its files, and (admins) remove one;
- a project publishes a version from its own code (`POST /projects/{id}/library/versions`: some of its workspace
  files, on top of the newest version's or another's), which needs *Publish to the library*;
- a project pins a version (`PUT /projects/{id}/library`): its files are copied into the workspace under `org/`, as a
  change of its code (*Edit code*), and stay as they are until another version is pinned.
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.paging import check_cursor, cursor_query, page
from agentcanvas.api.v1.workspace import _off_loop
from agentcanvas.api.v1.workspace import workspace as project_workspace
from agentcanvas.db.models import LibraryVersion
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.services.library import LibraryService
from agentcanvas.workspace import Workspace, library
from agentcanvas.workspace.store import HIDDEN, LIBRARY_DIR, LIBRARY_FILE, WorkspaceError

router = APIRouter(tags=["library"])


class LibraryBlock(BaseModel):
    kind: Literal["tool", "block", "script"]
    name: str
    import_path: str = Field(default="", description="org.tools.<module>:<function>, org.scripts.<module>:run, …")
    type: str | None = Field(default=None, description="a custom block's type (org.<name>)")
    description: str = ""
    language: str | None = Field(default=None, description="javascript for a .mjs script")


class LibraryVersionOut(BaseModel):
    tag: str
    message: str
    digest: str = Field(description="sha256 over its files: the same files, the same digest")
    size: int = Field(description="bytes of all its files")
    files: list[str]
    blocks: list[LibraryBlock]
    source: dict[str, Any] = Field(default_factory=dict, description="the project and files it was published from")
    created_by: str | None
    created_at: datetime


class LibraryVersionFiles(LibraryVersionOut):
    contents: dict[str, str] = Field(description="each file's text, by its path in the library")


class LibraryPage(BaseModel):
    items: list[LibraryVersionOut]
    next_cursor: str | None


def _blocks(meta: dict[str, Any] | None) -> list[LibraryBlock]:
    out = []
    for b in (meta or {}).get("blocks") or []:
        try:
            out.append(LibraryBlock.model_validate(b))
        except ValueError:
            continue
    return out


def _out(row: LibraryVersion, *, files: list[str] | None = None) -> LibraryVersionOut:
    meta = row.meta or {}
    return LibraryVersionOut(
        tag=row.tag, message=row.message or "", digest=row.digest, size=row.size,
        files=files if files is not None else list(meta.get("files") or []), blocks=_blocks(meta),
        source=dict(meta.get("source") or {}), created_by=row.created_by, created_at=row.created_at,
    )  # fmt: skip


# ------------------------------------------------------------------------------------- the organisation's ----
@router.get("/org/library", response_model=LibraryPage)
async def list_library_versions(
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = cursor_query(),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> LibraryPage:
    """The organisation library's versions, newest first, with the blocks, tools and scripts each one offers."""
    await check_cursor(session, cursor, LibraryVersion.id == cursor, LibraryVersion.org_id == user.org_id)
    rows = await LibraryService(session, user.org_id).page(limit, cursor)
    kept, nxt = page(rows, limit, lambda r: r.id)
    return LibraryPage(items=[_out(r) for r in kept], next_cursor=nxt)


@router.get("/org/library/{library_tag}", response_model=LibraryVersionFiles)
async def get_library_version(
    library_tag: str, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> LibraryVersionFiles:
    """One version with its files' text: read the code before pinning it."""
    row = await LibraryService(session, user.org_id).get(library_tag, files=True)
    files = dict(row.files or {})
    return LibraryVersionFiles(**_out(row, files=sorted(files)).model_dump(), contents=files)


@router.delete("/org/library/{library_tag}", status_code=204)
async def delete_library_version(
    library_tag: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Remove a version from the library (one published by mistake). Projects that pinned it keep their copy and run
    as before; they can no longer pin it again."""
    row = await LibraryService(session, user.org_id).get(library_tag)
    note(request, library=row.tag, digest=row.digest)
    await LibraryService(session, user.org_id).remove(library_tag)
    return Response(status_code=204)


# ------------------------------------------------------------------------------------------- a project's ----
class LibraryPublishIn(BaseModel):
    tag: str = Field(min_length=1, max_length=63, description="the new version's tag, e.g. v3 or 2.1.0 (used once)")
    message: str = Field("", max_length=2000, description="what changed, shown with the version")
    base: str | None = Field(
        "latest", max_length=63,
        description="start from this version's files ('latest': the newest version; null: from no files)",
    )  # fmt: skip
    paths: list[str] = Field(
        default_factory=list, max_length=library.MAX_FILES,
        description="files of this project's workspace to add or replace, by their path there (tools/, nodes/ or "
        "scripts/, or a workflow's own flows/<workflow>/tools/ …): they keep their path inside the library",
    )  # fmt: skip
    files: dict[str, str] = Field(
        default_factory=dict, description="library files to add or replace, by their path in the library (text)"
    )
    remove: list[str] = Field(
        default_factory=list, max_length=library.MAX_FILES, description="library files the new version leaves out"
    )


@router.post("/projects/{project_id}/library/versions", response_model=LibraryVersionOut, status_code=201)
async def publish_library_version(
    project_id: str,
    body: LibraryPublishIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
    ws: Workspace = Depends(project_workspace),
) -> LibraryVersionOut:
    """Publish a new version of the organisation library: the base version's files, with this project's `paths` and
    the `files` given added or replaced and `remove` left out. Library code imports the library (`org.…`) or its
    neighbours relatively, never a project's own code; a version is never changed after. Projects keep the version
    they pin until someone pins this one there."""
    svc = LibraryService(session, user.org_id)
    files: dict[str, str] = {}
    base = None
    if body.base == "latest":
        base = await svc.latest()
    elif body.base:
        base = await svc.get(body.base)
    if base is not None:
        files = dict((await svc.get(base.tag, files=True)).files or {})
    try:
        ours = await asyncio.to_thread(library.from_project, ws.root, body.paths)
        given = {library.check_path(k): v for k, v in body.files.items()}
        gone = {library.check_path(p) for p in body.remove}
    except WorkspaceError as exc:
        raise InvalidInput(str(exc)) from None
    except FileNotFoundError as exc:
        raise NotFound(f"file '{exc.args[0]}' not found") from None
    if missing := sorted(gone - set(files)):
        raise InvalidInput(f"the base version has no {', '.join(missing)} to leave out")
    files = {k: v for k, v in files.items() if k not in gone} | ours | given
    files = {k: v for k, v in files.items() if not _empty_init(k, v, files)}
    row = await svc.publish(
        body.tag, files, message=body.message, user_id=user.id,
        source={"project_id": project_id, "paths": list(body.paths), "base": base.tag if base else None},
    )  # fmt: skip
    note(request, library=row.tag, digest=row.digest, base=base.tag if base else None, files=len(row.files or {}))
    return _out(row, files=sorted(row.files or {}))


def _empty_init(path: str, text: str, files: dict[str, str]) -> bool:
    """A package's empty `__init__.py` left behind with no module beside it (the next check adds the needed ones)."""
    if not path.endswith("__init__.py") or text.strip():
        return False
    folder = path.removesuffix("__init__.py")
    return not any(p != path and p.startswith(folder) and p.endswith((".py", ".mjs")) for p in files)


class LibraryPinIn(BaseModel):
    tag: str | None = Field(description="the version to pin; null: pin none (the org/ copy is removed)")


class LibraryPinOut(BaseModel):
    tag: str | None = Field(description="the version this project pins (null: none)")
    digest: str | None = None
    blocks: list[LibraryBlock] = Field(default_factory=list, description="what the pinned version offers")
    latest: str | None = Field(default=None, description="the library's newest version")
    update_available: bool = Field(default=False, description="a newer version than the pinned one is in the library")
    available: bool = Field(
        default=True, description="the pinned version is still in the library (else: removed since)"
    )
    modified: bool = Field(default=False, description="the files under org/ are not the pinned version's any more")
    requirements: list[str] = Field(
        default_factory=list, description="Python packages the library's code needs (org/requirements.txt)"
    )
    missing_requirements: list[str] = Field(
        default_factory=list, description="of those, the ones the project's requirements.txt does not list"
    )


REQUIREMENT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]*")


def _names(path: Path) -> set[str]:
    from agentcanvas.workspace.bundle import _requirements

    return {
        m.group(0).lower().replace("_", "-").replace(".", "-")
        for line in _requirements(path)
        if (m := REQUIREMENT_NAME.match(line))
    }


def _copy(root: Path) -> dict[str, str]:
    """The library files in the workspace's `org/` (without block.yaml), as they are now."""
    base = root / LIBRARY_DIR
    out = {}
    for p in sorted(base.rglob("*")) if base.is_dir() else []:
        rel = p.relative_to(base)
        if p.is_file() and not any(part in HIDDEN for part in rel.parts) and rel.as_posix() != LIBRARY_FILE:
            out[rel.as_posix()] = p.read_text(errors="replace")
    return out


def _local_status(root: Path) -> LibraryPinOut:
    from agentcanvas.workspace.bundle import _requirements

    pin = library.pinned(root)
    if pin is None:
        return LibraryPinOut(tag=None)
    needs = _requirements(root / LIBRARY_DIR / "requirements.txt")
    have = _names(root / "requirements.txt")
    missing = [r for r in needs if (m := REQUIREMENT_NAME.match(r)) and m.group(0).lower().replace("_", "-").replace(
        ".", "-") not in have]  # fmt: skip
    blocks = []
    for b in pin.blocks:
        try:
            blocks.append(LibraryBlock.model_validate(b))
        except ValueError:
            continue
    return LibraryPinOut(
        tag=pin.tag, digest=pin.digest, blocks=blocks, modified=library.digest(_copy(root)) != pin.digest,
        requirements=needs, missing_requirements=missing,
    )  # fmt: skip


async def _status(session: AsyncSession, org_id: str, ws: Workspace) -> LibraryPinOut:
    out = await asyncio.to_thread(_local_status, ws.root)
    svc = LibraryService(session, org_id)
    latest = await svc.latest()
    out.latest = latest.tag if latest else None
    if out.tag is not None:
        try:
            mine = await svc.get(out.tag)
        except NotFound:
            out.available = False
        else:
            out.update_available = latest is not None and latest.id > mine.id
    return out


@router.get("/projects/{project_id}/library", response_model=LibraryPinOut)
async def get_library_pin(
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
    ws: Workspace = Depends(project_workspace),
) -> LibraryPinOut:
    """Which version of the organisation library this project pins, what it offers, and whether a newer one is out."""
    return await _status(session, user.org_id, ws)


@router.put("/projects/{project_id}/library", response_model=LibraryPinOut)
async def pin_library(
    body: LibraryPinIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
    ws: Workspace = Depends(project_workspace),
) -> LibraryPinOut:
    """Pin a version of the organisation library in this project: its files replace the workspace's `org/` folder as
    one commit (null: the folder goes). Workflows then use its blocks, tools and scripts; they keep this version's code
    until another one is pinned."""
    before, row = await pin_version(session, user.org_id, ws, body.tag)
    if row is None:
        note(request, library=None, was=before.tag if before else None)
    else:
        note(request, library=row.tag, digest=row.digest, was=before.tag if before else None)
    return await _status(session, user.org_id, ws)


async def pin_version(
    session: AsyncSession, org_id: str, ws: Workspace, tag: str | None
) -> tuple[library.Pin | None, LibraryVersion | None]:
    """Pin the organisation library's version `tag` in the workspace (None: no version, `org/` goes), as one commit;
    (the pin before, the version pinned). The pin route's and a manifest's (`library:` in agentcanvas.yaml)."""
    before = await asyncio.to_thread(library.pinned, ws.root)
    if tag is None:
        if before is not None or (ws.root / LIBRARY_DIR).is_dir():
            await _off_loop(ws, lambda: ws.replace_library(None, "organisation library: no version pinned"))
        return before, None
    row = await LibraryService(session, org_id).get(tag, files=True)
    copy = library.copy_files(row.tag, dict(row.files or {}), list((row.meta or {}).get("blocks") or []), row.message)
    await _off_loop(ws, lambda: ws.replace_library(copy, f"organisation library: pin {row.tag}"))
    return before, row
