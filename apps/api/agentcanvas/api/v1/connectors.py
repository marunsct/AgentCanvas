"""Business connectors (Slack, GitHub...): the catalogue, an admin's set-up, connecting, testing and trying actions.

`GET /connectors` lists what the server ships with this organisation's set-up and the caller's connection state.
An admin switches a connector on with `PUT /org/connectors/{id}` (its settings, and for OAuth the client id and secret
of the app made at the provider). People connect with `POST /connectors/{id}/authorize` (OAuth; the browser comes back
through `POST /connections/callback`, as for MCP servers) or `PUT /connectors/{id}/credentials` (a key). See
`agentcanvas/connectors/`.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, replace
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import connectors
from agentcanvas.api.audit import note
from agentcanvas.api.confined import may_change
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.v1.connections import AuthorizeOut
from agentcanvas.connectors import auth, named, openapi
from agentcanvas.connectors.manifest import ID, Manifest, OAuth2, builtin
from agentcanvas.db.models import OAuthClient, OAuthConnection, OrgConnector, Project
from agentcanvas.errors import Conflict, DomainError, Forbidden, InvalidInput, NotFound, Unavailable
from agentcanvas.services import app_states, oauth
from agentcanvas.services.environments import require_environment

router = APIRouter(tags=["connectors"])


class ConnectorConnectionState(BaseModel):
    you: str | None = Field(None, description="your connection: 'active', 'reconnect', or null (none)")
    service: str | None = Field(None, description="the organisation's service connection, likewise")


class ConnectorOrgState(BaseModel):
    enabled: bool = Field(description="an admin switched it on for this organisation")
    params: dict[str, str] = Field(description="the organisation's settings for it (a subdomain, say)")
    has_client: bool = Field(description="OAuth: an admin entered the client id and secret of the provider's app")


class ConnectorSummary(BaseModel):
    id: str
    title: str
    description: str
    category: str
    icon: str
    docs: str | None
    auth: Literal["oauth2", "api_key", "basic"]
    actions: list[dict[str, Any]] = Field(description="name, title, effect (read or write)")
    triggers: list[dict[str, Any]]
    knowledge: bool
    custom: bool = Field(False, description="the organisation's own connector (made from an OpenAPI document)")
    org: ConnectorOrgState
    connection: ConnectorConnectionState


class ConnectorCatalogueOut(BaseModel):
    enabled: bool = Field(description="false: business connectors are switched off on this server")
    connectors: list[ConnectorSummary]
    ask: list[str] = Field(
        default_factory=list, description="admins of the organisation: who switches an app on and connects it"
    )


class ConnectorParamOut(BaseModel):
    name: str
    title: str
    description: str
    example: str
    required: bool


class ConnectorDetail(ConnectorSummary):
    params: list[ConnectorParamOut]
    scopes: list[str] = Field(description="OAuth: what it asks for at sign-in")
    auth_help: str = Field(description="where to make the OAuth app or the key")
    redirect_uri: str | None = Field(description="OAuth: the redirect address to register at the provider")
    allowed_hosts: list[str] = Field(description="the only hosts its requests may go to")
    action_details: list[dict[str, Any]] = Field(
        description="each action: description, input schema, and how its fields that "
        "take an id are chosen (`picking`: field -> title, or why it is typed)"
    )
    trigger_details: list[dict[str, Any]] = Field(description="each trigger with its input schema and a sample")


class OrgConnectorIn(BaseModel):
    enabled: bool | None = None
    params: dict[str, str] | None = Field(None, description="the connector's settings; replaces them all")
    client_id: str | None = Field(None, max_length=500, description="OAuth: the client id of the provider's app")
    client_secret: str | None = Field(
        None, max_length=2000, description="OAuth: kept encrypted; left out with the same client id, the old one stays"
    )


class ServiceConnectionIn(BaseModel):
    """Which of the organisation's service connections a sign-in or a key is for (with `service`)."""

    connection_id: str | None = Field(
        None, max_length=100, description="reconnect this one, keeping its name and scope"
    )
    name: str | None = Field(
        None, max_length=100, description="a new one of this name; left out (and no `connection_id`): the default one"
    )
    environment: str | None = Field(None, max_length=100, description="a new one: for this environment only")
    project_ids: list[str] | None = Field(
        None, max_length=500, description="a new one: for these projects only; left out: for every project"
    )


