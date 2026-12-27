"""/v1 runner: durable runs, inbox, time travel, breakpoints, cancel, policies (Sprint 2)."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, text, update

from agentcanvas.adapters.langchain.nodes import Resources
from agentcanvas.db.models import Run
from agentcanvas.testing import scripted, tool_call
from examples.scripts import CALLS

P = "/v1/projects/prj_default/workflows"


def events(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def triage_resources():
    per_thread: dict[str, Resources] = {}

    def factory(thread_id: str, wf) -> Resources:
        if thread_id not in per_thread:  # scripted fakes are stateful: one script per thread (FAQ P-03)
            per_thread[thread_id] = Resources(
                overrides={
                    "fast_model": scripted("high" if "high" in thread_id else "low"),
                    "smart_model": scripted(tool_call("send_reply", {"text": "Hi"}), "Reply sent."),
                }
            )
        return per_thread[thread_id]

    return factory


@pytest.fixture
async def triage_api(app, api_client):
    app.state.resources_factory = triage_resources()
    r = await api_client.post(P, json={"name": "Support triage", "template": "support_triage"})
    assert r.status_code == 201
    api_client.wf_id = r.json()["id"]  # type: ignore[attr-defined]
    return api_client


async def make(api, ir: dict) -> str:
    wf = (await api.post(P, json={"name": ir.get("name", "wf")})).json()
    ir = {**ir, "id": wf["id"]}
    r = await api.put(f"/v1/workflows/{wf['id']}", json={"ir": ir}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    return wf["id"]


def linear(*nodes: dict, channels=("out",), settings=None, context=None) -> dict:
    edges, prev = [], "START"
    for i, n in enumerate(nodes):
        edges.append({"id": f"e{i}", "kind": "flow", "source": {"node": prev}, "target": {"node": n["id"]}})
        prev = n["id"]
    edges.append({"id": "e_end", "kind": "flow", "source": {"node": prev}, "target": {"node": "END"}})
    ir = {"name": "t", "state": {"channels": [{"name": c} for c in channels]}, "nodes": list(nodes), "edges": edges}
    if settings:
        ir["settings"] = settings
    if context:
        ir["context"] = {"fields": context}
    return ir


def script(nid: str, path: str, **extra) -> dict:
    return {"id": nid, "type": "core.script", "name": nid.removeprefix("n_"), "config": {"import_path": path}, **extra}


# ----------------------------------------------------------------- happy path ----
async def test_a_runs_start_has_its_fraction_of_a_second(app, triage_api):
    """SQLite's CURRENT_TIMESTAMP has whole seconds: a run of 50 ms was said to take up to a second, and a canary's
    response times with it. Runs kept from before, in whole seconds, stay in order with the new ones."""
    api, wf = triage_api, triage_api.wf_id
    while datetime.now(UTC).microsecond < 300_000:
        await asyncio.sleep(0.02)
    before = datetime.now(UTC)
    for thread in ("th_low", "th_low2"):
        r = await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "x"}, "thread_id": thread})
        assert r.status_code == 200, r.text
    async with app.state.db.sessionmaker() as s:
        first, second = (await s.scalars(select(Run).order_by(Run.started_at))).all()
        assert before - timedelta(milliseconds=2) <= first.started_at < second.started_at <= datetime.now(UTC)
        assert first.ended_at is None or first.ended_at >= first.started_at
        exact = await s.scalar(select(Run.id).where(Run.started_at == first.started_at))
        assert exact == first.id  # a time read back finds its row
        await s.execute(text("UPDATE run SET started_at = CURRENT_TIMESTAMP WHERE id = :id"), {"id": first.id})
        later = datetime.now(UTC) + timedelta(seconds=1)
        await s.execute(update(Run).where(Run.id == second.id).values(started_at=later))
        assert (await s.scalars(select(Run.id).order_by(Run.started_at.desc()))).all() == [second.id, first.id]


async def test_run_pauses_for_tool_approval_and_inbox_resumes(triage_api):
    api, wf = triage_api, triage_api.wf_id
    r = await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Invoice?"}, "thread_id": "th_low"})
    evs = events(r.text)
    assert r.headers["x-thread-id"] == "th_low" and evs[0]["type"] == "RUN_STARTED"
    assert [e["canvas_node_id"] for e in evs if e["type"] == "STEP_STARTED"] == ["n_cls", "n_rt", "n_msg", "n_ag"]
    assert [e["seq"] for e in evs] == list(range(1, len(evs) + 1))
    fin = evs[-1]
    assert fin["type"] == "RUN_FINISHED" and fin["outcome"] == "interrupt" and fin["status"] == "interrupted"
    assert fin["interrupts"][0]["kind"] == "tool_approval" and fin["interrupts"][0]["canvas_node_id"] == "n_ag"

    inbox = (await api.get("/v1/inbox", params={"workflow_id": wf})).json()
    assert len(inbox) == 1 and inbox[0]["payload"]["action_requests"][0]["name"] == "send_reply"
    assert inbox[0]["workflow_id"] == wf and inbox[0]["workflow_name"] == "Support triage"
    assert inbox[0]["project_id"] == "prj_default" and inbox[0]["project_name"]  # it spans the organisation
    node = next(n for n in (await api.get(f"/v1/workflows/{wf}")).json()["ir"]["nodes"] if n["id"] == "n_ag")
    assert inbox[0]["node_label"] == (node.get("label") or node["name"].replace("_", " ").capitalize())  # not ids
    assert (await api.get("/v1/threads/th_low")).json()["status"] == "interrupted"

    r = await api.post(
        f"/v1/inbox/{inbox[0]['id']}/decision",
        params={"stream": "true"},
        json={"value": {"decisions": [{"type": "approve"}]}},
    )
    assert events(r.text)[-1]["outcome"] == "success"
    assert (await api.get("/v1/inbox")).json() == []
    decided = (await api.get("/v1/inbox", params={"status": "decided"})).json()
    assert decided[0]["decision"] == {"decisions": [{"type": "approve"}]}
    thread = (await api.get("/v1/threads/th_low")).json()
    assert thread["status"] == "idle" and thread["values"]["messages"][-1]["content"] == "Reply sent."
    # the reply drafter is handed the ticket as the person's message: with nothing in the conversation a real model
    # had no ticket to answer (it asked for one, or sent a reply to nothing)
    first = thread["values"]["messages"][0]
    assert first["type"] == "human" and first["content"] == "Invoice?"
    runs = (await api.get("/v1/threads/th_low/runs")).json()
    assert [x["status"] for x in runs] == ["interrupted", "success"]


async def test_approval_node_resume_via_thread_endpoint(triage_api):
    api, wf = triage_api, triage_api.wf_id
    r = await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Down!"}, "thread_id": "th_high"})
    fin = events(r.text)[-1]
    assert fin["interrupts"][0] | {"id": None} == {
        "id": None,
        "kind": "approval",
        "canvas_node_id": "n_ok",
        "payload": {"kind": "approval", "canvas_node_id": "n_ok", "value": "ESCALATED: Down!"},
    }
    r = await api.post("/v1/threads/th_high/resume", json={"value": {"approved": True}})
    fin = events(r.text)[-1]
    assert fin["status"] == "success" and fin["output"]["approved"] is True


async def test_resume_survives_api_restart(settings, triage):
    """M1-T6 AC: restart the API during a paused run; the interrupt is still there and resume works."""
    from agentcanvas.api.main import create_app

    factory = triage_resources()

    async def boot():
        app = create_app(settings)
        app.state.resources_factory = factory
        return app

    app1 = await boot()
    async with app1.router.lifespan_context(app1):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app1), base_url="http://t") as api:
            wf = (await api.post(P, json={"name": "t", "template": "support_triage"})).json()["id"]
            r = await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "x"}, "thread_id": "th_r"})
            assert events(r.text)[-1]["outcome"] == "interrupt"
    app2 = await boot()  # new process-equivalent: fresh runner, adapter persistence reopened
    async with app2.router.lifespan_context(app2):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app2), base_url="http://t") as api:
            state = (await api.get("/v1/threads/th_r")).json()
            assert state["status"] == "interrupted" and state["next"] == ["n_ag"] and state["interrupts"]
            r = await api.post("/v1/threads/th_r/resume", json={"value": {"decisions": [{"type": "approve"}]}})
            assert events(r.text)[-1]["status"] == "success"


# ---------------------------------------------------------------- time travel ----
async def test_history_state_edit_and_fork_take_other_branch(triage_api):
    api, wf = triage_api, triage_api.wf_id
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Where?"}, "thread_id": "th_tt"})
    history = (await api.get("/v1/threads/th_tt/history")).json()
    assert len(history) >= 4 and history[0]["next"] == ["n_ag"]
    after_classify = next(c for c in history if c["next"] == ["n_rt"])
    assert (
        after_classify["writes"] == {"n_rt": {}}
        or after_classify["writes"] is None
        or "n_rt" in after_classify["writes"]
    )

    r = await api.post(
        "/v1/threads/th_tt/fork",
        json={"checkpoint_id": after_classify["checkpoint_id"], "values": {"urgency": "high"}, "as_node": "n_cls"},
    )
    evs = events(r.text)
    assert [e["canvas_node_id"] for e in evs if e["type"] == "STEP_STARTED"] == ["n_rt", "n_esc", "n_ok"]
    assert evs[-1]["interrupts"][0]["canvas_node_id"] == "n_ok"
    assert (await api.get("/v1/threads/th_tt")).json()["values"]["summary"] == "ESCALATED: Where?"


async def test_fork_copy_leaves_original_thread_untouched(triage_api):
    api, wf = triage_api, triage_api.wf_id
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Q"}, "thread_id": "th_orig"})
    cp = next(c for c in (await api.get("/v1/threads/th_orig/history")).json() if c["next"] == ["n_rt"])
    r = await api.post(
        "/v1/threads/th_orig/fork",
        json={"checkpoint_id": cp["checkpoint_id"], "mode": "copy", "values": {"urgency": "high"}, "as_node": "n_cls"},
    )
    new_thread = r.headers["x-thread-id"]
    assert new_thread != "th_orig" and events(r.text)[-1]["interrupts"][0]["canvas_node_id"] == "n_ok"
    assert (await api.get("/v1/threads/th_orig")).json()["next"] == ["n_ag"]  # original still waits for the tool
    assert (await api.get(f"/v1/threads/{new_thread}")).json()["next"] == ["n_ok"]


async def test_a_fork_that_is_refused_leaves_no_conversation_behind(triage_api):
    api, wf = triage_api, triage_api.wf_id
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Q"}, "thread_id": "th_kept"})
    at = (await api.get("/v1/threads/th_kept/history")).json()[1]["checkpoint_id"]
    body = {"checkpoint_id": at, "mode": "copy", "values": {"urgency": "high"}, "as_node": "nobody"}
    refused = await api.post("/v1/threads/th_kept/fork", json=body)
    assert refused.status_code == 422 and "cannot be changed" in refused.text
    listed = (await api.get("/v1/threads", params={"workflow_id": wf})).json()["items"]
    assert [t["id"] for t in listed] == ["th_kept"]
    assert (await api.get("/v1/threads/th_kept")).json()["next"] == ["n_ag"]


async def test_one_checkpoint_state_is_read_on_its_own(triage_api):
    """The Timeline lists checkpoints without their state and reads the one picked (a long chat's full history was
    every checkpoint's whole state at once)."""
    api, wf = triage_api, triage_api.wf_id
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Hi"}, "thread_id": "th_one"})
    history = (await api.get("/v1/threads/th_one/history")).json()
    first, last = history[-1], history[0]
    r = await api.get(f"/v1/threads/th_one/checkpoints/{last['checkpoint_id']}")
    assert r.status_code == 200, r.text
    assert r.json()["checkpoint_id"] == last["checkpoint_id"] and r.json()["values"]["ticket"] == "Hi"
    assert r.json()["next"] == last["next"] and r.json()["step"] == last["step"]
    early = (await api.get(f"/v1/threads/th_one/checkpoints/{first['checkpoint_id']}")).json()
    assert early["checkpoint_id"] == first["checkpoint_id"] and "summary" not in early["values"]
    assert (await api.get("/v1/threads/th_one/checkpoints/nope")).status_code == 404
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Other"}, "thread_id": "th_two"})
    # another thread's checkpoint is not this thread's
    assert (await api.get(f"/v1/threads/th_two/checkpoints/{last['checkpoint_id']}")).status_code == 404


async def test_state_edit_creates_checkpoint(triage_api):
    api, wf = triage_api, triage_api.wf_id
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Q"}, "thread_id": "th_edit"})
    before = len((await api.get("/v1/threads/th_edit/history")).json())
    r = await api.post("/v1/threads/th_edit/state", json={"values": {"summary": "edited"}})
    assert r.json()["checkpoint_id"]
    assert len((await api.get("/v1/threads/th_edit/history")).json()) == before + 1
    assert (await api.get("/v1/threads/th_edit")).json()["values"]["summary"] == "edited"


# ---------------------------------------------------------------- breakpoints ----
async def test_breakpoint_pauses_before_node_and_continue_proceeds(triage_api):
    api, wf = triage_api, triage_api.wf_id
    body = {"input": {"ticket": "Q"}, "thread_id": "th_bp", "mode": "debug", "breakpoints": {"before": ["n_rt"]}}
    fin = events((await api.post(f"/v1/workflows/{wf}/runs/stream", json=body)).text)[-1]
    assert fin["breakpoint"] is True and fin["next"] == ["n_rt"] and fin["interrupts"] == []
    assert (await api.get("/v1/inbox")).json() == []  # breakpoints are not inbox items
    fin = events((await api.post("/v1/threads/th_bp/continue")).text)[-1]
    assert fin["breakpoint"] is False and fin["interrupts"][0]["canvas_node_id"] == "n_ag"


async def test_a_continued_answered_or_forked_run_stops_at_the_next_breakpoint(triage_api):
    """Only the first breakpoint worked: continue, resume and fork did not take the others and ran through them."""
    api, wf = triage_api, triage_api.wf_id
    both = {"before": ["n_rt", "n_ag"]}
    body = {"input": {"ticket": "Q"}, "thread_id": "th_bp2", "mode": "debug", "breakpoints": both}
    fin = events((await api.post(f"/v1/workflows/{wf}/runs/stream", json=body)).text)[-1]
    assert fin["breakpoint"] is True and fin["next"] == ["n_rt"]
    fin = events((await api.post("/v1/threads/th_bp2/continue", json={"breakpoints": both})).text)[-1]
    assert fin["breakpoint"] is True and fin["next"] == ["n_ag"]
    fin = events((await api.post("/v1/threads/th_bp2/continue", json={"breakpoints": both})).text)[-1]
    assert fin["breakpoint"] is False and fin["interrupts"][0]["canvas_node_id"] == "n_ag"

    start = next(c for c in (await api.get("/v1/threads/th_bp2/history")).json() if c["next"] == ["n_rt"])
    fork = {"checkpoint_id": start["checkpoint_id"], "breakpoints": both}
    fin = events((await api.post("/v1/threads/th_bp2/fork", json=fork)).text)[-1]
    assert fin["breakpoint"] is True and fin["next"] == ["n_ag"]


async def test_an_answered_run_stops_at_the_next_breakpoint(api_client):
    ir = linear(
        {"id": "n_ok", "type": "core.approval", "name": "ok", "config": {"show": "out", "output": "ok"}},
        {"id": "n_set", "type": "core.set", "name": "s", "config": {"values": {"out": "x"}}}, channels=("out", "ok"),
    )  # fmt: skip
    wf = await make(api_client, ir)
    asked = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"thread_id": "th_ans"})).text)[-1]
    answer = {"value": {"approved": True}, "interrupt_id": asked["interrupts"][0]["id"]}
    r = await api_client.post("/v1/threads/th_ans/resume", json={**answer, "breakpoints": {"before": ["n_set"]}})
    fin = events(r.text)[-1]
    assert fin["breakpoint"] is True and fin["next"] == ["n_set"]


