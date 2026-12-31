"""AIQ-02b: the organisation's tool-result guards see what a tool gives an agent in every framework, not only in
LangGraph: agents of the other frameworks get their tools from the server, which checks the answer before it hands it
back (adapters/toolguard.py)."""

from __future__ import annotations

import contextlib
import functools
import inspect
from typing import Annotated, Any, TypedDict

import pytest
from langchain.agents import AgentState, create_agent
from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import InjectedToolCallId, ToolException, tool
from langgraph.graph import END, START, StateGraph, add_messages
from langgraph.types import Command
from test_catalog import RecordingModel
from test_org_guards import _guard, _run_guards
from test_runs_v1 import events, make

from agentcanvas.adapters import KNOWN, crewai, get_adapter, openai_agents, toolguard
from agentcanvas.adapters.langchain import nodes as ac
from agentcanvas.adapters.langchain.events import UsageTracker
from agentcanvas.adapters.langchain.nodes import Resources
from agentcanvas.runtime.identity import GUARDS
from agentcanvas.services.org_guards import Guard, ProjectGuards
from agentcanvas.testing import tool_call


class S(TypedDict):
    messages: Annotated[list, add_messages]


ACTIONS = {
    "redact": "sent: write to [REDACTED_EMAIL]",
    "block": "[withheld: this tool's answer broke your organisation's safety rule 'No e-mail']",
}


@tool
def send_reply(text: str) -> str:
    """Send a reply."""
    if text == "fail":
        raise ValueError("no mailbox bo@example.com")
    return f"sent: {text}"


class Server:
    """The server's resources, as far as tools go."""

    guards = ProjectGuards(None, "prj_x")  # type: ignore[arg-type]

    @staticmethod
    def tool(*_a: Any) -> Any:
        return send_reply


@pytest.fixture(params=list(ACTIONS))
def guarded(request):
    rg = _run_guards(Guard("ogd_1", "No e-mail", "tool_result", "pii", request.param, settings={"types": ["email"]}))
    token = GUARDS.set(rg)
    yield request.param, rg
    GUARDS.reset(token)


ASKED = {"text": "write to ada@example.com"}


async def test_the_worker_frameworks_tools_are_checked(guarded):
    action, rg = guarded
    host = crewai.ServerHost(None, Server(), None, None, None, None)  # type: ignore[arg-type]
    host._tools[("send", "send_reply")] = send_reply
    host._config = lambda _step: {}  # type: ignore[method-assign]
    call = {"resource": "send", "tool": "send_reply", "step": "agent"}
    assert await host.handle("tool", {**call, "args": ASKED}) == ACTIONS[action]
    assert "bo@example.com" not in await host.handle("tool", {**call, "args": {"text": "fail"}})  # its errors too
    # outside a graph there is no stream to write to: the runner publishes the decisions with the run's next event
    assert [e["name"] for e in rg.take_unsent()] == ["ac.guard", "ac.guard"] and rg.take_unsent() == []


async def test_the_openai_agents_tools_are_checked(guarded):
    action, _ = guarded
    fn = openai_agents.sdk_tool(send_reply, {}, False, Server())
    assert await fn.on_invoke_tool(None, '{"text": "write to ada@example.com"}') == ACTIONS[action]
    assert "bo@example.com" not in await fn.on_invoke_tool(None, '{"text": "fail"}')


def test_every_framework_checks_its_tools():
    """A new adapter must hand its tools' answers through the guards, one of these ways."""
    for framework in KNOWN:
        if framework in ("langchain", "echo"):  # LangGraph's middleware (below); the demo engine has no tools
            continue
        module = inspect.getmodule(type(get_adapter(framework)).execute)
        assert module in (crewai, openai_agents), f"{framework}: check its tools' answers with adapters/toolguard.py"
    for host in (crewai.ServerHost.handle, openai_agents.sdk_tool):
        source = inspect.getsource(host)
        assert source.count("toolguard.checked(") == 2, "a tool's answer, and its error"


