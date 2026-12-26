"""HELP-8 outcome wizards: a few plain questions make a workflow that does the job, with its trigger (switched off),
its alert and result rules and a saved test, all of it or nothing; the workflow validates clean and its sample runs
with demo models (no model server is ever called)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from sqlalchemy import func, select
from test_templates import demo_resources

from agentcanvas import i18n
from agentcanvas.db.models import RunNotifyRule, TestCase, Trigger, WorkflowRow
from agentcanvas.errors import InvalidInput
from agentcanvas.services import recipes, tables
from agentcanvas.services.testcases import TestCaseService
from agentcanvas.services.workflows import list_templates

P = "/v1/projects/prj_default"
CONN = f"{P}/action-connections"
MAILBOX = {"name": "Support mailbox", "kind": "imap", "config": {"host": "imap.example.com", "username": "me"},
           "secret": {"password": "pw"}}  # fmt: skip
SMTP = {"name": "Support mail", "kind": "smtp", "config": {"host": "smtp.example.com", "port": 587,
        "username": "support", "from": "support@example.com"}, "secret": {"password": "pw"}}  # fmt: skip
SLACK = {"name": "Team channel", "kind": "slack_webhook", "secret": {"url": "https://hooks.slack.com/services/T0/B0/x"}}
KEYS = ["support_inbox", "docs_answers", "morning_report", "approve_requests", "form_submissions", "folder_digest",
        "ticket_drafts"]  # fmt: skip
SPECIAL = {"channel_id": "19:a@thread.tacv2", "worksheet": "Sheet1"}
OUTSIDE_TEXT = ("email", "form", "webhook", "app")  # triggers that take text from outside


@pytest.fixture
def smtp_server(app):
    """A server with a mail server set up (nothing is sent: rules are only made)."""
    app.state.settings = app.state.settings.model_copy(update={"smtp_host": "smtp.test", "smtp_from": "ac@test"})


async def _connections(api) -> dict[str, str]:
    out = {}
    for body in (MAILBOX, SMTP, SLACK):
        r = await api.post(CONN, json=body)
        assert r.status_code == 201, r.text
        out[body["kind"]] = r.json()["id"]
    return out


async def _answers(app, api, key: str) -> dict:
    conns = await _connections(api)
    if key == "support_inbox":
        return {"mailbox": conns["imap"], "send_from": conns["smtp"], "sign_off": "Acme support",
                "alert_to": "ops@example.com"}  # fmt: skip
    if key == "docs_answers":
        assert (await api.post(f"{P}/knowledge", json={"sample": "handbook"})).status_code == 201
        return {"knowledge_base": "handbook", "where": "slack", "alert_to": ["ops@example.com"]}
    if key == "morning_report":
        table = {"name": "Sales", "columns": ["Day", "Orders"]}
        assert (await api.post(f"{P}/tables", json=table)).status_code == 201
        async with app.state.db.sessionmaker() as s:
            for day, orders in (("2027-01-03", 290), ("2027-01-04", 312)):
                row = {"Day": day, "Orders": str(orders)}
                await tables.add_row(s, "prj_default", "Sales", row, run_id=None, step=None)
        return {"source": "table", "table": "Sales", "time": "07:30", "timezone": "Europe/Berlin",
                "post_to": conns["slack_webhook"]}  # fmt: skip
    if key == "approve_requests":
        return {"approvers": "boss@example.com", "send_from": conns["smtp"], "rules": "Up to 100 EUR is fine."}
    if key == "folder_digest":
        return {"folder": "1AbCdEf", "slack_channel": {"channel": "C1", "label": "general"}}
    if key == "ticket_drafts":
        return {"sign_off": "Acme support"}
    return {"results_to": "sales@example.com", "alert_to": "ops@example.com"}


def _ways(r: recipes.Recipe) -> list[dict]:
    """Every combination of a wizard's choices, the questions each leaves out not multiplied."""
    out: list[dict] = [{}]
    for q in r.questions:
        if q.kind == "choice":
            out = [{**way, q.id: o.value} if recipes._asked(q.when, way) else way for way in out for o in q.options]
    return [dict(way) for way in {tuple(sorted(w.items())) for w in out}]


