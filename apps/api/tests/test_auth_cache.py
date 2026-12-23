"""Who a request comes from, remembered for a few seconds (services/auth_cache.py): a signed-in request read the
caller's user, memberships, groups, organisation (twice) and project bindings every time. A change made in this
process applies to the next request; one made by another replica within `TTL_S`."""

import time

import httpx
import pytest
from sqlalchemy import update
from test_auth import SIGNING_JWK, bearer, settings, token  # noqa: F401 - `settings` turns OIDC sign-in on
from test_efficiency import statements

from agentcanvas.db.models import Membership, Organization
from agentcanvas.db.session import Database
from agentcanvas.security.auth import Authenticator
from agentcanvas.services import auth_cache
from agentcanvas.services.auth_cache import AuthCache

LONG = int(time.time()) + 86400
ALICE = bearer(token(exp=LONG))  # bootstrap admin of org_default
BOB = bearer(token(sub="bob-sub", email="bob@example.com", name="Bob", exp=LONG))
AUTH_TABLES = ("app_user", "membership", "organization", "project_member", "scim_group")


@pytest.fixture
async def client(app):
    app.state.authenticator = Authenticator(app.state.settings, jwks={"keys": [SIGNING_JWK]})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/v1/me", headers=ALICE)).status_code == 200
        r = await c.put("/v1/org/members", json={"email": "bob@example.com", "role": "builder"}, headers=ALICE)
        assert r.status_code == 200, r.text
        assert (await c.get("/v1/me", headers=BOB)).status_code == 200  # Bob's first sign-in: his name is stored
        yield c


def auth_reads(seen: list[str]) -> list[str]:
    return [s for s in seen if any(f"FROM {t}" in s or f"JOIN {t}" in s for t in AUTH_TABLES)]


async def test_a_repeated_request_reads_nobody_again(app, client):
    assert (await client.get("/v1/projects", headers=BOB)).status_code == 200
    with statements(app) as seen:
        r = await client.get("/v1/projects/prj_default/workflows", headers=BOB)
    assert r.status_code == 200, r.text
    assert auth_reads(seen) == [], auth_reads(seen)


async def test_a_role_change_and_a_removal_apply_to_the_next_request(app, client):
    assert (await client.get("/v1/me", headers=BOB)).json()["role"] == "builder"
    assert (await client.put("/v1/org/members", json={"email": "bob@example.com", "role": "viewer"},
                             headers=ALICE)).status_code == 200  # fmt: skip
    assert (await client.get("/v1/me", headers=BOB)).json()["role"] == "viewer"
    made = await client.post("/v1/projects/prj_default/workflows", json={"name": "x"}, headers=BOB)
    assert made.status_code == 403  # a viewer, at once
    bob_id = (await client.get("/v1/me", headers=BOB)).json()["id"]
    assert (await client.delete(f"/v1/org/members/{bob_id}", headers=ALICE)).status_code == 204
    assert (await client.get("/v1/me", headers=BOB)).status_code == 403


async def test_an_organisations_settings_apply_to_the_next_request(app, client):
    """Private projects (E-10): Bob, bound to no project, stops seeing the default one at once."""
    assert (await client.get("/v1/projects/prj_default/workflows", headers=BOB)).status_code == 200
    async with app.state.db.sessionmaker() as s:
        await s.execute(
            update(Organization).where(Organization.id == "org_default").values(settings={"private_projects": True})
        )
        await s.commit()
    assert (await client.get("/v1/projects/prj_default/workflows", headers=BOB)).status_code == 404


async def test_another_replicas_change_applies_within_the_ttl(app, client, monkeypatch):
    assert (await client.get("/v1/me", headers=BOB)).json()["role"] == "builder"
    other = Database(app.state.settings.database_url)  # another replica's connection: this process is not told
    try:
        async with other.sessionmaker() as s:
            await s.execute(update(Membership).where(Membership.role == "builder").values(role="reviewer"))
            await s.commit()
    finally:
        await other.engine.dispose()
    assert (await client.get("/v1/me", headers=BOB)).json()["role"] == "builder"  # still remembered here
    later = time.monotonic() + auth_cache.TTL_S + 1
    monkeypatch.setattr(auth_cache.time, "monotonic", lambda: later)
    assert (await client.get("/v1/me", headers=BOB)).json()["role"] == "reviewer"


def test_an_answer_read_before_a_change_is_not_kept():
    cache = AuthCache(ttl=15)
    read_at = cache.generation
    cache.clear()  # a write landed while the answer was being read
    cache.put("sign_in", "k", "old", read_at)
    assert cache.get("sign_in", "k") is None
    cache.put("sign_in", "k", "new", cache.generation)
    assert cache.get("sign_in", "k") == "new"
    off = AuthCache(ttl=0)
    off.put("sign_in", "k", "v", off.generation)
    assert off.get("sign_in", "k") is None


async def test_which_writes_make_the_cache_forget(app):
    cache = AuthCache(ttl=15)
    cache.watch(app.state.db.engine.sync_engine)
    for statement, forgets in (
        ("UPDATE membership SET role='viewer' WHERE user_id='x'", True),
        ("DELETE FROM project_member WHERE project_id='x'", True),
        ("INSERT INTO organization (id, name) VALUES ('org_q', 'Q')", True),
        ("UPDATE personal_token SET last_used_at='2026-01-01' WHERE personal_token.id = 'x'", False),
        ("UPDATE personal_token SET revoked_at='2026-01-01' WHERE personal_token.id = 'x'", True),
        ("UPDATE run SET status='ok' WHERE id='x'", False),
        ("SELECT * FROM membership", False),
    ):
        before = cache.generation
        async with app.state.db.engine.begin() as conn:
            await conn.exec_driver_sql(statement)
        assert (cache.generation > before) is forgets, statement
