"""Budget-aware model routing (G-8): "use the cheapest ready model in this list that the policy allows".

A model block (`model.chat`) may list `cheapest_of` models. When a run starts, each such block gets the cheapest
candidate that

* is **ready**: its provider is installed and has a key here (a project secret or a server variable), or the block's
  own key or address is for that provider; a local model is never chosen (whether its server is up is only known when
  it is called: list it among the backup models instead); a retired model is not ready;
* is **allowed**: the organisation approves it and does not block it (Settings > Models), and swapping it into the
  block breaks no organisation policy that the block's own model does not already break (policies that apply to
  every environment, as the editor reports them).

and is the cheapest by price (input plus output per million tokens; the organisation's own price first). A model
without a price is chosen only when no priced candidate qualifies, since a USD budget cannot count its calls.

The block's `route_by` may ask for another order (AIQ-06b, services/model_stats.py): `fastest` (the shortest average
call the organisation measured lately) or `best_quality` (the highest share of passing scores this workflow's
deployment runs got from the same evaluators, N7). A candidate measured too little to compare comes after the measured
ones; among themselves such candidates go by price, so a block picks the cheapest until there is something to compare.
Once a workflow's runs are scored, up to 10% of its deployment runs try a candidate with too few scores (`_explore`):
every routed block of that run together, so the run's scores speak for the one model. When another step always uses one
of the candidates, scores cannot tell them apart: the block then picks the cheapest and says so.

The winner becomes the block's `model` for this run (a winner from another provider uses that provider's own key and
address, as backup models do, never the block's); the block's own `model` stays the one used when no candidate
qualifies, and when the block has `fallbacks` the winner is not tried a second time among them. Nothing is stored:
the draft keeps both settings, and each run notes its choice (the `ac.route` event) so a run explains the model that
answered.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from agentcanvas import cloudmodels
from agentcanvas.connectors import own
from agentcanvas.db.repositories import PolicyRepo
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.project_secrets import or_servers
from agentcanvas.registry import ModelInfo, Registry
from agentcanvas.services import model_stats
from agentcanvas.services.model_stats import EXPLORE_SHARE, EXPLORE_UNTIL, MIN_CALLS, MIN_SCORES
from agentcanvas.validation.policies import Policy, check_policies

log = get_logger(__name__)
KEY = "cheapest_of"
BY = "route_by"  # cheapest (the default) | fastest | best_quality
RouteBy = Literal["cheapest", "fastest", "best_quality"]
MEASURED: tuple[RouteBy, ...] = ("fastest", "best_quality")  # the orders that read the organisation's measures


def candidates(config: dict[str, Any]) -> list[str]:
    found = config.get(KEY)
    return [str(m) for m in found if m] if isinstance(found, list) else []


def route_by(config: dict[str, Any]) -> RouteBy:
    """How the block picks among its candidates; anything unknown is the default, the cheapest."""
    by = config.get(BY)
    return by if by in MEASURED else "cheapest"


def measured(wf: Workflow) -> bool:
    """Whether a routed block of the workflow (subgraphs included) picks by the organisation's measures."""
    from agentcanvas.services.workflows import model_blocks

    return any(
        candidates(b["config"]) and route_by(b["config"]) in MEASURED for b in model_blocks(wf.model_dump(mode="json"))
    )


def routed(wf: Workflow) -> bool:
    """Whether any model block of the workflow, or of a subgraph inside it, asks for routing."""
    return _routed([r.model_dump() for r in wf.resources], [n.config for n in wf.nodes if n.type == "core.subgraph"])


def _routed(resources: list[dict[str, Any]], subgraphs: list[dict[str, Any]]) -> bool:
    if any(r.get("type") == "model.chat" and candidates(r.get("config") or {}) for r in resources):
        return True
    for config in subgraphs:
        inner = config.get("workflow") or {}
        if _routed(
            inner.get("resources") or [],
            [n.get("config") or {} for n in inner.get("nodes") or [] if n.get("type") == "core.subgraph"],
        ):
            return True
    return False


def price(info: ModelInfo | None) -> float | None:
    """What a million tokens in and a million out cost together; None when the catalog has no price."""
    if info is None or info.price_in_per_mtok is None or info.price_out_per_mtok is None:
        return None
    return info.price_in_per_mtok + info.price_out_per_mtok


