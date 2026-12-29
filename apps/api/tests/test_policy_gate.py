"""AIQ-01: the organisation's policies, approved models and approved connectors are checked at every run start (the
editor, a schedule, a webhook, a deployment's API), as each policy's `runtime` says: block refuses the run naming the
policy, warn lets it go on with an `ac.policy` event, off leaves it to the editor and publishing."""

from __future__ import annotations

import json

from owner import migrate, owner_url
from test_publish import bearer, make_greeter
from test_runs_v1 import events
from test_triggers import at, signed

from agentcanvas.ir.models import Workflow
from agentcanvas.validation.allow_lists import AllowLists, check_lists, connector_approved, model_allowed

NEVER = {"name": "No greeters", "scope": "workflow", "require": "false", "description": "greeters are retired"}


async def _policy(api, **body) -> dict:
    r = await api.post("/v1/org/policies", json={**NEVER, **body})
    assert r.status_code == 201, r.text
    return r.json()


async def _draft_run(api, wf: str):
    return await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}})


async def test_a_blocking_policy_refuses_a_draft_run_and_names_the_policy(api_client):
    wf = await make_greeter(api_client)
    assert (await _draft_run(api_client, wf)).status_code == 200
    p = await _policy(api_client)
    assert p["runtime"] == "block"  # new policies block
    refused = await _draft_run(api_client, wf)
    assert refused.status_code == 422, refused.text
    problem = refused.json()
    assert problem["type"].endswith("/policy-refused") and problem["policies"] == ["No greeters"]
    assert "'No greeters'" in problem["detail"] and "greeters are retired" in problem["detail"]
    # off: the editor and publishing only (as before run-start checks)
    off = await api_client.put(f"/v1/org/policies/{p['id']}", json={**NEVER, "runtime": "off"})
    assert off.status_code == 200 and off.json()["runtime"] == "off"
    assert (await _draft_run(api_client, wf)).status_code == 200


async def test_a_warning_policy_lets_the_run_go_on_and_notes_the_breach(api_client):
    wf = await make_greeter(api_client)
    await _policy(api_client, runtime="warn")
    res = await _draft_run(api_client, wf)
    assert res.status_code == 200, res.text
    evs = events(res.text)
    [note] = [e for e in evs if e["type"] == "CUSTOM" and e["name"] == "ac.policy"]
    assert evs[0]["type"] == "RUN_STARTED" and evs[-1]["type"] == "RUN_FINISHED"
    [breach] = note["value"]["breaches"]
    assert breach["policy"] == "No greeters" and breach["mode"] == "warn" and breach["code"] == "E095"
    # a blocking policy at warning severity only warns too
    await _policy(api_client, name="Soft", severity="warning")
    evs = events((await _draft_run(api_client, wf)).text)
    [note] = [e for e in evs if e["type"] == "CUSTOM" and e["name"] == "ac.policy"]
    assert sorted(b["policy"] for b in note["value"]["breaches"]) == ["No greeters", "Soft"]


async def test_a_policy_added_after_publishing_refuses_the_deployments_runs_in_its_environment(api_client):
    wf = await make_greeter(api_client)
    pub = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()
    call = f"/v1/deployments/{pub['deployment']['id']}/runs/wait"
    key = bearer(pub["api_key"])
    assert (await api_client.post(call, json={"input": {"who": "A"}}, headers=key)).status_code == 200
    await _policy(api_client, environments=["prod"])
    refused = await api_client.post(call, json={"input": {"who": "B"}}, headers=key)
    assert refused.status_code == 422 and refused.json()["type"].endswith("/policy-refused")
    assert "No greeters" not in refused.text  # the caller is no member: the Live page below names the policy
    assert (await _draft_run(api_client, wf)).status_code == 200  # a prod-only policy: the draft still runs
    # the Live page says the published version no longer passes
    [live] = (await api_client.get("/v1/projects/prj_default/live")).json()
    [drift] = live["deployments"][0]["policy_drift"]
    assert drift["policy"] == "No greeters" and drift["mode"] == "block"


