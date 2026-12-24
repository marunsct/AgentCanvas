"""/v1 knowledge bases (S24 Knowledge Studio): documents a workflow searches with the Search knowledge block."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import KnowledgeBase, KnowledgeChunk, KnowledgeDocument
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.errors import Forbidden, InvalidInput
from agentcanvas.services import knowledge_acl, model_defaults
from agentcanvas.services.knowledge import (
    MAX_FILE_BYTES,
    Chunking,
    Embedding,
    KnowledgeService,
    builtin_only,
    knowledge_embedder,
)
from agentcanvas.services.knowledge_rerank import RerankSpec
from agentcanvas.services.knowledge_sync import MAX_EVERY_HOURS, S3, KnowledgeSync

router = APIRouter(tags=["knowledge"])
MAX_FILES = 20


def svc(request: Request, session: AsyncSession = Depends(get_session)) -> KnowledgeService:
    projects = getattr(request.app.state, "projects", None)
    embedder = knowledge_embedder(projects.adapter) if projects is not None else builtin_only
    secrets = projects.secrets if projects is not None else {}
    return KnowledgeService(session, embedder=embedder, secrets=lambda p: secrets.get(p, {}))


class KnowledgeBaseIn(BaseModel):
    name: str = Field(default="", max_length=64, description="lower-case letters, digits, '-', '_'")
    description: str = Field(default="", max_length=2000)
    embedding: Embedding | None = None
    chunking: Chunking | None = None
    sample: Literal["handbook"] | None = Field(default=None, description="load a sample knowledge base instead")


class KnowledgeBasePatch(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=2000)
    embedding: Embedding | None = None
    chunking: Chunking | None = None
    rerank: RerankSpec | None = Field(
        default=None, description="the reranker its searches use; null removes it (left out: unchanged)"
    )


class RecrawlIn(BaseModel):
    every_hours: int | None = Field(
        default=None, ge=1, le=24 * 90, description="fetch the web pages again this often; null turns it off"
    )


class RecrawlResult(BaseModel):
    at: datetime
    added: int
    updated: int
    removed: int
    unchanged: int
    failed: list[dict[str, str]] = Field(description="[{url, error}]: pages that could not be fetched or added")


class RecrawlOut(BaseModel):
    every_hours: int | None
    sitemaps: list[str]
    last: RecrawlResult | None


class KnowledgeDefaults(BaseModel):
    chunking: Chunking = Field(
        default_factory=Chunking, description="how new knowledge bases split their documents, unless they say"
    )


KEY = "knowledge_defaults"  # in the project's settings: {"chunking": {...}}


def project_chunking(project_settings: dict) -> Chunking | None:
    """The project's chunking for new knowledge bases, or None when it has set none (the built-in one applies)."""
    raw = (project_settings.get(KEY) or {}).get("chunking")
    return Chunking.model_validate(raw) if isinstance(raw, dict) else None


class KnowledgeBaseOut(BaseModel):
    id: str
    project_id: str
    name: str
    description: str
    embedding: dict[str, Any]
    chunking: Chunking
    stale: bool = Field(description="settings changed since the documents were indexed: reindex")
    version: int
    recrawl: RecrawlOut
    rerank: RerankSpec | None = Field(None, description="the reranker its searches use (AIQ-07)")
    documents: int
    chunks: int
    created_at: datetime
    updated_at: datetime


class DocumentOut(BaseModel):
    id: str
    name: str
    source: str = Field(description="upload | url | text | synced")
    source_id: str | None = Field(None, description="the knowledge source a synced document came from")
    url: str | None
    chunks: int
    characters: int
    meta: dict[str, Any] | None = Field(None, description="what a search filter matches")
    created_at: datetime


class DocumentPatch(BaseModel):
    meta: dict[str, Any] | None = Field(
        description='what a Search knowledge step\'s filter matches: {"team": "sales", "tags": ["policy"]}; null clears'
    )


class Unanswered(BaseModel):
    query: str
    count: int = Field(description="runs that asked it")
    last_at: datetime
    run_id: str = Field(description="the latest run that asked it")


class ChunkOut(BaseModel):
    id: str
    ordinal: int
    text: str
    page: int | None
    heading: str | None


class UrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


class SitemapIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000, description="a sitemap.xml (or a sitemap index) on a public host")


class TextIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1)


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    mode: Literal["hybrid", "semantic", "keyword"] = "hybrid"
    top_k: int = Field(default=5, ge=1, le=50)
    min_score: float = Field(default=0.0, ge=0, le=1, description="0-1 in every mode (see the guide)")
    filter: dict[str, Any] | None = Field(
        default=None, description="only documents whose metadata matches: {field: value or [values]}"
    )
    rerank: bool = Field(default=True, description="with the knowledge base's reranker, when it has one")


class SearchResult(BaseModel):
    chunk_id: str
    doc_id: str | None
    title: str | None
    source: str | None
    text: str
    page: int | None
    heading: str | None
    score: float
    cite: int
    rerank_score: float | None = Field(None, description="a reranking service's relevance score, when it gave one")


class SearchOut(BaseModel):
    results: list[SearchResult]


def _recrawl(kb: KnowledgeBase) -> RecrawlOut:
    cfg = kb.recrawl if isinstance(kb.recrawl, dict) else {}
    last = cfg.get("last")
    return RecrawlOut(
        every_hours=cfg.get("every_hours"), sitemaps=list(cfg.get("sitemaps") or {}),
        last=RecrawlResult.model_validate(last) if last else None,
    )  # fmt: skip


def _out(kb: KnowledgeBase, documents: int, chunks: int) -> KnowledgeBaseOut:
    return KnowledgeBaseOut(
        id=kb.id, project_id=kb.project_id, name=kb.name, description=kb.description, embedding=kb.embedding,
        chunking=Chunking.model_validate(kb.chunking), stale=kb.stale, version=kb.version, recrawl=_recrawl(kb),
        rerank=RerankSpec.model_validate(kb.rerank) if isinstance(kb.rerank, dict) else None, documents=documents,
        chunks=chunks, created_at=kb.created_at, updated_at=kb.updated_at,
    )  # fmt: skip


async def _full(s: KnowledgeService, kb: KnowledgeBase) -> KnowledgeBaseOut:
    return _out(kb, *(await s.counts(kb.id)))


def _doc(d: KnowledgeDocument) -> DocumentOut:
    return DocumentOut(
        id=d.id, name=d.name, source=d.source, source_id=d.source_id, url=d.url, chunks=d.chunks,
        characters=len(d.content), meta=d.meta, created_at=d.created_at,
    )  # fmt: skip


@router.get("/projects/{project_id}/knowledge", response_model=list[KnowledgeBaseOut])
async def list_knowledge_bases(
    project_id: str, s: KnowledgeService = Depends(svc), pages: paging.Pager = paging.pager()
) -> list[KnowledgeBaseOut]:
    return [_out(kb, n, c) for kb, n, c in pages.window(await s.list(project_id), lambda x: x[0].id)]


async def _project_settings(s: KnowledgeService, project_id: str) -> dict:
    return (await ProjectRepo(s.s).require(project_id)).settings or {}


def _on_project_server(embedding: Embedding | None, project_settings: dict) -> Embedding | None:
    """An embedding model of the provider the project's model is on (an LM Studio embedding model beside an LM Studio
    chat model) is reached at the same address with the same key, unless it names its own."""
    default = project_settings.get("default_model") or {}
    if embedding is None or embedding.base_url or embedding.api_key:
        return embedding
    if embedding.model.partition(":")[0] != str(default.get("model", "")).partition(":")[0]:
        return embedding
    return embedding.model_copy(update={"base_url": default.get("base_url"), "api_key": default.get("api_key")})


@router.post("/projects/{project_id}/knowledge", response_model=KnowledgeBaseOut, status_code=201)
async def create_knowledge_base(
    project_id: str,
    body: KnowledgeBaseIn,
    request: Request,
    s: KnowledgeService = Depends(svc),
    user: CurrentUser = Depends(current_user),
) -> KnowledgeBaseOut:
    """A new, empty knowledge base, or with `sample` the sample one (its documents already added)."""
    if body.sample:
        kb = await s.sample(project_id, body.sample, user.id)
    else:
        embedding = body.embedding
        project_settings = await _project_settings(s, project_id)
        if embedding is None and (own := model_defaults.stored(project_settings).get("embedding")):
            embedding = Embedding(model=own)  # the project's embedding model (Settings > Models)
        embedding = _on_project_server(embedding, project_settings)
        kb = await s.create(
            project_id, body.name, description=body.description, embedding=embedding,
            chunking=body.chunking or project_chunking(project_settings), user_id=user.id,
        )  # fmt: skip
    note(request, knowledge_base=kb.name)
    return await _full(s, kb)


