"""Business connectors (Slack, GitHub, Gmail, Jira...): declarative manifests (`registry/connectors/<id>.json`) that
say how to sign in, which hosts may be called, and what each action, trigger and knowledge source sends; one
executor makes every request (`executor.py`). Agent tools, flow steps, app triggers and knowledge sync all call the
API here:

    await connectors.execute("slack", "post_message", {"channel": "C1", "text": "hi"}, identity="starter")

`identity` is whose connection signs the call: `starter` (the person who started the run) or `service` (the
organisation's, for schedules, webhooks and deployments), as for MCP servers (`services/oauth.owner_for`). The call
acts for the run identity in `runtime/identity.CURRENT`; `acting_as` sets one outside a run (the API's Test button).
A connector is usable in an organisation once an admin switched it on (Settings > Connectors) and gave its settings.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

from agentcanvas.connectors import auth, hooks
from agentcanvas.connectors.executor import (
    Answer,
    Calls,
    ConnectorError,
    Credential,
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
from agentcanvas.validation import allow_lists

__all__ = [
    "ConnectorError", "ConnectorOff", "RateLimited", "Runtime", "acting_as", "browse", "execute", "fetch_item",
    "install", "knowledge_list", "manifest_for", "poll", "preview", "test_connection",
]  # fmt: skip


class ConnectorOff(DomainError):
    """The connector is not switched on in this organisation, or lacks a setting it needs."""

    status, title, type_ = 409, "Connector not set up", "https://agentcanvas.dev/errors/connector-off"


@dataclass
class Runtime:
    """What connectors need from the running server: the database, the data keys and the connections' tokens."""

    db: Any
    keyring: Keyring
    tokens: oauth.ConnectionTokens
    public_only: bool = False
    timeout: float = 20.0
    enabled: bool = True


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
def acting_as(org_id: str, user_id: str | None = None, *, service_ok: bool = False) -> Iterator[RunIdentity]:
    """Act for this organisation (and person) outside a run, as a run would."""
    ident = RunIdentity(org_id=org_id, user_id=user_id, service_ok=service_ok)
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
    if lists.mode == "block" and not allow_lists.connector_approved({connector_id.lower()}, lists.connectors):
        raise ConnectorOff(
            f"{manifest.title} is not one of the organisation's approved connectors: an admin adds it in "
            "Settings > Policies"
        )
    return manifest, check_params(manifest, row.params)


async def credential(manifest: Manifest, identity: str) -> Credential:
    """The secret that signs the connector's calls for whoever the current run acts for."""
    rt = _runtime()
    resource = auth.resource_for(manifest.id)
    org_id, owner = oauth.owner_for(identity, resource)
    token = await rt.tokens.access_token(org_id, owner, resource)
    async with rt.db.sessionmaker() as s:
        meta = await s.scalar(
            select(OAuthConnection.meta).where(
                OAuthConnection.org_id == org_id, OAuthConnection.owner == owner, OAuthConnection.resource == resource
            )
        )
    values = dict((meta or {}).get("values") or {})

    async def renew(rejected: str) -> str:
        try:
            return await rt.tokens.access_token(org_id, owner, resource, rejected=rejected)
        except oauth.ConnectionRequired:
            if isinstance(manifest.auth, OAuth2):
                raise
            whose = "the service connection's" if owner == oauth.SERVICE else "your"
            raise oauth.ConnectionRequired(f"{manifest.title} refused {whose} key: enter it again") from None

    return Credential(manifest.auth.type, token, renew, values)


async def execute(
    connector_id: str, action: str, args: dict[str, Any] | None = None, identity: str = "starter", *,
    max_items: int | None = None,
) -> dict[str, Any]:  # fmt: skip
    """Run one of a connector's actions for whoever the current run acts for; its result, always an object (a list
    comes back as `items`, with `more` when pages were left)."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    act = manifest.action(action)
    if act is None:
        raise NotFound(f"{manifest.title} has no action '{action}'")
    args = check_args(act, args or {})
    cred = await credential(manifest, identity)
    rt = _runtime()
    async with opened(manifest, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:
        return await calls.action(act, args, max_items)


async def preview(connector_id: str, action: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    """The request an action would send (its credential left out), without sending it."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    act = manifest.action(action)
    if act is None:
        raise NotFound(f"{manifest.title} has no action '{action}'")
    args = check_args(act, args or {})
    calls = Calls(manifest, params, None)
    return calls.preview(calls.build(act.request, calls.names(args=args), action=act.name))


