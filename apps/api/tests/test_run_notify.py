"""HELP-2: a workflow's results and failure alerts reach people: per workflow, schedule, webhook or deployment, on
success, failure (N in a row), could-not-start and recovery; delivered at least once, by one server; private fields
never leave."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update
from test_publish import make_greeter
from test_replicas import replica
from test_runs_v1 import linear, make, script
from test_triggers import at, signed

from agentcanvas.db.models import RunNotice, RunNotifyRule

SLACK = "https://hooks.slack.com/services/T000/B000/XXXX"
TEAMS = "https://prod-01.westeurope.logic.azure.com/workflows/abc/triggers/manual/paths/invoke?sig=s3cr3t"
HOOK = "https://hooks.example.com/results"
_STAMPS: set[int] = set()
PICKY = linear(script("n_p", "examples.scripts:picky"), channels=("who", "out"))


class Channels:
    """Slack, Teams and the builder's webhook: answer with the statuses given, in turn (then 200)."""

    def __init__(self, *statuses: int):
        self.statuses, self.got = list(statuses), []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.got.append(request)
        return httpx.Response(self.statuses.pop(0) if self.statuses else 200)

    def bodies(self) -> list[dict]:
        return [json.loads(r.content) for r in self.got]


@pytest.fixture
def channels(app) -> Channels:
    c = Channels()
    app.state.run_notify.transport = httpx.MockTransport(c.handle)
    return c


async def _rules(api, wf: str, *rules: dict) -> dict:
    res = await api.put(f"/v1/workflows/{wf}/notify-rules", json={"rules": list(rules)})
    assert res.status_code == 200, res.text
    return res.json()


async def _hook(api, wf: str) -> dict:
    res = await api.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook"})
    assert res.status_code == 201, res.text
    return res.json()


def _stamp() -> int:
    """A distinct signed delivery each time (the same body twice is not a replay), and a fresh one: taken when it is
    sent, not when the module was imported, since a delivery more than TOLERANCE_S (5 min) old is refused and the
    full suite runs for half an hour."""
    stamp = int(time.time())
    while stamp in _STAMPS:
        stamp -= 1
    _STAMPS.add(stamp)
    return stamp


async def _call(app, api, trig: dict, body: dict) -> str:
    raw = json.dumps(body).encode()
    stamp = _stamp()
    res = await api.post(f"/v1/hooks/{trig['id']}", content=raw, headers=signed(trig["secret"], raw, stamp))
    assert res.status_code == 202, res.text
    run_id = res.json()["run_id"]
    await asyncio.wait_for(app.state.runner.handles[run_id].done.wait(), 10)
    await asyncio.sleep(0)  # the finish hooks ran before `done`; nothing else to wait for
    return run_id


async def _notices(app) -> list[RunNotice]:
    async with app.state.db.sessionmaker() as s:
        return list((await s.scalars(select(RunNotice).order_by(RunNotice.created_at, RunNotice.id))).all())


async def test_a_schedule_sends_its_result_to_slack(app, api_client, channels):
    wf = await make_greeter(api_client)
    trig = (await api_client.post(f"/v1/workflows/{wf}/triggers", json={
        "kind": "cron", "config": {"schedule": "* * * * *", "input": {"who": "Ada"}}})).json()  # fmt: skip
    saved = await _rules(api_client, wf, {"events": ["success"], "channel": "slack", "url": SLACK,
                                          "trigger_id": trig["id"], "note": "The morning report"})  # fmt: skip
    [rule] = saved["rules"]
    assert rule["target_hint"] == "hooks.slack.com" and SLACK not in json.dumps(saved)  # never shown again
    [run_id] = await app.state.cron.tick(at("2026-10-06T09:00"))
    await asyncio.wait_for(app.state.runner.handles[run_id].done.wait(), 10)
    [notice] = await _notices(app)
    assert (notice.event, notice.run_id, notice.status) == ("success", run_id, "pending")
    assert b"Hello Ada" not in notice.message  # kept encrypted until it is sent
    assert len(await app.state.run_notify.tick()) == 1
    [got] = channels.got
    assert str(got.url) == SLACK
    text = json.dumps(channels.bodies()[0])
    assert "Hello Ada" in text and "The morning report" in text and "its schedule" in text
    assert f"/workflows/{wf}?thread=" in text  # a link to the run
    [rule] = (await api_client.get(f"/v1/workflows/{wf}/notify-rules")).json()["rules"]
    assert rule["last"]["status"] == "delivered" and rule["last"]["event"] == "success"
    assert await app.state.run_notify.tick() == []  # once


