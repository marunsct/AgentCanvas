"""Projects as code (DEV-5), the project's own things around its workflows: its connections (names and settings,
never a password, key or webhook address), its knowledge bases with the sources they follow (settings, never the
documents), its tables (names and columns, never a row), its default model (never its key) and its workspace's code.
`services/manifest.py` holds the rest and the plan and apply they take part in.

A manifest that says nothing about one of them leaves it alone: files made before these kinds existed plan and apply as
they did. What apply will not do, it says in the plan (`skipped`): send a kept password to another host, delete a
connection, a knowledge base or a table (what they hold is not in the files), or follow an app's
folder for someone who is not an admin of the organisation.

Code names its workflow by the folder in the manifest: a workflow's own code is `flows/<its id>/` in the workspace, and
another project gives the workflow another id, so a manifest says `workspace/flows/wf_<folder>/` and
`flows.wf_<folder>.` (`portable`), and apply puts the project's own names back (`local`). A workflow's id in code (an
event handler that starts it) is `{{workflow_id:<folder>}}` there."""

from __future__ import annotations

import asyncio
import re
from difflib import SequenceMatcher
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from agentcanvas import connectors
from agentcanvas.db.models import Connection, DataTable, KnowledgeBase, KnowledgeSource, Project
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.errors import DomainError, InvalidInput
from agentcanvas.ids import new_id
from agentcanvas.services import actions
from agentcanvas.services import manifest as m
from agentcanvas.services.manifest import ROOT, Ctx, Files, Item, Kind, canon, short
from agentcanvas.workspace.store import LIBRARY_DIR, MAX_FILE_BYTES, SCAFFOLD, TEXT_SUFFIXES

CONNECTIONS = "Settings > Mailboxes and webhooks"


# ---- connections: names and settings, in agentcanvas.yaml
class ConnectionSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str
    config: dict[str, Any] = Field(default_factory=dict)


def _hosts(kind: str, config: dict[str, Any]) -> set[str]:
    """Where a connection's secret is sent, by its settings (a webhook's address is itself the secret)."""
    if kind == "http_auth":
        return {str(h) for h in config.get("hosts") or []}
    return {str(config["host"]).lower()} if config.get("host") else set()


