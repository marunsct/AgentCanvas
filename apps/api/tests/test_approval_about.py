"""An approval step shows the fields named in "Also show" beside what it asks (test by persona, 2026-12-26: a shop's
owner had to approve a reply without seeing the customer's message), on every framework and in their exports."""

from __future__ import annotations

import json

import pytest

from agentcanvas.adapters import create_adapter
from agentcanvas.ir.models import Workflow
from agentcanvas.services import channels
from agentcanvas.validation import validate

FRAMEWORKS = [
    "langchain", "openai_agents", "crewai", "google_adk", "pydantic_ai", "agno", "strands", "llamaindex",
    "microsoft_agent_framework", "mastra",
]  # fmt: skip


def flow(framework: str, **config: object) -> dict:
    def edge(i: int, a: str, b: str) -> dict:
        return {"id": f"e{i}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}

    return {
        "id": "wf_x", "name": "reply", "framework": framework,
        "state": {"channels": [{"name": "message", "io": "in"}, {"name": "draft"},
                               {"name": "ok", "type": {"type": "boolean"}}]},
        "nodes": [
            {"id": "n_draft", "type": "core.set", "name": "write", "config": {"values": {"draft": "Dear customer"}}},
            {"id": "n_ok", "type": "core.approval", "name": "check",
             "config": {"show": "draft", "output": "ok", **config}},
        ],
        "edges": [edge(1, "START", "n_draft"), edge(2, "n_draft", "n_ok"), edge(3, "n_ok", "END")],
    }  # fmt: skip


@pytest.mark.parametrize("framework", FRAMEWORKS)
async def test_the_pause_holds_what_the_person_reads(framework, api_client):
    made = await api_client.post("/v1/projects/prj_default/workflows", json={"name": "r", "framework": framework})
    if made.status_code == 422:
        pytest.skip(f"{framework} is not installed")
    wf = made.json()
    for also, about in ((["message"], {"message": "The brakes squeak"}), (None, None)):
        ir = flow(framework, **({"also_show": also} if also else {})) | {"id": wf["id"]}
        r = await api_client.put(f"/v1/workflows/{wf['id']}", json={"ir": ir}, headers={"If-Match": str(wf["version"])})
        assert r.status_code == 200, r.text
        wf = r.json()
        body = {"input": {"message": "The brakes squeak"}}
        text = (await api_client.post(f"/v1/workflows/{wf['id']}/runs/stream", json=body)).text
        assert "data: " in text, text
        last = [json.loads(x[6:]) for x in text.splitlines() if x.startswith("data: ")][-1]
        if framework == "mastra" and last["type"] == "RUN_ERROR":
            pytest.skip("Mastra's packages are not installed")
        (asked,) = last["interrupts"]
        payload = asked.get("payload") or asked
        assert payload["value"] == "Dear customer" and payload.get("about") == about, asked


@pytest.mark.parametrize("framework", ["langchain", "openai_agents", "crewai", "google_adk", "pydantic_ai", "mastra"])
def test_an_export_shows_it_too_and_is_unchanged_without_it(framework):
    def code(**config: object) -> str:
        files = create_adapter(framework).generate(Workflow.model_validate(flow(framework, **config)))
        return "\n".join(files.values()) if isinstance(files, dict) else str(files)

    assert "also" in code(also_show=["message"]) and "also" not in code()


def test_a_field_that_is_not_there_is_an_error():
    codes = {d.code for d in validate(Workflow.model_validate(flow("langchain", also_show=["nothing"])))}
    assert any(c.startswith("E") for c in codes), codes


def test_a_message_card_shows_it_before_the_value():
    payload = {"kind": "approval", "value": "Dear customer", "about": {"customer_message": "x" * 5000}}
    text = channels.asked(payload)
    assert text.startswith("**Customer message:** xxx") and text.endswith("\n\nDear customer")
