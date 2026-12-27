"""AIQ-02b: a run's public streams carry nothing its safety checks have not seen. A step writes its text before the
checks after it look at it, so when a check covers the run's answer (a safety block in the workflow, or an
organisation output guard) a deployment's API stream, a share link and AG-UI show how the run goes and then the
checked answer, never the text written on the way. The editor's own test runs show everything, as before."""

from __future__ import annotations

import json

import pytest
from test_publish import bearer, greeter
from test_share import say, share_on

from agentcanvas.runtime import streaming

SECRET = "ada@example.com"


def _events(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def guarded_greeter(wf_id: str) -> dict:
    """The greeter, with a check that stops the run when its answer holds an e-mail address."""
    ir = greeter(wf_id, "Hello")
    ir["nodes"].append(
        {
            "id": "n_pii",
            "type": "guard.pii",
            "name": "pii",
            "config": {"input": "out", "on_fail": "stop", "types": ["email"]},
        }
    )
    ir["edges"] = [
        {"id": "e1", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_g"}},
        {"id": "e2", "kind": "flow", "source": {"node": "n_g"}, "target": {"node": "n_pii"}},
        {"id": "e3", "kind": "flow", "source": {"node": "n_pii"}, "target": {"node": "END"}},
    ]
    return ir


async def _publish(api, ir_for) -> tuple[str, str, str]:
    wf = (await api.post("/v1/projects/prj_default/workflows", json={"name": "Greeter"})).json()
    r = await api.put(f"/v1/workflows/{wf['id']}", json={"ir": ir_for(wf["id"])}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    pub = (await api.post(f"/v1/workflows/{wf['id']}/publish", json={})).json()
    return wf["id"], pub["deployment"]["id"], pub["api_key"]


async def test_a_guarded_deployment_stream_never_shows_text_before_the_check(api_client):
    wf, dep, key = await _publish(api_client, guarded_greeter)
    r = await api_client.post(
        f"/v1/deployments/{dep}/runs/stream", json={"input": {"who": SECRET}}, headers=bearer(key)
    )
    assert r.status_code == 200, r.text
    evs = _events(r.text)
    assert evs[0]["type"] == "RUN_STARTED" and evs[-1]["type"] == "RUN_ERROR"
    assert SECRET not in r.text  # today the greeting streamed in a state update before the check stopped the run
    assert {e["type"] for e in evs} <= {"RUN_STARTED", "STEP_STARTED", "STEP_FINISHED", "RUN_ERROR", "CUSTOM"}
    # a clean run gets its checked answer at the end
    ok = _events(
        (
            await api_client.post(
                f"/v1/deployments/{dep}/runs/stream", json={"input": {"who": "Ada"}}, headers=bearer(key)
            )
        ).text
    )
    assert ok[-1]["type"] == "RUN_FINISHED" and ok[-1]["output"]["out"] == "Hello Ada"
    # the builder's own test run still shows every step's data
    mine = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}})
    assert any(e["type"] in ("STATE_DELTA", "STATE_SNAPSHOT") for e in _events(mine.text))


async def test_an_unguarded_deployment_stream_is_unchanged(api_client):
    _, dep, key = await _publish(api_client, lambda wf_id: greeter(wf_id, "Hello"))
    r = await api_client.post(f"/v1/deployments/{dep}/runs/stream", json={"input": {"who": "Ada"}}, headers=bearer(key))
    assert any(e["type"] in ("STATE_DELTA", "STATE_SNAPSHOT") for e in _events(r.text))


async def test_an_org_output_guard_makes_every_public_stream_wait_for_the_checked_answer(app, api_client):
    _, dep, key = await _publish(api_client, lambda wf_id: greeter(wf_id, "Hello"))
    guard = await api_client.post(
        "/v1/org/guards",
        json={
            "name": "No e-mail addresses",
            "provider": "pii",
            "settings": {"types": ["email"]},
            "stage": "output",
            "action": "block",
        },
    )
    assert guard.status_code == 201, guard.text
    r = await api_client.post(
        f"/v1/deployments/{dep}/runs/stream", json={"input": {"who": SECRET}}, headers=bearer(key)
    )
    evs = _events(r.text)
    assert SECRET not in r.text and evs[-1]["type"] == "RUN_ERROR" and evs[-1]["code"] == "guard_blocked"
    # the guard's name is for the organisation's members: they read it in the run
    assert "safety rules" in evs[-1]["message"] and "No e-mail addresses" not in r.text
    run = (await api_client.get(f"/v1/runs/{evs[-1]['runId']}")).json()
    assert "No e-mail addresses" in run["error"]
    # a share link's visitor gets a plain message
    token = (await share_on(api_client, dep))["token"]
    shared = await say(api_client, token, SECRET)
    assert SECRET not in shared.text and "safety" in shared.text.lower()


