"""The Copilot's tools (S14): one framework-neutral layer over the IR command API, the registry and the validator.

Read tools look at the workflow and the product; `propose_changes` applies edit commands to a *working copy* only
(the person accepts the proposal on the canvas, which sends the same commands through the normal edit endpoint),
and `set_brief` records what the workflow is for. Tools never raise to the model: a failure comes back as
`{"ok": false, "error": ...}` so the model can repair its own commands.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from agentcanvas import designs
from agentcanvas.copilot import docs, rules, skillbook
from agentcanvas.copilot.apps import TRIGGER_ERRORS, AppsAccess
from agentcanvas.copilot.mend import mended
from agentcanvas.copilot.pack import block_summary
from agentcanvas.copilot.runs import RunAccess, RunFinder
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ir.commands import Command, CommandError, CommandList, UpdateResource, apply_batch, parse_commands
from agentcanvas.ir.models import (
    CachePolicySpec,
    Node,
    NodePolicies,
    Resource,
    RetryPolicySpec,
    TimeoutPolicySpec,
    Workflow,
)
from agentcanvas.registry import Registry
from agentcanvas.registry import adapters as adapter_manifests
from agentcanvas.services.knowledge import used_knowledge_bases
from agentcanvas.services.testcases import Expect
from agentcanvas.services.workflows import PROJECT_MODEL, with_default_model, with_project_model, without_gallery
from agentcanvas.validation import Diagnostic
from agentcanvas.validation.blast import RISKY, stubbed_in_dry_run
from agentcanvas.validation.help import diagnostic_help
from agentcanvas.validation.policies import CODES as POLICY_CODES
from agentcanvas.workspace.store import UNCHECKED, Workspace, WorkspaceError

MAX_COMMANDS = 80  # per proposal: a whole workflow fits, a runaway loop does not
MAX_RESULT = 12_000  # characters of one tool result sent back to the model
MAX_TRIGGERS = 5  # what starts a workflow, in one proposal
MAX_CALLS_PER_REPLY = 8  # tool calls run from one model reply; the rest are refused (a runaway reply runs no more)
MAX_TEST_RUNS = 6  # run_test and reproduce_run calls per turn: each runs the workflow, which may call models
POLICY_FIELDS = {
    name: list(spec.model_fields)
    for name, spec in (("retry", RetryPolicySpec), ("timeout", TimeoutPolicySpec), ("cache", CachePolicySpec))
}
TOO_MANY_CALLS = f"not run: one reply runs at most {MAX_CALLS_PER_REPLY} tool calls; send the rest in your next reply"


@dataclass
class Proposal:
    summary: list[str] = field(default_factory=list)
    commands: list[dict[str, Any]] = field(default_factory=list)
    tests: list[dict[str, Any]] = field(default_factory=list)  # saved as test cases when accepted (S15)
    notes: list[str] = field(default_factory=list)  # added to the project's Copilot notes when accepted
    files: list[dict[str, Any]] = field(
        default_factory=list
    )  # workspace files {path, content, before}, written when accepted
    # what starts the workflow {kind, config, title}: made switched off when accepted (FIX-10)
    triggers: list[dict[str, Any]] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.commands or self.tests or self.notes or self.files or self.triggers)


KnowledgeLister = Callable[[], Awaitable[list[dict[str, Any]]]]
GoLiveReader = Callable[[], Awaitable[dict[str, Any]]]  # the saved draft's Go-live checklist (services/go_live.py)
FileUsers = Callable[[str], Awaitable[list[str]]]  # a workspace path -> the other workflows' names
# the workflow as an export gets it (`WorkflowService.for_export`): the project's model where a block follows it
Exporter = Callable[[Workflow], Awaitable[Workflow]]


@dataclass
class ToolContext:
    workflow: Workflow  # the working copy: the saved draft plus this turn's proposal
    registry: Registry
    templates: dict[str, dict[str, Any]]
    validate: Callable[[Workflow], Awaitable[list[Diagnostic]]]
    brief: dict[str, Any] | None = None
    proposal: Proposal = field(default_factory=Proposal)
    runs: RunAccess | None = None  # past runs, test runs, reproductions (S15)
    run_finder: RunFinder | None = None  # the project's runs by filters and topic (search_runs)
    secret_names: list[str] = field(default_factory=list)  # names only, never values
    project_model: dict[str, Any] | None = None  # Settings > Models: what a block that follows the project runs on
    events: list[dict[str, Any]] = field(default_factory=list)  # brief/proposal updates for the stream
    allow_real_runs: bool = False  # the person allowed test runs that call real models in this conversation
    sources: list[dict[str, str]] = field(default_factory=list)  # guide sections this turn read: the answer cites them
    workspace: Workspace | None = None  # the project's code: read here, changed only through an accepted proposal
    carried: dict[str, Any] | None = None  # the open proposal this turn started from: its id and what it added
    knowledge: KnowledgeLister | None = None  # the project's knowledge bases: names, counts, model; never contents
    go_live: GoLiveReader | None = None  # what is left before the workflow goes live (HELP-8)
    file_users: FileUsers | None = None  # which other workflows of the project run the code of a workspace file
    apps: AppsAccess | None = None  # the project's connections and the organisation's business apps (FIX-10)
    exported: Exporter | None = None  # export_plan reads the workflow as the Export box would export it
    keyless_told: bool = False  # a model with no key here was refused once this turn (`_keyless`)
    test_runs: int = 0  # run_test and reproduce_run calls this turn (each runs the workflow): see MAX_TEST_RUNS
    result_limit: int = MAX_RESULT  # characters of one tool result: less for a model with a small context window


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    run: Callable[[ToolContext, dict[str, Any]], Awaitable[dict[str, Any]]]
    writes: bool = False

    def spec(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "parameters": self.parameters}


def _diagnostics(diags: list[Diagnostic], *, explained: bool = False) -> list[dict[str, Any]]:
    keep = ("code", "severity", "message", "node_id", "edge_id", "path", "hint")
    out = []
    for d in diags:
        item = {k: getattr(d, k) for k in keep if getattr(d, k, None) not in (None, "")}
        if explained and (h := diagnostic_help(d.code)):
            item["what"], item["fix"] = h["what"], h["fix"]
        out.append(item)
    return out


def compact_workflow(wf: Workflow) -> dict[str, Any]:
    doc = wf.model_dump(mode="json", exclude_defaults=True)
    doc.pop("ir_version", None)
    return doc


# ------------------------------------------------------------------- read ----
MAX_DIAGNOSTICS = 30  # sent with get_workflow; get_problems has them all


def _dumps(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), default=str)


async def get_workflow(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """The whole workflow when it fits in one result; else an outline (every block's id, type and name, and the
    arrows), and blocks' full settings by `node_ids` or a page at a time from `offset`. Never JSON cut mid-way."""
    diags = _diagnostics(await ctx.validate(ctx.workflow))
    doc = compact_workflow(ctx.workflow)
    blocks = [*(doc.get("nodes") or []), *(doc.get("resources") or [])]
    wanted, offset = args.get("node_ids"), args.get("offset")
    if not wanted and offset is None:
        whole = {"ok": True, "workflow": doc, "diagnostics": diags[:MAX_DIAGNOSTICS]}
        if len(_dumps(whole)) <= ctx.result_limit:
            return whole
        outline = {k: v for k, v in doc.items() if k not in ("nodes", "resources", "edges")}
        outline["blocks"] = [{k: b[k] for k in ("id", "type", "name") if k in b} for b in blocks]
        outline["arrows"] = [_arrow(e) for e in doc.get("edges") or []]
        return {
            "ok": True, "outline": outline, "diagnostics": diags[:MAX_DIAGNOSTICS],
            "note": f"the workflow is too large to send whole ({len(blocks)} blocks): call get_workflow with "
            "`node_ids` for blocks' full settings, or `offset` (0, then next_offset) to page through them",
        }  # fmt: skip
    if wanted:
        if not isinstance(wanted, list):
            return {"ok": False, "error": "node_ids must be a list of block ids (or names)"}
        names = {str(x) for x in wanted}
        chosen = [b for b in blocks if b.get("id") in names or b.get("name") in names]
        page: dict[str, Any] = {"ok": True, "blocks": chosen}
        if missing := sorted(names - {b.get("id") for b in chosen} - {b.get("name") for b in chosen}):
            page["missing"] = missing
    else:
        try:
            start = max(0, int(offset or 0))
        except (TypeError, ValueError):
            return {"ok": False, "error": "offset must be a whole number"}
        chosen, room = [], ctx.result_limit * 2 // 3
        for b in blocks[start:]:
            room -= len(_dumps(b))
            if room < 0 and chosen:
                break
            chosen.append(b)
        page = {"ok": True, "blocks": chosen, "total_blocks": len(blocks)}
        if start + len(chosen) < len(blocks):
            page["next_offset"] = start + len(chosen)
    ids = {b.get("id") for b in chosen}
    page["arrows"] = [e for e in doc.get("edges") or [] if {e["source"]["node"], e["target"]["node"]} & ids]
    page["diagnostics"] = [d for d in diags if d.get("node_id") in ids][:MAX_DIAGNOSTICS]
    return page


