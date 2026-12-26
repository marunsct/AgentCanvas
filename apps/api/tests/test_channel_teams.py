"""HELP-5b: a deployment people talk to from Microsoft Teams. Every request is authenticated first (a Bot Framework
JWT: a key from the OpenID metadata, RS256, issuer, audience = the bot's App ID, validity, the key endorsed for Teams,
the serviceUrl claim); a message starts a run whose answer replaces "Working on it…"; the same conversation goes on;
a message sent again starts nothing; Approve and Deny cards decide as the matching member, with the Inbox's checks.
Microsoft is faked with generated keys: no test reaches a Microsoft endpoint."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import time
import zipfile
from typing import Any
from urllib.parse import parse_qsl, unquote

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import select
from test_approvers import _member
from test_channel_slack import chat_ir, settle, threads_of

from agentcanvas.db.models import AuditLog, ChannelBinding, ChannelReply, InterruptTask, Run, Thread
from agentcanvas.services import channels, teams

P = "/v1/projects/prj_default"
APP = "11111111-2222-3333-4444-555555555555"
TENANT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
OTHER_TENANT = "99999999-bbbb-cccc-dddd-eeeeeeeeeeee"
SECRET = "Q~abcDEF123456789.ghiJKL_mno"
SERVICE = "https://smba.trafficmanager.net/emea/"
CONV = "19:general@thread.tacv2;messageid=1700000000100"
BOT = f"28:{APP}"
AAD1, AAD2 = "00000000-0000-0000-0000-0000000000a1", "00000000-0000-0000-0000-0000000000a2"


class Key:
    """A generated signing key, as Microsoft's keys document lists it."""

    def __init__(self, kid: str, endorsements: tuple[str, ...] = ("msteams", "skype")):
        self.kid = kid
        self.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(RSAAlgorithm.to_jwk(self.private.public_key()))
        self.jwk = {**jwk, "kid": kid, "use": "sig", "endorsements": list(endorsements)}

    def sign(self, **claims: Any) -> str:
        now = int(time.time())
        body = {"iss": teams.ISSUER, "aud": APP, "nbf": now - 10, "exp": now + 3600, "serviceurl": SERVICE, **claims}
        body = {k: v for k, v in body.items() if v is not None}
        return jwt.encode(body, self.private, algorithm="RS256", headers={"kid": self.kid})


class FakeMicrosoft:
    """Microsoft as the tests need it: the Bot Framework's OpenID metadata and keys, the login's client-credentials
    token, and the Bot Connector (posting, replacing messages, who a conversation's member is)."""

    def __init__(self) -> None:
        self.keys = [Key("k1")]
        self.calls: list[tuple[str, str, str, Any]] = []  # method, host, path, body
        self.members: dict[str, dict[str, Any]] = {}
        self.fail: dict[str, int] = {}  # "token" | "POST" | "PUT" | "GET" -> HTTP status
        self.token_error: dict[str, Any] = {}
        self.n = 0
        self.issued = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host, path, method = request.url.host, unquote(request.url.raw_path.decode()), request.method
        assert request.url.scheme == "https"
        assert host in ("login.botframework.com", "login.microsoftonline.com", "smba.trafficmanager.net"), host
        body: Any = None
        if request.content:
            raw = request.content.decode()
            body = json.loads(raw) if raw.startswith("{") else dict(parse_qsl(raw))
        self.calls.append((method, host, path, body))
        if host == "login.botframework.com":
            if path.endswith("openidconfiguration"):
                return httpx.Response(200, json={
                    "issuer": teams.ISSUER, "jwks_uri": "https://login.botframework.com/v1/.well-known/keys",
                    "id_token_signing_alg_values_supported": ["RS256"],
                })  # fmt: skip
            return httpx.Response(200, json={"keys": [k.jwk for k in self.keys]})
        if host == "login.microsoftonline.com":
            if "token" in self.fail:
                return httpx.Response(self.fail["token"], json=self.token_error)
            self.issued += 1
            return httpx.Response(200, json={"token_type": "Bearer", "expires_in": 3599,
                                             "access_token": f"bot-token-{self.issued}"})  # fmt: skip
        assert request.headers["authorization"].startswith("Bearer bot-token-")
        if method in self.fail:
            return httpx.Response(self.fail[method], json={"error": {"code": "x"}})
        if method == "POST":
            self.n += 1
            return httpx.Response(201, json={"id": f"bot-{self.n}"})
        if method == "PUT":
            return httpx.Response(200, json={"id": path.rsplit("/", 1)[-1]})
        if method == "GET" and "/members/" in path:
            user = path.rsplit("/", 1)[-1]
            if user not in self.members:
                return httpx.Response(404, json={"error": {"code": "MemberNotFoundInConversation"}})
            return httpx.Response(200, json=self.members[user])
        return httpx.Response(404)

    def of(self, method: str, host: str = "smba.trafficmanager.net") -> list[tuple[str, Any]]:
        return [(path, body) for m, h, path, body in self.calls if m == method and h == host]

    def keys_fetches(self) -> int:
        return len([c for c in self.calls if c[2].endswith("/keys")])

    def clear(self) -> None:
        self.calls.clear()


