"""FIX-10 (N9): the Copilot knows the project's connections and the organisation's business apps by their real names,
and proposes steps and triggers with them. What it proposes is made only when the person accepts, a trigger switched
off, and nothing it reads holds a credential, an address or anything from inside an app."""

from __future__ import annotations

import json

from connector_kit import ALICE, BOB, cclient, connect, enable, providers_for, settings  # noqa: F401 - fixtures
from sqlalchemy import select
from test_copilot import FIX, GREETER, SETTINGS, ask, call, new_workflow, of, script

from agentcanvas.copilot.apps import AppsAccess
from agentcanvas.copilot.tools import READ_ONLY, Proposal, ToolContext, run_tool
from agentcanvas.db.models import AuditLog, Project, Trigger
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import default_registry

ZENDESK = {"subdomain": "acme"}
NEW_TICKET = {"kind": "app", "config": {"connector": "zendesk", "trigger": "new_ticket",
                                        "input_mapping": {"who": "{{ body.subject }}"}}}  # fmt: skip
WEEKLY = {"kind": "cron", "config": {"schedule": "0 8 * * 1", "timezone": "Europe/Berlin", "input": {"who": "Ana"}}}
NOTE = {"op": "AddNode", "node": {"id": "n_note", "type": "connector.action", "name": "note", "label": "Add a note",
                                  "config": {"connector": "zendesk", "action": "add_comment", "identity": "auto",
                                             "arguments": {"ticket_id": "1", "text": "{{ state.greeting }}",
                                                           "public": "false"}}}}  # fmt: skip


async def proposal(app, c, wf_id: str, *triggers: dict) -> dict:
    script(app, call("propose_changes", summary="Greet each ticket", commands=[*GREETER, *FIX]),
           call("propose_triggers", triggers=list(triggers)), "Done.")  # fmt: skip
    (event,) = of(await ask(c, wf_id, "greet each new ticket"), "proposal")
    return event["proposal"]


async def workflow(c) -> str:
    c.headers.update(ALICE)
    assert (
        await c.put(SETTINGS, json={"source": "separate", "model": "anthropic:claude-haiku-4-5"})
    ).status_code == 200
    c.headers.update(BOB)
    return (await new_workflow(c))["id"]


async def made(app, wf_id: str) -> list[Trigger]:
    async with app.state.db.sessionmaker() as s:
        return list(await s.scalars(select(Trigger).where(Trigger.workflow_id == wf_id).order_by(Trigger.kind)))


async def context(app, wf_id: str) -> ToolContext:
    async def check(wf: Workflow) -> list:
        return []

    async with app.state.db.sessionmaker() as s:
        org_id = await s.scalar(select(Project.org_id).where(Project.id == "prj_default"))
    wf = Workflow.model_validate({"id": wf_id, "name": "x", "state": {"channels": [{"name": "who", "io": "in"}]}})
    access = AppsAccess(app.state.db, org_id, "nobody", "prj_default", wf_id, True)
    return ToolContext(wf, default_registry(), {}, check, apps=access)


async def test_it_reads_connections_and_apps_by_name_and_nothing_secret(app, cclient, monkeypatch):  # noqa: F811
    fakes = providers_for(monkeypatch, zendesk=ZENDESK)
    wf_id = await workflow(cclient)
    mail = {"name": "Support mail", "kind": "smtp", "secret": {"password": "hunter2"},
            "config": {"host": "smtp.example.com", "port": 587, "username": "u", "from": "a@example.com"}}  # fmt: skip
    r = await cclient.post("/v1/projects/prj_default/action-connections", json=mail, headers=ALICE)
    assert r.status_code == 201, r.text
    ctx = await context(app, wf_id)
    off = await run_tool(ctx, "list_apps", {"app": "zendesk"}, READ_ONLY)
    assert "not switched on" in off["state"] and "An admin (" in off["who_fixes_it"]
    await enable(cclient, "zendesk", ZENDESK)
    await connect(cclient, fakes["zendesk"], "zendesk", service=True)
    seen = await run_tool(ctx, "list_connections", {}, READ_ONLY)
    assert seen["connections"] == [{"name": "Support mail", "kind": "smtp", "last_test": "untested"}]
    (zendesk,) = seen["apps"]
    assert zendesk["app"] == "zendesk" and zendesk["organisation_connection"] == "active"
    assert "add_comment" in zendesk["actions"] and zendesk["triggers"] == ["new_ticket"]
    every = await run_tool(ctx, "list_apps", {}, READ_ONLY)
    assert {"gmail", "slack", "zendesk"} <= {a["app"] for a in every["apps"]}
    one = await run_tool(ctx, "list_apps", {"app": "zendesk"}, READ_ONLY)
    comment = next(a for a in one["actions"] if a["name"] == "add_comment")
    assert comment["effect"] == "write" and comment["fields"]["ticket_id"]["required"]
    assert "description" in one["triggers"][0]["item"] and "who_fixes_it" not in one
    slack = await run_tool(ctx, "list_apps", {"app": "slack"}, READ_ONLY)
    post = next(a for a in slack["actions"] if a["name"] == "post_message")
    assert "channel" in post["chosen_from_a_list"]  # the person picks it: the Copilot must not make one up
    assert not (await run_tool(ctx, "list_apps", {"app": "nope"}, READ_ONLY))["ok"]
    said = json.dumps([seen, every, one])
    for private in ("hunter2", "smtp.example.com", "Bearer", "access_token", "client_secret"):
        assert private not in said


