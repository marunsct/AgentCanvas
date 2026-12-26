"""Knowledge sources (COMP-6): a knowledge base kept in step with a Google Drive folder or an S3 bucket.

A source (`knowledge_source`) names where its files are: a connector with a knowledge section (Google Drive: a folder
and the folders inside it), or `s3`, an S3-compatible bucket and a key prefix whose access keys are project secrets.
A sync lists everything the source holds now and compares it with the documents it added before, by each item's id
and revision (`external_id`, `external_rev`):

- a new file is fetched, read like an upload (`knowledge.extract`) and added;
- a file whose revision changed is fetched again: changed text replaces its document, the same text only notes the
  new revision (nothing is embedded again);
- a file the source no longer lists (deleted, moved out, in the bin) has its document removed;
- a file of a type the knowledge base cannot read is skipped; one over `knowledge_sync_max_mb` is not fetched and is
  listed as failed, as is one that cannot be read.

Each file is its own transaction, so a sync that stops half way (a crash, a restart) keeps what it did, and the next
sync picks up where it left off: what it already added has its revision. At most `MAX_SYNC_FILES` files are fetched
by one sync (embedding takes memory and time); the rest come with the next (`more`). A listing larger than
`MAX_LISTED` files, or deeper than `MAX_FOLDERS` folders, fails the sync without removing anything: a partial listing
must not read as deletions.

Connector sources always read with the organisation's service connection (Settings > Connectors), never a person's:
schedules run them, and what the knowledge base holds must not depend on who pressed Sync. S3 sources sign with the
keys in the project secrets they name (Signature Version 4, `storage/sigv4.py`; never the server's own AWS keys), and
connect through the pinned client (no cloud metadata address; public addresses only on the hosted edition).

A connector source may mirror permissions (COMP-8, `services/knowledge_acl.py`): each sync then also reads who may
read each of its files there and keeps it on the file's document, so a run finds only what the person it acts for may
open. A file whose permissions cannot be read is hidden until a sync can read them.

A sync is claimed by moving `claimed_at` forward in one conditional UPDATE, as the re-crawl claims a knowledge base:
across replicas one sync of a source runs at a time; a claim older than `LEASE` with no end (the server stopped) can
be taken again.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import connectors, observability
from agentcanvas.connectors.executor import pick
from agentcanvas.connectors.manifest import Knowledge
from agentcanvas.db.models import KnowledgeDocument, KnowledgeSource
from agentcanvas.db.repositories import ScopeRepo
from agentcanvas.errors import Conflict, DomainError, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.log import get_logger
from agentcanvas.services import knowledge_acl, offboarding
from agentcanvas.services.knowledge import SUFFIXES, EmbedderFactory, KnowledgeService, extract
from agentcanvas.storage import blob

log = get_logger(__name__)

S3 = "s3"  # the source kind that is no connector: an S3-compatible bucket
MAX_SOURCES = 10  # per knowledge base
MAX_LISTED = 5000  # files one source may list
MAX_FOLDERS = 200  # folders one connector source may follow
MAX_SYNC_FILES = 100  # files fetched by one sync; the rest come with the next
MAX_FAILED = 20  # failures kept in a sync's result
MAX_EVERY_HOURS = 24 * 90
LEASE = timedelta(hours=1)
# what a file's media type is read as, when its name has no suffix the knowledge base reads (a Google Doc's export)
TYPES = {
    "text/plain": ".txt", "text/markdown": ".md", "text/x-markdown": ".md", "text/csv": ".csv",
    "text/html": ".html", "application/pdf": ".pdf", "application/json": ".json",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
}  # fmt: skip
# Google's own formats, exported as text by the Drive connector (hooks/google_drive.py)
EXPORTED = {
    "application/vnd.google-apps.document", "application/vnd.google-apps.spreadsheet",
    "application/vnd.google-apps.presentation",
}  # fmt: skip
_SECRET = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class SecretRef(BaseModel):
    """`{"$secret": "NAME"}`: one of the project's secrets."""

    model_config = {"populate_by_name": True}
    secret: str = Field(alias="$secret", pattern=_SECRET.pattern)


