"""DEV-2: secrets, variables and connections per environment. A value for every environment, and an environment's own
value on top: a prod deployment's runs use prod's, the draft every environment's; masking covers every value of
every environment; the release checklist checks the target environment; an export lists the variables' names."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from sqlalchemy import select
from test_custom_roles import _role, act_as  # noqa: F401 - fixture: act with a (custom) role
from test_publish import bearer
from test_secrets import events, script_wf

from agentcanvas.db.models import Connection, Secret, Variable
from agentcanvas.db.rls import TENANT_TABLES
from agentcanvas.services.secrets import to_hide

P = "/v1/projects/prj_default"
DEFAULT, PROD = "tok-default-9911", "tok-prod-4477"
WHICH = (
    "from agentcanvas.sdk import secret\n\n\ndef run(state):\n    v = secret('API_TOKEN')\n"
    f"    return {{'out': 'prod' if v == {PROD!r} else 'default' if v == {DEFAULT!r} else 'other'}}\n"
)


async def set_both(api) -> None:
    assert (await api.put(f"{P}/secrets/API_TOKEN", json={"value": DEFAULT})).status_code == 204
    assert (await api.put(f"{P}/secrets/API_TOKEN?environment=prod", json={"value": PROD})).status_code == 204


def last(stream: str) -> dict:
    return events(stream)[-1]


async def test_an_environment_value_wins_over_every_environment_s(app, api_client):
    await set_both(api_client)
    listed = (await api_client.get(f"{P}/secrets")).json()
    assert [(s["name"], s["environment"]) for s in listed] == [("API_TOKEN", None), ("API_TOKEN", "prod")]
    assert DEFAULT not in json.dumps(listed) and PROD not in json.dumps(listed)
    projects = app.state.projects
    assert projects.secrets_for("prj_default") == {"API_TOKEN": DEFAULT}
    assert projects.secrets_for("prj_default", "prod") == {"API_TOKEN": PROD}
    assert projects.secrets_for("prj_default", "dev") == {"API_TOKEN": DEFAULT}  # no own value: every environment's
    async with app.state.db.sessionmaker() as s:  # each value encrypted at rest
        rows = (await s.scalars(select(Secret).where(Secret.name == "API_TOKEN"))).all()
        assert {r.environment for r in rows} == {None, "prod"}
        assert all(DEFAULT.encode() not in r.ciphertext and PROD.encode() not in r.ciphertext for r in rows)
    # replacing prod's own value leaves every environment's alone; deleting it falls back to every environment's
    again = await api_client.put(f"{P}/secrets/API_TOKEN?environment=prod", json={"value": "tok-prod-5588"})
    assert again.status_code == 204
    assert projects.secrets_for("prj_default", "prod") == {"API_TOKEN": "tok-prod-5588"}
    assert projects.secrets_for("prj_default") == {"API_TOKEN": DEFAULT}
    assert (await api_client.delete(f"{P}/secrets/API_TOKEN?environment=prod")).status_code == 204
    assert projects.secrets_for("prj_default", "prod") == {"API_TOKEN": DEFAULT}
    assert (await api_client.delete(f"{P}/secrets/API_TOKEN?environment=prod")).status_code == 404
    assert (await api_client.put(f"{P}/secrets/API_TOKEN?environment=Prod", json={"value": PROD})).status_code == 422


async def test_an_environment_must_be_one_of_the_organisation_s(api_client):
    assert (await api_client.put("/v1/org/settings", json={"environments": ["staging", "prod"]})).status_code == 200
    refused = await api_client.put(f"{P}/secrets/API_TOKEN?environment=qa", json={"value": PROD})
    assert refused.status_code == 422 and "Settings > Organisation" in refused.text
    assert (await api_client.put(f"{P}/variables/CRM_URL?environment=qa", json={"value": "x"})).status_code == 422
    assert (await api_client.put(f"{P}/secrets/API_TOKEN?environment=staging", json={"value": PROD})).status_code == 204


async def test_a_prod_deployment_runs_with_prod_s_values_and_the_draft_with_every_environment_s(app, api_client):
    await set_both(api_client)
    wf = await script_wf(api_client, "which", WHICH)
    assert last((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={})).text)["output"]["out"] == "default"

    prod = (await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})).json()
    res = await api_client.post(
        f"/v1/deployments/{prod['deployment']['id']}/runs/wait", json={"input": {}}, headers=bearer(prod["api_key"])
    )
    assert res.json()["status"] == "success" and res.json()["output"]["out"] == "prod", res.text

    dev = (await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "dev"})).json()
    res = await api_client.post(
        f"/v1/deployments/{dev['deployment']['id']}/runs/wait", json={"input": {}}, headers=bearer(dev["api_key"])
    )
    assert res.json()["output"]["out"] == "default"

    # a builder who may publish there tries the draft as prod
    as_prod = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"environment": "prod"})
    assert last(as_prod.text)["output"]["out"] == "prod"


async def test_running_the_draft_as_an_environment_that_needs_approval_is_refused(api_client):
    await set_both(api_client)
    wf = await script_wf(api_client, "which", WHICH)
    rule = {"environment": "prod", "required_approvals": 1}
    assert (await api_client.put("/v1/org/environments/prod/rule", json=rule)).status_code == 200
    refused = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"environment": "prod"})
    assert refused.status_code == 403 and "approval" in refused.text
    ok = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"environment": "staging"})
    assert last(ok.text)["output"]["out"] == "default"


async def test_running_as_an_environment_needs_the_permission_to_publish(api_client, act_as):  # noqa: F811
    await set_both(api_client)
    wf = await script_wf(api_client, "which", WHICH)
    role = await _role(api_client, "runner", "builder", denies=["deployment.publish"])
    act_as("builder", role["key"])
    refused = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"environment": "dev"})
    assert refused.status_code == 403 and "deployment.publish" in refused.text
    assert last((await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={})).text)["output"]["out"] == "default"


async def test_every_environment_s_value_is_masked_wherever_a_conversation_shows(app, api_client):
    await set_both(api_client)
    leaks = await script_wf(
        api_client,
        "leaks",
        "from agentcanvas.sdk import secret\n\n\ndef run(state):\n    return {'out': 'value ' + secret('API_TOKEN')}\n",
    )
    pub = (await api_client.post(f"/v1/workflows/{leaks}/publish", json={"environment": "prod"})).json()
    res = await api_client.post(
        f"/v1/deployments/{pub['deployment']['id']}/runs/wait", json={"input": {}}, headers=bearer(pub["api_key"])
    )
    assert PROD not in res.text and res.json()["output"]["out"] == "value ***"
    thread = res.json()["thread_id"]
    for read in ("", "/history?include_values=true", "/explain"):  # read through the draft's resolver
        r = await api_client.get(f"/v1/threads/{thread}{read}")
        assert r.status_code == 200 and PROD not in r.text, read
    draft = app.state.projects.resources("prj_default")
    assert {DEFAULT, PROD} <= set(to_hide(draft).values())
    assert PROD in list(app.state.secrets.masked())  # traces
    from agentcanvas.log import hide_secret_values

    line = hide_secret_values(None, "error", {"event": "call failed", "exception": f"401 for token={PROD}"})
    assert line["exception"] == "401 for token=***"  # and log lines


def _with_refs(ir: dict) -> dict:
    headers = {"Authorization": {"$secret": "ONLY_PROD"}, "X-Crm": {"$var": "CRM_URL"}}
    ir["resources"] = [
        {
            "id": "r_t",
            "type": "tool.http",
            "name": "crm",
            "config": {
                "url": "https://crm.example.com/x",
                "allowed_domains": ["crm.example.com"],
                "headers": headers,
                "description": "Look a customer up in the CRM",
            },
        }
    ]
    return ir


async def test_the_checklist_checks_the_environment_it_releases_to(app, api_client):
    wf = await script_wf(api_client, "refs", WHICH)
    ir = (await api_client.get(f"/v1/workflows/{wf}")).json()["ir"]
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": _with_refs(ir)}, headers={"If-Match": "2"})
    assert r.status_code == 200, r.text
    assert (await api_client.put(f"{P}/secrets/ONLY_PROD?environment=prod", json={"value": PROD})).status_code == 204
    crm = await api_client.put(f"{P}/variables/CRM_URL?environment=prod", json={"value": "https://crm"})
    assert crm.status_code == 200

    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "dev"})
    assert refused.status_code == 422, refused.text
    failed = {c["name"]: c for c in refused.json()["checklist"] if not c["ok"]}
    assert failed["secrets"]["items"] == ["ONLY_PROD"] and failed["secrets"]["detail"] == "missing: ONLY_PROD (in dev)"
    assert failed["variables"]["items"] == ["CRM_URL"]

    ok = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})
    assert ok.status_code == 200, ok.text
    checks = {c["name"]: c for c in ok.json()["checklist"]}
    assert checks["secrets"]["ok"] and checks["variables"]["ok"]


async def test_variables_are_shown_resolved_per_environment_and_never_hold_a_key(app, api_client):
    url = f"{P}/variables/CRM_URL"
    assert (await api_client.put(url, json={"value": "https://crm.dev.example"})).status_code == 200
    put = await api_client.put(f"{url}?environment=prod", json={"value": "https://crm.example"})
    assert put.status_code == 200 and put.json()["environment"] == "prod"
    listed = (await api_client.get(f"{P}/variables")).json()
    assert [(v["name"], v["environment"], v["value"]) for v in listed] == [
        ("CRM_URL", None, "https://crm.dev.example"), ("CRM_URL", "prod", "https://crm.example"),
    ]  # fmt: skip
    projects = app.state.projects
    assert projects.resources("prj_default", "prod").resolve({"$var": "CRM_URL"}) == "https://crm.example"
    assert projects.resources("prj_default", "dev").resolve({"$var": "CRM_URL"}) == "https://crm.dev.example"
    assert projects.resources("prj_default").resolve({"$var": "CRM_URL"}) == "https://crm.dev.example"
    with pytest.raises(KeyError, match="variable 'NOPE' is not set for this project in prod"):
        projects.resources("prj_default", "prod").resolve({"$var": "NOPE"})
    # a change reaches the resolvers already made, in place
    assert (await api_client.put(f"{url}?environment=prod", json={"value": "https://crm2.example"})).status_code == 200
    assert projects.resources("prj_default", "prod").resolve({"$var": "CRM_URL"}) == "https://crm2.example"

    refused = await api_client.put(f"{P}/variables/CRM_API_KEY", json={"value": "k"})
    assert refused.status_code == 422 and "secret" in refused.text
    assert (await api_client.put(f"{P}/variables/bad-name", json={"value": "x"})).status_code == 422
    assert (await api_client.delete(f"{url}?environment=prod")).status_code == 204
    assert projects.resources("prj_default", "prod").resolve({"$var": "CRM_URL"}) == "https://crm.dev.example"
    assert (await api_client.delete(f"{url}?environment=prod")).status_code == 404
    assert TENANT_TABLES["project_variable"] == ("project_id", "project")
    async with app.state.db.sessionmaker() as s:
        assert len((await s.scalars(select(Variable))).all()) == 1


async def test_a_viewer_sees_variables_but_cannot_change_them(api_client, act_as):  # noqa: F811
    assert (await api_client.put(f"{P}/variables/REGION", json={"value": "eu"})).status_code == 200
    act_as("viewer")
    assert (await api_client.get(f"{P}/variables")).status_code == 200
    assert (await api_client.put(f"{P}/variables/REGION", json={"value": "us"})).status_code == 403


HOOK = {"name": "Alerts", "kind": "webhook", "config": {}, "secret": {"url": "https://hooks.example.com/every"}}


async def test_a_connection_of_an_environment_replaces_every_environment_s_there(app, api_client):
    url = f"{P}/action-connections"
    every = await api_client.post(url, json=HOOK)
    assert every.status_code == 201 and every.json()["environment"] is None, every.text
    prod = await api_client.post(
        url, json={**HOOK, "environment": "prod", "secret": {"url": "https://hooks.example.com/prod"}}
    )
    assert prod.status_code == 201 and prod.json()["environment"] == "prod", prod.text
    again = await api_client.post(url, json={**HOOK, "environment": "prod"})
    assert again.status_code == 409 and "in prod" in again.text
    listed = (await api_client.get(url)).json()
    assert [(c["name"], c["environment"]) for c in listed] == [("Alerts", None), ("Alerts", "prod")]

    actions = app.state.actions
    in_prod = await actions.for_project("prj_default", "prod").connection("Alerts")
    in_dev = await actions.for_project("prj_default", "dev").connection("Alerts")
    draft = await actions.for_project("prj_default").connection("Alerts")
    assert in_prod.secret["url"].endswith("/prod") and in_dev.secret["url"].endswith("/every")
    assert draft.secret["url"].endswith("/every")
    assert app.state.projects.resources("prj_default", "prod").actions.environment == "prod"
    async with app.state.db.sessionmaker() as s:
        rows = (await s.scalars(select(Connection).where(Connection.name == "Alerts"))).all()
        assert {r.environment for r in rows} == {None, "prod"}


async def test_an_export_lists_the_variables_it_needs(api_client):
    wf = await script_wf(api_client, "exported", WHICH)
    ir = (await api_client.get(f"/v1/workflows/{wf}")).json()["ir"]
    await api_client.put(f"/v1/workflows/{wf}", json={"ir": _with_refs(ir)}, headers={"If-Match": "2"})
    r = await api_client.get(f"/v1/workflows/{wf}/export.zip")
    assert r.status_code == 200, r.text[:500]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    env = next(z.read(n).decode() for n in z.namelist() if n.endswith(".env.example"))
    assert "CRM_URL=" in env and "ONLY_PROD=" in env
    server = next(z.read(n).decode() for n in z.namelist() if n.endswith("/server.py") and "/src/" in n)
    assert 'VARIABLES = ["CRM_URL"]' in server
