"""OPS-7a: the service operator's API. Only the people in AGENTCANVAS_OPERATOR_EMAILS, signed in, whatever their role;
nobody else in any sign-in mode, and no API token. Ceilings bind, a suspension refuses sign-in and runs, the usage
export counts what each organisation's spending report counts, support access ends by itself, and every call is in
the audit log of the organisation it concerns."""

from __future__ import annotations

import asyncio
import csv
import io
import re
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select, update
from test_auth import AUDIENCE, ISSUER, SIGNING_JWK, bearer, token
from test_publish import greeter

from agentcanvas.db.models import AuditLog, Membership, ModelSpend, Run, SpendArchive
from agentcanvas.errors import Forbidden
from agentcanvas.ir.models import Workflow
from agentcanvas.security.auth import Authenticator
from agentcanvas.settings import Settings

LONG = int(time.time()) + 86400  # the whole suite may outlast a token's five minutes
ALICE = bearer(token(exp=LONG))  # admin of the default organisation (bootstrap), not an operator
OLIVIA = bearer(token(sub="olivia-sub", email="olivia@example.com", name="Olivia", exp=LONG))  # the operator
CAROL = bearer(token(sub="carol-sub", email="carol@example.com", name="Carol", exp=LONG))  # admin of the tenant below


@pytest.fixture
def settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "auth_mode": "oidc", "oidc_issuer": ISSUER, "oidc_audience": AUDIENCE, "oidc_client_id": "spa",
            "bootstrap_admin_emails": ["alice@example.com"], "operator_emails": ["Olivia@Example.com"],
        }
    )  # fmt: skip


@pytest.fixture
async def client(app):
    app.state.authenticator = Authenticator(app.state.settings, jwks={"keys": [SIGNING_JWK]})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/v1/me", headers=ALICE)).status_code == 200
        r = await c.put("/v1/org/members", headers=ALICE, json={"email": "olivia@example.com", "role": "user"})
        assert r.status_code == 200, r.text
        assert (await c.get("/v1/me", headers=OLIVIA)).json()["role"] == "user"
        yield c


async def tenant(client) -> str:
    r = await client.post(
        "/v1/operator/orgs", headers=OLIVIA, json={"name": "Acme", "admin_email": "carol@example.com"}
    )
    assert r.status_code == 201, r.text
    org_id = r.json()["id"]
    me = await client.get("/v1/me", headers=CAROL)
    assert me.status_code == 200 and me.json()["org_id"] == org_id and me.json()["role"] == "admin", me.text
    return org_id


def operator_routes(app) -> list[tuple[str, str]]:
    return [
        (m.upper(), p)
        for p, item in app.openapi()["paths"].items()
        if p.startswith("/v1/operator/")
        for m in item
        if m in ("get", "post", "put", "delete")
    ]


async def test_nobody_but_a_signed_in_operator_reaches_any_operator_route(app, client):
    routes = operator_routes(app)
    assert len(routes) == 9
    token_value = (await client.post("/v1/me/tokens", headers=OLIVIA, json={"name": "ci", "role": "user"})).json()
    olivia_token = bearer(token_value["token"])
    for method, path in routes:
        url = re.sub(r"\{\w+\}", "org_default", path)
        body = {} if method in ("POST", "PUT") else None
        for who in (ALICE, CAROL, olivia_token):  # an admin, a stranger, the operator's own API token
            r = await client.request(method, url, headers=who, json=body)
            assert r.status_code in (401, 403), (method, path, r.status_code, r.text)
    r = await client.get("/v1/operator/orgs", headers=olivia_token)
    assert r.json()["code"] == "operator_only" and "API token" in r.json()["detail"]
    assert (await client.get("/v1/operator/orgs", headers=OLIVIA)).status_code == 200


async def test_me_tells_the_web_app_who_is_an_operator(client):
    """The operator console's link is shown to operators only (OPS-7b): /me says who is one, as the routes judge."""
    assert (await client.get("/v1/me", headers=OLIVIA)).json()["operator"] is True
    assert (await client.get("/v1/me", headers=ALICE)).json()["operator"] is False  # an admin is not one
    made = (await client.post("/v1/me/tokens", headers=OLIVIA, json={"name": "ci", "role": "user"})).json()
    assert (await client.get("/v1/me", headers=bearer(made["token"]))).json()["operator"] is False  # nor her token


