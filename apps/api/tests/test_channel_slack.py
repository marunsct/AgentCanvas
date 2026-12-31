"""HELP-5a: a deployment people talk to from Slack. Every call Slack makes is checked against the app's signing secret
first; a mention starts a run whose answer replaces "Working on it…" in the thread; a reply in the thread goes on
with the same conversation; Slack's retries start nothing; Approve and Deny decide as the matching member, with the
Inbox's checks, and anyone else is told privately. Slack is faked: no test reaches slack.com."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import itertools
import json
import time
from typing import Any
from urllib.parse import parse_qsl, urlencode

import httpx
import pytest
from sqlalchemy import select
from test_approvers import _member

from agentcanvas.db.models import (
    AuditLog,
    ChannelBinding,
    ChannelReply,
    ChannelThread,
    InterruptTask,
    Run,
    Thread,
)
from agentcanvas.services import channels

P = "/v1/projects/prj_default"
TOKEN = "xoxb-1111-2222-abcdefghijklmnop"
SIGNING = "8f742231b10e8888abcd99yyyzzz85a5"


class FakeSlack:
    """Slack's Web API as the tests need it: who a token is, posting and replacing messages, who a person is."""

    def __init__(self, emails: dict[str, str] | None = None, teams: dict[str, str] | None = None):
        self.calls: list[tuple[str, dict[str, str], str | None]] = []
        self.emails = emails or {}
        self.teams = teams or {}
        self.fail: dict[str, str] = {}
        self.n = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "slack.com" and request.url.scheme == "https"  # nowhere else, ever
        method = request.url.path.rsplit("/", 1)[-1]
        form = dict(parse_qsl(request.content.decode()))
        self.calls.append((method, form, request.headers.get("authorization")))
        if method in self.fail:
            return httpx.Response(200, json={"ok": False, "error": self.fail[method]})
        if method == "auth.test":
            return httpx.Response(200, json={"ok": True, "team_id": "T1", "team": "Acme", "user_id": "UBOT"})
        if method in ("chat.postMessage", "chat.update"):
            self.n += 1
            return httpx.Response(200, json={"ok": True, "ts": form.get("ts") or f"1700000100.{self.n:06d}"})
        if method == "chat.postEphemeral":
            return httpx.Response(200, json={"ok": True, "message_ts": "1700000200.000001"})
        if method == "users.info":
            user = form["user"]
            if user not in self.emails:
                return httpx.Response(200, json={"ok": False, "error": "user_not_found"})
            profile = {"email": self.emails[user]}
            return httpx.Response(
                200, json={"ok": True, "user": {"id": user, "team_id": self.teams.get(user, "T1"), "profile": profile}}
            )
        return httpx.Response(200, json={"ok": False, "error": "unknown_method"})

    def of(self, method: str) -> list[dict[str, str]]:
        return [form for m, form, _ in self.calls if m == method]

    def clear(self) -> None:
        self.calls.clear()


@pytest.fixture
def slack(monkeypatch):
    fake = FakeSlack()
    monkeypatch.setattr(channels.SlackApi, "transport", httpx.MockTransport(fake))
    return fake


