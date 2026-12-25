"""What an organisation measured of its models (AIQ-06b): how fast their calls are and how well their runs are rated.

A model block that lists models to pick from (`cheapest_of`, services/routing.py) picks by `route_by`:

- `cheapest` (the default): the lowest price, as before;
- `fastest`: the shortest average call over the last `LATENCY_DAYS` days, from `model_stat` (each run adds its calls
  when it finishes: how many, and how long those that were timed took; LangGraph runs time every call);
- `best_quality`: the highest share of passing scores over the last `QUALITY_DAYS` days, on **comparable work** (N7,
  `compare`): runs of the same workflow's deployments, scored by the same evaluators (online evaluators, people's
  thumbs, annotation reviews: `run_score`). Pooled over the organisation, a model that only did the easy workflow
  beat the one that did the hard one. A run counts for a model when it is the only one of the listed models that
  answered it (`run.models`): a run two of them answered says nothing about either.

A model measured less than `MIN_CALLS` calls (or `MIN_SCORES` scores of an evaluator) is not compared: it comes after
the measured ones, and among themselves unmeasured models go by price. So a new block starts on the cheapest until
there is something to compare. For `best_quality` that alone would keep the first model measured for ever: once the
workflow's runs are scored, `EXPLORE_SHARE` of its deployment runs try a listed model that has fewer than
`EXPLORE_UNTIL` scores.

A rollout's shadow runs (AIQ-03) are not counted: no caller saw their answers, and their scores have no deployment.
Rubric rounds inside a run are not counted either (they grade drafts, not answers). Only ids, counts and durations are
read: never what a run was given or answered (SEC-8).

What is read is kept per organisation for `ttl` seconds (a few minutes on a server: the measures move slowly).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping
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
MIN_SCORES = 10  # scores by the same evaluator, in the same workflow, before a model's rating is compared
EXPLORE_SHARE = 0.1  # of a workflow's deployment runs, at most, try a listed model scored too little (N7)
EXPLORE_UNTIL = 30  # scores until which a model is still tried: 10 unlucky ones should not decide for good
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


Measures = Mapping[str, Measured]

# how a workflow's runs were scored: (evaluator, the models that answered) -> [scores, passed]
Ratings = Mapping[tuple[str, frozenset[str]], list[int]]


@dataclass(frozen=True)
class Rating:
    """A listed model's scores in one workflow. `quality`: its share of passing scores by the evaluators all the
    compared models share, each evaluator weighing the same for every model; None: too few to compare."""

    scores: int = 0
    passed: int = 0
    quality: float | None = None

    @property
    def pass_rate(self) -> float | None:
        return self.quality if self.quality is not None else (self.passed / self.scores if self.scores else None)


def compare(ratings: Ratings, models: Iterable[str], listed: Iterable[str] = ()) -> dict[str, Rating]:
    """How `models` compare in one workflow; a run that two of the `listed` ones answered is left out. Only
    like is compared with like: the largest set of models that some evaluator scored `MIN_SCORES` times each, over the
    evaluators that did so for the whole set."""
    wanted = list(dict.fromkeys(models))
    every = {*wanted, *listed}
    per: dict[str, dict[str, list[int]]] = {}  # evaluator -> model -> [scores, passed]
    for (evaluator, answered), (n, passed) in ratings.items():
        of = [m for m in every if m in answered]
        if len(of) != 1 or of[0] not in wanted:
            continue
        counted = per.setdefault(evaluator, {}).setdefault(of[0], [0, 0])
        counted[0] += n
        counted[1] += passed
    enough = {e: frozenset(m for m, (n, _) in by.items() if n >= MIN_SCORES) for e, by in per.items()}
    best = max(
        (e for e in sorted(enough) if enough[e]),
        key=lambda e: (len(enough[e]), sum(per[e][m][0] for m in enough[e])), default=None,
    )  # fmt: skip
    compared: frozenset[str] = enough[best] if best is not None else frozenset()
    shared = [e for e in enough if compared and compared <= enough[e]]
    weight = {e: sum(per[e][m][0] for m in compared) for e in shared}
    out = {}
    for m in wanted:
        if m in compared:
            n, passed = (sum(per[e][m][i] for e in shared) for i in (0, 1))
            quality = sum(weight[e] * per[e][m][1] / per[e][m][0] for e in shared) / sum(weight.values())
            out[m] = Rating(n, passed, quality)
        else:
            got = [by[m] for by in per.values() if m in by]
            out[m] = Rating(sum(n for n, _ in got), sum(p for _, p in got))
    return out


async def ratings(session: AsyncSession, workflow_id: str, today: date | None = None) -> Ratings:
    """How the runs of a workflow's deployments were scored lately, by when they ran (N5), read now."""
    from agentcanvas.services.online import RUN_AT

    today = today or datetime.now(UTC).date()
    start = datetime.combine(today - timedelta(days=QUALITY_DAYS - 1), datetime.min.time(), UTC)
    q = (
        select(RunScore.source, RunScore.evaluator, RunScore.passed, Run.models)
        .join(Run, Run.id == RunScore.run_id)
        .where(
            RunScore.workflow_id == workflow_id, RunScore.deployment_id.is_not(None), RUN_AT >= start,
            RunScore.source.in_(SCORED_SOURCES), Run.models.is_not(None),
            or_(Run.origin.is_(None), Run.origin != SHADOW),
        )
        .order_by(RunScore.created_at.desc())
        .limit(MAX_SCORES)
    )  # fmt: skip
    out: dict[tuple[str, frozenset[str]], list[int]] = {}
    for source, evaluator, passed, models in (await session.execute(q)).all():
        answered = frozenset(m for m in models if isinstance(m, str)) if isinstance(models, list) else frozenset()
        if answered:
            counted = out.setdefault((f"{source}:{evaluator}", answered), [0, 0])
            counted[0] += 1
            counted[1] += int(bool(passed))
    return out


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
        self._workflows: dict[str, tuple[float, Ratings]] = {}
        self._pruned: date | None = None  # the day old rows were last deleted on this server

    def forget(self, org_id: str | None = None) -> None:
        self._workflows.clear()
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

    async def of_workflow(self, workflow_id: str) -> Ratings:
        """How the workflow's runs were scored lately, kept `ttl` seconds."""
        now = time.monotonic()
        hit = self._workflows.get(workflow_id)
        if hit is not None and hit[0] >= now:
            return hit[1]
        async with self.db.sessionmaker() as s:
            found = await ratings(s, workflow_id)
        self._workflows[workflow_id] = (now + self.ttl, found)
        if len(self._workflows) > 1000:
            self._workflows = {k: v for k, v in self._workflows.items() if v[0] >= now}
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