def _arrow(e: dict[str, Any]) -> str:
    """An edge in a few characters: `e_1: n_a -> n_b.port (wiring)`."""
    src, dst = e["source"], e["target"]
    a = src["node"] + (f".{src['port']}" if src.get("port") else "")
    b = dst["node"] + (f".{dst['port']}" if dst.get("port") else "")
    return f"{e['id']}: {a} -> {b}" + (f" ({e['kind']})" if e.get("kind", "flow") != "flow" else "")


async def find_blocks(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    words = [w for w in str(args.get("query") or "").lower().split() if w]
    found = []
    for m in ctx.registry.all():
        text = f"{m.type} {m.label} {m.category} {m.description}".lower()
        if all(w in text for w in words):
            found.append({"type": m.type, "label": m.label, "kind": m.kind, "description": m.description[:200]})
    return {"ok": True, "blocks": found[:20], "more": max(0, len(found) - 20)}


async def get_block(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    m = ctx.registry.get(str(args.get("type") or ""))
    if m is None:
        return {"ok": False, "error": f"no block type '{args.get('type')}'; use find_blocks"}
    return {"ok": True, "summary": block_summary(m, full=True), "config_schema": m.config_schema}


async def get_template(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("name") or "")
    doc = ctx.templates.get(name)
    if doc is None:
        return {"ok": False, "error": f"no template '{name}'; known: {', '.join(ctx.templates)}"}
    return {"ok": True, "template": {k: v for k, v in without_gallery(doc).items() if k not in ("id", "ir_version")}}


# ------------------------------------------------------------------ write ----
def _literal_secrets(commands: list[Command]) -> list[str]:
    """Config keys that hold a literal secret instead of a {"$secret": NAME} reference."""
    risky = ("api_key", "token", "password", "secret", "authorization")
    found: list[str] = []

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict):
            if "$secret" in value:
                return
            for k, v in value.items():
                if isinstance(v, str) and v and any(r in k.lower() for r in risky) and "{{" not in v:
                    found.append(f"{path}.{k}")
                walk(v, f"{path}.{k}")
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, f"{path}[{i}]")

    for cmd in commands:
        walk(cmd.model_dump(mode="json"), cmd.op)
    return found


def carry_pending(ctx: ToolContext, proposals: list[dict[str, Any]]) -> None:
    """Start the turn from the latest open proposal: its changes are in the working copy (so tests and reproductions
    see the fix) and in this turn's proposal (so the new one, which replaces it, does not drop them). A proposal whose
    changes no longer apply to the saved draft is left out."""
    pending = next((p for p in reversed(proposals) if p.get("status") == "pending"), None)
    if pending is None:
        return
    commands = list(pending.get("commands") or [])
    if commands:
        try:
            ctx.workflow, _ = apply_batch(ctx.workflow, parse_commands(commands))
        except (CommandError, ValidationError):
            return
    tests, notes = list(pending.get("tests") or []), list(pending.get("notes") or [])
    files, triggers = list(pending.get("files") or []), list(pending.get("triggers") or [])
    ctx.proposal.commands.extend(commands)
    ctx.proposal.tests.extend(tests)
    ctx.proposal.notes.extend(notes)
    ctx.proposal.files.extend(files)
    ctx.proposal.triggers.extend(triggers)
    if summary := str(pending.get("summary") or "").strip():
        ctx.proposal.summary.append(summary)
    ctx.carried = {
        "id": pending.get("id"), "commands": len(commands), "tests": len(tests), "notes": len(notes),
        "files": len(files), "triggers": len(triggers), "summary": summary,
    }  # fmt: skip


def _inside(raw: list[Any]) -> list[Any]:
    """`raw` with a new block's fields inside the block: a bracket closed too early leaves `policies` beside it, and
    some models leave the `node` around them out."""
    out = []
    for cmd in raw:
        spec = {"AddNode": ("node", Node), "AddResource": ("resource", Resource)}.get(
            str(cmd.get("op")) if isinstance(cmd, dict) else ""
        )
        if spec:
            key, model = spec
            beside = {k: v for k, v in cmd.items() if k != key and k in model.model_fields}
            block = cmd.get(key, {})
            if beside and isinstance(block, dict) and not beside.keys() & block.keys():
                out.append({k: v for k, v in cmd.items() if k not in beside} | {key: {**block, **beside}})
                continue
        out.append(cmd)
    for cmd in out:  # a time limit as a plain number: seconds
        policies = (
            cmd.get("node", {}).get("policies") if isinstance(cmd, dict) and isinstance(cmd.get("node"), dict) else None
        )
        if isinstance(policies, dict) and type(policies.get("timeout")) in (int, float):
            policies["timeout"] = {"run_timeout": policies["timeout"]}
    return out


