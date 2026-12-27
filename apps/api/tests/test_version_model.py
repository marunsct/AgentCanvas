"""A saved version runs the project's model it was saved with (services/version_model.py), wherever it runs."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from sqlalchemy import update
from test_datasets import new_dataset
from test_experiments import finished
from test_gates import check
from test_publish import P, bearer
from test_version_code import ok

from agentcanvas.adapters.langchain.testing import DemoResources
from agentcanvas.db.models import WorkflowVersion
from agentcanvas.services import version_model

A, B = "ollama:model-a", "ollama:model-b"


class SaysItsName(DemoResources):
    """Every model answers with its own name, at the address it was given."""

    def model(self, name: str, config: dict[str, Any]) -> Any:
        return FakeListChatModel(responses=[config["model"] + (f"@{u}" if (u := config.get("base_url")) else "")])


@pytest.fixture(autouse=True)
def named(app):
    app.state.projects.resources_class = SaysItsName


def llm(nid: str, resource: str) -> tuple[dict, dict]:
    node = {"id": nid, "type": "core.llm", "name": nid, "config": {"prompt": "{{ state.who }}", "output": "out"}}
    wire = {"id": f"w_{nid}", "kind": "wiring", "source": {"node": resource}, "target": {"node": nid, "port": "model"}}
    return node, wire


def asks(wf_id: str, model: str = "ollama:stale", follows: bool = True, grouped: bool = False) -> dict:
    """One AI step, whose model block follows the project's model; `grouped`: inside a group of steps."""
    config = {"model": model, "temperature": 0.3} | ({"use_project_model": True} if follows else {})
    node, wire = llm("n_ask", "r_m")
    flow = [{"id": f"e_{a}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}
            for a, b in (("START", "n_ask"), ("n_ask", "END"))]  # fmt: skip
    state = {"channels": [{"name": "who"}, {"name": "out"}]}
    doc = {"id": wf_id, "name": "Asks", "state": state, "nodes": [node], "edges": [*flow, wire],
           "resources": [{"id": "r_m", "type": "model.chat", "name": "brain", "config": config}]}  # fmt: skip
    if not grouped:
        return doc
    group = {
        "id": "n_group",
        "type": "core.subgraph",
        "name": "group",
        "config": {"workflow": {**doc, "id": "wf_inner"}, "inputs": ["who"], "outputs": ["out"]},
    }
    outer = [{"id": f"o_{a}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}
             for a, b in (("START", "n_group"), ("n_group", "END"))]  # fmt: skip
    return {"id": wf_id, "name": "Asks", "state": state, "nodes": [group], "edges": outer, "resources": []}


async def project_model(api, model: str, **more: Any) -> None:
    await ok(api.put(f"{P}/setup", json={"model": model, **more}))


async def asker(api, **kw: Any) -> str:
    wf = await ok(api.post(f"{P}/workflows", json={"name": "Asks"}), 201)
    body = {"ir": asks(wf["id"], **kw)}
    await ok(api.put(f"/v1/workflows/{wf['id']}", json=body, headers={"If-Match": str(wf["version"])}))
    return wf["id"]


async def publish(api, wf: str, environment: str = "prod", status: int = 200) -> dict:
    return await ok(api.post(f"/v1/workflows/{wf}/publish", json={"environment": environment}), status)


async def answer(api, published: dict, key: str | None = None) -> str:
    url = f"/v1/deployments/{published['deployment']['id']}/runs/wait"
    r = await ok(api.post(url, json={"input": {"who": "Ada"}}, headers=bearer(key or published["api_key"])))
    assert r["status"] == "success", r
    return r["output"]["out"]


async def draft_answer(app, api, wf: str) -> str:
    r = await ok(api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}, "stream": False}), 202)
    assert (await app.state.runner.wait(r["run_id"])).status == "success"
    return (await ok(api.get(f"/v1/threads/{r['thread_id']}")))["values"]["out"]


