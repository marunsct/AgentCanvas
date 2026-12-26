"""S21 design any agent: native agent code per framework, the model bridge, mixed flows and single-agent exports.

The frameworks themselves run in CI's `frameworks` job (scripts/smoke_frameworks.py); here the generated code is
checked against golden files, and the host side (bridge, tools, approvals, typed answers) runs with a stand-in agent.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest
from langchain_core.messages import AIMessage

from agentcanvas import designs
from agentcanvas.adapters.langchain.bridge import ModelBridge
from agentcanvas.adapters.langchain.testing import MockChatModel
from agentcanvas.designs.export import export_files
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import default_registry
from agentcanvas.validation import validate

GOLDEN = Path(__file__).parent / "golden" / "agents"
P = "/v1/projects/prj_default/workflows"


def workflow(engine: str | None = "openai_agents", **config) -> dict:
    """An Agent block with a model, a Python tool and a web API tool."""
    channels = [{"name": "messages", "reducer": "add_messages"}]
    if config.get("response_format"):
        channels.append({"name": "structured_response"})
    node = {"id": "n_a", "type": "core.agent", "name": "helper", "config": {"system_prompt": "You help.", **config}}
    if engine:
        node["engine"] = engine
    return {
        "id": "wf_d", "name": "Orders", "framework": "langchain", "state": {"channels": channels},
        "resources": [
            {"id": "r_m", "type": "model.chat", "name": "model", "config": {"model": "openai:gpt-5.5"}},
            {"id": "r_t", "type": "tool.python", "name": "lookup",
             "config": {"import_path": "tools.orders:lookup_order"}},
            {"id": "r_h", "type": "tool.http", "name": "weather", "config": {
                "description": "Weather for a city", "url": "https://api.example.com/w/{{ args.city }}",
                "allowed_domains": ["example.com"], "allow_private_network": False}},
        ],
        "nodes": [node],
        "edges": [
            {"id": "e1", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_a"}},
            {"id": "e2", "kind": "flow", "source": {"node": "n_a"}, "target": {"node": "END"}},
            {"id": "w1", "kind": "wiring", "source": {"node": "r_m"}, "target": {"node": "n_a", "port": "model"}},
            {"id": "w3", "kind": "wiring", "source": {"node": "r_h"}, "target": {"node": "n_a", "port": "tools"},
             "order": 2},
            {"id": "w2", "kind": "wiring", "source": {"node": "r_t"}, "target": {"node": "n_a", "port": "tools"},
             "order": 1},
        ],
    }  # fmt: skip


FULL = designs.AgentDesign(
    name="support",
    workflow="Support desk",
    instructions="You are a support agent.\nAnswer {briefly}.",
    model=designs.ModelChoice("model", "openai", "gpt-5.5", temperature=0.2, max_tokens=500),
    tools=[designs.ToolChoice("lookup", "tool.python", {"import_path": "tools.orders:lookup_order"})],
    output_schema={
        "type": "object",
        "required": ["answer"],
        "properties": {
            "answer": {"type": "string", "description": "The reply"},
            "mood": {"enum": ["happy", "sad"]},
            "order": {"type": "object", "properties": {"id": {"type": "string"}, "items": {"type": "array"}}},
        },
    },
)


@pytest.mark.parametrize("framework", list(designs.AGENT_FRAMEWORKS))
def test_each_framework_gets_its_own_agent_code(framework):
    """Golden files (UPDATE_GOLDEN=1 rewrites them); every variant is valid Python."""
    code = designs.generate(framework, FULL)
    path = GOLDEN / f"{framework}.py"
    if os.environ.get("UPDATE_GOLDEN"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code)
    assert code == path.read_text()
    compile(code, path.name, "exec")
    plain = designs.AgentDesign("plain", "W", "Hi", designs.ModelChoice("m", "anthropic", "claude-sonnet-5-5"))
    compile(designs.generate(framework, plain), "plain.py", "exec")
    assert "class Answer" not in designs.generate(framework, plain)


def test_the_design_reads_the_block_and_its_wiring():
    wf = Workflow.model_validate(workflow(approve_tools=["lookup_order"]))
    d = designs.design_for(wf, wf.nodes[0])
    assert (d.name, d.instructions, d.approve_tools) == ("helper", "You help.", ["lookup_order"])
    assert d.model is not None and (d.model.provider, d.model.name, d.model.key_env) == ("openai", "gpt-5.5",
                                                                                         "OPENAI_API_KEY")  # fmt: skip
    assert [t.resource for t in d.tools] == ["lookup", "weather"]  # in wiring order
    assert designs.problems("openai_agents", d) == [] and designs.export_problems("openai_agents", d) == []


def test_what_a_framework_cannot_take_is_named():
    d = designs.AgentDesign("a", "w", "", designs.ModelChoice("m", "azure_openai", "gpt"), middleware=["limit"],
                            other_tools=["memory"], output_schema={"type": "array"})  # fmt: skip
    found = designs.problems("crewai", d)
    assert any("add-ons" in p for p in found) and any("memory" in p for p in found)
    assert any("must be an object" in p for p in found)
    assert any("OpenAI API" in p for p in designs.export_problems("crewai", d))
    claude = designs.AgentDesign("a", "w", "", designs.ModelChoice("m", "openai", "gpt"))
    assert any("Anthropic models only" in p for p in designs.export_problems("claude_agent_sdk", claude))
    local = designs.AgentDesign("a", "w", "", designs.ModelChoice("m", "openai_compatible", "x"))
    assert any("base URL" in p for p in designs.export_problems("agno", local))
    assert designs.schema_problem({"type": "object", "properties": {"class": {"type": "string"}}})
    assert designs.schema_problem({"type": "object", "properties": {"x": {"type": "date"}}})
    for bad in ("_x", "model_config", "str", "Field"):
        assert designs.schema_problem({"type": "object", "properties": {bad: {"type": "string"}}}), bad


def test_output_models_are_pydantic_classes():
    code = designs.output_models(FULL.output_schema or {})
    assert "class AnswerOrder(BaseModel):" in code and "order: AnswerOrder | None = None" in code
    assert 'mood: Literal["happy", "sad"] | None = None' in code and "items: list[str] | None = None" in code
    assert code.index("class AnswerOrder") < code.index("class Answer(")
    flags = designs.output_models({"type": "object", "properties": {"ok": {"enum": [True, False, None, 2]}}})
    assert "Literal[True, False, None, 2]" in flags


def test_checks_for_designed_agents(monkeypatch):
    wf = Workflow.model_validate(workflow())
    codes = {d.code for d in validate(wf, default_registry())}
    assert "P001" not in codes and "P005" not in codes and "P004" not in codes and "P006" not in codes
    crew = workflow()
    crew["nodes"][0]["engine"] = "crewai"
    monkeypatch.setattr(designs, "part_python", lambda fw: None)  # no environment of its own either (S28)
    found = {(d.code, d.node_id) for d in validate(Workflow.model_validate(crew), default_registry())}
    assert ("P006", "n_a") in found  # CrewAI cannot be imported here (the OpenAI Agents SDK can, since S25)
    mw = workflow()
    mw["resources"].append({"id": "r_mw", "type": "mw.model_call_limit", "name": "limit", "config": {"run_limit": 3}})
    mw["edges"].append({"id": "w9", "kind": "wiring", "source": {"node": "r_mw"},
                        "target": {"node": "n_a", "port": "middleware"}})  # fmt: skip
    found = {(d.code, d.node_id) for d in validate(Workflow.model_validate(mw), default_registry())}
    assert ("P005", "n_a") in found
    monkeypatch.setenv("AGENTCANVAS_ADAPTERS", "langchain,echo")
    on_echo = Workflow.model_validate({**workflow(), "framework": "echo"})
    errors = [d.message for d in validate(on_echo, default_registry()) if d.code == "P001" and d.node_id == "n_a"]
    assert any("cannot run agents designed for OpenAI Agents SDK" in m for m in errors)
    llm = workflow()
    llm["nodes"] = [{"id": "n_a", "type": "core.llm", "name": "ask", "engine": "crewai",
                     "config": {"prompt": "hi", "output": "messages"}}]  # fmt: skip
    llm["edges"] = [e for e in llm["edges"] if e["target"].get("port") in (None, "model")]
    msgs = [d.message for d in validate(Workflow.model_validate(llm), default_registry()) if d.code == "P001"]
    assert any("only Agent blocks can be designed for CrewAI" in m for m in msgs)


# ------------------------------------------------------------------ the model bridge ----
async def test_the_bridge_serves_a_canvas_model_over_both_apis():
    model = MockChatModel(replies=[
        AIMessage(content="", tool_calls=[{"name": "lookup", "args": {"id": "A1"}, "id": "c1"}]),
        AIMessage(content="It ships tomorrow"),
    ])  # fmt: skip
    bridge = ModelBridge()
    await bridge.start()
    with bridge.serving(model) as key:
        async with httpx.AsyncClient(base_url=bridge.root) as c:
            tools = [{"type": "function", "function": {"name": "lookup", "parameters": {"type": "object"}}}]
            first = {"model": "x", "messages": [{"role": "user", "content": "Where?"}], "tools": tools}
            r = await c.post("/v1/chat/completions", headers={"authorization": f"Bearer {key}"}, json=first)
            call = r.json()["choices"][0]
            assert call["finish_reason"] == "tool_calls"
            assert json.loads(call["message"]["tool_calls"][0]["function"]["arguments"]) == {"id": "A1"}
            history = [
                {"role": "user", "content": "Where?"},
                {"role": "assistant", "content": None, "tool_calls": call["message"]["tool_calls"]},
                {"role": "tool", "tool_call_id": "c1", "content": "tomorrow"},
            ]
            again = {"messages": history, "stream": True, "stream_options": {"include_usage": True}}
            r = await c.post("/v1/chat/completions", headers={"authorization": f"Bearer {key}"}, json=again)
            chunks = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: {")]
            assert chunks[0]["choices"][0]["delta"]["content"] == "It ships tomorrow" and "usage" in chunks[-1]
            r = await c.post("/v1/messages", headers={"x-api-key": key}, json={
                "system": "Be brief", "max_tokens": 10,
                "messages": [{"role": "user", "content": "Where?"}],
                "tools": [{"name": "mcp__canvas__lookup", "input_schema": {"type": "object"}}]})  # fmt: skip
            block = r.json()["content"][-1]
            assert block["type"] == "tool_use" and block["name"] == "mcp__canvas__lookup"  # scripted name mapped
            r = await c.post("/v1/messages", headers={"x-api-key": key}, json={"stream": True, "messages": [
                {"role": "user", "content": "Where?"},
                {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "lookup", "input": {}}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "tomorrow"}]},
            ]})  # fmt: skip
            assert "It ships tomorrow" in r.text and "message_stop" in r.text
            assert (await c.post("/v1/chat/completions", headers={"authorization": "Bearer nope"},
                                 json={"messages": []})).status_code == 401  # fmt: skip
    async with httpx.AsyncClient(base_url=bridge.root) as c:  # the key ends with the step
        assert (await c.post("/v1/messages", headers={"x-api-key": key}, json={})).status_code == 401


async def test_a_typed_answer_falls_back_to_a_tool_call_when_the_server_refuses_response_format():
    """Some OpenAI-compatible servers refuse `response_format` (one local server: "only text output is supported")
    but call tools: the bridge asks for the typed answer as a tool call, so a CrewAI or Agno agent's step works."""
    from langchain_core.exceptions import ModelInvalidRequestError
    from langchain_core.runnables import RunnableLambda

    methods: list[str | None] = []

    class TextOnlyServer:  # stands in for ChatOpenAI on such a server
        def with_structured_output(self, schema, *, include_raw=False, method=None):
            methods.append(method)
            if method != "function_calling":
                raise ModelInvalidRequestError("Error code: 400 - only text output is supported")
            raw = AIMessage(content="", usage_metadata={"input_tokens": 7, "output_tokens": 3, "total_tokens": 10})
            answer = {"raw": raw, "parsed": {"reply": "On its way"}, "parsing_error": None}
            return RunnableLambda(lambda _messages: answer)

    bridge = ModelBridge()
    await bridge.start()
    schema = {"title": "Answer", "type": "object", "properties": {"reply": {"type": "string"}}, "required": ["reply"]}
    fmt = {"type": "json_schema", "json_schema": {"name": "Answer", "schema": schema}}
    body = {"model": "x", "messages": [{"role": "user", "content": "Where is my order?"}], "response_format": fmt}
    with bridge.serving(TextOnlyServer()) as key:
        async with httpx.AsyncClient(base_url=bridge.root) as c:
            r = await c.post("/v1/chat/completions", headers={"authorization": f"Bearer {key}"}, json=body)
    assert r.status_code == 200, r.text
    assert json.loads(r.json()["choices"][0]["message"]["content"]) == {"reply": "On its way"}
    assert r.json()["usage"]["total_tokens"] == 10 and methods == [None, "function_calling"]


