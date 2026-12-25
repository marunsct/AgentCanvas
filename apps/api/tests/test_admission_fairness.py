"""Fair queueing and quotas (OPS-4): free run slots go round the projects, and a project or a deployment may limit its
own runs at once, whether or not the organisation has a limit."""

from __future__ import annotations

import asyncio

import pytest
from test_kill_switch import SLOW, _start_slow
from test_protocols import _publish
from test_publish import bearer
from test_redeploy import run_row
from test_run_queue import _queued, _start
from test_runs_v1 import make

from agentcanvas.runtime.admission import _Queued, fair_order


def test_slots_go_round_the_projects_after_priority():
    queue = [
        _Queued("run_a1", 0, "k1", "prj_a", None), _Queued("run_a2", 0, "k2", "prj_a", None),
        _Queued("run_a3", 0, "k3", "prj_a", None), _Queued("run_b1", 0, "k4", "prj_b", None),
        _Queued("run_c1", 1, "k5", "prj_c", None), _Queued("run_b2", 0, "k6", "prj_b", None),
    ]  # fmt: skip
    order = [q.run_id for q in fair_order(queue)]
    # high first; then each project's oldest, oldest first; then each one's second oldest; and so on
    assert order == ["run_c1", "run_a1", "run_b1", "run_a2", "run_b2", "run_a3"]
    # a project with runs going already has had its turns
    assert [q.run_id for q in fair_order(queue[:4], {"prj_a": 2})] == ["run_b1", "run_a1", "run_a2", "run_a3"]


@pytest.fixture
def fast(app):
    app.state.runner.admission.poll_s = 0.05


