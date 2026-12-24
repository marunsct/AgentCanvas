"""The API's conventions, checked over the whole OpenAPI document and on real answers (DEV-3, api/paging.py,
api/idempotency.py, api/conventions.py, docs/user-guide/api.md)."""

from __future__ import annotations

from datetime import date

import httpx
import pytest
from fastapi import FastAPI
from test_publish import bearer, make_greeter, set_greeting

from agentcanvas.api.conventions import ConventionHeaders, deprecate

P = "/v1/projects/prj_default"

# lists that may answer whole: short by nature (a catalogue, a parent's few children, a capped list), and why
SHORT: dict[str, str] = {
    "/v1/agent-frameworks": "the catalogue of export frameworks",
    "/v1/frameworks": "the catalogue of export frameworks",
    "/v1/node-types": "the catalogue of node types",
    "/v1/models": "the model catalogue",
    "/v1/recipes": "the outcome wizards shipped with the server (HELP-8)",
    "/v1/model-providers": "the catalogue of model providers",
    "/v1/mcp-connectors": "the catalogue of MCP connectors",
    "/v1/templates": "the template gallery",
    "/v1/evaluator-kinds": "the catalogue of evaluators",
    "/v1/webhook-presets": "the catalogue of webhook senders",
    "/v1/guide": "the guide's pages",
    "/v1/server/settings": "the server's settings",
    "/v1/org/permissions": "the permission catalogue",
    "/v1/connectors/{connector_id}/browse": "one folder of a connector's source, capped by the manifest (COMP-6)",
    "/v1/knowledge/{kb_id}/sources": "a knowledge base's few sources (COMP-6)",
    "/v1/apps": "the apps gallery: one per deployment the caller may use (HELP-6)",
    "/v1/apps/{app_id}/runs": "the caller's own last 50 runs of one app (HELP-6)",
    "/v1/knowledge/{kb_id}/unanswered": "a report: the most asked questions first, capped by its limit (AIQ-07)",
    "/v1/workflows/{wf_id}/red-team/categories": "the catalogue of attack categories (AIQ-05)",
    "/v1/workflows/{wf_id}/red-team/schedules": "a workflow's few red-team schedules (AIQ-05)",
    "/v1/runs/{run_id}/summary-links": "one run's few summary links (HELP-7)",
    "/v1/apps/{app_id}/runs/{app_run_id}/summary-links": "one run's few summary links (HELP-7)",
    "/v1/org/roles": "the organisation's roles: the built-in five and its few custom ones",
    "/v1/org/policies": "the organisation's policies, a handful",
    "/v1/org/webhook-event-types": "the catalogue of event types",
    "/v1/org/webhooks": "the organisation's event webhooks, a handful",
    "/v1/org/guards": "the organisation's guards, a handful",
    "/v1/org/guard-connections": "the organisation's guard services, a handful",
    "/v1/org/environment-rules": "one per environment",
    "/v1/org/export": "the organisation's exports, kept a few days",
    "/v1/org/runs/holds": "runs held for a decision right now",
    "/v1/org/service-accounts": "the organisation's service accounts, a handful",
    "/v1/org/service-accounts/{sa_id}/tokens": "one account's tokens",
    "/v1/me/invitations": "a person's open invitations",
    "/v1/me/sessions": "a person's web sign-ins",
    "/v1/connections": "a person's app connections",
    "/v1/workspaces": "the Matura workspaces a person sees",
    "/v1/projects/{project_id}/members": "a project's members (a private project's few)",
    "/v1/projects/{project_id}/live": "who is editing right now",
    "/v1/projects/{project_id}/chat-models": "the model menu",
    "/v1/projects/{project_id}/embedding-models": "the model menu",
    "/v1/projects/{project_id}/secrets": "a project's secrets, a handful",
    "/v1/projects/{project_id}/variables": "a project's variables, a handful",
    "/v1/projects/{project_id}/action-connections": "a project's app connections, a handful",
    "/v1/projects/{project_id}/tables": "a project's tables, a handful",
    "/v1/projects/{project_id}/files": "the workspace's folder listing (one folder at a time)",
    "/v1/projects/{project_id}/knowledge": "a project's knowledge bases, a handful",
    "/v1/knowledge/{kb_id}/documents": "a knowledge base's documents: to page in COMP-6's knowledge work",
    "/v1/knowledge/{kb_id}/documents/{doc_id}/chunks": "one document's chunks",
    "/v1/projects/{project_id}/run-digests": "weekly digests, capped by `limit`",
    "/v1/workflows/{wf_id}/portability": "one row per export framework",
    "/v1/workflows/{wf_id}/copilot/threads": "a person's Copilot conversations on one workflow",
    "/v1/workflows/{wf_id}/copilot/models": "the model menu",
    "/v1/workflows/{wf_id}/evaluators": "a workflow's evaluators, a handful",
    "/v1/workflows/{wf_id}/gates": "a workflow's release gates, a handful",
    "/v1/workflows/{wf_id}/alerts": "a workflow's open alerts",
    "/v1/workflows/{wf_id}/annotation-queues": "a workflow's annotation queues, a handful",
    "/v1/workflows/{wf_id}/deployments": "one per environment",
    "/v1/workflows/{wf_id}/triggers": "a workflow's triggers, a handful",
    "/v1/workflows/{wf_id}/versions/{a}/contract-diff/{b}": "a diff, not a list",
    "/v1/deployments/{dep_id}/keys": "a deployment's keys, a handful",
    "/v1/deployments/{dep_id}/online-evaluators": "a deployment's online evaluators, a handful",
    "/v1/deployments/{dep_id}/scores": "one point per bucket of a chart",
    "/v1/deployments/{dep_id}/scored-runs": "the newest, capped by `limit` (a sample, not a list to walk)",
    "/v1/annotation-queues/{aq_id}/items": "the next items to annotate, capped by `limit`",
    "/v1/threads/{thread_id}/runs": "one conversation's runs",
    "/v1/threads/{thread_id}/scores": "one conversation's scores",
    "/v1/threads/{thread_id}/history": "one conversation's checkpoints, capped by `limit`",
    "/v1/threads/{thread_id}/explain": "one run's steps, capped by `limit`",
    "/v1/inbox": "the pauses waiting for a person, capped by `limit`",
    "/v1/memory/namespaces": "the memory store's namespaces",
    "/v1/memory/items": "a search of the memory store, capped by `limit`",
}
# the lists that answered a bare array before the convention: they keep it, so clients keep working. A new list
# answers an envelope ({"items", "next_cursor"}); this set never grows.
BARE_ARRAYS = set(SHORT) | {
    "/v1/workflows/{wf_id}/versions",
    "/v1/datasets/{ds_id}/versions",
    "/v1/workflows/{wf_id}/datasets",
    "/v1/projects/{project_id}/events",
    "/v1/workflows/{wf_id}/experiments",
    "/v1/experiments/{exp_id}/results",
    "/v1/workflows/{wf_id}/test-cases",
    "/v1/org/audit",
    "/v1/org/members",
    "/v1/org/tokens",
    "/v1/me/tokens",
    "/v1/org/webhooks/{hook_id}/deliveries",
    "/v1/operator/orgs",
    "/v1/projects",
    "/v1/deployments/{dep_id}/releases",
    "/v1/release-requests",
}
# the requests that start or release something take an Idempotency-Key
KEYED = {
    ("post", "/v1/deployments/{dep_id}/runs"),
    ("post", "/v1/deployments/{dep_id}/runs/wait"),
    ("post", "/v1/deployments/{dep_id}/threads/{thread_id}/resume"),
    ("post", "/v1/hooks/{trigger_id}"),
    ("post", "/v1/hooks/{trigger_id}/{token}"),
    ("post", "/v1/projects/{project_id}/events"),
    ("post", "/v1/workflows/{wf_id}/publish"),
    ("post", "/v1/workflows/{wf_id}/promote"),
    ("post", "/v1/deployments/{dep_id}/rollback"),
    ("post", "/v1/deployments/{dep_id}/rollout"),  # a staged rollout (AIQ-03)
    ("post", "/v1/projects/{project_id}/manifest/apply"),
    ("post", "/v1/projects/import"),
    ("post", "/v1/apps/{app_id}/batches"),  # a bulk run of an app (HELP-7)
    ("post", "/v1/projects/{project_id}/recipes/{recipe_key}/apply"),  # a wizard's workflow and trigger (HELP-8)
    ("post", "/v1/deployments/{dep_id}/scores/backfill"),  # past runs queued to be scored (AIQ-08a)
}
# the calls counted against a deployment's or a webhook's rate limit
COUNTED_PREFIXES = ("/v1/deployments/{dep_id}/runs", "/v1/deployments/{dep_id}/threads", "/v1/hooks/")
COUNTED = {
    ("post", "/v1/deployments/{dep_id}/mcp"),
    ("post", "/v1/deployments/{dep_id}/a2a"),
    ("post", "/v1/deployments/{dep_id}/ag-ui"),
}


