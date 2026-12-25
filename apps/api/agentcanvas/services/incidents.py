"""The organisation's AI incident register (AIQ-11): the AI Act's serious incidents (Art. 73), and lesser ones.

A person writes an incident down (Settings > AI incidents, `POST /v1/org/incidents`), or the server **drafts** one
for a high-risk system (a deployment whose AI-system record says `risk_class: high`, services/system_record.py):

- when it is **rolled back** (services/releases.py): someone judged the version it served bad enough to undo;
- when one of its **online evaluators' alerts** opens (services/online.py): its quality fell below a rule;
- when its **guards block** far more than usual (`IncidentJob`, every few minutes): at least `GUARD_SPIKE_MIN`
  blocked decisions in the last hour and `GUARD_SPIKE_FACTOR` times its hourly mean of the week before.

A draft names what drafted it (`source_ref`, unique per organisation, so servers drafting the same thing at once
write it once) and waits for someone to open it (it is an incident) or dismiss it (it is not). Opening one may mark it
**serious** (harm to people's health, safety or fundamental rights, to property or the environment, or a disruption
of critical infrastructure): a serious incident is reported to the market surveillance authority within
`REPORT_DAYS` days of becoming aware of it, and is not closed before it was reported.

Other systems' rollbacks and alerts draft nothing: their teams have the alerts and the release history already.
The register is kept: an incident is never deleted, and outlives its deployment (which is then NULL).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from prometheus_client import Counter
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from agentcanvas import observability
from agentcanvas.db.models import AiIncident, Deployment, GuardEvent, Project, WorkflowRow
from agentcanvas.ids import new_id
from agentcanvas.log import get_logger

log = get_logger(__name__)

HIGH_RISK_DAYS = 183  # the AI Act's six months (Art. 19, 26(6)): a high-risk system's logs are kept at least so long
REPORT_DAYS = 15  # Art. 73(2): a serious incident is reported at the latest 15 days after becoming aware of it
GUARD_WINDOW = timedelta(hours=1)
GUARD_BASELINE_DAYS = 7
GUARD_SPIKE_MIN = 20  # blocked decisions in the window before anything counts as a spike
GUARD_SPIKE_FACTOR = 3.0  # … and this many times the hourly mean of the week before
CHECK_EVERY_S = 300.0
SOURCES = ("manual", "rollback", "eval_alert", "guard_spike")
STATUSES = ("draft", "open", "closed", "dismissed")
SEVERITIES = ("low", "medium", "high", "critical")

INCIDENTS_DRAFTED = Counter(
    "agentcanvas_ai_incidents_drafted_total", "AI incidents the server drafted for high-risk systems", ["source"]
)


def high_risk(dep: Deployment | None) -> bool:
    """Whether the deployment's AI-system record marks it high risk."""
    record = dep.system_record if dep is not None else None
    return isinstance(record, dict) and record.get("risk_class") == "high"


def report_due(inc: AiIncident) -> datetime | None:
    """When a serious incident must be reported by (None: not serious, or reported)."""
    if not inc.serious or inc.reported_at is not None:
        return None
    created = inc.created_at if inc.created_at.tzinfo else inc.created_at.replace(tzinfo=UTC)
    return created + timedelta(days=REPORT_DAYS)


async def high_risk_deployments(s: Any, org_id: str | None = None) -> list[tuple[Deployment, str]]:
    """Every high-risk deployment (of one organisation, or all), with its organisation. Unpublished ones count:
    what they did stays a high-risk system's record."""
    q = (
        select(Deployment, Project.org_id)
        .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
        .join(Project, Project.id == WorkflowRow.project_id)
        .where(Deployment.system_record.is_not(None))
    )
    if org_id is not None:
        q = q.where(Project.org_id == org_id)
    return [(d, o) for d, o in (await s.execute(q)).all() if high_risk(d)]


async def draft(
    s: Any, dep: Deployment | str | None, source: str, ref: str, title: str, description: str,
    severity: str = "medium", occurred_at: datetime | None = None,
) -> AiIncident | None:  # fmt: skip
    """Draft an incident of a high-risk deployment (others: None), once per `ref`. Does not commit."""
    found: Deployment | None = await s.get(Deployment, dep) if isinstance(dep, str) else dep
    if found is None or not high_risk(found):
        return None
    return await _draft(s, found, source, ref, title, description, severity, occurred_at)