@router.get("/projects/{project_id}/knowledge-defaults", response_model=KnowledgeDefaults)
async def get_knowledge_defaults(project_id: str, s: KnowledgeService = Depends(svc)) -> KnowledgeDefaults:
    """What a new knowledge base uses when it names no chunking (Settings > Knowledge)."""
    return KnowledgeDefaults(chunking=project_chunking(await _project_settings(s, project_id)) or Chunking())


@router.put("/projects/{project_id}/knowledge-defaults", response_model=KnowledgeDefaults)
async def put_knowledge_defaults(
    project_id: str, body: KnowledgeDefaults, request: Request, s: KnowledgeService = Depends(svc)
) -> KnowledgeDefaults:
    """Set the chunking new knowledge bases start with. Existing ones keep theirs."""
    project = await ProjectRepo(s.s).require(project_id, lock=True)
    project.settings = {**(project.settings or {}), KEY: {"chunking": body.chunking.model_dump()}}
    await s.s.commit()
    note(request, target=f"project_id={project_id}", **body.chunking.model_dump())
    return body


@router.get("/knowledge/{kb_id}", response_model=KnowledgeBaseOut)
async def get_knowledge_base(kb_id: str, s: KnowledgeService = Depends(svc)) -> KnowledgeBaseOut:
    return await _full(s, await s.get(kb_id))


@router.patch("/knowledge/{kb_id}", response_model=KnowledgeBaseOut)
async def update_knowledge_base(
    kb_id: str, body: KnowledgeBasePatch, s: KnowledgeService = Depends(svc)
) -> KnowledgeBaseOut:
    """A new embedding model or chunking marks the knowledge base stale until it is reindexed."""
    embedding = body.embedding
    if embedding is not None:
        embedding = _on_project_server(embedding, await _project_settings(s, (await s.get(kb_id)).project_id))
    kb = await s.update(
        kb_id, name=body.name, description=body.description, embedding=embedding, chunking=body.chunking,
        rerank=body.rerank if "rerank" in body.model_fields_set else False,
    )  # fmt: skip
    return await _full(s, kb)


@router.delete("/knowledge/{kb_id}", status_code=204)
async def delete_knowledge_base(kb_id: str, s: KnowledgeService = Depends(svc)) -> Response:
    await s.delete(kb_id)
    return Response(status_code=204)


@router.post("/knowledge/{kb_id}/reindex", response_model=KnowledgeBaseOut)
async def reindex_knowledge_base(kb_id: str, s: KnowledgeService = Depends(svc)) -> KnowledgeBaseOut:
    """Chunk and embed every document again with the knowledge base's current settings."""
    return await _full(s, await s.reindex(kb_id))


@router.get("/knowledge/{kb_id}/documents", response_model=list[DocumentOut])
async def list_documents(
    kb_id: str, s: KnowledgeService = Depends(svc), pages: paging.Pager = paging.pager()
) -> list[DocumentOut]:
    await s.get(kb_id)
    q = select(KnowledgeDocument).where(KnowledgeDocument.kb_id == kb_id)
    return [_doc(d) for d, _ in await pages.read(s.s, q, KnowledgeDocument.id, KnowledgeDocument.created_at)]


@router.post("/knowledge/{kb_id}/documents", response_model=list[DocumentOut], status_code=201)
async def upload_documents(
    kb_id: str,
    request: Request,
    files: Annotated[list[UploadFile], File(description="PDF, Word, HTML, Markdown, text, CSV or JSON files")],
    s: KnowledgeService = Depends(svc),
    user: CurrentUser = Depends(current_user),
) -> list[DocumentOut]:
    """Upload files (multipart field `files`, up to 20 at a time, 20 MB each), in one transaction: a file that
    cannot be read or added (unreadable, the same text twice, too many chunks) adds none of them."""
    if len(files) > MAX_FILES:
        raise InvalidInput(f"upload at most {MAX_FILES} files at a time")
    await s.get(kb_id)
    read: list[tuple[str, bytes]] = []
    for f in files:
        data = await f.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise InvalidInput(f"'{f.filename}' is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB")
        read.append((f.filename or "document.txt", data))
    added = await s.add_files(kb_id, read, user.id)
    note(request, documents=[d.name for d in added])
    return [_doc(d) for d in added]


@router.post("/knowledge/{kb_id}/documents/url", response_model=DocumentOut, status_code=201)
async def add_url(
    kb_id: str,
    body: UrlIn,
    request: Request,
    s: KnowledgeService = Depends(svc),
    user: CurrentUser = Depends(current_user),
) -> DocumentOut:
    """Add a public web page or document by its address (private and internal addresses are refused)."""
    doc = await s.add_url(kb_id, body.url, user.id, transport=getattr(request.app.state, "knowledge_transport", None))
    note(request, url=doc.url)
    return _doc(doc)


