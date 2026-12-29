"""The service operator's API (OPS-7a, `services/operator.py`): every organisation on this server, its usage and
quotas, suspending and resuming it, and time-boxed support access. Only for the people in
`AGENTCANVAS_OPERATOR_EMAILS`, signed in or with an API token they made for this API alone (scope `operator`,
SEC-5; 403 for everyone else, and for every other API token). Their organisation role
does not matter: these routes need no permission of an organisation (`security/permissions.py`), the operator check
is theirs. Cross-organisation reads widen this router's own session (`rls.all_tenants`) and nothing else; every call
is recorded in the audit log of the organisation it concerns.

Also the public status of the service (`GET /v1/status`), for a status page: no detail, no version.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, StringConstraints, create_model
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_read_session, get_session, refuse_token
from agentcanvas.db import rls
from agentcanvas.errors import Conflict, InvalidInput
from agentcanvas.services import operator, org_settings
from agentcanvas.services.org_settings import OrgLimits

router = APIRouter(prefix="/operator", tags=["operator"])
public_router = APIRouter(tags=["operator"])


async def operator_only(request: Request, user: CurrentUser = Depends(current_user)) -> CurrentUser:
    operator.require(request.app.state.settings, user)
    return user


def _widened(session: AsyncSession):
    return rls.all_tenants(session, "the operator API reads and changes every organisation (api/v1/operator.py)")


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


class OrgSummary(BaseModel):
    id: str
    name: str
    status: Literal["active", "suspended", "deleting", "deleted", "closed_in_matura"] = Field(
        description="suspended: by an operator; deleting: its admin asked for its deletion (grace period)"
    )
    created_at: datetime
    members: int
    projects: int


class OrgIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    admin_email: str | None = Field(
        None, pattern=r"^[^@\s]+@[^@\s]+$", max_length=320,
        description="invited as its first admin: they join at their first verified sign-in",
    )  # fmt: skip


class OperatorMember(BaseModel):
    user_id: str
    email: str
    role: str
    custom_role: str | None
    accepted: bool
    deactivated: bool
    support_until: datetime | None = Field(description="an operator's support access, until then")


class OperatorProject(BaseModel):
    id: str
    name: str
    created_at: datetime


class Suspension(BaseModel):
    at: datetime
    by: str | None = Field(description="the operator's email")
    reason: str | None


class StorageBytes(BaseModel):
    files: int = Field(description="files attached to runs")
    exports: int = Field(description="organisation export archives waiting to be downloaded")


class OrgDetail(OrgSummary):
    members_list: list[OperatorMember]
    projects_list: list[OperatorProject]
    runs_30d: int = Field(description="runs started in the last 30 days")
    running: int
    queued: int = Field(description="runs waiting for a slot (the concurrent-run limit)")
    oldest_queued_seconds: int | None
    spend_today_usd: float = Field(description="runs and model calls outside runs, this UTC day")
    spend_month_usd: float = Field(description="likewise, this calendar month (UTC)")
    storage_bytes: StorageBytes
    quotas: dict[str, float] = Field(description="the operator's ceilings for this organisation")
    limits: dict[str, float] = Field(
        description="what applies now: the lowest of the server's, the operator's and its own"
    )
    suspended: Suspension | None
    delete_after: datetime | None = Field(description="when its deletion (asked for by its admin) happens")


OperatorQuotas = create_model(
    "OperatorQuotas",
    __doc__="The operator's ceilings for one organisation, below the server's; a field left out or null: none.",
    **{k: (OrgLimits.model_fields[k].annotation, OrgLimits.model_fields[k]) for k in org_settings.CEILINGS},  # type: ignore[call-overload]
)


class QuotasOut(BaseModel):
    quotas: dict[str, float]
    limits: dict[str, float] = Field(description="what applies now")


class SuspendIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] = Field(
        description="shown to the organisation's members"
    )


class SuspendOut(BaseModel):
    status: Literal["suspended"] = "suspended"
    stopped_runs: int


class SupportIn(BaseModel):
    hours: float = Field(4, gt=0, le=operator.MAX_SUPPORT_HOURS, description="how long the seat lasts")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] = Field(
        description="shown to the organisation's admins"
    )


class SupportOut(BaseModel):
    org_id: str
    role: Literal["viewer"] = "viewer"
    until: datetime = Field(description="act in it with X-Org-Id until then; it ends by itself")


class UsageRow(BaseModel):
    org_id: str
    org_name: str
    project_id: str | None = None
    project_name: str | None = None
    day: str | None = Field(None, description="a UTC day, 2026-12-24 (group_by=day)")
    runs: int
    tokens_in: int
    tokens_out: int
    cost_usd: float = Field(description="runs (as the spending report counts them)")
    other_calls: int = Field(description="model calls outside runs: the Copilot, AI judges")
    other_tokens_in: int
    other_tokens_out: int
    other_cost_usd: float
    total_cost_usd: float


class UsageOut(BaseModel):
    since: datetime
    until: datetime
    group_by: Literal["org", "project", "day"]
    rows: list[UsageRow]


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


# --------------------------------------------------------------------------------------------------- routes ----
@router.get("/orgs", response_model=list[OrgSummary])
async def operator_list_orgs(
    request: Request,
    response: Response,
    q: str | None = Query(None, max_length=200, description="part of a name or id"),
    limit: int = Query(100, ge=1, le=500),
    cursor: str | None = paging.cursor_query(),
    offset: int = Query(0, ge=0, deprecated=True, description="organisations to skip: use `cursor`"),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(operator_only),
) -> list[dict[str, Any]]:
    """Every organisation on this server, oldest first, a page at a time (the next page's cursor: `X-Next-Cursor`,
    `Link`)."""
    start = paging.int_cursor(cursor)
    start = offset if start is None else start
    async with _widened(session):
        found, more = paging.page(await operator.list_orgs(session, q, limit + 1, start), limit, lambda _: "")
    paging.next_link(request, response, str(start + limit) if more is not None else None)
    await operator.record(request.app.state.db, user.org_id, user.id, "operator_list_orgs", "organisations",
                          {"q": q, "count": len(found)}, _ip(request))  # fmt: skip
    return found


@router.post("/orgs", response_model=OrgSummary, status_code=201)
async def operator_create_org(
    body: OrgIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(operator_only),
) -> dict[str, Any]:
    """A new organisation, with a default project and, given an email, its first admin invited."""
    if request.app.state.settings.auth_mode == "matura":
        raise Conflict("organisations come from Matura in this sign-in mode")
    async with _widened(session):
        made = await operator.create_org(session, body.name, body.admin_email)
    note(request, org_id=made["id"], target=f"org_id={made['id']}", caller="operator", admin_email=body.admin_email)
    return made


@router.get("/orgs/{org_id}", response_model=OrgDetail)
async def operator_read_org(
    org_id: str, request: Request, session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(operator_only),
) -> dict[str, Any]:  # fmt: skip
    """One organisation: members, projects, runs, spending, storage, quotas and status."""
    async with _widened(session):
        found = await operator.org_detail(session, request.app.state.settings, org_id, datetime.now(UTC))
    await operator.record(request.app.state.db, org_id, user.id, "operator_read_org", f"org_id={org_id}", {},
                          _ip(request))  # fmt: skip
    return found


@router.put("/orgs/{org_id}/quotas", response_model=QuotasOut)
async def operator_set_quotas(
    org_id: str,
    body: OperatorQuotas,  # type: ignore[valid-type]
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(operator_only),
) -> QuotasOut:
    """Replace the operator's ceilings for the organisation: concurrent runs, run time, spending a day and a month,
    rate limits, actions a run, token lifetime, session timeouts. Each below the server's own (when it has one); the
    organisation's own values are cut to them at once, and it cannot set more."""
    server = request.app.state.settings
    ceilings = body.model_dump()  # type: ignore[attr-defined]
    for key, value in ceilings.items():
        top = getattr(server, key)
        if value is not None and top > 0 and value > top:
            raise InvalidInput(f"'{key}' is above the server's own ceiling ({top:g}, AGENTCANVAS_{key.upper()})")
    async with _widened(session):
        quotas = await operator.set_quotas(session, org_id, ceilings)
        org = await operator.get_org(session, org_id)
        effective = org_settings.effective(server, org.settings)
    request.app.state.org_settings.forget()
    request.app.state.spend_caps.forget()
    note(request, org_id=org_id, target=f"org_id={org_id}", caller="operator", quotas=quotas)
    return QuotasOut(quotas=quotas, limits={k: effective[k] for k in org_settings.CEILINGS})