@pytest.fixture
def ms(monkeypatch):
    fake = FakeMicrosoft()
    transport = httpx.MockTransport(fake)
    monkeypatch.setattr(teams.BotKeys, "transport", transport)
    monkeypatch.setattr(teams.TeamsApi, "transport", transport)
    teams.KEYS.reset()
    teams._TOKENS.clear()
    yield fake
    teams.KEYS.reset()
    teams._TOKENS.clear()


async def publish(api, **kind) -> str:
    wf = (await api.post(f"{P}/workflows", json={"name": "Helpdesk"})).json()
    r = await api.put(f"/v1/workflows/{wf['id']}", json={"ir": chat_ir(wf["id"], **kind)}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    pub = await api.post(f"/v1/workflows/{wf['id']}/publish", json={})
    assert pub.status_code == 200, pub.text
    return pub.json()["deployment"]["id"]


async def connect(api, ms: FakeMicrosoft, **kind) -> tuple[str, str]:
    """A published workflow with its Teams bot set up; returns the deployment and the binding."""
    dep = await publish(api, **kind)
    r = await api.put(f"/v1/deployments/{dep}/channels/teams",
                      json={"app_id": APP, "tenant_id": TENANT, "app_password": SECRET})  # fmt: skip
    assert r.status_code == 200 and r.json()["status"] == "ready", r.text
    ms.clear()
    return dep, r.json()["id"]


def activity(
    text: str = "hello", *, aid: str = "1700000000100", conv: str = CONV, user: str = "29:u1", aad: str = AAD1,
    tenant: str = TENANT, value: dict | None = None, reply_to: str | None = None, kind: str = "channel",
) -> dict[str, Any]:  # fmt: skip
    act: dict[str, Any] = {
        "type": "message", "id": aid, "channelId": "msteams", "serviceUrl": SERVICE,
        "from": {"id": user, "name": "Lee Smith", "aadObjectId": aad},
        "recipient": {"id": BOT, "name": "Helpdesk"},
        "conversation": {"id": conv, "conversationType": kind, "tenantId": tenant},
        "channelData": {"tenant": {"id": tenant}},
        "text": f"<at>Helpdesk</at> {text}" if text else "",
        "entities": [{"type": "mention", "text": "<at>Helpdesk</at>", "mentioned": {"id": BOT, "name": "Helpdesk"}}],
    }  # fmt: skip
    if value is not None:
        act["value"] = value
    if reply_to:
        act["replyToId"] = reply_to
    return act


async def send(api, binding: str, act: dict, token: str | None = None, ms: FakeMicrosoft | None = None):
    if token is None:
        assert ms is not None
        token = ms.keys[0].sign()
    return await api.post(
        f"/v1/channels/teams/{binding}/messages", content=json.dumps(act).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )  # fmt: skip


def forged_hs256(key: Key, claims: dict[str, Any]) -> str:
    """The classic forgery: a token "signed" with HMAC, the RSA public key (as PEM) as the secret."""
    from cryptography.hazmat.primitives import serialization

    def b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    pem = key.private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": key.kid}).encode())
    signing = f"{head}.{b64(json.dumps(claims).encode())}"
    return f"{signing}.{b64(hmac.new(pem, signing.encode(), hashlib.sha256).digest())}"


def card_text(body: Any) -> str:
    """Every text a posted activity's card shows, in one string."""
    card = body["attachments"][0]["content"]
    return " | ".join(b.get("text", "") for b in card["body"] if b.get("type") == "TextBlock")


# ----------------------------------------------------------------------------------------------- set-up ---
async def test_a_builder_sets_up_the_bot_and_its_secret_never_comes_back(app, api_client, ms):
    dep = await publish(api_client)
    path = f"/v1/deployments/{dep}/channels/teams"
    assert (await api_client.get(path)).json()["connected"] is False
    made = (await api_client.put(path, json={})).json()
    assert made["connected"] is True and made["status"] == "new" and not made["secret_set"]
    assert made["messaging_url"].endswith(f"/v1/channels/teams/{made['id']}/messages")
    bad = await api_client.put(path, json={"app_id": "not-a-guid"})
    assert bad.status_code == 422 and "GUID" in bad.text
    ms.fail["token"] = 401
    ms.token_error = {"error": "invalid_client", "error_codes": [7000215]}
    refused = await api_client.put(path, json={"app_id": APP, "tenant_id": TENANT, "app_password": SECRET})
    assert refused.status_code == 422 and "client secret" in refused.text
    del ms.fail["token"]
    r = await api_client.put(path, json={"app_id": APP, "tenant_id": TENANT, "app_password": SECRET})
    out = r.json()
    assert r.status_code == 200 and out["status"] == "ready" and out["secret_set"] and out["app_id"] == APP
    [(token_path, form)] = ms.of("POST", "login.microsoftonline.com")[-1:]
    assert token_path == f"/{TENANT}/oauth2/v2.0/token"  # a single-tenant bot signs in in its own tenant
    assert form == {"grant_type": "client_credentials", "client_id": APP, "client_secret": SECRET,
                    "scope": "https://api.botframework.com/.default"}  # fmt: skip
    again = await api_client.get(path)
    for text in (r.text, again.text):
        assert SECRET not in text
    async with app.state.db.sessionmaker() as s:
        row = await s.get(ChannelBinding, out["id"])
        assert row is not None and row.kind == "teams" and row.secret_enc and SECRET.encode() not in row.secret_enc
        [entry] = (await s.scalars(select(AuditLog).where(AuditLog.action == "put_teams_channel").limit(1))).all()
        assert SECRET not in json.dumps(entry.detail)
    other = await api_client.put(path, json={"tenant_id": OTHER_TENANT})
    assert other.status_code == 422 and "another tenant" in other.text
    # a Slack app and a Teams bot of one deployment are two bindings
    assert (await api_client.get(f"/v1/deployments/{dep}/channels/slack")).json()["connected"] is False

    pkg = await api_client.get(f"{path}/package")
    assert pkg.status_code == 200 and pkg.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(pkg.content)) as z:
        assert sorted(z.namelist()) == ["color.png", "manifest.json", "outline.png"]
        manifest = json.loads(z.read("manifest.json"))
        color, outline = z.read("color.png"), z.read("outline.png")
    assert manifest["id"] == APP and manifest["bots"][0]["botId"] == APP
    assert set(manifest["bots"][0]["scopes"]) == {"personal", "team", "groupChat"}
    assert len(manifest["name"]["short"]) <= 30 and len(manifest["description"]["short"]) <= 80
    assert all(manifest["developer"][k].startswith("http") for k in ("websiteUrl", "privacyUrl", "termsOfUseUrl"))
    for png, size in ((color, 192), (outline, 32)):
        assert png[:8] == b"\x89PNG\r\n\x1a\n" and int.from_bytes(png[16:20]) == size == int.from_bytes(png[20:24])
    assert SECRET.encode() not in pkg.content

    assert (await api_client.delete(path)).status_code == 204
    assert (await api_client.get(path)).json()["connected"] is False
    gone = await send(api_client, out["id"], activity(), ms=ms)
    assert gone.status_code == 401


