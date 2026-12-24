"""The run queue (F-5): how many runs an organisation has in flight at once, and which waiting run goes next.

The limit is `AGENTCANVAS_MAX_CONCURRENT_RUNS` (50 by default), or the organisation's lower one. With none (0, and
nothing set by the organisation) every run starts at once. With a limit, a run beyond it waits: its row is marked
`queued` and it takes a slot when one is free and no waiting run of the organisation comes before it, highest
priority first (1 high, 0 normal, -1 low), then oldest (a handed-over run counts from the run it continues:
`Run.queue_key`). The queue lives in the database, so every server sees the same one.

**Fair queueing (OPS-4).** A project may have a runs-at-once limit of its own
(`Project.settings["max_concurrent_runs"]`), and so may a deployment (`Deployment.max_concurrent_runs`), for everyone
together; each binds its runs whether or not the organisation has a limit. Free slots go round the projects: highest
priority first, then each project's oldest waiting run, then each project's second oldest, and so on (a project with
many waiting runs does not hold the others back; its runs going count as its first turns), then oldest. A run whose
project or deployment is at its own limit is passed over for the runs behind it.

Each server makes one admission pass per organisation at a time for all its waiting runs (not one per waiting run):
it reads the busy count and the queue's order once, and gives the free slots at the head of the queue to its own
runs there; the runs of another server at the head keep their slots until that server's pass takes them. On
Postgres the pass holds a transaction-scoped advisory lock per organisation, so two servers cannot both take the
last slot, and no row is locked (an organisation row lock would hold up every insert that references it). A pass
runs when a run of the server ends and otherwise every `poll_s`, jittered so servers do not go in step.

A server may also have a limit of its own (`AGENTCANVAS_MAX_RUNS_PER_SERVER`, `cap`): it begins no more runs at once
than that, whatever their organisation, so a pass gives out no more slots than the server has room for. A run that
the server alone holds back (its organisation has a slot for it) and that waited `move_after_s` moves on: it ends here
like a drained run, with its start arguments kept, and a server with room continues it (services/redeploy.py).

A waiting run is `running` for everything else (its thread is taken, the kill switch and a person's stop reach it),
and its server's heartbeat keeps it fresh: one whose server died stops counting, ahead or in flight, after
`orphan_after_s`, and the hand-over sweep deals with it as with any orphaned run. A run that waits longer than
`AGENTCANVAS_MAX_QUEUE_WAIT_S` gives up with a clear error (`QueueTimeout`).
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import and_, func, or_, select, update

from agentcanvas.db.models import Deployment, Project, Run, Thread, WorkflowRow
from agentcanvas.log import get_logger

log = get_logger(__name__)

Priority = Literal["high", "normal", "low"]
PRIORITIES: dict[str, int] = {"high": 1, "normal": 0, "low": -1}
NAMES: dict[int, Priority] = {1: "high", 0: "normal", -1: "low"}
LimitOf = Callable[[str | None], Awaitable[int]]  # project id -> the organisation's limit (0: none)
ADMISSION_LOCK = 0x6163_7175  # Postgres advisory lock class ("acqu"); the second key is the organisation's hash
PROJECT_KEY = "max_concurrent_runs"  # in `Project.settings`: the project's own runs-at-once limit (OPS-4)


def project_quota(settings: dict[str, Any] | None) -> int:
    """A project's own runs-at-once limit from its settings; 0: none."""
    value = (settings or {}).get(PROJECT_KEY)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


@dataclass(frozen=True)
class _Queued:
    run_id: str
    priority: int
    key: str  # its age: the id of the run it continues, else its own (ids grow with time)
    project_id: str | None
    deployment_id: str | None


def fair_order(queue: list[_Queued], running: dict[str | None, int] | None = None) -> list[_Queued]:
    """The order waiting runs get slots in: highest priority, then round the projects (each one's oldest, then each
    one's second oldest, ...), then oldest. `running`: each project's runs holding a slot already, which count as its
    first turns (a project with three runs going waits behind one with none)."""
    turn: dict[str, int] = {}
    seen: dict[str | None, int] = dict(running or {})
    for q in sorted(queue, key=lambda q: (q.key, q.run_id)):
        seen[q.project_id] = seen.get(q.project_id, 0) + 1
        turn[q.run_id] = seen[q.project_id]
    return sorted(queue, key=lambda q: (-q.priority, turn[q.run_id], q.key, q.run_id))


