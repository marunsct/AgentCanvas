"""Service accounts, scoped tokens and workload identity (SEC-5).

A service account is an organisation's identity that is not a person: its tokens (`acs_…`) act as it, with at most
its role, and only within the permissions, projects and environments it (and the token) is confined to. A workload
trades its platform's own identity token for a one-hour token of an account that trusts it. People's tokens can be
narrowed the same way, and an operator of the service can make a token for the operator API alone.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import select
from test_auth import SIGNING_JWK, bearer, settings, token  # noqa: F401 - `settings` turns OIDC sign-in on
from test_publish import make_greeter

from agentcanvas.db.models import AppUser, Membership, PersonalToken, Project, RateWindow, SamlReplay, ServiceAccount
from agentcanvas.security.auth import Authenticator
from agentcanvas.services import saml_replay, service_accounts, workload_identity
from agentcanvas.services.tokens import hash_token

LONG = int(time.time()) + 86400
ALICE = bearer(token(exp=LONG))  # bootstrap admin of org_default
BOB = bearer(token(sub="bob-sub", email="bob@example.com", name="Bob", exp=LONG))
GITHUB = "https://token.actions.example.test"
AUDIENCE = "https://agentcanvas.example.test"


def _keypair(kid: str):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid=kid, use="sig", alg="RS256")
    return key, jwk


CI_KEY, CI_JWK = _keypair("ci-1")
FORGED_KEY, _ = _keypair("ci-1")


def ci_token(sub="repo:acme/app:ref:refs/heads/main", key=CI_KEY, alg="RS256", **over) -> str:
    """A fresh identity token, as GitHub makes them: each has a `jti` of its own (None: a provider that sends none)."""
    now = int(time.time())
    claims = {"iss": GITHUB, "aud": AUDIENCE, "sub": sub, "iat": now, "exp": now + 300, "repository_owner": "acme",
              "jti": uuid.uuid4().hex}  # fmt: skip
    claims.update(over)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm=alg, headers={"kid": "ci-1"})


@pytest.fixture
async def client(app):
    app.state.authenticator = Authenticator(app.state.settings, jwks={"keys": [SIGNING_JWK]})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=ALICE) as c:
        assert (await c.get("/v1/me")).status_code == 200  # Alice exists and is admin
        yield c


@pytest.fixture
def issuer(monkeypatch):
    """A fake GitHub Actions issuer: its discovery document and key set, and how often each was fetched."""
    fetched: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        fetched.append(str(request.url))
        if str(request.url) == f"{GITHUB}/.well-known/openid-configuration":
            return httpx.Response(200, json={"issuer": GITHUB, "jwks_uri": f"{GITHUB}/.well-known/jwks"})
        if str(request.url) == f"{GITHUB}/.well-known/jwks":
            return httpx.Response(200, json={"keys": [CI_JWK]})
        return httpx.Response(404)

    monkeypatch.setattr(
        workload_identity, "client_factory", lambda _public: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    workload_identity.keys.clear()
    yield fetched
    workload_identity.keys.clear()


async def _exchange(app, body: dict) -> httpx.Response:
    """A workload's call: no sign-in at all."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        return await c.post("/v1/auth/token-exchange", json=body)


async def _account(client, **body) -> dict:
    r = await client.post("/v1/org/service-accounts", json={"name": "deployer", **body})
    assert r.status_code == 201, r.text
    return r.json()


async def _token(client, account: dict, **body) -> dict:
    r = await client.post(f"/v1/org/service-accounts/{account['id']}/tokens", json={"name": "CI", **body})
    assert r.status_code == 201, r.text
    return r.json()


async def _project(app, pid: str, org: str = "org_default") -> None:
    async with app.state.db.sessionmaker() as s:
        s.add(Project(id=pid, org_id=org, name=pid))
        await s.commit()


