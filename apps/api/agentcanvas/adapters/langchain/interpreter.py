"""Interpreter: build a runnable LangGraph graph directly from the IR (canvas runs).

Mirrors `codegen.py` line by line through the shared Execution Plan (`plan.py`) and node library
(`nodes.py`); `tests/test_run.py` and `tests/test_catalog.py` prove both produce the same behaviour.
"""

from __future__ import annotations

from typing import Any

import httpx
from langgraph.cache.base import BaseCache
from langgraph.graph import END, START, StateGraph
from langgraph.types import CachePolicy

from agentcanvas import designs
from agentcanvas.adapters import toolguard
from agentcanvas.adapters.langchain import interop
from agentcanvas.adapters.langchain import nodes as ac
from agentcanvas.adapters.langchain.actions import is_action
from agentcanvas.adapters.langchain.plan import Plan, PlannedResource, lower
from agentcanvas.connectors.blocks import writes as connector_writes
from agentcanvas.ir.models import Workflow
from agentcanvas.runtime.identity import CURRENT
from agentcanvas.runtime.identity import GUARDS as GUARDS_OF_RUN
from agentcanvas.validation.blast import stubbed_in_dry_run

_SPECIAL = {"START": START, "END": END}
MEMORY_OPS = {"core.memory_recall": "recall", "core.memory_remember": "remember", "core.memory_forget": "forget"}


def build_graph(wf: Workflow, resources: ac.Resources, checkpointer=None, store=None, cache: BaseCache | None = None):
    return build_from_plan(lower(wf), resources, checkpointer=checkpointer, store=store, cache=cache)


async def abuild_graph(wf: Workflow, resources: ac.Resources, checkpointer=None, store=None, cache=None):
    """Like `build_graph`, after loading what needs network I/O first (MCP tool lists)."""
    plan = lower(wf)
    await prepare(plan, resources)
    return build_from_plan(plan, resources, checkpointer=checkpointer, store=store, cache=cache)


class ToolServerError(RuntimeError):
    """A wired MCP server that could not be asked for its tools; says which block it is."""


async def prepare(plan: Plan, resources: ac.Resources) -> None:
    if not plan.mcp:
        return
    from mcp.shared import exceptions

    # its name in mcp 1.x, which other frameworks still install beside us, is McpError
    failed: type[Exception] = getattr(exceptions, "MCPError", None) or getattr(exceptions, "McpError")  # noqa: B009
    for pr in plan.mcp:
        try:
            await resources.load_mcp(pr.resource.name, pr.resource.config)
        except (failed, httpx.HTTPError, OSError) as exc:  # "MCPError: Not Found" said neither which block nor where
            raise ToolServerError(
                f"the MCP server '{pr.resource.name}' did not list its tools ({type(exc).__name__}: {exc})"
            ) from exc


def _flat(objs: dict[str, Any], names: list[str]) -> list[Any]:
    """Wired objects in order; a list-valued resource (an MCP server's tools) contributes all its items."""
    out: list[Any] = []
    for name in names:
        value = objs[name]
        out.extend(value) if isinstance(value, list) else out.append(value)
    return out


def _resource(pr: PlannedResource, plan: Plan, resources: ac.Resources, objs: dict[str, Any]) -> Any:
    r, cfg = pr.resource, pr.resource.config

    def wired(port: str) -> list[Any]:
        return _flat(objs, pr.wired.get(port, []))

    if r.type == "model.chat":
        return resources.model(r.name, cfg)
    if r.type == "tool.memory":
        return ac.memory_tools(
            space=cfg.get("space", "memories"),
            scope=cfg.get("scope", "user"),
            workflow_id=plan.wf.id,
            user_key=plan.user_key,
        )
    if r.type.startswith("tool.") or r.type in ("mcp.server", "connector.app"):
        return resources.tool(r.name, cfg, r.type)
    if r.type.startswith("mw."):
        return resources.middleware(r.name, r.type, cfg, models=wired("models") + wired("model"), tools=wired("tools"))
    if r.type == "agent.subagent":
        models = wired("model")
        return ac.subagent(
            name=r.name,
            description=cfg["description"],
            system_prompt=cfg["system_prompt"],
            model=models[0] if models else None,
            tools=wired("tools"),
            middleware=wired("middleware"),
            approve_tools=approvals(plan, r.id, cfg),
        )
    if r.type.startswith("backend."):
        return ac.backend(r.type, cfg, workflow_id=plan.wf.id, user_key=plan.user_key)
    raise ValueError(f"unsupported resource type {r.type}")  # pragma: no cover - rejected by the validator