@router.post("/knowledge/{kb_id}/documents/sitemap", response_model=RecrawlResult, status_code=201)
async def add_sitemap(
    kb_id: str,
    body: SitemapIn,
    request: Request,
    s: KnowledgeService = Depends(svc),
    user: CurrentUser = Depends(current_user),
) -> RecrawlResult:
    """Add every page of a sitemap (up to 500, on the sitemap's own host) and keep following it: a re-crawl adds
    its new pages and removes the ones that left it. Private and internal addresses are refused."""
    done = await s.add_sitemap(
        kb_id, body.url, user.id, transport=getattr(request.app.state, "knowledge_transport", None)
    )
    note(request, sitemap=body.url, added=done["added"])
    return RecrawlResult.model_validate(done)


@router.put("/knowledge/{kb_id}/recrawl", response_model=KnowledgeBaseOut)
async def set_recrawl(kb_id: str, body: RecrawlIn, s: KnowledgeService = Depends(svc)) -> KnowledgeBaseOut:
    """Fetch the knowledge base's web pages and sitemaps again every `every_hours` hours (null: never)."""
    return await _full(s, await s.set_recrawl(kb_id, body.every_hours))


@router.post("/knowledge/{kb_id}/recrawl", response_model=RecrawlResult)
async def recrawl_now(
    kb_id: str,
    request: Request,
    s: KnowledgeService = Depends(svc),
    user: CurrentUser = Depends(current_user),
) -> RecrawlResult:
    """Fetch the web pages and sitemaps now: changed pages are replaced, new sitemap pages added, gone ones removed."""
    done = await s.recrawl(kb_id, user.id, transport=getattr(request.app.state, "knowledge_transport", None))
    return RecrawlResult.model_validate(done)


@router.post("/knowledge/{kb_id}/documents/text", response_model=DocumentOut, status_code=201)
async def add_text(
    kb_id: str, body: TextIn, s: KnowledgeService = Depends(svc), user: CurrentUser = Depends(current_user)
) -> DocumentOut:
    return _doc(await s.add(kb_id, title=body.title, text=body.text, kind="text", user_id=user.id))


@router.delete("/knowledge/{kb_id}/documents/{doc_id}", status_code=204)
async def delete_document(kb_id: str, doc_id: str, s: KnowledgeService = Depends(svc)) -> Response:
    await s.remove(kb_id, doc_id)
    return Response(status_code=204)


@router.patch("/knowledge/{kb_id}/documents/{doc_id}", response_model=DocumentOut)
async def set_document_meta(
    kb_id: str, doc_id: str, body: DocumentPatch, request: Request, s: KnowledgeService = Depends(svc)
) -> DocumentOut:
    """Set a document's metadata: field names with text, numbers, true/false or lists of them, which a Search
    knowledge step's filter matches. Searches see it at once."""
    doc = await s.set_meta(kb_id, doc_id, body.meta)
    note(request, document=doc.name, fields=sorted(body.meta or {}))
    return _doc(doc)


@router.get("/knowledge/{kb_id}/unanswered", response_model=list[Unanswered])
async def list_unanswered(
    kb_id: str,
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=100, ge=1, le=500),
    s: KnowledgeService = Depends(svc),
) -> list[Unanswered]:
    """The questions runs searched this knowledge base for and found nothing (no passage above the step's minimum
    score), the most asked first: what to add. Test runs are left out."""
    return [Unanswered.model_validate(u) for u in await s.unanswered(kb_id, days=days, limit=limit)]


@router.delete("/knowledge/{kb_id}/unanswered", status_code=204)
async def clear_unanswered(kb_id: str, request: Request, s: KnowledgeService = Depends(svc)) -> Response:
    """Forget the unanswered questions (for example after adding the documents they asked for)."""
    note(request, cleared=await s.clear_unanswered(kb_id))
    return Response(status_code=204)