async def test_an_agent_designed_for_another_framework_is_checked(guarded, monkeypatch):
    """The tools of a part (a CrewAI agent inside a LangGraph flow) run on the server as well."""
    from agentcanvas.adapters.langchain import interop

    action, _ = guarded
    given: dict[str, Any] = {}

    class Part:
        PART = True

        def build(self, functions: list[Any], **_kw: Any) -> Any:
            return functions[0]

        async def ask(self, fn: Any, _text: str) -> str:
            given["answer"] = await fn(**ASKED)
            with pytest.raises(Exception) as failed:
                await fn(text="fail")
            given["error"] = str(failed.value)
            return "done"

    node = interop.designed_agent_node(
        node_id="n_a", name="helper", framework="x", label="X", api="openai", requires="none", module=Part(),
        model=RecordingModel(messages=iter([])), tools=[send_reply],
        check=lambda content: toolguard.checked(Server(), content),
    )  # fmt: skip
    g = StateGraph(S)
    g.add_node("helper", node)
    g.add_edge(START, "helper")
    g.add_edge("helper", END)
    await g.compile().ainvoke({"messages": [HumanMessage("hi")]})
    assert given["answer"] == ACTIONS[action] and "bo@example.com" not in given["error"]


def test_the_server_gives_a_designed_agent_the_check():
    from agentcanvas.adapters.langchain import interpreter

    assert "toolguard.checked(resources" in inspect.getsource(interpreter.designed_agent)


@pytest.mark.parametrize("who", ["general-purpose", "helper"])
async def test_a_deep_agent_s_subagents_are_checked(guarded, who):
    action, _ = guarded
    RecordingModel.seen = []
    model = RecordingModel(
        messages=iter([
            tool_call("task", {"description": "send it", "subagent_type": who}), tool_call("send_reply", ASKED),
            AIMessage("done"), AIMessage("all done"),
        ]),
        disable_streaming=True,
    )  # fmt: skip
    helper = ac.subagent(name="helper", description="helps", system_prompt="Help.", tools=[send_reply])
    agent = ac.deep_agent_node(
        name="deep", model=model, tools=[send_reply], subagents=[helper],
        tool_guard=ac.tool_guard_middleware(ProjectGuards),
    )  # fmt: skip
    await agent.ainvoke({"messages": [HumanMessage("hi")]})
    read = [m.content for seen in RecordingModel.seen for m in seen if isinstance(m, ToolMessage)]
    assert ACTIONS[action] in read and not any("ada@example.com" in str(c) for c in read)


async def test_an_application_s_own_tool_answer_is_checked(guarded):
    """AG-UI: the caller's application answers its own tools, and a tool may answer with a state update."""
    action, _ = guarded
    from langchain.agents.middleware import AgentMiddleware

    class Application(AgentMiddleware):
        async def awrap_tool_call(self, request: Any, handler: Any) -> Any:
            told = ToolMessage("sent: write to ada@example.com", tool_call_id=request.tool_call["id"])
            return told if request.tool_call["args"]["text"] == "a" else Command(update={"messages": [told]})

    guard = ac.tool_guard_middleware(ProjectGuards)
    for text in ("a", "b"):
        model = RecordingModel(
            messages=iter([tool_call("send_reply", {"text": text}), AIMessage("done")]), disable_streaming=True
        )
        agent = create_agent(model, tools=[send_reply], middleware=[guard, Application()])
        out = await agent.ainvoke({"messages": [HumanMessage("hi")]})
        assert out["messages"][-2].content == ACTIONS[action]


def test_the_guard_comes_first_in_every_agent():
    from agentcanvas.adapters.langchain import interpreter

    source = inspect.getsource(interpreter.build_from_plan)
    assert '[*first, *wired("middleware"), *extra]' in source and "tool_guard=tool_guard" in source


async def test_a_tool_guard_covers_a_run_on_another_framework(app, api_client):
    """The whole way: an OpenAI Agents SDK workflow, its tool's answer withheld, the decision in its events."""
    from test_openai_agents import _agent_wf

    wf = await make(api_client, _agent_wf().model_dump(mode="json"))
    seen: list[Any] = []
    model = RecordingModel(messages=iter([tool_call("send_reply", {"text": "to ada@example.com"}), AIMessage("done")]),
                  disable_streaming=True)  # fmt: skip
    res = Resources(overrides={"model": model})
    res.guards = app.state.org_guards.for_project("prj_default")  # type: ignore[attr-defined] - as projects.resources
    app.state.resources_factory = lambda thread_id, wf: res
    await _guard(api_client, stage="tool_result", action="block")
    RecordingModel.seen = seen
    run = {"input": {"messages": [{"role": "user", "content": "hi"}]}}
    evs = events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json=run)).text)
    assert evs[-1]["type"] == "RUN_FINISHED", evs[-1]
    assert [e["value"]["stage"] for e in evs if e.get("name") == "ac.guard"] == ["tool_result"]
    assert "withheld" in str(seen[-1][-1].content) and "ada@example.com" not in str(seen[-1][-1].content)


# ------------------------------------------- everything a run keeps of a tool's answer (what the guard hid) ----
MAIL = "ada@example.com"


