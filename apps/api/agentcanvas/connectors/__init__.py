"""Business connectors (Slack, GitHub, Gmail, Jira...): declarative manifests (`registry/connectors/<id>.json`) that
say how to sign in, which hosts may be called, and what each action, trigger and knowledge source sends; one
executor makes every request (`executor.py`). Agent tools, flow steps, app triggers and knowledge sync all call the
API here:

    await connectors.execute("slack", "post_message", {"channel": "C1", "text": "hi"}, identity="starter")

`identity` is whose connection signs the call: `starter` (the person who started the run), `service` (the
organisation's, for schedules, webhooks and deployments), as for MCP servers (`services/oauth.owner_for`), or `auto`
(`whose`: the organisation's in runs nobody starts, the person's own when they try a draft). The call
acts for the run identity in `runtime/identity.CURRENT`; `acting_as` sets one outside a run (the API's Test button).
A connector is usable in an organisation once an admin switched it on (Settings > Connectors) and gave its settings.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator
from sqlalchemy import select

from agentcanvas.connectors import auth, hooks, named
from agentcanvas.connectors.executor import (
    Answer,
    Calls,
    ConnectorError,
    Credential,
    Polled,
    RateLimited,
    Spec,
    check_args,
    opened,
    pick,
)
from agentcanvas.connectors.manifest import Manifest, OAuth2, builtin, get, parse
from agentcanvas.db.models import OAuthConnection, Organization, OrgConnector
from agentcanvas.errors import DomainError, InvalidInput, NotFound, Unavailable
from agentcanvas.runtime.identity import CURRENT, RunIdentity
from agentcanvas.security.kms import Keyring
from agentcanvas.services import oauth
from agentcanvas.settings import Settings
from agentcanvas.validation import allow_lists

__all__ = [
    "ConnectorError", "ConnectorOff", "Polled", "RateLimited", "Runtime", "acting_as", "browse", "check_config",
    "execute", "fetch_item", "install", "item_permissions", "knowledge_list", "manifest_for", "poll", "preview",
    "test_connection", "whose",
]  # fmt: skip


class ConnectorOff(DomainError):
    """The connector is not switched on in this organisation, or lacks a setting it needs."""

    status, title, type_ = 409, "Connector not set up", "https://agentcanvas.dev/errors/connector-off"
    outside = "outside.policy"


@dataclass
class Runtime:
    """What connectors need from the running server: the database, the data keys and the connections' tokens."""

    db: Any
    keyring: Keyring
    tokens: oauth.ConnectionTokens
    public_only: bool = False
    timeout: float = 20.0
    enabled: bool = True


def public_only(settings: Settings) -> bool:
    """Whether connectors may reach public addresses only: on the hosted edition, and where the operator says so
    (`connector_allow_private`). Their own requests, their sign-in's token calls and the OpenAPI document one is made
    from all ask here."""
    return settings.edition == "hosted" or not settings.connector_allow_private


RUNTIME: Runtime | None = None


def install(runtime: Runtime | None) -> None:
    global RUNTIME  # noqa: PLW0603 - one runtime per process, chosen by the server
    RUNTIME = runtime


def _runtime() -> Runtime:
    if RUNTIME is None:
        raise Unavailable("business connectors are not available in this process")
    if not RUNTIME.enabled:
        raise Unavailable("business connectors are switched off on this server (AGENTCANVAS_CONNECTORS_ENABLED)")
    return RUNTIME


@contextlib.contextmanager
def acting_as(
    org_id: str, user_id: str | None = None, *, service_ok: bool = False, project_id: str | None = None,
    environment: str | None = None, connection_id: str | None = None,
) -> Iterator[RunIdentity]:  # fmt: skip
    """Act for this organisation (and person) outside a run, as a run would. `project_id` and `environment`: whose
    service connections it may use; `connection_id`: this very one (an admin's test)."""
    ident = RunIdentity(org_id=org_id, user_id=user_id, service_ok=service_ok, project_id=project_id,
                        environment=environment, connection_id=connection_id)  # fmt: skip
    token = CURRENT.set(ident)
    try:
        yield ident
    finally:
        CURRENT.reset(token)