async def test_breakpoints_need_debug_mode(triage_api):
    r = await triage_api.post(
        f"/v1/workflows/{triage_api.wf_id}/runs/stream", json={"input": {}, "breakpoints": {"before": ["n_rt"]}}
    )
    assert r.status_code == 422


# ------------------------------------------------------ cancel, attach, 409 ----
async def test_cancel_reattach_and_double_texting(api_client):
    wf = await make(api_client, linear(script("n_slow", "examples.scripts:slow"), channels=("out", "seconds")))
    r = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": 30}, "stream": False})
    assert r.status_code == 202
    run_id, thread_id = r.json()["run_id"], r.json()["thread_id"]
    busy = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"thread_id": thread_id, "stream": False})
    assert busy.status_code == 409 and busy.json()["run_id"] == run_id
    await asyncio.sleep(0.2)
    assert (await api_client.post(f"/v1/runs/{run_id}/cancel")).json() == {"cancelled": True, "pending": False}
    evs = events((await api_client.get(f"/v1/runs/{run_id}/events")).text)  # re-attach replays the buffer
    assert evs[0]["type"] == "RUN_STARTED" and evs[-1] == evs[-1] | {"type": "RUN_ERROR", "code": "cancelled"}
    assert (await api_client.get(f"/v1/runs/{run_id}")).json()["status"] == "cancelled"
    assert (await api_client.get(f"/v1/threads/{thread_id}")).json()["status"] == "idle"
    # the lists tell a stopped conversation from a finished one
    fine = await make(
        api_client, linear({"id": "n_s", "type": "core.set", "name": "s", "config": {"values": {"out": "x"}}})
    )
    await api_client.post(f"/v1/workflows/{fine}/runs/stream", json={"thread_id": "th_fine"})
    listed = {}
    for status in ("stopped", "done", "idle"):
        rows = (await api_client.get("/v1/threads", params={"status": status})).json()["items"]
        listed[status] = {t["id"]: t["last_status"] for t in rows}
    assert listed["stopped"] == {thread_id: "cancelled"} and listed["done"] == {"th_fine": "success"}
    assert listed["idle"] == listed["stopped"] | listed["done"]
    tail = events((await api_client.get(f"/v1/runs/{run_id}/events", params={"after": len(evs) - 1})).text)
    assert tail == evs[-1:]