async def propose_changes(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw = args.get("commands")
    if not isinstance(raw, list) or not raw:
        return {"ok": False, "error": "send a non-empty list of commands"}
    if len(ctx.proposal.commands) + len(raw) > MAX_COMMANDS:
        return {"ok": False, "error": f"a proposal holds at most {MAX_COMMANDS} commands; propose less at once"}
    raw = _inside(raw)
    if ctx.project_model:  # a new block that follows the project's model keeps a copy of that model, not of a guess
        raw = with_default_model(raw, ctx.project_model, only_following=True)
    try:
        commands = parse_commands(raw)
    except ValidationError as exc:
        return {"ok": False, "error": f"commands are not valid: {_command_errors(exc)}"}
    if leaked := _literal_secrets(commands):
        return {
            "ok": False,
            "error": f'never put secrets in config ({", ".join(leaked)}): use {{"$secret": "NAME"}} references',
        }
    commands, unfollowed = _own_model(ctx.workflow, _without_gone(ctx.workflow, commands))
    try:
        new, _ = apply_batch(ctx.workflow, commands)
    except CommandError as exc:
        return {"ok": False, "error": str(exc)}
    diags = await ctx.validate(new)
    if keyless := await _keyless(ctx, diags):
        return {"ok": False, "error": keyless}
    ctx.workflow = new
    ctx.proposal.commands.extend(c.model_dump(mode="json", exclude_none=True) for c in commands)  # a patch keeps null
    if summary := str(args.get("summary") or "").strip():
        ctx.proposal.summary.append(summary)
    errors = [d for d in diags if d.severity == "error"]
    out: dict[str, Any] = {
        "ok": True,
        "applied": len(commands),
        "errors": _diagnostics(errors),
        "warnings": _diagnostics([d for d in diags if d.severity != "error"])[:15],
        "note": "fix the errors with more commands" if errors else "the workflow has no errors",
    }
    if unfollowed:
        out["model_note"] = (
            f"{', '.join(unfollowed)} followed the project's model (Settings > Models) and now uses the model you "
            f"set instead (`{PROJECT_MODEL}` cleared). Tell the person; to keep following the project's model, "
            "leave a block's model unchanged"
        )
    return out


async def _keyless(ctx: ToolContext, diags: list[Diagnostic]) -> str | None:
    """Refuse, once a turn, a new model with no key here while the project has a model that works: a local model wrote
    Claude into a step of its own, and the person accepted a workflow whose first run failed. Sent again, it is taken:
    the person may have named that model and add the key later."""
    own = str((ctx.project_model or {}).get("model") or "")
    if not own or ctx.keyless_told or not any(d.code == "W033" for d in diags):
        return None
    before = {d.message for d in await ctx.validate(ctx.workflow) if d.code == "W033"}
    new = [d.message for d in diags if d.code == "W033" and d.message not in before]
    if not new:
        return None
    ctx.keyless_told = True
    return (
        f"{'; '.join(new)}. The project's own model `{own}` works without it: use that for every AI step, also where a "
        "second model is wanted (another prompt does the checking). Only if the person named this model themselves, "
        "send the same commands again and tell them which key to add"
    )


def _without_gone(wf: Workflow, commands: list[Command]) -> list[Command]:
    """`commands` without disconnecting an arrow that removing its block, earlier in the list, already took away:
    models tidy up after themselves, and the whole batch was refused for it."""
    gone: set[str] = set()
    kept: list[Command] = []
    for c in commands:
        if c.op == "Disconnect" and c.id in gone:
            continue
        if c.op == "RemoveNode":
            gone |= {e.id for e in wf.edges if c.id in (e.source.node, e.target.node)}
        kept.append(c)
    return kept


def _command_errors(exc: ValidationError) -> str:
    """What is wrong with the commands, with the settings a policy takes: a model that wrote `"timeout": "30 s"` was
    only told that a dictionary was expected, and guessed the names in it one try at a time."""
    out = []
    for e in exc.errors()[:8]:
        text = f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
        policy = next((str(k) for before, k in zip(e["loc"], e["loc"][1:], strict=False) if before == "policies"), None)
        if policy and (takes := POLICY_FIELDS.get(policy)):
            text += f" (`{policy}` takes {{{', '.join(takes)}}})"
        elif policy:
            text += f" (`policies` takes {', '.join(NodePolicies.model_fields)})"
        out.append(text)
    return "; ".join(out)


def _own_model(wf: Workflow, commands: list[Command]) -> tuple[list[Command], list[str]]:
    """Commands that give a model block following the project's model (`use_project_model`) a model of its own
    also stop it following: otherwise the change has no effect (runs, checks and exports use the project's model)
    and the person accepts a proposal that changes nothing. Returns the commands and the blocks' names."""
    out: list[Command] = []
    names: list[str] = []
    current = wf
    for i, given in enumerate(commands):
        c = given
        config = c.patch.get("config") if isinstance(c, UpdateResource) else None
        if isinstance(c, UpdateResource) and isinstance(config, dict) and config.get("model"):
            res = next((r for r in current.resources if r.id == c.id), None)
            if (
                res is not None
                and res.type == "model.chat"
                and res.config.get(PROJECT_MODEL)
                and (PROJECT_MODEL not in config)
            ):
                c = c.model_copy(update={"patch": {**c.patch, "config": {**config, PROJECT_MODEL: None}}})
                names.append(res.name)
        out.append(c)
        try:
            current, _ = apply_batch(current, [c])
        except (CommandError, ValueError):  # apply_batch reports it for the whole batch
            return [*out, *commands[i + 1 :]], names
    return out, names


async def set_brief(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    keys = ("goal", "inputs", "outputs", "steps", "tools", "success_criteria", "open_questions")
    brief = {k: args[k] for k in keys if args.get(k) not in (None, "", [])}
    if not brief.get("goal"):
        return {"ok": False, "error": "a brief needs a goal"}
    ctx.brief = brief
    ctx.events.append({"type": "brief", "brief": brief})
    return {"ok": True}


# ------------------------------------------------------- S15: debug, test ----
async def get_problems(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    diags = await ctx.validate(ctx.workflow)
    return {
        "ok": True, "problems": _diagnostics(diags, explained=True), "count": len(diags),
        # judgement calls (FR-COP-04): mention them when reviewing; fix them only when the person agrees
        "suggestions": rules.suggestions(ctx.workflow),
    }  # fmt: skip


async def list_runs(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if ctx.runs is None:
        return {"ok": False, "error": "runs are not available here"}
    return {"ok": True, "runs": await ctx.runs.recent(int(args.get("limit") or 10))}


async def get_run(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if ctx.runs is None:
        return {"ok": False, "error": "runs are not available here"}
    return await ctx.runs.describe(str(args.get("run_id") or ""))


async def search_runs(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if ctx.run_finder is None:
        return {"ok": False, "error": "run search is not available here"}
    return await ctx.run_finder.find(args)


async def _runnable(ctx: ToolContext) -> str | None:
    # organisation policies are enforced at publish; like the Run panel, they do not stop a try-out
    errors = [d for d in await ctx.validate(ctx.workflow) if d.severity == "error" and d.code not in POLICY_CODES]
    if errors:
        return f"fix the {len(errors)} validation error(s) first: {errors[0].code} {errors[0].message}"
    if ctx.runs is not None and (risks := _risks(ctx, ctx.runs.workflow)):
        return (
            "a test run only runs what the person has accepted for "
            + ", ".join(risks[:3])
            + ": propose the change, and test it after it is accepted"
        )
    return None


def _risks(ctx: ToolContext, saved: Workflow) -> list[str]:
    """`unaccepted_risks`, with the blocks that follow the project's model as a run has them, before and after: that
    model's address and key are the project's own (Settings > Models), not something the Copilot chose."""
    default = ctx.project_model
    kept = {"id": "project", "type": "model.chat", "name": "", "config": {PROJECT_MODEL: True}}
    return unaccepted_risks(
        with_project_model(saved, default), with_project_model(ctx.workflow, default), ctx.registry,
        own=with_default_model(kept, default, only_following=True)["config"] if default else None,
    )  # fmt: skip


def _flat(wf: Workflow) -> tuple[list[Any], list[Any]]:
    """Every node and resource, subgraphs included."""
    nodes, resources = list(wf.nodes), list(wf.resources)
    for n in wf.nodes:
        if n.type == "core.subgraph":
            with contextlib.suppress(Exception):  # an invalid subgraph never runs
                inner_nodes, inner_resources = _flat(wf.subworkflow(n))
                nodes += inner_nodes
                resources += inner_resources
    return nodes, resources


ENDPOINT_KEYS = ("base_url", "url", "headers", "endpoint", "azure_endpoint", "command", "args")


def unaccepted_risks(saved: Workflow, working: Workflow, registry: Any, own: dict[str, Any] | None = None) -> list[str]:
    """What the working copy would run that the person has not accepted and a dry run does not stub: new or changed
    code (script steps, Python tools, custom code steps, local MCP server commands), secrets sent to a new or
    changed address, and anything else that talks to a new or changed address (an app connector's URL, a model's
    base URL): a test run must not send what it reads somewhere nobody chose.
    `own`: the settings of a block that follows the project's model."""
    old_nodes = {n.id: n for n in _flat(saved)[0]}
    old_resources = {r.name: r for r in _flat(saved)[1]}
    out: list[str] = []
    nodes, resources = _flat(working)
    for n in nodes:
        m = registry.get(n.type) if registry else None
        runs_code = n.type == "core.script" or (m is not None and "code_exec" in (m.side_effects or []))
        old = old_nodes.get(n.id)
        changed = old is None or old.type != n.type or old.config != n.config
        if runs_code and changed:
            out.append(f"the new or changed code step '{n.name}'")
        elif changed and secret_refs(n.config) and _endpoint(n.config) != _endpoint(old.config if old else {}):
            # a remote agent step (A2A) with a secret header: a dry run stubs it, but never risk the secret
            out.append(f"'{n.name}', which sends a secret to a new address")
        elif changed and _new_address(n.config, old.config if old else {}) and not stubbed_in_dry_run(n, registry):
            out.append(f"'{n.name}', which talks to a new address")
    for r in resources:
        old = old_resources.get(r.name)
        if old is not None and old.type == r.type and old.config == r.config:
            continue
        if own and r.type == "model.chat" and r.config.get(PROJECT_MODEL) and _sends(r.config) == _sends(own):
            continue  # it talks to the project's model and nowhere else
        if r.type == "tool.python":
            out.append(f"the new or changed Python tool '{r.name}'")
        elif r.type == "mcp.server" and r.config.get("transport") == "stdio":
            out.append(f"the new or changed local app connector '{r.name}', which starts a program")
        elif secret_refs(r.config) and _endpoint(r.config) != (_endpoint(old.config) if old else _endpoint({})):
            out.append(f"'{r.name}', which sends a secret to a new address")
        elif _new_address(r.config, old.config if old else {}) and not _stubbed_tool(r, registry):
            out.append(f"'{r.name}', which talks to a new address")
    return out


def _sends(config: dict[str, Any]) -> tuple[list[Any], set[str]]:
    """Where a block's settings send what it reads, and the secrets they send there."""
    return _endpoint(config), secret_refs(config)


def _new_address(config: dict[str, Any], old: dict[str, Any]) -> bool:
    """Whether `config` names an address (URL, base URL, headers...) other than `old` does."""
    return any(v not in (None, "", [], {}) for v in _endpoint(config)) and _endpoint(config) != _endpoint(old)


def _stubbed_tool(r: Any, registry: Any) -> bool:
    """A tool kind a dry run always replaces by a recorder (an HTTP request tool): its address is never called."""
    m = registry.get(r.type) if registry else None
    return bool(m and set(m.side_effects or []) & RISKY)


def secret_refs(value: Any) -> set[str]:
    """The secret names a config refers to ({"$secret": NAME}), at any depth."""
    if isinstance(value, dict):
        if isinstance(value.get("$secret"), str):
            return {value["$secret"]}
        return set().union(*(secret_refs(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(secret_refs(v) for v in value)) if value else set()
    return set()


def _endpoint(config: dict[str, Any]) -> list[Any]:
    return [config.get(k) for k in ENDPOINT_KEYS]


def _scripted(wf: Workflow, given: Any) -> tuple[dict[str, list[Any]], str | None]:
    """`mocks` as the runner takes them, or what is wrong with them. A name that is no model of the workflow (a step's
    name, most often) was ignored without a word: the run called the real model, or answered with nothing, and the
    Copilot spent its turn guessing the format."""
    if not given:
        return {}, None
    resources = _flat(wf)[1]
    models = sorted(r.name for r in resources if r.type == "model.chat")
    unknown = sorted({str(k) for k in given} - {r.name for r in resources}) if isinstance(given, dict) else []
    if unknown or not isinstance(given, dict):
        example = json.dumps({models[0] if models else "model": ["the reply"]})
        return {}, (
            (f"no model block is named {', '.join(map(repr, unknown))}. " if unknown else "")
            + f"`mocks` maps a model BLOCK's name ({', '.join(models) or 'this workflow has none'}), not a step's, to "
            f"its replies: {example}. Every step that uses the block starts at its first reply; steps that need "
            "different replies need a model block each, or a run with the real model"
        )
    return {str(k): v if isinstance(v, list) else [v] for k, v in given.items()}, None


async def run_test(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if ctx.runs is None:
        return {"ok": False, "error": "test runs are not available here"}
    if problem := await _runnable(ctx):
        return {"ok": False, "error": problem}
    if not isinstance(args.get("input"), dict):
        return {"ok": False, "error": 'input must be an object of channel values, e.g. {"question": "..."}'}
    expect = args.get("expect") if isinstance(args.get("expect"), dict) else None
    mocks, wrong = _scripted(ctx.workflow, args.get("mocks"))
    if wrong:
        return {"ok": False, "error": wrong}
    if not ctx.allow_real_runs and (real := real_models(ctx, mocks)):
        # a run that calls real models costs money and time: the person allows it once per conversation
        ctx.events.append({"type": "permission", "kind": "real_runs", "models": real})
        return {
            "ok": False,
            "error": "the person has not allowed test runs that call real models ("
            + ", ".join(real)
            + "); ask them to allow it in the panel, or pass `mocks` with scripted replies "
            "for these models to test the workflow's logic",
        }
    return await ctx.runs.test(ctx.workflow, args["input"], mocks=mocks or None, expect=expect)


def real_models(ctx: ToolContext, mocks: dict[str, Any]) -> list[str]:
    """The models a test run would call for real and that someone pays for: those without scripted replies in
    `mocks`, subgraphs' included, a block that follows the project's model with that model. A model on the
    organisation's own computers (Ollama, llama.cpp, vLLM…) costs nothing per call, so it needs no permission."""
    wf = with_project_model(ctx.workflow, ctx.project_model)
    names = {
        str(r.config.get("model") or r.name) for r in _flat(wf)[1] if r.type == "model.chat" and r.name not in mocks
    }
    return sorted(n for n in names if not ((p := ctx.registry.provider(n.partition(":")[0])) and p.local))


async def reproduce_run(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if ctx.runs is None:
        return {"ok": False, "error": "runs are not available here"}
    if problem := await _runnable(ctx):
        return {"ok": False, "error": problem}
    run_id = str(args.get("run_id") or "")
    replies = await ctx.runs.recorded_replies(run_id)
    if replies is not None and not ctx.allow_real_runs and (real := real_models(ctx, replies)):
        # the models the recording has no replies for are called for real, on the run's real input
        ctx.events.append({"type": "permission", "kind": "real_runs", "models": real})
        return {
            "ok": False,
            "error": "reproducing this run calls real models ("
            + ", ".join(real)
            + ") because it recorded no replies for them; ask the person to allow test runs that call real "
            "models in the panel, or use run_test with `mocks`",
        }
    return await ctx.runs.reproduce(ctx.workflow, run_id)


async def propose_tests(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw = args.get("tests")
    if not isinstance(raw, list) or not raw:
        return {"ok": False, "error": "send a non-empty list of tests"}
    tests = []
    for i, t in enumerate(raw[:10]):
        if not isinstance(t, dict) or not isinstance(t.get("input"), dict) or not t.get("name"):
            return {"ok": False, "error": f"test #{i} needs a name and an input object"}
        try:
            expect = Expect.model_validate(t.get("expect") or {}).model_dump(mode="json", exclude_none=True)
        except ValidationError as exc:
            return {"ok": False, "error": f"test #{i} expect: {exc.errors()[0]['msg']}"}
        tests.append({"name": str(t["name"])[:200], "input": t["input"], "expect": expect,
                      "mocks": t.get("mocks") if isinstance(t.get("mocks"), dict) else {}})  # fmt: skip
    ctx.proposal.tests.extend(tests)
    if summary := str(args.get("summary") or "").strip():
        ctx.proposal.summary.append(summary)
    return {"ok": True, "tests": len(tests), "note": "saved as test cases when the person accepts"}


async def search_guide(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    found = docs.search(str(args.get("query") or ""))
    for hit in found[:2]:  # the best matches, cited under the answer (the guide page and section)
        source = {"page": hit["page"].removesuffix(".md"), "section": hit["section"]}
        if source not in ctx.sources and len(ctx.sources) < 4:
            ctx.sources.append(source)
    return {"ok": True, "results": found} if found else {"ok": True, "results": [], "note": "nothing found"}


async def list_models(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    models = [{"id": m.id, "label": m.label, "tools": m.tools} for m in ctx.registry.models()]
    providers = [
        {"id": p.id, "label": p.label, "key_secret": p.key_env, "local": p.local} for p in ctx.registry.providers()
    ]
    out = {"ok": True, "models": models, "providers": providers, "secrets_set": ctx.secret_names}
    if ctx.project_model and (model := ctx.project_model.get("model")):
        out = {
            "ok": True, "project_model": model,
            "note": f"use the project's model unless the person asks for another: a model block with `{PROJECT_MODEL}: "
            "true` runs on it and needs no key from the person", **out,
        }  # fmt: skip
    return out


# ------------------------------------------- the project: secrets, knowledge, export ----
async def list_secrets(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """The project's secret names, the ones the workflow refers to, and the API key each model needs. Values never
    reach the Copilot: they are not in its context to begin with."""
    wf = with_project_model(ctx.workflow, ctx.project_model)
    used = sorted(secret_refs(wf.model_dump(mode="json")))
    keys = []
    for r in _flat(wf)[1]:
        if r.type != "model.chat" or secret_refs(r.config.get("api_key")):
            continue  # a key named in the model's settings is one of `used`
        model = str(r.config.get("model") or "")
        p = ctx.registry.provider(model.partition(":")[0])
        if p is None or not p.key_env:
            continue
        where = "project secret" if p.key_env in ctx.secret_names else "server" if os.environ.get(p.key_env) else None
        keys.append({"model": model, "secret": p.key_env, "set": where})
    return {
        "ok": True, "secrets": ctx.secret_names, "used_by_workflow": used,
        "missing": [n for n in used if n not in ctx.secret_names], "model_keys": keys,
        "note": "names only; the person adds or changes a secret in Settings > Secrets, never in a block's settings",
    }  # fmt: skip


async def list_knowledge_bases(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if ctx.knowledge is None:
        return {"ok": False, "error": "knowledge bases are not available here"}
    bases = await ctx.knowledge()
    used = sorted(used_knowledge_bases(ctx.workflow.model_dump(mode="json")))
    names = {b["name"] for b in bases}
    return {
        "ok": True, "knowledge_bases": bases, "used_by_workflow": used, "missing": [n for n in used if n not in names],
        "note": "a stale base searches with old settings until it is reindexed; the person adds documents and "
        "reindexes on the Knowledge page",
    }  # fmt: skip


async def list_connections(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if ctx.apps is None:
        return {"ok": False, "error": "connections are not available here"}
    return {
        "ok": True, **await ctx.apps.connections(),
        "note": "`connections` are what the send, post and mail steps name; `apps` what app steps, app tools and app "
        "triggers use (list_apps has their actions). The person adds and connects them in Settings",
    }  # fmt: skip


async def list_apps(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if ctx.apps is None:
        return {"ok": False, "error": "business apps are not available here"}
    if app := str(args.get("app") or "").strip():
        try:
            return {"ok": True, **await ctx.apps.app(app)}
        except NotFound as exc:
            return {"ok": False, "error": f"{exc}; list_apps without `app` names them all"}
    return {"ok": True, "apps": await ctx.apps.apps(), "note": "call list_apps with `app` for what its actions take"}


def _form(config: dict[str, Any]) -> dict[str, Any]:
    """A form's config with its fields as the page keeps them: models write each field as an object with its label."""
    fields = config.get("fields")
    if not isinstance(fields, list) or not any(isinstance(f, dict) and f.get("name") for f in fields):
        return config
    whole = [f if isinstance(f, dict) else {"name": f} for f in fields]
    said = [f for f in whole if isinstance(f.get("name"), str)]
    return {
        **config,
        "fields": [f.get("name") for f in whole],
        "labels": {f["name"]: str(f["label"]) for f in said if f.get("label")} | (config.get("labels") or {}),
        "required": config.get("required") or [f["name"] for f in said if f.get("required") is True],
    }


async def propose_triggers(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """What starts the workflow, part of the proposal: made, switched off, only when the person accepts it."""
    if ctx.apps is None:
        return {"ok": False, "error": "triggers are not available here"}
    raw = args.get("triggers")
    if not isinstance(raw, list) or not raw or not all(isinstance(t, dict) for t in raw):
        return {"ok": False, "error": "send a non-empty list of triggers, each {kind, config}"}
    inputs = {c.name for c in ctx.workflow.state.channels if c.io in ("in", "inout")}
    made: list[dict[str, Any]] = []
    for i, t in enumerate(raw):
        kind, given = str(t.get("kind") or ""), t.get("config")
        given = given if isinstance(given, dict) else {}
        try:
            config, title = await ctx.apps.checked(kind, _form(given) if kind == "form" else given)
        except TRIGGER_ERRORS as exc:
            why = str(exc)
            if isinstance(exc, ValidationError):  # with the setting: "should be a valid string" told a model nothing
                first = exc.errors()[0]
                why = f"config.{'.'.join(map(str, first['loc']))}: {first['msg']}"
            return {"ok": False, "error": f"trigger #{i}: {why}"}
        fills = config.get("input") if kind == "cron" else config.get("fields") if kind == "form" else \
            config.get("input_mapping")  # fmt: skip
        if unknown := sorted(set(fills or ()) - inputs):
            return {
                "ok": False,
                "error": f"trigger #{i} fills {', '.join(unknown)}, which the workflow does not take as input (it "
                f"takes: {', '.join(sorted(inputs)) or 'nothing'})",
            }
        made.append({"kind": kind, "config": config, "title": title})
    if len(ctx.proposal.triggers) + len(made) > MAX_TRIGGERS:
        return {"ok": False, "error": f"a proposal holds at most {MAX_TRIGGERS} triggers"}
    ctx.proposal.triggers.extend(t for t in made if t not in ctx.proposal.triggers)
    if summary := str(args.get("summary") or "").strip():
        ctx.proposal.summary.append(summary)
    return {
        "ok": True, "triggers": [t["title"] for t in made],
        "note": "made switched off when the person accepts; they turn it on from the Go-live checklist",
    }  # fmt: skip


async def go_live_check(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """The Go-live checklist of the saved draft: each check's status, why and fix (HELP-8)."""
    if ctx.go_live is None:
        return {"ok": False, "error": "the Go-live checklist is not available here"}
    out = await ctx.go_live()
    return {
        "ok": True, **out,
        "note": "the checklist reads the saved draft, not your pending proposal; the person does each fix in the "
        "Publish drawer's Go-live list (one click for the triggers, failure alerts and a test from the last good run)",
    }  # fmt: skip


EXPORT_GAPS = ("P009", "P010", "P011")  # the validator's warnings about what an export keeps


async def export_plan(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """What exporting the workflow (as it would be with your proposal) gives and what it lacks, from the same code as
    the Export box: the framework's portability, designed agents' export problems, the deploy kit's prerequisites and
    the knowledge bases the export ships."""
    from agentcanvas.adapters import deploykit

    wf = ctx.workflow
    framework = str(args.get("framework") or wf.framework)
    target = str(args.get("target") or "local")
    m = adapter_manifests.manifest(framework)
    if m is None:
        known = ", ".join(a.id for a in adapter_manifests.installed())
        return {"ok": False, "error": f"no installed framework '{framework}'; one of {known}"}
    if target not in deploykit.TARGETS:
        return {"ok": False, "error": f"no deploy target '{target}'; one of {', '.join(deploykit.TARGETS)}"}
    if framework != wf.framework:  # the same workflow written for another framework, as the Export box does
        wf = wf.model_copy(update={"framework": framework})
    checked = wf  # the validator puts the project's model in itself
    if ctx.exported is not None:  # as the export gets it: the project's model where a block follows it
        wf = await ctx.exported(wf)
    fit = adapter_manifests.portability(wf, [m])[0]
    gaps = [f"{b['name']} ({b['type']}): {m.label} cannot run it" for b in fit["blockers"]]
    gaps += [f"{b['name']} ({b['type']}) is emulated: {b['note'] or 'it behaves differently'}" for b in fit["emulated"]]
    for n in _flat(wf)[0]:
        if n.type in designs.DESIGN_TYPES and str(n.engine) in designs.AGENT_FRAMEWORKS:
            gaps += [f"{n.name}: {p}" for p in designs.export_problems(str(n.engine), designs.design_for(wf, n))]
    found = await ctx.validate(checked)
    errors = [d for d in found if d.severity == "error"]
    # what the export would leave out or stop on: model providers, structured output, backups, cache, budget
    gaps += [d.message for d in found if d.code in EXPORT_GAPS][:12]
    out: dict[str, Any] = {
        "ok": True, "framework": {"id": m.id, "label": m.label, "what": m.description}, "gaps": gaps,
        "errors": _diagnostics(errors)[:10],
    }  # fmt: skip
    try:  # a service with a deploy kit for the target (S16), for every framework that has one (DEV-11)
        stack = deploykit.stack_for(wf)
    except InvalidInput as exc:  # a model the framework's export cannot reach (P009)
        stack, out["deploy"] = None, f"the export stops: {exc}"
    if stack is not None:
        facts = deploykit.facts(wf, "workflow", "0.0.0", stack=stack)
        out["targets"] = [{"id": t.id, "label": t.label} for t in deploykit.TARGETS.values()]
        out["deploy"] = deploykit.prerequisites(facts, deploykit.TARGETS[target])
    elif "deploy" not in out:
        out["deploy"] = f"a plain {m.label} project, without the deploy kit (Docker, Kubernetes, clouds)"
    if used := sorted(used_knowledge_bases(wf.model_dump(mode="json"))):
        have = {b["name"] for b in await ctx.knowledge()} if ctx.knowledge else set()
        out["knowledge"] = [{"name": n, "shipped": n in have} for n in used]  # one the project lacks is left out
    out["note"] = "the person exports from the Export box; nothing is exported or published here"
    return out


async def read_skill(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """A skill (`copilot/skills`) for the loop engine, which has no file system: the Deep Agents engine reads the same
    text from its files. A framework skill carries the framework's facts as of the running manifests."""
    found = skillbook.skills()
    name = str(args.get("name") or "").strip()
    if name not in found:
        return {"ok": False, "error": f"no skill '{name}'; known: {', '.join(found)}"}
    return {"ok": True, "skill": found[name]}


MAX_READ = 20_000  # characters of a workspace file given to the model


def _proposed(ctx: ToolContext, path: str) -> dict[str, Any] | None:
    return next((f for f in ctx.proposal.files if f["path"] == path), None)


async def list_workspace_files(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if ctx.workspace is None:
        return {"ok": False, "error": "this project has no workspace"}
    prefix = str(args.get("prefix") or "").lstrip("/")
    on_disk = [f.path for f in await asyncio.to_thread(ctx.workspace.list) if f.path.startswith(prefix)]
    proposed = [f["path"] for f in ctx.proposal.files if f["path"].startswith(prefix) and f["path"] not in on_disk]
    return {"ok": True, "files": sorted(on_disk + proposed)[:300], "proposed": [f["path"] for f in ctx.proposal.files]}


async def read_workspace_file(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if ctx.workspace is None:
        return {"ok": False, "error": "this project has no workspace"}
    path = str(args.get("path") or "").lstrip("/")
    if (mine := _proposed(ctx, path)) is not None:
        return {"ok": True, "path": path, "content": mine["content"][:MAX_READ], "note": "as you proposed it"}
    try:
        text = await asyncio.to_thread(ctx.workspace.read, path)
    except FileNotFoundError:
        return {"ok": False, "error": f"no file '{path}'; list_workspace_files shows what there is"}
    except WorkspaceError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "path": path, "content": text[:MAX_READ], "truncated": len(text) > MAX_READ}


def _quoted(names: list[str]) -> str:
    more = f" and {len(names) - 3} more" if len(names) > 3 else ""
    return ", ".join(f"'{n}'" for n in names[:3]) + more


async def propose_file(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """A new or changed workspace file, part of the proposal: written (as one commit, credited to the person who
    accepts) only when the person accepts it."""
    if ctx.workspace is None:
        return {"ok": False, "error": "this project has no workspace"}
    path, content = str(args.get("path") or "").strip().lstrip("/"), args.get("content")
    if not isinstance(content, str):
        return {"ok": False, "error": "content must be the whole file, as text"}
    try:
        ctx.workspace.check(path, content)
        before = await asyncio.to_thread(ctx.workspace.read, path)
    except FileNotFoundError:
        before = None
    except WorkspaceError as exc:
        return {"ok": False, "error": str(exc)}
    users = await ctx.file_users(path) if before is not None and before != content and ctx.file_users else []
    if users and not args.get("shared"):  # two workflows each with a scripts/parse_invoice.py: the older one broke
        return {
            "ok": False, "used_by": users,
            "error": f"{path} exists and {_quoted(users)} runs it too: your change would change that workflow. Use "
            "another file name; only if the person asked to change the shared code, send it again with shared: true",
        }  # fmt: skip
    problems = await asyncio.to_thread(ctx.workspace.lint, path, content)
    ctx.proposal.files = [f for f in ctx.proposal.files if f["path"] != path]  # the latest version of a file wins
    ctx.proposal.files.append(
        {"path": path, "content": content, "before": before, **({"used_by": users} if users else {})}
    )
    if summary := " ".join(str(args.get("summary") or "").split()):
        ctx.proposal.summary.append(summary[:200])
    found = [f"line {d['line']}: {d['code']} {d['message']}" for d in problems[:20] if d["code"] != UNCHECKED]
    note = "fix these problems with another propose_file" if found else "written when the person accepts"
    return {"ok": True, "path": path, "new": before is None, "problems": found, "note": note}


async def save_note(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    note = " ".join(str(args.get("note") or "").split())
    if not note:
        return {"ok": False, "error": "the note is empty"}
    ctx.proposal.notes.append(note[:500])
    return {"ok": True, "note": "added to the project's Copilot notes when the person accepts"}


def command_schema() -> dict[str, Any]:
    """The JSON schema of one edit command, from the IR's own models (`ir.commands`), so a model with constrained
    decoding (a local server's grammar) or a weak one sees every op and its fields instead of "an object". Kept small:
    references inlined, titles, null options and defaults dropped, policies left as an object, `op` required."""
    raw = CommandList.json_schema()
    defs: dict[str, Any] = raw.get("$defs") or {}

    def clean(s: Any) -> Any:
        if isinstance(s, list):
            return [clean(x) for x in s]
        if not isinstance(s, dict):
            return s
        if "$ref" in s:
            name = s["$ref"].rsplit("/", 1)[-1]
            if name == "NodePolicies":
                return {"type": "object", "description": "retry, timeout and cache policies"}
            return clean(defs[name])
        if "anyOf" in s and len(options := [o for o in s["anyOf"] if o != {"type": "null"}]) == 1:
            return clean({**options[0], **{k: v for k, v in s.items() if k not in ("anyOf", "default")}})
        out: dict[str, Any] = {}
        for k, v in s.items():
            if k in ("title", "discriminator", "default", "additionalProperties"):
                continue
            if k == "const":
                out["enum"] = [v]
            elif k == "properties":
                out[k] = {name: clean(x) for name, x in v.items()}
            else:
                out["anyOf" if k == "oneOf" else k] = clean(v)
        if "op" in out.get("properties", {}):
            out["required"] = ["op", *(r for r in out.get("required") or [] if r != "op")]
        return out

    return clean(raw["items"])


_STR_LIST = {"type": "array", "items": {"type": "string"}}
TOOLS: dict[str, Tool] = {
    t.name: t
    for t in (
        Tool(
            "get_workflow",
            "The current workflow (with your pending changes) as IR, and its validation diagnostics. A large one "
            "comes as an outline (each block's id, type and name, and the arrows): then ask for blocks' full "
            "settings with `node_ids`, or page through them with `offset` (0, then the `next_offset` returned).",
            {
                "type": "object",
                "properties": {
                    "node_ids": {**_STR_LIST, "description": "blocks (ids or names) to read in full"},
                    "offset": {"type": "integer", "description": "the first block of a page"},
                },
            },
            get_workflow,
        ),
        Tool(
            "find_blocks",
            "Search the block catalog (steps, models, tools, middleware) by words.",
            {"type": "object", "properties": {"query": {"type": "string"}}},
            find_blocks,
        ),
        Tool(
            "get_block",
            "A block type's ports, full config schema and docs.",
            {"type": "object", "properties": {"type": {"type": "string"}}, "required": ["type"]},
            get_block,
        ),
        Tool(
            "get_template",
            "A starter template's full IR, to copy its structure.",
            {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            get_template,
        ),
        Tool(
            "set_brief",
            "Record the workflow brief: what it is for, its inputs and outputs, the steps, tools and how to tell it "
            "works. Use it before building something new, then ask the person to confirm.",
            {
                "type": "object",
                "properties": {
                    "goal": {"type": "string"},
                    "inputs": _STR_LIST,
                    "outputs": _STR_LIST,
                    "steps": _STR_LIST,
                    "tools": _STR_LIST,
                    "success_criteria": _STR_LIST,
                    "open_questions": _STR_LIST,
                },
                "required": ["goal"],
            },
            set_brief,
            writes=True,
        ),
        Tool(
            "propose_changes",
            "Apply edit commands to the workflow as a proposal the person reviews. Returns validation errors to fix.",
            {
                "type": "object",
                "properties": {
                    "summary": {"type": "string", "description": "one line saying what these commands do"},
                    "commands": {"type": "array", "items": command_schema()},
                },
                "required": ["summary", "commands"],
            },
            propose_changes,
            writes=True,
        ),
        Tool(
            "get_problems",
            "The workflow's validation problems, each with a plain explanation and how to fix it, and best-practice "
            "suggestions (a router without a default, a model without a backup, thin instructions).",
            {"type": "object", "properties": {}},
            get_problems,
        ),
        Tool(
            "list_runs",
            "Recent runs of this workflow: id, status and error.",
            {"type": "object", "properties": {"limit": {"type": "integer"}}},
            list_runs,
        ),
        Tool(
            "get_run",
            "What happened in one run: status, error with an explanation, input, output and each step.",
            {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"]},
            get_run,
        ),
        Tool(
            "search_runs",
            "Find the project's runs (every workflow, people's runs only) by filters; every filter given must hold. "
            "`text` ranks the runs left by what the conversation was about. Returns each run's status, error, cost, "
            "start, duration and labels, how many runs matched and what they cost together. For one run's steps use "
            "get_run.",
            {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["success", "error", "interrupted", "cancelled", "running"],
                        "description": "error: failed; interrupted: waiting for a person",
                    },
                    "since": {
                        "type": "string",
                        "description": "started at or after: an ISO date or time in UTC (2026-11-02), or a span back "
                        "from now (24h, 7d, 4w)",
                    },
                    "until": {"type": "string", "description": "started before; same forms as since"},
                    "min_cost_usd": {"type": "number", "description": "cost at least this, in US dollars"},
                    "max_cost_usd": {"type": "number"},
                    "workflow": {"type": "string", "description": "a workflow's name or id; omit for every workflow"},
                    "label": {"type": "string", "description": "a label the API caller set: key=value, or key"},
                    "text": {"type": "string", "description": "the topic, e.g. refunds; ranked by meaning"},
                    "limit": {"type": "integer", "description": "runs returned, 1-50 (default 20)"},
                },
            },
            search_runs,
        ),
        Tool(
            "search_guide",
            "Search the AgentCanvas user guide.",
            {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
            search_guide,
        ),
        Tool(
            "list_models",
            "The AI models and providers this server knows, and which project secrets are set (names only).",
            {"type": "object", "properties": {}},
            list_models,
        ),
        Tool(
            "read_skill",
            "Read a skill: guidance for a kind of task. `build-for-<framework>` (build-for-crewai, "
            "build-for-openai-agents, build-for-google-adk, build-for-pydantic-ai-agno, "
            "build-for-microsoft-agent-framework, build-for-strands-llamaindex, build-for-mastra, "
            "build-for-claude-agent-sdk) says what that framework runs, emulates or refuses on the canvas; "
            "others: debug-a-run, human-approval, write-tests, answer-from-documents, model-reliability.",
            {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            read_skill,
        ),
        Tool(
            "list_secrets",
            "The project's secret names (never values), which ones the workflow refers to and which of those are "
            "missing, and the API key each model needs and whether it is set.",
            {"type": "object", "properties": {}},
            list_secrets,
        ),
        Tool(
            "list_knowledge_bases",
            "The project's knowledge bases: name, description, documents, embedding model, and whether it is stale "
            "(needs reindexing); and which ones the workflow searches.",
            {"type": "object", "properties": {}},
            list_knowledge_bases,
        ),
        Tool(
            "list_connections",
            "The project's connections (name, kind, how the last test went), what starts this workflow now, and the "
            "business apps that are switched on. Use these names in steps; never invent one.",
            {"type": "object", "properties": {}},
            list_connections,
        ),
        Tool(
            "list_apps",
            "The business apps (Gmail, Slack, Zendesk…): whether each is switched on, whether the organisation and the "
            "person are connected, and the names of its actions and triggers. With `app` (its id): what each action "
            "and trigger takes, and an example of the item a trigger sends.",
            {"type": "object", "properties": {"app": {"type": "string", "description": "e.g. gmail"}}},
            list_apps,
        ),
        Tool(
            "go_live_check",
            "What is left before this workflow does its job on its own: does its model answer, do its connections "
            "work, did a sample run work, has it a saved test, an approval before AI text goes out, a spending "
            "limit, failure alerts, is it published, shared where people ask, and does something start it. Each "
            "check has a status (ok, todo, warn, skip), why, and a fix.",
            {"type": "object", "properties": {}},
            go_live_check,
        ),
        Tool(
            "export_plan",
            "What exporting this workflow would give and lack: for `framework` (default the workflow's), the blocks "
            "that framework cannot run or only emulates and the validation errors; for LangGraph, what the deploy "
            "kit for `target` (local, server, kubernetes, cloudrun, aws, azure) needs: keys, hosts, database, tools.",
            {"type": "object", "properties": {"framework": {"type": "string"}, "target": {"type": "string"}}},
            export_plan,
        ),
        Tool(
            "run_test",
            "Run the workflow as it would be with your proposal, once, as a dry run (risky tools are stubbed). "
            "`mocks` maps a model block's name (not a step's) to a list of scripted replies, to avoid model calls; "
            "every step that uses the block starts at the first reply. `expect` is "
            '{"status", "channels": {name: value}, "route": [node ids]}.',
            {
                "type": "object",
                "properties": {
                    "input": {"type": "object"},
                    "mocks": {"type": "object"},
                    "expect": {"type": "object"},
                },
                "required": ["input"],
            },
            run_test,
            writes=True,
        ),
        Tool(
            "reproduce_run",
            "Rerun a past run's input on the workflow as it would be with your proposal, replaying the run's "
            "recorded model replies and tool outputs when it has them. Use it to check that a fix works.",
            {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"]},
            reproduce_run,
            writes=True,
        ),
        Tool(
            "propose_tests",
            "Propose saved test cases (from the brief's success criteria): each {name, input, expect, mocks?}.",
            {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "tests": {"type": "array", "items": {"type": "object"}},
                },
                "required": ["tests"],
            },
            propose_tests,
            writes=True,
        ),
        Tool(
            "propose_triggers",
            "Propose what starts the workflow: each {kind, config}. `app`: {connector, trigger, params, input_mapping: "
            "{input field: template over `body`, the item}} with names from list_apps; `cron`: {schedule: five cron "
            "fields, timezone, input}; `form`: {title, description, fields: [input field names], labels: {field: label}"
            ", required: [field]}. Made switched off when accepted.",
            {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "triggers": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "kind": {"type": "string", "enum": ["app", "cron", "form"]},
                                "config": {"type": "object"},
                            },
                            "required": ["kind", "config"],
                        },
                    },
                },
                "required": ["triggers"],
            },
            propose_triggers,
            writes=True,
        ),
        Tool(
            "list_workspace_files",
            "List the project's workspace files (scripts/, tools/, nodes/, events/, flows/<workflow>/), and those you "
            "proposed this turn. Optional `prefix`, e.g. 'scripts/'.",
            {"type": "object", "properties": {"prefix": {"type": "string"}}},
            list_workspace_files,
        ),
        Tool(
            "read_workspace_file",
            "Read one workspace file (or your proposed version of it) before changing it.",
            {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
            read_workspace_file,
        ),
        Tool(
            "propose_file",
            "Propose a new or changed workspace file (the whole content): a script step's `scripts/x.py` with "
            "`def run(state: dict) -> dict`, a `@tool` in `tools/`, a custom block in `nodes/`, an event handler in "
            "`events/`. It is checked with ruff; fix what it reports. Written only when the person accepts.",
            {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                    "summary": {"type": "string", "description": "what the file does, in a few words"},
                    "shared": {"type": "boolean", "description": "change it though another workflow runs it too"},
                },
                "required": ["path", "content"],
            },
            propose_file,
            writes=True,
        ),
        Tool(
            "save_note",
            "Propose a short note for the project's Copilot notes (a convention or preference to remember).",
            {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]},
            save_note,
            writes=True,
        ),
    )
}
READ_ONLY = [name for name, t in TOOLS.items() if not t.writes]


def _size(value: list[Any] | dict[str, Any]) -> str:
    return f"{len(value)} items" if isinstance(value, list) else f"an object with {', '.join(map(str, value))}"[:200]


def _unquoted(tool: Tool, args: dict[str, Any], note: list[str]) -> tuple[dict[str, Any], str | None]:
    """`args` with every list or object the model sent as a string of JSON read (local models often do: a long list
    of commands in quotes was refused as "empty", and the model sent it the same way again), or what is wrong with
    such a string. Miscounted brackets are put right, and `note` says so: the same slip came back at every try."""
    out = dict(args)
    for key, spec in tool.parameters.get("properties", {}).items():
        kind = {"array": list, "object": dict}.get(spec.get("type"))
        given = out.get(key)
        if kind is None or not isinstance(given, str) or given.lstrip()[:1] not in ("[", "{"):
            continue
        try:
            value = json.loads(given)
        except json.JSONDecodeError as exc:
            value = mended(given)
            if isinstance(value, kind):
                out[key] = value
                note.append(f"`{key}` had a bracket too few or too many; it was read as {_size(out[key])}: check it")
                continue
            # with the text at the fault: told only its position, a model sent it again
            at = f"{given[max(0, exc.pos - 60) : exc.pos]}<HERE>{given[exc.pos : exc.pos + 30]}"
            return out, (
                f"`{key}` is not valid JSON ({exc.msg} at <HERE>, often a missing or extra closing bracket before it): "
                f"…{at}… Send it as a JSON {spec['type']}, not in quotes; a long one is safer in two or three calls"
            )
        if isinstance(value, kind):
            out[key] = value
    return out, None


async def run_tool(ctx: ToolContext, name: str, args: dict[str, Any], allowed: list[str]) -> dict[str, Any]:
    tool = TOOLS.get(name)
    if tool is None or name not in allowed:
        return {"ok": False, "error": f"tool '{name}' is not available here"}
    if name in ("run_test", "reproduce_run"):
        if ctx.test_runs >= MAX_TEST_RUNS:
            return {
                "ok": False,
                "error": f"this turn already ran the workflow {MAX_TEST_RUNS} times; report what you found, and "
                "the person can ask you to test more",
            }
        ctx.test_runs += 1
    read_as: list[str] = []
    args, wrong = _unquoted(tool, args if isinstance(args, dict) else {}, read_as)
    if wrong:
        return {"ok": False, "error": wrong}
    try:
        result = await tool.run(ctx, args)
        return {**result, "read_as": "; ".join(read_as)} if read_as else result
    except Exception as exc:  # noqa: BLE001 - a tool bug must not end the conversation; the model sees it
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


CUT = "…(cut)"


def result_text(result: dict[str, Any], limit: int = MAX_RESULT) -> str:
    """A tool result as the model reads it, at most `limit` characters and always valid JSON: a result too long has
    its longest texts cut and its longest lists shortened (saying how many items were left out), never the JSON
    itself cut mid-way, which a weak model cannot read."""
    text = _dumps(result)
    if len(text) <= limit:
        return text
    doc = json.loads(text)
    for _ in range(60):
        if not _shrink_largest(doc, len(text) - limit):
            break
        text = _dumps(doc)
        if len(text) <= limit:
            return text
    return _dumps({
        "ok": bool(result.get("ok")), "error": result.get("error"),
        "note": "the result was too large to send; ask for less (a narrower search, fewer blocks)",
    })  # fmt: skip


def _shrink_largest(doc: Any, excess: int) -> bool:
    """Cut the longest text (at 200 characters or more) or halve the longest list in `doc`, in place."""
    best: tuple[int, Any, Any] | None = None  # (size, container, key)
    stack = [doc]
    while stack:
        c = stack.pop()
        for k, v in c.items() if isinstance(c, dict) else enumerate(c):
            if isinstance(v, str) and len(v) > 200 and not v.endswith(CUT):
                size = len(v)
            elif isinstance(v, list) and len(v) > 1:
                size = len(_dumps(v))
            else:
                size = 0
            if size and (best is None or size > best[0]):
                best = (size, c, k)
            if isinstance(v, dict | list):
                stack.append(v)
    if best is None:
        return False
    _, container, key = best
    value = container[key]
    if isinstance(value, str):
        container[key] = value[: max(200, len(value) - excess - 40)] + CUT
    else:
        shown = [x for x in value if not _left_out(x)]
        hidden = sum(_left_out(x) for x in value)
        keep = max(1, len(shown) // 2)
        container[key] = [*shown[:keep], f"…({hidden + len(shown) - keep} more left out)"]
    return True


def _left_out(item: Any) -> int:
    """How many items an earlier cut said it left out (0 when `item` is not such a note)."""
    if isinstance(item, str) and item.startswith("…(") and item.endswith(" more left out)"):
        count = item[2:].split(" ", 1)[0]
        return int(count) if count.isdigit() else 0
    return 0