def test_which_runs_are_guarded():
    class Handle:
        def __init__(self, covered: bool):
            self.guards = type("G", (), {"output_guarded": covered})()

    from agentcanvas.ir.models import Workflow

    plain = Workflow.model_validate(greeter("wf_x", "Hi"))
    checked = Workflow.model_validate(guarded_greeter("wf_x"))
    assert not streaming.guarded(plain) and streaming.guarded(checked)
    assert streaming.guarded(plain, Handle(True)) and not streaming.guarded(plain, Handle(False))
    assert streaming.public_event({"type": "STATE_DELTA", "delta": [SECRET]}) is None
    assert streaming.public_event({"type": "TEXT_MESSAGE_CONTENT", "delta": SECRET}) is None
    assert streaming.public_event({"type": "STEP_FINISHED", "stepName": "greet", "output": SECRET}) == {
        "type": "STEP_FINISHED",
        "stepName": "greet",
    }


# ------------------------------------------------------------------------ every event type, one by one ----
LEAK = {"text": SECRET, "value": SECRET, "payload": {"question": SECRET}, "delta": SECRET, "reply": SECRET}
SAFE = {
    "ac.policy": {"environment": "production", "breaches": [{"policy": "P", "mode": "warn"}]},
    "ac.queued": {"position": 1, "limit": 2, "server": True},
    "ac.usage": {"canvas_node_id": "n", "model": "m", "input_tokens": 1, "output_tokens": 2, "cost_usd": 0.1},
    "ac.route": {"resource": "fast", "chosen": "m", "default": "n", "by": "cost", "reason": "cheaper"},
    "ac.guard": {"source": "org", "guard": "G", "outcome": "redacted", "categories": ["email"]},
    "ac.warning": {"kind": "mcp_tool_drift", "resource": "crm", "added": ["x"], "message": "changed"},
    "ac.interrupt": {"id": "i1", "kind": "approval", "canvas_node_id": "n"},
}
HIDDEN = [
    "ac.action", "ac.agent", "ac.cost_alert", "ac.custom", "ac.dry_run", "ac.model_reply", "ac.prompts",
    "ac.reasoning", "ac.rubric", "ac.tool_io", "ac.truncated", "ac.not_known_yet",
]  # fmt: skip


@pytest.mark.parametrize("name", sorted(SAFE))
def test_a_note_carries_its_named_fields_only(name):
    ev = {"type": "CUSTOM", "name": name, "seq": 3, "value": {**SAFE[name], **LEAK}, "text": SECRET}
    assert streaming.public_event(ev) == {"type": "CUSTOM", "name": name, "seq": 3, "value": SAFE[name]}
    assert streaming.public_event({**ev, "value": SECRET})["value"] == {}


def test_every_safe_note_has_its_case():
    assert set(SAFE) == set(streaming.SAFE_CUSTOM)


@pytest.mark.parametrize("name", HIDDEN)
def test_other_notes_do_not_leave(name):
    assert streaming.public_event({"type": "CUSTOM", "name": name, "value": LEAK}) is None


@pytest.mark.parametrize("kind", ["TEXT_MESSAGE_CONTENT", "STATE_DELTA", "STATE_SNAPSHOT", "TOOL_CALL_ARGS", "NEW"])
def test_what_a_step_writes_does_not_leave(kind):
    assert streaming.public_event({"type": kind, "delta": SECRET, "snapshot": LEAK}) is None


@pytest.mark.parametrize("kind", ["STEP_STARTED", "STEP_FINISHED"])
def test_a_step_shows_that_it_ran(kind):
    ev = {"type": kind, "stepName": "s", "status": "error", "error": f"ValueError: {SECRET}", "output": LEAK}
    assert streaming.public_event(ev) == {"type": kind, "stepName": "s", "status": "error"}


def test_a_failed_run_says_what_failed_without_quoting_an_answer():
    def said(message: str, code: str = "error") -> str:
        ev = {"type": "RUN_ERROR", "code": code, "message": message, "runId": "r", "detail": SECRET}
        shown = streaming.public_event(ev)
        assert code != "error" or "detail" not in shown
        return shown["message"]

    assert said(f"ValueError: '{SECRET}' is not a number") == "the run failed (ValueError)"
    assert said(f"it broke: {SECRET}") == "the run failed" == said("")
    stop = f"GuardrailError: Safety check 'shape' stopped the run: does not match the expected format: '{SECRET}'"
    assert said(stop) == "Safety check 'shape' stopped the run"
    assert said("stopped after 25 steps", "recursion_limit") == "stopped after 25 steps"


def test_a_finished_run_shows_its_answer_and_a_paused_one_only_what_was_checked():
    done = {"type": "RUN_FINISHED", "outcome": "success", "output": {"out": "Hi"}}
    assert streaming.public_event(done) == done
    paused = {"type": "RUN_FINISHED", "outcome": "interrupt", "output": {"draft": SECRET}, "interrupts": [{"id": "i"}]}
    assert streaming.public_event(paused) == {**paused, "output": None}  # the checks after the pause have not run
    assert streaming.public_event(paused, checked=True) == paused  # the organisation's guards checked it