# ------------------------------------------------------------------ mixed flows ----
STAND_IN = '''
import httpx

NAME = "stand_in"


def build(tools=(), *, model="m", base_url=None, api_key=None):
    return {"tools": {t.__name__: t for t in tools}, "base_url": base_url, "key": api_key}


async def ask(agent, text):
    """A tiny agent loop over the OpenAI API, as a framework would run it."""
    messages = [{"role": "user", "content": text}]
    specs = [{"type": "function", "function": {"name": n, "parameters": {"type": "object"}}} for n in agent["tools"]]
    async with httpx.AsyncClient(base_url=agent["base_url"]) as c:
        for _ in range(4):
            r = await c.post("/chat/completions", headers={"authorization": "Bearer " + agent["key"]},
                             json={"messages": messages, "tools": specs})
            msg = r.json()["choices"][0]["message"]
            if not msg.get("tool_calls"):
                return msg["content"]
            messages.append(msg)
            for call in msg["tool_calls"]:
                fn = agent["tools"][call["function"]["name"]]
                out = await fn(**json.loads(call["function"]["arguments"]))
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": out})
'''


class InOrder(MockChatModel):
    """Replies in call order across reruns (a real model may answer a rerun differently)."""

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        from langchain_core.outputs import ChatGeneration, ChatResult

        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return ChatResult(generations=[ChatGeneration(message=reply.model_copy())])


