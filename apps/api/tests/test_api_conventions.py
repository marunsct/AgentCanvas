"""The API's conventions, checked over the whole OpenAPI document and on real answers (DEV-3, api/paging.py,
api/idempotency.py, api/conventions.py, docs/user-guide/api.md)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from test_annotation import RUBRIC
from test_publish import bearer, make_greeter, set_greeting

from agentcanvas.api.conventions import ConventionHeaders, deprecate

P = "/v1/projects/prj_default"

# the lists that have no pages, and why: a catalogue, one per something fixed, a number the server caps, a report. A
# list that people or runs add to does not belong here, however short it is today
SHORT: dict[str, str] = {
    "/v1/agent-frameworks": "the catalogue of export frameworks",
    "/v1/frameworks": "the catalogue of export frameworks",
    "/v1/org/draft-triggers": "a to-do list, shown whole: triggers left to bind to an environment",
    "/v1/node-types": "the catalogue of node types",
    "/v1/models": "the model catalogue",
    "/v1/guide/search": "the best 12 matches in the guide",
    "/v1/recipes": "the outcome wizards shipped with the server (HELP-8)",
    "/v1/model-providers": "the catalogue of model providers",
    "/v1/mcp-connectors": "the catalogue of MCP connectors",
    "/v1/templates": "the template gallery",
    "/v1/evaluator-kinds": "the catalogue of evaluators",
    "/v1/webhook-presets": "the catalogue of webhook senders",
    "/v1/webhook-push-triggers": "the catalogue of instant app triggers",
    "/v1/org/connectors/{connector_id}/connections": "the few accounts an admin named for one app",
    "/v1/projects/{project_id}/connector-connections": "a menu: the accounts the project's steps may choose from",
    "/v1/guide": "the guide's pages",
    "/v1/server/settings": "the server's settings",
    "/v1/org/permissions": "the permission catalogue",
    "/v1/connectors/{connector_id}/browse": "one folder of a connector's source, capped by the manifest (COMP-6)",
    "/v1/knowledge/{kb_id}/unanswered": "a report: the most asked questions first, capped by its limit (AIQ-07)",
    "/v1/workflows/{wf_id}/red-team/categories": "the catalogue of attack categories (AIQ-05)",
    "/v1/runs/{run_id}/summary-links": "one run's few summary links (HELP-7)",
    "/v1/apps/{app_id}/runs/{app_run_id}/summary-links": "one run's few summary links (HELP-7)",
    "/v1/org/roles": "the built-in roles and at most 50 of its own (MAX_ROLES)",
    "/v1/org/webhook-event-types": "the catalogue of event types",
    "/v1/org/webhooks": "at most 20 (MAX_WEBHOOKS)",
    "/v1/org/environment-rules": "one per environment",
    "/v1/me/invitations": "the organisations that invited one person and wait for an answer",
    "/v1/workspaces": "the organisation's Matura workspaces, made in Matura (empty in every other mode)",
    "/v1/projects/{project_id}/chat-models": "the model menu",
    "/v1/projects/{project_id}/embedding-models": "the model menu",
    "/v1/workflows/{wf_id}/portability": "one row per export framework",
    "/v1/workflows/{wf_id}/copilot/models": "the model menu",
    "/v1/workflows/{wf_id}/gates": "one per environment",
    "/v1/workflows/{wf_id}/deployments": "one per environment",
    "/v1/workflows/{wf_id}/versions/{a}/contract-diff/{b}": "a diff, not a list",
    "/v1/deployments/{dep_id}/scores": "a chart: one point per hour or day, 30 days at most",
    "/v1/deployments/{dep_id}/scored-runs": "the newest, capped by `limit`: a sample (each thread's /scores has all)",
    "/v1/threads/{thread_id}/explain": "a reading of the newest steps, capped by `limit` (/history has all)",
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
    "/v1/org/runs/holds",
    "/v1/workflows/{wf_id}/red-team/schedules",
    "/v1/knowledge/{kb_id}/sources",
    "/v1/apps",
    "/v1/apps/{app_id}/runs",
    "/v1/org/policies",
    "/v1/org/guards",
    "/v1/org/guard-connections",
    "/v1/org/export",
    "/v1/org/service-accounts",
    "/v1/org/service-accounts/{sa_id}/tokens",
    "/v1/me/sessions",
    "/v1/connections",
    "/v1/projects/{project_id}/members",
    "/v1/projects/{project_id}/live",
    "/v1/projects/{project_id}/secrets",
    "/v1/projects/{project_id}/variables",
    "/v1/projects/{project_id}/action-connections",
    "/v1/projects/{project_id}/tables",
    "/v1/projects/{project_id}/files",
    "/v1/projects/{project_id}/knowledge",
    "/v1/knowledge/{kb_id}/documents",
    "/v1/knowledge/{kb_id}/documents/{doc_id}/chunks",
    "/v1/projects/{project_id}/run-digests",
    "/v1/workflows/{wf_id}/copilot/threads",
    "/v1/workflows/{wf_id}/evaluators",
    "/v1/workflows/{wf_id}/alerts",
    "/v1/workflows/{wf_id}/annotation-queues",
    "/v1/workflows/{wf_id}/triggers",
    "/v1/deployments/{dep_id}/keys",
    "/v1/deployments/{dep_id}/online-evaluators",
    "/v1/annotation-queues/{aq_id}/items",
    "/v1/threads/{thread_id}/runs",
    "/v1/threads/{thread_id}/scores",
    "/v1/threads/{thread_id}/history",
    "/v1/inbox",
    "/v1/memory/namespaces",
    "/v1/memory/items",
}
# the requests that start or release something take an Idempotency-Key; so does every signed-in POST that answers 201 or
# 202, with nothing to add here (api/idempotency.py for_created)
KEYED = {
    ("post", "/v1/datasets/{ds_id}/examples"),
    ("post", "/v1/datasets/{ds_id}/examples/from-test-cases"),
    ("post", "/v1/datasets/{ds_id}/examples/from-runs"),
    ("post", "/v1/datasets/{ds_id}/import"),
    ("post", "/v1/annotation-queues/{aq_id}/items"),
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


def creating(doc) -> set[tuple[str, str]]:
    """The signed-in POSTs that answer 201 or 202."""
    return {
        (m, p)
        for m, p, op in _ops(doc)
        if m == "post" and {"201", "202"} & set(op["responses"]) and "X-Org-Id" in str(op.get("parameters"))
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
    ops = {p: op for m, p, op in _ops(doc) if m == "get"}
    assert not set(SHORT) - set(ops), "SHORT names a list that is gone"
    assert not [p for p in SHORT if "cursor" in _query(ops[p])], "SHORT names a list that is paged now"


def test_older_page_parameters_are_deprecated_not_gone(doc):
    for method, path, op in _ops(doc):
        for p in op.get("parameters", []):
            if p.get("in") == "query" and p["name"] in ("before", "offset") and "cursor" in _query(op):
                assert p.get("deprecated") is True, (method, path, p["name"])


def test_the_requests_that_start_or_release_take_an_idempotency_key(doc):
    ops = {(m, p): op for m, p, op in _ops(doc)}
    assert len(creating(doc)) > 60, "the signed-in requests that create something"
    for key in KEYED | creating(doc):
        op = ops[key]
        headers = {p["name"] for p in op.get("parameters", []) if p.get("in") == "header"}
        assert "Idempotency-Key" in headers, key
        ok = [r for code, r in op["responses"].items() if code.startswith("2")]
        assert ok and all("Idempotency-Replayed" in r.get("headers", {}) for r in ok), key


def test_the_document_and_the_server_agree_on_which_requests_take_a_key(doc):
    """The header is declared by `conventions_openapi` and read by `for_created`: the same routes, the same schema as
    where a route declares it itself."""
    declared = {}
    for method, path, op in _ops(doc):
        for p in op.get("parameters", []):
            if p["name"] == "Idempotency-Key":
                declared[(method, path)] = p
    assert declared[("post", "/v1/projects")] == declared[("post", "/v1/workflows/{wf_id}/publish")]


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


def _joined(pages: list[list[dict]]) -> list[dict]:
    return [item for page in pages for item in page]


async def _walk(client: httpx.AsyncClient, url: str, **params) -> list[list[dict]]:
    """Every page of a list, following `Link` as docs/user-guide/api.md says."""
    pages, r = [], await client.get(url, params=params)
    while True:
        assert r.status_code == 200, r.text
        pages.append(r.json())
        if "next" not in r.links:
            assert "x-next-cursor" not in r.headers
            return pages
        r = await client.get(r.links["next"]["url"])


async def test_documents_and_chunks_page_in_order_even_when_made_in_the_same_second(app, api_client):
    from agentcanvas.db.models import KnowledgeChunk, KnowledgeDocument

    kb = (await api_client.post(f"{P}/knowledge", json={"name": "handbook"})).json()["id"]
    now = datetime.now(UTC)
    async with app.state.db.sessionmaker() as s:
        for n in range(5):
            s.add(
                KnowledgeDocument(
                    id=f"kdoc_{n}", kb_id=kb, name=f"{n}.md", source="file", status="ready", created_at=now
                )
            )
        await s.flush()
        for n in range(250):
            s.add(KnowledgeChunk(id=f"kch_{n}", kb_id=kb, doc_id="kdoc_0", ordinal=n, text=str(n)))
        await s.commit()
    url = f"/v1/knowledge/{kb}/documents"
    whole = await api_client.get(url)
    assert len(whole.json()) == 5 and "link" not in whole.headers  # no limit: every document, as before
    pages = await _walk(api_client, url, limit=2)
    assert [len(p) for p in pages] == [2, 2, 1] and _joined(pages) == whole.json()
    assert (await api_client.get(url, params={"cursor": "kdoc_9"})).status_code == 422
    # the chunks answered their first 200 and nothing said there were more
    chunks = await _walk(api_client, f"{url}/kdoc_0/chunks")
    assert [len(p) for p in chunks] == [200, 50] and [c["ordinal"] for c in _joined(chunks)] == list(range(250))


async def test_a_page_of_the_inbox_is_found_after_its_last_item_was_decided(app, api_client):
    from agentcanvas.db.models import InterruptTask, Run, Thread

    wf = await make_greeter(api_client)
    start = datetime.now(UTC) - timedelta(hours=1)
    async with app.state.db.sessionmaker() as s:
        for n in range(4):
            s.add(Thread(id=f"thr_{n}", workflow_id=wf))
            await s.flush()
            s.add(Run(id=f"run_{n}", thread_id=f"thr_{n}", ir_hash="h", status="interrupted"))
            await s.flush()
            s.add(InterruptTask(id=f"int_{n}", thread_id=f"thr_{n}", run_id=f"run_{n}", payload={}, canvas_node_id="n",
                                kind="input", created_at=start + timedelta(minutes=n)))  # fmt: skip
        await s.commit()
    first = await api_client.get("/v1/inbox", params={"limit": 2})
    assert [i["id"] for i in first.json()] == ["int_3", "int_2"]  # newest first, as before
    async with app.state.db.sessionmaker() as s:
        (await s.get(InterruptTask, "int_2")).status = "decided"
        await s.commit()
    second = await api_client.get("/v1/inbox", params={"limit": 2, "cursor": first.headers["x-next-cursor"]})
    assert [i["id"] for i in second.json()] == ["int_1", "int_0"] and "link" not in second.headers


async def test_short_lists_and_the_history_of_a_conversation_page_too(api_client):
    for n in range(3):
        r = await api_client.put(f"{P}/variables/NAME_{n}", json={"value": str(n)})
        assert r.status_code < 300, r.text
    whole = (await api_client.get(f"{P}/variables")).json()
    assert _joined(await _walk(api_client, f"{P}/variables", limit=1)) == whole and len(whole) == 3
    files = (await api_client.get(f"{P}/files")).json()
    assert _joined(await _walk(api_client, f"{P}/files", limit=2)) == files and len(files) > 2

    wf = await make_greeter(api_client)
    run = {"input": {"who": "Ada"}, "thread_id": "th_pages"}
    assert (await api_client.post(f"/v1/workflows/{wf}/runs/stream", json=run)).status_code == 200
    url = "/v1/threads/th_pages/history"
    whole = (await api_client.get(url)).json()
    assert len(whole) > 1 and _joined(await _walk(api_client, url, limit=1)) == whole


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


# lists whose cursor is not the server's own, and why
FOREIGN_CURSOR = {"/v1/mcp-registry": "the registry's own cursor, passed on",
                  "/v1/operator/orgs": "the operators' own: it counts (paging.int_cursor)"}  # fmt: skip


async def test_a_list_refuses_a_cursor_it_never_gave(app, api_client, doc):
    """Every paged list, envelope or bare array: an unknown cursor is 422 (docs/user-guide/api.md), never a page from
    somewhere else (DEV: the envelopes compared ids only)."""
    wf = await make_greeter(api_client)

    async def made(url: str, body: dict, code: int = 201) -> dict:
        r = await api_client.post(url, json=body)
        assert r.status_code == code, (url, r.text)
        return r.json()

    dep = (await made(f"/v1/workflows/{wf}/publish", {}, 200))["deployment"]["id"]
    r = await api_client.put(f"/v1/deployments/{dep}/app", json={"enabled": True})
    assert r.status_code == 200, r.text
    run = {"input": {"who": "Ada"}, "thread_id": "th_cursor"}
    assert (await api_client.post(f"/v1/workflows/{wf}/runs/stream", json=run)).status_code == 200
    ds = (await made(f"/v1/workflows/{wf}/datasets", {"name": "d"}))["id"]
    kb = (await made(f"{P}/knowledge", {"name": "cursors"}))["id"]
    doc_id = (await made(f"/v1/knowledge/{kb}/documents/text", {"title": "a", "text": "Hello there"}))["id"]
    await made(f"{P}/prompts", {"name": "tone", "text": "Be kind"})
    aq = (await made(f"/v1/workflows/{wf}/annotation-queues", {"name": "q", "rubric": RUBRIC}))["id"]
    hook = (await made("/v1/org/webhooks", {"url": "https://hooks.example.com/x", "types": ["gate.failed"]}))["id"]
    sa = (await made("/v1/org/service-accounts", {"name": "ci", "role": "viewer"}))["id"]
    evaluator = (await made(f"/v1/workflows/{wf}/evaluators", {"name": "exact", "kind": "exact", "config": {}}))["id"]
    await made(f"/v1/datasets/{ds}/examples", {"examples": [{"input": {"who": "Ada"}}]}, 200)
    exp = (await made(f"/v1/workflows/{wf}/experiments", {"dataset_id": ds, "evaluator_ids": [evaluator]}, 202))["id"]
    csv = {"file": ("people.csv", b"who\nAda\n", "text/csv")}
    batch = await api_client.post(f"/v1/apps/{dep}/batches", files=csv)
    assert batch.status_code == 201, batch.text
    ids = {
        "project_id": "prj_default", "wf_id": wf, "dep_id": dep, "app_id": dep, "thread_id": "th_cursor", "ds_id": ds,
        "kb_id": kb, "doc_id": doc_id, "prompt_name": "tone", "aq_id": aq, "hook_id": hook, "sa_id": sa,
        "exp_id": exp, "app_batch_id": batch.json()["id"],
    }  # fmt: skip
    took = {}
    for method, path, op in _ops(doc):
        if method != "get" or "cursor" not in _query(op) or path in FOREIGN_CURSOR:
            continue
        needs = {p["name"] for p in op["parameters"] if p.get("in") == "query" and p.get("required")}
        params = {"cursor": "zzz_unknown", "limit": 1} | {n: "user:x" for n in needs}
        r = await api_client.get(path.format(**ids), params=params)
        if r.status_code != 422 or "cursor" not in r.json()["detail"]:
            took[path] = (r.status_code, r.text[:160])
    assert not took, "\n".join(f"{k}: {v}" for k, v in took.items())
