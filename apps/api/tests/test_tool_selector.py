"""Pick tools first (`mw.tool_selector`) works with every model that can call tools: many local servers refuse a typed
answer (`response_format`), and the agent's step must not fail over a choice that only saves tokens."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

from agentcanvas.adapters.langchain.nodes import middleware


@tool
def company_profile(domain: str) -> str:
    """Look a company up."""
    return "Northwind, 120 people"


@tool
def company_news(domain: str) -> str:
    """Recent news about a company."""
    return "Northwind opened a depot"


@tool
def past_contacts(domain: str) -> str:
    """Earlier contact with a company."""
    return "none"


def _server(chosen: Any, asked: list[dict[str, Any]], *, typed: bool = False) -> httpx.MockTransport:
    """An OpenAI-compatible server that calls tools; it refuses `response_format` unless `typed`."""

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        asked.append(body)
        if body.get("response_format") and not typed:
            return httpx.Response(400, json={"error": {"message": "only text output is supported", "code": 400}})
        names = [t["function"]["name"] for t in body.get("tools") or []]
        message: dict[str, Any] = {"role": "assistant", "content": "Hello Northwind"}
        if body.get("response_format"):
            message["content"] = json.dumps({"tools": chosen})
        elif "ToolSelectionResponse" in names:
            call = {"name": "ToolSelectionResponse", "arguments": json.dumps({"tools": chosen})}
            message = {"role": "assistant", "content": None}
            message["tool_calls"] = [{"id": "c1", "type": "function", "function": call}]
        return httpx.Response(
            200, json={"id": "1", "object": "chat.completion", "created": 1, "model": "m",
                       "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]},
        )  # fmt: skip

    return httpx.MockTransport(answer)


@pytest.mark.parametrize(
    ("chosen", "left"),
    [
        (["company_news"], {"company_profile", "company_news"}),
        (["company_news", "web_search"], {"company_profile", "company_news"}),  # one that does not exist
        ("no idea", {"company_profile", "company_news", "past_contacts"}),  # no choice: the agent keeps them all
        (["web_search"], {"company_profile", "company_news", "past_contacts"}),
    ],
)
@pytest.mark.parametrize("typed", [False, True])
async def test_tools_are_picked_whatever_the_model_server_supports(chosen, left, typed):
    asked: list[dict[str, Any]] = []
    transport = _server(chosen, asked, typed=typed)
    model = ChatOpenAI(
        model="m", api_key="x", base_url="http://model.test/v1", max_retries=0,
        http_async_client=httpx.AsyncClient(transport=transport), http_client=httpx.Client(transport=transport),
    )  # fmt: skip
    pick = middleware("mw.tool_selector", {"max_tools": 1, "always_include": ["company_profile"]})
    agent = create_agent(model, [company_profile, company_news, past_contacts], middleware=[pick])
    question = {"messages": [{"role": "user", "content": "News of northwind.example?"}]}
    for out in (await agent.ainvoke(question), agent.invoke(question)):
        assert out["messages"][-1].content == "Hello Northwind"
        assert {t["function"]["name"] for t in asked[-1]["tools"]} == left
