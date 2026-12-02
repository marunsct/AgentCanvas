# ruff: noqa: F811  (the fixtures of test_matura are imported by name, as pytest needs)
"""The isolation audit's fixes A1 and A4 that need Matura mode (docs/review/2026-12-02-isolation-audit.md, F1 and F6):
ID tokens are refused, and a workflow with no known project fails closed."""

import pytest
from test_matura import ACME, ANA, as_user, client, event, grant, member, roles_defined, send, settings, tenant, user  # noqa: F401
from test_publish import greeter

from agentcanvas.errors import Unauthorized, Unavailable
from agentcanvas.ir.models import Workflow
from agentcanvas.security.auth import check_access_token
from agentcanvas.services import projects as projects_module

# --- A1 / F1: ID tokens ----------------------------------------------------------------------------------------------


def test_the_token_type_rules_of_the_contract():
    check_access_token({"typ": "JWT"}, {"typ": "Bearer"})
    check_access_token({"typ": "at+jwt"}, {})  # no typ claim, none of the ID token's claims: accepted
    check_access_token({"typ": "Application/AT+JWT"}, {})
    check_access_token({}, {"sub": "x"})
    for header, claims in (
        ({"typ": "logout+jwt"}, {}),
        ({"typ": 5}, {}),
        ({}, {"typ": "ID"}),
        ({}, {"typ": "Refresh"}),
        ({}, {"typ": "Offline"}),
        ({}, {"typ": "Logout"}),
        ({}, {"typ": "DPoP"}),
        ({}, {"typ": "bearer"}),  # the claim is compared as it is
        ({}, {"nonce": "n"}),
        ({}, {"at_hash": "h"}),
        ({}, {"c_hash": "h"}),
        ({}, {"events": {}}),
    ):
        with pytest.raises(Unauthorized):
            check_access_token(header, claims)
    check_access_token({}, {"typ": "Bearer", "nonce": "n"})  # `typ` Bearer decides, as in the SDKs


async def test_matura_mode_refuses_id_tokens_and_the_other_signed_tokens(client):
    for extra in (
        {"typ": "ID"},
        {"typ": "Refresh"},
        {"nonce": "n-0S6"},
        {"at_hash": "x"},
        {"events": {}},
    ):
        r = await client.get("/v1/me", headers=as_user(ANA, ACME, "builder", **extra))
        assert r.status_code == 401, (extra, r.text)
        assert "not an access token" in r.json()["detail"]
    assert (await client.get("/v1/me", headers=as_user(ANA, ACME, "builder", typ="Bearer"))).status_code == 200
    assert (
        await client.get("/v1/me", headers=as_user(ANA, ACME, "builder"))
    ).status_code == 200  # test issuers omit it


async def test_a_run_is_refused_when_its_workflow_has_no_project_in_matura_mode(client, app):
    await roles_defined(client)
    for ev in (
        event("tenant", "tenant.created", tenant(ACME)),
        event("user", "user.created", user(ANA, "ana@acme.test")),
        event("membership", "membership.created", member(ANA, ACME, "admin")),
        event("grant", "grant.added", grant(ANA, "admin", ACME)),
    ):
        assert (await send(client, ev)).status_code == 204
    h = as_user(ANA, ACME, "admin")
    wf_id = (await client.post("/v1/projects/prj_none/workflows", json={"name": "x"}, headers=h)).json().get("id")
    assert wf_id is None  # there is no such project: the workflow cannot be made either
    project = (await client.post("/v1/projects", json={"name": "Acme bots"}, headers=h)).json()["id"]
    wf_id = (await client.post(f"/v1/projects/{project}/workflows", json={"name": "Greeter"}, headers=h)).json()["id"]
    put = await client.put(
        f"/v1/workflows/{wf_id}",
        json={"ir": greeter(wf_id, "Hi")},
        headers={**h, "If-Match": "1"},
    )
    assert put.status_code == 200, put.text
    projects_module.PROJECT_OF.pop(wf_id, None)  # as after a restart, in a process that never loaded it
    with pytest.raises(Unavailable):
        app.state.projects.project_of(wf_id)
    wf = Workflow.model_validate(greeter(wf_id, "Hi"))
    projects_module.PROJECT_OF[wf_id] = project  # `runner.start` reads the project from the database and sets it again
    assert (await app.state.runner.start(wf, input={"who": "Bo"})).run_id
