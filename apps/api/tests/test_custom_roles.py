"""Custom roles, the ready-made auditor and publisher, separation of duties and no escalation (SEC-4)."""

from __future__ import annotations

import pytest
from test_publish import make_greeter

from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.db.models import AppUser, Membership
from agentcanvas.services.tokens import TokenService

P = "/v1/projects/prj_default"


@pytest.fixture
def act_as(app):
    def act(role: str, custom_role: str | None = None, user_id: str = "usr_dev"):
        app.dependency_overrides[current_user] = lambda: CurrentUser(
            id=user_id, org_id="org_default", role=role, memberships={"org_default": role}, custom_role=custom_role
        )

    yield act
    app.dependency_overrides.pop(current_user, None)


async def _role(api, key: str, base: str, grants=(), denies=()) -> dict:
    r = await api.post(
        "/v1/org/roles", json={"key": key, "name": key.title(), "base": base, "grants": list(grants),
                               "denies": list(denies)},
    )  # fmt: skip
    assert r.status_code == 201, r.text
    return r.json()


async def _member(app, user_id: str, email: str, role: str, custom_role: str | None = None) -> None:
    async with app.state.db.sessionmaker() as s:
        s.add(AppUser(id=user_id, oidc_subject=f"oidc:{user_id}", email=email))
        s.add(Membership(org_id="org_default", user_id=user_id, role=role, custom_role=custom_role))
        await s.commit()


async def test_roles_list_permissions_and_crud(api_client):
    perms = (await api_client.get("/v1/org/permissions")).json()
    assert {p["key"] for p in perms} >= {"workspace.read", "run.start", "secrets.manage", "audit.read"}
    assert next(p for p in perms if p["key"] == "org.settings")["admin_only"] is True
    listed = {r["key"]: r for r in (await api_client.get("/v1/org/roles")).json()}
    assert [k for k, r in listed.items() if r["kind"] == "builtin"] == [
        "user",
        "viewer",
        "reviewer",
        "builder",
        "admin",
    ]
    assert listed["admin"]["members"] == 1 and listed["auditor"]["kind"] == "ready_made"
    made = await _role(api_client, "operator", "viewer", grants=["run.start", "workspace.read"])
    assert made["grants"] == ["run.start"]  # what the base has already is not kept
    assert "run.start" in made["permissions"] and "workflow.edit" not in made["permissions"]
    assert (await api_client.post("/v1/org/roles", json={**made, "name": "x"})).status_code == 409
    assert (
        await api_client.post("/v1/org/roles", json={"key": "viewer", "name": "v", "base": "viewer"})
    ).status_code == 409
    bad = await api_client.post("/v1/org/roles", json={"key": "boss", "name": "Boss", "base": "builder",
                                                       "grants": ["org.settings"]})  # fmt: skip
    assert bad.status_code == 422 and "only the admin role" in bad.json()["detail"]
    r = await api_client.put("/v1/org/roles/operator", json={"name": "Operator", "grants": ["run.start"],
                                                            "denies": ["workspace.read"]})  # fmt: skip
    assert r.status_code == 200 and r.json()["denies"] == ["workspace.read"]
    assert (await api_client.put("/v1/org/roles/admin", json={})).status_code == 409
    r = await api_client.put("/v1/org/members", json={"email": "olga@example.com", "role": "operator"})
    assert r.status_code == 200 and (r.json()["role"], r.json()["custom_role"]) == ("viewer", "operator")
    in_use = await api_client.delete("/v1/org/roles/operator")
    assert in_use.status_code == 409 and "in use" in in_use.json()["detail"]
    await api_client.put("/v1/org/members", json={"email": "olga@example.com", "role": "viewer"})
    assert (await api_client.delete("/v1/org/roles/operator")).status_code == 204
    unknown = await api_client.put("/v1/org/members", json={"email": "olga@example.com", "role": "operator"})
    assert unknown.status_code == 422