async def test_a_run_cancelled_before_its_task_began_still_finishes(app, api_client):
    """RT-10: a task cancelled before its first step never runs its code, so `done` was never set and the thread
    stayed busy for ever ('already has an active run')."""
    wf = await make(api_client, linear(script("n_slow", "examples.scripts:slow"), channels=("out", "seconds")))
    from agentcanvas.ir.models import Workflow

    ir = (await api_client.get(f"/v1/workflows/{wf}")).json()["ir"]
    runner = app.state.runner
    h = await runner.start(Workflow.model_validate(ir), thread_id="th_early", input={"seconds": 30})
    assert await runner.cancel(h.run_id)  # nothing has awaited since the start: the task has not begun
    await asyncio.wait_for(h.done.wait(), 5)
    assert h.status == "cancelled" and "th_early" not in runner.active_by_thread
    assert (await api_client.get("/v1/threads/th_early")).json()["status"] == "idle"


async def test_prepare_hooks_know_the_runs_project(app, api_client, monkeypatch):
    """RT-18: the prepare hooks (secrets refresh, security gate) ran before the run looked its project up, so after a
    restart they used the default project's secrets, registry and organisation settings."""
    from agentcanvas.ir.models import Workflow
    from agentcanvas.services.projects import PROJECT_OF

    other = (await api_client.post("/v1/projects", json={"name": "Elsewhere"})).json()["id"]
    wf = (await api_client.post(f"/v1/projects/{other}/workflows", json={"name": "g"})).json()["id"]
    ir = linear({"id": "n_s", "type": "core.set", "name": "s", "config": {"values": {"out": "x"}}})
    assert (await api_client.put(f"/v1/workflows/{wf}", json={"ir": {**ir, "id": wf}},
                                 headers={"If-Match": "1"})).status_code == 200  # fmt: skip
    runner = app.state.runner
    seen: list[str | None] = []

    async def hook(w):
        seen.append(PROJECT_OF.get(w.id))

    monkeypatch.setattr(runner, "prepare_hooks", [*runner.prepare_hooks, hook])
    PROJECT_OF.pop(wf, None)  # as after a restart, or on another replica
    h = await runner.start(Workflow.model_validate({**ir, "id": wf}))
    await runner.wait(h.run_id)
    assert seen == [other]


