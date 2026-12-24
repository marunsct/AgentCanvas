"""FIX-10: the wizards' business apps, end to end against the connector fakes. A Gmail, Outlook or Zendesk message
that arrives starts a run, a person approves the drafted reply, and it goes out through the same app with the
organisation's connection; a folder is read and summed up to a channel; a ticket gets an internal note. What a wizard
makes passes validation, its Go-live checklist says what an admin still has to do, and nothing is sent before."""

from __future__ import annotations

import asyncio
import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from connector_kit import (  # noqa: F401 - fixtures
    ALICE,
    BOB,
    cclient,
    connect,
    enable,
    providers_for,
    settings,
)
from langchain_core.messages import AIMessage
from sqlalchemy import select
from test_templates import demo_resources

from agentcanvas.adapters.langchain.testing import scripted
from agentcanvas.api.v1 import model_choices
from agentcanvas.db.models import Trigger
from agentcanvas.errors import InvalidInput
from agentcanvas.services import recipes

P = "/v1/projects/prj_default"
T0 = datetime(2027, 1, 4, 9, 0, tzinfo=UTC)
PARAMS: dict[str, dict[str, str]] = {
    "gmail": {}, "slack": {}, "google_drive": {}, "google_sheets": {}, "outlook": {"tenant": "contoso.com"},
    "microsoft_teams": {"tenant": "contoso.com"}, "zendesk": {"subdomain": "acme"},
}  # fmt: skip
TEAM = {"team_id": "8b081ef6-4792-4def-b2c9-c363a1bf41d5", "channel_id": "19:abc123@thread.tacv2", "label": "General"}


def polls(cid: str) -> list[list[dict[str, Any]]]:
    """The two polls of the app's scripted trigger: the first finds where it is, the second has new items."""
    doc = json.loads((Path(__file__).parent / "connectors" / f"{cid}.json").read_text())
    found = [p["exchanges"] for p in doc["triggers"][0]["polls"]][:2]
    for t in (found[1][0]["response"]["json"].get("tickets") or []) if cid == "zendesk" else []:
        t["description"] = "Hello, the parcel arrived damaged."
    return found


@pytest.fixture(autouse=True)
def models(app, monkeypatch, tmp_path):
    """Demo models that really act (a demo previews what it would send), each with its replies by name."""
    demo = demo_resources(app)
    demo.preview_actions = False
    monkeypatch.setenv("AGENTCANVAS_TABLES_DIR", str(tmp_path / "tables"))
    app.state.resources_factory = lambda thread_id, wf: demo

    async def ready(request, project_id, model, base_url=None, own_key=False):
        return model_choices.ModelHealth(model=model, status="ready", detail="the key is set")

    monkeypatch.setattr(model_choices, "model_health", ready)

    def say(**replies: list[Any]) -> None:
        for name, said in replies.items():
            demo._overrides[name] = scripted(*said)

    return say


async def setup(c, monkeypatch, *apps: str) -> Any:
    """The apps switched on by an admin, with the organisation's connection to each."""
    fakes = providers_for(monkeypatch, **{a: PARAMS[a] for a in apps})
    for a in apps:
        await enable(c, a, PARAMS[a])
        await connect(c, fakes[a], a, service=True)
    return fakes


async def apply(c, key: str, headers=BOB, **answers: Any) -> dict[str, Any]:
    r = await c.post(f"{P}/recipes/{key}/apply", json={"answers": answers}, headers=headers)
    assert r.status_code == 201, r.text
    out = r.json()
    wf = (await c.get(f"/v1/workflows/{out['workflow_id']}", headers=headers)).json()
    bad = [d for d in wf["diagnostics"] if d["severity"] in ("error", "warning") and d["code"] not in ("W062", "W033")]
    assert not bad, bad
    return out


async def checks(c, wf: str) -> dict[str, dict[str, Any]]:
    r = await c.get(f"/v1/workflows/{wf}/go-live", headers=BOB)
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["checks"]}


async def switch_on(c, wf: str) -> None:
    r = await c.post(f"/v1/workflows/{wf}/go-live/trigger/fix", headers=BOB)
    assert r.status_code == 200, r.text
    assert {x["id"]: x for x in r.json()["checks"]}["trigger"]["status"] == "ok", r.text