async def test_a_schedule_and_a_webhook_are_refused_by_a_blocking_policy(app, api_client):
    wf = await make_greeter(api_client)
    cron = await api_client.post(f"/v1/workflows/{wf}/triggers",
                                 json={"kind": "cron", "config": {"schedule": "* * * * *"}})  # fmt: skip
    hook = (await api_client.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook", "config": {}})).json()
    await _policy(api_client)
    assert await app.state.cron.tick(at("2026-10-06T09:00")) == []
    [trig] = [t for t in (await api_client.get(f"/v1/workflows/{wf}/triggers")).json() if t["id"] == cron.json()["id"]]
    assert "No greeters" in trig["last_error"] and trig["failures"] == 1
    body = json.dumps({"who": "x"}).encode()
    res = await api_client.post(hook["url"], content=body, headers=signed(hook["secret"], body))
    assert res.status_code == 422 and "No greeters" not in res.text  # the sender is told less, the trigger says why
    [trig] = [t for t in (await api_client.get(f"/v1/workflows/{wf}/triggers")).json() if t["id"] == hook["id"]]
    assert "No greeters" in trig["last_error"]


async def test_the_gate_reads_changed_rules_at_once_on_this_server(app, api_client):
    """The gate keeps results per rules revision: switching a policy off is seen by the next run start."""
    wf = await make_greeter(api_client)
    p = await _policy(api_client)
    assert (await _draft_run(api_client, wf)).status_code == 422
    app.state.policy_gate.ttl = 3600  # as on a server: rules are kept, a save on this server forgets them
    assert (await _draft_run(api_client, wf)).status_code == 422
    await api_client.put(f"/v1/org/policies/{p['id']}", json={**NEVER, "enabled": False})
    assert (await _draft_run(api_client, wf)).status_code == 200
    await api_client.put(f"/v1/org/policies/{p['id']}", json={**NEVER})
    assert (await _draft_run(api_client, wf)).status_code == 422
    await api_client.delete(f"/v1/org/policies/{p['id']}")
    assert (await _draft_run(api_client, wf)).status_code == 200


# ------------------------------------------------------------------------------------- approved lists ----
def _wf(*resources: dict) -> Workflow:
    return Workflow.model_validate({
        "id": "wf_l", "name": "L", "nodes": [], "edges": [], "resources": list(resources),
    })  # fmt: skip


MODEL = {"id": "r_m", "type": "model.chat", "name": "writer",
         "config": {"model": "openai:gpt-5", "fallbacks": ["anthropic:claude-haiku-5-5"]}}  # fmt: skip
REMOTE = {"id": "r_mcp", "type": "mcp.server", "name": "crm", "config": {"url": "https://mcp.crm.example.com/mcp"}}
GITHUB = {"id": "r_gh", "type": "mcp.server", "name": "gh", "config": {"url": "https://api.githubcopilot.com/mcp/"}}


def test_models_match_exactly_or_by_prefix():
    assert model_allowed("anthropic:claude-sonnet-5-5", ["anthropic:*"])
    assert model_allowed("OpenAI:GPT-5", ["openai:gpt-5"])
    assert not model_allowed("openai:gpt-5", ["openai:gpt-4*", "anthropic:*"])
    assert model_allowed("anything:at-all", [])  # no list: everything approved


def test_connectors_match_by_gallery_id_or_host():
    assert connector_approved({"mcp.crm.example.com"}, ["*.example.com"])
    assert not connector_approved({"example.com.evil.net"}, ["*.example.com"])
    assert connector_approved({"github", "api.githubcopilot.com"}, ["github"])
    assert not connector_approved(set(), ["github"])  # a local program that is no gallery entry: never approved


def test_check_lists_names_every_model_a_block_may_call_and_unapproved_connectors():
    lists = AllowLists(models=["anthropic:*"], connectors=["github"])
    found = check_lists(_wf(MODEL, REMOTE, GITHUB), lists)
    assert [(d.code, d.node_id, d.path) for d in found] == [
        ("E098", "r_m", "config.model"),
        ("E099", "r_mcp", None),
    ]
    assert "openai:gpt-5" in found[0].message
    warn = check_lists(_wf(MODEL), lists.model_copy(update={"mode": "warn"}))
    assert [(d.code, d.severity) for d in warn] == [("W098", "warning")]
    sub = {"id": "n_sub", "type": "core.subgraph", "name": "inner",
           "config": {"workflow": {"name": "i", "nodes": [], "edges": [], "resources": [MODEL]}}}  # fmt: skip
    outer = Workflow.model_validate({"id": "wf_o", "name": "O", "nodes": [sub], "edges": [], "resources": []})
    [inner] = check_lists(outer, lists)
    assert inner.node_id == "n_sub" and "'inner/writer'" in inner.message


async def test_approved_models_show_in_the_editor_and_refuse_runs(api_client):
    wf = await make_greeter(api_client)
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    ir = {**cur["ir"], "resources": [{"id": "r_m", "type": "model.chat", "name": "m",
                                       "config": {"model": "fake:scripted"}}]}  # fmt: skip
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
    assert r.status_code == 200, r.text
    assert (await _draft_run(api_client, wf)).status_code == 200
    put = await api_client.put("/v1/org/run-policy", json={"models": ["Anthropic:*"]})
    assert put.status_code == 200, put.text
    saved = put.json()
    assert saved["models"] == ["anthropic:*"] and saved["mode"] == "block" and "github" in saved["gallery"]
    diags = (await api_client.get(f"/v1/workflows/{wf}")).json()["diagnostics"]
    assert "E098" in {d["code"] for d in diags}
    refused = await _draft_run(api_client, wf)
    assert refused.status_code == 422 and refused.json()["policies"] == ["Approved models"]
    published = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert published.status_code == 422
    assert not {c["name"]: c for c in published.json()["checklist"]}["policies"]["ok"]
    await api_client.put("/v1/org/run-policy", json={"mode": "warn"})
    res = await _draft_run(api_client, wf)
    assert res.status_code == 200
    [note] = [e for e in events(res.text) if e["type"] == "CUSTOM" and e["name"] == "ac.policy"]
    assert note["value"]["breaches"][0]["policy"] == "Approved models"
    cleared = await api_client.put("/v1/org/run-policy", json={"models": [], "mode": "block"})
    assert cleared.json()["models"] == []
    assert (await _draft_run(api_client, wf)).status_code == 200


async def test_only_admins_change_the_approved_lists(app, api_client):
    from agentcanvas.api.deps import CurrentUser, current_user

    app.dependency_overrides[current_user] = lambda: CurrentUser(id="u_b", org_id="org_default", role="builder")
    try:
        assert (await api_client.get("/v1/org/run-policy")).status_code == 200
        assert (await api_client.put("/v1/org/run-policy", json={"models": ["x:*"]})).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user, None)