class S3Config(BaseModel):
    """An S3-compatible bucket (AWS S3, MinIO, Cloudflare R2, Ceph...) and the key prefix to follow. The keys are
    project secrets, so they are kept encrypted like every other secret and never shown."""

    model_config = {"extra": "forbid"}
    bucket: str = Field(pattern=r"^[a-z0-9][a-z0-9.\-]{1,61}[a-z0-9]$")
    region: str = Field(default="us-east-1", pattern=r"^[a-z0-9\-]{2,30}$")
    prefix: str = Field(default="", max_length=500, description="only keys that start with this, e.g. handbook/")
    endpoint: str | None = Field(
        default=None, max_length=300, description="another S3-compatible service's address; AWS's by default"
    )
    path_style: bool = Field(default=False, description="<endpoint>/<bucket>/<key> addresses (MinIO, Ceph)")
    access_key_id: SecretRef
    secret_access_key: SecretRef

    @field_validator("prefix")
    @classmethod
    def _prefix(cls, v: str) -> str:
        if _CONTROL.search(v):
            raise ValueError("the prefix has control characters")
        return v.lstrip("/")

    @field_validator("endpoint")
    @classmethod
    def _endpoint(cls, v: str | None) -> str | None:
        if not v:
            return None
        url = httpx.URL(v)
        if url.scheme not in ("http", "https") or not url.host or url.userinfo or url.query or url.fragment:
            raise ValueError("the endpoint is an http(s) address, e.g. https://s3.example.com")
        return v.rstrip("/")


def s3_config(config: Any) -> S3Config:
    try:
        return S3Config.model_validate(config)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        raise InvalidInput(f"S3 source: {where}: {first['msg']}") from None


@dataclass
class Item:
    """One file a source holds now."""

    id: str
    rev: str
    title: str
    size: int | None = None
    mime: str | None = None
    url: str | None = None
    data: dict[str, Any] = field(default_factory=dict)  # what the connector listed, for its fetch


@dataclass
class Result:
    added: int = 0
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    skipped: int = 0
    failed: list[dict[str, str]] = field(default_factory=list)
    more: bool = False
    error: str | None = None

    def fail(self, name: str, why: Any) -> None:
        if len(self.failed) < MAX_FAILED:
            self.failed.append({"name": str(name)[:300], "error": str(why)[:300]})

    def summary(self, at: datetime) -> dict[str, Any]:
        return {
            "at": at.isoformat(timespec="seconds"), "added": self.added, "updated": self.updated,
            "removed": self.removed, "unchanged": self.unchanged, "skipped": self.skipped, "failed": self.failed,
            "more": self.more, "error": self.error,
        }  # fmt: skip


class ListingTooLarge(InvalidInput):
    pass


# ----------------------------------------------------------------------------------------------- listing ----
class _Bucket(blob.S3BlobStore):
    """The S3 client of the blob store (`storage/blob.py`), reading any object key a bucket lists, not only the keys
    the server makes."""

    async def object(self, key: str) -> bytes:
        if len(key) > 1024 or _CONTROL.search(key) or any(p in (".", "..") for p in key.split("/")):
            raise InvalidInput("an object key the knowledge base does not read")
        r = await self._send("GET", key)
        if r.status_code != 200:
            raise self._fail("GET", key, r)
        return r.content


def s3_transport(public_only: bool) -> httpx.AsyncBaseTransport:
    """The pinned transport an S3 source connects through: never a cloud metadata address, and on the hosted edition
    public addresses only (a bucket's address is the builder's to choose)."""
    from agentcanvas.adapters.langchain.pinned import no_metadata_transport, public_transport

    return public_transport() if public_only else no_metadata_transport()


class Lister:
    """What one source holds, and each file's bytes."""

    async def items(self) -> list[Item]:
        raise NotImplementedError

    async def fetch(self, item: Item, max_bytes: int) -> tuple[bytes, str]:
        raise NotImplementedError

    async def permissions(self, items: list[Item]) -> dict[str, list[str] | None]:
        """Who may read each item there (COMP-8): item id -> principals, or None when it could not be read."""
        raise InvalidInput("this source cannot say who may read its files")

    async def aclose(self) -> None:
        return None


