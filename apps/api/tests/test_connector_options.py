"""Choosing what is inside an app instead of typing its id (FIX-10): every field of a connector that takes an id has a
picker, or a stated reason why it is typed; each picker asks the app for its list with the caller's own connection
(scripted in tests/connectors/pickers.json), and gives back names and ids only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from connector_kit import (  # noqa: F401 - fixtures
    ALICE,
    BOB,
    cclient,
    connect,
    enable,
    provider_for,
    settings,
)
from test_connector_conformance import fixture

from agentcanvas.api.v1 import connector_options
from agentcanvas.connectors import check, executor
from agentcanvas.connectors.check import id_like, review
from agentcanvas.connectors.manifest import builtin, parse
from agentcanvas.errors import InvalidInput

CASES: dict[str, list[dict[str, Any]]] = json.loads((Path(__file__).parent / "connectors" / "pickers.json").read_text())
CHANNELS = "https://slack.com/api/conversations.list"
CHANNEL_QUERY = {"limit": 200, "types": "public_channel", "exclude_archived": "true"}


def body_of(case: dict[str, Any]) -> dict[str, Any]:
    return {k: case[k] for k in ("field", "values", "search", "folder") if k in case}


# ------------------------------------------------------------------------------------------------- the manifests ----


@pytest.mark.parametrize("cid", sorted(builtin()))
def test_every_field_that_takes_an_id_has_a_picker_or_a_stated_reason(cid):
    m = builtin()[cid]
    missing = [
        f"{a.name}.{name}"
        for a in [*m.actions, *m.triggers]
        for name, schema in (a.input_schema.get("properties") or {}).items()
        if id_like(name, schema) and name not in m.picking(a)
    ]
    assert not missing, f"{cid}: no picker and no reason: {missing}"
    assert all(len(why) > 15 for why in m.typed.values()), "say why in words"
    assert review(m) == []


def test_the_review_asks_for_a_picker():
    m = builtin()["slack"].model_dump(mode="json", exclude_none=True)
    m["options_from"].pop("channel")
    assert any("post_message: 'channel' takes the id" in p for p in review(parse(m)))
    for name, schema in [("folder_id", {}), ("sid", {}), ("project", {}), ("x", {"description": "a label id"})]:
        assert id_like(name, schema), name
    for name, schema in [("text", {}), ("video", {}), ("status", {"enum": ["new"]}), ("public", {"type": "boolean"})]:
        assert not id_like(name, schema), name


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (lambda m: m["pickers"]["channel"].update(action="post_message"), "not a read action or list"),
        (lambda m: m["pickers"]["channel"].update(search="words"), "takes no words"),
        (lambda m: m["options_from"].update(chanel="channel"), "is not a field"),
        (lambda m: m["options_from"].update(text="nothing"), "which is not there"),
        (lambda m: m["pickers"]["channel"].update(address="no group"), "address has a group"),
    ],
)
def test_a_picker_that_cannot_work_is_refused_with_its_manifest(change, says):
    m = builtin()["slack"].model_dump(mode="json", exclude_none=True)
    change(m)
    with pytest.raises(InvalidInput, match=says):
        parse(m)


def test_lists_are_not_offered_to_agents():
    """An agent given every action of an app keeps the tools it had: what only fills a picker is not one."""
    from agentcanvas.connectors import blocks

    specs = {s.action for s in blocks.tool_specs("mail", {"connector": "gmail"})}
    assert "list_labels" not in specs and "search_emails" in specs


# ------------------------------------------------------------------------------------------------- every picker ----


def test_every_picker_has_a_scripted_case():
    for cid, m in builtin().items():
        used = {m.options_from.get(f"{c['action']}.{c['field']}") or m.options_from.get(c["field"])
                for c in CASES.get(cid, [])}  # fmt: skip
        assert used == set(m.pickers), cid


def test_a_list_sends_the_headers_every_action_sends():
    """Notion refuses a call without its version: every one of its pickers failed."""
    m = builtin()["notion"].model_dump(mode="json", exclude_none=True)
    m["lists"][0]["request"].pop("headers")
    assert review(parse(m)) == [f"{m['lists'][0]['name']} does not send Notion-Version, which every action sends"]


@pytest.mark.parametrize("cid", sorted(CASES))
async def test_each_picker_lists_names_and_ids(cclient, monkeypatch, cid):  # noqa: F811
    f = fixture(cid)
    fake = provider_for(monkeypatch, cid, f.get("params"))
    await enable(cclient, cid, f.get("params"))
    fake.script = list(f.get("connect", []))
    await connect(cclient, fake, cid, headers=BOB)
    for case in CASES[cid]:
        want = dict(case["request"])
        if case["field"] == "event_id":  # asked from now on
            want.pop("query")
        fake.script = [{"request": want, "response": {"json": case["answer"]}}]
        r = await cclient.post(f"/v1/connectors/{cid}/options/{case['action']}", json=body_of(case), headers=BOB)
        out = r.json()
        assert r.status_code == 200 and out["problem"] is None and fake.script == [], (case["field"], r.text)
        assert out["account"] == "you" and out["needs"] == []
        assert len(out["options"]) == len(case["options"]), out
        for got, expected in zip(out["options"], case["options"], strict=True):
            assert {k: got[k] for k in expected} == expected
            assert set(got) == {"id", "label", "detail", "folder", "pickable", "sets"}  # nothing else of the item


# ------------------------------------------------------------------------------------------- paging and searching ----


@pytest.fixture
async def slack(cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    await connect(cclient, fake, "slack", headers=BOB)
    return fake


def page(names: list[str], nxt: str = "", cursor: str | None = None) -> dict[str, Any]:
    query = CHANNEL_QUERY | ({"cursor": cursor} if cursor else {})
    return {"request": {"method": "GET", "url": CHANNELS, "query": query},
            "response": {"json": {"ok": True, "channels": [{"id": f"C{n}", "name": n} for n in names],
                                  "response_metadata": {"next_cursor": nxt}}}}  # fmt: skip


async def ask(c, headers=BOB, action: str = "post_message", **body: Any) -> Any:
    return await c.post(f"/v1/connectors/slack/options/{action}", json={"field": "channel", **body}, headers=headers)


async def test_the_next_page_is_asked_for_with_a_sealed_cursor(cclient, slack):  # noqa: F811
    slack.script = [page(["general"], "page-two"), page(["sales"], cursor="page-two")]
    one = (await ask(cclient)).json()
    assert [o["label"] for o in one["options"]] == ["general"] and "page-two" not in one["cursor"]
    two = (await ask(cclient, cursor=one["cursor"])).json()
    assert [o["id"] for o in two["options"]] == ["Csales"] and two["cursor"] is None
    # it continues that list only: not another field's, another person's or one somebody wrote
    assert (await ask(cclient, cursor="p3")).status_code == 422
    assert (await ask(cclient, cursor=one["cursor"], action="read_messages")).status_code == 422
    await connect(cclient, slack, "slack")
    assert (await ask(cclient, ALICE, cursor=one["cursor"])).status_code == 422
    assert slack.script == []


async def test_words_are_looked_for_in_a_few_pages_when_the_app_cannot_search(cclient, slack):  # noqa: F811
    slack.script = [page(["general"], "p2"), page(["Support-EU"], "p3", "p2"), page([], cursor="p3")]
    out = (await ask(cclient, search="  support ")).json()
    assert [o["label"] for o in out["options"]] == ["Support-EU"] and slack.script == []
    slack.script = [page([f"a{i}"], f"p{i + 2}", f"p{i + 1}" if i else None) for i in range(5)]  # it stops looking
    out = (await ask(cclient, search="zzz")).json()
    assert out["options"] == [] and out["cursor"] and slack.script == []


async def test_microsoft_s_next_page_address_is_followed_on_its_own_host_only(cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "outlook", {"tenant": "contoso.com"})
    await enable(cclient, "outlook", {"tenant": "contoso.com"})
    await connect(cclient, fake, "outlook", headers=BOB)
    first = {"method": "GET", "url": "https://graph.microsoft.com/v1.0/me/mailFolders"}
    for host, ok in (("graph.microsoft.com", True), ("graph.microsoft.com.evil.example", False)):
        link = f"https://{host}/v1.0/me/mailFolders?$skip=100"
        fake.script = [
            {"request": first, "response": {"json": {"value": [], "@odata.nextLink": link}}},
            {"request": {**first, "query": {"$skip": 100}}, "response": {"json": {"value": []}}},
        ]
        url = "/v1/connectors/outlook/options/new_email"
        one = (await cclient.post(url, json={"field": "folder"}, headers=BOB)).json()
        two = await cclient.post(url, json={"field": "folder", "cursor": one["cursor"]}, headers=BOB)
        assert (two.status_code == 200) is ok and len(fake.script) == (0 if ok else 1), two.text
    assert all(q.url.host == "graph.microsoft.com" or "login" in q.url.host for q in fake.requests)


# ------------------------------------------------------------------------------------ what a field needs first ----


async def test_what_a_list_needs_first_is_asked_for_also_when_the_action_has_no_such_field(
    cclient, monkeypatch  # noqa: F811
):  # fmt: skip
    f = fixture("asana")
    fake = provider_for(monkeypatch, "asana", f.get("params"))
    await enable(cclient, "asana", f.get("params"))
    await connect(cclient, fake, "asana", headers=BOB)
    url = "/v1/connectors/asana/options/add_comment"

    async def needs(field: str, values: dict[str, Any]) -> list[str]:
        r = await cclient.post(url, json={"field": field, "values": values}, headers=BOB)
        assert r.status_code == 200, r.text
        return [n["field"] for n in r.json()["needs"]]

    assert await needs("task", {}) == ["project"]
    assert await needs("task", {"project": "{{ state.project }}"}) == ["project"]  # known only in a run
    assert await needs("project", {}) == ["workspace"]  # add_comment has neither field
    r = await cclient.post(url, json={"field": "assignee"}, headers=BOB)  # nor does anything here need this one
    assert r.status_code == 422 and "type it" in r.json()["detail"]
    r = await cclient.post(url, json={"field": "text"}, headers=BOB)
    assert r.status_code == 422 and "no list to choose from" in r.json()["detail"]
    r = await cclient.post("/v1/connectors/asana/options/nope", json={"field": "task"}, headers=BOB)
    assert r.status_code == 404
    assert [q for q in fake.requests if "/api/1.0/" in str(q.url)] == []


async def test_a_value_cannot_reach_another_address(cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "airtable")
    await enable(cclient, "airtable")
    await connect(cclient, fake, "airtable", headers=BOB)
    r = await cclient.post(
        "/v1/connectors/airtable/options/create_record",
        json={"field": "table", "values": {"base_id": "../../v0/meta/whoami?x="}}, headers=BOB,
    )  # fmt: skip
    assert r.status_code == 422 and fake.script == [] and "whoami" not in str([q.url for q in fake.requests])


# ---------------------------------------------------------------------------------- whose account, and when ----


async def test_a_builder_chooses_with_their_own_account_and_an_admin_with_the_steps(cclient, slack):  # noqa: F811
    slack.script = [page(["mine"])]
    out = (await ask(cclient, identity="service")).json()
    assert out["account"] == "you" and out["options"][0]["label"] == "mine"
    slack.script = []
    out = (await ask(cclient, ALICE, identity="auto")).json()  # an admin, connected nowhere yet
    assert out["account"] == "you" and out["problem"]["kind"] == "connect" and out["options"] == []
    await connect(cclient, slack, "slack", service=True)
    slack.script = [page(["everyone"]), page(["everyone"])]
    for identity in ("auto", "service"):
        out = (await ask(cclient, ALICE, identity=identity)).json()
        assert out["account"] == "service" and out["options"][0]["label"] == "everyone"
    tokens = [q.headers["authorization"] for q in slack.requests if q.url.path.endswith("conversations.list")]
    assert len(set(tokens)) == 2 and not any(t.removeprefix("Bearer ") in json.dumps(out) for t in tokens)


async def test_problems_are_said_in_words_and_typing_stays_possible(cclient, monkeypatch):  # noqa: F811
    r = await ask(cclient)
    assert r.status_code == 200 and r.json()["problem"]["kind"] == "off"
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    assert (await ask(cclient)).json()["problem"]["kind"] == "connect"
    await connect(cclient, fake, "slack", headers=BOB)
    fake.script = [{"request": {"url": CHANNELS}, "response": {"status": 403, "json": {"message": "missing scope"}}}]
    out = (await ask(cclient)).json()
    assert out["problem"]["kind"] == "refused" and "missing scope" in out["problem"]["detail"]


async def test_a_reviewer_may_not_and_a_builder_not_without_end(cclient, slack, monkeypatch):  # noqa: F811
    r = await cclient.put("/v1/org/members", json={"email": "bob@example.com", "role": "reviewer"}, headers=ALICE)
    assert r.status_code == 200 and (await ask(cclient)).status_code == 403
    await cclient.put("/v1/org/members", json={"email": "bob@example.com", "role": "builder"}, headers=ALICE)
    monkeypatch.setattr(connector_options, "LISTS_PER_MINUTE", 2)
    slack.script = [page(["general"]), page(["general"])]
    codes = [(await ask(cclient)).status_code for _ in range(3)]
    assert codes == [200, 200, 429] and slack.script == []


def test_the_lists_go_through_the_connectors_own_client():
    """The one client the executor makes: pinned addresses, no metadata addresses, no redirects."""
    from agentcanvas.connectors import options

    assert options.opened is executor.opened and check.review(builtin()["twilio"]) == []


async def test_a_form_learns_which_fields_have_a_picker(cclient):  # noqa: F811
    d = (await cclient.get("/v1/connectors/slack", headers=BOB)).json()
    post = next(a for a in d["action_details"] if a["name"] == "post_message")
    assert post["picking"]["channel"]["title"] == "a channel" and "typed" in post["picking"]["thread_ts"]
    assert "text" not in post["picking"]
    t = (await cclient.get("/v1/connectors/github/triggers/new_issue/sample", headers=BOB)).json()
    assert t["picking"]["repo"]["sets"] == ["owner"]
