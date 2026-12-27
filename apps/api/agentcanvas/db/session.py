"""Async engine/session management and startup migrations."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from agentcanvas.db import held
from agentcanvas.db.replica import Replica
from agentcanvas.db.rls import TenantSession, connect_options
from agentcanvas.log import get_logger

log = get_logger(__name__)

MIGRATIONS = Path(__file__).parents[2] / "migrations"


def async_url(url: str) -> str:
    """Normalise a database URL to an async SQLAlchemy driver URL."""
    if url.startswith("postgresql://") or url.startswith("postgres://"):
        return "postgresql+psycopg://" + url.split("://", 1)[1]
    if url.startswith("sqlite:///"):
        return "sqlite+aiosqlite:///" + url.removeprefix("sqlite:///")
    return url


def langgraph_url(url: str) -> str:
    """The same database as a plain psycopg connection string (for LangGraph's Postgres saver/store)."""
    return "postgresql://" + url.split("://", 1)[1] if url.startswith("postgresql+") else url


def checkpoints_beside(database: Path) -> Path:
    """With SQLite, the second file of an installation: the conversations' saved state (what a paused run goes on
    from) and long-term memory, beside the database file (agentcanvas.db: agentcanvas.checkpoints.db). The two belong
    together: a backup, a restore or a copy by hand takes both (ops/backup.py)."""
    return database.with_name(database.stem + ".checkpoints" + (database.suffix or ".db"))


class Database:
    def __init__(
        self, url: str, pool_size: int | None = None, max_overflow: int | None = None, read_url: str | None = None
    ):
        self.url = async_url(url)
        pool: dict[str, int] = {}
        if self.url.startswith("postgresql") and pool_size is not None:  # connections per API process
            pool = {"pool_size": pool_size, "max_overflow": max_overflow or 0}
        # every connection starts in all-tenants mode; a Matura request narrows its session (db/rls.py)
        self.engine: AsyncEngine = create_async_engine(
            self.url, pool_pre_ping=True, connect_args=connect_options(self.url), **_poolclass(self.url), **pool
        )
        if self.engine.dialect.name == "sqlite":
            hook = _sqlite_foreign_keys if _sqlite_in_memory(self.url) else _sqlite_file_connection
            event.listen(self.engine.sync_engine, "connect", hook)
        held.watch(self.engine.sync_engine)
        self.sessionmaker = async_sessionmaker(self.engine, expire_on_commit=False, sync_session_class=TenantSession)
        # OPS-12: a read-only copy (AGENTCANVAS_DATABASE_READ_URL) for the reads that may lag behind (`read_session`);
        # its sessions are narrowed to the request's organisation like every other (TenantSession). None: the database
        self.read_engine: AsyncEngine | None = None
        self.read_sessionmaker = self.sessionmaker
        self.replica: Replica | None = None
        if read_url:
            read = async_url(read_url)
            self.read_engine = create_async_engine(
                read, pool_pre_ping=True, connect_args=connect_options(read), **_poolclass(read), **pool
            )
            if self.read_engine.dialect.name == "sqlite":
                event.listen(self.read_engine.sync_engine, "connect", _sqlite_file_connection)
            held.watch(self.read_engine.sync_engine)
            self.read_sessionmaker = async_sessionmaker(
                self.read_engine, expire_on_commit=False, sync_session_class=TenantSession
            )
            self.replica = Replica(self.read_engine, self.read_sessionmaker, self.engine, self.sessionmaker)

    def read_session(self) -> AbstractAsyncContextManager[AsyncSession]:
        """A session for reads that may lag a little: the read-only copy's while there is one and it answers, else the
        database's (db/replica.py). Never write with it."""
        return self.sessionmaker() if self.replica is None else self.replica.session()

    @property
    def is_postgres(self) -> bool:
        return self.engine.dialect.name == "postgresql"

    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.sessionmaker() as s:
            yield s

    async def migrate(self) -> None:
        """Alembic `upgrade head` (runs in a worker thread because env.py drives its own event loop). A database
        newer than the code (the server was rolled back) is left as it is: Alembic cannot find its revision and would
        fail, and the migrations are additive, so the older code runs on it."""
        current, heads = await self.revisions()
        if _newer_than_code(current, heads):
            return
        await asyncio.to_thread(run_alembic, self.url, "upgrade", "head")

    async def revisions(self) -> tuple[set[str], set[str]]:
        """(the database's Alembic revisions, the code's heads); the first is empty when it was never migrated."""
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        from sqlalchemy import text
        from sqlalchemy.exc import DBAPIError

        cfg = Config()
        cfg.set_main_option("script_location", str(MIGRATIONS))
        heads = set(ScriptDirectory.from_config(cfg).get_heads())
        try:
            async with self.engine.connect() as c:
                current = set((await c.execute(text("SELECT version_num FROM alembic_version"))).scalars().all())
        except DBAPIError:  # no alembic_version table: never migrated
            current = set()
        return current, heads

    async def check_migrated(self) -> None:
        """With AUTO_MIGRATE off, refuse to start on a database the migrations have not reached (its queries would
        fail on missing columns, request by request). A revision this code does not know is a newer database (a
        rollback of the server): it is logged, and the server starts."""
        current, heads = await self.revisions()
        if current == heads or _newer_than_code(current, heads):
            return
        raise RuntimeError(
            f"the database is at migration {', '.join(sorted(current)) or 'none'} and this server needs "
            f"{', '.join(sorted(heads))}: run `alembic upgrade head` (the image: `python -m agentcanvas.db.migrate`), "
            "or set AGENTCANVAS_AUTO_MIGRATE=true"
        )

    async def dispose(self) -> None:
        if self.replica is not None:
            await self.replica.stop()
        await self.engine.dispose()
        if self.read_engine is not None:
            await self.read_engine.dispose()


def _poolclass(url: str) -> dict[str, Any]:
    """A task never holds one connection while it waits for another (db/held.py). An in-memory SQLite database has one
    connection, shared, and keeps its own pool."""
    if url.startswith("sqlite") and _sqlite_in_memory(url):
        return {}
    return {"poolclass": held.GivesBackFirst}


def _newer_than_code(current: set[str], heads: set[str]) -> bool:
    """The database is at a revision these migrations do not know: a later release migrated it (logged)."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    if not current or current == heads:
        return False
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    known = {r.revision for r in ScriptDirectory.from_config(cfg).walk_revisions()}
    if current <= known:
        return False
    log.warning(
        "db.newer_than_code", database=sorted(current), code=sorted(heads),
        hint="a later release migrated this database; it is left as it is (see Rolling back in the deploy guide)",
    )  # fmt: skip
    return True


def _sqlite_foreign_keys(dbapi_connection, _record) -> None:
    """SQLite enforces foreign keys (and so the schema's ON DELETE CASCADE) only when each connection asks: without it
    a deleted workflow left its versions, threads and deployments behind, and a published endpoint kept answering.
    Only the app's connections ask; migrations run on their own engine, where a batch table rebuild must not cascade."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def _sqlite_in_memory(url: str) -> bool:
    path = url.split("://", 1)[1].lstrip("/") if "://" in url else url
    return not path or path.startswith(":memory:") or "mode=memory" in url


def _sqlite_file_connection(dbapi_connection, record) -> None:
    """A file database also waits up to 15 s for another writer instead of failing at once (the default is 5 s, and a
    dozen background loops write), and keeps a write-ahead log so readers never wait for a writer: without it a long
    write (a run's save, a knowledge import) stalled every request that reads. `synchronous=NORMAL` is the setting the
    SQLite documentation recommends with WAL: a power cut can lose the last commits, never corrupt the file."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA busy_timeout=15000")  # first, so switching to WAL waits for a writer too
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()
    _sqlite_foreign_keys(dbapi_connection, record)


def run_alembic(url: str, action: str, revision: str) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", async_url(url).replace("%", "%%"))
    getattr(command, action)(cfg, revision)