WAIT_SETTINGS = ("mode", "duration", "until", "timezone", "event", "event_key", "timeout", "output")


def wait_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """A Wait step's settings as `ac.wait_node` takes them (the generated code passes the same): the ones it has."""
    return {"mode": "for", **{k: cfg[k] for k in WAIT_SETTINGS if cfg.get(k) not in (None, "")}}


GUARDS = {"guard.pii", "guard.injection", "guard.moderation", "guard.schema", "guard.external"}


def guard_node(n: Any, cfg: dict[str, Any], models: list[Any], resources: Any = None) -> Any:
    """A safety block (S23). Optional settings use the manifest defaults, like the generated code."""
    model = models[0] if models else None
    common = {
        "name": n.name,
        "input": cfg.get("input", "messages"),
        "flag_output": cfg.get("flag_output"),
        "report_output": cfg.get("report_output"),
    }
    if n.type == "guard.external":  # AIQ-02a: an outside service, through a guard connection
        return ac.external_guard_node(
            **common, connection=cfg["connection"], stage=cfg.get("stage", "input"), on_fail=cfg.get("on_fail", "stop"),
            fail_open=cfg.get("fail_open", False), output=cfg.get("output"), resources=resources,
        )  # fmt: skip
    if n.type == "guard.pii":
        return ac.pii_guard_node(
            **common,
            types=cfg.get("types", list(ac.guard.PII_TYPES)),
            custom_patterns=cfg.get("custom_patterns", []),
            strategy=cfg.get("strategy", "redact"),
            on_fail=cfg.get("on_fail", "redact"),
            output=cfg.get("output"),
        )
    if n.type == "guard.injection":
        return ac.injection_guard_node(
            **common, model=model, threshold=cfg.get("threshold", 0.5), on_fail=cfg.get("on_fail", "stop")
        )
    if n.type == "guard.moderation":
        return ac.moderation_guard_node(
            **common,
            model=model,
            categories=cfg.get("categories", list(ac.guard.MODERATION_CATEGORIES)),
            threshold=cfg.get("threshold", 0.5),
            on_fail=cfg.get("on_fail", "stop"),
        )
    return ac.schema_guard_node(
        **common,
        schema=cfg["schema"],
        model=model,
        repair=cfg.get("repair", False),
        on_fail=cfg.get("on_fail", "stop"),
        output=cfg.get("output"),
    )


def designed_agent(plan: Plan, n: Any, model: Any, tools: list[Any], resources: Any = None) -> Any:
    """An Agent block designed for another framework: its generated code, run as one step (S21)."""
    fw = designs.AGENT_FRAMEWORKS[str(n.engine)]
    design = designs.design_for(plan.wf, n)
    source = designs.generate(fw.id, design)
    module = None
    python = None if designs.importable(fw.id) else designs.part_python(fw.id)
    if python is not None:  # not importable here, but in an environment of its own: run it as a part (S28)
        from agentcanvas.adapters.langchain.parts import PartModule

        module = PartModule(python, source=source)
    return interop.designed_agent_node(
        node_id=n.id,
        name=n.name,
        framework=fw.id,
        label=fw.label,
        api=fw.api,
        requires=fw.module,
        source=source,
        module=module,
        model=model,
        tools=tools,
        approve_tools=approvals(plan, n.id, n.config),
        structured=design.output_schema is not None,
        contract=designs.contract(design),
        check=lambda content: toolguard.checked(resources, content),
    )


def approvals(plan: Plan, element_id: str, cfg: dict[str, Any]) -> list[str] | None:
    """An agent's tools that need a person's approval: its own list, and the actions of the business apps wired into
    it that ask first (every write, by default)."""
    wired = [(r.type, r.name, r.config) for r in plan.wf.wired_into(element_id, "tools")]
    if not any(t == "connector.app" for t, _, _ in wired):
        return cfg.get("approve_tools")
    from agentcanvas.connectors import blocks  # on the server only: an export has no business app blocks

    return blocks.approvals(cfg.get("approve_tools"), wired) or None


def _registry(resources: Any) -> Any:
    provider = getattr(resources, "registry", None)
    return provider() if callable(provider) else None


