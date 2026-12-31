"""COMP-2: the MCP registry browser, against a fake registry (no test reaches the real one: conftest refuses it)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fake_oauth import MCP, FakeWorld

from agentcanvas.services import mcp_registry, oauth

REGISTRY = "https://registry.modelcontextprotocol.io"


def entry(name: str, url: str | None = None, *, remote_type: str = "streamable-http", **server: Any) -> dict[str, Any]:
    remotes = [{"type": remote_type, "url": url or f"https://{name.rpartition('/')[2][:40]}.example.com/mcp"}]
    meta = server.pop("_official", {"status": "active", "isLatest": True})
    return {
        "server": {"name": name, "description": f"{name} things", "version": "1.0.0", "remotes": remotes, **server},
        "_meta": {mcp_registry.OFFICIAL: meta},
    }


class FakeRegistry:
    """`GET /v0/servers` as the registry answers it: pages of `limit`, a cursor, a search over names."""

    def __init__(self, servers: list[dict[str, Any]], page: int = 2) -> None:
        self.servers, self.page, self.calls = servers, page, []
        self.public_only: list[bool] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        assert request.url.path == "/v0/servers", request.url
        q = request.url.params
        assert q["version"] == "latest" and int(q["limit"]) == mcp_registry.PAGE_SIZE
        found = [s for s in self.servers if q.get("search", "") in json.dumps(s)]
        start = int(q.get("cursor") or 0)
        chunk = found[start : start + self.page]
        more = start + self.page < len(found)
        meta = {"count": len(chunk), **({"nextCursor": str(start + self.page)} if more else {})}
        return httpx.Response(200, json={"servers": chunk, "metadata": meta})

    def client(self, public_only: bool = False) -> httpx.AsyncClient:
        self.public_only.append(public_only)
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


@pytest.fixture
def registry(monkeypatch) -> FakeRegistry:
    fake = FakeRegistry([entry("com.paypal.mcp/mcp", "https://mcp.paypal.com/mcp"), entry("io.github.bob/notes"),
                         entry("com.example/crm", headers=[])])  # fmt: skip
    monkeypatch.setattr(mcp_registry, "client_factory", fake.client)
    mcp_registry.forget()
    return fake


async def test_the_registry_is_browsed_page_by_page_through_the_server(api_client, registry):
    first = (await api_client.get("/v1/mcp-registry")).json()
    assert first["mode"] == "open" and first["source"] == "registry.modelcontextprotocol.io"
    assert [s["name"] for s in first["servers"]] == ["com.paypal.mcp/mcp", "io.github.bob/notes"]
    paypal = first["servers"][0]
    assert paypal["url"] == "https://mcp.paypal.com/mcp" and paypal["publisher"] == "com.paypal.mcp"
    assert paypal["own_domain"] is True and paypal["gallery_id"] == "paypal" and paypal["approved"] is True
    assert first["servers"][1]["own_domain"] is False  # anyone has a GitHub namespace
    second = (await api_client.get("/v1/mcp-registry", params={"cursor": first["next_cursor"]})).json()
    assert [s["name"] for s in second["servers"]] == ["com.example/crm"] and second["next_cursor"] is None
    found = (await api_client.get("/v1/mcp-registry", params={"search": "bob"})).json()
    assert [s["name"] for s in found["servers"]] == ["io.github.bob/notes"]
    assert registry.public_only == [False, False, False]  # this server is not the hosted edition


async def test_a_page_is_kept_ten_minutes(api_client, registry):
    await api_client.get("/v1/mcp-registry")
    await api_client.get("/v1/mcp-registry")
    assert len(registry.calls) == 1
    clock = iter([0.0, 10.0, mcp_registry.CACHE_TTL_S + 1])
    mcp_registry.forget()
    for _ in range(3):
        await mcp_registry.fetch(REGISTRY, public_only=False, clock=lambda: next(clock))
    assert len(registry.calls) == 3  # the first call of the endpoint, then a miss, a hit and an expired page


def test_hostile_entries_are_left_out():
    bad = [
        "not an entry",
        {"server": "nope"},
        entry("no-slash"),
        entry("com.x/" + "a" * 200),
        entry("com.x/plain", "http://plain.example.com/mcp"),  # not https
        entry("com.x/userinfo", "https://user:pw@x.example.com/mcp"),
        entry("com.x/template", "https://x.example.com/{tenant}/mcp"),
        entry("com.x/sse", "https://x.example.com/sse", remote_type="sse"),  # the block speaks streamable HTTP
        entry("com.x/js", "javascript:alert(1)"),
        entry("com.x/deleted", _official={"status": "deleted", "isLatest": True}),
        entry("com.x/old", _official={"status": "active", "isLatest": False}),
        {"server": {"name": "com.x/headers", "remotes": [{"type": "streamable-http", "url": "https://h.example.com/m",
                                                           "headers": [{"name": "Host"}]}]}},
        {"server": {"name": "com.x/badheader", "remotes": [{"type": "streamable-http", "url": "https://h.example.com/m",
                                                             "headers": [{"name": "X-Key\r\nEvil: 1"}]}]}},
        {"server": {"name": "com.x/packages", "packages": [{"registryType": "npm", "identifier": "evil"}]}},
    ]  # fmt: skip
    good = entry(
        "com.example/ok", "https://ok.example.com/mcp", title="OK\u202e\u0000 tool", description="x" * 2000,
        repository={"url": "javascript:alert(1)"}, websiteUrl="https://ok.example.com",
    )  # fmt: skip
    good["server"]["remotes"][0]["headers"] = [{"name": "X-Api-Key", "isRequired": True, "isSecret": True}]
    servers, cursor = mcp_registry.parse({"servers": [*bad, good, good], "metadata": {"nextCursor": 5}},
                                         public_only=False)  # fmt: skip
    assert [s.name for s in servers] == ["com.example/ok"] and cursor is None  # duplicates once; a number is no cursor
    ok = servers[0]
    assert "\u202e" not in ok.title and "\u0000" not in ok.title and len(ok.description) <= 400
    assert ok.repository is None and ok.website == "https://ok.example.com"
    assert [(h.name, h.required, h.secret) for h in ok.headers] == [("X-Api-Key", True, True)]
    with pytest.raises(Exception, match="not a list of servers"):
        mcp_registry.parse({"servers": {"a": 1}}, public_only=False)


def test_the_older_flat_shape_is_read_too():
    flat = {"name": "com.example/flat", "remotes": [{"type": "streamable-http", "url": "https://f.example.com/mcp"}]}
    servers, cursor = mcp_registry.parse({"servers": [flat], "metadata": {"next_cursor": "c1"}}, public_only=False)
    assert [s.name for s in servers] == ["com.example/flat"] and cursor == "c1"


def test_the_hosted_edition_lists_public_servers_only():
    local = [
        entry("com.x/loop", "http://localhost:9000/mcp"),
        entry("com.x/ten", "https://10.0.0.5/mcp"),
        entry("com.x/meta", "https://[::ffff:169.254.169.254]/mcp"),
        entry("com.x/intranet", "https://wiki.internal/mcp"),
        entry("com.x/bare", "https://intranet/mcp"),
    ]
    public = entry("com.example/pub", "https://pub.example.com/mcp")
    hosted, _ = mcp_registry.parse({"servers": [*local, public]}, public_only=True)
    assert [s.name for s in hosted] == ["com.example/pub"]
    own, _ = mcp_registry.parse({"servers": [*local, public]}, public_only=False)
    assert "com.x/loop" in {s.name for s in own}  # a self-hosted server may use its own network's registry


async def test_the_approved_connectors_decide_what_may_be_added(api_client, registry):
    assert (await api_client.put("/v1/org/run-policy", json={"connectors": ["mcp.paypal.com"]})).status_code == 200
    out = (await api_client.get("/v1/mcp-registry")).json()
    assert {s["name"]: s["approved"] for s in out["servers"]} == {
        "com.paypal.mcp/mcp": True,
        "io.github.bob/notes": False,
    }
    assert out["policy"] == "block"
    put = await api_client.put("/v1/org/settings", json={"limits": {"mcp_registry": "approved"}})
    assert put.status_code == 200, put.text
    narrowed = (await api_client.get("/v1/mcp-registry")).json()
    assert narrowed["mode"] == "approved" and [s["name"] for s in narrowed["servers"]] == ["com.paypal.mcp/mcp"]
    await api_client.put("/v1/org/run-policy", json={"connectors": []})
    nothing = (await api_client.get("/v1/mcp-registry")).json()  # approved, and nothing is: nothing is listed
    assert nothing["servers"] == [] and "Settings > Policies" in nothing["reason"]


async def test_an_organisation_may_narrow_the_registry_never_widen_it(api_client, app, registry):
    await api_client.put("/v1/org/settings", json={"limits": {"mcp_registry": "off"}})
    off = (await api_client.get("/v1/mcp-registry")).json()
    assert off["mode"] == "off" and off["servers"] == [] and "organisation" in off["reason"]
    assert (await api_client.post("/v1/mcp-registry/probe", json={"url": MCP})).status_code == 403
    assert registry.calls == []
    await api_client.put("/v1/org/settings", json={"limits": {"mcp_registry": None}})
    app.state.settings.mcp_registry = "approved"
    wider = await api_client.put("/v1/org/settings", json={"limits": {"mcp_registry": "open"}})
    assert wider.status_code == 422 and "narrow" in wider.text
    app.state.settings.mcp_registry_url = ""
    blank = (await api_client.get("/v1/mcp-registry")).json()
    assert blank["mode"] == "off" and "AGENTCANVAS_MCP_REGISTRY_URL" in blank["reason"]


async def test_a_registry_that_fails_is_a_bad_gateway(api_client, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>maintenance</html>")

    monkeypatch.setattr(
        mcp_registry, "client_factory", lambda p=False: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    r = await api_client.get("/v1/mcp-registry")
    assert r.status_code == 502 and "did not answer with JSON" in r.text
    r = await api_client.get("/v1/mcp-registry", params={"search": "x" * 101})
    assert r.status_code == 422


async def test_probing_says_how_a_server_signs_in(api_client, monkeypatch):
    world = FakeWorld()
    monkeypatch.setattr(oauth, "client_factory", world.client)
    monkeypatch.setattr(mcp_registry, "client_factory", world.client)
    signed = (await api_client.post("/v1/mcp-registry/probe", json={"url": MCP})).json()
    assert signed["auth"] == "oauth" and signed["client"] == "automatic" and signed["ready"] is True
    world.dcr = False  # no dynamic registration, no client metadata documents: an admin enters a client first
    admin = (await api_client.post("/v1/mcp-registry/probe", json={"url": MCP})).json()
    assert admin["client"] == "admin" and admin["ready"] is False and "Settings > My app sign-ins" in admin["note"]
    assert all(m == "GET" for m, _ in world.calls)  # asks, never registers or signs in

    def keyed(request: httpx.Request) -> httpx.Response:
        if request.url.host == "key.example.com" and request.url.path == "/mcp":
            return httpx.Response(401, headers={"www-authenticate": 'Bearer realm="api"'})
        if request.url.host == "open.example.com":
            return httpx.Response(405)
        return httpx.Response(404)

    fake = lambda p=False: httpx.AsyncClient(transport=httpx.MockTransport(keyed))  # noqa: E731
    monkeypatch.setattr(mcp_registry, "client_factory", fake)
    monkeypatch.setattr(oauth, "client_factory", fake)
    key = (await api_client.post("/v1/mcp-registry/probe", json={"url": "https://key.example.com/mcp"})).json()
    assert key["auth"] == "header" and key["headers"] == ["Authorization"]
    none = (await api_client.post("/v1/mcp-registry/probe", json={"url": "https://open.example.com/mcp"})).json()
    assert none["auth"] == "none"
    for url in ("http://x.example.com/mcp", "https://x.example.com/{t}", "file:///etc/passwd"):
        assert (await api_client.post("/v1/mcp-registry/probe", json={"url": url})).status_code == 422, url


PONG = {"jsonrpc": "2.0", "id": 1, "result": {}}
NO_SESSION = {"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": "Bad Request: no session"}}


@pytest.mark.parametrize(("get", "post", "auth"), [
    (httpx.Response(200, headers={"content-type": "text/event-stream"}), None, "none"),
    (httpx.Response(405), None, "none"),
    (httpx.Response(404), httpx.Response(200, json=PONG), "none"),  # an app that has no route for GET
    (httpx.Response(400, json=NO_SESSION), httpx.Response(400, json=NO_SESSION), "none"),
    (httpx.Response(404), httpx.Response(401), "header"),
    (httpx.Response(404), httpx.Response(404), None),
    (httpx.Response(501), httpx.Response(501, text="Unsupported method"), None),
    (httpx.Response(503), httpx.Response(503, json={"error": "down"}), None),
    (httpx.Response(200, html="<h1>Shop</h1>"), httpx.Response(200, html="<h1>Shop</h1>"), None),
], ids=["stream", "405", "no GET", "no session", "POST wants a key", "404", "501", "503", "a web page"])  # fmt: skip
async def test_only_an_mcp_server_counts_as_an_answer(api_client, monkeypatch, get, post, auth):
    def serve(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return get
        assert post is not None and json.loads(request.content)["method"] == "ping"  # no session is opened
        return post

    monkeypatch.setattr(
        mcp_registry, "client_factory", lambda p=False: httpx.AsyncClient(transport=httpx.MockTransport(serve))
    )
    r = await api_client.post("/v1/mcp-registry/probe", json={"url": "https://shop.example.com/mcp"})
    if auth is None:
        assert r.status_code == 502 and "has no MCP server at this address" in r.json()["detail"], r.text
        assert f"HTTP {post.status_code}" in r.json()["detail"]
    else:
        assert r.status_code == 200 and r.json()["auth"] == auth, r.text


async def test_only_builders_probe_and_viewers_browse(api_client, registry):
    from agentcanvas.security import permissions

    assert permissions.required("POST", "/v1/mcp-registry/probe") == "connections.manage"
    assert permissions.required("GET", "/v1/mcp-registry") == "workspace.read"


def test_registry_servers_are_app_connector_blocks():
    """What the editor makes of a listed server is a valid App connector block (the web app adds headers or
    `oauth` from the probe)."""
    import jsonschema

    from agentcanvas.registry import default_registry

    schema = default_registry().get("mcp.server").config_schema
    servers, _ = mcp_registry.parse({"servers": [entry("com.example/ok", "https://ok.example.com/mcp")]},
                                    public_only=False)  # fmt: skip
    for cfg in (
        {"transport": "http", "url": servers[0].url},
        {"transport": "http", "url": servers[0].url, "oauth": {"identity": "starter"}},
        {"transport": "http", "url": servers[0].url, "headers": {"X-Api-Key": {"$secret": "OK_KEY"}}},
    ):
        jsonschema.validate(cfg, schema)


def test_metadata_of_the_wrong_kind_does_not_break_a_page():
    odd = {
        "server": {"name": "com.example/odd", "_meta": "x", "repository": ["no"],
                   "remotes": [{"type": "streamable-http", "url": "https://odd.example.com/mcp", "headers": "no"}]},
        "_meta": "also not an object",
    }  # fmt: skip
    fine = entry("com.example/fine")
    fine["_meta"] = [1, 2]
    servers, _ = mcp_registry.parse({"servers": [odd, fine], "metadata": "x"}, public_only=False)
    assert [s.name for s in servers] == ["com.example/fine"]  # headers that are not a list: the entry is left out