async def test_every_request_is_authenticated_before_anything_else(app, api_client, ms):
    _, binding = await connect(api_client, ms)
    key = ms.keys[0]
    stranger = Key("k1")  # the same key id, not Microsoft's key
    hs = forged_hs256(key, {"iss": teams.ISSUER, "aud": APP, "exp": int(time.time()) + 600, "serviceurl": SERVICE})
    head = base64.urlsafe_b64encode(b'{"alg":"none","kid":"k1"}').rstrip(b"=").decode()
    claims = json.dumps({"iss": teams.ISSUER, "aud": APP, "exp": int(time.time()) + 600, "serviceurl": SERVICE})
    unsigned = f"{head}.{base64.urlsafe_b64encode(claims.encode()).rstrip(b'=').decode()}."
    refusals = [
        ("", activity()),  # no token
        ("not-a-jwt", activity()),
        (stranger.sign(), activity()),
        (key.sign(aud="another-bot"), activity()),
        (key.sign(aud=None), activity()),
        (key.sign(iss="https://sts.windows.net/x/"), activity()),
        (key.sign(exp=int(time.time()) - 400), activity()),  # expired beyond the five minutes of skew
        (key.sign(nbf=int(time.time()) + 400), activity()),
        (key.sign(serviceurl="https://smba.trafficmanager.net/amer/"), activity()),  # not the activity's
        (key.sign(serviceurl=None), activity()),
        (key.sign(), {**activity(), "channelId": "webchat"}),  # the key is endorsed for msteams only here
        (hs, activity()),  # a key's public half as an HMAC secret
        (unsigned, activity()),
    ]
    answers = [await send(api_client, binding, act, token=tok) for tok, act in refusals]
    unknown = await send(api_client, "chb_nope", activity(), token=key.sign())
    assert [a.status_code for a in [*answers, unknown]] == [401] * (len(refusals) + 1)
    assert len({a.text for a in [*answers, unknown]}) == 1  # an unknown binding is the same 401
    not_endorsed = Key("k2", endorsements=("skype",))
    ms.keys.append(not_endorsed)
    teams.KEYS.reset()
    assert (await send(api_client, binding, activity(), token=not_endorsed.sign())).status_code == 401
    skew = await send(api_client, binding, activity("late", aid="1700000000999"),
                      token=key.sign(exp=int(time.time()) - 60))  # within the five minutes of skew  # fmt: skip
    assert skew.status_code == 200
    connector = [c for c in ms.calls if c[1] == "smba.trafficmanager.net"]
    assert len(connector) <= 2  # only the one accepted message was answered ("Working on it…")


