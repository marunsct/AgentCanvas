"""Sign-ins in the audit log (SEC-6a): a bearer token's first request, and sign-ins refused in an organisation."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select
from test_auth import AUDIENCE, ISSUER, SIGNING_JWK, bearer, token

from agentcanvas.db.models import AppUser, AuditLog, Membership, Organization
from agentcanvas.security.auth import Authenticator
from agentcanvas.settings import Settings


@pytest.fixture
def settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "auth_mode": "oidc", "oidc_issuer": ISSUER, "oidc_audience": AUDIENCE, "oidc_client_id": "spa",
            "bootstrap_admin_emails": ["alice@example.com"],
        }
    )  # fmt: skip


@pytest.fixture
async def client(app):
    app.state.authenticator = Authenticator(app.state.settings, jwks={"keys": [SIGNING_JWK]})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def entries(app, action: str) -> list[AuditLog]:
    await app.state.read_audit.flush()
    async with app.state.db.sessionmaker() as s:
        return list((await s.scalars(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.id))).all())


async def test_a_bearer_tokens_first_request_is_a_sign_in_and_its_next_ones_are_not(app, client):
    alice = token()
    for _ in range(3):
        assert (await client.get("/v1/me", headers=bearer(alice))).status_code == 200
    [entry] = await entries(app, "sign_in")
    async with app.state.db.sessionmaker() as s:
        uid = await s.scalar(select(AppUser.id).where(AppUser.email == "alice@example.com"))
    assert (entry.org_id, entry.actor_id, entry.target) == ("org_default", uid, f"user_id={uid}")
    assert entry.detail["method"] == "bearer" and len(entry.detail["token_sha256"]) == 16
    assert alice not in str(entry.detail)
    app.state.auth_cache.clear()  # past the sign-in cache: still the same token, no new sign-in
    assert (await client.get("/v1/me", headers=bearer(alice))).status_code == 200
    assert len(await entries(app, "sign_in")) == 1
    fresh = token(jti="another")  # a new token (the app refreshed it) is a new sign-in
    assert (await client.get("/v1/me", headers=bearer(fresh))).status_code == 200
    assert len(await entries(app, "sign_in")) == 2


async def test_a_refused_sign_in_is_noted_in_the_organisation_it_names(app, client):
    assert (await client.get("/v1/me", headers=bearer(token()))).status_code == 200  # Alice, admin of org_default
    async with app.state.db.sessionmaker() as s:
        s.add(Organization(id="org_b", name="Org B"))
        await s.commit()
    bob = bearer(token(sub="bob-sub", email="bob@example.com"))
    for _ in range(3):  # Bob belongs nowhere and asks for org_b: refused, noted once in org_b
        assert (await client.get("/v1/me", headers={**bob, "X-Org-Id": "org_b"})).status_code == 403
    assert (await client.get("/v1/me", headers={**bob, "X-Org-Id": "org_nowhere"})).status_code == 403
    bad = await client.get("/v1/projects", headers={"Authorization": "Bearer not-a-jwt", "X-Org-Id": "org_b"})
    assert bad.status_code == 401
    refused = await entries(app, "sign_in_refused")
    assert [(e.org_id, e.detail["status"]) for e in refused] == [("org_b", 403), ("org_b", 401)]
    assert refused[0].detail["repeats"] == 2 and "not a member" in refused[0].detail["reason"]
    assert refused[1].detail["credential"] == "unknown bearer token" and refused[1].actor_id is None

    async with app.state.db.sessionmaker() as s:  # a member refused by the organisation's own rule (multi-factor)
        org = await s.get(Organization, "org_default")
        assert org is not None
        org.settings = {**(org.settings or {}), "require_mfa": True}
        await s.commit()
    app.state.auth_cache.clear()
    r = await client.get("/v1/projects", headers=bearer(token(jti="mfa")))
    assert r.status_code in (401, 403), r.text
    mine = [e for e in await entries(app, "sign_in_refused") if e.org_id == "org_default"]
    assert len(mine) == 1 and mine[0].actor_id is not None and mine[0].target == f"user_id={mine[0].actor_id}"
    async with app.state.db.sessionmaker() as s:
        assert await s.scalar(select(Membership.role).where(Membership.user_id == mine[0].actor_id)) == "admin"
