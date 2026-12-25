"""The shared run event stream (OPS-2b): any server streams any run, live, whichever server runs it.

A run's events live in the memory of the server that runs it (runtime/runner.py `RunHandle`). When another server must
stream them (a worker runs what an API server dispatched, or replicas behind a load balancer take a person's
re-attach), the run's server also writes them to `run_event`, as they happen, in small batches: every `flush_s`
(100 ms), or at once when `batch` (50) wait. The events are written as every stream gets them: masked with the
project's secret values. The run's last row (`END`) marks the end of its stream, after the run's last events.

A server that does not run the run follows its rows (`tail`): it reads what is new, and waits for the Postgres notice
on `agentcanvas_run_events` that more was written, or `poll_s` (250 ms) when no notice comes (a connection pooler in
transaction mode drops them: PgBouncer then means polling, 250 ms behind at most). A run that a hand-over continues as
another run (its server drained or died) is followed into that run. A run whose server died before it wrote its end
ends the stream with the outcome its row keeps, once the row says it ended.

Rows go `keep_s` after their run ended (AGENTCANVAS_RUN_EVENTS_KEEP_S), and with their run. Which servers write:
every server for the runs it took from an API server, and for its own runs too when AGENTCANVAS_RUN_EVENTS=shared or
its AGENTCANVAS_ROLE is api or worker. Otherwise nothing is written and nothing changes (one server: SQLite, or a
single replica).
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import time
from collections.abc import AsyncIterator, Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from agentcanvas import observability
from agentcanvas.db.models import InterruptTask, Run, RunEvent
from agentcanvas.db.rls import REQUEST_ORG
from agentcanvas.db.sealed import CONTENT_ORG
from agentcanvas.log import get_logger
from agentcanvas.security import run_content

log = get_logger(__name__)

CHANNEL = "agentcanvas_run_events"  # Postgres NOTIFY channel: the id of a run that has new events
END = "STREAM_END"  # the type of a run's last row: its stream ends there (never sent to a client)
TERMINAL = ("RUN_FINISHED", "RUN_ERROR")
MOVED_ON = ("redeploy", "superseded")  # a run that ended so for a hand-over: another run continues it
PAGE = 500  # rows read at once
MAX_BUFFERED = 100_000  # rows kept for a database that does not answer; the oldest go past it (logged)


def background(coro: Coroutine[Any, Any, Any], name: str) -> asyncio.Task[Any]:
    """A task that is no request's: its sessions see every organisation (db/rls.py `BACKGROUND_JOBS`), whatever
    request happened to start it (a task copies its starter's context, and with it the request's organisation)."""
    ctx = contextvars.copy_context()
    ctx.run(REQUEST_ORG.set, None)
    ctx.run(CONTENT_ORG.set, None)  # nor whose run content it writes: each row says (SEC-8)
    return asyncio.create_task(coro, name=name, context=ctx)


def remote_events(row: Any, interrupts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A run another server ran, as events from what its row keeps (runtime/trajectory.py `compact`): its steps and its
    outcome. The text it wrote along the way is not among them: the outcome carries the answer."""
    kept = [e for e in (row.events or []) if isinstance(e, dict)]
    out: list[dict[str, Any]] = []
    for e in kept:
        if e.get("type") in ("STEP_STARTED", "STEP_FINISHED"):
            step = {
                "type": e["type"],
                "canvas_node_id": e.get("node"),
                "stepName": e.get("name"),
                "task_id": e.get("task"),
            }
            out.append(step | {k: e[k] for k in ("status", "duration_ms", "error") if e.get(k) is not None})
    last = next((e for e in reversed(kept) if e.get("type") in TERMINAL), {})
    usage = {"input_tokens": row.tokens_in or 0, "output_tokens": row.tokens_out or 0, "cost_usd": row.cost_usd or 0.0}
    if row.status in ("success", "interrupted"):
        output = row.output if row.output is not None else last.get("output") or {}
        out.append({
            "type": "RUN_FINISHED", "outcome": "interrupt" if row.status == "interrupted" else "success",
            "status": row.status, "output": output, "interrupts": interrupts, "usage": last.get("usage") or usage,
            "duration_ms": last.get("duration_ms"),
        })  # fmt: skip
    else:
        code = last.get("code") or ("cancelled" if row.status == "cancelled" else "internal")
        out.append({"type": "RUN_ERROR", "code": code, "message": row.error, "usage": usage})
    return out