async def arrive(app, fake) -> list[Any]:
    """The app's new items start runs: their handles, once each ended or waits for a person."""
    first, second = polls(fake.m.id)
    fake.script = list(first)
    assert await app.state.app_triggers.tick(T0) == []
    fake.script = [*second, *fake.later]
    started = await app.state.app_triggers.tick(T0 + timedelta(minutes=2))
    async with app.state.db.sessionmaker() as s:
        t = (await s.scalars(select(Trigger).where(Trigger.kind == "app"))).one()
    assert started and not t.last_error, t.last_error
    for rid in started:
        await asyncio.wait_for(app.state.runner.wait(rid), 20)
    return [app.state.runner.handles[rid] for rid in started]


async def approve(c, handle, yes: bool = True) -> str:
    assert handle.status == "interrupted", handle.events[-1]
    r = await c.post(f"/v1/threads/{handle.thread_id}/resume", json={"value": {"approved": yes}}, headers=BOB)
    assert r.status_code == 200 and "RUN_ERROR" not in r.text, r.text[-800:]
    return r.text


# --------------------------------------------------------------------------------------------- a support inbox ----


def gmail_message(mid: str, text: str) -> dict[str, Any]:
    headers = [{"name": "From", "value": "Sam <sam@example.com>"}, {"name": "Subject", "value": "A broken lamp"},
               {"name": "Message-ID", "value": f"<{mid}@mail.example.com>"}]  # fmt: skip
    data = base64.urlsafe_b64encode(text.encode()).decode()
    return {
        "request": {"method": "GET", "url": f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}"},
        "response": {"json": {"id": mid, "threadId": f"t{mid}", "labelIds": ["INBOX"],
                              "payload": {"mimeType": "text/plain", "headers": headers, "body": {"data": data}}}},
    }  # fmt: skip