# ------------------------------------------------------------------------------------------ accounts ----
async def test_an_account_token_acts_as_the_account_and_is_shown_once(app, client):
    account = await _account(client, role="builder", description="the release pipeline")
    assert account["id"].startswith("sa_") and account["role"] == "builder" and account["scopes"] is None
    made = await _token(client, account)
    assert made["token"].startswith("acs_") and made["prefix"] == made["token"][:10]
    h = bearer(made["token"])
    me = (await client.get("/v1/me", headers=h)).json()
    assert me["id"] == account["id"] and me["role"] == "builder" and me["service_account_id"] == account["id"]
    assert me["email"] == "" and "workflow.edit" in me["permissions"] and "members.manage" not in me["permissions"]
    r = await client.post("/v1/projects", json={"name": "made by the pipeline"}, headers=h)
    assert r.status_code == 201, r.text
    assert (await client.get("/v1/org/members", headers=h)).status_code == 200  # a builder reads the organisation
    assert (await client.get("/v1/org/service-accounts", headers=h)).status_code == 403  # but manages nothing
    # attributed to the account, never counted as a member
    log = (await client.get("/v1/org/audit")).json()
    used = next(e for e in log if e["action"] == "create_project")
    assert used["actor_id"] == account["id"]
    assert used["detail"]["caller"] == f"service account {account['id']} token {made['id']}"
    assert made["token"] not in str(log)
    assert account["id"] not in {m["user_id"] for m in (await client.get("/v1/org/members")).json()}
    async with app.state.db.sessionmaker() as s:
        row = await s.get(PersonalToken, made["id"])
        assert row is not None and row.token_hash == hash_token(made["token"]) and row.service_account_id
        user = await s.get(AppUser, account["id"])
        assert user is not None and user.oidc_subject == f"service-account:{account['id']}"
        assert await s.get(Membership, ("org_default", account["id"])) is None
    # the account's tokens are not among the people's
    assert made["id"] not in {t["id"] for t in (await client.get("/v1/org/tokens")).json()}
    listed = (await client.get(f"/v1/org/service-accounts/{account['id']}/tokens")).json()
    assert [t["id"] for t in listed] == [made["id"]] and "token" not in listed[0]
    assert (await client.get("/v1/org/service-accounts")).json()[0]["active_tokens"] == 1


async def test_disabling_or_deleting_an_account_stops_its_tokens_at_once(client):
    account = await _account(client)
    h = bearer((await _token(client, account))["token"])
    assert (await client.get("/v1/me", headers=h)).status_code == 200
    r = await client.patch(f"/v1/org/service-accounts/{account['id']}", json={"disabled": True})
    assert r.status_code == 200 and r.json()["disabled_at"] is not None, r.text
    r = await client.get("/v1/me", headers=h)
    assert r.status_code == 401 and "disabled" in r.json()["detail"]
    assert (
        await client.patch(f"/v1/org/service-accounts/{account['id']}", json={"disabled": False})
    ).status_code == 200
    assert (await client.get("/v1/me", headers=h)).status_code == 200
    assert (await client.delete(f"/v1/org/service-accounts/{account['id']}")).status_code == 204
    assert (await client.get("/v1/me", headers=h)).status_code == 401
    assert (await client.get(f"/v1/org/service-accounts/{account['id']}")).status_code == 404
    log = (await client.get("/v1/org/audit")).json()
    assert {"create_service_account", "update_service_account", "delete_service_account"} <= {e["action"] for e in log}


async def test_only_signed_in_admins_manage_accounts(client):
    r = await client.put("/v1/org/members", json={"email": "bob@example.com", "role": "builder"})
    assert r.status_code == 200
    assert (await client.get("/v1/me", headers=BOB)).status_code == 200
    assert (await client.get("/v1/org/service-accounts", headers=BOB)).status_code == 403
    assert (await client.post("/v1/org/service-accounts", json={"name": "x"}, headers=BOB)).status_code == 403
    # an API token, even an admin's, cannot make credentials
    personal = (await client.post("/v1/me/tokens", json={"name": "script"})).json()["token"]
    r = await client.post("/v1/org/service-accounts", json={"name": "x"}, headers=bearer(personal))
    assert r.status_code == 403 and "sign in" in r.json()["detail"]
    account = await _account(client, role="admin")
    sa_token = (await _token(client, account))["token"]
    r = await client.post(
        f"/v1/org/service-accounts/{account['id']}/tokens", json={"name": "y"}, headers=bearer(sa_token)
    )
    assert r.status_code == 403 and "sign in" in r.json()["detail"]
    r = await client.post("/v1/me/tokens", json={"name": "y"}, headers=bearer(sa_token))
    assert r.status_code == 403


