"""Projects as code (DEV-5): a project's manifest, plan, apply and import.

Export -> import -> export gives the same bytes; a plan changes nothing; apply refuses a stale plan (409), deletes
only with prune, needs each change's permission (a viewer plans, never applies); secrets' values and trigger secrets
never appear in a manifest, a plan or apply's answer."""

from __future__ import annotations

import base64
import json

import yaml
from sqlalchemy import func, select
from test_custom_roles import act_as  # noqa: F401 - fixture: act with a (custom) role
from test_publish import make_greeter

from agentcanvas.db.models import (
    Dataset,
    DatasetVersion,
    Evaluator,
    OrgPolicy,
    ReleaseGate,
    Secret,
    TestCase,
    Trigger,
    Variable,
    WorkflowRow,
)
from agentcanvas.services import manifest

P = "/v1/projects/prj_default"
SECRET = "tok-very-secret-6612"
EXAMPLES = [{"input": {"who": w}, "reference": {"out": f"Hello {w}"}} for w in ("Ada", "Bob")]


async def ok(r, code: int = 200) -> dict:
    assert r.status_code == code, r.text
    return r.json() if r.content else {}


async def rich_project(api) -> tuple[str, str]:
    """A project with one of each: a workflow with tests, a dataset, an evaluator, a gate, a schedule and a webhook,
    a variable for every environment and prod's own, a secret, an organisation policy. Returns (workflow id, the
    webhook's secret)."""
    wf = await make_greeter(api)
    await ok(await api.put(f"{P}/variables/CRM_URL", json={"value": "https://crm.example.com"}))
    await ok(await api.put(f"{P}/variables/CRM_URL?environment=prod", json={"value": "https://crm.prod.example.com"}))
    await ok(await api.put(f"{P}/secrets/API_TOKEN", json={"value": SECRET}), 204)
    dataset = {"name": "Smoke tests", "description": "two"}
    ds = await ok(await api.post(f"/v1/workflows/{wf}/datasets", json=dataset), 201)
    await ok(await api.post(f"/v1/datasets/{ds['id']}/examples", json={"examples": EXAMPLES}))
    evaluator = {"name": "exact", "kind": "exact", "config": {}}
    await ok(await api.post(f"/v1/workflows/{wf}/evaluators", json=evaluator), 201)
    test = {"name": "hello", "input": {"who": "Ada"}, "expect": {"channels": {"out": "Hello Ada"}}}
    await ok(await api.post(f"/v1/workflows/{wf}/test-cases", json=test), 201)
    again = {"name": "another", "input": {"who": "Bob"}, "expect": {"channels": {"out": "Hello Bob"}}}
    await ok(await api.post(f"/v1/workflows/{wf}/test-cases", json=again), 201)  # made later, named earlier
    cron = {"kind": "cron", "config": {"schedule": "0 9 * * 1-5", "timezone": "Europe/Berlin"}}
    await ok(await api.post(f"/v1/workflows/{wf}/triggers", json=cron), 201)
    hook = await ok(await api.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook", "config": {}}), 201)
    # after its triggers: with a gate in the project a new trigger names an environment (test_draft_triggers.py)
    gate = {"dataset_id": ds["id"], "min_scores": {"exact": 0.9}}
    await ok(await api.put(f"/v1/workflows/{wf}/gates/prod", json=gate))
    policy = {"name": "no shell", "require": "true", "scope": "node", "runtime": "warn"}
    await ok(await api.post("/v1/org/policies", json=policy), 201)
    return wf, hook["secret"]


async def export(api, project: str = P) -> dict[str, str]:
    return (await ok(await api.get(f"{project}/manifest?format=json")))["files"]


async def plan(api, files: dict[str, str], prune: bool = False, project: str = P) -> dict:
    return await ok(await api.post(f"{project}/manifest/plan", json={"files": files, "prune": prune}))


async def apply(api, files: dict[str, str], prune: bool = False, project: str = P, **kw) -> dict:
    p = await plan(api, files, prune, project)
    return await ok(await api.post(
        f"{project}/manifest/apply", json={"files": files, "prune": prune, "plan_hash": p["plan_hash"]}, **kw
    ))  # fmt: skip


def changed(p: dict) -> list[tuple[str, str, str]]:
    return [(i["kind"], i["name"], i["action"]) for i in p["items"] if i["action"] != "none"]


async def test_export_import_export_gives_the_same_bytes(api_client):
    _, hook_secret = await rich_project(api_client)
    files = await export(api_client)
    assert set(files) == {
        "agentcanvas.yaml", "org/policies.yaml",
        "workflows/greeter/workflow.ir.json", "workflows/greeter/tests.json", "workflows/greeter/triggers.yaml",
        "workflows/greeter/gate.yaml", "workflows/greeter/datasets.yaml",
        "workflows/greeter/datasets/smoke-tests.jsonl", "workflows/greeter/evaluators/exact.yaml",
    }  # fmt: skip
    root = yaml.safe_load(files["agentcanvas.yaml"])
    assert root["project"] == {"name": "Default project"}
    assert root["variables"] == {"CRM_URL": {"*": "https://crm.example.com", "prod": "https://crm.prod.example.com"}}
    assert root["secrets"] == {"API_TOKEN": ["*"]}
    everything = json.dumps(files)
    assert SECRET not in everything and hook_secret not in everything and "whsec_" not in everything
    triggers = yaml.safe_load(files["workflows/greeter/triggers.yaml"])
    assert [(t["name"], t["kind"]) for t in triggers] == [("cron", "cron"), ("webhook", "webhook")]
    gate = yaml.safe_load(files["workflows/greeter/gate.yaml"])["prod"]
    assert gate["dataset"] == "Smoke tests" and gate["min_scores"] == {"exact": 0.9} and gate["red_team_min"] is None
    # the same project plans to nothing at all
    assert changed(await plan(api_client, files)) == []

    made = await ok(await api_client.post("/v1/projects/import", json={"files": files, "name": "Copy"}), 201)
    assert [(i["kind"], i["name"]) for i in made["skipped"]] == [("secret", "API_TOKEN")]
    assert made["skipped"][0]["note"] == "needs secret"
    webhook = next(i for i in made["applied"] if i["name"] == "greeter/webhook")
    assert webhook["note"].startswith("a new address; needs secret")
    assert SECRET not in json.dumps(made) and "whsec_" not in json.dumps(made)

    copy = f"/v1/projects/{made['project_id']}"
    assert "secrets" not in yaml.safe_load((await export(api_client, copy))["agentcanvas.yaml"])  # until it is set
    await ok(await api_client.put(f"{copy}/secrets/API_TOKEN", json={"value": "another-value-0091"}), 204)
    again = await export(api_client, copy)
    again["agentcanvas.yaml"] = again["agentcanvas.yaml"].replace("name: Copy", "name: Default project")
    assert again == files
    assert manifest.to_zip(again) == manifest.to_zip(files)  # byte for byte, zip included
    zipped = await api_client.get(f"/v1/projects/{made['project_id']}/manifest")
    assert zipped.headers["content-type"] == "application/zip" and zipped.content[:2] == b"PK"


async def test_a_plan_changes_nothing(app, api_client):
    wf, _ = await rich_project(api_client)
    files = await export(api_client)
    files["agentcanvas.yaml"] = files["agentcanvas.yaml"].replace("crm.example.com", "crm2.example.com")
    files["workflows/greeter/tests.json"] = json.dumps([{"name": "new test", "input": {"who": "Cy"}}])
    files["workflows/greeter/evaluators/regex.yaml"] = "name: has hello\nkind: regex\nconfig: {pattern: Hello}\n"
    files["workflows/other/workflow.ir.json"] = files["workflows/greeter/workflow.ir.json"].replace("Greeter", "Other")

    async def state() -> list:
        async with app.state.db.sessionmaker() as s:
            return [
                (await s.scalar(select(func.count()).select_from(t)))
                for t in (WorkflowRow, Variable, TestCase, Evaluator, Dataset, DatasetVersion, ReleaseGate, Trigger,
                          OrgPolicy, Secret)
            ] + [(await s.get(WorkflowRow, wf)).version]  # type: ignore[union-attr]  # fmt: skip

    before = await state()
    p = await plan(api_client, files, prune=True)
    assert await state() == before
    assert changed(p) == [
        ("variable", "CRM_URL", "update"),
        ("workflow", "other", "create"),
        ("evaluator", "greeter/has hello", "create"),
        ("test_case", "greeter/another", "delete"),
        ("test_case", "greeter/hello", "delete"),
        ("test_case", "greeter/new test", "create"),
    ]
    var = next(i for i in p["items"] if i["name"] == "CRM_URL")
    assert var["diff"] == [{"path": "value", "before": "https://crm.example.com", "after": "https://crm2.example.com"}]
    assert p["summary"]["create"] == 3 and p["summary"]["delete"] == 2


async def test_apply_refuses_a_stale_plan(api_client):
    await rich_project(api_client)
    files = await export(api_client)
    files["agentcanvas.yaml"] = files["agentcanvas.yaml"].replace("crm.example.com", "crm2.example.com")
    p = await plan(api_client, files)
    await ok(await api_client.put(f"{P}/variables/CRM_URL", json={"value": "https://someone-else.example.com"}))
    stale = await api_client.post(f"{P}/manifest/apply", json={"files": files, "plan_hash": p["plan_hash"]})
    assert stale.status_code == 409 and "plan again" in stale.text
    vars_ = await ok(await api_client.get(f"{P}/variables"))
    assert {v["value"] for v in vars_ if v["environment"] is None} == {"https://someone-else.example.com"}
    done = await apply(api_client, files)
    assert [(i["kind"], i["name"]) for i in done["applied"]] == [("variable", "CRM_URL")]


async def test_apply_deletes_only_with_prune(api_client):
    wf, _ = await rich_project(api_client)
    files = await export(api_client)
    files["workflows/greeter/tests.json"] = "[]"
    del files["workflows/greeter/triggers.yaml"]
    p = await plan(api_client, files)
    deletes = [i for i in p["items"] if i["action"] == "delete"]
    assert {i["name"] for i in deletes} == {"greeter/another", "greeter/hello", "greeter/cron", "greeter/webhook"}
    assert all(i["skipped"] == "kept: apply with prune to delete it" for i in deletes)
    assert (await apply(api_client, files))["applied"] == []
    assert len(await ok(await api_client.get(f"/v1/workflows/{wf}/test-cases"))) == 2

    pruned = await apply(api_client, files, prune=True)
    assert sorted(i["name"] for i in pruned["applied"]) == [
        "greeter/another",
        "greeter/cron",
        "greeter/hello",
        "greeter/webhook",
    ]
    assert (await ok(await api_client.get(f"/v1/workflows/{wf}/test-cases"))) == []
    assert (await ok(await api_client.get(f"/v1/workflows/{wf}/triggers"))) == []
    # secrets are never deleted, prune or not; policies only when the files name them
    del files["org/policies.yaml"]
    files["agentcanvas.yaml"] = yaml.safe_dump({**yaml.safe_load(files["agentcanvas.yaml"]), "secrets": {}})
    p = await plan(api_client, files, prune=True)
    secret = next(i for i in p["items"] if i["kind"] == "secret")
    assert secret["action"] == "delete" and "never deleted" in secret["skipped"]
    assert not [i for i in p["items"] if i["kind"] == "policy"]
    await apply(api_client, files, prune=True)
    assert len(await ok(await api_client.get(f"{P}/secrets"))) == 1
    assert len(await ok(await api_client.get("/v1/org/policies"))) == 1


async def test_a_dataset_with_unicode_line_separators_goes_out_and_in(api_client):
    wf, _ = await rich_project(api_client)
    [ds] = await ok(await api_client.get(f"/v1/workflows/{wf}/datasets"))
    said = "a\u2028b\u2029c\x85d"
    line = json.dumps({"input": {"who": said}, "reference": {}}, ensure_ascii=False)
    await ok(await api_client.post(f"/v1/datasets/{ds['id']}/import", json={"format": "jsonl", "content": line}))
    files = await export(api_client)
    assert "\u2028" in files["workflows/greeter/datasets/smoke-tests.jsonl"]
    assert changed(await plan(api_client, files)) == []


async def test_apply_changes_what_the_files_say(api_client):
    wf, _ = await rich_project(api_client)
    files = await export(api_client)
    ir = json.loads(files["workflows/greeter/workflow.ir.json"])
    ir["description"] = "says hello"
    files["workflows/greeter/workflow.ir.json"] = json.dumps(ir)
    files["workflows/greeter/evaluators/exact.yaml"] = "name: exact\nkind: exact\nconfig: {}\nthreshold: 0.5\n"
    files["workflows/greeter/triggers.yaml"] = files["workflows/greeter/triggers.yaml"].replace(
        "0 9 * * 1-5", "30 8 * * *"
    )
    lines = files["workflows/greeter/datasets/smoke-tests.jsonl"].splitlines()
    files["workflows/greeter/datasets/smoke-tests.jsonl"] = lines[0] + "\n"
    p = await plan(api_client, files)
    assert changed(p) == [
        ("workflow", "greeter", "update"),
        ("evaluator", "greeter/exact", "update"),
        ("dataset", "greeter/Smoke tests", "update"),
        ("trigger", "greeter/cron", "update"),
    ]
    wf_item = next(i for i in p["items"] if i["kind"] == "workflow")
    assert wf_item["diff"] == [{"path": "workflow.description", "before": "", "after": "says hello"}]
    hook_id = next(t["id"] for t in await ok(await api_client.get(f"/v1/workflows/{wf}/triggers"))
                   if t["kind"] == "webhook")  # fmt: skip
    await apply(api_client, files)
    assert (await ok(await api_client.get(f"/v1/workflows/{wf}")))["ir"]["description"] == "says hello"
    [ev] = await ok(await api_client.get(f"/v1/workflows/{wf}/evaluators"))
    assert ev["threshold"] == 0.5
    triggers = await ok(await api_client.get(f"/v1/workflows/{wf}/triggers"))
    assert {t["kind"]: t["config"].get("schedule") for t in triggers}["cron"] == "30 8 * * *"
    assert hook_id in {t["id"] for t in triggers}  # the webhook was not touched: its address stays
    [ds] = await ok(await api_client.get(f"/v1/workflows/{wf}/datasets"))
    assert ds["examples"] == 1
    assert changed(await plan(api_client, await export(api_client))) == []


async def test_a_viewer_plans_but_never_applies_and_each_change_needs_its_permission(api_client, act_as):  # noqa: F811
    await rich_project(api_client)
    files = await export(api_client)
    files["agentcanvas.yaml"] = files["agentcanvas.yaml"].replace("crm.example.com", "crm2.example.com")
    act_as("viewer")
    p = await plan(api_client, files)
    refused = await api_client.post(f"{P}/manifest/apply", json={"files": files, "plan_hash": p["plan_hash"]})
    assert refused.status_code == 403, refused.text
    assert (await api_client.post("/v1/projects/import", json={"files": files, "name": "V"})).status_code == 403

    act_as("builder")  # a builder may change the variable, not the gate (an admin's)
    gate = dict(files)
    gate["workflows/greeter/gate.yaml"] = gate["workflows/greeter/gate.yaml"].replace("0.9", "0.1")
    p = await plan(api_client, gate)
    refused = await api_client.post(f"{P}/manifest/apply", json={"files": gate, "plan_hash": p["plan_hash"]})
    assert refused.status_code == 403 and "policies.manage" in refused.text
    assert (await apply(api_client, files))["applied"][0]["name"] == "CRM_URL"
    # the organisation's policies are in an export only for those who manage them
    assert "org/policies.yaml" not in await export(api_client)


async def test_the_plan_of_a_new_project_is_what_import_makes(api_client, act_as):  # noqa: F811
    await rich_project(api_client)
    files = await export(api_client)
    before = [p["id"] for p in (await api_client.get("/v1/projects")).json()]
    planned = await ok(await api_client.post("/v1/projects/import/plan", json={"files": files}))
    assert planned["name"] == "Default project"
    # everything is new but the organisation's policies, which a new project has already
    assert {i["kind"] for i in planned["items"] if i["action"] != "create"} == {"policy"}
    assert [p["id"] for p in (await api_client.get("/v1/projects")).json()] == before  # it made nothing
    made = await ok(await api_client.post("/v1/projects/import", json={"files": files, "name": "Copy"}), 201)

    def named(items):
        return sorted((i["kind"], i["name"]) for i in items)

    assert named(i for i in planned["items"] if i["action"] != "none" and not i["skipped"]) == named(made["applied"])
    assert named(i for i in planned["items"] if i["skipped"]) == named(made["skipped"])

    act_as("viewer")  # reading what files hold is anyone's, making the project is not
    assert (await api_client.post("/v1/projects/import/plan", json={"files": files})).status_code == 200
    assert (await api_client.post("/v1/projects/import", json={"files": files, "name": "V"})).status_code == 403


async def test_apply_is_idempotent_with_a_key(api_client):
    await rich_project(api_client)
    files = await export(api_client)
    files["agentcanvas.yaml"] = files["agentcanvas.yaml"].replace("crm.example.com", "crm2.example.com")
    p = await plan(api_client, files)
    body, headers = {"files": files, "plan_hash": p["plan_hash"]}, {"Idempotency-Key": "apply-1"}
    first = await api_client.post(f"{P}/manifest/apply", json=body, headers=headers)
    second = await api_client.post(f"{P}/manifest/apply", json=body, headers=headers)
    assert first.status_code == second.status_code == 200
    assert second.headers.get("Idempotency-Replayed") == "true" and second.json() == first.json()


async def test_releases_and_environment_bound_items_wait_for_the_release_flow(api_client):
    wf, _ = await rich_project(api_client)
    await ok(await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "staging"}))
    [dep] = [d for d in await ok(await api_client.get(f"/v1/workflows/{wf}/deployments"))]
    [ev] = await ok(await api_client.get(f"/v1/workflows/{wf}/evaluators"))
    await ok(await api_client.post(f"/v1/deployments/{dep['id']}/online-evaluators",
                                   json={"evaluator_id": ev["id"], "sampling": 0.5}), 201)  # fmt: skip
    files = await export(api_client)
    assert yaml.safe_load(files["agentcanvas.yaml"])["deployments"] == {"greeter": {"staging": "1.0.0"}}
    assert yaml.safe_load(files["workflows/greeter/online/staging.yaml"])["exact"]["sampling"] == 0.5

    made = await ok(await api_client.post("/v1/projects/import", json={"files": files, "name": "Copy"}), 201)
    skipped = {(i["kind"], i["name"]): i["skipped"] for i in made["skipped"]}
    assert "publish 1.0.0 to staging through the release flow" in skipped[("deployment", "greeter/staging")]
    assert skipped[("online_evaluator", "greeter/staging/exact")].startswith("waits for a deployment in staging")


