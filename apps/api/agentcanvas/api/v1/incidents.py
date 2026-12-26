"""The organisation's AI incident register (AIQ-11, services/incidents.py): Settings > AI incidents. Everyone in the
organisation reads it; admins write incidents down, open or dismiss the server's drafts, and record what was found,
what was done and when a serious one was reported to the authority. Incidents are never deleted."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import AiIncident, Deployment
from agentcanvas.db.repositories import ScopeRepo
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.services import incidents

router = APIRouter(prefix="/org", tags=["AI incidents"])

Status = Literal["draft", "open", "closed", "dismissed"]
Severity = Literal["low", "medium", "high", "critical"]
Source = Literal["manual", "rollback", "eval_alert", "guard_spike"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=10_000)]
Ref = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class IncidentIn(BaseModel):
    title: Title
    description: LongText = ""
    severity: Severity = "medium"
    serious: bool = Field(
        default=False,
        description="a serious incident (harm to health, safety or fundamental rights, to property or the environment, "
        "or a disruption of critical infrastructure): reported to the authority within 15 days",
    )
    deployment_id: str | None = Field(default=None, description="the AI system (deployment) it is about")
    occurred_at: datetime | None = Field(default=None, description="when it happened (default: now)")


class IncidentPatch(BaseModel):
    """What changes; fields left out stay."""

    title: Title | None = None
    description: LongText | None = None
    severity: Severity | None = None
    serious: bool | None = None
    status: Status | None = None
    root_cause: LongText | None = None
    actions: LongText | None = Field(default=None, description="what was done about it")
    occurred_at: datetime | None = None
    reported_at: datetime | None = Field(default=None, description="when it was reported to the authority")
    authority_ref: Ref | None = Field(default=None, description="the authority's reference")


class IncidentOut(BaseModel):
    id: str
    title: str
    description: str
    severity: Severity
    serious: bool
    status: Status
    source: Source
    source_ref: str | None
    deployment_id: str | None
    workflow_id: str | None
    environment: str | None
    root_cause: str
    actions: str
    authority_ref: str | None
    occurred_at: datetime
    reported_at: datetime | None
    closed_at: datetime | None
    report_due: datetime | None = Field(description="a serious incident not reported yet: report it by then")
    created_by: str | None = Field(description="who wrote it down (null: drafted by the server)")
    updated_by: str | None
    created_at: datetime
    updated_at: datetime


class IncidentPage(BaseModel):
    items: list[IncidentOut]
    next_cursor: str | None = None


def _out(i: AiIncident) -> IncidentOut:
    return IncidentOut(
        id=i.id, title=i.title, description=i.description, severity=i.severity, status=i.status,  # type: ignore[arg-type]
        serious=i.serious, source=i.source, source_ref=i.source_ref, deployment_id=i.deployment_id,  # type: ignore[arg-type]
        workflow_id=i.workflow_id, environment=i.environment, root_cause=i.root_cause, actions=i.actions,
        authority_ref=i.authority_ref, occurred_at=i.occurred_at, reported_at=i.reported_at, closed_at=i.closed_at,
        report_due=incidents.report_due(i), created_by=i.created_by, updated_by=i.updated_by,
        created_at=i.created_at, updated_at=i.updated_at,
    )  # fmt: skip


async def _row(session: AsyncSession, org_id: str, incident_id: str) -> AiIncident:
    row = await session.get(AiIncident, incident_id)
    if row is None or row.org_id != org_id:
        raise NotFound(f"incident '{incident_id}' not found")
    return row


@router.get("/incidents", response_model=IncidentPage)
async def list_incidents(
    status: Status | None = None,
    deployment_id: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = paging.cursor_query(),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> IncidentPage:
    """The register, newest first; filtered by status or deployment."""
    q = select(AiIncident).where(AiIncident.org_id == user.org_id)
    if status is not None:
        q = q.where(AiIncident.status == status)
    if deployment_id is not None:
        q = q.where(AiIncident.deployment_id == deployment_id)
    if cursor:
        await paging.check_cursor(session, cursor, AiIncident.id == cursor, AiIncident.org_id == user.org_id)
        q = q.where(AiIncident.id < cursor)
    rows = (await session.scalars(q.order_by(AiIncident.id.desc()).limit(limit + 1))).all()
    found, next_cursor = paging.page(rows, limit, lambda r: r.id)
    return IncidentPage(items=[_out(r) for r in found], next_cursor=next_cursor)


@router.post("/incidents", response_model=IncidentOut, status_code=201)
async def create_incident(
    body: IncidentIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> IncidentOut:
    """Write an incident down (it is open at once)."""
    dep = None
    if body.deployment_id is not None:
        if await ScopeRepo(session).org_of("deployment", body.deployment_id) != user.org_id:
            raise NotFound(f"deployment '{body.deployment_id}' not found")
        dep = await session.get(Deployment, body.deployment_id)
    now = datetime.now(UTC)
    row = AiIncident(
        id=new_id("inc"), org_id=user.org_id, deployment_id=dep.id if dep else None,
        workflow_id=dep.workflow_id if dep else None, environment=dep.environment if dep else None, title=body.title,
        description=body.description, severity=body.severity, serious=body.serious, status="open", source="manual",
        occurred_at=body.occurred_at or now, created_by=user.id, updated_by=user.id, created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(row)
    await session.commit()
    note(request, target=f"incident_id={row.id}", severity=row.severity, serious=row.serious,
         deployment_id=row.deployment_id)  # fmt: skip
    return _out(row)


@router.get("/incidents/{incident_id}", response_model=IncidentOut)
async def get_incident(
    incident_id: str, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> IncidentOut:
    return _out(await _row(session, user.org_id, incident_id))


def _not_yet(when: datetime) -> bool:
    """Whether that day has not begun anywhere: the web app sends the day (noon UTC), and it begins 14 hours before
    UTC's in the easternmost time zone."""
    at = when.replace(tzinfo=UTC) if when.tzinfo is None else when.astimezone(UTC)
    return at.date() > (datetime.now(UTC) + timedelta(hours=14)).date()