# ----------------------------------------------------------------------------------- a pause, end to end ----
def asks(wf_id: str) -> dict:
    """A draft that a person approves before it goes out."""
    ir = greeter(wf_id, "Hello")
    ir["state"]["channels"].append({"name": "ok"})
    ir["nodes"].append({"id": "n_ok", "type": "core.approval", "name": "ok", "config": {"show": "out", "output": "ok"}})
    ir["edges"] = [
        {"id": "e1", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_g"}},
        {"id": "e2", "kind": "flow", "source": {"node": "n_g"}, "target": {"node": "n_ok"}},
        {"id": "e3", "kind": "flow", "source": {"node": "n_ok"}, "target": {"node": "END"}},
    ]
    return ir


async def _redact(api) -> None:
    body = {"name": "Mail", "provider": "pii", "settings": {"types": ["email"]}, "stage": "output", "action": "redact"}
    r = await api.post("/v1/org/guards", json=body)
    assert r.status_code == 201, r.text


async def test_a_pause_reaches_a_guarded_caller_checked_on_every_path(app, api_client):
    _, dep, key = await _publish(api_client, asks)
    await _redact(api_client)
    url = f"/v1/deployments/{dep}/runs"
    r = await api_client.post(f"{url}/stream", json={"input": {"who": SECRET}}, headers=bearer(key))
    evs = _events(r.text)
    assert SECRET not in r.text and evs[-1]["interrupts"][0]["payload"]
    [note] = [e for e in evs if e.get("name") == "ac.interrupt"]
    assert note["value"] == {k: evs[-1]["interrupts"][0][k] for k in ("id", "kind", "canvas_node_id")}
    run = evs[-1]["runId"]
    here = await api_client.get(f"{url}/{run}", headers=bearer(key))
    app.state.runner.handles.pop(run)  # as another server, or this one later, reads it: from the run's row
    later = await api_client.get(f"{url}/{run}", headers=bearer(key))
    assert SECRET not in here.text and SECRET not in later.text
    assert later.json()["interrupts"] == here.json()["interrupts"] != []


async def test_a_pause_of_a_guarded_run_reaches_ag_ui_checked(api_client):
    _, dep, key = await _publish(api_client, asks)
    await _redact(api_client)
    body = {"threadId": "th-g", "runId": "r-g", "state": {"who": "x"}, "tools": [], "context": [],
            "messages": [{"id": "u1", "role": "user", "content": SECRET}], "forwardedProps": {}}  # fmt: skip
    r = await api_client.post(f"/v1/deployments/{dep}/ag-ui", json=body, headers=bearer(key))
    assert r.status_code == 200, r.text
    evs = _events(r.text)
    assert evs[-1]["outcome"]["type"] == "interrupt"
    after = json.dumps(evs[1:])  # the start repeats the caller's own input
    assert f"Hello {SECRET}" not in after


async def test_a_pause_before_a_safety_block_keeps_the_draft_inside(app, api_client):
    """Without an organisation guard, the workflow's own check comes after the pause: what the steps wrote so far is
    not sent, what the pause asks is."""

    def ir_for(wf_id: str) -> dict:
        ir = asks(wf_id)
        ir["nodes"][-1]["config"] = {"show": "ok", "output": "ok"}
        ir["nodes"].append({"id": "n_pii", "type": "guard.pii", "name": "pii", "config": {"input": "out"}})
        ir["edges"][-1]["target"]["node"] = "n_pii"
        ir["edges"].append({"id": "e4", "kind": "flow", "source": {"node": "n_pii"}, "target": {"node": "END"}})
        return ir

    _, dep, key = await _publish(api_client, ir_for)
    r = await api_client.post(
        f"/v1/deployments/{dep}/runs/stream", json={"input": {"who": SECRET}}, headers=bearer(key)
    )
    last = _events(r.text)[-1]
    assert last["outcome"] == "interrupt" and last["output"] is None and len(last["interrupts"]) == 1
    assert SECRET not in r.text
    # not streaming is no way around it: the plain answer, the run read later, and from another server say the same
    url = f"/v1/deployments/{dep}/runs"
    plain = await api_client.post(f"{url}/wait", json={"input": {"who": SECRET}}, headers=bearer(key))
    got = plain.json()
    assert (got["status"], got["output"], len(got["interrupts"])) == ("interrupted", None, 1), plain.text
    here = await api_client.get(f"{url}/{got['run_id']}", headers=bearer(key))
    app.state.runner.handles.pop(got["run_id"])
    later = await api_client.get(f"{url}/{got['run_id']}", headers=bearer(key))
    assert SECRET not in plain.text + here.text + later.text and later.json()["output"] is None
    # answered, the run passes its check and gives the checked output
    resume = f"/v1/deployments/{dep}/threads/{got['thread_id']}/resume"
    done = await api_client.post(resume, json={"value": True}, headers=bearer(key))
    assert done.json()["status"] == "success" and done.json()["output"]["out"]
