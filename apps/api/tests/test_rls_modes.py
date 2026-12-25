"""Row-level security in every sign-in mode (SEC-1): once a request's caller is known, its database sessions see
that organisation's rows only, whether the caller signed in through OIDC (first sign-in or a cached one), is the
`dev` administrator, holds a personal API token, the SCIM token, a deployment key, a share link or a signed webhook.
A raw `select(Run)` that forgets its organisation filter still finds nothing of another organisation, in the
request's own session and in any other session opened while serving it. Work that is no request's keeps seeing
every organisation, and a named cross-organisation read (`rls.all_tenants`) sees them all for its block only.

The first test runs everywhere (it checks that every mode narrows the session); the rest need Postgres
(TEST_DATABASE_URL), where the API connects as its ordinary role (`db/app_role.py`), as in production. Matura mode:
test_matura_rls.py.
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from fastapi import Depends, FastAPI, Request
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession
from test_approval_links import smtp  # noqa: F401 - a fixture
from test_auth import AUDIENCE, ISSUER, SIGNING_JWK, token
from test_publish import bearer, make_greeter
from test_runs_v1 import triage_api  # noqa: F401 - a fixture
from test_triggers import signed

from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.main import create_app
from agentcanvas.api.scim import scim_service
from agentcanvas.db import rls
from agentcanvas.db.models import AppUser, Membership, Organization, Project, Run, Thread, WorkflowRow
from agentcanvas.db.repositories import DEV_ORG
from agentcanvas.db.session import async_url
from agentcanvas.security.auth import Authenticator
from agentcanvas.services import scim, tokens
from agentcanvas.services.deployments import DeploymentService
from agentcanvas.services.scim import ScimService
from agentcanvas.services.share import ShareService
from agentcanvas.services.triggers import TriggerService

URL = os.getenv("TEST_DATABASE_URL") or ""
postgres = pytest.mark.skipif(not URL.startswith("postgres"), reason="row-level security needs Postgres")
ROLE = "agentcanvas_rls_modes"  # roles belong to the server: named after this file
OTHER = "org_rls_other"
OIDC = {
    "oidc_issuer": ISSUER, "oidc_audience": AUDIENCE, "oidc_client_id": "spa", "bootstrap_admin_emails": [],
}  # fmt: skip
MINE, THEIRS = "run_rls_mine", "run_rls_theirs"


async def _seed(app: FastAPI) -> dict[str, str]:
    """Two organisations with a project, workflow, conversation and run each, and a person in each: Alice in the
    development organisation, Bob in the other; Alice's API token and the development organisation's SCIM token."""
    out: dict[str, str] = {}
    async with app.state.db.sessionmaker() as s:
        s.add(Organization(id=OTHER, name="Other"))
        s.add_all([
            AppUser(id="usr_rls_alice", oidc_subject="oidc:alice-sub", email="alice@example.com"),
            AppUser(id="usr_rls_bob", oidc_subject="oidc:bob-sub", email="bob@example.com"),
        ])  # fmt: skip
        await s.flush()
        s.add_all([
            Membership(org_id=DEV_ORG, user_id="usr_rls_alice", role="admin"),
            Membership(org_id=OTHER, user_id="usr_rls_bob", role="admin"),
        ])  # fmt: skip
        for org, suffix, run in ((DEV_ORG, "mine", MINE), (OTHER, "theirs", THEIRS)):
            s.add(Project(id=f"prj_rls_{suffix}", org_id=org, name=f"rls {suffix}"))
            await s.flush()
            s.add(
                WorkflowRow(
                    id=f"wf_rls_{suffix}", project_id=f"prj_rls_{suffix}", name=suffix, draft_ir={}, ir_hash="x"
                )
            )
            await s.flush()
            s.add(Thread(id=f"th_rls_{suffix}", workflow_id=f"wf_rls_{suffix}"))
            await s.flush()
            s.add(Run(id=run, thread_id=f"th_rls_{suffix}", ir_hash="x", status="success"))
        await s.commit()
        _row, out["token"] = await tokens.TokenService(s).create(
            DEV_ORG, "usr_rls_alice", name="rls", role="admin", holder_role="admin", expires_in_days=None
        )
        out["scim"] = scim.new_token()
        org = await s.get(Organization, DEV_ORG)
        assert org is not None
        org.scim_token_hash = scim.hash_token(out["scim"])
        await s.commit()
    return out


async def _look(request: Request, session: AsyncSession, wide: bool) -> dict[str, Any]:
    """What a query without an organisation filter finds: in the request's session, in another session opened while
    serving it, and (`wide`) inside a named cross-organisation read and after it."""

    async def runs(s: AsyncSession) -> list[str]:
        return sorted((await s.scalars(select(Run.id).where(Run.id.in_([MINE, THEIRS])))).all())

    out: dict[str, Any] = {"session": await runs(session)}
    async with request.app.state.db.sessionmaker() as other:
        out["other_session"] = await runs(other)
    if wide:
        async with rls.all_tenants(session, "test: every organisation's runs"):
            out["wide"] = await runs(session)
            async with request.app.state.db.sessionmaker() as other:
                out["wide_other_session"] = await runs(other)
        out["after"] = await runs(session)
    return out


async def _probe(
    request: Request,
    wide: bool = False,
    _user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    return await _look(request, session, wide)


async def _scim_probe(
    request: Request, _svc: ScimService = Depends(scim_service), session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    return await _look(request, session, False)


def _with_probes(app: FastAPI) -> FastAPI:
    app.add_api_route("/v1/_rls_probe", _probe, methods=["GET"])
    app.add_api_route("/scim/v2/_rls_probe", _scim_probe, methods=["GET"])
    return app


@pytest.fixture
def scoped(monkeypatch) -> list[str]:
    """The organisations `rls.scope` was asked to narrow a session to."""
    seen: list[str] = []
    real = rls.scope

    async def spy(session, org_id):
        seen.append(org_id)
        await real(session, org_id)

    monkeypatch.setattr(rls, "scope", spy)
    return seen


@pytest.mark.parametrize("mode", ["dev", "oidc", "token", "scim"])
async def test_every_sign_in_mode_narrows_the_request_to_its_organisation(app, scoped, mode):
    """Before SEC-1 only Matura sign-ins (and public credentials) narrowed the session: `dev`, OIDC and personal API
    tokens outside Matura left it in all-tenants mode, and the SCIM token always did."""
    seeded = await _seed(app)
    if mode in ("oidc", "scim"):
        app.state.settings = app.state.settings.model_copy(update={"auth_mode": "oidc", **OIDC})
        app.state.authenticator = Authenticator(app.state.settings, jwks={"keys": [SIGNING_JWK]})
    _with_probes(app)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        headers = {
            "dev": {}, "oidc": bearer(token(sub="bob-sub", email="bob@example.com")), "token": bearer(seeded["token"]),
            "scim": bearer(seeded["scim"]),
        }[mode]  # fmt: skip
        path = "/scim/v2/_rls_probe" if mode == "scim" else "/v1/_rls_probe"
        want = OTHER if mode == "oidc" else DEV_ORG
        for attempt in range(2):  # OIDC: the second request is the auth cache's
            scoped.clear()
            r = await client.get(path, headers=headers)
            assert r.status_code == 200, (attempt, r.text)
            assert scoped == [want], (attempt, scoped)


# --- on Postgres, as the API's ordinary role --------------------------------------------------------------------


@pytest.fixture
async def restricted(app, tmp_path) -> AsyncIterator[FastAPI]:
    """The API connected as its own ordinary role (NOSUPERUSER NOBYPASSRLS, `python -m agentcanvas.db.app_role`)
    to the database the fixture's app migrated as the owner. Its settings can be changed by the test before use."""
    from agentcanvas.db.app_role import ensure

    ensure(URL, ROLE, ROLE)
    url = make_url(async_url(URL)).set(username=ROLE, password=ROLE).render_as_string(hide_password=False)
    made = create_app(
        app.state.settings.model_copy(
            update={
                "database_url": url, "auto_migrate": False, "seed_dev_data": False, "persistence_url": "memory",
                "workspaces_dir": str(tmp_path / "ws"),
            }
        )
    )  # fmt: skip
    yield _with_probes(made)