class ConnectorConnectIn(ServiceConnectionIn):
    service: bool = Field(False, description="connect the organisation's service identity (admins) instead of you")
    return_to: str = Field("/", max_length=500, description="the page of this app to come back to")


class ConnectorCredentialsIn(ServiceConnectionIn):
    service: bool = Field(False, description="the organisation's service identity (admins) instead of you")
    api_key: str | None = Field(None, max_length=4000, description="for a connector that takes a key")
    username: str | None = Field(None, max_length=500, description="for a connector that takes a user name")
    password: str | None = Field(None, max_length=4000)


class ConnectorTestIn(BaseModel):
    service: bool = False
    connection_id: str | None = Field(
        None, max_length=100, description="with `service`: which service connection; left out: the default one"
    )


class ConnectorTestOut(BaseModel):
    ok: bool
    detail: str


class ConnectorTryIn(BaseModel):
    args: dict[str, Any] = Field(default_factory=dict)
    service: bool = Field(False, description="sign with the service connection (admins) instead of yours")
    connection_id: str | None = Field(
        None, max_length=100, description="with `service`: which service connection; left out: the default one"
    )
    send: bool = Field(False, description="false: show the request without sending it; true: send it")


class ConnectorTryOut(BaseModel):
    request: dict[str, Any] = Field(description="what is (or would be) sent, the credential left out")
    result: dict[str, Any] | None = Field(None, description="the action's result, when it was sent")


def _settings_on(request: Request) -> None:
    if not request.app.state.settings.connectors_enabled:
        raise Unavailable("business connectors are switched off on this server (AGENTCANVAS_CONNECTORS_ENABLED)")


def _manifest(connector_id: str, row: OrgConnector | None) -> Manifest:
    return connectors.manifest_for(connector_id, row)


async def _rows(session: AsyncSession, org_id: str) -> dict[str, OrgConnector]:
    rows = await session.scalars(select(OrgConnector).where(OrgConnector.org_id == org_id))
    return {r.connector_id: r for r in rows.all()}


async def _org_state(
    request: Request, session: AsyncSession, org_id: str, m: Manifest, row: OrgConnector | None
) -> ConnectorOrgState:
    params = dict(row.params or {}) if row else {}
    has_client = False
    if isinstance(m.auth, OAuth2):
        try:
            has_client = await auth.client_row(request.app.state.oauth, session, org_id, m, params) is not None
        except Exception:  # noqa: BLE001 - a template needing a setting not given yet: no client either
            has_client = False
    return ConnectorOrgState(enabled=bool(row and row.enabled), params=params, has_client=has_client)


async def _summary(
    request: Request, session: AsyncSession, user: CurrentUser, m: Manifest, row: OrgConnector | None,
    states: dict[str, dict[str, str | None]],
) -> dict[str, Any]:  # fmt: skip
    return {
        **m.summary(), "custom": m.id not in builtin(), "org": await _org_state(request, session, user.org_id, m, row),
        "connection": ConnectorConnectionState(**states.get(m.id, {})),
    }  # fmt: skip