@router.get("/knowledge/{kb_id}/documents/{doc_id}/chunks", response_model=list[ChunkOut])
async def list_chunks(
    kb_id: str, doc_id: str, s: KnowledgeService = Depends(svc), pages: paging.Pager = paging.pager(200)
) -> list[ChunkOut]:
    """How the document was split (200 chunks at a time)."""
    await s.document(kb_id, doc_id)
    q = select(KnowledgeChunk).where(KnowledgeChunk.doc_id == doc_id)
    return [
        ChunkOut(id=c.id, ordinal=c.ordinal, text=c.text, page=c.page, heading=c.heading)
        for c, _ in await pages.read(s.s, q, KnowledgeChunk.id, KnowledgeChunk.ordinal)
    ]


@router.post("/knowledge/{kb_id}/search", response_model=SearchOut)
async def search_knowledge(
    kb_id: str,
    body: SearchIn,
    request: Request,
    s: KnowledgeService = Depends(svc),
    user: CurrentUser = Depends(current_user),
) -> SearchOut:
    """What a Search knowledge block with these settings would find in a run you start: of the documents synced with
    their permissions, only those you may open in the app (COMP-8)."""
    kb = await s.get(kb_id)
    state = request.app.state
    reader = await knowledge_acl.principals(s.s, user.org_id, user.id) if await s.mirrored(kb) else None
    found = await s.search(
        kb, body.query, mode=body.mode, top_k=body.top_k, min_score=body.min_score, filter=body.filter,
        rerank=body.rerank, complete=getattr(state, "rerank_complete", None),
        public_only=state.settings.edition == "hosted", transport=getattr(state, "rerank_transport", None),
        reader=reader,
    )  # fmt: skip
    return SearchOut(results=[SearchResult(chunk_id=r.pop("id"), **r) for r in found])


# ------------------------------------------------------------------------------------- knowledge sources ----
def sync_svc(request: Request, s: KnowledgeService = Depends(svc)) -> KnowledgeSync:
    settings = request.app.state.settings
    return KnowledgeSync(
        s.s, s, max_bytes=int(settings.knowledge_sync_max_mb * 2**20),
        transport=lambda: getattr(request.app.state, "knowledge_sync_transport", None),
        public_only=settings.edition == "hosted",
    )  # fmt: skip


class SourceIn(BaseModel):
    connector: str = Field(
        min_length=2, max_length=41, pattern=r"^[a-z][a-z0-9_]{1,40}$",
        description="google_drive or sharepoint (or another connector that is a knowledge source), or s3 for an "
        "S3-compatible bucket",
    )  # fmt: skip
    name: str = Field(default="", max_length=200, description="what the source is called here (the folder's name)")
    config: dict[str, Any] = Field(
        description='google_drive: {"folder_id"}; sharepoint: {"drive_id", "folder_id" (optional)}; '
        's3: {"bucket", "region", "prefix", "endpoint", "path_style", '
        '"access_key_id": {"$secret": NAME}, "secret_access_key": {"$secret": NAME}}'
    )
    every_hours: int | None = Field(
        default=None, ge=1, le=MAX_EVERY_HOURS, description="sync this often; null: by hand only"
    )
    mirror_permissions: bool = Field(
        default=False,
        description="runs a person started find only the files that person may open in the app (not for s3)",
    )
    service_access: Literal["everyone", "all"] = Field(
        default="everyone",
        description="with mirror_permissions, what runs no person started find: files everyone may read, or all",
    )