async def test_in_dev_mode_the_development_admin_is_an_operator_only_when_listed(tmp_path):
    from agentcanvas.api.main import create_app

    for listed, status in (([], 403), (["dev@localhost"], 200)):
        s = Settings(env="test", database_url=f"sqlite+aiosqlite:///{tmp_path}/{len(listed)}.db",
                     workspaces_dir=str(tmp_path / "ws"), operator_emails=listed)  # fmt: skip
        app = create_app(s)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
                assert (await c.get("/v1/operator/orgs")).status_code == status
                assert (await c.get("/v1/me")).json()["operator"] is (status == 200)


async def test_organisations_are_listed_made_and_read_and_each_call_is_in_their_log(app, client):
    org_id = await tenant(client)
    listed = (await client.get("/v1/operator/orgs", headers=OLIVIA)).json()
    assert {o["id"]: (o["members"], o["projects"], o["status"]) for o in listed} == {
        "org_default": (2, 1, "active"),
        org_id: (1, 1, "active"),
    }
    assert [o["id"] for o in (await client.get("/v1/operator/orgs?q=acm", headers=OLIVIA)).json()] == [org_id]
    detail = (await client.get(f"/v1/operator/orgs/{org_id}", headers=OLIVIA)).json()
    assert detail["name"] == "Acme" and [m["email"] for m in detail["members_list"]] == ["carol@example.com"]
    assert detail["runs_30d"] == 0 and detail["storage_bytes"] == {"files": 0, "exports": 0}
    assert detail["suspended"] is None and detail["quotas"] == {}
    assert (await client.get("/v1/operator/orgs/org_nope", headers=OLIVIA)).status_code == 404
    async with app.state.db.sessionmaker() as s:
        rows = (await s.execute(select(AuditLog.org_id, AuditLog.action, AuditLog.detail))).all()
    mine = {(o, a) for o, a, _ in rows}
    assert {
        (org_id, "operator_create_org"),
        (org_id, "operator_read_org"),
        ("org_default", "operator_list_orgs"),
    } <= mine
    assert ("org_default", "operator_create_org") not in mine  # in the organisation it made, not the operator's
    created = next(d for o, a, d in rows if a == "operator_create_org")
    assert created["caller"] == "operator" and created["admin_email"] == "carol@example.com"
    # the organisation's admin reads them in its own log
    log = (await client.get("/v1/org/audit", headers=CAROL)).json()
    assert {"operator_create_org", "operator_read_org"} <= {e["action"] for e in log}


async def test_the_operators_ceilings_bind_the_organisation(app, client):
    org_id = await tenant(client)
    quotas = {"max_concurrent_runs": 2, "max_cost_usd_month": 10, "max_actions_per_run": 20}
    r = await client.put(f"/v1/operator/orgs/{org_id}/quotas", headers=OLIVIA, json=quotas)
    assert r.status_code == 200, r.text
    assert r.json()["quotas"] == {"max_concurrent_runs": 2, "max_cost_usd_month": 10, "max_actions_per_run": 20}
    assert r.json()["limits"]["max_concurrent_runs"] == 2  # the server has none here: the operator's applies
    own = (await client.get("/v1/org/settings", headers=CAROL)).json()["limits"]
    assert own["effective"]["max_concurrent_runs"] == 2 and own["operator"]["max_cost_usd_month"] == 10
    refused = await client.put("/v1/org/settings", headers=CAROL, json={"limits": {"max_concurrent_runs": 5}})
    assert refused.status_code == 422 and "operator of this service limits this to 2" in refused.json()["detail"]
    assert (await client.put("/v1/org/settings", headers=CAROL, json={"limits": {"max_concurrent_runs": 1}})).is_success
    # the organisation's own save keeps the operator's values, and the runner reads them
    assert (await client.get("/v1/org/settings", headers=CAROL)).json()["limits"]["operator"][
        "max_concurrent_runs"
    ] == 2
    project = (await client.get("/v1/projects", headers=CAROL)).json()[0]["id"]
    applied = await app.state.org_settings.for_project(app.state.settings, project)
    assert (applied.max_concurrent_runs, applied.max_cost_usd_month, applied.max_actions_per_run) == (1, 10, 20)
    # above the server's own ceiling: refused (the server allows 50 actions a run)
    high = await client.put(f"/v1/operator/orgs/{org_id}/quotas", headers=OLIVIA, json={"max_actions_per_run": 100})
    assert high.status_code == 422 and "AGENTCANVAS_MAX_ACTIONS_PER_RUN" in high.json()["detail"]
    cleared = await client.put(f"/v1/operator/orgs/{org_id}/quotas", headers=OLIVIA, json={})
    assert cleared.json()["quotas"] == {}
    assert (await client.put("/v1/org/settings", headers=CAROL, json={"limits": {"max_concurrent_runs": 5}})).is_success