async def test_concurrent_starts_on_one_thread_run_once(app, api_client):
    wf = await make(api_client, linear(script("n_slow", "examples.scripts:slow"), channels=("out", "seconds")))
    body = {"input": {"seconds": 30}, "thread_id": "th_race", "stream": False}
    rs = await asyncio.gather(*(api_client.post(f"/v1/workflows/{wf}/runs/stream", json=body) for _ in range(3)))
    assert sorted(r.status_code for r in rs) == [202, 409, 409]
    runs = (await api_client.get("/v1/threads/th_race/runs")).json()
    assert len(runs) == 1 and app.state.runner.active_by_thread["th_race"] == runs[0]["id"]
    # a running thread's checkpoints are the run's: edits and in-place forks wait, events of unknown runs are 404
    edit = await api_client.post("/v1/threads/th_race/state", json={"values": {"out": "x"}})
    fork = await api_client.post("/v1/threads/th_race/fork", json={"checkpoint_id": "c1", "stream": False})
    assert edit.status_code == fork.status_code == 409
    assert (await api_client.get("/v1/runs/run_nope/events")).status_code == 404
    # deleting the thread stops the run and waits for it before removing its rows
    h = app.state.runner.handles[runs[0]["id"]]
    assert (await api_client.delete("/v1/threads/th_race")).status_code == 204
    assert h.done.is_set() and "th_race" not in app.state.runner.active_by_thread
    assert (await api_client.get(f"/v1/runs/{h.run_id}")).status_code == 404


async def test_failed_start_releases_the_thread(app, triage_api):
    from agentcanvas.errors import Conflict
    from agentcanvas.ir.models import Workflow

    await triage_api.post(
        f"/v1/workflows/{triage_api.wf_id}/runs/stream", json={"input": {"ticket": "Invoice?"}, "thread_id": "th_x"}
    )
    other = Workflow.model_validate({**linear(script("n_slow", "examples.scripts:slow")), "id": "wf_other"})
    with pytest.raises(Conflict, match="belongs to workflow"):
        await app.state.runner.start(other, thread_id="th_x")
    assert "th_x" not in app.state.runner.active_by_thread  # the refused start did not keep the thread busy
    r = await triage_api.post("/v1/threads/th_x/resume", json={"value": {"decisions": [{"type": "approve"}]}})
    assert events(r.text)[-1]["status"] == "success"


async def test_an_inbox_item_is_decided_once(triage_api):
    api, wf = triage_api, triage_api.wf_id
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Invoice?"}, "thread_id": "th_low"})
    item = (await api.get("/v1/inbox", params={"workflow_id": wf})).json()[0]["id"]
    body = {"value": {"decisions": [{"type": "approve"}]}}
    rs = await asyncio.gather(*(api.post(f"/v1/inbox/{item}/decision", json=body) for _ in range(2)))
    assert sorted(r.status_code for r in rs) == [202, 409]
    await asyncio.sleep(0.5)
    assert (await api.post(f"/v1/inbox/{item}/decision", json=body)).status_code == 409


# ------------------------------------------------------------ policies & limits ----
async def test_recursion_limit_is_a_readable_error(api_client):
    ir = linear(script("n_a", "examples.scripts:bump"), channels=("n", "m"), settings={"recursion_limit": 5})
    ir["edges"] = [e for e in ir["edges"] if e["id"] != "e_end"] + [
        {"id": "loop", "kind": "flow", "source": {"node": "n_a"}, "target": {"node": "n_a"}}
    ]
    ir["nodes"].append({"id": "n_exit", "type": "core.set", "name": "never", "config": {"values": {"m": "0"}}})
    ir["edges"].append({"id": "x", "kind": "flow", "source": {"node": "n_exit"}, "target": {"node": "END"}})
    ir["edges"].append({"id": "y", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_exit"}})
    wf = await make(api_client, ir)
    fin = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={})).text)[-1]
    assert fin["type"] == "RUN_ERROR" and fin["code"] == "recursion_limit" and "5 steps" in fin["message"]


async def test_retry_policy_recovers_flaky_node(api_client):
    CALLS["flaky"] = 0
    node = script("n_f", "examples.scripts:flaky", policies={"retry": {"max_attempts": 3, "initial_interval": 0.01}})
    wf = await make(api_client, linear(node))
    fin = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={})).text)[-1]
    assert fin["status"] == "success" and fin["output"]["out"] == "finally" and CALLS["flaky"] == 3


async def test_timeout_routes_to_error_handler(api_client):
    slow = script(
        "n_slow", "examples.scripts:slow", policies={"timeout": {"run_timeout": 0.2}, "error_route": "n_recover"}
    )
    recover = {"id": "n_recover", "type": "core.set", "name": "recover", "config": {"values": {"out": "recovered"}}}
    ir = linear(slow, channels=("out", "seconds", "last_error"))
    ir["nodes"].append(recover)
    ir["edges"].append({"id": "r_end", "kind": "flow", "source": {"node": "n_recover"}, "target": {"node": "END"}})
    wf = await make(api_client, ir)
    evs = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": 5}})).text)
    fin = evs[-1]
    # langgraph 1.2.20 runs error handlers while streaming tokens: no more "token streaming is off" warning
    assert not any(e.get("name") == "ac.warning" and e["value"].get("code") == "tokens_disabled" for e in evs)
    assert fin["status"] == "success" and fin["output"]["out"] == "recovered"
    assert "NodeTimeoutError" in fin["output"]["last_error"] and fin["output"]["last_error"].startswith("slow:")


