"""Portability rules (S20, spec doc 12 §C.6 and doc 03): which framework can run each block.

The workflow's `framework` (and a block's optional `engine`, IR 1.2) must be installed adapters, and every block must
be one that framework can run, natively or by emulation, as its manifest (`registry/adapters/*.json`) says.

* P001 error — the framework is not installed, or cannot run this block (or the block cannot have an engine).
* P002 warning — the framework only emulates this block.
* P003 info — with more than one framework installed: which others this workflow could move to, and what blocks it.
* P004 info — a block is designed for another installed framework than the workflow's; it runs on the workflow's
  framework.
* P005 error — an Agent block designed for another agent framework (S21) uses something that framework cannot take.
* P006 warning — that agent framework is not installed on this server, so the block's runs fail.
* P007 warning — the workflow's framework does not apply node policies (retry, timeout, cache, error route).
* P008 warning — the workflow has file or image fields (G-5) and its framework does not show them to a model: only
  LangChain / LangGraph does, so on the others the file is carried as plain data.
* P009 warning — an export to the workflow's framework reaches models over the OpenAI API, and a model block's
  provider has no OpenAI-compatible address (Bedrock, Azure, Vertex AI, a server with no Base URL): the export stops.
* P010 warning — an Agent block's structured output schema is one the framework's code cannot write as classes
  (`anyOf`, `$ref`, ...): the agent answers in plain text there.
* P011 warning — a model block or the budget does something an export to the framework leaves out (backup models,
  the cheapest model, the answer cache, the time limit, the budget's limits). Runs here keep them.

An Agent block may name an agent framework (`designs.AGENT_FRAMEWORKS`, e.g. OpenAI Agents SDK) as its engine: the
workflow's framework then runs it as a step in that framework's own code, if it can (the `agent_designs` ability).
"""

from __future__ import annotations

from collections.abc import Iterator

from agentcanvas import designs
from agentcanvas.designs import managed
from agentcanvas.ir.models import BUDGET_LIMITS, unenforced_limits
from agentcanvas.registry import adapters
from agentcanvas.validation.engine import Diagnostic, ValidationContext, error, info, rule, warning

ENGINE_TYPES = {"core.llm", "core.agent", "agent.deep"}  # AI blocks a framework can design differently


@rule
def framework_runs_every_block(ctx: ValidationContext) -> Iterator[Diagnostic]:
    wf = ctx.wf
    installed = {m.id: m for m in adapters.installed()}
    target = installed.get(wf.framework)
    if target is None:
        names = ", ".join(m.label for m in installed.values())
        yield error(
            "P001",
            f"this workflow is designed for '{wf.framework}', which this server does not have (it has {names})",
            hint="Pick an installed framework in the workflow settings (click empty canvas → Framework).",
        )
        return
    for el in [*wf.nodes, *wf.resources]:
        level = target.support(el.type)
        if level == "unsupported":
            hint = target.notes.get(el.type)  # e.g. which framework can, when its manifest says
            yield error("P001", f"{target.label} cannot run '{el.type}' blocks", node_id=el.id, hint=hint)
        elif level == "emulated":
            how = target.notes.get(el.type, "it behaves differently there")
            yield warning("P002", f"{target.label} only emulates '{el.type}': {how}", node_id=el.id)
    for n in wf.nodes:
        if n.engine is None:
            continue
        if n.type not in ENGINE_TYPES:
            yield error("P001", f"only AI blocks can name a framework of their own, not '{n.type}'", node_id=n.id)
            continue
        if n.engine == wf.framework:  # e.g. an OpenAI agent in an OpenAI Agents SDK flow: native there
            continue
        if n.engine in designs.AGENT_FRAMEWORKS:
            yield from _designed(ctx, n, target)
            continue
        if n.engine == managed.ID:  # G-12: runs here as the workflow's own agent; the export is for the platform
            if n.type not in designs.DESIGN_TYPES:
                yield error("P001", f"only Agent blocks can be designed for {managed.PLATFORM.label}", node_id=n.id)
            else:
                yield info(
                    "P004",
                    f"designed for {managed.PLATFORM.label}; it runs on {target.label}, the workflow's framework, "
                    "and exports as files for `ant apply`",
                    node_id=n.id,
                )
            continue
        engine = installed.get(n.engine)
        if engine is None:
            yield error(
                "P001", f"this block is designed for '{n.engine}', which this server does not have", node_id=n.id
            )
        elif engine.support(n.type) == "unsupported":
            yield error("P001", f"{engine.label} cannot run '{n.type}' blocks", node_id=n.id)
        elif n.engine != wf.framework:
            yield info(
                "P004",
                f"designed for {engine.label}; it runs on {target.label}, the workflow's framework, until "
                "mixed-framework flows arrive",
                node_id=n.id,
            )


@rule
def portability_summary(ctx: ValidationContext) -> Iterator[Diagnostic]:
    installed = adapters.installed()
    if len(installed) < 2 or adapters.manifest(ctx.wf.framework) is None:
        return
    others = [p for p in adapters.portability(ctx.wf, installed) if p["adapter"] != ctx.wf.framework]
    if all(p["ok"] for p in others):
        return
    parts = []
    for p in others:
        if p["ok"]:
            parts.append(f"{p['label']}: ready")
        else:
            names = ", ".join(b["name"] for b in p["blockers"][:3]) + ("…" if len(p["blockers"]) > 3 else "")
            parts.append(f"{p['label']}: blocked by {names}")
    ready = sum(p["ok"] for p in others) + 1
    yield info("P003", f"runs on {ready} of {len(installed)} installed frameworks ({'; '.join(parts)})")


