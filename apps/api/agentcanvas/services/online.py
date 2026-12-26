"""Online evaluators (S13 FR-EVAL-06): score a sample of a deployment's finished runs, watch for drift.

An online evaluator attaches one of the workflow's evaluators to a deployment with a sampling rate and a filter
(run status, the labels the API caller sent). When a deployment run finishes, the runner's finish hook routes it to
annotation queues (in the background) and, when an online evaluator samples it, **writes a job** (`online_job`)
naming the run and the evaluators: one insert, saved before the run's caller is told it ended, so the caller never
waits for a judge and nothing is held in memory.

**The queue is durable (AIQ-08a).** Workers (servers whose AGENTCANVAS_ROLE is not `api`) claim due jobs with a lease
(services/outbox.py): a conditional update gives each attempt to one server, `CONCURRENCY` at a time per server. The
scoring builds the same observation an experiment does (input, output, tool trajectory, status) from the run's own
row, scores it and stores a `RunScore` with what the judge itself cost, kept apart from the run's cost; the scores and
the job's completion are one transaction, so a job is scored once even when its lease ran out and another server
took it. A server that stops hands its leases back at once; one that dies leaves them to expire (`LEASE_S`). A job
that fails is tried `MAX_ATTEMPTS` times. At most `MAX_PENDING` jobs wait, all servers together; past that a run goes
unscored, counted in `agentcanvas_online_scoring_dropped_total`. `agentcanvas_online_scoring_backlog` and
`agentcanvas_online_scoring_oldest_seconds` say how far behind the workers are. `backfill` queues past runs.

**Drift.** After each score the evaluator's rules are checked, at most every `DRIFT_EVERY_S`; the scores of a burst
that come in between are looked at by the round each server makes once a minute (`report`). The rules: the mean over
the runs that finished in the last `window_minutes` below `alert_below`, or more than `alert_drop` below the trailing
7-day mean (before the window). A run counts at the time it finished, however late its score came, and a backfill's
scores do not count: scoring last week's runs now says nothing about this hour (N5). A broken rule opens an
alert (once; it stays open while the rule holds) and resolves it when the rule holds no longer. Open alerts are
shown in the app and exported as `agentcanvas_eval_alert_open`: every instance refreshes that gauge from the
database once a minute, so all pods agree and Prometheus can alert on it (`infra/observability/alerts.yaml`). An
alert on a high-risk system drafts an AI incident (services/incidents.py).
"""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import undefer

