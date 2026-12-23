"""Server-side web sessions (AGENTCANVAS_SESSION_MODE=cookie): the API signs the browser in as a confidential OIDC
client (code + PKCE), keeps the session behind an HttpOnly cookie, and ends it on sign-out, sign-out everywhere, an
admin's sign-out, the provider's back-channel logout and the idle and absolute timeouts. Sign-out everywhere also
refuses bearer tokens issued before it, in token mode too.

The identity provider is faked in-process (`FakeIdp`, behind an httpx.MockTransport): its token endpoint checks the
client secret, the redirect URI and the PKCE verifier like a careful real one."""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import jwt
import pytest
from sqlalchemy import select, update
from test_auth import AUDIENCE, ISSUER, OTHER_KEY, SIGNING_JWK, SIGNING_KEY, bearer, token

from agentcanvas.db.models import AuditLog, AuthSession, Membership
from agentcanvas.security.auth import Authenticator, check_auth_settings
from agentcanvas.security.oidc_code import BACKCHANNEL_EVENT, OidcCodeClient
from agentcanvas.services import sessions
from agentcanvas.settings import Settings

CLIENT_ID, CLIENT_SECRET = "agentcanvas-web", "s3cret/with+chars"
WEB = "http://web.test"
CALLBACK = f"{WEB}/api/v1/auth/callback"


class FakeIdp:
    def __init__(self) -> None:
        self.codes: dict[str, dict[str, Any]] = {}
        self.token_calls = 0

    def authorize(self, url: str, sub: str = "alice-sub", email: str = "alice@example.com", **claims: Any) -> dict:
        parts = urlsplit(url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{ISSUER}/auth", url
        q = dict(parse_qsl(parts.query))
        assert q["response_type"] == "code" and q["code_challenge_method"] == "S256", q
        assert q["client_id"] == CLIENT_ID and q["redirect_uri"] == CALLBACK, q
        assert "offline_access" not in q["scope"].split() and "openid" in q["scope"].split(), q
        code = "code_" + secrets.token_hex(6)
        self.codes[code] = {"challenge": q["code_challenge"], "nonce": q["nonce"], "sub": sub, "email": email,
                            "redirect_uri": q["redirect_uri"], "claims": claims}  # fmt: skip
        return {"code": code, "state": q["state"], "query": q}

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == f"{ISSUER}/.well-known/openid-configuration":
            return httpx.Response(200, json={
                "issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/auth", "token_endpoint": f"{ISSUER}/token",
                "end_session_endpoint": f"{ISSUER}/logout", "jwks_uri": f"{ISSUER}/certs",
                "token_endpoint_auth_methods_supported": ["client_secret_basic"],
            })  # fmt: skip
        if url == f"{ISSUER}/token" and request.method == "POST":
            self.token_calls += 1
            want = "Basic " + base64.b64encode(f"{CLIENT_ID}:{'s3cret%2Fwith%2Bchars'}".encode()).decode()
            if request.headers.get("authorization") != want:
                return httpx.Response(401, json={"error": "invalid_client"})
            form = dict(parse_qsl(request.content.decode()))
            got = self.codes.pop(form.get("code", ""), None)
            if got is None or form.get("redirect_uri") != got["redirect_uri"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
            challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest())
            if challenge.rstrip(b"=").decode() != got["challenge"]:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "PKCE"})
            now = int(time.time())
            base = {"iss": ISSUER, "sub": got["sub"], "iat": now, "exp": now + 300}
            id_claims = {**base, "aud": CLIENT_ID, "nonce": got["nonce"], "email": got["email"],
                         "email_verified": True, "name": "Alice", "sid": got["claims"].pop("sid", "idp-sid-1"),
                         **got["claims"]}  # fmt: skip
            return httpx.Response(200, json={
                "access_token": jwt.encode({**base, "aud": AUDIENCE, **got["claims"]}, SIGNING_KEY, algorithm="RS256",
                                           headers={"kid": "k1"}),
                "id_token": jwt.encode(id_claims, SIGNING_KEY, algorithm="RS256", headers={"kid": "k1"}),
                "token_type": "Bearer", "expires_in": 300,
            })  # fmt: skip
        return httpx.Response(404)


