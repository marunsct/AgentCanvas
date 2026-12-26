"""What a template is made of, before anyone creates a workflow from it: its steps in flow order and what it needs —
models, tools and app connectors, knowledge or memory, people who approve, secrets, and for a template that acts
(sends an e-mail, posts a message, calls a web service, adds a row, works in a business app) what it does, the
connections and business apps it needs set up first, and anything else its gallery metadata says (`needs`)."""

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
# what a step that acts does, in the gallery's words, and the connection it may name
DOES = {
    "action.email": "sends an e-mail",
    "action.message": "posts a message",
    "action.http": "calls a web service",
    "action.add_row": "adds a row",
}
CONNECTION_WORDS = {
    "action.email": "an e-mail (SMTP) connection",
    "action.message": "a Slack, Teams or webhook connection",
    "action.http": "a web API sign-in",
    "action.add_row": "a webhook connection",
}
SERVER_MAIL = "e-mail: the server's mail server (an operator sets it up), or an e-mail connection you pick on the step"


class TemplateStep(BaseModel):
    name: str
    block: str = Field(description="what kind of block it is, e.g. 'Ask AI'")
    pauses: bool = Field(default=False, description="it pauses for a person: an approval, a question, a tool")


class TemplateNeeds(BaseModel):
    models: list[str] = Field(default_factory=list, description="the chat models it comes with (provider:model)")
    tools: list[str] = Field(default_factory=list, description="tools its agents may call")
    connectors: list[str] = Field(default_factory=list, description="app connectors (MCP servers) it connects to")
    knowledge: list[str] = Field(default_factory=list, description="'a knowledge base', 'memory'")
    knowledge_bases: list[str] = Field(
        default_factory=list, description="the knowledge bases it searches, by name: a run fails until the project has them"
    )
    approvals: int = Field(default=0, description="steps that pause for a person: approvals, questions, tools")
    secrets: list[str] = Field(default_factory=list, description="project secrets it reads")
    actions: list[str] = Field(
        default_factory=list,
        description="what its steps that act do, e.g. 'sends an e-mail (after a person approves)'; dry runs "
        "and saved tests only preview them",
    )
    connections: list[str] = Field(
        default_factory=list,
        description="connections to add in Settings > Mailboxes and webhooks first, e.g. "
        "\"'Team channel': a Slack, Teams or webhook connection\"",
    )
    apps: list[str] = Field(
        default_factory=list, description="business apps to switch on and connect (Settings > Connectors)"
    )
    setup: list[str] = Field(default_factory=list, description="anything else to set up, from the gallery metadata")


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


def _ungated(doc: dict[str, Any]) -> set[str]:
    """Top-level steps a run can reach from Start without passing a step that asks a person."""
    nodes = {n["id"]: n for n in doc.get("nodes") or [] if isinstance(n, dict) and "id" in n}
    nexts: dict[str, list[str]] = {}
    for e in doc.get("edges") or []:
        if isinstance(e, dict) and e.get("kind", "flow") == "flow":
            src, dst = (e.get("source") or {}).get("node"), (e.get("target") or {}).get("node")
            if src and dst:
                nexts.setdefault(src, []).append(dst)
    seen: set[str] = set()
    queue = deque(["START"])
    while queue:
        for nxt in nexts.get(queue.popleft(), []):
            if nxt in seen:
                continue
            seen.add(nxt)
            if nxt in nodes and not _asks_a_person(nodes[nxt]):
                queue.append(nxt)
    return seen


def _acting(doc: dict[str, Any], out: TemplateNeeds) -> None:
    """What the template's steps that act do, and the connections and business apps they need."""
    from agentcanvas.connectors import blocks

    ungated = _ungated(doc)
    does: dict[str, None] = {}
    connections: dict[str, None] = {}
    apps: dict[str, None] = {}
    for n in doc.get("nodes") or []:
        if not isinstance(n, dict) or n.get("disabled"):
            continue
        t, cfg = str(n.get("type") or ""), n["config"] if isinstance(n.get("config"), dict) else {}
        after = "" if n.get("id") in ungated else " (after a person approves)"
        if t in DOES:
            table = str(cfg.get("table") or "").strip()
            what = f"adds a row to the table '{table}'" if t == "action.add_row" and table else DOES[t]
            does[what + after] = None
            name = str(cfg.get("connection") or "").strip()
            if name:
                connections[f"'{name}': {CONNECTION_WORDS[t]}"] = None
            elif t == "action.email":
                connections[SERVER_MAIL] = None
        elif t == blocks.STEP and cfg.get("connector"):
            m = blocks.manifest_of(cfg["connector"])  # None: a connector this organisation does not have, by its id
            action = m.action(str(cfg.get("action"))) if m else None
            title = action.title if action else str(cfg.get("action") or "an action")
            does[f"{m.title if m else cfg['connector']}: {title.lower()}{after}"] = None
    for d in _walk({k: v for k, v in doc.items() if k != "metadata"}):
        if d.get("type") in blocks.TYPES and (connector := (d.get("config") or {}).get("connector")):
            m = blocks.manifest_of(connector)
            apps[m.title if m else str(connector)] = None
    out.actions, out.connections, out.apps = list(does), list(connections), list(apps)


def needs(doc: dict[str, Any]) -> TemplateNeeds:
    out = TemplateNeeds()
    models: dict[str, None] = {}
    tools: dict[str, None] = {}
    connectors: dict[str, None] = {}
    knowledge: dict[str, None] = {}
    bases: dict[str, None] = {}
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
            if isinstance(kb := cfg.get("knowledge_base"), str) and kb and "{" not in kb:
                bases[kb] = None
        elif t.startswith(MEMORY_PREFIX):
            knowledge["memory"] = None
        if _asks_a_person(d):
            out.approvals += 1
    out.models, out.tools, out.connectors = list(models), list(tools), list(connectors)
    out.knowledge, out.knowledge_bases, out.secrets = list(knowledge), list(bases), list(secrets)
    _acting(doc, out)
    said = ((doc.get("metadata") or {}).get("gallery") or {}).get("needs")
    out.setup = [str(x) for x in said if isinstance(x, str) and x.strip()] if isinstance(said, list) else []
    return out