async def test_cache_policy_skips_second_execution(api_client):
    CALLS["counted"] = 0
    wf = await make(api_client, linear(script("n_c", "examples.scripts:counted", policies={"cache": {"ttl": 60}})))
    for _ in range(2):
        fin = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={})).text)[-1]
        assert fin["output"]["out"] == "call 1"
    assert CALLS["counted"] == 1


async def test_output_channels_limit_run_output(api_client):
    nodes = [{"id": "n_s", "type": "core.set", "name": "s", "config": {"values": {"a": "1", "b": "2"}}}]
    wf = await make(api_client, linear(*nodes, channels=("a", "b"), settings={"output_channels": ["b"]}))
    fin = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={})).text)[-1]
    assert fin["output"] == {"b": "2"}


async def test_context_from_authenticated_user(api_client):
    ctx = [{"name": "user_id", "source": "user"}, {"name": "locale", "required": True}]
    wf = await make(api_client, linear(script("n_w", "examples.scripts:whoami"), context=ctx))
    assert (await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={})).status_code == 422  # locale missing
    body = {"context": {"locale": "en", "user_id": "attacker"}}  # client-supplied user_id is ignored
    fin = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json=body)).text)[-1]
    assert fin["output"]["out"] == "user=usr_dev"


async def test_resume_keeps_the_original_run_context(app, api_client):
    """A reviewer resuming someone else's run must not become the run's user (per-user memory namespaces)."""
    from agentcanvas.api.deps import CurrentUser, current_user

    ask = {
        "id": "n_ask",
        "type": "core.human_input",
        "name": "ask",
        "config": {"prompt": "Proceed?", "output": "answer"},
    }
    ctx = [{"name": "user_id", "source": "user"}]
    wf = await make(
        api_client, linear(ask, script("n_w", "examples.scripts:whoami"), channels=("out", "answer"), context=ctx)
    )
    r = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"thread_id": "th_ctx"})
    fin = events(r.text)[-1]
    assert fin["status"] == "interrupted" and fin["interrupts"][0]["kind"] == "input"
    from agentcanvas.db.models import AppUser

    async with app.state.db.sessionmaker() as s:
        s.add(AppUser(id="usr_reviewer", oidc_subject="reviewer", email="reviewer@example.com"))
        await s.commit()
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="usr_reviewer", org_id="org_default", role="admin")
    try:
        r = await api_client.post("/v1/threads/th_ctx/resume", json={"value": "yes"})
    finally:
        app.dependency_overrides.pop(current_user)
    fin = events(r.text)[-1]
    assert fin["status"] == "success" and fin["output"] == {"out": "user=usr_dev", "answer": "yes"}


async def test_invalid_workflow_cannot_run(api_client):
    wf = (await api_client.post(P, json={"name": "bad", "template": "classify_and_route"})).json()
    ir = wf["ir"] | {"edges": [e for e in wf["ir"]["edges"] if e["id"] != "w1"]}
    await api_client.put(f"/v1/workflows/{wf['id']}", json={"ir": ir}, headers={"If-Match": "1"})
    r = await api_client.post(f"/v1/workflows/{wf['id']}/runs/stream", json={})
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "E001"


async def test_thread_list_and_delete(triage_api):
    api, wf = triage_api, triage_api.wf_id
    for t in ("th_a", "th_b"):
        await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": t}, "thread_id": t})
    page = (await api.get("/v1/threads", params={"workflow_id": wf, "status": "interrupted"})).json()
    assert {t["id"] for t in page["items"]} == {"th_a", "th_b"} and page["items"][0]["title"] in ("th_a", "th_b")
    assert (await api.delete("/v1/threads/th_a")).status_code == 204
    assert (await api.get("/v1/threads/th_a")).status_code == 404
    assert [t["id"] for t in (await api.get("/v1/threads", params={"workflow_id": wf})).json()["items"]] == ["th_b"]


async def test_durability_override_is_accepted(triage_api):
    r = await triage_api.post(
        f"/v1/workflows/{triage_api.wf_id}/runs/stream", json={"input": {"ticket": "x"}, "durability": "sync"}
    )
    assert events(r.text)[-1]["outcome"] == "interrupt"


async def test_explain_mode_narrates_steps_and_router_decisions(triage_api):
    api, wf = triage_api, triage_api.wf_id
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Down!"}, "thread_id": "th_high_x"})
    steps = (await api.get("/v1/threads/th_high_x/explain")).json()
    assert [s["ran"][0]["node_id"] for s in steps] == ["n_cls", "n_rt", "n_esc", "n_ok"]
    assert steps[0]["ran"][0]["wrote"] == {"urgency": "high"}
    decision = steps[1]["ran"][0]["decision"]
    rule = r'state.urgency.matches(r"^[\W_]*(high|High|HIGH)([\W_]|$)")'
    assert decision == {
        "route": "high",
        "condition": rule,
        "reason": f"`{rule}` is true",
        "target": "n_esc",
        "target_name": "escalate",
    }
    assert "chose route 'high' → escalate" in steps[1]["text"]
    assert steps[-1]["ran"][0]["completed"] is False and "waiting" in steps[-1]["text"]
    hist = (await api.get("/v1/threads/th_high_x/history", params={"include_values": True})).json()
    assert hist[0]["values"]["summary"] == "ESCALATED: Down!"
    assert "values" not in (await api.get("/v1/threads/th_high_x/history")).json()[0]


async def test_explain_mode_tells_a_failed_step_from_a_waiting_one(triage_api):
    """A failed step read "is waiting (paused)", also in the summary page sent to people outside."""
    api = triage_api
    wf = await make(api, linear(script("n_bad", "examples.scripts:picky"), channels=("who", "out")))
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "fail"}, "thread_id": "th_failed"})
    (step,) = (await api.get("/v1/threads/th_failed/explain")).json()
    assert step["text"] == "Step 1: bad ran. bad failed." and step["ran"][0]["state"] == "failed"

    # stopped before a router, which has chosen nothing yet
    body = {"input": {"ticket": "Q"}, "thread_id": "th_low_bp", "mode": "debug", "breakpoints": {"before": ["n_rt"]}}
    await api.post(f"/v1/workflows/{api.wf_id}/runs/stream", json=body)
    last = (await api.get("/v1/threads/th_low_bp/explain")).json()[-1]
    assert last["text"].startswith("Step 2: the run stopped at ") and "chose" not in last["text"]


