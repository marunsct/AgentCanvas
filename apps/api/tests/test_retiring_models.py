"""AIQ-06b: which workflows use a retiring model, across every project, and replacing it in one go."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select
from test_gateway import _llm_ir, _make

from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.db.models import AuditLog, Deployment, WorkflowVersion
from agentcanvas.ids import new_id
from agentcanvas.registry import default_registry
from agentcanvas.services import retiring_models

MINI, NANO, BIG, HAIKU = "openai:gpt-5-mini", "openai:gpt-6-luna", "openai:gpt-5.5", "anthropic:claude-haiku-4-5"


@pytest.fixture(autouse=True)
def nothing_retires_in_the_catalogue(monkeypatch):
    for m in default_registry().models():
        monkeypatch.setattr(m, "retires", None)
        monkeypatch.setattr(m, "replacement", None)


async def _retire(api, model: str = MINI, replacement: str | None = BIG, day: str = "2027-03-01") -> None:
    r = await api.put("/v1/org/models", json={"model_id": model, "retires": day, "replacement": replacement})
    assert r.status_code == 200, r.text


async def _draft(api, wf: str) -> dict[str, Any]:
    return (await api.get(f"/v1/workflows/{wf}")).json()


async def _publish(app, wf: str, ir: dict[str, Any]) -> None:
    async with app.state.db.sessionmaker() as s:
        version = WorkflowVersion(id=new_id("ver"), workflow_id=wf, semver="1.0.0", ir=ir, layout={}, ir_hash="h")
        s.add(version)
        await s.flush()
        s.add(Deployment(id=new_id("dep"), workflow_id=wf, version_id=version.id, environment="prod"))
        await s.commit()


async def test_the_report_lists_drafts_published_versions_and_projects_that_use_a_retiring_model(app, api_client):
    await _retire(api_client)
    main = await _make(api_client, _llm_ir({"model": MINI, "fallbacks": [HAIKU]}))
    picks = await _make(api_client, _llm_ir({"model": BIG, "cheapest_of": [BIG, MINI]}))
    follows = await _make(api_client, _llm_ir({"model": MINI, "use_project_model": True}))
    moved_on = await _make(api_client, _llm_ir({"model": BIG}))  # its published version still uses it
    await _make(api_client, _llm_ir({"model": NANO}))  # not listed
    await _publish(app, moved_on, _llm_ir({"model": MINI}))
    report = (await api_client.get("/v1/org/models/retiring")).json()
    [model] = report["models"]
    assert (model["model"], model["retires"], model["replacement"], model["retired"]) == (MINI, "2027-03-01", BIG,
                                                                                          False)  # fmt: skip
    uses = {u["workflow_id"]: u for u in model["workflows"]}
    assert set(uses) == {main, picks, follows, moved_on} and report["workflows"] == 4
    assert uses[main]["blocks"] == ["m"] and uses[picks]["blocks"] == ["m (to pick from)"]
    assert uses[follows]["follows_project_model"] and not uses[main]["follows_project_model"]
    assert uses[moved_on]["blocks"] == [] and uses[moved_on]["environments"] == ["prod"]
    assert uses[main]["project_id"] == "prj_default" and uses[main]["project_name"]
    assert model["projects"] == []


async def test_replace_saves_each_draft_as_an_edit_and_leaves_what_follows_the_project(app, api_client):
    await _retire(api_client)
    main = await _make(api_client, _llm_ir({"model": MINI, "fallbacks": [BIG, HAIKU]}))
    picks = await _make(api_client, _llm_ir({"model": NANO, "cheapest_of": [MINI, BIG, NANO]}))
    follows = await _make(api_client, _llm_ir({"model": MINI, "use_project_model": True}))
    before = {wf: (await _draft(api_client, wf))["version"] for wf in (main, picks, follows)}
    r = await api_client.post("/v1/org/models/retiring/replace", json={"model": MINI})
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["replacement"], out["workflows"], out["blocks"], out["following"]) == (BIG, 2, 2, 1)
    assert out["skipped"] == []
    config = (await _draft(api_client, main))["ir"]["resources"][0]["config"]
    assert config["model"] == BIG and config["fallbacks"] == [HAIKU]  # not its own backup
    assert (await _draft(api_client, picks))["ir"]["resources"][0]["config"]["cheapest_of"] == [BIG, NANO]
    assert (await _draft(api_client, main))["version"] == before[main] + 1
    assert (await _draft(api_client, follows))["version"] == before[follows]  # the project's model decides
    async with app.state.db.sessionmaker() as s:
        assert "replace_retiring_model" in set((await s.scalars(select(AuditLog.action))).all())
    report = (await api_client.get("/v1/org/models/retiring")).json()
    assert [u["workflow_id"] for m in report["models"] for u in m["workflows"]] == [follows]


async def test_replace_only_the_workflows_named(api_client):
    await _retire(api_client)
    one, two = [await _make(api_client, _llm_ir({"model": MINI})) for _ in range(2)]
    out = (await api_client.post("/v1/org/models/retiring/replace",
                                 json={"model": MINI, "workflow_ids": [two, "wf_elsewhere"]})).json()  # fmt: skip
    assert out["workflows"] == 1 and [s["workflow_id"] for s in out["skipped"]] == ["wf_elsewhere"]
    assert (await _draft(api_client, one))["ir"]["resources"][0]["config"]["model"] == MINI
    assert (await _draft(api_client, two))["ir"]["resources"][0]["config"]["model"] == BIG


async def test_a_replacement_must_be_named_allowed_and_not_retired(api_client):
    await _retire(api_client, replacement=None)
    await _make(api_client, _llm_ir({"model": MINI}))
    replace = "/v1/org/models/retiring/replace"
    r = await api_client.post(replace, json={"model": MINI})
    assert r.status_code == 422 and "names none" in r.text
    assert (await api_client.post(replace, json={"model": MINI, "replacement": MINI})).status_code == 422
    await _retire(api_client, model=NANO, replacement=None, day="2020-01-01")
    r = await api_client.post(replace, json={"model": MINI, "replacement": NANO})
    assert r.status_code == 422 and "retired too" in r.text
    assert (await api_client.put("/v1/org/models/approval", json={"model_id": BIG, "blocked": True})).status_code == 200
    r = await api_client.post(replace, json={"model": MINI, "replacement": BIG})
    assert r.status_code == 422 and "blocks" in r.text


async def test_only_admins_see_the_report_and_replace(app, api_client):
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="u_b", org_id="org_default", role="builder")
    try:
        assert (await api_client.get("/v1/org/models/retiring")).status_code == 403
        assert (await api_client.post("/v1/org/models/retiring/replace", json={"model": MINI})).status_code == 403
        assert (await api_client.get("/v1/org/models/stats")).status_code == 200  # counts, no workflow names
    finally:
        app.dependency_overrides.pop(current_user, None)


def test_a_replacement_from_another_provider_never_gets_the_blocks_key_or_address():
    doc = {"resources": [{"type": "model.chat", "name": "m", "config": {
        "model": MINI, "base_url": "https://proxy.example/v1", "api_key": {"$secret": "OPENAI_KEY"}, "temperature": 0.1,
    }}]}  # fmt: skip
    out, changed, left = retiring_models.replaced(doc, MINI, HAIKU)
    assert (changed, left) == (1, 0)
    assert out["resources"][0]["config"] == {"model": HAIKU, "temperature": 0.1}
    assert doc["resources"][0]["config"]["model"] == MINI  # the document given is untouched
    same, _, _ = retiring_models.replaced(doc, MINI, BIG)  # the same provider: kept
    assert same["resources"][0]["config"]["base_url"] == "https://proxy.example/v1"