def priority_of(given: str | None, origin: str) -> int:
    """A run's priority: the one asked for, else low for experiments and test cases (they can wait), else normal."""
    if given is not None:
        return PRIORITIES[given]
    return PRIORITIES["low"] if origin == "test" else PRIORITIES["normal"]


class QueueTimeout(Exception):
    """A run waited longer than the server allows for a slot."""


class PodFull(Exception):
    """A run waited for room on this server (`AGENTCANVAS_MAX_RUNS_PER_SERVER`) long enough: another server continues
    it."""


MOVED = (
    "moved to another server: this one is at its limit of runs at once (AGENTCANVAS_MAX_RUNS_PER_SERVER); it continues "
    "automatically"
)


@dataclass
class _Waiter:
    run_id: str
    project_id: str | None
    on_queued: Callable[[dict[str, Any]], Awaitable[None]]
    quota: bool = False  # its project or deployment has a runs-at-once limit of its own
    admitted: asyncio.Future[None] = field(default_factory=lambda: asyncio.get_running_loop().create_future())
    shown: tuple[int, str] | None = None  # the place it was last told, and whose limit held it ("": the organisation's)
    full_since: float | None = None  # since when only this server's own limit has held it back


class Admission:
    def __init__(
        self,
        db: Any,
        limit_of: LimitOf,
        *,
        poll_s: float = 1.0,
        stale_after_s: float = 60.0,
        max_wait_s: float = 0.0,
    ):
        self.db, self.limit_of, self.poll_s, self.stale_after_s = db, limit_of, poll_s, stale_after_s
        self.max_wait_s = max_wait_s  # 0: a run waits as long as it takes
        # this server is draining: a waiting run takes no slot here (it would be cut off at the end of the grace
        # period); the drain hands it over with its start arguments instead
        self.closed = False
        self._waiting: dict[str, dict[str, _Waiter]] = {}  # organisation -> run id -> this server's waiting run
        self._passes: dict[str, asyncio.Task[None]] = {}  # organisation -> the task making its admission passes
        self._wake: dict[str, asyncio.Event] = {}
        self._locks: dict[str, asyncio.Lock] = {}  # one pass per organisation at a time in this process
        # told when a run leaves the queue: (seconds waited, "slot" | "gave_up" | "stopped" | "moved") (metrics)
        self.left_hooks: list[Callable[[float, str], None]] = []
        # this server's own limit of runs begun at once (0: none), the runs holding one of its slots, and how long a
        # run the server alone holds back waits before it moves to another server (0: it waits here)
        self.cap = 0
        self.move_after_s = 0.0
        self._local: set[str] = set()

    def room(self) -> int | None:
        """How many more runs this server may begin now; None without a limit of its own."""
        return max(self.cap - len(self._local), 0) if self.cap else None

    def _take(self, run_id: str) -> bool:
        """A slot of this server for the run, if one is free (no await: two runs cannot both take the last)."""
        if self.cap and len(self._local) >= self.cap:
            return False
        self._local.add(run_id)
        return True

    def freed(self, run_id: str | None = None) -> None:
        """A run of this server ended (its slot here is free): every organisation's waiting runs look again at once."""
        if run_id is not None:
            self._local.discard(run_id)
        for wake in self._wake.values():
            wake.set()

    def close(self) -> None:
        self.closed = True

    def waiting(self) -> int:
        """How many runs wait for a slot on this server."""
        return sum(len(w) for w in self._waiting.values())

    def _in_org(self, org_id: str) -> Any:
        """Runs of the organisation `org_id` (through their thread's workflow's project)."""
        return (
            select(Run.id)
            .join(Thread, Thread.id == Run.thread_id)
            .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
            .join(Project, Project.id == WorkflowRow.project_id)
            .where(Project.org_id == org_id, Run.status == "running")
        )

    def _alive(self) -> Any:
        since = datetime.now(UTC) - timedelta(seconds=self.stale_after_s)
        return or_(Run.heartbeat_at >= since, and_(Run.heartbeat_at.is_(None), Run.started_at >= since))

    async def wait(
        self,
        run_id: str,
        org_id: str | None,
        project_id: str | None,
        on_queued: Callable[[dict[str, Any]], Awaitable[None]],
        pending: Callable[[], dict[str, Any]] | None = None,
        caller: str | None = None,
        deployment_id: str | None = None,
    ) -> None:
        """Return when the run may go: at once without a limit, else once it has a slot. `on_queued` is told the
        run's place in the queue when it has to wait, and again when its place changes. `pending`: what the run
        was started with, kept on its row while it waits (a hand-over starts it again with it), made only then.
        `caller`: the run of the organisation this one was called by (runtime/nesting.py): while it holds a slot,
        this run works within it instead of waiting behind it. Raises QueueTimeout after `max_wait_s` without a
        slot. `deployment_id`: the deployment it runs, whose own limit binds it too."""
        if org_id is None:
            return
        limit = await self.limit_of(project_id)
        quota = any(await self.quotas(project_id, deployment_id))
        if limit <= 0 and not self.cap and not quota:
            return
        # within its caller's slot: it takes no slot of the organisation's nor of this server's (its caller waits)
        if caller is not None and await self._holds_slot(caller, org_id):
            return
        if limit <= 0 and not quota and self._take(run_id):  # no organisation limit and room on this server
            return
        kept = pending() if pending else None
        async with self.db.sessionmaker() as s:
            await s.execute(update(Run).where(Run.id == run_id).values(queued=True, pending=kept))
            await s.commit()
        w = _Waiter(run_id, project_id, on_queued, quota=quota)
        self._waiting.setdefault(org_id, {})[run_id] = w
        self._serve(org_id)
        began, outcome = time.perf_counter(), "stopped"
        try:
            async with asyncio.timeout(self.max_wait_s or None):
                await asyncio.shield(w.admitted)  # a stop cancels the wait, never the pass's future
            outcome = "slot"
        except asyncio.CancelledError:
            if w.admitted.done():  # given its slot as it was stopped, it never began: still a waiting run
                await self._requeue(run_id, kept)
            raise
        except PodFull:
            outcome = "moved"
            raise
        except TimeoutError:
            outcome = "gave_up"
            await self._leave(run_id)
            raise QueueTimeout(
                f"waited {self.max_wait_s:g} s for a free run slot (the organisation's runs-at-once limit) and gave "
                "up; try again later"
            ) from None
        finally:
            self._waiting.get(org_id, {}).pop(run_id, None)
            if w.admitted.done() and not w.admitted.cancelled():
                w.admitted.exception()  # read: a move nobody waited for is not reported as never retrieved
            for hook in self.left_hooks:
                try:
                    hook(time.perf_counter() - began, outcome)
                except Exception:
                    log.exception("admission.hook_failed", run_id=run_id)

    async def quotas(self, project_id: str | None, deployment_id: str | None) -> tuple[int, int]:
        """The runs-at-once limits of the project and of the deployment themselves (0: none)."""
        if project_id is None and deployment_id is None:
            return 0, 0
        async with self.db.sessionmaker() as s:
            settings = await s.scalar(select(Project.settings).where(Project.id == project_id)) if project_id else None
            dep = (
                await s.scalar(select(Deployment.max_concurrent_runs).where(Deployment.id == deployment_id))
                if deployment_id
                else None
            )
            await s.commit()
        return project_quota(settings), dep or 0

    async def _holds_slot(self, run_id: str, org_id: str) -> bool:
        async with self.db.sessionmaker() as s:
            found = await s.scalar(self._in_org(org_id).where(Run.id == run_id, Run.queued.is_(False), self._alive()))
        return found is not None

    async def _requeue(self, run_id: str, pending: dict[str, Any] | None) -> None:
        try:
            async with self.db.sessionmaker() as s:
                await s.execute(update(Run).where(Run.id == run_id).values(queued=True, pending=pending))
                await s.commit()
        except Exception:
            log.exception("admission.requeue_failed", run_id=run_id)

    async def _leave(self, run_id: str) -> None:
        async with self.db.sessionmaker() as s:
            await s.execute(update(Run).where(Run.id == run_id).values(queued=False, pending=None))
            await s.commit()

    def _serve(self, org_id: str) -> None:
        """Make sure a task makes the organisation's admission passes, and that it makes one now."""
        self._wake.setdefault(org_id, asyncio.Event()).set()
        if org_id not in self._passes:
            self._passes[org_id] = asyncio.create_task(self._loop(org_id), name=f"admission:{org_id}")

    async def _loop(self, org_id: str) -> None:
        wake = self._wake[org_id]
        try:
            while self._waiting.get(org_id):
                wake.clear()
                if not self.closed:
                    try:
                        await self.admit(org_id)
                    except Exception:
                        log.exception("admission.pass_failed", org_id=org_id)
                try:  # jittered: servers that freed slots together do not keep asking together
                    await asyncio.wait_for(wake.wait(), self.poll_s * random.uniform(0.75, 1.25))
                except TimeoutError:
                    pass
        finally:
            self._passes.pop(org_id, None)  # no await since the last check: a new waiter starts a new task

    async def lock(self, s: Any, org_id: str) -> None:
        """Postgres: one server at a time gives out the organisation's slots (until the transaction ends)."""
        if s.bind.dialect.name == "postgresql":
            await s.execute(select(func.pg_advisory_xact_lock(ADMISSION_LOCK, func.hashtext(org_id))))

    async def admit(self, org_id: str) -> None:
        """One admission pass for this server's waiting runs of the organisation."""
        lock = self._locks.setdefault(org_id, asyncio.Lock())
        async with lock:
            mine = {r: w for r, w in self._waiting.get(org_id, {}).items() if not w.admitted.done()}
            if not mine:
                return
            limit = await self.limit_of(next(iter(mine.values())).project_id) or 0
            fair = limit > 0 or any(w.quota for w in mine.values())
            places: dict[str, int] = {}
            moving: list[str] = []
            held: list[str] = []
            bound: dict[str, tuple[str, int]] = {}  # runs their project's or deployment's own limit holds back
            async with self.db.sessionmaker() as s:
                if not fair:  # no organisation limit (or it was lifted while they waited), nor one of their own
                    go = list(mine)
                else:
                    await self.lock(s, org_id)
                    go, places, bound = await self._pass(s, org_id, limit, mine)
                go, held, moving = self._room_for(go, places, mine, by_org=fair)
                if go:
                    await s.execute(
                        update(Run).where(Run.id.in_(go), Run.queued.is_(True)).values(queued=False, pending=None)
                    )
                await s.commit()
        for run_id in go:
            self._local.add(run_id)
            mine[run_id].admitted.set_result(None)
        for run_id in moving:  # it stays queued with its start arguments: the hand-over starts it elsewhere
            mine[run_id].admitted.set_exception(PodFull(MOVED))
        notices: dict[str, dict[str, Any]] = {
            run_id: {"position": i + 1, "limit": self.cap, "server": True} for i, run_id in enumerate(held)
        }  # its organisation has a slot for it, this server not
        for run_id, place in places.items():
            if run_id in mine and run_id not in go and run_id not in moving and run_id not in notices:
                if run_id in bound:  # its project's or deployment's own limit: {"project": True} or {"deployment": ...}
                    of, quota = bound[run_id]
                    notices[run_id] = {"position": place, "limit": quota, of: True}
                else:
                    notices[run_id] = {"position": place, "limit": limit}
        for run_id, value in notices.items():
            w = mine[run_id]
            shown = (value["position"], next((k for k in ("server", "project", "deployment") if value.get(k)), ""))
            if w.shown == shown:
                continue
            w.shown = shown
            try:
                await w.on_queued(value)
            except Exception:
                log.exception("admission.notify_failed", run_id=run_id)

    async def _pass(
        self, s: Any, org_id: str, limit: int, mine: dict[str, _Waiter]
    ) -> tuple[list[str], dict[str, int], dict[str, tuple[str, int]]]:
        """Which of this server's waiting runs get a slot now (fair queueing, see the module's doc), every run's place
        in the queue, and the runs their own project's or deployment's limit holds back (with which and its value)."""
        cols = (Run.id, WorkflowRow.project_id, Thread.deployment_id)
        in_org = self._in_org(org_id).with_only_columns(*cols)
        busy = (await s.execute(in_org.where(Run.queued.is_(False), self._alive()))).all()
        # this server's own runs count however late their heartbeat is: they are waiting right here
        waiting = in_org.add_columns(Run.priority, func.coalesce(Run.queue_key, Run.id))
        waiting = waiting.where(Run.queued.is_(True), or_(self._alive(), Run.id.in_(list(mine))))
        queue = [_Queued(r[0], r[3] or 0, r[4], r[1], r[2]) for r in (await s.execute(waiting)).all()]
        projects = {q.project_id for q in queue if q.project_id}
        deployments = {q.deployment_id for q in queue if q.deployment_id}
        own = select(Project.id, Project.settings).where(Project.id.in_(projects))
        p_quota = {pid: project_quota(settings) for pid, settings in (await s.execute(own)).all()}
        d_quota = {
            did: n or 0
            for did, n in (
                await s.execute(
                    select(Deployment.id, Deployment.max_concurrent_runs).where(Deployment.id.in_(deployments))
                )
            )
        }
        free = limit - len(busy) if limit > 0 else len(queue)
        p_busy: dict[str | None, int] = {}
        d_busy: dict[str | None, int] = {}
        for _, pid, did in busy:
            p_busy[pid] = p_busy.get(pid, 0) + 1
            d_busy[did] = d_busy.get(did, 0) + 1
        places: dict[str, int] = {}
        bound: dict[str, tuple[str, int]] = {}
        granted: set[str] = set()
        for i, q in enumerate(fair_order(queue, dict(p_busy))):
            places[q.run_id] = i + 1
            pq, dq = p_quota.get(q.project_id or "", 0), d_quota.get(q.deployment_id or "", 0)
            if pq and p_busy.get(q.project_id, 0) >= pq:
                bound[q.run_id] = ("project", pq)
                continue
            if dq and d_busy.get(q.deployment_id, 0) >= dq:
                bound[q.run_id] = ("deployment", dq)
                continue
            if free <= 0:  # the rest wait for the organisation's slots
                continue
            # the free slots go to the head of the queue; a run of another server there keeps its slot until that
            # server's pass gives it out
            free -= 1
            p_busy[q.project_id] = p_busy.get(q.project_id, 0) + 1
            d_busy[q.deployment_id] = d_busy.get(q.deployment_id, 0) + 1
            granted.add(q.run_id)
        # a run of this server there takes its slot, and one that is no longer waiting (stopped, swept) has nothing to
        # wait for
        go = [r for r in mine if r not in places or r in granted]
        return go, places, bound

    def _room_for(
        self, wanted: list[str], places: dict[str, int], mine: dict[str, _Waiter], *, by_org: bool
    ) -> tuple[list[str], list[str], list[str]]:
        """Of the runs the organisation lets go (`wanted`): those this server has room for, those it holds back, and
        of these the ones that waited for room long enough to move to another server. A run no longer waiting
        (stopped, swept) always goes: it has nothing to wait for and ends at once."""
        room = self.room()
        if room is None:
            return wanted, [], []
        gone = [r for r in wanted if by_org and r not in places]
        rest = sorted((r for r in wanted if r not in gone), key=lambda r: places.get(r, 0))
        go, held = rest[:room], rest[room:]
        now, moving = time.perf_counter(), []
        for run_id, w in mine.items():
            if run_id not in held:
                w.full_since = None
                continue
            w.full_since = w.full_since or now
            if self.move_after_s and now - w.full_since >= self.move_after_s:
                moving.append(run_id)
        return gone + go, [r for r in held if r not in moving], moving
