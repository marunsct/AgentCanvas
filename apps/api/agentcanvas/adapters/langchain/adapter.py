"""The LangChain / LangGraph / Deep Agents framework adapter (adapter #1, spec doc 12)."""

from __future__ import annotations

import asyncio
import contextlib
import copy
import logging
import time
import warnings
from collections import OrderedDict
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from langchain_core.runnables import RunnableConfig
from langgraph._internal._constants import CONFIG_KEY_STRICT_RESUME  # no public name yet (1.2.20)
from langgraph.errors import GraphRecursionError, InvalidUpdateError, UnknownInterruptError
from langgraph.types import Command

from agentcanvas.adapters.langchain import nodes as ac
from agentcanvas.adapters.langchain.actions import PREVIEW_KEY
from agentcanvas.adapters.langchain.codegen import generate
from agentcanvas.adapters.langchain.events import UsageTracker, jsonable, nested_index, node_index, translate
from agentcanvas.adapters.langchain.interpreter import build_from_plan, prepare
from agentcanvas.adapters.langchain.persistence import (
    FIRST_SAVE,
    MemoryEmbedding,
    Persistence,
    announcing,
    copy_thread,
    open_persistence,
)
from agentcanvas.adapters.langchain.plan import lower
from agentcanvas.errors import InvalidInput
from agentcanvas.ir.canonical import ir_hash
from agentcanvas.ir.contract import output_names
from agentcanvas.ir.models import Workflow
from agentcanvas.registry.adapters import all_manifests
from agentcanvas.runtime import masking, previews
from agentcanvas.runtime.tracing import trace_id
from agentcanvas.runtime.types import CheckpointInfo, InterruptInfo, RunSpec, ThreadState, interrupt_kind
from agentcanvas.sdk import _SECRETS
from agentcanvas.services.secrets import hide_values, to_hide
from agentcanvas.settings import get_settings
from agentcanvas.validation.blast import dry_run_tools

STREAM_MODES = ["tasks", "updates", "messages", "custom"]
# langgraph before 1.2.20 skipped node `error_handler`s when streaming "messages"/"custom" or with subgraphs=True
# (FAQ P-15); workflows with error routes streamed without tokens. Fixed upstream: the canary in
# tests/test_upstream_canaries.py now checks it stays fixed.
warnings.filterwarnings("ignore", message=".*langchain.mcp.*beta.*")  # surfaced as I010 diagnostics instead


@dataclass
class _Graph:
    resources: Any  # kept alive: the key has its id
    graph: Any
    plan: Any
    tools: list[object]  # which lists of its MCP servers' tools it was built with (`Resources.mcp_lists`)