async def test_connection(connector_id: str, identity: str = "starter") -> dict[str, Any]:
    """Run the connector's test action (a read): whether the connection works, in words."""
    org_id, _ = oauth.whom()
    manifest, _ = await setup(org_id, connector_id)
    try:
        await execute(connector_id, manifest.test, {}, identity, max_items=1)
    except (ConnectorError, oauth.ConnectionRequired, RateLimited) as exc:
        return {"ok": False, "detail": str(exc)}
    return {"ok": True, "detail": f"{manifest.title} answered"}


@dataclass
class Polled:
    items: list[dict[str, Any]] = field(default_factory=list)  # {"id", "cursor", "data"}, oldest first
    cursor: Any = None  # keep it for the next poll


async def poll(
    connector_id: str, trigger: str, cursor: Any = None, *, inputs: dict[str, Any] | None = None,
    identity: str = "service", max_items: int = 100,
) -> Polled:  # fmt: skip
    """What is new for a polled trigger since `cursor`. The first poll (no cursor) only finds where to start: the
    caller keeps the cursor and starts nothing (the app's old items are not events)."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    trig = manifest.trigger(trigger)
    if trig is None:
        raise NotFound(f"{manifest.title} has no trigger '{trigger}'")
    inputs = check_args(trig, inputs or {})
    cred = await credential(manifest, identity)
    rt = _runtime()
    async with opened(manifest, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:
        items, new_cursor = await calls.poll(trig, inputs, cursor, max_items)
    return Polled(items, new_cursor)


def _knowledge(manifest: Manifest) -> Any:
    if manifest.knowledge is None:
        raise NotFound(f"{manifest.title} is not a knowledge source")
    return manifest.knowledge


async def browse(
    connector_id: str, config: dict[str, Any] | None = None, *, identity: str = "service"
) -> list[dict[str, Any]]:
    """The folders (sites, spaces) a knowledge source can sync, under `config` (e.g. `{"path": ...}`)."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    k = _knowledge(manifest)
    if k.browse is None:
        return []
    cred = await credential(manifest, identity)
    rt = _runtime()
    async with opened(manifest, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:
        body = calls.parse(await calls.send(calls.build(k.browse, calls.names(args=config or {})), retry_503=True))
    found = pick(body, k.browse_items_path)
    return [i for i in found if isinstance(i, dict)] if isinstance(found, list) else []


async def knowledge_list(
    connector_id: str, config: dict[str, Any], cursor: Any = None, *, identity: str = "service"
) -> tuple[list[dict[str, Any]], Any]:
    """One page of a knowledge source's items changed since `cursor`: `{id, rev, title, deleted, data}` each, and the
    cursor of the next page (None: the last one)."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    k = _knowledge(manifest)
    cred = await credential(manifest, identity)
    rt = _runtime()
    async with opened(manifest, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:
        names = calls.names(args=config, cursor=cursor)
        body = calls.parse(await calls.send(calls.build(k.changes.request, names), retry_503=True))
    found = pick(body, k.changes.items_path)
    if not isinstance(found, list):
        raise ConnectorError(f"{manifest.title}'s answer has no list of items where expected")
    items = [
        {
            "id": str(pick(i, k.changes.id_path)), "rev": str(pick(i, k.changes.rev_path)),
            "title": pick(i, k.changes.title_path) if k.changes.title_path else None,
            "deleted": bool(pick(i, k.changes.deleted_path)) if k.changes.deleted_path else False, "data": i,
        }
        for i in found if isinstance(i, dict) and pick(i, k.changes.id_path) is not None
    ]  # fmt: skip
    nxt = pick(body, k.changes.next_cursor_path) if k.changes.next_cursor_path else None
    return items, nxt or None


async def fetch_item(
    connector_id: str, config: dict[str, Any], item: dict[str, Any], *, identity: str = "service"
) -> tuple[bytes, str, str]:
    """A knowledge item's content: (bytes, content type, kind: bytes, text or html) for `services/knowledge.extract`."""
    org_id, _ = oauth.whom()
    manifest, params = await setup(org_id, connector_id)
    k = _knowledge(manifest)
    cred = await credential(manifest, identity)
    rt = _runtime()
    async with opened(manifest, params, cred, public_only=rt.public_only, timeout=rt.timeout) as calls:
        ans = await calls.fetch(k.fetch, config, item)
    return ans.content, ans.headers.get("content-type", "application/octet-stream"), k.fetch.kind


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
    secret = await rt.tokens.access_token(row.org_id, row.owner, row.resource)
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