async def test_gmail_in_and_out_with_a_person_in_between(app, cclient, monkeypatch, models):  # noqa: F811
    """The template asked for an order number of one shop's shape in every mail; the wizard asks whether there must be
    one, and by default there need not."""
    fake = (await setup(cclient, monkeypatch, "gmail"))["gmail"]
    out = await apply(cclient, "support_inbox", source="gmail", sign_off="Acme support")
    wf = out["workflow_id"]
    assert out["trigger"]["kind"] == "app" and not out["trigger"]["enabled"] and out["waiting"] == []
    apps = (await checks(cclient, wf))["apps"]
    assert apps["status"] == "ok" and "your organisation's account in Gmail" in apps["why"]
    await switch_on(cclient, wf)
    models(fast_model=["other"], smart_model=["Hello Sam, sorry!\nAcme support"])
    monkeypatch.setattr(app.state.app_triggers, "max_items", 1)  # two arrive: one at a time
    fake.later = [gmail_message("m1", "The lamp came broken.")]
    (h,) = await arrive(app, fake)
    fake.script = [{
        "request": {"method": "POST", "url": "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                    "json_subset": {"threadId": "tm1"}},
        "response": {"json": {"id": "s1", "threadId": "t1", "labelIds": ["SENT"]}},
    }]  # fmt: skip
    await approve(cclient, h)
    assert fake.script == []
    raw = json.loads(fake.requests[-1].content)["raw"]
    mail = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
    assert "To: sam@example.com" in mail and "Subject: Re: A broken lamp" in mail
    assert "In-Reply-To: <m1@mail.example.com>" in mail and "Acme support" in mail
    values = (await cclient.get(f"/v1/threads/{h.thread_id}", headers=BOB)).json()["values"]
    assert values["logged"]["status"] == "sent"


async def test_an_outlook_reply_that_is_turned_down_is_not_sent(app, cclient, monkeypatch, models):  # noqa: F811
    fake = (await setup(cclient, monkeypatch, "outlook"))["outlook"]
    out = await apply(cclient, "support_inbox", source="outlook")
    await switch_on(cclient, out["workflow_id"])
    models(fast_model=["billing"], smart_model=["Hello Ana"])
    graph = "https://graph.microsoft.com/v1.0/me/messages"
    fake.later = [{
        "request": {"method": "GET", "url": f"{graph}/m3"},
        "response": {"json": {"id": "m3", "subject": "Mail m3", "body": {"contentType": "text", "content": "Where?"},
                              "from": {"emailAddress": {"name": "Ana", "address": "ana@example.com"}}}},
    }]  # fmt: skip
    (h,) = await arrive(app, fake)
    before = len(fake.requests)
    await approve(cclient, h, yes=False)
    assert len(fake.requests) == before
    values = (await cclient.get(f"/v1/threads/{h.thread_id}", headers=BOB)).json()["values"]
    assert values["sender"] == "ana@example.com" and values["logged"]["status"] == "sent"  # the table has it either way


async def test_a_zendesk_ticket_is_answered_on_the_ticket(app, cclient, monkeypatch, models):  # noqa: F811
    fake = (await setup(cclient, monkeypatch, "zendesk"))["zendesk"]
    out = await apply(cclient, "support_inbox", source="zendesk")
    await switch_on(cclient, out["workflow_id"])
    models(fast_model=["other"], smart_model=["Hello, we look into it."])
    fake.later = []
    (h,) = await arrive(app, fake)
    fake.script = [note(4213, "Hello, we look into it.", public=True)]
    await approve(cclient, h)
    assert fake.script == []


def note(ticket: int, text: str, public: bool) -> dict[str, Any]:
    return {
        "request": {"method": "PUT", "url": f"https://acme.zendesk.com/api/v2/tickets/{ticket}.json",
                    "json": {"ticket": {"comment": {"body": text, "public": public}}}},
        "response": {"json": {"ticket": {"id": ticket, "status": "open"}}},
    }  # fmt: skip


@pytest.mark.parametrize(("example", "finds", "misses"), [
    ("AB-123456", ["order XY-000001.", "(AB-1234567)"], ["AB-12", "ab-123456", "XAB-123456"]),
    ("INV 2026/0042", ["see INV 2027/0100"], ["INV-2026-0042"]),
    ("#1042", ["about #1043", "#104233"], ["1042"]),
])  # fmt: skip
def test_an_example_of_a_number_finds_others_like_it(example, finds, misses):
    import re

    q = recipes.recipe("support_inbox").question("reference_example")
    assert q is not None
    pattern = re.compile(recipes._one(q, example, recipes.Project())["pattern"])
    assert all(pattern.search(t) for t in finds) and not any(pattern.search(t) for t in misses)


@pytest.mark.parametrize("bad", ["order", 'A-1")', "A\\d-1", "1", "{{ 1 }}", "A-1\nimport os"])
def test_an_example_cannot_carry_code(bad):
    q = recipes.recipe("support_inbox").question("reference_example")
    assert q is not None
    with pytest.raises(recipes._Wrong):
        recipes._one(q, bad, recipes.Project())


async def test_a_required_reference_is_asked_for_when_it_is_missing(app, cclient, monkeypatch, models):  # noqa: F811
    await setup(cclient, monkeypatch, "gmail")
    out = await apply(cclient, "support_inbox", source="gmail", reference="yes", reference_example="CASE-1042")
    wf = out["workflow_id"]
    nodes = {n["id"]: n for n in (await cclient.get(f"/v1/workflows/{wf}", headers=BOB)).json()["ir"]["nodes"]}
    assert "for example CASE-1042" in nodes["n_ask"]["config"]["prompt"]
    models(fast_model=["other"], smart_model=["Hello"])

    async def run(email: str) -> str:
        body = {"input": {"subject": "Lamp", "email": email, "sender": "sam@example.com"}}
        return (await cclient.post(f"/v1/workflows/{wf}/runs/stream", json=body, headers=BOB)).text

    assert "has no order number" in await run("It is broken.")  # given as text: no mailbox is read for it
    assert "has no order number" not in await run("It is broken, see CASE-2001.")


# ------------------------------------------------------------------------------------- a folder to a channel ----


async def test_a_shared_folder_is_summed_up_to_a_channel(app, cclient, monkeypatch, models):  # noqa: F811
    fakes = await setup(cclient, monkeypatch, "google_drive", "microsoft_teams")
    drive, teams = fakes["google_drive"], fakes["microsoft_teams"]
    out = await apply(cclient, "folder_digest", folder="F1", where="teams", teams_channel=TEAM, how_often="5",
                      time="16:30", timezone="Europe/Berlin")  # fmt: skip
    wf = out["workflow_id"]
    async with app.state.db.sessionmaker() as s:
        t = (await s.scalars(select(Trigger).where(Trigger.workflow_id == wf))).one()
    assert t.config["schedule"] == "30 16 * * 5" and t.config["input"] == {"folder_id": "F1", "days": "7"}
    apps = (await checks(cclient, wf))["apps"]
    assert apps["status"] == "ok" and "Google Drive" in apps["why"] and "Microsoft Teams" in apps["why"]

    def call(name: str, **args: Any) -> AIMessage:
        return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"c_{name}", "type": "tool_call"}])

    models(digest_model=[call("drive_search_files", folder_id="F1"), call("drive_export_document", file_id="f2"),
                         AIMessage("Budget 2027 is ready.")])  # fmt: skip
    files = "https://www.googleapis.com/drive/v3/files"
    doc = {"id": "f2", "name": "Budget 2027", "mimeType": "application/vnd.google-apps.document"}
    drive.script = [
        {"request": {"method": "GET", "url": files}, "response": {"json": {"files": [doc]}}},
        {"request": {"method": "GET", "url": f"{files}/f2/export"}, "response": {"text": "Travel: 40,000 EUR"}},
    ]
    from agentcanvas.ir.models import Workflow

    ir = Workflow.model_validate((await cclient.get(f"/v1/workflows/{wf}", headers=BOB)).json()["ir"])
    h = await app.state.runner.start(ir, input=dict(t.config["input"]), thread_id="th_digest", origin="trigger")
    await asyncio.wait_for(app.state.runner.wait(h.run_id), 20)
    assert drive.script == [], h.events[-1]
    teams.script = [{
        "request": {"method": "POST", "url": "https://graph.microsoft.com/v1.0/teams/8b081ef6-4792-4def-b2c9-"
                                             "c363a1bf41d5/channels/19:abc123@thread.tacv2/messages"},
        "response": {"status": 201, "json": {"id": "1"}},
    }]  # fmt: skip
    await approve(cclient, h)
    assert teams.script == []
    said = json.loads(teams.requests[-1].content)["body"]["content"]
    assert said.startswith("What changed, ") and said.endswith("Budget 2027 is ready.")


