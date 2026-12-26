"""Permissions (SEC-4): every route needs one, and the built-in roles allow exactly what they always did.

The routes come from the OpenAPI document, so a new route is checked the day it is added: its permission's level
must be the role `required_role` (api/deps.py) asks for, so moving a route to a permission whose level differs
changes what a built-in role may do and fails here.
"""

from __future__ import annotations

import re

import pytest

from agentcanvas.api.deps import RANK, CurrentUser, current_user, required_role
from agentcanvas.security import permissions
from agentcanvas.security.permissions import PERMISSIONS, ROLES

METHODS = ("get", "post", "put", "patch", "delete")


def _routes(app) -> list[tuple[str, str]]:
    return [
        (method.upper(), path)
        for path, item in sorted(app.openapi()["paths"].items())
        for method in item
        if method in METHODS
    ]


async def test_every_route_needs_the_permission_its_built_in_role_did(app):
    routes = _routes(app)
    assert len(routes) > 350
    wrong = [
        f"{m} {p}: {permissions.required(m, p)} is a {permissions.level(permissions.required(m, p))} permission, the "
        f"route needs {required_role(m, p)}"
        for m, p in routes
        if permissions.level(permissions.required(m, p)) != required_role(m, p)
    ]
    assert not wrong, "\n".join(wrong)
    # so each built-in role is let through exactly where its rank was
    for role in ROLES:
        have = permissions.builtin(role)
        for m, p in routes:
            needed = permissions.required(m, p)
            assert (needed is None or needed in have) == (RANK[role] >= RANK[required_role(m, p)]), (role, m, p)


def test_the_built_in_matrix_of_well_known_routes():
    """A snapshot: what the five roles may do on routes people rely on."""
    expected = {
        ("GET", "/v1/workflows/{wf_id}"): "viewer",
        ("POST", "/v1/workflows/{wf_id}/validate"): "viewer",
        ("POST", "/v1/inbox/{interrupt_id}/decision"): "reviewer",
        ("POST", "/v1/workflows/{wf_id}/inbox/decisions"): "reviewer",
        ("POST", "/v1/release-requests/{req_id}/approve"): "reviewer",
        ("POST", "/v1/workflows/{wf_id}/runs/stream"): "builder",
        ("POST", "/v1/workflows/{wf_id}/publish"): "builder",
        ("PUT", "/v1/projects/{project_id}/secrets/{name}"): "builder",
        ("PUT", "/v1/org/members"): "admin",
        ("GET", "/v1/org/audit"): "admin",
        ("POST", "/v1/org/runs/stop"): "admin",
        ("GET", "/v1/org/guards"): "viewer",
        ("GET", "/v1/org/guards/events"): "admin",  # which runs a guard stopped: audit material (AIQ-02b)
        ("PUT", "/v1/org/guards/{guard_id}"): "admin",
        ("GET", "/v1/me"): "user",
        ("POST", "/v1/me/tokens"): "user",
        ("GET", "/v1/apps"): "user",
        ("POST", "/v1/apps/{app_id}/runs/stream"): "user",
    }
    for (method, path), level in expected.items():
        assert required_role(method, path) == level, (method, path)
        assert permissions.level(permissions.required(method, path)) == level, (method, path)
        for role in ROLES:
            needed = permissions.required(method, path)
            assert (needed is None or needed in permissions.builtin(role)) == (RANK[role] >= RANK[level])


def test_ready_made_roles_and_definitions():
    auditor = permissions.of("viewer", "auditor")
    assert {"workspace.read", "audit.read", "spending.read"} <= auditor
    assert "run.start" not in auditor and "members.manage" not in auditor
    publisher = permissions.of("reviewer", "publisher")
    assert {"deployment.publish", "deployment.approve", "inbox.decide"} <= publisher
    assert "workflow.edit" not in publisher
    # a role key on another base (the membership's role changed elsewhere) gives that base only
    assert permissions.of("builder", "auditor") == permissions.builtin("builder")
    assert permissions.check_definition("viewer", ["org.settings"], []) == ["only the admin role has org.settings"]
    assert permissions.check_definition("owner", ["nope"], []) == [
        "'owner' is not a built-in role (user, viewer, reviewer, builder, admin)",
        "unknown permissions: nope",
    ]
    assert permissions.builtin("user") == frozenset({"apps.use"})
    assert set(permissions.builtin("admin")) == set(PERMISSIONS)