async def outcome(s: Any, run_id: str) -> tuple[Any, list[dict[str, Any]]]:
    """A run that ended as its row keeps it: (its row's figures, its steps and outcome as events), or (None, []) when
    the run is gone (its conversation was deleted)."""
    cols = (Run.id, Run.thread_id, Run.status, Run.error, Run.output, Run.interrupts, Run.events, Run.tokens_in,
            Run.tokens_out, Run.cost_usd, Run.archive_key)  # fmt: skip
    row = (await s.execute(select(*cols).where(Run.id == run_id))).first()  # some are deferred: named here
    if row is None:
        return None, []
    if row.archive_key:  # OPS-12: its steps are in the blob store
        from types import SimpleNamespace

        from agentcanvas.services import run_archive

        events, _ = await run_archive.load(row.archive_key)
        row = SimpleNamespace(**{**row._asdict(), "events": events})
    interrupts = row.interrupts
    if row.status == "interrupted" and interrupts is None:  # not kept on the row (not a deployment's run)
        asked = select(InterruptTask).where(InterruptTask.run_id == row.id, InterruptTask.status == "pending")
        interrupts = [{"id": t.id, "kind": t.kind, "payload": t.payload, "canvas_node_id": t.canvas_node_id}
                      for t in (await s.scalars(asked)).all()]  # fmt: skip
    return row, remote_events(row, interrupts or [])


def status_of(event: dict[str, Any]) -> str:
    """A run's status from its last event."""
    if event.get("type") == "RUN_FINISHED":
        return str(event.get("status") or ("interrupted" if event.get("outcome") == "interrupt" else "success"))
    return "cancelled" if event.get("code") == "cancelled" else "error"


