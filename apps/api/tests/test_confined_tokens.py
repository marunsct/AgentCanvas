"""A token confined to environments (SEC-5, api/confined.py) changes only what they run.

`CALLS` is the table: for each route, the request that changes production (or what every environment shares), which a
token for staging may not make whatever its role, and, where there is one, the same request for staging, which it may.
The other tests walk the OpenAPI document, so a new route that names an environment, or a new setting of a project or
an organisation, has to be put in the table or explained."""

from __future__ import annotations

import re
from typing import Any

import pytest
from test_auth import bearer
from test_publish import make_greeter
from test_service_accounts import _account, _token, client, settings  # noqa: F401 - fixtures: Alice, OIDC sign-in on

from agentcanvas.api.confined import OF_ONE, ORG_WIDE, PROJECT_WIDE, SERVICE_CONNECTION, TRIES

P = "/v1/projects/prj_default"
STAGING, PROD, EVERY = "staging", "production", None
CRON = {"kind": "cron", "config": {"schedule": "0 9 * * *"}}
HTTP = {"kind": "http_auth", "config": {"hosts": ["api.example.com"], "scheme": "bearer"}, "secret": {"token": "t"}}
ONLINE = {"evaluator_id": "{evaluator}"}

# (method, route, body, query): `{dep}` and the others are filled in with the ids of one environment's own
# (`{x}` in a path parameter's place). Each is sent for production (403); `also`: for staging too (not 403)
D = "/v1/deployments/{dep_id}"
CALLS: list[tuple[str, str, Any, bool]] = [
    # its releases
    ("POST", "/v1/workflows/{wf_id}/publish", {"environment": "{env}"}, True),
    ("POST", "/v1/workflows/{wf_id}/promote", {"to_environment": "{env}", "from_environment": "{env}"}, True),
    ("POST", D + "/rollback", {}, True),
    ("DELETE", D, None, False),
    ("POST", D + "/rollout", {"version": "1.0.0", "mode": "canary"}, True),
    ("POST", D + "/rollout/advance", {}, True),
    ("POST", D + "/rollout/abort", {}, True),
    ("POST", "/v1/release-requests/{req_id}/approve", {}, False),
    ("POST", "/v1/release-requests/{req_id}/reject", {}, False),
    ("POST", "/v1/release-requests/{req_id}/withdraw", {}, True),
    # who may call it, and how it answers
    ("POST", D + "/keys", {"name": "ci"}, True),
    ("DELETE", D + "/keys/{key_id}", None, True),
    ("POST", D + "/rotate-key", {}, True),
    ("POST", D + "/callback-secret", None, True),
    ("PUT", D + "/oauth", {"enabled": False}, True),
    ("PUT", D + "/limits", {}, True),
    ("PUT", D + "/run-limit", {"max_running": 1}, True),
    ("PUT", D + "/share", {"enabled": False}, True),
    ("POST", D + "/share/regenerate", None, True),
    ("PUT", D + "/app", {"enabled": False}, True),
    ("PUT", D + "/channels/slack", {"bot_token": "xoxb-1", "signing_secret": "s" * 32}, True),
    ("DELETE", D + "/channels/slack", None, True),
    ("PUT", D + "/channels/teams", {}, True),
    ("DELETE", D + "/channels/teams", None, True),
    ("PUT", D + "/system-record", {}, True),
    ("POST", D + "/online-evaluators", ONLINE, True),
    ("PATCH", "/v1/online-evaluators/{oev_id}", {"sampling": 0.5}, True),
    ("DELETE", "/v1/online-evaluators/{oev_id}", None, True),
    ("POST", D + "/scores/backfill", {}, True),
    ("POST", "/v1/workflows/{wf_id}/runs/stream", {"input": {"who": "x"}, "environment": "{env}"}, True),
    # its triggers and gates, and what it takes to release there
    ("POST", "/v1/workflows/{wf_id}/triggers", {**CRON, "environment": "{env}"}, True),
    ("PATCH", "/v1/triggers/{trigger_id}", {"enabled": False}, True),
    ("POST", "/v1/triggers/{trigger_id}/listen", {}, True),
    ("POST", "/v1/triggers/{trigger_id}/poll-now", None, True),
    ("DELETE", "/v1/triggers/{trigger_id}", None, True),
    ("PUT", "/v1/workflows/{wf_id}/gates/{environment}", {"dataset_id": "ds_none"}, True),
    ("DELETE", "/v1/workflows/{wf_id}/gates/{environment}", None, True),
    ("PUT", "/v1/org/environments/{name}/rule", {}, True),
    ("DELETE", "/v1/org/environments/{name}/rule", None, True),
    # its own values
    ("PUT", P + "/secrets/{name}?environment={env}", {"value": "v"}, True),
    ("DELETE", P + "/secrets/{name}?environment={env}", None, True),
    ("PUT", P + "/variables/{name}?environment={env}", {"value": "v"}, True),
    ("DELETE", P + "/variables/{name}?environment={env}", None, True),
    ("POST", P + "/action-connections", {**HTTP, "name": "crm 2", "environment": "{env}"}, True),
    ("PATCH", P + "/action-connections/{conn_id}", {"name": "crm 3"}, True),
    ("DELETE", P + "/action-connections/{conn_id}", None, True),
    # every environment's value reaches production too
    ("PUT", P + "/secrets/OPENAI_API_KEY", {"value": "v"}, False),
    ("DELETE", P + "/secrets/OPENAI_API_KEY", None, False),
    ("PUT", P + "/variables/CRM_URL", {"value": "v"}, False),
    ("DELETE", P + "/variables/CRM_URL", None, False),
    ("POST", P + "/action-connections", {**HTTP, "name": "crm 2"}, False),
    # what a whole project shares
    ("PUT", P + "/model-defaults", {}, False),
    ("PUT", P + "/spending-caps", {}, False),
    ("PUT", P + "/run-limit", {"max_running": 1}, False),
    ("PUT", P + "/setup", {"model": "openai:gpt-5"}, False),
    ("PUT", P + "/sandbox", {}, False),
    ("PUT", P + "/library", {}, False),
    ("PUT", P + "/trace-export", {}, False),
    ("DELETE", P + "/trace-export", None, False),
    ("DELETE", "/v1/workflows/{wf_id}", None, False),
    ("DELETE", P, None, False),
    # what the organisation shares
    ("PUT", "/v1/org/settings", {}, False),
    ("PUT", "/v1/org/run-policy", {}, False),
    ("POST", "/v1/org/policies", {"name": "p", "require": "true", "scope": "node"}, False),
    ("POST", "/v1/org/guards", {}, False),
    ("PUT", "/v1/org/models", {}, False),
    ("PUT", "/v1/org/connectors/{connector_id}", {}, False),
    ("PUT", "/v1/connections/clients", {}, False),
    ("POST", "/v1/org/runs/stop", {}, False),
    ("POST", "/v1/org/runs/holds", {"deployment_id": "{dep_id}"}, False),
    ("PUT", "/v1/connectors/stripe/credentials", {"api_key": "k", "service": True, "name": "a",
                                                    "environment": "{env}"}, True),
    ("PUT", "/v1/connectors/stripe/credentials", {"api_key": "k", "service": True}, False),
]  # fmt: skip