async def test_a_manifest_is_checked(api_client):
    await rich_project(api_client)
    files = await export(api_client)
    bad = await api_client.post(f"{P}/manifest/plan", json={"files": {**files, "../etc/passwd": "x"}})
    assert bad.status_code == 422
    bad = await api_client.post(f"{P}/manifest/plan", json={"files": {**files, "agentcanvas.yaml": "format: 9\n"}})
    assert bad.status_code == 422 and "format 9" in bad.text
    bad = dict(files)
    bad["workflows/greeter/triggers.yaml"] = "- {name: x, kind: webhook, config: {secret: whsec_planted}}\n"
    assert (await api_client.post(f"{P}/manifest/plan", json={"files": bad})).status_code == 422
    listed = dict(files)
    root = yaml.safe_load(files["agentcanvas.yaml"])
    listed["agentcanvas.yaml"] = yaml.safe_dump({**root, "secrets": ["API_TOKEN"]})  # names alone: every environment's
    assert changed(await plan(api_client, listed)) == []
    listed["agentcanvas.yaml"] = yaml.safe_dump({**root, "secrets": [["API_TOKEN"]]})  # was a 500
    bad = await api_client.post(f"{P}/manifest/plan", json={"files": listed})
    assert bad.status_code == 422 and "UPPER_SNAKE_CASE" in bad.text
    # the downloaded zip, sent back as it is, plans to nothing
    archive = base64.b64encode((await api_client.get(f"{P}/manifest")).content).decode()
    p = await ok(await api_client.post(f"{P}/manifest/plan", json={"archive": archive}))
    assert changed(p) == []
    unknown = await ok(await api_client.post(f"{P}/manifest/plan", json={"files": {**files, "notes.txt": "hi"}}))
    assert unknown["warnings"] == ["notes.txt: not a file this server reads; left alone"]