def _designed(ctx: ValidationContext, n, target: adapters.AdapterManifest) -> Iterator[Diagnostic]:
    """An Agent block designed for another agent framework (S21)."""
    fw = designs.AGENT_FRAMEWORKS[str(n.engine)]
    if n.type not in designs.DESIGN_TYPES:
        yield error("P001", f"only Agent blocks can be designed for {fw.label}", node_id=n.id)
        return
    if not target.has("agent_designs"):
        yield error("P001", f"{target.label} cannot run agents designed for {fw.label}", node_id=n.id)
        return
    for problem in designs.problems(fw.id, designs.design_for(ctx.wf, n)):
        yield error("P005", problem, node_id=n.id)
    if not designs.installed(fw.id):
        yield warning(
            "P006",
            f"{fw.label} is not installed on this server, so this agent's runs stop with an error",
            node_id=n.id,
            hint=f"Run `make framework FW={fw.id}` on the server to give {fw.label} an environment of its own, or "
            "export the flow to run it elsewhere.",
        )


POLICY_FRAMEWORKS = {"langchain"}  # frameworks that apply node policies (retry, timeout, cache, error route)


def _policy_names(p: object) -> list[str]:
    names = [("retry", "retry"), ("timeout", "timeout"), ("cache", "cache"), ("error_route", "error route")]
    return [label for attr, label in names if getattr(p, attr, None)]


@rule
def framework_shows_files(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """P008 warning: file and image fields reach models in LangChain / LangGraph runs and exports only."""
    wf = ctx.wf
    target = adapters.manifest(wf.framework)
    if target is None or wf.framework == "langchain":
        return
    from agentcanvas.filecontent import file_fields

    channels = [c.model_dump(mode="json", exclude_defaults=True) for c in wf.state.channels]
    files = file_fields(channels)
    if files and any(n.type in ENGINE_TYPES and not n.disabled for n in wf.nodes):
        yield warning(
            "P008",
            f"{target.label} does not show file or image fields ({', '.join(files)}) to a model: they are carried as "
            "plain data and no AI step reads the file",
            path="state.channels",
            hint="run this workflow on LangChain (Framework in the workflow settings) to have models see the files",
        )


@rule
def framework_applies_node_policies(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """P007 warning: the workflow's framework ignores node policies (2026-10-18 review). They used to be dropped
    without a word on CrewAI, Google ADK, the OpenAI Agents SDK, the flow-engine frameworks and Mastra."""
    wf = ctx.wf
    target = adapters.manifest(wf.framework)
    if target is None or wf.framework in POLICY_FRAMEWORKS:
        return
    if defaults := _policy_names(wf.settings.node_defaults):
        yield warning(
            "P007",
            f"{target.label} does not apply the workflow's default {', '.join(defaults)}: steps run once, with no "
            "time limit, and an error ends the run",
            path="settings.node_defaults",
        )
    for n in wf.nodes:
        if names := _policy_names(n.policies):
            yield warning(
                "P007",
                f"{target.label} does not apply this block's {', '.join(names)}: it runs once, with no time limit, "
                "and an error ends the run",
                node_id=n.id,
                path="policies",
            )


@rule
def export_keeps_the_models(ctx: ValidationContext) -> Iterator[Diagnostic]:
    """P009-P011 (2026-12-23 review, A2-A4): what an export to the workflow's framework would get wrong or leave out
    was said only in GAPS.md inside the zip, or not at all."""
    wf = ctx.wf
    target = adapters.manifest(wf.framework)
    if target is None or wf.framework == "langchain":
        return
    label = f"a {target.label} export"
    if wf.framework in adapters.OPENAI_API_EXPORTS:
        for r in wf.resources:
            if r.type != "model.chat":
                continue
            models = [str(r.config.get("model") or "")]
            if wf.framework in adapters.KEEPS_BACKUP_MODELS:  # else they are not exported (P011)
                models += [str(b) for b in r.config.get("fallbacks") or [] if b]
            for i, model in enumerate(models):
                if not model or not (
                    provider := adapters.unreachable_model(model, None if i else r.config.get("base_url"))
                ):
                    continue
                yield warning(
                    "P009",
                    f"{label} reaches models over the OpenAI API, and '{provider}' ({model}) has no OpenAI-compatible "
                    "address here: the export stops until it has one",
                    node_id=r.id,
                    path="config.base_url" if i == 0 else "config.fallbacks",
                    hint=f"{adapters.reach_hint(model).capitalize()}. Runs here are not affected.",
                )
    for n in wf.nodes:
        if n.type != "core.agent" or str(n.engine) in designs.AGENT_FRAMEWORKS:  # a designed agent: P005 says it
            continue
        schema = n.config.get("response_format")
        if isinstance(schema, dict) and schema and (why := designs.schema_problem(schema)):
            yield warning(
                "P010",
                f"{target.label} cannot take this structured output: the schema {why}, so the agent answers in plain "
                "text there",
                node_id=n.id,
                path="config.response_format",
                hint="Use an object whose fields are plain types, enums, arrays or nested objects (no anyOf or $ref), "
                "or run this workflow on LangChain.",
            )
    for r, text in adapters.model_gaps(wf, wf.framework, label):
        yield warning("P011", f"in {label}, {text} Runs here are not affected", node_id=r.id)
    if found := unenforced_limits(wf, langgraph=False):
        what = ", ".join(BUDGET_LIMITS[f] for f in found)
        yield warning(
            "P011",
            f"{label} does not enforce the workflow's budget ({what}): its runs are not stopped at a limit. Runs "
            "here are",
            path="settings.budget",
        )
