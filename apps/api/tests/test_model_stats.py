"""AIQ-06b: a model block picks the fastest or the best rated of its models, from what the organisation measured."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select
from test_gateway import _events, _llm_ir, _make

from agentcanvas.db.models import Deployment, ModelStat, Run, RunScore, Thread, WorkflowVersion
from agentcanvas.db.repositories import DEV_ORG
from agentcanvas.ids import new_id
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import default_registry
from agentcanvas.services import model_stats, routing
from agentcanvas.services.model_stats import Measured
from agentcanvas.validation import validate

MINI, NANO, BIG = "openai:gpt-5-mini", "openai:gpt-6-luna", "openai:gpt-5.5"
PRICES = {NANO: (0.05, 0.4), MINI: (1.0, 4.0), BIG: (5.0, 30.0)}  # USD per million tokens, in and out
KEYS = {"OPENAI_API_KEY": "k"}


@pytest.fixture(autouse=True)
def prices(monkeypatch):
    for model, (low, high) in PRICES.items():
        info = default_registry().model(model)
        assert info is not None, model
        monkeypatch.setattr(info, "price_in_per_mtok", low)
        monkeypatch.setattr(info, "price_out_per_mtok", high)
        monkeypatch.setattr(info, "retires", None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)


def workflow(**config: Any) -> Workflow:
    block = {"id": "r_m", "type": "model.chat", "name": "m", "config": {"model": BIG, **config}}
    return Workflow.model_validate({"id": "wf_r", "name": "routed", "resources": [block], "nodes": []})


def pick(wf: Workflow, measures: dict[str, Measured] | None) -> dict[str, Any]:
    out, (note,) = routing.route(wf, default_registry(), KEYS, [], measures=measures)
    assert out.resources[0].config["model"] == note["chosen"]
    return note


def fast(model: str, ms: float, timed: int = 50) -> Measured:
    return Measured(model, calls=timed, timed=timed, latency_ms=ms)


def rated(model: str, passed: int, scores: int = 20) -> Measured:
    return Measured(model, scores=scores, passed=passed)


# ------------------------------------------------------------------------------------------- the choice ----
def test_fastest_picks_the_shortest_average_call_and_says_why():
    measures = {MINI: fast(MINI, 900), BIG: fast(BIG, 300), NANO: fast(NANO, 600)}
    note = pick(workflow(cheapest_of=[MINI, BIG, NANO], route_by="fastest"), measures)
    assert note["chosen"] == BIG and note["by"] == "fastest" and note["reason"].startswith("fastest")
    why = {c["model"]: c.get("reason") for c in note["considered"]}
    assert why == {MINI: f"slower than {BIG}", NANO: f"slower than {BIG}", BIG: None}
    assert next(c for c in note["considered"] if c["model"] == BIG)["latency_ms"] == 300
    # the same block by price: the measures change nothing
    assert pick(workflow(cheapest_of=[MINI, BIG, NANO]), measures)["chosen"] == NANO


def test_best_quality_picks_the_highest_share_of_passing_scores_over_price():
    measures = {MINI: rated(MINI, 10), BIG: rated(BIG, 19), NANO: rated(NANO, 12)}
    note = pick(workflow(cheapest_of=[NANO, MINI, BIG], route_by="best_quality"), measures)
    assert note["chosen"] == BIG and note["reason"].startswith("best rated")
    assert {c["model"]: c.get("reason") for c in note["considered"]}[NANO] == f"rated lower than {BIG}"
    assert next(c for c in note["considered"] if c["model"] == BIG)["pass_rate"] == 0.95


def test_a_model_measured_too_little_comes_after_the_measured_ones():
    """A model with few calls or scores is not compared (a lucky first call is no measure): the measured ones come
    first, whatever their price."""
    measures = {NANO: fast(NANO, 50, timed=model_stats.MIN_CALLS - 1), MINI: fast(MINI, 800)}
    note = pick(workflow(cheapest_of=[NANO, MINI], route_by="fastest"), measures)
    assert note["chosen"] == MINI
    [nano] = [c for c in note["considered"] if c["model"] == NANO]
    assert nano["measured"] is False and "not measured enough" in nano["reason"]
    few = {BIG: rated(BIG, 3, scores=3), MINI: rated(MINI, 6, scores=model_stats.MIN_SCORES)}
    assert pick(workflow(cheapest_of=[BIG, MINI], route_by="best_quality"), few)["chosen"] == MINI


def test_with_nothing_measured_yet_the_cheapest_is_picked():
    for measures in (None, {}, {BIG: fast(BIG, 10, timed=2)}):
        note = pick(workflow(cheapest_of=[BIG, MINI, NANO], route_by="fastest"), measures)
        assert note["chosen"] == NANO and "measured enough" in note["reason"], measures
        assert {c["model"]: c.get("reason") for c in note["considered"]}[MINI] == f"dearer than {NANO}"


def test_measures_never_make_an_unready_model_usable():
    measures = {"anthropic:claude-haiku-4-5": fast("anthropic:claude-haiku-4-5", 1)}  # no Anthropic key here
    note = pick(workflow(cheapest_of=["anthropic:claude-haiku-4-5", MINI], route_by="fastest"), measures)
    assert note["chosen"] == MINI


def test_an_unknown_order_is_the_cheapest_and_pick_by_needs_a_list():
    assert routing.route_by({"route_by": "random"}) == "cheapest" and routing.route_by({}) == "cheapest"
    assert routing.measured(workflow(cheapest_of=[MINI], route_by="fastest"))
    assert not routing.measured(workflow(cheapest_of=[MINI])) and not routing.measured(workflow(route_by="fastest"))
    found = [d for d in validate(workflow(route_by="best_quality"), default_registry()) if d.code == "W024"]
    assert [d.path for d in found] == ["config.route_by"] and "no models to pick from" in found[0].message
    assert not [d for d in validate(workflow(route_by="cheapest"), default_registry()) if d.code == "W024"]


def test_pick_by_is_a_gateway_setting_not_the_clients():
    from agentcanvas.adapters.langchain.nodes import GATEWAY_KEYS

    assert "route_by" in GATEWAY_KEYS  # never passed to the provider's client
    assert default_registry().get("model.chat").config_schema["properties"]["route_by"]["enum"] == [
        "cheapest", "fastest", "best_quality",
    ]  # fmt: skip


# ------------------------------------------------------------------------------------------ what counts ----
async def _deployed(app, api_client) -> tuple[str, str]:
    """A workflow with a published deployment (rows written directly)."""
    wf = await _make(api_client, _llm_ir({"model": MINI}))
    async with app.state.db.sessionmaker() as s:
        version = WorkflowVersion(id=new_id("ver"), workflow_id=wf, semver="1.0.0", ir={}, layout={}, ir_hash="h")
        s.add(version)
        await s.flush()
        dep = Deployment(id=new_id("dep"), workflow_id=wf, version_id=version.id)
        s.add(dep)
        await s.commit()
    return wf, dep.id


async def _scored(app, wf: str, dep: str | None, models: list[str], passed: list[bool], **kw: Any) -> None:
    origin, source = kw.get("origin", "api"), kw.get("source", "online")
    async with app.state.db.sessionmaker() as s:
        thread = Thread(id=new_id("th"), workflow_id=wf, deployment_id=dep)
        s.add(thread)
        await s.flush()
        run = Run(id=new_id("run"), thread_id=thread.id, ir_hash="h", status="success", models=models, origin=origin)
        s.add(run)
        await s.flush()
        for ok in passed:
            s.add(RunScore(id=new_id("rsc"), run_id=run.id, thread_id=thread.id, workflow_id=wf, deployment_id=dep,
                           evaluator="e", source=source, score=float(ok), passed=ok))  # fmt: skip
        await s.commit()


async def test_scores_of_deployment_runs_count_for_the_models_that_answered(app, api_client):
    wf, dep = await _deployed(app, api_client)
    await _scored(app, wf, dep, [BIG], [True] * 9 + [False])
    await _scored(app, wf, dep, [MINI, BIG], [True] * 4 + [False] * 6)  # counts for both
    # not counted: a rollout's shadow run, a rubric round inside a run, a draft run's score
    await _scored(app, wf, dep, [MINI], [True] * 30, origin="shadow")
    await _scored(app, wf, dep, [MINI], [True] * 30, source="rubric")
    await _scored(app, wf, None, [MINI], [True] * 30)
    async with app.state.db.sessionmaker() as s:
        found = await model_stats.load(s, DEV_ORG)
    assert (found[BIG].scores, found[BIG].passed) == (20, 13)
    assert (found[MINI].scores, found[MINI].passed) == (10, 4)
    assert found[BIG].quality == 0.65 and found[MINI].quality == 0.4
    note = pick(workflow(cheapest_of=[MINI, BIG], route_by="best_quality"), found)
    assert note["chosen"] == BIG
    async with app.state.db.sessionmaker() as s:  # another organisation sees none of it
        assert await model_stats.load(s, "org_other") == {}


async def test_old_scores_and_old_calls_are_not_counted(app, api_client):
    wf, dep = await _deployed(app, api_client)
    await _scored(app, wf, dep, [BIG], [True] * 12)
    today = datetime.now(UTC).date()
    async with app.state.db.sessionmaker() as s:
        await model_stats.record(s, DEV_ORG, today - timedelta(days=model_stats.LATENCY_DAYS), {MINI: [40, 40, 4000]})
        await model_stats.record(s, DEV_ORG, today, {BIG: [5, 5, 1000]})
        await model_stats.record(s, DEV_ORG, today, {BIG: [7, 6, 2000]})  # the same day adds up
        await s.commit()
        assert MINI not in await model_stats.load(s, DEV_ORG)
        later = await model_stats.load(s, DEV_ORG, today + timedelta(days=model_stats.QUALITY_DAYS))
    big = (await _load(app))[BIG]
    assert (big.calls, big.timed, big.latency_ms, big.scores) == (12, 11, 3000 / 11, 12)
    assert later == {}


async def _load(app) -> dict[str, Measured]:
    async with app.state.db.sessionmaker() as s:
        return await model_stats.load(s, DEV_ORG)


async def _stat_rows(app) -> list[ModelStat]:
    for _ in range(50):  # the finish hook runs right after the run's last event
        async with app.state.db.sessionmaker() as s:
            rows = list((await s.scalars(select(ModelStat).where(ModelStat.org_id == DEV_ORG))).all())
        if rows:
            return rows
        await asyncio.sleep(0.05)
    return []


async def test_a_run_counts_its_model_calls_and_names_its_models(app, api_client):
    from agentcanvas.testing import DemoResources

    app.state.resources_factory = lambda thread_id, wf: DemoResources()
    wf = await _make(api_client, _llm_ir({"model": MINI}))
    events = _events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"q": "hi"}})).text)
    assert events[-1]["type"] == "RUN_FINISHED"
    [usage] = [e["value"] for e in events if e.get("name") == "ac.usage"]
    assert isinstance(usage["latency_ms"], int)  # how long the call took
    [row] = await _stat_rows(app)
    assert (row.model, row.day, row.calls, row.timed) == (MINI, datetime.now(UTC).date(), 1, 1)
    assert row.latency_ms == usage["latency_ms"]
    async with app.state.db.sessionmaker() as s:
        assert (await s.scalars(select(Run.models))).all() == [[MINI]]


async def test_shadow_runs_are_not_counted(app):
    stats = app.state.model_stats
    shadow = SimpleNamespace(run_id="run_x", origin="shadow", project_id="prj_default", model_calls={MINI: [3, 3, 9]})
    await stats.on_run_finished(shadow, "success", None, [])
    assert await _load(app) == {}
    live = SimpleNamespace(**{**vars(shadow), "origin": "api"})
    await stats.on_run_finished(live, "success", None, [])
    assert (await _load(app))[MINI].calls == 3


async def test_old_rows_are_deleted(app):
    async with app.state.db.sessionmaker() as s:
        old = datetime.now(UTC).date() - timedelta(days=model_stats.KEEP_DAYS + 1)
        await model_stats.record(s, DEV_ORG, old, {BIG: [1, 1, 1]})
        await s.commit()
    live = SimpleNamespace(run_id="run_x", origin="api", project_id="prj_default", model_calls={MINI: [1, 1, 5]})
    await app.state.model_stats.on_run_finished(live, "success", None, [])
    async with app.state.db.sessionmaker() as s:
        assert (await s.scalars(select(ModelStat.model))).all() == [MINI]


async def test_a_run_picks_the_fastest_model_the_organisation_measured(app, api_client):
    from agentcanvas.testing import DemoResources

    app.state.resources_factory = lambda thread_id, wf: DemoResources()
    assert (await api_client.put("/v1/projects/prj_default/secrets/OPENAI_API_KEY", json={"value": "sk-test-key-123"})
            ).status_code == 204  # fmt: skip
    async with app.state.db.sessionmaker() as s:
        await model_stats.record(
            s, DEV_ORG, datetime.now(UTC).date(), {MINI: [30, 30, 30 * 2000], BIG: [30, 30, 30 * 400]}
        )
        await s.commit()
    wf = await _make(api_client, _llm_ir({"model": MINI, "cheapest_of": [MINI, BIG], "route_by": "fastest"}))
    events = _events((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"q": "hi"}})).text)
    (note,) = [e["value"] for e in events if e.get("name") == "ac.route"]
    assert note["chosen"] == BIG and note["by"] == "fastest", note
    assert {e["value"]["model"] for e in events if e.get("name") == "ac.usage"} == {BIG}