def test_separation_of_duties_takes_publishing_from_those_who_build():
    builder = permissions.builtin("builder")
    assert "deployment.publish" not in permissions.separated(builder, "builder", True)
    assert "deployment.publish" in permissions.separated(builder, "builder", False)
    assert "deployment.publish" in permissions.separated(permissions.builtin("admin"), "admin", True)
    publisher = permissions.of("reviewer", "publisher")
    assert permissions.separated(publisher, "reviewer", True) == publisher


@pytest.fixture
def act_as(app):
    def act(role: str, custom_role: str | None = None, user_id: str = "usr_dev"):
        app.dependency_overrides[current_user] = lambda: CurrentUser(
            id=user_id, org_id="org_default", role=role, memberships={"org_default": role}, custom_role=custom_role
        )

    yield act
    app.dependency_overrides.pop(current_user, None)


async def test_the_user_role_reaches_only_its_own_account_and_apps(app, api_client, act_as):
    """Default deny: every route but the caller's own account (and, later, the apps shared with them) refuses a
    run-only `user`, reads included."""
    wf = (await api_client.post("/v1/projects/prj_default/workflows", json={"name": "Mine"})).json()
    act_as("user")
    let_through: list[str] = []
    calls = 0
    for method, path in _routes(app):
        if permissions.level(permissions.required(method, path)) == "user":
            continue
        if not path.startswith("/v1/") or path.startswith(("/v1/auth/", "/v1/oauth/")):
            continue
        url = path.replace("{project_id}", "prj_default").replace("{wf_id}", wf["id"])
        r = await api_client.request(
            method, re.sub(r"\{\w+\}", "does_not_exist", url), json={} if method != "GET" else None
        )
        calls += 1
        if r.status_code < 400:
            let_through.append(f"{method} {path} -> {r.status_code}")
    assert calls > 300
    assert not let_through, "a user was let through:\n" + "\n".join(let_through)
    me = (await api_client.get("/v1/me")).json()
    assert me["role"] == "user" and me["permissions"] == ["apps.use"]
    assert (await api_client.get("/v1/projects")).status_code == 403
    assert (await api_client.get(f"/v1/workflows/{wf['id']}")).status_code == 403
    assert (await api_client.post("/v1/me/tokens", json={"name": "t", "role": "user"})).status_code == 201


def test_guard_events_need_the_audit_permission_and_guard_changes_the_policy_one():
    """An auditor reads which runs the organisation's guards stopped; whoever manages policies manages the guards."""
    assert permissions.required("GET", "/v1/org/guards/events") == "audit.read"
    assert permissions.required("POST", "/v1/org/guards") == "policies.manage"
    assert permissions.required("DELETE", "/v1/org/guards/{guard_id}") == "policies.manage"
    assert permissions.required("GET", "/v1/org/guards") == "workspace.read"
    assert "audit.read" in permissions.builtin("admin") and "audit.read" not in permissions.builtin("builder")


def test_a_token_does_what_its_scopes_and_its_owner_both_may():
    builder = permissions.builtin("builder")
    assert permissions.narrowed(builder, None) == builder
    assert permissions.narrowed(builder, []) == frozenset()
    assert permissions.narrowed(builder, ["audit.read", "workspace.read"]) == {"workspace.read"}  # no auditor's right


def test_a_scoped_token_acts_as_the_highest_role_its_scopes_hold_whole():
    everything = sorted(permissions.builtin("admin"))
    assert permissions.within("admin", None) == "admin" and permissions.within("no_role", []) == "no_role"
    for role in ("admin", "builder", "viewer"):  # all a role has, and it is that role still
        assert permissions.within(role, everything) == role
        assert permissions.within("admin", permissions.builtin(role)) == role
    assert permissions.within("admin", [p for p in everything if p != "org.settings"]) == "builder"
    assert permissions.within("admin", ["org.settings"]) == "viewer"  # one right of an admin's makes no admin
    assert permissions.within("user", everything) == "user"  # and no scopes lift the least role


def test_a_custom_role_never_holds_what_only_admins_do():
    assert permissions.builtin("no_role") == frozenset()
    for only in permissions.ADMIN_ONLY:
        assert permissions.check_definition("builder", [only], []) == [f"only the admin role has {only}"]
        assert permissions.check_definition("admin", [only], []) == []
    assert permissions.check_definition("root", ["fly"], ["swim"]) == [
        f"'root' is not a built-in role ({', '.join(ROLES)})", "unknown permissions: fly, swim",
    ]  # fmt: skip