@pytest.fixture(scope="module")
def doc() -> dict:
    from agentcanvas.api.main import create_app
    from agentcanvas.settings import Settings

    return create_app(Settings(env="test")).openapi()


def _ops(doc: dict):
    for path, item in doc["paths"].items():
        for method, op in item.items():
            if isinstance(op, dict) and "responses" in op:
                yield method, path, op


def _schema(op: dict, code: str = "200") -> dict:
    return op["responses"].get(code, {}).get("content", {}).get("application/json", {}).get("schema", {})


def _query(op: dict) -> set[str]:
    return {p["name"] for p in op.get("parameters", []) if p.get("in") == "query"}


def test_every_list_is_read_a_page_at_a_time(doc):
    unpaged, new_arrays, headless = [], [], []
    for method, path, op in _ops(doc):
        if method != "get":
            continue
        schema = _schema(op)
        ref = schema.get("$ref", "").rsplit("/", 1)[-1]
        envelope = "next_cursor" in doc["components"]["schemas"].get(ref, {}).get("properties", {})
        if schema.get("type") != "array" and not envelope:
            continue
        if schema.get("type") == "array" and path not in BARE_ARRAYS:
            new_arrays.append(path)
        if path in SHORT:
            continue
        if not {"limit", "cursor"} <= _query(op) and path != "/v1/mcp-registry":  # the registry's own cursor
            unpaged.append(path)
        elif schema.get("type") == "array" and not {"Link", "X-Next-Cursor"} <= set(
            op["responses"]["200"].get("headers", {})
        ):
            headless.append(path)
    assert not unpaged, f"lists without limit and cursor (page them, or say in SHORT why not): {unpaged}"
    assert not new_arrays, f"a new list answers an envelope (items, next_cursor), not a bare array: {new_arrays}"
    assert not headless, f"paged bare arrays that do not declare Link and X-Next-Cursor: {headless}"
    assert not set(SHORT) - {p for m, p, _ in _ops(doc) if m == "get"}, "SHORT names a list that is gone"


