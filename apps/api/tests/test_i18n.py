"""HELP-12: languages. The server's catalogues agree with each other; English is word for word what it was before
languages existed; an organisation's default language (or the reader's browser, with `auto`) reaches its public
pages, its approval e-mails and links, and its result messages; a person's own choice wins in the web app."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

import pytest
from test_approval_links import smtp  # noqa: F401 - fixture
from test_approvers import APPROVE, _member, _waiting
from test_form_trigger import _form
from test_notifier import Wire, _configure
from test_publish import make_greeter
from test_roles import act_as
from test_runs_v1 import triage_api  # noqa: F401 - fixture
from test_share import publish, share_on
from test_versions import edit_node

from agentcanvas import i18n
from agentcanvas.api.deps import current_user
from agentcanvas.db.models import InterruptTask
from agentcanvas.services import run_hold
from agentcanvas.services.approvers import Approvers
from agentcanvas.services.notifier import Links, Notice
from agentcanvas.services.run_notify import Message, started_by
from agentcanvas.services.share import DEFAULT_AI_NOTICE

WHEN = datetime(2026, 12, 24, 10, 30, tzinfo=UTC)


async def _org_language(api, value: str | None) -> None:
    r = await api.put("/v1/org/settings", json={"limits": {"default_locale": value}})
    assert r.status_code == 200, r.text
    assert r.json()["limits"]["effective"]["default_locale"] == (value or "en")


# ------------------------------------------------------------------------------------------- catalogues ---
def test_every_language_has_englishs_keys_and_placeholders():
    en = i18n.catalogue("en")
    assert en and set(i18n.SUPPORTED) == {"en", "de"}
    for locale in i18n.SUPPORTED:
        own = i18n.catalogue(locale)
        assert set(own) <= set(en), f"{locale} names keys English lacks: {set(own) - set(en)}"
        assert set(own) == set(en), f"{locale} lacks {set(en) - set(own)}"  # the server's are all translated
        for key, text in own.items():
            assert i18n.placeholders(i18n.parse(text)) == i18n.placeholders(i18n.parse(en[key])), (locale, key)


def test_the_message_format():
    assert i18n.parse("Hi {name}") == ["Hi ", ("arg", "name")]
    msg = "{n, plural, =0 {none} one {# field} other {# fields}} left"
    assert [i18n._render(i18n.parse(msg), {"n": n}, "en") for n in (0, 1, 3)] == [
        "none left", "1 field left", "3 fields left"
    ]  # fmt: skip
    pick = "{kind, select, input {Question} other {Approval {who}}}"
    assert i18n._render(i18n.parse(pick), {"kind": "input"}, "en") == "Question"
    assert i18n._render(i18n.parse(pick), {"kind": "x", "who": "Ada"}, "en") == "Approval Ada"
    assert i18n._render(i18n.parse("{missing}"), {}, "en") == "{missing}"  # shown, never a crash
    for bad in ("a } b", "{", "{n, plural, one {x}}", "{n, ordinal, other {x}}", "{1x}"):
        with pytest.raises(i18n.MessageError):
            i18n.parse(bad)
    assert i18n.t("no.such.key", "de") == "no.such.key"


def test_which_language():
    assert i18n.supported("de-CH") == "de" and i18n.supported("fr") is None and i18n.supported(None) is None
    assert i18n.negotiate("fr-CH, fr;q=0.9, de;q=0.8, en;q=0.7") == "de"
    assert i18n.negotiate("en;q=0.2, de;q=0.9") == "de"  # by q-value, not order
    assert i18n.negotiate("de;q=0, en") == "en" and i18n.negotiate("fr, *") is None and i18n.negotiate(None) is None
    assert i18n.resolve("de") == "de" and i18n.resolve("auto", "de-AT") == "de"
    assert i18n.resolve("auto") == "en" and i18n.resolve("auto", "fr") == "en"  # an e-mail has no browser
    assert i18n.resolve("xx") == "en" and i18n.resolve(None) == "en"
    assert i18n.when(WHEN) == "2026-12-24 10:30 UTC" and i18n.when(WHEN, "de") == "24.12.2026 10:30 UTC"


# ---------------------------------------------------------------------------- English word for word ---
def _notice(**kw) -> Notice:
    base = dict(
        interrupt_id="int_1", event="waiting", kind="approval", org_id="org", project_id="prj", project_name="Ops",
        workflow_id="wf", workflow_name="Refunds", step="Check it", thread_id="th", run_id="run",
        deciders="the reviewer role", created_at=WHEN, expires_at=WHEN, link="https://ac.example.com/inbox?item=int_1",
    )  # fmt: skip
    return Notice(**{**base, **kw})


def test_english_notifications_say_what_they_always_said():
    n = _notice(event="reminder", kind="input")
    assert n.subject == "Question still waiting: Refunds, Check it"
    links = Links("https://a/approve#x", "https://a/approve#y", WHEN, personal=True)
    assert _notice().body(links) == (
        'Refunds (project Ops) is waiting for a decision at the step "Check it".\n'
        "Who may decide: the reviewer role.\n"
        "It expires on 2026-12-24 10:30 UTC unless someone decides it.\n"
        "Approve: https://a/approve#x\nDeny: https://a/approve#y\n"
        "Each opens a page that asks you to confirm. It decides once, in your name and without a sign-in, for whoever "
        "holds this message, until 2026-12-24 10:30 UTC: do not forward it.\n"
        "Open it in the Inbox: https://ac.example.com/inbox?item=int_1\n"
    )
    esc = _notice(event="escalated", expires_at=None, escalates_at=WHEN, escalate_to="admin")
    assert esc.subject == "Approval escalated: Refunds, Check it"
    assert "Nobody decided it in time, so it was escalated.\n" in esc.text
    assert "If nobody decides it by 2026-12-24 10:30 UTC, it goes to the admin role." in esc.text
    assert Approvers(roles=["reviewer", "admin"]).summary() == "reviewer, admin roles"
    assert Approvers(groups=["Finance"], people=["a@x.com"]).summary() == "group Finance; a@x.com"
    assert Approvers().summary() == "anyone who answers the Inbox"

    m = Message(event="failure", workflow_id="wf", workflow_name="Refunds", project_name="Ops", link="https://l",
                started_by=started_by(None, "cron", None), error="boom", fix="Retry.", streak=3)  # fmt: skip
    assert m.subject == "Failed: Refunds"
    assert m.text() == (
        "Refunds (its schedule) failed — 3 times in a row.\n\nWhat happened: boom\nHow to fix it: Retry.\n"
        "Open it in AgentCanvas: https://l\n"
    )
    ok = Message(event="success", workflow_id="wf", workflow_name="Refunds", project_name="Ops", link="https://l",
                 started_by=started_by("event", None, None), fields=[("answer", "42")], hidden=["secret"])  # fmt: skip
    assert ok.text() == (
        "Refunds (an event) finished.\n\nanswer:\n42\n\nNot included (kept private): secret.\n"
        "Open it in AgentCanvas: https://l\n"
    )
    assert started_by(None, None, "prod") == "the published prod version"
    assert ok.teams()["attachments"][0]["content"]["actions"][0]["title"] == "Open in AgentCanvas"


def test_a_message_queued_before_languages_is_sent_in_english():
    old = {"event": "recovery", "workflow_id": "wf", "workflow_name": "Refunds", "project_name": "", "link": "x"}
    m = Message.load(json.dumps(old).encode())
    assert m.locale == "en" and m.lead() == "Refunds is working again: this run succeeded after earlier failures."


def test_german_notifications():
    n = _notice(locale="de", event="reminder", deciders=Approvers(roles=["reviewer"]).summary(None, "de"))
    assert n.subject == "Genehmigung wartet noch: Refunds, Check it"
    assert n.text.splitlines() == [
        "Zur Erinnerung: Darüber hat noch niemand entschieden.",
        "Refunds (Projekt Ops) wartet beim Schritt „Check it“ auf eine Entscheidung.",
        "Wer entscheiden darf: Rolle reviewer.",
        "Es läuft am 24.12.2026 10:30 UTC ab, wenn niemand entscheidet.",
        "Im Posteingang öffnen: https://ac.example.com/inbox?item=int_1",
    ]
    m = Message(event="could_not_start", workflow_id="wf", workflow_name="Bericht", project_name="", link="https://l",
                started_by=started_by("trigger", "cron", None, "de"), error="cap", streak=1, locale="de")  # fmt: skip
    assert m.subject == "Konnte nicht starten: Bericht"
    assert m.text().startswith("Bericht (Zeitplan) konnte keinen Lauf starten.\n\nWas passiert ist: cap\n")
    assert "<https://l|In AgentCanvas öffnen>" in json.dumps(m.slack(), ensure_ascii=False)


# ------------------------------------------------------------------------------------ the API, end to end ---
async def test_the_organisations_language_reaches_its_public_pages_and_the_web_app(app, api_client):
    api = api_client
    _, dep, _ = await publish(api)
    token = (await share_on(api, dep))["token"]
    wf = await make_greeter(api)
    form = (await _form(api, wf, fields=["who"]))["secret"]
    built = (await _form(api, wf, fields=["who"], submit_label="Greet me"))["secret"]

    info = (await api.get(f"/v1/share/{token}")).json()
    assert info["locale"] == "en" and info["ai_notice"] == DEFAULT_AI_NOTICE
    assert (await api.get(f"/v1/forms/{form}")).json()["submit_label"] == "Send"
    me = (await api.get("/v1/me")).json()
    assert me["locale"] == "en" and me["preferences"]["locale"] is None

    await _org_language(api, "de")
    info = (await api.get(f"/v1/share/{token}")).json()
    assert info["locale"] == "de" and info["ai_notice"].startswith("Sie chatten mit einem KI-Assistenten")
    page = (await api.get(f"/v1/forms/{form}")).json()
    assert (page["locale"], page["submit_label"]) == ("de", "Senden")
    assert (await api.get(f"/v1/forms/{built}")).json()["submit_label"] == "Greet me"  # the builder's own words stay
    sent = await api.post(f"/v1/forms/{form}", json={"values": {"who": "Ada"}})
    assert sent.json() == {"message": "Vielen Dank. Wir haben Ihre Antworten erhalten."}
    assert (await api.get("/v1/me")).json()["locale"] == "de"

    # a person's own choice wins over the organisation's
    r = await api.put("/v1/me/preferences", json={"locale": "en"})
    assert r.status_code == 200 and r.json()["locale"] == "en"
    assert (await api.get("/v1/me")).json()["locale"] == "en"
    assert (await api.put("/v1/me/preferences", json={"locale": "fr"})).status_code == 422  # only what it speaks

    # auto: the visitor's browser decides, English when the app does not speak it
    await _org_language(api, "auto")
    for header, want in (("de-DE,de;q=0.9", "de"), ("fr-FR, en;q=0.5", "en"), (None, "en")):
        headers = {"Accept-Language": header} if header else {}
        assert (await api.get(f"/v1/share/{token}", headers=headers)).json()["locale"] == want, header
    assert (await api.put("/v1/org/settings", json={"limits": {"default_locale": "fr"}})).status_code == 422
    await _org_language(api, None)  # back to the server's
    assert (await api.get(f"/v1/share/{token}", headers={"Accept-Language": "de"})).json()["locale"] == "en"


async def test_an_organisation_in_german_gets_german_approval_mail_and_link_pages(app, triage_api, smtp):  # noqa: F811
    api = triage_api
    await _org_language(api, "de")
    await _configure(api, email=True, actions=True)
    await _member(app, "usr_lee", "lee@example.com", "reviewer")
    await edit_node(api, api.wf_id, "n_ag", approvers={"people": ["lee@example.com"]})
    item = await _waiting(api, api.wf_id, "th_de")
    wire = Wire(app.state.notifier)
    await app.state.notifier.tick(datetime.now(UTC))
    [(to, subject, text)] = wire.mails
    assert to == ["lee@example.com"] and subject.startswith("Genehmigung wartet: Support triage")
    assert "wartet beim Schritt" in text and "Wer entscheiden darf: lee@example.com." in text
    approve = dict(re.findall(r"(Genehmigen|Ablehnen): \S+/approve#(\S+)", text))["Genehmigen"]
    assert "ohne Anmeldung, für jeden, der diese Nachricht hat" in text

    info = (await api.post("/v1/approval-links/inspect", json={"token": approve})).json()
    assert info["locale"] == "de" and info["interrupt_id"] == item["id"] and info["sign_in"] is False
    # the reader's browser does not matter unless the organisation says auto
    again = await api.post("/v1/approval-links/inspect", json={"token": approve}, headers={"Accept-Language": "en"})
    assert again.json()["locale"] == "de"


def test_a_sentence_that_knows_its_message_is_told_in_another_language():
    """What finds out what is wrong rarely knows who reads it: `said` is the English text everywhere, and `tell`
    says it in the reader's language, the messages inside it too (P1, P6)."""
    why = i18n.said("draftRule.and", a=i18n.said("draftRule.noNew"), b=i18n.said("draftRule.gate", environment="prod"))
    assert why == "your organisation lets no new trigger run a draft; prod has a release gate in this project"
    assert i18n.tell(why, "en") == why and i18n.tell("plain", "de") == "plain"
    german = i18n.tell(why, "de")
    assert "keinen neuen Auslöser" in german and "Freigabeprüfung" in german and "release" not in german
    big = i18n.capital(i18n.said("draftRule.noNew"))
    assert big.startswith("Your organisation") and i18n.tell(big, "de").startswith("Ihre Organisation")


