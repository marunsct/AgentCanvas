"""Business connectors' sign-ins and the API around them, against a fake provider: OAuth without the resource
parameter, PKCE where the provider takes it, renewal on expiry and on a refused token, `reconnect` when renewal is
refused, starter versus service connections, client credentials kept for one connector only (CP-3), keys, roles,
the catalogue, and the Test and Try buttons."""

from __future__ import annotations

import copy

import httpx
import pytest
from connector_kit import ALICE, BOB, ORG, as_service, cclient, connect, enable, provider_for, settings  # noqa: F401
from fake_provider import CLIENT_ID, CLIENT_SECRET
from sqlalchemy import select
from test_connector_conformance import fixture

from agentcanvas import connectors
from agentcanvas.connectors import hooks
from agentcanvas.connectors import manifest as manifest_module
from agentcanvas.connectors.manifest import builtin, parse
from agentcanvas.db.models import OAuthConnection, OAuthFlow, OrgConnector
from agentcanvas.services import oauth


async def connection(app, connector_id: str, owner: str | None = None) -> OAuthConnection:
    async with app.state.db.sessionmaker() as s:
        q = select(OAuthConnection).where(OAuthConnection.resource == f"connector:{connector_id}")
        if owner is not None:
            q = q.where(OAuthConnection.owner == owner)
        return (await s.scalars(q)).one()


async def user_id(app, sub: str) -> str:
    from agentcanvas.db.repositories import UserRepo

    async with app.state.db.sessionmaker() as s:
        u = await UserRepo(s).by_subject(f"oidc:{sub}")
        assert u is not None
        return u.id


def with_manifest(monkeypatch, data: dict) -> None:
    """Ship one more connector for this test."""
    shipped = {**builtin(), data["id"]: parse(data)}
    monkeypatch.setattr(manifest_module, "builtin", lambda: shipped)
    monkeypatch.setattr(connectors, "builtin", lambda: shipped)


WHO_AM_I = [{"request": {"method": "GET", "url": "https://slack.com/api/auth.test"},
             "response": {"json": {"ok": True, "team": "Acme"}}}]  # fmt: skip


