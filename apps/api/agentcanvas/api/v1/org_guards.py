"""The organisation's guards (AIQ-02, services/org_guards.py) and guard connections (guards/): safety checks on every
run that no workflow can leave out, and where the outside checking services are. Everyone in the organisation sees
them and their decisions (never a key, never a checked text); admins add, change, try and delete them.

A change is seen by the next run start on this server, within a few seconds on the others, like a policy's."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import guardrails, guards
from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import AppUser, GuardEvent, OrgGuard, Project
from agentcanvas.db.models import GuardConnection as ConnectionRow
from agentcanvas.errors import Conflict, InvalidInput, NotFound
from agentcanvas.guards import azure
from agentcanvas.ids import new_id
from agentcanvas.services import guard_connections
from agentcanvas.services.org_guards import DRAFT

router = APIRouter(prefix="/org", tags=["organisation guards"])
Stage = Literal["input", "output", "tool_result", "retrieval"]
Provider = Literal["pii", "injection", "moderation", "presidio", "bedrock", "azure", "webhook"]
External = Literal["presidio", "bedrock", "azure", "webhook"]
Action = Literal["block", "redact", "flag"]
Outcome = Literal["pass", "flagged", "redacted", "blocked", "error"]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=guards.NAME.pattern)
]
EnvName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,30}$")]
PROBE = "AgentCanvas connection test: hello."


# ------------------------------------------------------------------------------------------- connections ---
class GuardConnectionIn(BaseModel):
    name: Name = Field(description="how guards and External safety check blocks name it, e.g. Presidio")
    provider: External = Field(
        description="presidio: a Presidio analyzer; bedrock: an Amazon Bedrock guardrail; azure: an Azure AI Content "
        "Safety resource; webhook: your own checking service"
    )
    config: dict[str, Any] = Field(
        default_factory=dict,
        description="presidio: endpoint, language, entities, score_threshold, strategy (redact|mask|hash), "
        "allow_private_network. bedrock: region, guardrail_id, guardrail_version. azure: endpoint, check "
        "(harm|prompt_shield), categories, severity (0-7). webhook: url, allow_private_network. All: timeout_s",
    )
    secret: dict[str, str] = Field(
        default_factory=dict,
        description="presidio, webhook: token (a bearer token, optional); bedrock: access_key_id and "
        "secret_access_key (and session_token), or api_key; azure: key",
    )


class GuardConnectionPatch(BaseModel):
    name: Name | None = None
    config: dict[str, Any] | None = Field(None, description="the whole of its settings (replaces them)")
    secret: dict[str, str] | None = Field(
        None, description="secrets to set; one left out stays, an empty value removes it"
    )


class GuardConnectionOut(BaseModel):
    id: str
    name: str
    provider: str
    provider_label: str = Field(description="the provider in plain words")
    config: dict[str, Any]
    secrets_set: list[str] = Field(description="which secrets are set (never their values)")
    needs: str | None = Field(description="what it still needs before it can be used, in plain words")
    status: str = Field(description="untested, ok or failed: how its last test went")
    status_detail: str | None
    used_by: list[str] = Field(description="the organisation guards that use it")
    created_at: datetime
    updated_at: datetime


class GuardTestOut(BaseModel):
    ok: bool
    error: str | None
    latency_ms: int


def _forget(request: Request, org_id: str) -> None:
    for name in ("org_guards", "policy_gate"):
        svc = getattr(request.app.state, name, None)
        if svc is not None:
            svc.forget(org_id)


def _public_only(request: Request) -> bool:
    return request.app.state.settings.edition == "hosted"


def _secret(provider: str, secret: dict[str, str]) -> dict[str, str]:
    allowed = set(guards.FIELDS[provider]["secret"])
    unknown = set(secret) - allowed
    if unknown:
        raise InvalidInput(f"a {provider} connection keeps no secret {', '.join(sorted(unknown))}")
    return {k: v for k, v in secret.items() if v}


def _checked(provider: str, config: dict[str, Any], public_only: bool) -> dict[str, Any]:
    try:
        return guards.check_connection(provider, config, public_only=public_only)
    except guards.ConnectionInvalid as exc:
        raise InvalidInput(str(exc)) from None


async def _conn_row(session: AsyncSession, org_id: str, conn_id: str) -> ConnectionRow:
    row = await session.get(ConnectionRow, conn_id)
    if row is None or row.org_id != org_id:
        raise NotFound(f"guard connection '{conn_id}' not found")
    return row


async def _conn_out(
    session: AsyncSession, request: Request, row: ConnectionRow, secret: dict | None = None
) -> GuardConnectionOut:
    if secret is None:
        secret = await guard_connections.decrypt(session, request.app.state.keyring, row.org_id, row)
    used = (
        await session.scalars(select(OrgGuard.name).where(OrgGuard.connection_id == row.id).order_by(OrgGuard.name))
    ).all()
    return GuardConnectionOut(
        id=row.id,
        name=row.name,
        provider=row.provider,
        provider_label=guards.PROVIDER_NAMES[row.provider],
        config=dict(row.config or {}),
        secrets_set=sorted(k for k, v in secret.items() if v),
        needs=guards.missing_secret(row.provider, secret),
        status=row.status,
        status_detail=row.status_detail,
        used_by=list(used),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/guard-connections", response_model=list[GuardConnectionOut])
async def list_guard_connections(
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
    pages: paging.Pager = paging.pager(),
) -> list[GuardConnectionOut]:
    """The organisation's guard connections, by name (keys are never returned: only which are set)."""
    rows = (
        await session.scalars(
            select(ConnectionRow).where(ConnectionRow.org_id == user.org_id).order_by(ConnectionRow.name)
        )
    ).all()
    return [await _conn_out(session, request, r) for r in pages.window(rows, lambda r: r.id)]


