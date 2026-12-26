"""Fields a finished proposal would ask a person for though nothing they type could matter.

`inout` is a field's default, so the Copilot's workflows asked the person for the category the AI was about to work out:
the run form, a published form and the API all ask for every `in` and `inout` field. Such a field becomes a result
(`out`) when a step fills it before any other step can read it; what the person typed would be overwritten unread."""

from __future__ import annotations

import json
import re
from typing import Any

from agentcanvas.copilot.tools import ToolContext
from agentcanvas.ir.models import Workflow
from agentcanvas.validation.engine import ValidationContext


def results_not_questions(ctx: ToolContext, before: Workflow) -> None:
    """Make those of the fields added since `before` (the saved draft) results, in the working copy and in the
    proposal's commands, which are what an accepted proposal applies."""
    known = {c.name for c in before.state.channels}
    # a test or a trigger that gives the field a value means it to be given
    given = json.dumps([[t.get("input") for t in ctx.proposal.tests], ctx.proposal.triggers])
    vc = ValidationContext(ctx.workflow, ctx.registry)
    names = {
        c.name for c in ctx.workflow.state.channels
        if c.io == "inout" and c.reducer == "replace" and c.default is None and c.name not in known
        and not _named(c.name, given) and _filled_first(vc, c.name)
    }  # fmt: skip
    if not names:
        return
    ctx.proposal.commands = [_as_results(c, names) for c in ctx.proposal.commands]
    set_there = {
        ch["name"] for c in ctx.proposal.commands if c.get("op") == "SetChannels" for ch in c["channels"]
        if ch["name"] in names
    }  # fmt: skip
    doc = ctx.workflow.model_copy(deep=True)
    for channel in doc.state.channels:
        if channel.name in set_there:
            channel.io = "out"
    ctx.workflow = doc


def _as_results(command: dict[str, Any], names: set[str]) -> dict[str, Any]:
    if command.get("op") != "SetChannels":
        return command
    return {**command, "channels": [{**c, "io": "out"} if c["name"] in names else c for c in command["channels"]]}


def _named(name: str, text: str) -> bool:
    return re.search(rf"\b{re.escape(name)}\b", text) is not None


def _filled_first(vc: ValidationContext, name: str) -> bool:
    """Whether a step fills `name` on every way from START to a step that may read it."""
    wf = vc.wf
    nodes = {n.id: n for n in wf.nodes}
    # one that is switched off fills nothing, and one that fails on to an error route may not have
    failing = {n.id for n in wf.nodes if n.policies is not None and n.policies.error_route}
    fills = {i for i, written in vc.writes.items() if name in written and not nodes[i].disabled} - failing
    if not fills or any(_named(name, json.dumps(r.config)) for r in wf.resources):
        return False
    seen, todo = {"START"}, ["START"]
    while todo:  # every step that can start before one of `fills` is done
        for target in vc.reach_successors.get(todo.pop(), ()):
            if target in seen or target not in nodes:
                continue
            seen.add(target)
            node = nodes[target]
            manifest = vc.manifest(node)
            if name in vc.reads.get(target, ()) or manifest is None or manifest.impl or node.type == "core.script":
                return False  # it reads the field, or its code is in a file of the workspace and may
            if target in fills:
                continue
            if _named(name, node.model_dump_json()):  # it names the field in some way not known as reading it
                return False
            todo.append(target)
    return True