def unready(
    model: str, config: dict[str, Any], registry: Registry, secrets: dict[str, str], demo: bool, hosted: bool = False
) -> str | None:
    """Why `model` cannot answer for this block right now; None when it can. A model in your own cloud account needs
    credentials (in the hosted edition, the project's own) and a region: the block's, when it is of the same cloud."""
    provider = registry.provider(model.partition(":")[0])
    if provider is None:
        return "its provider is not known here"
    if not provider.installed:
        return f"{provider.label} is not installed on this server"
    info = registry.model(model)
    if info is not None and info.retires is not None and info.retires <= datetime.now(UTC).date():
        return "it has been retired"
    if demo:
        return None
    if provider.local:
        return "local models are not chosen by price (their server may be down); list it among the backup models"
    own = cloudmodels.cloud_of(str(config.get("model", "")))
    if own and config.get("region") and cloudmodels.cloud_of(model) != own:  # where the block's prompts may go
        return f"the block keeps its prompts in its {cloudmodels.LABEL[own]} region, which this model is not in"
    if cloud := cloudmodels.cloud_of(model):
        if cloud == own == "aws" and cloudmodels.wider_reach(model, str(config["model"])):
            return "it may serve requests from more places than the block's own model"
        settings = {"region": config.get("region")} if own == cloud else {}
        return cloudmodels.region_problem(model, settings) or cloudmodels.credentials_problem(
            model, secrets, hosted=hosted
        )
    own_key = config.get("api_key") or config.get("base_url")  # the block's own key or address, for its own provider
    if (
        (own_key and str(config.get("model", "")).partition(":")[0] == provider.id)
        or provider.key_env is None
        or or_servers(provider.key_env, secrets)
    ):
        return None
    return f"no {provider.key_env} here"


OWN_KEYS = ("api_key",)  # a block's key: for its own provider only
ADDRESS_HINTS = ("url", "endpoint", "api_base", "host", "client", "proxy")  # as the adapters': where to connect


def switch(config: dict[str, Any], model: str) -> None:
    """Make `model` the block's model. A model of another provider gets that provider's own key and address, as
    backup models do: the block's key and address (its own provider's, or a proxy's) are dropped."""
    own = str(config.get("model", ""))
    if model.partition(":")[0] != own.partition(":")[0]:
        for k in [k for k in config if k in OWN_KEYS or any(h in k.lower() for h in ADDRESS_HINTS)]:
            del config[k]
    if cloudmodels.cloud_of(model) != cloudmodels.cloud_of(own):  # a region and project are one cloud's
        for k in cloudmodels.BLOCK_ONLY:
            config.pop(k, None)
    config["model"] = model


def _workflow(data: dict[str, Any]) -> Workflow:
    return Workflow.model_validate({"id": "wf_routing", "name": "routing", **data})  # a subgraph's may lack both


def _swapped(data: dict[str, Any], rid: str, model: str) -> Workflow:
    probe = copy.deepcopy(data)
    for r in probe["resources"]:
        if r["id"] == rid:
            switch(r["config"], model)
    return _workflow(probe)


def _errors(wf: Workflow, policies: list[Policy], registry: Registry) -> set[tuple[str | None, str]]:
    return {(d.node_id, d.message) for d in check_policies(wf, policies, registry) if d.severity == "error"}


def route(
    wf: Workflow,
    registry: Registry,
    secrets: dict[str, str],
    policies: list[Policy],
    *,
    demo: bool = False,
    hosted: bool = False,
    refused: Callable[[str], str | None] | None = None,
    measures: Mapping[str, Any] | None = None,
    ratings: Mapping[Any, list[int]] | None = None,
    explore: bool = False,
) -> tuple[Workflow, list[dict[str, Any]]]:
    """The workflow with each routed block's model chosen, and one note per block: its name, the model chosen, and
    every candidate with the reason it was not (ready, allowed, or dearer, slower or less well rated than the one
    chosen). `refused`: why the organisation does not allow a model (its approved lists), None when it does.
    `measures`: the organisation's measures by model (services/model_stats.py `Measured`), for `fastest`; `ratings`:
    how this workflow's runs were scored (`Ratings`), for `best_quality`; `explore`: this run is one of the few that
    try a candidate with too few scores."""
    if not routed(wf):
        return wf, []
    data = wf.model_dump(mode="json")
    notes: list[dict[str, Any]] = []
    from agentcanvas.services.workflows import model_blocks

    fixed = {str(b["config"].get("model")) for b in model_blocks(data) if not candidates(b["config"])}
    scored = _Scored(ratings or {}, explore, fixed)
    _route(data, "", registry, secrets, policies, demo, notes, hosted, refused, measures or {}, scored)
    return Workflow.model_validate(data), notes


