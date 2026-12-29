"""A question an MCP server asks in the middle of a tool call (an elicitation), as the pause every AgentCanvas page and
channel knows: a form (kind "input" with a `response_schema`), or for an address to visit an approval.

LangChain pauses with a payload of its own and wants the answer in one, which a person in the Inbox cannot give. Its
`interrupt` is replaced by `ask_person`, which asks each question of the round on its own and builds that answer."""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from jsonschema import Draft202012Validator
from langgraph.types import interrupt

from agentcanvas.adapters.langchain.nodes import from_text

DECLINED = {"action": "decline"}
YES = ("yes", "y", "approve", "approved", "ok", "okay", "true")
# How the current tool call pauses, when it is not a step or agent of LangGraph's own that makes it: an agent designed
# for another framework runs again from its start (`interop.designed_agent_node`).
PAUSE: ContextVar[Callable[[dict[str, Any]], Any] | None] = ContextVar("agentcanvas_mcp_pause", default=None)


def install() -> None:
    from langchain.mcp import elicitation

    elicitation.interrupt = ask_person  # type: ignore[assignment]


def ask_person(asked: Any) -> dict[str, Any]:
    return {"responses": {q["key"]: _one(str(asked.get("tool_name") or ""), q) for q in asked["requests"]}}


def _one(tool: str, question: dict[str, Any]) -> dict[str, Any]:
    pause = PAUSE.get() or interrupt
    if question.get("mode") == "url":
        said = pause({"kind": "approval", "value": {"question": question["message"], "address": question["url"],
                                                    "asked_by": tool}})  # fmt: skip
        said = said.get("approved") if isinstance(said, dict) else said
        yes = said.strip().lower() in YES if isinstance(said, str) else bool(said)
        return {"action": "accept"} if yes else dict(DECLINED)
    schema = question.get("requested_schema") or {"type": "object", "properties": {}}
    request: dict[str, Any] = {"kind": "input", "prompt": question["message"], "asked_by": tool,
                               "response_schema": schema, "can_decline": True}  # fmt: skip
    validator = Draft202012Validator(schema)
    while True:
        said = pause(request)
        if isinstance(said, dict) and said.get("action") in ("decline", "cancel") and set(said) == {"action"}:
            if "action" not in (schema.get("properties") or {}):
                return dict(said)
        content = _fields(schema, said)
        problems = sorted(validator.iter_errors(content), key=str)
        if not problems:
            return {"action": "accept", "content": content}
        request = {**request, "error": problems[0].message}


def _fields(schema: dict[str, Any], said: Any) -> Any:
    """The answer as the form's fields: plain words (a chat or an e-mail reply) answer a form of one field."""
    props = schema.get("properties") or {}
    if isinstance(said, dict) or len(props) != 1:
        return said
    [(name, prop)] = props.items()
    return {name: from_text(prop, said) if isinstance(said, str) else said}