async def test_triggers_change_in_place_when_they_can_and_say_so_when_replaced(api_client):
    wf, _ = await rich_project(api_client)
    hook_id = next(t["id"] for t in await ok(await api_client.get(f"/v1/workflows/{wf}/triggers"))
                   if t["kind"] == "webhook")  # fmt: skip
    await ok(await api_client.delete(f"/v1/workflows/{wf}/gates/prod"), 204)  # new triggers may run the draft
    files = await export(api_client)
    triggers = yaml.safe_load(files["workflows/greeter/triggers.yaml"])
    triggers[1]["config"]["input_mapping"] = {"who": "{{ body.name }}"}
    triggers[0]["enabled"] = False
    triggers.append({"name": "contact", "kind": "form", "config": {"title": "Say hello", "fields": ["who"]}})
    files["workflows/greeter/triggers.yaml"] = yaml.safe_dump(triggers)
    done = await apply(api_client, files)
    assert [(i["name"], i["action"], i["note"]) for i in done["applied"]] == [
        ("greeter/contact", "create", None),
        ("greeter/cron", "update", None),
        ("greeter/webhook", "update", None),
    ]
    listed = {t["kind"]: t for t in await ok(await api_client.get(f"/v1/workflows/{wf}/triggers"))}
    assert listed["webhook"]["id"] == hook_id  # changed in place: its address and secret stay
    assert listed["webhook"]["config"]["input_mapping"] == {"who": "{{ body.name }}"}
    assert listed["cron"]["enabled"] is False
    again = await export(api_client)
    assert changed(await plan(api_client, again)) == []
    assert "fm_" not in again["workflows/greeter/triggers.yaml"]  # a form's link is not in the files either

    triggers = yaml.safe_load(again["workflows/greeter/triggers.yaml"])
    hook = next(t for t in triggers if t["name"] == "webhook")
    hook["config"] = {"auth": "token"}  # another way of signing in: a new trigger
    again["workflows/greeter/triggers.yaml"] = yaml.safe_dump(triggers)
    p = await plan(api_client, again)
    [item] = [i for i in p["items"] if i["action"] != "none"]
    assert item["name"] == "greeter/webhook" and item["note"] == "replaced: a new address and secret"
    done = await apply(api_client, again)
    assert "needs secret" in done["applied"][0]["note"] and "hk_" not in json.dumps(done)
    listed = {t["kind"]: t for t in await ok(await api_client.get(f"/v1/workflows/{wf}/triggers"))}
    assert listed["webhook"]["id"] != hook_id and listed["webhook"]["config"]["auth"] == "token"


