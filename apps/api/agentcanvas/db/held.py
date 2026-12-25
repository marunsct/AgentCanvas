"""No task holds one database connection while it waits for another (FIX-5).

A session takes a connection from the pool at its first query and keeps it until its transaction ends. A request that
read something and then calls a service with a session of its own therefore holds one connection and waits for a
second. When as many requests as the pool has connections do that at the same moment, none can go on: all wait until
the pool's timeout (30 s) and fail. A burst of run starts did exactly this, because the route's session was still
open while `Runner.start` opened its own.

Two places give back what a task holds and does not need, whoever opened it, so no route or job has to remember:

- `Runner.start` calls `release` first: the caller's connection is free for the whole start.
- The pool (`GivesBackFirst`) does it when it has no idle connection for a task that already holds one: every other
  nested session (the rate limits, a policy read, a service called with the request's session still open).

What "does not need" means: the session's transaction only read. It is ended, and

- what the caller read stays usable: sessions keep their objects (`expire_on_commit=False`), and one used again takes
  a connection again and is narrowed to its organisation again (`db/rls.py`, at the start of every transaction);
- what the caller wrote is neither committed for it nor dropped: a session that wrote something, changed an object or
  holds a lock (`FOR UPDATE`, an advisory lock) keeps its connection. A caller that starts a run like that should
  have committed first: it is logged, and it raises in the tests (`STRICT`).

Held connections are known by task. A task that holds one and waits for tasks of its own (`gather`) is not seen:
give the connection back (`release`) before starting them.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from typing import Any
from weakref import WeakKeyDictionary

from sqlalchemy import event
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.ext.asyncio import async_session
from sqlalchemy.orm import Session
from sqlalchemy.pool import AsyncAdaptedQueuePool, PoolProxiedConnection

from agentcanvas.log import get_logger

log = get_logger(__name__)

STRICT = False  # the tests set it: starting a run with unsaved changes or a lock raises `HeldConnection`
# for the tests: called with (the sessions this task holds a connection with, the one that took another)
on_nested: Callable[[list[Session], Session], None] | None = None

_KEEPS = "agentcanvas_keeps"  # connection.info: its transaction wrote something or took a lock
_HOLDER = "agentcanvas_holder"  # session.info: the entry of `_tasks` that lists it
_READ = re.compile(r"(?:\s|\(|--[^\n]*(?:\n|$)|/\*[^*]*\*+(?:[^/*][^*]*\*+)*/)*(?:SELECT|WITH)\b", re.I)
# in a statement that starts like a read: a writing CTE, SELECT INTO, a row lock, an advisory lock, a notice sent at
# commit, a sequence, and this schema's own functions that write (tests/test_held_statements.py finds a new one)
_NOT_ONLY_READ = re.compile(
    r"\b(?:(?:INSERT|MERGE|SELECT\b[^()]*?)\s+INTO|UPDATE\s+(?:ONLY\s+)?\S+(?:\s+(?:AS\s+)?\S+)?\s+SET|DELETE\s+FROM"
    r"|FOR\s+(?:NO\s+KEY\s+UPDATE|UPDATE|KEY\s+SHARE|SHARE)"
    r"|pg_(?:try_)?advisory\w*|pg_notify|nextval|setval|audit_expire|audit_purge_org)\b",
    re.I,
)
_Holding = WeakKeyDictionary[Session, Connection]
_tasks: WeakKeyDictionary[asyncio.Task[Any], _Holding] = WeakKeyDictionary()


class HeldConnection(RuntimeError):
    """Code that starts a run still holds a connection with unsaved changes or a lock (raised only with `STRICT`)."""


class GivesBackFirst(AsyncAdaptedQueuePool):
    """The control database's pool: with no idle connection left, a task's read-only sessions give theirs back before
    the task opens another connection or waits for one (theirs may be of the read-only copy's pool too)."""

    def connect(self) -> PoolProxiedConnection:
        if self.checkedin() == 0 and (holding := _holding()):
            for session, connection in list(holding.items()):
                if not _unsaved(session, connection):
                    session.commit()  # only reads: nothing is saved (here in SQLAlchemy's greenlet, as its own calls)
        return super().connect()


def only_reads(statement: str) -> bool:
    """Whether ending the transaction after `statement` loses and publishes nothing. In doubt, no: the connection is
    kept, which costs a connection and never a change. `set_config` counts as a read: it sets the row-level
    security settings, which every transaction of a session sets again, and the time limits of one transaction."""
    return bool(_READ.match(statement)) and not _NOT_ONLY_READ.search(statement)


def watch(engine: Engine) -> None:
    """Note on each connection of `engine` whether its transaction did more than read."""

    def executed(conn: Connection, _cursor: Any, statement: str, *_args: Any) -> None:
        if not only_reads(statement):
            conn.info[_KEEPS] = True

    def returned(_dbapi: Any, record: Any) -> None:  # every transaction of a session ends with this
        record.info.pop(_KEEPS, None)

    event.listen(engine, "before_cursor_execute", executed)
    event.listen(engine.pool, "checkin", returned)


def track(session_class: type[Session]) -> None:
    """Know which sessions of `session_class` hold a connection, by the task that took it."""

    def began(session: Session, _transaction: Any, connection: Connection) -> None:
        task = _task()
        if task is None:
            return
        holding = _tasks.setdefault(task, WeakKeyDictionary())
        if session in holding:  # a savepoint in the same transaction
            return
        if on_nested is not None and holding:
            on_nested(list(holding), session)
        holding[session] = connection
        session.info[_HOLDER] = holding

    def ended(session: Session, transaction: Any) -> None:
        if transaction.parent is None and (holding := session.info.pop(_HOLDER, None)) is not None:
            holding.pop(session, None)  # whichever task ended it

    event.listen(session_class, "after_begin", began)
    event.listen(session_class, "after_transaction_end", ended)


async def release(why: str) -> None:
    """Give this task's connections back to the pool; `why`: what it is about to do, for the log."""
    for session, connection in list((_holding() or {}).items()):
        owner = async_session(session)
        if owner is None or _unsaved(session, connection):
            if STRICT:
                raise HeldConnection(f"{why}: the caller's session has unsaved changes or a lock; commit it first")
            log.warning("db.connection_held", doing=why, hint="the caller should commit its session first")
            continue
        await owner.commit()


def _task() -> asyncio.Task[Any] | None:
    try:
        return asyncio.current_task()
    except RuntimeError:  # no event loop in this thread
        return None


def _holding() -> _Holding | None:
    task = _task()
    return _tasks.get(task) if task is not None else None


def _unsaved(session: Session, connection: Connection) -> bool:
    return bool(
        session.new or session.dirty or session.deleted  # not sent to the database yet
        or session.in_nested_transaction()
        or not session.is_active  # a failed write: its caller has to roll it back
        or connection.closed or connection.invalidated
        or connection.info.get(_KEEPS)
    )  # fmt: skip
