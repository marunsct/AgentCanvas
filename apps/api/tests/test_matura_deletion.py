# ruff: noqa: F811  (the fixtures of test_matura are imported by name, as pytest needs)
"""W0: Matura deletes an organisation (`tenant.deleting`), and AgentCanvas deletes its data with the offboarding job and
then tells Matura (`POST /v1/apps/{app}/placements/{tid}:deleted`). `suspended` (which is also what a requested deletion
looks like during its grace period) deletes nothing. The Postgres test runs the job as the API's own database role."""

import asyncio
import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from owner import owner_session
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from test_matura import (  # noqa: F401 - fixtures
    ACME,
    ANA,
    BEN,
    GLOBEX,
    as_user,
    client,
    event,
    grant,
    member,
    roles_defined,
    send,
    settings,
    tenant,
    user,
)
from test_offboarding import rows_of
from test_publish import greeter

from agentcanvas.db.models import (
    AppUser,
    AuditAnchor,
    AuditLog,
    Membership,
    Organization,
    OrgNotifier,
    SpendCapAlert,
)
from agentcanvas.db.session import async_url
from agentcanvas.ir.models import Workflow
from agentcanvas.services import matura
from agentcanvas.services.matura import AppAPI

URL = os.getenv("TEST_DATABASE_URL") or ""
postgres = pytest.mark.skipif(not URL.startswith("postgres"), reason="the API's role and its grants need Postgres")
APP_ROLE = "agentcanvas_w0_app"  # roles belong to the whole Postgres server: a name of this test's own


class FakeMatura:
    """What maturad answers to `placements/{tid}:deleted`."""

    def __init__(self):
        self.calls: list[str] = []
        self.fail: Exception | None = None

    async def placement_deleted(self, tenant_id: str) -> dict:
        self.calls.append(tenant_id)
        if self.fail is not None:
            raise self.fail
        return {"state": "deleted"}