class ConnectionKind(Kind):
    """`connections: {Support mailbox: {kind: imap, config: {...}}}`, or by environment (`"*"`, `prod`) like a
    variable. A manifest without the key leaves the project's connections alone."""

    key, permission, order, in_workflow = "connection", "connections.manage", 8, False

    def managed(self, files: Files) -> bool:
        root = m.load_yaml(files, ROOT, {})
        return isinstance(root, dict) and "connections" in root

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        q = select(Connection).where(
            Connection.project_id == ctx.project_id, Connection.kind.in_(list(actions.KINDS))
        )  # fmt: skip
        out = {}
        for row in (await ctx.session.scalars(q)).all():
            config = {k: v for k, v in (row.config or {}).items() if row.kind not in actions.URL_KINDS or k != "host"}
            out[m.env_name(row.name, m.env_key(row.environment))] = {"kind": row.kind, "config": canon(config)}
        return out

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        given = m._mapping(root.get("connections") or {}, ROOT, "connections: NAME: kind and config")
        for name, value in given.items():
            if not actions.NAME.match(str(name)):
                raise InvalidInput(f"{ROOT}: '{name}' is not a connection's name (letters, digits, spaces, - _ .)")
            by_env = m._mapping(value, ROOT, f"for the connection '{name}': kind and config")
            if isinstance(by_env.get("kind"), str):
                by_env = {m.EVERY: by_env}
            for env, spec in by_env.items():
                if env != m.EVERY and not m.ENV.match(str(env)):
                    raise InvalidInput(f"{ROOT}: connection '{name}': '{env}' is not an environment ('*': every)")
                if isinstance(spec, dict) and "secret" in spec:
                    raise InvalidInput(f"{ROOT}: connection '{name}': a manifest holds no secret", file=ROOT)
                c = m._checked(ConnectionSpec, spec, f"{ROOT} connection '{name}'")
                assert isinstance(c, ConnectionSpec)
                try:
                    config, _ = actions.check_connection(c.kind, c.config, {})
                except InvalidInput as exc:
                    raise InvalidInput(f"{ROOT}: connection '{name}': {exc.detail}", file=ROOT) from None
                out[m.env_name(str(name), str(env))] = {"kind": c.kind, "config": canon(config)}
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        by: dict[str, dict[str, Any]] = {}
        for item_name, spec in specs.items():
            name, env = m.name_env(item_name)
            by.setdefault(name, {})[env] = spec
        if by:
            root["connections"] = {n: (v[m.EVERY] if list(v) == [m.EVERY] else canon(v)) for n, v in sorted(by.items())}

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        env = m.name_env(item.name)[1]
        if item.action == "delete":
            return f"kept: a connection holds a secret the files do not: delete it in {CONNECTIONS}"
        if env != m.EVERY and ctx.environments and env not in ctx.environments:
            return f"'{env}' is not one of the organisation's environments: an admin adds it in Settings > Organisation"
        spec = item.after
        if item.action == "create":
            if need := actions.missing_secret(spec["kind"], spec["config"], {}):
                item.note = f"needs secret: enter {need} in {CONNECTIONS}"
            return None
        if item.before["kind"] != spec["kind"]:
            return f"another kind of connection: delete '{item.name}' in {CONNECTIONS} first, then apply again"
        row = await self._row(ctx, item.name)
        moved = _hosts(spec["kind"], spec["config"]) - _hosts(spec["kind"], item.before["config"])
        if row is not None and row.secret_enc and moved:
            return (f"its secret was not entered for {', '.join(sorted(moved))}: change the host in {CONNECTIONS} and "
                    "enter the secret again")  # fmt: skip
        return None

    async def environments(self, ctx: Ctx, item: Item) -> list[str | None]:
        return [m.env_of(m.name_env(item.name)[1])]

    async def _row(self, ctx: Ctx, item_name: str) -> Connection | None:
        name, env = m.name_env(item_name)
        at = m.env_of(env)
        return await ctx.session.scalar(
            select(Connection).where(
                Connection.project_id == ctx.project_id, Connection.name == name,
                Connection.environment.is_(None) if at is None else Connection.environment == at,
            )
        )  # fmt: skip

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        assert ctx.hooks is not None
        name, env = m.name_env(item.name)
        kind, config = item.after["kind"], item.after["config"]
        row = await self._row(ctx, item.name)
        if row is None:
            config, _ = actions.check_connection(kind, config, {})
            ctx.session.add(Connection(
                id=new_id("acn"), project_id=ctx.project_id, environment=m.env_of(env), kind=kind, name=name,
                config=config, status="untested", created_by=ctx.user_id,
            ))  # fmt: skip
        else:
            secret = await actions.decrypt(ctx.session, ctx.hooks.keyring, ctx.org_id, row)
            row.config, _ = actions.check_connection(kind, config, secret)
            row.status, row.status_detail = "untested", None
        await ctx.session.commit()
        return None


# ---- knowledge bases: their settings, one file each, and the sources they follow
KNOWLEDGE_FILE = re.compile(r"^knowledge/([^/]+)\.yaml$")


class SourceSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    connector: str = Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")
    config: dict[str, Any] = Field(default_factory=dict)
    every_hours: int | None = None
    mirror_permissions: bool = False
    service_access: str = Field("everyone", pattern="^(everyone|all)$")


class KnowledgeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field("", max_length=2000)
    embedding: dict[str, Any] = Field(default_factory=dict)
    chunking: dict[str, Any] = Field(default_factory=dict)
    rerank: dict[str, Any] | None = None
    recrawl_hours: int | None = None
    sitemaps: list[str] = Field(default_factory=list, max_length=100)
    sources: list[dict[str, Any]] = Field(default_factory=list)


def _secret_ref(value: Any, where: str) -> None:
    if value is not None and (not isinstance(value, dict) or set(value) != {"$secret"}):
        raise InvalidInput(f"{where}: api_key names a project secret ({{$secret: NAME}}), never a key itself")


