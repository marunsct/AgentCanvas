"""The worker tier (OPS-2a): API servers answer requests, workers run the runs.

**Dispatch.** On a server with `AGENTCANVAS_ROLE=api` a run is started as on any server: its start is checked and
saved there (the organisation's holds, policies and input guards, closed or suspended organisations, spending caps,
the conversation claimed, files stored, Inbox answers applied), so a refusal still answers the request. Then, instead
of running it, the server leaves its row for a worker: `running` with `handover` and `queued` set, its start arguments
in `pending` (with the workflow as it runs and what its start checks said), and a notice on the Postgres channel
`agentcanvas_dispatch`. The caller gets a handle that follows the row (`Runner.remote`): it waits on it and streams the
run's start, its steps and its outcome, which arrive when it ends (OPS-2b streams them as they happen).

**Workers.** Every server that runs runs (`all` and `worker`) runs `DispatchJob`: woken by the notice (LISTEN), or
every `AGENTCANVAS_DISPATCH_POLL_S` when no notice came (a connection pooler in transaction mode drops them), it
claims dispatched runs with a conditional UPDATE, so exactly one server takes each, in the run queue's fair order
(`runtime/admission.py`, OPS-4: highest priority first, then round the projects, each one's oldest, then each one's
second oldest, its runs going counting as its first turns, then oldest), and only as many as it has room for
(`AGENTCANVAS_MAX_RUNS_PER_SERVER`). It runs each under the id its caller
holds (`Runner.adopt`); what changes over time (the organisation suspended since, the project's secrets, the guards
that apply) is read again there. A run that cannot start there ends `error` with the reason.

**Stop.** A dispatched run no worker took yet is cancelled at once wherever Stop is pressed (`stop`); one a worker
runs is marked, and the notice makes its worker look at once (its heartbeat stops marked runs), within a second.

**Lost servers.** A dispatched run waits in its row: an API server that stops loses nothing, and the orphan sweep
leaves it alone until a worker took it (its heartbeat then keeps it). A worker that dies is like any server that dies:
the sweep hands its runs over after `AGENTCANVAS_ORPHAN_AFTER_S`.
"""

from __future__ import annotations

import asyncio
import random
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select, update

from agentcanvas import observability
from agentcanvas.db.models import InterruptTask, Run, Thread, WorkflowRow
from agentcanvas.errors import DomainError, Unavailable
from agentcanvas.log import get_logger
from agentcanvas.runtime.admission import _Queued, fair_order
from agentcanvas.services.approvers import still_waits

log = get_logger(__name__)

CHANNEL = "agentcanvas_dispatch"  # Postgres NOTIFY channel: a run id (dispatched) or "stop" (a run was marked)
BATCH = 50  # runs claimed in one round at most
WINDOW = 1000  # dispatched runs a round shares out fairly (the head of the queue by priority, then age)
# a run only its server's own limit holds back moves to a server with room after this many dispatch rounds of waiting
MOVE_AFTER_POLLS = 5
NOT_STARTED = "it could not start on a worker: {reason}; start the run again"


def unclaimed() -> tuple[Any, ...]:
    """A dispatched run no server took yet: `running` (its conversation is taken) and waiting for a hand-over. Runs a
    restart handed over are `interrupted` instead (services/redeploy.py)."""
    return (Run.status == "running", Run.handover.is_(True))


async def next_runs(s: Any, n: int) -> list[str]:
    """The `n` dispatched runs to take next, in the run queue's fair order (`fair_order`, as the admission queue
    gives slots): highest priority, then round the projects (each one's runs going count as its first turns), then
    oldest. Only the first `WINDOW` by priority and age are shared out."""
    age = func.coalesce(Run.queue_key, Run.id)
    q = (
        select(Run.id, Run.priority, age, WorkflowRow.project_id, Thread.deployment_id)
        .join(Thread, Thread.id == Run.thread_id)
        .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
        .where(*unclaimed(), Run.stop_requested.is_(False))
        .order_by(Run.priority.desc(), age, Run.id)
        .limit(WINDOW)
    )
    queue = [_Queued(r[0], r[1] or 0, r[2], r[3], r[4]) for r in (await s.execute(q)).all()]
    projects = sorted({x.project_id for x in queue if x.project_id})
    going = (
        select(WorkflowRow.project_id, func.count())
        .select_from(Run)
        .join(Thread, Thread.id == Run.thread_id)
        .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
        .where(
            Run.status == "running", Run.handover.is_(False), Run.queued.is_(False),
            WorkflowRow.project_id.in_(projects),
        )
        .group_by(WorkflowRow.project_id)
    )  # fmt: skip
    running: dict[str | None, int] = {pid: n for pid, n in (await s.execute(going)).all()} if projects else {}
    return [x.run_id for x in fair_order(queue, running)][:n]


