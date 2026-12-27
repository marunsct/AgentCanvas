"""A request that does something besides what its route is for needs that thing's own permission too (SEC-4): the key
saved with the project's model is a secret, a template's dataset is evaluation, code the Copilot wrote is code."""

from __future__ import annotations

import pytest
from route_reach import CODE, Reach, endpoints
from test_copilot_accept import propose, state

from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.db import models
from agentcanvas.security.permissions import PERMISSIONS, SIDE_EFFECTS, required

P = "/v1/projects/prj_default"

# what has a permission of its own, by the table it is kept in: a route that writes it needs that permission
OWN = {
    CODE: "code.edit", "Secret": "secrets.manage", "WorkflowRow": "workflow.edit", "WorkflowVersion": "workflow.edit",
    "Trigger": "workflow.edit", "Prompt": "workflow.edit", "Variable": "workflow.edit", "DataTable": "workflow.edit",
    "GitLink": "workflow.edit", "Connection": "connections.manage", "OAuthConnection": "connections.manage",
    "OAuthClient": "connections.manage", "OrgConnector": "org.settings", "Deployment": "deployment.publish",
    "DeploymentKey": "deployment.manage", "DeploymentShare": "deployment.manage", "DeploymentApp": "deployment.manage",
    "ChannelBinding": "deployment.manage", "KnowledgeBase": "knowledge.manage", "KnowledgeSource": "knowledge.manage",
    "KnowledgeDocument": "knowledge.manage", "Dataset": "eval.manage", "Evaluator": "eval.manage",
    "TestCase": "eval.manage", "Experiment": "eval.manage", "OnlineEvaluator": "eval.manage",
    "AnnotationQueue": "eval.manage", "RedTeamSchedule": "eval.manage", "OrgPolicy": "policies.manage",
    "OrgModel": "policies.manage", "OrgGuard": "policies.manage", "ReleaseGate": "policies.manage",
    "EnvironmentRule": "policies.manage", "OrgRole": "members.manage", "PersonalToken": "tokens.manage",
    "ServiceAccount": "tokens.manage", "LibraryVersion": "library.publish",
}  # fmt: skip
GATE = {"Dataset", "Experiment"}  # a release gate evaluates what is published: that is publishing
# what a route writes as part of what it is for, and why that needs nothing more
PART_OF_IT: dict[tuple[str, str], set[str]] = {
    # someone who leaves the organisation loses their tokens and sign-ins there
    ("DELETE", "/org/members/{user_id}"): {"OAuthConnection", "PersonalToken"},
    ("POST", "/org/members/{user_id}/erase"): {"OAuthConnection", "PersonalToken"},
    ("POST", "/auth/saml/acs"): {"OAuthConnection", "PersonalToken"},  # signed in without the group that let them in
    # one's own token, and one's own sign-in to an app (the endpoints keep the organisation's for its admins)
    ("POST", "/me/tokens"): {"PersonalToken"},
    ("POST", "/connections/authorize"): {"OAuthClient"},
    ("POST", "/connections/callback"): {"OAuthConnection"},
    ("POST", "/connectors/{connector_id}/authorize"): {"OAuthClient"},
    ("PUT", "/connectors/{connector_id}/credentials"): {"OAuthConnection"},
    # admins' own: the organisation's OAuth app of a connector, a version of its library
    ("PUT", "/org/connectors/{connector_id}"): {"OAuthClient"},
    ("DELETE", "/org/library/{library_tag}"): {"LibraryVersion"},
    ("POST", "/auth/token-exchange"): {"PersonalToken", "ServiceAccount"},  # a workload's short-lived token
    # publishing: the version it publishes, the gate's evaluation, and what goes when a deployment is taken down
    # ("WorkflowRow": both services have a `create`; only the version's is called)
    ("POST", "/workflows/{wf_id}/publish"): {"WorkflowRow", "WorkflowVersion", *GATE},
    ("POST", "/deployments/{dep_id}/rollout"): {"WorkflowRow", "WorkflowVersion", *GATE},
    ("POST", "/deployments/{dep_id}/rollout/advance"): GATE,
    ("POST", "/deployments/{dep_id}/rollback"): GATE,
    ("POST", "/workflows/{wf_id}/promote"): GATE,
    ("POST", "/release-requests/{req_id}/approve"): GATE,
    ("DELETE", "/deployments/{dep_id}"): {"DeploymentApp", "DeploymentKey", "DeploymentShare"},
    ("POST", "/workflows/{wf_id}/experiments"): {"WorkflowRow"},  # `create` by name alone, as above
    ("POST", "/workflows/{wf_id}/red-team"): {"WorkflowRow"},
    # callers with a key, link or token of their own: when it was last used, that a call was skipped
    **{
        ("POST", f"/deployments/{{dep_id}}/{call}"): {"DeploymentKey"}
        for call in ("runs", "runs/wait", "runs/stream", "threads/{thread_id}/resume", "mcp", "a2a")
    },
    ("POST", "/hooks/{trigger_id}"): {"Trigger"},
    ("POST", "/hooks/{trigger_id}/{token}"): {"Trigger"},
    ("POST", "/forms/{token}"): {"Trigger"},
    ("DELETE", "/share/{token}/conversation"): {"DeploymentShare"},
}