class EventStream:
    """Writes this server's shared runs' events, and follows other servers' (see the module's doc)."""

    def __init__(
        self,
        db: Any,
        *,
        flush_s: float = 0.1,
        batch: int = 50,
        poll_s: float = 0.25,
        keep_s: float = 600.0,
        end_grace_s: float = 5.0,
        check_s: float = 1.0,
    ):
        self.db = db
        self.flush_s, self.batch, self.poll_s, self.keep_s = flush_s, batch, poll_s, keep_s
        # a run whose row says it ended, with no end in its rows yet: how long its rows are waited for (its server
        # writes its last events just after its row), and how often a quiet run's row is looked at
        self.end_grace_s, self.check_s = end_grace_s, check_s
        self._rows: list[dict[str, Any]] = []
        self._orgs: dict[str, str | None] = {}  # run id -> its organisation, for the rows still to write
        self._pending = asyncio.Event()
        self._full = asyncio.Event()
        self._waiters: dict[str, set[asyncio.Event]] = {}
        self._tasks: list[asyncio.Task[Any]] = []
        self._listener: asyncio.Task[Any] | None = None
        self.listening = False  # a LISTEN connection is open (tests)
        self.dropped = 0  # rows given up on because the database did not take them (logged)

    # -------------------------------------------------------------- write ----
    def append(self, run_id: str, event: dict[str, Any]) -> None:
        """Keep an event of a run to write (with its `seq`). No await: the run's stream keeps its order."""
        payload = json.loads(json.dumps(event, default=str))  # plain data, as it is now
        # whose run it is (the run's own context): its rows are encrypted with that organisation's key (SEC-8)
        if (org := CONTENT_ORG.get()) is not None or run_id not in self._orgs:
            self._orgs[run_id] = org
        self._rows.append({"run_id": run_id, "seq": int(event["seq"]), "payload": payload})
        self._pending.set()
        if len(self._rows) >= self.batch:
            self._full.set()

    def end(self, run_id: str, seq: int) -> None:
        """The run's stream ends: `seq` is one past its last event."""
        self.append(run_id, {"type": END, "seq": seq})

    @staticmethod
    def rows_of(run_id: str, events: list[dict[str, Any]]) -> list[RunEvent]:
        """Rows to add with a run's first events (an API server saves a dispatched run's start with them)."""
        return [RunEvent(run_id=run_id, seq=int(e["seq"]), payload=json.loads(json.dumps(e, default=str)))
                for e in events]  # fmt: skip

    def start(self) -> None:
        observability.job_started("run_events")
        self._tasks = [background(self._loop(), "run_events"), background(self._sweeper(), "run_events:sweep")]

    async def stop(self) -> None:
        """Stop, writing what is left first."""
        tasks = [*self._tasks, *([self._listener] if self._listener else [])]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks, self._listener = [], None
        try:
            await self.flush()
        except Exception:
            log.exception("run_events.final_flush_failed", rows=len(self._rows))

    async def _loop(self) -> None:
        pause = self.flush_s
        while True:
            await self._pending.wait()
            try:
                await asyncio.wait_for(self._full.wait(), self.flush_s)
            except TimeoutError:
                pass
            try:
                with observability.job_round("run_events"):
                    await self.flush()
                pause = self.flush_s
            except Exception:
                log.exception("run_events.flush_failed", rows=len(self._rows))
                await asyncio.sleep(pause)  # a database that is away is not asked ten times a second
                pause = min(pause * 2, 5.0)

    async def flush(self) -> None:
        """Write the events kept so far (in order), and tell the servers that follow those runs."""
        rows, self._rows = self._rows, []
        self._pending.clear()
        self._full.clear()
        if not rows:
            return
        try:
            await self._write(rows)
        except BaseException:
            self._rows = rows + self._rows  # tried again next round, in order
            if len(self._rows) > MAX_BUFFERED:
                cut = len(self._rows) - MAX_BUFFERED
                self.dropped += cut
                log.error("run_events.dropped", rows=cut)
                del self._rows[:cut]
            self._pending.set()
            raise

    async def _write(self, rows: list[dict[str, Any]]) -> None:
        async with self.db.sessionmaker() as s:
            try:
                await self._insert_all(s, rows)
            except IntegrityError:  # a run deleted meanwhile (its conversation went): its events go with it
                await s.rollback()
                ids = {r["run_id"] for r in rows}
                live = set((await s.scalars(select(Run.id).where(Run.id.in_(ids)))).all())
                rows = [r for r in rows if r["run_id"] in live]
                await self._insert_all(s, rows)
            if s.bind.dialect.name == "postgresql":
                for run_id in dict.fromkeys(r["run_id"] for r in rows):
                    await s.execute(select(func.pg_notify(CHANNEL, run_id)))
            await s.commit()
        for run_id in {r["run_id"] for r in rows}:  # followers on this server need no notice
            self._wake(run_id)
            if not any(r["run_id"] == run_id for r in self._rows):
                self._orgs.pop(run_id, None)

    async def _insert_all(self, s: Any, rows: list[dict[str, Any]]) -> None:
        """Insert rows of several runs: each organisation's with its own key (SEC-8), in order within a run."""
        by_org: dict[str | None, list[dict[str, Any]]] = {}
        for r in rows:
            by_org.setdefault(self._orgs.get(r["run_id"]), []).append(r)
        for org, theirs in by_org.items():
            await run_content.ready(org)
            with run_content.as_org(org):
                for i in range(0, len(theirs), PAGE):
                    await s.execute(self._insert(s, theirs[i : i + PAGE]))

    @staticmethod
    def _insert(s: Any, rows: list[dict[str, Any]]) -> Any:
        """An insert that leaves rows already written alone (a batch tried again after its commit was lost)."""
        if s.bind.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        else:
            from sqlalchemy.dialects.sqlite import insert
        return insert(RunEvent).values(rows).on_conflict_do_nothing(index_elements=["run_id", "seq"])

    async def _sweeper(self) -> None:
        every = max(min(self.keep_s / 2, 60.0), 1.0)
        while True:
            await asyncio.sleep(every)
            try:
                await self.sweep(datetime.now(UTC))
            except Exception:
                log.exception("run_events.sweep_failed")

    async def sweep(self, now: datetime) -> int:
        """Delete the events of runs that ended more than `keep_s` before `now`. Returns how many runs'."""
        cutoff = now - timedelta(seconds=self.keep_s)
        async with self.db.sessionmaker() as s:
            ended = (
                select(RunEvent.run_id)
                .join(Run, Run.id == RunEvent.run_id)
                .where(Run.status != "running", Run.ended_at < cutoff)
                .distinct()
            )
            ids = list((await s.scalars(ended)).all())
            if ids:
                await s.execute(delete(RunEvent).where(RunEvent.run_id.in_(ids)))
            await s.commit()
        return len(ids)

    # ------------------------------------------------------------- follow ----
    async def has(self, s: Any, run_id: str, running: bool = False) -> bool:
        """Whether the run's events are here (read with `s`: a request's session sees its organisation's only).
        `running`: a run still running counts too, its first events not written yet (servers that share write
        them within `flush_s`)."""
        if await s.scalar(select(RunEvent.seq).where(RunEvent.run_id == run_id).limit(1)) is not None:
            return True
        return running and await s.scalar(select(Run.status).where(Run.id == run_id)) == "running"

    def tail(self, run_id: str, after: int = 0) -> Tail:
        """Follow a run's events from after `after` until its stream ends (see `Tail`)."""
        self._ensure_listening()
        return Tail(self, run_id, after)

    def _ensure_listening(self) -> None:
        if self.db.is_postgres and (self._listener is None or self._listener.done()):
            self._listener = background(self._listen(), "run_events:listen")

    async def _listen(self) -> None:
        """Wake followers on the channel's notices; on a lost connection, open another after a pause (they poll)."""
        import psycopg

        url = "postgresql://" + self.db.url.split("://", 1)[1]
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
                    await conn.execute(f"LISTEN {CHANNEL}")
                    self.listening = True
                    async for notice in conn.notifies():
                        self._wake(notice.payload)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning("run_events.listen_lost", exc_info=True)
            finally:
                self.listening = False
            await asyncio.sleep(1.0)

    def _wake(self, run_id: str) -> None:
        for waiter in self._waiters.get(run_id, ()):
            waiter.set()

    async def _wait(self, run_id: str, waiter: asyncio.Event) -> None:
        waiters = self._waiters.setdefault(run_id, set())
        waiters.add(waiter)
        try:
            await asyncio.wait_for(waiter.wait(), self.poll_s)
        except TimeoutError:
            pass
        finally:
            waiters.discard(waiter)
            if not waiters:
                self._waiters.pop(run_id, None)
            waiter.clear()

    async def _read(self, run_id: str, after: int) -> list[tuple[int, dict[str, Any]]]:
        async with self.db.sessionmaker() as s:
            q = (
                select(RunEvent.seq, RunEvent.payload)
                .where(RunEvent.run_id == run_id, RunEvent.seq > after)
                .order_by(RunEvent.seq)
                .limit(PAGE)
            )
            rows = [(seq, payload) for seq, payload in (await s.execute(q)).all()]
            await s.commit()
        return rows