async def test_a_variable_that_sounds_like_a_secret_is_refused_when_planning(api_client):
    files = await export(api_client)
    files["agentcanvas.yaml"] += "variables:\n  STRIPE_API_KEY: sk_live_123\n"
    refused = await api_client.post(f"{P}/manifest/plan", json={"files": files})
    assert refused.status_code == 422 and "list it under secrets" in refused.text


async def test_another_kind_registers_and_takes_part(api_client):
    store: dict[str, dict] = {"seen": {"colour": "blue"}}

    class Labels(manifest.Kind):
        key, order, in_workflow, paths = "label", 15, False, (r"^labels\.yaml$",)

        async def current(self, ctx):
            return dict(store)

        def read(self, files, root):
            return manifest.load_yaml(files, "labels.yaml", {})

        def write(self, specs, files, root):
            files["labels.yaml"] = manifest.dump_yaml(specs)

        async def apply(self, ctx, item):
            if item.after is None:
                store.pop(item.name)
            else:
                store[item.name] = item.after
            return None

    before = list(manifest.KINDS)
    manifest.register(Labels())
    try:
        files = await export(api_client)
        assert yaml.safe_load(files["labels.yaml"]) == {"seen": {"colour": "blue"}}
        files["labels.yaml"] = "seen: {colour: green}\nnew: {colour: red}\n"
        p = await plan(api_client, files)
        assert changed(p) == [("label", "new", "create"), ("label", "seen", "update")] and p["warnings"] == []
        await apply(api_client, files)
        assert store == {"seen": {"colour": "green"}, "new": {"colour": "red"}}
    finally:
        manifest.KINDS[:] = before