class ConnectorLister(Lister):
    def __init__(self, connector_id: str, config: dict[str, Any], knowledge: Knowledge):
        self.connector_id, self.config, self.k = connector_id, config, knowledge

    async def items(self) -> list[Item]:
        folders = self.k.folders
        queue: list[dict[str, Any]] = [self.config]
        seen_folders: set[str] = set()
        if folders is not None and isinstance(self.config.get(folders.arg), str):
            seen_folders.add(self.config[folders.arg])
        found: dict[str, Item] = {}
        while queue:
            config = queue.pop(0)
            cursor: Any = None
            while True:
                page, cursor = await connectors.knowledge_list(self.connector_id, config, cursor, identity="service")
                for i in page:
                    if i["deleted"]:
                        continue
                    if folders is not None and pick(i["data"], folders.path) == folders.equals:
                        if i["id"] not in seen_folders:
                            seen_folders.add(i["id"])
                            if len(seen_folders) > MAX_FOLDERS:
                                raise ListingTooLarge(
                                    f"the folder holds more than {MAX_FOLDERS} folders: follow a smaller one"
                                )
                            queue.append({**self.config, folders.arg: i["id"]})
                        continue
                    found[i["id"]] = Item(
                        i["id"], i["rev"], str(i["title"] or i["id"]), i["size"], i["mime"],
                        i["url"] if isinstance(i["url"], str) else None, i,
                    )  # fmt: skip
                    if len(found) > MAX_LISTED:
                        raise ListingTooLarge(f"the source holds more than {MAX_LISTED} files: follow a smaller folder")
                if cursor is None:
                    break
        return list(found.values())

    async def fetch(self, item: Item, max_bytes: int) -> tuple[bytes, str]:
        data, content_type, _ = await connectors.fetch_item(
            self.connector_id, self.config, item.data, identity="service", max_bytes=max_bytes
        )
        return data, content_type

    async def permissions(self, items: list[Item]) -> dict[str, list[str] | None]:
        return await connectors.item_permissions(
            self.connector_id, self.config, [i.data for i in items], identity="service"
        )


class S3Lister(Lister):
    def __init__(self, config: S3Config, secrets: dict[str, str], transport: httpx.AsyncBaseTransport):
        key_id = secrets.get(config.access_key_id.secret)
        secret = secrets.get(config.secret_access_key.secret)
        if not key_id or not secret:
            missing = [r.secret for r in (config.access_key_id, config.secret_access_key) if not secrets.get(r.secret)]
            raise InvalidInput(f"S3 source: the project has no secret {', '.join(missing)}")
        self.config = config
        endpoint = config.endpoint or f"https://s3.{config.region}.amazonaws.com"
        creds = blob.CredentialChain(config.region, key_id, secret, environ={})  # never the server's own keys
        self.bucket = _Bucket(
            endpoint, config.bucket, config.region, "", creds, virtual_hosted=not config.path_style,
            transport=transport,
        )  # fmt: skip

    async def items(self) -> list[Item]:
        found: list[Item] = []
        try:
            async for info in self.bucket.list(self.config.prefix):
                if info.key.endswith("/"):  # a folder marker
                    continue
                found.append(Item(
                    info.key, f"{info.size}:{info.modified.isoformat()}", info.key.rsplit("/", 1)[-1] or info.key,
                    info.size, None, f"s3://{self.config.bucket}/{info.key}",
                ))  # fmt: skip
                if len(found) > MAX_LISTED:
                    raise ListingTooLarge(f"the prefix holds more than {MAX_LISTED} files: follow a longer prefix")
        except blob.BlobError as exc:
            raise InvalidInput(str(exc)) from None
        return found

    async def fetch(self, item: Item, max_bytes: int) -> tuple[bytes, str]:
        try:
            data = await self.bucket.object(item.id)
        except blob.BlobError as exc:
            raise InvalidInput(str(exc)) from None
        if len(data) > max_bytes:
            raise InvalidInput(f"larger than {max_bytes / 2**20:g} MB")
        return data, "application/octet-stream"

    async def aclose(self) -> None:
        await self.bucket.aclose()