async def _project(api_client, name: str) -> str:
    r = await api_client.post("/v1/projects", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _make_in(api_client, project_id: str, name: str) -> str:
    wf = (await api_client.post(f"/v1/projects/{project_id}/workflows", json={"name": name})).json()
    r = await api_client.put(
        f"/v1/workflows/{wf['id']}", json={"ir": {**SLOW, "id": wf["id"]}}, headers={"If-Match": "1"}
    )
    assert r.status_code == 200, r.text
    return wf["id"]


async def _admitted(app, run_id: str) -> bool:
    for _ in range(200):
        if not (await run_row(app, run_id)).queued:
            return True
        await asyncio.sleep(0.05)
    return False


async def test_a_project_limit_holds_its_own_runs_only(app, api_client, fast):
    wf = await make(api_client, SLOW)  # in prj_default; the organisation has no limit
    r = await api_client.put("/v1/projects/prj_default/run-limit", json={"max_concurrent_runs": 1})
    assert r.status_code == 200 and r.json() == {"max_concurrent_runs": 1}
    assert (await api_client.get("/v1/projects/prj_default/run-limit")).json() == {"max_concurrent_runs": 1}
    first = await _start_slow(app, api_client, wf)
    second = await _start(api_client, wf, 0)
    assert await _queued(app, second) == {"position": 1, "limit": 1, "project": True}  # its project's limit
    other = await _make_in(api_client, await _project(api_client, "Other team"), "theirs")
    elsewhere = await _start(api_client, other, 0)  # another project's run goes by
    assert (await asyncio.wait_for(app.state.runner.wait(elsewhere), 10)).status == "success"
    assert (await run_row(app, second)).queued

    queue = (await api_client.get("/v1/org/queue")).json()
    assert queue["limit"] is None and queue["running"] == 1 and queue["waiting"] == 1
    [mine] = [p for p in queue["projects"] if p["project_id"] == "prj_default"]
    assert mine["running"] == 1 and mine["waiting"] == 1 and mine["max_concurrent_runs"] == 1
    assert mine["oldest_wait_s"] is not None and mine["oldest_wait_s"] >= 0

    await app.state.runner.cancel(first)
    assert (await asyncio.wait_for(app.state.runner.wait(second), 10)).status == "success"
    r = await api_client.put("/v1/projects/prj_default/run-limit", json={"max_concurrent_runs": None})
    assert r.json() == {"max_concurrent_runs": None}  # no limit of its own again
    [entry, *_] = (await api_client.get("/v1/org/audit", params={"action": "put_project_run_limit"})).json()
    assert entry["detail"]["max_concurrent_runs"] is None


async def test_a_limit_of_its_own_stays_under_the_organisations(api_client):
    assert (await api_client.put("/v1/org/settings", json={"limits": {"max_concurrent_runs": 3}})).status_code == 200
    r = await api_client.put("/v1/projects/prj_default/run-limit", json={"max_concurrent_runs": 4})
    assert r.status_code == 422 and "3 runs at once" in r.text
    assert (
        await api_client.put("/v1/projects/prj_default/run-limit", json={"max_concurrent_runs": 0})
    ).status_code == 422
    assert (
        await api_client.put("/v1/projects/prj_default/run-limit", json={"max_concurrent_runs": 3})
    ).status_code == 200


async def test_free_slots_go_round_the_projects(app, api_client, fast):
    assert (await api_client.put("/v1/org/settings", json={"limits": {"max_concurrent_runs": 2}})).status_code == 200
    busy = await make(api_client, SLOW)
    r1 = await _start_slow(app, api_client, busy)
    r2 = await _start_slow(app, api_client, busy)  # the busy project holds both slots
    a1, a2 = await _start(api_client, busy, 30), await _start(api_client, busy, 30)  # and waits first
    other = await _make_in(api_client, await _project(api_client, "Other team"), "theirs")
    b1 = await _start(api_client, other, 30)
    # the other project has no run going: its oldest comes before the busy one's, though it waited less long
    assert (await _queued(app, b1) or {}).get("position") == 1
    assert (await _queued(app, a1) or {}).get("position") == 2
    await app.state.runner.cancel(r1)
    assert await _admitted(app, b1)
    assert (await run_row(app, a1)).queued and (await run_row(app, a2)).queued
    await app.state.runner.cancel(r2)
    assert await _admitted(app, a1)  # one each now: then the oldest
    assert (await run_row(app, a2)).queued
    for run_id in (a1, a2, b1):
        await app.state.runner.cancel(run_id)


async def test_a_deployment_limit_holds_its_runs_for_everyone_together(app, api_client, fast):
    dep, key = await _publish(api_client, await make(api_client, SLOW))
    r = await api_client.put(f"/v1/deployments/{dep}/run-limit", json={"max_concurrent_runs": 1})
    assert r.status_code == 200, r.text
    assert (await api_client.get(f"/v1/deployments/{dep}/run-limit")).json() == {"max_concurrent_runs": 1}
    auth = bearer(key)
    first = (await api_client.post(f"/v1/deployments/{dep}/runs", json={"input": {"seconds": 30}}, headers=auth)).json()
    assert await _admitted(app, first["run_id"])  # it has the slot: else the second is told it is second in the queue
    second = (await api_client.post(f"/v1/deployments/{dep}/runs", json={"input": {"seconds": 0}}, headers=auth)).json()
    assert await _queued(app, second["run_id"]) == {"position": 1, "limit": 1, "deployment": True}
    await app.state.runner.cancel(first["run_id"])
    assert (await asyncio.wait_for(app.state.runner.wait(second["run_id"]), 10)).status == "success"
    [entry, *_] = (await api_client.get("/v1/org/audit", params={"action": "put_deployment_run_limit"})).json()
    assert entry["detail"]["max_concurrent_runs"] == 1


class _Worker:
    """A worker's runner as the dispatch job sees it: room for `room` runs, and the runs it adopted."""

    def __init__(self, room: int):
        self.room_left, self.adopted, self.draining = room, [], False

    def room(self) -> int:
        return self.room_left

    async def adopt(self, run_id: str) -> None:
        self.adopted.append(run_id)
        self.room_left -= 1


async def test_workers_take_dispatched_runs_round_the_projects_too(app, api_client):
    """FIX-1 (OPS-2b follow-up): a worker claims dispatched runs in the admission queue's fair order, not priority
    then age: a project with many waiting runs does not hold the others back."""
    from agentcanvas.db.models import Run, Thread
    from agentcanvas.services.dispatch import DispatchJob

    a = await make(api_client, SLOW)  # in prj_default
    b = await _make_in(api_client, await _project(api_client, "Other team"), "theirs")

    async def dispatched(run_id: str, wf: str, priority: int = 0, **row) -> None:
        async with app.state.db.sessionmaker() as s:
            s.add(Thread(id=f"th_{run_id}", workflow_id=wf, status="running"))
            await s.flush()
            s.add(Run(id=run_id, thread_id=f"th_{run_id}", ir_hash="x", status="running", priority=priority,
                      **({"handover": True, "queued": True} | row)))  # fmt: skip
            await s.commit()

    for run_id, wf, priority in (("run_01a", a, 0), ("run_02a", a, 0), ("run_03a", a, 0), ("run_04b", b, 0),
                                 ("run_05a", a, 1), ("run_06b", b, 0)):  # fmt: skip
        await dispatched(run_id, wf, priority)
    worker = _Worker(room=4)
    # high first; then each project's oldest; then each one's second oldest (priority then age took a's three first)
    assert await DispatchJob(app.state.db, worker).tick() == ["run_05a", "run_01a", "run_04b", "run_02a"]
    await dispatched("run_07a", a)
    await dispatched("run_08b", b)
    worker = _Worker(room=2)  # a has three runs going now, b one: b's two come first
    assert await DispatchJob(app.state.db, worker).tick() == ["run_06b", "run_08b"]