async def run_designed(
    approve: bool | list[str],
    replies: list[AIMessage] | None = None,
    ran: list[str] | None = None,
    in_order: bool = False,
    saver: Any = None,
    fail: list[str] | None = None,
    more: list[Any] | None = None,
):
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, MessagesState, StateGraph
    from langgraph.types import Command

    from agentcanvas.adapters.langchain.interop import designed_agent_node
    from agentcanvas.adapters.langchain.nodes import as_tool, tagged

    async def lookup_order(order_id: str) -> str:
        """Look up an order."""
        if ran is not None:
            ran.append(order_id)
        if fail and order_id in fail:
            raise BaseExceptionGroup("the server is killed", [KeyboardInterrupt()])
        return f"order {order_id} ships tomorrow"

    async def stock(item: str) -> str:
        """How many are left."""
        if ran is not None:
            ran.append(item)
        return "3 left"

    model = (InOrder if in_order else MockChatModel)(replies=replies or [
        AIMessage(content="", tool_calls=[{"name": "lookup_order", "args": {"order_id": "A1"}, "id": "c1"}]),
        AIMessage(content="It ships tomorrow"),
    ])  # fmt: skip
    node = designed_agent_node(
        node_id="n_a", name="helper", framework="stand_in", label="Stand-in", api="openai", requires="json",
        source="import json\n" + STAND_IN, model=model,
        # the tool block "lookup" gives the tool "lookup_order"
        tools=[tagged(as_tool(lookup_order), "lookup"), as_tool(stock), *(more or [])],
        approve_tools=approve if isinstance(approve, list) else ["lookup_order"] if approve else None,
    )  # fmt: skip
    g = StateGraph(MessagesState)
    g.add_node("helper", node)
    g.add_edge(START, "helper")
    g.add_edge("helper", END)
    graph = g.compile(checkpointer=InMemorySaver() if saver is None else saver)
    cfg = {"configurable": {"thread_id": "t1"}}
    if saver is not None and saver.storage:  # another server goes on with the thread
        return graph, cfg, None, Command
    out = await graph.ainvoke({"messages": [{"role": "user", "content": "Where is A1?"}]}, cfg)
    return graph, cfg, out, Command