class LangChainAdapter:
    id = "langchain"
    manifest = all_manifests()["langchain"]

    def __init__(self, graph_cache_size: int = 128):
        self._p: Persistence | None = None
        self.memory_embedding: MemoryEmbedding | None = (
            None  # set before `persistence`: long-term memory's semantic index
        )
        # (IR, resources, workspace, secrets) -> the graph built from them
        self._graphs: OrderedDict[tuple[str, int, str, str, str], _Graph] = OrderedDict()
        self._cache_size = graph_cache_size
        self._shared = self.new_resources()

    # ------------------------------------------------------------ plumbing ----
    def script(self, resources: Any, import_path: str) -> Any:
        return ac.script_node(import_path=import_path, resources=resources)

    def default_resources(self) -> ac.Resources:
        return self._shared

    def new_resources(self, *, resources_class: Any = None, **kw: Any) -> ac.Resources:
        """A resolver for one project: its workspace (scripts/tools/nodes), secrets and script sandbox."""
        resources = (resources_class or ac.Resources)(**kw)
        resources.public_only = get_settings().edition == "hosted"
        resources.guard_metadata = True  # elsewhere: never a cloud metadata address (M2)
        return resources

    def embedder(self, spec: dict[str, Any], secrets: dict[str, str]) -> Any:
        """A knowledge base's embedding function (S24)."""
        return ac.knowledge_embedder(spec, secrets, public_only=get_settings().edition == "hosted", guard_metadata=True)

    @asynccontextmanager
    async def persistence(self, database_url: str | None) -> AsyncIterator[None]:
        async with open_persistence(database_url, self.memory_embedding) as p:
            self._p = p
            try:
                yield
            finally:
                self._p = None
                self._graphs.clear()

    @property
    def persistence_kind(self) -> str:
        return self._p.kind if self._p else "none"

    @property
    def store(self) -> Any:
        """The long-term store (Deep Agent /memories/ folders, memory nodes); read by tests and the memory inspector."""
        return self._persist().store

    def _persist(self) -> Persistence:
        if self._p is None:
            raise RuntimeError("persistence is not open; use `async with adapter.persistence(url)`")
        return self._p

    async def graph(self, wf: Workflow, resources: ac.Resources, *, reading: bool = False) -> Any:
        """Compiled graph for (IR, resources), cached: rebuilding per run is wasteful for real models. Its MCP servers'
        tools are looked at again when they were read a while ago (`Resources.load_mcp`), and the graph is built anew
        when they changed; `reading` a conversation's state calls no tool, so it does not ask."""
        key = _graph_key(wf, resources)
        if (kept := self._graphs.get(key)) is not None:
            if not reading:
                await prepare(kept.plan, resources)
            if reading or resources.mcp_lists(_mcp_servers(kept.plan)) == kept.tools:
                self._graphs.move_to_end(key)
                return kept.graph
        p = self._persist()
        plan = lower(wf, _registry(resources))
        await prepare(plan, resources)  # MCP tool discovery happens before the (synchronous) build
        graph = build_from_plan(plan, resources, checkpointer=p.checkpointer, store=p.store)
        self._graphs[key] = _Graph(resources, graph, plan, resources.mcp_lists(_mcp_servers(plan)))
        self._graphs.move_to_end(key)
        if len(self._graphs) > self._cache_size:
            self._graphs.popitem(last=False)
        return graph

    def _graph_warnings(self, wf: Workflow, resources: ac.Resources) -> list[dict[str, Any]]:
        """The warnings every run of the cached graph carries (MCP tools that pinning left out)."""
        entry = self._graphs.get(_graph_key(wf, resources))
        return _mcp_warnings(entry.plan, resources) if entry is not None else []

    async def _read_graph(self, wf: Workflow, resources: ac.Resources) -> Any:
        """A graph to read or edit a conversation's state with: the run's own when it can be built, else one whose
        unreachable MCP servers, and the organisation's own connectors switched off or removed since, have no tools
        (reading state needs only the checkpointer). Opening a conversation no longer fails because a tool server is
        down (R-5). The fallback is never cached, so runs never see it."""
        try:
            return await self.graph(wf, resources, reading=True)
        except Exception:  # noqa: BLE001 - an MCP server down, its address refused, a connector gone: without its tools
            logging.getLogger(__name__).warning("reading %s without the tools that could not be loaded", wf.id)
        plan = lower(wf, _registry(resources))
        reader = copy.copy(resources)
        reader.reading, reader._mcp, reader._mcp_read = True, dict(resources._mcp), dict(resources._mcp_read)
        for pr in plan.mcp:
            try:
                await reader.load_mcp(pr.resource.name, pr.resource.config)
            except Exception:  # noqa: BLE001
                reader._mcp[(pr.resource.name, reader._key(pr.resource.config))] = []
        p = self._persist()
        return build_from_plan(plan, reader, checkpointer=p.checkpointer, store=p.store)

    async def _debug_graph(
        self, wf: Workflow, resources: ac.Resources, pins: dict[str, dict[str, Any]]
    ) -> tuple[Any, list[dict[str, Any]]]:
        p = self._persist()
        plan = lower(wf, _registry(resources))
        for pn in plan.nodes:
            if pn.node.id in pins:
                pn.pinned = pins[pn.node.id]
        await prepare(plan, resources)
        graph = build_from_plan(plan, resources, checkpointer=p.checkpointer, store=p.store)
        return graph, _mcp_warnings(plan, resources)

    @staticmethod
    def _config(
        wf: Workflow,
        thread_id: str,
        checkpoint_id: str | None = None,
        run_id: str | None = None,
        labels: dict[str, str] | None = None,
    ) -> RunnableConfig:
        configurable: dict[str, Any] = {"thread_id": thread_id}
        if checkpoint_id:
            configurable["checkpoint_id"] = checkpoint_id
            configurable["checkpoint_ns"] = ""  # AsyncSqliteSaver.aput_writes needs it for past checkpoints (FAQ P-13)
        cfg: RunnableConfig = {"configurable": configurable, "recursion_limit": wf.settings.recursion_limit}
        if run_id:
            labels = labels or {}
            cfg["metadata"] = {
                "workflow_id": wf.id, "run_id": run_id, "thread_id": thread_id, "ir_hash": ir_hash(wf), **labels
            }  # fmt: skip
            cfg["tags"] = ["agentcanvas", f"workflow:{wf.id}", *(f"{k}:{v}" for k, v in sorted(labels.items()))]
            cfg["run_name"] = wf.name
            cfg["run_id"] = trace_id(run_id)  # the LangSmith root run: "Open trace" finds it (M6-T6)
        return cfg

    # --------------------------------------------------------- compilation ----
    async def inspect_mcp(self, name: str, config: dict[str, Any], resources: ac.Resources) -> list[dict[str, Any]]:
        """List an MCP server's tools with their annotations (the canvas "Browse tools" action)."""
        tools = await resources.load_mcp(name, {**config, "tool_filter": []}, refresh=True)
        return [ac.mcp_tool_info(t) for t in tools]

    # ---------------------------------------------------------- memory (M4-T12) ----
    async def memory_namespaces(self, prefix: tuple[str, ...], limit: int = 200) -> list[tuple[str, ...]]:
        return list(await self.store.alist_namespaces(prefix=prefix or None, limit=limit))

    async def memory_items(self, namespace: tuple[str, ...], query: str | None, limit: int) -> list[dict[str, Any]]:
        items = await ac.recall(self.store, namespace, query or "", limit)
        return [
            {
                "namespace": list(i.namespace),
                "key": i.key,
                "value": jsonable(i.value),
                "created_at": _utc_iso(i.created_at),
                "updated_at": _utc_iso(i.updated_at),
            }
            for i in items
        ]

    async def memory_delete(self, namespace: tuple[str, ...], key: str) -> None:
        await self.store.adelete(namespace, key)

    async def memory_erase(self, prefix: tuple[str, ...]) -> int:
        """Delete everything under a namespace prefix (e.g. one user's memories: right to erasure)."""
        deleted = 0
        while items := await self.store.asearch(prefix, limit=500):
            for i in items:
                await self.store.adelete(i.namespace, i.key)
            deleted += len(items)
        return deleted

    async def memory_expire(self, prefix: tuple[str, ...], before: datetime) -> int:
        """Delete the memories under `prefix` last updated before `before` (retention, S12)."""

        def old(at: datetime | None) -> bool:  # the SQLite store returns naive UTC times
            return at is not None and (at if at.tzinfo else at.replace(tzinfo=UTC)) < before

        stale, offset = [], 0
        while page := await self.store.asearch(prefix, limit=500, offset=offset):
            stale += [i for i in page if old(i.updated_at)]
            offset += len(page)
        for i in stale:
            await self.store.adelete(i.namespace, i.key)
        return len(stale)

    ADOPTED = (("org:_system", "migrations"), "memory_adopt")

    async def memory_adopt(self, org_id: str) -> int:
        """Before Sprint 10 the store had no organisation root and every install had one organisation: its
        memories move under that organisation. Runs once per store (a marker records it), so namespaces
        written later without a root, e.g. by an exported app sharing the database, are never misfiled."""
        if await self.store.aget(*self.ADOPTED):
            return 0
        root = ac.org_prefix(org_id)
        unrooted, offset = [], 0
        while page := await self.store.alist_namespaces(limit=1000, offset=offset):
            unrooted += [ns for ns in page if not (ns and str(ns[0]).startswith("org:"))]
            offset += len(page)
        moved = 0
        for ns in unrooted:
            items, offset = [], 0
            while batch := await self.store.asearch(ns, limit=500, offset=offset):  # matches deeper namespaces too
                items += [i for i in batch if tuple(i.namespace) == tuple(ns)]
                offset += len(batch)
            for i in items:
                await self.store.aput((*root, *i.namespace), i.key, i.value)
                await self.store.adelete(i.namespace, i.key)
            moved += len(items)
        await self.store.aput(*self.ADOPTED, {"org_id": org_id, "items": moved}, index=False)
        return moved

    def generate(self, wf: Workflow, registry: Any = None) -> str:
        return generate(wf, registry=registry)

    def package(
        self,
        wf: Workflow,
        registry: Any = None,
        *,
        workspace: Any = None,
        test_cases: list[dict[str, Any]] | None = None,
        version: str = "0.0.0",
        target: str = "local",
    ) -> tuple[str, bytes]:
        from agentcanvas.adapters.langchain.packager import package
        from agentcanvas.connectors import lower as lowering

        if lowering.has_blocks(wf):  # business app blocks as web API tools (the API lowers with the org's settings)
            wf = lowering.lower(wf)
        source = generate(wf, registry=registry)
        return package(wf, source, workspace=workspace, test_cases=test_cases, version=version, target=target)

    # ----------------------------------------------------------- execution ----
    async def execute(self, spec: RunSpec, resources: ac.Resources) -> AsyncIterator[dict[str, Any]]:
        """The run's events, each with the project's secret values masked: one place, so no event kind (usage
        records carry a backup model's error text) can skip it (RT-13)."""
        secrets = to_hide(resources)  # the run's own values, and every other environment's of the project
        hidden = sorted({v for v in secrets.values() if len(v) >= 6}, key=len, reverse=True)
        events = self._events(spec, resources, hidden)
        try:
            async for ev in events:
                yield _redacted(ev, hidden)
        finally:  # closed early (a budget reached, a cancel): the run's own clean-up runs now
            await events.aclose()

    @staticmethod
    async def _with_defaults(graph: Any, wf: Workflow, cfg: Any, spec: RunSpec) -> dict[str, Any] | None:
        """The run's input; what begins a conversation also has the defaults of the fields it leaves out (LangGraph's
        state has none of its own: a block reading such a field failed). A later message keeps what they became."""
        defaults = {c.name: c.default for c in wf.state.channels if c.default is not None and c.io in ("in", "inout")}
        missing = {k: v for k, v in defaults.items() if spec.input is not None and k not in spec.input}
        if not missing or spec.checkpoint_id:
            return spec.input
        if graph.checkpointer and (await graph.aget_state(cfg)).values:
            return spec.input
        return copy.deepcopy(missing) | (spec.input or {})

    async def _events(
        self, spec: RunSpec, resources: ac.Resources, hidden: list[str]
    ) -> AsyncGenerator[dict[str, Any]]:
        wf = spec.workflow
        if spec.pin_tools:  # a deployment or trigger run: app connectors offer the tools pinned at publish only
            resources = resources.pinned()
        try:
            client = bool(spec.client_tools or spec.client_context)
            if client:  # the caller's application's own tools and context (AG-UI)
                resources = resources.with_client_tools(spec.client_tools, spec.client_context)
            if spec.pins or spec.mocks or spec.dry_run or client:  # debug aids, a caller's tools: one-off, not cached
                if spec.mocks:
                    resources = resources.with_mocks(spec.mocks)
                if spec.dry_run:
                    resources = resources.with_dry_run(dry_run_tools(wf, _registry(resources)))
                graph, warnings = await self._debug_graph(wf, resources, spec.pins)
            else:
                graph = await self.graph(wf, resources)
                warnings = self._graph_warnings(wf, resources)
        except ac.McpToolDrift as exc:  # a pinned tool changed and its connector is set to stop the run
            yield {"type": "CUSTOM", "name": "ac.warning", "value": exc.warning}
            yield {"type": "RUN_ERROR", "code": "mcp_tool_drift", "message": str(exc)}
            return
        for warning in warnings:
            yield {"type": "CUSTOM", "name": "ac.warning", "value": warning}
        names, nested = node_index(wf), nested_index(wf)
        cfg = self._config(wf, spec.thread_id, spec.checkpoint_id, spec.run_id, spec.labels)
        if spec.org_id:  # memory nodes, memory tools and Deep Agent folders prefix their namespaces with it
            cfg.setdefault("configurable", {})[ac.ORG_KEY] = spec.org_id
        if spec.dry_run or spec.labels.get("origin") in previews.ORIGINS:  # tests and shadow runs never wait for days
            cfg.setdefault("configurable", {})[ac.SKIP_WAITS] = True
            # and never act: steps that send say what they would send (HELP-1a)
            cfg.setdefault("configurable", {})[PREVIEW_KEY] = True
        if spec.resume is not None:
            iid = spec.resume.interrupt_id  # the runner names the pause it answers whenever one waits
            graph_input: Any = Command(resume={iid: spec.resume.value} if iid else spec.resume.value)
            # strict resume: an answer LangGraph cannot place (a pause the thread moved past, or one of several
            # unnamed) fails before anything is written, instead of being dropped while the run goes on
            cfg.setdefault("configurable", {})[CONFIG_KEY_STRICT_RESUME] = True
        else:
            graph_input = await self._with_defaults(graph, wf, cfg, spec)
        kwargs: dict[str, Any] = {
            "stream_mode": STREAM_MODES,
            "subgraphs": True,
            "version": "v2",
            "durability": spec.durability or wf.settings.durability,
        }
        if spec.context:
            kwargs["context"] = spec.context
        if spec.mode == "debug":
            id2name = {n.id: n.name for n in wf.nodes}
            kwargs["interrupt_before"] = [id2name[i] for i in spec.breakpoints_before if i in id2name] or None
            kwargs["interrupt_after"] = [id2name[i] for i in spec.breakpoints_after if i in id2name] or None
        # its input is saved before its first step starts: a run that saved nothing did nothing, so when its server is
        # lost it can start again (services/redeploy.py). The first part comes before that step, which waits for it
        saved: asyncio.Event | None = None
        if spec.input is not None and spec.resume is None and kwargs["durability"] != "exit" and graph.checkpointer:
            announcing(graph.checkpointer)
            saved = asyncio.Event()
        first_save = FIRST_SAVE.set(saved)
        usage = UsageTracker(names)
        cfg["callbacks"] = [usage]
        secrets = getattr(resources, "_secrets", None) or {}
        token = _SECRETS.set(secrets)  # sdk.secret() in in-process scripts and custom nodes
        redaction = masking.redacting(wf.settings.trace_redact)  # the root run and model runs in LangSmith (S13)
        redaction.__enter__()
        started: dict[str, float] = {}
        try:
            async for part in graph.astream(graph_input, cfg, **kwargs):
                if saved is not None:
                    await saved.wait()
                    saved = None
                for ev in translate(part, names, nested):
                    if ev["type"] == "STEP_STARTED":
                        started[ev["task_id"]] = time.perf_counter()
                    elif ev["type"] == "STEP_FINISHED" and ev["task_id"] in started:
                        ev["duration_ms"] = round((time.perf_counter() - started.pop(ev["task_id"])) * 1000)
                    yield ev
                for record in usage.records():
                    yield {"type": "CUSTOM", "name": "ac.usage", "value": record}
                for reply in usage.drain_replies():
                    yield {"type": "CUSTOM", "name": "ac.model_reply", "value": reply}
                for io in usage.drain_tool_io():
                    yield {"type": "CUSTOM", "name": "ac.tool_io", "value": io}
            for record in usage.records():  # reported after the last update
                yield {"type": "CUSTOM", "name": "ac.usage", "value": record}
        except GraphRecursionError as exc:
            for record in usage.records():  # what the run spent before it stopped still counts
                yield {"type": "CUSTOM", "name": "ac.usage", "value": record}
            yield {
                "type": "RUN_ERROR",
                "code": "recursion_limit",
                "message": f"stopped after {wf.settings.recursion_limit} steps without reaching END "
                f"(GraphRecursionError: {exc}). Add a router exit or raise the recursion limit.",
            }
            return
        except UnknownInterruptError as exc:  # nothing ran: the answer goes back to wait in the Inbox
            # which answers it refused and what still waits: the runner withdraws Inbox items it moved past
            yield {"type": "RUN_ERROR", "code": "unknown_interrupt", "message": _unplaced(exc), "reason": exc.reason,
                   "interrupt_ids": list(exc.interrupt_ids), "pending_ids": list(exc.pending_ids)}  # fmt: skip
            return
        except Exception as exc:  # noqa: BLE001 - every failure must reach the UI as RUN_ERROR
            for record in usage.records():
                yield {"type": "CUSTOM", "name": "ac.usage", "value": record}
            yield {"type": "RUN_ERROR", "code": "error", "message": f"{type(exc).__name__}: {exc}"}
            return
        finally:
            with contextlib.suppress(ValueError):  # closed from another context (e.g. cancelled run)
                _SECRETS.reset(token)
                FIRST_SAVE.reset(first_save)
            redaction.__exit__(None, None, None)
            if spec.on_usage is not None:  # cancelled or timed out: the stream is closed, the usage still counts
                for record in usage.drain():
                    spec.on_usage(_redacted(record, hidden))

        for reply in usage.drain_replies():
            yield {"type": "CUSTOM", "name": "ac.model_reply", "value": reply}
        for io in usage.drain_tool_io():
            yield {"type": "CUSTOM", "name": "ac.tool_io", "value": io}
        state = await self._state(graph, self._config(wf, spec.thread_id), names)
        for intr in state.interrupts:
            yield {"type": "CUSTOM", "name": "ac.interrupt", "value": asdict(intr)}
        paused = bool(state.interrupts or state.next)
        yield {
            "type": "RUN_FINISHED",
            "outcome": "interrupt" if paused else "success",
            "breakpoint": paused and not state.interrupts,
            "interrupts": [asdict(i) for i in state.interrupts],
            "next": state.next,
            "checkpoint_id": state.checkpoint_id,
            "output": _outputs(wf, state.values),
        }

    # --------------------------------------------------------------- state ----
    async def _state(self, graph: Any, cfg: RunnableConfig, names: dict[str, str]) -> ThreadState:
        snap = await graph.aget_state(cfg)
        interrupts: list[InterruptInfo] = []
        for task in snap.tasks:
            for intr in task.interrupts:
                payload = jsonable(intr.value)
                # the payload names the step that asked (also inside a subgraph); tool approvals only have the task
                node = (payload.get("canvas_node_id") if isinstance(payload, dict) else None) or names.get(task.name)
                interrupts.append(
                    InterruptInfo(id=intr.id, kind=interrupt_kind(payload), canvas_node_id=node, payload=payload)
                )
        return ThreadState(
            values=jsonable(snap.values or {}),
            next=[names.get(n) or n for n in snap.next],
            interrupts=interrupts,
            # no saved checkpoint (an unknown id echoes back in the config): say so rather than an empty state
            checkpoint_id=(snap.config or {}).get("configurable", {}).get("checkpoint_id") if snap.created_at else None,
            step=(snap.metadata or {}).get("step"),
        )

    async def get_state(
        self, wf: Workflow, thread_id: str, resources: ac.Resources, checkpoint_id: str | None = None
    ) -> ThreadState:
        cfg = self._config(wf, thread_id, checkpoint_id)
        return await self._state(await self._read_graph(wf, resources), cfg, node_index(wf))

    async def history(
        self, wf: Workflow, thread_id: str, resources: ac.Resources, limit: int = 100, include_values: bool = False,
        before: str | None = None,
    ) -> list[CheckpointInfo]:  # fmt: skip
        graph, names = await self._read_graph(wf, resources), node_index(wf)
        out = []
        older = self._config(wf, thread_id, before) if before else None
        async for snap in graph.aget_state_history(self._config(wf, thread_id), before=older, limit=limit):
            meta = snap.metadata or {}
            writes = {names.get(t.name) or t.name: jsonable(t.result) for t in snap.tasks if t.result is not None}
            unfinished: dict[str, Literal["failed", "waiting"]] = {
                names.get(t.name) or t.name: "failed" if t.error else "waiting"
                for t in snap.tasks
                if t.result is None and (t.error or t.interrupts)
            }
            out.append(
                CheckpointInfo(
                    checkpoint_id=snap.config["configurable"]["checkpoint_id"],
                    parent_checkpoint_id=(snap.parent_config or {}).get("configurable", {}).get("checkpoint_id"),
                    step=meta.get("step"),
                    source=meta.get("source"),
                    next=[names.get(n) or n for n in snap.next],
                    writes=writes or None,
                    created_at=snap.created_at,
                    values=jsonable(snap.values or {}) if include_values else None,
                    unfinished=unfinished or None,
                )
            )
        return out

    async def update_state(
        self,
        wf: Workflow,
        thread_id: str,
        resources: ac.Resources,
        values: dict[str, Any],
        as_node: str | None,
        checkpoint_id: str | None,
    ) -> str:
        graph = await self._read_graph(wf, resources)
        node = wf.node(as_node) if as_node else None
        node_name = node.name if node else as_node  # accept canvas id or node name
        try:
            new_cfg = await graph.aupdate_state(self._config(wf, thread_id, checkpoint_id), values, as_node=node_name)
        except InvalidUpdateError as exc:  # no such step, or it must be named, or a value the state does not take
            raise InvalidInput(f"the state cannot be changed: {exc}") from None
        return new_cfg["configurable"]["checkpoint_id"]

    async def copy_thread(
        self, wf: Workflow, src_thread: str, dst_thread: str, resources: ac.Resources, checkpoint_id: str | None
    ) -> str:
        """Copy all checkpoints of a thread (ids preserved) so a fork can continue from any of them."""
        await copy_thread(self._persist().checkpointer, src_thread, dst_thread)
        state = await self.get_state(wf, dst_thread, resources)
        return checkpoint_id or state.checkpoint_id or ""

    async def saved_by(self, thread_id: str) -> tuple[bool, str | None]:
        saved = await self._persist().checkpointer.aget_tuple({"configurable": {"thread_id": thread_id}})
        return saved is not None, ((saved.metadata or {}).get("run_id") if saved is not None else None)

    async def delete_thread(self, thread_id: str) -> None:
        await self._persist().checkpointer.adelete_thread(thread_id)

    async def prune_threads(self, thread_ids: list[str]) -> list[str]:
        """Keep only the latest checkpoint of each conversation (and namespace), with the writes and channel values it
        needs (OPS-12, `checkpointer.aprune`); the conversations pruned. One the saver cannot prune that way (a delta
        channel; SQLite's and the in-memory saver prune nothing) is left whole."""
        checkpointer = self._persist().checkpointer
        pruned = []
        for thread_id in thread_ids:
            try:
                await checkpointer.aprune([thread_id], strategy="keep_latest")
            except NotImplementedError:
                continue
            pruned.append(thread_id)
        return pruned