def test_every_recipe_loads_and_asks_plain_questions():
    assert list(recipes.all_recipes()) == KEYS and recipes.validate_all() == []
    for r in recipes.all_recipes().values():
        for way in _ways(r):
            assert 3 <= len([q for q in r.questions if recipes._asked(q.when, way)]) <= recipes.MAX_ASKED, (r.key, way)
        words = " ".join([r.title, r.outcome, *r.notes, *(f"{q.label} {q.help}" for q in r.questions)])
        for jargon in ("JSON", "Jinja", "{{", "state.", "state channel", "cron", "IR ", "regex"):
            assert jargon not in words, (r.key, jargon)


@pytest.mark.parametrize("key", KEYS)
def test_a_recipe_takes_outside_text_only_behind_an_injection_check(key):
    """A workflow that reads e-mail, a form, a webhook or people's questions checks for prompt injection first."""
    r = recipes.recipe(key)
    answers = {q.id: (q.default if q.kind != "connection" else {"id": "acn_1", "name": "Conn", "kind": "smtp"})
               for q in r.questions}  # fmt: skip
    answers = {k: v for k, v in answers.items() if v is not None}
    if r.question("knowledge_base"):
        answers["knowledge_base"] = "handbook"
    if r.question("time"):
        answers["time"] = {"hour": 8, "minute": 0, "text": "08:00"}
    doc = recipes.build(r, answers, list_templates_doc(r))
    outside = any(t.kind in OUTSIDE_TEXT for t in r.triggers) or r.share is not None
    first = [e["target"]["node"] for e in doc["edges"] if e["source"]["node"] == "START"]
    types = {n["id"]: n["type"] for n in doc["nodes"]}
    assert not outside or [types[n] for n in first] == ["guard.injection"], (key, first)


def _filled(r: recipes.Recipe, way: dict) -> dict:
    """Answers for every question asked when these choices are made, checked as the API checks them."""
    connections = [{"id": f"acn_{k}", "name": k, "kind": k} for k in ("imap", "smtp", "webhook")]
    project = recipes.Project(connections=connections, knowledge_bases=["handbook"], tables=["Sales"])
    given = dict(way)
    for q in r.questions:
        if q.kind == "connection":
            given[q.id] = next(c["id"] for c in project.connections if c["kind"] in q.connection_kinds)
        elif q.kind == "knowledge_base":
            given[q.id] = "handbook"
        elif q.kind == "item":
            given[q.id] = {f: SPECIAL.get(f, "8b081ef6-4792-4def-b2c9-c363a1bf41d5")
                           for f in recipes.item_fields(q)}  # fmt: skip
        elif q.kind == "table":
            given[q.id] = "Sales"
        elif q.kind == "example":
            given[q.id] = "AB-1234"
    return recipes.check_answers(r, given, project)


@pytest.mark.parametrize("key", KEYS)
def test_every_combination_of_choices_makes_a_valid_workflow_that_checks_outside_text_first(key):
    """Whatever is chosen: no errors, nothing an AI wrote goes out unread (W130), and what comes from outside passes
    the injection check before a model reads it, also when the mailbox is read in the workflow itself."""
    from agentcanvas.ir.models import Workflow
    from agentcanvas.validation import validate

    r = recipes.recipe(key)
    for way in _ways(r):
        answers = _filled(r, way)
        doc = recipes.build(r, answers, list_templates_doc(r))
        wf = Workflow.model_validate({"id": "wf_x", "name": "x", **doc})
        bad = [d for d in validate(wf) if d.severity == "error" or d.code in ("W003", "W130", "W131", "W132")]
        assert not bad, (way, bad)
        # what only the flow writes (a flag, a report) is never an input: a form, an app or a caller could set it
        both = [c.name for c in wf.state.channels if c.io == "inout"]
        assert not both, f"{way}: in, out or private? {both}"
        kinds = {t.kind for t in r.triggers if recipes._asked(t.when, answers)}
        if not kinds & set(OUTSIDE_TEXT) and r.share is None:
            continue
        types = {n.id: n.type for n in wf.nodes}
        after: dict[str, list[str]] = {}
        for e in wf.flow_edges():
            after.setdefault(e.source.node, []).append(e.target.node)
        seen: set[str] = set()
        todo = list(after["START"])
        while todo:
            n = todo.pop()
            if n in seen or types.get(n, "guard.injection") == "guard.injection":
                continue
            seen.add(n)
            todo += after.get(n, [])
        assert {types[n] for n in seen} <= {"core.router", "core.set", "connector.action"}, (way, seen)