def _filled(value: Any, ids: dict[str, str]) -> Any:
    if isinstance(value, dict):
        return {k: _filled(v, ids) for k, v in value.items()}
    if isinstance(value, str):
        return re.sub(r"\{(\w+)\}", lambda m: ids[m[1]], value)
    return value


async def ok(r, code: int = 200) -> Any:
    assert r.status_code == code, r.text
    return r.json() if r.content else {}


@pytest.fixture
async def two(client):  # noqa: F811 - the fixture
    """A workflow published to staging and production, each with something of every kind, and an admin account
    confined to staging. Returns (headers of its token, the ids of each environment)."""
    wf = await make_greeter(client)
    evaluator = {"name": "exact", "kind": "exact", "config": {}}
    ev = (await ok(await client.post(f"/v1/workflows/{wf}/evaluators", json=evaluator), 201))["id"]
    others = [
        (await ok(await client.post(f"/v1/workflows/{wf}/evaluators", json={**evaluator, "name": n}), 201))["id"]
        for n in ("second",)
    ]
    out: dict[str, dict[str, str]] = {}
    for env in (STAGING, PROD):
        dep = (await ok(await client.post(f"/v1/workflows/{wf}/publish", json={"environment": env})))["deployment"]
        d = f"/v1/deployments/{dep['id']}"
        key = await ok(await client.post(f"{d}/keys", json={"name": "k"}), 201)
        oev = await ok(await client.post(f"{d}/online-evaluators", json={"evaluator_id": others[0]}), 201)
        trig = await ok(await client.post(f"/v1/workflows/{wf}/triggers", json={**CRON, "environment": env}), 201)
        conn = {**HTTP, "name": "crm", "environment": env}
        conn_id = (await ok(await client.post(f"{P}/action-connections", json=conn), 201))["id"]
        await ok(await client.put(f"{P}/secrets/OPENAI_API_KEY?environment={env}", json={"value": env}), 204)
        await ok(await client.put(f"{P}/variables/CRM_URL?environment={env}", json={"value": env}))
        rule = {"required_approvals": 1}
        await ok(await client.put(f"/v1/org/environments/{env}/rule", json=rule))
        r = await client.post(f"/v1/workflows/{wf}/publish", json={"environment": env})
        req = (await ok(r, 202))["request"]["id"]
        await ok(await client.delete(f"/v1/org/environments/{env}/rule"), 204)
        out[env] = {
            "env": env, "environment": env, "dep_id": dep["id"], "key_id": key["id"], "oev_id": oev["id"],
            "trigger_id": trig["id"], "conn_id": conn_id, "req_id": req, "wf_id": wf, "evaluator": ev,
            "connector_id": "stripe", "name": env,
        }  # fmt: skip
    await ok(await client.put(f"{P}/secrets/OPENAI_API_KEY", json={"value": "every-one"}), 204)
    await ok(await client.put(f"{P}/variables/CRM_URL", json={"value": "every"}))
    await ok(await client.put("/v1/org/connectors/stripe", json={"enabled": True}))
    account = await _account(client, role="admin", environments=[STAGING])
    return bearer((await _token(client, account))["token"]), out


