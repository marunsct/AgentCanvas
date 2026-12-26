"""Translate LangGraph v2 stream parts into canonical run events (AG-UI based, spec doc 12 §C.3).

The UI only understands these events, never raw LangGraph output (ADR 0008). Adding another
framework (or LangGraph's v3 event streaming, review V-04) means writing another translator.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langgraph.errors import GraphBubbleUp

from agentcanvas.ir.models import Workflow
from agentcanvas.registry import token_counts


def node_index(wf: Workflow) -> dict[str, str]:
    """LangGraph node name -> canvas node id."""
    return {n.name: n.id for n in wf.nodes}


def nested_index(wf: Workflow, path: tuple[str, ...] = ()) -> dict[tuple[str, ...], dict[str, str]]:
    """Subgraph path (outer node names) -> {inner node name: canvas node id}, for nested activity on the canvas."""
    out: dict[tuple[str, ...], dict[str, str]] = {}
    for n in wf.nodes:
        if n.type == "core.subgraph":
            try:
                inner = wf.subworkflow(n)
            except Exception:  # noqa: BLE001 - invalid subgraphs never run (E018)
                continue
            out[(*path, n.name)] = node_index(inner)
            out |= nested_index(inner, (*path, n.name))
    return out


def jsonable(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if hasattr(v, "model_dump"):
        return jsonable(v.model_dump(exclude_none=True))
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)


def translate(
    part: Any, names: dict[str, str], nested: dict[tuple[str, ...], dict[str, str]] | None = None
) -> Iterator[dict[str, Any]]:
    kind, ns, data = part["type"], part["ns"], part["data"]
    top_level = len(ns) == 0
    path = tuple(seg.split(":")[0] for seg in ns)
    if kind == "tasks" and not top_level and nested and path in nested:
        names = nested[path]  # a step inside a subgraph: report it for the inner node (drill-in view)
        top_level = True
    if kind == "tasks" and top_level:
        node_id = names.get(data["name"])
        if node_id is None:
            return
        if "input" in data:
            yield {"type": "STEP_STARTED", "stepName": data["name"], "canvas_node_id": node_id, "task_id": data["id"]}
        else:
            error = data.get("error")
            status = "error" if error else ("interrupted" if data.get("interrupts") else "ok")
            ev = {
                "type": "STEP_FINISHED",
                "stepName": data["name"],
                "canvas_node_id": node_id,
                "status": status,
                "task_id": data["id"],
            }
            if error:
                ev["error"] = str(error)
            yield ev
    elif kind == "updates" and top_level:
        if "__interrupt__" in data:
            return  # interrupts are reported once, with their node, in RUN_FINISHED / CUSTOM ac.interrupt
        for node_name, update in data.items():
            if isinstance(update, dict) and update:
                yield {"type": "STATE_DELTA", "canvas_node_id": names.get(node_name), "delta": jsonable(update)}
    elif kind == "messages":
        chunk, meta = data
        if getattr(chunk, "type", "") not in ("ai", "AIMessageChunk"):
            return
        text = getattr(chunk, "content", "")
        parent = ns[0].split(":")[0] if ns else meta.get("langgraph_node")
        agent = _agent(meta) if ns else None  # which agent wrote it: a Planning Agent's helper, for the trajectory
        if thought := _reasoning(chunk):  # the model's thinking, as it streams (AG-UI REASONING events)
            value = {"delta": thought, **({"agent": agent} if agent else {})}
            yield {"type": "CUSTOM", "name": "ac.reasoning", "canvas_node_id": names.get(parent), "value": value}
        if text and isinstance(text, str):
            ev = {"type": "TEXT_MESSAGE_CONTENT", "canvas_node_id": names.get(parent), "delta": text}
            if agent:
                ev["agent"] = agent
            if message := getattr(chunk, "id", None):  # parallel branches write under one step: tell them apart
                ev["message_id"] = str(message)
            yield ev
    elif kind == "custom":
        if isinstance(data, dict) and "ac_dry_run" in data:  # a stubbed tool recorded a call (FR-X-02)
            yield {"type": "CUSTOM", "name": "ac.dry_run", "value": jsonable(data["ac_dry_run"])}
        elif isinstance(data, dict) and "ac_action" in data:  # a step that acts sent, or would send (HELP-1a)
            value = jsonable(data["ac_action"])
            yield {"type": "CUSTOM", "name": "ac.action", "canvas_node_id": value.get("canvas_node_id"),
                   "value": value}  # fmt: skip
        elif isinstance(data, dict) and "ac_guard" in data:  # a safety check decided (AIQ-02): never the text
            value = jsonable(data["ac_guard"])
            yield {"type": "CUSTOM", "name": "ac.guard", "canvas_node_id": names.get(str(value.get("node", ""))),
                   "value": value}  # fmt: skip
        elif isinstance(data, dict) and "ac_agent" in data:  # a wrapped or remote agent answered (S16)
            node = names.get(ns[0].split(":")[0]) if ns else names.get(str(data["ac_agent"].get("node", "")))
            yield {"type": "CUSTOM", "name": "ac.agent", "canvas_node_id": node, "value": jsonable(data["ac_agent"])}
        elif isinstance(data, dict) and str(data.get("type", "")).startswith("rubric_evaluation_"):  # FR-EVAL-08
            parent = ns[0].split(":")[0] if ns else None
            value = {k: v for k, v in data.items() if k != "type"}
            value["phase"] = "start" if data["type"].endswith("_start") else "end"
            yield {"type": "CUSTOM", "name": "ac.rubric", "canvas_node_id": names.get(parent or ""),
                   "value": jsonable(value)}  # fmt: skip
        else:
            yield {"type": "CUSTOM", "name": "ac.custom", "value": jsonable(data)}


def _reasoning(chunk: Any) -> str:
    """The thinking text in a streamed model chunk: Anthropic `thinking` and standard `reasoning` content blocks, or
    `reasoning_content` (DeepSeek, xAI, OpenAI-compatible servers)."""
    out: list[str] = []
    content = getattr(chunk, "content", None)
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "thinking" and isinstance(block.get("thinking"), str):
            out.append(block["thinking"])
        elif block.get("type") == "reasoning":
            if isinstance(block.get("reasoning"), str):
                out.append(block["reasoning"])
            for part in block.get("summary") or []:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    out.append(part["text"])
    extra = (getattr(chunk, "additional_kwargs", None) or {}).get("reasoning_content")
    if isinstance(extra, str):
        out.append(extra)
    return "".join(out)


def _agent(metadata: Any) -> str | None:
    """The agent a nested call belongs to (LangChain's `lc_agent_name`: an agent's own name, or the name of the
    helper a Planning Agent handed a task to), for the trajectory view (G-10)."""
    name = metadata.get("lc_agent_name") if isinstance(metadata, dict) else None
    return str(name) if name else None


class UsageTracker(BaseCallbackHandler):
    """Collects token usage per model call and attributes it to the top-level canvas node (M4-T11).

    Nested calls (an agent's model inside its subgraph, a Deep Agent's subagent) count for the node on the
    canvas: the first segment of the checkpoint namespace. Pricing happens in the framework-neutral runner.
    """

    run_inline = True  # plain list appends; no executor hop

    def __init__(self, names: dict[str, str]):
        self.names = names
        self._calls: dict[UUID, tuple[str | None, str | None, str | None]] = {}  # node, model, agent
        self._started: dict[UUID, float] = {}  # when each call began: its usage record says how long it took
        self._resources: dict[UUID, str] = {}
        self._gateways: set[UUID] = set()  # model gateway runs (S26)
        self._records: list[dict[str, Any]] = []
        self._replies: list[dict[str, Any]] = []  # FR-X-13: what each model resource answered, in order
        self._tool_calls: dict[UUID, dict[str, Any]] = {}
        self._tool_io: list[dict[str, Any]] = []  # FR-X-13: what each tool resource was asked and answered

    def on_chat_model_start(self, serialized: Any, messages: Any, *, run_id: UUID, **kw: Any) -> None:
        md = kw.get("metadata") or {}
        ns = str(md.get("checkpoint_ns") or md.get("langgraph_checkpoint_ns") or "")
        node = ns.split("|")[0].split(":")[0] or md.get("langgraph_node")
        model = md.get("ac_model") or (
            f"{md['ls_provider']}:{md['ls_model_name']}" if md.get("ls_provider") and md.get("ls_model_name") else None
        )
        self._calls[run_id] = (self.names.get(str(node)), model, _agent(md))
        self._started[run_id] = time.perf_counter()
        if md.get("ac_gateway"):  # S26: its inner calls report the usage, of the model that answered
            self._gateways.add(run_id)
        if md.get("ac_resource"):
            self._resources[run_id] = str(md["ac_resource"])

    def on_llm_end(self, response: Any, *, run_id: UUID, **kw: Any) -> None:
        node_id, model, agent = self._calls.pop(run_id, (None, None, None))
        began = self._started.pop(run_id, None)
        resource = self._resources.pop(run_id, None)
        message = next((getattr(g, "message", None) for gens in response.generations for g in gens), None)
        if resource and message is not None:
            content = message.content if isinstance(message.content, str) else str(message.content)
            calls = [{"name": c["name"], "args": c.get("args", {})} for c in getattr(message, "tool_calls", []) or []]
            reply = {"content": content, "tool_calls": calls} if calls else content
            self._replies.append(
                {"resource": resource, "canvas_node_id": node_id, "reply": reply, **({"agent": agent} if agent else {})}
            )
        if run_id in self._gateways:
            self._gateways.discard(run_id)
            note = (getattr(message, "response_metadata", None) or {}).get("ac_gateway") or {}
            if note.get("cached") or note.get("failed"):  # what the gateway did, as a usage record without tokens
                self._records.append(
                    {"canvas_node_id": node_id, "model": note.get("model") or model, "input_tokens": 0,
                     "output_tokens": 0, "cached": bool(note.get("cached")), "failed": note.get("failed") or []}
                )  # fmt: skip
            return
        counts = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0}
        for gens in response.generations:
            for g in gens:
                for k, n in token_counts(getattr(getattr(g, "message", None), "usage_metadata", None)).items():
                    counts[k] += n
        if not (counts["input_tokens"] or counts["output_tokens"]):
            legacy = (response.llm_output or {}).get("token_usage") or {}
            counts["input_tokens"] = int(legacy.get("prompt_tokens") or 0)
            counts["output_tokens"] = int(legacy.get("completion_tokens") or 0)
        if counts["input_tokens"] or counts["output_tokens"]:
            cached = {k: v for k, v in counts.items() if k.startswith("cache_") and v}  # priced apart (prompt cache)
            took = {"latency_ms": round((time.perf_counter() - began) * 1000)} if began is not None else {}
            self._records.append({"canvas_node_id": node_id, "model": model, "input_tokens": counts["input_tokens"],
                                  "output_tokens": counts["output_tokens"], **cached, **took})  # fmt: skip

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kw: Any) -> None:
        self._calls.pop(run_id, None)
        self._started.pop(run_id, None)
        self._gateways.discard(run_id)
        self._resources.pop(run_id, None)

    def on_tool_start(self, serialized: Any, input_str: str, *, run_id: UUID, **kw: Any) -> None:
        md = kw.get("metadata") or {}
        resource = md.get("ac_resource")
        if not resource:  # only tool resources (built by `Resources.tool`) are recorded
            return
        inputs = kw.get("inputs")
        ns = str(md.get("checkpoint_ns") or md.get("langgraph_checkpoint_ns") or "")
        node = self.names.get(ns.split("|")[0].split(":")[0] or str(md.get("langgraph_node") or ""))
        self._tool_calls[run_id] = {
            "resource": str(resource),
            **({"canvas_node_id": node} if node else {}),
            "tool": (serialized or {}).get("name") or kw.get("name"),
            "args": jsonable(inputs if isinstance(inputs, dict) else {"input": input_str}),
            **({"agent": agent} if (agent := _agent(md)) else {}),
        }

    def on_tool_end(self, output: Any, *, run_id: UUID, **kw: Any) -> None:
        if call := self._tool_calls.pop(run_id, None):
            self._tool_io.append({**call, "output": jsonable(getattr(output, "content", output))})

    def on_tool_error(self, error: BaseException, *, run_id: UUID, **kw: Any) -> None:
        call = self._tool_calls.pop(run_id, None)
        if call and not isinstance(error, GraphBubbleUp):  # an interrupt is not the tool's answer
            self._tool_io.append({**call, "error": f"{type(error).__name__}: {error}"})

    def drain(self) -> list[dict[str, Any]]:
        out, self._records = self._records, []
        return out

    def records(self) -> Iterator[dict[str, Any]]:
        """The usage records one at a time, each removed as it is handed out: if the reader stops early (a budget
        reached at the first one), the rest stay here for `drain`."""
        while self._records:
            yield self._records.pop(0)

    def drain_replies(self) -> list[dict[str, Any]]:
        out, self._replies = self._replies, []
        return out

    def drain_tool_io(self) -> list[dict[str, Any]]:
        out, self._tool_io = self._tool_io, []
        return out


def write_custom(payload: dict[str, Any]) -> bool:
    """Write `payload` to the graph run's custom stream (the canvas shows it); False outside a graph run. The
    framework-neutral core calls this instead of importing LangGraph itself (ADR 0011)."""
    from langgraph.config import get_stream_writer

    try:
        writer = get_stream_writer()
    except Exception:  # noqa: BLE001 - outside a graph run
        return False
    try:
        writer(payload)
    except Exception:  # noqa: BLE001
        return False
    return True