async def test_an_account_and_its_tokens_stay_within_their_role(client):
    r = await client.post("/v1/org/service-accounts", json={"name": "x", "role": "viewer", "scopes": ["workflow.edit"]})
    assert r.status_code == 422 and "does not have workflow.edit" in r.json()["detail"], r.text
    r = await client.post("/v1/org/service-accounts", json={"name": "x", "scopes": ["no.such"]})
    assert r.status_code == 422 and "unknown permissions" in r.json()["detail"]
    r = await client.post("/v1/org/service-accounts", json={"name": "x", "scopes": ["operator"]})
    assert r.status_code == 422  # the operator API is a person's, never an account's
    account = await _account(client, role="reviewer")
    r = await client.post(f"/v1/org/service-accounts/{account['id']}/tokens", json={"name": "t", "role": "builder"})
    assert r.status_code == 422 and "more rights than its account" in r.json()["detail"]
    r = await client.post(
        f"/v1/org/service-accounts/{account['id']}/tokens", json={"name": "t", "scopes": ["run.start"]}
    )
    assert r.status_code == 422
    assert (await client.post("/v1/org/service-accounts", json={"name": "deployer"})).status_code == 409
    # demoting the account lowers the tokens it already has
    builder = await _account(client, name="builder-bot", role="builder")
    h = bearer((await _token(client, builder))["token"])
    assert (await client.post("/v1/projects", json={"name": "p1"}, headers=h)).status_code == 201
    r = await client.patch(f"/v1/org/service-accounts/{builder['id']}", json={"role": "viewer"})
    assert r.status_code == 200, r.text
    assert (await client.post("/v1/projects", json={"name": "p2"}, headers=h)).status_code == 403
    assert (await client.get("/v1/me", headers=h)).json()["role"] == "viewer"


# -------------------------------------------------------------------------------------------- scopes ----
async def test_a_scoped_token_does_only_what_its_scopes_name(client):
    account = await _account(client, role="builder", scopes=["workspace.read", "run.start"])
    h = bearer((await _token(client, account))["token"])
    me = (await client.get("/v1/me", headers=h)).json()
    assert me["scopes"] == ["run.start", "workspace.read"] and set(me["permissions"]) == {"run.start", "workspace.read"}
    assert (await client.get("/v1/projects", headers=h)).status_code == 200
    r = await client.post("/v1/projects", json={"name": "nope"}, headers=h)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == "this API token is limited to some permissions, and 'workflow.edit' is not one of them"
    wf = await make_greeter(client)
    r = await client.post(f"/v1/workflows/{wf}/publish", json={}, headers=h)
    assert r.status_code == 403 and "deployment.publish" in r.json()["detail"]
    r = await client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}}, headers=h)
    assert r.status_code == 200, r.text
    # a token of the account narrows further, never widens
    r = await client.post(
        f"/v1/org/service-accounts/{account['id']}/tokens", json={"name": "t", "scopes": ["workflow.edit"]}
    )
    assert r.status_code == 422 and "may not use" in r.json()["detail"]
    narrow = bearer((await _token(client, account, scopes=["workspace.read"]))["token"])
    r = await client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Ada"}}, headers=narrow)
    assert r.status_code == 403


async def test_a_persons_token_can_be_scoped_to_part_of_what_they_may_do(client):
    r = await client.put("/v1/org/members", json={"email": "bob@example.com", "role": "viewer"})
    assert r.status_code == 200
    assert (await client.get("/v1/me", headers=BOB)).status_code == 200
    r = await client.post("/v1/me/tokens", json={"name": "t", "scopes": ["workflow.edit"]}, headers=BOB)
    assert r.status_code == 422 and "workflow.edit" in r.json()["detail"], r.text
    r = await client.post("/v1/me/tokens", json={"name": "t", "role": "viewer", "scopes": ["members.manage"]})
    assert r.status_code == 422  # Alice is an admin, but a viewer token has no members.manage
    made = (await client.post("/v1/me/tokens", json={"name": "read", "scopes": ["workspace.read"]})).json()
    assert made["scopes"] == ["workspace.read"]
    h = bearer(made["token"])
    assert (await client.get("/v1/projects", headers=h)).status_code == 200
    assert (await client.post("/v1/projects", json={"name": "nope"}, headers=h)).status_code == 403
    assert (await client.put("/v1/org/settings", json={"retention_days": 30}, headers=h)).status_code == 403
    listed = (await client.get("/v1/me/tokens")).json()
    assert next(t for t in listed if t["id"] == made["id"])["scopes"] == ["workspace.read"]