def test_older_page_parameters_are_deprecated_not_gone(doc):
    for method, path, op in _ops(doc):
        for p in op.get("parameters", []):
            if p.get("in") == "query" and p["name"] in ("before", "offset") and "cursor" in _query(op):
                assert p.get("deprecated") is True, (method, path, p["name"])


def test_the_requests_that_start_or_release_take_an_idempotency_key(doc):
    ops = {(m, p): op for m, p, op in _ops(doc)}
    for key in KEYED:
        op = ops[key]
        headers = {p["name"] for p in op.get("parameters", []) if p.get("in") == "header"}
        assert "Idempotency-Key" in headers, key
        ok = [r for code, r in op["responses"].items() if code.startswith("2")]
        assert ok and all("Idempotency-Replayed" in r.get("headers", {}) for r in ok), key


def test_counted_calls_declare_429_and_the_rate_limit_headers(doc):
    for method, path, op in _ops(doc):
        if (method, path) not in COUNTED and not path.startswith(COUNTED_PREFIXES):
            continue
        assert "429" in op["responses"], (method, path)
        assert {"RateLimit-Limit", "RateLimit-Remaining", "RateLimit-Reset", "Retry-After"} <= set(
            op["responses"]["429"]["headers"]
        )
        for code, r in op["responses"].items():
            if code.startswith("2"):
                assert "RateLimit-Remaining" in r.get("headers", {}), (method, path, code)


# ------------------------------------------------------------------------------------------ real answers ----
async def test_a_bare_array_list_says_where_the_next_page_starts(api_client):
    wf = await make_greeter(api_client)
    for message in ("one", "two", "three"):
        await set_greeting(api_client, wf, f"Hello {message}")
        assert (await api_client.post(f"/v1/workflows/{wf}/versions", json={"message": message})).status_code == 201
    first = await api_client.get(f"/v1/workflows/{wf}/versions", params={"limit": 2})
    assert [v["message"] for v in first.json()] == ["three", "two"]  # the body is the array it always was
    cursor = first.headers["x-next-cursor"]
    assert first.headers["link"] == f'<http://test/v1/workflows/{wf}/versions?limit=2&cursor={cursor}>; rel="next"'
    second = await api_client.get(f"/v1/workflows/{wf}/versions", params={"limit": 2, "cursor": cursor})
    assert [v["message"] for v in second.json()] == ["one"]
    assert "x-next-cursor" not in second.headers and "link" not in second.headers  # the last page
    everything = await api_client.get(f"/v1/workflows/{wf}/versions")
    assert len(everything.json()) == 3 and "link" not in everything.headers  # no limit: every version, as before
    # the old parameter still works
    old = await api_client.get(f"/v1/workflows/{wf}/versions", params={"limit": 2, "before": cursor})
    assert old.json() == second.json()


