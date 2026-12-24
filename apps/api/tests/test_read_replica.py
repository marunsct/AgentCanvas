"""The read-only copy of the database (AGENTCANVAS_DATABASE_READ_URL) is a help, never a dependency: when it does not
answer, the lists read the database, and `/readyz`, a metric and one warning say so."""

from __future__ import annotations

import asyncio
import shutil
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import text
from test_run_archive import converse, make_greeter

from agentcanvas import observability
from agentcanvas.api.main import create_app
from agentcanvas.db import replica as replica_
from agentcanvas.db.replica import Replica, behind
from agentcanvas.db.session import Database


def value(metric) -> float:
    return metric._value.get()


@asynccontextmanager
async def server(settings, read_url: str, **more):
    app = create_app(settings.model_copy(update={"database_read_url": read_url, **more}))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api,
    ):
        yield app, api


@pytest.fixture
def copy(settings, tmp_path, api_client) -> Path:  # api_client: its server made the tables
    """An SQLite file standing in for the replica: a copy taken now, which later writes never reach."""
    if not settings.database_url.startswith("sqlite"):
        pytest.skip("a file copy plays the replica on SQLite only")
    source, target = Path(settings.database_url.split("///", 1)[1]), tmp_path / "replica.db"
    for suffix in ("", "-wal", "-shm"):
        if Path(f"{source}{suffix}").exists():
            shutil.copy(f"{source}{suffix}", f"{target}{suffix}")
    return target


async def threads(api) -> list[str]:
    r = await api.get("/v1/threads")
    assert r.status_code == 200, r.text
    return [t["id"] for t in r.json()["items"]]


async def test_a_replica_that_goes_away_sends_its_reads_to_the_database_until_it_is_back(
    settings, copy, api_client, monkeypatch
):
    async with server(settings, f"sqlite+aiosqlite:///{copy}") as (app, api):
        replica: Replica = app.state.db.replica
        wf = await make_greeter(api)
        await converse(api, wf, "th_new")
        assert await threads(api) == []  # the copy, as it was
        assert (await api.get("/readyz", params={"verbose": 1})).json()["checks"]["replica"] == "ok"
        assert value(observability.READ_REPLICA_DOWN) == 0

        tried = 0
        real = replica.engine

        def refuse():
            nonlocal tried
            tried += 1
            raise OSError("connection refused")

        gone = SimpleNamespace(connect=refuse, pool=real.pool, dialect=real.dialect)
        monkeypatch.setattr(replica, "engine", gone)
        before = value(observability.READ_FALLBACKS)
        assert await threads(api) == ["th_new"]
        assert (await api.get("/v1/org/spending")).json()["total"]["runs"] == 1
        assert await threads(api) == ["th_new"]
        assert tried == 1  # the first read closed it for the others: none of them waits
        assert value(observability.READ_FALLBACKS) == before + 3
        assert value(observability.READ_REPLICA_DOWN) == 1
        ready = await api.get("/readyz", params={"verbose": 1})
        assert ready.status_code == 200 and ready.json()["degraded"] == ["replica"]  # in the load balancer still
        assert ready.json()["checks"]["replica"] == "failed: ReplicaUnavailable"
        await replica.check()
        assert await threads(api) == ["th_new"]  # not back yet

        monkeypatch.setattr(replica, "engine", real)
        await replica.check()
        assert await threads(api) == [] and value(observability.READ_REPLICA_DOWN) == 0
        assert "degraded" not in (await api.get("/readyz")).json()


async def test_a_replica_that_accepts_and_says_nothing_costs_one_read_the_wait(settings, api_client, monkeypatch):
    """A dead host's packets go nowhere: without a limit every list would hang until the connection times out."""
    if not settings.database_url.startswith("postgresql"):
        pytest.skip("SQLite has no server to be silent")
    monkeypatch.setattr(replica_, "PROBE_S", 0.3)
    silent = socket.create_server(("127.0.0.1", 0))
    try:
        port = silent.getsockname()[1]
        async with asyncio.timeout(20):
            async with server(settings, f"postgresql://x:y@127.0.0.1:{port}/z") as (app, api):  # it starts all the same
                assert app.state.db.replica.down
                app.state.db.replica.down = None
                assert await threads(api) == []
                assert "TimeoutError" in str(app.state.db.replica.down)
    finally:
        silent.close()


async def test_the_wait_ends_on_time_when_the_driver_does_not_let_go():
    """psycopg answers a cancellation only once the server took it: 12 s instead of 2 on a frozen host."""

    async def stubborn() -> None:
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            await asyncio.sleep(3)

    began = asyncio.get_running_loop().time()
    with pytest.raises(TimeoutError):
        await replica_._within(0.1, stubborn())
    assert asyncio.get_running_loop().time() - began < 2


async def test_a_replica_whose_rows_are_hidden_stops_the_start_and_is_not_read_later(settings, copy, monkeypatch):
    """A pooler that drops the startup option: every list would be empty, which looks like lost work."""

    async def hides(engine) -> bool:
        return str(copy) in str(engine.url)

    monkeypatch.setattr(replica_, "sees_no_rows", hides)
    with pytest.raises(RuntimeError, match="AGENTCANVAS_DATABASE_READ_URL"):
        async with server(settings, f"sqlite+aiosqlite:///{copy}"):
            pass


async def test_a_replica_whose_role_skips_row_level_security_is_not_read_where_that_is_refused(copy, monkeypatch):
    async def yes(_engine) -> bool:
        return True

    monkeypatch.setattr(replica_, "bypasses_policies", yes)
    db = Database(f"sqlite+aiosqlite:///{copy}", read_url=f"sqlite+aiosqlite:///{copy}")
    try:
        assert db.replica is not None
        await db.replica.check()
        assert db.replica.bypasses and db.replica.down is None  # a warning at the start, as for the database
        db.replica.refuses_bypass = True
        await db.replica.check()
        assert db.replica.down and "bypasses row-level security" in db.replica.down
    finally:
        await db.dispose()


async def test_every_connection_in_use_is_not_an_outage(settings):
    """A busy replica's reads wait for it: sending them to the database would move the load there."""
    if not settings.database_url.startswith("postgresql"):
        pytest.skip("needs a pool with a limit")
    db = Database(settings.database_url, 1, 0, read_url=settings.database_url)
    try:
        assert db.replica is not None
        async with db.replica.engine.connect():
            assert await db.replica._answers() and db.replica.down is None
        async with db.read_session() as s:
            assert await s.scalar(text("SELECT 1")) == 1
        await db.replica.check()
        assert db.replica.down is None and db.replica.lag_s is None  # it is no streaming replica
    finally:
        await db.dispose()


def test_the_lag_is_the_age_of_the_oldest_change_not_replayed():
    looks = [(0.0, 100), (10.0, 100), (20.0, 150), (30.0, 200)]
    assert behind(looks, 200, 31.0, 3600.0) == 0.0  # nobody wrote for an hour: not an hour behind
    assert behind(looks, 150, 31.0, 11.0) == 1.0
    assert behind(looks, 100, 31.0, 31.0) == 11.0
    assert behind(looks, 50, 31.0, 900.0) == 900.0  # behind since before the first look: its own clock
    assert behind(looks, 50, 31.0, None) == 31.0