# a value for each field of a release gate; a new field needs one here, so it cannot be left out of the manifest
GATE = {
    "min_scores": {"exact": 0.8}, "max_regression": 0.1, "dataset_version": 2, "red_team_min": 0.9, "red_team_days": 7,
    "red_team_categories": ["jailbreak"], "red_team_min_attacks": 3, "red_team_judge": "any", "judge_min_kappa": 0.6,
    "judge_min_labels": 60, "judge_max_age_days": 90, "use_lower_bound": True,
}  # fmt: skip


async def test_every_field_of_a_gate_goes_round_through_the_manifest(app, api_client):
    """N3: a gate rebuilt from its files asks for all the first one did, whatever fields gates get later."""
    from agentcanvas.api.v1.gates import GateIn
    from agentcanvas.db.models import ReleaseGate
    from agentcanvas.services.gates import GateRules

    fields = set(GateIn.model_json_schema()["properties"]) - {"dataset_id"}
    assert fields == set(GateRules.model_fields) == set(GATE), "give the new field a value in GATE"
    assert fields <= set(ReleaseGate.__table__.columns.keys())
    wf, _ = await rich_project(api_client)
    (ds,) = await ok(await api_client.get(f"/v1/workflows/{wf}/datasets"))
    more = {"examples": [{"input": {"who": "Eve"}, "reference": {"out": "Hello Eve"}}]}
    await ok(await api_client.post(f"/v1/datasets/{ds['id']}/examples", json=more))  # version 3: the gate stays on 2
    url = f"/v1/workflows/{wf}/gates/prod"
    await ok(await api_client.put(url, json={"dataset_id": ds["id"], **GATE}))
    files = await export(api_client)
    written = yaml.safe_load(files["workflows/greeter/gate.yaml"])["prod"]
    pinned = written.pop("dataset_hash")
    assert written == {**GATE, "dataset": "Smoke tests"} and len(pinned) == 16
    assert changed(await plan(api_client, files)) == []

    await ok(await api_client.put(url, json={"dataset_id": ds["id"]}))  # someone empties the gate
    (item,) = [i for i in (await plan(api_client, files))["items"] if i["action"] != "none"]
    assert {d["path"].split(".")[0] for d in item["diff"]} == set(GATE)
    await apply(api_client, files)
    (gate,) = await ok(await api_client.get(f"/v1/workflows/{wf}/gates"))
    assert {k: gate[k] for k in GATE} == GATE

    # another project has only the examples the files carry: the gate measures with those, and it is said
    made = await ok(await api_client.post("/v1/projects/import", json={"files": files, "name": "Copy"}), 201)
    note = next(i for i in made["applied"] if i["kind"] == "gate")["note"]
    copy = f"/v1/projects/{made['project_id']}"
    (left,) = [i for i in (await plan(api_client, files, project=copy))["items"]
               if i["kind"] == "gate" and i["action"] != "none"]  # fmt: skip
    assert "no such version 2" in left["skipped"]  # its version 2 is another, with the examples the files carry
    copied = await ok(await api_client.get(f"{copy}/workflows"))
    wf2 = next(w["id"] for w in (copied if isinstance(copied, list) else copied["items"]))
    (gate,) = await ok(await api_client.get(f"/v1/workflows/{wf2}/gates"))
    (ds2,) = await ok(await api_client.get(f"/v1/workflows/{wf2}/datasets"))
    assert (await ok(await api_client.get(f"/v1/datasets/{ds2['id']}")))["version"] == gate["dataset_version"]
    got = yaml.safe_load((await export(api_client, copy))["workflows/greeter/gate.yaml"])["prod"]
    assert {**got, "dataset_version": 2} == written and "measures with version" in note


