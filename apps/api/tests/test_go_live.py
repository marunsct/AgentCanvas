"""HELP-8 Go-live checklist: what is left before a workflow does its job on its own, each check with why and a fix,
and the one-click fixes (turn the triggers on, send failures to me, save the last good run as a test). The model
check is answered by a stand-in here: no test calls a model server."""

from __future__ import annotations

import re

import pytest
from sqlalchemy import select
from test_approvers import _member
from test_publish import make_greeter
from test_recipes import smtp_server  # noqa: F401 - fixture: a server with a mail server
from test_roles import act_as, as_role  # noqa: F401 - fixture: act with another role
from test_templates import demo_resources
from test_versions import edit_node

from agentcanvas.api.deps import current_user
from agentcanvas.api.v1 import model_choices
from agentcanvas.db.models import AppUser, OrgNotifier, RunNotifyRule, Trigger

P = "/v1/projects/prj_default"


@pytest.fixture
def health(monkeypatch):
    """The model check's answer, without asking any provider or model server."""
    said = {"status": "ready", "detail": "the key is set"}
    asked: list[str] = []

    async def fake(request, project_id, model, base_url=None, own_key=False):
        asked.append(model)
        return model_choices.ModelHealth(model=model, **said)

    monkeypatch.setattr(model_choices, "model_health", fake)
    return said, asked


def _by_id(out: dict) -> dict[str, dict]:
    return {c["id"]: c for c in out["checks"]}


async def _go_live(api, wf: str) -> dict:
    r = await api.get(f"/v1/workflows/{wf}/go-live")
    assert r.status_code == 200, r.text
    return r.json()


async def _wizard(api, key: str = "approve_requests", **answers) -> str:
    r = await api.post(f"{P}/recipes/{key}/apply", json={"answers": answers})
    assert r.status_code == 201, r.text
    return r.json()["workflow_id"]


async def test_a_new_wizard_workflow_says_what_is_left_and_how(app, api_client, health, smtp_server):  # noqa: F811
    wf = await _wizard(api_client, alert_to="ops@example.com")
    out = await _go_live(api_client, wf)
    checks = _by_id(out)
    assert list(checks) == ["model", "connections", "sample_run", "tests", "approvals", "approver_notices",
                            "ai_notice", "spend_cap", "alerts", "published", "trigger"]  # fmt: skip
    assert checks["model"]["status"] == "ok" and health[1] == ["anthropic:claude-haiku-5-5"]
    assert checks["approvals"]["status"] == "ok" and checks["ai_notice"]["status"] == "ok"
    assert checks["alerts"]["status"] == "ok" and "ops@example.com" in checks["alerts"]["why"]
    assert checks["tests"]["status"] == "ok"  # the wizard saved its sample
    assert checks["sample_run"] == {**checks["sample_run"], "status": "todo", "fix": {
        "kind": "open", "label": "Run the sample", "to": "run", "edit": None}}  # fmt: skip
    assert checks["published"]["fix"]["to"] == "publish:api"
    assert checks["trigger"]["status"] == "todo" and checks["trigger"]["fix"]["kind"] == "action"
    # it sends e-mail through the server's mail server, which this one has
    assert checks["connections"]["status"] == "ok"
    spend = checks["spend_cap"]
    assert spend["status"] == "todo" and spend["fix"]["kind"] == "edit"
    assert spend["fix"]["edit"] == {"op": "UpdateSettings", "patch": {"budget": {"daily_max_cost_usd": 10.0}}}
    assert not out["ready"] and out["total"] == 11 and out["done"] == 7

    # the spending fix is an ordinary edit, which the editor applies
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    r = await api_client.post(f"/v1/workflows/{wf}/commands", json={"commands": [spend["fix"]["edit"]]},
                              headers={"If-Match": str(cur["version"])})  # fmt: skip
    assert r.status_code == 200, r.text
    assert _by_id(await _go_live(api_client, wf))["spend_cap"]["status"] == "ok"