async def _missing(ctx: Ctx, *refs: Any) -> list[str]:
    """The project secrets `{"$secret": NAME}` values name that the project does not have."""
    names = {str(r["$secret"]) for r in refs if isinstance(r, dict) and r.get("$secret")}
    return sorted(names - {n for n, env in await m._secret_names(ctx) if env == m.EVERY}) if names else []


def _needs(names: list[str]) -> str:
    return f"needs secret {', '.join(names)}: set it in Settings > Secrets, then apply again"


class KnowledgeKind(Kind):
    """`knowledge/<name>.yaml`: how a knowledge base embeds, chunks, reranks and re-crawls. A manifest without the
    folder leaves the project's knowledge bases alone; one applied to another project makes them empty."""

    key, permission, order, in_workflow = "knowledge_base", "knowledge.manage", 13, False
    paths = (KNOWLEDGE_FILE.pattern,)

    def managed(self, files: Files) -> bool:
        return any(KNOWLEDGE_FILE.match(p) for p in files)

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        q = select(KnowledgeBase).where(KnowledgeBase.project_id == ctx.project_id)
        out = {}
        for kb in (await ctx.session.scalars(q)).all():
            crawl = kb.recrawl or {}
            out[kb.name] = {
                "description": kb.description or "", "embedding": _refs_only(kb.embedding), "chunking": kb.chunking,
                "rerank": _refs_only(kb.rerank) if kb.rerank else None, "recrawl_hours": crawl.get("every_hours"),
                "sitemaps": sorted(crawl.get("sitemaps") or {}),
            }  # fmt: skip
        return canon(out)

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        from agentcanvas.services.knowledge import MAX_RECRAWL_HOURS, Chunking, Embedding
        from agentcanvas.services.knowledge_rerank import RerankSpec

        out = {}
        for path, name, spec in _knowledge_files(files):
            _secret_ref(spec.embedding.get("api_key"), path)
            _secret_ref((spec.rerank or {}).get("api_key"), path)
            hours = spec.recrawl_hours
            if hours is not None and not 1 <= hours <= MAX_RECRAWL_HOURS:
                raise InvalidInput(f"{path}: recrawl_hours is 1 to {MAX_RECRAWL_HOURS}", file=path)
            for url in spec.sitemaps:
                if not re.match(r"^https?://[^\s/]+", url) or len(url) > 2000:
                    raise InvalidInput(f"{path}: '{url[:100]}' is not a sitemap's address", file=path)
            rerank = m._checked(RerankSpec, spec.rerank, f"{path} rerank") if spec.rerank is not None else None
            out[name] = {
                "description": spec.description,
                "embedding": m._checked(Embedding, spec.embedding, f"{path} embedding").model_dump(exclude_none=True),
                "chunking": m._checked(Chunking, spec.chunking, f"{path} chunking").model_dump(),
                "rerank": rerank.model_dump(exclude_none=True) if rerank is not None else None,
                "recrawl_hours": hours,
                "sitemaps": sorted(set(spec.sitemaps)),
            }
        return canon(out)

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        for name, spec in specs.items():
            files[f"knowledge/{name}.yaml"] = m.dump_yaml({k: v for k, v in spec.items() if v not in (None, "", [])})

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        if item.action == "delete":
            return "kept: a knowledge base holds documents the files do not: delete it on the Knowledge page"
        spec = item.after
        refs = [(spec["embedding"] or {}).get("api_key"), (spec["rerank"] or {}).get("api_key")]
        if missing := await _missing(ctx, *refs):
            return _needs(missing)
        if ctx.hooks is not None and ctx.hooks.knowledge is not None and (
            item.before is None or item.before["embedding"] != spec["embedding"]
        ):  # fmt: skip
            try:
                ctx.hooks.knowledge()[0].embedder_for(spec["embedding"], ctx.project_id)
            except InvalidInput as exc:  # a model this server cannot use: the rest of the project still applies
                return f"{exc.detail}: put it right, then apply again"
        ctx.ready.add(item.name)
        if item.action == "create":
            item.note = "new and empty: its documents are not in the files"
        elif item.before is not None and any(item.before[k] != spec[k] for k in ("embedding", "chunking")):
            item.note = "its documents keep the old index until you reindex it (Knowledge page)"
        return None

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        from agentcanvas.services.knowledge import Chunking, Embedding
        from agentcanvas.services.knowledge_rerank import RerankSpec

        assert ctx.hooks is not None and ctx.hooks.knowledge is not None
        kn = ctx.hooks.knowledge()[0]
        spec = item.after
        embedding, chunking = Embedding(**spec["embedding"]), Chunking(**spec["chunking"])
        kb = await kn.find(ctx.project_id, item.name)
        if kb is None:
            kb = await kn.create(ctx.project_id, item.name, description=spec["description"], embedding=embedding,
                                 chunking=chunking, user_id=ctx.user_id)  # fmt: skip
        rerank = RerankSpec(**spec["rerank"]) if spec["rerank"] else None
        await kn.update(kb.id, description=spec["description"], embedding=embedding, chunking=chunking, rerank=rerank)
        await kn.set_recrawl(kb.id, spec["recrawl_hours"])
        new = set(spec["sitemaps"]) - set((item.before or {}).get("sitemaps") or [])
        await kn.follow_sitemaps(kb.id, spec["sitemaps"])
        if new:
            when = f"within {spec['recrawl_hours']} hours, or now with" if spec["recrawl_hours"] else "with"
            return f"the pages of its new sitemaps are fetched {when} Re-crawl now"
        return None