async def test_every_route_that_writes_something_else_too_is_known(app):
    """Over every route that changes something: what its code can write (route_reach.py reads it) is what its own
    permission covers, is listed as needing another one as well (`SIDE_EFFECTS`), or is part of what it is for."""
    assert all(hasattr(models, table) for table in OWN if table != CODE) and set(OWN.values()) <= set(PERMISSIONS)
    reach = Reach(app, set(OWN) - {CODE})
    routes = {(m, p): e for m, p, e in endpoints(app)}
    assert len(routes) > 300
    unknown, seen = [], set()
    for (method, path), endpoint in routes.items():
        for table, way in reach.writes(endpoint).items():
            if table in PART_OF_IT.get((method, path), ()):
                seen.add((method, path, table))
            elif required(method, path) != OWN[table] and OWN[table] not in SIDE_EFFECTS.get((method, path), ()):
                unknown.append(f"{method} {path} [{required(method, path)}] writes {table} ({OWN[table]}): {way}")
    assert not unknown, "\n".join(unknown)
    assert set(SIDE_EFFECTS) <= set(routes)
    gone = {(m, p, t) for (m, p), tables in PART_OF_IT.items() for t in tables} - seen
    assert not gone, f"no longer written there, take them off the list: {gone}"


@pytest.fixture
def without(app, api_client):
    """Act as a builder whose custom role lacks these permissions."""

    async def act(*denied: str) -> None:
        body = {"key": "less", "name": "Less", "base": "builder", "grants": [], "denies": list(denied)}
        app.dependency_overrides.pop(current_user, None)
        await api_client.delete("/v1/org/roles/less")
        r = await api_client.post("/v1/org/roles", json=body)
        assert r.status_code == 201, r.text
        app.dependency_overrides[current_user] = lambda: CurrentUser(
            id="usr_dev", org_id="org_default", role="builder", memberships={"org_default": "builder"},
            custom_role="less",
        )  # fmt: skip

    yield act
    app.dependency_overrides.pop(current_user, None)


async def test_the_key_saved_with_the_projects_model_needs_the_permission_for_secrets(app, api_client, without):
    await without("secrets.manage")
    assert (await api_client.put(f"{P}/secrets/OPENAI_API_KEY", json={"value": "k"})).status_code == 403
    body = {"model": "openai:gpt-4.1", "api_key": "sk-mine"}
    refused = await api_client.put(f"{P}/setup", json=body)
    assert refused.status_code == 403 and refused.json()["permissions"] == ["secrets.manage"], refused.text
    assert "OPENAI_API_KEY" not in app.state.projects.secrets.get("prj_default", {})
    assert (await api_client.get(f"{P}/setup")).json()["default_model"] is None  # nothing was saved
    # the model alone is theirs to choose, and the web app knows beforehand
    assert (await api_client.put(f"{P}/setup", json={**body, "api_key": None})).status_code == 200
    mine = (await api_client.get("/v1/projects")).json()[0]["permissions"]
    assert "workflow.edit" in mine and "secrets.manage" not in mine
    await without("run.start")
    saved = await api_client.put(f"{P}/setup", json=body)
    assert saved.status_code == 200 and saved.json()["key_set"] is True, saved.text