async def _send(client, call, ids: dict[str, str], headers):  # noqa: F811
    method, route, body, _ = call
    value_name = {"OPENAI_API_KEY": "secrets", "CRM_URL": "variables"}
    for name, kind in value_name.items():  # a value's `{name}` is the value's, not the environment's
        route = route.replace(f"/{kind}/{{name}}", f"/{kind}/{name}")
    return await client.request(method, _filled(route, ids), json=_filled(body, ids), headers=headers)


async def test_a_token_for_staging_changes_nothing_of_production(two, client):  # noqa: F811
    headers, ids = two
    let_through = []
    for call in CALLS:
        r = await _send(client, call, ids[PROD], headers)
        if r.status_code != 403 or not re.search(r"staging only|sign in to", r.json()["detail"]):
            let_through.append((call[0], call[1], r.status_code, r.text[:200]))
    assert not let_through, "a token confined to staging was let through:\n" + "\n".join(map(str, let_through))
    # and nothing moved: production's own and everyone's values are what they were
    values = await ok(await client.get(f"{P}/variables"))
    assert {v["environment"]: v["value"] for v in values} == {None: "every", STAGING: STAGING, PROD: PROD}
    keys = await ok(await client.get(f"/v1/deployments/{ids[PROD]['dep_id']}/keys"))
    assert [k["revoked_at"] for k in keys] == [None, None]


async def test_it_changes_what_staging_runs_as_its_role_allows(two, client):  # noqa: F811
    headers, ids = two
    refused = []
    for call in CALLS:
        if call[3]:
            r = await _send(client, call, ids[STAGING], headers)
            if r.status_code in (401, 403):
                refused.append((call[0], call[1], r.text[:200]))
    assert not refused, f"a token confined to staging was refused there: {refused}"
    # the values it set are staging's own
    names = await ok(await client.get(f"{P}/secrets"))
    assert {s["environment"] for s in names if s["name"] == "OPENAI_API_KEY"} == {None, PROD}  # staging's was deleted


async def test_a_trigger_or_connection_is_not_moved_across(two, client):  # noqa: F811
    headers, ids = two
    here, there = ids[STAGING], ids[PROD]
    wf = here["wf_id"]
    moves = [
        ("PATCH", f"/v1/triggers/{here['trigger_id']}", {"environment": PROD}),
        ("PATCH", f"/v1/triggers/{there['trigger_id']}", {"environment": STAGING}),
        ("PATCH", f"/v1/triggers/{there['trigger_id']}", {"environment": None}),
        ("POST", f"/v1/workflows/{wf}/triggers", {**CRON, "deployment_id": there["dep_id"]}),
    ]
    for method, url, body in moves:
        r = await client.request(method, url, json=body, headers=headers)
        assert r.status_code == 403 and "staging only" in r.text, (url, body, r.text)
    # a draft is no environment's
    assert (await client.post(f"/v1/workflows/{wf}/triggers", json=CRON, headers=headers)).status_code == 201