def _refs_only(spec: dict[str, Any] | None) -> dict[str, Any]:
    """An embedding's or reranker's settings with its key as a reference only, whatever a row may hold."""
    out = dict(spec or {})
    key = out.pop("api_key", None)
    if isinstance(key, dict) and isinstance(key.get("$secret"), str):
        out["api_key"] = {"$secret": key["$secret"]}
    return out


def _knowledge_files(files: Files) -> list[tuple[str, str, KnowledgeSpec]]:
    from agentcanvas import knowledge_search as ks

    out = []
    for path in sorted(files):
        if (found := KNOWLEDGE_FILE.match(path)) is None:
            continue
        name = found.group(1)
        if not ks.NAME.match(name):
            raise InvalidInput(f"{path}: a knowledge base's name is lower case letters, digits, '-' and '_'", file=path)
        spec = m._checked(KnowledgeSpec, m._mapping(m.load_yaml(files, path, {}), path), path)
        assert isinstance(spec, KnowledgeSpec)
        out.append((path, name, spec))
    return out


class KnowledgeSourceKind(Kind):
    """`sources:` of `knowledge/<name>.yaml`: the folders and buckets a knowledge base follows, by name in it. A key
    is a project secret's name; a source fetches nothing until it syncs."""

    key, permission, order, in_workflow = "knowledge_source", "knowledge.manage", 14, False

    def managed(self, files: Files) -> bool:
        return any(KNOWLEDGE_FILE.match(p) for p in files)

    async def _rows(self, ctx: Ctx) -> dict[str, KnowledgeSource]:
        q = (
            select(KnowledgeBase.name, KnowledgeSource)
            .join(KnowledgeSource, KnowledgeSource.kb_id == KnowledgeBase.id)
            .where(KnowledgeBase.project_id == ctx.project_id)
            .order_by(KnowledgeSource.created_at, KnowledgeSource.id)
        )
        taken: dict[str, set[str]] = {}
        return {
            f"{kb}/{m.unique(src.name or src.connector, taken.setdefault(kb, set()), ' (', 200, ')')}": src
            for kb, src in (await ctx.session.execute(q)).all()
        }

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        return {
            name: {"connector": s.connector, "config": canon(s.config or {}), "every_hours": s.every_hours,
                   "mirror_permissions": s.mirror_permissions, "service_access": s.service_access}
            for name, s in (await self._rows(ctx)).items()
        }  # fmt: skip

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        from agentcanvas.services.knowledge_sync import MAX_EVERY_HOURS, S3, s3_config

        out: dict[str, Any] = {}
        for path, kb, spec in _knowledge_files(files):
            for n, given in enumerate(spec.sources, 1):
                s = m._checked(SourceSpec, given, f"{path} source {n}")
                assert isinstance(s, SourceSpec)
                if f"{kb}/{s.name}" in out:
                    raise InvalidInput(f"{path}: two sources are named '{s.name}'", file=path)
                if s.every_hours is not None and not 1 <= s.every_hours <= MAX_EVERY_HOURS:
                    raise InvalidInput(f"{path}: source '{s.name}': every_hours is 1 to {MAX_EVERY_HOURS}", file=path)
                config = s.config
                if s.connector == S3:
                    config = s3_config(config).model_dump(by_alias=True, exclude_none=True)
                    if s.mirror_permissions:
                        raise InvalidInput(f"{path}: source '{s.name}': a bucket has no readers to mirror", file=path)
                out[f"{kb}/{s.name}"] = {**s.model_dump(exclude={"name"}), "config": canon(config)}
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        by: dict[str, list[dict[str, Any]]] = {}
        for item_name, spec in sorted(specs.items()):
            kb, _, name = item_name.partition("/")
            by.setdefault(kb, []).append({"name": name, **{k: v for k, v in spec.items() if v is not None}})
        for kb, sources in by.items():
            path = f"knowledge/{kb}.yaml"
            files[path] = m.dump_yaml({**m.load_yaml(files, path, {}), "sources": sources})

    async def settled(self, ctx: Ctx, specs: dict[str, Any]) -> dict[str, Any]:
        """An app's folder settings as they are kept (the defaults its connector fills in)."""
        from agentcanvas.services.knowledge_sync import S3

        out = {}
        for name, spec in specs.items():
            out[name] = spec
            if spec["connector"] != S3:
                try:
                    about, _ = await connectors.setup(ctx.org_id, spec["connector"])
                    out[name] = {**spec, "config": canon(connectors.check_config(about, spec["config"]))}
                except DomainError:
                    pass  # compared as given; the plan says why apply leaves it
        return out

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        from agentcanvas.services.knowledge_sync import S3

        if item.action == "delete":
            return None if prune else "kept: apply with prune to stop following it and remove its documents"
        kb, spec, before = item.name.partition("/")[0], item.after, item.before
        there = await ctx.session.scalar(
            select(KnowledgeBase.id).where(KnowledgeBase.project_id == ctx.project_id, KnowledgeBase.name == kb)
        )
        if there is None and kb not in ctx.ready:
            return f"waits for the knowledge base '{kb}'"
        if before is not None and before["connector"] != spec["connector"]:
            return "it follows another app now: give the new source another name"
        asks = ("config", "mirror_permissions", "service_access")
        if before is not None and all(m.key_of(before[k]) == m.key_of(spec[k]) for k in asks):
            return None
        if spec["connector"] == S3:
            refs = [spec["config"].get("access_key_id"), spec["config"].get("secret_access_key")]
            return _needs(missing) if (missing := await _missing(ctx, *refs)) else None
        if not ctx.org_admin:
            return "it reads with the organisation's service connection: an admin of the organisation applies it"
        try:
            about, _ = await connectors.setup(ctx.org_id, spec["connector"])
            if about.knowledge is None:
                return f"{about.title} cannot be a knowledge source"
            if spec["mirror_permissions"] and about.knowledge.permissions is None:
                return f"{about.title} cannot say who may read its files: leave mirror_permissions off"
            connectors.check_config(about, spec["config"])
        except DomainError as exc:
            return f"{exc.detail}: put it right, then apply again"
        return None

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        assert ctx.hooks is not None and ctx.hooks.knowledge is not None
        kn, sync = ctx.hooks.knowledge()
        kb_name, _, name = item.name.partition("/")
        kb = await kn.by_name(ctx.project_id, kb_name)
        row = (await self._rows(ctx)).get(item.name)
        if item.action == "delete":
            assert row is not None
            removed = await sync.delete(kb.id, row.id)
            return f"{removed} documents removed with it" if removed else None
        spec = item.after
        if row is None:
            await sync.create(
                kb.id, spec["connector"], spec["config"], name=name, every_hours=spec["every_hours"],
                user_id=ctx.user_id, mirror_permissions=spec["mirror_permissions"],
                service_access=spec["service_access"],
            )  # fmt: skip
            hours = spec["every_hours"]
            return f"fetches its files every {hours} hours, or with Sync now" if hours else "fetch its files: Sync now"
        diff = {k: spec[k] for k in ("config", "mirror_permissions", "service_access")
                if m.key_of(spec[k]) != m.key_of(item.before[k])}  # fmt: skip
        await sync.update(kb.id, row.id, every_hours=spec["every_hours"], set_every_hours=True, **diff)
        return "the next sync brings its documents in line" if "config" in diff else None