@dataclass(frozen=True)
class _Scored:
    """What `best_quality` reads: the workflow's scores, whether this run explores, and the models of the steps that
    do not choose (their runs' scores are those steps' too)."""

    ratings: Mapping[Any, list[int]]
    explore: bool = False
    fixed: set[str] = field(default_factory=set)

    def of(self, usable: list[str], listed: list[str]) -> dict[str, Any]:
        return {} if self.fixed & set(listed) else model_stats.compare(self.ratings, usable, listed)


def _explore(viable: list[tuple[tuple[Any, ...], str]], rated: Mapping[str, Any], best: str) -> str | None:
    """The usable candidate to try: the one with the fewest scores, below what settles it; None: all are settled, or
    nothing scores this workflow's runs, so trying one would teach nothing."""
    if not any(r.scores for r in rated.values()):
        return None
    open_ones = [(rated[m].scores, rank, m) for rank, m in viable if m != best and rated[m].scores < EXPLORE_UNTIL]
    return min(open_ones)[2] if open_ones else None


def _order(by: RouteBy, cost: float | None, measure: Any, i: int) -> tuple[Any, ...]:
    """How a usable candidate ranks (lowest first): by its measure when it has one to compare (unmeasured ones
    after), then by price (unpriced last), then by its place in the list."""
    by_price = (cost is None, cost or 0.0, i)
    if by == "fastest":
        speed = getattr(measure, "speed", None)
        return (speed is None, speed or 0.0, *by_price)
    if by == "best_quality":
        quality = getattr(measure, "quality", None)
        return (quality is None, -(quality or 0.0), *by_price)
    return by_price


def _measure_note(measure: Any) -> dict[str, Any]:
    if measure is None:
        return {}
    out: dict[str, Any] = {}
    if getattr(measure, "latency_ms", None) is not None:
        out |= {"latency_ms": round(measure.latency_ms), "timed_calls": measure.timed}
    if getattr(measure, "pass_rate", None) is not None:
        out |= {"pass_rate": round(measure.pass_rate, 4), "scores": measure.scores}
    return out


def _why_not(by: RouteBy, c: dict[str, Any], chosen: str, chosen_measured: bool) -> str:
    """Why a usable candidate lost to `chosen`."""
    if by in MEASURED and chosen_measured:
        if not c["measured"]:
            enough = f"{MIN_CALLS} timed calls" if by == "fastest" else f"{MIN_SCORES} scores in this workflow"
            return f"not measured enough to compare (fewer than {enough} lately)"
        return ("slower than " if by == "fastest" else "rated lower than ") + chosen
    return "dearer than " + chosen if c["price_per_mtok"] is not None else "has no price"