def _unplaced(exc: UnknownInterruptError) -> str:
    """Why LangGraph refused an answer (strict resume), in the words the Inbox uses."""
    waiting = f" Waiting now: {', '.join(exc.pending_ids)}." if exc.pending_ids else ""
    if exc.reason == "ambiguous":
        return f"several questions wait in this conversation; name the one you answer (interrupt_id).{waiting}"
    return (
        "the answer is for a question this conversation no longer asks (answered already, or the conversation "
        f"moved on past it), so it was not applied and the question is withdrawn.{waiting}"
    )


def _redacted(event: dict[str, Any], hidden: list[str]) -> dict[str, Any]:
    """Mask project secret values wherever they show up in an event (e.g. an error echoing a header)."""
    return hide_values(event, hidden)


def _graph_key(wf: Workflow, resources: ac.Resources) -> tuple[str, int, str, str, str]:
    from agentcanvas.connectors import own  # a graph holds the actions of the organisation's own connectors

    # the entry keeps `resources` alive, so its id cannot be reused; the revision changes when workspace code does,
    # the fingerprint when a secret value does (a rotated key must reach the graph's model clients and MCP tools)
    return (ir_hash(wf), id(resources), resources.revision(), resources.secrets_fingerprint(), own.stamp(wf))


def _mcp_warnings(plan: Any, resources: ac.Resources) -> list[dict[str, Any]]:
    return resources.mcp_warnings(_mcp_servers(plan))


def _mcp_servers(plan: Any) -> list[tuple[str, dict[str, Any]]]:
    return [(pr.resource.name, pr.resource.config) for pr in plan.mcp]


def _registry(resources: Any) -> Any:
    provider = getattr(resources, "registry", None)
    return provider() if callable(provider) else None


def _outputs(wf: Workflow, values: dict[str, Any]) -> dict[str, Any]:
    keep = set(output_names(wf))
    return {k: v for k, v in values.items() if k in keep}


def _utc_iso(at: datetime | None) -> str | None:
    """A store time as ISO 8601 with its zone. The SQLite store gives back naive UTC times, which a browser reads as
    its own local time: the Memory page said "9 hours ago" in Tokyo for an item saved a minute before."""
    if at is None:
        return None
    return (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(UTC).isoformat()