async def test_a_proposed_trigger_is_checked_with_its_real_names(app, cclient):  # noqa: F811
    ctx = await context(app, await workflow(cclient))

    async def refused(trigger: dict, why: str) -> None:
        out = await run_tool(ctx, "propose_triggers", {"triggers": [trigger]}, ["propose_triggers"])
        assert not out["ok"] and why in out["error"], out

    config = NEW_TICKET["config"]
    await refused({"kind": "app", "config": {**config, "trigger": "ticket_created"}}, "it has: new_ticket")
    await refused({"kind": "app", "config": {**config, "connector": "zendesk2"}}, "no connector")
    await refused({"kind": "app", "config": {**config, "input_mapping": {"ticket": "{{ body.id }}"}}}, "takes: who")
    await refused({"kind": "app", "config": {**config, "input_mapping": {"who": "{{ body.id"}}}, "trigger #0")
    await refused({"kind": "cron", "config": {"schedule": "every monday"}}, "trigger #0")
    await refused({"kind": "webhook", "config": {}}, "one of app, cron, form")
    await refused({"kind": "form", "config": {"fields": [["who"]]}}, "config.fields.0: ")  # says which setting
    assert not ctx.proposal
    assert "propose_triggers" not in READ_ONLY and {"list_apps", "list_connections"} <= set(READ_ONLY)
    assert Proposal(triggers=[NEW_TICKET])  # a proposal of its own


async def test_accepting_makes_the_ticked_triggers_switched_off(app, cclient):  # noqa: F811
    wf_id = await workflow(cclient)
    p = await proposal(app, cclient, wf_id, NEW_TICKET, WEEKLY)
    assert [t["title"] for t in p["triggers"]] == ["Zendesk: New ticket", "On a schedule: 0 8 * * 1 (Europe/Berlin)"]
    assert await made(app, wf_id) == []  # a proposal makes nothing
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{p['id']}/accept"
    r = await cclient.post(url, json={"triggers": [2]}, headers={"If-Match": "1"})
    assert r.status_code == 422 and "2 triggers" in r.text and await made(app, wf_id) == []
    r = await cclient.post(url, json={"triggers": [0]}, headers={"If-Match": "9"})
    assert r.status_code == 409 and await made(app, wf_id) == []  # all or nothing
    r = await cclient.post(url, json={"triggers": [0]}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    (trig,) = await made(app, wf_id)
    assert (trig.kind, trig.enabled, trig.config["trigger"]) == ("app", False, "new_ticket")
    async with app.state.db.sessionmaker() as s:
        log = (await s.scalars(select(AuditLog).where(AuditLog.action == "accept_proposal"))).one()
    assert log.detail["triggers"] == [trig.id]


async def test_the_next_turn_keeps_an_open_proposals_triggers(app, cclient):  # noqa: F811
    wf_id = await workflow(cclient)
    await proposal(app, cclient, wf_id, NEW_TICKET)
    script(app, call("propose_changes", summary="And note it", commands=[NOTE, {"op": "Connect", "edge": {
        "id": "e_note", "kind": "flow", "source": {"node": "n_greet"}, "target": {"node": "n_note"}}}]),
        call("propose_triggers", triggers=[WEEKLY]), "Done.")  # fmt: skip
    (event,) = of(await ask(cclient, wf_id, "and note it on the ticket"), "proposal")
    assert [t["kind"] for t in event["proposal"]["triggers"]] == ["app", "cron"]
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{event['proposal']['id']}/accept"
    r = await cclient.post(url, json={}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    assert [(t.kind, t.enabled) for t in await made(app, wf_id)] == [("app", False), ("cron", False)]
    steps = {n["id"]: n for n in r.json()["workflow"]["ir"]["nodes"]}
    assert steps["n_note"]["config"]["identity"] == "auto"


async def test_a_viewer_asks_but_cannot_have_a_trigger_made(app, cclient):  # noqa: F811
    wf_id = await workflow(cclient)
    p = await proposal(app, cclient, wf_id, NEW_TICKET)
    r = await cclient.put("/v1/org/members", json={"email": "bob@example.com", "role": "viewer"}, headers=ALICE)
    assert r.status_code == 200, r.text
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{p['id']}/accept"
    r = await cclient.post(url, json={}, headers={"If-Match": "1"})
    assert r.status_code == 403 and await made(app, wf_id) == []
    r = await cclient.post(f"/v1/workflows/{wf_id}/copilot/messages", json={"text": "add it", "mode": "build"})
    assert r.status_code == 403


async def test_a_form_whose_fields_are_objects_is_read(app, cclient):  # noqa: F811
    """The way models write a form; four tries in a row were refused for it with "should be a valid string"."""
    ctx = await context(app, await workflow(cclient))
    asked = {"name": "who", "label": "Your name", "type": "string", "required": True}
    form = {"kind": "form", "config": {"title": "Contact", "fields": [asked]}}
    out = await run_tool(ctx, "propose_triggers", {"triggers": [form]}, ["propose_triggers"])
    assert out["ok"], out
    config = ctx.proposal.triggers[-1]["config"]
    assert (config["fields"], config["labels"], config["required"]) == (["who"], {"who": "Your name"}, ["who"])