# ------------------------------------------------------------------------------------------ projects ----
async def test_a_token_confined_to_projects_sees_no_other(app, client):
    await _project(app, "prj_a")
    await _project(app, "prj_b")
    account = await _account(client, role="builder", project_ids=["prj_a"])
    h = bearer((await _token(client, account))["token"])
    assert {p["id"] for p in (await client.get("/v1/projects", headers=h)).json()} == {"prj_a"}
    assert (await client.get("/v1/projects/prj_a/workflows", headers=h)).status_code == 200
    assert (await client.get("/v1/projects/prj_b/workflows", headers=h)).status_code == 404  # like a missing one
    r = await client.post("/v1/projects/prj_a/workflows", json={"name": "inside"}, headers=h)
    assert r.status_code == 201, r.text
    assert (await client.post("/v1/projects/prj_b/workflows", json={"name": "x"}, headers=h)).status_code == 404
    # outside its projects it only reads: it cannot make a project, or change the organisation
    assert (await client.post("/v1/projects", json={"name": "new"}, headers=h)).status_code == 403
    assert (await client.get("/v1/me", headers=h)).json()["project_ids"] == ["prj_a"]
    # a project of another organisation is no project at all
    async with app.state.db.sessionmaker() as s:
        from agentcanvas.db.models import Organization

        s.add(Organization(id="org_b", name="B"))
        await s.commit()
    await _project(app, "prj_other", "org_b")
    r = await client.post("/v1/org/service-accounts", json={"name": "x", "project_ids": ["prj_other"]})
    assert r.status_code == 422 and "no such project" in r.json()["detail"]
    r = await client.post("/v1/me/tokens", json={"name": "x", "project_ids": ["prj_other"]})
    assert r.status_code == 422
    # a person's token confined to a project, the same way
    mine = (await client.post("/v1/me/tokens", json={"name": "x", "project_ids": ["prj_b"]})).json()
    assert {p["id"] for p in (await client.get("/v1/projects", headers=bearer(mine["token"]))).json()} == {"prj_b"}


async def test_with_private_projects_an_account_sees_the_projects_it_was_given(app, client):
    await _project(app, "prj_a")
    assert (await client.put("/v1/org/settings", json={"security": {"private_projects": True}})).status_code == 200
    bound = await _account(client, role="builder", project_ids=["prj_a"])
    loose = await _account(client, name="loose", role="builder")
    h_bound = bearer((await _token(client, bound))["token"])
    h_loose = bearer((await _token(client, loose))["token"])
    assert (await client.get("/v1/projects/prj_a/workflows", headers=h_bound)).status_code == 200
    assert (await client.get("/v1/projects/prj_a/workflows", headers=h_loose)).status_code == 404


# ------------------------------------------------------------------------------------- environments ----
async def test_a_token_confined_to_environments_releases_only_there(client):
    wf = await make_greeter(client)
    account = await _account(client, role="builder", environments=["staging"])
    h = bearer((await _token(client, account))["token"])
    r = await client.post(f"/v1/workflows/{wf}/publish", json={"environment": "production"}, headers=h)
    assert r.status_code == 403 and "staging only" in r.json()["detail"], r.text
    r = await client.post(f"/v1/workflows/{wf}/publish", json={"environment": "staging"}, headers=h)
    assert r.status_code == 200, r.text
    prod = (await client.post(f"/v1/workflows/{wf}/publish", json={"environment": "production"})).json()
    dep = prod["deployment"]["id"]
    assert (await client.delete(f"/v1/deployments/{dep}", headers=h)).status_code == 403
    assert (await client.post(f"/v1/deployments/{dep}/rollback", json={}, headers=h)).status_code == 403
    r = await client.post(
        f"/v1/workflows/{wf}/promote", json={"from_environment": "staging", "to_environment": "production"}, headers=h
    )
    assert r.status_code == 403


