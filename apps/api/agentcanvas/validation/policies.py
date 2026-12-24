"""Policy-as-code lint profiles (FR-X-19): organisation rules as CEL predicates over the IR.

A policy picks the elements it is about (`scope` node / resource / workflow, narrowed by the `match`
predicate) and states what must hold for each (`require`). Examples:

- every external write needs a human first:  scope=node,
  require=`node.effects.all(e, e.effect != "external_write" || e.gated)`
- only approved models in prod:  scope=resource, match=`resource.type == "model.chat"`,
  require=`resource.config.model in ["anthropic:claude-sonnet-5-5"]`, environments=["prod"]

Policies without `environments` apply everywhere: the editor reports them on every edit and publishing
enforces them. Policies for named environments are enforced when publishing there; the editor shows them as
warnings so builders find out before they publish. A predicate that cannot be evaluated counts as a
violation (fail closed). The environment `draft` names the runs of a draft (the editor's, a trigger's that names no
environment), as it does for the organisation's guards: a policy for `prod` and `draft` covers both.

Steps and resources inside subgraphs are checked too; their diagnostics point at the subgraph step and name the
inner element ("research/writer"). A subgraph behind an approval counts as gated inside.

CEL names: `node`, `resource` (per scope), `workflow` and `env` (the publish environment, "" in the editor). A model
block's `resource.model` says what the organisation's model registry knows of its model: `region`, `zero_retention`,
`retires`, `priced`, `provider`, `known` (e.g. `resource.model.zero_retention` for prompts no provider keeps).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from celpy.celtypes import BoolType
from pydantic import BaseModel, Field, ValidationError

from agentcanvas.expr import ExpressionError, check_condition, eval_cel, to_cel
from agentcanvas.ir.models import Node, Resource, Workflow
from agentcanvas.registry import Registry, default_registry
from agentcanvas.validation.blast import RISKY, _gated_by_humans, blast_radius
from agentcanvas.validation.engine import Diagnostic

Scope = Literal["node", "resource", "workflow"]
DRAFT = "draft"  # an environment name: runs of a draft (services/org_guards.py uses the same)

VIOLATED, VIOLATED_WARNING, UNEVALUABLE = "E095", "W095", "E096"
# with the approved models and connectors (validation/allow_lists.py): enforced at publish and at run start, not by
# the checks that refuse a draft with errors
CODES = {VIOLATED, VIOLATED_WARNING, UNEVALUABLE, "E098", "W098", "E099", "W099"}


class Policy(BaseModel):
    id: str = ""
    name: str
    description: str = ""
    scope: Scope = "node"
    match: str = "true"
    require: str
    severity: Literal["error", "warning"] = "error"
    environments: list[str] = Field(default_factory=list)
    enabled: bool = True
    runtime: Literal["off", "warn", "block"] = "block"  # at run start (services/policy_gate.py)


def check_policy(match: str, require: str) -> None:
    """Raise ExpressionError when either predicate does not compile (checked when a policy is saved)."""
    check_condition(match or "true")
    check_condition(require)


def _models(wf: Workflow) -> dict[str, str]:
    return {r.id: str(r.config.get("model", "")) for r in wf.resources if r.type.startswith("model.")}


@dataclass
class _Element:
    anchor: str  # the canvas element a diagnostic points at: the subgraph step for elements inside one
    path: str  # display name; "outer/inner" inside subgraphs
    view: dict[str, Any]  # what CEL sees as `node` / `resource`


def _elements(
    wf: Workflow, registry: Registry, *, gated: bool = False, anchor: str | None = None, path: str = ""
) -> tuple[list[_Element], list[_Element]]:
    """The CEL view of every enabled step and every resource, subgraphs included (their elements anchor on the
    subgraph step). `gated`: a person approves before the whole (sub)workflow runs."""
    try:
        blast = {nb.node_id: nb for nb in blast_radius(wf, registry).nodes}
    except ValidationError:  # an invalid embedded subgraph: reported by the subgraph rule (E018)
        blast = {}
    behind_gate = _gated_by_humans(wf)
    models = _models(wf)
    resources = {r.id: r for r in wf.resources}
    wired: dict[str, list[Resource]] = {}
    used_by: dict[str, list[str]] = {}
    for e in wf.edges:
        if e.kind == "wiring" and e.source.node in resources:
            wired.setdefault(e.target.node, []).append(resources[e.source.node])
            used_by.setdefault(e.source.node, []).append(e.target.node)

    def node_view(n: Node) -> dict[str, Any]:
        m = registry.get(n.type)
        caps = blast[n.id].capabilities if n.id in blast else []
        if n.type == "core.subgraph":  # inner steps are checked themselves; keep the step's own ("a/b" are inner)
            caps = [c for c in caps if "/" not in c.source]
        if gated:
            caps = [c.model_copy(update={"gated": True}) for c in caps]
        return {
            "id": n.id, "type": n.type, "name": n.name, "disabled": n.disabled, "config": n.config,
            "category": m.category if m else "",
            "policies": n.policies.model_dump(mode="json", exclude_none=True) if n.policies else {},
            "effects": [c.model_dump() for c in caps],
            "ungated": sorted({c.effect for c in caps if c.effect in RISKY and not c.gated}),
            "models": [models[r.id] for r in wired.get(n.id, []) if r.id in models],
            "tools": [r.name for r in wired.get(n.id, []) if not r.type.startswith(("model.", "mw."))],
        }  # fmt: skip

    def resource_view(r: Resource) -> dict[str, Any]:
        m = registry.get(r.type)
        view = {
            "id": r.id, "type": r.type, "name": r.name, "config": r.config,
            "category": m.category if m else "", "used_by": used_by.get(r.id, []),
        }  # fmt: skip
        if r.type.startswith("model."):
            view["model"] = model_view(registry, str(r.config.get("model", "")))
        return view

    nodes = [_Element(anchor or n.id, path + n.name, node_view(n)) for n in wf.nodes if not registry.bypassed(n)]
    res = [_Element(anchor or r.id, path + r.name, resource_view(r)) for r in wf.resources]
    for n in wf.nodes:
        if n.type != "core.subgraph" or n.disabled:
            continue
        try:
            inner = wf.subworkflow(n)
        except ValidationError:  # reported by the subgraph rule (E018)
            continue
        inner_nodes, inner_res = _elements(
            inner, registry, gated=gated or n.id in behind_gate, anchor=anchor or n.id, path=f"{path}{n.name}/"
        )
        nodes += inner_nodes
        res += inner_res
    return nodes, res


def model_view(registry: Registry, model: str) -> dict[str, Any]:
    """`resource.model`: what the organisation's model registry (Settings > Models) says of a model block's model.
    Unknown values are "" (region) and false, so `resource.model.zero_retention` holds only when it is said."""
    info = registry.model(model)
    return {
        "id": model,
        "provider": model.partition(":")[0],
        "known": info is not None,
        "region": (info.region or "") if info else "",
        "zero_retention": bool(info and info.zero_retention),
        "retires": info.retires.isoformat() if info and info.retires else "",
        "priced": bool(info and info.price_in_per_mtok is not None and info.price_out_per_mtok is not None),
    }


def _workflow_view(wf: Workflow, nodes: list[_Element], res: list[_Element]) -> dict[str, Any]:
    """`workflow`: the workflow with every step and resource, those inside subgraphs included."""
    return {
        "id": wf.id, "name": wf.name, "kind": wf.kind, "settings": wf.settings.model_dump(mode="json"),
        "nodes": [e.view for e in nodes], "resources": [e.view for e in res],
        "node_types": sorted({e.view["type"] for e in nodes}),
        "resource_types": sorted({e.view["type"] for e in res}),
        "models": sorted({str(e.view["config"].get("model")) for e in res
                          if e.view["type"].startswith("model.") and e.view["config"].get("model")}),
    }  # fmt: skip


def _holds(source: str, names: dict[str, Any]) -> bool:
    result = eval_cel(source, names)
    if not isinstance(result, (bool, BoolType)):
        raise ExpressionError(f"'{source}' must be true or false, got {result!r}")
    return bool(result)


def check_policies(
    wf: Workflow, policies: list[Policy], registry: Registry | None = None, *, environment: str | None = None
) -> list[Diagnostic]:
    """Diagnostics for every element that breaks a policy.

    `environment=None` is the editor: environment-specific policies are reported as warnings. With an
    environment (publishing), the policies for that environment and the general ones are enforced as written.
    """
    return [d for _, d in breaches(wf, policies, registry, environment=environment)]


def breaches(
    wf: Workflow, policies: list[Policy], registry: Registry | None = None, *, environment: str | None = None
) -> list[tuple[Policy, Diagnostic]]:
    """`check_policies`, each diagnostic with the policy it comes from (the run-start gate names the policy)."""
    active = [p for p in policies if p.enabled and (not p.environments or environment is None
                                                    or (environment or DRAFT) in p.environments)]  # fmt: skip
    if not active:
        return []
    nodes, resources = _elements(wf, registry or default_registry())
    # convert every view for CEL once: converting per evaluation costs policies x elements x workflow size
    workflow = to_cel(_workflow_view(wf, nodes, resources))
    env = to_cel(environment or "")
    node_views = [to_cel(e.view) for e in nodes] if any(p.scope == "node" for p in active) else []
    resource_views = [to_cel(e.view) for e in resources] if any(p.scope == "resource" for p in active) else []
    out: list[tuple[Policy, Diagnostic]] = []
    for p in active:
        early = environment is None and bool(p.environments)  # shown in the editor, enforced at publish
        severity = "warning" if early else p.severity
        to = [e for e in p.environments if e != DRAFT]
        at = [
            *([f"publishing to {', '.join(to)}"] if to else []),
            *(["a draft runs"] if DRAFT in p.environments else []),
        ]
        when = f" (enforced when {' and when '.join(at)})" if early else ""
        if p.scope == "node":
            targets = [(e.anchor, e.path, {"node": v}) for e, v in zip(nodes, node_views, strict=True)]
        elif p.scope == "resource":
            targets = [(e.anchor, e.path, {"resource": v}) for e, v in zip(resources, resource_views, strict=True)]
        else:
            targets = [(None, wf.name, {})]
        for element_id, name, own in targets:
            names = {**own, "workflow": workflow, "env": env}
            try:
                if not _holds(p.match or "true", names) or _holds(p.require, names):
                    continue
                code = VIOLATED if severity == "error" else VIOLATED_WARNING
                message = f"'{name}' breaks policy '{p.name}'" + (f": {p.description}" if p.description else "")
            except ExpressionError as exc:
                code, message = UNEVALUABLE, f"policy '{p.name}' cannot be checked on '{name}': {exc}"
            out.append((p, Diagnostic(
                code=code, severity=severity, message=message + when, node_id=element_id,
                hint=f"policy requires: {p.require}",
            )))  # fmt: skip
    return out