# ---- the workspace's code
CODE = "workspace/"
WORKFLOW_ID = re.compile(r"\{\{workflow_id:([a-z0-9][a-z0-9-]{0,49})\}\}")
MAX_DIFF_LINES = 5000
MAX_HUNKS = 30


class CodeKind(Kind):
    """`workspace/<path>`: the project's scripts, tools, custom blocks, event handlers, `sandbox.json` and
    `requirements.txt`, as text. A manifest without the folder leaves the workspace alone. Left out of an export: what
    a new workspace has anyway, hidden files, files that are not text, and `org/` (the organisation library's copy: its
    pinned version is `library:` in agentcanvas.yaml). Apply writes every file as one commit of the workspace."""

    key, permission, order, in_workflow = "code", "code.edit", 22, False
    paths = (r"^workspace/.+",)

    def managed(self, files: Files) -> bool:
        return any(p.startswith(CODE) for p in files)

    def exported(self, ctx: Ctx) -> bool:
        return ctx.workspace is not None

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        return await asyncio.to_thread(_code, ctx.workspace) if ctx.workspace is not None else {}

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for path in sorted(p for p in files if p.startswith(CODE)):
            rel, text = path[len(CODE) :], files[path].replace("\r\n", "\n")
            parts = PurePosixPath(rel).parts
            if rel in SCAFFOLD and SCAFFOLD[rel] == text:
                continue
            if parts[0] == LIBRARY_DIR:
                raise InvalidInput(f"{path}: org/ is the organisation library's copy: name its version in {ROOT} "
                                   "(library:)", file=path)  # fmt: skip
            if any(p.startswith(".") for p in parts) or not _is_text(rel):
                raise InvalidInput(f"{path}: not a file a workspace keeps as text", file=path)
            if len(text.encode()) > MAX_FILE_BYTES:
                raise InvalidInput(f"{path}: files are limited to {MAX_FILE_BYTES} bytes", file=path)
            out[rel] = {"text": text}
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        for rel, spec in specs.items():
            files[CODE + rel] = spec["text"]

    async def settled(self, ctx: Ctx, specs: dict[str, Any]) -> dict[str, Any]:
        return {m.portable(ctx, rel): {"text": _portable_ids(ctx, m.portable(ctx, s["text"]))}
                for rel, s in specs.items()}  # fmt: skip

    def diff(self, before: Any, after: Any) -> list[dict[str, Any]]:
        return line_changes(before["text"], after["text"]) if before is not None and after is not None else []

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        if item.action == "delete":
            return None if prune else "kept: apply with prune to delete it"
        known = set(ctx.rows) | ctx.wanted
        folder = PurePosixPath(item.name).parts
        if folder[0] == "flows" and len(folder) > 1 and folder != ("flows", "__init__.py"):
            if folder[1] not in {m.code_folder(wf) for wf in known}:
                return f"flows/{folder[1]}/ is no workflow's folder: a workflow's own code is in flows/wf_<its folder>/"
        if unknown := sorted(set(WORKFLOW_ID.findall(item.after["text"])) - known):
            return f"it names the workflow '{unknown[0]}', which the project does not have"
        return None

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        """The whole plan's files at once, with the first of them: one commit, and nothing half written."""
        assert ctx.hooks is not None and ctx.hooks.write_code is not None
        batch = ctx.code["delete" if item.action == "delete" else "write"]
        if not batch:
            return None
        todo, folders = {}, set()
        for i in batch:
            rel = m.local(ctx, i.name)
            for wf, wf_id in ctx.workflow_ids().items():
                if i.name.startswith(f"flows/{m.code_folder(wf)}/"):
                    folders.add(wf_id)
            todo[rel] = None if i.after is None else _local_ids(ctx, m.local(ctx, i.after["text"]))
        batch.clear()
        await ctx.hooks.write_code(todo, sorted(folders))
        return None