def test_the_days_a_digest_covers(monkeypatch):
    from datetime import date

    from agentcanvas.services.workflows import TEMPLATES

    doc = json.loads((TEMPLATES / "folder_digest.ir.json").read_text())
    ns: dict[str, Any] = {}
    exec(doc["metadata"]["kit"]["files"]["scripts/folder_digest_since.py"], ns)

    class Today(date):
        now = date(2027, 1, 4)  # a Monday

        @classmethod
        def today(cls):
            return cls.now

    ns["date"] = Today
    assert ns["run"]({"days": "7"})["since"] == "2026-12-28" and ns["run"]({})["since"] == "2026-12-28"
    assert ns["run"]({"days": "1"})["since"] == "2027-01-01"  # the weekend too
    Today.now = date(2027, 1, 5)
    assert ns["run"]({"days": "1"}) == {"since": "2027-01-04", "period": "04 January to 05 January 2027"}


async def test_a_report_goes_to_the_slack_channel_that_was_picked(app, cclient, monkeypatch, models):  # noqa: F811
    slack = (await setup(cclient, monkeypatch, "slack"))["slack"]
    out = await apply(cclient, "morning_report", source="sample", where="slack",
                      slack_channel={"channel": "C1", "label": "general"})  # fmt: skip
    wf = (await cclient.get(f"/v1/workflows/{out['workflow_id']}", headers=BOB)).json()["ir"]
    step = next(n for n in wf["nodes"] if n["id"] == "n_post")
    assert step["type"] == "connector.action" and step["config"]["arguments"]["channel"] == "C1"
    assert step["config"]["identity"] == "auto" and slack.script == []


REPORT = {"headline": "Orders rose to 312", "summary": "312 orders after 290.", "highlights": [], "concerns": [],
          "status": "on track"}  # fmt: skip