async def test_keys_are_cached_and_fetched_again_when_microsoft_rotates_them(app, api_client, ms):
    _, binding = await connect(api_client, ms)
    for i in range(3):
        r = await send(api_client, binding, activity(f"hi {i}", aid=f"17000001{i}", conv=f"a:{i}", kind="personal"),
                       ms=ms)  # fmt: skip
        assert r.status_code == 200
    assert ms.keys_fetches() == 1  # cached
    rotated = Key("k-new")
    ms.keys = [rotated]  # Microsoft publishes a new key and signs with it, a while after the last fetch
    teams.KEYS.tried -= teams.KEYS_MISS_S
    ok = await send(api_client, binding, activity("rotated", aid="170000020", conv="a:9", kind="personal"),
                    token=rotated.sign())  # fmt: skip
    assert ok.status_code == 200 and ms.keys_fetches() == 2
    for i in range(3):  # tokens naming unknown keys do not make every request fetch the keys
        bad = await send(api_client, binding, activity(), token=Key(f"k-x{i}").sign())
        assert bad.status_code == 401
    assert ms.keys_fetches() == 2


# ---------------------------------------------------------------------------------------- conversations ---
async def test_a_mention_runs_the_deployment_and_the_answer_replaces_working_on_it(app, api_client, ms):
    dep, binding = await connect(api_client, ms)
    act = activity("where is my [order](https://evil.example/x)?")
    r = await send(api_client, binding, act, ms=ms)
    assert r.status_code == 200
    await settle(app)
    [(post_path, working)] = ms.of("POST")
    assert post_path == f"/emea/v3/conversations/{CONV}/activities"  # in the channel's thread
    assert card_text(working) == channels.WORKING
    [(put_path, done)] = ms.of("PUT")
    assert put_path == f"/emea/v3/conversations/{CONV}/activities/bot-1"  # "Working on it…" replaced
    shown = card_text(done)
    assert "You asked: where is my order (https://evil.example/x)?" in shown  # never a link under other words
    assert "AI" in done["attachments"][0]["content"]["body"][-1]["text"]  # the first reply says so
    [ct] = await threads_of(app, binding)
    assert (ct.channel, ct.started_by, ct.external_key) == (CONV, "29:u1", f"{TENANT}:{CONV}")
    async with app.state.db.sessionmaker() as s:
        thread = await s.get(Thread, ct.thread_id)
        [run] = (await s.scalars(select(Run).where(Run.thread_id == ct.thread_id))).all()
        row = await s.get(ChannelBinding, binding)
    assert thread is not None and thread.end_user == f"teams:{dep}:{TENANT}:{AAD1}"
    assert (run.labels or {})["channel"] == "teams" and run.status == "success"
    assert row is not None and row.config["service_url"] == SERVICE
    listed = (await api_client.get("/v1/threads")).json()["items"]
    assert next(t for t in listed if t["id"] == ct.thread_id)["source"] == "teams"