async def test_a_model_without_its_key_is_in_the_way(app, api_client, health):
    health[0].update(status="no_key", detail="ANTHROPIC_API_KEY is not set: add it in Settings > Secrets")
    model = _by_id(await _go_live(api_client, await _wizard(api_client)))["model"]
    assert model["status"] == "todo" and "ANTHROPIC_API_KEY" in model["why"]
    assert model["fix"]["to"] == "/settings/secrets"
    health[0].update(status="unknown", detail="the server answers but does not list it")
    assert _by_id(await _go_live(api_client, await _wizard(api_client)))["model"]["status"] == "warn"


async def test_turning_the_trigger_on_runs_the_published_version(app, api_client, health):
    wf = await _wizard(api_client)
    app.state.resources_factory = lambda thread_id, w: demo_resources(app)  # publishing runs its saved test
    pub = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert pub.status_code == 200, pub.text
    dep = pub.json()["deployment"]["id"]
    checks = _by_id(await _go_live(api_client, wf))
    assert checks["published"]["status"] == "ok" and "published version" in checks["trigger"]["fix"]["label"]
    r = await api_client.post(f"/v1/workflows/{wf}/go-live/trigger/fix")
    assert r.status_code == 200, r.text
    assert _by_id(r.json())["trigger"] == {**_by_id(r.json())["trigger"], "status": "ok", "why": "Starts on its form."}
    async with app.state.db.sessionmaker() as s:
        t = (await s.scalars(select(Trigger).where(Trigger.workflow_id == wf))).one()
    assert t.enabled and t.deployment_id == dep
    assert (await api_client.post(f"/v1/workflows/{wf}/go-live/trigger/fix")).status_code == 422  # on already
    # a change to the draft after publishing is worth a look
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    edit = {"op": "UpdateSettings", "patch": {"budget": {"daily_max_cost_usd": 5}}}
    await api_client.post(f"/v1/workflows/{wf}/commands", json={"commands": [edit]},
                          headers={"If-Match": str(cur["version"])})  # fmt: skip
    assert _by_id(await _go_live(api_client, wf))["published"]["status"] == "warn"


async def test_failures_go_to_me_in_one_click(app, api_client, health, smtp_server):  # noqa: F811
    wf = await _wizard(api_client)
    alerts = _by_id(await _go_live(api_client, wf))["alerts"]
    assert alerts["status"] == "todo" and alerts["fix"] == {
        "kind": "action", "label": "Send failures to dev@localhost", "to": None, "edit": None}  # fmt: skip
    r = await api_client.post(f"/v1/workflows/{wf}/go-live/alerts/fix")
    assert r.status_code == 200 and _by_id(r.json())["alerts"]["status"] == "ok"
    async with app.state.db.sessionmaker() as s:
        rule = (await s.scalars(select(RunNotifyRule).where(RunNotifyRule.workflow_id == wf))).one()
    assert rule.channel == "email" and rule.target_hint == "dev@localhost" and "failure" in rule.events


async def test_without_a_mail_server_the_alert_fix_leads_to_the_settings(api_client, health):
    alerts = _by_id(await _go_live(api_client, await _wizard(api_client)))["alerts"]
    assert alerts["fix"]["kind"] == "open" and alerts["fix"]["to"] == "publish:notify"


async def test_the_last_good_run_becomes_a_test(app, api_client, health):
    wf = await make_greeter(api_client)
    checks = _by_id(await _go_live(api_client, wf))
    assert checks["tests"]["fix"]["kind"] == "open" and checks["sample_run"]["status"] == "todo"
    assert checks["model"]["status"] == "skip" and checks["approvals"]["status"] == "skip"
    app.state.resources_factory = lambda thread_id, w: demo_resources(app)
    await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}})
    checks = _by_id(await _go_live(api_client, wf))
    assert re.search(r"\d\d:\d\d UTC", checks["sample_run"]["why"]), checks["sample_run"]["why"]
    assert checks["sample_run"]["status"] == "ok" and checks["tests"]["fix"]["kind"] == "action"
    # whose clock it is, too
    assert re.fullmatch(r"The last run worked: \d{4}-\d\d-\d\d \d\d:\d\d UTC\.", checks["sample_run"]["why"])
    r = await api_client.post(f"/v1/workflows/{wf}/go-live/tests/fix")
    assert r.status_code == 200, r.text
    assert _by_id(r.json())["tests"]["status"] == "ok"
    cases = (await api_client.get(f"/v1/workflows/{wf}/test-cases")).json()
    assert [c["name"] for c in cases] == ["The sample run"] and cases[0]["input"] == {"who": "Ada"}


