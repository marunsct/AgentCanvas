"""What an organisation measured of its models (AIQ-06b): how fast their calls are and how well their runs are rated.

A model block that lists models to pick from (`cheapest_of`, services/routing.py) picks by `route_by`:

- `cheapest` (the default): the lowest price, as before;
- `fastest`: the shortest average call over the last `LATENCY_DAYS` days, from `model_stat` (each run adds its calls
  when it finishes: how many, and how long those that were timed took; LangGraph runs time every call);
- `best_quality`: the highest share of passing scores over the last `QUALITY_DAYS` days: online evaluators, people's
  thumbs up or down and annotation reviews of published deployments' runs (`run_score`), each counted for every model
  that answered the run (`run.models`).

A model measured less than `MIN_CALLS` calls (or `MIN_SCORES` scores) is not compared: it comes after the measured
ones, and among themselves unmeasured models go by price. So a new block starts on the cheapest until there is
something to compare.

A rollout's shadow runs (AIQ-03) are not counted: no caller saw their answers, and their scores have no deployment.
Rubric rounds inside a run are not counted either (they grade drafts, not answers). Only ids, counts and durations are
read: never what a run was given or answered (SEC-8).

What is read is kept per organisation for `ttl` seconds (a few minutes on a server: the measures move slowly).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Deployment, ModelStat, Project, Run, RunScore, WorkflowRow
from agentcanvas.log import get_logger

log = get_logger(__name__)

LATENCY_DAYS = 14  # how far back call durations count
QUALITY_DAYS = 30  # how far back scores count
KEEP_DAYS = 90  # `model_stat` rows older than this are deleted
MIN_CALLS = 10  # timed calls before a model's speed is compared
MIN_SCORES = 10  # scores before a model's rating is compared
MAX_SCORES = 20_000  # the most recent scores read per organisation
SCORED_SOURCES = ("online", "feedback", "annotation")  # not "rubric": rounds inside a run
SHADOW = "shadow"  # services/rollout.py SHADOW: a rollout's shadow runs
MAX_MODEL_ID = 300


@dataclass(frozen=True)
class Measured:
    """One model's measures: its calls and their average duration, its scores and the share that passed."""

    model: str
    calls: int = 0
    timed: int = 0
    latency_ms: float | None = None  # the average timed call, when there are any
    scores: int = 0
    passed: int = 0

    @property
    def pass_rate(self) -> float | None:
        return self.passed / self.scores if self.scores else None

    @property
    def speed(self) -> float | None:
        """Its average call (ms) when measured enough to compare; None: not yet."""
        return self.latency_ms if self.timed >= MIN_CALLS else None

    @property
    def quality(self) -> float | None:
        """Its pass rate when scored enough to compare; None: not yet."""
        return self.pass_rate if self.scores >= MIN_SCORES else None


Measures = Mapping[str, Measured]


async def _org_deployments(session: AsyncSession, org_id: str) -> list[str]:
    q = (
        select(Deployment.id)
        .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
        .join(Project, Project.id == WorkflowRow.project_id)
        .where(Project.org_id == org_id)
    )
    return list((await session.scalars(q)).all())


