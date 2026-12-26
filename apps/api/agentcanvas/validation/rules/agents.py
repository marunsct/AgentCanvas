"""Agent rules: model capabilities, tool names, approvals, middleware, subagents, file backends."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator

from agentcanvas import cloudmodels
from agentcanvas.connectors import blocks
from agentcanvas.ir.models import BUDGET_LIMITS, Node, Resource, unenforced_limits
from agentcanvas.registry import SAMPLING, gallery_connector, provider_installed
from agentcanvas.sampling import refuses
from agentcanvas.validation.engine import Diagnostic, ValidationContext, error, info, rule, warning


@rule
def model_catalog(ctx: ValidationContext) -> Iterator[Diagnostic]:
    for r in ctx.wf.resources:
        if r.type == "model.chat" and isinstance(r.config.get("model"), str):
            model = r.config["model"]
            provider = ctx.registry.provider(model.partition(":")[0])
            # a local or OpenAI-compatible server serves whatever model it loaded: no catalog can list those names
            own_server = provider is not None and (provider.local or provider.base_url_required)
            if ctx.registry.model(model) is None and not own_server:
                yield warning(
                    "W010", f"model '{model}' is not in the model catalog; capabilities are not checked", node_id=r.id
                )
            if provider is None:
                continue
            if provider.base_url_required and not r.config.get("base_url"):
                yield error("E017", f"'{r.name}': {provider.label} models need a Base URL", node_id=r.id)
            if not provider_installed(provider):
                yield warning(
                    "W011",
                    f"'{r.name}': the {provider.label} integration is not installed on this server "
                    f"(install {provider.package})",
                    node_id=r.id,
                )
            yield from _cloud_settings(r, model, provider.label)


def _cloud_settings(r: Resource, model: str, label: str) -> Iterator[Diagnostic]:
    """E024: a model in your own cloud account needs a region (where its prompts go) and reaches the provider at
    its own address; W029: a region or project on another provider's model is left out."""
    if cloudmodels.cloud_of(model) is None:
        for k in cloudmodels.BLOCK_ONLY:
            if r.config.get(k):
                yield warning(
                    "W029", f"'{r.name}': {label} models take no {k}, so it is left out", node_id=r.id,
                    path=f"config.{k}", hint="clear it, or pick an AWS Bedrock or Google Vertex AI model",
                )  # fmt: skip
        return
    if problem := cloudmodels.region_problem(model, r.config):
        yield error("E024", f"'{r.name}': {problem}", node_id=r.id, path="config.region")
    if r.config.get("base_url"):
        yield error(
            "E024", f"'{r.name}': {label} models reach the provider at its own address, not a Base URL",
            node_id=r.id, path="config.base_url",
            hint="for private networking, use a VPC or Private Service Connect endpoint with private DNS",
        )  # fmt: skip


def _writes(t: Resource, ctx: ValidationContext) -> str | None:
    """The first state-changing effect of a tool (S6): sending messages or writing outside the run. An HTTP tool
    writes unless it only reads (GET/HEAD)."""
    from agentcanvas.validation.blast import tool_effects

    if t.type == "tool.http" and str(t.config.get("method", "GET")).upper() in ("GET", "HEAD"):
        return None
    return next((e for e, _ in tool_effects(t, ctx.registry) if e in ("external_write", "message_send")), None)