def _is_text(rel: str) -> bool:
    p = PurePosixPath(rel)
    return p.suffix in TEXT_SUFFIXES or p.name in TEXT_SUFFIXES


def _code(ws: Any) -> dict[str, Any]:
    """The workspace's own text files. The empty `__init__.py` files a workflow's code folder starts with are made
    again with the folder, so they are left out like the rest of what every workspace has."""
    out = {}
    for f in ws.list():
        parts = PurePosixPath(f.path).parts
        if parts[0] == LIBRARY_DIR or any(p.startswith(".") for p in parts) or not _is_text(f.path):
            continue
        if f.size > MAX_FILE_BYTES or (parts[0] == "flows" and parts[-1] == "__init__.py" and not f.size):
            continue
        try:
            text = (ws.root / f.path).read_bytes().decode().replace("\r\n", "\n")
        except (OSError, UnicodeDecodeError):
            continue
        if SCAFFOLD.get(f.path) != text:
            out[f.path] = {"text": text}
    return out


def _portable_ids(ctx: Ctx, text: str) -> str:
    for wf, wf_id in ctx.workflow_ids().items():
        text = text.replace(wf_id, "{{workflow_id:" + wf + "}}")
    return text


def _local_ids(ctx: Ctx, text: str) -> str:
    ids = ctx.workflow_ids()
    return WORKFLOW_ID.sub(lambda found: ids.get(found.group(1), found.group(0)), text)