def manifest_for(connector_id: str, row: OrgConnector | None) -> Manifest:
    """The connector's manifest: the built-in one, or the organisation's own (which may name no hooks)."""
    m = get(connector_id, row.manifest if row is not None else None)
    if m.id not in builtin() and m.hooks:
        raise InvalidInput("an organisation's own connector cannot use hooks: only AgentCanvas's own connectors can")
    return m


def check_params(manifest: Manifest, given: dict[str, Any] | None, *, complete: bool = True) -> dict[str, str]:
    """The organisation's settings for the connector, each matching its pattern (they may go into a host name)."""
    given = dict(given or {})
    unknown = sorted(set(given) - {p.name for p in manifest.params})
    if unknown:
        raise InvalidInput(f"{manifest.title} has no setting {', '.join(unknown)}")
    out: dict[str, str] = {}
    for p in manifest.params:
        value = given.get(p.name)
        if value in (None, ""):
            if p.required and complete:
                raise ConnectorOff(f"{manifest.title} needs its setting '{p.title}': an admin gives it in Settings")
            continue
        if not isinstance(value, str) or not re.fullmatch(p.pattern, value):
            raise InvalidInput(f"{manifest.title}: '{p.title}' is not a valid value (e.g. {p.example})")
        out[p.name] = value
    return out


async def setup(org_id: str, connector_id: str) -> tuple[Manifest, dict[str, str]]:
    """The connector's manifest and settings in this organisation; 409 unless an admin switched it on."""
    rt = _runtime()
    async with rt.db.sessionmaker() as s:
        row = await s.get(OrgConnector, (org_id, connector_id))
        own = await s.scalar(select(Organization.settings).where(Organization.id == org_id))
    manifest = manifest_for(connector_id, row)
    if row is None or not row.enabled:
        raise ConnectorOff(f"{manifest.title} is not switched on: an admin switches it on in Settings > Connectors")
    lists = allow_lists.of(own)  # AIQ-01: the organisation's approved connectors, when it keeps a list
    if lists.mode == "block" and not allow_lists.app_approved(connector_id, lists):
        raise ConnectorOff(
            f"{manifest.title} is not one of the organisation's approved connectors: an admin adds it in "
            "Settings > Policies"
        )
    return manifest, check_params(manifest, row.params)


async def whose(identity: str, manifest: Manifest, connection: str | None = None) -> tuple[str, str]:
    """(organisation, connection owner) that signs a call. `auto` is the organisation's service connection in a run
    no person starts and in a published version's runs, whoever answered an approval in them. In a draft run a
    person starts it is their own, except where they may use the service connection (an admin) and the one the call
    would use (`connection`: its name) works: an admin then tries the draft as it will run."""
    resource = auth.resource_for(manifest.id)
    if identity != "auto":
        return oauth.owner_for(identity, resource)
    org_id, user_id = oauth.whom()
    ident = CURRENT.get()
    if user_id is None or (ident is not None and ident.unattended):
        return org_id, oauth.SERVICE
    if ident is not None and ident.service_ok:
        async with _runtime().db.sessionmaker() as s:
            every = await named.load(s, org_id, [manifest.id])
        got = named.choose(every, manifest.title, connection, project_id=ident.project_id,
                           environment=ident.environment)  # fmt: skip
        if ident.connection_id or (isinstance(got, named.Found) and got.status == "active"):
            return org_id, oauth.SERVICE
    return org_id, user_id


async def _signer(manifest: Manifest, identity: str, connection: str | None) -> tuple[str, str, str | None]:
    """(organisation, owner, id of the service connection) of the connection that signs a call."""
    org_id, owner = await whose(identity, manifest, connection)
    ident = CURRENT.get()
    which: str | None = None
    if owner == oauth.SERVICE and ident is not None:
        async with _runtime().db.sessionmaker() as s:
            which = ident.connection_id or (await named.resolve(
                s, org_id, manifest.id, manifest.title, connection, project_id=ident.project_id,
                environment=ident.environment,
            )).id  # fmt: skip
    return org_id, owner, which


async def _kept(manifest: Manifest, org_id: str, owner: str, which: str | None) -> dict[str, Any]:
    """What `after_connect` kept with a connection (Jira's site): the templates' `connection`, no secret."""
    async with _runtime().db.sessionmaker() as s:
        q = select(OAuthConnection.meta).where(
            OAuthConnection.org_id == org_id, OAuthConnection.owner == owner,
            OAuthConnection.resource == auth.resource_for(manifest.id),
        )  # fmt: skip
        meta = await s.scalar(q.where(OAuthConnection.id == which) if which else q)
    return dict((meta or {}).get("values") or {})