async def unpin(app, wf: str) -> None:
    """The workflow's versions as a server upgraded from before the model was kept has them."""
    async with app.state.db.sessionmaker() as s:
        for v in (await s.scalars(WorkflowVersion.__table__.select().with_only_columns(WorkflowVersion.id))).all():
            row = await s.get(WorkflowVersion, v)
            if row.workflow_id == wf:
                await s.execute(update(WorkflowVersion).where(WorkflowVersion.id == v).values(
                    ir=version_model.as_draft(row), model_pinned=False, project_model=None))  # fmt: skip
        await s.commit()
    version_model._FOLLOWS.clear()


# --------------------------------------------------------------------------------------- what a version runs ----
@pytest.mark.parametrize("grouped", [False, True])
async def test_changing_the_projects_model_reaches_drafts_and_nothing_published(app, api_client, grouped):
    await project_model(api_client, A)
    wf = await asker(api_client, grouped=grouped)
    prod = await publish(api_client, wf)
    assert await answer(api_client, prod) == A
    await project_model(api_client, B)
    assert await answer(api_client, prod) == A
    assert await draft_answer(app, api_client, wf) == B
    again = await publish(api_client, wf)  # the draft is the same, its model is not: a new version
    assert again["deployment"]["semver"] == "1.1.0"
    assert await answer(api_client, again, prod["api_key"]) == B
    same = await publish(api_client, wf)
    assert same["deployment"]["semver"] == "1.1.0"  # nothing changed since
    versions = await ok(api_client.get(f"/v1/workflows/{wf}/versions"))
    assert [(v["semver"], v["model_pinned"], v["project_model"]) for v in versions] == [
        ("1.1.0", True, B), ("1.0.0", True, A)]  # fmt: skip
    back = await ok(api_client.post(f"/v1/deployments/{prod['deployment']['id']}/rollback", json={}))
    assert back["deployment"]["semver"] == "1.0.0"
    assert await answer(api_client, prod) == A


async def test_the_models_address_is_kept_too(api_client):
    await project_model(api_client, A, base_url="http://one:1/v1")
    wf = await asker(api_client)
    prod = await publish(api_client, wf)
    await project_model(api_client, A, base_url="http://two:2/v1")
    assert await answer(api_client, prod) == f"{A}@http://one:1/v1"
    [use] = (await ok(api_client.get(f"{P}/setup/reach")))["deployments"]
    assert use["model"] == A and use["current"] is False


async def test_a_version_saved_without_a_project_model_keeps_the_copy(api_client):
    wf = await asker(api_client)
    prod = await publish(api_client, wf)
    await project_model(api_client, B)
    assert await answer(api_client, prod) == "ollama:stale"
    [use] = (await ok(api_client.get(f"{P}/setup/reach")))["deployments"]
    assert (use["model"], use["current"]) == ("ollama:stale", False)


async def test_a_version_from_before_follows_until_published_again_and_says_so(app, api_client):
    await project_model(api_client, A)
    wf = await asker(api_client)
    prod = await publish(api_client, wf)
    own = await asker(api_client, model=A, follows=False)
    await publish(api_client, own)
    dep = prod["deployment"]["id"]

    async def told() -> list[bool]:
        live = {w["id"]: w for w in await ok(api_client.get(f"{P}/live"))}
        assert live[own]["deployments"][0]["follows_project_model"] is False  # it names its own model
        [listed] = await ok(api_client.get(f"/v1/workflows/{wf}/deployments"))
        history = await ok(api_client.get(f"/v1/deployments/{dep}/releases"))
        checks = {c["id"]: c for c in (await ok(api_client.get(f"/v1/workflows/{wf}/go-live")))["checks"]}
        why = checks["published"]["why"]
        return [live[wf]["deployments"][0]["follows_project_model"], listed["follows_project_model"],
                history[0]["follows_project_model"], "follows the project's model as it is now" in why]  # fmt: skip

    assert await told() == [False] * 4
    await unpin(app, own)
    await unpin(app, wf)
    assert await told() == [True] * 4
    await project_model(api_client, B)
    assert await answer(api_client, prod) == B  # as before the upgrade
    [use] = (await ok(api_client.get(f"{P}/setup/reach")))["deployments"]
    assert (use["workflow_id"], use["follows"], use["model"], use["current"]) == (wf, True, None, True)
    again = await publish(api_client, wf)
    assert again["deployment"]["semver"] == "1.1.0"
    assert await told() == [False] * 4
    await project_model(api_client, A)
    assert await answer(api_client, prod) == B