def line_changes(before: str, after: str) -> list[dict[str, Any]]:
    """What differs between two texts, by line: each changed stretch, the first `MAX_HUNKS` of them."""
    b, a = before.split("\n"), after.split("\n")
    if max(len(b), len(a)) > MAX_DIFF_LINES:
        return m.changes({"text": before}, {"text": after})
    out: list[dict[str, Any]] = []
    more = 0
    for op, i1, i2, j1, j2 in SequenceMatcher(None, b, a).get_opcodes():
        if op == "equal":
            continue
        if len(out) >= MAX_HUNKS:
            more += 1
            continue
        out.append({"path": f"line {i1 + 1}", "before": short("\n".join(b[i1:i2])) if i2 > i1 else None,
                    "after": short("\n".join(a[j1:j2])) if j2 > j1 else None})  # fmt: skip
    if more:
        out.append({"path": "…", "before": None, "after": f"{more} more changes"})
    return out


# ---- tables: their names and columns, in agentcanvas.yaml; the rows are people's data and stay on the server
def _names(files: Files, key: str) -> bool:
    root = m.load_yaml(files, ROOT, {})
    return isinstance(root, dict) and key in root


class TableKind(Kind):
    """`tables: {Leads: [Name, Email]}`. A manifest without the key leaves the project's tables alone; one applied to
    another project makes them empty. No row is ever in the files."""

    key, order, in_workflow = "table", 15, False

    def managed(self, files: Files) -> bool:
        return _names(files, "tables")

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        rows = await ctx.session.scalars(select(DataTable).where(DataTable.project_id == ctx.project_id))
        return {t.name: {"columns": list(t.columns or [])} for t in rows.all()}

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        from agentcanvas.services import tables

        out: dict[str, Any] = {}
        for name, columns in m._mapping(root.get("tables") or {}, ROOT, "tables: NAME: its columns").items():
            if not isinstance(columns, list) or not all(isinstance(c, str | int | float) for c in columns):
                raise InvalidInput(f"{ROOT}: table '{name}': a list of column names (a file holds no rows)", file=ROOT)
            try:
                out[tables.check_name(str(name))] = {"columns": tables.check_columns([str(c) for c in columns])}
            except InvalidInput as exc:
                raise InvalidInput(f"{ROOT}: table '{name}': {exc.detail}", file=ROOT) from None
        return out

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        if specs:
            root["tables"] = {name: spec["columns"] for name, spec in sorted(specs.items())}

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        if item.action == "delete":
            return "kept: a table holds rows the files do not: delete it on the Tables page"
        if item.action == "create":
            item.note = "made empty: its rows are not in the files"
        return None

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        from agentcanvas.services import tables

        q = select(DataTable).where(DataTable.project_id == ctx.project_id, DataTable.name == item.name)
        if (found := await ctx.session.scalar(q)) is None:
            await tables.create(ctx.session, ctx.project_id, item.name, item.after["columns"], ctx.user_id)
        else:
            found.columns = item.after["columns"]
            await ctx.session.commit()
        return None


