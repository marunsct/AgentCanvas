"""The worker tier (OPS-2a): api servers check and save the runs they start and leave them to workers, each server
runs at most AGENTCANVAS_MAX_RUNS_PER_SERVER runs at once, and a run held back by a full server moves to another.

Two apps on one database play the servers. Dispatch needs Postgres (with SQLite every server does everything); the
per-server limit is tested on either database.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from conftest import TEST_DATABASE_URL
from sqlalchemy import select, update
from test_kill_switch import SLOW
from test_redeploy import run_row
from test_runs_v1 import make

from agentcanvas.api.main import create_app
from agentcanvas.db.models import InterruptTask, Organization, Run, Thread
from agentcanvas.errors import Conflict, Unavailable
from agentcanvas.runtime.admission import MOVED
from agentcanvas.runtime.runner import CANCELLED_BY_USER
from agentcanvas.services import dispatch, run_hold
from agentcanvas.settings import Settings

pg = pytest.mark.skipif(not TEST_DATABASE_URL, reason="dispatch needs Postgres: with SQLite one server does all")


@asynccontextmanager
async def server(settings: Settings, **changes) -> AsyncIterator[tuple[Any, httpx.AsyncClient]]:
    """Another server on the same database, with its own settings (role, per-server limit)."""
    app = create_app(settings.model_copy(update=changes))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            yield app, client


async def _start(client: httpx.AsyncClient, wf: str, seconds: float) -> str:
    r = await client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": seconds}, "stream": False})
    assert r.status_code == 202, r.text
    return r.json()["run_id"]


async def _until(check, timeout: float = 10.0) -> None:
    for _ in range(int(timeout / 0.02)):
        if await check():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("it did not happen in time")


def test_sqlite_has_one_server_that_does_everything():
    assert Settings(role="api", database_url="sqlite+aiosqlite:///x.db").run_role == "all"
    assert Settings(role="worker", database_url="postgresql://u:p@h/db").run_role == "worker"
    assert Settings().role == "all" and Settings().max_runs_per_server == 0  # as before, unless asked


# ------------------------------------------------------------------------------------------------ dispatch ----
@pg
async def test_a_run_started_on_an_api_server_is_run_by_a_worker(settings):
    async with server(settings, role="api") as (api, a), server(settings, role="worker") as (worker, _):
        assert api.state.dispatch is None and worker.state.dispatch is not None  # api servers take no runs
        wf = await make(a, SLOW)
        run_id = await _start(a, wf, 0.01)
        row = await run_row(api, run_id)
        assert row.status == "running" and row.handover and row.queued  # left for a worker
        assert row.pending["dispatch"]["workflow"]["id"] == wf and row.pending["input"] == {"seconds": 0.01}
        assert run_id not in api.state.runner.handles and run_id in api.state.runner.remote
        assert await api.state.handover.sweep(datetime.now(UTC) + timedelta(hours=1)) == []  # no server to lose

        assert await worker.state.dispatch.tick() == [run_id]  # the same id: its caller holds it
        assert (await asyncio.wait_for(worker.state.runner.wait(run_id), 20)).status == "success"
        far = await asyncio.wait_for(api.state.runner.wait(run_id), 10)  # the api server's handle follows the row
        assert far.status == "success" and far.admitted.is_set()
        kinds = [e["type"] for e in far.events]
        assert kinds[0] == "RUN_STARTED" and "STEP_STARTED" in kinds and kinds[-1] == "RUN_FINISHED"
        assert far.events[-1]["output"]["out"] == "slept" and far.events[-1]["runId"] == run_id
        row = await run_row(api, run_id)
        assert row.status == "success" and not row.handover and not row.queued and row.pending is None
        assert await worker.state.dispatch.tick() == []  # taken once


@pg
async def test_a_conversation_goes_on_through_an_api_server(settings):
    """The api server leaves the conversation to the database (its worker frees it): the next message goes through."""
    async with server(settings, role="api") as (api, a), server(settings, role="worker") as (worker, _):
        wf = await make(a, SLOW)
        first = await _start(a, wf, 0.01)
        thread_id = (await run_row(api, first)).thread_id
        assert thread_id not in api.state.runner.active_by_thread
        body = {"input": {"seconds": 0.01}, "stream": False, "thread_id": thread_id}
        busy = await a.post(f"/v1/workflows/{wf}/runs/stream", json=body)
        assert busy.status_code == 409  # still taken: one run at a time, whichever server holds it
        assert await worker.state.dispatch.tick() == [first]
        await asyncio.wait_for(api.state.runner.wait(first), 20)
        again = await a.post(f"/v1/workflows/{wf}/runs/stream", json=body)
        assert again.status_code == 202, again.text
        second = again.json()["run_id"]
        assert await worker.state.dispatch.tick() == [second]
        assert (await asyncio.wait_for(api.state.runner.wait(second), 20)).status == "success"


@pg
async def test_deleting_a_conversation_whose_run_no_worker_took_is_at_once(settings):
    async with server(settings, role="api") as (api, a):
        wf = await make(a, SLOW)
        run_id = await _start(a, wf, 30)
        thread_id = (await run_row(api, run_id)).thread_id
        res = await asyncio.wait_for(a.delete(f"/v1/threads/{thread_id}"), 5)
        assert res.status_code == 204, res.text
        async with api.state.db.sessionmaker() as s:
            assert await s.get(Thread, thread_id) is None


@pg
async def test_a_stream_from_an_api_server_carries_the_run_to_its_end(settings):
    async with server(settings, role="api") as (_, a), server(settings, role="worker") as (worker, _):
        wf = await make(a, SLOW)

        async def taken() -> bool:
            return bool(await worker.state.dispatch.tick())

        taker = asyncio.create_task(_until(taken))
        body = {"input": {"seconds": 0.01}, "stream": True}
        res = await asyncio.wait_for(a.post(f"/v1/workflows/{wf}/runs/stream", json=body), 20)
        await taker
        assert res.status_code == 200
        assert '"RUN_STARTED"' in res.text and '"RUN_FINISHED"' in res.text and '"slept"' in res.text


@pg
async def test_a_guarded_stream_from_an_api_server_carries_nothing_unchecked(settings):
    """The worker checks the answer; the api server that streams it must know that a guard covers the run."""
    from test_stream_guard import SECRET, _events, _publish, _redact, bearer, greeter

    async with server(settings, role="api") as (_, a), server(settings, role="worker") as (worker, _):
        _, dep, key = await _publish(a, lambda wf: greeter(wf, "Hello"))
        await _redact(a)

        async def taken() -> bool:
            return bool(await worker.state.dispatch.tick())

        taker = asyncio.create_task(_until(taken))
        body = {"input": {"who": SECRET}}
        res = await asyncio.wait_for(a.post(f"/v1/deployments/{dep}/runs/stream", json=body, headers=bearer(key)), 20)
        await taker
        assert res.status_code == 200 and SECRET not in res.text
        assert _events(res.text)[-1]["output"]["out"].startswith("Hello")


@pg
async def test_exactly_one_worker_takes_a_run(settings):
    async with (
        server(settings, role="api") as (_, a),
        server(settings, role="worker") as (w1, _),
        server(settings, role="worker") as (w2, _),
    ):
        wf = await make(a, SLOW)
        runs = {await _start(a, wf, 0.01) for _ in range(4)}
        one, two = await asyncio.gather(w1.state.dispatch.tick(), w2.state.dispatch.tick())
        assert sorted(one + two) == sorted(runs) and not set(one) & set(two)
        for w, ids in ((w1, one), (w2, two)):
            for run_id in ids:
                assert (await asyncio.wait_for(w.state.runner.wait(run_id), 20)).status == "success"


@pg
async def test_a_sync_endpoint_on_an_api_server_answers_with_the_result(settings):
    from test_publish import bearer

    async with server(settings, role="api") as (_, a), server(settings, role="worker") as (worker, _):
        wf = await make(a, SLOW)
        pub = (await a.post(f"/v1/workflows/{wf}/publish", json={})).json()
        dep, key = pub["deployment"]["id"], pub["api_key"]
        call = asyncio.create_task(
            a.post(f"/v1/deployments/{dep}/runs/wait", json={"input": {"seconds": 0.01}}, headers=bearer(key))
        )

        async def taken() -> bool:
            return bool(await worker.state.dispatch.tick())

        await _until(taken)
        r = await asyncio.wait_for(call, 20)
        assert r.status_code == 200 and r.json()["status"] == "success", r.text
        assert r.json()["output"]["out"] == "slept"


@pg
async def test_a_worker_takes_no_more_runs_than_its_limit(settings):
    async with server(settings, role="api") as (_, a), server(settings, role="worker", max_runs_per_server=1) as (w, _):
        wf = await make(a, SLOW)
        first, second = await _start(a, wf, 30), await _start(a, wf, 0.01)
        assert await w.state.dispatch.tick() == [first]
        assert w.state.runner.room() == 0 and await w.state.dispatch.tick() == []  # full: the other waits for room
        assert (await run_row(w, second)).handover is True
        assert await w.state.runner.cancel(first)
        await asyncio.wait_for(w.state.runner.wait(first), 10)
        assert await w.state.dispatch.tick() == [second]
        assert (await asyncio.wait_for(w.state.runner.wait(second), 20)).status == "success"


@pg
async def test_a_draining_worker_hands_its_run_to_another(settings):
    async with server(settings, role="api") as (api, a), server(settings, role="worker") as (w1, _):
        wf = await make(a, SLOW)
        run_id = await _start(a, wf, 30)
        assert await w1.state.dispatch.tick() == [run_id]

        async def started() -> bool:
            return any(e["type"] == "STEP_STARTED" for e in w1.state.runner.handles[run_id].events)

        await _until(started)
        assert await w1.state.runner.drain(0) == [run_id]
        assert await w1.state.dispatch.tick() == []  # a draining worker takes nothing
        row = await run_row(api, run_id)
        assert row.status == "interrupted" and row.handover
        async with server(settings, role="worker") as (w2, _):
            [continued] = await w2.state.handover.tick()  # continued from its checkpoint, as any hand-over
            far = api.state.runner.remote[run_id]

            async def follows() -> bool:
                return far.follow == continued

            await _until(follows)  # the api server's handle follows the run that continues it
            assert await w2.state.runner.cancel(continued)
            await asyncio.wait_for(far.done.wait(), 10)
            assert far.status == "cancelled"


@pg
async def test_stop_ends_a_run_no_worker_took_at_once(settings):
    async with server(settings, role="api") as (api, a):
        wf = await make(a, SLOW)
        run_id = await _start(a, wf, 30)
        thread_id = (await run_row(api, run_id)).thread_id
        async with server(settings, role="api") as (_, b):  # pressed on another api server
            res = await b.post(f"/v1/runs/{run_id}/cancel")
        assert res.json() == {"cancelled": True, "pending": False}
        row = await run_row(api, run_id)
        assert row.status == "cancelled" and row.error == CANCELLED_BY_USER and not row.handover
        async with api.state.db.sessionmaker() as s:
            assert (await s.get(Thread, thread_id)).status == "idle"  # free for the next message
        far = await asyncio.wait_for(api.state.runner.wait(run_id), 10)
        assert far.status == "cancelled" and far.events[-1]["code"] == "cancelled"


@pg
async def test_stop_all_runs_ends_dispatched_runs(settings):
    async with server(settings, role="api") as (api, a):
        wf = await make(a, SLOW)
        run_id = await _start(a, wf, 30)
        res = await a.post("/v1/org/runs/stop", json={"reason": "runaway"})
        assert res.status_code == 200 and res.json()["cancelled"] == [run_id]
        assert (await run_row(api, run_id)).status == "cancelled"


@pg
async def test_a_worker_stops_a_run_at_once_when_told(settings):
    """Workers listen on Postgres: a dispatched run is taken without waiting for the poll, and Stop pressed on an api
    server reaches the worker running the run in well under its heartbeat interval."""
    async with server(settings, role="api") as (api, a), server(settings, role="worker", dispatch_poll_s=60) as (w, _):
        w.state.dispatch.start()

        async def listening() -> bool:
            return w.state.dispatch.listening

        await _until(listening)
        wf = await make(a, SLOW)
        run_id = await _start(a, wf, 30)

        async def running() -> bool:
            h = w.state.runner.handles.get(run_id)
            return h is not None and h.started

        await _until(running, 5)  # the notice woke it: the poll is a minute
        assert (await a.post(f"/v1/runs/{run_id}/cancel")).json() == {"cancelled": True, "pending": True}
        h = await asyncio.wait_for(w.state.runner.wait(run_id), 3)
        assert h.status == "cancelled"
        assert (await run_row(api, run_id)).error == CANCELLED_BY_USER


@pg
async def test_an_api_server_checks_the_start_itself(settings):
    """A refusal answers the request (a hold here): nothing is left for a worker."""
    async with server(settings, role="api") as (api, a):
        wf = await make(a, SLOW)
        async with api.state.db.sessionmaker() as s:
            await run_hold.take(s, "org_default", "org", None, "incident", None, "usr_dev")
        r = await a.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": 0.01}, "stream": False})
        assert r.status_code >= 400
        async with api.state.db.sessionmaker() as s:
            assert (await s.scalars(select(Run.id).where(Run.handover.is_(True)))).all() == []


@pg
async def test_a_worker_refuses_a_run_of_an_organisation_suspended_since(settings):
    async with server(settings, role="api") as (api, a), server(settings, role="worker") as (w, _):
        wf = await make(a, SLOW)
        run_id = await _start(a, wf, 0.01)
        thread_id = (await run_row(api, run_id)).thread_id
        async with api.state.db.sessionmaker() as s:
            await s.execute(
                update(Organization)
                .where(Organization.id == "org_default")
                .values(operator_suspended_at=datetime.now(UTC), operator_suspend_reason="unpaid")
            )
            await s.commit()
        assert await w.state.dispatch.tick() == []
        row = await run_row(api, run_id)
        assert row.status == "error" and "suspended" in row.error and not row.handover
        async with api.state.db.sessionmaker() as s:
            assert (await s.get(Thread, thread_id)).status == "idle"
        assert (await asyncio.wait_for(api.state.runner.wait(run_id), 10)).status == "error"


# ---------------------------------------------------------------------------------------- per-server limit ----
@pytest.fixture
async def capped(settings) -> AsyncIterator[tuple[Any, httpx.AsyncClient]]:
    async with server(settings, max_runs_per_server=1) as pair:
        yield pair


async def test_a_full_server_holds_runs_back_until_one_ends(capped):
    app, client = capped
    runner = app.state.runner
    wf = await make(client, SLOW)
    first = await _start(client, wf, 30)

    async def running() -> bool:
        return runner.handles[first].admitted.is_set()

    await _until(running)
    second = await _start(client, wf, 0.01)

    async def held() -> bool:
        return any(e.get("name") == "ac.queued" for e in runner.handles[second].events)

    await _until(held)
    [note] = [e for e in runner.handles[second].events if e.get("name") == "ac.queued"]
    assert note["value"] == {"position": 1, "limit": 1, "server": True}  # this server's limit, not the organisation's
    assert runner.room() == 0 and (await run_row(app, second)).queued
    assert await runner.cancel(first)
    assert (await asyncio.wait_for(runner.wait(second), 20)).status == "success"


async def test_a_run_a_full_server_holds_back_moves_to_another(capped, settings):
    app, client = capped
    runner = app.state.runner
    runner.admission.move_after_s = 0.2
    wf = await make(client, SLOW)
    first = await _start(client, wf, 30)

    async def running() -> bool:
        return runner.handles[first].admitted.is_set()

    await _until(running)
    second = await _start(client, wf, 0.01)
    h = await asyncio.wait_for(runner.wait(second), 10)
    assert h.status == "interrupted" and h.events[-1]["message"] == MOVED
    row = await run_row(app, second)
    assert row.status == "interrupted" and row.handover and row.queued and row.pending["input"] == {"seconds": 0.01}
    assert await app.state.handover.tick() == []  # full: it continues none
    async with server(settings) as (other, _):
        [continued] = await other.state.handover.tick()
        assert (await asyncio.wait_for(other.state.runner.wait(continued), 20)).status == "success"
    await runner.cancel(first)


async def test_without_a_limit_a_server_takes_any_number(app, api_client):
    assert app.state.runner.room() is None and app.state.runner.admission.room() is None
    assert dispatch.MOVE_AFTER_POLLS * app.state.settings.dispatch_poll_s == app.state.runner.admission.move_after_s


@pg
async def test_a_dispatched_run_keeps_the_environment_it_runs_as(settings):
    """A run an api server dispatches runs on the worker with its environment's secrets, variables and connections
    (DEV-2), not every environment's."""
    async with server(settings, role="api") as (api, a), server(settings, role="worker") as (worker, _):
        wf = await make(a, SLOW)
        r = await a.post(
            f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": 2}, "stream": False, "environment": "staging"}
        )
        assert r.status_code == 202, r.text
        run_id = r.json()["run_id"]
        assert (await run_row(api, run_id)).pending["dispatch"]["environment"] == "staging"
        assert await worker.state.dispatch.tick() == [run_id]
        assert worker.state.runner.handles[run_id].environment == "staging"
        await worker.state.runner.cancel(run_id)
        await asyncio.wait_for(worker.state.runner.wait(run_id), 20)


