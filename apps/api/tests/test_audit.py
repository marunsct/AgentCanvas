"""Audit log (M7-T4): edits, publishes, approvals and secret changes are recorded with actor; reads are not."""

import pytest
from test_publish import make_greeter
from test_runs_v1 import events, triage_api  # noqa: F401 - fixture

from agentcanvas.api.audit import payload_hash
from agentcanvas.api.deps import CurrentUser, current_user


async def log(api, **params) -> list[dict]:
    r = await api.get("/v1/org/audit", params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def test_every_approval_is_logged_with_actor_and_payload_hash(triage_api):  # noqa: F811
    """M7-T4 AC: every approval is logged with actor and payload hash."""
    api, wf = triage_api, triage_api.wf_id
    await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"ticket": "Invoice?"}, "thread_id": "th_a"})
    item = (await api.get("/v1/inbox")).json()[0]
    value = {"decisions": [{"type": "approve"}]}
    r = await api.post(f"/v1/inbox/{item['id']}/decision", params={"stream": "true"}, json={"value": value})
    assert events(r.text)[-1]["outcome"] == "success"
    [entry] = await log(api, action="decide")
    assert entry["actor_id"] == "usr_dev" and entry["actor_email"] == "dev@localhost"
    assert entry["target"] == f"interrupt_id={item['id']}"
    assert entry["detail"]["payload_sha256"] == payload_hash(value)
    assert entry["detail"]["kind"] == "tool_approval"


async def test_edits_publishes_and_secrets_are_logged_reads_are_not(api_client):
    wf = await make_greeter(api_client)
    await api_client.get(f"/v1/workflows/{wf}")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    assert (await api_client.put("/v1/projects/prj_default/secrets/TOKEN", json={"value": "s3cret"})).status_code == 204
    assert (
        await api_client.delete(f"/v1/workflows/{wf}/test-cases/tc_missing")
    ).status_code == 404  # failed: not logged
    actions = [e["action"] for e in await log(api_client)]
    assert actions[:2] == ["put_secret", "publish"]
    assert "create_workflow" in actions and "delete_test_case" not in actions
    assert not any(a.startswith(("get", "list")) for a in actions)
    secret = (await log(api_client, action="put_secret"))[0]
    assert secret["target"] == "name=TOKEN" and "s3cret" not in str(secret)
    assert (await log(api_client, target=wf))[0]["action"] == "publish"


async def test_public_resume_is_logged_against_the_deployments_org(api_client):
    wf = await make_greeter(api_client)
    pub = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()
    key, dep = pub["api_key"], pub["deployment"]["id"]
    headers = {"Authorization": f"Bearer {key}"}
    run = (
        await api_client.post(f"/v1/deployments/{dep}/runs/wait", json={"input": {"who": "Ada"}}, headers=headers)
    ).json()
    r = await api_client.post(
        f"/v1/deployments/{dep}/threads/{run['thread_id']}/resume", json={"value": 1}, headers=headers
    )
    assert r.status_code == 200, r.text
    assert not await log(api_client, action="api_run_wait")  # run calls are not audited
    [entry] = await log(api_client, action="api_resume")
    assert entry["actor_id"] is None and entry["detail"]["caller"] == "deployment key"
    assert entry["detail"]["payload_sha256"] == payload_hash(1)


@pytest.mark.parametrize("role", ["builder", "viewer"])
async def test_only_admins_read_the_log(app, api_client, role):
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="usr_dev", org_id="org_default", role=role)
    try:
        assert (await api_client.get("/v1/org/audit")).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user)


async def test_log_is_per_organisation(app, api_client):
    await make_greeter(api_client)
    app.dependency_overrides[current_user] = lambda: CurrentUser(id="usr_b", org_id="org_b", role="admin")
    try:
        assert (await api_client.get("/v1/org/audit")).json() == []
    finally:
        app.dependency_overrides.pop(current_user)


async def test_mutations_without_an_id_in_the_path_name_their_target(api_client):
    """Member and memory changes carry their target in the body or query: the log still names it."""
    carol = (await api_client.put("/v1/org/members", json={"email": "carol@example.com", "role": "viewer"})).json()
    [entry] = await log(api_client, action="set_member")
    assert entry["target"] == f"user_id={carol['user_id']}"
    assert entry["detail"]["email"] == "carol@example.com" and entry["detail"]["role"] == "viewer"
    ns = "memories/user/usr_dev"
    r = await api_client.delete("/v1/memory/items", params={"namespace": ns, "key": "about:drinks"})
    assert r.status_code == 204
    [entry] = await log(api_client, action="delete_item")
    assert entry["target"] == f"namespace={ns}" and entry["detail"]["key"] == "about:drinks"


async def test_the_audit_log_filters_by_time(api_client):
    from datetime import UTC, datetime, timedelta, timezone

    await api_client.put("/v1/projects/prj_default/secrets/AUDIT_T", json={"value": "audit-secret"})
    now = datetime.now(UTC)
    recent = await api_client.get("/v1/org/audit", params={"since": (now - timedelta(minutes=5)).isoformat()})
    assert any(e["action"] == "put_secret" for e in recent.json())
    later = await api_client.get("/v1/org/audit", params={"since": (now + timedelta(minutes=5)).isoformat()})
    assert later.json() == []
    earlier = await api_client.get("/v1/org/audit", params={"until": (now - timedelta(days=1)).isoformat()})
    assert all(e["action"] != "put_secret" for e in earlier.json())
    # C-11: a time with another offset means the same instant (SQLite kept its wall clock and dropped the offset)
    tokyo, new_york = timezone(timedelta(hours=9)), timezone(timedelta(hours=-5))
    recent = await log(api_client, since=(now - timedelta(minutes=5)).astimezone(tokyo).isoformat())
    assert any(e["action"] == "put_secret" for e in recent)
    assert await log(api_client, since=(now + timedelta(minutes=5)).astimezone(new_york).isoformat()) == []