async def notify(s: Any, payload: str) -> None:
    """Tell the workers (delivered when `s` commits). Postgres only: elsewhere there is one server."""
    if s.bind.dialect.name == "postgresql":
        await s.execute(select(func.pg_notify(CHANNEL, payload)))


async def end_unclaimed(s: Any, run_ids: list[str], reason: str) -> list[str]:
    """Cancel the dispatched runs among `run_ids` that no worker took yet (nobody else would stop them); their
    conversations are free again and the Inbox answers they carried wait again. Returns their ids; no commit."""
    if not run_ids:
        return []
    rows = (await s.execute(select(Run.id, Run.thread_id, Run.pending).where(Run.id.in_(run_ids), *unclaimed()))).all()
    ended: list[str] = []
    for run_id, thread_id, pending in rows:
        res = await s.execute(
            update(Run)
            .where(Run.id == run_id, *unclaimed())  # a worker that claims it meanwhile wins: then it is only marked
            .values(
                status="cancelled", error=func.coalesce(Run.stop_reason, reason), handover=False, queued=False,
                pending=None, stop_requested=True, stop_reason=func.coalesce(Run.stop_reason, reason),
                ended_at=datetime.now(UTC),
            )
        )  # fmt: skip
        if res.rowcount != 1:  # type: ignore[attr-defined]
            continue
        await _answers_back(s, thread_id, pending)
        ended.append(run_id)
    return ended


async def _answers_back(s: Any, thread_id: str, pending: Any) -> None:
    """The run never began: the Inbox items it answered wait for that answer again, and its conversation is free."""
    decided = [i for i in ((pending or {}).get("decided") or []) if isinstance(i, str)]
    if decided:
        await s.execute(
            update(InterruptTask)
            .where(InterruptTask.id.in_(decided), InterruptTask.thread_id == thread_id)
            .where(InterruptTask.status == "decided")
            .values(status="pending", decision=None, decided_by=None, decided_at=None)
        )
    waits = await still_waits(s, thread_id)
    await s.execute(update(Thread).where(Thread.id == thread_id).values(status="interrupted" if waits else "idle"))


async def stop(s: Any, run_ids: list[str], reason: str) -> list[str]:
    """Stop runs wherever they are: dispatched ones no worker took are cancelled now, running ones are marked (their
    server stops them at once when it is this one, else when the notice reaches it). Returns the ids stopped or
    marked; no commit."""
    ended = await end_unclaimed(s, run_ids, reason)
    rest = [r for r in run_ids if r not in ended]
    marked: list[str] = []
    if rest:
        marked = list(
            (
                await s.scalars(
                    update(Run)
                    .where(Run.id.in_(rest), Run.status == "running")
                    .values(stop_requested=True, stop_reason=func.coalesce(Run.stop_reason, reason))
                    .returning(Run.id)
                )
            ).all()
        )
    if marked:
        await notify(s, "stop")
    return ended + marked