async def test_the_report_is_about_the_sheet_the_person_picked(app, cclient, monkeypatch, models):  # noqa: F811
    """P2: the numbers used to come from a sample script "until someone points it at your data: ask a builder"."""
    fakes = await setup(cclient, monkeypatch, "slack", "google_sheets")
    sid = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
    out = await apply(cclient, "morning_report", source="google_sheets", where="slack",
                      google_sheet={"spreadsheet_id": sid, "sheet": "Orders", "label": "Orders"},
                      slack_channel={"channel": "C1", "label": "general"})  # fmt: skip
    ir = (await cclient.get(f"/v1/workflows/{out['workflow_id']}", headers=BOB)).json()["ir"]
    assert "metrics_report_collect" not in json.dumps(ir) and not any("builder" in n for n in out["notes"])
    values = [["Day", "Orders"], *([f"d{i}", str(i)] for i in range(1, 121)), ["2027-01-04", "312"]]
    fakes["google_sheets"].script = [{
        "request": {"method": "GET", "url": f"https://sheets.googleapis.com/v4/spreadsheets/{sid}/values/'Orders'"},
        "response": {"json": {"range": "Orders!A1:B122", "values": values}},
    }]  # fmt: skip
    call = {"name": "DailyReport", "args": REPORT, "id": "c1", "type": "tool_call"}
    models(report_model=[AIMessage("", tool_calls=[call])])
    from agentcanvas.ir.models import Workflow

    h = await app.state.runner.start(Workflow.model_validate(ir), input={"audience": "us"}, thread_id="th_report",
                                     origin="trigger")  # fmt: skip
    await asyncio.wait_for(app.state.runner.wait(h.run_id), 20)
    assert h.status == "interrupted" and fakes["google_sheets"].script == [], h.events[-1]
    kept = (await cclient.get("/v1/threads/th_report", headers=BOB)).json()["values"]
    asked = str(next(m for m in kept["messages"] if "Write the report" in str(m)))
    assert '"Orders": "312"' in asked and '"Orders": "1"' in asked and '"Orders": "40"' not in asked  # the ends of it
    assert "Write the report for us" in asked and "state." not in asked
    slack = fakes["slack"]
    slack.script = [{"request": {"method": "POST", "url": "https://slack.com/api/chat.postMessage"},
                     "response": {"json": {"ok": True, "channel": "C1", "ts": "1.2"}}}]  # fmt: skip
    await approve(cclient, h)
    said = json.loads(slack.requests[-1].content)["text"]
    assert said == "Orders rose to 312\n\n312 orders after 290.\n\nStatus: on track."


def test_a_workbook_in_a_shared_drive_keeps_its_drive():
    """Excel's picker finds the drive along the way: an answer with it used to be refused as unknown."""
    r = recipes.recipe("morning_report")
    q = r.question("excel_sheet")
    assert q and recipes.item_fields(q) == ["item_id", "worksheet"] and recipes.item_extras(q) == ["drive_id"]
    given = recipes._item(q, {"drive_id": "b!x", "item_id": "01A", "worksheet": "Sheet1", "label": "Sheet1"})
    assert given["drive_id"] == "b!x" and "drive_id" not in recipes._item(q, {"item_id": "01A", "worksheet": "S"})
    with pytest.raises(recipes._Wrong):
        recipes._item(q, {"drive_id": "../x", "item_id": "01A", "worksheet": "S"})


# --------------------------------------------------------------------------------------- a draft on each ticket ----


@pytest.mark.parametrize("documents", [False, True])
async def test_a_ticket_gets_a_draft_only_agents_see(app, cclient, monkeypatch, models, documents):  # noqa: F811
    fake = (await setup(cclient, monkeypatch, "zendesk"))["zendesk"]
    answers: dict[str, Any] = {"sign_off": "Acme"}
    if documents:
        r = await cclient.post(f"{P}/knowledge", json={"sample": "handbook"}, headers=ALICE)
        assert r.status_code == 201
        answers["knowledge_base"] = "handbook"
        app.state.resources_factory("t", None).knowledge = app.state.projects.knowledge.for_project("prj_default")
    out = await apply(cclient, "ticket_drafts", **answers)
    found = await checks(cclient, out["workflow_id"])
    assert found["approvals"]["status"] == "ok"  # a note only colleagues read needs no approval
    await switch_on(cclient, out["workflow_id"])
    models(draft_model=["Hello, we look into it. Acme"])
    fake.later = [note(4213, "Draft reply, written by an AI. The customer does not see this note: check it before you "
                             "send it.\n\nHello, we look into it. Acme", public=False)]  # fmt: skip
    (h,) = await arrive(app, fake)
    assert h.status == "success" and fake.script == [], h.events[-1]


# ----------------------------------------------------------------------------------------- what an admin must do ----