async def test_a_refusal_speaks_the_language_of_the_page_that_asked(api_client):
    """The web app names its language; every other client gets the English text it always got (P6)."""
    wf = (await api_client.post("/v1/projects/prj_default/workflows", json={"name": "w"})).json()["id"]

    async def refused(**headers: str) -> dict:
        r = await api_client.post(f"/v1/workflows/{wf}/go-live/trigger/fix", headers=headers)
        assert r.status_code == 422, r.text
        return r.json()

    assert (await refused())["detail"] == "its triggers are on already"
    assert (await refused(**{"accept-language": "de"}))["detail"] == "its triggers are on already"  # a script's
    german = await refused(**{"x-agentcanvas-locale": "de"})
    assert german["detail"] == "die Auslöser sind bereits eingeschaltet"
    assert german["type"] == "https://agentcanvas.dev/errors/invalid"  # what a client goes by stays


async def test_a_refusal_a_business_page_shows_speaks_its_readers_language(app, api_client):
    """P6: a refused decision, role or wizard answer stood in English inside a German sentence. The web app says which
    language it shows; a script, which says nothing, keeps getting English."""
    german = {i18n.READER: "de"}
    wf = await make_greeter(api_client)

    async def both(method: str, path: str, **kw) -> tuple[str, str]:
        asked = [await api_client.request(method, path, headers=h, **kw) for h in ({}, german)]
        assert asked[0].status_code == asked[1].status_code >= 400, asked[0].text
        return asked[0].json()["detail"], asked[1].json()["detail"]

    en, de = await both("POST", f"/v1/workflows/{wf}/go-live/model/fix")
    assert en == "the check 'model' has no one-click fix" and "nicht mit einem Klick" in de
    en, de = await both("POST", "/v1/projects/prj_default/recipes/support_inbox/apply", json={"answers": {"x": 1}})
    assert "no such question" in en.lower()
    act_as(app, "viewer")
    try:
        en, de = await both("POST", f"/v1/workflows/{wf}/publish", json={})
        assert en.startswith("your role 'viewer'") and de.startswith("Ihre Rolle „viewer“")
        en, de = await both("POST", "/v1/waiting/int_nothing/decision", json={"value": True})
        assert en.startswith("this is not waiting for you") and de.startswith("das wartet nicht")
    finally:
        app.dependency_overrides.pop(current_user, None)


