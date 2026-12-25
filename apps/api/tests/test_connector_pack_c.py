"""Connector pack C (COMP-9: Notion, Confluence, Linear, Asana, Stripe, Google Calendar, Twilio) beyond the scripted
conformance cases: what the manifests needed from the executor (GraphQL's errors in a 200 answer, a trigger that
starts at the time of its first poll, items a trigger leaves out, knowledge content held in a JSON answer),
Confluence's site and next-page cursor, and a Confluence space kept in step as a knowledge source."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from connector_kit import ALICE, as_service, cclient, connect, enable, place, provider_for, settings  # noqa: F401 - fixtures
from fake_provider import FakeProvider
from test_knowledge_sync import counts, docs, found, sync

from agentcanvas import connectors
from agentcanvas.connectors import executor
from agentcanvas.connectors.executor import Answer, Calls, ConnectorError, Credential
from agentcanvas.connectors.hooks import confluence
from agentcanvas.connectors.manifest import builtin, parse
from agentcanvas.errors import InvalidInput
from agentcanvas.services import oauth

PACK_C = ("notion", "confluence", "linear", "asana", "stripe", "google_calendar", "twilio")
P = "/v1/projects/prj_default"


def test_the_pack_ships_and_brings_the_catalogue_to_twenty_two_connectors():
    assert set(PACK_C) <= set(builtin())
    assert len(builtin()) >= 22
    triggers = {(cid, t.name) for cid, m in builtin().items() for t in m.triggers}
    assert {("confluence", "new_page"), ("linear", "new_issue"), ("asana", "new_task"), ("stripe", "new_customer"),
            ("stripe", "new_payment"), ("google_calendar", "new_event")} <= triggers  # fmt: skip
    assert builtin()["confluence"].knowledge is not None
    assert builtin()["notion"].scopes() == []  # Notion has no scopes (the conformance suite's one exemption)


# --- what the executor gained -----------------------------------------------------------------------------------------


def _calls(manifest_id: str, params: dict | None = None) -> tuple[Calls, list[httpx.Request], list[httpx.Response]]:
    """Calls for a built-in manifest through a transport answering `answers` in turn."""
    sent: list[httpx.Request] = []
    answers: list[httpx.Response] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return answers.pop(0)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    m = builtin()[manifest_id]
    return Calls(m, params or {}, Credential(m.auth.type, "tok"), client), sent, answers


async def test_a_graphql_error_in_a_200_answer_fails_the_call():
    calls, _, answers = _calls("linear")
    answers.append(httpx.Response(200, json={"data": None, "errors": [{"message": "Argument Validation Error"}]}))
    with pytest.raises(ConnectorError, match="Linear refused the call: Argument Validation Error"):
        await calls.action(builtin()["linear"].action("who_am_i"), {})
    answers.append(httpx.Response(200, json={"data": {"viewer": {"id": "u1"}}, "errors": []}))  # empty: fine
    assert await calls.action(builtin()["linear"].action("who_am_i"), {}) == {"id": "u1"}


async def test_asana_s_first_poll_asks_from_now_and_keeps_now_when_nothing_changed():
    calls, sent, answers = _calls("asana")
    trig = builtin()["asana"].trigger("new_task")
    answers.append(httpx.Response(200, json={"data": []}))
    before = datetime.now(UTC)
    items, cursor = place(await calls.poll(trig, {"project": "1400"}, None, 25))
    assert items == [] and isinstance(cursor, str)
    asked = sent[0].url.params["modified_since"]
    assert asked == cursor  # what was asked is where the next poll starts: nothing in between is missed
    when = datetime.fromisoformat(cursor.replace("Z", "+00:00"))
    assert before - timedelta(seconds=1) <= when <= datetime.now(UTC) + timedelta(seconds=1)
    # the next poll asks from there, and a task made since is an event
    answers.append(httpx.Response(200, json={"data": [{"gid": "9", "created_at": "2999-01-01T00:00:00.000Z"}]}))
    items, cursor2 = place(await calls.poll(trig, {"project": "1400"}, cursor, 25))
    assert sent[1].url.params["modified_since"] == cursor
    assert [i["id"] for i in items] == ["9"] and cursor2 == "2999-01-01T00:00:00.000Z"


async def test_a_trigger_without_start_now_keeps_no_cursor_when_the_app_had_nothing():
    calls, _, answers = _calls("stripe")
    answers.append(httpx.Response(200, json={"data": []}))
    assert place(await calls.poll(builtin()["stripe"].trigger("new_customer"), {}, None, 25)) == ([], None)


async def test_cancelled_calendar_events_are_left_out_but_the_cursor_moves_past_them():
    calls, _, answers = _calls("google_calendar")
    trig = builtin()["google_calendar"].trigger("new_event")
    answers.append(httpx.Response(200, json={"updated": "2026-12-24T11:00:00.000Z", "items": [
        {"id": "gone", "status": "cancelled", "updated": "2026-12-24T11:00:00.000Z"}]}))  # fmt: skip
    items, cursor = place(await calls.poll(trig, {"calendar": "primary"}, "2026-12-24T10:00:00.000Z", 25))
    assert items == [] and cursor == "2026-12-24T11:00:00.000Z"


def test_a_manifest_s_new_fields_are_checked():
    base = json.loads(json.dumps(builtin()["confluence"].model_dump(mode="json", exclude_none=True)))
    base["knowledge"]["fetch"]["kind"] = "bytes"  # a path into JSON gives text, never bytes
    with pytest.raises(InvalidInput, match="content_path"):
        parse(base)
    cal = json.loads(json.dumps(builtin()["google_calendar"].model_dump(mode="json", exclude_none=True)))
    cal["triggers"][0]["exclude"] = {"status; drop": "x"}
    with pytest.raises(InvalidInput, match="exclude"):
        parse(cal)


# --- Confluence -------------------------------------------------------------------------------------------------------

CID = "55667788-aaaa-bbbb-cccc-ddddeeeeffff"
SITES = [
    {"id": "11223344-a1b2-c3d4-e5f6-77889900aabb", "url": "https://acme.atlassian.net", "scopes": ["read:jira-work"]},
    {"id": CID, "url": "https://acme.atlassian.net", "name": "acme", "scopes": ["read:page:confluence"]},
]


async def test_confluence_keeps_the_confluence_site_not_the_jira_one():
    seen = []

    async def call(method, url, **kw):
        seen.append((method, url))
        return Answer(200, httpx.Headers(), b"", SITES)

    ctx = type("Ctx", (), {"params": {}, "call": staticmethod(call)})()
    assert (await confluence.after_connect(ctx))["cloud_id"] == CID
    assert seen == [("GET", "https://api.atlassian.com/oauth/token/accessible-resources")]
    ctx.params = {"site": "other"}
    with pytest.raises(InvalidInput, match=r"cannot reach the Confluence site https://other\.atlassian\.net"):
        await confluence.after_connect(ctx)


def test_confluence_sends_back_only_the_cursor_of_its_next_page_address():
    assert confluence.next_cursor("/wiki/api/v2/spaces/1/pages?cursor=abc%3D&limit=250") == "abc="
    assert confluence.next_cursor("https://evil.example/x?cursor=c1") == "c1"  # the address itself is never called
    assert confluence.next_cursor(None) is None and confluence.next_cursor("/wiki/api/v2/x?limit=1") is None


def test_a_page_links_to_its_own_site_only_when_that_is_an_atlassian_site():
    body = {"results": [{"id": "1", "_links": {"webui": "/spaces/ENG/pages/1"}}], "_links": {}}
    for base, url in (("https://acme.atlassian.net/wiki", "https://acme.atlassian.net/wiki/spaces/ENG/pages/1"),
                      ("https://evil.example/wiki", None), ("javascript:alert(1)//x.atlassian.net", None)):  # fmt: skip
        body["_links"]["base"] = base
        page = confluence.shape("knowledge", "changes", body)["results"][0]
        assert page["url"] == url and page["mime"] == "text/html"
    assert confluence.shape("action", "get_page", {"x": 1}) == {"x": 1}


class FakeConfluence(FakeProvider):
    """Atlassian's sign-in (the fake provider's) and one Confluence space whose pages come two to a page."""

    def __init__(self) -> None:
        super().__init__(builtin()["confluence"])
        self.pages: dict[str, dict] = {}
        self.fetched: list[str] = []
        self.cursors: list[str | None] = []

    def add(self, pid: str, title: str, html: str) -> None:
        self.pages[pid] = {"id": pid, "title": title, "html": html, "version": 1}

    def edit(self, pid: str, html: str) -> None:
        self.pages[pid] |= {"html": html, "version": self.pages[pid]["version"] + 1}

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "api.atlassian.com":
            return super().handle(request)
        self.requests.append(request)
        if not self._authorised(request):
            return httpx.Response(401, json={"message": "Unauthorized"})
        path = request.url.path
        if path == "/oauth/token/accessible-resources":
            return httpx.Response(200, json=SITES)
        wiki = f"/ex/confluence/{CID}/wiki/api/v2"
        if path == f"{wiki}/spaces":
            return httpx.Response(200, json={"results": [{"id": "98306", "key": "ENG", "name": "Engineering"}]})
        if path == f"{wiki}/spaces/98306/pages":
            start = int(request.url.params.get("cursor") or 0)
            self.cursors.append(request.url.params.get("cursor"))
            ids = sorted(self.pages)
            shown = [self.pages[i] for i in ids[start : start + 2]]
            page = [{"id": p["id"], "title": p["title"], "status": "current", "version": {"number": p["version"]},
                     "_links": {"webui": f"/spaces/ENG/pages/{p['id']}"}} for p in shown]  # fmt: skip
            links = {"base": "https://acme.atlassian.net/wiki"}
            if start + 2 < len(ids):
                links["next"] = f"/wiki/api/v2/spaces/98306/pages?cursor={start + 2}&limit=250"
            return httpx.Response(200, json={"results": page, "_links": links})
        m = re.fullmatch(rf"{wiki}/pages/([0-9]+)", path)
        assert m and request.url.params["body-format"] == "storage", request.url
        p = self.pages[m.group(1)]
        self.fetched.append(p["id"])
        body = {"storage": {"representation": "storage", "value": p["html"]}}
        return httpx.Response(200, json={"id": p["id"], "title": p["title"], "body": body})


@pytest.fixture
async def wiki(app, cclient, monkeypatch):  # noqa: F811
    fake = FakeConfluence()
    monkeypatch.setattr(oauth, "client_factory", fake.client)
    monkeypatch.setattr(executor, "client_factory", fake.client)
    await enable(cclient, "confluence")
    await connect(cclient, fake, "confluence", service=True)
    fake.add("101", "Onboarding", "<h1>Onboarding</h1><p>New starters get a laptop on their first day.</p>")
    fake.add("102", "Expenses", "<p>Taxis are reimbursed with a receipt.</p>")
    fake.add("103", "Security", "<p>Laptops lock after five <b>idle</b> minutes.</p>")
    return fake


async def test_a_confluence_space_is_kept_in_step_page_by_page(cclient, wiki):  # noqa: F811
    r = await cclient.get("/v1/connectors/confluence/browse", headers=ALICE)
    assert r.status_code == 200 and r.json() == [{"id": "98306", "name": "Engineering"}], r.text
    r = await cclient.post(f"{P}/knowledge", json={"name": "wiki"}, headers=ALICE)
    kb_id = r.json()["id"]
    source = {"connector": "confluence", "name": "ENG", "config": {"space_id": "98306"}}
    r = await cclient.post(f"/v1/knowledge/{kb_id}/sources", headers=ALICE, json=source)
    assert r.status_code == 201, r.text
    source_id = r.json()["id"]

    done = await sync(cclient, kb_id, source_id)
    assert counts(done) == (3, 0, 0, 0, 0) and done["error"] is None, done
    assert wiki.cursors == [None, "2"]  # only the cursor of Confluence's next-page address went back
    have = await docs(cclient, kb_id)
    assert set(have) == {"Onboarding", "Expenses", "Security"}
    assert have["Security"]["url"] == "https://acme.atlassian.net/wiki/spaces/ENG/pages/103"
    assert await found(cclient, kb_id, "laptop first day") == ["Onboarding"]  # the page's HTML, read as text

    wiki.fetched.clear()
    assert counts(await sync(cclient, kb_id, source_id)) == (0, 0, 0, 3, 0) and wiki.fetched == []
    wiki.edit("102", "<p>Taxis and trains are reimbursed with a receipt.</p>")
    del wiki.pages["103"]
    assert counts(await sync(cclient, kb_id, source_id)) == (0, 1, 1, 1, 0)
    assert wiki.fetched == ["102"] and set(await docs(cclient, kb_id)) == {"Onboarding", "Expenses"}


async def test_a_page_answer_without_its_body_is_an_error_not_an_empty_document(cclient, wiki, monkeypatch):  # noqa: F811
    async def no_body(self, fetch, config, item, max_bytes=None):
        return Answer(200, httpx.Headers({"content-type": "application/json"}), b"{}", {"id": "101"})

    monkeypatch.setattr(Calls, "fetch", no_body)
    with connectors.acting_as("org_default", None), pytest.raises(ConnectorError, match="no content"):
        await connectors.fetch_item("confluence", {"space_id": "98306"}, {"id": "101"})


# --- Twilio and Stripe -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("sid", ["AC0123", "evil.example.com/", "AC0123456789abcdef0123456789abcdef/../x", ""])
async def test_a_twilio_account_sid_must_be_one(cclient, sid):  # noqa: F811
    r = await cclient.put(
        "/v1/org/connectors/twilio", headers=ALICE, json={"enabled": True, "params": {"account_sid": sid}}
    )
    assert r.status_code in (409, 422) and "Account SID" in r.text, r.text


async def test_twilio_signs_with_the_api_key_s_sid_and_secret(cclient, monkeypatch):  # noqa: F811
    params = {"account_sid": "AC0123456789abcdef0123456789abcdef"}
    fake = provider_for(monkeypatch, "twilio", params)
    await enable(cclient, "twilio", params)
    await connect(cclient, fake, "twilio", service=True)
    fake.script = [{"request": {"method": "GET", "url": f"https://api.twilio.com/2010-04-01/Accounts/{params['account_sid']}.json"},
                    "response": {"json": {"sid": params["account_sid"], "status": "active"}}}]  # fmt: skip
    with as_service():
        assert (await connectors.test_connection("twilio", "service"))["ok"]
    sent = fake.requests[-1].headers["authorization"]
    import base64

    assert base64.b64decode(sent.removeprefix("Basic ")).decode() == fake.key and ":" in fake.key


def test_stripe_bodies_are_forms_and_its_writes_cannot_move_money():
    m = builtin()["stripe"]
    assert all(a.request.body_type == "form" for a in m.actions if a.effect == "write")
    paths = {a.request.path for a in m.actions if a.effect == "write"}
    assert paths == {"/customers", "/customers/{{ args.customer }}"}  # no refunds, payouts, charges or transfers
