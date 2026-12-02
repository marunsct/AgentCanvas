"""The isolation audit's fixes A2, A3 and A4 (docs/review/2026-12-02-isolation-audit.md): F2, F3, F6. A refused thread
id says nothing of another organisation's run; public deployment, share and webhook requests are narrowed to their
organisation; a workflow with no known project fails closed in Matura mode. (A1 and the Matura-mode run: the
`_matura` file.)"""

import json
import os
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from test_publish import bearer, make_greeter
from test_triggers import signed

from agentcanvas.db import rls
from agentcanvas.errors import Conflict, InvalidInput, Unavailable
from agentcanvas.services import projects as projects_module

URL = os.getenv("TEST_DATABASE_URL") or ""
postgres = pytest.mark.skipif(not URL.startswith("postgres"), reason="row-level security needs Postgres")


# --- A2 / F2: a busy thread -----------------------------------------------------------------------------------


def test_a_busy_thread_names_its_run_only_for_the_same_workflow(app):
    runner = app.state.runner
    runner.active_by_thread["th_b"] = "run_b"
    runner.handles["run_b"] = SimpleNamespace(workflow_id="wf_of_b")
    try:
        mine = runner._busy("th_b", "wf_of_b")
        assert isinstance(mine, Conflict) and mine.extra["run_id"] == "run_b"
        other = runner._busy("th_b", "wf_of_a")  # another workflow, so possibly another organisation
        assert isinstance(other, InvalidInput) and "run_b" not in str(other.detail) and "th_b" in str(other.detail)
        runner.active_by_thread["th_new"] = "run_new"  # reserved a moment ago: no handle yet
        fresh = runner._busy("th_new", "wf_of_a")
        assert isinstance(fresh, Conflict) and "run_id" not in fresh.extra
    finally:
        runner.active_by_thread.pop("th_b", None)
        runner.active_by_thread.pop("th_new", None)
        runner.handles.pop("run_b", None)


async def test_starting_on_another_organisations_thread_id_gets_the_answer_for_any_id_in_use(app, api_client):
    wf_id = await make_greeter(api_client)
    runner = app.state.runner
    runner.active_by_thread["th_elsewhere"] = "run_elsewhere"
    runner.handles["run_elsewhere"] = SimpleNamespace(workflow_id="wf_elsewhere")
    try:
        r = await api_client.post(
            f"/v1/workflows/{wf_id}/runs/stream",
            json={"input": {"who": "Ada"}, "thread_id": "th_elsewhere"},
        )
        assert r.status_code == 422 and "run_elsewhere" not in r.text
        assert "cannot be used here" in r.json()["detail"]
    finally:
        runner.active_by_thread.pop("th_elsewhere", None)
        runner.handles.pop("run_elsewhere", None)


# --- A4 / F6: a workflow with no known project ----------------------------------------------------------------


def test_a_workflow_without_a_project_fails_closed_in_matura_mode_and_uses_the_default_project_elsewhere(
    tmp_path,
):
    from agentcanvas.services.projects import DEFAULT_PROJECT, ProjectRegistry
    from agentcanvas.settings import Settings

    projects_module.PROJECT_OF.pop("wf_unknown", None)
    projects_module.PROJECT_OF["wf_known"] = "prj_x"
    try:
        for mode, fails in (("matura", True), ("dev", False)):
            reg = ProjectRegistry(
                Settings(env="test", auth_mode=mode, workspaces_dir=str(tmp_path)),
                adapter=None,
            )
            assert reg.project_of("wf_known") == "prj_x"
            if fails:
                with pytest.raises(Unavailable):
                    reg.project_of("wf_unknown")
            else:
                assert reg.project_of("wf_unknown") == DEFAULT_PROJECT
    finally:
        projects_module.PROJECT_OF.pop("wf_known", None)


# --- A3 / F3: public requests narrowed to their organisation -------------------------------------------------


@pytest.fixture
def scoped(monkeypatch):
    """The organisations `rls.scope` was asked to narrow a session to."""
    seen: list[str] = []
    real = rls.scope

    async def spy(session, org_id):
        seen.append(org_id)
        await real(session, org_id)

    monkeypatch.setattr(rls, "scope", spy)
    return seen


async def test_a_deployment_key_a_share_link_and_a_webhook_narrow_the_session_to_the_deployments_organisation(
    app, api_client, scoped
):
    wf_id = await make_greeter(api_client)
    pub = (await api_client.post(f"/v1/workflows/{wf_id}/publish", json={})).json()
    dep, key = pub["deployment"]["id"], pub["api_key"]
    share = (await api_client.put(f"/v1/deployments/{dep}/share", json={"enabled": True})).json()["token"]
    trig = (await api_client.post(f"/v1/workflows/{wf_id}/triggers", json={"kind": "webhook", "config": {}})).json()
    scoped.clear()

    call = await api_client.post(
        f"/v1/deployments/{dep}/runs/wait",
        json={"input": {"who": "Ada"}},
        headers=bearer(key),
    )
    assert call.status_code == 200 and scoped and set(scoped) == {"org_default"}
    scoped.clear()
    assert (await api_client.get(f"/v1/share/{share}")).status_code == 200
    assert scoped == ["org_default"]
    scoped.clear()
    body = json.dumps({}).encode()
    hook = await api_client.post(trig["url"], content=body, headers=signed(trig["secret"], body))
    assert hook.status_code == 202, hook.text
    assert "org_default" in scoped
    scoped.clear()
    # a refused credential narrows nothing
    assert (
        await api_client.post(
            f"/v1/deployments/{dep}/runs/wait",
            json={"input": {}},
            headers=bearer("wrong"),
        )
    ).status_code == 401
    assert (await api_client.get("/v1/share/not-a-link")).status_code == 404
    assert (await api_client.post(trig["url"], content=body, headers=signed("nope", body))).status_code == 401
    assert scoped == []


@postgres
async def test_postgres_a_credential_checked_session_sees_one_organisation_only(app, api_client):
    """After the key is verified the session's transaction has the organisation set and all-tenants mode off."""
    from agentcanvas.services.deployments import DeploymentService

    wf_id = await make_greeter(api_client)
    pub = (await api_client.post(f"/v1/workflows/{wf_id}/publish", json={})).json()
    dep, key = pub["deployment"]["id"], pub["api_key"]
    async with app.state.db.sessionmaker() as s:
        assert (await s.scalar(text("SELECT current_setting('agentcanvas.all_tenants', true)"))) == "on"
    async with app.state.db.sessionmaker() as s:
        await DeploymentService(s).authenticate(dep, f"Bearer {key}")
        row = (
            await s.execute(
                text(
                    "SELECT current_setting('agentcanvas.all_tenants', true), current_setting('matura.tenant_id', true)"
                )
            )
        ).one()
        assert tuple(row) == ("off", "org_default")
        assert await s.scalar(text("SELECT count(*) FROM project")) >= 1  # its own rows are visible
