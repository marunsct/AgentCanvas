"""What is live in a project: per workflow, its deployments, triggers and last run, read without any IR.

The home page's workflow list reads its status columns from this, and the Live page lists everything published,
scheduled or listening for webhooks. Only small columns are read: no draft IR, no version IR, no run events.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Deployment, DeploymentShare, Run, Thread, Trigger, WorkflowRow, WorkflowVersion
from agentcanvas.services.triggers import MINUTE, PRIVATE, Cron, zone

# runs that are not the workflow's own work: experiments, test cases, the Copilot's test runs, a rollout's shadows
NOT_COUNTED = ("test", "eval", "shadow")
LOOKAHEAD_DAYS = 366  # a schedule that does not fire within a year (30 February, say) shows no next run


def next_fire(schedule: str, timezone: str | None, after: datetime, days: int = LOOKAHEAD_DAYS) -> datetime | None:
    """The first UTC minute after `after` at which a cron trigger with this schedule and time zone fires; None when
    it does not fire within `days` days or the schedule is not valid (an old row written before a check existed)."""
    try:
        cron, tz = Cron(schedule), zone(timezone)
    except ValueError:
        return None
    minutes, hours = sorted(cron.fields[0]), sorted(cron.fields[1])
    day: date = after.astimezone(tz).date()
    for _ in range(days + 1):
        # the day matches (month, day of month, day of week) when its first listed hour and minute do
        if cron.matches(datetime(day.year, day.month, day.day, hours[0], minutes[0])):
            for h in hours:
                # a local time skipped by a clock change reads back as another time and does not fire; in an hour that
                # happens twice, both passes are candidates
                local = [datetime(day.year, day.month, day.day, h, m, tzinfo=tz) for m in minutes]
                for t in sorted({t.replace(fold=fold).astimezone(UTC) for t in local for fold in (0, 1)}):
                    if t > after and cron.fires_at(t, tz):
                        return t
        day += timedelta(days=1)
    return None


@dataclass
class LastRun:
    status: str
    started_at: datetime
    ended_at: datetime | None
    error: str | None


@dataclass
class LiveDeployment:
    id: str
    environment: str
    semver: str
    active: bool
    created_at: datetime
    ir_hash: str
    share_enabled: bool
    share_token: str | None  # kept in clear from before SEC-10 (until moved to `share_sealed`)
    share_sealed: bytes | None = None  # the link's token, encrypted with the organisation's data key
    version_id: str = ""


@dataclass
class LiveTrigger:
    id: str
    kind: str
    enabled: bool
    deployment_id: str | None
    config: dict[str, Any]
    last_fired: datetime | None
    last_run_id: str | None
    last_error: str | None
    failures: int
    next_run: datetime | None = None
    last_run_status: str | None = None


@dataclass
class WorkflowLive:
    id: str
    name: str
    version: int
    updated_at: datetime
    ir_hash: str
    deployments: list[LiveDeployment] = field(default_factory=list)
    triggers: list[LiveTrigger] = field(default_factory=list)
    last_run: LastRun | None = None


async def project_live(session: AsyncSession, project_id: str, now: datetime | None = None) -> list[WorkflowLive]:
    """Every workflow of the project (newest change first) with its deployments, triggers and last run."""
    now = now or datetime.now(UTC)
    wf_cols = (WorkflowRow.id, WorkflowRow.name, WorkflowRow.version, WorkflowRow.updated_at, WorkflowRow.ir_hash)
    rows = (await session.execute(
        select(*wf_cols).where(WorkflowRow.project_id == project_id).order_by(WorkflowRow.updated_at.desc())
    )).all()  # fmt: skip
    out = {r.id: WorkflowLive(id=r.id, name=r.name, version=r.version, updated_at=r.updated_at, ir_hash=r.ir_hash)
           for r in rows}  # fmt: skip
    if not out:
        return []
    in_project = WorkflowRow.project_id == project_id

    deps = await session.execute(
        select(Deployment.id, Deployment.workflow_id, Deployment.environment, Deployment.active, Deployment.created_at,
               Deployment.version_id,
               WorkflowVersion.semver, WorkflowVersion.ir_hash, DeploymentShare.enabled, DeploymentShare.legacy_token,
               DeploymentShare.token_enc)
        .join(WorkflowVersion, WorkflowVersion.id == Deployment.version_id)
        .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
        .outerjoin(DeploymentShare, DeploymentShare.deployment_id == Deployment.id)
        .where(in_project).order_by(Deployment.environment, Deployment.id)
    )  # fmt: skip
    for d in deps.all():
        out[d.workflow_id].deployments.append(LiveDeployment(
            id=d.id, environment=d.environment, semver=d.semver, active=d.active, created_at=d.created_at,
            ir_hash=d.ir_hash, share_enabled=bool(d.enabled), share_token=d.legacy_token,
            share_sealed=d.token_enc, version_id=d.version_id,
        ))  # fmt: skip

    trigs = await session.execute(
        select(Trigger.id, Trigger.workflow_id, Trigger.kind, Trigger.enabled, Trigger.deployment_id, Trigger.config,
               Trigger.last_fired, Trigger.last_run_id, Trigger.last_error, Trigger.failures)
        .join(WorkflowRow, WorkflowRow.id == Trigger.workflow_id).where(in_project).order_by(Trigger.created_at)
    )  # fmt: skip
    by_run: dict[str, LiveTrigger] = {}
    for t in trigs.all():
        cfg = {k: v for k, v in (t.config or {}).items() if k not in PRIVATE}
        trig = LiveTrigger(
            id=t.id, kind=t.kind, enabled=t.enabled, deployment_id=t.deployment_id, config=cfg,
            last_fired=_minute(t.last_fired), last_run_id=t.last_run_id, last_error=t.last_error,
            failures=t.failures or 0,
        )  # fmt: skip
        if t.kind == "cron" and t.enabled:
            trig.next_run = next_fire(str(cfg.get("schedule", "")), cfg.get("timezone"), now)
        if t.last_run_id:
            by_run[t.last_run_id] = trig
        out[t.workflow_id].triggers.append(trig)
    if by_run:  # the status of the run each schedule last started (retention may have deleted it)
        for run_id, status in (await session.execute(select(Run.id, Run.status).where(Run.id.in_(by_run)))).all():
            by_run[run_id].last_run_status = status

    # each workflow's newest run of its own (not a test or an experiment's)
    newest = (
        select(Thread.workflow_id, Run.status, Run.started_at, Run.ended_at, Run.error,
               func.row_number().over(partition_by=Thread.workflow_id,
                                      order_by=(Run.started_at.desc(), Run.id.desc())).label("n"))
        .join(Thread, Thread.id == Run.thread_id).join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
        .where(in_project, or_(Run.origin.is_(None), Run.origin.not_in(NOT_COUNTED)))
        .subquery()
    )  # fmt: skip
    for r in (await session.execute(select(newest).where(newest.c.n == 1))).all():
        out[r.workflow_id].last_run = LastRun(status=r.status, started_at=r.started_at, ended_at=r.ended_at,
                                              error=r.error)  # fmt: skip
    return list(out.values())


def _minute(value: str | None) -> datetime | None:
    """A cron trigger's `last_fired` (the UTC minute it claimed, as text) as a time."""
    if not value:
        return None
    try:
        return datetime.strptime(value, MINUTE).replace(tzinfo=UTC)
    except ValueError:
        return None