SLACK_STEP = {"id": "n_post", "type": "connector.action", "name": "post",
              "config": {"connector": "slack", "action": "post_message", "identity": "auto",
                         "arguments": {"channel": "C1", "text": "hi"}}}  # fmt: skip
SLACK_APP = {"id": "r_slack", "type": "connector.app", "name": "team_chat", "config": {"connector": "slack"}}


def test_business_apps_off_the_list_are_named_wherever_they_are():
    within = {"name": "i", "nodes": [SLACK_STEP], "edges": [], "resources": [SLACK_APP]}
    inner = {"id": "n_sub", "type": "core.subgraph", "name": "inner", "config": {"workflow": within}}
    off = {**SLACK_STEP, "id": "n_off", "name": "off", "disabled": True}
    unset = {**SLACK_STEP, "id": "n_new", "name": "new", "config": {}}  # just added: nothing chosen yet
    wf = Workflow.model_validate({"id": "wf_a", "name": "A", "nodes": [SLACK_STEP, off, unset, inner], "edges": [],
                                  "resources": [SLACK_APP]})  # fmt: skip
    found = check_lists(wf, AllowLists(connectors=["github"]))
    assert [(d.code, d.node_id) for d in found] == [
        ("E099", "r_slack"), ("E099", "n_post"), ("E099", "n_sub"), ("E099", "n_sub"),
    ]  # fmt: skip
    assert "'post'" in found[1].message and "'slack'" in found[1].message and "inner/team_chat" in found[2].message
    assert {d.code for d in check_lists(wf, AllowLists(connectors=["github"], mode="warn"))} == {"W099"}
    assert check_lists(wf, AllowLists(connectors=["Slack"])) == [] == check_lists(wf, AllowLists(models=["x:*"]))


