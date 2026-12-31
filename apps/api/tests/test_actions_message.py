"""HELP-1b: Post message. A Slack incoming webhook gets Block Kit, a Slack bot posts with chat.postMessage in the
channel (and thread) asked, a Teams workflow webhook gets an Adaptive Card, any webhook gets JSON. What the run wrote
cannot mention @channel or hide a link in Slack; test runs only preview; a message that may have been posted is not
posted again; a webhook's address (its secret) never shows in an answer, an event or the audit log. Connections are
checked when saved, and Test tries them without posting."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from test_actions import _audit, _connection, _run, _state
from test_runs_v1 import events, linear, make

from agentcanvas.adapters.langchain.actions import ActionContext, LocalActions, perform, slack_payload
from agentcanvas.db.models import EventDedup

CHANNELS = ("who", "reply", "priority", "ticket", "posted", "thread")
SLACK_URL = "https://hooks.slack.com/services/T000/B000/s3cretpart"
TEAMS_URL = "https://prod-01.westus.logic.azure.com:443/workflows/abc/triggers/manual/paths/invoke?sig=s3cretsig"
HOOK_URL = "https://hooks.zapier.com/hooks/catch/123/s3cretpath/"
DRAFT = {"id": "n_set", "type": "core.set", "name": "draft",
         "config": {"values": {"reply": "Order {{ state.ticket }} is delayed"}}}  # fmt: skip


def post_step(connection: str, **config: Any) -> dict:
    return {"id": "n_post", "type": "action.message", "name": "tell_team", "config": {
        "connection": connection, "title": "Ticket from {{ state.who }}", "text": "{{ state.reply }}",
        "fields": {"Priority": "{{ state.priority }}"}, "link_url": "https://desk.example.com/t/{{ state.ticket }}",
        "link_label": "Open ticket", "output": "posted", **config}}  # fmt: skip


class Chat:
    """Slack, Teams and a webhook: records each request; answers in turn with the given (status, body) pairs."""

    def __init__(self) -> None:
        self.got: list[httpx.Request] = []
        self.answers: list[Any] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.got.append(request)
        answer = self.answers.pop(0) if self.answers else (200, "ok")
        if isinstance(answer, Exception):
            raise answer
        status, body = answer
        return httpx.Response(status, json=body) if isinstance(body, dict) else httpx.Response(status, text=body)


@pytest.fixture
def chat(app) -> Chat:
    c = Chat()
    app.state.actions.transport = httpx.MockTransport(c.handle)
    return c


INPUT = {"who": "<!channel> Eve <https://evil.example|click>", "priority": "high", "ticket": "T-7"}


async def test_a_slack_webhook_gets_blocks_and_what_the_run_wrote_is_escaped(app, api_client, chat):
    await _connection(api_client, name="Support channel", kind="slack_webhook", config={"channel": "#support"},
                      secret={"url": SLACK_URL})  # fmt: skip
    step = post_step("Support channel", text="{{ state.reply }} <!here>")  # the builder's own mention stays
    wf = await make(api_client, linear(DRAFT, step, channels=CHANNELS))
    evs = await _run(api_client, wf, {"input": INPUT})
    out = _state(evs)["posted"]
    assert out["ok"] and out["status"] == "sent" and out["status_code"] == 200
    [req] = chat.got
    assert str(req.url) == SLACK_URL
    body = json.loads(req.content)
    header, text, fields, actions = body["blocks"]
    # a header is plain text: Slack shows it as it is (no mention, no link)
    assert header == {"type": "header", "text": {"type": "plain_text", "text": f"Ticket from {INPUT['who']}"}}
    assert text["text"]["text"] == "Order T-7 is delayed <!here>"
    assert fields["fields"] == [{"type": "mrkdwn", "text": "*Priority*\nhigh"}]
    assert actions["elements"][0]["url"] == "https://desk.example.com/t/T-7"
    assert actions["elements"][0]["text"]["text"] == "Open ticket"
    # the fallback text (what a notification shows) is escaped: "<!channel>" cannot reach everyone
    assert body["text"] == "Ticket from &lt;!channel&gt; Eve &lt;https://evil.example|click&gt;"
    [row] = await _audit(app)
    assert row.detail["kind"] == "message" and row.detail["status"] == "sent"
    everything = json.dumps([e for e in evs]) + json.dumps(row.detail) + json.dumps(out)
    assert "s3cretpart" not in everything  # the address is the webhook's secret


async def test_a_slack_bot_posts_in_its_channel_and_answers_in_a_thread(app, api_client, chat):
    await _connection(api_client, name="Bot", kind="slack_bot", config={"channel": "#general"},
                      secret={"token": "xoxb-s3cret"})  # fmt: skip
    chat.answers = [(200, {"ok": True, "channel": "C42", "ts": "1712345678.000100"})]
    step = post_step("Bot", channel="#support", thread="{{ state.thread }}")
    wf = await make(api_client, linear(DRAFT, step, channels=CHANNELS))
    out = _state(await _run(api_client, wf, {"input": {**INPUT, "thread": "1712340000.000200"}}))["posted"]
    assert out["status"] == "sent" and out["channel"] == "C42" and out["ts"] == "1712345678.000100"
    [req] = chat.got
    assert str(req.url) == "https://slack.com/api/chat.postMessage"
    assert req.headers["authorization"] == "Bearer xoxb-s3cret"
    body = json.loads(req.content)
    assert body["channel"] == "#support" and body["thread_ts"] == "1712340000.000200" and body["unfurl_links"] is False
    # Slack says why it did not post, in plain words; nothing went out, so a retry may post
    chat.answers = [(200, {"ok": False, "error": "not_in_channel"})]
    evs = await _run(api_client, wf, {"input": INPUT, "thread_id": "th_bot"})
    assert evs[-1]["type"] == "RUN_ERROR" and "invite it first" in evs[-1]["message"]
    async with app.state.db.sessionmaker() as s:
        assert len((await s.scalars(select(EventDedup).where(EventDedup.handler == "action"))).all()) == 1
    # after some errors it may have posted all the same: that claim stays
    chat.answers = [(200, {"ok": False, "error": "fatal_error"})]
    evs = await _run(api_client, wf, {"input": INPUT, "thread_id": "th_doubt"})
    assert evs[-1]["type"] == "RUN_ERROR"
    async with app.state.db.sessionmaker() as s:
        assert len((await s.scalars(select(EventDedup).where(EventDedup.handler == "action"))).all()) == 2
    assert "xoxb-s3cret" not in json.dumps([r.detail for r in await _audit(app)])


async def test_a_teams_workflow_webhook_gets_an_adaptive_card(app, api_client, chat):
    await _connection(api_client, name="Teams support", kind="teams_webhook", secret={"url": TEAMS_URL})
    chat.answers = [(202, "")]
    wf = await make(api_client, linear(DRAFT, post_step("Teams support"), channels=CHANNELS))
    out = _state(await _run(api_client, wf, {"input": INPUT}))["posted"]
    assert out["status"] == "sent" and out["status_code"] == 202
    [req] = chat.got
    assert req.url.host == "prod-01.westus.logic.azure.com"
    body = json.loads(req.content)
    assert body["type"] == "message"
    [attachment] = body["attachments"]
    assert attachment["contentType"] == "application/vnd.microsoft.card.adaptive"
    card = attachment["content"]
    assert card["type"] == "AdaptiveCard" and card["version"] == "1.4"
    title, text, facts = card["body"]
    assert title["weight"] == "Bolder" and title["text"].startswith("Ticket from <!channel> Eve")
    assert text["text"] == "Order T-7 is delayed" and facts["facts"] == [{"title": "Priority", "value": "high"}]
    assert card["actions"] == [
        {"type": "Action.OpenUrl", "title": "Open ticket", "url": "https://desk.example.com/t/T-7"}
    ]


async def test_any_webhook_gets_json_with_its_token(app, api_client, chat):
    await _connection(api_client, name="Zap", kind="webhook", secret={"url": HOOK_URL, "token": "tok_s3cret"})
    wf = await make(api_client, linear(DRAFT, post_step("Zap"), channels=CHANNELS))
    out = _state(await _run(api_client, wf, {"input": INPUT}))["posted"]
    assert out["status"] == "sent"
    [req] = chat.got
    assert req.headers["authorization"] == "Bearer tok_s3cret"
    body = json.loads(req.content)
    assert body["title"] == f"Ticket from {INPUT['who']}" and body["text"] == "Order T-7 is delayed"
    assert body["fields"] == {"Priority": "high"} and body["step"] == "tell_team" and body["run_id"]
    assert body["link"] == {"url": "https://desk.example.com/t/T-7", "label": "Open ticket"}


async def test_a_test_run_previews_and_posts_nothing(app, api_client, chat):
    await _connection(api_client, name="Support channel", kind="slack_webhook", secret={"url": SLACK_URL})
    wf = await make(api_client, linear(DRAFT, post_step("Support channel"), channels=CHANNELS))
    evs = await _run(api_client, wf, {"input": INPUT, "dry_run": True, "mode": "debug"})
    out = _state(evs)["posted"]
    assert out["status"] == "preview" and out["summary"].startswith("Would post a message to 'Support channel'")
    assert out["message"]["text"] == "Order T-7 is delayed" and out["message"]["button"]["label"] == "Open ticket"
    assert chat.got == [] and await _audit(app) == []


async def test_a_message_that_may_have_been_posted_is_not_posted_again(app, api_client, chat):
    await _connection(api_client, name="Support channel", kind="slack_webhook", secret={"url": SLACK_URL})
    chat.answers = [httpx.ReadTimeout("slow")]
    wf = await make(api_client, linear(DRAFT, post_step("Support channel"), channels=CHANNELS))
    evs = await _run(api_client, wf, {"input": INPUT, "thread_id": "th_post"})
    assert evs[-1]["type"] == "RUN_ERROR" and "may have received it" in evs[-1]["message"]
    again = await api_client.post("/v1/threads/th_post/continue")
    assert _state(events(again.text))["posted"]["status"] == "duplicate"
    assert len(chat.got) == 1


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"kind": "slack_webhook", "secret": {"url": "https://evil.example.com/services/x"}}, "hooks.slack.com"),
        ({"kind": "teams_webhook", "secret": {"url": "https://evil.example.com/workflows/x"}}, "logic.azure.com"),
        ({"kind": "slack_bot", "secret": {"token": "s3cret"}}, "starts with xoxb-"),
        ({"kind": "slack_bot", "config": {"channel": "#bad channel!"}, "secret": {"token": "xoxb-1"}}, "not a Slack"),
        ({"kind": "webhook", "secret": {"url": "http://hooks.example.com/x"}}, "https address"),
        ({"kind": "webhook", "config": {"hosts": ["x"]}, "secret": {"url": HOOK_URL}}, "has no setting hosts"),
    ],
)
async def test_addresses_and_tokens_that_cannot_work_are_refused_when_saved(api_client, body, error):
    r = await api_client.post("/v1/projects/prj_default/action-connections", json={"name": "Chat", **body})
    assert r.status_code == 422 and error in r.text


async def test_a_webhook_s_address_is_never_returned_and_only_its_host_is_shown(api_client):
    made = await _connection(api_client, name="Zap", kind="webhook", secret={"url": HOOK_URL})
    assert made["config"] == {"host": "hooks.zapier.com"} and made["secrets_set"] == ["url"]
    assert made["steps"] == ["action.message", "action.add_row"] and made["needs"] is None
    listed = await api_client.get("/v1/projects/prj_default/action-connections")
    assert "s3cretpath" not in listed.text
    empty = await _connection(api_client, name="Later", kind="teams_webhook")
    assert empty["needs"] == "its address (the webhook URL)"


async def test_test_checks_a_slack_webhook_and_a_bot_without_posting(app, api_client, chat):
    url = "/v1/projects/prj_default/action-connections"
    hook = (await _connection(api_client, name="Hook", kind="slack_webhook", secret={"url": SLACK_URL}))["id"]
    chat.answers = [(400, "no_text")]  # the address is right: Slack refuses an empty message without posting
    assert (await api_client.post(f"{url}/{hook}/test")).json() == {"ok": True, "error": None}
    assert json.loads(chat.got[0].content) == {}
    chat.answers = [(404, "no_service")]
    assert (await api_client.post(f"{url}/{hook}/test")).json()["error"] == "Slack answered HTTP 404: no_service"
    bot = (await _connection(api_client, name="Bot", kind="slack_bot", secret={"token": "xoxb-1"}))["id"]
    chat.answers = [(200, {"ok": True, "user": "agentcanvas"}), (200, {"ok": False, "error": "invalid_auth"})]
    assert (await api_client.post(f"{url}/{bot}/test")).json()["ok"] is True
    assert str(chat.got[-1].url) == "https://slack.com/api/auth.test"
    failed = (await api_client.post(f"{url}/{bot}/test")).json()
    assert failed["ok"] is False and "did not accept the bot token" in failed["error"]


async def test_an_exported_app_posts_through_a_connection_from_the_environment():
    sent: list[httpx.Request] = []
    gw = LocalActions({"AGENTCANVAS_CONNECTION_TEAM": json.dumps({"kind": "slack_webhook",
                                                                  "secret": {"url": SLACK_URL}})})  # fmt: skip
    gw.transport = httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200, text="ok"))
    ctx = ActionContext(node_id="n", name="tell", gateway=gw, mode="live")
    out = await perform("message", {"connection": "Team", "text": "Hi {{ state.who }}"}, {"who": "<@U1>"}, ctx)
    assert out["status"] == "sent" and json.loads(sent[0].content)["blocks"][0]["text"]["text"] == "Hi &lt;@U1&gt;"


def test_a_long_message_is_split_into_sections_slack_takes():
    text = "x" * 7000
    p = {"plain": {"title": "", "text": text, "fields": {}}, "slack": {"title": "", "text": text, "fields": {}},
         "link": "", "label": "Open"}  # fmt: skip
    blocks = slack_payload(p)["blocks"]
    assert [len(b["text"]["text"]) for b in blocks] == [3000, 3000, 1000]


def test_an_exported_app_s_run_is_the_one_its_actions_are_counted_against(monkeypatch):
    """The exported service names its run "ac_run": without it every action of the process would count towards one
    run's cap, and the service would refuse every action after the first 50."""
    from agentcanvas.adapters.langchain import actions as acts

    config = {"metadata": {"ac_run": "run_7"}, "configurable": {"thread_id": "t"}}
    monkeypatch.setattr(acts, "_run_config", lambda: config)
    assert acts.context("n", "post", None).run_id == "run_7"


def test_posting_ai_written_text_without_an_approval_is_warned_about():
    from test_actions import AI, MODEL, _wf

    from agentcanvas.validation import validate

    unchecked = _wf(AI, post_step("Support channel", fields={}, link_url=""),
                    edges=[("START", "n_ai"), ("n_ai", "n_post"), ("n_post", "END")], resources=MODEL,
                    wiring=[("r_m", "n_ai", "model")])  # fmt: skip
    [w] = [d for d in validate(unchecked) if d.code == "W130"]
    assert w.node_id == "n_post" and "'reply' (written by 'write')" in w.message