@router.patch("/incidents/{incident_id}", response_model=IncidentOut)
async def update_incident(
    incident_id: str,
    body: IncidentPatch,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> IncidentOut:
    """Open or dismiss a draft, close an incident (or open it again), and record what was found and done. A serious
    incident is closed only once it was reported (`reported_at`)."""
    if body.reported_at is not None and _not_yet(body.reported_at):
        raise InvalidInput("the day it was reported to the authority is in the future")
    row = await _row(session, user.org_id, incident_id)
    before = row.status
    changed = sorted(body.model_fields_set)
    for field in body.model_fields_set:
        value = getattr(body, field)
        if value is None and field in ("title", "description", "severity", "serious", "status", "root_cause",
                                       "actions", "occurred_at"):  # fmt: skip
            continue  # these cannot be emptied
        setattr(row, field, value)
    if row.status == "dismissed" and before not in ("draft", "dismissed"):
        raise InvalidInput("only a draft is dismissed: close an incident that was opened")
    if row.status == "draft" and before != "draft":
        raise InvalidInput("an incident that was opened does not go back to draft")
    if row.status == "closed" and row.serious and row.reported_at is None:
        raise InvalidInput("a serious incident is reported to the authority before it is closed: set reported_at")
    now = datetime.now(UTC)
    if row.status in ("closed", "dismissed") and before not in ("closed", "dismissed"):
        row.closed_at = now
    elif row.status in ("draft", "open"):
        row.closed_at = None
    row.updated_by, row.updated_at = user.id, now
    await session.commit()
    note(request, target=f"incident_id={row.id}", changed=changed, status=row.status, serious=row.serious)
    return _out(row)