def list_templates_doc(r: recipes.Recipe) -> dict | None:
    from agentcanvas.settings import Settings

    return list_templates(Settings(env="test")).get(r.template) if r.template else None


def test_answers_fill_settings_and_leave_out_what_was_not_given():
    answers = {"a": {"id": "acn_1", "name": "Mail", "kind": "smtp"}, "t": {"hour": 7, "minute": 5, "text": "07:05"},
               "who": ["x@example.com"], "none": None}  # fmt: skip
    given = {
        "connection": "{{ answers.a }}", "id": "{{ answers.a.id }}",
        "cron": "{{ answers.t.minute }} {{ answers.t.hour }} * * *", "people": "{{ answers.who }}",
        "gone": "{{ answers.none }}", "text": "Hi {{ answers.none }}!", "kept": "{{ state.x }}",
    }  # fmt: skip
    got = recipes.fill(given, answers)
    assert got == {"connection": "Mail", "id": "acn_1", "cron": "5 7 * * *", "people": ["x@example.com"],
                   "text": "Hi !", "kept": "{{ state.x }}"}  # fmt: skip


def test_the_workflow_says_what_the_wizard_said_it_does():
    """It kept its template's description: "your Python code gathers yesterday's numbers" of a report from a sheet."""
    for r in (r for r in recipes.all_recipes().values() if r.template):
        for locale in ("en", "de"):
            doc = recipes.build(r, _filled(r, _ways(r)[0]), list_templates_doc(r), locale)
            assert doc["description"] == recipes.localized(r, locale).outcome, r.key


def test_answers_are_checked_against_the_project():
    r = recipes.recipe("support_inbox")
    project = recipes.Project(connections=[{"id": "acn_m", "name": "Box", "kind": "imap"},
                                           {"id": "acn_s", "name": "Out", "kind": "smtp"}])  # fmt: skip
    ok = recipes.check_answers(r, {"mailbox": "acn_m", "alert_to": "a@example.com, b@example.com"}, project)
    assert ok["mailbox"]["name"] == "Box" and ok["alert_to"] == ["a@example.com", "b@example.com"]
    assert ok["source"] == "imap" and ok["sign_off"] == "The support team"  # defaults
    # a mail service posts the e-mail: the mailbox question is not asked, and its answer is left out
    assert "mailbox" not in recipes.check_answers(r, {"source": "postmark", "mailbox": "acn_m"}, project)
    for bad, why in (
        ({"mailbox": "acn_s"}, "not the right kind"),
        ({"mailbox": "acn_other"}, "project's connections"),
        ({}, "Which mailbox"),
        ({"mailbox": "acn_m", "sign_off": "{{ state.secret }}"}, "curly-brace"),
        ({"mailbox": "acn_m", "alert_to": "nobody"}, "not an e-mail address"),
        ({"mailbox": "acn_m", "colour": "red"}, "no such question"),
        ({"mailbox": "acn_m", "source": "carrier pigeon"}, "choose one of"),
    ):
        with pytest.raises(InvalidInput, match=why):
            recipes.check_answers(r, bad, project)
    with pytest.raises(InvalidInput, match="time zone"):
        recipes.check_answers(
            recipes.recipe("morning_report"), {"source": "sample", "timezone": "Mars/Olympus"}, project
        )