# ---------------------------------------------------------------------------------- workload identity ----
async def _trusting(client, name="deployer", **rule) -> dict:
    federation = {"issuer": GITHUB, "audience": AUDIENCE, "subject": "repo:acme/app:ref:refs/heads/*", **rule}
    return await _account(client, name=name, role="builder", federations=[federation])


async def test_a_workload_trades_its_identity_token_for_an_hours_token(app, client, issuer):
    account = await _trusting(client, claims={"repository_owner": "acme"})
    r = await _exchange(app, {"service_account_id": account["id"], "subject_token": ci_token()})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["access_token"].startswith("acs_") and out["token_type"] == "Bearer" and out["expires_in"] == 3600
    expires = datetime.fromisoformat(out["expires_at"])
    assert timedelta(minutes=59) < expires - datetime.now(UTC) <= timedelta(hours=1)
    me = (await client.get("/v1/me", headers=bearer(out["access_token"]))).json()
    assert me["service_account_id"] == account["id"] and me["role"] == "builder"
    async with app.state.db.sessionmaker() as s:
        row = await s.get(PersonalToken, out["token_id"])
        assert row is not None and row.exchanged
    log = (await client.get("/v1/org/audit")).json()
    exchanged = next(e for e in log if e["action"] == "token_exchange")
    assert (
        exchanged["actor_id"] == account["id"] and exchanged["detail"]["subject"] == "repo:acme/app:ref:refs/heads/main"
    )
    assert exchanged["detail"]["issuer"] == GITHUB and out["access_token"] not in str(log)
    # the key set is kept: a second exchange fetches nothing
    before = len(issuer)
    r = await _exchange(app, {"service_account_id": account["id"], "subject_token": ci_token()})
    assert r.status_code == 200 and len(issuer) == before


@pytest.mark.parametrize(
    "bad",
    [
        ci_token(sub="repo:acme/app:pull_request"),  # another subject than the pattern
        ci_token(sub="repo:mallory/app:ref:refs/heads/main"),
        ci_token(aud="https://someone-else.test"),
        ci_token(iss="https://evil.test"),
        ci_token(key=FORGED_KEY),  # signed by another key with the same kid
        ci_token(exp=int(time.time()) - 600),
        ci_token(repository_owner="mallory"),  # a claim the rule names does not match
        jwt.encode({"iss": GITHUB, "aud": AUDIENCE, "sub": "repo:acme/app:ref:refs/heads/main",
                    "exp": int(time.time()) + 300}, "a-shared-secret-of-thirty-two-bytes!", algorithm="HS256"),
        "not-a-jwt",
    ],
)  # fmt: skip
async def test_an_identity_token_the_account_does_not_trust_is_401(app, client, issuer, bad):
    account = await _trusting(client, claims={"repository_owner": "acme"})
    r = await _exchange(app, {"service_account_id": account["id"], "subject_token": bad})
    assert r.status_code == 401, r.text


@pytest.mark.parametrize("jti", ["job-7", None], ids=["jti", "no-jti"])
async def test_an_identity_token_is_traded_once_on_any_server(app, client, issuer, jti):
    account, other = await _trusting(client), await _trusting(client, name="other")
    token = ci_token(jti=jti)
    body = {"service_account_id": account["id"], "subject_token": token}
    r = await _exchange(app, {**body, "scopes": ["members.manage"]})  # refused for another reason: not used up
    assert r.status_code == 422
    assert (await _exchange(app, body)).status_code == 200
    workload_identity.keys.clear()  # what is kept is in the database, not in this server's memory
    for account_id in (account["id"], other["id"]):
        r = await _exchange(app, {"service_account_id": account_id, "subject_token": token})
        assert r.status_code == 401 and "traded already" in r.json()["detail"]
    r = await _exchange(app, {**body, "subject_token": ci_token(jti=jti and "job-8", iat=int(time.time()) - 5)})
    assert r.status_code == 200  # the job's next token

    async with app.state.db.sessionmaker() as s:  # kept until the token ends, then deleted: only hashes
        kept = (await s.scalars(select(SamlReplay))).all()
        assert len(kept) == 2 and all(len(k.id) == 64 for k in kept)
        assert await saml_replay.purge(s, datetime.now(UTC) + timedelta(seconds=300)) == 0
        assert await saml_replay.purge(s, datetime.now(UTC) + timedelta(seconds=400)) == 2