def _dry_run_step(n: Any) -> Any:
    """Step `n` (a remote agent) as a dry run has it: it records what it would have sent and calls nobody."""
    cfg = n.config
    if n.type == "agent.mcp":
        arguments = cfg.get("arguments") or {}
        return interop.dry_run_node(
            name=n.name, framework="mcp", output=cfg.get("output", "messages"),
            sent=lambda state: {k: interop.render_template(v, state) for k, v in arguments.items()},
        )  # fmt: skip
    prompt = cfg.get("prompt", "")
    return interop.dry_run_node(
        name=n.name, framework=n.type.removeprefix("agent."), output=cfg.get("output", "messages"),
        sent=lambda state: {"message": interop._input_text(prompt, state)},
    )  # fmt: skip


def _per_caller(policy: CachePolicy) -> CachePolicy:
    """A step's cache, kept apart for each organisation and person a run acts for: one compiled graph serves every
    run of a workflow, and what a step finds may depend on who asked (knowledge mirrored with its permissions, COMP-8;
    a person's own app connection, G-7). Runs no person started share one cache, as before."""
    inner = policy.key_func

    def key(*args: Any, **kwargs: Any) -> bytes:
        who = CURRENT.get()
        scope = f"{who.org_id or ''}|{who.user_id or ''}" if who is not None else ""
        if who is not None and who.environment:  # its own service connection to a business app, say (test or live)
            scope += f"|{who.environment}"
        guards = GUARDS_OF_RUN.get()  # a kept answer passed the tool-result guards as they were: a change asks again
        stamp = getattr(guards, "stamp", None)
        if stamp is not None:
            scope += f"|{stamp('tool_result')}"
        found = inner(*args, **kwargs)
        return scope.encode() + b"\0" + (found if isinstance(found, bytes) else str(found).encode())

    return CachePolicy(key_func=key, ttl=policy.ttl)


def _options(options: dict[str, Any]) -> dict[str, Any]:
    opts = ac.node_options(**options)
    if opts.get("cache_policy") is not None:
        opts["cache_policy"] = _per_caller(opts["cache_policy"])
    return opts


def _node_defaults(builder: Any, defaults: dict[str, Any] | None) -> None:
    """`ac.apply_node_defaults`, with each step's cache kept per caller (`_per_caller`)."""
    opts = _options({"policies": defaults} if defaults else {})
    kw = {k: opts[k] for k in ("retry_policy", "cache_policy", "timeout") if k in opts}
    if kw:
        builder.set_node_defaults(**kw)