async def test_a_suspension_refuses_sign_in_and_runs_until_resumed(app, client):
    org_id = await tenant(client)
    project = (await client.get("/v1/projects", headers=CAROL)).json()[0]["id"]
    wf = (await client.post(f"/v1/projects/{project}/workflows", headers=CAROL, json={"name": "G"})).json()
    r = await client.put(f"/v1/workflows/{wf['id']}", headers={**CAROL, "If-Match": "1"},
                         json={"ir": greeter(wf["id"], "Hi")})  # fmt: skip
    assert r.status_code == 200, r.text
    workflow = Workflow.model_validate(r.json()["ir"])

    scim = bearer((await client.post("/v1/org/scim/token", headers=CAROL)).json()["token"])
    assert (await client.get("/scim/v2/Users", headers=scim)).status_code == 200

    blank = await client.post(f"/v1/operator/orgs/{org_id}/suspend", headers=OLIVIA, json={"reason": "  "})
    assert blank.status_code == 422, blank.text
    r = await client.post(f"/v1/operator/orgs/{org_id}/suspend", headers=OLIVIA, json={"reason": "unpaid invoice"})
    assert r.status_code == 200 and r.json() == {"status": "suspended", "stopped_runs": 0}, r.text
    refused = await client.get("/v1/me", headers=CAROL)
    assert refused.status_code == 403 and refused.json()["code"] == "organisation_suspended_by_operator"
    assert "unpaid invoice" in refused.json()["detail"]
    with pytest.raises(Forbidden):
        await app.state.runner.start(workflow, input={"who": "Ada"})
    assert (await client.get("/scim/v2/Users", headers=scim)).status_code == 403
    assert (await client.post(f"/v1/operator/orgs/{org_id}/suspend", headers=OLIVIA,
                              json={"reason": "again"})).status_code == 409  # fmt: skip
    detail = (await client.get(f"/v1/operator/orgs/{org_id}", headers=OLIVIA)).json()
    assert detail["status"] == "suspended" and detail["suspended"]["by"] == "olivia@example.com"
    assert (await client.get("/v1/me", headers=ALICE)).status_code == 200  # other organisations are untouched

    assert (await client.post(f"/v1/operator/orgs/{org_id}/resume", headers=OLIVIA)).status_code == 204
    assert (await client.get("/v1/me", headers=CAROL)).status_code == 200
    h = await app.state.runner.start(workflow, input={"who": "Ada"})
    await asyncio.wait_for(h.done.wait(), 10)
    assert (await client.post(f"/v1/operator/orgs/{org_id}/resume", headers=OLIVIA)).status_code == 409
    async with app.state.db.sessionmaker() as s:
        actions = [a for (a,) in (await s.execute(select(AuditLog.action).where(AuditLog.org_id == org_id))).all()]
    assert "operator_suspend_org" in actions and "operator_resume_org" in actions