async def test_failures_in_a_row_then_recovery_with_the_fix_hint(app, api_client, channels):
    wf = await make(api_client, PICKY)
    trig = await _hook(api_client, wf)
    saved = await _rules(api_client, wf, {"events": ["failure", "recovery"], "channel": "webhook", "url": HOOK,
                                          "consecutive": 2})  # fmt: skip
    secret = saved["secrets"][saved["rules"][0]["id"]]
    assert secret.startswith("whsec_")
    again = await _rules(api_client, wf, {**{k: v for k, v in saved["rules"][0].items() if k in (
        "id", "events", "channel", "consecutive")}})  # fmt: skip
    assert again["secrets"] == {}  # an existing rule keeps its address and secret
    await _call(app, api_client, trig, {"who": "fail"})
    assert await _notices(app) == []  # one failure: not yet
    second = await _call(app, api_client, trig, {"who": "fail"})
    await _call(app, api_client, trig, {"who": "fail"})  # the third, within the hour: quiet
    [alert] = await _notices(app)
    assert (alert.event, alert.run_id) == ("failure", second)
    await app.state.run_notify.tick()
    [body] = channels.bodies()
    stamp = channels.got[0].headers["x-agentcanvas-timestamp"]
    expected = hmac.new(secret.encode(), f"{stamp}.".encode() + channels.got[0].content, hashlib.sha256).hexdigest()
    assert channels.got[0].headers["x-agentcanvas-signature"] == f"sha256={expected}"
    assert body["type"] == "run.failure" and body["failures_in_a_row"] == 2 and body["run_id"] == second
    assert "order number could not be read" in body["error"]
    assert body["help"] is not None and "url" in body and body["result"] == {}
    async with app.state.db.sessionmaker() as s:
        rule = await s.scalar(select(RunNotifyRule))
        assert rule is not None and (rule.streak, rule.alerting) == (3, True)
    fine = await _call(app, api_client, trig, {"who": "Ada"})
    await _call(app, api_client, trig, {"who": "Ada"})  # still fine: no news
    notices = await _notices(app)
    assert [(n.event, n.run_id) for n in notices[1:]] == [("recovery", fine)]
    await app.state.run_notify.tick()
    assert channels.bodies()[-1]["type"] == "run.recovery"
    assert "Order for Ada" in json.dumps(channels.bodies()[-1]["result"])


async def test_a_schedule_that_cannot_start_alerts_by_email(app, api_client, settings):
    sent: list[tuple[list[str], str, str]] = []
    smtp = app.state.settings.model_copy(update={"smtp_host": "smtp.test", "smtp_from": "ac@test"})
    app.state.settings = app.state.run_notify.settings = smtp
    app.state.run_notify.mailer = lambda settings, to, subject, text: sent.append((to, subject, text))
    wf = await make_greeter(api_client)
    dep = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()["deployment"]["id"]
    trig = (await api_client.post(f"/v1/workflows/{wf}/triggers", json={
        "kind": "cron", "deployment_id": dep, "config": {"schedule": "* * * * *"}})).json()  # fmt: skip
    await _rules(api_client, wf, {"events": ["could_not_start"], "channel": "email", "to": ["ops@example.com"]})
    await api_client.delete(f"/v1/deployments/{dep}")
    assert await app.state.cron.tick(at("2026-10-06T09:01")) == []
    assert await app.state.cron.tick(at("2026-10-06T09:02")) == []  # the second in a row: quiet within the hour
    [notice] = await _notices(app)
    assert notice.event == "could_not_start"
    await app.state.run_notify.tick()
    [(to, subject, text)] = sent
    assert to == ["ops@example.com"] and subject.startswith("Could not start: Greeter")
    assert "unpublished" in text and "How to fix it:" in text and trig["id"]