@router.get("/connectors", response_model=ConnectorCatalogueOut)
async def list_connectors(
    request: Request, user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> ConnectorCatalogueOut:
    """The business connectors this server ships, with this organisation's set-up and your connection to each."""
    if not request.app.state.settings.connectors_enabled:
        return ConnectorCatalogueOut(enabled=False, connectors=[])
    rows = await _rows(session, user.org_id)
    states = await auth.states(session, user.org_id, user.id)
    out = [await _summary(request, session, user, m, rows.get(m.id), states) for m in connectors.catalogue()]
    for cid, row in sorted(rows.items()):  # the organisation's own, after the built-in ones
        if row.manifest is None or cid in builtin():
            continue
        try:
            m = connectors.manifest_for(cid, row)
        except DomainError:  # a stored manifest this version no longer accepts: left out, not an error page
            continue
        out.append(await _summary(request, session, user, m, row, states))
    return ConnectorCatalogueOut(
        enabled=True, connectors=[ConnectorSummary(**c) for c in out],
        ask=await app_states.who_to_ask(session, user.org_id),
    )  # fmt: skip


async def _detail(request: Request, session: AsyncSession, user: CurrentUser, connector_id: str) -> ConnectorDetail:
    row = await session.get(OrgConnector, (user.org_id, connector_id))
    m = _manifest(connector_id, row)
    states = await auth.states(session, user.org_id, user.id)
    oauth2 = isinstance(m.auth, OAuth2)
    return ConnectorDetail(
        **await _summary(request, session, user, m, row, states),
        params=[ConnectorParamOut(name=p.name, title=p.title, description=p.description, example=p.example,
                         required=p.required) for p in m.params],
        scopes=m.scopes(), auth_help=m.auth.help,
        redirect_uri=request.app.state.oauth.redirect_uri if oauth2 else None, allowed_hosts=m.allowed_hosts,
        action_details=[{"name": a.name, "title": a.title, "description": a.description, "effect": a.effect,
                         "opt_in": a.opt_in,  # offered to an agent only when its block lists it
                         "input_schema": a.input_schema, "picking": m.picking(a)} for a in m.actions],
        trigger_details=[{"name": t.name, "title": t.title, "description": t.description,
                          "input_schema": t.input_schema, "picking": m.picking(t), "sample": t.sample}
                         for t in m.triggers],
    )  # fmt: skip


@router.get("/connectors/{connector_id}", response_model=ConnectorDetail)
async def get_connector(
    connector_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ConnectorDetail:
    """One connector: its actions and triggers, settings, sign-in, and this organisation's set-up."""
    _settings_on(request)
    return await _detail(request, session, user, connector_id)


@router.put("/org/connectors/{connector_id}", response_model=ConnectorDetail)
async def put_org_connector(
    connector_id: str,
    body: OrgConnectorIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ConnectorDetail:
    """Switch a connector on or off for the organisation, give its settings and (OAuth) the provider app's client id
    and secret (admins). The client credentials are used for this connector only."""
    _settings_on(request)
    if user.org_role != "admin":
        raise Forbidden("only an admin sets up business connectors")
    row = await session.get(OrgConnector, (user.org_id, connector_id))
    m = _manifest(connector_id, row)
    if row is None:
        row = OrgConnector(org_id=user.org_id, connector_id=connector_id, params={}, created_by=user.id)
        session.add(row)
    if body.params is not None:
        row.params = connectors.check_params(m, body.params, complete=False)
    if body.enabled is not None:
        if body.enabled:
            connectors.check_params(m, row.params)  # every required setting given
        row.enabled = body.enabled
    await session.commit()
    if body.client_id is not None:
        if not isinstance(m.auth, OAuth2):
            raise InvalidInput(f"{m.title} signs in with a key: it has no OAuth client")
        await auth.save_client(
            request.app.state.oauth, session, org_id=user.org_id, manifest=m,
            params=connectors.check_params(m, row.params), client_id=body.client_id.strip(),
            client_secret=body.client_secret or None,
        )  # fmt: skip
    note(request, target=f"connector={connector_id}", enabled=row.enabled, params=sorted(row.params or {}),
         client=body.client_id is not None)  # fmt: skip
    return await _detail(request, session, user, connector_id)


def _service(user: CurrentUser, service: bool) -> None:
    if service and user.role != "admin":
        raise Forbidden("only an admin connects the organisation's service identity")


async def _about(
    session: AsyncSession, user: CurrentUser, connector_id: str, body: ConnectorConnectIn | ConnectorCredentialsIn
) -> named.About | None:
    """Which service connection the request is for, checked; None: the caller's own connection."""
    given = named.About(body.connection_id, body.name, body.environment,
                        tuple(body.project_ids) if body.project_ids is not None else None)  # fmt: skip
    if not body.service:
        if given != named.About():
            raise InvalidInput("only the organisation's service connections have a name, projects and an environment")
        return None
    if not given.connection_id:
        env = await require_environment(session, user.org_id, body.environment)
        given = replace(given, environment=env)
    return await named.check_about(session, user.org_id, auth.resource_for(connector_id), given)


async def _which(session: AsyncSession, user: CurrentUser, connector_id: str, connection_id: str | None) -> str | None:
    """The service connection an admin tries: the one given, else the default one (whatever projects it is for)."""
    if connection_id:
        return (await named.service_row(session, user.org_id, auth.resource_for(connector_id), connection_id)).id
    every = await named.load(session, user.org_id, [connector_id])
    return every[0].id if every else None  # the default one comes first


@router.post("/connectors/{connector_id}/authorize", response_model=AuthorizeOut)
async def authorize_connector(
    connector_id: str,
    body: ConnectorConnectIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> AuthorizeOut:
    """Start signing in to an OAuth connector's provider: the address to send the browser to. It comes back
    through `POST /connections/callback`."""
    _settings_on(request)
    _service(user, body.service)
    if user.token_id:
        raise Forbidden("signing in to a connector needs a browser session, not an API token")
    m, params = await connectors.setup(user.org_id, connector_id)
    about = await _about(session, user, connector_id, body)
    begun = await auth.begin(
        request.app.state.oauth, session, org_id=user.org_id, user_id=user.id, manifest=m, params=params,
        service=body.service, return_to=body.return_to, about=about,
    )  # fmt: skip
    note(request, target=f"connector={connector_id}", service=body.service, **_noted(about))
    return AuthorizeOut(
        authorization_url=begun.authorization_url, resource=begun.resource, host=m.title, issuer=begun.issuer,
        issuer_host=oauth.host_of(begun.issuer),
    )  # fmt: skip


@router.put("/connectors/{connector_id}/credentials", response_model=ConnectorConnectionState)
async def put_credentials(
    connector_id: str,
    body: ConnectorCredentialsIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ConnectorConnectionState:
    """Connect a connector that takes a key (or a user name and password): yours, or (admins) the organisation's
    service connection. Kept encrypted; never shown again."""
    _settings_on(request)
    _service(user, body.service)
    m, _ = await connectors.setup(user.org_id, connector_id)
    about = await _about(session, user, connector_id, body)
    if about is not None:  # the organisation's connection: a token confined to environments changes only theirs
        named_one = about.connection_id and await named.service_row(
            session, user.org_id, auth.resource_for(connector_id), about.connection_id
        )
        may_change(user, named_one.environment if named_one else about.environment)
    if m.auth.type == "api_key":
        if not body.api_key:
            raise InvalidInput(f"{m.title} takes an API key")
        secret = body.api_key.strip()
    elif m.auth.type == "basic":
        if not body.username or not body.password or ":" in body.username:
            raise InvalidInput(f"{m.title} takes a {m.auth.username_label.lower()} (no ':') and a password")
        secret = f"{body.username}:{body.password}"
    else:
        raise InvalidInput(f"{m.title} signs in with OAuth: use Connect")
    owner = oauth.SERVICE if body.service else user.id
    row = await auth.save_secret(
        request.app.state.keyring, session, org_id=user.org_id, owner=owner, created_by=user.id, manifest=m,
        secret=secret, about=about,
    )  # fmt: skip
    note(request, target=f"connector={connector_id}", service=body.service, **_noted(about))
    await connectors.after_connect(row)
    states = await auth.states(session, user.org_id, user.id)
    return ConnectorConnectionState(**states.get(connector_id, {}))


@router.post("/connectors/{connector_id}/test", response_model=ConnectorTestOut)
async def test_connector(
    connector_id: str,
    body: ConnectorTestIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ConnectorTestOut:
    """Check a connection works, with the connector's own read-only test call: yours, or (admins) the service's."""
    _settings_on(request)
    _service(user, body.service)
    which = await _which(session, user, connector_id, body.connection_id) if body.service else None
    with connectors.acting_as(user.org_id, user.id, service_ok=user.role == "admin", connection_id=which):
        found = await connectors.test_connection(connector_id, "service" if body.service else "starter")
    return ConnectorTestOut(**found)


@router.post("/connectors/{connector_id}/actions/{action}/try", response_model=ConnectorTryOut)
async def try_action(
    connector_id: str,
    action: str,
    body: ConnectorTryIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ConnectorTryOut:
    """Try an action while building: the request it would send, and with `send` its result. A write action is
    really carried out when sent."""
    _settings_on(request)
    _service(user, body.service)
    which = await _which(session, user, connector_id, body.connection_id) if body.service else None
    with connectors.acting_as(user.org_id, user.id, service_ok=user.role == "admin", connection_id=which):
        shown = await connectors.preview(connector_id, action, body.args, "service" if body.service else "starter")
        if not body.send:
            return ConnectorTryOut(request=shown, result=None)
        result = await connectors.execute(
            connector_id, action, body.args, "service" if body.service else "starter", max_items=50
        )
    note(request, target=f"connector={connector_id}", action=action, service=body.service)
    return ConnectorTryOut(request=shown, result=result)


class FolderOut(BaseModel):
    id: str
    name: str


@router.get("/connectors/{connector_id}/browse", response_model=list[FolderOut])
async def browse_connector(
    connector_id: str,
    request: Request,
    path: str | None = None,
    project_id: str | None = Query(None, description="the knowledge base's project: with the connection it may use"),
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[FolderOut]:
    """The folders inside the folder `path` (left out: the top level, My Drive for Google Drive), as the organisation's
    service connection sees them: to pick the folder a knowledge source follows. Admins only, as it is their
    connection."""
    _settings_on(request)
    if user.org_role != "admin":
        raise Forbidden("only an admin browses the folders of the organisation's service connection")
    which = None
    if project_id is None:
        which = await _which(session, user, connector_id, None)
    elif await session.scalar(
        select(Project.id).where(Project.id == project_id, Project.org_id == user.org_id)
    ) is None:  # fmt: skip
        raise NotFound(f"project '{project_id[:100]}' not found")
    with connectors.acting_as(user.org_id, user.id, service_ok=True, project_id=project_id, connection_id=which):
        found = await connectors.browse(connector_id, path or None)
    return [FolderOut(**f) for f in found]


def _noted(about: named.About | None) -> dict[str, Any]:
    """What the audit log keeps of which service connection it was (names and ids, never the key)."""
    return {k: v for k, v in about.dump().items() if v is not None} if about is not None else {}


class ConnectionProjectOut(BaseModel):
    id: str
    name: str


class ConnectionUseOut(BaseModel):
    kind: Literal["draft", "deployment", "trigger"] = Field(
        description="the workflow's draft, a published version of it, or one of its app triggers"
    )
    project_id: str
    project: str
    workflow_id: str
    workflow: str
    environment: str | None
    named: bool = Field(description="it names this connection; false: it names none and gets this one, the default")


class ServiceConnectionOut(BaseModel):
    id: str
    name: str
    environment: str | None = Field(description="the only environment it is for; null: every one")
    is_default: bool = Field(description="used where a step, an agent's app or a trigger names no connection")
    status: str = Field(description="'active', or 'reconnect' when the app no longer accepts it")
    all_projects: bool
    projects: list[ConnectionProjectOut] = Field(description="the projects that may use it, when not all of them")
    created_at: datetime
    updated_at: datetime
    used_by: list[ConnectionUseOut] = Field(description="what uses it now, across the organisation's projects")


class ServiceConnectionPatch(BaseModel):
    name: str | None = Field(None, max_length=100)
    environment: str | None = Field(None, max_length=100, description="null: every environment")
    is_default: Literal[True] | None = Field(None, description="true: use it where none is named")
    all_projects: Literal[True] | None = Field(None, description="true: every project may use it")
    project_ids: list[str] | None = Field(None, max_length=500, description="only these projects may use it")


async def _listed(session: AsyncSession, user: CurrentUser, connector_id: str) -> list[ServiceConnectionOut]:
    resource = auth.resource_for(connector_id)
    rows = {r.id: r for r in (await session.scalars(select(OAuthConnection).where(
        OAuthConnection.org_id == user.org_id, OAuthConnection.owner == oauth.SERVICE,
        OAuthConnection.resource == resource))).all()}  # fmt: skip
    every = await named.load(session, user.org_id, [connector_id])
    names = dict((await session.execute(
        select(Project.id, Project.name).where(Project.org_id == user.org_id))).tuples().all())  # fmt: skip
    uses = await named.used_by(session, user.org_id, connector_id)
    return [
        ServiceConnectionOut(
            id=c.id, name=c.name, environment=c.environment, is_default=c.is_default, status=c.status,
            all_projects=c.projects is None,
            projects=sorted((ConnectionProjectOut(id=p, name=names[p]) for p in c.projects or () if p in names),
                            key=lambda p: p.name.lower()),
            created_at=rows[c.id].created_at, updated_at=rows[c.id].updated_at,
            used_by=[ConnectionUseOut(**asdict(u)) for u in uses.get(c.id, [])],
        )
        for c in every if c.id in rows
    ]  # fmt: skip


@router.get("/org/connectors/{connector_id}/connections", response_model=list[ServiceConnectionOut])
async def list_service_connections(
    connector_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[ServiceConnectionOut]:
    """The organisation's service connections to an app (admins): which projects and environment each is for, and the
    workflows and app triggers that use each now. The default one comes first."""
    _settings_on(request)
    if user.org_role != "admin":
        raise Forbidden("only an admin manages the organisation's service connections")
    if connector_id not in builtin() and await session.get(OrgConnector, (user.org_id, connector_id)) is None:
        raise NotFound(f"no connector '{connector_id[:100]}'")
    return await _listed(session, user, connector_id)


@router.patch("/org/connectors/{connector_id}/connections/{connection_id}", response_model=ServiceConnectionOut)
async def update_service_connection(
    connector_id: str,
    connection_id: str,
    body: ServiceConnectionPatch,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ServiceConnectionOut:
    """Rename a service connection, choose which projects or environment may use it, or make it the default (admins).
    409 when the name is taken, or something chooses the connection by its name. A workflow that names it and may no
    longer use it is refused at its next run."""
    _settings_on(request)
    if user.org_role != "admin":
        raise Forbidden("only an admin manages the organisation's service connections")
    row = await named.service_row(session, user.org_id, auth.resource_for(connector_id), connection_id)
    given = body.model_fields_set
    may_change(user, row.environment)  # what it is for now, and what it would be for
    if "environment" in given:
        may_change(user, body.environment)
    if body.all_projects and body.project_ids is not None:
        raise InvalidInput("give the projects that may use it, or all_projects, not both")
    if body.name is not None:
        await named.rename(session, user.org_id, row, body.name)
    if "environment" in given:
        await named.move(session, user.org_id, row, await require_environment(session, user.org_id, body.environment))
    if body.all_projects or body.project_ids is not None:
        ids = None if body.all_projects else await named.check_projects(session, user.org_id, body.project_ids or [])
        await named.scope(session, row, ids)
    if body.is_default:
        await named.make_default(session, user.org_id, row)
    await session.commit()
    out = next(c for c in await _listed(session, user, connector_id) if c.id == connection_id)
    note(request, target=f"connector={connector_id}", connection_id=out.id, name=out.name, environment=out.environment,
         is_default=out.is_default, projects="all" if out.all_projects else [p.id for p in out.projects])  # fmt: skip
    return out


@router.delete("/org/connectors/{connector_id}/connections/{connection_id}", status_code=204)
async def delete_service_connection(
    connector_id: str,
    connection_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Remove a service connection (admins): the app is asked to revoke its tokens, which are deleted. What names it
    is refused at its next run; what named none uses another connection when only one is left."""
    _settings_on(request)
    if user.org_role != "admin":
        raise Forbidden("only an admin manages the organisation's service connections")
    row = await named.service_row(session, user.org_id, auth.resource_for(connector_id), connection_id)
    may_change(user, row.environment)
    note(request, target=f"connector={connector_id}", connection_id=row.id, name=row.name, environment=row.environment)
    await request.app.state.oauth.remove(session, row)


class UsableConnectionOut(BaseModel):
    connector: str
    name: str
    environments: list[str] | None = Field(description="the environments it is for; null: every one")
    is_default: bool
    status: str


@router.get("/projects/{project_id}/connector-connections", response_model=list[UsableConnectionOut])
async def usable_connections(
    project_id: str,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[UsableConnectionOut]:
    """The organisation's service connections this project may use, by app and name: what a step, an agent's app block
    and an app trigger choose from."""
    by: dict[tuple[str, str], list[named.Found]] = {}
    for c in await named.load(session, user.org_id):
        if c.allows(project_id):
            by.setdefault((c.connector, c.name), []).append(c)
    return [
        UsableConnectionOut(
            connector=cid, name=name, is_default=any(c.is_default for c in found),
            environments=None if any(c.environment is None for c in found)
            else sorted(c.environment or "" for c in found),
            status="active" if all(c.status == "active" for c in found) else "reconnect",
        )
        for (cid, name), found in by.items()
    ]  # fmt: skip


class TriggerSampleOut(BaseModel):
    connector: str
    trigger: str
    title: str
    description: str
    input_schema: dict[str, Any] = Field(description="the trigger's settings (an app trigger's `params`)")
    picking: dict[str, dict[str, Any]] = Field(
        default_factory=dict, description="the settings that take an id: with a picker (`title`), or why typed"
    )
    sample: dict[str, Any] = Field(
        description="one item as the app sends it: what an app trigger's mapping reads as `body`"
    )


@router.get("/connectors/{connector_id}/triggers/{trigger_name}/sample", response_model=TriggerSampleOut)
async def connector_trigger_sample(
    connector_id: str,
    trigger_name: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TriggerSampleOut:
    """A connector trigger's settings and one item as its app sends it (from the connector's manifest, no call to the
    app), to pick which of its fields fill a workflow's input before any real item arrived. A trigger's own newest
    item is `GET /triggers/{trigger_id}/sample` once it polled."""
    _settings_on(request)
    m = _manifest(connector_id, await session.get(OrgConnector, (user.org_id, connector_id)))
    t = m.trigger(trigger_name)
    if t is None:
        raise NotFound(f"{m.title} has no trigger '{trigger_name[:100]}'")
    return TriggerSampleOut(
        connector=m.id, trigger=t.name, title=t.title, description=t.description, input_schema=t.input_schema,
        picking=m.picking(t), sample=t.sample,
    )  # fmt: skip


class FromOpenAPIIn(BaseModel):
    id: str = Field(pattern=ID, description="the new connector's id: lower-case letters, digits and _")
    title: str | None = Field(None, max_length=100, description="its name; the document's title when left out")
    document: dict[str, Any] | str | None = Field(
        None, description="the OpenAPI 3.0 or 3.1 document, as a JSON object or as JSON or YAML text"
    )
    url: str | None = Field(None, max_length=2000, description="or: the https address to read the document from")
    operations: list[str] | None = Field(
        None, max_length=500, description="keep only these operations (operationId); all of them when left out"
    )
    server: str | None = Field(None, max_length=500, description="the API's address, when the document's is not it")
    test: str | None = Field(None, max_length=200, description="the GET operation that checks a connection")
    replace: bool = Field(False, description="replace the organisation's own connector of this id")


class FromOpenAPIOut(BaseModel):
    connector: ConnectorDetail = Field(description="the new connector, switched off until an admin switches it on")
    warnings: list[str] = Field(description="what was carried over differently from the document")
    skipped: list[str] = Field(description="operations left out, each with why")


async def _fetch_document(request: Request, url: str) -> str:
    """The document at `url`, through the connectors' pinned client (public addresses only on the hosted edition or
    where the operator says so; never a cloud metadata address), without following redirects, up to the size limit."""
    from urllib.parse import urlsplit

    from agentcanvas.connectors import executor

    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise InvalidInput("the document's address must be an https address")
    settings = request.app.state.settings
    public_only = connectors.public_only(settings)
    body = bytearray()
    try:
        async with executor.client_factory(public_only, settings.connector_http_timeout_s) as client:
            async with client.stream("GET", url, headers={"Accept": "application/json, application/yaml, */*"}) as r:
                if r.status_code != 200:
                    raise InvalidInput(f"{parts.hostname} answered {r.status_code} for the document")
                async for chunk in r.aiter_bytes():
                    body += chunk
                    if len(body) > openapi.MAX_DOCUMENT_BYTES:
                        raise InvalidInput(f"the document is larger than {openapi.MAX_DOCUMENT_BYTES // 1_000_000} MB")
    except InvalidInput:
        raise
    except Exception as exc:  # noqa: BLE001 - unreachable, refused by the pinned client, timed out: said, not raised
        raise InvalidInput(f"cannot read the document at {parts.hostname}: {type(exc).__name__}") from None
    return body.decode("utf-8", errors="replace")


@router.post("/org/connectors/from-openapi", response_model=FromOpenAPIOut, status_code=201)
async def connector_from_openapi(
    body: FromOpenAPIIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> FromOpenAPIOut:
    """Make the organisation's own connector from an OpenAPI document (admins): each operation becomes an action, its
    security scheme the sign-in, its server the one host it may call. It starts switched off: review its actions,
    then switch it on as any connector (`PUT /org/connectors/{id}`)."""
    _settings_on(request)
    if user.org_role != "admin":
        raise Forbidden("only an admin adds connectors to the organisation")
    if body.id in builtin():
        raise InvalidInput(f"'{body.id}' is the id of a connector AgentCanvas ships: choose another")
    if (body.document is None) == (body.url is None):
        raise InvalidInput("give the OpenAPI document, or the address to read it from, not both")
    if body.url is not None:
        doc = await asyncio.to_thread(openapi.load, await _fetch_document(request, body.url))
    elif isinstance(body.document, str):
        doc = await asyncio.to_thread(openapi.load, body.document)  # megabytes of YAML take seconds
    else:  # as text, so a document sent as JSON has the same size limit
        doc = openapi.load(json.dumps(body.document))
    made = openapi.generate(
        doc, connector_id=body.id, title=body.title, operations=body.operations, server=body.server, test=body.test,
        source_url=body.url,
    )  # fmt: skip
    row = await session.get(OrgConnector, (user.org_id, body.id))
    if row is not None and not body.replace:
        raise Conflict(f"the organisation already has a connector '{body.id}': replace it (replace: true)")
    if row is None:
        row = OrgConnector(org_id=user.org_id, connector_id=body.id, params={}, created_by=user.id)
        session.add(row)
    row.manifest, row.enabled, row.params = made.manifest, False, {}  # a new manifest is reviewed again
    await session.commit()
    note(request, target=f"connector={body.id}", source="url" if body.url else "document",
         actions=len(made.manifest["actions"]), hosts=made.manifest["allowed_hosts"])  # fmt: skip
    return FromOpenAPIOut(
        connector=await _detail(request, session, user, body.id), warnings=made.warnings, skipped=made.skipped
    )


@router.delete("/org/connectors/{connector_id}", status_code=204)
async def delete_org_connector(
    connector_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Remove the organisation's own connector (admins), with every connection to it and its OAuth client's claim
    on it. A connector AgentCanvas ships is switched off instead (`PUT /org/connectors/{id}`)."""
    _settings_on(request)
    if user.org_role != "admin":
        raise Forbidden("only an admin removes the organisation's connectors")
    row = await session.get(OrgConnector, (user.org_id, connector_id))
    if connector_id in builtin():
        raise InvalidInput("a connector AgentCanvas ships cannot be removed: switch it off instead")
    if row is None:
        raise NotFound(f"no connector '{connector_id[:100]}'")
    resource = auth.resource_for(connector_id)
    for conn in (await session.scalars(select(OAuthConnection).where(
            OAuthConnection.org_id == user.org_id, OAuthConnection.resource == resource))).all():  # fmt: skip
        await session.delete(conn)
    for client in (await session.scalars(select(OAuthClient).where(OAuthClient.org_id == user.org_id))).all():
        if client.resources and resource in client.resources:
            left = [r for r in client.resources if r != resource]
            if left:
                client.resources = left
            else:
                await session.delete(client)
    await session.delete(row)
    await session.commit()
    note(request, target=f"connector={connector_id}")