async def credential(manifest: Manifest, identity: str, connection: str | None = None) -> Credential:
    """The secret that signs the connector's calls for whoever the current run acts for. `connection`: the name of the
    organisation's service connection to use (none: the default one); a person has one connection, without a name."""
    rt = _runtime()
    resource = auth.resource_for(manifest.id)
    org_id, owner, which = await _signer(manifest, identity, connection)
    token = await rt.tokens.access_token(org_id, owner, resource, connection_id=which)
    values = await _kept(manifest, org_id, owner, which)

    async def renew(rejected: str) -> str:
        try:
            return await rt.tokens.access_token(org_id, owner, resource, rejected=rejected, connection_id=which)
        except oauth.ConnectionRequired:
            if isinstance(manifest.auth, OAuth2):
                raise
            whose = "the service connection's" if owner == oauth.SERVICE else "your"
            raise oauth.ConnectionRequired(f"{manifest.title} refused {whose} key: enter it again") from None

    return Credential(manifest.auth.type, token, renew, values)


async def execute(
    connector_id: str, action: str, args: dict[str, Any] | None = None, identity: str = "starter", *,
    max_items: int | None = None, connection: str | None = None,
) -> dict[str, Any]:  # fmt: skip
    """Run one of a connector's actions for whoever the current run acts for (`connection`: with which of the
    organisation's service connections, by name); its result, always an object (a list
    comes back as `items`, with `more` when pages were left)."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    act = manifest.action(action)
    if act is None:
        raise NotFound(f"{manifest.title} has no action '{action}'")
    args = check_args(act, args or {})
    cred = await credential(manifest, identity, connection)
    rt = _runtime()
    async with opened(manifest, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:
        return await calls.action(act, args, max_items)


async def preview(
    connector_id: str, action: str, args: dict[str, Any] | None = None, identity: str = "starter"
) -> dict[str, Any]:  # fmt: skip
    """The request an action would send with this connection (its credential left out), without sending it. Where the
    address does not depend on the connection, none has to be there."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    act = manifest.action(action)
    if act is None:
        raise NotFound(f"{manifest.title} has no action '{action}'")
    args = check_args(act, args or {})
    calls = Calls(manifest, params, None)
    names = calls.names(args=args)
    if "after_connect" in manifest.hooks:  # Jira, Salesforce: the address holds what the connection was made to
        names["connection"] = await _kept(manifest, *await _signer(manifest, identity, None))
        if not names["connection"]:
            raise InvalidInput(
                f"connect {manifest.title} first: the address its requests go to comes from the connection"
            )
    return calls.preview(calls.build(act.request, names, action=act.name))


async def test_connection(connector_id: str, identity: str = "starter") -> dict[str, Any]:
    """Run the connector's test action (a read): whether the connection works, in words."""
    org_id, _ = oauth.whom()
    manifest, _ = await setup(org_id, connector_id)
    try:
        await execute(connector_id, manifest.test, {}, identity, max_items=1)
    except (ConnectorError, oauth.ConnectionRequired, RateLimited) as exc:
        return {"ok": False, "detail": str(exc)}
    return {"ok": True, "detail": f"{manifest.title} answered"}


