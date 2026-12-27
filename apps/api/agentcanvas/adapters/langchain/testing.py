"""Fake models for tests and the key-less dev server.

Two gotchas with LangChain's fake chat models (verified with langchain-core 1.6):
1. they do not implement bind_tools() -> agents fail with NotImplementedError;
2. when a run streams tokens (stream_mode="messages") a reply that only contains
   tool calls yields no chunks -> "ValueError: No generations found in stream".
ToolFakeModel fixes (1); scripted() sets disable_streaming=True to fix (2).

`DemoChatModel` is *stateless* (unlike scripted fakes, FAQ P-03), so the dev server can use one
instance for every thread: it answers from simple prompt rules and calls the first bound tool once.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field

from agentcanvas.adapters.langchain.nodes import Resources, tag_model


class ToolFakeModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):  # tools are ignored: replies are scripted
        return self


def scripted(*replies: AIMessage | str) -> ToolFakeModel:
    msgs = [r if isinstance(r, AIMessage) else AIMessage(content=r) for r in replies]
    return ToolFakeModel(messages=iter(msgs), disable_streaming=True)


def tool_call(name: str, args: dict, call_id: str = "call_1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


class MockChatModel(BaseChatModel):
    """Scripted replies for debug "mock mode" (M4-T9), stateless: the n-th AI turn of the conversation gets
    reply n (the last one repeats), so resumes and later chat turns continue the script instead of restarting it."""

    replies: list[AIMessage]

    @property
    def _llm_type(self) -> str:
        return "agentcanvas-mock"

    def __init__(self, **kwargs: Any):
        super().__init__(**{"disable_streaming": True, **kwargs})

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> MockChatModel:  # type: ignore[override]
        return self

    def _generate(
        self, messages: list[BaseMessage], stop: list[str] | None = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        turn = sum(1 for m in messages if m.type == "ai")
        reply = self.replies[min(turn, len(self.replies) - 1)]
        return ChatResult(generations=[ChatGeneration(message=reply.model_copy())])


RULES: list[tuple[str, str]] = [
    ("'high' or 'low'", "low"),
    ("one word and nothing else: high or low", "low"),
    ("question, complaint or other", "question"),
]


class DemoChatModel(BaseChatModel):
    """Deterministic, stateless stand-in for a real model (no API key needed)."""

    tool_specs: list[dict[str, Any]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "agentcanvas-demo"

    def __init__(self, **kwargs: Any):
        super().__init__(**{"disable_streaming": True, **kwargs})

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> DemoChatModel:  # type: ignore[override]
        specs = [convert_to_openai_tool(t)["function"] for t in tools]
        return DemoChatModel(tool_specs=specs, metadata=self.metadata)

    def _generate(
        self, messages: list[BaseMessage], stop: list[str] | None = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        reply = _with_usage(self._reply(messages), messages)
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def _reply(self, messages: list[BaseMessage]) -> AIMessage:
        if self.tool_specs and not any(isinstance(m, ToolMessage) for m in messages):
            # a Deep Agent offers file tools: saving a note shows its long-term /memories/ folder at work
            spec = next((t for t in self.tool_specs if t["name"] == "write_file"), self.tool_specs[0])
            props = spec.get("parameters", {}).get("properties", {})
            asked = _last_human(messages)
            args = {k: _demo_value(v, k, asked) for k, v in props.items()}
            return AIMessage(content="", tool_calls=[{"name": spec["name"], "args": args, "id": "demo_call_1"}])
        if any(isinstance(m, ToolMessage) for m in messages):
            return AIMessage(content="Done — the tool call finished (demo model).")
        text = str(messages[-1].content) if messages else ""
        for needle, answer in RULES:
            if needle in text:
                return AIMessage(content=answer)
        return AIMessage(content=f"Demo reply (no model key configured): {text[:120]}")


_DEMO_GREETER = [
    {"op": "SetChannels", "channels": [{"name": "who", "io": "in"}, {"name": "greeting", "io": "out"}]},
    {"op": "AddResource", "resource": {"id": "r_demo_model", "type": "model.chat", "name": "demo_model",
                                       "config": {"model": "anthropic:claude-haiku-4-5"}}},
    {"op": "AddNode", "node": {"id": "n_greet", "type": "core.llm", "name": "greet", "label": "Greet",
                               "config": {"prompt": "Greet {{ state.who }} warmly.", "output": "greeting"}}},
    {"op": "Connect", "edge": {"id": "e_start_greet", "kind": "flow", "source": {"node": "START"},
                               "target": {"node": "n_greet"}}},
    {"op": "Connect", "edge": {"id": "e_greet_end", "kind": "flow", "source": {"node": "n_greet"},
                               "target": {"node": "END"}}},
    {"op": "Connect", "edge": {"id": "w_demo_model_greet", "kind": "wiring", "source": {"node": "r_demo_model"},
                               "target": {"node": "n_greet", "port": "model"}}},
]  # fmt: skip


class DemoCopilotModel(BaseChatModel):
    """The key-less dev server's Copilot: asked to build, it proposes a one-step greeter; otherwise it explains."""

    tool_names: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "agentcanvas-demo-copilot"

    def __init__(self, **kwargs: Any):
        super().__init__(**{"disable_streaming": True, **kwargs})

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> DemoCopilotModel:  # type: ignore[override]
        return DemoCopilotModel(tool_names=[_tool_name(t) for t in tools])

    def _generate(
        self, messages: list[BaseMessage], stop: list[str] | None = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        last = max((i for i, m in enumerate(messages) if m.type == "human"), default=-1)
        system = next((str(m.content) for m in messages if m.type == "system"), "")
        if "write Python code for AgentCanvas" in system:  # code help in the Workspace editor (S17)
            reply = AIMessage(content=_demo_code_help(_last_human(messages)))
        elif any(isinstance(m, ToolMessage) and m.tool_call_id == "demo_copilot_file" for m in messages[last + 1 :]):
            reply = AIMessage(content="I wrote scripts/demo_trim.py, which trims the text (demo Copilot).")
        elif any(isinstance(m, ToolMessage) for m in messages[last + 1 :]):
            reply = AIMessage(content="I proposed a Greet step that writes a friendly greeting (demo Copilot).")
        elif "propose_file" in self.tool_names and "script" in _last_human(messages).lower():
            args = {"path": "scripts/demo_trim.py", "content": _DEMO_SCRIPT, "summary": "A script that trims the text"}
            reply = AIMessage(content="Plan: one script file.", tool_calls=[
                {"name": "propose_file", "args": args, "id": "demo_copilot_file"}])  # fmt: skip
        elif "propose_changes" in self.tool_names and "build" in _last_human(messages).lower():
            args = {"summary": "Add a Greet step", "commands": _DEMO_GREETER}
            reply = AIMessage(content="Plan: one Ask AI step.", tool_calls=[
                {"name": "propose_changes", "args": args, "id": "demo_copilot_1"}])  # fmt: skip
        else:
            reply = AIMessage(content="This is the demo Copilot (no model key configured). Ask me to build something.")
        return ChatResult(generations=[ChatGeneration(message=_with_usage(reply, messages))])


_DEMO_SCRIPT = (
    '"""Trim the text (written by the demo Copilot)."""\n\n\n'
    "def run(state: dict) -> dict:\n"
    '    return {"text": str(state.get("text") or "").strip()}\n'
)


def _with_usage(reply: AIMessage, messages: list[BaseMessage]) -> AIMessage:
    """Approximate usage (characters / 4), so the demo shows tokens (and cost) like a real provider would."""
    tokens_in = max(1, sum(len(str(m.content)) for m in messages) // 4)
    tokens_out = max(1, (len(str(reply.content)) + len(str(reply.tool_calls))) // 4)
    total = tokens_in + tokens_out
    reply.usage_metadata = {"input_tokens": tokens_in, "output_tokens": tokens_out, "total_tokens": total}
    return reply


def _demo_code_help(asked: str) -> str:
    """The demo Copilot's code help: explains in one line, or returns the file with a small helper added."""
    current = asked.split("```python\n", 1)[1].split("\n```", 1)[0] if "```python\n" in asked else ""
    if asked.startswith("Explain"):
        return f"This file has {len(current.splitlines())} lines of Python (demo Copilot: no model key configured)."
    helper = (
        'def count_words(text: str) -> int:\n    """How many words the text has (demo Copilot)."""\n'
        "    return len(text.split())\n"
    )
    code = current if asked.startswith("Fix") else f"{current.rstrip()}\n\n\n{helper}"
    return f"I added a small helper (demo Copilot: no model key configured).\n\n```python\n{code.strip()}\n```"


def _tool_name(tool: Any) -> str:
    """A bound tool's name: a tool object (the Deep Agents engine) or an OpenAI-style dict (the loop)."""
    if isinstance(tool, dict):
        return tool["function"]["name"] if "function" in tool else str(tool.get("name", ""))
    return str(getattr(tool, "name", ""))


def _last_human(messages: list[BaseMessage]) -> str:
    return next((str(m.content) for m in reversed(messages) if m.type == "human"), "")


_DEMO_ARGS = {"file_path": "/memories/findings.md"}


def _demo_value(schema: dict[str, Any], name: str = "", asked: str = "") -> Any:
    if name in _DEMO_ARGS:
        return _DEMO_ARGS[name]
    if name == "content":
        return f"Notes (demo model):\n{asked[:500]}"
    if schema.get("enum"):  # a choice: the first one, so typed answers (Strands, LlamaIndex) are valid
        return schema["enum"][0]
    t = schema.get("type", "string")
    if isinstance(t, list):  # a nullable argument, as some frameworks (Strands) send them: ["string", "null"]
        t = next((x for x in t if x != "null"), "string")
    return {"string": "demo", "integer": 1, "number": 1.0, "boolean": True, "array": [], "object": {}}.get(t, "demo")


def demo_answer(schema: dict[str, Any], asked: str = "") -> Any:
    """A value the demo model gives for a typed answer: the first choice of each enum, demo values elsewhere
    (`$ref`, `anyOf` and nullable types as the OpenAI Agents SDK and other frameworks send them)."""
    defs = schema.get("$defs") or schema.get("definitions") or {}

    def value(s: dict[str, Any], name: str = "") -> Any:
        if "$ref" in s:
            s = defs.get(str(s["$ref"]).rsplit("/", 1)[-1], {})
        for key in ("anyOf", "oneOf"):
            if key in s:
                options = [o for o in s[key] if o.get("type") != "null"] or s[key]
                return value(options[0], name)
        if "enum" in s:
            return s["enum"][0]
        t = s.get("type", "string")
        if isinstance(t, list):
            t = next((x for x in t if x != "null"), "string")
        if t == "object":
            return {k: value(v, k) for k, v in (s.get("properties") or {}).items()}
        return _demo_value({**s, "type": t}, name, asked)

    return value(schema)


class DemoResources(Resources):
    """Every chat model resolves to the stateless demo model; tools stay real (workspace code)."""

    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        # one per resource: usage is attributed to the right catalog model, replies to the right resource
        self._demos: dict[str, DemoChatModel] = {}
        self.preview_actions = True  # steps that act say what they would send; nothing leaves a demo

    def model(self, name: str, config: dict[str, Any]) -> BaseChatModel:
        if name in self._overrides:
            return super().model(name, config)
        if name == "copilot":
            return DemoCopilotModel()
        model_id = str(config.get("model", "demo"))
        key = f"{name}:{json.dumps(config, sort_keys=True, default=str)}"
        if key not in self._demos:
            demo = tag_model(DemoChatModel(), model_id)
            self._demos[key] = tag_model(self.gateway(config, demo, lambda _: DemoChatModel()), model_id, name)
        return self._demos[key]