async def _slack_on(app) -> None:
    from agentcanvas.db.models import OrgConnector

    async with app.state.db.sessionmaker() as s:
        s.add(OrgConnector(org_id="org_default", connector_id="slack", enabled=True))
        await s.commit()


async def test_a_business_app_off_the_list_stops_publishing_and_runs_or_is_noted(app, api_client):
    """The step's app is judged when the workflow is made, published and run, not only when it is called."""
    await _slack_on(app)
    assert (await api_client.put("/v1/org/run-policy", json={"connectors": ["github"]})).status_code == 200
    wf = await make_greeter(api_client)
    cur = (await api_client.get(f"/v1/workflows/{wf}")).json()
    ir = {**cur["ir"], "resources": [SLACK_APP]}
    r = await api_client.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(cur["version"])})
    assert "E099" in {d["code"] for d in r.json()["diagnostics"]}, r.text
    refused = await _draft_run(api_client, wf)
    assert refused.status_code == 422 and refused.json()["policies"] == ["Approved connectors"]
    published = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert published.status_code == 422
    assert not {c["name"]: c for c in published.json()["checklist"]}["policies"]["ok"]

    await api_client.put("/v1/org/run-policy", json={"mode": "warn"})
    diags = (await api_client.get(f"/v1/workflows/{wf}")).json()["diagnostics"]
    assert [d["severity"] for d in diags if d["code"] == "W099"] == ["warning"]
    res = await _draft_run(api_client, wf)
    [note] = [e for e in events(res.text) if e["type"] == "CUSTOM" and e["name"] == "ac.policy"]
    assert note["value"]["breaches"][0]["policy"] == "Approved connectors"
    published = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert published.status_code == 200, published.text


async def test_a_template_and_an_import_with_an_unapproved_app_say_so(app, api_client):
    await _slack_on(app)
    templates = (await api_client.get("/v1/templates")).json()
    await api_client.put("/v1/org/run-policy", json={"connectors": ["github"]})
    n8n = {"name": "Post", "connections": {}, "nodes": [
        {"id": "1", "name": "Tell", "type": "n8n-nodes-base.slack", "typeVersion": 2.2, "position": [0, 0],
         "parameters": {"resource": "message", "operation": "post", "select": "channel",
                        "channelId": {"__rl": True, "mode": "id", "value": "C1"}, "text": "hi"}}]}  # fmt: skip
    made = await api_client.post("/v1/projects/prj_default/workflows/import", json={"file": n8n})
    assert made.status_code == 201, made.text
    found = [made.json()]
    for t in templates:
        body = {"name": t["id"], "template": t["id"]}
        out = (await api_client.post("/v1/projects/prj_default/workflows", json=body)).json()
        used = [b for b in [*out["ir"]["nodes"], *out["ir"]["resources"]] if b["type"].startswith("connector.")]
        if any(b["config"].get("connector") not in ("github", None) for b in used):
            found.append(out)
    assert len(found) > 1  # at least one template uses an app
    for wf in found:
        assert "E099" in {d["code"] for d in wf["diagnostics"]}, wf["name"]