async def poll(
    connector_id: str, trigger: str, cursor: Any = None, *, inputs: dict[str, Any] | None = None,
    identity: str = "service", max_items: int = 100, seen: list[str] | None = None, primed: bool = False,
    connection: str | None = None,
) -> Polled:  # fmt: skip
    """What is new for a polled trigger since `cursor` (and `seen`, the ids already taken at it). The first poll (no
    cursor, not `primed`) only finds where to start: the caller keeps the place and starts nothing (the app's old
    items are not events)."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    trig = manifest.trigger(trigger)
    if trig is None:
        raise NotFound(f"{manifest.title} has no trigger '{trigger}'")
    inputs = check_args(trig, inputs or {})
    cred = await credential(manifest, identity, connection)
    rt = _runtime()
    async with opened(manifest, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:
        return await calls.poll(trig, inputs, cursor, max_items, seen=seen, primed=primed)


def _knowledge(manifest: Manifest) -> Any:
    if manifest.knowledge is None:
        raise NotFound(f"{manifest.title} is not a knowledge source")
    return manifest.knowledge


def check_config(manifest: Manifest, config: dict[str, Any]) -> dict[str, Any]:
    """A knowledge source's settings, checked against the connector's `config_schema`."""
    k = _knowledge(manifest)
    if not isinstance(config, dict):
        raise InvalidInput(f"{manifest.title}: a knowledge source's settings are an object")
    error = next(iter(Draft202012Validator(k.config_schema).iter_errors(config)), None)
    if error is not None:
        where = ".".join(str(p) for p in error.absolute_path)
        raise InvalidInput(f"{manifest.title}: {where + ': ' if where else ''}{error.message[:300]}")
    return config


async def browse(connector_id: str, path: str | None = None, *, identity: str = "service") -> list[dict[str, Any]]:
    """The folders (sites, spaces) a knowledge source can follow, inside the folder `path` (None: the top level), as
    `{id, name}` each."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    k = _knowledge(manifest)
    if k.browse is None:
        return []
    if path is not None and not re.fullmatch(k.browse_path_pattern, path):
        raise InvalidInput(f"{manifest.title}: '{path[:100]}' is not a folder id")
    cred = await credential(manifest, identity)
    rt = _runtime()
    async with opened(manifest, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:
        spec = calls.build(k.browse, calls.names(args={"path": path} if path else {}))
        body = calls.shaped("knowledge", "browse", calls.parse(await calls.send(spec, retry_503=True)))
    found = pick(body, k.browse_items_path)
    out = []
    for i in found if isinstance(found, list) else []:
        ident, name = pick(i, k.browse_id_path), pick(i, k.browse_title_path)
        if isinstance(i, dict) and ident is not None:
            out.append({"id": str(ident), "name": str(name if name is not None else ident)[:300]})
    return out


async def knowledge_list(
    connector_id: str, config: dict[str, Any], cursor: Any = None, *, identity: str = "service"
) -> tuple[list[dict[str, Any]], Any]:
    """One page of what a knowledge source holds: `{id, rev, title, deleted, size, mime, url, data}` each, and the
    cursor of the next page (None: the last one)."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    k = _knowledge(manifest)
    config = check_config(manifest, config)
    cred = await credential(manifest, identity)
    rt = _runtime()
    async with opened(manifest, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:
        names = calls.names(args=config, cursor=cursor)
        body = calls.parse(await calls.send(calls.build(k.changes.request, names), retry_503=True))
        body = calls.shaped("knowledge", "changes", body)
    found = pick(body, k.changes.items_path)
    if not isinstance(found, list):
        raise ConnectorError(f"{manifest.title}'s answer has no list of items where expected")
    c = k.changes

    def field(item: dict[str, Any], path: str | None) -> Any:
        return pick(item, path) if path else None

    items = []
    for i in found:
        if not isinstance(i, dict) or pick(i, c.id_path) is None:
            continue
        size = field(i, c.size_path)
        try:
            size = int(size) if size is not None else None
        except (TypeError, ValueError):
            size = None
        items.append({
            "id": str(pick(i, c.id_path)), "rev": str(pick(i, c.rev_path)), "title": field(i, c.title_path),
            "deleted": bool(field(i, c.deleted_path)), "size": size, "mime": field(i, c.mime_path),
            "url": field(i, c.url_path), "data": i,
        })  # fmt: skip
    nxt = pick(body, c.next_cursor_path) if c.next_cursor_path else None
    return items, nxt or None


async def fetch_item(
    connector_id: str, config: dict[str, Any], item: dict[str, Any], *, identity: str = "service",
    max_bytes: int | None = None,
) -> tuple[bytes, str, str]:  # fmt: skip
    """A knowledge item's content: (bytes, content type, kind: bytes, text or html) for `services/knowledge.extract`.
    An answer over `max_bytes` (else the executor's `MAX_BYTES`) is refused."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    k = _knowledge(manifest)
    cred = await credential(manifest, identity)
    rt = _runtime()
    async with opened(manifest, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:
        ans = await calls.fetch(k.fetch, config, item, max_bytes)
    if k.fetch.content_path is not None:  # JSON holding the text (Confluence's page body)
        text = pick(ans.json, k.fetch.content_path)
        if not isinstance(text, str):
            raise ConnectorError(f"{manifest.title}'s answer has no content where expected")
        kind = "text/html" if k.fetch.kind == "html" else "text/plain"
        return text.encode(), f"{kind}; charset=utf-8", k.fetch.kind
    return ans.content, ans.headers.get("content-type", "application/octet-stream"), k.fetch.kind


PERMISSION_READS = 4  # items whose permissions are asked for at once


async def item_permissions(
    connector_id: str, config: dict[str, Any], items: list[dict[str, Any]], *, identity: str = "service"
) -> dict[str, list[str] | None]:
    """Who may read each knowledge item there (permission mirroring, COMP-8): item id -> its principals in normal
    form (`services/knowledge_acl.normalise`), or None when the provider would not say (the caller hides the item).
    A connection the provider refuses (401) is raised: no item's permissions could be read."""
    from agentcanvas.services.knowledge_acl import normalise  # services import connectors, not the other way

    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    k = _knowledge(manifest)
    if k.permissions is None:
        raise InvalidInput(f"{manifest.title} cannot say who may read its files: its permissions cannot be mirrored")
    perms = k.permissions
    config = check_config(manifest, config)
    cred = await credential(manifest, identity)
    rt = _runtime()
    out: dict[str, list[str] | None] = {}
    refused: list[ConnectorError] = []
    gate = asyncio.Semaphore(PERMISSION_READS)
    async with opened(manifest, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:

        async def one(item: dict[str, Any]) -> None:
            async with gate:
                if refused:
                    return
                try:
                    spec = calls.build(perms.request, calls.names(args=config, item=item))
                    body = calls.parse(await calls.send(spec, retry_503=True))
                    body = calls.shaped("knowledge", "permissions", body)
                    out[str(item["id"])] = normalise(pick(body, perms.principals_path))
                except ConnectorError as exc:
                    if exc.provider_status == 401:
                        refused.append(exc)
                    out[str(item["id"])] = None
                except (RateLimited, InvalidInput):
                    out[str(item["id"])] = None

        await asyncio.gather(*(one(i) for i in items))
    if refused:
        raise refused[0]
    return out


async def after_connect(row: OAuthConnection) -> None:
    """Run the connector's `after_connect` hook once a connection is made, keeping what it returns in the
    connection's `meta.values`. A failure marks the connection `reconnect` and is raised."""
    rt = _runtime()
    connector_id = auth.connector_of(row.resource)
    if connector_id is None:
        return
    async with rt.db.sessionmaker() as s:
        org_row = await s.get(OrgConnector, (row.org_id, connector_id))
    manifest = manifest_for(connector_id, org_row)
    hook = hooks.get(manifest, "after_connect")
    if hook is None:
        return
    params = check_params(manifest, org_row.params if org_row else {}, complete=False)
    secret = await rt.tokens.access_token(row.org_id, row.owner, row.resource, connection_id=row.id)
    try:
        async with opened(manifest, params, Credential(manifest.auth.type, secret),
                          public_only=rt.public_only, timeout=rt.timeout) as calls:  # fmt: skip

            async def call(method: str, url: str, **kw: Any) -> Answer:
                spec = Spec(method, calls.check_url(url), kw.get("params") or {}, kw.get("headers") or {},
                            kw.get("json"), "json")  # fmt: skip
                return await calls.send(spec)

            values = await hook(hooks.HookContext(connector_id, params, call))
    except DomainError:
        await _mark(row, "reconnect")
        raise
    async with rt.db.sessionmaker() as s:
        fresh = await s.get(OAuthConnection, row.id)
        if fresh is not None:
            fresh.meta = {**(fresh.meta or {}), "values": dict(values or {})}
            await s.commit()


async def _mark(row: OAuthConnection, status: str) -> None:
    async with _runtime().db.sessionmaker() as s:
        fresh = await s.get(OAuthConnection, row.id)
        if fresh is not None:
            fresh.status = status
            await s.commit()


def catalogue() -> list[Manifest]:
    return sorted(builtin().values(), key=lambda m: m.title.lower())


def custom(data: dict[str, Any]) -> Manifest:  # for COMP-9's from-OpenAPI and an organisation's own manifests
    m = parse(data)
    if m.hooks:
        raise InvalidInput("an organisation's own connector cannot use hooks")
    return m
