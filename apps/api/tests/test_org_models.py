"""AIQ-06a: the organisation's model registry (Settings > Models). Admins add models of their own and set prices,
retirement dates, replacements, regions and zero retention; runs, routing, validation, policies, the Copilot, AI
judges and Test connection read them; approving and blocking edit the organisation's one approved list; a model
without a price is ignored, charged a fallback price, or refused under a USD limit."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
from owner import migrate, owner_url
from sqlalchemy import func, select
from test_budget_replicas import CALLS, Slow, _chain
from test_durable_state import _events, _workflow

from agentcanvas.adapters.langchain import nodes
from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.db.models import AuditLog, Run
from agentcanvas.errors import InvalidInput
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import ModelInfo, ModelOverlay, default_registry, use_models
from agentcanvas.runtime.runner import price, usage_cost
from agentcanvas.services import org_models, routing
from agentcanvas.validation.allow_lists import AllowLists, check_lists

MINI = "openai:gpt-5-mini"  # the chain's model (test_budget_replicas): 4 calls of 10 tokens in, 5 out
OWN = "openai:acme-finetune"  # a model of the organisation's own: not in the catalogue
CALL = (10 * 1000.0 + 5 * 1000.0) / 1_000_000  # USD per call at 1000 USD per million tokens in and out


@pytest.fixture
def fake_openai(monkeypatch):
    monkeypatch.setattr(nodes, "init_chat_model", lambda *a, **kw: Slow())
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")  # its key is set: the model is faked


def _chain_with(model: str, budget: dict[str, Any] | None = None) -> dict[str, Any]:
    ir = _chain(1.0)
    ir["resources"][0]["config"]["model"] = model
    ir["settings"] = {"budget": budget} if budget else {}
    return ir


async def _put(api, **body: Any) -> dict:
    r = await api.put("/v1/org/models", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _run(api, wf: str):
    return await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"q": "a"}})


async def test_a_local_model_with_spaces_in_its_name_can_be_priced_and_approved(app, api_client):
    """A model a local server names "Qwen4 35B A3B" could be used, but never priced or approved in Settings."""
    name = "lmstudio:Qwen4 35B A3B GSQ-RCO"
    own = await _put(api_client, model_id=f" {name} ", price_in_per_mtok=1, price_out_per_mtok=2)
    assert own["id"] == name.lower() and own["custom"]
    r = await api_client.put("/v1/org/models/approval", json={"model_id": name, "approved": True})
    assert r.status_code == 200, r.text
    async with app.state.db.sessionmaker() as s:
        overlay, lists = await org_models.load_for_project(s, "prj_default")
    assert lists.refuses(name) is None and lists.refuses("lmstudio:Qwen4 9B")
    assert price(name, 1_000_000, 1_000_000, overlay=overlay) == 3  # as the block writes it, with its capitals
    info = overlay.registry(None).model(name)
    assert info is not None and info.price_in_per_mtok == 1  # what the editor and publishing read
    for bad in ("lmstudio:", "lmstudio: ", "lmstudio:a\nb", "Qwen4 35B"):
        assert (await api_client.put("/v1/org/models", json={"model_id": bad})).status_code == 422, bad


async def _cost(app) -> float:
    async with app.state.db.sessionmaker() as s:
        return float(await s.scalar(select(func.sum(Run.cost_usd))) or 0)


def _listed(page: dict, model: str) -> dict:
    return next(m for m in page["models"] if m["id"] == model)


# --------------------------------------------------------------------------------------------- the page ----
async def test_admins_add_their_own_models_and_say_what_a_catalogue_model_costs(app, api_client):
    page = (await api_client.get("/v1/org/models")).json()
    mini = _listed(page, MINI)
    assert mini["priced_by"] == "catalogue" and mini["entry_id"] is None and mini["approved"] and not mini["custom"]
    assert page["approval"] == {"listed": False, "models": [], "blocked": [], "mode": "block"}
    assert page["settings"] == {"unpriced": "ignore", "unpriced_price": None}

    own = await _put(api_client, model_id=OWN.upper(), label="Acme fine-tune", context_window=64000,
                     region="eu", zero_retention=True)  # fmt: skip
    assert own["id"] == OWN and own["custom"] and own["priced_by"] is None and own["region"] == "eu"
    priced = await _put(api_client, model_id=MINI, price_in_per_mtok=0.2, price_out_per_mtok=1.5,
                        replacement="openai:gpt-5.5")  # fmt: skip
    assert priced["priced_by"] == "organisation" and priced["price_in_per_mtok"] == 0.2
    assert priced["label"] == "GPT-5 mini" and priced["retires"] == "2026-12-11"  # left out: the catalogue's

    page = (await api_client.get("/v1/org/models")).json()
    assert _listed(page, OWN)["label"] == "Acme fine-tune"
    assert _listed(page, MINI)["replacement"] == "openai:gpt-5.5"
    # one price without the other, an unknown provider, a model replacing itself: refused
    for bad in ({"model_id": MINI, "price_in_per_mtok": 1}, {"model_id": "nobody:x"},
                {"model_id": MINI, "replacement": MINI}):  # fmt: skip
        assert (await api_client.put("/v1/org/models", json=bad)).status_code == 422, bad

    # removing the entry: the catalogue model is as the catalogue has it again, the organisation's own is gone
    assert (await api_client.delete(f"/v1/org/models/{priced['entry_id']}")).status_code == 204
    assert (await api_client.delete(f"/v1/org/models/{own['entry_id']}")).status_code == 204
    page = (await api_client.get("/v1/org/models")).json()
    assert _listed(page, MINI)["priced_by"] == "catalogue" and OWN not in {m["id"] for m in page["models"]}
    assert (await api_client.delete(f"/v1/org/models/{own['entry_id']}")).status_code == 404
    async with app.state.db.sessionmaker() as s:
        actions = set((await s.scalars(select(AuditLog.action))).all())
    assert {"put_org_model", "delete_org_model"} <= actions


async def test_everyone_reads_the_registry_and_only_admins_change_it(app, api_client):
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="u_b", org_id="org_default", role="builder")
    try:
        assert (await api_client.get("/v1/org/models")).status_code == 200
        assert (await api_client.put("/v1/org/models", json={"model_id": OWN})).status_code == 403
        assert (await api_client.put("/v1/org/models/approval", json={"model_id": MINI, "approved": True})
                ).status_code == 403  # fmt: skip
        assert (await api_client.put("/v1/org/models/settings", json={"unpriced": "refuse"})).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user, None)


# ------------------------------------------------------------------------------- approving and blocking ----
async def test_approving_and_blocking_edit_the_one_approved_list(api_client):
    async def approval(**body: Any):
        return await api_client.put("/v1/org/models/approval", json=body)

    page = (await approval(model_id=MINI, approved=True)).json()  # the first starts a list
    assert page["approval"]["listed"] and page["approval"]["models"] == [MINI]
    assert not _listed(page, "openai:gpt-5.5")["approved"]
    assert (await api_client.get("/v1/org/run-policy")).json()["models"] == [MINI]  # the same list Policies shows
    # the last approved model cannot be taken off (that would approve every model)
    assert (await approval(model_id=MINI, approved=False)).status_code == 409
    await api_client.put("/v1/org/run-policy", json={"models": [MINI, "anthropic:*"]})
    page = (await approval(model_id="anthropic:claude-haiku-5-5")).json()  # nothing to change
    assert _listed(page, "anthropic:claude-haiku-5-5")["approved_by"] == "anthropic:*"
    refused = await approval(model_id="anthropic:claude-haiku-5-5", approved=False)
    assert refused.status_code == 409 and "'anthropic:*'" in refused.json()["detail"]  # approved by a prefix
    # ... but it can be blocked: refused whatever the list says
    page = (await approval(model_id="anthropic:claude-haiku-5-5", blocked=True)).json()
    haiku = _listed(page, "anthropic:claude-haiku-5-5")
    assert haiku["approved"] and haiku["blocked"] and page["approval"]["blocked"] == ["anthropic:claude-haiku-5-5"]
    assert (await api_client.get("/v1/org/run-policy")).json()["blocked"] == ["anthropic:claude-haiku-5-5"]
    page = (await approval(model_id=MINI, approved=False)).json()
    assert page["approval"]["models"] == ["anthropic:*"]
    page = (await approval(model_id="anthropic:claude-haiku-5-5", blocked=False)).json()
    assert page["approval"]["blocked"] == []


def test_a_blocked_model_is_refused_even_when_a_prefix_approves_it_or_no_list_is_kept():
    wf = Workflow.model_validate({"id": "wf_b", "name": "B", "resources": [
        {"id": "r_m", "type": "model.chat", "name": "writer", "config": {"model": MINI}}]})  # fmt: skip
    [d] = check_lists(wf, AllowLists(models=["openai:*"], blocked=[MINI]))
    assert d.code == "E098" and "blocks" in d.message
    [d] = check_lists(wf, AllowLists(blocked=["openai:gpt-5*"], mode="warn"))
    assert d.code == "W098"
    assert AllowLists(blocked=[MINI]).refuses(MINI) and not AllowLists(blocked=[MINI], mode="warn").refuses(MINI)
    assert AllowLists().refuses(MINI) is None


async def test_a_blocked_model_refuses_runs(api_client, fake_openai):
    wf = await _workflow(api_client, _chain_with(MINI))
    assert (await _run(api_client, wf)).status_code == 200
    await api_client.put("/v1/org/models/approval", json={"model_id": MINI, "blocked": True})
    refused = await _run(api_client, wf)
    assert refused.status_code == 422 and refused.json()["policies"] == ["Approved models"], refused.text
    assert "blocks" in refused.json()["detail"]


# ------------------------------------------------------------------------------------------ pricing ----
async def test_runs_are_priced_with_the_organisations_price(app, api_client, fake_openai):
    wf = await _workflow(api_client, _chain_with(MINI))
    await _put(api_client, model_id=MINI, price_in_per_mtok=1000, price_out_per_mtok=1000)
    end = _events((await _run(api_client, wf)).text)[-1]
    assert end["type"] == "RUN_FINISHED"
    assert await _cost(app) == pytest.approx(CALLS * CALL)  # the catalogue's 0.25/2.0 would cost far less


async def test_a_model_without_a_price_is_ignored_charged_a_fallback_or_refused(app, api_client, fake_openai):
    await _put(api_client, model_id=OWN, label="Acme")
    wf = await _workflow(api_client, _chain_with(OWN))
    # the organisation's own model is in the registry the editor checks with: no "not in the catalog" warning
    diags = (await api_client.get(f"/v1/workflows/{wf}")).json()["diagnostics"]
    assert "W010" not in {d["code"] for d in diags}
    assert (await _run(api_client, wf)).status_code == 200
    assert await _cost(app) == 0  # ignore (the default): as before

    bad = await api_client.put("/v1/org/models/settings", json={"unpriced": "price"})
    assert bad.status_code == 422  # a price is needed
    page = (await api_client.put("/v1/org/models/settings", json={"unpriced": "price",
                                                                  "unpriced_price": [1000, 1000]})).json()  # fmt: skip
    assert page["settings"] == {"unpriced": "price", "unpriced_price": [1000.0, 1000.0]}
    assert (await _run(api_client, wf)).status_code == 200
    assert await _cost(app) == pytest.approx(CALLS * CALL)

    # refuse: a run under a USD limit is refused when it starts; one under none still runs
    await api_client.put("/v1/org/models/settings", json={"unpriced": "refuse"})
    assert (await _run(api_client, wf)).status_code == 200
    capped = await _workflow(api_client, _chain_with(OWN, {"max_cost_usd": 1.0}))
    refused = await _run(api_client, capped)
    assert refused.status_code == 422, refused.text
    problem = refused.json()
    assert problem["type"].endswith("/policy-refused") and problem["policies"] == ["Models without a price"]
    assert problem["errors"][0]["code"] == "E100" and OWN in problem["detail"]
    # an organisation spending cap is a USD limit too
    await api_client.put("/v1/org/settings", json={"limits": {"max_cost_usd_month": 50}})
    assert (await _run(api_client, wf)).status_code == 422
    # a price of 0 (a model on the organisation's own hardware) is a price
    await _put(api_client, model_id=OWN, price_in_per_mtok=0, price_out_per_mtok=0)
    assert (await _run(api_client, wf)).status_code == 200
    assert (await _run(api_client, capped)).status_code == 200


def test_pricing_reads_the_overlay_in_force_or_the_one_given():
    own = ModelInfo(id=OWN, label="Acme", provider="openai", price_in_per_mtok=2.0, price_out_per_mtok=4.0)
    overlay = ModelOverlay(models={OWN: own})
    assert price(OWN, 1_000_000, 1_000_000) is None  # the catalogue does not know it
    assert price(OWN, 1_000_000, 1_000_000, overlay=overlay) == 6.0
    with use_models(overlay):
        assert price(OWN, 1_000_000, 1_000_000) == 6.0
        assert usage_cost(OWN, {"input_tokens": 500_000, "output_tokens": 0}) == 1.0
    assert price(OWN, 1_000_000, 1_000_000) is None  # only inside the block
    fallback = ModelOverlay(unpriced="price", fallback=(1.0, 3.0))
    assert price("openai:unknown", 1_000_000, 1_000_000, overlay=fallback) == 4.0
    assert price("openai:unknown", 1, 1, overlay=ModelOverlay(unpriced="refuse", fallback=(1.0, 3.0))) is None


# every place a model call is priced (a call of one of these), and how the organisation's registry reaches it: a new
# one fails here until it is added, with its way of getting the organisation's prices
PRICED = {
    ("agentcanvas/runtime/runner.py", "usage_price", "price"): "passes `overlay` on",
    ("agentcanvas/runtime/runner.py", "add_call", "usage_price"): "MODEL_OVERLAY of the task (run, Copilot, judge)",
    ("agentcanvas/runtime/runner.py", "usage_cost", "usage_price"): "passes `overlay` on",
    ("agentcanvas/runtime/runner.py", "_priced", "usage_price"): "the run handle's `models`",
    ("agentcanvas/adapters/langchain/models.py", "complete", "add_call"): "MODEL_OVERLAY (_pump, use_models)",
    ("agentcanvas/adapters/langchain/models.py", "chat", "add_call"): "MODEL_OVERLAY (_pump, use_models)",
    ("agentcanvas/adapters/langchain/models.py", "stream", "add_call"): "MODEL_OVERLAY (_pump, use_models)",
    ("agentcanvas/adapters/langchain/copilot.py", "on_llm_end", "add_call"): "MODEL_OVERLAY (copilot pump)",
    ("agentcanvas/api/v1/copilot.py", "_start_turn.save", "usage_cost"): "_pricing's overlay",
    ("agentcanvas/api/v1/copilot.py", "_start_turn.priced", "usage_cost"): "_pricing's overlay",
    ("agentcanvas/api/v1/copilot.py", "code_help", "usage_cost"): "_pricing's overlay",
    ("agentcanvas/api/v1/copilot.py", "ask_about_runs", "usage_cost"): "_pricing's overlay",
    ("agentcanvas/services/experiments.py", "scorers.complete", "usage_cost"): "runner.org_models",
    ("agentcanvas/services/experiments.py", "judged", "judge_cost"): "COST_KEY recorded inside use_models",
    ("agentcanvas/services/online.py", "judge_cost", "usage_cost"): "COST_KEY recorded inside use_models",
    ("agentcanvas/services/online.py", "unpriced", "price"): "COST_KEY first, the catalogue otherwise",
    ("agentcanvas/services/online.py", "_evaluate", "judge_cost"): "COST_KEY recorded inside use_models",
    ("agentcanvas/services/rollout.py", "_sides", "price"): "the organisation's overlay",
    ("agentcanvas/services/routing.py", "_route", "price"): "route_run's registry with the organisation's models",
    ("agentcanvas/api/v1/evaluators.py", "calibrate_evaluator", "judge_cost"): "COST_KEY recorded inside use_models",
    ("agentcanvas/services/dataset_gen.py", "complete", "usage_cost"): "the Generator's overlay (of_project)",
    ("agentcanvas/services/knowledge_rerank.py", "project_model.complete", "usage_cost"): "of_project's overlay",
}


def _priced_calls(path: Path, rel: str, names: set[str]) -> set[tuple[str, str, str]]:
    found: set[tuple[str, str, str]] = set()

    def visit(node: ast.AST, where: list[str]) -> None:
        for child in ast.iter_child_nodes(node):
            inner = [*where, child.name] if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef) else where
            if isinstance(child, ast.Call):
                f = child.func
                name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
                if name in names:
                    found.add((rel, ".".join(where), name))
            visit(child, inner)

    visit(ast.parse(path.read_text()), [])
    return found


def test_every_place_a_model_call_is_priced_gets_the_organisations_prices():
    root = Path(__file__).resolve().parents[1]
    names = {name for _, _, name in PRICED}
    found: set[tuple[str, str, str]] = set()
    for path in sorted((root / "agentcanvas").rglob("*.py")):
        found |= _priced_calls(path, str(path.relative_to(root)), names)
    assert found == set(PRICED), (sorted(found - set(PRICED)), sorted(set(PRICED) - found))


# ----------------------------------------------------------------------- dates, regions and policies ----
async def test_the_organisations_retirement_date_and_replacement_reach_the_editor(api_client):
    ir = _chain_with("openai:gpt-5.5")
    wf = await _workflow(api_client, ir)
    assert "W023" not in {d["code"] for d in (await api_client.get(f"/v1/workflows/{wf}")).json()["diagnostics"]}
    await _put(api_client, model_id="openai:gpt-5.5", retires="2026-01-01", replacement="anthropic:claude-sonnet-5-5")
    [w] = [d for d in (await api_client.get(f"/v1/workflows/{wf}")).json()["diagnostics"] if d["code"] == "W023"]
    assert "anthropic:claude-sonnet-5-5" in w["hint"]


async def test_policies_read_a_models_region_and_zero_retention(api_client):
    policy = {"name": "No retention", "scope": "resource", "match": 'resource.type == "model.chat"',
              "require": "resource.model.zero_retention", "description": "prompts must not be kept"}  # fmt: skip
    assert (await api_client.post("/v1/org/policies", json=policy)).status_code == 201
    cur = (await api_client.post("/v1/projects/prj_default/workflows", json={"name": "R"})).json()
    r = await api_client.put(f"/v1/workflows/{cur['id']}", json={"ir": {**_chain_with(MINI), "id": cur["id"]}},
                             headers={"If-Match": "1"})  # fmt: skip
    assert "E095" in {d["code"] for d in r.json()["diagnostics"]}
    await _put(api_client, model_id=MINI, zero_retention=True, region="eu")
    diags = (await api_client.get(f"/v1/workflows/{cur['id']}")).json()["diagnostics"]
    assert "E095" not in {d["code"] for d in diags}
    region = {**policy, "name": "EU only", "require": 'resource.model.region == "eu"'}
    assert (await api_client.post("/v1/org/policies", json=region)).status_code == 201
    diags = (await api_client.get(f"/v1/workflows/{cur['id']}")).json()["diagnostics"]
    assert "E095" not in {d["code"] for d in diags}


# ----------------------------------------------------------- routing, Copilot, judges, Test connection ----
def test_routing_never_picks_a_model_the_organisation_does_not_allow():
    wf = Workflow.model_validate({"id": "wf_r", "name": "R", "resources": [{
        "id": "r_m", "type": "model.chat", "name": "m",
        "config": {"model": "openai:gpt-5.5", "cheapest_of": ["anthropic:claude-haiku-5-5", "openai:gpt-5.5"]},
    }]})  # fmt: skip
    secrets = {"ANTHROPIC_API_KEY": "k", "OPENAI_API_KEY": "k"}
    _, [note] = routing.route(wf, default_registry(), secrets, [])
    assert note["chosen"] == "anthropic:claude-haiku-5-5"  # the cheaper
    lists = AllowLists(blocked=["anthropic:*"])
    _, [note] = routing.route(wf, default_registry(), secrets, [], refused=lists.model_refusal)
    assert note["chosen"] == "openai:gpt-5.5"
    assert "blocks" in note["considered"][0]["reason"]
    # the organisation's own price decides which is cheapest
    dear = default_registry().model("anthropic:claude-haiku-5-5")
    assert dear is not None
    registry = default_registry().with_models([dear.model_copy(update={"price_in_per_mtok": 500.0})])
    _, [note] = routing.route(wf, registry, secrets, [])
    assert note["chosen"] == "openai:gpt-5.5"


def test_the_copilot_may_use_only_an_allowed_model():
    from agentcanvas.copilot import settings as copilot_settings

    cs = copilot_settings.CopilotSettings.model_validate({})
    lists = AllowLists(models=["anthropic:*"])
    copilot_settings.check_model("anthropic:claude-sonnet-5-5", cs, [], default_registry(), lists=lists)
    with pytest.raises(InvalidInput, match="approved models"):
        copilot_settings.check_model(MINI, cs, [], default_registry(), lists=lists)
    copilot_settings.check_model(MINI, cs, [], default_registry(), lists=lists.model_copy(update={"mode": "warn"}))


async def test_an_ai_judge_may_use_only_an_allowed_model_and_is_priced_as_the_organisation_says():
    from agentcanvas.services import experiments

    class Models:
        async def complete(self, resources, model, system, prompt, usage: dict[str, int], config=None):
            from agentcanvas.registry import token_counts
            from agentcanvas.runtime.runner import add_call

            add_call(usage, model, token_counts({"input_tokens": 1_000_000, "output_tokens": 0}))
            return "ok"

    class Registry:
        def __init__(self, lists: AllowLists):
            self.lists = lists

        async def of_project(self, project_id):
            own = ModelInfo(id=OWN, label="Acme", provider="openai", price_in_per_mtok=7.0, price_out_per_mtok=1.0)
            return ModelOverlay(models={OWN: own}), self.lists

        async def refuse_unpriced(self, project_id, model, overlay):
            return None

    class Runner:
        adapter, models, caps = None, Models(), None
        org_models = Registry(AllowLists(models=["anthropic:*"]))

        def resources(self, *_):
            return None

    wf = Workflow(id="wf_judge", name="J")
    with pytest.raises(InvalidInput, match="AI judge"):
        await experiments.scorers(Runner(), wf)["complete"]("s", "p", OWN)
    Runner.org_models = Registry(AllowLists())
    usage: dict[str, Any] = {}
    assert await experiments.scorers(Runner(), wf, usage)["complete"]("s", "p", OWN) == "ok"
    from agentcanvas.services.online import judge_cost, unpriced

    assert judge_cost(usage) == (1_000_000, 7.0) and unpriced(usage) == []


async def test_test_connection_and_the_project_model_refuse_a_model_the_organisation_does_not_allow(api_client):
    await api_client.put("/v1/org/run-policy", json={"models": ["anthropic:*"]})
    r = await api_client.post("/v1/projects/prj_default/model-health/test", json={"model": MINI})
    assert r.status_code == 422 and "approved models" in r.json()["detail"]
    r = await api_client.post("/v1/projects/prj_default/setup/test", json={"model": MINI})
    assert r.status_code == 422
    r = await api_client.put("/v1/projects/prj_default/setup", json={"model": MINI})
    assert r.status_code == 422 and "approved models" in r.json()["detail"]


async def test_model_menus_leave_out_models_the_organisation_does_not_allow(app, api_client, monkeypatch):
    import httpx

    def nobody(req: httpx.Request) -> httpx.Response:  # no local model server is asked
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(app.state, "model_list_transport", httpx.MockTransport(nobody), raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    menu = {m["id"] for m in (await api_client.get("/v1/projects/prj_default/chat-models")).json()}
    assert "openai:gpt-5.5" in menu
    await _put(api_client, model_id=OWN, label="Acme")
    await api_client.put("/v1/org/models/approval", json={"model_id": "openai:gpt-5.5", "blocked": True})
    menu = {m["id"] for m in (await api_client.get("/v1/projects/prj_default/chat-models")).json()}
    assert "openai:gpt-5.5" not in menu and OWN in menu  # the organisation's own model is offered


# -------------------------------------------------------------------------------------- the migration ----
async def test_the_migration_adds_the_table_and_is_reversible(settings):
    from sqlalchemy import inspect
    from sqlalchemy.ext.asyncio import create_async_engine

    from agentcanvas.db.session import async_url

    async def tables() -> set[str]:
        async with engine.connect() as c:
            return await c.run_sync(lambda sync: set(inspect(sync).get_table_names()))

    await migrate(settings, "upgrade", "head")
    engine = create_async_engine(async_url(owner_url(settings)))
    try:
        assert "org_model" in await tables()
        await migrate(settings, "downgrade", "c3d8f0a4e6b1")
        assert "org_model" not in await tables()
    finally:
        await engine.dispose()
        await migrate(settings, "upgrade", "head")


def test_settings_of_a_damaged_value_are_the_defaults():
    assert org_models.settings_of({"model_registry": {"unpriced": "sometimes"}}) == org_models.RegistrySettings()
    assert org_models.settings_of(None).unpriced == "ignore"


async def test_the_enterprise_profile_counts_every_model_call(app, api_client, monkeypatch):
    """Without a price rule of the organisation's a model without a price is refused, and `ignore` cannot be chosen."""
    from agentcanvas.services import projects

    server = projects.CURRENT.settings
    monkeypatch.setattr(projects.CURRENT, "settings", server.model_copy(update={"profile": "enterprise"}))
    page = (await api_client.get("/v1/org/models")).json()
    assert page["settings"]["unpriced"] == "refuse" and page["ignore_allowed"] is False
    assert org_models.overlay_of([], None).unpriced == "refuse"
    r = await api_client.put("/v1/org/models/settings", json={"unpriced": "ignore"})
    assert r.status_code == 422 and "enterprise profile" in r.json()["detail"]
    r = await api_client.put("/v1/org/models/settings", json={"unpriced": "price", "unpriced_price": [1, 3]})
    assert r.status_code == 200 and r.json()["settings"] == {"unpriced": "price", "unpriced_price": [1, 3]}
    assert org_models.overlay_of([], {"model_registry": r.json()["settings"]}).unpriced == "price"
    monkeypatch.setattr(projects.CURRENT, "settings", server)  # outside the profile nothing changes
    assert org_models.overlay_of([], None).unpriced == "ignore"
    assert (await api_client.get("/v1/org/models")).json()["ignore_allowed"] is True
