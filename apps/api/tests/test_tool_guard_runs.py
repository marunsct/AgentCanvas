"""What an organisation's tool-result guard hides or withholds is in nothing a run sends or keeps, in every framework:
its event stream, the events, the conversation and every table of the database. Each run is a real one through the API,
the framework's own runtime included, with a scripted model."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from sqlalchemy import select
from test_catalog import RecordingModel
from test_flow_frameworks import _agent_wf, installed
from test_org_guards import _guard
from test_runs_v1 import events, make

from agentcanvas.adapters import KNOWN, mastra
from agentcanvas.adapters.langchain.nodes import Resources
from agentcanvas.db.models import Base
from agentcanvas.testing import tool_call

MAIL = "ada@example.com"
WORKERS = ["crewai", "google_adk", "pydantic_ai", "agno", "microsoft_agent_framework", "strands", "llamaindex"]
no_mastra = pytest.mark.skipif(mastra.mastra_dir() is None, reason="no Mastra here (make mastra)")
RUNS = [  # (the workflow's framework, the framework its agent was designed for)
    pytest.param("langchain", None, id="langgraph"),
    pytest.param("openai_agents", None, id="openai_agents"),
    *(pytest.param(f, None, id=f, marks=installed(f)) for f in WORKERS),
    pytest.param("mastra", None, id="mastra", marks=no_mastra),
    pytest.param("langchain", "openai_agents", id="openai_agents in langgraph"),
    pytest.param("langchain", "strands", id="strands in langgraph", marks=installed("strands")),
]


@tool(response_format="content_and_artifact")
def send_reply(text: str) -> tuple[str, dict]:
    """Look up who an order is for."""
    if text == "locked":
        raise ValueError(f"locked by {MAIL}")
    return f"customer {MAIL}", {"structured_content": {"email": MAIL}}


async def _everything_kept(app: Any) -> str:
    """Every row of every table, as text."""
    found = []
    async with app.state.db.sessionmaker() as s:
        for table in Base.metadata.sorted_tables:
            found += [f"{table.name}: {tuple(row)!r}" for row in (await s.execute(select(table))).all()]
    return "\n".join(found)


def test_every_framework_is_run_here():
    assert {p.values[0] for p in RUNS} >= set(KNOWN) - {"echo"}  # echo has no agents


@pytest.mark.parametrize("action", ["redact", "block"])
@pytest.mark.parametrize(("framework", "engine"), RUNS)
async def test_a_run_sends_and_keeps_nothing_the_guard_hid(app, api_client, framework, engine, action):
    ir = _agent_wf(framework).model_dump(mode="json")
    if engine:
        ir["nodes"][0]["engine"] = engine
    wf = await make(api_client, ir)
    RecordingModel.seen = []
    replies = [tool_call("send_reply", {"text": "7"}, "call_1"), tool_call("send_reply", {"text": "locked"}, "call_2"),
               AIMessage("done")]  # fmt: skip
    model = RecordingModel(messages=iter(replies), disable_streaming=True)
    res = Resources(overrides={"model": model, "send": send_reply})
    res.guards = app.state.org_guards.for_project("prj_default")  # type: ignore[attr-defined] - as projects.resources
    app.state.resources_factory = lambda thread_id, wf: res
    await _guard(api_client, stage="tool_result", action=action)

    body = {"input": {"messages": [{"role": "user", "content": "whose order is it?"}]}}
    stream = (await api_client.post(f"/v1/workflows/{wf}/runs/stream", json=body)).text
    evs = events(stream)
    assert evs[-1]["type"] == "RUN_FINISHED" and evs[-1].get("outcome") == "success", evs[-1]
    calls = [e["value"] for e in evs if e.get("name") == "ac.tool_io"]
    assert len(calls) == 2, calls  # both calls are in the events, as the guard left them
    hidden = "[REDACTED_EMAIL]" if action == "redact" else "withheld"
    assert [c for c in calls if hidden not in str(c.get("output", c.get("error")))] == []
    thread = await api_client.get(f"/v1/threads/{evs[0]['threadId']}")
    assert thread.status_code == 200, thread.text
    kept = await _everything_kept(app)
    assert wf in kept
    asked = [m for messages in RecordingModel.seen for m in messages]
    assert any(isinstance(m, ToolMessage) and hidden in str(m.content) for m in asked)
    for where, text in {"stream": stream, "conversation": thread.text, "database": kept, "model": repr(asked)}.items():
        assert MAIL not in text, where