async def test_without_the_app_the_wizard_says_who_to_ask_and_the_checklist_keeps_saying_it(
    app, cclient, monkeypatch, models  # noqa: F811
):  # fmt: skip
    out = await apply(cclient, "support_inbox", source="gmail")
    assert [(w["connector"], w["problem"]) for w in out["waiting"]] == [("gmail", "off")] and len(out["ask"]) == 1
    wf = out["workflow_id"]
    apps = (await checks(cclient, wf))["apps"]
    assert apps["status"] == "todo" and "Gmail is not switched on" in apps["why"] and out["ask"][0] in apps["why"]
    assert apps["fix"] == {"kind": "open", "label": "Open Connectors", "to": "/settings/connectors", "edit": None}
    assert (await cclient.get("/v1/connectors", headers=BOB)).json()["ask"] == out["ask"]
    fakes = providers_for(monkeypatch, gmail={})
    await enable(cclient, "gmail")
    assert "Gmail is not connected" in (await checks(cclient, wf))["apps"]["why"]
    await connect(cclient, fakes["gmail"], "gmail", service=True)
    assert (await checks(cclient, wf))["apps"]["status"] == "ok"
    # its sample runs without the mailbox: the e-mail is given
    body = {"ids": [out["test_id"]]}
    ran = await cclient.post(f"/v1/workflows/{wf}/test-cases/run", json=body, headers=BOB)
    assert ran.json()["passed"] == 1, ran.text


async def test_a_trigger_its_app_switched_off_is_said_after_the_connection_works_again(app, cclient, monkeypatch):  # noqa: F811
    await setup(cclient, monkeypatch, "zendesk")
    out = await apply(cclient, "ticket_drafts")
    async with app.state.db.sessionmaker() as s:
        t = (await s.scalars(select(Trigger).where(Trigger.workflow_id == out["workflow_id"]))).one()
        t.last_error = "switched off: Zendesk's service connection needs Reconnect"
        await s.commit()
    apps = (await checks(cclient, out["workflow_id"]))["apps"]
    assert apps["status"] == "warn" and "was switched off: Zendesk" in apps["why"]
    assert apps["fix"]["to"] == "publish:triggers"


async def test_a_step_that_acts_as_whoever_starts_it_is_fixed_in_one_click(app, cclient, monkeypatch):  # noqa: F811
    """A block made before blocks could choose their account: on a schedule there is nobody whose account it is."""
    await setup(cclient, monkeypatch, "slack", "google_drive")
    out = await apply(cclient, "folder_digest", folder="F1", slack_channel="C1")
    url = f"/v1/workflows/{out['workflow_id']}"

    async def edit(commands: list[dict[str, Any]]) -> None:
        cur = (await cclient.get(url, headers=BOB)).json()
        r = await cclient.post(f"{url}/commands", json={"commands": commands},
                               headers={**BOB, "If-Match": str(cur["version"])})  # fmt: skip
        assert r.status_code == 200, r.text

    await edit([{"op": "UpdateNode", "id": "n_post", "patch": {"config": {"identity": None}}}])
    apps = (await checks(cclient, out["workflow_id"]))["apps"]
    assert apps["status"] == "todo" and "“Post the digest to Slack” acts in Slack" in apps["why"]
    assert apps["fix"]["edit"] == {
        "op": "UpdateNode", "id": "n_post", "patch": {"config": {"identity": "auto"}}}  # fmt: skip
    await edit([{"op": "UpdateResource", "id": "r_drive", "patch": {"config": {"identity": "starter"}}}])
    apps = (await checks(cclient, out["workflow_id"]))["apps"]
    assert len(apps["fix"]["edit"]["commands"]) == 2
    await edit(apps["fix"]["edit"]["commands"])
    assert (await checks(cclient, out["workflow_id"]))["apps"]["status"] == "ok"


async def test_the_checklist_sees_ai_text_a_step_posts_unread(app, cclient, monkeypatch):  # noqa: F811
    await setup(cclient, monkeypatch, "slack")
    r = await cclient.post(f"{P}/workflows", json={"name": "Issues", "template": "github_issues_to_slack"}, headers=BOB)
    found = (await checks(cclient, r.json()["id"]))["approvals"]
    assert found["status"] == "warn" and found["fix"]["to"] == "node:n_post"


@pytest.mark.parametrize("bad", [
    {"slack_channel": {"channel": "C1", "extra": "x"}}, {"slack_channel": {"channel": "C" * 101}}, {"slack_channel": 7},
    {"slack_channel": "{{ state.secret }}"}, {"where": "teams", "teams_channel": "19:abc@thread.tacv2"},
    {"where": "teams", "teams_channel": {"channel_id": "19:abc@thread.tacv2"}},
])  # fmt: skip
def test_a_channel_is_checked_as_the_app_takes_it(bad):
    with pytest.raises(InvalidInput, match="choose one"):
        recipes.check_answers(recipes.recipe("folder_digest"), {"folder": "F1", **bad}, recipes.Project())