def chat_ir(
    wf_id: str, *, approval: bool = False, ask: bool = False, answer: str | None = None, approvers: dict | None = None
) -> dict:
    said = answer or "You asked: {{ state.question }}"
    nodes: list[dict[str, Any]] = [
        {"id": "n_a", "type": "core.set", "name": "answer", "config": {"values": {"answer": said}}}
    ]
    channels_ = [{"name": "question", "type": {"type": "string"}}, {"name": "answer", "type": {"type": "string"}}]
    if ask:
        nodes.insert(0, {"id": "n_ask", "type": "core.human_input", "name": "ask",
                         "config": {"prompt": "Which team are you in?", "output": "team"}})  # fmt: skip
        channels_.append({"name": "team", "type": {"type": "string"}})
        nodes[1]["config"]["values"]["answer"] = "Team {{ state.team }}: {{ state.question }}"
    if approval:
        nodes.append({"id": "n_ok", "type": "core.approval", "name": "check",
                      "config": {"show": "answer", "output": "decision",
                                 **({"approvers": approvers} if approvers else {})}})  # fmt: skip
        channels_.append({"name": "decision"})
    order = ["START", *(n["id"] for n in nodes), "END"]
    edges = [
        {"id": f"e{i}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}
        for i, (a, b) in enumerate(itertools.pairwise(order))
    ]
    return {"id": wf_id, "name": "Helpdesk", "state": {"channels": channels_}, "nodes": nodes, "edges": edges}


async def publish(api, **kind) -> str:
    wf = (await api.post(f"{P}/workflows", json={"name": "Helpdesk"})).json()
    r = await api.put(f"/v1/workflows/{wf['id']}", json={"ir": chat_ir(wf["id"], **kind)}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    pub = await api.post(f"/v1/workflows/{wf['id']}/publish", json={})
    assert pub.status_code == 200, pub.text
    return pub.json()["deployment"]["id"]


async def connect(api, slack: FakeSlack, **kind) -> tuple[str, str]:
    """A published workflow with its Slack app set up; returns the deployment and the binding."""
    dep = await publish(api, **kind)
    made = await api.put(f"/v1/deployments/{dep}/channels/slack", json={})
    assert made.status_code == 200, made.text
    r = await api.put(f"/v1/deployments/{dep}/channels/slack", json={"bot_token": TOKEN, "signing_secret": SIGNING})
    assert r.status_code == 200 and r.json()["status"] == "ready", r.text
    slack.clear()
    return dep, r.json()["id"]


def signed(body: bytes, secret: str = SIGNING, at: float | None = None, kind: str = "application/json") -> dict:
    ts = str(int(at if at is not None else time.time()))
    mac = hmac.new(secret.encode(), f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()
    return {"X-Slack-Signature": f"v0={mac}", "X-Slack-Request-Timestamp": ts, "Content-Type": kind}


def mention(text: str, ts: str, thread_ts: str | None = None, user: str = "U1", event_id: str | None = None) -> dict:
    ev = {"type": "app_mention", "user": user, "text": f"<@UBOT> {text}", "ts": ts, "channel": "C1", "team": "T1"}
    if thread_ts:
        ev["thread_ts"] = thread_ts
    return {"type": "event_callback", "team_id": "T1", "event_id": event_id or f"Ev{ts}", "event": ev}


async def send(api, binding: str, payload: dict, **headers: str) -> httpx.Response:
    body = json.dumps(payload).encode()
    return await api.post(f"/v1/channels/slack/{binding}/events", content=body, headers={**signed(body), **headers})


async def press(api, binding: str, action: str, interrupt_id: str, user: str, ts: str = "1700000100.000002"):
    payload = {
        "type": "block_actions", "user": {"id": user, "team_id": "T1"}, "team": {"id": "T1"},
        "channel": {"id": "C1"}, "container": {"channel_id": "C1", "message_ts": ts},
        "message": {"ts": ts, "thread_ts": "1700000000.000100", "blocks": [
            {"type": "section", "block_id": "q", "text": {"type": "mrkdwn", "text": "Do you approve?"}},
            {"type": "actions", "block_id": f"decide:{interrupt_id}", "elements": []},
        ]},
        "actions": [{"action_id": action, "value": interrupt_id, "type": "button"}],
    }  # fmt: skip
    body = urlencode({"payload": json.dumps(payload)}).encode()
    return await api.post(
        f"/v1/channels/slack/{binding}/interactions", content=body,
        headers=signed(body, kind="application/x-www-form-urlencoded"),
    )  # fmt: skip


async def settle(app) -> None:
    """Every run done (its finish hooks too), then the replies posted."""
    for _ in range(200):
        busy = [h for h in app.state.runner.handles.values() if not h.done.is_set()]
        if not busy:
            break
        await asyncio.wait([asyncio.ensure_future(h.done.wait()) for h in busy], timeout=10)
    await app.state.slack_replies.tick()


async def threads_of(app, binding: str) -> list[ChannelThread]:
    async with app.state.db.sessionmaker() as s:
        return list(await s.scalars(select(ChannelThread).where(ChannelThread.binding_id == binding)))


# ----------------------------------------------------------------------------------------------- set-up ---
async def test_a_builder_sets_up_the_slack_app_and_its_secrets_never_come_back(app, api_client, slack):
    dep = await publish(api_client)
    off = (await api_client.get(f"/v1/deployments/{dep}/channels/slack")).json()
    assert off["connected"] is False and off["manifest"] is None
    made = (await api_client.put(f"/v1/deployments/{dep}/channels/slack", json={})).json()
    assert made["connected"] is True and made["status"] == "new" and not made["token_set"]
    events = made["events_url"]
    assert events.endswith(f"/v1/channels/slack/{made['id']}/events") and made["interactions_url"].endswith(
        "/interactions"
    )
    manifest = made["manifest"]
    assert manifest["settings"]["event_subscriptions"] == {"request_url": events, "bot_events": channels.EVENTS}
    assert manifest["settings"]["interactivity"]["request_url"] == made["interactions_url"]
    assert set(manifest["oauth_config"]["scopes"]["bot"]) >= {"chat:write", "app_mentions:read", "users:read.email"}

    bad = await api_client.put(f"/v1/deployments/{dep}/channels/slack", json={"bot_token": "xoxp-user-token-123"})
    assert bad.status_code == 422 and "xoxb-" in bad.text
    slack.fail["auth.test"] = "invalid_auth"
    refused = await api_client.put(f"/v1/deployments/{dep}/channels/slack", json={"bot_token": TOKEN})
    assert refused.status_code == 422 and "copy it again" in refused.text
    del slack.fail["auth.test"]
    both = {"bot_token": TOKEN, "signing_secret": SIGNING}
    r = await api_client.put(f"/v1/deployments/{dep}/channels/slack", json=both)
    out = r.json()
    assert out["status"] == "ready" and out["team_id"] == "T1" and out["team_name"] == "Acme"
    assert out["bot_user_id"] == "UBOT" and out["token_set"] and out["secret_set"]
    assert slack.calls[-1][0] == "auth.test" and slack.calls[-1][2] == f"Bearer {TOKEN}"
    again = await api_client.get(f"/v1/deployments/{dep}/channels/slack")
    for text in (r.text, again.text):
        assert TOKEN not in text and SIGNING not in text
    async with app.state.db.sessionmaker() as s:
        row = await s.get(ChannelBinding, out["id"])
        assert row is not None and row.secret_enc and TOKEN.encode() not in row.secret_enc
        assert SIGNING.encode() not in row.secret_enc and TOKEN not in json.dumps(row.config)
        [entry] = (await s.scalars(select(AuditLog).where(AuditLog.action == "put_slack_channel").limit(1))).all()
        assert TOKEN not in json.dumps(entry.detail)
    assert (await api_client.delete(f"/v1/deployments/{dep}/channels/slack")).status_code == 204
    assert (await api_client.get(f"/v1/deployments/{dep}/channels/slack")).json()["connected"] is False
    gone = await send(api_client, out["id"], mention("hi", "1700000000.000001"))
    assert gone.status_code == 401


async def test_every_call_slack_makes_is_checked_before_anything_else(app, api_client, slack):
    _, binding = await connect(api_client, slack)
    body = json.dumps({"type": "url_verification", "challenge": "c-123"}).encode()
    url = f"/v1/channels/slack/{binding}/events"
    ok = await api_client.post(url, content=body, headers=signed(body))
    assert ok.status_code == 200 and ok.json() == {"challenge": "c-123"}
    refusals = [
        {"Content-Type": "application/json"},  # unsigned
        signed(body, secret="another-apps-signing-secret-000"),
        signed(body, at=time.time() - 301),  # more than five minutes old
        signed(body, at=time.time() + 400),
        {**signed(body), "X-Slack-Signature": "v1=" + signed(body)["X-Slack-Signature"][3:]},
    ]
    answers = [await api_client.post(url, content=body, headers=h) for h in refusals]
    unknown = await api_client.post("/v1/channels/slack/chb_nope/events", content=body, headers=signed(body))
    assert {a.status_code for a in [*answers, unknown]} == {401}
    assert len({a.text for a in [*answers, unknown]}) == 1  # an unknown binding is the same 401
    tampered = await api_client.post(url, content=body + b" ", headers=signed(body))
    assert tampered.status_code == 401
    press_unsigned = await api_client.post(
        f"/v1/channels/slack/{binding}/interactions", content=b"payload=%7B%7D",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )  # fmt: skip
    assert press_unsigned.status_code == 401
    assert slack.calls == []  # nothing was asked of Slack, nothing ran


# ---------------------------------------------------------------------------------------- conversations ---
async def test_a_mention_runs_the_deployment_and_the_answer_replaces_working_on_it(app, api_client, slack):
    dep, binding = await connect(api_client, slack)
    r = await send(api_client, binding, mention("where is my <https://shop.example/o/1|order>?", "1700000000.000100"))
    assert r.status_code == 200 and r.json() == {"ok": True}
    [working] = slack.of("chat.postMessage")
    assert working["text"] == channels.WORKING and working["thread_ts"] == "1700000000.000100"
    assert working["channel"] == "C1"
    await settle(app)
    [done] = slack.of("chat.update")
    assert done["ts"] == "1700000100.000001"  # the "Working on it…" message, replaced
    assert done["text"] == "You asked: where is my order (https://shop.example/o/1)?"
    blocks = json.loads(done["blocks"])
    assert blocks[-1]["type"] == "context" and "AI" in blocks[-1]["elements"][0]["text"]  # the first reply says so
    [ct] = await threads_of(app, binding)
    assert (ct.channel, ct.thread_ts, ct.started_by) == ("C1", "1700000000.000100", "U1")
    async with app.state.db.sessionmaker() as s:
        thread = await s.get(Thread, ct.thread_id)
        [run] = (await s.scalars(select(Run).where(Run.thread_id == ct.thread_id))).all()
    assert thread is not None and thread.deployment_id == dep and thread.end_user == f"slack:{dep}:T1:U1"
    assert (run.labels or {})["channel"] == "slack" and run.status == "success"
    listed = (await api_client.get("/v1/threads")).json()["items"]
    assert next(t for t in listed if t["id"] == ct.thread_id)["source"] == "slack"
    assert all(auth == f"Bearer {TOKEN}" for _, _, auth in slack.calls)


async def test_a_reply_in_the_thread_goes_on_with_the_same_conversation(app, api_client, slack):
    _, binding = await connect(api_client, slack)
    await send(api_client, binding, mention("first", "1700000000.000100"))
    await settle(app)
    slack.clear()
    await send(api_client, binding, mention("second", "1700000000.000200", thread_ts="1700000000.000100"))
    await settle(app)
    [ct] = await threads_of(app, binding)
    async with app.state.db.sessionmaker() as s:
        runs = (await s.scalars(select(Run).where(Run.thread_id == ct.thread_id))).all()
    assert len(runs) == 2
    [done] = slack.of("chat.update")
    assert done["text"] == "You asked: second"
    assert "context" not in [b["type"] for b in json.loads(done["blocks"])]  # the AI notice only once a thread
    await send(api_client, binding, mention("elsewhere", "1700000000.000300"))  # a new message: a new conversation
    await settle(app)
    assert len(await threads_of(app, binding)) == 2


async def test_slacks_retries_and_the_bots_own_messages_start_nothing(app, api_client, slack):
    dep, binding = await connect(api_client, slack)
    event = mention("hello", "1700000000.000100", event_id="Ev1")
    assert (await send(api_client, binding, event)).json() == {"ok": True}
    again = await send(api_client, binding, event, **{"X-Slack-Retry-Num": "1", "X-Slack-Retry-Reason": "http_timeout"})
    assert again.status_code == 200 and again.json()["duplicate"] is True
    own = mention("hi", "1700000000.000200", user="UBOT")
    other_bot = mention("hi", "1700000000.000300")
    other_bot["event"]["bot_id"] = "B9"
    edited = mention("hi", "1700000000.000400")
    edited["event"]["subtype"] = "message_changed"
    channel_chatter = {**mention("hi", "1700000000.000500"), "event": {**mention("hi", "x")["event"], "type": "message",
                       "channel_type": "channel", "ts": "1700000000.000500"}}  # fmt: skip
    other_team = {**mention("hi", "1700000000.000600"), "team_id": "T9"}
    for ev in (own, other_bot, edited, channel_chatter, other_team):
        assert (await send(api_client, binding, ev)).json() == {"ok": True}
    await settle(app)
    assert len(await threads_of(app, binding)) == 1
    async with app.state.db.sessionmaker() as s:
        q = select(Run).join(Thread, Thread.id == Run.thread_id).where(Thread.deployment_id == dep)
        runs = (await s.scalars(q)).all()
    assert len(runs) == 1
    assert len(slack.of("chat.postMessage")) == 1  # one "Working on it…", for the one message


async def test_a_direct_message_is_answered_too(app, api_client, slack):
    _, binding = await connect(api_client, slack)
    dm = {"type": "event_callback", "team_id": "T1", "event_id": "EvDM", "event": {
        "type": "message", "channel_type": "im", "user": "U1", "text": "hello", "ts": "1700000000.000700",
        "channel": "D1"}}  # fmt: skip
    await send(api_client, binding, dm)
    await settle(app)
    [done] = slack.of("chat.update")
    assert done["channel"] == "D1" and done["text"] == "You asked: hello"


async def test_run_text_cannot_mention_everyone_or_disguise_a_link(app, api_client, slack):
    _, binding = await connect(api_client, slack, answer="<!channel> & <https://evil.example|your bank>")
    await send(api_client, binding, mention("hi", "1700000000.000100"))
    await settle(app)
    [done] = slack.of("chat.update")
    assert done["text"] == "&lt;!channel&gt; &amp; &lt;https://evil.example|your bank&gt;"


async def test_a_question_the_run_asks_is_answered_in_the_thread(app, api_client, slack):
    _, binding = await connect(api_client, slack, ask=True)
    await send(api_client, binding, mention("printer broken", "1700000000.000100"))
    await settle(app)
    [asked] = slack.of("chat.update")
    assert "Which team are you in?" in asked["text"] and channels.ASKS in asked["blocks"]
    slack.clear()
    await send(api_client, binding, mention("Finance", "1700000000.000200", thread_ts="1700000000.000100"))
    await settle(app)
    [done] = slack.of("chat.update")
    assert done["text"] == "Team Finance: printer broken"


# ------------------------------------------------------------------------------------------- approvals ---
async def _waiting(app, api_client, slack) -> tuple[str, str, str]:
    """A Slack conversation whose run waits for an approval; returns the binding, the item and its thread."""
    _, binding = await connect(api_client, slack, approval=True)
    await send(api_client, binding, mention("refund order 7", "1700000000.000100"))
    await settle(app)
    [asked] = slack.of("chat.update")
    blocks = json.loads(asked["blocks"])
    [buttons] = [b for b in blocks if b["type"] == "actions"]
    assert [e["action_id"] for e in buttons["elements"]] == ["approve", "deny"]
    iid = buttons["elements"][0]["value"]
    assert "You asked: refund order 7" in json.dumps(blocks)  # what is to be approved is shown
    [ct] = await threads_of(app, binding)
    slack.clear()
    return binding, iid, ct.thread_id


async def _item(app, iid: str) -> InterruptTask:
    async with app.state.db.sessionmaker() as s:
        row = await s.get(InterruptTask, iid)
        assert row is not None
        return row


async def test_a_reviewer_approves_with_the_slack_button(app, api_client, slack):
    binding, iid, thread_id = await _waiting(app, api_client, slack)
    await _member(app, "usr_lee", "Lee@Example.com", "reviewer")
    slack.emails["U2"] = "lee@example.com"
    r = await press(api_client, binding, "approve", iid, "U2")
    assert r.status_code == 200, r.text
    assert slack.of("users.info")[0]["user"] == "U2"
    [update] = slack.of("chat.update")  # the approval message: decided, its buttons gone
    assert update["ts"] == "1700000100.000002" and update["text"] == "Approved by <@U2>."
    assert "actions" not in [b["type"] for b in json.loads(update["blocks"])]
    await settle(app)
    item = await _item(app, iid)
    assert item.status == "decided" and item.decided_by == "usr_lee"
    [answer] = slack.of("chat.postMessage")  # what the run said after the approval, in the thread
    assert answer["thread_ts"] == "1700000000.000100" and answer["text"] == "You asked: refund order 7"
    async with app.state.db.sessionmaker() as s:
        [entry] = (await s.scalars(select(AuditLog).where(AuditLog.action == "slack_interaction"))).all()
        runs = (await s.scalars(select(Run).where(Run.thread_id == thread_id))).all()
    assert (entry.actor_id, entry.target) == ("usr_lee", f"interrupt_id={iid}")
    assert entry.detail["via"] == "slack" and entry.detail["action"] == "approve"
    assert sorted(r.status for r in runs) == ["interrupted", "success"]
    twice = await press(api_client, binding, "deny", iid, "U2")  # decided once
    assert twice.status_code == 200
    assert "already decided" in slack.of("chat.postEphemeral")[-1]["text"]


async def test_only_members_who_may_decide_can_press_the_buttons(app, api_client, slack):
    binding, iid, _ = await _waiting(app, api_client, slack)
    await _member(app, "usr_vic", "vic@example.com", "viewer")
    await _member(app, "usr_ext", "ext@example.com", "reviewer")
    invited = await api_client.put("/v1/org/members", json={"email": "ina@example.com", "role": "admin"})
    assert invited.status_code == 200
    slack.emails |= {"U6": "ina@example.com"}  # invited, but has not signed in yet
    slack.emails |= {"U3": "stranger@elsewhere.example", "U4": "vic@example.com", "U5": "ext@example.com"}
    slack.teams["U5"] = "T_OTHER"  # Slack Connect: another workspace says what its people's addresses are
    for user, said in (
        ("U3", "not a member"), ("U4", "reviewer or above"), ("U5", "not a member"),
        ("U6", "not a member"), ("U9", "could not say who you are"),
    ):  # fmt: skip
        r = await press(api_client, binding, "approve", iid, user)
        assert r.status_code == 200
        ephemeral = slack.of("chat.postEphemeral")[-1]
        assert ephemeral["user"] == user and said in ephemeral["text"], ephemeral
    assert slack.of("chat.update") == []
    assert (await _item(app, iid)).status == "pending"
    async with app.state.db.sessionmaker() as s:
        assert (await s.scalars(select(AuditLog).where(AuditLog.action == "slack_interaction"))).all() == []


async def test_the_person_who_asked_cannot_approve_when_the_organisation_forbids_it(app, api_client, slack):
    from agentcanvas.db.models import Organization

    binding, iid, _ = await _waiting(app, api_client, slack)
    await _member(app, "usr_u1", "u1@example.com", "reviewer")
    slack.emails["U1"] = "u1@example.com"  # U1 mentioned the bot
    async with app.state.db.sessionmaker() as s:
        org = await s.get(Organization, "org_default")
        assert org is not None
        org.settings = {**(org.settings or {}), "approve_own_runs": False}
        await s.commit()
    await press(api_client, binding, "approve", iid, "U1")
    assert "request you made" in slack.of("chat.postEphemeral")[-1]["text"]
    assert (await _item(app, iid)).status == "pending"


async def test_approvals_can_be_kept_to_the_inbox(app, api_client, slack):
    binding, iid, _ = await _waiting(app, api_client, slack)
    dep = (await api_client.get("/v1/inbox")).json()
    assert any(i["id"] == iid for i in dep)
    async with app.state.db.sessionmaker() as s:
        row = await s.get(ChannelBinding, binding)
        assert row is not None
        dep_id = row.deployment_id
    r = await api_client.put(f"/v1/deployments/{dep_id}/channels/slack", json={"approvals": False})
    assert r.json()["approvals"] is False
    await _member(app, "usr_lee", "lee@example.com", "reviewer")
    slack.emails["U2"] = "lee@example.com"
    await press(api_client, binding, "approve", iid, "U2")
    assert "AgentCanvas Inbox" in slack.of("chat.postEphemeral")[-1]["text"]
    assert slack.of("users.info") == []  # not even asked who they are
    # approved in the Inbox instead: the answer still comes in the Slack thread
    decided = await api_client.post(f"/v1/inbox/{iid}/decision", json={"value": {"approved": True}})
    assert decided.status_code in (200, 202), decided.text
    await settle(app)
    [answer] = slack.of("chat.postMessage")
    assert answer["thread_ts"] == "1700000000.000100" and answer["text"] == "You asked: refund order 7"


async def test_a_new_message_while_an_approval_waits_starts_nothing(app, api_client, slack):
    binding, _, thread_id = await _waiting(app, api_client, slack)
    await send(api_client, binding, mention("any news?", "1700000000.000200", thread_ts="1700000000.000100"))
    await settle(app)
    [said] = slack.of("chat.postMessage")
    assert said["text"] == channels.WAITS_APPROVAL
    async with app.state.db.sessionmaker() as s:
        assert len((await s.scalars(select(Run).where(Run.thread_id == thread_id))).all()) == 1


# ----------------------------------------------------------------------------------------------- outbox ---
async def test_a_message_with_a_file_is_answered_and_says_the_file_is_not_read(app, api_client, slack):
    _, binding = await connect(api_client, slack)

    async def dm(text: str, ts: str, **more) -> None:
        event = {"type": "message", "channel_type": "im", "user": "U1", "text": text, "ts": ts, "channel": "D1", **more}
        await send(
            api_client, binding, {"type": "event_callback", "team_id": "T1", "event_id": f"Ev{ts}", "event": event}
        )
        await settle(app)

    shared = {"subtype": "file_share", "files": [{"id": "F1", "name": "invoice.pdf"}]}
    await dm("please check this", "1700000000.000100", **shared)
    assert [m["text"] for m in slack.of("chat.postMessage")] == [channels.FILES_LEFT, channels.WORKING]
    assert slack.of("chat.update")[-1]["text"] == "You asked: please check this"
    slack.clear()
    await dm("", "1700000001.000100", **shared)  # nothing to run: said, not left unanswered
    assert [m["text"] for m in slack.of("chat.postMessage")] == [channels.FILES_ONLY] and not slack.of("chat.update")
    slack.clear()
    await dm("to everyone", "1700000002.000100", subtype="thread_broadcast")
    assert slack.of("chat.update")[-1]["text"] == "You asked: to everyone"
    slack.clear()
    await dm("edited", "1700000003.000100", subtype="message_changed")
    assert not slack.calls


async def test_replies_are_tried_again_and_a_deleted_working_message_is_posted_anew(app, api_client, slack):
    _, binding = await connect(api_client, slack)
    slack.fail["chat.update"] = "ratelimited"
    await send(api_client, binding, mention("hi", "1700000000.000100"))
    await settle(app)
    async with app.state.db.sessionmaker() as s:
        [row] = (await s.scalars(select(ChannelReply))).all()
        assert row.status == "pending" and row.attempts == 1 and row.last_error == "Slack asked to slow down"
        assert b"You asked" not in row.message  # kept encrypted
        row.next_at = row.created_at
        await s.commit()
    slack.fail["chat.update"] = "message_not_found"  # someone deleted "Working on it…"
    await app.state.slack_replies.tick()
    async with app.state.db.sessionmaker() as s:
        [row] = (await s.scalars(select(ChannelReply))).all()
    assert row.status == "delivered"
    assert slack.of("chat.postMessage")[-1]["text"] == "You asked: hi"


async def test_a_revoked_token_is_not_tried_again_and_the_builder_is_told(app, api_client, slack):
    dep, binding = await connect(api_client, slack)
    slack.fail["chat.postMessage"] = "token_revoked"
    slack.fail["chat.update"] = "token_revoked"
    await send(api_client, binding, mention("hi", "1700000000.000100"))
    await settle(app)
    async with app.state.db.sessionmaker() as s:
        [row] = (await s.scalars(select(ChannelReply))).all()
    assert row.status == "failed" and "revoked" in (row.last_error or "")
    out = (await api_client.get(f"/v1/deployments/{dep}/channels/slack")).json()
    assert out["status"] == "error" and "revoked" in out["last_error"]


async def test_the_next_message_that_goes_out_ends_the_error_on_the_panel(app, api_client, slack):
    dep, binding = await connect(api_client, slack)
    url = f"/v1/deployments/{dep}/channels/slack"
    slack.fail["chat.postMessage"] = "not_in_channel"
    await send(api_client, binding, mention("hi", "1700000000.000100"))
    slack.fail.clear()
    assert (await api_client.get(url)).json()["status"] == "error"
    await settle(app)  # the answer, from the outbox
    out = (await api_client.get(url)).json()
    assert (out["status"], out["last_error"]) == ("ready", None)
    slack.fail["chat.postMessage"] = "not_in_channel"
    await send(api_client, binding, mention("hi", "1700000400.000100"))
    slack.fail = {"chat.update": "ratelimited"}  # no answer from the outbox: "Working on it…" alone says it works
    await send(api_client, binding, mention("hi", "1700000500.000100"))
    out = (await api_client.get(url)).json()
    assert (out["status"], out["last_error"]) == ("ready", None)


async def test_a_switched_off_app_or_an_unpublished_deployment_answers_nothing_or_says_so(app, api_client, slack):
    dep, binding = await connect(api_client, slack)
    await api_client.put(f"/v1/deployments/{dep}/channels/slack", json={"enabled": False})
    assert (await send(api_client, binding, mention("hi", "1700000000.000100"))).json() == {"ok": True}
    assert slack.calls == [] and await threads_of(app, binding) == []
    await api_client.put(f"/v1/deployments/{dep}/channels/slack", json={"enabled": True})
    async with app.state.db.sessionmaker() as s:
        from agentcanvas.db.models import Deployment

        d = await s.get(Deployment, dep)
        assert d is not None
        d.active = False
        await s.commit()
    await send(api_client, binding, mention("hi", "1700000000.000200"))
    assert slack.of("chat.postMessage")[-1]["text"] == channels.OFF


# ------------------------------------------------------------------------------------------------ units ---
def test_a_persons_message_is_read_as_plain_text():
    assert channels.plain("<@UBOT> hi <@U2|lee> in <#C1|general> &lt;b&gt; &amp; <!here>", "UBOT") == (
        "hi @lee in #general <b> & @here"
    )
    assert channels.plain("<https://a.example>", None) == "https://a.example"
    assert len(channels.plain("x" * 20_000, None)) == channels.MAX_IN


def test_the_manifest_asks_only_for_what_the_bot_needs():
    m = channels.manifest("  My   helpdesk  ", "https://x/e", "https://x/i")
    assert m["display_information"]["name"] == "My helpdesk"
    assert m["oauth_config"]["scopes"]["bot"] == channels.SCOPES
    assert "channels:history" not in channels.SCOPES  # never every message of a channel, only mentions
    assert m["settings"]["socket_mode_enabled"] is False