@router.post("/orgs/{org_id}/suspend", response_model=SuspendOut)
async def operator_suspend_org(
    org_id: str,
    body: SuspendIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(operator_only),
) -> SuspendOut:
    """Suspend the organisation: every sign-in, API token, deployment key, share link, webhook and run start is
    refused (`organisation_suspended_by_operator`, with the reason), and its runs stop. Nothing is deleted."""
    by = operator.email_of(request.app.state.settings, user)
    async with _widened(session):
        stopped = await operator.suspend(session, request.app.state.runner, org_id, body.reason, by)
    note(request, org_id=org_id, target=f"org_id={org_id}", caller="operator", reason=body.reason, stopped=stopped)
    return SuspendOut(stopped_runs=stopped)


@router.post("/orgs/{org_id}/resume", status_code=204)
async def operator_resume_org(
    org_id: str, request: Request, session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(operator_only),
) -> Response:  # fmt: skip
    """Open a suspended organisation again (runs that were stopped stay stopped)."""
    async with _widened(session):
        await operator.resume(session, org_id)
    note(request, org_id=org_id, target=f"org_id={org_id}", caller="operator")
    return Response(status_code=204)


@router.post("/orgs/{org_id}/support-access", response_model=SupportOut, status_code=201)
async def operator_grant_support(
    org_id: str,
    body: SupportIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(operator_only),
) -> SupportOut:
    """A viewer seat for you in the organisation, for `hours` (at most 72): its admins see it among the members, with
    the reason, and may remove it. Then act in it with `X-Org-Id`; API tokens do not work with it, so one cannot
    ask for it either."""
    refuse_token(user, "take support access")
    async with _widened(session):
        until = await operator.grant_support(session, org_id, user.id, body.hours, body.reason, datetime.now(UTC))
    note(request, org_id=org_id, target=f"user_id={user.id}", caller="operator", reason=body.reason,
         until=until.isoformat())  # fmt: skip
    return SupportOut(org_id=org_id, until=until)