async def test_the_audit_target_filter_matches_its_text_literally(api_client):
    """C-11: `%` and `_` in the target filter are characters, not LIKE patterns that match everything."""
    await api_client.put("/v1/projects/prj_default/secrets/AUDIT_T", json={"value": "audit-value"})
    assert await log(api_client, target="AUDIT_T")
    assert await log(api_client, target="%") == []
    assert await log(api_client, target="AUDIT__") == []


# ------------------------------------------------------------------------------------- reads (SEC-6a) ----
async def _reads(app, action: str | None = None) -> list:
    from sqlalchemy import select

    from agentcanvas.db.models import AuditLog

    async with app.state.db.sessionmaker() as s:
        q = select(AuditLog).where(AuditLog.detail["read"].as_boolean().is_(True))
        rows = (await s.scalars(q.order_by(AuditLog.id))).all()
    return [r for r in rows if action is None or r.action == action]


async def _set_reads(api, level: str | None) -> None:
    r = await api.put("/v1/org/settings", json={"limits": {"audit_reads": level}})
    assert r.status_code == 200, r.text


async def _a_run(api) -> tuple[str, str]:
    from test_retention import converse

    wf = await make_greeter(api)
    await converse(api, wf, "th_read")
    run = (await api.get("/v1/threads/th_read/runs")).json()[0]["id"]
    return wf, run


async def test_sensitive_reads_are_noted_on_the_request_and_written_in_a_batch(app, api_client):
    wf, run = await _a_run(api_client)
    await api_client.get(f"/v1/runs/{run}")  # off by default: not noted
    assert app.state.read_audit.pending == 0
    await _set_reads(api_client, "sensitive")
    from test_efficiency import statements

    with statements(app) as seen:
        for _ in range(3):  # read again and again: one entry, counting the repeats
            assert (await api_client.get(f"/v1/runs/{run}")).status_code == 200
        assert (await api_client.get("/v1/threads/th_read")).status_code == 200
        assert (await api_client.get(f"/v1/workflows/{wf}")).status_code == 200  # not sensitive
    assert not [x for x in seen if "audit_log" in x], "a read wrote to the audit log on the request's path"
    assert app.state.read_audit.pending == 2
    assert await app.state.read_audit.flush() == 2
    entry, thread = await _reads(app)
    assert (entry.action, entry.target, entry.actor_id) == ("get_run", f"run_id={run}", "usr_dev")
    assert entry.detail["repeats"] == 2 and entry.detail["method"] == "GET" and entry.row_hash
    assert (thread.action, thread.target) == ("get_thread", "thread_id=th_read")
    await api_client.get(f"/v1/runs/{run}")  # within the minute: already recorded
    assert await app.state.read_audit.flush() == 0
    from agentcanvas.services.audit_sink import AUDITED_READS, forwarding

    assert forwarding().forwards("get_run") and "get_run" in AUDITED_READS


async def test_every_read_with_all_and_the_server_sets_the_least(app, api_client):
    wf, _ = await _a_run(api_client)
    await _set_reads(api_client, "all")
    assert (await api_client.get(f"/v1/workflows/{wf}")).status_code == 200
    await app.state.read_audit.flush()
    assert [e.target for e in await _reads(app, "get_workflow")] == [f"wf_id={wf}"]

    app.state.settings = app.state.settings.model_copy(update={"audit_reads": "sensitive"})
    r = await api_client.put("/v1/org/settings", json={"limits": {"audit_reads": "off"}})
    assert r.status_code == 422 and "record more, not less" in r.json()["detail"]
    await _set_reads(api_client, None)  # like the server: sensitive
    out = (await api_client.get("/v1/org/settings")).json()["limits"]
    assert out["effective"]["audit_reads"] == "sensitive" and out["server"]["audit_reads"] == "sensitive"
    await api_client.get(f"/v1/workflows/{wf}")
    assert app.state.read_audit.pending == 0


async def test_noted_entries_are_bounded_and_written_at_shutdown(app, api_client):
    from agentcanvas.db.models import AuditLog
    from agentcanvas.services.read_audit import ReadAudit

    noted = ReadAudit(app.state.db, max_pending=2)
    for i in range(3):
        noted.note(("k", i), AuditLog(org_id="org_default", action="get_run", target=f"run_id={i}",
                                      detail={"read": True}))  # fmt: skip
    assert noted.pending == 2  # the third was dropped (and counted), memory does not grow
    assert await noted.flush() == 2
    noted.note(("k", 9), AuditLog(org_id="org_nowhere", action="sign_in_refused", target="-", detail={}))
    noted.start()
    await noted.aclose()  # stopping writes what waits; an organisation that does not exist gets nothing
    assert [e.target for e in await _reads(app)] == ["run_id=0", "run_id=1"]