async def test_ai_text_sent_without_approval_is_in_the_way(app, api_client, health):
    wf = await make_greeter(api_client)
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    ir = cur["ir"]
    model = {"model": "anthropic:claude-haiku-5-5"}
    ir["resources"] = [{"id": "r_m", "type": "model.chat", "name": "m", "config": model}]
    ir["nodes"] = [
        {"id": "n_w", "type": "core.llm", "name": "write",
         "config": {"prompt": "Write to {{ state.who }}", "output": "out"}},
        {"id": "n_s", "type": "action.email", "name": "send", "config": {"to": "a@example.com", "subject": "Hi",
         "body": "{{ state.out }}", "output": "sent"}},
    ]  # fmt: skip
    ir["state"]["channels"].append({"name": "sent"})
    ir["edges"] = [
        {"id": "e1", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_w"}},
        {"id": "e2", "kind": "flow", "source": {"node": "n_w"}, "target": {"node": "n_s"}},
        {"id": "e3", "kind": "flow", "source": {"node": "n_s"}, "target": {"node": "END"}},
        {"id": "w1", "kind": "wiring", "source": {"node": "r_m"}, "target": {"node": "n_w", "port": "model"}},
    ]  # fmt: skip
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
    assert r.status_code == 200, r.text
    checks = _by_id(await _go_live(api_client, wf))
    assert checks["approvals"]["status"] == "todo" and checks["approvals"]["fix"]["to"] == "node:n_s"
    assert checks["ai_notice"]["status"] == "warn"
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()  # an approval nobody looks at is no approval
    ir = cur["ir"]
    ir["state"]["channels"].append({"name": "approved"})
    ir["nodes"].append({"id": "n_ok", "type": "core.approval", "name": "ask",
                        "config": {"show": "out", "output": "approved"}})  # fmt: skip
    ir["edges"][1]["target"]["node"] = "n_ok"
    ir["edges"].append({"id": "e4", "kind": "flow", "source": {"node": "n_ok"}, "target": {"node": "n_s"}})
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
    assert r.status_code == 200, r.text
    checks = _by_id(await _go_live(api_client, wf))
    assert checks["approvals"]["status"] == "todo" and "even when the person rejects" in checks["approvals"]["why"]
    assert checks["ai_notice"]["status"] == "warn"
    # and with no mail server the e-mail could not go at all
    assert checks["connections"]["status"] == "todo" and checks["connections"]["fix"]["to"] == "node:n_s"


async def test_a_workflow_that_asks_nobody_does_not_claim_a_person_approves(api_client, health):
    """The wizard for form submissions said "a person approves" and "no step waits for a person" at once."""
    checks = _by_id(await _go_live(api_client, await _wizard(api_client, "form_submissions")))
    assert checks["approver_notices"]["status"] == "skip" and checks["approvals"]["status"] == "ok", checks
    assert checks["ai_notice"]["why"] == "Nothing an AI wrote is sent to people outside."


async def test_a_docs_wizard_says_where_people_ask(app, api_client, health):
    assert (await api_client.post(f"{P}/knowledge", json={"sample": "handbook"})).status_code == 201
    wf = await _wizard(api_client, "docs_answers", knowledge_base="handbook", where="website")
    checks = _by_id(await _go_live(api_client, wf))
    assert checks["share"]["status"] == "todo" and checks["share"]["fix"]["to"] == "publish:share:website"
    assert "publish it first" in checks["share"]["why"]  # said after publishing too, it read as if that had failed
    assert checks["trigger"]["status"] == "ok" and checks["ai_notice"]["status"] == "ok"


async def test_a_viewer_reads_the_checklist_but_fixes_nothing(app, api_client, health, as_role):  # noqa: F811
    wf = await _wizard(api_client)
    as_role("viewer")
    assert (await api_client.get(f"/v1/workflows/{wf}/go-live")).status_code == 200
    assert (await api_client.post(f"/v1/workflows/{wf}/go-live/trigger/fix")).status_code == 403
    as_role("admin")
    assert (await api_client.post(f"/v1/workflows/{wf}/go-live/model/fix")).status_code == 404


async def test_the_copilot_reads_the_checklist(app, api_client, health):
    """Ask mode's `go_live_check` gets the same list as the Publish drawer (and nothing to change)."""
    import json

    from langchain_core.messages import AIMessage

    from agentcanvas.adapters.langchain.testing import DemoResources, ToolFakeModel
    from agentcanvas.copilot.tools import READ_ONLY, ToolContext, run_tool

    assert "go_live_check" in READ_ONLY
    wf = await _wizard(api_client)
    seen: list = []

    class Recording(ToolFakeModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            seen.append([str(m.content) for m in messages if m.type == "tool"])
            return super()._generate(messages, stop, run_manager, **kwargs)

    replies = [
        AIMessage(content="", tool_calls=[{"name": "go_live_check", "args": {}, "id": "c_1"}]),
        AIMessage(content="Publish it and turn its form on."),
    ]
    app.state.resources_factory = lambda thread_id, w: DemoResources(
        overrides={"copilot": Recording(messages=iter(replies), disable_streaming=True)}
    )
    r = await api_client.post(f"/v1/workflows/{wf}/copilot/messages", json={"text": "can it go live?", "mode": "ask"})
    assert r.status_code == 200, r.text
    read = json.loads(next(x for x in seen[-1] if "checks" in x))
    assert read["ok"] and {c["id"] for c in read["checks"]} >= {"model", "published", "trigger"}
    assert read["checks"] == (await _go_live(api_client, wf))["checks"]
    ctx = ToolContext(None, None, {}, None)  # type: ignore[arg-type] - no project here (the eval harness)
    assert not (await run_tool(ctx, "go_live_check", {}, ["go_live_check"]))["ok"]


# ------------------------------------------------------------------------ the people who approve are told (N5) ---
NOTICES = "approver_notices"


async def _silent(app) -> None:
    """An organisation from before notifications started on: no channel."""
    async with app.state.db.sessionmaker() as s:
        await s.delete(await s.get(OrgNotifier, "org_default"))
        await s.commit()


async def _own_email(app, user_id: str) -> bool:
    async with app.state.db.sessionmaker() as s:
        return bool(((await s.get(AppUser, user_id)).preferences or {}).get("approval_email"))


async def test_a_new_organisation_tells_its_approvers(api_client, health, smtp_server):  # noqa: F811
    check = _by_id(await _go_live(api_client, await _wizard(api_client)))[NOTICES]
    assert check["status"] == "ok" and check["fix"] is None and "e-mail" in check["why"]


async def test_an_admin_tells_everyone_who_approves_in_one_click(app, api_client, health, smtp_server):  # noqa: F811
    await _silent(app)
    await _member(app, "usr_lee", "lee@example.com", "reviewer")
    wf = await _wizard(api_client)
    check = _by_id(await _go_live(api_client, wf))[NOTICES]
    assert check["status"] == "todo" and "nobody is told: 2 people may decide it" in check["why"]
    assert check["fix"]["kind"] == "action" and check["fix"]["label"] == "E-mail everyone who may decide"
    async with app.state.db.sessionmaker() as s:
        assert await s.get(OrgNotifier, "org_default") is None  # looking changes nothing
    r = await api_client.post(f"/v1/workflows/{wf}/go-live/{NOTICES}/fix")
    assert r.status_code == 200 and _by_id(r.json())[NOTICES]["status"] == "ok", r.text
    async with app.state.db.sessionmaker() as s:
        row = await s.get(OrgNotifier, "org_default")
        assert row.email and not row.actions and not row.digest and row.updated_by == "usr_dev"
    assert not await _own_email(app, "usr_dev")


async def test_someone_who_is_no_admin_tells_only_themselves(app, api_client, health, smtp_server):  # noqa: F811
    await _silent(app)
    await _member(app, "usr_bo", "bo@example.com", "builder")
    wf = await _wizard(api_client)
    act_as(app, "builder", "usr_bo")
    try:
        check = _by_id(await _go_live(api_client, wf))[NOTICES]
        assert check["fix"] == {"kind": "action", "label": "E-mail me when something waits", "to": None, "edit": None}
        r = await api_client.post(f"/v1/workflows/{wf}/go-live/{NOTICES}/fix")
        assert r.status_code == 200, r.text
        done = _by_id(r.json())[NOTICES]
        assert done["status"] == "ok" and "1 person" in done["why"]
    finally:
        app.dependency_overrides.pop(current_user, None)
    assert await _own_email(app, "usr_bo") and not await _own_email(app, "usr_dev")
    async with app.state.db.sessionmaker() as s:
        assert await s.get(OrgNotifier, "org_default") is None  # the organisation's own choice is an admin's


async def test_a_step_only_an_absent_person_may_decide_leads_to_the_step(api_client, health, smtp_server):  # noqa: F811
    wf = await _wizard(api_client)
    doc = (await api_client.get(f"/v1/workflows/{wf}")).json()["ir"]
    step = next(n for n in doc["nodes"] if n["type"] == "core.approval")
    await edit_node(api_client, wf, step["id"], approvers={"people": ["gone@example.com"]})
    check = _by_id(await _go_live(api_client, wf))[NOTICES]
    assert check["status"] == "todo" and "gone@example.com" in check["why"]
    assert check["fix"]["kind"] == "open" and check["fix"]["to"] == f"node:{step['id']}"


async def test_without_a_mail_server_the_fix_opens_the_notification_settings(app, api_client, health):
    await _member(app, "usr_lee", "lee@example.com", "reviewer")
    wf = await _wizard(api_client)
    check = _by_id(await _go_live(api_client, wf))[NOTICES]
    assert check["fix"]["to"] == "/settings/notifications" and "no mail server" in check["why"]
    assert (await api_client.post(f"/v1/workflows/{wf}/go-live/{NOTICES}/fix")).status_code == 409
    await api_client.put("/v1/me/preferences", json={"locale": "de"})
    german = await _go_live(api_client, wf)
    assert _by_id(german)[NOTICES]["title"] == "Wer genehmigt, wird benachrichtigt"


async def test_the_whole_checklist_is_in_the_readers_language(app, api_client, health, smtp_server):  # noqa: F811
    """P1: ten of eleven checks used to be English inside a German page. No title, reason or button may stay so."""
    wf = await _wizard(api_client)
    english = await _go_live(api_client, wf)
    await api_client.put("/v1/me/preferences", json={"locale": "de"})
    german = _by_id(await _go_live(api_client, wf))
    for c in english["checks"]:
        g = german[c["id"]]
        assert g["title"] != c["title"] and g["why"] != c["why"], c["id"]
        assert (g["status"], bool(g["fix"])) == (c["status"], bool(c["fix"]))
        if c["fix"]:
            assert g["fix"]["label"] != c["fix"]["label"] and g["fix"]["edit"] == c["fix"]["edit"]
    assert german["trigger"]["title"] == "Etwas startet es"
    assert german["spend_cap"]["fix"]["label"] == "Auf 10 USD pro Tag begrenzen"
    assert german["trigger"]["why"] == "1 Auslöser, ausgeschaltet."


async def test_a_workflow_that_asks_nobody_skips_the_check(api_client, health):
    assert _by_id(await _go_live(api_client, await make_greeter(api_client)))[NOTICES]["status"] == "skip"
