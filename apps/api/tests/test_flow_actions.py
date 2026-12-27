"""Steps that act on the other frameworks, on the server: a live run sends through the project's connections and is
audited; a test only previews, also once a person approves it in the Inbox; the stop button, the cap and the checks of
the editor are the ones a LangGraph run has. What an adapter promises on its own (once, addresses, ...) is in the
conformance kit (agentcanvas/conformance/acting.py)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from test_actions import (
    ASK,
    CHANNELS,
    DRAFT,
    READ,
    _approve,
    _audit,
    _run,
    _state,
    email_step,
    http_step,
    service,
    smtp,
)
from test_org_guards import _guard
from test_runs_v1 import linear, make

from agentcanvas import designs
from agentcanvas.adapters.crewai import crewai_python
from agentcanvas.adapters.google_adk import adk_python
from agentcanvas.adapters.mastra import mastra_dir, node
from agentcanvas.ir.models import Workflow
from agentcanvas.registry.adapters import all_manifests, portability
from agentcanvas.validation import validate

__all__ = ["service", "smtp"]  # fixtures of test_actions
FRAMEWORKS = sorted(
    i for i, m in all_manifests().items() if i != "langchain" and m.support("action.email") != "unsupported"
)


@pytest.fixture(params=FRAMEWORKS)
def framework(request) -> str:
    found = {"openai_agents": lambda: True, "crewai": crewai_python, "google_adk": adk_python,
             "mastra": lambda: mastra_dir() and node()}  # fmt: skip
    if not found.get(request.param, lambda: designs.part_python(request.param))():
        pytest.skip(f"no {request.param} here")
    return request.param


async def _make(api, framework: str, *nodes: dict) -> tuple[str, Workflow]:
    wf = await make(api, {**linear(DRAFT, *nodes, channels=CHANNELS), "framework": framework})
    return wf, Workflow.model_validate((await api.get(f"/v1/workflows/{wf}")).json()["ir"])


async def _ask(app, api, ir: Workflow, **start: Any) -> tuple[str, dict]:
    h = await app.state.runner.start(ir, input={"who": "Ada", "to": "ada@example.com"}, **start)
    await asyncio.wait_for(h.done.wait(), 60)
    [item] = [i for i in (await api.get("/v1/inbox")).json() if i["thread_id"] == h.thread_id]
    return h.thread_id, item


async def test_live_runs_send_and_tests_do_not(app, api_client, service, smtp, framework):
    _, ir = await _make(api_client, framework, ASK, READ, http_step(), email_step())
    # a test: approving it in the Inbox starts a run nobody marked as a test, and it still sends nothing
    thread, item = await _ask(app, api_client, ir, origin="test")
    assert item["preview"] is True
    out = (await _approve(app, api_client, item["id"], thread))[-1]["output"]
    assert out["response"]["status"] == out["email_result"]["status"] == "preview"
    assert service.got == [] and smtp.sent == [] and await _audit(app) == []
    # an ordinary run: once, and in the audit log
    _, ir = await _make(api_client, framework, ASK, READ, http_step())
    thread, item = await _ask(app, api_client, ir)
    assert item["preview"] is False
    evs = await _approve(app, api_client, item["id"], thread)
    out = evs[-1]["output"]
    assert out["response"]["status"] == "sent" and len(service.got) == 1, out
    made = [e["value"] for e in evs if e.get("name") == "ac.action"]
    assert [m["canvas_node_id"] for m in made] == ["n_http"] and made[0]["status"] == "sent"
    [row] = await _audit(app)
    assert row.detail["node"] == "http" and row.detail["status"] == "sent" and row.org_id == "org_default"


async def test_the_project_s_table_takes_the_row(app, api_client, framework):
    row = {"id": "n_row", "type": "action.add_row", "name": "keep", "config": {
        "table": "Leads", "values": {"Name": "{{ state.who }}"}, "output": "response"}}  # fmt: skip
    wf, _ = await _make(api_client, framework, row)
    out = _state(await _run(api_client, wf, {"input": {"who": "Ada"}}))["response"]
    assert out["status"] == "sent" and out["row_id"]
    [table] = (await api_client.get("/v1/projects/prj_default/tables")).json()
    assert table["name"] == "Leads"


async def test_the_organisation_s_guards_check_what_is_sent(app, api_client, service, framework):
    wf, _ = await _make(api_client, framework, http_step(body={"to": "{{ state.to }}"}))
    run = {"input": {"who": "Ada", "to": "ada@example.com"}}
    await _guard(api_client, stage="output", action="block")
    evs = await _run(api_client, wf, run)
    assert evs[-1]["type"] == "RUN_ERROR" and "No e-mail addresses" in evs[-1]["message"], evs[-1]
    assert service.got == []


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_the_picker_and_the_checks_know_these_steps(framework):
    """P001 is not raised (the picker's portability list), and AI-written text sent unseen still warns (W130)."""
    ai = {"id": "n_ai", "type": "core.llm", "name": "write", "config": {"prompt": "x", "output": "reply"}}
    row = {"id": "n_row", "type": "action.add_row", "name": "keep", "config": {
        "table": "Leads", "values": {"Name": "x"}, "output": "decision"}}  # fmt: skip
    post = {"id": "n_post", "type": "action.message", "name": "post", "config": {
        "connection": "Team", "text": "Hi", "output": "doc"}}  # fmt: skip
    ir = linear(ai, http_step(), email_step(), row, post, channels=CHANNELS)
    ir["resources"] = [{"id": "r", "type": "model.chat", "name": "model", "config": {"model": "openai:gpt-5.5"}}]
    ir["edges"].append(
        {"id": "w", "kind": "wiring", "source": {"node": "r"}, "target": {"node": "n_ai", "port": "model"}}
    )
    wf = Workflow.model_validate({"id": "wf_x", **ir, "framework": framework})
    assert not [d for d in validate(wf) if d.code == "P001"]
    [row] = [r for r in portability(wf) if r["adapter"] == framework]
    assert not row["blockers"], row
    assert {d.node_id for d in validate(wf) if d.code == "W130"} == {"n_http", "n_mail"}


def test_the_demo_engine_says_it_sends_nothing():
    echo = all_manifests()["echo"]
    assert echo.support("action.http") == "unsupported" and "sends nothing" in echo.notes["action.http"]