async def test_a_designed_agent_runs_as_a_step_with_canvas_tools():
    _, _, out, _ = await run_designed(approve=False)
    assert out["messages"][-1].content == "It ships tomorrow" and out["messages"][-1].name == "helper"


@pytest.mark.parametrize("approve", [True, ["lookup"]], ids=["tool", "block"])
async def test_a_designed_agent_asks_before_an_approved_tool(approve):
    """`approve_tools` names the tool (or, as the canvas checks it, the tool block that gives it)."""
    graph, cfg, out, Command = await run_designed(approve=approve)
    assert out["__interrupt__"][0].value["kind"] == "approval"
    assert "lookup_order" in out["__interrupt__"][0].value["value"]["input"]
    out = await graph.ainvoke(Command(resume={"approved": True}), cfg)
    assert out["messages"][-1].content == "It ships tomorrow"


def ask(*orders: str, stock: str | None = None) -> AIMessage:
    calls = [{"name": "lookup_order", "args": {"order_id": o}, "id": f"c_{o}"} for o in orders]
    if stock:
        calls.append({"name": "stock", "args": {"item": stock}, "id": f"c_{stock}"})
    return AIMessage(content="", tool_calls=calls)


def shown(out: dict) -> str:
    return json.loads(out["__interrupt__"][0].value["value"]["input"])["args"]["order_id"]