async def test_an_operator_who_suspends_their_own_organisation_can_resume_it(app, client):
    """The console and the operator token work whatever became of the organisation the operator works in: the only
    operator, a member of just this one, would otherwise have locked everybody out for good."""
    made = await client.post("/v1/me/tokens", headers=OLIVIA,
                             json={"name": "ops", "role": "user", "scopes": ["operator"]})  # fmt: skip
    assert made.status_code == 201, made.text
    ops = bearer(made.json()["token"])
    for who in (OLIVIA, ops):
        r = await client.post("/v1/operator/orgs/org_default/suspend", headers=OLIVIA, json={"reason": "a test"})
        assert r.status_code == 200, r.text
        assert (await client.get("/v1/operator/orgs", headers=who)).status_code == 200
        assert (await client.get("/v1/operator/orgs/org_default", headers=who)).json()["status"] == "suspended"
        me = (await client.get("/v1/me", headers=OLIVIA)).json()
        assert me["operator"] is True and "suspended by the operator" in me["org_closed"]
        # nothing else of the organisation opens, for them or for anyone, its admin included
        for path in ("/v1/projects", "/v1/org/settings", "/v1/me/tokens"):
            assert (await client.get(path, headers=OLIVIA)).status_code == 403, path
        assert (await client.get("/v1/me", headers=ALICE)).status_code == 403
        assert (await client.get("/v1/operator/orgs", headers=ALICE)).status_code == 403
        r = await client.post("/v1/operator/orgs/org_default/resume", headers=who)
        assert r.status_code == 204, r.text
        assert (await client.get("/v1/me", headers=ALICE)).json()["org_closed"] is None


async def test_the_service_keeps_an_operator_who_can_sign_in(app, client):
    """Deleting the operators' only organisation, or taking the last operator out of it, would lock the operator API."""
    olivia = (await client.get("/v1/me", headers=OLIVIA)).json()["id"]
    name = (await client.get("/v1/me", headers=ALICE)).json()["org_names"]["org_default"]
    bye = {"confirm": name, "reason": "over"}
    tries = [
        ("DELETE", "/v1/org", bye),
        ("DELETE", f"/v1/org/members/{olivia}", None),
        ("POST", f"/v1/org/members/{olivia}/erase", {"reason": "asked"}),
    ]
    for method, path, body in tries:
        r = await client.request(method, path, headers=ALICE, json=body)
        assert r.status_code == 409 and r.json()["code"] == "last_operator", (method, path, r.text)
    assert (await client.get("/v1/operator/orgs", headers=OLIVIA)).status_code == 200
    # an organisation without operators is deleted as before, and so is this one once an operator sits elsewhere
    await tenant(client)
    assert (
        await client.request("DELETE", "/v1/org", headers=CAROL, json={"confirm": "Acme", "reason": "x"})
    ).status_code == 202
    other = (await client.post("/v1/operator/orgs", headers=OLIVIA, json={"name": "Ops"})).json()["id"]
    async with app.state.db.sessionmaker() as s:
        s.add(Membership(org_id=other, user_id=olivia, role="user", accepted=True))
        await s.commit()
    assert (await client.request("DELETE", "/v1/org", headers=ALICE, json=bye)).status_code == 202
    assert (await client.get("/v1/operator/orgs", headers=OLIVIA)).status_code == 200


async def _spend(app, client) -> None:
    """Runs of the default organisation with a cost, a deleted conversation's (spend_archive) and the Copilot's."""
    wf = (await client.post("/v1/projects/prj_default/workflows", headers=ALICE, json={"name": "G"})).json()
    r = await client.put(f"/v1/workflows/{wf['id']}", headers={**ALICE, "If-Match": "1"},
                         json={"ir": greeter(wf["id"], "Hi")})  # fmt: skip
    workflow = Workflow.model_validate(r.json()["ir"])
    for _ in range(2):
        h = await app.state.runner.start(workflow, input={"who": "Ada"})
        await asyncio.wait_for(h.done.wait(), 10)
    now = datetime.now(UTC)
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(Run).values(cost_usd=Decimal("1.25"), tokens_in=100, tokens_out=20))
        s.add(SpendArchive(workflow_id=wf["id"], hour=now.replace(minute=0, second=0, microsecond=0), runs=3,
                           tokens_in=30, tokens_out=3, cost_usd=Decimal("0.5")))  # fmt: skip
        s.add(ModelSpend(project_id="prj_default", hour=now.replace(minute=0, second=0, microsecond=0), kind="copilot",
                         calls=4, tokens_in=40, tokens_out=4, cost_usd=Decimal("0.2")))  # fmt: skip
        await s.commit()


