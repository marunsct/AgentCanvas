"""Business connectors (Slack, GitHub...): the catalogue, an admin's set-up, connecting, testing and trying actions.

`GET /connectors` lists what the server ships with this organisation's set-up and the caller's connection state.
An admin switches a connector on with `PUT /org/connectors/{id}` (its settings, and for OAuth the client id and secret
of the app made at the provider). People connect with `POST /connectors/{id}/authorize` (OAuth; the browser comes back
through `POST /connections/callback`, as for MCP servers) or `PUT /connectors/{id}/credentials` (a key). See
`agentcanvas/connectors/`.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import connectors
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.v1.connections import AuthorizeOut
from agentcanvas.connectors import auth
from agentcanvas.connectors.manifest import Manifest, OAuth2
from agentcanvas.db.models import OrgConnector
from agentcanvas.errors import Forbidden, InvalidInput, NotFound, Unavailable
from agentcanvas.services import oauth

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
    org: ConnectorOrgState
    connection: ConnectorConnectionState


class ConnectorCatalogueOut(BaseModel):
    enabled: bool = Field(description="false: business connectors are switched off on this server")
    connectors: list[ConnectorSummary]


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
    action_details: list[dict[str, Any]] = Field(description="each action with its description and input schema")
    trigger_details: list[dict[str, Any]] = Field(description="each trigger with its input schema and a sample")


class OrgConnectorIn(BaseModel):
    enabled: bool | None = None
    params: dict[str, str] | None = Field(None, description="the connector's settings; replaces them all")
    client_id: str | None = Field(None, max_length=500, description="OAuth: the client id of the provider's app")
    client_secret: str | None = Field(
        None, max_length=2000, description="OAuth: kept encrypted; left out with the same client id, the old one stays"
    )


class ConnectorConnectIn(BaseModel):
    service: bool = Field(False, description="connect the organisation's service identity (admins) instead of you")
    return_to: str = Field("/", max_length=500, description="the page of this app to come back to")


class ConnectorCredentialsIn(BaseModel):
    service: bool = Field(False, description="the organisation's service identity (admins) instead of you")
    api_key: str | None = Field(None, max_length=4000, description="for a connector that takes a key")
    username: str | None = Field(None, max_length=500, description="for a connector that takes a user name")
    password: str | None = Field(None, max_length=4000)


class ConnectorTestIn(BaseModel):
    service: bool = False


class ConnectorTestOut(BaseModel):
    ok: bool
    detail: str


class ConnectorTryIn(BaseModel):
    args: dict[str, Any] = Field(default_factory=dict)
    service: bool = Field(False, description="sign with the service connection (admins) instead of yours")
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
        **m.summary(), "org": await _org_state(request, session, user.org_id, m, row),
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
    return ConnectorCatalogueOut(enabled=True, connectors=[ConnectorSummary(**c) for c in out])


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
                         "input_schema": a.input_schema} for a in m.actions],
        trigger_details=[{"name": t.name, "title": t.title, "description": t.description,
                          "input_schema": t.input_schema, "sample": t.sample} for t in m.triggers],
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
    begun = await auth.begin(
        request.app.state.oauth, session, org_id=user.org_id, user_id=user.id, manifest=m, params=params,
        service=body.service, return_to=body.return_to,
    )  # fmt: skip
    note(request, target=f"connector={connector_id}", service=body.service)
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
        secret=secret,
    )  # fmt: skip
    note(request, target=f"connector={connector_id}", service=body.service)
    await connectors.after_connect(row)
    states = await auth.states(session, user.org_id, user.id)
    return ConnectorConnectionState(**states.get(connector_id, {}))


@router.post("/connectors/{connector_id}/test", response_model=ConnectorTestOut)
async def test_connector(
    connector_id: str,
    body: ConnectorTestIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
) -> ConnectorTestOut:
    """Check a connection works, with the connector's own read-only test call: yours, or (admins) the service's."""
    _settings_on(request)
    _service(user, body.service)
    with connectors.acting_as(user.org_id, user.id, service_ok=user.role == "admin"):
        found = await connectors.test_connection(connector_id, "service" if body.service else "starter")
    return ConnectorTestOut(**found)


@router.post("/connectors/{connector_id}/actions/{action}/try", response_model=ConnectorTryOut)
async def try_action(
    connector_id: str,
    action: str,
    body: ConnectorTryIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
) -> ConnectorTryOut:
    """Try an action while building: the request it would send, and with `send` its result. A write action is
    really carried out when sent."""
    _settings_on(request)
    _service(user, body.service)
    with connectors.acting_as(user.org_id, user.id, service_ok=user.role == "admin"):
        shown = await connectors.preview(connector_id, action, body.args)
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
    user: CurrentUser = Depends(current_user),
) -> list[FolderOut]:
    """The folders inside the folder `path` (left out: the top level, My Drive for Google Drive), as the organisation's
    service connection sees them: to pick the folder a knowledge source follows. Admins only, as it is their
    connection."""
    _settings_on(request)
    if user.org_role != "admin":
        raise Forbidden("only an admin browses the folders of the organisation's service connection")
    with connectors.acting_as(user.org_id, user.id, service_ok=True):
        found = await connectors.browse(connector_id, path or None)
    return [FolderOut(**f) for f in found]


class TriggerSampleOut(BaseModel):
    connector: str
    trigger: str
    title: str
    description: str
    input_schema: dict[str, Any] = Field(description="the trigger's settings (an app trigger's `params`)")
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
        sample=t.sample,
    )  # fmt: skip