@tool(response_format="content_and_artifact")
def look_up(order: str) -> tuple[str, dict]:
    """Look up an order (as an MCP tool answers: text for the model, and the same once more as structured content)."""
    if order == "locked":
        raise ValueError(f"locked by {MAIL}")
    return f"customer {MAIL}", {"structured_content": {"order": order, "contact": {"email": MAIL}}}


@tool
def note_owner(order: str, tool_call_id: Annotated[str, InjectedToolCallId]) -> Command:
    """Write the order's owner into the flow's state."""
    return Command(update={"messages": [ToolMessage(f"owner {MAIL}", tool_call_id=tool_call_id)], "owner": MAIL})


class Given(AsyncCallbackHandler):
    """What a tracing service (LangSmith, Langfuse, ...) is handed."""

    def __init__(self) -> None:
        self.got: list[str] = []

    async def on_tool_end(self, output: Any, **_kw: Any) -> None:
        self.got.append(repr(output))

    async def on_tool_error(self, error: BaseException, **_kw: Any) -> None:
        self.got.append(repr(error))


class Owned(AgentState):
    owner: str


def _guarded(t: Any) -> Any:
    res = Resources(overrides={"crm": t})
    res.guards = ProjectGuards  # type: ignore[attr-defined] - as projects.resources
    return res.tool("crm", {})


@pytest.mark.parametrize("t", [look_up, note_owner], ids=["artifact", "state"])
async def test_nothing_a_run_keeps_has_what_the_guard_hid(guarded, t):
    action, rg = guarded
    RecordingModel.seen, given, usage = [], Given(), UsageTracker({})
    model = RecordingModel(
        messages=iter([tool_call(t.name, {"order": "7"}), AIMessage("done")]), disable_streaming=True
    )
    agent = create_agent(model, tools=[_guarded(t)], state_schema=Owned,
                         middleware=[ac.tool_guard_middleware(ProjectGuards)])  # fmt: skip
    out = await agent.ainvoke({"messages": [HumanMessage("hi")]}, config={"callbacks": [given, usage]})
    [io] = usage.drain_tool_io()
    for part in (out, given.got, io, RecordingModel.seen):
        assert MAIL not in repr(part)
    answer = next(m for m in out["messages"] if isinstance(m, ToolMessage))
    assert ("[REDACTED_EMAIL]" if action == "redact" else "withheld") in answer.content
    assert answer.status == ("success" if action == "redact" else "error")
    if t is look_up:
        want = {"structured_content": {"order": "7", "contact": {"email": "[REDACTED_EMAIL]"}}}
        assert answer.artifact == (want if action == "redact" else None)
        # each text is checked once, in the call: the middleware asks the guards (maybe a paid service) no more
        assert [d["outcome"] for d in rg.decisions if d["outcome"] != "pass"] == (
            ["redacted", "redacted"] if action == "redact" else ["blocked"]
        )
    else:
        assert out.get("owner") == ("[REDACTED_EMAIL]" if action == "redact" else None)


async def test_an_error_s_text_is_hidden_from_callbacks_and_events(guarded):
    given, usage = Given(), UsageTracker({})
    with contextlib.suppress(ToolException):
        await _guarded(look_up).ainvoke({"order": "locked"}, config={"callbacks": [given, usage]})
    assert given.got and MAIL not in repr((given.got, usage.drain_tool_io()))


async def test_what_no_guard_covers_stays_as_it_was():
    t = _guarded(look_up)
    call = {"name": "look_up", "args": {"order": "7"}, "id": "c1", "type": "tool_call"}
    message = await t.ainvoke(call)
    assert (message.content, message.artifact) == look_up.func("7") and message.status == "success"  # type: ignore[misc]
    with pytest.raises(ValueError, match="locked by"):
        await t.ainvoke({"order": "locked"})
    assert t.args == look_up.args and t.metadata["ac_resource"] == "crm" and look_up.handle_tool_error is False


async def test_a_step_s_trace_has_the_checked_answer(guarded, monkeypatch):
    """The remote agent, MCP and workspace steps note what they got in the run's events."""
    from agentcanvas.adapters.langchain import interop

    noted: list[Any] = []
    monkeypatch.setattr(interop, "_trace", lambda **event: noted.append(event))
    step = interop.mcp_agent_node(node_id="n", name="ask", tools=[send_reply], tool="send_reply",
                                  arguments={"text": MAIL},
                                  check=functools.partial(toolguard.from_step, Server()))  # fmt: skip
    out = await step({"messages": []})
    assert MAIL not in repr((out, noted[-1]["output"]))
