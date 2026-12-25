"""A project's action connections (HELP-1a, HELP-1b, services/actions.py): where its Send email, HTTP request, Post
message and Add row steps send from. Everyone in the project sees them (never a secret: only whether one is set);
builders add, change, test and delete them. A secret is written once and kept encrypted; leaving it out of a change
keeps the one already set. A connection is every environment's (`environment` null), or one environment's own: a run
there uses it instead of every environment's of the same name (DEV-2)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.adapters.langchain.actions import ActionError, Connection
from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.confined import may_change
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import AppUser, Project
from agentcanvas.db.models import Connection as ConnectionRow
from agentcanvas.errors import Conflict, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.services import actions
from agentcanvas.services.environments import require_environment

router = APIRouter(prefix="/projects/{project_id}/action-connections", tags=["action connections"])
Kind = Literal["smtp", "http_auth", "slack_webhook", "slack_bot", "teams_webhook", "webhook", "imap"]


class ActionConnectionIn(BaseModel):
    name: str = Field(
        min_length=1,
        max_length=100,
        pattern=actions.NAME.pattern,
        description="how steps name it, e.g. Support mailbox",
    )
    kind: Kind = Field(
        description="smtp: an e-mail server; http_auth: how to sign in to a web API; slack_webhook: a Slack incoming "
        "webhook; slack_bot: a Slack app's bot token; teams_webhook: a Teams workflow webhook; webhook: any address "
        "that takes messages and rows as JSON (Zapier, Make, Power Automate…); imap: a mailbox e-mail triggers read"
    )
    config: dict[str, Any] = Field(
        default_factory=dict,
        description="smtp: host, port, security (starttls|tls|none), username, from. http_auth: scheme "
        "(bearer|api_key|basic), hosts (where the key may be sent), header (api_key), username (basic), test_url. "
        "slack_webhook, teams_webhook: channel (shown only). slack_bot: channel (where steps post unless they say). "
        "webhook: allow_private_network. imap: host, port, security (tls|starttls), username, address (where people "
        "send mail; the user name when it is an address). The host of a webhook's address is kept as host.",
    )
    secret: dict[str, str] = Field(
        default_factory=dict,
        description="smtp: password; http_auth: token (bearer, api_key) or password (basic); slack_webhook, "
        "teams_webhook: url; slack_bot: token (xoxb-…); webhook: url and an optional token (sent as a bearer token); "
        "imap: password",
    )
    environment: str | None = Field(
        None, pattern=r"^[a-z][a-z0-9-]{0,30}$",
        description="the environment this is the connection of (e.g. prod), replacing every environment's of the "
        "same name there; null: every environment's",
    )  # fmt: skip


class ActionConnectionPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100, pattern=actions.NAME.pattern)
    config: dict[str, Any] | None = Field(None, description="the whole of its settings (replaces them)")
    secret: dict[str, str] | None = Field(
        None, description="secrets to set; one left out stays as it is, an empty value removes it"
    )


class ActionConnectionOut(BaseModel):
    id: str
    name: str
    environment: str | None = Field(description="null: every environment's; else that environment's own")
    kind: str
    kind_label: str = Field(description="the kind in plain words")
    config: dict[str, Any]
    secrets_set: list[str] = Field(description="which secrets are set (never their values)")
    needs: str | None = Field(description="what it still needs before a step can use it, in plain words")
    status: str = Field(description="untested, ok or failed: how its last test went")
    status_detail: str | None
    steps: list[str] = Field(description="the step types that can use it")
    created_at: datetime
    updated_at: datetime


class ActionConnectionTest(BaseModel):
    ok: bool
    error: str | None


async def _org(session: AsyncSession, project_id: str) -> str:
    org_id = await session.scalar(select(Project.org_id).where(Project.id == project_id))
    if org_id is None:
        raise NotFound(f"project '{project_id}' not found")
    return org_id


async def _row(session: AsyncSession, project_id: str, conn_id: str) -> ConnectionRow:
    row = await session.get(ConnectionRow, conn_id)
    if row is None or row.project_id != project_id or row.kind not in actions.KINDS:
        raise NotFound(f"connection '{conn_id}' not found")
    return row


def _out(row: ConnectionRow, secret: dict[str, Any]) -> ActionConnectionOut:
    kind = actions.KINDS[row.kind]
    return ActionConnectionOut(
        id=row.id,
        name=row.name,
        environment=row.environment,
        kind=row.kind,
        kind_label=kind["label"],
        config=dict(row.config or {}),
        secrets_set=sorted(k for k, v in secret.items() if v),
        needs=actions.missing_secret(row.kind, row.config or {}, secret),
        status=row.status,
        status_detail=row.status_detail,
        steps=list(kind["steps"]),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("", response_model=list[ActionConnectionOut])
async def list_action_connections(
    project_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    pages: paging.Pager = paging.pager(),
) -> list[ActionConnectionOut]:
    """The project's action connections, by name (secrets are never returned: only which are set)."""
    org_id = await _org(session, project_id)
    rows = (
        await session.scalars(
            select(ConnectionRow)
            .where(ConnectionRow.project_id == project_id, ConnectionRow.kind.in_(list(actions.KINDS)))
            .order_by(ConnectionRow.name, ConnectionRow.environment.is_not(None), ConnectionRow.environment)
        )
    ).all()
    keyring = request.app.state.keyring
    return [_out(r, await actions.decrypt(session, keyring, org_id, r)) for r in pages.window(rows, lambda r: r.id)]