async def test_a_custom_role_grants_and_denies_through_a_real_token(app, api_client):
    """The whole way: the membership's custom role, read when an API token signs in, decides each request."""
    wf = await make_greeter(api_client)
    await _role(api_client, "operator", "viewer", grants=["run.start"])
    await _role(api_client, "no-secrets", "builder", denies=["secrets.manage"])
    await _member(app, "usr_olga", "olga@example.com", "viewer", "operator")
    await _member(app, "usr_nick", "nick@example.com", "builder", "no-secrets")
    async with app.state.db.sessionmaker() as s:
        _, olga = await TokenService(s).create(
            "org_default", "usr_olga", name="t", role="viewer", holder_role="viewer", expires_in_days=None
        )
        _, nick = await TokenService(s).create(
            "org_default", "usr_nick", name="t", role="builder", holder_role="builder", expires_in_days=None
        )
    as_olga, as_nick = {"Authorization": f"Bearer {olga}"}, {"Authorization": f"Bearer {nick}"}
    me = (await api_client.get("/v1/me", headers=as_olga)).json()
    assert me["custom_role"] == "operator" and "run.start" in me["permissions"]
    run = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}}, headers=as_olga)
    assert run.status_code == 200, run.text
    edit = await api_client.put(f"/v1/workflows/{wf}/layout", json={}, headers=as_olga)
    assert edit.status_code == 403 and "operator" in edit.json()["detail"]
    secret = await api_client.put(f"{P}/secrets/KEY", json={"value": "x"}, headers=as_nick)
    assert secret.status_code == 403 and "secrets.manage" in secret.json()["detail"]
    assert (await api_client.put(f"/v1/workflows/{wf}/layout", json={}, headers=as_nick)).status_code != 403
    # the role changes: the next request sees it (the change forgets what this server remembered)
    await api_client.put("/v1/org/roles/operator", json={"grants": []})
    again = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}}, headers=as_olga)
    assert again.status_code == 403


async def test_a_token_never_does_more_than_its_own_role(app, api_client):
    await _role(api_client, "lead", "builder", grants=["audit.read"])
    await _member(app, "usr_lea", "lea@example.com", "builder", "lead")
    async with app.state.db.sessionmaker() as s:
        _, lead = await TokenService(s).create(
            "org_default", "usr_lea", name="t", role="viewer", holder_role="builder", expires_in_days=None
        )
    as_lead = {"Authorization": f"Bearer {lead}"}
    assert (await api_client.get("/v1/org/audit", headers=as_lead)).status_code == 403  # viewer token: no audit
    assert set((await api_client.get("/v1/me", headers=as_lead)).json()["permissions"]) == {"workspace.read",
                                                                                           "apps.use"}  # fmt: skip


async def test_the_auditor_reads_the_log_and_changes_nothing(app, api_client, act_as):
    wf = await make_greeter(api_client)
    act_as("viewer", "auditor")
    assert (await api_client.get("/v1/org/audit")).status_code == 200
    assert (await api_client.get("/v1/org/spending")).status_code == 200
    assert (await api_client.get(f"/v1/workflows/{wf}")).status_code == 200
    assert (await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {}})).status_code == 403
    assert (
        await api_client.put("/v1/org/members", json={"email": "x@example.com", "role": "viewer"})
    ).status_code == 403
    act_as("viewer")
    assert (await api_client.get("/v1/org/audit")).status_code == 403  # a plain viewer does not


async def test_separation_of_duties(app, api_client, act_as):
    wf = await make_greeter(api_client)
    r = await api_client.put("/v1/org/settings", json={"security": {"separate_publish": True}})
    assert r.status_code == 200 and r.json()["security"]["separate_publish"] is True
    act_as("builder")
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={})
    assert refused.status_code == 403 and "deployment.publish" in refused.json()["detail"]
    assert (await api_client.put(f"/v1/workflows/{wf}/layout", json={})).status_code != 403  # still builds
    assert "deployment.publish" not in (await api_client.get("/v1/me")).json()["permissions"]
    act_as("reviewer", "publisher")  # a publisher releases what builders made
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).status_code == 200
    act_as("admin")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})).status_code == 200
    await api_client.put("/v1/org/settings", json={"security": {"separate_publish": False}})
    act_as("builder")
    assert (await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "staging"})).status_code == 200


async def test_nobody_hands_out_more_than_they_have(app, api_client, act_as):
    """A people manager (a viewer who manages members) invites viewers; they cannot make builders or admins, touch
    an admin, or define a role that does more than they do."""
    await _role(api_client, "people", "viewer", grants=["members.manage"])
    await _member(app, "usr_pm", "pm@example.com", "viewer", "people")
    await _member(app, "usr_bob", "bob@example.com", "builder")
    act_as("viewer", "people", user_id="usr_pm")
    assert (
        await api_client.put("/v1/org/members", json={"email": "v@example.com", "role": "viewer"})
    ).status_code == 200
    up = await api_client.put("/v1/org/members", json={"email": "v@example.com", "role": "builder"})
    assert up.status_code == 403 and "which you do not" in up.json()["detail"]
    assert (
        await api_client.put("/v1/org/members", json={"email": "v@example.com", "role": "admin"})
    ).status_code == 403
    # someone above them is out of reach: neither demoted, removed nor signed out
    down = await api_client.put("/v1/org/members", json={"email": "bob@example.com", "role": "viewer"})
    assert down.status_code == 403
    assert (await api_client.delete("/v1/org/members/usr_bob")).status_code == 403
    assert (await api_client.post("/v1/org/members/usr_bob/sign-out")).status_code == 403
    assert (await api_client.delete("/v1/org/members/usr_dev")).status_code == 403
    more = await api_client.post("/v1/org/roles", json={"key": "runner", "name": "R", "base": "viewer",
                                                        "grants": ["run.start"]})  # fmt: skip
    assert more.status_code == 403
    same = await api_client.post("/v1/org/roles", json={"key": "helper", "name": "H", "base": "viewer"})
    assert same.status_code == 201
    # nor can they widen their own role
    assert (
        await api_client.put("/v1/org/roles/people", json={"grants": ["members.manage", "run.start"]})
    ).status_code == 403
    act_as("builder", user_id="usr_bob")
    assert (
        await api_client.put("/v1/org/members", json={"email": "v@example.com", "role": "viewer"})
    ).status_code == 403


