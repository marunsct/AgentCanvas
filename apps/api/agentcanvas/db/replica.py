"""The read-only copy of the database (AGENTCANVAS_DATABASE_READ_URL), and doing without it.

The lists and reports that may lag a little read a replica. It is there to take load off the database, so losing it
must not take the lists away: each read asks first whether the replica answers (`PROBE_S` at most) and reads the
database when it does not. The first read that finds it gone closes it for all (a circuit breaker), so the others do
not each wait; a check every `CHECK_S` opens it again. Meanwhile `/readyz` lists `replica` under `degraded`, a metric
says so and one warning is logged.

The same check measures how far behind the replica is, and that its connections see the rows: row-level security hides
every row from a role whose connections do not start in all-tenants mode, and empty lists look like lost work.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import deque
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import QueuePool

from agentcanvas import observability
from agentcanvas.db.rls import bypasses_policies, sees_no_rows
from agentcanvas.log import get_logger

log = get_logger(__name__)

PROBE_S = 2.0  # how long a read waits for the replica to answer before it reads the database
CHECK_S = 10.0  # how often it is looked at: its lag, and whether it is back
HISTORY = 360  # positions of the database remembered, one a check: an hour


class ReplicaUnavailable(RuntimeError):
    """The replica does not answer, or its answers would be wrong; the reads that use it read the database."""


async def _within[T](seconds: float, work: Coroutine[Any, Any, T]) -> T:
    """`work`'s result, or TimeoutError after `seconds` whatever `work` does: psycopg answers a cancellation only once
    the server took it, 10 s on a kept connection to a host that froze."""
    task = asyncio.ensure_future(work)
    task.add_done_callback(lambda t: t.cancelled() or t.exception())  # left behind: nobody else asks how it ended
    try:
        done, _ = await asyncio.wait({task}, timeout=seconds)
        if not done:
            raise TimeoutError(f"no answer in {seconds:g} s")
        return task.result()
    finally:
        task.cancel()


def behind(positions: list[tuple[float, int]], replayed: int, now: float, last_s: float | None) -> float:
    """Seconds a replica at `replayed` is behind a database whose log was at each of `positions` (when, where; oldest
    first). `last_s`: how long ago the last transaction it replayed was made, for one behind since before the first."""
    missing = [at for at, position in positions if position > replayed]
    if not missing:
        return 0.0
    if len(missing) == len(positions) and last_s is not None:
        return last_s
    return now - missing[0]


class Replica:
    def __init__(
        self,
        engine: AsyncEngine,
        sessionmaker: async_sessionmaker[AsyncSession],
        primary: AsyncEngine,
        primary_sessionmaker: async_sessionmaker[AsyncSession],
    ) -> None:
        self.engine, self.sessionmaker = engine, sessionmaker
        self.primary, self.primary_sessionmaker = primary, primary_sessionmaker
        self.down: str | None = None  # why it is not read
        self.hides_rows = False  # it answers, but row-level security would hide every row
        self.bypasses = False  # its role skips row-level security, which keeps organisations apart
        self.refuses_bypass = False  # such a role is not read (Matura mode on a production server)
        self.lag_s: float | None = None  # None: not known (SQLite, or a service that does not say)
        self._positions: deque[tuple[float, int]] = deque(maxlen=HISTORY)  # when, and where the database's log was
        self._task: asyncio.Task[None] | None = None

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """A session for reads: the replica's while it answers, else the database's."""
        if not await self._answers():
            observability.READ_FALLBACKS.inc()
            async with self.primary_sessionmaker() as s:
                yield s
            return
        async with self.sessionmaker() as s:
            try:
                yield s
            except DBAPIError as exc:
                if exc.connection_invalidated:  # lost in the middle of the read: the next one goes to the database
                    self._trip(exc)
                raise

    async def _answers(self) -> bool:
        if self.down is not None:
            return False
        pool = self.engine.pool
        if isinstance(pool, QueuePool) and pool.checkedout() >= pool.size() + max(pool._max_overflow, 0):
            return True  # every connection is in use: busy, not gone, and the database must not get its load too
        try:
            # on a connection of its own, given back at once: the caller's session begins its transaction only when it
            # is used, after the request's organisation is known (db/rls.py). The pool tests a kept connection
            await _within(PROBE_S, self._ping())
        except Exception as exc:  # noqa: BLE001 - refused, no answer in time, wrong password: read the database
            self._trip(exc)
            return False
        return True

    async def _ping(self) -> None:
        async with self.engine.connect():
            pass

    async def _role(self) -> tuple[bool, bool]:
        await self._ping()
        return await sees_no_rows(self.engine), await bypasses_policies(self.engine)

    def _trip(self, exc: BaseException) -> None:
        reason = " ".join(f"{type(exc).__name__}: {exc}".split())[:300]
        if self.down is None:
            log.warning("replica.down", error=reason, hint="its reads go to the database until it answers again")
        self.down = reason
        observability.READ_REPLICA_DOWN.set(1)

    async def check(self) -> None:
        """Look at the replica: is it back, does it see the rows, how far behind is it. Never raises."""
        try:
            self.hides_rows, self.bypasses = await _within(PROBE_S * 2, self._role())
        except Exception as exc:  # noqa: BLE001 - as in `_answers`
            self._trip(exc)
            self._lag(None)
            return
        if self.hides_rows:
            self._trip(ReplicaUnavailable("its connections do not start with agentcanvas.all_tenants=on"))
            return
        if self.bypasses and self.refuses_bypass:
            self._trip(ReplicaUnavailable("its database role bypasses row-level security"))
            return
        if self.down is not None:
            log.info("replica.up", after=self.down)
            self.down = None
        observability.READ_REPLICA_DOWN.set(0)
        lag = None
        # a managed service may not say (Aurora has no log positions); the database's own trouble shows elsewhere
        with contextlib.suppress(Exception):
            lag = await _within(PROBE_S * 2, self._measure())
        self._lag(lag)

    def _lag(self, seconds: float | None) -> None:
        self.lag_s = seconds
        observability.READ_REPLICA_LAG.set(float("nan") if seconds is None else seconds)

    async def _measure(self) -> float | None:
        """How long ago the database wrote the oldest thing the replica has not replayed. By the database's own log
        positions: the replica's clock of the last replayed transaction also grows while nobody writes."""
        if self.engine.dialect.name != "postgresql":
            return None
        async with self.primary.connect() as conn:
            now = int((await conn.scalar(text("SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), '0/0')"))) or 0)
        self._positions.append((time.monotonic(), now))
        async with self.engine.connect() as conn:
            found = await conn.execute(
                text(
                    "SELECT pg_wal_lsn_diff(pg_last_wal_replay_lsn(), '0/0'),"
                    " extract(epoch FROM now() - pg_last_xact_replay_timestamp())"
                )
            )
            replayed, last = found.one()
        if replayed is None:  # not a streaming replica
            return None
        return behind(list(self._positions), int(replayed), time.monotonic(), None if last is None else float(last))

    def status(self) -> str:
        """For `/readyz`: raises when it is not read."""
        if self.down is not None:
            raise ReplicaUnavailable(self.down)
        return "ok" if self.lag_s is None else f"ok, {self.lag_s:.0f} s behind"

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="read-replica")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(CHECK_S)
            await self.check()