class SourcePatch(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    config: dict[str, Any] | None = Field(default=None, description="follow another folder or bucket prefix")
    every_hours: int | None = Field(default=None, ge=1, le=MAX_EVERY_HOURS, description="null: by hand only")
    mirror_permissions: bool | None = Field(
        default=None, description="on: its documents are hidden until the next sync reads who may open them"
    )
    service_access: Literal["everyone", "all"] | None = Field(default=None)


class SyncResult(BaseModel):
    at: datetime
    added: int
    updated: int
    removed: int
    unchanged: int
    skipped: int = Field(description="files of a type the knowledge base cannot read")
    failed: list[dict[str, str]] = Field(description="[{name, error}]: files that could not be fetched or read")
    more: bool = Field(description="more files changed than one sync fetches: the next sync goes on")
    error: str | None = Field(description="why the sync stopped (nothing was removed then)")


class SourceOut(BaseModel):
    id: str
    kb_id: str
    connector: str
    name: str
    config: dict[str, Any]
    every_hours: int | None
    mirror_permissions: bool = Field(description="searches find only what the person a run acts for may open there")
    service_access: str = Field(description="what runs no person started find: everyone (files) or all")
    documents: int
    running: bool = Field(description="a sync started and has not ended")
    last: SyncResult | None
    synced_at: datetime | None
    created_at: datetime


def _source(src: Any, documents: int) -> SourceOut:
    running = src.claimed_at is not None and (src.synced_at is None or src.synced_at < src.claimed_at)
    return SourceOut(
        id=src.id, kb_id=src.kb_id, connector=src.connector, name=src.name, config=src.config or {},
        every_hours=src.every_hours, mirror_permissions=bool(src.mirror_permissions),
        service_access=src.service_access or "everyone", documents=documents, running=running,
        last=SyncResult.model_validate(src.last) if src.last else None, synced_at=src.synced_at,
        created_at=src.created_at,
    )  # fmt: skip


def _may_follow(user: CurrentUser, connector: str) -> None:
    """A connector source reads with the organisation's service connection, which only admins use by hand; an S3
    source signs with the project's own secrets."""
    if connector != S3 and user.org_role != "admin":
        raise Forbidden(
            "a source in an app reads with the organisation's service connection: an admin adds it or changes it"
        )


@router.get("/knowledge/{kb_id}/sources", response_model=list[SourceOut])
async def list_knowledge_sources(
    kb_id: str, sync: KnowledgeSync = Depends(sync_svc), pages: paging.Pager = paging.pager()
) -> list[SourceOut]:
    """The folders and buckets the knowledge base keeps in step with."""
    return [_source(src, n) for src, n in pages.window(await sync.sources(kb_id), lambda x: x[0].id)]


@router.post("/knowledge/{kb_id}/sources", response_model=SourceOut, status_code=201)
async def create_knowledge_source(
    kb_id: str,
    body: SourceIn,
    request: Request,
    sync: KnowledgeSync = Depends(sync_svc),
    user: CurrentUser = Depends(current_user),
) -> SourceOut:
    """Follow a Google Drive folder (and the folders in it) or an S3 bucket prefix. Nothing is fetched until it
    syncs: Sync now, or every `every_hours` hours."""
    _may_follow(user, body.connector)
    src = await sync.create(
        kb_id, body.connector, body.config, name=body.name, every_hours=body.every_hours, user_id=user.id,
        mirror_permissions=body.mirror_permissions, service_access=body.service_access,
    )  # fmt: skip
    note(request, target=f"kb_id={kb_id}", source=src.id, connector=src.connector,
         mirror_permissions=src.mirror_permissions, service_access=src.service_access)  # fmt: skip
    return _source(src, 0)


@router.patch("/knowledge/{kb_id}/sources/{source_id}", response_model=SourceOut)
async def update_knowledge_source(
    kb_id: str,
    source_id: str,
    body: SourcePatch,
    request: Request,
    sync: KnowledgeSync = Depends(sync_svc),
    user: CurrentUser = Depends(current_user),
) -> SourceOut:
    """Rename the source, change how often it syncs, or (admins, for an app) follow another folder or change whether
    it mirrors permissions (switched on, its documents are hidden until the next sync reads who may open them)."""
    src = await sync.source(kb_id, source_id)
    access = body.mirror_permissions is not None or body.service_access is not None
    if body.config is not None or access:
        _may_follow(user, src.connector)
    src = await sync.update(
        kb_id, source_id, name=body.name, config=body.config, every_hours=body.every_hours,
        set_every_hours="every_hours" in body.model_fields_set, mirror_permissions=body.mirror_permissions,
        service_access=body.service_access,
    )  # fmt: skip
    extra = {"mirror_permissions": src.mirror_permissions, "service_access": src.service_access} if access else {}
    note(request, target=f"kb_id={kb_id}", source=source_id, config_changed=body.config is not None, **extra)
    return _source(src, await sync.documents(source_id))


@router.delete("/knowledge/{kb_id}/sources/{source_id}", status_code=204)
async def delete_knowledge_source(
    kb_id: str, source_id: str, request: Request, sync: KnowledgeSync = Depends(sync_svc)
) -> Response:
    """Stop following the source; the documents it added are removed."""
    removed = await sync.delete(kb_id, source_id)
    note(request, target=f"kb_id={kb_id}", source=source_id, removed=removed)
    return Response(status_code=204)


@router.post("/knowledge/{kb_id}/sources/{source_id}/sync", response_model=SyncResult)
async def sync_knowledge_source(kb_id: str, source_id: str, sync: KnowledgeSync = Depends(sync_svc)) -> SyncResult:
    """Sync now: new and changed files are fetched and indexed (up to 100 at a time), deleted ones removed. 409 while
    another sync of the source runs."""
    return SyncResult.model_validate(await sync.run(kb_id, source_id))