@pg
async def test_a_dispatched_run_keeps_the_organisations_model_prices(settings):
    """A run a worker adopts prices its model calls with the organisation's registry (AIQ-06a), as one the api
    server ran itself would: the start check that loads the prices runs again on the worker."""
    async with server(settings, role="api") as (_api, a), server(settings, role="worker") as (worker, _):
        r = await a.put(
            "/v1/org/models", json={"model_id": "ollama:house-model", "price_in_per_mtok": 1.5, "price_out_per_mtok": 3}
        )
        assert r.status_code in (200, 201), r.text
        wf = await make(a, SLOW)
        r = await a.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": 2}, "stream": False})
        assert r.status_code == 202, r.text
        run_id = r.json()["run_id"]
        assert await worker.state.dispatch.tick() == [run_id]
        models = worker.state.runner.handles[run_id].models
        assert models is not None and "ollama:house-model" in models.models, models
        await worker.state.runner.cancel(run_id)
        await asyncio.wait_for(worker.state.runner.wait(run_id), 20)


# ------------------------------------------------------------------------------ one round, without Postgres ---
class FakeRunner:
    """Takes a run, or refuses it as `refused` says (run id -> error); room for `rooms`."""

    def __init__(self, rooms: int | None = None, **refused: Exception):
        self.rooms, self.refused, self.took, self.draining = rooms, refused, [], False

    def room(self) -> int | None:
        return None if self.rooms is None else self.rooms - len(self.took)

    async def adopt(self, run_id: str) -> None:
        if exc := self.refused.get(run_id):
            raise exc
        self.took.append(run_id)