async def test_rules_follow_their_trigger_and_never_draft_or_test_runs(app, api_client, channels):
    wf = await make(api_client, PICKY)
    mine, other = await _hook(api_client, wf), await _hook(api_client, wf)
    await _rules(api_client, wf, {"events": ["success"], "channel": "slack", "url": SLACK, "trigger_id": mine["id"]})
    await _call(app, api_client, other, {"who": "Bo"})
    res = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"who": "Cy"}})  # the editor's
    assert res.status_code == 200, res.text
    assert await _notices(app) == []
    ran = await _call(app, api_client, mine, {"who": "Di"})
    assert [n.run_id for n in await _notices(app)] == [ran]
    # a rule naming another workflow's trigger is refused
    elsewhere = await _hook(api_client, await make(api_client, PICKY))
    res = await api_client.put(f"/v1/workflows/{wf}/notify-rules", json={"rules": [
        {"events": ["success"], "channel": "slack", "url": SLACK, "trigger_id": elsewhere["id"]}]})  # fmt: skip
    assert res.status_code == 422


async def test_private_fields_and_chosen_fields(app, api_client, channels):
    ir = {**PICKY, "settings": {"trace_redact": ["out"]}}
    wf = await make(api_client, ir)
    trig = await _hook(api_client, wf)
    await _rules(api_client, wf, {"events": ["success"], "channel": "teams", "url": TEAMS})
    await _call(app, api_client, trig, {"who": "Eve"})
    await app.state.run_notify.tick()
    [card] = channels.bodies()
    text = json.dumps(card)
    assert "is on its way" not in text and "Eve" in text  # `out` never leaves; `who` may
    assert card["attachments"][0]["contentType"] == "application/vnd.microsoft.card.adaptive"
    channels.got.clear()
    await _rules(api_client, wf, {"events": ["success"], "channel": "teams", "url": TEAMS, "fields": ["out"]})
    await _call(app, api_client, trig, {"who": "Fay"})
    await app.state.run_notify.tick()
    text = json.dumps(channels.bodies())
    assert "Fay" not in text and "on its way" not in text  # only `out` was chosen, and it is private
    assert "Not included (kept private): out." in text


async def test_a_failed_send_is_retried_and_two_servers_send_it_once(app, api_client, settings, channels):
    channels.statuses = [500]
    wf = await make(api_client, PICKY)
    trig = await _hook(api_client, wf)
    await _rules(api_client, wf, {"events": ["success"], "channel": "slack", "url": SLACK})
    await _call(app, api_client, trig, {"who": "Gus"})
    [notice_id] = await app.state.run_notify.tick()
    [row] = await _notices(app)
    assert (row.status, row.attempts) == ("pending", 1) and "500" in (row.last_error or "")
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(RunNotice).values(next_at=datetime.now(UTC) - timedelta(seconds=1)))
        await s.commit()
    async with replica(settings) as (other, _):
        other.state.run_notify.transport = app.state.run_notify.transport
        done = await asyncio.gather(app.state.run_notify.tick(), other.state.run_notify.tick())
    assert sorted(done, key=len) == [[], [notice_id]]
    [row] = await _notices(app)
    assert (row.status, row.attempts) == ("delivered", 2) and len(channels.got) == 2


async def test_the_rules_api(app, api_client, channels):
    wf = await make_greeter(api_client)
    got = (await api_client.get(f"/v1/workflows/{wf}/notify-rules")).json()
    assert got["rules"] == [] and got["email_available"] is False
    res = await api_client.put(f"/v1/workflows/{wf}/notify-rules", json={"rules": [
        {"events": ["success"], "channel": "email", "to": ["a@example.com"]}]})  # fmt: skip
    assert res.status_code == 409 and "mail server" in res.text
    for bad in ({"channel": "slack", "url": "https://example.com/x"}, {"channel": "webhook", "url": "ftp://x"},
                {"channel": "webhook"}):  # fmt: skip
        res = await api_client.put(f"/v1/workflows/{wf}/notify-rules", json={"rules": [{"events": ["success"], **bad}]})
        assert res.status_code == 422, (bad, res.text)
    test = await api_client.post(f"/v1/workflows/{wf}/notify-rules/test", json={"rule": {
        "events": ["success"], "channel": "slack", "url": SLACK}})  # fmt: skip
    assert test.json() == {"ok": True, "error": None} and "test message" in json.dumps(channels.bodies()).lower()
    channels.statuses = [404]
    test = await api_client.post(f"/v1/workflows/{wf}/notify-rules/test", json={"rule": {
        "events": ["success"], "channel": "slack", "url": SLACK}})  # fmt: skip
    assert test.json()["ok"] is False and "404" in test.json()["error"]
    saved = await _rules(api_client, wf, {"events": ["success"], "channel": "slack", "url": SLACK})
    assert len(saved["rules"]) == 1
    assert (await _rules(api_client, wf))["rules"] == []  # an empty list removes them