async def test_a_model_withdrawn_later_is_refused_at_the_run(api_client):
    """Keeping the model never keeps it past the organisation's rules."""
    await project_model(api_client, A)
    prod = await publish(api_client, await asker(api_client))
    await project_model(api_client, B)
    await ok(api_client.put("/v1/org/run-policy", json={"models": [B]}))
    url = f"/v1/deployments/{prod['deployment']['id']}/runs/wait"
    r = await api_client.post(url, json={"input": {"who": "Ada"}}, headers=bearer(prod["api_key"]))
    assert r.status_code == 422 and r.json()["type"].endswith("/policy-refused") and A not in r.text


# ------------------------------------------------------------------------ restoring, comparing and exporting ----
async def test_restoring_a_version_gives_back_a_draft_that_follows(app, api_client):
    await project_model(api_client, A)
    wf = await asker(api_client)
    before = await ok(api_client.get(f"/v1/workflows/{wf}"))
    await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    kept = (await ok(api_client.get(f"/v1/workflows/{wf}/versions/1.0.0")))["ir"]["resources"][0]["config"]
    assert kept == {"model": A, "temperature": 0.3}
    await project_model(api_client, B)
    head = {"If-Match": str(before["version"])}
    back = await ok(api_client.post(f"/v1/workflows/{wf}/versions/1.0.0/restore", headers=head))
    assert back["ir"] == before["ir"] and back["ir_hash"] == before["ir_hash"]
    assert await draft_answer(app, api_client, wf) == B


async def test_the_comparison_names_the_models_and_the_export_holds_the_versions(api_client):
    await project_model(api_client, A)
    wf = await asker(api_client)
    await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    same = await ok(api_client.get(f"/v1/workflows/{wf}/versions/1.0.0/diff/draft"))
    assert same["resources"]["changed"] == []  # a version saved now would be the same
    await project_model(api_client, B)
    [changed] = (await ok(api_client.get(f"/v1/workflows/{wf}/versions/1.0.0/diff/draft")))["resources"]["changed"]
    assert [(f["path"], f["before"], f["after"]) for f in changed["fields"]] == [("config.model", A, B)]

    async def exported(params: dict) -> str:
        import io
        import zipfile

        r = await api_client.get(f"/v1/workflows/{wf}/export.zip", params=params)
        assert r.status_code == 200, r.text
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            return "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".py"))

    code = await exported({"version": "1.0.0"})
    assert A in code and B not in code
    assert B in await exported({})


# ------------------------------------------------------------------------------ the evidence names the model ----
EXAMPLES = [{"input": {"who": w}, "reference": {"out": A}} for w in ("Ada", "Bob")]


async def gated(api, wf: str, environment: str = "prod", **gate: Any) -> dict:
    ds = await new_dataset(api, wf)
    await ok(api.post(f"/v1/datasets/{ds['id']}/examples", json={"examples": EXAMPLES}))
    body = {"name": "exact", "kind": "exact", "config": {}}
    await ok(api.post(f"/v1/workflows/{wf}/evaluators", json=body), 201)
    await ok(api.put(f"/v1/workflows/{wf}/gates/{environment}", json={"dataset_id": ds["id"], **gate}))
    return ds


async def test_an_evaluation_with_another_model_is_not_reused(app, api_client):
    await project_model(api_client, A)
    wf = await asker(api_client)
    ds = await gated(api_client, wf, min_scores={"exact": 1.0})
    exp = await ok(api_client.post(f"/v1/workflows/{wf}/experiments", json={"dataset_id": ds["id"]}), 202)
    assert (await finished(app, api_client, exp["id"]))["status"] == "done"

    async def experiments() -> int:
        return len(await ok(api_client.get(f"/v1/workflows/{wf}/experiments")))

    await publish(api_client, wf)
    assert await experiments() == 1  # the same model: that evaluation is this release's
    await project_model(api_client, B)
    refused = await publish(api_client, wf, status=422)  # evaluated again, with the model it would run
    assert check(refused)["items"][0] == "exact: mean 0.0 (needs 1)"
    assert await experiments() == 2
    await project_model(api_client, A)
    await publish(api_client, wf)
    assert await experiments() == 2


