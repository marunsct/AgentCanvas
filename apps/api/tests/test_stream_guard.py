"""AIQ-02b: a run's public streams carry nothing its safety checks have not seen. A step writes its text before the
checks after it look at it, so when a check covers the run's answer (a safety block in the workflow, or an
organisation output guard) a deployment's API stream, a share link and AG-UI show how the run goes and then the
checked answer, never the text written on the way. The editor's own test runs show everything, as before."""

from __future__ import annotations

import json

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
    assert "No e-mail addresses" in evs[-1]["message"]
    # a share link's visitor gets a plain message instead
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