async def test_the_same_conversation_goes_on_and_repeats_or_strangers_start_nothing(app, api_client, ms):
    dep, binding = await connect(api_client, ms)
    await send(api_client, binding, activity("first"), ms=ms)
    await settle(app)
    again = await send(api_client, binding, activity("first"), ms=ms)  # the same activity sent again
    assert again.status_code == 200
    ms.clear()
    await send(api_client, binding, activity("second", aid="1700000000200"), ms=ms)
    await settle(app)
    [(_, done)] = ms.of("PUT")
    assert "You asked: second" in card_text(done) and "AI" not in card_text(done)  # the notice only once
    for act in (
        activity("hi", aid="1", tenant=OTHER_TENANT),  # another tenant's
        activity("hi", aid="2", user=BOT),  # the bot itself
        {**activity("hi", aid="3"), "from": {"id": "28:other", "role": "bot"}},
        {**activity("hi", aid="4"), "type": "conversationUpdate"},
        activity("", aid="5"),  # nothing to say
    ):
        assert (await send(api_client, binding, act, ms=ms)).status_code == 200
    await settle(app)
    [ct] = await threads_of(app, binding)
    async with app.state.db.sessionmaker() as s:
        q = select(Run).join(Thread, Thread.id == Run.thread_id).where(Thread.deployment_id == dep)
        assert len((await s.scalars(q)).all()) == 2
    assert ct.channel == CONV
    await send(api_client, binding, activity("elsewhere", aid="6", conv="a:personal-chat", kind="personal"), ms=ms)
    await settle(app)
    assert len(await threads_of(app, binding)) == 2  # a personal chat is a conversation of its own


async def test_a_signed_activity_naming_a_stranger_service_url_gets_no_token(app, api_client, ms):
    _, binding = await connect(api_client, ms)
    evil = "https://attacker.example/"
    act = {**activity(), "serviceUrl": evil}
    r = await send(api_client, binding, act, token=ms.keys[0].sign(serviceurl=evil))
    assert r.status_code == 200
    await settle(app)
    assert [c for c in ms.calls if c[1] != "login.botframework.com"] == []
    assert not teams.service_ok("https://smba.trafficmanager.net.attacker.example/")
    assert not teams.service_ok("http://smba.trafficmanager.net/emea/")
    assert teams.service_ok("https://smba.trafficmanager.net/amer/")