@pytest.mark.parametrize("key", KEYS)
async def test_a_wizard_makes_a_workflow_that_validates_clean_and_runs_its_sample(app, api_client, smtp_server, key):
    answers = await _answers(app, api_client, key)
    r = await api_client.post(f"{P}/recipes/{key}/apply", json={"answers": answers})
    assert r.status_code == 201, r.text
    out = r.json()
    wf = (await api_client.get(f"/v1/workflows/{out['workflow_id']}")).json()
    bad = [d for d in wf["diagnostics"] if d["severity"] == "error" or d["code"] in ("W130", "W131", "W132")]
    assert not bad, bad
    assert wf["ir"]["metadata"]["recipe"]["key"] == key and out["test_id"] and not out["skipped"]
    async with app.state.db.sessionmaker() as s:
        triggers = (await s.scalars(select(Trigger).where(Trigger.workflow_id == out["workflow_id"]))).all()
        rules = (await s.scalars(select(RunNotifyRule).where(RunNotifyRule.workflow_id == out["workflow_id"]))).all()
    wanted = recipes.recipe(key)
    assert [t.enabled for t in triggers] == [False] * min(1, len(wanted.triggers)), "made switched off"
    assert len(rules) == len([x for x in (wanted.alerts, wanted.results) if x and answers.get(x.to)])
    nodes = {n["id"]: n for n in wf["ir"]["nodes"]}
    if key == "support_inbox":
        assert triggers[0].kind == "email" and triggers[0].config["connection_id"] == answers["mailbox"]
        assert triggers[0].config["input_mapping"]["sender"] == "{{ body.from }}"
        assert (
            nodes["n_send"]["config"]["connection"] == "Support mail"
            and "Acme support" in nodes["n_draft"]["config"]["prompt"]
        )
        assert not [p for p in out["made"] if "events/" in p]
        assert not app.state.projects.workspace("prj_default").resolve(
            f"events/{out['workflow_id'].lower()}_email.py").exists()  # fmt: skip
    if key == "morning_report":
        assert triggers[0].config["schedule"] == "30 7 * * 1-5" and triggers[0].config["timezone"] == "Europe/Berlin"
        assert (
            nodes["n_post"]["config"]["connection"] == "Team channel" and len(triggers) == 1
        )  # the template's own went
    if key == "approve_requests":
        assert nodes["n_approve"]["config"]["approvers"] == {"people": ["boss@example.com"]}
        assert "Up to 100 EUR is fine." in nodes["n_summary"]["config"]["prompt"]
        assert out["trigger"]["form_url"].startswith("/f/fm_")
    # the sample, keyless: demo models answer, the project's sample knowledge base is searched
    demo = demo_resources(app)
    demo.actions = app.state.actions.for_project("prj_default")  # the project's own tables
    if key == "docs_answers":
        demo.knowledge = app.state.projects.knowledge.for_project("prj_default")
    app.state.resources_factory = lambda thread_id, wf: demo
    ran = await api_client.post(f"/v1/workflows/{out['workflow_id']}/test-cases/run", json={"ids": [out["test_id"]]})
    assert ran.status_code == 200, ran.text
    assert ran.json()["passed"] == 1, ran.json()


@pytest.mark.parametrize("source", ["gmail", "outlook", "zendesk"])
async def test_the_sample_of_an_inbox_in_an_app_is_followed_to_the_reply(app, api_client, smtp_server, source):
    """The sample gives an e-mail, so nothing is read from the mailbox: what reading it fills in is still empty when
    the reply goes out."""
    r = await api_client.post(f"{P}/recipes/support_inbox/apply", json={"answers": {"source": source}})
    assert r.status_code == 201, r.text
    demo = demo_resources(app)
    demo.actions = app.state.actions.for_project("prj_default")
    app.state.resources_factory = lambda thread_id, wf: demo
    body = {"ids": [r.json()["test_id"]], "outcome": True}
    ran = (await api_client.post(f"/v1/workflows/{r.json()['workflow_id']}/test-cases/run", json=body)).json()
    outcome = ran["results"][0]["outcome"]
    assert outcome["stopped"] is None, outcome
    assert [s["kind"] for s in outcome["sends"]] == ["connector", "row"], outcome


async def test_a_webhook_wizard_shows_its_secret_address_once(app, api_client):
    r = await api_client.post(f"{P}/recipes/form_submissions/apply", json={"answers": {"source": "webhook"}})
    assert r.status_code == 201, r.text
    t = r.json()["trigger"]
    assert t["kind"] == "webhook" and t["secret_url"].startswith(f"/v1/hooks/{t['id']}/") and not t["enabled"]
    listed = (await api_client.get(f"/v1/workflows/{r.json()['workflow_id']}/triggers")).text
    assert t["secret"] not in listed


async def test_without_a_mail_server_alerts_are_skipped_and_said(app, api_client):
    r = await api_client.post(f"{P}/recipes/form_submissions/apply", json={"answers": {"alert_to": "ops@example.com"}})
    assert r.status_code == 201, r.text
    assert r.json()["skipped"] and "no mail server" in r.json()["skipped"][0]