YES, NO = {"approved": True}, {"approved": False}


async def test_an_approved_call_runs_as_approved_and_another_one_is_asked_about():
    """The step reruns on resume; a model that would now word the call differently is not asked again."""
    ran: list[str] = []
    replies = [ask("A1"), ask("B2"), AIMessage(content="Done")]
    graph, cfg, out, Command = await run_designed(approve=True, replies=replies, ran=ran, in_order=True)
    assert shown(out) == "A1" and ran == []
    out = await graph.ainvoke(Command(resume=YES), cfg)
    assert shown(out) == "B2" and ran == ["A1"]  # a decision never carries over to another call
    out = await graph.ainvoke(Command(resume=NO), cfg)
    assert ran == ["A1"] and out["messages"][-1].content == "Done"


async def test_nothing_runs_twice_over_several_pauses_and_a_restart():
    from langgraph.checkpoint.memory import InMemorySaver

    ran: list[str] = []
    saver = InMemorySaver()
    replies = [ask(stock="pens"), ask("A1", "B2", stock="ink"), ask("A1"), AIMessage(content="Done")]
    kw: dict[str, Any] = {"approve": True, "replies": replies, "ran": ran, "saver": saver}
    _, cfg, out, Command = await run_designed(**kw)
    assert shown(out) == "A1" and ran == ["pens", "ink"]
    for expected, done in (("B2", ["A1"]), ("A1", ["A1", "B2"])):  # the second A1 is a call of its own
        graph, *_ = await run_designed(**kw)  # each answer reaches another server
        out = await graph.ainvoke(Command(resume=YES), cfg)
        assert shown(out) == expected and ran == ["pens", "ink", *done]
    graph, *_ = await run_designed(**kw)
    out = await graph.ainvoke(Command(resume=YES), cfg)
    assert ran == ["pens", "ink", "A1", "B2", "A1"] and out["messages"][-1].content == "Done"


@pytest.mark.parametrize("approve", [False, ["book", "lookup"]], ids=["free", "approved first"])
async def test_a_question_an_mcp_tool_asks_pauses_a_designed_agent(approve):
    """The tool's server asks in the middle of the call: a person answers, and the call goes on where it was."""
    from test_interop import booking_server

    from agentcanvas.adapters.langchain.nodes import mcp_tools

    done, ran = [], []
    booking = AIMessage(content="", tool_calls=[{"name": "book", "args": {"day": "Friday"}, "id": "c_b"}])
    replies = [ask("A1"), booking, AIMessage(content="Booked."), AIMessage(content="never asked for")]
    graph, cfg, out, Command = await run_designed(
        approve=approve, replies=replies, ran=ran, in_order=True, more=await mcp_tools(booking_server(done))
    )
    if approve:
        for call in ("lookup_order", "book"):
            assert call in out["__interrupt__"][0].value["value"]["input"] and done == []
            out = await graph.ainvoke(Command(resume=YES), cfg)
    assert out["__interrupt__"][0].value["prompt"] == "Which seat?" and done == []
    out = await graph.ainvoke(Command(resume={"seat": 0}), cfg)
    assert "minimum" in out["__interrupt__"][0].value["error"] and done == []
    out = await graph.ainvoke(Command(resume={"seat": 7}), cfg)
    assert out["messages"][-1].content == "Booked."
    assert done == [("accept", {"seat": 7})] and ran == ["A1"]  # nothing ran twice