@pytest.fixture
def settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "auth_mode": "oidc", "oidc_issuer": ISSUER, "oidc_audience": AUDIENCE, "oidc_client_id": CLIENT_ID,
            "oidc_client_secret": CLIENT_SECRET, "session_mode": "cookie", "public_url": WEB,
            "bootstrap_admin_emails": ["alice@example.com"],
        }
    )  # fmt: skip


@pytest.fixture
def idp() -> FakeIdp:
    return FakeIdp()


@pytest.fixture
async def app(app, idp):
    app.state.authenticator = Authenticator(app.state.settings, jwks={"keys": [SIGNING_JWK]})
    app.state.oidc_code = OidcCodeClient(app.state.settings, transport=httpx.MockTransport(idp.handler))
    return app


def browser(app) -> httpx.AsyncClient:
    """A browser: its own cookie jar, at the address the API sees behind nginx."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def sign_in(b: httpx.AsyncClient, idp: FakeIdp, return_to: str = "/projects", **who: Any) -> httpx.Response:
    r = await b.get("/v1/auth/login", params={"return_to": return_to})
    assert r.status_code == 302, r.text
    back = idp.authorize(r.headers["location"], **who)
    return await b.get("/v1/auth/callback", params={"code": back["code"], "state": back["state"]})


def csrf(b: httpx.AsyncClient) -> dict[str, str]:
    return {"X-CSRF-Token": b.cookies["ac_csrf"]}


async def _rows(app) -> list[AuthSession]:
    async with app.state.db.sessionmaker() as s:
        return list(await s.scalars(select(AuthSession).order_by(AuthSession.created_at)))


async def test_token_mode_stays_the_default_and_has_no_cookie_routes(app, api_client, settings):
    assert Settings().session_mode == "token"
    app.state.settings = settings.model_copy(update={"session_mode": "token"})
    assert (await api_client.get("/v1/auth/config")).json()["session"] == "token"
    assert (await api_client.get("/v1/auth/login")).status_code == 404
    assert (await api_client.post("/v1/auth/backchannel-logout", data={"logout_token": "x"})).status_code == 404


def test_cookie_mode_needs_oidc_and_a_confidential_client():
    strong = {"secret_key": "k" * 64, "oidc_issuer": ISSUER, "oidc_audience": AUDIENCE}
    with pytest.raises(RuntimeError, match="AUTH_MODE=oidc"):
        check_auth_settings(Settings(env="dev", session_mode="cookie"))
    with pytest.raises(RuntimeError, match="CLIENT_SECRET"):
        check_auth_settings(Settings(env="dev", auth_mode="oidc", session_mode="cookie", oidc_client_id="c", **strong))
    check_auth_settings(Settings(env="dev", auth_mode="oidc", session_mode="cookie", oidc_client_id="c",
                                 oidc_client_secret="x", **strong))  # fmt: skip
    cookie = {"auth_mode": "oidc", "session_mode": "cookie", "oidc_client_id": "c", "oidc_client_secret": "x",
              "allow_unisolated_scripts": True, **strong}  # fmt: skip
    with pytest.raises(RuntimeError, match="PUBLIC_URL on https"):
        check_auth_settings(Settings(env="prod", public_url="http://canvas.example.com", **cookie))
    check_auth_settings(Settings(env="prod", public_url="https://canvas.example.com", **cookie))


async def test_sign_in_sets_an_httponly_cookie_and_the_browser_never_sees_a_token(app, idp):
    async with browser(app) as b:
        cfg = (await b.get("/v1/auth/config")).json()
        assert cfg["session"] == "cookie" and cfg["client_id"] is None
        r = await sign_in(b, idp)
        assert r.status_code == 302 and r.headers["location"] == f"{WEB}/projects", r.text
        assert r.headers["cache-control"] == "no-store"
        set_cookie = r.headers.get_list("set-cookie")
        session_cookie = next(c for c in set_cookie if c.startswith("ac_session="))
        assert "HttpOnly" in session_cookie and "SameSite=lax" in session_cookie and "Path=/" in session_cookie
        assert "HttpOnly" not in next(c for c in set_cookie if c.startswith("ac_csrf="))
        assert "eyJ" not in r.text and all("eyJ" not in c for c in set_cookie)  # no JWT reaches the browser
        me = await b.get("/v1/me")
        assert me.status_code == 200 and me.json()["email"] == "alice@example.com", me.text
        assert me.json()["role"] == "admin"
    [row] = await _rows(app)
    assert row.token_hash == sessions.hash_token(b.cookies["ac_session"]) and row.idp_sid == "idp-sid-1"
    assert row.method == "oidc" and row.claims and row.claims["sub"] == "alice-sub"
    async with app.state.db.sessionmaker() as s:
        audit = await s.scalar(select(AuditLog).where(AuditLog.action == "sign_in"))
    assert audit is not None and audit.detail["session"] == row.id


async def test_writes_with_the_session_cookie_need_its_csrf_value(app, idp):
    async with browser(app) as b:
        await sign_in(b, idp)
        refused = await b.put("/v1/me/preferences", json={"theme": "dark"})
        assert refused.status_code == 403 and "X-CSRF-Token" in refused.json()["detail"]
        for guess in (b"guess", "gu\u00e9ss".encode("latin-1")):  # a non-ASCII header is refused too, not a 500
            wrong = await b.put("/v1/me/preferences", json={"theme": "dark"}, headers={"X-CSRF-Token": guess})
            assert wrong.status_code == 403
        ok = await b.put("/v1/me/preferences", json={"theme": "dark"}, headers=csrf(b))
        assert ok.status_code == 200, ok.text
        # the CSRF value is tied to the session: another session's value does not do
        async with browser(app) as other:
            await sign_in(other, idp)
            r = await b.put("/v1/me/preferences", json={"theme": "light"}, headers=csrf(other))
            assert r.status_code == 403


async def test_a_bearer_token_still_works_in_cookie_mode_and_needs_no_csrf(app, idp):
    async with browser(app) as b:
        await sign_in(b, idp)  # the first sign-in bootstraps the admin
    async with browser(app) as c:
        r = await c.put("/v1/me/preferences", json={"theme": "dark"}, headers=bearer(token()))
        assert r.status_code == 200, r.text
        assert "Bearer" in (await c.get("/v1/me")).json()["detail"]  # neither cookie nor token: 401 says how


async def test_the_callback_refuses_a_sign_in_it_did_not_start(app, idp):
    async with browser(app) as b:
        r = await b.get("/v1/auth/login")
        back = idp.authorize(r.headers["location"])
        wrong_state = await b.get("/v1/auth/callback", params={"code": back["code"], "state": "forged"})
        assert wrong_state.status_code == 401 and "state" in wrong_state.text
        odd = await b.get("/v1/auth/callback", params={"code": back["code"], "state": "f\u00f6rged"})
        assert odd.status_code == 401
        assert "text/html" in wrong_state.headers["content-type"] and "Try again" in wrong_state.text
    async with browser(app) as fresh:  # no sign-in cookie: a code from someone else's attempt (login CSRF)
        r = await fresh.get("/v1/auth/callback", params={"code": "code_x", "state": back["state"]})
        assert r.status_code == 401 and "ac_session" not in fresh.cookies
    async with browser(app) as b:
        r = await b.get("/v1/auth/callback", params={"error": "access_denied", "state": "s"})
        assert r.status_code == 401
    assert await _rows(app) == []


async def test_the_id_token_must_be_for_this_sign_in(app, idp):
    async with browser(app) as b:
        r = await b.get("/v1/auth/login")
        back = idp.authorize(r.headers["location"])
        idp.codes[back["code"]]["nonce"] = "another-nonce"
        r = await b.get("/v1/auth/callback", params={"code": back["code"], "state": back["state"]})
        assert r.status_code == 401 and "nonce" in r.text
        r = await b.get("/v1/auth/login")  # signed by a key that is not the provider's
        back = idp.authorize(r.headers["location"])
        app.state.authenticator = Authenticator(app.state.settings, jwks={"keys": [_other_jwk()]})
        r = await b.get("/v1/auth/callback", params={"code": back["code"], "state": back["state"]})
        assert r.status_code == 401
    assert await _rows(app) == []


def _other_jwk() -> dict[str, Any]:
    import json

    from jwt.algorithms import RSAAlgorithm

    jwk = json.loads(RSAAlgorithm.to_jwk(OTHER_KEY.public_key()))
    jwk.update(kid="k1", use="sig", alg="RS256")
    return jwk


async def test_return_to_never_leaves_the_web_app(app, idp):
    for evil in ("//evil.test/x", "https://evil.test", "/\\evil.test", "javascript:alert(1)"):
        async with browser(app) as b:
            r = await sign_in(b, idp, return_to=evil)
            assert r.headers["location"] == f"{WEB}/", (evil, r.headers["location"])


async def test_idle_and_absolute_timeouts_end_a_session(app, idp):
    async with browser(app) as b:
        await sign_in(b, idp)
        assert (await b.get("/v1/me")).status_code == 200
        async with app.state.db.sessionmaker() as s:
            await s.execute(update(AuthSession).values(last_seen_at=datetime.now(UTC) - timedelta(minutes=481)))
            await s.commit()
        r = await b.get("/v1/me")
        assert r.status_code == 401 and "480 minutes" in r.json()["detail"]
    async with browser(app) as b:
        await sign_in(b, idp)
        async with app.state.db.sessionmaker() as s:
            await s.execute(
                update(AuthSession)
                .where(AuthSession.token_hash == sessions.hash_token(b.cookies["ac_session"]))
                .values(created_at=datetime.now(UTC) - timedelta(hours=25))
            )
            await s.commit()
        r = await b.get("/v1/me")
        assert r.status_code == 401 and "24 hours" in r.json()["detail"]


async def test_use_is_noted_at_most_once_a_minute(app, idp):
    async with browser(app) as b:
        await sign_in(b, idp)
        [before] = await _rows(app)
        await b.get("/v1/me")
        [same] = await _rows(app)
        assert same.last_seen_at == before.last_seen_at
        async with app.state.db.sessionmaker() as s:
            await s.execute(update(AuthSession).values(last_seen_at=datetime.now(UTC) - timedelta(minutes=5)))
            await s.commit()
        await b.get("/v1/me")
        [after] = await _rows(app)
        assert after.last_seen_at > datetime.now(UTC) - timedelta(minutes=1)


async def test_an_organisation_may_set_shorter_timeouts_never_longer(app, idp):
    async with browser(app) as b:
        await sign_in(b, idp)
        too_long = await b.put("/v1/org/settings", json={"limits": {"session_idle_minutes": 600}}, headers=csrf(b))
        assert too_long.status_code == 422 and "AGENTCANVAS_SESSION_IDLE_MINUTES" in too_long.text
        r = await b.put("/v1/org/settings", json={"limits": {"session_idle_minutes": 30}}, headers=csrf(b))
        assert r.status_code == 200, r.text
        assert r.json()["limits"]["effective"]["session_idle_minutes"] == 30
        async with app.state.db.sessionmaker() as s:
            await s.execute(update(AuthSession).values(last_seen_at=datetime.now(UTC) - timedelta(minutes=45)))
            await s.commit()
        r = await b.get("/v1/me")  # 45 minutes is within the server's 480, not the organisation's 30
        assert r.status_code == 401 and "organisation" in r.json()["detail"], r.text
        async with app.state.db.sessionmaker() as s:  # and the refusal did not count as use
            [row] = list(await s.scalars(select(AuthSession)))
            assert row.last_seen_at < datetime.now(UTC) - timedelta(minutes=40)


async def test_sign_out_everywhere_ends_every_session_and_refuses_older_bearer_tokens(app, idp):
    old_jwt = token(iat=int(time.time()) - 60)
    async with browser(app) as one, browser(app) as two:
        await sign_in(one, idp)
        await sign_in(two, idp)
        assert (await one.get("/v1/me", headers={})).status_code == 200
        assert (await two.get("/v1/me")).status_code == 200
        assert (await one.get("/v1/me", headers=bearer(old_jwt))).status_code == 200
        listed = (await one.get("/v1/me/sessions")).json()
        assert len(listed) == 2 and sum(s["current"] for s in listed) == 1 and listed[0]["state"] == "active"
        r = await one.delete("/v1/me/sessions", headers=csrf(one))
        assert r.status_code == 200 and r.json() == {"sessions": 2}, r.text
        assert any("ac_session=" in c and "Max-Age=0" in c for c in r.headers.get_list("set-cookie"))
        assert (await two.get("/v1/me")).status_code == 401
        refused = await two.get("/v1/me", headers=bearer(old_jwt))
        assert refused.status_code == 401 and "signed out everywhere" in refused.json()["detail"]
        assert (await two.get("/v1/me", headers=bearer(token()))).status_code == 200  # a fresh sign-in does
    assert {r.revoked_reason for r in await _rows(app)} == {"everywhere"}


async def test_signing_out_the_other_sessions_keeps_this_one(app, idp):
    async with browser(app) as one, browser(app) as two:
        await sign_in(one, idp)
        await sign_in(two, idp)
        r = await one.delete("/v1/me/sessions", params={"others": "true"}, headers=csrf(one))
        assert r.json() == {"sessions": 1}
        assert (await one.get("/v1/me")).status_code == 200
        assert (await two.get("/v1/me")).status_code == 401


async def test_ending_one_session_and_only_your_own(app, idp):
    async with browser(app) as alice, browser(app) as laptop:
        await sign_in(alice, idp)
        await sign_in(laptop, idp)
        other = next(s for s in (await alice.get("/v1/me/sessions")).json() if not s["current"])
        assert (await alice.delete(f"/v1/me/sessions/{other['id']}", headers=csrf(alice))).status_code == 204
        assert (await laptop.get("/v1/me")).status_code == 401
        assert (await alice.get("/v1/me")).status_code == 200
        ended = next(s for s in (await alice.get("/v1/me/sessions")).json() if s["id"] == other["id"])
        assert ended["state"] == "signed out"
        # bob cannot end alice's session, nor learn that it exists
        await alice.put("/v1/org/members", json={"email": "bob@example.com", "role": "builder"}, headers=csrf(alice))
        async with browser(app) as bob:
            await sign_in(bob, idp, sub="bob-sub", email="bob@example.com")
            mine = next(s for s in (await alice.get("/v1/me/sessions")).json() if s["current"])
            assert (await bob.get("/v1/me/sessions")).json()[0]["id"] != mine["id"]
            r = await bob.delete(f"/v1/me/sessions/{mine['id']}", headers=csrf(bob))
            assert r.status_code == 404
        assert (await alice.get("/v1/me")).status_code == 200


async def test_an_admin_signs_a_member_out(app, idp):
    async with browser(app) as alice, browser(app) as bob:
        await sign_in(alice, idp)
        await alice.put("/v1/org/members", json={"email": "bob@example.com", "role": "builder"}, headers=csrf(alice))
        await sign_in(bob, idp, sub="bob-sub", email="bob@example.com")
        me = (await bob.get("/v1/me")).json()
        bob_jwt = token(sub="bob-sub", email="bob@example.com", iat=int(time.time()) - 60)
        assert (await bob.get("/v1/me", headers=bearer(bob_jwt))).status_code == 200
        # a builder cannot sign anyone out
        alice_id = (await alice.get("/v1/me")).json()["id"]
        assert (await bob.post(f"/v1/org/members/{alice_id}/sign-out", headers=csrf(bob))).status_code == 403
        r = await alice.post(f"/v1/org/members/{me['id']}/sign-out", headers=csrf(alice))
        assert r.status_code == 200 and r.json() == {"sessions": 1}, r.text
        assert (await bob.get("/v1/me")).status_code == 401
        assert (await bob.get("/v1/me", headers=bearer(bob_jwt))).status_code == 401
        assert (await alice.get("/v1/me")).status_code == 200
        r = await alice.post("/v1/org/members/usr_nobody/sign-out", headers=csrf(alice))
        assert r.status_code == 404
    async with app.state.db.sessionmaker() as s:
        audit = await s.scalar(select(AuditLog).where(AuditLog.action == "sign_out_member"))
    assert audit is not None and audit.target == f"user_id={me['id']}" and audit.detail["sessions"] == 1


async def test_sign_out_everywhere_in_token_mode_refuses_older_bearer_tokens(app, settings):
    """Token mode (the default): no server sessions, but sign-out everywhere still ends the tokens issued so far."""
    app.state.settings = settings.model_copy(update={"session_mode": "token"})
    async with browser(app) as c:
        old = bearer(token(iat=int(time.time()) - 60))
        assert (await c.get("/v1/me", headers=old)).status_code == 200
        assert (await c.get("/v1/me/sessions", headers=old)).json() == []
        r = await c.delete("/v1/me/sessions", headers=old)
        assert r.status_code == 200 and r.json() == {"sessions": 0}
        assert (await c.get("/v1/me", headers=old)).status_code == 401
        assert (await c.get("/v1/me", headers=bearer(token(iat=int(time.time()) + 1)))).status_code == 200
        no_iat = jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": "alice-sub", "exp": int(time.time()) + 300},
                            SIGNING_KEY, algorithm="RS256", headers={"kid": "k1"})  # fmt: skip
        assert (await c.get("/v1/me", headers=bearer(no_iat))).status_code == 401  # cannot tell: refused


def _logout_token(**over: Any) -> str:
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": CLIENT_ID, "iat": now, "jti": secrets.token_hex(8), "sub": "alice-sub",
              "sid": "idp-sid-1", "events": {BACKCHANNEL_EVENT: {}}}  # fmt: skip
    claims.update(over)
    key = claims.pop("key", SIGNING_KEY)
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm="RS256",
                      headers={"kid": "k1"})  # fmt: skip


async def test_the_providers_back_channel_logout_ends_that_session(app, idp):
    async with browser(app) as one, browser(app) as two:
        await sign_in(one, idp)
        await sign_in(two, idp, sid="idp-sid-2")
        for bad in (
            _logout_token(key=OTHER_KEY), _logout_token(aud="someone-else"), _logout_token(events={}),
            _logout_token(nonce="n"), _logout_token(sub=None, sid=None), "not-a-jwt",
        ):  # fmt: skip
            r = await one.post("/v1/auth/backchannel-logout", data={"logout_token": bad})
            assert r.status_code == 400 and r.json() == {"error": "invalid_request"}, bad
        assert (await one.get("/v1/me")).status_code == 200
        r = await one.post("/v1/auth/backchannel-logout", data={"logout_token": _logout_token()})
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        assert (await one.get("/v1/me")).status_code == 401
        assert (await two.get("/v1/me")).status_code == 200  # another provider session of the same person
        r = await one.post("/v1/auth/backchannel-logout", data={"logout_token": _logout_token(sid=None)})
        assert r.status_code == 200
        assert (await two.get("/v1/me")).status_code == 401  # no sid: every session of that person
    async with app.state.db.sessionmaker() as s:
        audits = list(await s.scalars(select(AuditLog).where(AuditLog.action == "backchannel_logout")))
    assert [a.detail["sessions"] for a in audits] == [1, 1]


async def test_logout_ends_the_session_and_names_the_providers_sign_out(app, idp):
    async with browser(app) as b:
        await sign_in(b, idp)
        assert (await b.post("/v1/auth/logout")).status_code == 403  # a forced sign-out needs the CSRF value too
        r = await b.post("/v1/auth/logout", headers=csrf(b))
        assert r.status_code == 200, r.text
        assert r.json()["redirect"].startswith(f"{ISSUER}/logout?client_id={CLIENT_ID}&post_logout_redirect_uri=")
        assert (await b.get("/v1/me")).status_code == 401
    [row] = await _rows(app)
    assert row.revoked_reason == "signed out"
    async with app.state.db.sessionmaker() as s:
        audit = await s.scalar(select(AuditLog).where(AuditLog.action == "auth_logout"))
    assert audit is not None and audit.actor_id == row.user_id and audit.org_id == "org_default"


async def test_a_sign_in_without_the_required_factor_is_asked_for_it_once(app, idp, settings):
    app.state.settings = settings.model_copy(update={"oidc_required_amr": ["mfa"]})
    async with browser(app) as b:
        r = await sign_in(b, idp)
        assert r.status_code == 302 and r.headers["location"].startswith(f"{WEB}/api/v1/auth/login?")
        q = dict(parse_qsl(urlsplit(r.headers["location"]).query))
        assert q["prompt"] == "login" and q["step"] == "true" and q["return_to"] == "/projects"
        again = await b.get("/v1/auth/login", params=q)
        assert dict(parse_qsl(urlsplit(again.headers["location"]).query))["prompt"] == "login"
        back = idp.authorize(again.headers["location"])  # the provider still does not ask for a second factor
        r = await b.get("/v1/auth/callback", params={"code": back["code"], "state": back["state"]})
        assert r.status_code == 401 and "stronger sign-in" in r.text  # said, not looped
        r = await sign_in(b, idp, amr=["pwd", "mfa"])
        assert r.status_code == 302 and r.headers["location"] == f"{WEB}/projects"
        assert (await b.get("/v1/me")).status_code == 200


async def test_someone_who_belongs_nowhere_gets_no_session(app, idp):
    async with browser(app) as b:
        r = await sign_in(b, idp, sub="eve-sub", email="eve@example.com")
        assert r.status_code == 403 and "not a member" in r.text
    assert await _rows(app) == []


async def test_a_removed_member_is_refused_with_their_session(app, idp):
    async with browser(app) as alice, browser(app) as bob:
        await sign_in(alice, idp)
        await alice.put("/v1/org/members", json={"email": "bob@example.com", "role": "builder"}, headers=csrf(alice))
        await sign_in(bob, idp, sub="bob-sub", email="bob@example.com")
        bob_id = (await bob.get("/v1/me")).json()["id"]
        async with app.state.db.sessionmaker() as s:
            assert await s.get(Membership, ("org_default", bob_id)) is not None
        assert (await alice.delete(f"/v1/org/members/{bob_id}", headers=csrf(alice))).status_code == 204
        assert (await bob.get("/v1/me")).status_code == 403


async def test_ended_sessions_are_deleted_after_a_month(app, idp):
    async with browser(app) as b:
        await sign_in(b, idp)
        await b.post("/v1/auth/logout", headers=csrf(b))
        await sign_in(b, idp)
    async with app.state.db.sessionmaker() as s:
        assert await sessions.purge(s) == 0
        old = datetime.now(UTC) - timedelta(days=31)
        await s.execute(update(AuthSession).where(AuthSession.revoked_at.is_not(None)).values(revoked_at=old))
        await s.commit()
        assert await sessions.purge(s) == 1
    assert len(await _rows(app)) == 1


async def test_no_route_serves_a_forged_session_cookie(app):
    """The route scan of test_auth_every_route.py, in cookie mode: an unknown session cookie gets nothing anywhere."""
    from test_auth_every_route import PUBLIC

    public = {*PUBLIC, ("GET", "/v1/auth/login"), ("GET", "/v1/auth/callback"), ("POST", "/v1/auth/logout"),
              ("POST", "/v1/auth/backchannel-logout")}  # fmt: skip
    served = []
    async with browser(app) as b:
        b.cookies.set("ac_session", "acs_" + "x" * 43)
        b.cookies.set("ac_csrf", sessions.csrf_token(app.state.settings, "acs_" + "x" * 43))
        for path, item in sorted(app.openapi()["paths"].items()):
            for method in item:
                if method not in ("get", "post", "put", "patch", "delete") or (method.upper(), path) in public:
                    continue
                url = path.replace("{", "").replace("}", "")
                r = await b.request(method.upper(), url, json={} if method != "get" else None,
                                    headers={"X-CSRF-Token": b.cookies["ac_csrf"]})  # fmt: skip
                if r.status_code < 400 or r.status_code >= 500:
                    served.append(f"{method.upper()} {path} -> {r.status_code}")
    assert served == []