async def test_a_wizard_says_the_app_is_not_approved(app):
    from agentcanvas.db.models import Organization
    from agentcanvas.services import app_states

    await _slack_on(app)
    async with app.state.db.sessionmaker() as s:
        for lists, problem in (({"connectors": ["github"]}, "unapproved"),
                               ({"connectors": ["github"], "mode": "warn"}, "missing")):  # fmt: skip
            org = await s.get(Organization, "org_default")
            org.settings = {**(org.settings or {}), "run_policy": lists}
            await s.commit()
            assert (await app_states.states(s, "org_default", ["slack"]))["slack"].problem == problem


async def test_a_business_connector_off_the_approved_list_is_refused(app):
    from agentcanvas import connectors
    from agentcanvas.db.models import Organization, OrgConnector

    async with app.state.db.sessionmaker() as s:
        s.add(OrgConnector(org_id="org_default", connector_id="slack", enabled=True))
        org = await s.get(Organization, "org_default")
        assert org is not None
        org.settings = {**(org.settings or {}), "run_policy": {"connectors": ["github"], "models": [], "mode": "block"}}
        await s.commit()
    try:
        await connectors.setup("org_default", "slack")
    except connectors.ConnectorOff as exc:
        assert "approved connectors" in exc.detail
    else:
        raise AssertionError("slack is not on the list")


async def test_a_policy_that_warns_says_since_when_and_what_blocking_would_refuse(app, api_client):
    """Policies from before the run-start check warn since the upgrade: an admin sees what blocking would refuse, as
    drafts and live deployments are now, and nothing blocks until they say so."""
    wf = await make_greeter(api_client)
    p = await _policy(api_client, runtime="warn", require='workflow.name != "Greeter"', environments=["prod", "draft"])
    fine = await _policy(api_client, name="Fine", runtime="warn", require="true")
    soft = await _policy(api_client, name="Soft", runtime="warn", severity="warning")
    await _policy(api_client, name="Off", runtime="warn", enabled=False)
    r = await api_client.post(f"/v1/workflows/{wf}/publish", json={"semver": "1.0.0", "environment": "staging"})
    assert r.status_code == 200, r.text

    async def preview() -> dict:
        got = await api_client.get("/v1/org/policies/blocking-preview")
        assert got.status_code == 200, got.text
        return got.json()

    async def refused() -> list[tuple[str, str | None]]:
        mine = next(x for x in (await preview())["policies"] if x["policy_id"] == p["id"])
        assert mine["total"] == len(mine["refuses"])
        return [(x["workflow_id"], x["environment"]) for x in mine["refuses"]]

    name = (await api_client.get(f"/v1/workflows/{wf}")).json()["name"]
    body = {k: p[k] for k in ("name", "description", "scope", "severity", "environments")}
    body |= {"runtime": "warn", "require": f'workflow.name != "{name}"'}
    changed = (await api_client.put(f"/v1/org/policies/{p['id']}", json=body)).json()
    assert changed["runtime_since"] == p["runtime_since"]  # it still warns: since when stays
    assert await refused() == [(wf, None)]  # the draft; the deployment is staging's, which the policy leaves alone
    whole = await preview()
    assert whole["checked"] == 2 and whole["complete"] is True
    assert {x["policy_id"]: x["total"] for x in whole["policies"]} == {p["id"]: 1, fine["id"]: 0, soft["id"]: 0}
    [one] = next(x for x in whole["policies"] if x["policy_id"] == p["id"])["refuses"]
    assert one["workflow_name"] == name and "greeters are retired" in one["message"]

    everywhere = {**body, "environments": []}
    await api_client.put(f"/v1/org/policies/{p['id']}", json=everywhere)
    assert await refused() == [(wf, "staging"), (wf, None)]  # live deployments first
    assert (await _draft_run(api_client, wf)).status_code == 200  # asking changed nothing
    # one click: it blocks, exactly what the preview named
    blocked = (await api_client.put(f"/v1/org/policies/{p['id']}", json={**everywhere, "runtime": "block"})).json()
    assert blocked["runtime_since"] > p["runtime_since"]
    assert (await _draft_run(api_client, wf)).status_code == 422
    assert p["id"] not in {x["policy_id"] for x in (await preview())["policies"]}


