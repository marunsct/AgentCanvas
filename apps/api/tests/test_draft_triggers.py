"""N1 of the 2026-12-25 re-review: a trigger that names no environment runs the draft, past every gate, approval and
environment policy. New ones must name one where release rules exist; an organisation may stop them all; those made
before keep running, are listed, and are bound in one step."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from test_datasets import new_dataset
from test_org_scope import act_as_b, org_b  # noqa: F401 - fixture
from test_publish import make_greeter, set_greeting

from agentcanvas.db.models import Trigger

P = "/v1/projects/prj_default"

CRON = {"kind": "cron", "config": {"schedule": "* * * * *", "input": {"who": "Ada"}}}


async def _trigger(api, wf: str, status: int = 201, **body: Any) -> dict:
    r = await api.post(f"/v1/workflows/{wf}/triggers", json={**CRON, **body})
    assert r.status_code == status, r.text
    return r.json()


async def _publish(api, wf: str, env: str = "prod") -> str:
    r = await api.post(f"/v1/workflows/{wf}/publish", json={"environment": env})
    assert r.status_code == 200, r.text
    return r.json()["deployment"]["id"]


async def _rule(api, env: str = "prod", **body: Any) -> None:
    r = await api.put(f"/v1/org/environments/{env}/rule", json=body)
    assert r.status_code == 200, r.text


async def _fire(app, minutes: int = 0) -> list[str]:
    started = await app.state.cron.tick(datetime.now(UTC) + timedelta(minutes=minutes))
    for rid in started:
        await asyncio.wait_for(app.state.runner.handles[rid].done.wait(), 10)
    return started


async def _said(app, api, run_id: str) -> str:
    thread = app.state.runner.handles[run_id].thread_id
    return (await api.get(f"/v1/threads/{thread}")).json()["values"]["out"]


@pytest.mark.parametrize("rule", ["approvals", "promoted", "gate"])
async def test_a_new_trigger_names_an_environment_where_release_rules_exist(api_client, rule):
    wf = await make_greeter(api_client)
    before = await _trigger(api_client, wf)  # no rule yet: the draft, as always
    assert before["environment"] is None
    if rule == "gate":
        ds = await new_dataset(api_client, wf)
        body = {"name": "exact", "kind": "exact", "config": {}}
        await api_client.post(f"/v1/workflows/{wf}/evaluators", json=body)
        r = await api_client.put(f"/v1/workflows/{wf}/gates/prod", json={"dataset_id": ds["id"]})
        assert r.status_code == 200, r.text
    else:
        await _rule(api_client, **({"required_approvals": 1} if rule == "approvals" else {"must_come_from": "dev"}))
    refused = await _trigger(api_client, wf, 422)
    assert "names the environment" in refused["detail"] and "publish the workflow first" in refused["detail"]
    assert "prod has a release" in refused["detail"] and refused["environments"] == []
    dep = await _publish(api_client, wf, "dev")
    refused = await _trigger(api_client, wf, 422)
    assert "choose one: dev" in refused["detail"]
    assert "publish it there first" in (await _trigger(api_client, wf, 422, environment="prod"))["detail"]
    made = await _trigger(api_client, wf, environment="dev")
    assert made["deployment_id"] == dep and made["environment"] == "dev"
    said = (await api_client.get(f"/v1/workflows/{wf}/trigger-rule")).json()
    assert said["needs_environment"] and [e["environment"] for e in said["environments"]] == ["dev"]
    # switching one on again is starting it: it names an environment too, and unbinding is refused
    assert (await api_client.patch(f"/v1/triggers/{before['id']}", json={"enabled": False})).status_code == 200
    again = await api_client.patch(f"/v1/triggers/{before['id']}", json={"enabled": True})
    assert again.status_code == 422 and "names the environment" in again.json()["detail"]
    both = await api_client.patch(f"/v1/triggers/{before['id']}", json={"enabled": True, "environment": "dev"})
    assert both.status_code == 200 and both.json()["deployment_id"] == dep
    back = await api_client.patch(f"/v1/triggers/{before['id']}", json={"environment": None})
    assert back.status_code == 422


async def test_a_trigger_from_before_the_rule_keeps_running_and_is_bound_in_one_step(app, api_client):
    wf = await make_greeter(api_client)
    old = await _trigger(api_client, wf)
    await _publish(api_client, wf)
    await _rule(api_client, required_approvals=1)
    await set_greeting(api_client, wf, "Unreviewed")
    (first,) = await _fire(app)
    assert await _said(app, api_client, first) == "Unreviewed Ada"  # as before the upgrade
    (listed,) = (await api_client.get("/v1/org/draft-triggers")).json()
    assert listed["id"] == old["id"] and listed["workflow_name"] == "Greeter" and listed["enabled"]
    assert [e["environment"] for e in listed["environments"]] == ["prod"]
    r = await api_client.patch(f"/v1/triggers/{old['id']}", json={"environment": "prod"})
    assert r.status_code == 200 and r.json()["environment"] == "prod", r.text
    assert (await api_client.get("/v1/org/draft-triggers")).json() == []
    (second,) = await _fire(app, minutes=1)
    assert await _said(app, api_client, second) == "Hello Ada"  # what was released, not the draft


async def test_an_organisation_stops_every_trigger_on_a_draft(app, api_client):
    wf = await make_greeter(api_client)
    old = await _trigger(api_client, wf)
    r = await api_client.put("/v1/org/settings", json={"limits": {"draft_triggers": "no_new"}})
    assert r.status_code == 200, r.text
    assert "no new trigger" in (await _trigger(api_client, wf, 422))["detail"]
    assert len(await _fire(app)) == 1  # no_new leaves the ones there are
    await api_client.put("/v1/org/settings", json={"limits": {"draft_triggers": "never"}})
    assert await _fire(app, minutes=1) == []
    (shown,) = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()
    assert "lets no trigger run a draft" in shown["last_error"]
    await _publish(api_client, wf)
    await api_client.patch(f"/v1/triggers/{old['id']}", json={"environment": "prod"})
    assert len(await _fire(app, minutes=2)) == 1


async def test_the_server_sets_the_least_an_organisation_may_ask(app, api_client):
    app.state.settings.draft_triggers = "no_new"
    wf = await make_greeter(api_client)
    assert "no new trigger" in (await _trigger(api_client, wf, 422))["detail"]
    r = await api_client.put("/v1/org/settings", json={"limits": {"draft_triggers": "unless_rules"}})
    assert r.status_code == 422 and "stricter, not looser" in r.json()["detail"]


async def test_go_live_shows_a_trigger_on_the_draft_and_binds_it(app, api_client):
    wf = await make_greeter(api_client)
    on = await _trigger(api_client, wf)
    async with app.state.db.sessionmaker() as s:  # another, switched off on purpose
        s.add(Trigger(id="trg_off", workflow_id=wf, kind="cron", config=CRON["config"], enabled=False))
        await s.commit()
    await _publish(api_client, wf)
    await _rule(api_client, required_approvals=1)

    async def check() -> dict:
        out = (await api_client.get(f"/v1/workflows/{wf}/go-live")).json()
        return next(c for c in out["checks"] if c["id"] == "trigger")

    said = await check()
    assert said["status"] == "todo" and "past your release rules" in said["why"]
    assert said["fix"]["kind"] == "action" and said["fix"]["label"] == "Run what prod serves"
    assert (await api_client.post(f"/v1/workflows/{wf}/go-live/trigger/fix")).status_code == 200
    rows = {t["id"]: t for t in (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()}
    assert rows[on["id"]]["environment"] == "prod" and not rows["trg_off"]["enabled"]
    assert (await check())["status"] == "ok"


async def test_a_policy_for_draft_covers_a_triggers_run_of_the_draft(app, api_client):
    wf = await make_greeter(api_client)
    body = {"name": "No greeters", "scope": "workflow", "require": "false", "environments": ["prod"]}
    pol = (await api_client.post("/v1/org/policies", json=body)).json()
    await _trigger(api_client, wf)
    assert len(await _fire(app)) == 1  # for prod only: the draft goes past it
    r = await api_client.put(f"/v1/org/policies/{pol['id']}", json={**body, "environments": ["prod", "draft"]})
    assert r.status_code == 200, r.text
    assert await _fire(app, minutes=1) == []
    (shown,) = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()
    assert "No greeters" in shown["last_error"]


async def test_an_event_handler_names_the_environment_it_starts(app, api_client):
    wf = await make_greeter(api_client)
    await _publish(api_client, wf)
    await set_greeting(api_client, wf, "Unreviewed")
    events = app.state.events
    act = {"action": "start_workflow", "workflow": wf, "input": {"who": "Ada"}}

    async def said(action: dict) -> str:
        (rid,) = await events._perform("prj_default", action, None, 0)
        await asyncio.wait_for(app.state.runner.handles[rid].done.wait(), 10)
        return await _said(app, api_client, rid)

    assert await said(act) == "Unreviewed Ada"
    assert await said({**act, "environment": "prod"}) == "Hello Ada"
    await api_client.put("/v1/org/settings", json={"limits": {"draft_triggers": "never"}})
    with pytest.raises(Exception, match="lets no trigger run a draft"):
        await said(act)
    assert await said({**act, "environment": "prod"}) == "Hello Ada"


HANDLER = """from agentcanvas.sdk import on