async def test_research_template_map_reduce_and_deep_agent_memory(app, api_client):
    """Sprint 5 demo: parallel research per topic, then a Deep Agent saves findings in the user's /memories/."""
    from agentcanvas.testing import DemoResources

    demo = DemoResources()
    app.state.resources_factory = lambda thread_id, wf: demo
    wf = (await api_client.post(P, json={"name": "Research", "template": "research_brief"})).json()
    assert not [d for d in wf["diagnostics"] if d["severity"] == "error"]
    body = {"input": {"question": "Hot drinks", "topics": ["tea", "coffee", "cocoa"]}, "thread_id": "th_research"}
    fin = events((await api_client.post(f"/v1/workflows/{wf['id']}/runs/stream", json=body)).text)[-1]
    assert fin["status"] == "success", fin
    assert set(fin["output"]) == {"messages"}  # output schema: only `messages` is io "out"
    state = (await api_client.get("/v1/threads/th_research")).json()["values"]
    assert len(state["notes"]) == 3 and all("Demo reply" in n for n in state["notes"])
    items = await app.state.runner.adapter.store.asearch(("org:org_default", "memories", "user", "usr_dev"))  # org root
    assert [i.key for i in items] == ["/findings.md"]
    saved = str(items[0].value["content"])
    assert "cocoa" in saved and "Hot drinks" in saved


# ------------------------------------------------------------------ usage & budgets (M4-T11, FR-X-15) ----
def demo_triage(app):
    from agentcanvas.testing import DemoResources

    demo = DemoResources()  # stateless demo model that reports approximate usage
    app.state.resources_factory = lambda thread_id, wf: demo


async def test_usage_per_node_and_run_totals(app, api_client, monkeypatch):
    from agentcanvas.registry import default_registry

    demo_triage(app)
    for model_id, (p_in, p_out) in {
        "openai:gpt-5.6-luna": (1.0, 4.0),
        "anthropic:claude-sonnet-5-5": (3.0, 15.0),
    }.items():
        info = default_registry().model(model_id)
        monkeypatch.setattr(info, "price_in_per_mtok", p_in)
        monkeypatch.setattr(info, "price_out_per_mtok", p_out)
    wf = (await api_client.post(P, json={"name": "t", "template": "support_triage"})).json()["id"]
    evs = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "hi"}})).text)
    usage = [e["value"] for e in evs if e.get("name") == "ac.usage"]
    assert {u["canvas_node_id"] for u in usage} == {"n_cls", "n_ag"}  # the agent's inner model counts for n_ag
    cls = next(u for u in usage if u["canvas_node_id"] == "n_cls")
    assert cls["model"] == "openai:gpt-5.6-luna"
    assert cls["cost_usd"] == pytest.approx((cls["input_tokens"] * 1.0 + cls["output_tokens"] * 4.0) / 1e6)
    steps = [e for e in evs if e["type"] == "STEP_FINISHED"]
    assert steps and all(isinstance(e["duration_ms"], int) for e in steps)
    fin = evs[-1]
    total = sum(u["input_tokens"] + u["output_tokens"] for u in usage)
    assert fin["usage"]["input_tokens"] + fin["usage"]["output_tokens"] == total and fin["usage"]["priced"] is True
    run = (await api_client.get(f"/v1/runs/{fin['runId']}")).json()
    assert run["tokens_in"] + run["tokens_out"] == total and run["cost_usd"] == pytest.approx(fin["usage"]["cost_usd"])


async def test_run_token_budget_stops_the_run(app, api_client):
    demo_triage(app)
    wf = (await api_client.post(P, json={"name": "t", "template": "support_triage"})).json()
    ir = wf["ir"] | {"settings": {**wf["ir"].get("settings", {}), "budget": {"max_tokens": 5}}}
    assert (
        await api_client.put(f"/v1/workflows/{wf['id']}", json={"ir": ir}, headers={"If-Match": "1"})
    ).status_code == 200
    evs = events(
        (await api_client.post(f"/v1/workflows/{wf['id']}/runs/stream", json={"input": {"ticket": "hi"}})).text
    )
    fin = evs[-1]
    assert fin["type"] == "RUN_ERROR" and fin["code"] == "budget_exceeded" and "tokens for this run" in fin["message"]
    assert not any(e["type"] == "STEP_STARTED" and e["canvas_node_id"] == "n_ag" for e in evs)  # stopped early
    assert (await api_client.get(f"/v1/runs/{fin['runId']}")).json()["status"] == "error"


async def test_thread_budget_blocks_the_next_run(app, api_client):
    demo_triage(app)
    ctx = [{"name": "user_id", "source": "user"}]
    llm = {"id": "n_llm", "type": "core.llm", "name": "ask", "config": {"prompt": "{{ state.q }}", "output": "out"}}
    ir = linear(llm, channels=("q", "out"), settings={"budget": {"thread_max_tokens": 80}}, context=ctx)
    ir["resources"] = [{"id": "r_m", "type": "model.chat", "name": "m", "config": {"model": "fake:scripted"}}]
    ir["edges"].append(
        {"id": "w", "kind": "wiring", "source": {"node": "r_m"}, "target": {"node": "n_llm", "port": "model"}}
    )
    wf = await make(api_client, ir)
    body = {"input": {"q": "a fairly long question " * 4}, "thread_id": "th_budget"}
    first = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json=body)).text)[-1]
    assert first["type"] == "RUN_FINISHED"
    second = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json=body)).text)[-1]
    assert second["code"] == "budget_exceeded" and "conversation" in second["message"]


async def test_wall_clock_budget(api_client):
    nodes = [script("n_slow", "examples.scripts:slow")]
    wf = await make(api_client, linear(*nodes, channels=("out", "seconds"), settings={"budget": {"max_seconds": 0.3}}))
    fin = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": 5}})).text)[-1]
    assert fin["code"] == "budget_exceeded" and "longer than 0.3 s" in fin["message"]


# ------------------------------------------------------------------------ pins & mocks (M4-T9) ----
class MustNotRun(Exception):
    pass