def refused(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://matura.test/x:deleted")
    return httpx.HTTPStatusError("no", request=request, response=httpx.Response(status, request=request))


@pytest.fixture(autouse=True)
def fresh_throttle():
    matura._NEXT_CALL.clear()
    yield
    matura._NEXT_CALL.clear()


async def seed_tenant(client, tid=ACME, uid=ANA, email="ana@acme.test", name="Acme Corp", slug="acme"):
    """A tenant with one admin as Matura sends it, and the organisation and person AgentCanvas then holds."""
    await roles_defined(client)
    for ev in (
        event("tenant", "tenant.created", tenant(tid, name, slug)),
        event("user", "user.created", user(uid, email, "Ana")),
        event("membership", "membership.created", member(uid, tid, "admin")),
        event("grant", "grant.added", grant(uid, "admin", tid)),
    ):
        assert (await send(client, ev)).status_code == 204
    me = await client.get("/v1/me", headers=as_user(uid, tid, "admin", slug=slug))
    assert me.status_code == 200, me.text


async def org(app, tid=ACME) -> Organization | None:
    async with app.state.db.sessionmaker() as s:
        return await s.get(Organization, tid, populate_existing=True)


async def contract_rows(app, tid=ACME) -> dict[str, int]:
    out = {}
    async with app.state.db.engine.connect() as conn:
        for table in ("matura_membership", "matura_role_grant", "matura_workspace"):
            q = text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t")
            out[table] = (await conn.execute(q, {"t": matura._id(conn, tid)})).scalar() or 0
        out["matura_user"] = (await conn.execute(text("SELECT count(*) FROM matura_user"))).scalar() or 0
        out["tenant"] = (await conn.execute(text("SELECT count(*) FROM matura_tenant"))).scalar() or 0
    return out


async def test_suspended_deletes_nothing_and_a_restored_organisation_is_untouched(client, app):
    await seed_tenant(client)
    api = app.state.offboarding.matura_api = FakeMatura()
    suspended = tenant(ACME, "Acme Corp", "acme", "suspended")
    assert (await send(client, event("tenant", "tenant.suspended", suspended))).status_code == 204
    row = await org(app)
    assert row is not None and row.settings[matura.SUSPENDED] is True
    assert row.suspended_at is None and row.delete_after is None  # closed, not due: a pending deletion is Matura's
    later = datetime.now(UTC) + timedelta(days=60)
    assert await app.state.offboarding.tick(later) == []
    assert api.calls == [] and (await org(app)).deleted_at is None  # type: ignore[union-attr]
    # restored: open again, nothing was lost
    assert (
        await send(
            client,
            event("tenant", "tenant.restored", tenant(ACME, "Acme Corp", "acme")),
        )
    ).status_code == 204
    assert (await org(app)).settings is None  # type: ignore[union-attr]
    assert (await client.get("/v1/me", headers=as_user(ANA, ACME, "admin"))).status_code == 200


async def test_an_older_deleting_event_does_not_reopen_the_decision(client, app):
    """The stored state decides: a `deleting` event older than the stored `active` changes nothing."""
    await seed_tenant(client)
    assert (
        await send(
            client,
            event(
                "tenant",
                "tenant.updated",
                tenant(ACME, "Acme Corp", "acme"),
                version=900,
            ),
        )
    ).status_code == 204
    old = event(
        "tenant",
        "tenant.deleting",
        tenant(ACME, "Acme Corp", "acme", "deleting"),
        version=5,
    )
    assert (await send(client, old)).status_code == 204
    row = await org(app)
    assert row is not None and row.suspended_at is None and row.delete_after is None


async def test_deleting_marks_the_organisation_and_the_job_deletes_it_and_tells_matura(client, app):
    await seed_tenant(client)
    api = app.state.offboarding.matura_api = FakeMatura()
    made = await client.post("/v1/projects", json={"name": "Acme bots"}, headers=as_user(ANA, ACME, "admin"))
    assert made.status_code == 201, made.text
    assert await rows_of(app, ACME)

    deleting = tenant(ACME, "Acme Corp", "acme", "deleting")
    assert (await send(client, event("tenant", "tenant.deleting", deleting))).status_code == 204
    row = await org(app)
    assert row is not None and row.suspended_at is not None and row.deleted_at is None
    assert (
        row.delete_after is not None and row.delete_after <= datetime.now(UTC) and row.deletion_requested_by == "matura"
    )
    refused_now = await client.get("/v1/projects", headers=as_user(ANA, ACME, "admin"))
    assert refused_now.status_code == 403  # closed at once
    assert api.calls == []  # Matura is told when the data is gone, not before

    # the same event again (the feed redelivers), and the catch-up: nothing changes
    assert (await send(client, event("tenant", "tenant.deleting", deleting))).status_code == 204
    again = await org(app)
    assert again.suspended_at == row.suspended_at and again.delete_after == row.delete_after  # type: ignore[union-attr]

    assert await app.state.offboarding.tick(datetime.now(UTC)) == [ACME]
    assert api.calls == [ACME]
    assert await rows_of(app, ACME) == {}
    row = await org(app)
    assert row is not None and row.deleted_at is not None and row.name == "Deleted organisation"
    assert row.settings == {matura.DATA_DELETED: True}
    left = await contract_rows(app)
    assert left["matura_membership"] == left["matura_role_grant"] == 0
    assert left["matura_user"] == 0 and left["tenant"] == 1  # Ana's name and email are gone; the tenant's row stays
    async with app.state.db.sessionmaker() as s:
        ana = await s.get(AppUser, ANA)
        assert ana is not None and ana.email == "" and ana.oidc_subject == f"erased:{ANA}"
        kept = sorted((await s.scalars(select(AuditLog.action).where(AuditLog.org_id == ACME))).all())
        assert kept == ["delete_organization", "purge_organization"]
        source = await s.scalar(select(AuditLog.detail).where(AuditLog.action == "delete_organization"))
        assert source["source"] == "matura"

    # later rounds, and the `tenant.deleted` that follows, do nothing more and call Matura no more
    assert await app.state.offboarding.tick(datetime.now(UTC)) == []
    assert (
        await send(
            client,
            event("tenant", "tenant.deleted", tenant(ACME, "Acme Corp", "acme", "deleted")),
        )
    ).status_code == 204
    assert await app.state.offboarding.tick(datetime.now(UTC)) == []
    assert api.calls == [ACME]
    assert (await org(app)).name == "Deleted organisation"  # type: ignore[union-attr]  # the tombstone keeps its name


async def test_a_failed_confirmation_is_not_marked_and_is_repeated(client, app):
    await seed_tenant(client)
    api = app.state.offboarding.matura_api = FakeMatura()
    assert (
        await send(
            client,
            event(
                "tenant",
                "tenant.deleting",
                tenant(ACME, "Acme Corp", "acme", "deleting"),
            ),
        )
    ).status_code == 204
    api.fail = refused(503)
    now = datetime.now(UTC)
    assert await app.state.offboarding.tick(now) == [ACME]  # the data is deleted
    assert api.calls == [ACME]
    row = await org(app)
    assert row is not None and row.deleted_at is not None and matura.DATA_DELETED not in (row.settings or {})
    assert (await contract_rows(app))["matura_membership"] == 1  # nothing is removed before Matura has been told
    await app.state.offboarding.tick(now)  # a moment later: backing off
    assert api.calls == [ACME]
    # an unreachable Matura is the same
    matura._NEXT_CALL.clear()
    api.fail = httpx.ConnectError("down")
    await app.state.offboarding.tick(now)
    assert len(api.calls) == 2 and (await contract_rows(app))["matura_membership"] == 1
    # after the pause it works
    matura._NEXT_CALL.clear()
    api.fail = None
    await app.state.offboarding.tick(now)
    assert len(api.calls) == 3
    assert (await org(app)).settings == {matura.DATA_DELETED: True}  # type: ignore[union-attr]
    assert (await contract_rows(app))["matura_membership"] == 0


async def test_matura_is_not_told_while_the_organisation_is_still_being_deleted(client, app):
    """Another replica holds the organisation: nothing is deleted yet, so nothing is confirmed."""
    await seed_tenant(client)
    api = app.state.offboarding.matura_api = FakeMatura()
    assert (
        await send(
            client,
            event(
                "tenant",
                "tenant.deleting",
                tenant(ACME, "Acme Corp", "acme", "deleting"),
            ),
        )
    ).status_code == 204
    job = app.state.offboarding
    later = datetime.now(UTC) + timedelta(minutes=1)
    assert await job._claim(ACME, later)  # held by another replica
    assert await job.tick(later) == []
    assert api.calls == [] and (await org(app)).deleted_at is None  # type: ignore[union-attr]
    assert (await contract_rows(app))["matura_membership"] == 1


async def test_a_missed_event_is_caught_up_from_the_stored_status(client, app):
    """The hook did not run (a restart in between): the stored `deleting` is still enough for the next round."""
    await seed_tenant(client)
    api = app.state.offboarding.matura_api = FakeMatura()
    async with app.state.db.engine.begin() as conn:
        await conn.execute(
            text("UPDATE matura_tenant SET status = 'deleting' WHERE id = :t"),
            {"t": matura._id(conn, ACME)},
        )
    assert (await org(app)).suspended_at is None  # type: ignore[union-attr]
    assert await app.state.offboarding.tick(datetime.now(UTC) + timedelta(seconds=1)) == [ACME]
    assert api.calls == [ACME] and await rows_of(app, ACME) == {}


async def test_only_the_deleted_tenant_goes_and_a_person_in_two_tenants_keeps_their_profile(client, app):
    await seed_tenant(client)
    assert (
        await send(
            client,
            event("tenant", "tenant.created", tenant(GLOBEX, "Globex", "globex")),
        )
    ).status_code == 204
    assert (await send(client, event("user", "user.created", user(BEN, "ben@globex.test", "Ben")))).status_code == 204
    for uid in (ANA, BEN):  # Ana is in both, Ben only in Globex
        ev = event("membership", "membership.created", member(uid, GLOBEX, "admin"))
        assert (await send(client, ev)).status_code == 204
    assert (await send(client, event("grant", "grant.added", grant(BEN, "admin", GLOBEX)))).status_code == 204
    assert (await client.get("/v1/me", headers=as_user(BEN, GLOBEX, "admin", slug="globex"))).status_code == 200
    assert (
        await client.post(
            "/v1/projects",
            json={"name": "Globex bots"},
            headers=as_user(BEN, GLOBEX, "admin"),
        )
    ).status_code == 201
    globex_before = await rows_of(app, GLOBEX)
    api = app.state.offboarding.matura_api = FakeMatura()

    assert (
        await send(
            client,
            event(
                "tenant",
                "tenant.deleting",
                tenant(ACME, "Acme Corp", "acme", "deleting"),
            ),
        )
    ).status_code == 204
    assert await app.state.offboarding.tick(datetime.now(UTC)) == [ACME]
    assert api.calls == [ACME]
    assert await rows_of(app, GLOBEX) == globex_before
    assert (await org(app, GLOBEX)).deleted_at is None  # type: ignore[union-attr]
    async with app.state.db.engine.connect() as conn:
        emails = {r[0] for r in (await conn.execute(text("SELECT email FROM matura_user"))).all()}
        assert len(emails) == 2 and "ben@globex.test" in emails  # Ana is Globex's member too: her profile stays
    async with app.state.db.sessionmaker() as s:
        assert (await s.get(AppUser, ANA)).email != ""  # type: ignore[union-attr]
        assert await s.scalar(select(func.count()).select_from(Membership).where(Membership.org_id == GLOBEX)) == 2
    assert (await client.get("/v1/me", headers=as_user(BEN, GLOBEX, "admin"))).status_code == 200


async def test_a_tenant_this_app_never_held_is_confirmed_once_and_a_404_counts_as_nothing_to_wait_for(client, app):
    async with app.state.db.engine.begin() as conn:
        await conn.execute(
            text("""INSERT INTO matura_tenant (id, slug, name, kind, status, data_mode, version, updated_at)
                VALUES (:t, 'x', 'X', 'company', 'deleting', 'shared', 1, :now)"""),
            {
                "t": matura._id(conn, ACME),
                "now": matura.contract_for(conn.dialect.name)._d.ts(None),
            },
        )
    api = app.state.offboarding.matura_api = FakeMatura()
    assert await matura.confirm_deletions(app.state.db, api, now=1000.0) == [ACME]
    assert await matura.confirm_deletions(app.state.db, api, now=1001.0) == []  # told: not again for an hour
    assert api.calls == [ACME]
    assert await matura.confirm_deletions(app.state.db, api, now=1000.0 + 3601) == [ACME]
    matura._NEXT_CALL.clear()
    api.fail = refused(404)  # Matura has no placement of it for this app
    assert await matura.confirm_deletions(app.state.db, api, now=5.0) == [ACME]


async def test_the_confirmation_is_the_placement_call_with_the_apps_credentials():
    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"state": "deleted"})

    api = AppAPI("https://matura.test/", "agentcanvas", "agentcanvas", "s3cret",
                 client=httpx.AsyncClient(transport=httpx.MockTransport(answer)))  # fmt: skip
    assert await api.placement_deleted(ACME) == {"state": "deleted"}
    (request,) = seen
    assert (
        request.method == "POST"
        and str(request.url) == f"https://matura.test/v1/apps/agentcanvas/placements/{ACME}:deleted"
    )
    assert request.headers["authorization"].startswith("Basic ") and request.headers["idempotency-key"]
    conflict = httpx.MockTransport(lambda r: httpx.Response(409))
    failing = AppAPI(
        "https://matura.test", "agentcanvas", "agentcanvas", "s3cret", client=httpx.AsyncClient(transport=conflict)
    )
    with pytest.raises(httpx.HTTPStatusError):
        await failing.placement_deleted(ACME)