async def test_an_approved_call_cut_off_by_a_crash_is_not_run_again():
    """Nobody can know whether it went through."""
    from langgraph.checkpoint.memory import InMemorySaver

    ran: list[str] = []
    fail = ["A1"]
    kw: dict[str, Any] = {"approve": True, "ran": ran, "saver": InMemorySaver(), "fail": fail}
    graph, cfg, _, Command = await run_designed(**kw)
    with pytest.raises(BaseException):  # noqa: B017 - as the process ending
        await graph.ainvoke(Command(resume=YES), cfg)
    fail.clear()
    graph, *_ = await run_designed(**kw)
    out = await graph.ainvoke(None, cfg)
    assert ran == ["A1"] and out["messages"][-1].content == "It ships tomorrow"


async def test_a_step_run_again_from_its_checkpoint_asks_and_runs_anew():
    ran: list[str] = []
    graph, cfg, _, Command = await run_designed(approve=True, ran=ran)
    before = (await graph.aget_state(cfg)).config
    await graph.ainvoke(Command(resume=YES), cfg)
    out = await graph.ainvoke(None, before)
    assert shown(out) == "A1" and ran == ["A1"]
    await graph.ainvoke(Command(resume=YES), cfg)
    assert ran == ["A1", "A1"]


@pytest.mark.parametrize("now", ["same", "another", "none"])
async def test_a_pause_saved_before_the_journal_was_kept(now):
    """Its question says which call was approved, but the model is asked again."""
    from langgraph.checkpoint.memory import InMemorySaver

    from agentcanvas.adapters.langchain import rerun

    ran: list[str] = []
    saver = InMemorySaver()
    replies = [ask("A1"), {"same": ask("A1"), "another": ask("B2"), "none": AIMessage(content="Hm")}[now]]
    graph, cfg, _, Command = await run_designed(
        approve=True, replies=[*replies, AIMessage(content="Done")], ran=ran, saver=saver, in_order=True
    )
    for kept in saver.writes.values():
        for k in [k for k, w in kept.items() if w[1] == rerun.CHANNEL]:
            del kept[k]
    if now == "none":
        with pytest.raises(Exception, match=r"did not make the call a person approved.*A1"):
            await graph.ainvoke(Command(resume=YES), cfg)
        assert ran == []
        return
    out = await graph.ainvoke(Command(resume=YES), cfg)
    if now == "another":
        assert ran == [] and shown(out) == "B2"
        out = await graph.ainvoke(Command(resume=YES), cfg)
    assert ran == (["A1"] if now == "same" else ["B2"]) and out["messages"][-1].content == "Done"


def test_a_tool_becomes_a_plain_function():
    import inspect

    from agentcanvas.adapters.langchain.interop import plain_tool
    from agentcanvas.adapters.langchain.nodes import as_tool

    def find(city: str, days: int = 1, units: str | None = None) -> str:
        """Find the weather.

        Args:
            city: Where.
        """
        return city

    fn = plain_tool(as_tool(find), lambda t, args: t.ainvoke(args))
    sig = inspect.signature(fn)
    assert fn.__name__ == "find" and next(iter(sig.parameters)) == "city"
    assert sig.parameters["city"].annotation is str and sig.parameters["days"].default is None
    assert fn.__doc__ and fn.__doc__.startswith("Find the weather")