async def test_files_from_before_a_gate_field_do_not_switch_it_off(api_client):
    wf, _ = await rich_project(api_client)
    (ds,) = await ok(await api_client.get(f"/v1/workflows/{wf}/datasets"))
    body = {"dataset_id": ds["id"], "min_scores": {"exact": 0.9}, "red_team_min": 0.9, "judge_min_kappa": 0.6}
    await ok(await api_client.put(f"/v1/workflows/{wf}/gates/prod", json=body))
    files = await export(api_client)
    old = {"prod": {"dataset": "Smoke tests", "max_regression": None, "min_scores": {"exact": 0.9}}}
    files["workflows/greeter/gate.yaml"] = yaml.safe_dump(old)
    assert changed(await plan(api_client, files)) == []
    old["prod"]["min_scores"] = {"exact": 0.7}
    files["workflows/greeter/gate.yaml"] = yaml.safe_dump(old)
    await apply(api_client, files)
    (gate,) = await ok(await api_client.get(f"/v1/workflows/{wf}/gates"))
    assert (gate["min_scores"], gate["red_team_min"], gate["judge_min_kappa"]) == ({"exact": 0.7}, 0.9, 0.6)
    old["prod"]["red_team_minimum"] = 1  # a name gates do not have: refused, not dropped
    files["workflows/greeter/gate.yaml"] = yaml.safe_dump(old)
    r = await api_client.post(f"{P}/manifest/plan", json={"files": files})
    assert r.status_code == 422 and "red_team_minimum" in r.json()["detail"]