async def test_a_question_the_run_asks_is_answered_in_the_conversation(app, api_client, ms):
    _, binding = await connect(api_client, ms, ask=True)
    await send(api_client, binding, activity("printer broken"), ms=ms)
    await settle(app)
    [(_, asked)] = ms.of("PUT")
    assert "Which team are you in?" in card_text(asked)
    ms.clear()
    await send(api_client, binding, activity("Finance", aid="1700000000200"), ms=ms)
    await settle(app)
    [(_, done)] = ms.of("PUT")
    assert "Team Finance: printer broken" in card_text(done)


# ------------------------------------------------------------------------------------------- approvals ---
async def _waiting(app, api_client, ms) -> tuple[str, str, str]:
    """A Teams conversation whose run waits for an approval; returns the binding, the item and its thread."""
    _, binding = await connect(api_client, ms, approval=True)
    await send(api_client, binding, activity("refund order 7"), ms=ms)
    await settle(app)
    [(_, asked)] = ms.of("PUT")
    card = asked["attachments"][0]["content"]
    [buttons] = [b for b in card["body"] if b["type"] == "ActionSet"]
    assert [a["type"] for a in buttons["actions"]] == ["Action.Submit", "Action.Submit"]
    assert [a["data"]["decision"] for a in buttons["actions"]] == ["approve", "deny"]
    iid = buttons["actions"][0]["data"]["interrupt"]
    assert "You asked: refund order 7" in json.dumps(card)
    [ct] = await threads_of(app, binding)
    ms.clear()
    return binding, iid, ct.thread_id


def press(iid: str, decision: str, user: str, aad: str, aid: str) -> dict[str, Any]:
    return activity("", aid=aid, user=user, aad=aad, reply_to="bot-1",
                    value={"agentcanvas": "decide", "decision": decision, "interrupt": iid})  # fmt: skip


async def _item(app, iid: str) -> InterruptTask:
    async with app.state.db.sessionmaker() as s:
        row = await s.get(InterruptTask, iid)
        assert row is not None
        return row


async def test_a_reviewer_approves_with_the_cards_button(app, api_client, ms):
    binding, iid, thread_id = await _waiting(app, api_client, ms)
    await _member(app, "usr_lee", "Lee@Example.com", "reviewer")
    ms.members["29:u2"] = {"id": "29:u2", "aadObjectId": AAD2, "email": "lee@example.com", "tenantId": TENANT,
                           "userRole": "user"}  # fmt: skip
    r = await send(api_client, binding, press(iid, "approve", "29:u2", AAD2, "p1"), ms=ms)
    assert r.status_code == 200, r.text
    assert ms.of("GET")[0][0] == f"/emea/v3/conversations/{CONV}/members/29:u2"
    await settle(app)
    item = await _item(app, iid)
    assert item.status == "decided" and item.decided_by == "usr_lee"
    updates = ms.of("PUT")
    decided = next(body for path, body in updates if path.endswith("/activities/bot-1"))
    assert "Approved by Lee Smith." in card_text(decided)
    assert "ActionSet" not in json.dumps(decided)  # its buttons gone
    [(_, answer)] = ms.of("POST")  # what the run said after the approval, in the conversation
    assert "You asked: refund order 7" in card_text(answer)
    async with app.state.db.sessionmaker() as s:
        [entry] = (await s.scalars(select(AuditLog).where(AuditLog.action == "teams_messages"))).all()
        runs = (await s.scalars(select(Run).where(Run.thread_id == thread_id))).all()
    assert (entry.actor_id, entry.target) == ("usr_lee", f"interrupt_id={iid}")
    assert entry.detail["via"] == "teams" and entry.detail["action"] == "approve"
    assert sorted(r.status for r in runs) == ["interrupted", "success"]
    ms.clear()
    await send(api_client, binding, press(iid, "deny", "29:u2", AAD2, "p2"), ms=ms)  # decided once
    await settle(app)
    assert "already decided" in card_text(ms.of("POST")[-1][1])