class Tail:
    """A run's events from its rows, in order and without gaps, until its stream ends: its end row, or (its server
    died) its row says it ended and no end came within `end_grace_s`, when its outcome as the row keeps it closes the
    stream. A run a hand-over continues as another run (its server drained or died) is followed into it: the stream
    goes on with that run's events, numbered on, without the first run's `redeploy` error or the next one's start.
    `run_id` is the run it reads now."""

    def __init__(self, stream: EventStream, run_id: str, after: int):
        self.stream, self.first, self.run_id, self.after = stream, run_id, run_id, after

    def __aiter__(self) -> AsyncIterator[dict[str, Any]]:
        return self._events()

    async def _events(self) -> AsyncIterator[dict[str, Any]]:
        stream = self.stream
        waiter = asyncio.Event()
        numbered = self.after  # the number of the last event given out
        mine = self.after  # the last row read of the run read now
        held: dict[str, Any] | None = None  # a moved-on run's error: given out only if no run continues it
        stepped = False  # steps were given out (an outcome from the row adds only its end)
        quiet_since: float | None = None
        looked = 0.0
        while True:
            rows = await stream._read(self.run_id, mine)
            ended = False
            for seq, payload in rows:
                mine = seq
                kind = payload.get("type")
                if kind == END:
                    ended = True
                    break
                if self.run_id != self.first and kind == "RUN_STARTED":  # the run it continues as: one stream
                    continue
                if kind == "RUN_ERROR" and payload.get("code") in MOVED_ON:
                    held = payload
                    continue
                numbered = seq if self.run_id == self.first else numbered + 1
                stepped = stepped or kind in ("STEP_STARTED", "STEP_FINISHED")
                yield {**payload, "seq": numbered}
            if ended:
                if held is None:
                    return
                # it moved on: the run that continues it is looked for below, at once
            elif rows:
                quiet_since = None
                if len(rows) < PAGE:  # else more are there already
                    await stream._wait(self.run_id, waiter)
                continue
            elif time.monotonic() - looked < stream.check_s:
                await stream._wait(self.run_id, waiter)
                continue
            looked = now = time.monotonic()
            state = await self._state()
            if state is None:  # its conversation was deleted
                yield {"type": "RUN_ERROR", "code": "cancelled", "message": "its conversation was deleted",
                       "runId": self.first, "seq": numbered + 1}  # fmt: skip
                return
            status, handover, nxt = state
            if status == "running":
                await stream._wait(self.run_id, waiter)
                continue
            if status == "interrupted" and (held is not None or handover or nxt is not None):  # a hand-over's
                if nxt is not None:  # continued as another run: follow it
                    self.run_id, mine, held, quiet_since = nxt, 0, None, None
                    continue
                if handover:  # a server is to continue it
                    await stream._wait(self.run_id, waiter)
                    continue
                if held is not None:  # a server claimed it and is saving the run that continues it: waited for
                    quiet_since = quiet_since or now
                    if now - quiet_since < stream.end_grace_s:
                        await stream._wait(self.run_id, waiter)
                        continue
            if not ended:  # its row says it ended: its last rows are on their way, unless its server died
                quiet_since = quiet_since or now
                if now - quiet_since < stream.end_grace_s:
                    await stream._wait(self.run_id, waiter)
                    continue
            for event in await self._outcome(stepped):
                numbered += 1
                yield {**event, "runId": self.first, "seq": numbered}
            return

    async def _state(self) -> tuple[str, bool, str | None] | None:
        """The run read now: (its status, waiting for a hand-over, the run that continues it), or None if gone."""
        async with self.stream.db.sessionmaker() as s:
            row = (
                await s.execute(
                    select(Run.id, Run.thread_id, Run.status, Run.handover, Run.queue_key).where(Run.id == self.run_id)
                )
            ).first()
            nxt = None
            if row is not None and row.status == "interrupted":
                nxt = await s.scalar(
                    select(Run.id)
                    .where(Run.thread_id == row.thread_id, Run.queue_key == (row.queue_key or row.id), Run.id != row.id)
                    .order_by(Run.started_at.desc(), Run.id.desc())
                    .limit(1)
                )
            await s.commit()
        return None if row is None else (row.status, bool(row.handover), nxt)

    async def _outcome(self, stepped: bool) -> list[dict[str, Any]]:
        async with self.stream.db.sessionmaker() as s:
            _, events = await outcome(s, self.run_id)
            await s.commit()
        if stepped:
            events = [e for e in events if e["type"] in TERMINAL]
        return events or [{"type": "RUN_ERROR", "code": "cancelled", "message": "its conversation was deleted"}]