async def _dispatched(app, wf: str, *ids: str, **more: Any) -> None:
    """Runs left for a worker, each of its own conversation and with one answered Inbox item."""
    async with app.state.db.sessionmaker() as s:
        for run_id in ids:
            s.add(Thread(id=f"th_{run_id}", workflow_id=wf, status="running"))
            await s.flush()
            s.add(Run(id=run_id, thread_id=f"th_{run_id}", ir_hash="x", status="running", handover=True, queued=True,
                      pending={"decided": [f"int_{run_id}", 5]}, **more))  # fmt: skip
            await s.flush()
            s.add(InterruptTask(id=f"int_{run_id}", thread_id=f"th_{run_id}", run_id=run_id, canvas_node_id="n_a",
                                kind="approval", payload={}, status="decided", decision={"ok": True}))  # fmt: skip
        await s.commit()


async def _now(app, run_id: str) -> tuple[Any, ...]:
    async with app.state.db.sessionmaker() as s:
        run, thread = await s.get(Run, run_id), await s.get(Thread, f"th_{run_id}")
        item = await s.get(InterruptTask, f"int_{run_id}")
        return run.status, run.handover, run.error, thread.status, item.status, item.decision


async def test_each_dispatched_run_is_taken_once_and_no_more_than_there_is_room_for(app, api_client):
    await _dispatched(app, await make(api_client, SLOW), "run_1", "run_2", "run_3")
    one, two = FakeRunner(rooms=1), FakeRunner()
    first, second = dispatch.DispatchJob(app.state.db, one), dispatch.DispatchJob(app.state.db, two)
    assert await first.tick() == ["run_1"] == one.took and await first.tick() == []  # full
    two.draining = True
    assert await second.tick() == []
    two.draining = False
    assert await second.tick() == ["run_2", "run_3"] and await second.tick() == []
    assert not await second._claim("run_1")  # a server that read the queue before the other took it
    assert (await _now(app, "run_1"))[:2] == ("running", False)