class DispatchJob:
    """Takes dispatched runs on a server that runs runs (role all or worker); see the module's doc."""

    def __init__(self, db: Any, runner: Any, poll_s: float = 2.0):
        self.db, self.runner, self.poll_s = db, runner, poll_s
        self._wake = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []
        self.listening = False  # a LISTEN connection is open (tests)

    def start(self) -> None:
        observability.job_started("dispatch")
        self._tasks = [asyncio.create_task(self._loop(), name="dispatch")]
        if self.db.is_postgres:
            self._tasks.append(asyncio.create_task(self._listen(), name="dispatch:listen"))

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []

    async def _loop(self) -> None:
        while True:
            self._wake.clear()
            try:
                with observability.job_round("dispatch"):
                    await self.tick()
            except Exception:
                log.exception("dispatch.tick_failed")
            try:  # jittered, so workers that missed the same notice do not ask together
                await asyncio.wait_for(self._wake.wait(), self.poll_s * random.uniform(0.75, 1.25))
            except TimeoutError:
                pass

    async def _listen(self) -> None:
        """Wake on the channel's notices; on a lost connection, open another after a pause (polling goes on)."""
        import psycopg

        url = "postgresql://" + self.db.url.split("://", 1)[1]
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
                    await conn.execute(f"LISTEN {CHANNEL}")
                    self.listening = True
                    async for notice in conn.notifies():
                        await self._heard(notice.payload)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning("dispatch.listen_lost", exc_info=True)
            finally:
                self.listening = False
            await asyncio.sleep(self.poll_s)

    async def _heard(self, payload: str) -> None:
        if payload == "stop":  # a run was marked: this server stops its own marked runs now, not at its next tick
            if self.runner.active():
                try:
                    await self.runner.heartbeat()
                except Exception:
                    log.exception("dispatch.stop_failed")
            return
        self._wake.set()

    async def tick(self) -> list[str]:
        """One round: report the queue, end stopped runs nobody took, and take dispatched runs while there is room.
        Returns the ids of the runs taken."""
        async with self.db.sessionmaker() as s:
            depth = await s.scalar(
                select(func.count())
                .select_from(Run)
                .where(Run.status == "running", or_(Run.handover.is_(True), Run.queued.is_(True)))
            )
            observability.RUN_QUEUE_DEPTH.set(depth or 0)
            marked = list((await s.scalars(select(Run.id).where(*unclaimed(), Run.stop_requested.is_(True)))).all())
            if marked:
                await end_unclaimed(s, marked, "cancelled by user")
            await s.commit()
        taken: list[str] = []
        room = self.runner.room()
        if self.runner.draining or room == 0:
            return taken
        async with self.db.sessionmaker() as s:
            ids = await next_runs(s, min(room or BATCH, BATCH))
            await s.commit()
        for run_id in ids:
            if self.runner.draining or self.runner.room() == 0:
                break
            if not await self._claim(run_id):  # another server took it
                continue
            try:
                await self.runner.adopt(run_id)
            except Unavailable:  # this server began draining, or something it needs is away: another takes it
                await self._release(run_id)
                continue
            except Exception as exc:
                log.exception("dispatch.start_failed", run_id=run_id)
                await self._fail(run_id, exc)
                continue
            taken.append(run_id)
        if taken:
            log.info("dispatch.taken", runs=taken)
        return taken

    async def _claim(self, run_id: str) -> bool:
        async with self.db.sessionmaker() as s:
            res = await s.execute(
                update(Run)
                .where(Run.id == run_id, *unclaimed(), Run.stop_requested.is_(False))
                .values(handover=False, queued=False, heartbeat_at=datetime.now(UTC))
            )
            await s.commit()
        return res.rowcount == 1  # type: ignore[attr-defined]

    async def _release(self, run_id: str) -> None:
        async with self.db.sessionmaker() as s:
            await s.execute(
                update(Run).where(Run.id == run_id, Run.status == "running").values(handover=True, queued=True)
            )
            await notify(s, run_id)
            await s.commit()

    async def _fail(self, run_id: str, exc: Exception) -> None:
        """The run could not start here (the organisation was suspended meanwhile, its workflow cannot run): it ends
        with the reason, its conversation is free and its Inbox answers wait again. A database or network error's text
        can hold the run's data: it stays in the server log."""
        reason = str(exc) if isinstance(exc, DomainError) else f"{type(exc).__name__} (see the server log)"
        async with self.db.sessionmaker() as s:
            row = (await s.execute(select(Run.thread_id, Run.pending).where(Run.id == run_id))).first()
            res = await s.execute(
                update(Run)
                .where(Run.id == run_id, Run.status == "running")
                .values(
                    status="error", error=NOT_STARTED.format(reason=reason), handover=False, queued=False,
                    pending=None, ended_at=datetime.now(UTC),
                )
            )  # fmt: skip
            if row is not None and res.rowcount == 1:  # type: ignore[attr-defined]
                await _answers_back(s, row.thread_id, row.pending)
            await s.commit()