async def test_a_workflow_made_in_the_playground_needs_the_permission_to_build(app, api_client, without):
    await without("workflow.edit")
    body = {"name": "Mine", "system_prompt": "Help.", "model": "openai:gpt-4.1"}
    refused = await api_client.post(f"{P}/playground/workflow", json=body)
    assert refused.status_code == 403 and "workflow.edit" in refused.json()["detail"], refused.text
    assert (await api_client.get(f"{P}/workflows")).json()["items"] == []
    chat = await api_client.post(f"{P}/playground/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    assert chat.status_code != 403  # trying a model is still theirs
    await without("run.start")
    assert (await api_client.post(f"{P}/playground/workflow", json=body)).status_code == 201
    assert (await api_client.post(f"{P}/playground/chat", json={"messages": []})).status_code == 403


TESTED = "a_template_with_tests"


def _kit(monkeypatch, **kit) -> None:
    """A template that brings `kit`, offered beside the server's own."""
    from agentcanvas.api.v1 import workflows
    from agentcanvas.services import template_kit
    from agentcanvas.services import workflows as service

    doc = {"name": "Tested", "metadata": {template_kit.KIT: kit}, "nodes": [], "edges": []}
    known = service.list_templates

    def templates(settings):
        found = dict(known(settings))
        base = next(iter(found.values()))
        return {**found, TESTED: {**base, **{k: v for k, v in doc.items() if k == "name"},
                                  "metadata": {**(base.get("metadata") or {}), **doc["metadata"]}}}  # fmt: skip

    monkeypatch.setattr(workflows, "list_templates", templates)
    monkeypatch.setattr(service, "list_templates", templates)


async def test_a_template_leaves_out_what_the_role_may_not_make_and_says_so(app, api_client, without, monkeypatch):
    test = {"name": "greets", "input": {}, "expect": {"status": "success"}}
    _kit(monkeypatch, tests=[test], dataset={"name": "Questions", "examples": [{"input": {}}]})
    await without("eval.manage")
    r = await api_client.post(f"{P}/workflows", json={"name": "T", "template": TESTED})
    assert r.status_code == 201, r.text
    kit = r.json()["kit"]
    assert (kit["tests"], kit["dataset_id"]) == (0, None)
    assert kit["left_out"] == ["a dataset of 1 example", "1 saved test"]
    assert (await api_client.get(f"/v1/workflows/{r.json()['id']}/test-cases")).json() == []
    await without("run.start")
    kit = (await api_client.post(f"{P}/workflows", json={"name": "U", "template": TESTED})).json()["kit"]
    assert (kit["tests"], kit["left_out"]) == (1, []) and kit["dataset_id"]


async def test_a_template_or_a_file_with_code_needs_the_permission_for_code(app, api_client, without, monkeypatch):
    _kit(monkeypatch, files={"scripts/helper.py": "X = 1\n"})
    ws = app.state.projects.workspace("prj_default")
    code = (
        "from agents import Agent, function_tool\n\n\n@function_tool\ndef add(a: int, b: int) -> int:\n"
        '    """Add."""\n    return a + b\n\n\nagent = Agent(name="Sums", instructions="Add.", tools=[add])\n'
    )
    calls = [("workflows", {"name": "T", "template": TESTED}), ("workflows/import", {"code": code})]
    await without("code.edit")
    for path, body in calls:
        r = await api_client.post(f"{P}/{path}", json=body)
        assert r.status_code == 403 and r.json()["permissions"] == ["code.edit"], (path, r.text)
    assert (await api_client.get(f"{P}/workflows")).json()["items"] == [] and not (
        ws.root / "scripts/helper.py"
    ).exists()
    await without("run.start")
    for path, body in calls:
        assert (await api_client.post(f"{P}/{path}", json=body)).status_code == 201, path


async def test_a_wizard_makes_its_job_without_the_sample_test(app, api_client, without):
    await without("eval.manage")
    r = await api_client.post(f"{P}/recipes/approve_requests/apply", json={"answers": {"alert_to": "a@example.com"}})
    assert r.status_code == 201, r.text
    assert r.json()["test_id"] is None and any("may not manage" in s for s in r.json()["skipped"])


async def test_what_the_copilot_wrote_is_kept_only_by_who_may_write_it(app, api_client, without):
    wf_id, proposal, path = await propose(app, api_client)
    ws = app.state.projects.workspace("prj_default")
    url = f"/v1/workflows/{wf_id}/copilot/proposals/{proposal['id']}"
    for denied in ("code.edit", "eval.manage"):
        await without(denied)
        for where, body in ((f"{url}/accept", {}), (url, {"status": "accepted"})):
            r = await api_client.post(where, json=body, headers={"If-Match": "1"})
            assert r.status_code == 403 and r.json()["permissions"] == [denied], (where, r.text)
        assert await state(api_client, wf_id) == (1, "pending", 0) and not (ws.root / path).exists()
    r = await api_client.post(
        f"{url}/accept", json={"tests": []}, headers={"If-Match": "1"}
    )  # the rest is theirs to keep
    assert r.status_code == 200 and await state(api_client, wf_id) == (2, "accepted", 0)
