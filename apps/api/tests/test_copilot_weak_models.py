"""The Copilot on weak and local models (product review 2026-12-23, C1-C3, C7, C8): tool calls it cannot read, empty
replies, a context that must fit a small window, and slow model calls. The loop engine (the default); the model is
scripted (`script`): reply n answers the n-th model call of a turn."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage
from test_copilot import GREETER, SETTINGS, ask, call, new_workflow, of, script

from agentcanvas.adapters.langchain.testing import DemoResources, ToolFakeModel


@pytest.fixture(autouse=True)
async def copilot_model(api_client):
    r = await api_client.put(SETTINGS, json={"source": "separate", "model": "anthropic:claude-haiku-4-5"})
    assert r.status_code == 200, r.text


class Recording(ToolFakeModel):
    """A scripted model that keeps the messages of every call it answers."""

    seen: list[Any]

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        return await super()._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)


def recorded(app, *replies: AIMessage | str | dict) -> list[list[Any]]:
    """Like `script`, and returns the messages each model call was sent."""
    script(app, *replies)
    scripted_model = app.state.resources_factory("t", None)._overrides["copilot"]
    model = Recording(messages=scripted_model.messages, disable_streaming=True, seen=[])
    app.state.resources_factory = lambda thread_id, wf: DemoResources(overrides={"copilot": model})
    return model.seen  # pydantic copies a list it is given


def broken(name: str, raw: str, call_id: str = "bad_1") -> AIMessage:
    """A reply whose tool call's arguments are not JSON, as LangChain's provider integrations hand it over."""
    return AIMessage(
        content="", invalid_tool_calls=[{"name": name, "args": raw, "id": call_id, "error": "Expecting ',' delimiter"}]
    )


async def test_a_tool_call_with_broken_json_is_sent_back_and_the_model_tries_again(app, api_client):
    wf_id = (await new_workflow(api_client))["id"]
    seen = recorded(
        app,
        broken("propose_changes", '{"summary": "greeter", "commands": [{"op": "AddNode" "node": {}}]}'),
        call("propose_changes", summary="Add a greeter", commands=GREETER),
        "I added a greeter.",
    )
    events = await ask(api_client, wf_id, "make a greeter")
    tools = of(events, "tool")
    assert [(t["name"], t["ok"]) for t in tools] == [("propose_changes", False), ("propose_changes", True)]
    assert "not valid JSON" in tools[0]["error"]
    assert of(events, "proposal") and not of(events, "error")
    # the second call saw its broken call answered with what was wrong, so it could send it again
    told = [m for m in seen[1] if m.type == "tool"]
    assert told and "not valid JSON" in told[0].content and "Expecting ',' delimiter" in told[0].content
    assert of(events, "text")[-1]["text"] == "I added a greeter."


async def test_a_model_that_keeps_sending_broken_calls_is_stopped_with_a_clear_error(app, api_client):
    wf_id = (await new_workflow(api_client))["id"]
    script(app, *[broken("get_workflow", "{oops", f"bad_{i}") for i in range(8)])
    events = await ask(api_client, wf_id, "look")
    assert len(of(events, "tool")) == 4  # the first try and three more
    assert "not valid JSON" in of(events, "error")[0]["message"] and events[-1]["type"] == "done"


async def test_an_empty_reply_is_asked_again_then_reported(app, api_client):
    wf_id = (await new_workflow(api_client))["id"]
    script(app, "", "Hello! What should we build?")
    events = await ask(api_client, wf_id, "hi")
    assert of(events, "text")[-1]["text"] == "Hello! What should we build?" and not of(events, "error")

    script(app, "", "", "", "", "")
    events = await ask(api_client, wf_id, "hi")
    [error] = of(events, "error")
    assert "empty reply" in error["message"] and events[-1]["type"] == "done"