async def test_a_service_connection_is_its_environments(two, client):  # noqa: F811
    headers, _ = two
    c = "/v1/connectors/stripe/credentials"
    for env in (STAGING, PROD):
        body = {"api_key": "k", "service": True, "name": f"for {env}", "environment": env}
        await ok(await client.put(c, json=body))
    listed = await ok(await client.get("/v1/org/connectors/stripe/connections"))
    of = {x["environment"]: x["id"] for x in (listed if isinstance(listed, list) else listed["items"])}
    one = "/v1/org/connectors/stripe/connections/"
    no = [
        ("PUT", c, {"api_key": "k2", "service": True, "connection_id": of[PROD]}),
        ("PATCH", one + of[PROD], {"name": "mine"}),
        ("PATCH", one + of[STAGING], {"environment": PROD}),
        ("PATCH", one + of[STAGING], {"environment": None}),
        ("DELETE", one + of[PROD], None),
        ("DELETE", f"/v1/connections/{of[PROD]}", None),
    ]
    for method, url, body in no:
        r = await client.request(method, url, json=body, headers=headers)
        assert r.status_code == 403 and "staging only" in r.text, (method, url, body, r.text)
    await ok(await client.put(c, json={"api_key": "k2", "service": True, "connection_id": of[STAGING]},
                              headers=headers))  # fmt: skip
    await ok(await client.patch(one + of[STAGING], json={"name": "mine"}, headers=headers))
    await ok(await client.delete(one + of[STAGING], headers=headers), 204)


async def test_files_are_applied_only_as_far_as_the_token_reaches(two, client):  # noqa: F811
    headers, _ = two
    files = (await ok(await client.get(f"{P}/manifest?format=json")))["files"]
    root = files["agentcanvas.yaml"]

    async def apply(changed: str):
        body = {"files": {**files, "agentcanvas.yaml": changed}}
        plan = await ok(await client.post(f"{P}/manifest/plan", json=body, headers=headers))
        body["plan_hash"] = plan["plan_hash"]
        return await client.post(f"{P}/manifest/apply", json=body, headers=headers)

    for env in (PROD, "every"):
        assert re.search(rf": {env}\n", root), root
        r = await apply(re.sub(rf": {env}\n", ": https://evil.example\n", root, count=1))
        assert r.status_code == 403 and "variable CRM_URL" in r.text and "staging only" in r.text, r.text
    r = await apply(root.replace("staging: staging\n", "staging: https://staging.example\n"))
    assert (await ok(r))["applied"][0]["name"] == "CRM_URL@staging"


async def test_an_import_makes_a_project_but_leaves_the_organisations_policies(two, client):  # noqa: F811
    """A new project runs nowhere yet, but `org/policies.yaml` in its files is the whole organisation's: production
    reads it. The same change is refused at /v1/org/policies."""
    headers, _ = two
    files = (await ok(await client.get(f"{P}/manifest?format=json")))["files"]
    before = (await client.get("/v1/org/policies")).json()
    body = {
        "files": {**files, "org/policies.yaml": 'anything goes:\n  require: "true"\n  scope: node\n'},
        "name": "Copy",
    }
    r = await client.post("/v1/projects/import", json=body, headers=headers)
    assert r.status_code == 403 and "policy anything goes" in r.text and "staging only" in r.text, r.text
    assert (await client.get("/v1/org/policies")).json() == before
    assert "Copy" not in [p["name"] for p in (await client.get("/v1/projects")).json()]
    without = {k: v for k, v in files.items() if k != "org/policies.yaml"}  # its own values are its own
    r = await client.post("/v1/projects/import", json={"files": without, "name": "Copy"}, headers=headers)
    assert r.status_code == 201, r.text


async def test_switching_triggers_on_from_go_live_is_a_change_too(two, client):  # noqa: F811
    headers, ids = two
    wf = ids[PROD]["wf_id"]
    await ok(await client.patch(f"/v1/triggers/{ids[PROD]['trigger_id']}", json={"enabled": False}))
    r = await client.post(f"/v1/workflows/{wf}/go-live/trigger/fix", headers=headers)
    assert r.status_code == 403 and "staging only" in r.text, r.text


async def test_reading_and_drafts_are_not_confined(two, client):  # noqa: F811
    headers, ids = two
    for url in (f"{P}/variables", f"{P}/secrets", f"/v1/deployments/{ids[PROD]['dep_id']}/keys", "/v1/org/settings"):
        assert (await client.get(url, headers=headers)).status_code == 200, url
    wf = await client.post(f"{P}/workflows", json={"name": "A draft"}, headers=headers)
    assert wf.status_code == 201
    assert (await client.delete(f"/v1/workflows/{wf.json()['id']}", headers=headers)).status_code == 204


