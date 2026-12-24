"""The organisation's tool-result guards for agents that are not LangGraph's (services/org_guards.py, AIQ-02b).

Every framework's agents get their tools from the server: the OpenAI Agents SDK in this process, the others (CrewAI,
Google ADK, Pydantic AI, Agno, the Microsoft Agent Framework, Strands, LlamaIndex, Mastra) from their worker, which
asks the server to run each call, and agents designed for another framework inside a LangGraph flow the same way. So
one check where the server hands the answer back covers them all. LangGraph's own agents have a middleware instead
(`tool_guard_middleware`), which also sees the tools a middleware adds.

The steps of a flow that bring something in from outside go through the same guards, each once, where the answer comes
in (`from_step`): a business app's step, an MCP server's, a remote agent's (A2A), an agent in workspace code, and a web
request's answer (`services/actions.py` `received`, in every framework). Script steps and custom blocks do not: they
are the project's own code, which may return anything it works out.

An adapter that runs tools must hand their answers through `checked` (tests/test_tool_guards.py holds them to it).
"""

from __future__ import annotations

from typing import Any


def withheld(guard: str) -> str:
    """What the agent reads instead of an answer a guard blocked."""
    return f"[withheld: this tool's answer broke your organisation's safety rule '{guard}']"


def withheld_step(guard: str) -> str:
    """What a flow step's field holds instead of an answer a guard blocked."""
    return f"[withheld: this step's answer broke your organisation's safety rule '{guard}']"


async def _through(resources: Any, content: Any) -> tuple[Any, str | None]:
    guards = getattr(resources, "guards", None)
    if guards is None or not hasattr(guards, "tool_result"):
        return content, None
    return await guards.tool_result(content)


async def from_step(resources: Any, content: Any) -> Any:
    """What a flow step brought in from outside as the flow may read it; a list of messages is checked one by one."""
    if isinstance(content, list) and content and all(hasattr(m, "model_copy") for m in content):
        return [await from_step(resources, m) for m in content]
    if not isinstance(content, list) and hasattr(content, "model_copy") and hasattr(content, "content"):  # a message
        said = await from_step(resources, content.content)
        return content if said is content.content else content.model_copy(update={"content": said})
    out, blocked = await _through(resources, content)
    return withheld_step(blocked) if blocked else out


async def checked(resources: Any, content: Any) -> Any:
    """What a tool answered (its errors too) as the agent may read it: through the run's tool-result guards, which the
    server's resources carry (`guards`); unchanged outside the server and for a run no guard covers."""
    out, blocked = await _through(resources, content)
    return withheld(blocked) if blocked else out