async def test_the_blocking_preview_is_bounded_and_for_those_who_manage_policies(app, api_client, monkeypatch):
    from agentcanvas.api.deps import CurrentUser, current_user
    from agentcanvas.services import policy_gate

    await _policy(api_client, runtime="warn")
    for i in range(3):
        r = await api_client.post("/v1/projects/prj_default/workflows", json={"name": f"W{i}"})
        assert r.status_code == 201
    everything = (await api_client.get("/v1/org/policies/blocking-preview")).json()
    assert everything["checked"] >= 3 and everything["complete"] is True
    monkeypatch.setattr(policy_gate, "PREVIEW_MOST", 2)
    monkeypatch.setattr(policy_gate, "PAGE", 1)
    some = (await api_client.get("/v1/org/policies/blocking-preview")).json()
    assert some["complete"] is False and some["checked"] < everything["checked"]
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="usr_dev", org_id="org_default", role="builder")
    try:  # it names every project's workflows
        assert (await api_client.get("/v1/org/policies/blocking-preview")).status_code == 403
        assert (await api_client.get("/v1/org/policies")).status_code == 200
    finally:
        app.dependency_overrides.pop(current_user)


async def test_existing_policies_warn_after_the_upgrade(settings):
    """The migration makes policies from before run-start checks `warn`, so no run that worked is refused; it is
    reversible."""
    from sqlalchemy import inspect, text
    from sqlalchemy.ext.asyncio import create_async_engine

    from agentcanvas.db.session import async_url

    async def columns(table: str) -> set[str]:
        async with engine.connect() as c:
            return await c.run_sync(lambda sync: {col["name"] for col in inspect(sync).get_columns(table)})

    before = "4f2b8c1d9e07"
    await migrate(settings, "upgrade", "head")
    await migrate(settings, "downgrade", before)
    engine = create_async_engine(async_url(owner_url(settings)))
    try:
        async with engine.begin() as c:
            await c.execute(text("INSERT INTO organization (id, name) VALUES ('org_m', 'M')"))
            await c.execute(text("INSERT INTO org_policy (id, org_id, name, scope, \"require\") "
                                 "VALUES ('pol_old', 'org_m', 'old', 'workflow', 'true')"))  # fmt: skip
        await migrate(settings, "upgrade", "head")
        async with engine.begin() as c:
            await c.execute(text("INSERT INTO org_policy (id, org_id, name, scope, \"require\") "
                                 "VALUES ('pol_new', 'org_m', 'new', 'workflow', 'true')"))  # fmt: skip
            rows = dict((await c.execute(text("SELECT id, runtime FROM org_policy WHERE org_id = 'org_m'"))).all())
        assert rows == {"pol_new": "block", "pol_old": "warn"}
        async with engine.begin() as c:  # since when: the upgrade for the one it set, not the day it was written
            q = "SELECT id, runtime_since > created_at FROM org_policy WHERE org_id = 'org_m'"
            await c.execute(text("UPDATE org_policy SET created_at = '2026-01-01 00:00:00' WHERE id = 'pol_old'"))
            assert dict((await c.execute(text(q))).all())["pol_old"]
        assert "limits" in await columns("deployment") and "until" in await columns("run_hold")
        await migrate(settings, "downgrade", before)
        assert "runtime" not in await columns("org_policy") and "limits" not in await columns("deployment")
    finally:
        await engine.dispose()
        await migrate(settings, "upgrade", "head")