def raising_models():
    from agentcanvas.testing import ToolFakeModel

    class Raising(ToolFakeModel):
        def _generate(self, *a, **kw):
            raise MustNotRun("a pinned or mocked model was called")

    return Resources(overrides={"fast_model": Raising(messages=iter([])), "smart_model": Raising(messages=iter([]))})


async def test_pinned_classifier_never_calls_the_model(triage_api, app):
    app.state.resources_factory = lambda thread_id, wf: raising_models()
    api, wf = triage_api, triage_api.wf_id
    body = {"input": {"ticket": "Where is my invoice?"}, "mode": "debug", "pins": {"n_cls": {"urgency": "high"}}}
    fin = events((await api.post(f"/v1/workflows/{wf}/runs/stream", json=body)).text)[-1]
    assert fin["type"] == "RUN_FINISHED", fin
    assert fin["interrupts"][0]["canvas_node_id"] == "n_ok"  # the pinned "high" took the escalation branch
    assert (await api.post(f"/v1/workflows/{wf}/runs/stream", json={**body, "mode": "normal"})).status_code == 422
    bad = {**body, "pins": {"n_rt": {}}}
    assert (await api.post(f"/v1/workflows/{wf}/runs/stream", json=bad)).status_code == 422


async def test_mock_models_follow_the_conversation_across_resume(triage_api, app):
    app.state.resources_factory = lambda thread_id, wf: raising_models()
    api, wf = triage_api, triage_api.wf_id
    mocks = {
        "fast_model": ["low"],
        "smart_model": [{"tool_calls": [{"name": "send_reply", "args": {"text": "Hi!"}}]}, "Mocked: reply sent."],
    }
    body = {"input": {"ticket": "Where is my invoice?"}, "mode": "debug", "mocks": mocks, "thread_id": "th_mock"}
    fin = events((await api.post(f"/v1/workflows/{wf}/runs/stream", json=body)).text)[-1]
    assert fin["interrupts"][0]["kind"] == "tool_approval"
    assert fin["interrupts"][0]["payload"]["action_requests"][0]["args"] == {"text": "Hi!"}
    resume = {"value": {"decisions": [{"type": "approve"}]}, "mocks": mocks}
    fin = events((await api.post("/v1/threads/th_mock/resume", json=resume)).text)[-1]
    assert fin["status"] == "success", fin
    state = (await api.get("/v1/threads/th_mock")).json()["values"]
    assert state["messages"][-1]["content"] == "Mocked: reply sent."
    unknown = {**body, "thread_id": None, "mocks": {"nope": ["x"]}}
    assert (await api.post(f"/v1/workflows/{wf}/runs/stream", json=unknown)).status_code == 422


async def test_the_runs_page_lists_a_projects_conversations_with_their_runs(app, api_client):
    """GET /threads?project_id=: each conversation with its workflow's name and a summary of its runs."""
    from test_publish import make_greeter

    wf = await make_greeter(api_client)
    r = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}})
    assert r.status_code == 200
    other = (await api_client.post("/v1/projects", json={"name": "Elsewhere"})).json()["id"]
    page = (await api_client.get("/v1/threads", params={"project_id": "prj_default"})).json()["items"]
    mine = [t for t in page if t["workflow_id"] == wf]
    assert len(mine) == 1 and mine[0]["workflow_name"] == "Greeter" and mine[0]["runs"] == 1
    assert mine[0]["last_started_at"] and mine[0]["last_ended_at"] and mine[0]["last_error"] is None
    assert mine[0]["last_run_id"].startswith("run_")
    assert (await api_client.get("/v1/threads", params={"project_id": other})).json()["items"] == []
    assert (await api_client.get("/v1/threads", params={"project_id": "prj_nope"})).status_code == 404


async def test_the_runs_page_filters_conversations_by_date(app, api_client):
    """GET /threads?since=&until=: conversations that began in a window (UTC), together with the other filters."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update
    from test_publish import make_greeter

    from agentcanvas.db.models import Thread

    wf = await make_greeter(api_client)
    now = datetime.now(UTC)
    for name, days in (("th_today", 0), ("th_last_week", 5), ("th_last_month", 20)):
        r = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}, "thread_id": name})
        assert r.status_code == 200
        async with app.state.db.sessionmaker() as s:
            await s.execute(update(Thread).where(Thread.id == name).values(created_at=now - timedelta(days=days)))
            await s.commit()

    async def ids(**params) -> list[str]:
        r = await api_client.get("/v1/threads", params={"workflow_id": wf, **params})
        assert r.status_code == 200, r.text
        return [t["id"] for t in r.json()["items"]]

    assert await ids() == ["th_today", "th_last_week", "th_last_month"]
    assert await ids(since=(now - timedelta(days=1)).isoformat()) == ["th_today"]
    assert await ids(since=(now - timedelta(days=7)).isoformat()) == ["th_today", "th_last_week"]
    assert await ids(until=(now - timedelta(days=7)).isoformat()) == ["th_last_month"]
    window = {"since": (now - timedelta(days=10)).isoformat(), "until": (now - timedelta(days=2)).isoformat()}
    assert await ids(**window) == ["th_last_week"]
    assert await ids(**window, status="error") == []  # with the other filters
    assert await ids(since=(now - timedelta(days=7)).replace(tzinfo=None).isoformat()) == ["th_today", "th_last_week"]
    assert (await api_client.get("/v1/threads", params={"since": "yesterday"})).status_code == 422


async def test_the_runs_page_orders_conversations_by_when_they_began_not_by_id(app, api_client):
    """A caller may name its own thread ("zz-support"); it still sorts by time, and paging walks every one once."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update
    from test_publish import make_greeter

    from agentcanvas.db.models import Thread

    wf = await make_greeter(api_client)
    for tid in ("zz-support", "th_b", "aa-support", "th_d"):
        body = {"input": {"who": "Ada"}, "thread_id": tid}
        assert (await api_client.post(f"/v1/workflows/{wf}/runs/stream", json=body)).status_code == 200
    began = datetime(2026, 1, 1, tzinfo=UTC)
    async with app.state.db.sessionmaker() as s:  # a second apart: SQLite's CURRENT_TIMESTAMP is to the second
        for i, tid in enumerate(("zz-support", "th_b", "aa-support", "th_d")):
            await s.execute(update(Thread).where(Thread.id == tid).values(created_at=began + timedelta(seconds=i)))
        await s.commit()
    seen, cursor = [], None
    for _ in range(10):
        params = {"workflow_id": wf, "limit": 1, **({"cursor": cursor} if cursor else {})}
        page = (await api_client.get("/v1/threads", params=params)).json()
        seen += page["items"]
        if not (cursor := page["next_cursor"]):
            break
    assert [t["id"] for t in seen] == ["th_d", "aa-support", "th_b", "zz-support"]
    assert (await api_client.get("/v1/threads", params={"cursor": "th_nope"})).status_code == 422