async def test_the_event_log_and_the_audit_log_page_by_cursor(api_client):
    for n in range(3):
        assert (await api_client.post(f"{P}/events", json={"type": f"crm.lead.n{n}"})).status_code == 200
    page = await api_client.get(f"{P}/events", params={"limit": 2})
    assert len(page.json()) == 2 and page.headers["x-next-cursor"] == page.json()[-1]["id"]
    rest = await api_client.get(f"{P}/events", params={"limit": 2, "cursor": page.headers["x-next-cursor"]})
    assert [e["type"] for e in rest.json()] == ["crm.lead.n0"] and "x-next-cursor" not in rest.headers
    assert (await api_client.get(f"{P}/events", params={"cursor": "evt_unknown"})).status_code == 422

    audit = await api_client.get("/v1/org/audit", params={"limit": 1})
    assert len(audit.json()) == 1 and audit.headers["x-next-cursor"] == str(audit.json()[0]["id"])
    after = await api_client.get("/v1/org/audit", params={"limit": 1, "cursor": audit.headers["x-next-cursor"]})
    assert after.json()[0]["id"] < audit.json()[0]["id"]
    assert (await api_client.get("/v1/org/audit", params={"cursor": "nope"})).status_code == 422


async def test_a_list_read_whole_pages_too(api_client):
    wf = await make_greeter(api_client)
    for name in ("a", "b", "c"):
        r = await api_client.post(f"/v1/workflows/{wf}/test-cases", json={"name": name, "input": {"who": name}})
        assert r.status_code == 201, r.text
    whole = (await api_client.get(f"/v1/workflows/{wf}/test-cases")).json()
    first = await api_client.get(f"/v1/workflows/{wf}/test-cases", params={"limit": 2})
    second = await api_client.get(
        f"/v1/workflows/{wf}/test-cases", params={"limit": 2, "cursor": first.headers["x-next-cursor"]}
    )
    assert first.json() + second.json() == whole and "x-next-cursor" not in second.headers


async def test_deployment_calls_say_where_they_stand_against_the_rate_limit(app, api_client):
    s = app.state.settings
    saved = s.rate_limit_per_deployment, s.rate_limit_per_project
    s.rate_limit_per_deployment, s.rate_limit_per_project = 2, 100
    try:
        wf = await make_greeter(api_client)
        pub = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()
        call, key = f"/v1/deployments/{pub['deployment']['id']}/runs/wait", bearer(pub["api_key"])
        first = await api_client.post(call, json={"input": {"who": "Ada"}}, headers=key)
        assert first.headers["ratelimit-limit"] == "2" and first.headers["ratelimit-remaining"] == "1"
        assert 1 <= int(first.headers["ratelimit-reset"]) <= 60
        await api_client.post(call, json={"input": {"who": "Ada"}}, headers=key)
        refused = await api_client.post(call, json={"input": {"who": "Ada"}}, headers=key)
        assert refused.status_code == 429 and refused.headers["ratelimit-remaining"] == "0"
        assert refused.headers["ratelimit-limit"] == "2" and "retry-after" in refused.headers
    finally:
        s.rate_limit_per_deployment, s.rate_limit_per_project = saved
    signed_in = await api_client.get(f"/v1/workflows/{wf}")
    assert "ratelimit-limit" not in signed_in.headers  # not counted: no headers


async def test_an_api_token_can_be_limited_per_minute(app, api_client):
    token = (await api_client.post("/v1/me/tokens", json={"name": "ci", "role": "viewer"})).json()["token"]
    app.state.settings.api_token_rate_per_minute = 2
    try:
        answers = [await api_client.get("/v1/projects", headers=bearer(token)) for _ in range(3)]
    finally:
        app.state.settings.api_token_rate_per_minute = 0
    assert [a.status_code for a in answers] == [200, 200, 429]
    assert answers[0].headers["ratelimit-remaining"] == "1" and answers[2].json()["limit"].startswith("token:")
    assert "ratelimit-limit" not in (await api_client.get("/v1/projects")).headers  # a person's sign-in: no limit


async def test_a_deprecated_route_says_so_and_when_it_ends():
    app = FastAPI()
    app.add_middleware(ConventionHeaders)

    @app.get("/old", **deprecate(date(2027, 1, 1), use="GET /new", sunset=date(2027, 7, 1)))
    def old() -> dict:
        return {}

    @app.get("/new")
    def new() -> dict:
        return {}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/old")
        assert r.headers["deprecation"] == "@1798761600" and r.headers["sunset"] == "Thu, 01 Jul 2027 00:00:00 GMT"
        assert "deprecation" not in (await c.get("/new")).headers
    op = app.openapi()["paths"]["/old"]["get"]
    assert op["deprecated"] is True and op["x-replaced-by"] == "GET /new" and op["x-sunset"] == "2027-07-01"