def _route(
    data: dict[str, Any],
    path: str,
    registry: Registry,
    secrets: dict[str, str],
    policies: list[Policy],
    demo: bool,
    notes: list[dict[str, Any]],
    hosted: bool = False,
    refused: Callable[[str], str | None] | None = None,
    measures: Mapping[str, Any] | None = None,
    scored: _Scored | None = None,
) -> None:
    speeds, scored = measures or {}, scored or _Scored({})
    for r in data.get("resources") or []:
        config = r.get("config") or {}
        if r.get("type") != "model.chat" or not candidates(config):
            continue
        # policies see the whole workflow (a rule about a step reads the models wired to it); a block inside a
        # subgraph is judged on its own workflow, as the editor checks it
        here = _workflow(data)
        baseline = _errors(here, policies, registry)
        by = route_by(config)
        listed = list(dict.fromkeys(candidates(config)))
        considered: list[dict[str, Any]] = []
        for model in listed:
            why = unready(model, config, registry, secrets, demo, hosted)
            if why is None and refused is not None:
                why = refused(model)
            if why is None and policies and _errors(_swapped(data, r["id"], model), policies, registry) - baseline:
                why = "an organisation policy does not allow it"
            considered.append({"model": model, "usable": why is None, **({"reason": why} if why else {})})
        usable = [c["model"] for c in considered if c["usable"]]
        rated = scored.of(usable, listed) if by == "best_quality" else {}
        measures = rated if by == "best_quality" else speeds
        viable: list[tuple[tuple[Any, ...], str]] = []
        for i, c in enumerate(considered):
            if not c["usable"]:
                continue
            model = c["model"]
            cost = price(registry.model(model))
            rank = _order(by, cost, measures.get(model), i)
            c |= {"price_per_mtok": cost, **_measure_note(measures.get(model))}
            if by in MEASURED:
                c["measured"] = rank[0] is False
            viable.append((rank, model))
        own = str(config.get("model", ""))
        best = min(viable) if viable else None
        chosen = best[1] if best else own
        chosen_measured = by in MEASURED and best is not None and best[0][0] is False
        tried = _explore(viable, rated, chosen) if scored.explore and rated and best else None
        for c in considered:
            if c["usable"] and c["model"] != (tried or chosen):
                c["reason"] = f"this run tries {tried}" if tried else _why_not(by, c, chosen, chosen_measured)
        chosen = tried or chosen
        switch(config, chosen)
        if config.get("fallbacks"):
            config["fallbacks"] = [b for b in config["fallbacks"] if b != chosen]
        if not viable:
            reason = "no candidate usable; the block's own model"
        elif tried:
            reason = (f"tried on up to {EXPLORE_SHARE:.0%} of runs until it has {EXPLORE_UNTIL} scores in this "
                      "workflow to compare")  # fmt: skip
        elif by == "best_quality" and scored.fixed & set(listed):
            reason = ("another step always uses one of these models, so scores cannot tell them apart; the cheapest "
                      "of the usable candidates")  # fmt: skip
        elif by == "fastest" and chosen_measured:
            reason = "fastest of the usable candidates (average call, last days)"
        elif by == "best_quality" and chosen_measured:
            reason = "best rated of the usable candidates (share of passing scores in this workflow, last days)"
        elif by in MEASURED:
            reason = "no usable candidate measured enough to compare yet; the cheapest"
        else:
            reason = "cheapest of the usable candidates"
        notes.append({
            "resource": path + str(r.get("name")), "chosen": chosen, "default": own, "by": by, "reason": reason,
            "considered": considered,
        })  # fmt: skip
    for n in data.get("nodes") or []:
        inner = (n.get("config") or {}).get("workflow")
        if n.get("type") == "core.subgraph" and isinstance(inner, dict):
            _route(
                inner, f"{path}{n.get('name')}/", registry, secrets, policies, demo, notes, hosted, refused, speeds,
                scored,
            )  # fmt: skip


async def route_run(
    app: Any, session: Any, wf: Workflow, project_id: str, scored_run: str | None = None
) -> tuple[Workflow, list[dict[str, Any]]]:
    """`route` for a run starting in `project_id` on the running app: the project's keys, registry and policies. The
    blocks that follow the project's model get the project's model as it is now, first: a draft's, and those of a
    version saved before versions kept the model (services/version_model.py); a later version has none.
    `scored_run`: the id of a deployment's run, whose scores count for its models: a few of those try a model scored
    too little."""
    from agentcanvas.services.workflows import follows_project_model, project_default_model, with_project_model

    if follows_project_model(wf.model_dump(mode="json")):
        wf = with_project_model(wf, await project_default_model(session, project_id))
    if not routed(wf):
        return wf, []
    rows = await PolicyRepo(session).of_project(project_id)
    registry = app.state.projects.run_registry(project_id)  # of the version that runs
    org_models = getattr(app.state, "org_models", None)  # the organisation's prices and approved models (AIQ-06a)
    refused = None
    if org_models is not None:
        overlay, lists = await org_models.of_project(project_id)
        registry = overlay.registry(registry) if overlay.models else registry
        refused = lists.model_refusal if lists.models or lists.blocked else None
    stats = getattr(app.state, "model_stats", None)  # how fast and how well rated its models were lately (AIQ-06b)
    measures = ratings = None
    if stats is not None and measured(wf):
        try:
            measures, ratings = await stats.of_project(project_id), await stats.of_workflow(wf.id)
        except Exception:  # without its measures a block picks the cheapest: the run still starts
            log.warning("routing.measures_failed", project_id=project_id, exc_info=True)
    from agentcanvas.services.online import sampled

    with own.using(await own.of_project(session, project_id, wf)):  # policies read what its connectors may do
        return route(
            wf, registry, app.state.projects.secrets.get(project_id, {}),
            [Policy.model_validate(row, from_attributes=True) for row in rows],
            demo=bool(getattr(app.state, "demo_models", False)), hosted=app.state.settings.edition == "hosted",
            refused=refused, measures=measures, ratings=ratings,
            explore=scored_run is not None and sampled(scored_run, "model-routing", EXPLORE_SHARE),
        )  # fmt: skip