async def test_running_a_workflow_with_no_steps_says_so_instead_of_failing_in_the_engine(app, api_client):
    wf = (await api_client.post("/v1/projects/prj_default/workflows", json={"name": "Empty"})).json()["id"]
    r = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {}})
    assert r.status_code == 422 and "no steps yet" in r.text
    assert (await api_client.get("/v1/threads", params={"workflow_id": wf})).json()["items"] == []


async def test_an_answer_that_fails_at_once_goes_back_to_the_inbox(triage_api, app, monkeypatch):
    """R-4: the Inbox item was marked decided before the resumed run started; when that run failed before the
    answer took (the model provider down, say), the question disappeared though the run was still waiting."""
    api, wf = triage_api, triage_api.wf_id
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Invoice?"}, "thread_id": "th_back"})
    [item] = (await api.get("/v1/inbox", params={"workflow_id": wf})).json()
    adapters = app.state.runner.adapters
    real = adapters["langchain"]

    class FailsOnResume:
        id, manifest = real.id, real.manifest

        def __getattr__(self, name):
            return getattr(real, name)

        async def execute(self, spec, resources):
            yield {"type": "RUN_ERROR", "code": "error", "message": "the model provider is down"}

    monkeypatch.setitem(adapters, "langchain", FailsOnResume())
    r = await api.post(f"/v1/inbox/{item['id']}/decision", params={"stream": "true"},
                       json={"value": {"decisions": [{"type": "approve"}]}})  # fmt: skip
    assert events(r.text)[-1]["type"] == "RUN_ERROR"
    again = (await api.get("/v1/inbox", params={"workflow_id": wf})).json()
    assert [i["id"] for i in again] == [item["id"]]  # still waiting for an answer
    assert (await api.get("/v1/threads/th_back")).json()["status"] == "interrupted"


def _resume_with(app, monkeypatch, execute):
    adapters = app.state.runner.adapters
    real = adapters["langchain"]

    class OnResume:
        id, manifest = real.id, real.manifest

        def __getattr__(self, name):
            return getattr(real, name)

    OnResume.execute = execute  # type: ignore[attr-defined]
    monkeypatch.setitem(adapters, "langchain", OnResume())


@pytest.mark.parametrize("stop", ["cancel", "drain"])
async def test_an_answer_stopped_before_it_took_goes_back_to_the_inbox(triage_api, app, monkeypatch, stop):
    """RT-3: only a failed answer went back to the Inbox; a cancelled one, or one a restart stopped, stayed
    decided though the run still waits for it."""
    api, wf, runner = triage_api, triage_api.wf_id, app.state.runner
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Invoice?"}, "thread_id": "th_stop"})
    [item] = (await api.get("/v1/inbox", params={"workflow_id": wf})).json()

    async def execute(self, spec, resources):
        await asyncio.sleep(30)
        yield {}

    _resume_with(app, monkeypatch, execute)
    r = await api.post(f"/v1/inbox/{item['id']}/decision", json={"value": {"decisions": [{"type": "approve"}]}})
    assert r.status_code == 202, r.text
    await asyncio.sleep(0.05)
    if stop == "cancel":
        assert (await api.post(f"/v1/runs/{r.json()['run_id']}/cancel")).json() == {"cancelled": True, "pending": False}
        await runner.wait(r.json()["run_id"])
    else:
        await runner.drain(0)
        runner.draining = False
    again = (await api.get("/v1/inbox", params={"workflow_id": wf})).json()
    assert [i["id"] for i in again] == [item["id"]]
    assert (await api.get("/v1/threads/th_stop")).json()["status"] == "interrupted"


async def test_a_question_asked_again_reopens_its_inbox_item(triage_api, app, monkeypatch):
    """RT-3: when the run paused again on the same interrupt (its answer did not take), the decided row stayed
    decided, so the question it waits for was nowhere in the Inbox."""
    api, wf = triage_api, triage_api.wf_id
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Invoice?"}, "thread_id": "th_again"})
    [item] = (await api.get("/v1/inbox", params={"workflow_id": wf})).json()

    async def execute(self, spec, resources):
        yield {"type": "STEP_FINISHED", "task_id": "t1", "node_id": item["canvas_node_id"]}
        same = {"id": item["id"], "kind": item["kind"], "canvas_node_id": item["canvas_node_id"],
                "payload": {"question": "again?"}}  # fmt: skip
        yield {"type": "RUN_FINISHED", "outcome": "interrupt", "interrupts": [same], "next": [], "output": {}}

    _resume_with(app, monkeypatch, execute)
    r = await api.post(f"/v1/inbox/{item['id']}/decision", params={"stream": "true"},
                       json={"value": {"decisions": [{"type": "approve"}]}})  # fmt: skip
    assert events(r.text)[-1]["type"] == "RUN_FINISHED"
    [again] = (await api.get("/v1/inbox", params={"workflow_id": wf})).json()
    assert again["id"] == item["id"] and again["status"] == "pending" and again["payload"] == {"question": "again?"}


async def test_a_new_conversation_starts_from_its_fields_defaults(api_client):
    """LangGraph has no defaults of its own: a block that read a field with one failed when the input left it out."""
    say = {"id": "n_say", "type": "core.set", "name": "say",
           "config": {"values": {"out": "{{ state.tone }}", "tone": "{{ state.next or state.tone }}"}}}  # fmt: skip
    ir = linear(say, channels=("out",))
    ir["state"]["channels"] += [{"name": "tone", "default": "kind"}, {"name": "next", "io": "in", "default": ""}]
    wf = await make(api_client, ir)

    async def said(**body) -> str:
        r = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"thread_id": "th_defaults", **body})
        last = events(r.text)[-1]
        assert last["type"] == "RUN_FINISHED", last
        return last["output"]["out"]

    assert await said(input={"next": "formal"}) == "kind"
    assert await said(input={"next": ""}) == "formal"  # a later message keeps what the field became
    assert await said(input={"tone": "short"}, thread_id="th_given") == "short"