@router.post("", response_model=ActionConnectionOut, status_code=201)
async def create_action_connection(
    project_id: str,
    body: ActionConnectionIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> ActionConnectionOut:
    """Add a connection. Its secret is kept encrypted with the organisation's data key."""
    may_change(user, body.environment)  # a token confined to some environments: only their own connections
    org_id = await _org(session, project_id)
    environment = await require_environment(session, user.org_id, body.environment)
    config, secret = actions.check_connection(body.kind, body.config, body.secret)
    row = ConnectionRow(
        id=new_id("acn"),
        project_id=project_id,
        environment=environment,
        kind=body.kind,
        name=body.name.strip(),
        config=config,
        secret_enc=await actions.encrypt(session, request.app.state.keyring, org_id, secret),
        status="untested",
        created_by=user.id if await session.get(AppUser, user.id) else None,
    )
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        where = f" in {environment}" if environment else " for every environment"
        raise Conflict(f"this project has a connection named '{body.name.strip()}'{where} already") from None
    await session.refresh(row)
    note(request, connection=row.name, kind=row.kind, secrets=sorted(secret), environment=environment or "every")
    return _out(row, secret)


def _hosts(kind: str, config: dict[str, Any]) -> set[str]:
    """Where the connection's own settings send its secret (the other kinds' address is part of their secret)."""
    if kind == "http_auth":
        return {str(h).lower() for h in config.get("hosts") or []}
    return {str(config["host"]).lower()} if kind in ("smtp", "imap") and config.get("host") else set()


@router.patch("/{conn_id}", response_model=ActionConnectionOut)
async def update_action_connection(
    project_id: str,
    conn_id: str,
    body: ActionConnectionPatch,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> ActionConnectionOut:
    """Rename a connection, change its settings or set its secrets (one left out stays). A change makes it untested."""
    org_id = await _org(session, project_id)
    row = await _row(session, project_id, conn_id)
    may_change(user, row.environment)
    keyring = request.app.state.keyring
    secret = await actions.decrypt(session, keyring, org_id, row)
    if body.secret is not None:
        secret = {**secret, **body.secret}
    config = body.config if body.config is not None else dict(row.config or {})
    config, secret = actions.check_connection(row.kind, config, secret)
    kept = {k for k in secret if not (body.secret or {}).get(k)}
    if kept and _hosts(row.kind, config) - _hosts(row.kind, row.config or {}):
        # a key or a password must not follow its connection to a host it was never entered for
        if row.kind == "http_auth":
            raise InvalidInput("to add a host, enter the key or password again: it is sent to every listed host")
        raise InvalidInput("to change the mail server, enter the password again: it is sent to the new server")
    if body.name is not None:
        row.name = body.name.strip()
    row.config = config
    row.secret_enc = await actions.encrypt(session, keyring, org_id, secret)
    row.status, row.status_detail = "untested", None
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise Conflict(f"this project has a connection named '{body.name}' already") from None
    await session.refresh(row)
    note(
        request, connection=row.name, kind=row.kind, secrets_changed=sorted((body.secret or {}).keys()),
        environment=row.environment or "every",
    )  # fmt: skip
    return _out(row, secret)


@router.delete("/{conn_id}", status_code=204)
async def delete_action_connection(
    project_id: str,
    conn_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Delete a connection: steps that name it stop working until another has its name."""
    row = await _row(session, project_id, conn_id)
    may_change(user, row.environment)
    note(request, connection=row.name, kind=row.kind, environment=row.environment or "every")
    await session.delete(row)
    await session.commit()
    return Response(status_code=204)


@router.post("/{conn_id}/test", response_model=ActionConnectionTest)
async def test_action_connection(
    project_id: str, conn_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> ActionConnectionTest:
    """Try the connection without sending anything: sign in to the mail server, call the API's test address, ask Slack
    who a bot token is, send a Slack webhook an empty message (which it refuses without posting), or check a webhook's
    address."""
    org_id = await _org(session, project_id)
    row = await _row(session, project_id, conn_id)
    secret = await actions.decrypt(session, request.app.state.keyring, org_id, row)
    conn = Connection(name=row.name, kind=row.kind, config=dict(row.config or {}), secret=secret, id=row.id)
    service = request.app.state.actions
    error: str | None = None
    try:
        await actions.test_connection(
            conn, public_only=request.app.state.settings.edition == "hosted", transport=service.transport
        )
    except ActionError as exc:
        error = str(exc)
    row.status, row.status_detail = ("failed", error[:500]) if error else ("ok", None)
    await session.commit()
    note(request, connection=row.name, ok=error is None)
    return ActionConnectionTest(ok=error is None, error=error)
