"""The organisation's tool-result guards for agents that are not LangGraph's (services/org_guards.py, AIQ-02b).

Every framework's agents get their tools from the server: the OpenAI Agents SDK in this process, the others (CrewAI,
Google ADK, Pydantic AI, Agno, the Microsoft Agent Framework, Strands, LlamaIndex, Mastra) from their worker, which
asks the server to run each call, and agents designed for another framework inside a LangGraph flow the same way. So
one check where the server hands the answer back covers them all. LangGraph's own agents have a middleware instead
(`tool_guard_middleware`), which also sees the tools a middleware adds.

An adapter that runs tools must hand their answers through `checked` (tests/test_tool_guards.py holds them to it).
"""

from __future__ import annotations

from typing import Any


def withheld(guard: str) -> str:
    """What the agent reads instead of an answer a guard blocked."""
    return f"[withheld: this tool's answer broke your organisation's safety rule '{guard}']"


async def checked(resources: Any, content: Any) -> Any:
    """What a tool answered (its errors too) as the agent may read it: through the run's tool-result guards, which the
    server's resources carry (`guards`); unchanged outside the server and for a run no guard covers."""
    guards = getattr(resources, "guards", None)
    if guards is None or not hasattr(guards, "tool_result"):
        return content
    out, blocked = await guards.tool_result(content)
    return withheld(blocked) if blocked else out