def readable(item: Item) -> bool:
    """Whether the knowledge base can read this file, by its name or type (before fetching it)."""
    return Path(item.title).suffix.lower() in SUFFIXES or (item.mime or "") in TYPES or item.mime in EXPORTED


def file_name(item: Item, content_type: str) -> str:
    """The name the file is read by: its own, or with the suffix its type calls for (a Google Doc has none)."""
    if Path(item.title).suffix.lower() in SUFFIXES:
        return item.title
    kind = content_type.split(";")[0].strip().lower()
    return item.title + TYPES.get(kind, TYPES.get(item.mime or "", ".txt"))


def digest(text: str) -> str:
    return hashlib.sha256(text.replace("\x00", "").strip().encode()).hexdigest()


# ----------------------------------------------------------------------------------------------- service ----
class KnowledgeSync:
    def __init__(
        self,
        session: AsyncSession,
        knowledge: KnowledgeService,
        *,
        max_bytes: int = 20 * 2**20,
        transport: Callable[[], httpx.AsyncBaseTransport | None] = lambda: None,
        public_only: bool = False,
    ):
        self.s, self.kn, self.max_bytes = session, knowledge, max_bytes
        self.transport, self.public_only = transport, public_only

    # -------------------------------------------------------------------------------------------- sources ----
    async def sources(self, kb_id: str) -> list[tuple[KnowledgeSource, int]]:
        """(source, its documents) for each source of a knowledge base."""
        await self.kn.get(kb_id)
        counts = (
            select(KnowledgeDocument.source_id, func.count().label("n"))
            .where(KnowledgeDocument.kb_id == kb_id, KnowledgeDocument.source_id.is_not(None))
            .group_by(KnowledgeDocument.source_id)
            .subquery()
        )
        q = (
            select(KnowledgeSource, counts.c.n)
            .outerjoin(counts, counts.c.source_id == KnowledgeSource.id)
            .where(KnowledgeSource.kb_id == kb_id)
            .order_by(KnowledgeSource.created_at, KnowledgeSource.id)
        )
        return [(src, int(n or 0)) for src, n in (await self.s.execute(q)).all()]

    async def source(self, kb_id: str, source_id: str) -> KnowledgeSource:
        src = await self.s.get(KnowledgeSource, source_id)
        if src is None or src.kb_id != kb_id:
            raise NotFound(f"knowledge source '{source_id}' not found")
        return src

    async def documents(self, source_id: str) -> int:
        return int(await self.s.scalar(select(func.count()).where(KnowledgeDocument.source_id == source_id)) or 0)

    async def check(self, kb_id: str, connector: str, config: Any) -> dict[str, Any]:
        """The source's settings, checked: an S3 bucket's, or the connector's (switched on in the organisation, with
        a knowledge section)."""
        kb = await self.kn.get(kb_id)
        if connector == S3:
            cfg = s3_config(config)
            secrets = self.kn.secrets(kb.project_id)
            missing = [r.secret for r in (cfg.access_key_id, cfg.secret_access_key) if r.secret not in secrets]
            if missing:
                raise InvalidInput(f"the project has no secret {', '.join(missing)}: add it under Settings > Secrets")
            return cfg.model_dump(by_alias=True, exclude_none=True)
        org_id = await ScopeRepo(self.s).org_of("knowledge_base", kb_id)
        manifest, _ = await connectors.setup(org_id or "", connector)
        if manifest.knowledge is None:
            raise InvalidInput(f"{manifest.title} cannot be a knowledge source")
        return connectors.check_config(manifest, config if isinstance(config, dict) else {})

    async def can_mirror(self, kb_id: str, connector: str) -> None:
        """Refuse permission mirroring for a source that cannot say who may read its files (an S3 bucket, a connector
        without a permissions request)."""
        if connector == S3:
            raise InvalidInput("an S3 bucket has no per-file readers to mirror: leave mirror_permissions off")
        org_id = await ScopeRepo(self.s).org_of("knowledge_base", kb_id)
        manifest, _ = await connectors.setup(org_id or "", connector)
        if manifest.knowledge is None or manifest.knowledge.permissions is None:
            raise InvalidInput(f"{manifest.title} cannot say who may read its files: its permissions are not mirrored")

    async def create(
        self, kb_id: str, connector: str, config: Any, *, name: str = "", every_hours: int | None = None,
        user_id: str | None = None, mirror_permissions: bool = False, service_access: str = "everyone",
    ) -> KnowledgeSource:  # fmt: skip
        checked = await self.check(kb_id, connector, config)
        _hours(every_hours)
        _access(service_access)
        if mirror_permissions:
            await self.can_mirror(kb_id, connector)
        n = await self.s.scalar(select(func.count()).where(KnowledgeSource.kb_id == kb_id))
        if (n or 0) >= MAX_SOURCES:
            raise InvalidInput(f"a knowledge base follows at most {MAX_SOURCES} sources")
        src = KnowledgeSource(
            id=new_id("ksrc"), kb_id=kb_id, connector=connector, name=(name or _label(connector, checked))[:200],
            config=checked, every_hours=every_hours, created_by=user_id, mirror_permissions=mirror_permissions,
            service_access=service_access,
        )  # fmt: skip
        self.s.add(src)
        await self.s.commit()
        return src

    async def update(
        self, kb_id: str, source_id: str, *, name: str | None = None, config: Any = None,
        every_hours: int | None = None, set_every_hours: bool = False, mirror_permissions: bool | None = None,
        service_access: str | None = None,
    ) -> KnowledgeSource:  # fmt: skip
        """Rename, change how often it syncs, or follow another folder (the next sync then removes what the old one
        added and adds the new one's files). Switching permission mirroring on hides the source's documents from
        everyone until the next sync reads who may read them; switching it off shows them to everyone at once."""
        src = await self.source(kb_id, source_id)
        if mirror_permissions or service_access is not None:
            if mirror_permissions:
                await self.can_mirror(kb_id, src.connector)
            _access(service_access or src.service_access)
            src = await self.source(kb_id, source_id)
        mirror_was, access_was = src.mirror_permissions, src.service_access
        if mirror_permissions is not None:
            src.mirror_permissions = mirror_permissions
        if service_access is not None:
            src.service_access = service_access
        if config is not None:
            src.config = await self.check(kb_id, src.connector, config)
        if name is not None:
            src.name = name[:200] or _label(src.connector, src.config)
        if set_every_hours:
            _hours(every_hours)
            src.every_hours = every_hours
        src.updated_at = datetime.now(UTC)
        if (src.mirror_permissions, src.service_access) != (mirror_was, access_was):
            await self._relist(kb_id, src, mirror_was)
        await self.s.commit()
        return src

    async def _relist(self, kb_id: str, src: KnowledgeSource, mirrored: bool) -> None:
        """Bring the source's documents' access lists in line with its settings, at once: none when it mirrors no
        permissions; when it starts to, no one's but `service` (where allowed) until a sync reads them; when only
        `service_access` changed, `service` added or taken away. The knowledge base's version moves, so searches
        see it."""
        docs = (
            await self.s.execute(
                select(KnowledgeDocument.id, KnowledgeDocument.acl).where(KnowledgeDocument.source_id == src.id)
            )
        ).all()
        for doc_id, acl in docs:
            if not src.mirror_permissions:
                new = None
            elif not mirrored:
                new = knowledge_acl.with_service([], src.service_access)
            else:
                new = knowledge_acl.with_service(acl if isinstance(acl, list) else [], src.service_access)
            if new != acl:
                done = sql_update(KnowledgeDocument).where(KnowledgeDocument.id == doc_id).values(acl=new)
                await self.s.execute(done)
        await self.kn._touch(await self.kn.get(kb_id))

    async def delete(self, kb_id: str, source_id: str) -> int:
        """Stop following the source and remove the documents it added; how many were removed."""
        src = await self.source(kb_id, source_id)
        docs = list(
            (await self.s.scalars(select(KnowledgeDocument.id).where(KnowledgeDocument.source_id == src.id))).all()
        )
        for doc_id in docs:
            await self.kn.remove(kb_id, doc_id, synced=True)
        src = await self.source(kb_id, source_id)
        await self.s.delete(src)
        await self.s.commit()
        return len(docs)

    # ----------------------------------------------------------------------------------------------- claim ----
    async def claim(self, source_id: str, now: datetime, *, due: datetime | None = None) -> bool:
        """Take the source's next sync: none may be running (a claim with no end younger than `LEASE`), and with
        `due` its last one must have started before then (a schedule)."""
        free = or_(
            KnowledgeSource.claimed_at.is_(None),
            and_(KnowledgeSource.synced_at.is_not(None), KnowledgeSource.synced_at >= KnowledgeSource.claimed_at),
            KnowledgeSource.claimed_at < now - LEASE,
        )
        where = [KnowledgeSource.id == source_id, free]
        if due is not None:
            where.append(or_(KnowledgeSource.claimed_at.is_(None), KnowledgeSource.claimed_at < due))
        done = await self.s.execute(sql_update(KnowledgeSource).where(*where).values(claimed_at=now))
        await self.s.commit()
        return done.rowcount == 1  # type: ignore[attr-defined]

    async def run(self, kb_id: str, source_id: str, now: datetime | None = None) -> dict[str, Any]:
        """Sync now (Sync now, or a schedule that claimed it already through `sync`); 409 while one runs."""
        await self.source(kb_id, source_id)
        if not await self.claim(source_id, now or datetime.now(UTC)):
            raise Conflict("this source is being synced already; try again when it is done")
        return await self.sync(kb_id, source_id)

    # ------------------------------------------------------------------------------------------------ sync ----
    async def sync(self, kb_id: str, source_id: str) -> dict[str, Any]:
        """Sync a source already claimed; returns and stores what it did. A failure that stops the whole sync (the
        connection refused, the listing too large) is its `error`; nothing is removed then."""
        src = await self.source(kb_id, source_id)
        kb = await self.kn.get(kb_id)
        org_id = await ScopeRepo(self.s).org_of("knowledge_base", kb_id) or ""
        connector, config = src.connector, dict(src.config or {})
        from agentcanvas.adapters.langchain.pinned import RefusedAddress

        result = Result()
        lister: Lister | None = None
        try:
            with connectors.acting_as(org_id, None, service_ok=True, project_id=kb.project_id):
                if connector == S3:
                    transport = self.transport() or s3_transport(self.public_only)
                    lister = S3Lister(s3_config(config), self.kn.secrets(kb.project_id), transport)
                else:
                    manifest, _ = await connectors.setup(org_id, connector)
                    if manifest.knowledge is None:
                        raise InvalidInput(f"{manifest.title} cannot be a knowledge source")
                    lister = ConnectorLister(connector, config, manifest.knowledge)
                access = src.service_access if src.mirror_permissions else None
                await self._sync(kb_id, src.id, lister, result, access)
        except (
            DomainError,
            RefusedAddress,
        ) as exc:  # ConnectorError, a connection to make again, the listing too large
            await self.s.rollback()
            result.error = str(exc)[:500]
            log.warning("knowledge.sync_failed", kb=kb_id, source=source_id, error=result.error)
        finally:
            if lister is not None:
                await lister.aclose()
        at = datetime.now(UTC)
        summary = result.summary(at)
        await self.s.execute(
            sql_update(KnowledgeSource).where(KnowledgeSource.id == source_id).values(synced_at=at, last=summary)
        )
        await self.s.commit()
        return summary

    async def _sync(
        self, kb_id: str, source_id: str, lister: Lister, result: Result, access: str | None = None
    ) -> None:
        """`access`: the source's `service_access` when it mirrors permissions, else None."""
        items = await lister.items()
        listed = {i.id: i for i in items}
        rows = await self.s.execute(
            select(KnowledgeDocument.id, KnowledgeDocument.external_id, KnowledgeDocument.external_rev,
                   KnowledgeDocument.sha256, KnowledgeDocument.acl).where(KnowledgeDocument.source_id == source_id)
        )  # fmt: skip
        # plain values, not rows: a failed add rolls back, which expires every loaded row
        found = rows.all()
        have = {r.external_id: (r.id, r.external_rev, r.sha256) for r in found}
        acls_now = {r.external_id: r.acl for r in found}
        for ext, (doc_id, _, _) in have.items():  # gone from the source: removed here (cheap, so first)
            if ext not in listed:
                await self.kn.remove(kb_id, doc_id, synced=True)
                result.removed += 1
        todo: list[Item] = []
        for item in items:
            known = have.get(item.id)
            if known is not None and known[1] == item.rev:
                result.unchanged += 1
            elif not readable(item):
                result.skipped += 1
            elif item.size is not None and item.size > self.max_bytes:
                result.fail(item.title, f"larger than {self.max_bytes / 2**20:g} MB: not fetched")
            else:
                todo.append(item)
        todo.sort(key=lambda i: i.id in have)  # new files first, then changed ones
        if len(todo) > MAX_SYNC_FILES:
            todo, result.more = todo[:MAX_SYNC_FILES], True
        acls: dict[str, list[str]] = {}
        if access is not None:
            fetching = {i.id for i in todo}
            kept = [i for i in items if i.id in have or i.id in fetching]
            acls = await self._permissions(kb_id, lister, kept, have, acls_now, access, result)
        for item in todo:
            await self._one(kb_id, source_id, lister, item, have.get(item.id), result, acls.get(item.id))

    async def _permissions(
        self, kb_id: str, lister: Lister, items: list[Item], have: dict[str, tuple[str, str | None, str]],
        acls_now: dict[str, Any], access: str, result: Result,
    ) -> dict[str, list[str]]:  # fmt: skip
        """Read who may read each file there (COMP-8) and bring the documents already here in line; the lists for the
        files about to be fetched are returned. A file whose permissions cannot be read gets a list that names no
        one (but `service`, where allowed): hidden until a sync can read them."""
        found = await lister.permissions(items) if items else {}
        acls: dict[str, list[str]] = {}
        for item in items:
            got = found.get(item.id)
            if got is None:
                result.fail(item.title, "could not read who may open it there: hidden until a sync can")
            acls[item.id] = knowledge_acl.with_service(got or [], access)
        changed = False
        for ext, (doc_id, _, _) in have.items():
            if ext in acls and acls[ext] != acls_now.get(ext):
                await self.s.execute(
                    sql_update(KnowledgeDocument).where(KnowledgeDocument.id == doc_id).values(acl=acls[ext])
                )
                changed = True
        if changed:
            await self.kn._touch(await self.kn.get(kb_id))  # searches read the new lists at once
        return acls

    async def _one(
        self, kb_id: str, source_id: str, lister: Lister, item: Item, known: tuple[str, str | None, str] | None,
        result: Result, acl: list[str] | None = None,
    ) -> None:  # fmt: skip
        try:
            data, content_type = await lister.fetch(item, self.max_bytes)
            title, text = await asyncio.to_thread(extract, file_name(item, content_type), data)
        except (InvalidInput, connectors.ConnectorError) as exc:  # this file only; a refused connection stops all
            result.fail(item.title, exc)
            return
        try:
            if known is not None and known[2] == digest(text):  # a new revision with the same text
                doc = await self.kn.document(kb_id, known[0])
                doc.external_rev = item.rev
                await self.s.commit()
                result.unchanged += 1
                return
            doc = await self.kn.add(
                kb_id, title=title, text=text, kind="synced", name=item.title, url=item.url, commit=False,
                source_id=source_id, external_id=None if known else item.id, external_rev=item.rev, acl=acl,
            )  # fmt: skip
            if known is not None:  # replaces the old document in the same transaction
                old = await self.kn.document(kb_id, known[0])
                await self.kn._drop(old)
                await self.s.flush()
                doc.external_id = item.id
            await self.kn._touch(await self.kn.get(kb_id))
        except (InvalidInput, Conflict) as exc:
            await self.s.rollback()
            result.fail(item.title, exc)
            return
        if known is None:
            result.added += 1
        else:
            result.updated += 1