async def test_a_wizard_makes_all_of_it_or_nothing(app, api_client, smtp_server, monkeypatch):
    async def broken(self, *a, **kw):
        raise InvalidInput("the test case store is down")

    monkeypatch.setattr(TestCaseService, "add", broken)
    async with app.state.db.sessionmaker() as s:
        before = await s.scalar(select(func.count()).select_from(WorkflowRow))
    r = await api_client.post(f"{P}/recipes/approve_requests/apply", json={"answers": {"alert_to": "ops@example.com"}})
    assert r.status_code == 422 and "store is down" in r.text
    async with app.state.db.sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(WorkflowRow)) == before
        for table in (Trigger, RunNotifyRule, TestCase):
            assert await s.scalar(select(func.count()).select_from(table)) == 0, table


async def test_applying_twice_with_one_key_makes_one_workflow(app, api_client):
    headers = {"Idempotency-Key": "wizard-1f2e"}
    body = {"answers": {"form_title": "Office requests"}}
    first = await api_client.post(f"{P}/recipes/approve_requests/apply", json=body, headers=headers)
    again = await api_client.post(f"{P}/recipes/approve_requests/apply", json=body, headers=headers)
    assert first.status_code == again.status_code == 201
    assert (
        again.json()["workflow_id"] == first.json()["workflow_id"] and again.headers["Idempotency-Replayed"] == "true"
    )
    async with app.state.db.sessionmaker() as s:
        names = (await s.scalars(select(WorkflowRow.name).where(WorkflowRow.name == "Request approvals"))).all()
    assert names == ["Request approvals"]


async def test_the_wizards_are_listed_with_what_they_make(api_client):
    listed = (await api_client.get("/v1/recipes")).json()
    assert [x["key"] for x in listed] == KEYS
    inbox = listed[0]
    assert inbox["questions"][0]["kind"] == "choice" and inbox["questions"][1]["when"] == {"source": "imap"}
    assert any("switched off" in m for m in inbox["makes"])
    sheet = next(q for x in listed for q in x["questions"] if q["id"] == "google_sheet")
    link = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit#gid=0"
    assert re.search(sheet["addresses"]["spreadsheet_id"], link).group(1) == "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"  # type: ignore[union-attr]
    assert "sheet" not in sheet["addresses"]
    assert (await api_client.post(f"{P}/recipes/no_such/apply", json={})).status_code == 404
    assert json.dumps(listed).count("{{") == 0  # no template markers on the wizard's surface


def _said(r: recipes.Recipe) -> set[str]:
    """Every text of a wizard and of what it makes that people read, whatever is chosen."""
    asked = set(recipes.texts(r))

    def say(text: str) -> str:
        asked.add(text)
        return text

    for way in _ways(r):
        answers = _filled(r, way)
        recipes.build(r, answers, list_templates_doc(r), say=say)
        recipes.trigger_of(r, answers, say)
        recipes.tests_of(r, answers, say)
    return asked


LANGUAGES = [x for x in i18n.SUPPORTED if x != i18n.DEFAULT]


@pytest.mark.parametrize("locale", LANGUAGES)
def test_every_text_of_a_wizard_and_of_what_it_makes_is_translated(locale):
    """A wizard is a business user's first page, and the form, e-mails and step names it makes are read by their
    customers and colleagues: each text has a translation (i18n/recipes/), with the same parts to fill in, and no
    translation is left of a text that changed."""
    said = {text for r in recipes.all_recipes().values() for text in _said(r)}
    path = Path(i18n.__file__).parent / "recipes" / f"{locale}.json"
    own = json.loads(path.read_text(encoding="utf-8"))
    assert said - set(own) == set(), f"translate these in i18n/recipes/{locale}.json"
    assert set(own) - said == set(), "no wizard says these any more"
    assert all(text.strip() for text in own.values())
    parts = {text: re.findall(r"\{\{.*?\}\}", text) for text in own}
    assert [t for t, p in parts.items() if sorted(p) != sorted(re.findall(r"\{\{.*?\}\}", own[t]))] == []