from agentcanvas import observability
from agentcanvas.db.models import (
    EvalAlert,
    Evaluator,
    OnlineEvaluator,
    OnlineJob,
    Run,
    RunScore,
    Thread,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.evaluation import Observation, calls_of, score, spec_of
from agentcanvas.ids import new_id
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.runtime.runner import COST_KEY, price, usage_cost
from agentcanvas.services import incidents, outbound
from agentcanvas.services.outbox import DELIVERIES, OutboxJob, Outcome

log = get_logger(__name__)

BASELINE_DAYS = 7
CONCURRENCY = 4  # scoring jobs at once per server: judges must not crowd out runs
MAX_PENDING = 10_000  # jobs waiting to be scored, all servers together; past it a run goes unscored
MAX_ATTEMPTS = 3  # a job that keeps failing (the database, a crash in scoring) is given up after this many
LEASE_S = 600.0  # a job being scored is not taken by another server for this long (judges can be slow)
INTERVAL_S = 5.0  # how often each worker looks for jobs (a job written here wakes it at once)
KEEP_DAYS = 1  # finished jobs are deleted after this long: the scores are the record
DRIFT_EVERY_S = 10.0  # each instance checks an evaluator's drift rules at most this often (a window is minutes long)
BACKFILL_MAX = 1000  # runs one backfill looks at


def sampled(run_id: str, online_id: str, rate: float) -> bool:
    """Whether a run is in the sample: stable for a run (a retry of the hook scores the same runs)."""
    if rate >= 1:
        return True
    digest = hashlib.sha256(f"{online_id}:{run_id}".encode()).digest()
    return int.from_bytes(digest[:4], "big") / 2**32 < rate


def matches(flt: dict[str, Any], status: str, labels: dict[str, str]) -> bool:
    statuses = flt.get("status")
    if statuses and status not in statuses:
        return False
    return all(labels.get(k) == v for k, v in (flt.get("metadata") or {}).items())


def observation(h: Any, status: str, error: str | None, input: dict[str, Any] | None = None) -> Observation:
    """What a live run (its handle, every event in memory) is scored on."""
    output: dict[str, Any] = {}
    for ev in h.events:
        if ev["type"] == "RUN_FINISHED":
            output = ev.get("output") or {}
    calls = calls_of(h.events)
    return Observation(
        input=input if input is not None else h.input or {},
        output=output,
        trajectory=[c.name for c in calls],
        calls=calls,
        status=status,
        error=error,
    )


def observation_of(run: Run, input: dict[str, Any]) -> Observation:
    """What a finished run is scored on, read from its row (its events as kept, runtime/trajectory.py, and its
    whole answer): the same observation `observation` makes of a live run, but for long strings the run's events
    keep cut."""
    events = run.events or []
    replies = [
        {"type": "CUSTOM", "name": "ac.model_reply", "value": e.get("value")}
        for e in events
        if isinstance(e, dict) and e.get("type") == "ac.model_reply"
    ]
    calls = calls_of(replies)
    output = run.output if isinstance(run.output, dict) else None
    if output is None:
        last = next((e for e in reversed(events) if isinstance(e, dict) and e.get("type") == "RUN_FINISHED"), None)
        output = (last or {}).get("output") or {}
    return Observation(
        input=input or {}, output=output, trajectory=[c.name for c in calls], calls=calls, status=run.status,
        error=run.error,
    )  # fmt: skip


Chosen = list[tuple[OnlineEvaluator, Evaluator]]


@dataclass(frozen=True)
class Finished:
    """A finished run as scoring needs it."""

    run_id: str
    thread_id: str
    workflow_id: str
    deployment_id: str
    version_id: str | None
    fresh: bool  # started with its own input (not a resume or a hand-over)
    labels: dict[str, str]
    obs: Observation
    ended_at: datetime | None = None


def judge_cost(usage: dict[str, dict[str, int]]) -> tuple[int, float]:
    """The judges' tokens and cost: each call priced on its own (a long-context price is per request), cache reads
    and writes at their own prices."""
    tokens, cost = 0, 0.0
    for model, u in usage.items():
        tokens += u.get("input_tokens", 0) + u.get("output_tokens", 0)
        cost += usage_cost(model, u) or 0.0
    return tokens, round(cost, 6)


def unpriced(usage: dict[str, dict[str, int]]) -> list[str]:
    """The judge models that were called but have no price (`judge_cost` counts them as free). A record whose calls
    were priced as they were made (COST_KEY: with the organisation's registry, services/experiments.py `scorers`) is
    priced; one without is judged by the catalogue."""
    return sorted(
        m for m, u in usage.items()
        if any(u.values()) and COST_KEY not in u and price(m, 1_000_000, 1_000_000) is None
    )  # fmt: skip


async def resolve(s: Any, deployment_id: str, evaluator: str, kinds: tuple[str, ...] = ("below", "drop")) -> None:
    """Resolve the open alerts of these rules (their online evaluator was removed, or the rule turned off)."""
    await s.execute(
        update(EvalAlert)
        .where(
            EvalAlert.deployment_id == deployment_id, EvalAlert.evaluator == evaluator, EvalAlert.kind.in_(kinds),
            EvalAlert.resolved_at.is_(None),
        )
        .values(resolved_at=datetime.now(UTC))
    )  # fmt: skip


def _utc(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)  # SQLite returns naive times


async def backlog(s: Any) -> int:
    """Jobs waiting to be scored, counted up to MAX_PENDING (the count need not go further)."""
    waiting = select(OnlineJob.id).where(OnlineJob.status == "pending").limit(MAX_PENDING).subquery()
    return int(await s.scalar(select(func.count()).select_from(waiting)) or 0)


async def _first_of_thread(s: Any, thread_id: str, run_id: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """A resume or hand-over continues its conversation's last fresh run: that run's input and labels."""
    q = (
        select(Run.recording, Run.labels)
        .where(Run.thread_id == thread_id, Run.id != run_id, Run.recording.is_not(None))
        .order_by(Run.started_at.desc())
        .limit(1)
    )
    first = (await s.execute(q)).first()
    return ((first[0] or {}).get("input") if first else None) or {}, (first[1] if first else None)


async def sample(
    s: Any, deployment_id: str, run_id: str, thread_id: str, status: str, labels: dict[str, str], fresh: bool,
    only: set[str] | None = None, use_sampling: bool = True,
) -> list[str]:  # fmt: skip
    """The online evaluators of the deployment that score this run (their filter matches, the sample takes it)."""
    onlines = (
        await s.scalars(
            select(OnlineEvaluator)
            .where(OnlineEvaluator.deployment_id == deployment_id)
            .order_by(OnlineEvaluator.created_at, OnlineEvaluator.id)
        )
    ).all()
    onlines = [o for o in onlines if only is None or o.id in only]
    if not onlines:
        return []
    if not fresh and not labels:  # the caller labelled the conversation's first run
        labels = (await _first_of_thread(s, thread_id, run_id))[1] or {}
    return pick(onlines, run_id, status, labels, use_sampling)


def pick(onlines: Any, run_id: str, status: str, labels: dict[str, str], use_sampling: bool = True) -> list[str]:
    return [
        o.id
        for o in onlines
        if matches(o.filter or {}, status, labels) and (not use_sampling or sampled(run_id, o.id, o.sampling))
    ]


class OnlineQueue(OutboxJob):
    """Scores the jobs waiting in `online_job`, on every worker (services/outbox.py: each attempt to one server, under
    a lease). A server that stops hands back the jobs it holds, so another scores them at once."""

    kind = "online_eval"
    lease_s = LEASE_S
    interval_s = INTERVAL_S
    batch = 50
    at_once = CONCURRENCY
    keep_days = KEEP_DAYS

    def __init__(self, scorer: OnlineScorer):
        super().__init__(scorer.db, OnlineJob)
        self.scorer = scorer
        self.held: dict[str, int] = {}  # jobs this server is scoring -> the attempt it holds

    @property  # type: ignore[override]
    def max_attempts(self) -> int:  # read at each attempt: tests lower it
        return MAX_ATTEMPTS

    async def claim(self, key: str, attempts: int) -> bool:
        if not await super().claim(key, attempts):
            return False
        self.held[key] = attempts + 1
        return True

    async def send(self, key: str, attempt: int) -> Outcome:
        return await self.scorer.score_job(key, attempt)

    async def record(self, key: str, attempt: int, outcome: Outcome) -> None:
        """Like the outbox's, but only for the attempt this server still holds: a job whose lease ran out belongs to
        whoever claimed it next."""
        self.held.pop(key, None)
        now = datetime.now(UTC)
        if outcome.error is None:
            result, values = "delivered", {"status": "delivered", "delivered_at": now, "last_error": None}
        elif outcome.final or attempt >= self.max_attempts:
            result, values = "failed", {"status": "failed", "last_error": outcome.error}
            log.warning("online.job_failed", job_id=key, attempts=attempt, error=outcome.error)
        else:
            result = "retry"
            values = {"next_at": now + timedelta(seconds=self.backoff_s(attempt)), "last_error": outcome.error}
        t = OnlineJob
        async with self.db.sessionmaker() as s:
            await s.execute(update(t).where(t.id == key, t.attempts == attempt, t.status == "pending").values(**values))
            await s.commit()
        DELIVERIES.labels(kind=self.kind, outcome=result).inc()

    async def stop(self) -> None:
        await super().stop()
        await self.release()

    async def release(self) -> int:
        """Hand back the jobs this server was scoring when it stopped: due now, for any server, without waiting for
        their lease. Returns how many."""
        held, self.held = self.held, {}
        if not held:
            return 0
        n = 0
        t = OnlineJob
        async with self.db.sessionmaker() as s:
            for key, attempt in held.items():
                res = await s.execute(
                    update(t)
                    .where(t.id == key, t.attempts == attempt, t.status == "pending")
                    .values(next_at=datetime.now(UTC), attempts=attempt - 1)
                )
                n += res.rowcount or 0  # type: ignore[attr-defined]
            await s.commit()
        if n:
            log.info("online.jobs_released", jobs=n)
        return n


class OnlineScorer:
    """Queues deployment runs for scoring (a runner finish hook), scores the queue on workers and keeps drift alerts
    current."""

    def __init__(self, db: Any, runner: Any, interval_s: float = 60.0, drift_every_s: float = DRIFT_EVERY_S):
        self.db, self.runner, self.interval_s, self.drift_every_s = db, runner, interval_s, drift_every_s
        self.tasks: set[asyncio.Task] = set()  # annotation routing of runs that just finished
        self.queue = OnlineQueue(self)
        self._loop_task: asyncio.Task | None = None
        self._reported: set[tuple[str, str, str]] = set()
        self._workflows: dict[str, Workflow] = {}  # published versions never change: parsed once
        self._checked: dict[tuple[str, str], float] = {}  # (deployment, evaluator) -> when drift was last checked
        # online evaluators with scores no check has seen (`_drift` skipped them): `report` checks them. None: this
        # server just started, and one that stopped may have left some, so all with scores in their window
        self._unseen: set[str] | None = None

    def start(self) -> None:
        """Where runs run (AGENTCANVAS_ROLE not `api`): the metrics, and the queue's scoring."""
        observability.job_started("online_metrics")
        self._loop_task = asyncio.create_task(self._loop(), name="online-metrics")
        self.queue.start()

    async def stop(self) -> None:
        if self._loop_task:
            self._loop_task.cancel()
            await asyncio.gather(self._loop_task, return_exceptions=True)
        await self.queue.stop()
        await self.drain()

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round("online_metrics"):
                    await self.report()
            except Exception:
                log.exception("online.report_failed")
            await asyncio.sleep(self.interval_s)

    async def report(self) -> set[tuple[str, str, str]]:
        """Set `agentcanvas_eval_alert_open` from the database: 1 for each open alert, 0 for those resolved; and the
        backlog gauges."""
        async with self.db.sessionmaker() as s:
            await self._resolve_orphans(s)
            await self._recheck(s)
            q = select(EvalAlert.deployment_id, EvalAlert.evaluator, EvalAlert.kind).where(
                EvalAlert.resolved_at.is_(None)
            )
            open_now = {(d, e, k) for d, e, k in (await s.execute(q)).all()}
            waiting = await backlog(s)
            oldest = await s.scalar(select(func.min(OnlineJob.created_at)).where(OnlineJob.status == "pending"))
        for d, e, k in self._reported | open_now:
            observability.EVAL_ALERT_OPEN.labels(deployment=d, evaluator=e, kind=k).set(
                1 if (d, e, k) in open_now else 0
            )
        self._reported |= open_now
        observability.ONLINE_SCORING_BACKLOG.set(waiting)
        age = (datetime.now(UTC) - _utc(oldest)).total_seconds() if oldest is not None else 0.0
        observability.ONLINE_SCORING_OLDEST.set(max(0.0, age))
        return open_now

    async def _recheck(self, s: Any) -> None:
        """Check the rules nothing else checks: those of open alerts (a scored run checks them, so with no traffic they
        never would be), and those with scores that came right after a check, the last of a burst (T-10)."""
        unseen = self._unseen
        self._unseen = set()
        try:
            await self._check_unseen(s, unseen)
        except BaseException:  # the database went away: the next round looks again
            self._unseen = None if unseen is None else self._unseen | unseen
            raise
        q = (
            select(OnlineEvaluator, Evaluator.name, EvalAlert.workflow_id)
            .join(Evaluator, Evaluator.id == OnlineEvaluator.evaluator_id)
            .join(
                EvalAlert,
                (EvalAlert.deployment_id == OnlineEvaluator.deployment_id) & (EvalAlert.evaluator == Evaluator.name),
            )
            .where(EvalAlert.resolved_at.is_(None))
        )
        for online, name, workflow_id in {(o, n, w) for o, n, w in (await s.execute(q)).all()}:
            await self.check_drift(s, online, name, workflow_id)
        await s.commit()

    async def _check_unseen(self, s: Any, unseen: set[str] | None) -> None:
        q = (
            select(OnlineEvaluator, Evaluator.name, Evaluator.workflow_id)
            .join(Evaluator, Evaluator.id == OnlineEvaluator.evaluator_id)
            .where(or_(OnlineEvaluator.alert_below.is_not(None), OnlineEvaluator.alert_drop.is_not(None)))
        )
        if unseen is not None:
            if not unseen:
                return
            q = q.where(OnlineEvaluator.id.in_(unseen))
        for online, name, workflow_id in (await s.execute(q)).all():
            if unseen is None:
                since = datetime.now(UTC) - timedelta(minutes=online.window_minutes)
                scored = select(RunScore.id).where(
                    RunScore.deployment_id == online.deployment_id, RunScore.evaluator == name,
                    RunScore.source == "online", RunScore.created_at >= since,
                )  # fmt: skip
                if await s.scalar(scored.limit(1)) is None:
                    continue
            await self.check_drift(s, online, name, workflow_id)
        await s.commit()

    async def _resolve_orphans(self, s: Any) -> None:
        """Resolve open alerts no online evaluator watches any more (its evaluator was renamed or deleted)."""
        watched = select(OnlineEvaluator.deployment_id, Evaluator.name).join(
            Evaluator, Evaluator.id == OnlineEvaluator.evaluator_id
        )
        pairs = {(d, n) for d, n in (await s.execute(watched)).all()}
        # a scheduled red team's alerts are its own (services/red_teaming.py): no online evaluator watches them
        q = select(EvalAlert).where(EvalAlert.resolved_at.is_(None), EvalAlert.kind != "red_team")
        orphans = [a for a in (await s.scalars(q)).all() if (a.deployment_id, a.evaluator) not in pairs]
        for a in orphans:
            a.resolved_at = datetime.now(UTC)
        if orphans:
            await s.commit()

    # ------------------------------------------------------------------------------------------ queueing ----
    async def on_run_finished(self, h: Any, status: str, error: str | None, _interrupts: list[dict[str, Any]]) -> None:
        """Runner finish hook: route the run to annotation queues in the background, and queue its scoring (one
        insert, when an online evaluator samples it: saved before the run's caller hears it ended)."""
        if h.deployment_id is None or h.origin == "test" or h.drained or h.superseded:
            return  # a run stopped for a hand-over is scored once, when its continuation finishes
        if h.origin != "shadow":  # a rollout's shadow run is scored, but no person reviews it (AIQ-03)
            task = asyncio.create_task(
                self._route(h.workflow_id, h.run_id, h.thread_id, status), name=f"online-route:{h.run_id}"
            )
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
        async with self.db.sessionmaker() as s:
            fresh = h.input is not None
            ids = await sample(s, h.deployment_id, h.run_id, h.thread_id, status, dict(h.labels or {}), fresh)
            if not ids:
                return
            if await backlog(s) >= MAX_PENDING:
                observability.ONLINE_SCORING_DROPPED.inc()
                log.warning("online.scoring_dropped", run_id=h.run_id, backlog=MAX_PENDING)
                return
            s.add(OnlineJob(id=new_id("ojb"), run_id=h.run_id, deployment_id=h.deployment_id, online_ids=ids,
                            fresh=fresh, source="run"))  # fmt: skip
            await s.commit()
        self.queue.wake()

    async def _route(self, workflow_id: str, run_id: str, thread_id: str, status: str) -> None:
        """Put the run into the annotation queues whose rules it meets (a failed run): never behind the judges."""
        from agentcanvas.services import annotation

        try:
            async with self.db.sessionmaker() as s:
                await annotation.route(s, workflow_id, run_id, thread_id, status=status)
        except Exception:
            log.exception("online.route_failed", run_id=run_id)

    async def drain(self, timeout: float = 10.0) -> None:
        """Shutting down (or a test): let the annotation routing of runs that just finished complete."""
        if self.tasks:
            await asyncio.wait(list(self.tasks), timeout=timeout)

    async def work(self) -> list[str]:
        """Route what just finished and score every due job now (tests, and servers that do not run the loop)."""
        await self.drain()
        return await self.queue.tick()

    async def backfill(
        self, s: Any, deployment_id: str, since: datetime, limit: int, only: set[str] | None, use_sampling: bool
    ) -> dict[str, int]:
        """Queue the deployment's finished runs since `since` (newest first, at most `limit`) for the online evaluators
        that have not scored them: their filters apply, and their sampling unless `use_sampling` is off. A run
        already waiting is left alone, so asking twice queues nothing new. Commits."""
        q = (
            select(Run.id, Run.thread_id, Run.status, Run.labels, Run.recording.is_not(None))
            .join(Thread, Thread.id == Run.thread_id)
            .where(
                Thread.deployment_id == deployment_id, Run.status != "running", Run.started_at >= since,
                Run.handover.is_(False), func.coalesce(Run.origin, "") != "test",
            )
            .order_by(Run.started_at.desc(), Run.id.desc())
            .limit(limit)
        )  # fmt: skip
        runs = (await s.execute(q)).all()
        ids = [r[0] for r in runs]
        waiting = set(
            await s.scalars(select(OnlineJob.run_id).where(OnlineJob.run_id.in_(ids), OnlineJob.status == "pending"))
        )
        found = (
            await s.execute(
                select(OnlineEvaluator, Evaluator.name)
                .join(Evaluator, Evaluator.id == OnlineEvaluator.evaluator_id)
                .where(OnlineEvaluator.deployment_id == deployment_id)
                .order_by(OnlineEvaluator.created_at, OnlineEvaluator.id)
            )
        ).all()
        onlines = [o for o, _ in found if only is None or o.id in only]
        names = {o.id: name for o, name in found}
        scored = set(
            (
                await s.execute(
                    select(RunScore.run_id, RunScore.evaluator).where(
                        RunScore.run_id.in_(ids), RunScore.source == "online"
                    )
                )
            ).all()
        )
        out = {"queued": 0, "already": 0, "unmatched": 0, "dropped": 0}
        room = MAX_PENDING - await backlog(s)
        for run_id, _thread, status, labels, fresh in runs:
            if run_id in waiting:
                out["already"] += 1
                continue
            # the run's own labels (a resume's are its conversation's first run's: label resumes to filter them)
            chosen = pick(onlines, run_id, status, dict(labels or {}), use_sampling)
            todo = [o for o in chosen if (run_id, names.get(o)) not in scored]
            if not todo:
                out["already" if chosen else "unmatched"] += 1
                continue
            if room <= 0:
                out["dropped"] += 1
                continue
            s.add(OnlineJob(id=new_id("ojb"), run_id=run_id, deployment_id=deployment_id, online_ids=todo,
                            fresh=bool(fresh), source="backfill"))  # fmt: skip
            room -= 1
            out["queued"] += 1
        await s.commit()
        if out["dropped"]:
            observability.ONLINE_SCORING_DROPPED.inc(out["dropped"])
        if out["queued"]:
            self.queue.wake()
        out["backlog"] = await backlog(s)
        return out

    # ------------------------------------------------------------------------------------------- scoring ----
    async def score_job(self, job_id: str, attempt: int) -> Outcome:
        """Score one job this server claimed (attempt `attempt`): its scores and its completion are one transaction,
        so a job another server took over meanwhile writes nothing here."""
        from agentcanvas.services import annotation

        async with self.db.sessionmaker() as s:
            job = await s.get(OnlineJob, job_id)
            if job is None:
                return Outcome(error="the run was deleted", final=True)
            run = await s.scalar(select(Run).options(undefer(Run.output)).where(Run.id == job.run_id))
            if run is None:
                return Outcome(error="the run was deleted", final=True)
            shadow, backfilled = run.origin == "shadow", job.source == "backfill"
            prepared = await self._prepare(s, job, run)
        if prepared is None:
            return Outcome()  # nothing scores it any more (its evaluators were removed, its version deleted)
        finished, chosen, wf, siblings = prepared
        out = await self._evaluate(finished, finished.obs, chosen, wf, siblings)
        if shadow:  # a rollout's shadow run (AIQ-03): its scores compare the candidate, never the deployment's own
            for r in out:
                r.deployment_id = None
        for r in out:
            r.backfilled = backfilled
        async with self.db.sessionmaker() as s:
            t = OnlineJob
            done = await s.execute(
                update(t)
                .where(t.id == job_id, t.attempts == attempt, t.status == "pending")
                .values(status="delivered", delivered_at=datetime.now(UTC), last_error=None)
            )
            if done.rowcount != 1:  # type: ignore[attr-defined]
                await s.rollback()  # its lease ran out and another server scores it: keep nothing of this one
                log.info("online.job_taken_over", job_id=job_id)
                return Outcome()
            s.add_all(out)
            await s.commit()
            if not shadow and not backfilled:
                await self._drift(s, chosen, finished.workflow_id)
        if out and not shadow:
            async with self.db.sessionmaker() as s:
                scores = {r.evaluator: r.score for r in out}
                await annotation.route(s, finished.workflow_id, finished.run_id, finished.thread_id,
                                       status=finished.obs.status, scores=scores)  # fmt: skip
        return Outcome()

    async def _prepare(self, s: Any, job: OnlineJob, run: Run) -> tuple[Finished, Chosen, Workflow, Any] | None:
        """The run as scoring sees it, the online evaluators of the job that still exist, its workflow version and
        its workflow's evaluators; None when nothing scores it."""
        from agentcanvas.services.projects import PROJECT_OF

        workflow_id = await s.scalar(select(Thread.workflow_id).where(Thread.id == run.thread_id))
        if workflow_id is None:
            return None
        labels = dict(run.labels or {})
        if job.fresh:
            input = (run.recording or {}).get("input") or {}
        else:  # a resume or hand-over continues the thread's last fresh run: score with its input
            input, first_labels = await _first_of_thread(s, run.thread_id, run.id)
            labels = labels or dict(first_labels or {})
        finished = Finished(
            run_id=run.id, thread_id=run.thread_id, workflow_id=workflow_id, deployment_id=job.deployment_id,
            version_id=run.workflow_version_id, fresh=job.fresh, labels=labels, obs=observation_of(run, input),
            ended_at=run.ended_at,
        )  # fmt: skip
        ids = [i for i in job.online_ids or [] if isinstance(i, str)]
        q = (
            select(OnlineEvaluator, Evaluator)
            .join(Evaluator, Evaluator.id == OnlineEvaluator.evaluator_id)
            .where(OnlineEvaluator.id.in_(ids), OnlineEvaluator.deployment_id == job.deployment_id)
            .order_by(OnlineEvaluator.created_at, OnlineEvaluator.id)
        )
        chosen = [(o, e) for o, e in (await s.execute(q)).all()]
        if not chosen:
            return None
        version = await s.get(WorkflowVersion, run.workflow_version_id) if run.workflow_version_id else None
        row = await s.get(WorkflowRow, workflow_id)
        if version is None or row is None:
            return None
        wf = self._workflows.get(version.id) or Workflow.model_validate(version.ir)
        if len(self._workflows) > 256:
            self._workflows.clear()
        self._workflows[version.id] = wf
        PROJECT_OF[wf.id] = row.project_id
        siblings = (await s.scalars(select(Evaluator).where(Evaluator.workflow_id == workflow_id))).all()
        return finished, chosen, wf, siblings

    async def _evaluate(
        self, run: Finished, obs: Observation, chosen: Chosen, wf: Workflow, siblings: Any
    ) -> list[RunScore]:
        from agentcanvas.services.experiments import scorers

        out: list[RunScore] = []
        for _, e in chosen:
            usage: dict[str, dict[str, int]] = {}
            sc = await score(spec_of(e, siblings), obs, **scorers(self.runner, wf, usage))
            tokens, cost = judge_cost(usage)
            if missing := unpriced(usage):
                note = f"(judge cost not counted: no price for {', '.join(missing)})"
                sc = sc.model_copy(update={"comment": f"{sc.comment} {note}".strip()})
            out.append(
                RunScore(
                    id=new_id("rsc"),
                    run_id=run.run_id,
                    thread_id=run.thread_id,
                    workflow_id=run.workflow_id,
                    deployment_id=run.deployment_id,
                    evaluator=e.name,
                    source="online",
                    score=sc.score,
                    passed=sc.passed,
                    comment=sc.comment,
                    judge_tokens=tokens,
                    judge_cost_usd=cost,
                    created_at=datetime.now(UTC),
                    run_at=run.ended_at,
                )
            )
        return out

    async def _drift(self, s: Any, chosen: Chosen, workflow_id: str) -> None:
        now = asyncio.get_running_loop().time()
        for online, e in chosen:
            key = (online.deployment_id, e.name)
            if self.drift_every_s and now - self._checked.get(key, -self.drift_every_s) < self.drift_every_s:
                if self._unseen is not None:  # checked a moment ago: `report` looks at what came since
                    self._unseen.add(online.id)
                continue
            self._checked[key] = now
            await self.check_drift(s, online, e.name, workflow_id)
        await s.commit()

    async def check_drift(self, s: Any, online: OnlineEvaluator, evaluator: str, workflow_id: str) -> None:
        now = datetime.now(UTC)
        window_start = now - timedelta(minutes=online.window_minutes)
        base = (
            RunScore.deployment_id == online.deployment_id,
            RunScore.evaluator == evaluator,
            RunScore.source == "online",
            RunScore.backfilled.is_(False),
        )
        total, n, mean = (
            await s.execute(
                select(func.count(), func.count(RunScore.score), func.avg(RunScore.score)).where(
                    *base, *_since(window_start)
                )
            )
        ).one()
        if not n or n < online.min_samples:
            # too few runs to tell (traffic stopped): nothing is known to be broken. Runs the evaluator could not
            # score (a judge that keeps failing) are not good news: an open alert stays open
            if (total or 0) < online.min_samples:
                await resolve(s, online.deployment_id, evaluator)
            return
        mean = float(mean)
        observability.ONLINE_SCORE.labels(deployment=online.deployment_id, evaluator=evaluator).set(mean)
        bn, baseline = (
            await s.execute(
                select(func.count(), func.avg(RunScore.score)).where(
                    *base,
                    RunScore.score.is_not(None),
                    *_since(now - timedelta(days=BASELINE_DAYS)),
                    RUN_AT < window_start,
                )
            )
        ).one()
        baseline = float(baseline) if bn and bn >= online.min_samples else None
        rules = {
            "below": (
                online.alert_below is not None and mean < online.alert_below,
                f"{evaluator}: mean {mean:.2f} over the last {online.window_minutes} min "
                f"is below {online.alert_below:g}"
                if online.alert_below is not None
                else "",
            ),
            "drop": (
                online.alert_drop is not None and baseline is not None and baseline - mean > online.alert_drop,
                f"{evaluator}: mean {mean:.2f} over the last {online.window_minutes} min is "
                f"{(baseline or 0) - mean:.2f} below its {BASELINE_DAYS}-day mean {baseline or 0:.2f}",
            ),
        }
        for kind, (broken, message) in rules.items():
            q = select(EvalAlert).where(
                EvalAlert.deployment_id == online.deployment_id, EvalAlert.evaluator == evaluator,
                EvalAlert.kind == kind, EvalAlert.resolved_at.is_(None),
            )  # fmt: skip
            current = await s.scalar(q.limit(1))
            if broken and current is None:
                alert = EvalAlert(
                    id=new_id("alr"),
                    workflow_id=workflow_id,
                    deployment_id=online.deployment_id,
                    evaluator=evaluator,
                    kind=kind,
                    message=message,
                    value=round(mean, 4),
                    baseline=None if baseline is None else round(baseline, 4),
                    created_at=now,
                )
                try:
                    async with s.begin_nested():  # another task or pod may open the same alert at once
                        s.add(alert)
                except IntegrityError:
                    continue
                observability.EVAL_ALERTS.labels(kind=kind).inc()
                log.warning("online.alert", deployment_id=online.deployment_id, evaluator=evaluator, kind=kind)
                data = {"alert_id": alert.id, "deployment_id": online.deployment_id, "evaluator": evaluator,
                        "kind": kind, "value": alert.value, "baseline": alert.baseline}  # fmt: skip
                await outbound.emit_for_workflow(s, workflow_id, "eval.alert", data)
                await incidents.draft(  # a high-risk system's alert is an AI incident until someone says not (AIQ-11)
                    s, online.deployment_id, "eval_alert", f"eval_alert:{alert.id}", message,
                    f"The online evaluator {evaluator} broke its rule: {message}. Its scores are on the workflow's "
                    "Production tab.",
                )  # fmt: skip
            elif not broken and current is not None:
                current.resolved_at = now
                log.info("online.alert_resolved", deployment_id=online.deployment_id, evaluator=evaluator, kind=kind)


RUN_AT = func.coalesce(RunScore.run_at, RunScore.created_at)  # when the scored run finished


def _since(when: datetime) -> tuple[Any, Any]:
    """Scores of runs that finished since `when`. A score is never older than its run, so `created_at` narrows the rows
    first: that is what the index has."""
    return (RunScore.created_at >= when, RUN_AT >= when)


async def buckets(s: Any, deployment_id: str, since: datetime, hours: int) -> list[dict[str, Any]]:
    """Online scores of a deployment grouped by evaluator and the time its runs finished (an hour or a UTC day: `hours`
    1 or 24), counted by the database rather than read row by row."""
    if s.bind.dialect.name == "postgresql":
        start: Any = func.date_trunc("hour" if hours == 1 else "day", func.timezone("UTC", RUN_AT))
    else:  # SQLite keeps UTC text
        start = func.strftime("%Y-%m-%d %H:00:00" if hours == 1 else "%Y-%m-%d 00:00:00", RUN_AT)
    start = start.label("start")
    q = (
        select(
            start,
            RunScore.evaluator,
            func.count(),
            func.count(RunScore.score),
            func.avg(RunScore.score),
            func.sum(case((RunScore.passed, 1), else_=0)),
            func.coalesce(func.sum(RunScore.judge_cost_usd), 0.0),
        )
        .where(RunScore.deployment_id == deployment_id, RunScore.source == "online", *_since(since))
        .group_by(start, RunScore.evaluator)
        .order_by(start, RunScore.evaluator)
    )
    out = []
    for when, evaluator, runs, scored, mean, passed, cost in (await s.execute(q)).all():
        at = _utc(when if isinstance(when, datetime) else datetime.fromisoformat(when))
        out.append({
            "start": at, "evaluator": evaluator, "runs": runs, "scored": scored,
            "mean": round(float(mean), 4) if mean is not None else None,
            "pass_rate": round(int(passed or 0) / runs, 4), "judge_cost_usd": round(float(cost or 0.0), 6),
        })  # fmt: skip
    return out
