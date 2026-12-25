"""The shared run event stream (OPS-2b): a server that does not run a run streams it live, from `run_event`.

Two apps on one database play the servers. With AGENTCANVAS_RUN_EVENTS=shared any server streams any run (on either
database); a run an API server dispatched streams live from its worker through the API server (Postgres).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, select
from test_redeploy import run_row
from test_runs_v1 import events, linear, make, script
from test_secrets import VALUE, P, script_wf
from test_worker_tier import pg, server

from agentcanvas.db.models import RunEvent
from agentcanvas.runtime.event_stream import END, EventStream
from agentcanvas.settings import Settings

TWO_STEPS = linear(
    script("n_one", "examples.scripts:slow"), script("n_two", "examples.scripts:slow"), channels=("out", "seconds")
)


@pytest.fixture
def settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"run_events": "shared"})


async def _start(client, wf: str, seconds: float) -> tuple[str, str]:
    r = await client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": seconds}, "stream": False})
    assert r.status_code == 202, r.text
    return r.json()["run_id"], r.json()["thread_id"]


async def _rows(app, run_id: str) -> list[tuple[int, dict[str, Any]]]:
    async with app.state.db.sessionmaker() as s:
        q = select(RunEvent.seq, RunEvent.payload).where(RunEvent.run_id == run_id).order_by(RunEvent.seq)
        return [(seq, payload) for seq, payload in (await s.execute(q)).all()]


async def _written(app, run_id: str) -> list[tuple[int, dict[str, Any]]]:
    """The run's rows once its stream's end is written."""
    for _ in range(200):
        rows = await _rows(app, run_id)
        if rows and rows[-1][1]["type"] == END:
            return rows
        await asyncio.sleep(0.05)
    raise AssertionError("its end was not written")


def _kinds(evs: list[dict[str, Any]]) -> list[tuple[int, str]]:
    return [(e["seq"], e["type"]) for e in evs]


# ------------------------------------------------------------------------------------------------- writing ----
async def test_a_single_server_writes_nothing_by_default(settings):
    async with server(settings, run_events="local") as (app, client):
        assert not app.state.runner.share_events
        wf = await make(client, TWO_STEPS)
        run_id, _ = await _start(client, wf, 0.01)
        assert (await asyncio.wait_for(app.state.runner.wait(run_id), 20)).status == "success"
        await app.state.runner.stream.flush()
        assert await _rows(app, run_id) == []  # as before: its events live in this server's memory only


async def test_every_event_is_written_in_order_and_the_stream_ends(app, api_client):
    assert app.state.runner.share_events
    wf = await make(api_client, TWO_STEPS)
    run_id, _ = await _start(api_client, wf, 0.01)
    h = await asyncio.wait_for(app.state.runner.wait(run_id), 20)
    rows = await _written(app, run_id)
    assert [seq for seq, _ in rows] == list(range(1, len(h.events) + 2))  # no gaps, and the end one past the last
    assert [payload for _, payload in rows[:-1]] == h.events  # each as its server published it
    assert rows[-1][1] == {"type": END, "seq": len(h.events) + 1}


async def test_only_masked_events_are_written(app, api_client):
    assert (await api_client.put(f"{P}/secrets/API_TOKEN", json={"value": VALUE})).status_code == 204
    leaks = await script_wf(
        api_client,
        "leaks_secret",
        "from agentcanvas.sdk import secret\n\n\ndef run(state):\n    return {'out': 'value ' + secret('API_TOKEN')}\n",
    )
    r = await api_client.post(f"/v1/workflows/{leaks}/runs/stream", json={"stream": False})
    run_id = r.json()["run_id"]
    await asyncio.wait_for(app.state.runner.wait(run_id), 20)
    rows = await _written(app, run_id)
    text = repr(rows)
    assert VALUE not in text and "value ***" in text


# ------------------------------------------------------------------------------------------------ following ----
async def test_another_server_streams_a_run_live_and_can_re_attach(app, api_client, settings):
    async with server(settings) as (other, client):
        wf = await make(api_client, TWO_STEPS)
        run_id, _ = await _start(api_client, wf, 0.4)
        here = app.state.runner.handles[run_id]
        assert run_id not in other.state.runner.handles  # it runs on the first server only
        seen: list[dict[str, Any]] = []
        live = False
        async for event in other.state.runner.subscribe(run_id):
            seen.append(event)
            if event["type"] == "STEP_STARTED" and not here.done.is_set():
                live = True  # it arrived while the run still ran
        assert live
        assert seen == here.events  # in order, without gaps, ending with its outcome
        assert seen[-1]["type"] == "RUN_FINISHED" and seen[-1]["output"]["out"] == "slept"

        res = await client.get(f"/v1/runs/{run_id}/events", params={"after": 3})  # a re-attach on that server
        assert res.status_code == 200
        assert _kinds(events(res.text)) == _kinds(here.events[3:])


async def test_a_run_that_ended_on_another_server_is_streamed_for_a_while(app, api_client):
    wf = await make(api_client, TWO_STEPS)
    run_id, _ = await _start(api_client, wf, 0.01)
    h = await asyncio.wait_for(app.state.runner.wait(run_id), 20)
    await _written(app, run_id)
    app.state.runner.handles.pop(run_id)  # as if another server ran it
    res = await api_client.get(f"/v1/runs/{run_id}/events")
    assert res.status_code == 200 and events(res.text) == h.events
    assert (await api_client.get("/v1/runs/run_nobody/events")).status_code == 404


async def test_a_handed_over_run_is_followed_into_the_run_that_continues_it(app, api_client, settings):
    wf = await make(api_client, linear(script("n_slow", "examples.scripts:slow"), channels=("out", "seconds")))
    run_id, _ = await _start(api_client, wf, 0.5)
    await asyncio.sleep(0.1)
    runner = app.state.runner
    assert await runner.drain(0.05) == [run_id]
    runner.draining = False  # the next instance
    async with server(settings) as (other, _):
        follow = asyncio.create_task(_collect(other.state.runner.subscribe(run_id)))
        [resumed] = await app.state.handover.tick()
        assert (await asyncio.wait_for(runner.wait(resumed), 20)).status == "success"
        seen = await asyncio.wait_for(follow, 20)
    assert [e["seq"] for e in seen] == list(range(1, len(seen) + 1))  # one stream, numbered on
    kinds = [e["type"] for e in seen]
    assert kinds.count("RUN_STARTED") == 1 and kinds[-1] == "RUN_FINISHED"  # no `redeploy` error between
    assert seen[-1]["output"]["out"] == "slept"


async def _collect(stream) -> list[dict[str, Any]]:
    return [e async for e in stream]


async def test_a_stream_whose_server_died_ends_with_what_the_run_row_keeps(app, api_client):
    wf = await make(api_client, TWO_STEPS)
    run_id, _ = await _start(api_client, wf, 0.01)
    await asyncio.wait_for(app.state.runner.wait(run_id), 20)
    rows = await _written(app, run_id)
    async with app.state.db.sessionmaker() as s:  # its server wrote its start and one step, then died
        await s.execute(delete(RunEvent).where(RunEvent.run_id == run_id, RunEvent.seq > 2))
        await s.commit()
    stream = EventStream(app.state.db, poll_s=0.02, end_grace_s=0.1, check_s=0.02)
    seen = await asyncio.wait_for(_collect(stream.tail(run_id)), 10)
    assert [e["seq"] for e in seen] == list(range(1, len(seen) + 1))
    assert seen[:2] == [payload for _, payload in rows[:2]]
    assert seen[-1]["type"] == "RUN_FINISHED" and seen[-1]["output"]["out"] == "slept"  # from its row


async def test_a_follower_waits_for_the_run_a_claimed_hand_over_is_still_saving(app, api_client):
    """A hand-over claims the run (its row no longer waits for one) before it saves the run that continues it: a
    follower that looks in between waits for that run instead of ending the stream there."""
    from sqlalchemy import update

    from agentcanvas.db.models import Run

    wf = await make(api_client, TWO_STEPS)
    first, thread = await _start(api_client, wf, 0.01)
    nxt, _ = await _start(api_client, wf, 0.01)
    for run_id in (first, nxt):
        await asyncio.wait_for(app.state.runner.wait(run_id), 20)
        await _written(app, run_id)
    async with app.state.db.sessionmaker() as s:  # the first was drained: its stream ends with `redeploy`
        await s.execute(delete(RunEvent).where(RunEvent.run_id == first, RunEvent.seq > 2))
        s.add(RunEvent(run_id=first, seq=3, payload={"type": "RUN_ERROR", "code": "redeploy", "seq": 3}))
        s.add(RunEvent(run_id=first, seq=4, payload={"type": END, "seq": 4}))
        await s.execute(update(Run).where(Run.id == first).values(status="interrupted", handover=False))
        await s.execute(update(Run).where(Run.id == nxt).values(thread_id=thread, queue_key=None))
        await s.commit()
    stream = EventStream(app.state.db, poll_s=0.02, end_grace_s=2.0, check_s=0.02)
    follow = asyncio.create_task(_collect(stream.tail(first)))
    await asyncio.sleep(0.3)  # the follower has looked: no run continues it yet
    assert not follow.done()
    async with app.state.db.sessionmaker() as s:  # now it is saved
        await s.execute(update(Run).where(Run.id == nxt).values(queue_key=first))
        await s.commit()
    seen = await asyncio.wait_for(follow, 10)
    assert [e["seq"] for e in seen] == list(range(1, len(seen) + 1))
    assert seen[-1]["type"] == "RUN_FINISHED" and seen[-1]["output"]["out"] == "slept"  # the run that continues it


# ---------------------------------------------------------------------------------------------- clean up ----
async def test_events_go_a_while_after_their_run_ended(app, api_client):
    stream = app.state.runner.stream
    wf = await make(api_client, TWO_STEPS)
    done_id, _ = await _start(api_client, wf, 0.01)
    await asyncio.wait_for(app.state.runner.wait(done_id), 20)
    await _written(app, done_id)
    running_id, _ = await _start(api_client, wf, 30)
    for _ in range(100):
        await stream.flush()
        if await _rows(app, running_id):
            break
        await asyncio.sleep(0.05)
    now = datetime.now(UTC)
    assert await stream.sweep(now) == 0  # just ended: kept for its late followers
    assert await stream.sweep(now + timedelta(seconds=stream.keep_s + 1)) == 1
    assert await _rows(app, done_id) == [] and await _rows(app, running_id) != []  # a running run keeps its own
    assert (await run_row(app, done_id)).events  # its row keeps what lasts
    await app.state.runner.cancel(running_id)
    await asyncio.wait_for(app.state.runner.wait(running_id), 20)


# ----------------------------------------------------------------------------------------- the worker tier ----
@pg
async def test_a_dispatched_run_streams_live_through_its_api_server(settings):
    async with (
        server(settings, role="api", run_events="local") as (api, a),
        server(settings, role="worker", run_events="local") as (worker, _),
        server(settings, role="api", run_events="local") as (api2, _),
    ):
        assert api.state.runner.share_events and worker.state.runner.share_events  # a worker tier always shares
        wf = await make(a, TWO_STEPS)
        run_id, _ = await _start(a, wf, 0.4)
        assert [p["type"] for _, p in (await _rows(api, run_id))[:1]] == ["RUN_STARTED"]  # its start, written there
        assert await worker.state.dispatch.tick() == [run_id]
        far, there = api.state.runner.remote[run_id], worker.state.runner.handles[run_id]

        async def stepped() -> bool:
            return any(e["type"] == "STEP_STARTED" for e in far.events)

        for _ in range(200):
            if await stepped():
                break
            await asyncio.sleep(0.02)
        assert await stepped() and not there.done.is_set()  # live, while it still runs on the worker
        followed = asyncio.create_task(_collect(api2.state.runner.subscribe(run_id)))  # a server with no handle
        assert (await asyncio.wait_for(worker.state.runner.wait(run_id), 20)).status == "success"
        assert (await asyncio.wait_for(api.state.runner.wait(run_id), 20)).status == "success"
        assert _kinds(far.events) == _kinds(there.events)  # the same stream: one start, no gaps
        assert [e["type"] for e in far.events].count("RUN_STARTED") == 1
        assert far.events[-1]["output"]["out"] == "slept" and far.events[-1]["runId"] == run_id
        assert _kinds(await asyncio.wait_for(followed, 20)) == _kinds(there.events)
        assert api2.state.runner.stream.listening  # woken by Postgres notices