async def test_two_trades_of_one_token_at_once_give_one_token(app, client, issuer):
    account = await _trusting(client)
    body = {"service_account_id": account["id"], "subject_token": ci_token()}
    codes = sorted(r.status_code for r in await asyncio.gather(*(_exchange(app, body) for _ in range(4))))
    assert codes == [200, 401, 401, 401]


async def test_an_operator_may_let_a_token_be_traded_again(app, client, issuer, monkeypatch):
    monkeypatch.setattr(app.state.settings, "workload_tokens_once", False)
    account = await _trusting(client)
    body = {"service_account_id": account["id"], "subject_token": ci_token()}
    assert [(await _exchange(app, body)).status_code for _ in range(2)] == [200, 200]


async def test_an_identity_token_that_lasts_for_years_is_refused(app, client, issuer):
    account = await _trusting(client)
    for exp in (int(time.time()) + 30 * 86400, 10**15):  # what is kept of used tokens stays bounded
        r = await _exchange(app, {"service_account_id": account["id"], "subject_token": ci_token(exp=exp)})
        assert r.status_code == 401 and "lasts too long" in r.json()["detail"]


async def test_the_exchange_limit_follows_the_caller_not_the_account_it_names(app, client, issuer, monkeypatch):
    monkeypatch.setattr(service_accounts, "EXCHANGE_TRIES_PER_MINUTE", 3)
    account = await _trusting(client)
    codes = [(await _exchange(app, {"service_account_id": f"sa_{n}", "subject_token": "x"})).status_code
             for n in range(5)]  # fmt: skip
    assert codes == [401, 401, 401, 429, 429]  # a new name each time is no new budget
    async with app.state.db.sessionmaker() as s:  # and leaves nothing behind for each name
        keys = [k for k in await s.scalars(select(RateWindow.key)) if k.startswith("token-exchange")]
    assert len(keys) == 1 and "sa_" not in keys[0]

    # tries with an account's id but without its workload's token do not use the account's budget up
    monkeypatch.setattr(service_accounts, "EXCHANGE_TRIES_PER_MINUTE", 100)
    monkeypatch.setattr(service_accounts, "EXCHANGES_PER_MINUTE", 1)
    for _ in range(3):
        r = await _exchange(app, {"service_account_id": account["id"], "subject_token": ci_token(key=FORGED_KEY)})
        assert r.status_code == 401
    codes = [(await _exchange(app, {"service_account_id": account["id"], "subject_token": ci_token()})).status_code
             for _ in range(2)]  # fmt: skip
    assert codes == [200, 429]


async def test_unknown_disabled_or_untrusting_accounts_answer_alike(app, client, issuer):
    plain = await _account(client, name="plain")
    trusting = await _trusting(client)
    await client.patch(f"/v1/org/service-accounts/{trusting['id']}", json={"disabled": True})
    answers = set()
    for account_id in ("sa_missing", plain["id"], trusting["id"]):
        r = await _exchange(app, {"service_account_id": account_id, "subject_token": ci_token()})
        assert r.status_code == 401, r.text
        answers.add(r.json()["detail"])
    assert len(answers) == 1


async def test_an_exchange_may_ask_for_less_never_more(app, client, issuer):
    account = await _trusting(client)
    body = {"service_account_id": account["id"]}
    r = await _exchange(app, {**body, "subject_token": ci_token(), "scopes": ["workspace.read"]})
    assert r.status_code == 200, r.text
    h = bearer(r.json()["access_token"])
    assert (await client.post("/v1/projects", json={"name": "nope"}, headers=h)).status_code == 403
    r = await _exchange(app, {**body, "subject_token": ci_token(), "scopes": ["members.manage"]})
    assert r.status_code == 422


@pytest.mark.parametrize(
    "rule",
    [
        {"subject": "*"},  # every subject of the issuer: every repository there is
        {"subject": "*:ref:refs/heads/main"},
        {"issuer": "http://token.actions.example.test"},  # not https
        {"audience": ""},
        {"claims": {"sub": "x"}},  # checked already
        {"subject": "repo:a*b*c*d*e*"},  # too many wildcards
    ],
)
async def test_a_federation_that_trusts_too_much_is_refused(client, rule):
    federation = {"issuer": GITHUB, "audience": AUDIENCE, "subject": "repo:acme/app:*", **rule}
    r = await client.post("/v1/org/service-accounts", json={"name": "x", "federations": [federation]})
    assert r.status_code == 422, r.text