def build_from_plan(plan: Plan, resources: ac.Resources, checkpointer=None, store=None, cache: BaseCache | None = None):
    State = ac.make_state_type("State", plan.channels)
    Input, Output = ac.make_io_types(plan.channels, plan.settings)
    Context = ac.make_context_type(plan.context_fields)
    builder: Any = StateGraph(State, context_schema=Context, input_schema=Input, output_schema=Output)
    _node_defaults(builder, plan.settings.get("node_defaults"))
    routes: dict[str, Any] = {}
    objs: dict[str, Any] = {}
    registry = _registry(resources) if resources.dry_run is not None else None
    for pr in plan.resources:
        objs[pr.resource.name] = _resource(pr, plan, resources, objs)
    # the caller's application's tools and context (AG-UI): every agent is offered them, after its own middleware
    client = getattr(resources, "client_tools", None) or getattr(resources, "client_context", None)
    extra = [ac.client_tools_middleware(resources.client_tools, resources.client_context)] if client else []
    # the server's organisation guards see what tools give an agent (AIQ-02b); a no-op for runs they do not cover
    # first in every agent's middleware: it sees the answer last, as the agent reads it
    org_guards = getattr(resources, "guards", None)
    tool_guard = None
    if org_guards is not None and hasattr(org_guards, "tool_result"):
        tool_guard = ac.tool_guard_middleware(org_guards)
    first = [tool_guard] if tool_guard is not None else []

    async def outside(content: Any) -> Any:
        """What a step of the flow itself brings in from outside passes the same guards, once."""
        return await toolguard.from_step(resources, content)

    for p in plan.nodes:
        n, cfg = p.node, p.node.config

        def wired(port: str, p=p) -> list[Any]:
            return _flat(objs, p.wired.get(port, []))

        if p.pinned is not None:
            fn: Any = ac.pinned_node(p.pinned)
        elif p.bypass:
            fn = ac.passthrough
        elif p.impl:
            fn = ac.custom_node(import_path=p.impl, config=cfg, resources=resources)
        elif n.type == "core.llm":
            fn = ac.llm_node(
                model=wired("model")[0], prompt=cfg["prompt"], output=cfg["output"],
                files=ac.file_fields(plan.channels, cfg.get("files")), read_file=getattr(resources, "files", None),
            )  # fmt: skip
        elif n.type == "core.agent" and n.engine in designs.AGENT_FRAMEWORKS:  # S21: designed for another framework
            fn = designed_agent(plan, n, wired("model")[0], wired("tools"), resources)
        elif n.type == "core.agent":
            fn = ac.agent_node(
                name=n.name,
                model=wired("model")[0],
                tools=wired("tools"),
                system_prompt=cfg.get("system_prompt", ""),
                approve_tools=approvals(plan, n.id, cfg),
                middleware=[*first, *wired("middleware"), *extra],
                response_format=cfg.get("response_format"),
                files=ac.file_fields(plan.channels, cfg.get("files")),
                read_file=getattr(resources, "files", None),
            )
        elif n.type == "agent.deep":
            fn = ac.deep_agent_node(
                name=n.name,
                model=wired("model")[0],
                tools=wired("tools"),
                system_prompt=cfg.get("system_prompt", ""),
                middleware=[*wired("middleware"), *extra],
                subagents=wired("subagents"),
                backends=wired("backend"),
                planning=cfg.get("planning", True),
                approve_tools=approvals(plan, n.id, cfg),
                permissions=cfg.get("permissions"),
                response_format=cfg.get("response_format"),
                tool_guard=tool_guard,
            )
        elif n.type == "core.router":
            routes[n.name] = ac.router_fn(cases=cfg.get("cases", []), default=cfg.get("default", "default"))
            fn = ac.passthrough
        elif n.type == "core.decide":
            fn = ac.decide_node(model=wired("model")[0], prompt=cfg["prompt"], cases=cfg.get("cases", []),
                                output=cfg["output"])  # fmt: skip
            routes[n.name] = ac.decide_fn(output=cfg["output"], default=cfg.get("default", "default"),
                                          min_confidence=cfg.get("min_confidence"))  # fmt: skip
        elif n.type == "core.map":
            worker, empty = plan.map_edges[n.name]
            routes[n.name] = ac.map_fn(
                items=cfg["items"],
                item=cfg["item"],
                target=worker,
                empty=_SPECIAL.get(empty, empty),
                carry=cfg.get("carry", []),
                max_items=cfg.get("max_items"),
            )
            fn = ac.passthrough
        elif n.type == "core.join":
            fn = ac.passthrough
        elif n.type == "core.subgraph":
            assert p.subplan is not None
            fn = ac.subgraph_node(
                graph=build_from_plan(p.subplan, resources),  # no checkpointer: inherits the parent's
                inputs=cfg.get("inputs", []),
                outputs=cfg.get("outputs", []),
                append=p.append_outputs,
            )
        elif n.type == "core.approval":
            fn = ac.approval_node(node_id=n.id, show=cfg["show"], output=cfg["output"], also=cfg.get("also_show") or ())
        elif n.type == "core.human_input":
            fn = ac.human_input_node(
                node_id=n.id, prompt=cfg["prompt"], output=cfg["output"], response_schema=cfg.get("response_schema")
            )
        elif n.type == "core.wait":
            fn = ac.wait_node(node_id=n.id, **wait_settings(cfg))
        elif n.type in MEMORY_OPS:
            fn = ac.memory_node(
                op=MEMORY_OPS[n.type],
                space=cfg.get("space", "memories"),
                scope=cfg.get("scope", "user"),
                workflow_id=plan.wf.id,
                user_key=plan.user_key,
                key=cfg.get("key"),
                query=cfg.get("query"),
                top_k=cfg.get("top_k", 5),
                value=cfg.get("value"),
                output=cfg.get("output"),
            )
        elif n.type == "core.set":
            fn = ac.set_node(values=cfg["values"])
        elif is_action(n.type):
            fn = ac.action_node(node_id=n.id, name=n.name, type_=n.type, config=cfg, resources=resources)
        elif n.type == "knowledge.search":
            fn = ac.knowledge_search_node(
                knowledge_base=cfg["knowledge_base"],
                query=cfg.get("query", "{{ state.question }}"),
                output=cfg.get("output", "passages"),
                mode=cfg.get("mode", "hybrid"),
                top_k=cfg.get("top_k", 5),
                min_score=cfg.get("min_score", 0.0),
                sources_output=cfg.get("sources_output"),
                resources=resources,
                filter=cfg.get("filter"),
                rerank=cfg.get("rerank", True),
            )
        elif n.type in GUARDS:
            fn = guard_node(n, cfg, wired("model"), resources)
        elif n.type == "core.script":
            language = cfg.get("language", "python")
            if language == "javascript" and resources.script_runner is None:  # E086 says so in the editor
                raise RuntimeError(
                    f"'{n.name}' runs JavaScript, which this server runs only in a sandbox container: set "
                    "AGENTCANVAS_SCRIPT_EXECUTION to docker or remote"
                )
            fn = ac.script_node(import_path=cfg["import_path"], resources=resources, language=language)
        elif n.type == "agent.framework":
            if resources.script_runner is not None:  # E041 refuses it; this holds for versions validation skipped
                raise RuntimeError(
                    f"'{n.name}' would run workspace code inside the server, and this server runs workspace code in "
                    "a sandbox: design the agent on an AI agent block for its framework, or call your code from a "
                    "Script step"
                )
            fn = interop.framework_agent_node(
                node_id=n.id,
                name=n.name,
                framework=cfg["framework"],
                import_path=cfg["import_path"],
                workspace=resources.workspace,
                prompt=cfg.get("prompt", ""),
                output=cfg["output"],
                approve=cfg.get("approve", False),
                check=outside,
            )
        elif n.type == "agent.a2a":
            fn = interop.a2a_agent_node(
                node_id=n.id,
                name=n.name,
                url=cfg["url"],
                prompt=cfg.get("prompt", ""),
                output=cfg["output"],
                headers=cfg.get("headers"),
                approve=cfg.get("approve", False),
                allow_private_network=cfg.get("allow_private_network", False) and not resources.public_only,
                timeout=cfg.get("timeout", 120),
                resolve=resources.resolve,
                transport=resources.http_transport,
                check=outside,
            )
        elif n.type == "connector.action":
            fn = ac.connector_action_node(
                node_id=n.id, name=n.name, connector=cfg["connector"], action=cfg["action"],
                arguments=cfg.get("arguments") or {}, identity=cfg.get("identity", "starter"), output=cfg.get("output"),
                connection=cfg.get("connection"), approve=cfg.get("approve", False), resources=resources,
                check=outside,
            )  # fmt: skip
        elif n.type == "agent.mcp":
            fn = interop.mcp_agent_node(
                node_id=n.id,
                name=n.name,
                tools=wired("tools"),
                tool=cfg["tool"],
                arguments=cfg.get("arguments") or {},
                output=cfg["output"],
                approve=cfg.get("approve", False),
                check=outside,
            )
        else:  # pragma: no cover - the validator rejects unknown types first
            raise ValueError(f"unsupported node type {n.type}")
        if (
            resources.dry_run is not None and p.pinned is None and not p.bypass and not is_action(n.type)
            and not (n.type == "connector.action" and connector_writes(cfg)) and stubbed_in_dry_run(n, registry)
        ):  # fmt: skip
            fn = _dry_run_step(n)  # a remote agent: a dry run (a test run, the Copilot's too) never calls it
        # (a step that acts previews by itself in a dry run: it says what it would send and writes its output; so does
        # a business app step that changes something)
        builder.add_node(n.name, fn, metadata={"canvas_node_id": n.id}, **_options(p.options))

    for src, dst in plan.plain_edges:
        builder.add_edge(_SPECIAL.get(src, src), _SPECIAL.get(dst, dst))
    for sources, join in plan.join_edges:
        builder.add_edge(sources, join)
    for router, mapping in plan.router_edges.items():
        builder.add_conditional_edges(router, routes[router], {k: _SPECIAL.get(v, v) for k, v in mapping.items()})
    for name, (worker, empty) in plan.map_edges.items():
        builder.add_conditional_edges(name, routes[name], [worker, _SPECIAL.get(empty, empty)])

    if cache is None and plan.needs_cache:
        from langgraph.cache.memory import InMemoryCache

        cache = InMemoryCache()
    return builder.compile(
        checkpointer=checkpointer, store=store, cache=cache if plan.needs_cache else None, name=plan.wf.id
    )
