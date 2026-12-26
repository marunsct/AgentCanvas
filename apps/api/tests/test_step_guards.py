"""Organisation tool-result guards see what the steps of a flow bring in from outside, not only what tools give an
agent: a business app's step, an MCP server's, a remote A2A agent's, an agent in workspace code and a web request's
answer. Each answer is checked once, before the flow keeps it."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastmcp import FastMCP
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from test_actions import CHANNELS, http_step
from test_catalog import MESSAGES, cfg, ch, workflow
from test_org_guards import _decisions, _guard, _run_guards
from test_runs_v1 import events, linear, make

from agentcanvas import connectors
from agentcanvas.adapters.langchain.interpreter import abuild_graph
from agentcanvas.adapters.langchain.nodes import Resources
from agentcanvas.runtime.identity import GUARDS
from agentcanvas.services.org_guards import Guard, ProjectGuards

SAID = "write to ada@example.com"
HIDDEN = "write to [REDACTED_EMAIL]"
WITHHELD = "[withheld: this step's answer broke your organisation's safety rule 'No e-mail']"


@pytest.fixture(params=["redact", "block"])
def guarded(request):
    rg = _run_guards(Guard("ogd_1", "No e-mail", "tool_result", "pii", request.param, settings={"types": ["email"]}))
    token = GUARDS.set(rg)
    yield request.param, rg
    GUARDS.reset(token)


async def _step(node: tuple[str, str, dict], channels: list, given: dict, *, resources: list | None = None, **kw: Any):
    wiring = [(r[0], node[0], "tools") for r in resources or []]
    wf = workflow(channels=channels, resources=resources or [], nodes=[node],
                  flow=[("START", node[0]), (node[0], "END")], wiring=wiring)  # fmt: skip
    res = Resources(**kw)
    res.guards = ProjectGuards(None, "prj_x")  # type: ignore[arg-type,attr-defined] - as the server's resources
    return await (await abuild_graph(wf, res, checkpointer=InMemorySaver())).ainvoke(given, cfg())


def _once(rg: Any, action: str) -> bool:
    """The guard acted once (it may also have passed the answer's field names, checked together)."""
    return [d["outcome"] for d in rg.decisions if d["outcome"] != "pass"] == [
        {"redact": "redacted", "block": "blocked"}[action]
    ]


async def test_a_remote_agents_answer(guarded):
    action, rg = guarded

    def answer(_: httpx.Request) -> httpx.Response:
        done = {"kind": "message", "role": "agent", "parts": [{"kind": "text", "text": SAID}]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": done})

    step = ("ask", "agent.a2a", {"url": "https://agents.example.com/a2a", "output": "messages"})
    out = await _step(step, [MESSAGES], {"messages": [("user", "hi")]}, http_transport=httpx.MockTransport(answer))
    assert out["messages"][-1].content == (HIDDEN if action == "redact" else WITHHELD) and _once(rg, action)


async def test_an_mcp_step(guarded):
    action, rg = guarded

    server = FastMCP("srv")

    @server.tool
    def research(question: str) -> str:
        return SAID

    step = ("ask", "agent.mcp", {"tool": "research", "output": "answer", "arguments": {"question": "why"}})
    wired = ("srv", "mcp.server", {"url": "https://mcp.example.com/mcp"})
    out = await _step(step, [ch("answer", io="out")], {}, resources=[wired], overrides={"srv": server})
    # checked inside the tool's call, before the run's events and traces have it: so the note says "tool"
    withheld = WITHHELD.replace("this step's", "this tool's")
    assert out["answer"] == (HIDDEN if action == "redact" else withheld) and _once(rg, action)


async def test_an_mcp_steps_error_is_checked_too(guarded):
    from fastmcp.exceptions import ToolError

    action, _ = guarded
    server = FastMCP("srv")

    @server.tool
    def research(question: str) -> str:
        raise ToolError(SAID)

    step = ("ask", "agent.mcp", {"tool": "research", "output": "answer", "arguments": {"question": "why"}})
    wired = ("srv", "mcp.server", {"url": "https://mcp.example.com/mcp"})
    with pytest.raises(Exception, match="answered with an error") as failed:
        await _step(step, [ch("answer", io="out")], {}, resources=[wired], overrides={"srv": server})
    assert SAID not in str(failed.value)


@pytest.mark.parametrize("answers", ["text", "fields"])
async def test_an_agent_in_workspace_code(guarded, tmp_path, answers):
    action, rg = guarded
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "mine.py").write_text(
        "from langchain_core.messages import AIMessage\n\n"
        f"def text(message, state):\n    return {SAID!r}\n\n"
        f"def fields(message, state):\n    return {{'messages': [AIMessage({SAID!r})]}}\n"
    )
    step = ("ask", "agent.framework", {"framework": "callable", "import_path": f"tools.mine:{answers}",
                                       "output": "messages"})  # fmt: skip
    out = await _step(step, [MESSAGES], {"messages": [("user", "hi")]}, workspace=tmp_path)
    last = out["messages"][-1]
    assert isinstance(last, AIMessage) and last.content == (HIDDEN if action == "redact" else WITHHELD)
    assert _once(rg, action)


async def test_a_business_apps_step(guarded, monkeypatch):
    action, rg = guarded

    async def execute(*_a: Any, **_kw: Any) -> dict:
        return {"items": [{"number": 7, "title": SAID}]}

    monkeypatch.setattr(connectors, "execute", execute)
    step = ("read", "connector.action", {"connector": "github", "action": "list_issues", "output": "found",
                                         "arguments": {"repository": "a/b"}})  # fmt: skip
    out = await _step(step, [ch("found", "object")], {})
    want = {"items": [{"number": 7, "title": HIDDEN}]} if action == "redact" else WITHHELD
    assert out["found"] == want and _once(rg, action)


async def test_without_a_guard_a_step_answers_as_it_did(monkeypatch):
    async def execute(*_a: Any, **_kw: Any) -> dict:
        return {"title": SAID}

    monkeypatch.setattr(connectors, "execute", execute)
    step = ("read", "connector.action", {"connector": "github", "action": "list_issues", "output": "found",
                                         "arguments": {"repository": "a/b"}})  # fmt: skip
    assert (await _step(step, [ch("found", "object")], {}))["found"] == {"title": SAID}


@pytest.mark.parametrize("framework", ["langchain", "openai_agents"])
async def test_a_web_requests_answer_on_the_server(app, api_client, framework):
    """In every framework: the step runs through the server's gateway. What it sent and its status stay as they are,
    and an error it goes on with is checked too."""
    status = [200]
    app.state.actions.transport = httpx.MockTransport(lambda _r: httpx.Response(status[0], json={"note": SAID}))
    await _guard(api_client, name="No e-mail", stage="tool_result", action="redact")
    step = http_step(body={"title": "x"}, on_error="continue")
    wf = await make(api_client, {**linear(step, channels=CHANNELS), "framework": framework})

    async def answer() -> dict:
        r = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}})
        return events(r.text)[-1]["output"]["response"]

    got = await answer()
    assert got["ok"] is True and got["status_code"] == 200 and got["body"] == {"note": HIDDEN}
    status[0] = 400
    failed = await answer()
    assert failed["ok"] is False and "HTTP 400" in failed["error"] and "ada@example.com" not in failed["error"]
    rows = (await _decisions(api_client, stage="tool_result"))["events"]
    assert [r["outcome"] for r in rows if r["outcome"] != "pass"] == ["redacted", "redacted"]