async def test_a_run_a_server_cannot_start_waits_for_another_or_ends_with_the_reason(app, api_client):
    """A server going away gives its run back; any other failure ends it, and its Inbox answer is asked again. What a
    database error says can hold the run's data: only its kind is shown."""
    await _dispatched(app, await make(api_client, SLOW), "run_away", "run_no", "run_odd", "run_ok")
    runner = FakeRunner(run_away=Unavailable("draining"), run_no=Conflict("the organisation is suspended"),
                        run_odd=OSError("password=hunter2"))  # fmt: skip
    assert await dispatch.DispatchJob(app.state.db, runner).tick() == ["run_ok"]
    assert (await _now(app, "run_away"))[:2] == ("running", True)
    for run_id, why in (("run_no", "the organisation is suspended"), ("run_odd", "OSError (see the server log)")):
        status, handover, error, *rest = await _now(app, run_id)
        assert (status, handover, rest) == ("error", False, ["interrupted", "pending", None]), run_id
        assert why in error and "hunter2" not in error
    assert await dispatch.DispatchJob(app.state.db, FakeRunner()).tick() == ["run_away"]


async def test_a_stopped_run_nobody_took_ends_and_its_answer_is_asked_again(app, api_client):
    wf = await make(api_client, SLOW)
    await _dispatched(app, wf, "run_wait", "run_taken", "run_left")
    await _dispatched(app, wf, "run_marked", stop_requested=True, stop_reason="stopped by Ada")
    db, runner = app.state.db, FakeRunner()
    assert await dispatch.DispatchJob(db, runner)._claim("run_taken")
    async with db.sessionmaker() as s:
        stopped = await dispatch.stop(s, ["run_wait", "run_taken", "run_gone"], "enough")
        assert sorted(stopped) == ["run_taken", "run_wait"]
        assert await dispatch.stop(s, [], "enough") == []
        await s.commit()
    again = ("interrupted", "pending", None)
    assert await _now(app, "run_wait") == ("cancelled", False, "enough", *again)
    assert (await _now(app, "run_taken"))[:3] == ("running", False, None)  # only marked: its server stops it
    async with db.sessionmaker() as s:
        assert (await s.get(Run, "run_taken")).stop_reason == "enough"
    assert await dispatch.DispatchJob(db, runner).tick() == ["run_left"]
    assert await _now(app, "run_marked") == ("cancelled", False, "stopped by Ada", *again)  # keeps who stopped it