async def _draft(
    s: Any, dep: Deployment, source: str, ref: str, title: str, description: str, severity: str,
    occurred_at: datetime | None,
) -> AiIncident | None:  # fmt: skip
    org_id = await s.scalar(
        select(Project.org_id)
        .join(WorkflowRow, WorkflowRow.project_id == Project.id)
        .where(WorkflowRow.id == dep.workflow_id)
    )
    if org_id is None:
        return None
    if await s.scalar(select(AiIncident.id).where(AiIncident.org_id == org_id, AiIncident.source_ref == ref)):
        return None
    now = datetime.now(UTC)
    inc = AiIncident(
        id=new_id("inc"), org_id=org_id, deployment_id=dep.id, workflow_id=dep.workflow_id,
        environment=dep.environment, title=title[:200], description=description, severity=severity, status="draft",
        source=source, source_ref=ref, occurred_at=occurred_at or now, created_at=now, updated_at=now,
    )  # fmt: skip
    try:
        async with s.begin_nested():  # another server may draft the same thing at this moment
            s.add(inc)
    except IntegrityError:
        return None
    INCIDENTS_DRAFTED.labels(source=source).inc()
    log.warning("incident.drafted", incident_id=inc.id, deployment_id=dep.id, source=source)
    return inc


class IncidentJob:
    """Drafts an incident when a high-risk system's guards block far more than usual (every server; the unique
    `source_ref` keeps it to one draft)."""

    def __init__(self, db: Any, interval_s: float = CHECK_EVERY_S):
        self.db, self.interval_s = db, interval_s
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        observability.job_started("incidents")
        self._task = asyncio.create_task(self._loop(), name="incidents")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round("incidents"):
                    await self.tick()
            except Exception:
                log.exception("incidents.tick_failed")
            await asyncio.sleep(self.interval_s)

    async def tick(self, now: datetime | None = None) -> list[str]:
        """Draft guard-spike incidents; returns their ids."""
        now = now or datetime.now(UTC)
        out: list[str] = []
        async with self.db.sessionmaker() as s:
            deps = {d.id: d for d, _ in await high_risk_deployments(s)}
            if not deps:
                return out
            since, before = now - GUARD_WINDOW, now - GUARD_WINDOW - timedelta(days=GUARD_BASELINE_DAYS)
            blocked = (GuardEvent.outcome == "blocked", GuardEvent.deployment_id.in_(list(deps)))
            recent = dict(
                (await s.execute(
                    select(GuardEvent.deployment_id, func.count())
                    .where(*blocked, GuardEvent.created_at >= since)
                    .group_by(GuardEvent.deployment_id)
                )).all()
            )  # fmt: skip
            spiking = {d: n for d, n in recent.items() if n >= GUARD_SPIKE_MIN}
            if not spiking:
                return out
            earlier = dict(
                (await s.execute(
                    select(GuardEvent.deployment_id, func.count())
                    .where(GuardEvent.outcome == "blocked", GuardEvent.deployment_id.in_(list(spiking)),
                           GuardEvent.created_at >= before, GuardEvent.created_at < since)
                    .group_by(GuardEvent.deployment_id)
                )).all()
            )  # fmt: skip
            hours = GUARD_BASELINE_DAYS * 24
            for dep_id, n in spiking.items():
                mean = (earlier.get(dep_id) or 0) / hours
                if n < GUARD_SPIKE_FACTOR * max(mean, 1.0):
                    continue
                # one draft while one is waiting or open: a spike that lasts hours is one incident
                live = await s.scalar(
                    select(AiIncident.id).where(
                        AiIncident.deployment_id == dep_id, AiIncident.source == "guard_spike",
                        AiIncident.status.in_(("draft", "open")), AiIncident.created_at >= now - timedelta(days=1),
                    )
                )  # fmt: skip
                if live:
                    continue
                dep = deps[dep_id]
                inc = await draft(
                    s, dep, "guard_spike", f"guard_spike:{dep_id}:{now:%Y%m%d%H}",
                    f"Guards blocked {n} times in an hour on {dep.environment}",
                    f"Its guards blocked {n} inputs, outputs, tool results or passages in the hour to "
                    f"{now:%Y-%m-%d %H:%M} UTC, against {mean:.1f} an hour on average over the {GUARD_BASELINE_DAYS} "
                    "days before. An attack, a change in what people send, or a guard that changed may explain it: "
                    "see Settings > Safety > Guard decisions.",
                    severity="high", occurred_at=since,
                )  # fmt: skip
                if inc is not None:
                    out.append(inc.id)
            await s.commit()
        return out
