"""No run start holds one database connection while it waits for another (FIX-5, db/held.py).

48 run starts at the same instant used up the pool (10 + 20): each request held its session's connection and waited
for a second one, until the pool's 30 s timeout; about 30 of them answered 500. With a single connection left in the
pool the same fault shows with one request, on any database: the start could only wait for itself. So every way to
start a run is started here with one connection left; then a real burst runs on a small pool on Postgres.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text, update
from test_apps import app_on, asking_greeter
from test_apps import publish as publish_app
from test_deployment_runs import SLOW, _running, make
from test_protocols import _publish, rpc
from test_publish import bearer, make_greeter
from test_share import share_on
from test_triggers import signed

from agentcanvas.api.main import create_app
from agentcanvas.db import held, rls
from agentcanvas.db.models import Organization, Project, Trigger
from agentcanvas.db.repositories import DEV_ORG
from agentcanvas.db.session import Database

POSTGRES = (os.getenv("TEST_DATABASE_URL") or "").startswith("postgres")
Start = Callable[[], Awaitable[None]]


@contextlib.asynccontextmanager
async def one_connection_left(db: Database) -> AsyncIterator[None]:
    """Everything but one connection of the pool is in use, and waiting for one fails after 3 s, not 30."""
    pool: Any = db.engine.pool
    before, pool._timeout = pool._timeout, 3
    most = pool.size() + pool._max_overflow
    taken: list[Any] = []
    try:
        while pool.checkedout() < most - 1:
            taken.append(await db.engine.connect())
        yield
    finally:
        pool._timeout = before
        for conn in taken:
            await conn.close()


def ended_well(r: httpx.Response) -> None:
    assert r.status_code in (200, 202), f"{r.status_code} {r.text[:300]}"


# ---------------------------------------------------------------- every way to start a run, by one request ----
async def draft(app: Any, api: Any) -> Start:
    wf = await make_greeter(api)

    async def start() -> None:
        r = await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}})
        ended_well(r)
        assert '"status": "success"' in r.text

    return start


async def deployment_with_key(app: Any, api: Any) -> Start:
    dep, key = await _publish(api, await make_greeter(api))

    async def start() -> None:
        r = await api.post(
            f"/v1/deployments/{dep}/runs", json={"input": {"who": "Ada"}},
            headers={**bearer(key), "Idempotency-Key": "burst-1"},
        )  # fmt: skip
        ended_well(r)

    return start


async def deployment_wait(app: Any, api: Any) -> Start:
    dep, key = await _publish(api, await make_greeter(api))

    async def start() -> None:
        r = await api.post(f"/v1/deployments/{dep}/runs/wait", json={"input": {"who": "Ada"}}, headers=bearer(key))
        ended_well(r)
        assert r.json()["output"]["out"] == "Hello Ada"

    return start


async def mcp(app: Any, api: Any) -> Start:
    dep, key = await _publish(api, await make_greeter(api))
    call = rpc("tools/call", {"name": "greeter", "arguments": {"who": "Ada"}})

    async def start() -> None:
        r = await api.post(f"/v1/deployments/{dep}/mcp", json=call, headers=bearer(key))
        ended_well(r)
        assert r.json()["result"]["structuredContent"]["output"]["out"] == "Hello Ada"

    return start


async def a2a(app: Any, api: Any) -> Start:
    dep, key = await _publish(api, await make_greeter(api))
    said = {"message": {"role": "user", "messageId": "m1", "parts": [{"kind": "data", "data": {"who": "Ada"}}]}}

    async def start() -> None:
        r = await api.post(f"/v1/deployments/{dep}/a2a", json=rpc("message/send", said), headers=bearer(key))
        ended_well(r)
        assert r.json()["result"]["status"]["state"] == "completed"

    return start


async def share_link(app: Any, api: Any) -> Start:
    dep, _ = await _publish(api, await make_greeter(api))
    share = await share_on(api, dep)

    async def start() -> None:
        body = {"message": "Ada", "visitor": "v" * 32}
        r = await api.post(f"/v1/share/{share['token']}/runs/stream", json=body)
        ended_well(r)
        assert '"status": "success"' in r.text

    return start


async def an_app(app: Any, api: Any) -> Start:
    dep = await publish_app(api)
    await app_on(api, dep)

    async def start() -> None:
        r = await api.post(f"/v1/apps/{dep}/runs/stream", json={"input": {"who": "Ada"}})
        ended_well(r)
        assert '"status": "success"' in r.text

    return start


async def webhook(app: Any, api: Any) -> Start:
    wf = await make_greeter(api)
    trig = (
        await api.post(
            f"/v1/workflows/{wf}/triggers",
            json={"kind": "webhook", "config": {"input_mapping": {"who": "{{ body.name }}"}}},
        )
    ).json()
    body = json.dumps({"name": "Ada"}).encode()

    async def start() -> None:
        ended_well(await api.post(trig["url"], content=body, headers=signed(trig["secret"], body)))

    return start


async def schedule(app: Any, api: Any) -> Start:
    wf = await make_greeter(api)
    r = await api.post(f"/v1/workflows/{wf}/triggers", json={"kind": "cron", "config": {"schedule": "* * * * *"}})
    assert r.status_code == 201, r.text

    async def start() -> None:
        assert len(await app.state.cron.tick(datetime.now(UTC))) == 1

    return start


async def inbox_decision(app: Any, api: Any) -> Start:
    wf = await asking_greeter(api)
    r = await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}})
    assert '"interrupted"' in r.text, r.text[-500:]
    item = (await api.get("/v1/inbox", params={"workflow_id": wf})).json()[0]["id"]

    async def start() -> None:
        r = await api.post(f"/v1/inbox/{item}/decision", params={"stream": "true"}, json={"value": "Ace"})
        ended_well(r)
        assert '"status": "success"' in r.text

    return start


WAYS = [draft, deployment_with_key, deployment_wait, mcp, a2a, share_link, an_app, webhook, schedule, inbox_decision]


@pytest.mark.parametrize("way", WAYS, ids=lambda w: w.__name__)
async def test_a_run_starts_with_one_connection_left(app, api_client, way):
    start = await way(app, api_client)
    # nothing remembered from the preparation: each lookup of the start goes to the database, as in a new process
    app.state.org_settings.forget()
    if getattr(app.state, "auth_cache", None) is not None:
        app.state.auth_cache.clear()
    async with one_connection_left(app.state.db):
        await start()
        running = [h.done.wait() for h in app.state.runner.handles.values()]
        await asyncio.wait_for(asyncio.gather(*running), 30)
    assert app.state.runner.active_by_thread == {}


async def test_waiting_for_a_run_leaves_it_the_last_connection(app, api_client):
    """The run needs a connection to save its end: a request that waits for that end must not hold the last one."""
    dep, key = await _publish(api_client, await make(api_client, SLOW))
    r = await api_client.post(f"/v1/deployments/{dep}/runs", json={"input": {"seconds": 30}}, headers=bearer(key))
    run_id = r.json()["run_id"]
    await _running(app, run_id)
    cancel = rpc("CancelTask", {"id": run_id})
    async with one_connection_left(app.state.db):
        r = await api_client.post(
            f"/v1/deployments/{dep}/a2a", json=cancel, headers={**bearer(key), "A2A-Version": "1.0"}
        )
    assert r.json()["result"]["status"]["state"] == "TASK_STATE_CANCELED"


async def test_deleting_a_conversation_leaves_its_run_the_last_connection(app, api_client):
    """The run is stopped first and saves its end: the request that waits for it must not hold the last one."""
    wf = await make(api_client, SLOW)
    body = {"input": {"seconds": 30}, "thread_id": "th_last", "stream": False}
    r = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json=body)
    assert r.status_code == 202, r.text
    run_id = r.json()["run_id"]
    await _running(app, run_id)
    async with one_connection_left(app.state.db):
        r = await api_client.delete("/v1/threads/th_last")
        assert r.status_code == 204, r.text
    assert (await api_client.get(f"/v1/runs/{run_id}")).status_code == 404


async def test_a_schedule_stopped_as_it_starts_gives_its_minute_back(app, api_client, monkeypatch):
    """The claim is given back by another task (shielded from the stop): its caller must not hold the last one."""
    start = await schedule(app, api_client)

    async def never(*_a: Any, **_kw: Any) -> None:
        await asyncio.sleep(3600)

    async with one_connection_left(app.state.db):
        with monkeypatch.context() as m:
            m.setattr(app.state.runner, "start", never)
            ticking = asyncio.create_task(start())  # type: ignore[arg-type]
            await asyncio.sleep(0.5)
            ticking.cancel()
            with pytest.raises(asyncio.CancelledError):
                await ticking
        async with app.state.db.sessionmaker() as s:
            assert (await s.scalars(select(Trigger.last_fired))).all() == [None]


@pytest.mark.skipif(not POSTGRES, reason="a burst that waits for a server's pool: Postgres")
async def test_a_burst_of_starts_on_a_small_pool_all_succeed(settings):
    settings = settings.model_copy(update={"db_pool_size": 2, "db_max_overflow": 2})
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", timeout=60) as api:
            wf = await make_greeter(api)
            app.state.db.engine.pool._timeout = 5
            app.state.org_settings.forget()
            app.state.auth_cache.clear()
            url = f"/v1/workflows/{wf}/runs/stream"
            answers = await asyncio.gather(*(api.post(url, json={"input": {"who": f"{i}"}}) for i in range(16)))
    assert [r.status_code for r in answers] == [200] * 16
    failed = [r.text[-600:] for r in answers if '"status": "success"' not in r.text]
    assert not failed, f"{len(failed)} of 16 ended otherwise: {failed}"


# ------------------------------------------------------------------------------- what is given back, and what not ----
async def test_a_released_session_keeps_what_it_read_and_is_used_again(app):
    db: Database = app.state.db
    async with db.sessionmaker() as s:
        org = await s.get(Organization, DEV_ORG)
        assert org is not None and db.engine.pool.checkedout() == 1
        await held.release("a test")
        assert db.engine.pool.checkedout() == 0
        assert org.name and org in s  # still loaded, still the session's
        org.name = "Renamed"  # and a change made afterwards is saved by its owner, as always
        await s.commit()
    async with db.sessionmaker() as s:
        assert await s.scalar(select(Organization.name).where(Organization.id == DEV_ORG)) == "Renamed"


async def _flushed(s: Any) -> None:
    s.add(Project(id="prj_burst", org_id=DEV_ORG, name="burst"))
    await s.flush()


async def _not_flushed(s: Any) -> None:
    await s.scalar(select(Organization.id))
    s.add(Project(id="prj_burst", org_id=DEV_ORG, name="burst"))


async def _changed_object(s: Any) -> None:
    (await s.get(Organization, DEV_ORG)).name = "Changed"


async def _statement(s: Any) -> None:
    await s.execute(update(Organization).where(Organization.id == DEV_ORG).values(name="Changed"))


async def _locked(s: Any) -> None:
    await s.scalar(select(Organization.id).where(Organization.id == DEV_ORG).with_for_update())


async def _advisory(s: Any) -> None:
    await s.execute(text("SELECT pg_advisory_xact_lock(4711)"))


CHANGES = [_flushed, _not_flushed, _changed_object, _statement]
LOCKS = [pytest.param(f, marks=pytest.mark.skipif(not POSTGRES, reason="Postgres locks")) for f in (_locked, _advisory)]


@pytest.mark.parametrize("change", [*CHANGES, *LOCKS])
async def test_unsaved_changes_and_locks_are_neither_saved_nor_dropped(app, monkeypatch, change):
    db: Database = app.state.db
    async with db.sessionmaker() as s:
        before = await s.scalar(select(Organization.name).where(Organization.id == DEV_ORG))
    async with db.sessionmaker() as s:
        await change(s)
        with pytest.raises(held.HeldConnection):  # the tests are strict: a caller that does this is found
            await held.release("a test")
        monkeypatch.setattr(held, "STRICT", False)
        await held.release("a test")  # a server logs it and goes on
        async with db.engine.connect() as other:  # the pool leaves it alone too
            assert other
        assert s.in_transaction() and db.engine.pool.checkedout() == 1
        await s.rollback()  # still the caller's to decide
    async with db.sessionmaker() as s:
        assert await s.get(Project, "prj_burst") is None
        assert await s.scalar(select(Organization.name).where(Organization.id == DEV_ORG)) == before


@pytest.mark.skipif(not POSTGRES, reason="row-level security needs Postgres")
async def test_a_released_session_is_narrowed_to_its_organisation_again(app):
    seen = text(f"SELECT current_setting('{rls.TENANT}', true), current_setting('{rls.ALL_TENANTS}', true)")
    db: Database = app.state.db
    async with db.sessionmaker() as s:
        await s.scalar(select(Organization.id))
        await rls.scope(s, DEV_ORG)
        assert tuple((await s.execute(seen)).one()) == (DEV_ORG, "off")
        await held.release("a test")
        assert not s.in_transaction()
        assert tuple((await s.execute(seen)).one()) == (DEV_ORG, "off")


async def test_no_connection_in_time_is_a_503_to_retry(app, api_client):
    pool: Any = app.state.db.engine.pool
    pool._timeout = 0.2
    taken = [await app.state.db.engine.connect() for _ in range(pool.size() + pool._max_overflow)]
    try:
        r = await api_client.get("/v1/projects")
    finally:
        for conn in taken:
            await conn.close()
    assert r.status_code == 503, r.text
    assert r.headers["retry-after"] == "5" and r.json()["retry_after"] == 5
    assert r.headers["content-type"] == "application/problem+json" and "QueuePool" not in r.text
    assert (await api_client.get("/v1/projects")).status_code == 200