# ------------------------------------------------------------------ API and exports ----
async def test_the_api_lists_frameworks_and_shows_an_agents_code(api_client, app):
    found = (await api_client.get("/v1/agent-frameworks")).json()
    assert [f["id"] for f in found] == [*designs.AGENT_FRAMEWORKS, "claude_managed_agents"]  # G-12: the platform last
    assert found[0]["installed"] is True and found[0]["own_env"] is False  # the OpenAI Agents SDK ships (S25)
    # CrewAI runs where it has an environment of its own (S28: make crewai / make framework FW=crewai)
    assert found[1]["installed"] is (designs.part_python("crewai") is not None) and found[1]["own_env"] is True
    wf = (await api_client.post(P, json={"name": "Orders"})).json()
    ir = {**workflow(), "id": wf["ir"]["id"], "name": "Orders"}
    r = await api_client.put(f"/v1/workflows/{wf['id']}", json={"ir": ir}, headers={"If-Match": str(wf["version"])})
    assert r.status_code == 200, r.text
    view = (await api_client.get(f"/v1/workflows/{wf['id']}/agents/n_a/code")).json()
    assert view["framework"] == "openai_agents" and "from agents import" in view["code"] and view["problems"] == []
    other = (await api_client.get(f"/v1/workflows/{wf['id']}/agents/n_a/code?framework=crewai")).json()
    assert "from crewai import" in other["code"]
    assert (await api_client.get(f"/v1/workflows/{wf['id']}/agents/n_x/code")).status_code == 404
    assert (await api_client.get(f"/v1/workflows/{wf['id']}/agents/n_a/code?framework=nope")).status_code == 422
    code = (await api_client.get(f"/v1/workflows/{wf['id']}/code")).text
    assert "interop.designed_agent_node(" in code and 'design_module(__package__, "helper")' in code
    ws = app.state.projects.workspace("prj_default").root
    (ws / "tools").mkdir(parents=True, exist_ok=True)
    (ws / "tools" / "orders.py").write_text("async def lookup_order(order_id: str) -> str:\n    return order_id\n")
    r = await api_client.get(f"/v1/workflows/{wf['id']}/agents/n_a/export.zip?framework=pydantic_ai")
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert {"helper-pydantic-ai/agent.py", "helper-pydantic-ai/tools/orders.py",
            "helper-pydantic-ai/tests/test_agent.py"} <= set(names)  # fmt: skip
    r = await api_client.get(f"/v1/workflows/{wf['id']}/agents/n_a/export.zip?framework=claude_agent_sdk")
    assert r.status_code == 422 and "Anthropic models only" in r.json()["detail"]
    r = await api_client.get(f"/v1/workflows/{wf['id']}/export.zip")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert "orders/src/orders/agents/helper.py" in z.namelist()
    assert "openai-agents==0.24.0" in z.read("orders/pyproject.toml").decode()
    assert "orders/src/agentcanvas/adapters/langchain/bridge.py" in z.namelist()


def test_an_export_lists_its_tools_and_settings(tmp_path):
    wf = Workflow.model_validate(workflow(approve_tools=["lookup_order"]))
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "orders.py").write_text("def lookup_order(order_id: str) -> str:\n    return order_id\n")
    files = export_files(wf, designs.design_for(wf, wf.nodes[0]), "agno", tmp_path)
    tools = str(files["helper-agno/agent_tools.py"])
    assert "from tools.orders import lookup_order as _tool_0" in tools and 'http_tool("weather"' in tools
    compile(tools, "agent_tools.py", "exec")
    assert "'allow_private_network': False" in tools  # Python literals, not JSON
    assert 'APPROVE = ["lookup_order"]' in tools
    assert "OPENAI_API_KEY=" in str(files["helper-agno/.env.example"])
    assert '"agno==3.1.12"' in str(files["helper-agno/pyproject.toml"])
    compile(str(files["helper-agno/tests/test_agent.py"]), "test_agent.py", "exec")


@pytest.mark.parametrize("framework", list(designs.AGENT_FRAMEWORKS))
def test_a_hostile_workflow_name_stays_text_in_the_generated_header(framework):
    """S-10: the generated module's docstring names the workflow; that code is executed in the API process to run
    the agent, so a name must never close the docstring and become code."""
    import ast

    hostile = 'Q"""\nimport os; os.system("touch /tmp/pwned")\n"""\\'
    design = designs.AgentDesign("plain", hostile, "Hi", designs.ModelChoice("m", "anthropic", "claude-sonnet-5-5"))
    tree = ast.parse(designs.generate(framework, design))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "system"]
    assert not calls and "pwned" in (ast.get_docstring(tree) or "")