@router.post("/guard-connections", response_model=GuardConnectionOut, status_code=201)
async def create_guard_connection(
    body: GuardConnectionIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> GuardConnectionOut:
    """Add a guard connection (admins). Its key is kept encrypted with the organisation's data key."""
    config = _checked(body.provider, body.config, _public_only(request))
    secret = _secret(body.provider, body.secret)
    row = ConnectionRow(
        id=new_id("gcn"),
        org_id=user.org_id,
        name=body.name,
        provider=body.provider,
        config=config,
        secret_enc=await guard_connections.encrypt(session, request.app.state.keyring, user.org_id, secret),
        status="untested",
        created_by=user.id if await session.get(AppUser, user.id) else None,
    )
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise Conflict(f"the organisation has a guard connection named '{body.name}' already") from None
    await session.refresh(row)
    _forget(request, user.org_id)
    note(request, connection=row.name, provider=row.provider, secrets=sorted(secret))
    return await _conn_out(session, request, row, secret)


@router.patch("/guard-connections/{conn_id}", response_model=GuardConnectionOut)
async def update_guard_connection(
    conn_id: str,
    body: GuardConnectionPatch,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> GuardConnectionOut:
    """Rename a guard connection, change its settings or set its keys (one left out stays). A change makes it
    untested. Changing where it sends text needs its key again: a key must not follow it to another address."""
    row = await _conn_row(session, user.org_id, conn_id)
    keyring = request.app.state.keyring
    secret = await guard_connections.decrypt(session, keyring, user.org_id, row)
    given = _secret(row.provider, {k: v for k, v in (body.secret or {}).items() if v}) if body.secret else {}
    if body.secret is not None:
        secret = {k: v for k, v in {**secret, **body.secret}.items() if v}
    if body.config is not None:
        config = _checked(row.provider, body.config, _public_only(request))
        moved = any(config.get(k) != (row.config or {}).get(k) for k in ("endpoint", "url", "region"))
        if moved and secret and not given:
            raise InvalidInput("to change where it sends text, enter its key again: the key goes with the text")
        row.config = config
    if body.name is not None:
        row.name = body.name
    row.secret_enc = await guard_connections.encrypt(session, keyring, user.org_id, secret)
    row.status, row.status_detail = "untested", None
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise Conflict(f"the organisation has a guard connection named '{body.name}' already") from None
    await session.refresh(row)
    _forget(request, user.org_id)
    note(request, connection=row.name, provider=row.provider, secrets_changed=sorted((body.secret or {}).keys()))
    return await _conn_out(session, request, row, secret)


@router.delete("/guard-connections/{conn_id}", status_code=204)
async def delete_guard_connection(
    conn_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Delete a guard connection no guard uses. External safety check blocks that name it stop their runs until
    another has its name."""
    row = await _conn_row(session, user.org_id, conn_id)
    used = (await session.scalars(select(OrgGuard.name).where(OrgGuard.connection_id == row.id))).all()
    if used:
        raise Conflict(
            f"the guard connection '{row.name}' is used by {', '.join(repr(u) for u in used)}: "
            "change or delete those guards first"
        )
    note(request, connection=row.name, provider=row.provider)
    await session.delete(row)
    await session.commit()
    _forget(request, user.org_id)
    return Response(status_code=204)


@router.post("/guard-connections/{conn_id}/test", response_model=GuardTestOut)
async def test_guard_connection(
    conn_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> GuardTestOut:
    """Send the service a harmless test sentence and check that it answers (admins)."""
    row = await _conn_row(session, user.org_id, conn_id)
    secret = await guard_connections.decrypt(session, request.app.state.keyring, user.org_id, row)
    conn = guards.GuardConnection(row.name, row.provider, dict(row.config or {}), secret, id=row.id)
    service = request.app.state.org_guards
    try:
        made: Any = guards.provider(
            row.provider, None, conn, public_only=_public_only(request), transport=service.transport
        )
    except guards.GuardUnavailable as exc:
        made = exc
    d = await guards.decide(made, PROBE, "input", action="flag", timeout_s=float(conn.config.get("timeout_s") or 5))
    error = d.error if d.outcome == "error" else None
    row.status, row.status_detail = ("failed", (error or "")[:500]) if error else ("ok", None)
    await session.commit()
    note(request, connection=row.name, ok=error is None)
    return GuardTestOut(ok=error is None, error=error, latency_ms=d.latency_ms)


# ------------------------------------------------------------------------------------------------ guards ---
class GuardSettings(BaseModel):
    """What a built-in provider looks for; the others take their settings from their connection."""

    types: list[Literal[guardrails.ALL_PII_TYPES]] | None = Field(  # type: ignore[valid-type]
        default=None,
        description="pii: the kinds of personal data to look for (default: the six a Hide personal data block uses)",
    )
    strategy: Literal["redact", "mask", "hash"] | None = Field(
        default=None, description="pii: how to hide what it finds"
    )
    categories: list[Literal[guardrails.MODERATION_CATEGORIES]] | None = Field(  # type: ignore[valid-type]
        default=None, description="moderation: the kinds of harmful content to look for (default: all)"
    )
    threshold: float | None = Field(
        default=None, ge=0, le=1, description="injection, moderation: how sure, 0 to 1 (0.5)"
    )


class OrgGuardIn(BaseModel):
    name: Name = Field(description="shown when it blocks something, e.g. No customer data in answers")
    description: str = Field("", max_length=500)
    stage: Stage = Field(
        description="input: what people send in; output: what the AI sends out (its answers, and what steps send); "
        "tool_result: what tools give an agent and what steps bring in; retrieval: what knowledge searches find"
    )
    provider: Provider = Field(description="pii, injection or moderation (built in), or an outside service")
    connection_id: str | None = Field(None, description="an outside provider's guard connection")
    settings: GuardSettings = Field(GuardSettings(), description="what a built-in provider looks for")
    action: Action = Field(description="block: stop it; redact: hide what was found; flag: note it and go on")
    environments: list[EnvName] = Field(
        default_factory=list,
        max_length=20,
        description="where it applies: deployment environments, and 'draft' for draft runs; []: everywhere",
    )
    projects: list[Annotated[str, StringConstraints(max_length=100)]] = Field(
        default_factory=list, max_length=100, description="the projects it applies to; []: all"
    )
    fail_open: bool = Field(
        False, description="when its service cannot answer: true lets the text through, false (safer) stops it"
    )
    enabled: bool = True


class OrgGuardOut(OrgGuardIn):
    id: str
    provider_label: str
    connection_name: str | None
    created_at: datetime
    updated_at: datetime


async def _guard_row(session: AsyncSession, org_id: str, guard_id: str) -> OrgGuard:
    row = await session.get(OrgGuard, guard_id)
    if row is None or row.org_id != org_id:
        raise NotFound(f"guard '{guard_id}' not found")
    return row


async def _guard_out(session: AsyncSession, row: OrgGuard) -> OrgGuardOut:
    conn = await session.get(ConnectionRow, row.connection_id) if row.connection_id else None
    return OrgGuardOut.model_validate(
        dict(
            id=row.id,
            name=row.name,
            description=row.description,
            stage=row.stage,
            provider=row.provider,
            connection_id=row.connection_id,
            settings=GuardSettings.model_validate(row.settings or {}),
            action=row.action,
            environments=list(row.environments or []),
            projects=list(row.projects or []),
            fail_open=row.fail_open,
            enabled=row.enabled,
            provider_label=guards.PROVIDER_NAMES[row.provider],
            connection_name=conn.name if conn else None,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
    )


async def _checked_guard(session: AsyncSession, org_id: str, body: OrgGuardIn) -> dict[str, Any]:
    if body.provider in guards.EXTERNAL:
        if not body.connection_id:
            raise InvalidInput(f"a {guards.PROVIDER_NAMES[body.provider]} guard needs a guard connection")
        conn = await session.get(ConnectionRow, body.connection_id)
        if conn is None or conn.org_id != org_id:
            raise InvalidInput(f"guard connection '{body.connection_id}' not found")
        if conn.provider != body.provider:
            raise InvalidInput(f"'{conn.name}' is a {guards.PROVIDER_NAMES[conn.provider]} connection")
    elif body.connection_id:
        raise InvalidInput("a built-in guard takes no connection")
    can_redact = body.provider in ("pii", "presidio", "bedrock", "webhook")
    if body.action == "redact" and not can_redact:
        raise InvalidInput(f"{guards.PROVIDER_NAMES[body.provider]} cannot hide what it finds: block or flag")
    if body.projects:
        known = set(
            (
                await session.scalars(select(Project.id).where(Project.org_id == org_id, Project.id.in_(body.projects)))
            ).all()
        )
        if missing := [p for p in body.projects if p not in known]:
            raise InvalidInput(f"no project {', '.join(missing)} in this organisation")
    data = body.model_dump()
    data["settings"] = body.settings.model_dump(exclude_none=True)
    data["environments"] = list(dict.fromkeys(body.environments))
    data["projects"] = list(dict.fromkeys(body.projects))
    return data


@router.get("/guards", response_model=list[OrgGuardOut])
async def list_org_guards(
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
    pages: paging.Pager = paging.pager(),
) -> list[OrgGuardOut]:
    """The organisation's guards: checked on every run they cover, whatever the workflow says."""
    rows = (await session.scalars(select(OrgGuard).where(OrgGuard.org_id == user.org_id).order_by(OrgGuard.name))).all()
    return [await _guard_out(session, r) for r in pages.window(rows, lambda r: r.id)]


@router.post("/guards", response_model=OrgGuardOut, status_code=201)
async def create_org_guard(
    body: OrgGuardIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> OrgGuardOut:
    """Add a guard (admins). The next run start on this server checks it."""
    data = await _checked_guard(session, user.org_id, body)
    row = OrgGuard(
        id=new_id("ogd"),
        org_id=user.org_id,
        created_by=user.id if await session.get(AppUser, user.id) else None,
        **data,
    )
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise Conflict(f"the organisation has a guard named '{body.name}' already") from None
    await session.refresh(row)
    _forget(request, user.org_id)
    note(request, target=f"guard_id={row.id}", name=row.name, stage=row.stage, provider=row.provider, action=row.action)
    return await _guard_out(session, row)


@router.put("/guards/{guard_id}", response_model=OrgGuardOut)
async def replace_org_guard(
    guard_id: str,
    body: OrgGuardIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> OrgGuardOut:
    """Change a guard (admins): the whole of it."""
    row = await _guard_row(session, user.org_id, guard_id)
    for k, v in (await _checked_guard(session, user.org_id, body)).items():
        setattr(row, k, v)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise Conflict(f"the organisation has a guard named '{body.name}' already") from None
    await session.refresh(row)
    _forget(request, user.org_id)
    note(request, target=f"guard_id={row.id}", name=row.name, stage=row.stage, action=row.action, enabled=row.enabled)
    return await _guard_out(session, row)


@router.delete("/guards/{guard_id}", status_code=204)
async def delete_org_guard(
    guard_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Delete a guard (admins); its past decisions stay on the Safety page."""
    row = await _guard_row(session, user.org_id, guard_id)
    note(request, target=f"guard_id={row.id}", name=row.name)
    await session.delete(row)
    await session.commit()
    _forget(request, user.org_id)
    return Response(status_code=204)


class GuardTryIn(BaseModel):
    text: str = Field(min_length=1, max_length=20_000, description="a sample text to check (not kept)")


class GuardTryOut(BaseModel):
    outcome: Outcome
    blocked: bool
    categories: list[str]
    reasons: list[str]
    text: str = Field(description="the text as it would go on (with what was found hidden, when it redacts)")
    latency_ms: int


@router.post("/guards/{guard_id}/try", response_model=GuardTryOut)
async def try_org_guard(
    guard_id: str,
    body: GuardTryIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> GuardTryOut:
    """Check a sample text with a guard, as it would at its stage (admins): nothing is kept or counted."""
    row = await _guard_row(session, user.org_id, guard_id)
    conn_row = await session.get(ConnectionRow, row.connection_id) if row.connection_id else None
    conn = None
    if conn_row is not None:
        secret = await guard_connections.decrypt(session, request.app.state.keyring, user.org_id, conn_row)
        conn = guards.GuardConnection(conn_row.name, conn_row.provider, dict(conn_row.config or {}), secret)
    try:
        made: Any = guards.provider(
            row.provider,
            row.settings,
            conn,
            public_only=_public_only(request),
            transport=request.app.state.org_guards.transport,
        )
    except guards.GuardUnavailable as exc:
        made = exc
    d = await guards.decide(made, body.text, row.stage, action=row.action, fail_open=row.fail_open)
    return GuardTryOut(
        outcome=d.outcome,
        blocked=d.blocked,
        categories=d.categories,
        reasons=d.reasons,
        text=d.text,
        latency_ms=d.latency_ms,
    )


# --------------------------------------------------------------------------------------------- decisions ---
class GuardEventOut(BaseModel):
    id: str
    at: datetime
    guard: str = Field(description="the organisation guard's name, or the safety block's")
    guard_id: str | None
    source: Literal["org", "block"] = Field(description="org: an organisation guard; block: a workflow's safety block")
    stage: str
    provider: str
    outcome: Outcome
    categories: list[str] = Field(description="what kinds of problem it found (never the text)")
    latency_ms: int | None
    project_id: str | None
    workflow_id: str | None
    deployment_id: str | None
    run_id: str | None


class GuardCount(BaseModel):
    guard: str
    source: str
    stage: str
    outcome: Outcome
    count: int


class GuardEventsOut(BaseModel):
    since: datetime
    counts: list[GuardCount] = Field(description="decisions since `since`, by guard, stage and outcome")
    events: list[GuardEventOut] = Field(description="the newest decisions, newest first")


@router.get("/guards/events", response_model=GuardEventsOut)
async def org_guard_events(
    days: int = Query(7, ge=1, le=365, description="how far back the counts go"),
    outcome: Outcome | None = Query(None),
    stage: str | None = Query(None, max_length=20),
    limit: int = Query(100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> GuardEventsOut:
    """What the guards decided: counts by guard, stage and outcome, and the newest decisions (never a checked text).
    Kept as long as the organisation keeps conversations."""
    since = datetime.now(UTC) - timedelta(days=days)
    where = [GuardEvent.org_id == user.org_id, GuardEvent.created_at >= since]
    if stage:
        where.append(GuardEvent.stage == stage)
    grouped = (
        await session.execute(
            select(GuardEvent.guard, GuardEvent.source, GuardEvent.stage, GuardEvent.outcome, func.count())
            .where(*where)
            .group_by(GuardEvent.guard, GuardEvent.source, GuardEvent.stage, GuardEvent.outcome)
        )
    ).all()
    if outcome:
        where.append(GuardEvent.outcome == outcome)
    rows = (
        await session.scalars(
            select(GuardEvent).where(*where).order_by(GuardEvent.created_at.desc(), GuardEvent.id.desc()).limit(limit)
        )
    ).all()
    return GuardEventsOut(
        since=since,
        counts=[
            GuardCount.model_validate(dict(guard=g, source=s, stage=st, outcome=o, count=n))
            for g, s, st, o, n in grouped
        ],
        events=[
            GuardEventOut.model_validate(
                dict(
                    id=r.id,
                    at=r.created_at,
                    guard=r.guard,
                    guard_id=r.guard_id,
                    source=r.source,
                    stage=r.stage,
                    provider=r.provider,
                    outcome=r.outcome,
                    categories=list(r.categories or []),
                    latency_ms=r.latency_ms,
                    project_id=r.project_id,
                    workflow_id=r.workflow_id,
                    deployment_id=r.deployment_id,
                    run_id=r.run_id,
                )
            )
            for r in rows
        ],
    )


# ---------------------------------------------------------------------------------------------- pickers ---
class Choice(BaseModel):
    value: str
    label: str


class GuardOptionsOut(BaseModel):
    """Everything the Safety page offers to pick from, in plain words."""

    stages: list[Choice]
    providers: list[Choice]
    actions: list[Choice]
    pii_types: list[Choice]
    pii_defaults: list[str]
    moderation_categories: list[Choice]
    azure_categories: list[str]
    presidio_entities: list[str]
    draft: str = Field(description="the environment name that means draft runs")
    can_redact: list[str] = Field(description="the providers that can hide what they find")


PRESIDIO_ENTITIES = [
    "PERSON",
    "LOCATION",
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "CREDIT_CARD",
    "IBAN_CODE",
    "IP_ADDRESS",
    "US_SSN",
    "UK_NHS",
    "UK_NINO",
    "MEDICAL_LICENSE",
    "DATE_TIME",
    "NRP",
    "URL",
    "US_PASSPORT",
    "US_DRIVER_LICENSE",
]


@router.get("/guards/options", response_model=GuardOptionsOut)
async def org_guard_options() -> GuardOptionsOut:
    """The stages, providers, actions and kinds a guard may be set to, for the Safety page's pickers."""
    return GuardOptionsOut(
        stages=[Choice(value=s, label=guards.STAGE_NAMES[s]) for s in guards.STAGES],
        providers=[Choice(value=p, label=guards.PROVIDER_NAMES[p]) for p in guards.PROVIDERS],
        actions=[
            Choice(value="block", label="Stop it"),
            Choice(value="redact", label="Hide what was found"),
            Choice(value="flag", label="Note it and go on"),
        ],
        pii_types=[Choice(value=t, label=guardrails.PII_NAMES[t]) for t in guardrails.ALL_PII_TYPES],
        pii_defaults=list(guardrails.PII_TYPES),
        moderation_categories=[
            Choice(value=c, label=guardrails.CATEGORY_NAMES[c]) for c in guardrails.MODERATION_CATEGORIES
        ],
        azure_categories=list(azure.CATEGORIES),
        presidio_entities=PRESIDIO_ENTITIES,
        draft=DRAFT,
        can_redact=["pii", "presidio", "bedrock", "webhook"],
    )