async def _serve(app: FastAPI, mode: str):
    app.state.settings = app.state.settings.model_copy(update={"auth_mode": mode, **(OIDC if mode == "oidc" else {})})
    app.state.authenticator = Authenticator(app.state.settings, jwks={"keys": [SIGNING_JWK]})
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _background_sees_everyone(app: FastAPI) -> None:
    """Work that is no request's (and the test itself) still sees every organisation after the requests."""
    assert rls.REQUEST_ORG.get() is None
    async with app.state.db.sessionmaker() as s:
        assert set((await s.scalars(select(Run.id).where(Run.id.in_([MINE, THEIRS])))).all()) == {MINE, THEIRS}


@postgres
@pytest.mark.parametrize("mode", ["dev", "oidc", "token", "scim"])
async def test_a_signed_in_request_sees_only_its_organisations_rows(app, restricted, mode):
    seeded = await _seed(app)
    async with restricted.router.lifespan_context(restricted):
        async with await _serve(restricted, "oidc" if mode in ("oidc", "scim") else "dev") as client:
            alice = {
                "dev": {}, "oidc": bearer(token(sub="alice-sub", email="alice@example.com")),
                "token": bearer(seeded["token"]), "scim": bearer(seeded["scim"]),
            }[mode]  # fmt: skip
            path = "/scim/v2/_rls_probe" if mode == "scim" else "/v1/_rls_probe"
            for attempt in range(2):  # OIDC: the second request comes from the auth cache, and is narrowed too
                r = await client.get(path, headers=alice)
                assert r.status_code == 200, r.text
                assert r.json() == {"session": [MINE], "other_session": [MINE]}, (attempt, r.json())
            if mode == "oidc":  # and the other organisation's member sees theirs only
                r = await client.get("/v1/_rls_probe", headers=bearer(token(sub="bob-sub", email="bob@example.com")))
                assert r.json() == {"session": [THEIRS], "other_session": [THEIRS]}, r.json()
        await _background_sees_everyone(restricted)


