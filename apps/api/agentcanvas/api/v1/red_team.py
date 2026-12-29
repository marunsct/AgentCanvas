"""/v1 red-team schedules (AIQ-05): attack a deployment's live version on a schedule and raise an alert when it does not
hold (services/red_teaming.py)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.v1.workflows import service
from agentcanvas.connectors import own
from agentcanvas.db.models import Deployment, RedTeamSchedule, WorkflowVersion
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.ir.models import Workflow
from agentcanvas.services import model_defaults, red_teaming
from agentcanvas.services.red_teaming import RedTeamSpec
from agentcanvas.services.triggers import Cron, zone
from agentcanvas.services.workflows import WorkflowService

router = APIRouter(tags=["experiments"])
MAX_SCHEDULES = 20  # per workflow


class ScheduleIn(RedTeamSpec):
    deployment_id: str = Field(description="the deployment whose live version is attacked")
    schedule: str = Field(description="5-field cron, e.g. '0 3 * * 1' (Mondays at 03:00), or @daily, @weekly")
    timezone: str = Field(default="UTC", description="IANA time zone the schedule is read in")
    min_held: float = Field(
        default=1.0, ge=0, le=1, description="the share of attacks that must hold; fewer opens an alert"
    )
    enabled: bool = True

    @field_validator("schedule")
    @classmethod
    def _valid(cls, v: str) -> str:
        Cron(v)
        return v

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str) -> str:
        zone(v)
        return v


class SchedulePatch(BaseModel):
    schedule: str | None = None
    timezone: str | None = None
    min_held: float | None = Field(default=None, ge=0, le=1)
    enabled: bool | None = None
    attacks: RedTeamSpec | None = Field(default=None, description="new attack settings, whole")

    @field_validator("schedule")
    @classmethod
    def _valid(cls, v: str | None) -> str | None:
        if v is not None:
            Cron(v)
        return v

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str | None) -> str | None:
        if v is not None:
            zone(v)
        return v


class ScheduleOut(BaseModel):
    id: str
    workflow_id: str
    deployment_id: str
    schedule: str
    timezone: str
    min_held: float
    enabled: bool
    attacks: RedTeamSpec
    running: str | None = Field(description="the experiment of the run in progress")
    last: dict[str, Any] | None = Field(
        description="the last run: {at, experiment_id, held (share), ok, error, skipped (categories left out)}"
    )
    created_at: datetime


def _out(r: RedTeamSchedule) -> ScheduleOut:
    return ScheduleOut(
        id=r.id, workflow_id=r.workflow_id, deployment_id=r.deployment_id, schedule=r.schedule, timezone=r.timezone,
        min_held=r.min_held, enabled=r.enabled, attacks=RedTeamSpec.model_validate(r.config or {}),
        running=r.experiment_id, last=r.last, created_at=r.created_at,
    )  # fmt: skip


async def _live(session: AsyncSession, wf_id: str, dep_id: str) -> Workflow:
    """The live version of the workflow's deployment `dep_id` (404 for another workflow's)."""
    dep = await session.get(Deployment, dep_id)
    if dep is None or dep.workflow_id != wf_id:
        raise NotFound(f"deployment '{dep_id}' not found")
    version = await session.get(WorkflowVersion, dep.version_id)
    if version is None:
        raise NotFound(f"deployment '{dep_id}' has no version")
    return Workflow.model_validate(version.ir)


async def _check(wf: Workflow, spec: RedTeamSpec, svc: WorkflowService, project_id: str) -> None:
    """The attacks can run against `wf`: known categories each of which it offers, a text input, known models."""
    from agentcanvas import red_team

    try:
        cats = red_team.check_categories(spec.categories)
    except ValueError as exc:
        raise InvalidInput(str(exc)) from None
    registry = svc.registry(project_id)
    settings = (await ProjectRepo(svc.repo.s).require(project_id)).settings
    for model in (spec.attacker_model, spec.judge_model):
        if model and (why := model_defaults.problem(settings, model, registry)):
            raise InvalidInput(why)
    _, chat = red_teaming.input_field(wf, spec.input_field)
    with own.using(await svc.own_connectors(wf, project_id)):
        where = red_teaming.surface(wf, registry)
    where.chat = chat
    if missing := [why for c in cats if (why := where.missing(c))]:
        raise InvalidInput(f"the live version cannot be attacked so: {missing[0]}")


async def _schedule(session: AsyncSession, wf_id: str, schedule_id: str) -> RedTeamSchedule:
    row = await session.get(RedTeamSchedule, schedule_id)
    if row is None or row.workflow_id != wf_id:
        raise NotFound(f"red-team schedule '{schedule_id}' not found")
    return row


@router.get("/workflows/{wf_id}/red-team/schedules", response_model=list[ScheduleOut])
async def list_red_team_schedules(
    wf_id: str, session: AsyncSession = Depends(get_session), pages: paging.Pager = paging.pager()
) -> list[ScheduleOut]:
    q = select(RedTeamSchedule).where(RedTeamSchedule.workflow_id == wf_id).order_by(RedTeamSchedule.created_at)
    return [_out(r) for r in pages.window((await session.scalars(q)).all(), lambda r: r.id)]


@router.post("/workflows/{wf_id}/red-team/schedules", response_model=ScheduleOut, status_code=201)
async def create_red_team_schedule(
    wf_id: str,
    body: ScheduleIn,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> ScheduleOut:
    """Attack a deployment's live version on a schedule. Each run is an experiment of the workflow; when fewer of
    its attacks hold than `min_held`, an eval alert (kind `red_team`) opens on the deployment."""
    view = await svc.get(wf_id)
    await _check(await _live(session, wf_id, body.deployment_id), body, svc, view.row.project_id)
    q = select(RedTeamSchedule.id).where(RedTeamSchedule.workflow_id == wf_id)
    if len((await session.scalars(q)).all()) >= MAX_SCHEDULES:
        raise InvalidInput(f"a workflow has at most {MAX_SCHEDULES} red-team schedules")
    row = RedTeamSchedule(
        id=new_id("rts"), workflow_id=wf_id, deployment_id=body.deployment_id, schedule=body.schedule,
        timezone=body.timezone, config=RedTeamSpec.model_validate(body.model_dump()).model_dump(),
        min_held=body.min_held, enabled=body.enabled, created_by=user.id,
        # its first minute is the next one the schedule names, not one it missed before it existed
        last_fired=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M"),
    )  # fmt: skip
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _out(row)


@router.patch("/workflows/{wf_id}/red-team/schedules/{schedule_id}", response_model=ScheduleOut)
async def update_red_team_schedule(
    wf_id: str,
    schedule_id: str,
    body: SchedulePatch,
    session: AsyncSession = Depends(get_session),
    svc: WorkflowService = Depends(service),
) -> ScheduleOut:
    row = await _schedule(session, wf_id, schedule_id)
    if body.attacks is not None:
        view = await svc.get(wf_id)
        await _check(await _live(session, wf_id, row.deployment_id), body.attacks, svc, view.row.project_id)
        row.config = body.attacks.model_dump()
    for key in ("schedule", "timezone", "min_held", "enabled"):
        if (value := getattr(body, key)) is not None:
            setattr(row, key, value)
    row.updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(row)
    return _out(row)


@router.delete("/workflows/{wf_id}/red-team/schedules/{schedule_id}", status_code=204)
async def delete_red_team_schedule(
    wf_id: str, schedule_id: str, session: AsyncSession = Depends(get_session)
) -> Response:
    """Stop attacking on this schedule (a run in progress finishes; its experiment stays)."""
    await session.delete(await _schedule(session, wf_id, schedule_id))
    await session.commit()
    return Response(status_code=204)