@pytest.mark.parametrize("locale", LANGUAGES)
@pytest.mark.parametrize("key", KEYS)
def test_what_a_wizard_makes_speaks_its_readers_language(key, locale):
    """Every step, field and form in the language of whoever ran it, and still the same valid workflow."""
    from agentcanvas.ir.models import Workflow
    from agentcanvas.validation import validate

    r = recipes.recipe(key)
    own = json.loads((Path(i18n.__file__).parent / "recipes" / f"{locale}.json").read_text(encoding="utf-8"))
    same = {text for text, translated in own.items() if text == translated}
    for way in _ways(r):
        answers = _filled(r, way)
        en, doc = (recipes.build(r, answers, list_templates_doc(r), x) for x in ("en", locale))
        wf = Workflow.model_validate({"id": "wf_x", "name": "x", **doc})
        assert not [d for d in validate(wf) if d.severity == "error"], way
        labels = [(a["label"], b["label"]) for a, b in zip(en["nodes"], doc["nodes"], strict=True)]
        said = [(a.get("description"), b.get("description"))
                for a, b in zip(en["state"]["channels"], doc["state"]["channels"], strict=True)]  # fmt: skip
        assert [a for a, b in [*labels, *said] if a and a == b and a not in same] == [], way
        assert [n["id"] for n in doc["nodes"]] == [n["id"] for n in en["nodes"]]
        for n in r.team_reads:  # the AI is told, whose instructions are in English
            config = next(x["config"] for x in doc["nodes"] if x["id"] == n)
            told = config.get("system_prompt") or config.get("prompt")
            assert told.startswith(i18n.t("recipe.writeIn", locale)), n


@pytest.mark.parametrize("key", sorted(recipes.all_recipes()))
def test_english_wizards_say_what_they_always_said(key):
    r = recipes.all_recipes()[key]
    assert recipes.localized(r, "en") == r
    said = recipes.makes(r)
    assert said[0] == f"the workflow “{r.name}”" and "a saved test with a sample" in said
    assert not any("recipe." in s for s in said + recipes.makes(r, "de"))


async def test_a_wizard_in_german(app, api_client):
    set_ = await api_client.put("/v1/org/settings", json={"limits": {"default_locale": "de"}})
    assert set_.status_code == 200, set_.text
    listed = {r["key"]: r for r in (await api_client.get("/v1/recipes")).json()}
    assert listed["approve_requests"]["title"] == "Anfragen genehmigen"
    assert listed["approve_requests"]["makes"][0] == "der Workflow „Genehmigung von Anfragen“"
    # an answer it cannot take is named by its question as the person read it
    bad = await api_client.post("/v1/projects/prj_default/recipes/docs_answers/apply", json={"answers": {}})
    assert bad.status_code == 422 and "Beantworten Sie „Aus welchen Dokumenten soll es antworten?“" in bad.text
    made = await api_client.post(
        "/v1/projects/prj_default/recipes/form_submissions/apply",
        json={"answers": {"source": "webhook", "alert_to": "ops@example.com", "results_to": "ops@example.com"}},
    )
    assert made.status_code == 201, made.text
    assert "eine Webhook-Adresse, ausgeschaltet, bis Sie live gehen" in made.json()["made"]


async def test_a_form_made_in_german_is_a_german_form(app, api_client):
    """Its customers met an English form until someone edited it by hand (Q1)."""
    assert (await api_client.put("/v1/org/settings", json={"limits": {"default_locale": "de"}})).status_code == 200
    made = await api_client.post(f"{P}/recipes/form_submissions/apply", json={"answers": {}})
    assert made.status_code == 201, made.text
    assert made.json()["name"] == "Neue Leads"
    async with app.state.db.sessionmaker() as s:
        form = (await s.get(Trigger, made.json()["trigger"]["id"])).config
        case = await s.get(TestCase, made.json()["test_id"])
    assert form["title"] == "Erzählen Sie uns von Ihrem Projekt" and form["submit_label"] == "Senden"
    assert form["success_message"] == "Vielen Dank. Wir melden uns bald bei Ihnen."
    assert form["labels"] == {"lead": "Ihr Name, Ihre Firma und was Sie brauchen"} and form["fields"] == ["lead"]
    assert case.name == "ein Beispiel-Lead wird bewertet"
    wf = (await api_client.get(f"/v1/workflows/{made.json()['workflow_id']}")).json()
    assert "Lead bewerten" in json.dumps(wf, ensure_ascii=False)


def test_the_days_of_a_german_digest_are_german():
    """The digest's script writes the period in words: "28.12. bis 04.01.2027"."""
    r = recipes.recipe("folder_digest")
    doc = recipes.build(r, _filled(r, {"where": "slack"}), list_templates_doc(r), "de")
    ns: dict = {}
    exec(doc["metadata"]["kit"]["files"]["scripts/folder_digest_since.py"], ns)
    assert re.fullmatch(r"\d\d\.\d\d\. bis \d\d\.\d\d\.\d{4}", ns["run"]({"days": "7"})["period"])