@postgres
async def test_postgres_everything_is_gone_as_the_apis_own_role_and_matura_is_told(client, app, settings):
    """An organisation with data in many tables, a run's saved state, a memory and a project folder: `tenant.deleting`
    removes all of it, as the API's role (no DELETE on the audit log, no BYPASSRLS); the confirmation comes after."""
    from agentcanvas.db.app_role import ensure
    from agentcanvas.db.session import Database
    from agentcanvas.services.offboarding import OffboardingJob

    await seed_tenant(client)
    await seed_tenant_globex(client)
    h = as_user(ANA, ACME, "admin")
    project = (await client.post("/v1/projects", json={"name": "Acme bots"}, headers=h)).json()["id"]
    wf_id = (await client.post(f"/v1/projects/{project}/workflows", json={"name": "Greeter"}, headers=h)).json()["id"]
    put = await client.put(
        f"/v1/workflows/{wf_id}",
        json={"ir": greeter(wf_id, "Hi")},
        headers={**h, "If-Match": "1"},
    )
    assert put.status_code == 200, put.text
    assert (
        await client.put(f"/v1/projects/{project}/secrets/TOKEN", json={"value": "s3cret"}, headers=h)
    ).status_code == 204
    assert (await client.post("/v1/me/tokens", json={"name": "ci", "role": "viewer"}, headers=h)).status_code == 201
    assert (await client.post("/v1/org/policies", json={"name": "p", "require": "true"}, headers=h)).status_code == 201
    run = await app.state.runner.start(Workflow.model_validate(greeter(wf_id, "Hi")), input={"who": "Ada"})
    await asyncio.wait_for(run.done.wait(), 10)
    store = app.state.runner.adapter.store
    await store.aput((f"org:{ACME}", "prefs", "user", ANA), "tea", {"value": "green"})
    await store.aput((f"org:{GLOBEX}", "prefs", "user", BEN), "tea", {"value": "black"})
    workspace = app.state.projects.workspace(project).root
    assert workspace.exists()
    async with owner_session(app.state.settings) as s:  # rows of tables the API fills in other ways
        s.add(OrgNotifier(org_id=ACME, email=True, email_to=["ana@acme.test"]))
        s.add(SpendCapAlert(id="sca_1", org_id=ACME, scope="", period="day", period_start="2026-12-02", share=1.0,
                            spent_usd=1.0, limit_usd=1.0, message="cap"))  # fmt: skip
        s.add(AuditAnchor(org_id=ACME, through_id=1, last_hash=None, rows=1))
        await s.commit()
    acme_before, globex_before = await rows_of(app, ACME), await rows_of(app, GLOBEX)
    assert {"project", "workflow", "thread", "run", "org_policy", "personal_token", "org_notifier",
            "spend_cap_alert", "audit_anchor", "audit_log", "org_data_key"} <= set(acme_before)  # fmt: skip
    assert acme_before["audit_log"] >= 2

    ensure(URL, APP_ROLE, APP_ROLE)  # what the deployment's migration step runs, as the owner
    as_app = Database(make_url(async_url(URL)).set(username=APP_ROLE, password=APP_ROLE).render_as_string(False))
    api = FakeMatura()
    job = OffboardingJob(as_app, app.state.runner, app.state.projects, app.state.settings.workspaces_dir)
    job.matura_api = api
    try:
        assert (
            await send(
                client,
                event(
                    "tenant",
                    "tenant.deleting",
                    tenant(ACME, "Acme Corp", "acme", "deleting"),
                ),
            )
        ).status_code == 204
        assert await job.tick(datetime.now(UTC)) == [ACME]
        assert api.calls == [ACME]
        assert await rows_of(app, ACME) == {}
        assert await rows_of(app, GLOBEX) == globex_before
        checkpointer = app.state.runner.adapter._persist().checkpointer
        assert await checkpointer.aget_tuple({"configurable": {"thread_id": run.thread_id}}) is None
        assert await store.aget((f"org:{ACME}", "prefs", "user", ANA), "tea") is None
        assert await store.aget((f"org:{GLOBEX}", "prefs", "user", BEN), "tea") is not None
        assert not workspace.exists()
        async with app.state.db.sessionmaker() as s:
            kept = sorted((await s.scalars(select(AuditLog.action).where(AuditLog.org_id == ACME))).all())
            assert kept == ["delete_organization", "purge_organization"]
            assert not await s.scalar(select(func.count()).select_from(AuditAnchor).where(AuditAnchor.org_id == ACME))
            assert (await s.get(AppUser, ANA)).email == ""  # type: ignore[union-attr]
        assert (await contract_rows(app))["matura_membership"] == 0
        left = await contract_rows(app, GLOBEX)
        assert left["matura_membership"] == 1 and left["matura_role_grant"] == 1  # Globex's own
        async with app.state.db.engine.connect() as conn:
            emails = {r[0] for r in (await conn.execute(text("SELECT email FROM matura_user"))).all()}
        assert emails == {"ben@globex.test"}
        assert await job.tick(datetime.now(UTC)) == [] and api.calls == [ACME]
        # the function refuses a live organisation, even to the API's role
        async with as_app.sessionmaker() as s:
            with pytest.raises(Exception, match="is not deleted"):
                await s.execute(text("SELECT audit_purge_org(:o)"), {"o": GLOBEX})
    finally:
        await as_app.dispose()
        engine = create_async_engine(async_url(URL))
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP OWNED BY {APP_ROLE}"))
            await conn.execute(text(f"DROP ROLE {APP_ROLE}"))
        await engine.dispose()


async def seed_tenant_globex(client):
    for ev in (
        event("tenant", "tenant.created", tenant(GLOBEX, "Globex", "globex")),
        event("user", "user.created", user(BEN, "ben@globex.test", "Ben")),
        event("membership", "membership.created", member(BEN, GLOBEX, "admin")),
        event("grant", "grant.added", grant(BEN, "admin", GLOBEX)),
    ):
        assert (await send(client, ev)).status_code == 204
    assert (await client.get("/v1/me", headers=as_user(BEN, GLOBEX, "admin", slug="globex"))).status_code == 200
    assert (
        await client.post(
            "/v1/projects",
            json={"name": "Globex bots"},
            headers=as_user(BEN, GLOBEX, "admin"),
        )
    ).status_code == 201