@rule
def agent_tools(ctx: ValidationContext) -> Iterator[Diagnostic]:
    for el in [*ctx.wf.nodes, *ctx.wf.resources]:
        m = ctx.manifest(el)
        if m is None or m.input("tools") is None:
            continue
        tools = ctx.wf.wired_into(el.id, "tools")
        for name, count in sorted(Counter(t.name for t in tools).items()):
            if count > 1:
                yield error("E031", f"'{el.name}' has tool '{name}' wired {count} times", node_id=el.id)
        models = ctx.wf.wired_into(el.id, "model")
        info = ctx.registry.model(str(models[0].config.get("model", ""))) if models else None
        if tools and info is not None and not info.tools:
            yield error("E030", f"'{el.name}' has tools but model '{info.id}' cannot call tools", node_id=el.id)
        if el.config.get("response_format") and info is not None and not info.structured_output:
            yield error(
                "E030",
                f"'{el.name}' asks for structured output but model '{info.id}' does not support it",
                node_id=el.id,
            )
        if isinstance(el, Resource) and not tools:
            continue  # a subagent without its own tools inherits the main agent's tools
        approve = el.config.get("approve_tools") or []
        approve = [t for t in approve if isinstance(t, str)] if isinstance(approve, list) else []  # schema: names
        names, known = set(m.builtin_tools), True
        for t in tools:
            if t.type == "mcp.server":
                offered = mcp_tools(t)
                known = known and offered is not None
                names |= {x["name"] for x in offered or []}
                destructive = {x["name"] for x in offered or [] if x.get("destructive")}
                for x in offered or []:
                    if x.get("destructive") and x["name"] not in approve:
                        yield warning(
                            "W002",
                            f"'{el.name}' can call destructive MCP tool '{x['name']}' ({t.name}) without approval",
                            node_id=el.id,
                            hint="add it to the tools that need approval",
                        )
                acting = [a for a in _acts(t, offered) if a not in approve and a not in destructive]
                if acting:
                    yield warning(
                        "W028",
                        f"'{el.name}' can click, type or submit through '{t.name}' without a person's approval "
                        f"({', '.join(acting)})",
                        node_id=el.id,
                        path="config.approve_tools",
                        hint="add these tools to the tools that need approval, so a person confirms each one",
                    )
            elif t.type == blocks.APP:  # a business app: a tool per action; writes ask a person by default
                for spec in blocks.tool_specs(t.name, t.config):
                    names.add(spec.name)
                    if spec.effect == "write" and not spec.needs_approval and spec.name not in approve:
                        yield warning(
                            "W060",
                            f"'{el.name}' can take the {spec.connector} action '{spec.action}' ({t.name}), which "
                            "changes something in the app, without a person's approval",
                            node_id=el.id,
                            hint=f"set '{t.name}' to ask a person before actions that change things, or add "
                            f"{spec.name} to the tools that need approval",
                        )
            elif (tm := ctx.manifest(t)) is not None and tm.builtin_tools:
                names |= set(tm.builtin_tools)  # e.g. memory tools: search_memory, save_memory
            else:
                names.add(t.name)
                if t.name not in approve and (effect := _writes(t, ctx)):
                    yield warning(
                        "W002",
                        f"'{el.name}' can call tool '{t.name}' ({effect.replace('_', ' ')}) without approval",
                        node_id=el.id,
                        hint="add it to the tools that need approval, or declare it read-only",
                    )
        for t in approve if known else []:
            if t not in names:
                yield error(
                    "E033",
                    f"'{el.name}' requires approval for '{t}', which is not wired to it",
                    node_id=el.id,
                    path="config.approve_tools",
                )