def _access(service_access: str) -> None:
    if service_access not in knowledge_acl.SERVICE_ACCESS:
        raise InvalidInput("service_access is everyone or all")


def _hours(every_hours: int | None) -> None:
    if every_hours is not None and not 1 <= every_hours <= MAX_EVERY_HOURS:
        raise InvalidInput(f"sync every 1 to {MAX_EVERY_HOURS} hours")


def _label(connector: str, config: dict[str, Any]) -> str:
    if connector == S3:
        return f"{config.get('bucket')}/{config.get('prefix') or ''}".rstrip("/")
    return ", ".join(f"{v}" for v in config.values() if isinstance(v, str)) or connector


# --------------------------------------------------------------------------------------------- the job ----
class SyncJob:
    """Syncs the sources whose `every_hours` passed since their last sync started, every `interval_s` seconds."""

    def __init__(
        self,
        db: Any,
        embedder: EmbedderFactory,
        secrets: Callable[[str], dict[str, str]],
        *,
        interval_s: float = 300.0,
        max_bytes: int = 20 * 2**20,
        transport: Callable[[], httpx.AsyncBaseTransport | None] = lambda: None,
        public_only: bool = False,
    ):
        self.db, self.embedder, self.secrets, self.interval_s = db, embedder, secrets, interval_s
        self.max_bytes, self.transport, self.public_only = max_bytes, transport, public_only
        self._task: asyncio.Task | None = None

    def service(self, s: AsyncSession) -> KnowledgeSync:
        kn = KnowledgeService(s, embedder=self.embedder, secrets=self.secrets)
        return KnowledgeSync(s, kn, max_bytes=self.max_bytes, transport=self.transport, public_only=self.public_only)

    def start(self) -> None:
        observability.job_started("knowledge_sync")
        self._task = asyncio.create_task(self._loop(), name="knowledge-sync")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round("knowledge_sync"):
                    await self.tick(datetime.now(UTC))
            except Exception:
                log.exception("knowledge.sync_tick_failed")
            await asyncio.sleep(self.interval_s)

    async def tick(self, now: datetime) -> list[str]:
        """Sync the sources due at `now`; returns their ids."""
        async with self.db.sessionmaker() as s:
            rows = (
                await s.execute(
                    select(KnowledgeSource.id, KnowledgeSource.kb_id, KnowledgeSource.every_hours).where(
                        KnowledgeSource.every_hours.is_not(None)
                    )
                )
            ).all()
        synced = []
        for source_id, kb_id, every in rows:
            if not every or every < 1:
                continue
            # one tick of slack: a sync at 09:00:10 is due again at the 09:00 tick a day later
            due = now - timedelta(hours=every) + timedelta(seconds=self.interval_s)
            async with self.db.sessionmaker() as s:
                org_id = await ScopeRepo(s).org_of("knowledge_base", kb_id)
                if org_id and await offboarding.closed(s, org_id) is not None:
                    continue  # nothing of a closed organisation runs: no fetching, no embedding spend
                svc = self.service(s)
                if not await svc.claim(source_id, now, due=due):
                    continue
                try:
                    summary = await svc.sync(kb_id, source_id)
                    log.info("knowledge.synced", kb=kb_id, source=source_id,
                             **{k: v for k, v in summary.items() if k not in ("failed", "at")})  # fmt: skip
                    synced.append(source_id)
                except Exception as exc:  # noqa: BLE001 - one source must not stop the others
                    await s.rollback()
                    log.warning("knowledge.sync_failed", kb=kb_id, source=source_id, error=str(exc))
        return synced