@on("lead.created")
def greet(event, act):
    act.start_workflow("Greeter", input={{"who": event.data["name"]}}{more})
"""


async def _handler(api, name: str = "leads", more: str = "") -> None:
    r = await api.put(f"{P}/files/events/{name}.py", json={"content": HANDLER.format(more=more)})
    assert r.status_code == 200, r.text


async def _event(app, api) -> dict[str, list[str]]:
    """{handler: what its run said, or the error} for one event."""
    out: dict[str, list[str]] = {}
    r = (await api.post(f"{P}/events", json={"type": "lead.created", "data": {"name": "Ada"}})).json()
    for h in r["handlers"]:
        for rid in h["runs"]:
            await asyncio.wait_for(app.state.runner.handles[rid].done.wait(), 10)
        out[h["handler"].split(":")[0]] = [await _said(app, api, rid) for rid in h["runs"]] or [h["error"]]
    return out


@pytest.mark.parametrize("why", ["rule", "no_new"])
async def test_a_new_handler_names_an_environment_where_a_new_trigger_must(app, api_client, why):
    wf = await make_greeter(api_client)
    await _publish(api_client, wf)
    await set_greeting(api_client, wf, "Unreviewed")
    await _handler(api_client, "old")
    assert await _event(app, api_client) == {"events.old": ["Unreviewed Ada"]}  # nothing asks for an environment
    if why == "rule":
        await _rule(api_client, required_approvals=1)
    else:
        await api_client.put("/v1/org/settings", json={"limits": {"draft_triggers": "no_new"}})
    await _handler(api_client, "new")
    said = await _event(app, api_client)
    assert said["events.old"] == ["Unreviewed Ada"]  # as a trigger from before the rule
    assert (
        "names the environment it runs here" in said["events.new"][0] and 'environment="prod"' in said["events.new"][0]
    )
    await _handler(api_client, "new", ', environment="prod"')
    await _handler(api_client, "old", " ")  # changed: it counts as new
    said = await _event(app, api_client)
    assert said["events.new"] == ["Hello Ada"] and "names the environment" in said["events.old"][0]


async def test_the_handlers_of_a_project_from_before_go_on(app, api_client):
    from agentcanvas.db.models import Project

    wf = await make_greeter(api_client)
    await _publish(api_client, wf)
    await _handler(api_client, "old")
    await _rule(api_client, required_approvals=1)
    async with app.state.db.sessionmaker() as s:  # as the migration leaves a project that was there
        (await s.get(Project, "prj_default")).draft_handlers = None
        await s.commit()
    app.state.events._noted.clear()
    assert await _event(app, api_client) == {"events.old": ["Hello Ada"]}
    await _handler(api_client, "new")
    said = await _event(app, api_client)
    assert said["events.old"] == ["Hello Ada"] and "names the environment" in said["events.new"][0]


async def test_the_list_is_the_organisations_own(app, api_client, org_b):  # noqa: F811
    wf = await make_greeter(api_client)
    mine = await _trigger(api_client, wf)
    assert [t["id"] for t in (await api_client.get("/v1/org/draft-triggers")).json()] == [mine["id"]]
    act_as_b(app)
    assert (await api_client.get("/v1/org/draft-triggers")).json() == []


async def test_a_manifest_makes_no_trigger_that_goes_past_the_release_rules(api_client):
    """Projects as code: a trigger without an environment is left out of the plan, with why."""
    from test_manifest import apply, export, plan

    wf = await make_greeter(api_client)
    files = await export(api_client)
    files["workflows/greeter/triggers.yaml"] = (
        "- name: nightly\n  kind: cron\n  enabled: true\n  config:\n    schedule: '0 1 * * *'\n"
    )
    await _rule(api_client, required_approvals=1)
    (item,) = [i for i in (await plan(api_client, files))["items"] if i["kind"] == "trigger"]
    assert item["skipped"] and "names no environment (prod has a release rule" in item["skipped"]
    await apply(api_client, files)
    assert (await api_client.get(f"/v1/workflows/{wf}/triggers")).json() == []
    files["workflows/greeter/triggers.yaml"] = files["workflows/greeter/triggers.yaml"].replace("true", "false")
    await apply(api_client, files)
    (made,) = (await api_client.get(f"/v1/workflows/{wf}/triggers")).json()
    assert not made["enabled"] and made["environment"] is None  # off: bound when it is switched on