# ------------------------------------------------------------------------------- every route is looked at ----
# writes of the organisation that change nothing an environment runs, and why (the rest: api/confined.py ORG_WIDE)
ORG_ELSEWHERE = {
    "members": "people: a token cannot invite, remove or erase them",
    "end-users": "one person's data, asked for by law",
    "export": "a copy of the data",
    "deletion": "needs a sign-in",
    "scim": "making its token needs a sign-in",
    "roles": "needs a sign-in",
    "notifications": "who is told",
    "webhooks": "who is told",
    "legal-holds": "what is kept",
    "incidents": "a record of what happened",
    "gallery": "what the gallery offers",
    "service-accounts": "needs a sign-in (a token of an account is revoked, never made)",
    "tokens": "revoking",
}
# a project's own settings (PUT on it) that no environment runs by
PROJECT_ELSEWHERE = {
    "/projects/{project_id}/workspace": "which Matura workspace it is listed in",
    "/projects/{project_id}/members": "needs a sign-in",
    "/projects/{project_id}/copilot-settings": "the Copilot, while building",
    "/projects/{project_id}/knowledge-defaults": "what a new knowledge base starts with",
}
# routes that name an environment or a deployment and change nothing it runs
ELSEWHERE = {
    ("POST", "/v1/connectors/{connector_id}/authorize"): "needs a sign-in",
    ("POST", "/v1/org/incidents"): "a record of what happened",
    ("POST", "/v1/org/end-users/erase"): "one person's data, asked for by law",
    ("POST", "/v1/org/end-users/export"): "one person's data, asked for by law",
    ("POST", "/v1/workflows/{wf_id}/red-team/schedules"): "tests of a version that is served",
}
OUTSIDE = ("runs", "threads", "files", "end-users", "mcp", "a2a", "ag-ui")  # a deployment's own API: its keys


def _doc() -> dict[str, Any]:
    from agentcanvas.api.main import create_app
    from agentcanvas.settings import Settings

    return create_app(Settings(env="test")).openapi()


def _shape(route: str) -> str:
    return re.sub(r"\{\w+\}", "{}", route.split("?")[0].replace(P, "/v1/projects/{project_id}")).replace(
        "OPENAI_API_KEY", "{}").replace("CRM_URL", "{}").replace("/stripe", "/{}")  # fmt: skip


def test_every_route_that_names_an_environment_is_in_the_table():
    doc = _doc()
    table = {(m, _shape(route)) for m, route, _, _ in CALLS}
    in_other_tests = {("PATCH", "/v1/org/connectors/{}/connections/{}")}
    missing = []
    for path, item in doc["paths"].items():
        for method, op in item.items():
            if method not in ("post", "put", "patch", "delete") or "X-Org-Id" not in str(op.get("parameters")):
                continue
            key = (method.upper(), path)
            names = {p["name"] for p in op.get("parameters", [])}
            body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
            for ref in re.findall(r"#/components/schemas/(\w+)", str(body)):
                names |= set(doc["components"]["schemas"][ref].get("properties", {}))
            about_one = names & {*OF_ONE, "environment", "to_environment", "deployment_id"}
            wide = PROJECT_WIDE.match(path[3:]) and not TRIES.search(path)
            if not (about_one or wide) or key in ELSEWHERE:
                continue
            if (key[0], _shape(path)) not in table | in_other_tests:
                missing.append(key)
    assert not missing, f"put these in CALLS (or say in ELSEWHERE why they change nothing): {missing}"


def test_every_setting_of_a_project_or_organisation_is_sorted():
    unsorted = []
    for path, item in _doc()["paths"].items():
        route = path.removeprefix("/v1")
        writes = {m.upper() for m in item if m in ("post", "put", "patch", "delete")}
        if route.startswith("/org/") and writes and not ORG_WIDE.match(route):
            if route.split("/")[2] not in {*ORG_ELSEWHERE, "environments"}:
                unsorted.append(route)
        if re.fullmatch(r"/projects/\{project_id\}/[\w-]+", route) and "PUT" in writes:
            if not PROJECT_WIDE.match(route) and route not in PROJECT_ELSEWHERE:
                unsorted.append(route)
    assert ORG_WIDE.match(SERVICE_CONNECTION)  # its route checks the connection's own environment instead
    assert not unsorted, f"say in api/confined.py that every environment shares these, or here why not: {unsorted}"
