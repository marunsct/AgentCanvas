"""Release approval with evidence (AIQ-04, on DEV-1's release requests): a release into an environment whose rule
asks for approvals waits, pinned, until other people approve it."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from test_approvers import _member
from test_gates import gated
from test_notifier import HOOK, Wire, _configure, smtp  # noqa: F401 - fixture
from test_promotion import _rule, _say
from test_publish import make_greeter, set_greeting
from test_roles import act_as

from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.db.models import EventDelivery, ReleaseRequest
from agentcanvas.services.triggers import sign


@pytest.fixture
def as_user(app):
    yield lambda role, user_id="usr_dev": act_as(app, role, user_id)
    app.dependency_overrides.pop(current_user, None)


async def _ask(api, wf: str, env: str = "prod", **body) -> dict:
    r = await api.post(f"/v1/workflows/{wf}/publish", json={"environment": env, **body})
    assert r.status_code == 202, r.text
    return r.json()["request"]


async def test_a_release_waits_pinned_and_someone_else_approves_it(app, api_client, as_user):
    await _member(app, "usr_ann", "ann@example.com", "admin")
    await _rule(api_client, "prod", required_approvals=1)
    wf = await make_greeter(api_client)
    as_user("builder")
    req = await _ask(api_client, wf, message="first release")
    assert req["status"] == "pending" and req["semver"] == "1.0.0" and req["requested_by"] == "usr_dev"
    assert req["may_approve"] is False and req["may_reject"] is False and req["may_withdraw"] is True
    ev = req["evidence"]
    assert ev["live"] is None and ev["diff"]["summary"] == "the first version" and ev["gate"] is None
    assert [c["name"] for c in ev["checklist"]][:5] == ["validation", "policies", "secrets", "model keys", "tests"]
    assert ev["red_team"] is None and ev["version"]["semver"] == "1.0.0"
    assert (await api_client.get(f"/v1/workflows/{wf}/deployments")).json() == []  # nothing is live yet
    again = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})
    assert again.status_code == 409 and "already waiting" in again.json()["detail"]

    await set_greeting(api_client, wf, "Howdy")  # the draft moves on: the request keeps its version
    as_user("admin")  # an admin, but the one who asked: four eyes
    own = await api_client.post(f"/v1/release-requests/{req['id']}/approve", json={})
    assert own.status_code == 403 and "someone else approves it" in own.json()["detail"]
    as_user("builder", "usr_bob")  # a builder is not an approver unless the rule names builders
    bob = await api_client.post(f"/v1/release-requests/{req['id']}/approve", json={})
    assert bob.status_code == 403 and "only admins approve" in bob.json()["detail"]

    as_user("admin", "usr_ann")
    listed = (await api_client.get("/v1/release-requests", params={"status": "pending"})).json()
    assert [(r["id"], r["may_approve"], r["may_reject"]) for r in listed] == [(req["id"], True, True)]
    ok = await api_client.post(f"/v1/release-requests/{req['id']}/approve", json={"comment": "looks right"})
    assert ok.status_code == 200, ok.text
    out = ok.json()
    assert out["request"]["status"] == "approved" and out["request"]["decided_by"] == "usr_ann"
    assert out["request"]["approvals"][0]["comment"] == "looks right"
    assert not any(out["request"][k] for k in ("may_approve", "may_reject", "may_withdraw"))  # it is decided
    assert out["deployment"]["version_id"] == req["version_id"] and out["api_key"]
    assert await _say(api_client, out["deployment"], out["api_key"]) == "Hello Ada"  # the pinned version
    [release] = (await api_client.get(f"/v1/deployments/{out['deployment']['id']}/releases")).json()
    assert release["approved_by"] == ["usr_ann"] and release["request_id"] == req["id"]
    assert release["released_by"] == "usr_dev"
    twice = await api_client.post(f"/v1/release-requests/{req['id']}/approve", json={})
    assert twice.status_code == 409
    entry = (await api_client.get("/v1/org/audit", params={"action": "approve_release", "limit": 1})).json()[0]
    assert entry["detail"]["released"] is True and entry["target"] == f"req_id={req['id']}"


async def test_two_approvals_rule_roles_and_rejecting(app, api_client, as_user):
    await _rule(api_client, "prod", required_approvals=2, approver_roles=["builder"])
    wf = await make_greeter(api_client)
    req = await _ask(api_client, wf)
    assert req["required_approvals"] == 2 and req["approver_roles"] == ["builder"]
    as_user("builder", "usr_bob")
    first = (await api_client.post(f"/v1/release-requests/{req['id']}/approve", json={})).json()
    assert first["request"]["status"] == "pending" and first["deployment"] is None
    same = await api_client.post(f"/v1/release-requests/{req['id']}/approve", json={})
    assert same.status_code == 403 and "approved it already" in same.json()["detail"]
    as_user("reviewer", "usr_rae")
    assert (await api_client.post(f"/v1/release-requests/{req['id']}/approve", json={})).status_code == 403
    assert (await api_client.post(f"/v1/release-requests/{req['id']}/reject", json={})).status_code == 403
    as_user("builder", "usr_cy")
    second = (await api_client.post(f"/v1/release-requests/{req['id']}/approve", json={})).json()
    assert second["request"]["status"] == "approved" and second["deployment"]["semver"] == "1.0.0"

    await set_greeting(api_client, wf, "Howdy")
    as_user("builder")
    nxt = await _ask(api_client, wf)
    assert nxt["evidence"]["diff"]["previous"] == "1.0.0" and nxt["evidence"]["diff"]["changed"] == ["greet"]
    as_user("builder", "usr_bob")
    no = await api_client.post(f"/v1/release-requests/{nxt['id']}/reject", json={"comment": "not today"})
    assert no.status_code == 200 and no.json()["status"] == "rejected"
    assert no.json()["decision_comment"] == "not today"
    assert (await api_client.post(f"/v1/release-requests/{nxt['id']}/approve", json={})).status_code == 409
    deps = (await api_client.get(f"/v1/workflows/{wf}/deployments")).json()
    assert [d["semver"] for d in deps] == ["1.0.0"]


async def test_requests_expire_withdraw_and_go_stale(app, api_client, as_user):
    await _rule(api_client, "prod", required_approvals=1, request_ttl_hours=1)
    wf = await make_greeter(api_client)
    req = await _ask(api_client, wf)
    async with app.state.db.sessionmaker() as s:
        await s.execute(
            update(ReleaseRequest).where(ReleaseRequest.id == req["id"])
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )  # fmt: skip
        await s.commit()
    as_user("admin", "usr_ann")
    late = await api_client.post(f"/v1/release-requests/{req['id']}/approve", json={})
    assert late.status_code == 409 and "expired" in late.json()["detail"]
    assert (await api_client.get(f"/v1/release-requests/{req['id']}")).json()["status"] == "expired"

    as_user("builder")
    again = await _ask(api_client, wf)  # an expired request no longer blocks a new one
    as_user("builder", "usr_bob")
    assert (await api_client.post(f"/v1/release-requests/{again['id']}/withdraw")).status_code == 403
    as_user("builder")
    gone = await api_client.post(f"/v1/release-requests/{again['id']}/withdraw")
    assert gone.status_code == 200 and gone.json()["status"] == "withdrawn"

    # the environment changes while a request waits: its evidence is stale, approving it is refused
    as_user("admin")
    await api_client.delete("/v1/org/environments/prod/rule")
    live = (await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})).json()
    await _rule(api_client, "prod", required_approvals=1)
    await set_greeting(api_client, wf, "Howdy")
    stale = await _ask(api_client, wf)
    assert stale["evidence"]["live"]["semver"] == "1.0.0"
    await set_greeting(api_client, wf, "Hi")
    await api_client.delete("/v1/org/environments/prod/rule")
    moved = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})
    assert moved.status_code == 200 and moved.json()["deployment"]["id"] == live["deployment"]["id"]
    as_user("admin", "usr_ann")
    refused = await api_client.post(f"/v1/release-requests/{stale['id']}/approve", json={})
    assert refused.status_code == 409 and "changed since" in refused.json()["detail"]
    assert (await api_client.get(f"/v1/release-requests/{stale['id']}")).json()["status"] == "expired"


async def test_an_override_is_part_of_the_evidence_and_audited(app, api_client):
    await _rule(api_client, "prod", required_approvals=1)
    wf, _ = await gated(api_client, min_scores={"exact": 0.9})
    await set_greeting(api_client, wf, "Hey")  # fails the gate
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})
    assert refused.status_code == 422
    req = await _ask(api_client, wf, override_reason="hotfix 9")
    assert req["override_reason"] == "hotfix 9"
    ev = req["evidence"]
    assert ev["gate"]["ok"] and ev["gate"]["detail"].startswith("overridden by usr_dev: hotfix 9")
    assert ev["override_reason"] == "hotfix 9" and ev["gate_failures"][0].startswith("exact: mean 0.0 (needs 0.9)")
    entry = (await api_client.get("/v1/org/audit", params={"action": "publish", "limit": 1})).json()[0]
    assert entry["detail"]["gate_override"] == "hotfix 9" and entry["detail"]["release_request"] == req["id"]


async def test_approving_needs_a_real_sign_in(app, api_client):
    await _rule(api_client, "prod", required_approvals=1)
    wf = await make_greeter(api_client)
    req = await _ask(api_client, wf)
    app.dependency_overrides[current_user] = lambda: CurrentUser(
        id="usr_ann", org_id="org_default", role="admin", memberships={"org_default": "admin"}, token_id="tok_1"
    )
    try:
        r = await api_client.post(f"/v1/release-requests/{req['id']}/approve", json={})
        assert r.status_code == 403 and "API token" in r.json()["detail"]
    finally:
        app.dependency_overrides.pop(current_user, None)


async def test_the_approvers_are_told_once(app, api_client, smtp):  # noqa: F811
    secret = (await _configure(api_client, email=True, webhook_url=HOOK))["webhook_secret"]
    await _member(app, "usr_ann", "ann@example.com", "admin")
    await _member(app, "usr_vic", "vic@example.com", "viewer")
    await _rule(api_client, "prod", required_approvals=1)
    wf = await make_greeter(api_client)
    req = await _ask(api_client, wf)
    job, now = app.state.notifier, datetime.now(UTC)
    wire = Wire(job)
    await job.tick(now)
    [(to, subject, text)] = wire.mails
    assert to == ["ann@example.com"]  # admins, not the requester (dev@localhost), not a viewer
    assert subject == "Release waiting for approval: Greeter v1.0.0 to prod"
    assert f"/inbox?release={req['id']}" in text
    [hook] = wire.to(HOOK)
    assert hook.headers["x-agentcanvas-signature"] == sign(
        secret, hook.content, hook.headers["x-agentcanvas-timestamp"]
    )
    sent = json.loads(hook.content)
    assert sent["type"] == "release.waiting" and sent["id"] == req["id"] and sent["version"] == "1.0.0"
    await job.tick(now + timedelta(minutes=5))
    assert len(wire.mails) == 1 and len(wire.to(HOOK)) == 1  # once


async def test_releases_are_events_for_the_organisations_webhooks(app, api_client, as_user):
    r = await api_client.post("/v1/org/webhooks", json={"url": "https://hooks.example.com/ev", "types": ["*"]})
    assert r.status_code == 201, r.text
    await _rule(api_client, "prod", required_approvals=1)
    wf = await make_greeter(api_client)
    staging = (await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "staging"})).json()
    req = await api_client.post(f"/v1/workflows/{wf}/promote", json={"from_environment": "staging",
                                                                      "to_environment": "prod"})  # fmt: skip
    assert req.status_code == 202, req.text
    as_user("admin", "usr_ann")
    approved = await api_client.post(f"/v1/release-requests/{req.json()['request']['id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    await set_greeting(api_client, wf, "Howdy")
    as_user("admin")
    await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "staging"})
    back = await api_client.post(f"/v1/deployments/{staging['deployment']['id']}/rollback", json={})
    assert back.status_code == 200, back.text
    async with app.state.db.sessionmaker() as s:
        rows = (await s.scalars(select(EventDelivery).order_by(EventDelivery.id))).all()
    types = [d.type for d in rows if d.type.startswith(("deployment.", "release."))]
    assert types == ["deployment.published", "release.requested", "deployment.promoted", "release.approved",
                     "deployment.published", "deployment.rolled_back"]  # fmt: skip
    promoted = next(d.payload["data"] for d in rows if d.type == "deployment.promoted")
    assert promoted["from_environment"] == "staging" and promoted["request_id"] == req.json()["request"]["id"]
    assert "evidence" not in json.dumps([d.payload for d in rows])
