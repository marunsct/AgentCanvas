"""A request that does something besides what its route is for needs that thing's own permission too (SEC-4): the key
saved with the project's model is a secret, a template's dataset is evaluation, code the Copilot wrote is code."""

from __future__ import annotations

import pytest

from agentcanvas.api.deps import CurrentUser, current_user

P = "/v1/projects/prj_default"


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