async def test_usage_counts_what_the_spending_report_counts_as_json_and_csv(app, client):
    await tenant(client)
    await _spend(app, client)
    since = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    report = (await client.get("/v1/org/spending", headers=ALICE, params={"since": since})).json()
    r = await client.get("/v1/operator/usage", headers=OLIVIA, params={"since": since})
    assert r.status_code == 200, r.text
    rows = {row["org_id"]: row for row in r.json()["rows"]}
    mine = rows["org_default"]
    assert mine["runs"] == report["total"]["runs"] == 5
    assert mine["cost_usd"] == report["total"]["cost_usd"] == 3.0
    assert mine["tokens_in"] == report["total"]["tokens_in"]
    assert mine["other_cost_usd"] == sum(o["cost_usd"] for o in report["outside_runs"]) == 0.2
    assert mine["other_calls"] == 4 and mine["total_cost_usd"] == 3.2

    by_project = (await client.get("/v1/operator/usage", headers=OLIVIA,
                                   params={"since": since, "group_by": "project"})).json()["rows"]  # fmt: skip
    assert [(x["project_id"], x["total_cost_usd"]) for x in by_project] == [("prj_default", 3.2)]
    day_params = {"since": since, "group_by": "day", "org_id": "org_default"}
    by_day = (await client.get("/v1/operator/usage", headers=OLIVIA, params=day_params)).json()["rows"]
    assert sum(x["total_cost_usd"] for x in by_day) == pytest.approx(3.2)
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", x["day"]) for x in by_day)

    exported = await client.get("/v1/operator/usage", headers=OLIVIA, params={"since": since, "format": "csv"})
    assert exported.headers["content-type"].startswith("text/csv")
    assert exported.headers["content-disposition"].startswith('attachment; filename="usage-org-')
    table = list(csv.DictReader(io.StringIO(exported.text.lstrip("\ufeff"))))
    total = sum(float(x["total_cost_usd"]) for x in table)
    assert total == pytest.approx(3.2)  # = the organisations' spending reports, added up
    bad = await client.get("/v1/operator/usage", headers=OLIVIA, params={"since": "2027-01-02", "until": "2027-01-01"})
    assert bad.status_code == 422


async def test_names_in_the_csv_cannot_run_as_formulas(app, client):
    r = await client.post("/v1/operator/orgs", headers=OLIVIA, json={"name": '=HYPERLINK("http://x")'})
    org_id = r.json()["id"]
    async with app.state.db.sessionmaker() as s:
        s.add(ModelSpend(project_id=(await client.get(f"/v1/operator/orgs/{org_id}", headers=OLIVIA)).json()[
            "projects_list"][0]["id"], hour=datetime.now(UTC).replace(minute=0, second=0, microsecond=0),
            kind="copilot", calls=1, tokens_in=1, tokens_out=1, cost_usd=Decimal("0.1")))  # fmt: skip
        await s.commit()
    text = (await client.get("/v1/operator/usage", headers=OLIVIA, params={"format": "csv"})).text
    row = next(x for x in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))) if x["org_id"] == org_id)
    assert row["org_name"].startswith("'=")