@router.delete("/orgs/{org_id}/support-access", status_code=204)
async def operator_end_support(
    org_id: str, request: Request, session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(operator_only),
) -> Response:  # fmt: skip
    """End your support access now."""
    async with _widened(session):
        await operator.end_support(session, org_id, user.id)
    note(request, org_id=org_id, target=f"user_id={user.id}", caller="operator")
    return Response(status_code=204)


@router.get("/usage", response_model=UsageOut, responses={200: {"content": {"text/csv": {}}}})
async def operator_usage(
    request: Request,
    since: datetime | None = Query(None, description="from this time (default: the first of this month, UTC)"),
    until: datetime | None = Query(None, description="up to this time (default: now)"),
    group_by: Literal["org", "project", "day"] = Query("org"),
    org_id: str | None = Query(None, description="one organisation only"),
    format: Literal["json", "csv"] = Query("json"),
    session: AsyncSession = Depends(get_read_session),
    user: CurrentUser = Depends(operator_only),
) -> Any:
    """What every organisation's runs and other model calls cost, for chargeback: per organisation, project or UTC
    day, counted as each organisation's spending report counts (`GET /v1/org/spending`). Read from the database's
    read-only copy when there is one (AGENTCANVAS_DATABASE_READ_URL)."""
    end = _utc(until) if until else datetime.now(UTC)
    start = _utc(since) if since else end.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start >= end:
        raise InvalidInput("'since' must be before 'until'")
    if end - start > timedelta(days=400):
        raise InvalidInput("ask for at most 400 days at a time")
    async with _widened(session):
        rows = await operator.usage(session, start, end, group_by, org_id)
    where = org_id or user.org_id
    await operator.record(request.app.state.db, where, user.id, "operator_usage", f"org_id={org_id}" if org_id
                          else "organisations", {"since": start.isoformat(), "until": end.isoformat(),
                          "group_by": group_by, "format": format, "rows": len(rows)}, _ip(request))  # fmt: skip
    if format == "csv":
        name = f"usage-{group_by}-{start.date().isoformat()}-{end.date().isoformat()}.csv"
        return Response(
            operator.usage_csv(rows, group_by), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
        )  # fmt: skip
    return {"since": start, "until": end, "group_by": group_by, "rows": rows}


# --------------------------------------------------------------------------------------------- public ----
class StatusOut(BaseModel):
    status: Literal["operational", "degraded", "unavailable"] = Field(
        description="degraded: running, but a part (the sandbox for workspace code, the blob store) does not answer"
    )
    checked_at: datetime


STATUS_KEEP_S = 10.0


@public_router.get("/status", response_model=StatusOut)
async def service_status(request: Request) -> StatusOut:
    """The service's status, for a status page or a monitor: anyone may ask, and the answer says nothing else (no
    version, no names). Worked out at most every few seconds whoever asks."""
    state = request.app.state
    kept = getattr(state, "status_kept", None)
    if kept is not None and time.monotonic() - kept[0] < STATUS_KEEP_S:
        return kept[1]

    async def database() -> None:
        async with state.db.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    status: Literal["operational", "degraded", "unavailable"] = "operational"
    try:
        await asyncio.wait_for(database(), 2)
    except Exception:  # noqa: BLE001 - any failure: unavailable
        status = "unavailable"
    if status == "operational":
        for check in (state.ready_checks.sandbox, state.ready_checks.blobs):
            try:
                await asyncio.wait_for(check(), 2)
            except Exception:  # noqa: BLE001 - reported as degraded, like /readyz
                status = "degraded"
    out = StatusOut(status=status, checked_at=datetime.now(UTC))
    state.status_kept = (time.monotonic(), out)
    return out