def test_an_export_writes_the_same_test_tools_wherever_it_is_made(tmp_path, monkeypatch):
    """The server image has no pytest (dev packages are left out), CI and a developer's machine do: the export's own
    test tools must not depend on which one made it."""
    from importlib import metadata

    wf = Workflow.model_validate(workflow())
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "orders.py").write_text("def lookup_order(order_id: str) -> str:\n    return order_id\n")

    def dev_line() -> str:
        files = export_files(wf, designs.design_for(wf, wf.nodes[0]), "agno", tmp_path)
        text = str(files["helper-agno/pyproject.toml"])
        return next(line for line in text.splitlines() if line.startswith("dev = "))

    here = dev_line()
    real = metadata.version

    def without_dev_packages(dist: str) -> str:
        if dist in ("pytest", "pyyaml"):
            raise metadata.PackageNotFoundError(dist)
        return real(dist)

    monkeypatch.setattr(metadata, "version", without_dev_packages)
    assert dev_line() == here == 'dev = ["pytest>=8"]'


async def test_the_kits_web_tool_connects_to_the_address_it_checked(monkeypatch):
    """An exported web API tool checked the host's address and then let the client resolve it again: a DNS answer
    that changes in between (rebinding) reached the cloud metadata address. It connects to the address it checked,
    and never to a metadata one, even where private addresses are allowed."""
    import http.server
    import socket
    import threading

    from agentcanvas.designs.kit import canvas_tools

    class Hello(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.headers["Host"].encode())

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hello)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    answers = {"meta.example.com": "169.254.169.254", "box.example.com": "127.0.0.1"}

    async def getaddrinfo(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (answers[host], port))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", getaddrinfo)
    domains = ["example.com"]
    try:
        public = canvas_tools.http_tool("t", {"url": "http://box.example.com/x", "allowed_domains": domains})
        assert "private or local address" in await public(args={})
        private = {"allowed_domains": domains, "allow_private_network": True}
        meta = canvas_tools.http_tool("t", {"url": "http://meta.example.com/latest/meta-data/", **private})
        assert "link-local or cloud metadata address" in await meta(args={})
        box = canvas_tools.http_tool("t", {"url": f"http://box.example.com:{server.server_port}/x", **private})
        assert await box(args={}) == f"box.example.com:{server.server_port}"  # reached by its checked address
    finally:
        server.shutdown()


QUIET = {
    "crewai": {"CREWAI_DISABLE_TELEMETRY": "true", "CREWAI_TRACING_ENABLED": "false"},
    "agno": {"AGNO_TELEMETRY": "false"},
    "google_adk": {"LITELLM_LOCAL_MODEL_COST_MAP": "True", "LITELLM_LOCAL_ANTHROPIC_BETA_HEADERS": "True"},
}


@pytest.mark.parametrize("framework", list(QUIET))
@pytest.mark.parametrize("where", ["agent export", "workflow export"])
def test_nothing_is_sent_to_a_framework_s_maker(framework, where):
    """Each library reads these when it is imported, so they are set before its first import; the person's own
    setting wins."""
    import ast
    from pathlib import Path

    if where == "agent export":
        design = designs.AgentDesign("plain", "wf", "Hi", designs.ModelChoice("m", "openai", "gpt-5.5"))
        source = designs.generate(framework, design)
    else:
        source = (Path(designs.__file__).parents[1] / "adapters" / framework / "runtime.py").read_text()
    found = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.ImportFrom | ast.Import):
            module = node.module or "" if isinstance(node, ast.ImportFrom) else node.names[0].name
            if module.split(".")[0] in ("crewai", "agno", "google"):
                break
        call = node.value if isinstance(node, ast.Expr) else None
        if isinstance(call, ast.Call) and ast.unparse(call.func) == "os.environ.setdefault":
            name, value = (ast.literal_eval(a) for a in call.args)
            found[name] = value
    assert QUIET[framework].items() <= found.items()
