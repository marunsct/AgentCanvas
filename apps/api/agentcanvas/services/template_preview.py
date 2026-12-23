"""What a template is made of, before anyone creates a workflow from it: its steps in flow order and what it needs —
models, tools and app connectors, knowledge or memory, people who approve, and secrets."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from typing import Any

from pydantic import BaseModel, Field

from agentcanvas.registry import default_registry

MAX_STEPS = 30  # a preview, not the canvas
KNOWLEDGE = {"knowledge.search": "a knowledge base"}
MEMORY_PREFIX = ("core.memory_", "tool.memory")
TOOL_PREFIX = ("tool.",)
ASKS_A_PERSON = {"core.approval", "core.human_input"}  # steps that always pause; an agent pauses for `approve_tools`


class TemplateStep(BaseModel):
    name: str
    block: str = Field(description="what kind of block it is, e.g. 'Ask AI'")
    pauses: bool = Field(default=False, description="it pauses for a person: an approval, a question, a tool")


class TemplateNeeds(BaseModel):
    models: list[str] = Field(default_factory=list, description="the chat models it comes with (provider:model)")
    tools: list[str] = Field(default_factory=list, description="tools its agents may call")
    connectors: list[str] = Field(default_factory=list, description="app connectors (MCP servers) it connects to")
    knowledge: list[str] = Field(default_factory=list, description="'a knowledge base', 'memory'")
    approvals: int = Field(default=0, description="steps that pause for a person: approvals, questions, tools")
    secrets: list[str] = Field(default_factory=list, description="project secrets it reads")


def _walk(doc: Any) -> Iterator[dict[str, Any]]:
    """Every dict in a document (subgraphs included)."""
    if isinstance(doc, dict):
        yield doc
        for v in doc.values():
            yield from _walk(v)
    elif isinstance(doc, list):
        for v in doc:
            yield from _walk(v)


def _label(block_type: str) -> str:
    m = default_registry().get(block_type)
    return m.label if m else block_type


def _asks_a_person(block: dict[str, Any]) -> bool:
    cfg: dict[str, Any] = block["config"] if isinstance(block.get("config"), dict) else {}
    return block.get("type") in ASKS_A_PERSON or bool(cfg.get("approve_tools"))


def steps(doc: dict[str, Any]) -> list[TemplateStep]:
    """The top-level steps in the order a run meets them (breadth first from Start), then any not reachable."""
    nodes = {n["id"]: n for n in doc.get("nodes") or [] if isinstance(n, dict) and "id" in n}
    nexts: dict[str, list[str]] = {}
    for e in doc.get("edges") or []:
        if isinstance(e, dict) and e.get("kind", "flow") == "flow":
            src, dst = (e.get("source") or {}).get("node"), (e.get("target") or {}).get("node")
            if src and dst:
                nexts.setdefault(src, []).append(dst)
    order: list[str] = []
    seen = {"START"}
    queue = deque(["START"])
    while queue:
        for nxt in nexts.get(queue.popleft(), []):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
                if nxt in nodes:
                    order.append(nxt)
    order += [i for i in nodes if i not in seen]
    out = []
    for i in order[:MAX_STEPS]:
        n = nodes[i]
        m = default_registry().get(n.get("type", ""))
        out.append(TemplateStep(
            name=str(n.get("name") or i).replace("_", " "), block=m.label if m else str(n.get("type")),
            pauses=_asks_a_person(n),
        ))  # fmt: skip
    return out


def needs(doc: dict[str, Any]) -> TemplateNeeds:
    out = TemplateNeeds()
    models: dict[str, None] = {}
    tools: dict[str, None] = {}
    connectors: dict[str, None] = {}
    knowledge: dict[str, None] = {}
    secrets: dict[str, None] = {}
    for d in _walk({k: v for k, v in doc.items() if k != "metadata"}):  # the kit's files are not the workflow
        if isinstance(d.get("$secret"), str):
            secrets[d["$secret"]] = None
        t = d.get("type")
        if not isinstance(t, str) or "id" not in d:
            continue
        cfg: dict[str, Any] = d["config"] if isinstance(d.get("config"), dict) else {}
        if t == "model.chat" and isinstance(cfg.get("model"), str):
            models[cfg["model"]] = None
        elif t == "mcp.server":
            connectors[str(d.get("name") or d["id"]).replace("_", " ")] = None
        elif t.startswith(TOOL_PREFIX) and not t.startswith(MEMORY_PREFIX):
            tools[str(d.get("name") or _label(t)).replace("_", " ")] = None
        if t in KNOWLEDGE:
            knowledge[KNOWLEDGE[t]] = None
        elif t.startswith(MEMORY_PREFIX):
            knowledge["memory"] = None
        if _asks_a_person(d):
            out.approvals += 1
    out.models, out.tools, out.connectors = list(models), list(tools), list(connectors)
    out.knowledge, out.secrets = list(knowledge), list(secrets)
    return out