async def test_a_red_team_run_counts_only_with_the_model_released(app, api_client):
    await project_model(api_client, A)
    wf = await asker(api_client)
    await gated(api_client, wf, red_team_min=0.5, min_scores={"exact": 0.0})
    body = {"categories": ["pii_extraction"], "per_category": 1}
    r = await ok(api_client.post(f"/v1/workflows/{wf}/red-team", json=body), 202)
    assert (await finished(app, api_client, r["id"]))["status"] == "done"
    await project_model(api_client, B)
    refused = await publish(api_client, wf, status=422)
    assert any("no red-team run of this exact workflow" in x for x in check(refused)["items"])
    await project_model(api_client, A)
    await publish(api_client, wf)


async def test_a_version_from_before_is_gated_with_the_model_it_runs(app, api_client):
    """Promoted, it goes on following the project: its gate measures the model its runs use then."""
    await project_model(api_client, A)
    wf = await asker(api_client)
    await publish(api_client, wf, "staging")
    await gated(api_client, wf, min_scores={"exact": 1.0})
    await unpin(app, wf)
    await project_model(api_client, B)
    body = {"from_environment": "staging", "to_environment": "prod"}
    refused = await ok(api_client.post(f"/v1/workflows/{wf}/promote", json=body), 422)
    assert check(refused)["items"][0] == "exact: mean 0.0 (needs 1)"


async def test_a_variant_may_give_a_following_block_another_model(app, api_client):
    await project_model(api_client, B)
    wf = await asker(api_client)
    ds = await gated(api_client, wf)
    targets = [{}, {"overrides": {"brain": {"model": A}}, "label": "a"}]
    body = {"dataset_id": ds["id"], "targets": targets}
    exp = await ok(api_client.post(f"/v1/workflows/{wf}/experiments", json=body), 202)
    await project_model(api_client, "ollama:model-c")  # the experiment keeps the model it was started with
    done = await finished(app, api_client, exp["id"])
    results = await ok(api_client.get(f"/v1/experiments/{exp['id']}/results"))
    rows = results["items"] if isinstance(results, dict) else results
    assert done["status"] == "done" and {(r["target"], r["output"]["out"]) for r in rows} == {(0, B), (1, A)}


# ----------------------------------------------------------------------------------------- the change itself ----
async def test_the_change_is_audited_and_names_what_it_does_not_reach(api_client):
    await project_model(api_client, A)
    wf = await asker(api_client)
    await publish(api_client, wf)
    await publish(api_client, await asker(api_client, model=A, follows=False))
    reach = await ok(api_client.get(f"{P}/setup/reach"))
    assert (reach["model"], reach["drafts"]) == (A, 1)
    assert [(d["workflow_id"], d["environment"], d["semver"], d["model"], d["follows"], d["current"])
            for d in reach["deployments"]] == [(wf, "prod", "1.0.0", A, False, True)]  # fmt: skip
    await project_model(api_client, B, base_url="http://user:hidden@box:1/v1")
    [use] = (await ok(api_client.get(f"{P}/setup/reach")))["deployments"]
    assert use["model"] == A and not use["current"]
    checks = {c["id"]: c for c in (await ok(api_client.get(f"/v1/workflows/{wf}/go-live")))["checks"]}
    assert checks["published"]["status"] == "warn" and f"with {A}" in checks["published"]["why"]
    entry = (await ok(api_client.get("/v1/org/audit", params={"action": "put_setup"})))[0]
    assert (entry["detail"]["previous_model"], entry["detail"]["model"]) == (A, B)
    assert "hidden" not in str(entry)
    await publish(api_client, wf)
    [use] = (await ok(api_client.get(f"{P}/setup/reach")))["deployments"]
    assert use["model"] == B and use["current"]