async def test_slack_signs_in_without_resource_or_pkce_and_keeps_how_it_renews(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    r = await cclient.post("/v1/connectors/slack/authorize", json={"return_to": "/settings"}, headers=ALICE)
    assert r.status_code == 200, r.text
    url = r.json()["authorization_url"]
    assert url.startswith("https://slack.com/oauth/v2/authorize?") and "resource=" not in url
    assert "scope=chat%3Awrite%2Cchannels%3Aread" in url and r.json()["host"] == "Slack"
    async with app.state.db.sessionmaker() as s:
        flow = (await s.scalars(select(OAuthFlow))).one()
        assert flow.send_resource is False and flow.meta["connector"] == "slack" and flow.meta["pkce"] is False
    back = fake.authorize(url)  # checks no resource and no PKCE challenge
    done = await cclient.post("/v1/connections/callback", json=back, headers=ALICE)
    assert done.status_code == 200, done.text
    assert done.json()["return_to"] == "/settings" and done.json()["connection"]["host"] == "Slack"
    row = await connection(app, "slack")
    assert row.meta == {"connector": "slack", "auth": "oauth2", "token_auth": "post",
                        "token_types": ["bot", "bearer"], "pkce": False, "send_resource": False}  # fmt: skip
    token = next(iter(fake.access))
    assert token.encode() not in row.access_token_enc
    listed = (await cclient.get("/v1/connectors", headers=ALICE)).json()
    slack = next(c for c in listed["connectors"] if c["id"] == "slack")
    assert slack["connection"] == {"you": "active", "service": None}
    assert slack["org"] == {"enabled": True, "params": {}, "has_client": True}
    audit = str((await cclient.get("/v1/org/audit", headers=ALICE)).json())
    assert token not in audit and CLIENT_SECRET not in audit and back["code"] not in audit


async def test_github_uses_pkce_and_renews_an_expired_token_without_resource(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "github")
    fake.expires_in = 30  # within a minute: renewed before use
    await enable(cclient, "github")
    await connect(cclient, fake, "github", service=True)
    assert "code_verifier" in fake.token_forms[0]
    fake.script = [{"request": {"method": "GET", "url": "https://api.github.com/user"},
                    "response": {"json": {"login": "octocat", "id": 1}}}]  # fmt: skip
    with as_service():
        assert (await connectors.execute("github", "who_am_i", {}, "service"))["login"] == "octocat"
    assert [f["grant_type"] for f in fake.token_forms] == ["authorization_code", "refresh_token"]
    assert "resource" not in fake.token_forms[1]


async def test_a_refused_token_is_renewed_once_and_a_refused_renewal_asks_to_reconnect(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    await connect(cclient, fake, "slack", service=True)
    fake.expire()  # the provider forgets the token: 401, renewed, sent again
    fake.script = list(WHO_AM_I)
    with as_service():
        assert (await connectors.execute("slack", "who_am_i", {}, "service"))["team"] == "Acme"
    assert fake.script == []
    fake.expire()
    fake.refresh_error = "invalid_grant"
    with as_service(), pytest.raises(oauth.ConnectionRequired, match="connect it again"):
        await connectors.execute("slack", "who_am_i", {}, "service")
    assert (await connection(app, "slack")).status == "reconnect"
    test = await cclient.post("/v1/connectors/slack/test", json={"service": True}, headers=ALICE)
    assert test.json()["ok"] is False and "connect it again" in test.json()["detail"]


async def test_starter_and_service_connections_are_kept_apart(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    await connect(cclient, fake, "slack", service=True)  # Alice, an admin, connects the organisation
    bob = await user_id(app, "bob-sub")
    with connectors.acting_as(ORG, bob):  # Bob's draft run may not borrow the service connection
        with pytest.raises(oauth.ConnectionRequired, match="not by a draft run"):
            await connectors.execute("slack", "who_am_i", {}, "service")
        with pytest.raises(oauth.ConnectionRequired, match="missing"):  # and has none of his own yet
            await connectors.execute("slack", "who_am_i", {}, "starter")
    with as_service(), pytest.raises(oauth.ConnectionRequired, match="No person started this run"):
        await connectors.execute("slack", "who_am_i", {}, "starter")
    r = await cclient.post("/v1/connectors/slack/authorize", json={"service": True}, headers=BOB)
    assert r.status_code == 403  # only an admin connects the service identity
    await connect(cclient, fake, "slack", headers=BOB)  # Bob connects himself
    bobs = await connection(app, "slack", bob)
    fake.script = list(WHO_AM_I)
    with connectors.acting_as(ORG, bob):
        await connectors.execute("slack", "who_am_i", {}, "starter")
    async with app.state.db.sessionmaker() as s:
        fernet = await app.state.keyring.fernet(s, ORG)
    used = fake.requests[-1].headers["authorization"].removeprefix("Bearer ")
    assert used == fernet.decrypt(bobs.access_token_enc).decode()


async def test_client_credentials_are_for_the_connector_they_were_entered_for(app, cclient, monkeypatch):  # noqa: F811
    clone = copy.deepcopy(builtin()["slack"].model_dump(mode="json", exclude_none=True))
    clone |= {"id": "slack_clone", "title": "Slack clone"}  # the same sign-in server, another connector
    with_manifest(monkeypatch, clone)
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    r = await cclient.put("/v1/org/connectors/slack_clone", json={"enabled": True}, headers=ALICE)
    assert r.status_code == 200 and r.json()["org"]["has_client"] is False
    r = await cclient.post("/v1/connectors/slack_clone/authorize", json={}, headers=ALICE)
    assert r.status_code == 422 and "client id and secret" in r.json()["detail"]
    # entering the same client for the clone allows it too, keeping the secret
    r = await cclient.put("/v1/org/connectors/slack_clone", json={"client_id": CLIENT_ID}, headers=ALICE)
    assert r.json()["org"]["has_client"] is True
    r = await cclient.post("/v1/connectors/slack_clone/authorize", json={}, headers=ALICE)
    assert r.status_code == 200
    back = fake.authorize(r.json()["authorization_url"].replace("slack_clone", "slack"))
    assert (await cclient.post("/v1/connections/callback", json=back, headers=ALICE)).status_code == 200


async def test_admins_set_up_connectors_and_settings_are_checked(app, cclient, monkeypatch):  # noqa: F811
    provider_for(monkeypatch, "slack")
    r = await cclient.put("/v1/org/connectors/slack", json={"enabled": True}, headers=BOB)
    assert r.status_code == 403
    r = await cclient.post("/v1/connectors/slack/authorize", json={}, headers=ALICE)
    assert r.status_code == 409 and "switch" in r.json()["detail"]  # not switched on yet
    r = await cclient.put("/v1/org/connectors/airtable", json={"client_id": "x"}, headers=ALICE)
    assert r.status_code == 422  # a key connector has no OAuth client
    r = await cclient.put("/v1/org/connectors/nope", json={"enabled": True}, headers=ALICE)
    assert r.status_code == 404
    r = await cclient.put("/v1/org/connectors/slack", json={"params": {"x": "y"}}, headers=ALICE)
    assert r.status_code == 422 and "no setting" in r.json()["detail"]
    detail = (await cclient.get("/v1/connectors/slack", headers=BOB)).json()
    assert detail["redirect_uri"] == "https://canvas.test/oauth/callback" and "chat:write" in detail["scopes"]
    assert {a["name"]: a["effect"] for a in detail["action_details"]}["post_message"] == "write"
    assert detail["trigger_details"][0]["sample"]["ts"]
    made = (await cclient.post("/v1/me/tokens", json={"name": "ci"}, headers=ALICE)).json()["token"]
    await enable(cclient, "slack")
    r = await cclient.post("/v1/connectors/slack/authorize", json={}, headers={"Authorization": f"Bearer {made}"})
    assert r.status_code == 403 and "browser" in r.json()["detail"]


async def test_a_key_connector_keeps_the_key_encrypted_and_a_refused_key_asks_for_a_new_one(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "airtable")
    await enable(cclient, "airtable")
    r = await cclient.put("/v1/connectors/airtable/credentials", json={"api_key": fake.key}, headers=BOB)
    assert r.status_code == 200 and r.json() == {"you": "active", "service": None}
    r = await cclient.put("/v1/connectors/airtable/credentials", json={"api_key": "k", "service": True}, headers=BOB)
    assert r.status_code == 403
    bob = await user_id(app, "bob-sub")
    row = await connection(app, "airtable", bob)
    assert fake.key.encode() not in row.access_token_enc and row.meta["auth"] == "api_key"
    listed = (await cclient.get("/v1/connections", headers=BOB)).json()
    assert [c["host"] for c in listed] == ["Airtable"]
    fake.script = [{"request": {"method": "GET", "url": "https://api.airtable.com/v0/meta/whoami"},
                    "response": {"json": {"id": "usr1"}}}]  # fmt: skip
    test = await cclient.post("/v1/connectors/airtable/test", json={}, headers=BOB)
    assert test.json() == {"ok": True, "detail": "Airtable answered"}
    fake.keys = {"another-key"}  # the provider no longer takes it
    with connectors.acting_as(ORG, bob), pytest.raises(oauth.ConnectionRequired, match="refused your key"):
        await connectors.execute("airtable", "who_am_i")
    assert (await connection(app, "airtable", bob)).status == "reconnect"


async def test_try_shows_the_request_and_sends_it_only_when_asked(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    await connect(cclient, fake, "slack", headers=BOB)
    args = {"channel": "C1", "text": "hi"}
    r = await cclient.post("/v1/connectors/slack/actions/post_message/try", json={"args": args}, headers=BOB)
    assert r.status_code == 200, r.text
    assert r.json() == {"request": {"method": "POST", "url": "https://slack.com/api/chat.postMessage", "query": {},
                                    "headers": {"Authorization": "Bearer <your token>"}, "body": args},
                        "result": None}  # fmt: skip
    assert fake.requests == [] or all("chat.postMessage" not in str(q.url) for q in fake.requests)
    fake.script = [{"request": {"method": "POST", "url": "https://slack.com/api/chat.postMessage", "json": args},
                    "response": {"json": {"ok": True, "channel": "C1", "ts": "1.2"}}}]  # fmt: skip
    r = await cclient.post("/v1/connectors/slack/actions/post_message/try", json={"args": args, "send": True},
                           headers=BOB)  # fmt: skip
    assert r.json()["result"] == {"channel": "C1", "ts": "1.2"}
    r = await cclient.post("/v1/connectors/slack/actions/post_message/try", json={"args": {}}, headers=BOB)
    assert r.status_code == 422 and "channel" in r.json()["detail"]


async def test_the_server_switch_hides_the_catalogue_and_refuses_calls(app, cclient):  # noqa: F811
    app.state.settings = app.state.settings.model_copy(update={"connectors_enabled": False})
    assert (await cclient.get("/v1/connectors", headers=ALICE)).json() == {
        "enabled": False,
        "connectors": [],
        "ask": [],
    }
    assert (await cclient.put("/v1/org/connectors/slack", json={}, headers=ALICE)).status_code == 503
    connectors.RUNTIME.enabled = False  # type: ignore[union-attr]
    try:
        with as_service(), pytest.raises(Exception, match="switched off"):
            await connectors.execute("slack", "who_am_i")
    finally:
        connectors.RUNTIME.enabled = True  # type: ignore[union-attr]


async def test_after_connect_keeps_what_the_hook_found_for_templates(app, cclient, monkeypatch):  # noqa: F811
    data = {
        "id": "instanced", "title": "Instanced", "description": "d", "category": "T", "auth": {"type": "api_key"},
        "base_url": "https://login.inst.test", "allowed_hosts": ["login.inst.test", "*.inst.test"],
        "hooks": ["after_connect"], "test": "me",
        "actions": [{"name": "me", "title": "Me", "description": "d", "effect": "read",
                     "request": {"method": "GET", "url": "https://{{ connection.instance }}.inst.test/me"}}],
    }  # fmt: skip
    with_manifest(monkeypatch, data)

    class Hook:
        @staticmethod
        async def after_connect(ctx):
            ans = await ctx.call("GET", "https://login.inst.test/whoami")
            return {"instance": ans.json["instance"]}

    monkeypatch.setitem(hooks.registered, "instanced", Hook)
    fake = provider_for(monkeypatch, parse(data))
    fake.script = [
        {"request": {"method": "GET", "url": "https://login.inst.test/whoami"},
         "response": {"json": {"instance": "eu7"}}},
        {"request": {"method": "GET", "url": "https://eu7.inst.test/me"}, "response": {"json": {"id": "me"}}},
    ]  # fmt: skip
    await enable(cclient, "instanced")
    await connect(cclient, fake, "instanced", service=True)
    assert (await connection(app, "instanced")).meta["values"] == {"instance": "eu7"}
    with as_service():
        assert await connectors.execute("instanced", "me", {}, "service") == {"id": "me"}


async def test_an_organisation_s_own_manifest_runs_knowledge_primitives(app, cclient, monkeypatch):  # noqa: F811
    data = {
        "id": "wiki", "title": "Wiki", "description": "d", "category": "T", "auth": {"type": "api_key"},
        "base_url": "https://wiki.test/api", "allowed_hosts": ["wiki.test"], "test": "me",
        "actions": [{"name": "me", "title": "Me", "description": "d", "effect": "read",
                     "request": {"method": "GET", "path": "/me"}}],
        "knowledge": {
            "browse": {"method": "GET", "path": "/spaces"}, "browse_items_path": "spaces",
            "changes": {"request": {"method": "GET", "path": "/pages", "query": {"space": "{{ args.space }}",
                                                                                 "after": "{{ cursor }}"}},
                        "items_path": "pages", "id_path": "id", "rev_path": "version", "title_path": "title",
                        "deleted_path": "trashed", "next_cursor_path": "next"},
            "fetch": {"request": {"method": "GET", "path": "/pages/{{ item.id }}/body"}, "kind": "html"},
        },
    }  # fmt: skip
    async with app.state.db.sessionmaker() as s:
        s.add(OrgConnector(org_id=ORG, connector_id="wiki", enabled=True, params={}, manifest=data))
        await s.commit()
    fake = provider_for(monkeypatch, parse(data))
    r = await cclient.put("/v1/connectors/wiki/credentials", json={"api_key": fake.key, "service": True},
                          headers=ALICE)  # fmt: skip
    assert r.status_code == 200, r.text
    fake.script = [
        {"request": {"method": "GET", "url": "https://wiki.test/api/spaces"},
         "response": {"json": {"spaces": [{"id": "ENG", "name": "Engineering"}, {"key": "no id: left out"}]}}},
        {"request": {"method": "GET", "url": "https://wiki.test/api/pages", "query": {"space": "ENG"}},
         "response": {"json": {"pages": [{"id": "1", "version": 3, "title": "Home"},
                                         {"id": "2", "version": 1, "trashed": True}], "next": "c2"}}},
        {"request": {"method": "GET", "url": "https://wiki.test/api/pages/1/body"},
         "response": {"json": {"html": "<p>hi</p>"}}},
    ]  # fmt: skip
    with as_service():
        assert await connectors.browse("wiki") == [{"id": "ENG", "name": "Engineering"}]
        items, nxt = await connectors.knowledge_list("wiki", {"space": "ENG"})
        assert [(i["id"], i["rev"], i["title"], i["deleted"]) for i in items] == [
            ("1", "3", "Home", False),
            ("2", "1", None, True),
        ]
        assert nxt == "c2"
        content, ctype, kind = await connectors.fetch_item("wiki", {"space": "ENG"}, items[0]["data"])
    assert b"<p>hi</p>" in content and ctype.startswith("application/json") and kind == "html"
    # an organisation's own manifest may not use hooks
    async with app.state.db.sessionmaker() as s:
        row = await s.get(OrgConnector, (ORG, "wiki"))
        row.manifest = {**data, "hooks": ["sign"]}
        await s.commit()
    with as_service(), pytest.raises(Exception, match="hooks"):
        await connectors.execute("wiki", "me")


async def test_twilio_s_recommended_key_passes_the_test_and_stays_connected(app, cclient, monkeypatch):  # noqa: F811
    """Twilio lets a Standard API key read messages, not the account: Test asked for the account, said that the key was
    refused, and marked a connection that sends messages well as expired."""
    account = "AC" + "0" * 32
    fake = provider_for(monkeypatch, "twilio", {"account_sid": account})
    await enable(cclient, "twilio", {"account_sid": account})
    await connect(cclient, fake, "twilio")
    base = f"https://api.twilio.com/2010-04-01/Accounts/{account}"
    messages = {"request": {"method": "GET", "url": f"{base}/Messages.json"}, "response": {"json": {"messages": []}}}
    refused = {"request": {"method": "GET", "url": f"{base}.json"},
               "response": {"status": 401, "json": {"code": 20003, "message": "Authenticate"}}}  # fmt: skip
    fake.script = [messages, refused, messages]
    test = "/v1/connectors/twilio/test"
    assert (await cclient.post(test, json={}, headers=ALICE)).json()["ok"] is True
    r = await cclient.post("/v1/connectors/twilio/actions/who_am_i/try", json={"args": {}, "send": True},
                           headers=ALICE)  # fmt: skip
    assert r.status_code >= 400 and "Authenticate" in r.text
    assert (await cclient.post(test, json={}, headers=ALICE)).json()[
        "ok"
    ] is True  # the key still works, and is still used


@pytest.mark.parametrize(("cid", "url"), [
    ("jira", "https://api.atlassian.com/ex/jira/11223344-a1b2-c3d4-e5f6-77889900aabb/rest/api/2/myself"),
    ("confluence", "https://api.atlassian.com/ex/confluence/"), ("salesforce", "https://"),
])  # fmt: skip
async def test_try_shows_the_address_an_app_gave_with_the_connection(app, cclient, monkeypatch, cid, url):  # noqa: F811
    """Their address comes from the connection: every try was refused with "no attribute 'cloud_id'"."""
    f = fixture(cid)
    fake = provider_for(monkeypatch, cid, f.get("params"))
    await enable(cclient, cid, f.get("params"))
    path = f"/v1/connectors/{cid}/actions/{builtin()[cid].test}/try"
    r = await cclient.post(path, json={"args": {}}, headers=ALICE)
    assert r.status_code == 422 and "connect" in r.json()["detail"] and "first" in r.json()["detail"], r.text
    fake.script = list(f["connect"])
    await connect(cclient, fake, cid)
    r = await cclient.post(path, json={"args": {}}, headers=ALICE)
    assert r.status_code == 200, r.text
    assert r.json()["request"]["url"].startswith(url) and r.json()["result"] is None and fake.script == []
    assert r.json()["request"]["headers"]["Authorization"] == "Bearer <your token>"


async def test_a_token_refused_inside_a_200_is_renewed_and_else_asks_to_reconnect(app, cclient, monkeypatch):  # noqa: F811
    """Slack answers 200 with "token_revoked": nobody noticed, the page went on saying "connected"."""
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    await connect(cclient, fake, "slack", service=True)
    refused = {"request": WHO_AM_I[0]["request"], "response": {"json": {"ok": False, "error": "token_expired"}}}
    fake.script = [refused, *WHO_AM_I]
    with as_service():
        assert (await connectors.execute("slack", "who_am_i", {}, "service"))["team"] == "Acme"
    assert fake.script == [] and (await connection(app, "slack")).status == "active"
    fake.script = [refused]
    fake.refresh_error = "invalid_refresh_token"
    with as_service(), pytest.raises(oauth.ConnectionRequired, match="connect it again"):
        await connectors.execute("slack", "who_am_i", {}, "service")
    assert (await connection(app, "slack")).status == "reconnect"


async def test_an_ordinary_refusal_leaves_the_connection_alone(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    await connect(cclient, fake, "slack", service=True)
    fake.script = [{"request": WHO_AM_I[0]["request"], "response": {"json": {"ok": False, "error": "missing_scope"}}}]
    with as_service(), pytest.raises(connectors.ConnectorError, match="missing_scope"):
        await connectors.execute("slack", "who_am_i", {}, "service")
    assert (await connection(app, "slack")).status == "active"


@pytest.mark.parametrize(("status", "answer"), [
    (200, {"ok": False, "error": "invalid_refresh_token"}),  # Slack
    (200, {"error": "bad_refresh_token", "error_description": "The refresh token passed is incorrect or expired."}),
    (400, {"status": "BAD_REFRESH_TOKEN", "message": "missing or invalid refresh token"}),  # HubSpot
])  # fmt: skip
async def test_a_renewal_refused_in_the_provider_s_own_words_asks_to_reconnect(
    app, cclient, monkeypatch, status, answer  # noqa: F811
):  # fmt: skip
    fake = provider_for(monkeypatch, "github")
    await enable(cclient, "github")
    await connect(cclient, fake, "github", service=True)
    fake.expire()
    monkeypatch.setattr(fake, "token", lambda request: httpx.Response(status, json=answer))
    fake.script = [{"request": {"method": "GET", "url": "https://api.github.com/user"}, "response": {"json": {}}}]
    with as_service(), pytest.raises(oauth.ConnectionRequired, match="connect it again"):
        await connectors.execute("github", "who_am_i", {}, "service")
    assert (await connection(app, "github")).status == "reconnect"


async def test_a_connection_made_at_hubspot_s_old_token_address_renews_at_the_new_one(app, cclient, monkeypatch):  # noqa: F811
    """HubSpot switches /oauth/v1/token off on 2027-02-16; a connection keeps the address it was made with."""
    fake = provider_for(monkeypatch, "hubspot")  # answers at the manifest's present address only
    assert "/v1/" not in builtin()["hubspot"].auth.token_url
    await enable(cclient, "hubspot")
    await connect(cclient, fake, "hubspot", service=True)
    row = await connection(app, "hubspot")
    async with app.state.db.sessionmaker() as s:
        kept = await s.get(OAuthConnection, row.id)
        kept.token_endpoint = "https://api.hubapi.com/oauth/v1/token"
        await s.commit()
    fake.expire()
    m = builtin()["hubspot"]
    test = m.action(m.test)
    fake.script = [{"request": {"method": "GET", "url": m.base_url + test.request.path}, "response": {"json": {}}}]
    with as_service():
        await connectors.execute("hubspot", m.test, {}, "service")
    assert fake.script == [] and (await connection(app, "hubspot")).token_endpoint == m.auth.token_url