async def test_only_members_who_may_decide_can_press_the_buttons(app, api_client, ms):
    binding, iid, _ = await _waiting(app, api_client, ms)
    await _member(app, "usr_vic", "vic@example.com", "viewer")
    await _member(app, "usr_ext", "ext@example.com", "reviewer")
    base = {"tenantId": TENANT, "userRole": "user"}
    ms.members |= {
        "29:u3": {**base, "aadObjectId": "a3", "email": "stranger@elsewhere.example"},
        "29:u4": {**base, "aadObjectId": "a4", "email": "vic@example.com"},
        "29:u5": {**base, "aadObjectId": "a5", "email": "ext@example.com", "userRole": "guest"},
        "29:u6": {**base, "aadObjectId": "a6", "email": "ext@example.com", "tenantId": OTHER_TENANT},
        "29:u7": {**base, "aadObjectId": "someone-else", "email": "ext@example.com"},
    }
    for user, aad, said in (
        ("29:u3", "a3", "not a member"), ("29:u4", "a4", "reviewer or above"), ("29:u5", "a5", "not a member"),
        ("29:u6", "a6", "not a member"), ("29:u7", "a7", "not a member"), ("29:u9", "a9", "could not say who you are"),
    ):  # fmt: skip
        ms.clear()
        r = await send(api_client, binding, press(iid, "approve", user, aad, f"p-{user}"), ms=ms)
        assert r.status_code == 200
        await settle(app)
        [(_, told)] = ms.of("POST")
        assert said in card_text(told), (user, card_text(told))
        assert ms.of("PUT") == []
    assert (await _item(app, iid)).status == "pending"
    async with app.state.db.sessionmaker() as s:
        assert (await s.scalars(select(AuditLog).where(AuditLog.action == "teams_messages"))).all() == []


async def test_approvals_can_be_kept_to_the_inbox_and_the_answer_still_comes_in_teams(app, api_client, ms):
    binding, iid, _ = await _waiting(app, api_client, ms)
    async with app.state.db.sessionmaker() as s:
        row = await s.get(ChannelBinding, binding)
        assert row is not None
        dep_id = row.deployment_id
    r = await api_client.put(f"/v1/deployments/{dep_id}/channels/teams", json={"approvals": False})
    assert r.json()["approvals"] is False
    await send(api_client, binding, press(iid, "approve", "29:u2", AAD2, "p1"), ms=ms)
    await settle(app)
    assert "AgentCanvas Inbox" in card_text(ms.of("POST")[-1][1])
    assert ms.of("GET") == []  # not even asked who they are
    ms.clear()
    decided = await api_client.post(f"/v1/inbox/{iid}/decision", json={"value": {"approved": True}})
    assert decided.status_code in (200, 202), decided.text
    await settle(app)
    [(path, answer)] = ms.of("POST")
    assert path == f"/emea/v3/conversations/{CONV}/activities" and "You asked: refund order 7" in card_text(answer)


# ----------------------------------------------------------------------------------------------- outbox ---
async def test_a_message_with_a_file_is_answered_and_says_the_file_is_not_read(app, api_client, ms):
    _, binding = await connect(api_client, ms)
    html = {"contentType": "text/html", "content": "<p>please check this</p>"}  # Teams' copy of the message
    file = {"contentType": teams.FILE, "name": "invoice.pdf", "content": {"downloadUrl": "https://x.example/1"}}
    act = activity("please check this", kind="personal") | {"attachments": [html, file]}
    await send(api_client, binding, act, ms=ms)
    await settle(app)
    assert [card_text(body) for _, body in ms.of("POST")] == [channels.FILES_LEFT, channels.WORKING]
    assert "You asked: please check this" in card_text(ms.of("PUT")[-1][1])
    picture = activity("", aid="1700000000300", kind="personal") | {"attachments": [{"contentType": "image/*"}]}
    await send(api_client, binding, picture, ms=ms)
    await settle(app)
    assert card_text(ms.of("POST")[-1][1]) == channels.FILES_ONLY
    n = len(ms.of("POST"))
    plain = activity("no file", aid="1700000000400", kind="personal") | {"attachments": [html]}
    await send(api_client, binding, plain, ms=ms)
    await settle(app)
    assert [card_text(body) for _, body in ms.of("POST")[n:]] == [channels.WORKING]