async def test_a_refused_decision_speaks_the_readers_language(app, triage_api):  # noqa: F811
    german = {i18n.READER: "de"}
    await edit_node(triage_api, triage_api.wf_id, "n_ag", approvers={"people": ["lee@example.com"]})
    item = await _waiting(triage_api, triage_api.wf_id, "th_de")
    path = f"/v1/inbox/{item['id']}/decision"
    r = await triage_api.post(path, json=APPROVE, headers=german)
    assert r.status_code == 403 and r.json()["detail"] == "über diesen Schritt entscheiden nur: lee@example.com"
    r = await triage_api.post(
        f"/v1/workflows/{triage_api.wf_id}/inbox/decisions", headers=german,
        json={"interrupt_ids": [item["id"], "int_gone"], "decision": "approve"},
    )  # fmt: skip
    assert [x["error"] for x in r.json()["results"]] == [
        "über diesen Schritt entscheiden nur: lee@example.com", "dieser Punkt wurde in diesem Workflow nicht gefunden",
    ]  # fmt: skip
    async with app.state.db.sessionmaker() as s:
        (await s.get(InterruptTask, item["id"])).status = "expired"
        await s.commit()
    assert (await triage_api.post(path, json=APPROVE)).json()[
        "detail"
    ] == f"inbox item '{item['id']}' is already expired"
    assert "ist abgelaufen" in (await triage_api.post(path, json=APPROVE, headers=german)).json()["detail"]


def test_a_hold_is_told_in_the_readers_language():
    held = run_hold.message(run_hold.Hold("h", "workflow", "wf_1", "checking a bill", None))
    assert held == ("New runs of this workflow are held until an admin releases them (Settings > Organisation > "
                    "Stop all runs): checking a bill")  # fmt: skip
    assert i18n.tell(held, "de").startswith("Neue Läufe dieses Workflows sind angehalten, bis eine Person")
