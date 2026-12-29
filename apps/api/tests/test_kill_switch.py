"""F-5: the kill switch stops an organisation's runs in flight, on this instance at once and on others at their next
heartbeat, never hands a stopped run over, and is audited with its reason."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update
from test_redeploy import run_row
from test_runs_v1 import linear, make, script

from agentcanvas.db.models import Run, Thread
from agentcanvas.ir.models import Workflow
from agentcanvas.runtime.runner import STOPPED_BY_ADMIN

SLOW = linear(script("n_slow", "examples.scripts:slow"), channels=("out", "seconds"))


async def _start_slow(app, api_client, wf: str) -> str:
    r = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": 30}, "stream": False})
    run_id = r.json()["run_id"]
    for _ in range(200):  # its row is running from the start, but under a run limit the run may still wait for its
        # slot: it has started once it is admitted (else the next run is told it is second in the queue)
        h = app.state.runner.handles.get(run_id)
        if (
            (await run_row(app, run_id)).status == "running"
            and h is not None
            and h.admitted.is_set()
            and not h.done.is_set()
        ):
            return run_id
        await asyncio.sleep(0.05)
    raise AssertionError("the run did not start")


async def test_stop_all_runs_stops_the_runs_here_and_is_audited(app, api_client):
    wf = await make(api_client, SLOW)
    run_id = await _start_slow(app, api_client, wf)
    res = await api_client.post("/v1/org/runs/stop", json={"reason": "runaway agent spending"})
    assert res.status_code == 200 and res.json() == {"stopping": [run_id], "cancelled": [], "hold": None}
    h = await asyncio.wait_for(app.state.runner.wait(run_id), 10)
    assert h.status == "cancelled"
    row = await run_row(app, run_id)
    assert row.status == "cancelled" and row.error == STOPPED_BY_ADMIN and row.stop_requested is True
    [entry] = (await api_client.get("/v1/org/audit", params={"action": "stop_all_runs"})).json()
    assert entry["detail"]["reason"] == "runaway agent spending" and entry["detail"]["stopping"] == 1
    assert entry["target"] == "org_id=org_default"
    again = (await api_client.post("/v1/org/runs/stop", json={"reason": "again"})).json()
    assert again == {"stopping": [], "cancelled": [], "hold": None}  # nothing left in flight


async def test_a_run_on_another_instance_stops_at_its_heartbeat(app, api_client):
    """The press marks the run; the instance running it (here: this one, as if pressed elsewhere) stops it at its
    next heartbeat, through the normal cancel path."""
    wf = await make(api_client, SLOW)
    run_id = await _start_slow(app, api_client, wf)
    async with app.state.db.sessionmaker() as s:  # pressed on another instance: only the mark reaches the database
        await s.execute(update(Run).where(Run.id == run_id).values(stop_requested=True))
        await s.commit()
    assert (await run_row(app, run_id)).status == "running"
    await app.state.runner.heartbeat()
    h = await asyncio.wait_for(app.state.runner.wait(run_id), 10)
    assert h.status == "cancelled" and (await run_row(app, run_id)).error == STOPPED_BY_ADMIN


async def test_a_stopped_run_is_never_handed_over(app, api_client):
    """A marked run whose instance died is cancelled by the sweep (it used to be continued elsewhere), and a run
    already waiting for hand-over is cancelled by the press itself."""
    wf = await make(api_client, SLOW)
    first = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": 0}, "stream": False})
    thread_id = first.json()["thread_id"]
    await app.state.runner.wait(first.json()["run_id"])
    long_ago = datetime.now(UTC) - timedelta(minutes=5)
    async with app.state.db.sessionmaker() as s:
        s.add(Run(id="run_dead", thread_id=thread_id, ir_hash="x", status="running", started_at=long_ago,
                  stop_requested=True))  # fmt: skip
        s.add(Run(id="run_waiting", thread_id=thread_id, ir_hash="x", status="interrupted", started_at=long_ago,
                  handover=True))  # fmt: skip
        thread = await s.get(Thread, thread_id)
        assert thread is not None
        thread.status = "interrupted"
        await s.commit()
    res = (await api_client.post("/v1/org/runs/stop", json={"reason": "incident 42"})).json()
    assert res == {"stopping": ["run_dead"], "cancelled": ["run_waiting"], "hold": None}
    waiting = await run_row(app, "run_waiting")
    assert waiting.status == "cancelled" and waiting.handover is False
    assert await app.state.handover.sweep() == ["run_dead"]
    dead = await run_row(app, "run_dead")
    assert dead.status == "cancelled" and dead.handover is False and dead.error == STOPPED_BY_ADMIN
    assert await app.state.handover.tick() == []  # nothing is continued
    async with app.state.db.sessionmaker() as s:
        thread = await s.get(Thread, thread_id)
        assert thread is not None and thread.status == "idle"


async def test_stop_runs_of_one_workflow_leaves_the_others(app, api_client):
    one, other = await make(api_client, SLOW), await make(api_client, SLOW)
    a, b = await _start_slow(app, api_client, one), await _start_slow(app, api_client, other)
    res = (await api_client.post("/v1/org/runs/stop", json={"reason": "bad release", "workflow_id": one})).json()
    assert res["stopping"] == [a]
    assert (await asyncio.wait_for(app.state.runner.wait(a), 10)).status == "cancelled"
    assert (await run_row(app, b)).status == "running"
    deployment_scope = await api_client.post("/v1/org/runs/stop", json={"reason": "x", "deployment_id": "dep_x"})
    assert deployment_scope.json()["stopping"] == []  # b is a draft run, not one of that deployment
    await app.state.runner.cancel(b)
    await app.state.runner.wait(b)


async def test_stop_all_runs_needs_an_admin_and_a_reason(api_client):
    from agentcanvas.api.deps import required_role

    assert required_role("POST", "/v1/org/runs/stop") == "admin"
    assert (await api_client.post("/v1/org/runs/stop", json={})).status_code == 422
    assert (await api_client.post("/v1/org/runs/stop", json={"reason": "  "})).status_code == 422


# ------------------------------------------------------------------------------- holding new runs (SEC-10) ----
async def _greeter_run(api_client, wf: str):
    return await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}, "stream": False})


async def test_stop_with_hold_refuses_new_runs_until_released(app, api_client):
    from test_publish import bearer, make_greeter

    wf = await make_greeter(api_client)
    pub = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()
    call = f"/v1/deployments/{pub['deployment']['id']}/runs/wait"
    res = await api_client.post("/v1/org/runs/stop", json={"reason": "agent leaking data", "hold": True})
    assert res.status_code == 200, res.text
    hold = res.json()["hold"]
    assert hold["scope"] == "org" and hold["target_id"] is None and hold["until"] is None
    refused = await _greeter_run(api_client, wf)
    assert refused.status_code == 409 and refused.json()["type"].endswith("/runs-held")
    assert "agent leaking data" in refused.json()["detail"] and refused.json()["hold_id"] == hold["id"]
    api = await api_client.post(call, json={"input": {"who": "A"}}, headers=bearer(pub["api_key"]))
    assert api.status_code == 409  # deployments too
    assert [h["id"] for h in (await api_client.get("/v1/org/runs/holds")).json()] == [hold["id"]]
    released = await api_client.delete(f"/v1/org/runs/holds/{hold['id']}")
    assert released.status_code == 200 and released.json()["released_by"] == "usr_dev"
    assert (await api_client.get("/v1/org/runs/holds")).json() == []
    assert (await _greeter_run(api_client, wf)).status_code == 202
    actions = [e["action"] for e in (await api_client.get("/v1/org/audit")).json()]
    assert "release_run_hold" in actions and "stop_all_runs" in actions
    [stop] = (await api_client.get("/v1/org/audit", params={"action": "stop_all_runs"})).json()
    assert stop["detail"]["hold_id"] == hold["id"]


async def test_a_hold_on_one_workflow_leaves_the_others_and_can_end_by_itself(app, api_client):
    from datetime import UTC, datetime, timedelta

    from test_publish import make_greeter

    from agentcanvas.db.models import RunHold

    one, other = await make_greeter(api_client), await make_greeter(api_client)
    soon = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    res = await api_client.post("/v1/org/runs/holds", json={"reason": "looping", "workflow_id": one, "until": soon})
    assert res.status_code == 201, res.text
    assert res.json()["scope"] == "workflow" and res.json()["target_id"] == one
    assert (await _greeter_run(api_client, one)).status_code == 409
    assert (await _greeter_run(api_client, other)).status_code == 202
    async with app.state.db.sessionmaker() as s:  # its time passes
        row = await s.get(RunHold, res.json()["id"])
        assert row is not None
        row.until = datetime.now(UTC) - timedelta(seconds=1)
        await s.commit()
    assert (await _greeter_run(api_client, one)).status_code == 202
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert (await api_client.post("/v1/org/runs/holds", json={"reason": "x", "until": past})).status_code == 422
    unknown = await api_client.post("/v1/org/runs/holds", json={"reason": "x", "workflow_id": "wf_elsewhere"})
    assert unknown.status_code == 404
    assert (await api_client.delete("/v1/org/runs/holds/rhd_unknown")).status_code == 404


async def test_schedules_and_webhooks_skip_while_runs_are_held(app, api_client):
    import json as jsonlib

    from test_publish import make_greeter
    from test_triggers import at, signed

    wf = await make_greeter(api_client)
    cron = (await api_client.post(f"/v1/workflows/{wf}/triggers",
                                  json={"kind": "cron", "config": {"schedule": "* * * * *"}})).json()  # fmt: skip
    hook = (await api_client.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook", "config": {}})).json()
    held = (await api_client.post("/v1/org/runs/holds", json={"reason": "incident 7"})).json()
    assert await app.state.cron.tick(at("2026-10-06T09:00")) == []
    body = jsonlib.dumps({"who": "x"}).encode()
    res = await api_client.post(hook["url"], content=body, headers=signed(hook["secret"], body))
    assert res.status_code == 202 and res.json()["run_id"] is None and "paused" in res.json()["skipped"]
    assert "incident 7" not in res.text  # the admin's words are for the organisation: the trigger has them
    trigs = {t["id"]: t for t in (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()}
    for t in (cron, hook):  # a skip is shown, but is not a failure (no alert, no failure count)
        assert trigs[t["id"]]["last_error"].startswith("skipped:") and trigs[t["id"]]["failures"] == 0
        assert "incident 7" in trigs[t["id"]]["last_error"]
    await api_client.delete(f"/v1/org/runs/holds/{held['id']}")
    fired = await app.state.cron.tick(at("2026-10-06T09:01"))
    assert len(fired) == 1
    await asyncio.wait_for(app.state.runner.wait(fired[0]), 10)


async def test_holding_runs_needs_an_admin(app, api_client):
    from agentcanvas.api.deps import CurrentUser, current_user, required_role

    assert required_role("POST", "/v1/org/runs/holds") == "admin"
    assert required_role("DELETE", "/v1/org/runs/holds/{hold_id}") == "admin"
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="u_b", org_id="org_default", role="builder")
    try:
        assert (await api_client.post("/v1/org/runs/holds", json={"reason": "x"})).status_code == 403
        assert (await api_client.get("/v1/org/runs/holds")).status_code == 200  # members see that runs are held
    finally:
        app.dependency_overrides.pop(current_user, None)


async def test_a_handed_over_run_is_not_held(app):
    """A run handed over from a stopped server was admitted already: the hold does not cut it off midway (Stop all
    runs does that)."""
    from agentcanvas.runtime.runner import StartCheck
    from agentcanvas.services import run_hold

    async with app.state.db.sessionmaker() as s:
        await run_hold.take(s, "org_default", "org", None, "x", None, "usr_dev")
    wf = Workflow.model_validate({"id": "wf_x", "name": "x", "nodes": [], "edges": []})
    check = StartCheck(workflow=wf, run_id="run_x", org_id="org_default", project_id=None, deployment_id=None,
                       origin="user", handed_over=True, resume=False)  # fmt: skip
    held = app.state.runner.start_checks[0]  # the hold comes first (then the policy gate and the guards)
    assert await held(check) == []
    with pytest.raises(run_hold.RunsHeld):
        await held(StartCheck(**{**check.__dict__, "handed_over": False}))