@postgres
async def test_a_named_cross_organisation_read_sees_every_organisation_for_its_block_only(app, restricted):
    await _seed(app)
    async with restricted.router.lifespan_context(restricted):
        async with await _serve(restricted, "dev") as client:
            r = await client.get("/v1/_rls_probe", params={"wide": "true"})
            assert r.status_code == 200, r.text
            assert r.json() == {
                "session": [MINE], "other_session": [MINE], "wide": [MINE, THEIRS],
                "wide_other_session": [MINE, THEIRS], "after": [MINE],
            }  # fmt: skip


@postgres
async def test_deployment_keys_share_links_and_webhooks_see_only_their_organisations_rows(
    app, api_client, restricted, monkeypatch
):
    """The public credentials narrow the session once they are checked, in every sign-in mode (here `dev`)."""
    await _seed(app)
    wf_id = await make_greeter(api_client)
    pub = (await api_client.post(f"/v1/workflows/{wf_id}/publish", json={})).json()
    dep, key = pub["deployment"]["id"], pub["api_key"]
    share = (await api_client.put(f"/v1/deployments/{dep}/share", json={"enabled": True})).json()["token"]
    trig = (await api_client.post(f"/v1/workflows/{wf_id}/triggers", json={"kind": "webhook", "config": {}})).json()

    seen: dict[str, list[str]] = {}

    def watch(cls: type, name: str, label: str) -> None:
        real = getattr(cls, name)

        async def spy(self, *args, **kwargs):
            out = await real(self, *args, **kwargs)
            found = await self.s.scalars(select(Run.id).where(Run.id.in_([MINE, THEIRS])))
            seen[label] = sorted(found.all())
            return out

        monkeypatch.setattr(cls, name, spy)

    watch(DeploymentService, "pinned", "deployment key")
    watch(ShareService, "open", "share link")
    watch(TriggerService, "verify", "webhook")
    async with restricted.router.lifespan_context(restricted):
        async with await _serve(restricted, "dev") as client:
            call = await client.post(
                f"/v1/deployments/{dep}/runs/wait", json={"input": {"who": "Ada"}}, headers=bearer(key)
            )
            assert call.status_code == 200, call.text
            assert (await client.get(f"/v1/share/{share}")).status_code == 200
            body = json.dumps({}).encode()
            hook = await client.post(trig["url"], content=body, headers=signed(trig["secret"], body))
            assert hook.status_code == 202, hook.text
        await _background_sees_everyone(restricted)
    assert seen == {"deployment key": [MINE], "share link": [MINE], "webhook": [MINE]}


@postgres
async def test_the_api_role_sees_nothing_without_an_organisation_once_narrowing_is_off(app, restricted):
    """The fail-closed row of the table in db/rls.py, for the API's own role: all-tenants mode off and no
    organisation named shows no rows at all."""
    await _seed(app)
    async with restricted.router.lifespan_context(restricted):
        async with restricted.state.db.sessionmaker() as s:
            await s.execute(text(f"SELECT set_config('{rls.ALL_TENANTS}', 'off', true)"))
            assert (await s.scalars(select(Run.id))).all() == []


async def test_approval_and_export_links_narrow_the_request(app, triage_api, smtp, scoped):  # noqa: F811
    """The other public capabilities: an approval notification's link (F-9) and an organisation export's download
    link (E-7) narrow the session once checked, like share links; a refused one narrows nothing."""
    from test_approval_links import _emailed
    from test_org_export import built

    _item, links, _wire = await _emailed(app, triage_api, "th_rls_link")
    scoped.clear()
    seen = await triage_api.post("/v1/approval-links/inspect", json={"token": links["Approve"]})
    assert seen.status_code == 200, seen.text
    assert scoped == [DEV_ORG]
    done = await built(app, triage_api)
    path = (await triage_api.post(f"/v1/org/export/{done['id']}/link")).json()["path"]
    scoped.clear()
    got = await triage_api.get(path)
    assert got.status_code == 200, got.text
    assert scoped == [DEV_ORG]
    scoped.clear()
    assert (await triage_api.get(path)).status_code == 404  # used up
    assert (await triage_api.post("/v1/approval-links/inspect", json={"token": "nope"})).status_code == 404
    assert scoped == []