# ---- the project's default model, in agentcanvas.yaml: which model and server, never the key or its name
class ModelSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(pattern=r"^[a-z0-9_\-]+:.+$", max_length=300)
    base_url: str | None = Field(None, max_length=500)


class DefaultModelKind(Kind):
    """`default_model: {model: "openai:gpt-5.5"}`, the model of the steps that name none. A manifest without the key
    leaves the project's alone. A key the project keeps is not sent to a server the files name: at another address
    the model is set without one, and the plan says so."""

    key, order, in_workflow = "default_model", 16, False
    NAME = "project"

    def managed(self, files: Files) -> bool:
        return _names(files, "default_model")

    async def _saved(self, ctx: Ctx) -> dict[str, Any]:
        project = await ctx.session.get(Project, ctx.project_id)  # none yet while a new project is planned
        return dict(((project.settings if project else None) or {}).get("default_model") or {})

    async def current(self, ctx: Ctx) -> dict[str, Any]:
        saved = await self._saved(ctx)
        return {self.NAME: {k: saved[k] for k in ("model", "base_url") if saved.get(k)}} if saved else {}

    def read(self, files: Files, root: dict[str, Any]) -> dict[str, Any]:
        given = root.get("default_model")
        if given is None:
            return {}
        if isinstance(given, dict) and "api_key" in given:
            raise InvalidInput(f"{ROOT}: default_model: a manifest holds no key", file=ROOT)
        spec = m._checked(ModelSpec, given, f"{ROOT} default_model").model_dump(exclude_none=True)
        try:
            parts = urlsplit(spec.get("base_url") or "https://none")
            good = parts.scheme in ("http", "https") and bool(parts.hostname) and not (parts.username or parts.password)
        except ValueError:
            good = False
        if not good:
            raise InvalidInput(f"{ROOT}: default_model: base_url is a server's address, without a password", file=ROOT)
        return {self.NAME: spec}

    def write(self, specs: dict[str, Any], files: Files, root: dict[str, Any]) -> None:
        if spec := specs.get(self.NAME):
            root["default_model"] = spec

    async def skipped(self, ctx: Ctx, item: Item, prune: bool) -> str | None:
        from agentcanvas.registry import default_registry
        from agentcanvas.services import org_models

        if item.action == "delete":
            return "kept: a project keeps its default model: change it in Settings > Models"
        provider = default_registry().provider(item.after["model"].partition(":")[0])
        if provider is None:
            return f"'{item.after['model']}' is of a provider this server does not have"
        _, lists = await org_models.load(ctx.session, ctx.org_id)
        if why := lists.refuses(item.after["model"]):
            return f"{why}: pick an approved model in Settings > Models"
        if provider.key_env or item.after.get("base_url"):
            item.note = "its key is not in the files: check it in Settings > Models"
        return None

    async def apply(self, ctx: Ctx, item: Item) -> str | None:
        saved, spec = await self._saved(ctx), dict(item.after)
        same_server = spec["model"].partition(":")[0] == str(saved.get("model", "")).partition(":")[0] and spec.get(
            "base_url"
        ) == saved.get("base_url")
        if same_server and saved.get("api_key"):
            spec["api_key"] = saved["api_key"]
        project = await ProjectRepo(ctx.session).require(ctx.project_id, lock=True)
        project.settings = {**(project.settings or {}), "default_model": spec, "setup_done": True}
        await ctx.session.commit()
        return None


for _kind in (ConnectionKind(), KnowledgeKind(), KnowledgeSourceKind(), TableKind(), DefaultModelKind(), CodeKind()):
    m.register(_kind)