async def test_erasing_a_member_needs_both_permissions_and_no_lesser_role(app, api_client, act_as):
    """It removes the member and answers a data-subject request; an admin stays out of a lesser role's reach."""
    both = ["members.manage", "data.export"]
    await _role(api_client, "exporter", "viewer", grants=both[1:])
    await _role(api_client, "people", "viewer", grants=both[:1])
    await _role(api_client, "privacy", "viewer", grants=both)
    await _member(app, "usr_vic", "vic@example.com", "viewer")
    await _member(app, "usr_adm", "adm@example.com", "admin")

    async def erase(who: str):
        return await api_client.post(f"/v1/org/members/{who}/erase", json={"reason": "DSAR"})

    for role, missing in (("exporter", "members.manage"), ("people", "data.export")):
        act_as("viewer", role, user_id="usr_x")
        r = await erase("usr_vic")
        assert r.status_code == 403 and missing in r.json()["detail"]
    act_as("viewer", "privacy", user_id="usr_x")
    r = await erase("usr_adm")
    assert r.status_code == 403 and "which you do not" in r.json()["detail"]
    async with app.state.db.sessionmaker() as s:
        assert await s.get(Membership, ("org_default", "usr_adm")) is not None
    assert (await erase("usr_vic")).status_code == 200
    act_as("admin")
    assert (await erase("usr_adm")).status_code == 200


async def test_a_project_binding_with_a_custom_role(app, api_client, act_as):
    """With private projects a binding's custom role is what the person may do there, and nowhere else."""
    wf = await make_greeter(api_client)
    await _role(api_client, "operator", "viewer", grants=["run.start"])
    await _member(app, "usr_olga", "olga@example.com", "viewer")
    await api_client.put("/v1/org/settings", json={"security": {"private_projects": True}})
    r = await api_client.put(f"{P}/members", json={"email": "olga@example.com", "role": "operator"})
    assert r.status_code == 200 and (r.json()["role"], r.json()["custom_role"]) == ("viewer", "operator")
    act_as("viewer", user_id="usr_olga")
    assert (await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "A"}})).status_code == 200
    assert (await api_client.put(f"/v1/workflows/{wf}/layout", json={})).status_code == 403
    # a project admin gives only what they have there
    act_as("admin")
    await _role(api_client, "deep", "builder", grants=["audit.read"])
    await _member(app, "usr_pa", "pa@example.com", "viewer")
    await api_client.put(f"{P}/members", json={"email": "pa@example.com", "role": "builder"})
    act_as("viewer", user_id="usr_pa")
    give = await api_client.put(f"{P}/members", json={"email": "olga@example.com", "role": "deep"})
    assert give.status_code == 403  # a project builder is no project admin
    act_as("admin")
    await api_client.put(f"{P}/members", json={"email": "pa@example.com", "role": "admin"})
    act_as("viewer", user_id="usr_pa")  # a project admin has every permission there, and hands them out there only
    give = await api_client.put(f"{P}/members", json={"email": "olga@example.com", "role": "deep"})
    assert give.status_code == 200
    act_as("viewer", user_id="usr_olga")
    assert (await api_client.put(f"/v1/workflows/{wf}/layout", json={})).status_code != 403
    assert (await api_client.get("/v1/org/audit")).status_code == 403  # the organisation's pages: its role counts


async def test_a_custom_role_that_approves_releases(app, api_client, act_as):
    """`deployment.approve` granted beyond the base counts as one of the environment rule's approver roles."""
    from agentcanvas.api.v1.releases import granted
    from agentcanvas.security import permissions

    assert granted("viewer", permissions.of("viewer", None) | {"deployment.approve"})
    assert not granted("reviewer", permissions.builtin("reviewer"))  # the base's own: the rule decides
    assert not granted(None, frozenset({"deployment.approve"}))