async def test_replies_are_tried_again_and_a_deleted_working_message_is_posted_anew(app, api_client, ms):
    _, binding = await connect(api_client, ms)
    ms.fail["PUT"] = 503
    await send(api_client, binding, activity("hi"), ms=ms)
    await settle(app)
    async with app.state.db.sessionmaker() as s:
        [row] = (await s.scalars(select(ChannelReply))).all()
        assert row.status == "pending" and row.attempts == 1 and row.last_status == 503
        assert b"You asked" not in row.message  # kept encrypted
        row.next_at = row.created_at
        await s.commit()
    ms.fail["PUT"] = 404  # someone deleted "Working on it…"
    await app.state.slack_replies.tick()
    async with app.state.db.sessionmaker() as s:
        [row] = (await s.scalars(select(ChannelReply))).all()
    assert row.status == "delivered"
    assert "You asked: hi" in card_text(ms.of("POST")[-1][1])


async def test_a_revoked_secret_is_not_tried_again_and_the_builder_is_told(app, api_client, ms):
    dep, binding = await connect(api_client, ms)
    teams._TOKENS.clear()
    ms.fail["token"] = 401
    ms.token_error = {"error": "invalid_client"}
    await send(api_client, binding, activity("hi"), ms=ms)
    await settle(app)
    async with app.state.db.sessionmaker() as s:
        [row] = (await s.scalars(select(ChannelReply))).all()
    assert row.status == "failed" and "client secret" in (row.last_error or "")
    out = (await api_client.get(f"/v1/deployments/{dep}/channels/teams")).json()
    assert out["status"] == "error" and "client secret" in out["last_error"]
    ms.fail.pop("token")  # Microsoft takes it again (the client secret was made valid there)
    await send(api_client, binding, activity("hi", aid="1700000000200"), ms=ms)
    await settle(app)
    out = (await api_client.get(f"/v1/deployments/{dep}/channels/teams")).json()
    assert (out["status"], out["last_error"]) == ("ready", None)


async def test_a_switched_off_bot_answers_nothing(app, api_client, ms):
    dep, binding = await connect(api_client, ms)
    await api_client.put(f"/v1/deployments/{dep}/channels/teams", json={"enabled": False})
    assert (await send(api_client, binding, activity("hi"), ms=ms)).status_code == 200
    await settle(app)
    assert [c for c in ms.calls if c[1] == "smba.trafficmanager.net"] == [] and await threads_of(app, binding) == []


# ------------------------------------------------------------------------------------------------ units ---
def test_a_persons_message_is_read_as_plain_text():
    entities = [
        {"type": "mention", "text": "<at>Helpdesk</at>", "mentioned": {"id": BOT}},
        {"type": "mention", "text": "<at>Lee</at>", "mentioned": {"id": "29:u2", "name": "Lee"}},
    ]
    said = teams.plain("<at>Helpdesk</at> ask <at>Lee</at> about &lt;b&gt; &amp; more", entities, BOT)
    assert said == "ask @Lee about <b> & more"
    assert teams.plain("<p>hi <b>there</b></p>", [], BOT, "xml") == "hi there"
    assert len(teams.plain("x" * 20_000, [], BOT)) == teams.MAX_IN


def test_run_text_shows_no_link_under_other_words_and_no_picture():
    assert teams.safe("see [your bank](https://evil.example) ![x](https://track.example/p.png)") == (
        "see your bank (https://evil.example) x (https://track.example/p.png)"
    )
    assert teams.safe("[https://a.example](https://a.example)") == "https://a.example"
