"""/v1 packs and the gallery (COMP-10, `services/packs.py`): download a workflow as a pack, look inside a pack before
importing it, import it into a project (nothing runs; its code needs `accept_code`), and the gallery: the
organisation's own packs (admins add and remove them) and the public index the server names."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, attachment, current_user, get_session
from agentcanvas.api.v1.workflows import WorkflowOut, _out, create_with_kit, service
from agentcanvas.api.v1.workspace import workspace as project_workspace
from agentcanvas.connectors import own
from agentcanvas.db.models import GalleryItem
from agentcanvas.errors import Conflict, Forbidden, InvalidInput, NotFound, UpstreamError
from agentcanvas.ids import new_id
from agentcanvas.services import packs, template_kit, template_preview
from agentcanvas.services.workflows import WorkflowService
from agentcanvas.storage import blob
from agentcanvas.storage.rows import gallery_key

router = APIRouter(tags=["packs"])
MAX_ARCHIVE = (packs.MAX_PACK_BYTES * 4) // 3 + 8  # the largest pack, in base64
MAX_SHOWN = 100_000  # characters of a code file the preview shows


class PackSource(BaseModel):
    archive: str | None = Field(default=None, max_length=MAX_ARCHIVE, description="a pack file (.acpack), base64")
    gallery_id: str | None = Field(
        default=None,
        max_length=200,
        description="a gallery entry: gal_… (the organisation's) or public:… (the public index's)",
    )

    @model_validator(mode="after")
    def _one(self) -> PackSource:
        if (self.archive is None) == (self.gallery_id is None):
            raise ValueError("send either `archive` (a pack file, base64) or `gallery_id` (a gallery entry)")
        return self


class PackImportIn(PackSource):
    name: str | None = Field(default=None, min_length=1, max_length=200, description="default: the pack's name")
    accept_code: bool = Field(
        default=False, description="the pack's code was reviewed (`code` in the preview): needed when it brings any"
    )
    sha256: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
        description="the preview's sha256: refused (409) when the pack is another",
    )


class PackFileOut(BaseModel):
    path: str = Field(description="where it goes in the workspace ({{workflow_key}}: the new workflow's folder)")
    size: int
    code: bool = Field(description="Python code: review it before importing")
    exists: bool = Field(description="the project has a file there already: it is kept, the pack's is not imported")
    content: str | None = Field(default=None, description="the code itself, to review (cut at 100,000 characters)")


class PackPreview(BaseModel):
    name: str
    version: str
    author: str
    licence: str
    description: str
    category: str | None = None
    tags: list[str] = Field(default_factory=list)
    readme: str = ""
    sha256: str = Field(description="send it with the import, so the pack imported is the one reviewed")
    size: int
    needs: template_preview.TemplateNeeds
    steps: list[template_preview.TemplateStep] = Field(default_factory=list)
    kit: list[str] = Field(default_factory=list, description="what it adds beside the workflow")
    code: list[str] = Field(default_factory=list, description="the code it brings: importing needs accept_code")
    files: list[PackFileOut] = Field(default_factory=list)
    left_out: list[str] = Field(default_factory=list, description="what its author's export could not carry")
    has_screenshot: bool = False


class PackImported(WorkflowOut):
    report: list[str] = Field(default_factory=list, description="what to set up or check before running it")


class GalleryOut(BaseModel):
    items: list[packs.GalleryEntry]
    public: str | None = Field(default=None, description="the public gallery's host, when the server names one")
    public_error: str | None = Field(default=None, description="why the public gallery could not be read just now")


def _meta(
    name: str | None = Query(None, min_length=1, max_length=120, description="default: the workflow's name"),
    version: str = Query("1.0.0", pattern=packs.VERSION),
    author: str = Query("", max_length=120),
    licence: str = Query("", max_length=100, description="an SPDX identifier (MIT, Apache-2.0) or a few words"),
    description: str | None = Query(None, max_length=2000, description="default: the workflow's description"),
    category: str | None = Query(None, max_length=60),
    tags: list[str] = Query(default_factory=list, max_length=12),
) -> packs.PackMeta:
    return packs.PackMeta(
        name=name, version=version, author=author, licence=licence, description=description, category=category,
        tags=[t[:30] for t in tags if t.strip()],
    )  # fmt: skip


async def _pack_of(request: Request, session: AsyncSession, svc: WorkflowService, wf_id: str, meta: packs.PackMeta):
    from agentcanvas.registry import default_registry
    from agentcanvas.services.workflows import block_types

    view = await svc.get(wf_id)
    project_id = view.row.project_id
    doc = view.workflow.model_dump(mode="json")
    kit, left_out = await packs.records(session, wf_id)
    doc["metadata"] = {**(doc.get("metadata") or {}), **({template_kit.KIT: kit} if kit else {})}
    text = json.dumps(doc)  # its evaluators' code (scripts.x:check) is named in the kit
    registry = svc.registry(project_id) or default_registry()
    builtin = {m.type for m in default_registry().all()}
    impls = [m.impl for t in sorted(block_types(doc) - builtin) if (m := registry.get(t)) is not None and m.impl]
    ws = await project_workspace(project_id, request, session)
    files, more = await asyncio.to_thread(packs.workspace_files, ws.root, wf_id, "\n".join([text, *impls]))
    mine = await svc.own_connectors(view.workflow, project_id)
    left_out += [
        f"the connector '{m.title}' ({cid}), the organisation's own: make it in the importing organisation, with the "
        "same id (Settings > Connectors)"
        for cid, m in sorted(mine.manifests.items())
    ]
    with own.using(mine):
        return packs.build(meta, json.loads(packs.generalise_ir(text, wf_id)), files, more + left_out)


@router.get(
    "/workflows/{wf_id}/pack",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}, "description": "the pack file (.acpack)"}},
)
async def export_pack(
    wf_id: str,
    request: Request,
    meta: packs.PackMeta = Depends(_meta),
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
) -> Response:
    """The workflow as a pack: its draft, the workspace code and data files it uses, its dataset, evaluators, saved
    tests and schedules, what it needs and a README. Secret values never go in a pack."""
    raw = await _pack_of(request, session, svc, wf_id, meta)
    info = packs.read(raw).info
    return Response(raw, media_type=packs.MEDIA_TYPE, headers=attachment(packs.file_name(info.name, info.version)))


async def _source(request: Request, session: AsyncSession, user: CurrentUser, src: PackSource) -> bytes:
    if src.archive is not None:
        try:
            return base64.b64decode(src.archive, validate=True)
        except (binascii.Error, ValueError):
            raise InvalidInput("`archive` is not base64") from None
    gid = str(src.gallery_id)
    if gid.startswith(packs.PUBLIC):
        entry = next((e for e in await _public(request) if e.id == gid), None)
        if entry is None:
            raise NotFound(f"gallery entry '{gid}' not found")
        return await packs.fetch_public(entry, public_only=request.app.state.settings.edition == "hosted")
    if gid.startswith(packs.INCLUDED):
        entry = next((e for e in await _included(request) if e.id == gid), None)
        if entry is None:
            raise NotFound(f"gallery entry '{gid}' not found")
        return await asyncio.to_thread(packs.included_pack, entry)
    return await _bytes(await _item(session, user.org_id, gid, data=True))


async def _item(session: AsyncSession, org_id: str, item_id: str, *, data: bool = False) -> GalleryItem:
    """One of the organisation's gallery packs (another organisation's is as unknown as a missing one)."""
    q = select(GalleryItem).where(GalleryItem.id == item_id, GalleryItem.org_id == org_id)
    item = await session.scalar(q.options(undefer(GalleryItem.data)) if data else q)
    if item is None:
        raise NotFound(f"gallery entry '{item_id}' not found")
    return item


async def _bytes(item: GalleryItem) -> bytes:
    return await blob.read(blob.current(), item.blob_key, item.data, f"gallery entry '{item.id}'")


async def _public(request: Request) -> list[packs.GalleryEntry]:
    settings = request.app.state.settings
    if not settings.gallery_index_url:
        return []
    return await packs.public_entries(settings.gallery_index_url, public_only=settings.edition == "hosted")


async def _included(request: Request) -> tuple[packs.GalleryEntry, ...]:
    """The packs that come with the server; a server that names a public index shows that one instead."""
    return () if request.app.state.settings.gallery_index_url else await asyncio.to_thread(packs.included)


def _exists(root: Any, rel: str) -> bool:
    if "{{" in rel:  # the new workflow's own folder: never there yet
        return False
    try:
        path = (root / rel).resolve()
        return path.is_relative_to(root.resolve()) and path.exists()
    except (OSError, ValueError):
        return False


@router.post("/projects/{project_id}/packs/inspect", response_model=PackPreview)
async def inspect_pack(
    project_id: str,
    body: PackSource,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> PackPreview:
    """What a pack holds and needs, its code to review, and which of its files the project already has (those are
    kept); changes nothing."""
    pack = await asyncio.to_thread(packs.read, await _source(request, session, user, body))
    ws = await project_workspace(project_id, request, session)
    exists = await asyncio.to_thread(lambda: {p: _exists(ws.root, p) for p in pack.files})
    i = pack.info
    doc = pack.document("wf_pack")
    with own.using(await own.load(session, user.org_id, doc)):  # the importing organisation's, never the pack's
        needs = template_preview.needs(doc)
    return PackPreview(
        name=i.name, version=i.version, author=i.author, licence=i.licence, description=i.description,
        category=i.category, tags=i.tags, readme=pack.readme, sha256=pack.sha256, size=pack.size,
        needs=needs, steps=template_preview.steps(doc),
        kit=template_kit.summary(template_kit.Kit.model_validate({**pack.kit.model_dump(), "files": {}})),
        code=pack.code, left_out=i.left_out, has_screenshot=pack.screenshot is not None,
        files=[
            PackFileOut(
                path=p, size=len(t.encode()), code=p.endswith(".py"), exists=exists[p],
                content=t[:MAX_SHOWN] if p.endswith(".py") else None,
            )
            for p, t in sorted(pack.files.items())
        ],
    )  # fmt: skip


@router.post("/projects/{project_id}/packs/import", response_model=PackImported, status_code=201)
async def import_pack(
    project_id: str,
    body: PackImportIn,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> PackImported:
    """A new workflow from a pack, with what it brings: its workspace files (a file the project has already is kept),
    dataset, evaluators, saved tests and schedules (switched off). Nothing runs. A pack with code needs
    `accept_code` (and the permission to change the project's code)."""
    pack = await asyncio.to_thread(packs.read, await _source(request, session, user, body))
    if body.sha256 and body.sha256 != pack.sha256:
        raise Conflict("this is not the pack that was reviewed (its SHA-256 differs): look at it again")
    if pack.code and not body.accept_code:
        raise InvalidInput(
            "this pack brings code (" + "; ".join(pack.code[:5]) + "): review it, then import with accept_code"
        )
    if pack.files and "code.edit" not in (user.permissions or frozenset()):
        raise Forbidden("this pack brings workspace files: importing it needs the permission 'code.edit'")
    wf_id = new_id("wf")
    view, added = await create_with_kit(
        request, svc, project_id, body.name or pack.info.name, None, user, pack.document(wf_id),
        wf_id=wf_id, keep_models=True,
    )  # fmt: skip
    note(request, pack=pack.info.name, version=pack.info.version, sha256=pack.sha256, source=body.gallery_id or "file",
         files=added.files_written)  # fmt: skip
    mine = await own.load(session, user.org_id, pack.document(wf_id))
    with own.using(mine):
        needs = template_preview.needs(pack.document(wf_id))
    report = [f"Kept your own {p}; the pack's was not imported." for p in added.files_kept]
    report += [f"Set the secret {s} in Settings > Secrets." for s in needs.secrets]
    report += [f"Add the connection {c} in Settings > Mailboxes and webhooks." for c in needs.connections]
    report += [f"A business app it uses does not work here yet: {why}." for why in mine.why_not.values()]
    report += [f"It searches {k}: point it at one of yours." for k in needs.knowledge]
    report += [f"Not in the pack: {x}" for x in pack.info.left_out]
    report += [f"Not imported, your role may not manage evaluation: {x}." for x in added.left_out]
    if added.triggers:
        report.append("Its schedules are switched off: turn them on when it is ready.")
    response.headers["Location"] = f"/v1/workflows/{view.row.id}"
    out = _out(view, response)
    return PackImported(**out.model_dump(), report=report).model_copy(update={"kit": added})


# ------------------------------------------------------------------------------------------------------ gallery ----
def _entry(item: GalleryItem) -> packs.GalleryEntry:
    meta = item.meta or {}
    return packs.GalleryEntry(
        id=item.id, source="organisation", name=item.name, version=item.version,
        description=str(meta.get("description") or ""), author=str(meta.get("author") or ""),
        licence=str(meta.get("licence") or ""), category=meta.get("category"), tags=list(meta.get("tags") or []),
        needs=template_preview.TemplateNeeds.model_validate(meta.get("needs") or {}), code=list(meta.get("code") or []),
        size=item.size, sha256=item.sha256, created_at=item.created_at.isoformat() if item.created_at else None,
    )  # fmt: skip


@router.get("/gallery", response_model=GalleryOut)
async def list_gallery(
    request: Request, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> GalleryOut:
    """The organisation's own packs, then the ones that come with the server or, when it names a public gallery, that
    one's: a public gallery that cannot be read just now leaves the organisation's list as it is and says why."""
    q = select(GalleryItem).where(GalleryItem.org_id == user.org_id).order_by(GalleryItem.name, GalleryItem.created_at)
    items = [_entry(r) for r in (await session.scalars(q)).all()]
    url = request.app.state.settings.gallery_index_url
    items += await _included(request)
    out = GalleryOut(items=items, public=urlsplit(url).hostname if url else None)
    try:
        out.items += await _public(request)
    except (UpstreamError, InvalidInput) as exc:
        out.public_error = str(exc.args[0]) if exc.args else "the public gallery cannot be read"
    return out


@router.get(
    "/gallery/{gallery_item_id}/pack",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}, "description": "the pack file (.acpack)"}},
)
async def download_gallery_pack(
    gallery_item_id: str, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> Response:
    """One of the organisation's gallery packs, as the file it was added as."""
    item = await _item(session, user.org_id, gallery_item_id, data=True)
    raw = await _bytes(item)
    return Response(raw, media_type=packs.MEDIA_TYPE, headers=attachment(packs.file_name(item.name, item.version)))


class GalleryAddIn(BaseModel):
    archive: str | None = Field(
        default=None, max_length=MAX_ARCHIVE, description="a pack file, base64 (without workflow_id)"
    )
    meta: packs.PackMeta = Field(
        default_factory=packs.PackMeta, description="with workflow_id: what the pack says about itself"
    )


@router.post("/org/gallery", response_model=packs.GalleryEntry, status_code=201)
async def add_gallery_item(
    body: GalleryAddIn,
    request: Request,
    workflow_id: str | None = Query(None, description="make the pack from this workflow (else send `archive`)"),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> packs.GalleryEntry:
    """Add a pack to the organisation's gallery, made from one of its workflows or uploaded; everyone in the
    organisation may then import it. A name and version are added once (remove the old one to replace it)."""
    if (workflow_id is None) == (body.archive is None):
        raise InvalidInput("give either workflow_id (a pack is made from it) or `archive` (a pack file, base64)")
    if workflow_id is not None:
        svc = WorkflowService(session, request.app.state.settings, request.app.state.projects.registry)
        raw = await _pack_of(request, session, svc, workflow_id, body.meta)
    else:
        raw = await _source(request, session, user, PackSource(archive=body.archive))
    pack = await asyncio.to_thread(packs.read, raw)
    info = pack.info
    meta = info.model_dump(mode="json", exclude={"files"})
    meta["code"] = pack.code  # what is really in it, not what its pack.json says
    item_id = new_id("gal")
    store, key = blob.current(), None
    if store is not None:  # the bytes first: a row never names a blob that is not there (a lone blob is swept)
        key = gallery_key(user.org_id, item_id)
        await store.put(key, raw)
    item = GalleryItem(
        id=item_id, org_id=user.org_id, name=info.name, version=info.version, meta=meta, size=len(raw),
        sha256=pack.sha256, data=None if key else raw, blob_key=key, created_by=user.id,
    )  # fmt: skip
    session.add(item)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        await blob.delete_quietly(store, [key] if key else [])
        raise Conflict(
            f"the gallery has '{info.name}' {info.version} already: remove it first, or give another version"
        ) from None
    note(request, gallery_item_id=item_id, pack=info.name, version=info.version, sha256=pack.sha256,
         workflow_id=workflow_id, code=len(pack.code))  # fmt: skip
    await session.refresh(item)
    return _entry(item)


@router.delete("/org/gallery/{gallery_item_id}", status_code=204)
async def delete_gallery_item(
    gallery_item_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Remove a pack from the organisation's gallery (workflows made from it stay)."""
    item = await _item(session, user.org_id, gallery_item_id)
    key = item.blob_key
    note(request, pack=item.name, version=item.version)
    await session.delete(item)
    await session.commit()
    await blob.delete_quietly(blob.current(), [key] if key else [])
    return Response(status_code=204)
