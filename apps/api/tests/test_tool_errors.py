"""An exception a tool raises is that call's answer: the agent reads it and goes on, on the canvas and in the generated
code, as in every other framework. Our own rules (a budget, a guard that cannot be asked, a refused address or secret,
a pause for a person) still end or pause the run, also where "Retry tools" is wired."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.types import interrupt
from test_catalog import RecordingModel, agent_wf, both, cfg

from agentcanvas.adapters.langchain import nodes as ac
from agentcanvas.adapters.langchain import spend
from agentcanvas.adapters.langchain.nodes import Resources, SecretsRefused
from agentcanvas.adapters.langchain.pinned import RefusedAddress
from agentcanvas.guards import GuardUnavailable
from agentcanvas.runtime.runner import BudgetExceeded
from agentcanvas.services.spend_caps import SpendCapStop
from agentcanvas.testing import tool_call

HI = {"messages": [("user", "hi")]}


class Failing:
    """A tool that raises `error`, and how often it was called."""

    def __init__(self, error: Exception, cause: Exception | None = None):
        self.calls = 0

        @tool
        def look_up(text: str) -> str:
            """Look something up."""
            self.calls += 1
            raise error from cause

        self.tool = look_up


def _resources(failing: Any) -> Resources:
    RecordingModel.seen = []
    replies = iter([tool_call("look_up", {"text": "A1"}), AIMessage("sorry")])
    return Resources(
        overrides={"model": RecordingModel(messages=replies, disable_streaming=True), "look_up": failing.tool}
    )


def _wf(retry: dict[str, Any] | None = None) -> Any:
    tools = [("look_up", "tool.python", {"import_path": "examples.tools:send_reply"})]
    wired = [("look_up", "agent", "tools")]
    if retry is None:
        return agent_wf(resources=tools, wiring=wired)
    config = {"max_retries": 1, "initial_delay": 0, "jitter": False, **retry}
    return agent_wf(resources=[*tools, ("again", "mw.tool_retry", config)],
                    wiring=[*wired, ("again", "agent", "middleware")])  # fmt: skip


async def test_the_agent_reads_a_tool_s_exception_and_goes_on(tmp_path):
    failing = Failing(ValueError("no order A1"))

    async def run(graph):
        out = await graph.ainvoke(HI, cfg())
        [told] = [m for m in out["messages"] if isinstance(m, ToolMessage)]
        return told.content, told.status, out["messages"][-1].content

    a, b = await both(_wf(), tmp_path, lambda: _resources(failing), run)
    assert a == b == ("look_up failed: ValueError: no order A1", "error", "sorry")


STOPS = [BudgetExceeded("over"), spend.BudgetExceeded("over"), SpendCapStop("cap"), GuardUnavailable("no guard"),
         RefusedAddress("private"), SecretsRefused("no key"), ac.MissingKey("no model key")]  # fmt: skip


@pytest.mark.parametrize("retry", [None, {}], ids=["alone", "with retries"])
@pytest.mark.parametrize("error", STOPS, ids=lambda e: f"{type(e).__module__}.{type(e).__name__}")
async def test_our_own_rules_still_end_the_run(tmp_path, error, retry):
    failing = Failing(error)

    async def run(graph):
        with pytest.raises(type(error)):
            await graph.ainvoke(HI, cfg())

    await both(_wf(retry), tmp_path, lambda: _resources(failing), run)
    assert failing.calls == 2  # once on the canvas, once in the code: never tried again


async def test_a_refused_address_a_client_library_wrapped_ends_the_run_too(tmp_path):
    failing = Failing(httpx.ConnectError("failed"), RefusedAddress("private"))

    async def run(graph):
        with pytest.raises(httpx.ConnectError):
            await graph.ainvoke(HI, cfg())

    await both(_wf(), tmp_path, lambda: _resources(failing), run)


async def test_retries_come_first_and_may_end_the_run(tmp_path):
    failing = Failing(ValueError("busy"))

    async def told(graph):
        return (await graph.ainvoke(HI, cfg()))["messages"][-1].content

    assert await both(_wf({}), tmp_path, lambda: _resources(failing), told) == ("sorry", "sorry")
    assert failing.calls == 4

    async def ended(graph):
        with pytest.raises(ValueError, match="busy"):
            await graph.ainvoke(HI, cfg())

    await both(_wf({"on_failure": "error"}), tmp_path, lambda: _resources(failing), ended)


async def test_a_tool_may_still_ask_a_person(tmp_path):
    class Asking:
        @tool
        @staticmethod
        def look_up(text: str) -> str:
            """Look something up."""
            return str(interrupt({"question": text}))

        tool = look_up

    async def run(graph):
        return [i.value for i in (await graph.ainvoke(HI, cfg()))["__interrupt__"]]

    a, b = await both(_wf(), tmp_path, lambda: _resources(Asking), run)
    assert a == b == [{"question": "A1"}]


@pytest.mark.parametrize("who", ["helper", "general-purpose"])
async def test_deep_agents_and_their_subagents_read_tool_errors(who):
    failing = Failing(ValueError("no order A1"))
    RecordingModel.seen = []
    replies = [tool_call("look_up", {"text": "A1"}), tool_call("task", {"description": "x", "subagent_type": who}),
               tool_call("look_up", {"text": "A1"}), AIMessage("not found"), AIMessage("sorry")]  # fmt: skip
    model = RecordingModel(messages=iter(replies), disable_streaming=True)
    helper = ac.subagent(name="helper", description="helps", system_prompt="Help.", tools=[failing.tool])
    agent = ac.deep_agent_node(name="deep", model=model, tools=[failing.tool], subagents=[helper])
    out = await agent.ainvoke({"messages": [HumanMessage("hi")]})
    assert out["messages"][-1].content == "sorry" and failing.calls == 2
    read = {m.content for seen in RecordingModel.seen for m in seen if isinstance(m, ToolMessage)}
    assert read == {"look_up failed: ValueError: no order A1", "not found"}


async def test_a_subagent_that_failed_as_a_whole_ends_the_run():
    """Its model cannot be reached: not something a tool said."""
    from test_catalog import BrokenModel

    broken = ac.subagent(name="helper", description="helps", system_prompt="Help.",
                         model=BrokenModel(messages=iter([])))  # fmt: skip
    model = RecordingModel(messages=iter([tool_call("task", {"description": "x", "subagent_type": "helper"})]),
                           disable_streaming=True)  # fmt: skip
    agent = ac.deep_agent_node(name="deep", model=model, tools=[], subagents=[broken])
    with pytest.raises(ConnectionError):
        await agent.ainvoke({"messages": [HumanMessage("hi")]})


async def test_the_organisation_s_guards_check_the_error_too():
    class Guards:
        seen: list[Any] = []  # noqa: RUF012

        async def tool_result(self, content: Any) -> tuple[Any, None]:
            self.seen.append(content)
            return str(content).replace("bo@example.com", "[HIDDEN]"), None

    failing = Failing(ValueError("no mailbox bo@example.com"))
    model = RecordingModel(messages=iter([tool_call("look_up", {"text": "A1"}), AIMessage("sorry")]),
                           disable_streaming=True)  # fmt: skip
    agent = ac.agent_node(name="a", model=model, tools=[failing.tool], system_prompt="",
                          middleware=[ac.tool_guard_middleware(Guards())])  # fmt: skip
    out = await agent.ainvoke({"messages": [HumanMessage("hi")]})
    assert out["messages"][-2].content == "look_up failed: ValueError: no mailbox [HIDDEN]"