@rule
def mcp_pinned(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """E045: publishing pins an app connector's tools as "Browse tools" listed them (OWASP ASI04); a connector never
    browsed has nothing to pin. In the editor it is a note: draft runs are not pinned."""
    for r in ctx.wf.resources:
        discovered = r.config.get("discovered") if r.type == "mcp.server" else None
        if r.type != "mcp.server" or (isinstance(discovered, list) and any(isinstance(d, dict) for d in discovered)):
            continue
        yield (error if ctx.publishing else info)(
            "E045",
            f"'{r.name}': its tools were never browsed, so publishing has no reviewed tools to pin",
            node_id=r.id,
            hint="select the connector, click Browse tools and review its tools, then publish",
        )


def _acts(r: Resource, offered: list[dict] | None) -> list[str]:
    """The tools of a gallery connector that act for someone on a site (a browser's click, type, upload: the
    gallery's `acts`), as far as the block offers them (its browsed tools and tool filter)."""
    if r.config.get("transport") != "stdio":
        return []
    entry = gallery_connector(r.config)
    acts = [str(a) for a in (entry or {}).get("acts") or []]
    names = None if offered is None else {x.get("name") for x in offered}
    return [a for a in acts if names is None or a in names]


def mcp_tools(r: Resource) -> list[dict] | None:
    """Tools an MCP server offers, as cached by "Browse tools" (narrowed by the tool filter); None if unknown."""
    discovered = r.config.get("discovered")
    wanted = r.config.get("tool_filter") or []
    if not isinstance(discovered, list) or not discovered:
        return [{"name": n} for n in wanted] if wanted else None
    return [x for x in discovered if isinstance(x, dict) and (not wanted or x.get("name") in wanted)]


def _mw_key(r: Resource) -> str:
    """The upstream middleware `name` (create_agent rejects two middleware with the same name)."""
    if r.type == "mw.pii":
        return f"{r.type}[{r.config.get('pii_type')}]"
    if r.type == "mw.tool_call_limit":
        return f"{r.type}[{r.config.get('tool_name') or ''}]"
    return r.type


_DEEP_BUILTIN_MW = {"mw.summarization": "summarization"}
USER_SCOPED = {"backend.store", "tool.memory", "core.memory_recall", "core.memory_remember", "core.memory_forget"}


@rule
def middleware_stack(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """E035: the same middleware twice on one agent, or one the Deep Agent already has built in."""
    for el in [*ctx.wf.nodes, *ctx.wf.resources]:
        m = ctx.manifest(el)
        if m is None or m.input("middleware") is None:
            continue
        mws = ctx.wf.wired_into(el.id, "middleware")
        for key, count in sorted(Counter(_mw_key(r) for r in mws).items()):
            if count > 1:
                yield error("E035", f"'{el.name}' has middleware {key} wired {count} times", node_id=el.id)
        if el.type == "agent.deep":
            for r in mws:
                if r.type in _DEEP_BUILTIN_MW:
                    yield error(
                        "E035",
                        f"Deep Agent '{el.name}' already has {_DEEP_BUILTIN_MW[r.type]} built in; remove '{r.name}'",
                        node_id=el.id,
                    )
                if r.type == "mw.todo" and el.config.get("planning", True):
                    yield error(
                        "E035",
                        f"Deep Agent '{el.name}' has planning on, which already adds to-dos; remove '{r.name}'",
                        node_id=el.id,
                        hint="or turn planning off in the Deep Agent's settings",
                    )


@rule
def retry_inside_fallback(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W017: "Retry AI calls" connected after "Backup models" and set to carry on when retries run out answers the
    failure itself (an error message to the agent), so the backup models are never tried. The first add-on
    connected wraps the ones after it."""
    for el in [*ctx.wf.nodes, *ctx.wf.resources]:
        mws = ctx.wf.wired_into(el.id, "middleware")
        fallback = next((i for i, r in enumerate(mws) if r.type == "mw.model_fallback"), None)
        if fallback is None:
            continue
        for r in mws[fallback + 1 :]:
            if r.type == "mw.model_retry" and r.config.get("on_failure", "continue") != "error":
                yield warning(
                    "W017",
                    f"'{r.name}' answers the failure itself when its retries run out, so the backup models of "
                    f"'{mws[fallback].name}' on '{el.name}' are never tried",
                    node_id=r.id,
                    hint="set its 'When retries are exhausted' to error, or connect it before the backup models",
                )


@rule
def deep_agents(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """E032 subagents, E034 permission paths, E036 file mounts, E071 user-scoped folders."""
    has_user = any(f.source == "user" for f in ctx.wf.context.fields)
    for r in ctx.wf.resources:
        if r.type == "agent.subagent" and not str(r.config.get("description", "")).strip():
            yield error("E032", f"subagent '{r.name}' needs a description (when to delegate to it)", node_id=r.id)
    for el in [*ctx.wf.resources, *ctx.wf.nodes]:
        if el.type in USER_SCOPED and el.config.get("scope", "user") == "user" and not has_user:
            yield error(
                "E071",
                f"'{el.name}' is shared per user but the workflow has no context field with source 'user'",
                node_id=el.id,
                hint="add a context field (e.g. user_id) with source 'user': the editor has a button for it",
            )
    for n in ctx.wf.nodes:
        if n.type != "agent.deep":
            continue
        subs = ctx.wf.wired_into(n.id, "subagents")
        for name, count in sorted(Counter(s.name for s in subs).items()):
            if count > 1:
                yield error("E032", f"'{n.name}' has subagent '{name}' wired {count} times", node_id=n.id)
        yield from _permissions(n)
        backends = ctx.wf.wired_into(n.id, "backend")
        mounts = Counter(b.config.get("mount", "/memories/") for b in backends if b.type == "backend.store")
        for path, count in sorted(mounts.items()):
            if count > 1:
                yield error("E036", f"'{n.name}' mounts two folders at '{path}'", node_id=n.id)
        if sum(1 for b in backends if b.type == "backend.state") > 1:
            yield error("E036", f"'{n.name}' has more than one default file backend", node_id=n.id)


def _permissions(n: Node) -> Iterator[Diagnostic]:
    perms = n.config.get("permissions")
    for i, p in enumerate(perms if isinstance(perms, list) else []):
        for j, path in enumerate(p.get("paths", []) if isinstance(p, dict) else []):
            if not isinstance(path, str) or not path.startswith("/") or ".." in path or "~" in path:
                yield error(
                    "E034",
                    f"'{n.name}': permission path '{path}' must be absolute and must not contain '..' or '~'",
                    node_id=n.id,
                    path=f"config.permissions[{i}].paths[{j}]",
                )


@rule
def cost_budget_prices(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W015: a USD budget can only count models whose catalog entry has prices (backup models included)."""
    b = ctx.wf.settings.budget
    limits = (b.max_cost_usd, b.thread_max_cost_usd, b.daily_max_cost_usd, b.monthly_max_cost_usd) if b else ()
    if all(v is None for v in limits):
        return
    for r in ctx.wf.resources:
        if r.type != "model.chat":
            continue
        for model in [r.config.get("model", ""), *(r.config.get("fallbacks") or [])]:
            info = ctx.registry.model(str(model))
            if info is None or info.price_in_per_mtok is None or info.price_out_per_mtok is None:
                which = f"'{r.name}'" if model == r.config.get("model") else f"the backup model {model} of '{r.name}'"
                yield warning(
                    "W015",
                    f"{which} has no catalog price, so the USD budget does not count its calls",
                    node_id=r.id,
                    hint="an admin sets its price in Settings > Models (0 for a model on your own hardware), or use "
                    "a token budget",
                )


@rule
def sampling_refused(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W020: temperature, top_p or top_k on a model that refuses them (every Claude model, reasoning models such as
    GPT-5): a run leaves them out, since the provider would answer 400."""
    for r in ctx.wf.resources:
        if r.type != "model.chat":
            continue
        model = str(r.config.get("model", ""))
        info = ctx.registry.model(model)
        set_here = [k for k in SAMPLING if r.config.get(k) is not None]
        if set_here and ((info is not None and not info.sampling) or refuses(model)):
            yield warning(
                "W020",
                f"'{r.name}': {info.label if info else model} does not take {', '.join(set_here)}, so it is not sent",
                node_id=r.id,
                path=f"config.{set_here[0]}",
                hint="clear it; to steer the answers, say in the prompt how varied or exact they should be",
            )


@rule
def files_to_blind_model(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W025: the workflow has file or image fields (G-5) and an AI step's model cannot see images. The step still
    runs: a PDF is read as text (layout, tables as pictures and scans are lost), a Word document or text file is
    read as text, and an image is not shown at all."""
    from agentcanvas.filecontent import file_fields

    channels = [c.model_dump(mode="json", exclude_defaults=True) for c in ctx.wf.state.channels]
    for n in ctx.wf.nodes:
        if n.disabled or n.type not in ("core.llm", "core.agent"):
            continue
        shown = file_fields(channels, n.config.get("files"))
        models = ctx.wf.wired_into(n.id, "model")
        info = ctx.registry.model(str(models[0].config.get("model", ""))) if models else None
        if not shown or info is None or info.vision:
            continue
        yield warning(
            "W025",
            f"'{n.name}' shows {', '.join(shown)} to {info.label}, which cannot see images: images are left out and "
            "PDFs are read as plain text (layout and pictures are lost)",
            node_id=n.id,
            path="config.files",
            hint="pick a model that takes images, or narrow the step's files setting",
        )


@rule
def retiring_models(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W023: a model (or backup model) the provider stops serving on a known day; after it, every call fails."""
    from datetime import UTC, datetime

    today = datetime.now(UTC).date()
    for r in ctx.wf.resources:
        if r.type != "model.chat":
            continue
        for i, model in enumerate([r.config.get("model", ""), *(r.config.get("fallbacks") or [])]):
            info = ctx.registry.model(str(model))
            if info is None or info.retires is None:
                continue
            when = info.retires.isoformat()
            said = f"was retired on {when}" if info.retires <= today else f"retires on {when}"
            successor = (
                f"switch to {info.replacement}, which your organisation names as its replacement (Settings > Models)"
                if info.replacement
                else "pick its successor from the list (the provider names one)"
            )
            yield warning(
                "W023",
                f"'{r.name}': {info.label} {said}; calls to it fail from that day",
                node_id=r.id,
                path="config.model" if i == 0 else f"config.fallbacks[{i - 1}]",
                hint=successor,
            )


@rule
def backup_models(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W016: a model block's backup models (S26) should differ from it and from each other."""
    for r in ctx.wf.resources:
        if r.type != "model.chat":
            continue
        seen = {str(r.config.get("model", ""))}
        for i, model in enumerate(r.config.get("fallbacks") or []):
            if model in seen:
                yield warning(
                    "W016",
                    f"the backup model {model} of '{r.name}' is already tried before it",
                    node_id=r.id,
                    path=f"config.fallbacks[{i}]",
                    hint="pick a model from another provider, so an outage of one does not stop both",
                )
            seen.add(str(model))


@rule
def cheapest_of_models(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W024: a model block's `cheapest_of` list (G-8) only chooses among models a run can use and compare; its
    `route_by` (AIQ-06b) needs that list."""
    for r in ctx.wf.resources:
        if r.type != "model.chat":
            continue
        listed = r.config.get("cheapest_of")
        if r.config.get("route_by") in ("fastest", "best_quality") and not (isinstance(listed, list) and listed):
            yield warning(
                "W024",
                f"'{r.name}' picks by {r.config['route_by']}, but lists no models to pick from",
                hint="add models to its 'Use the cheapest of' list, or set 'Pick by' back to cheapest",
                node_id=r.id,
                path="config.route_by",
            )
        if not isinstance(listed, list):
            continue
        seen: set[str] = set()
        for i, model in enumerate(str(m) for m in listed):
            where = {"node_id": r.id, "path": f"config.cheapest_of[{i}]"}
            info, provider = ctx.registry.model(model), ctx.registry.provider(model.partition(":")[0])
            if model in seen:
                yield warning("W024", f"{model} is listed twice in the cheapest-of list of '{r.name}'", **where)
            elif provider is not None and provider.local:
                yield warning(
                    "W024",
                    f"{model} is a local model, which a run never picks by price (its server may be down)",
                    hint=f"list it among the backup models of '{r.name}' instead",
                    **where,
                )
            elif info is None or info.price_in_per_mtok is None or info.price_out_per_mtok is None:
                yield warning(
                    "W024",
                    f"{model} has no catalog price, so it is chosen only when no priced model in the list qualifies",
                    hint="an admin sets its price in Settings > Models",
                    **where,
                )
            seen.add(model)


@rule
def budget_not_exported(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W026: budget limits an export of the workflow does not enforce: every limit in a flow framework's code (the
    AgentCanvas runner enforces them, and the exported code has none), the conversation, day and month limits in a
    LangGraph project (its service checks each run on its own)."""
    langgraph = ctx.wf.framework == "langchain"
    found = unenforced_limits(ctx.wf, langgraph)
    if found:
        what = ", ".join(BUDGET_LIMITS[f] for f in found)
        where = "a LangGraph export" if langgraph else f"an export to {ctx.wf.framework}"
        yield warning(
            "W026",
            f"the budget's limits on {what} stop runs on AgentCanvas only: {where} does not enforce them",
            path="settings.budget",
            hint="set a spending cap at the model provider before running the export elsewhere (GAPS.md lists it)",
        )


@rule
def local_model_without_time_limit(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """W097 (publishing): a deployment on a local model (Ollama, LM Studio, vLLM on your own machine...) with no time
    limit of its own. A busy or hung local server never answers, and each run then holds its conversation and a slot
    of the run queue until the server's longest run (AGENTCANVAS_MAX_RUN_SECONDS, 6 hours by default) stops it."""
    if not ctx.publishing:
        return
    budget = ctx.wf.settings.budget
    if budget is not None and budget.max_seconds:
        return
    for r in ctx.wf.resources:
        model = r.config.get("model")
        if r.type != "model.chat" or not isinstance(model, str):
            continue
        provider = ctx.registry.provider(model.partition(":")[0])
        if provider is not None and provider.local:
            yield warning(
                "W097",
                f"'{r.name}' uses a local model and the workflow sets no time limit: if the model server stops "
                "answering, each run waits until the server's longest run stops it (6 hours by default)",
                node_id=r.id,
                path="settings.budget.max_seconds",
                hint="set Seconds per run in the workflow's budget",
            )
            return  # once: the limit is the workflow's