async def load(session: AsyncSession, org_id: str, today: date | None = None) -> dict[str, Measured]:
    """The organisation's measures, read now."""
    today = today or datetime.now(UTC).date()
    since = today - timedelta(days=LATENCY_DAYS - 1)
    rows = await session.execute(
        select(ModelStat.model, func.sum(ModelStat.calls), func.sum(ModelStat.timed), func.sum(ModelStat.latency_ms))
        .where(ModelStat.org_id == org_id, ModelStat.day >= since)
        .group_by(ModelStat.model)
    )
    calls: dict[str, tuple[int, int, int]] = {m: (int(c or 0), int(t or 0), int(ms or 0)) for m, c, t, ms in rows}
    scored: dict[str, list[int]] = {}
    deployments = await _org_deployments(session, org_id)
    if deployments:
        start = datetime.combine(today - timedelta(days=QUALITY_DAYS - 1), datetime.min.time(), UTC)
        q = (
            select(RunScore.passed, Run.models)
            .join(Run, Run.id == RunScore.run_id)
            .where(
                RunScore.deployment_id.in_(deployments),
                RunScore.created_at >= start,
                RunScore.source.in_(SCORED_SOURCES),
                Run.models.is_not(None),
                or_(Run.origin.is_(None), Run.origin != SHADOW),
            )
            .order_by(RunScore.created_at.desc())
            .limit(MAX_SCORES)
        )
        for passed, models in (await session.execute(q)).all():
            for model in models if isinstance(models, list) else []:
                if isinstance(model, str):
                    counted = scored.setdefault(model, [0, 0])
                    counted[0] += 1
                    counted[1] += int(bool(passed))
    out: dict[str, Measured] = {}
    for model in {*calls, *scored}:
        c, t, ms = calls.get(model, (0, 0, 0))
        s, p = scored.get(model, [0, 0])
        out[model] = Measured(model, calls=c, timed=t, latency_ms=ms / t if t else None, scores=s, passed=p)
    return out


async def record(session: AsyncSession, org_id: str, day: date, calls: Mapping[str, list[int]]) -> None:
    """Add a run's model calls ({model: [calls, timed, ms]}) to the organisation's day."""
    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    for model, (n, timed, ms) in calls.items():
        if not model or len(model) > MAX_MODEL_ID or n <= 0:
            continue
        stmt = insert(ModelStat).values(org_id=org_id, day=day, model=model, calls=n, timed=timed, latency_ms=ms)
        stmt = stmt.on_conflict_do_update(
            index_elements=[ModelStat.org_id, ModelStat.day, ModelStat.model],
            set_={
                "calls": ModelStat.calls + stmt.excluded.calls,
                "timed": ModelStat.timed + stmt.excluded.timed,
                "latency_ms": ModelStat.latency_ms + stmt.excluded.latency_ms,
            },
        )
        await session.execute(stmt)


@dataclass
class _Cached:
    until: float
    measures: dict[str, Measured]


class ModelStats:
    """Counts each finished run's model calls (a runner finish hook), and reads an organisation's measures for
    routing at most every `ttl` seconds."""

    def __init__(self, db: Any, org_of: Callable[[str | None], Any], ttl: float = 300.0):
        self.db, self.org_of, self.ttl = db, org_of, ttl
        self._orgs: dict[str, _Cached] = {}
        self._pruned: date | None = None  # the day old rows were last deleted on this server

    def forget(self, org_id: str | None = None) -> None:
        if org_id is None:
            self._orgs.clear()
        else:
            self._orgs.pop(org_id, None)

    async def of_org(self, org_id: str | None) -> dict[str, Measured]:
        if not org_id:
            return {}
        now = time.monotonic()
        hit = self._orgs.get(org_id)
        if hit is not None and hit.until >= now:
            return hit.measures
        async with self.db.sessionmaker() as s:
            found = await load(s, org_id)
        self._orgs[org_id] = _Cached(now + self.ttl, found)
        if len(self._orgs) > 1000:
            self._orgs = {k: v for k, v in self._orgs.items() if v.until >= now}
        return found

    async def of_project(self, project_id: str | None) -> dict[str, Measured]:
        return await self.of_org(await self.org_of(project_id))

    async def on_run_finished(self, h: Any, status: str, error: str | None, interrupts: Any) -> None:
        calls = getattr(h, "model_calls", None)
        if not calls or h.origin == SHADOW:
            return
        org_id = await self.org_of(h.project_id)
        if org_id is None:
            return
        today = datetime.now(UTC).date()
        try:
            async with self.db.sessionmaker() as s:
                await record(s, org_id, today, calls)
                if self._pruned != today:
                    await s.execute(delete(ModelStat).where(ModelStat.day < today - timedelta(days=KEEP_DAYS)))
                await s.commit()
            self._pruned = today
        except Exception:  # a measure lost is not worth failing anything for
            log.warning("model_stats.save_failed", run_id=h.run_id, exc_info=True)