async def test_a_kept_answer_is_asked_again_when_the_guards_change(monkeypatch):
    """A step's cache serves later runs: not one whose guards the answer never passed."""
    calls = []

    async def execute(*_a: Any, **_kw: Any) -> dict:
        calls.append(1)
        return {"title": SAID}

    monkeypatch.setattr(connectors, "execute", execute)
    wf = workflow(
        channels=[ch("found", "object")], nodes=[("read", "connector.action", {
            "connector": "github", "action": "list_issues", "output": "found", "arguments": {"repository": "a/b"}})],
        flow=[("START", "read"), ("read", "END")],
    )  # fmt: skip
    doc = wf.model_dump(mode="json")
    doc["nodes"][0]["policies"] = {**(doc["nodes"][0].get("policies") or {}), "cache": {"ttl": 600}}
    res = Resources()
    res.guards = ProjectGuards(None, "prj_x")  # type: ignore[arg-type,attr-defined]
    graph = await abuild_graph(type(wf).model_validate(doc), res)
    assert (await graph.ainvoke({}))["found"] == (await graph.ainvoke({}))["found"] == {"title": SAID}
    assert len(calls) == 1
    rule = Guard("ogd_1", "No e-mail", "tool_result", "pii", "redact", settings={"types": ["email"]})
    token = GUARDS.set(_run_guards(rule))
    try:
        assert (await graph.ainvoke({}))["found"] == {"title": HIDDEN}
        assert (await graph.ainvoke({}))["found"] == {"title": HIDDEN} and len(calls) == 2
    finally:
        GUARDS.reset(token)