async def test_support_access_is_a_viewer_seat_that_admins_see_and_that_ends_by_itself(app, client):
    org_id = await tenant(client)
    as_support = {**OLIVIA, "X-Org-Id": org_id}
    assert (await client.get("/v1/projects", headers=as_support)).status_code == 403  # not a member yet
    r = await client.post(f"/v1/operator/orgs/{org_id}/support-access", headers=OLIVIA,
                          json={"hours": 2, "reason": "ticket 4711"})  # fmt: skip
    assert r.status_code == 201 and r.json()["role"] == "viewer", r.text
    members = {m["email"]: m for m in (await client.get("/v1/org/members", headers=CAROL)).json()}
    assert members["olivia@example.com"]["support_reason"] == "ticket 4711"
    assert members["olivia@example.com"]["support_until"] and members["olivia@example.com"]["role"] == "viewer"
    projects = await client.get("/v1/projects", headers=as_support)
    assert projects.status_code == 200 and len(projects.json()) == 1
    write = await client.post(
        f"/v1/projects/{projects.json()[0]['id']}/workflows", headers=as_support, json={"name": "x"}
    )
    assert write.status_code == 403  # a viewer
    tok = await client.post("/v1/me/tokens", headers=as_support, json={"name": "t", "role": "viewer"})
    assert tok.status_code == 201, tok.text
    assert (await client.get("/v1/projects", headers=bearer(tok.json()["token"]))).status_code == 401  # never a token
    # already a member (of the default organisation): no seat on top of their own role
    again = await client.post("/v1/operator/orgs/org_default/support-access", headers=OLIVIA, json={"reason": "x"})
    assert again.status_code == 409
    too_long = await client.post(f"/v1/operator/orgs/{org_id}/support-access", headers=OLIVIA,
                                 json={"hours": 100, "reason": "x"})  # fmt: skip
    assert too_long.status_code == 422

    async with app.state.db.sessionmaker() as s:  # its time is over
        await s.execute(update(Membership).where(Membership.org_id == org_id, Membership.support_until.is_not(None))
                        .values(support_until=datetime.now(UTC) - timedelta(minutes=1)))  # fmt: skip
        await s.commit()
    assert (await client.get("/v1/projects", headers=as_support)).status_code == 403
    assert await app.state.retention.expire_support(datetime.now(UTC)) == 1
    async with app.state.db.sessionmaker() as s:
        ended = (await s.execute(select(AuditLog.action).where(AuditLog.org_id == org_id))).scalars().all()
        assert await s.get(Membership, (org_id, (await client.get("/v1/me", headers=OLIVIA)).json()["id"])) is None
    assert {"operator_grant_support", "support_access_ended"} <= set(ended)
    # granted again, then ended by the operator
    assert (await client.post(f"/v1/operator/orgs/{org_id}/support-access", headers=OLIVIA,
                              json={"reason": "again"})).status_code == 201  # fmt: skip
    assert (await client.delete(f"/v1/operator/orgs/{org_id}/support-access", headers=OLIVIA)).status_code == 204
    assert (await client.delete(f"/v1/operator/orgs/{org_id}/support-access", headers=OLIVIA)).status_code == 404


async def test_one_request_naming_the_support_organisation_moves_the_operator_there_and_back(client):
    """The console's "Work in this organisation" (OPS-7b): a request with X-Org-Id makes the organisation the
    sign-in's default, so the web app, which sends no header, works there next; and back to their own likewise."""
    org_id = await tenant(client)
    assert (await client.get("/v1/me", headers=OLIVIA)).json()["org_id"] == "org_default"
    r = await client.post(f"/v1/operator/orgs/{org_id}/support-access", headers=OLIVIA, json={"reason": "ticket 1"})
    assert r.status_code == 201, r.text
    assert (await client.get("/v1/me", headers={**OLIVIA, "X-Org-Id": org_id})).json()["org_id"] == org_id
    me = (await client.get("/v1/me", headers=OLIVIA)).json()
    assert me["org_id"] == org_id and me["role"] == "viewer" and me["operator"] is True
    assert (await client.get("/v1/operator/orgs", headers=OLIVIA)).status_code == 200  # the console still opens
    assert (await client.get("/v1/me", headers={**OLIVIA, "X-Org-Id": "org_default"})).json()["org_id"] == "org_default"
    assert (await client.get("/v1/me", headers=OLIVIA)).json()["org_id"] == "org_default"


async def test_the_public_status_says_one_word(app, client):
    r = await client.get("/v1/status")
    assert r.status_code == 200 and r.json()["status"] == "operational"
    assert set(r.json()) == {"status", "checked_at"}