def test_subject_patterns_match_whole_values_and_nothing_else():
    assert workload_identity.matches("repo:acme/app:ref:refs/heads/main", "repo:acme/app:*")
    assert workload_identity.matches("system:serviceaccount:ci:deployer", "system:serviceaccount:ci:deployer")
    assert not workload_identity.matches("repo:acme/app-evil:ref:refs/heads/main", "repo:acme/app:*")
    assert not workload_identity.matches("xrepo:acme/app:1", "repo:acme/app:*")
    assert not workload_identity.matches("repo:acme.app:x", "repo:acme?app:*")  # no other wildcards
    assert not workload_identity.matches("repo:acmeXapp:x", "repo:acme.app:*")  # a dot is a dot


# ------------------------------------------------------------------------------------------- operator ----
async def test_an_operator_token_reaches_the_operator_api_and_nothing_else(app, client, monkeypatch):
    monkeypatch.setattr(app.state.settings, "operator_emails", ["alice@example.com"])
    r = await client.post("/v1/me/tokens", json={"name": "chargeback", "scopes": ["operator", "workspace.read"]})
    assert r.status_code == 422, r.text
    made = (await client.post("/v1/me/tokens", json={"name": "chargeback", "scopes": ["operator"]})).json()
    h = bearer(made["token"])
    assert (await client.get("/v1/operator/orgs", headers=h)).status_code == 200
    assert (await client.get("/v1/projects", headers=h)).status_code == 403
    assert (await client.put("/v1/org/settings", json={"retention_days": 30}, headers=h)).status_code == 403
    # a token not made for it does not reach it
    plain = (await client.post("/v1/me/tokens", json={"name": "plain"})).json()
    assert (await client.get("/v1/operator/orgs", headers=bearer(plain["token"]))).status_code == 403
    # nor support access, which is a sign-in's
    r = await client.post("/v1/operator/orgs/org_default/support-access", json={"hours": 1, "reason": "x"}, headers=h)
    assert r.status_code == 403
    # taken off the list, the operator's token stops too
    monkeypatch.setattr(app.state.settings, "operator_emails", ["someone@example.com"])
    assert (await client.get("/v1/operator/orgs", headers=h)).status_code == 403
    # and someone who is not an operator cannot make one
    r = await client.put("/v1/org/members", json={"email": "bob@example.com", "role": "admin"})
    assert r.status_code == 200
    assert (await client.get("/v1/me", headers=BOB)).status_code == 200
    r = await client.post("/v1/me/tokens", json={"name": "x", "scopes": ["operator"]}, headers=BOB)
    assert r.status_code == 403


async def test_service_account_rows_are_the_organisations(app, client):
    account = await _account(client)
    async with app.state.db.sessionmaker() as s:
        row = await s.get(ServiceAccount, account["id"])
        assert row is not None and row.org_id == "org_default" and row.user_id == account["id"]


def test_a_scoped_token_acts_as_no_higher_a_role_than_its_scopes_cover():
    """Checks that read the role itself (an admin may override a release gate, use a service connection) see the
    highest built-in role the scopes fully hold, never the account's own when the scopes are narrower."""
    from agentcanvas.security.permissions import builtin, within

    assert within("admin", None) == "admin"  # unscoped: the role
    assert within("admin", builtin("admin")) == "admin"
    assert within("admin", builtin("builder")) == "builder"
    assert within("admin", ["workspace.read", "deployment.publish"]) == "viewer"
    assert within("builder", builtin("admin")) == "builder"  # scopes never raise a role
    assert within("admin", ["operator"]) == "viewer"


async def test_a_narrowed_admin_account_is_no_admin_in_the_routes(client):
    account = await _account(client, role="admin", scopes=["workspace.read", "workflow.edit", "deployment.publish"])
    me = (await client.get("/v1/me", headers=bearer((await _token(client, account))["token"]))).json()
    assert me["role"] != "admin", me
    whole = await _account(client, name="whole", role="admin")
    assert (await client.get("/v1/me", headers=bearer((await _token(client, whole))["token"]))).json()[
        "role"
    ] == "admin"
