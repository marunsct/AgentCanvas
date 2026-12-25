"""P7: the visitor of a public form gets a page that says how it went. It opens something to people without an account,
so what matters most is what it never says: what the approver sees, what was refused, why something failed, and which
output fields the form's builder did not tick."""

from __future__ import annotations

import asyncio
import base64
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, update
from test_networks import INSIDE, allow, outsider
from test_publish import make_greeter
from test_ratelimit import limits  # noqa: F401 - fixture
from test_runs_v1 import linear, make

from agentcanvas.db.models import Run, Thread, Trigger
from agentcanvas.log import redact_path
from agentcanvas.services import form_status

SECRET = "a-server-secret-key-of-thirty-two-chars"
FIELDS = [
    {"name": "who", "io": "in"}, {"name": "note", "io": "out"}, {"name": "reply_text", "io": "out"},
    {"name": "ok", "type": {"type": "boolean"}, "io": "out"},
]  # fmt: skip


def job(*more: dict) -> dict:
    """Writes a note for the approver and a reply for the visitor, then asks for approval."""
    write = {"id": "n_w", "type": "core.set", "name": "write", "config": {"values": {
        "note": "internal: {{ state.who }} owes us money", "reply_text": "Dear {{ state.who }}, yes.",
    }}}  # fmt: skip
    ask = {"id": "n_ok", "type": "core.approval", "name": "secret_step", "config": {"show": "note", "output": "ok"}}
    ir = linear(write, ask, *more)
    ir["state"]["channels"] = FIELDS
    return ir


async def _form(api, wf: str, **config) -> dict:
    config = {"title": "Ask us", "fields": ["who"], "status_page": True, **config}
    r = await api.post(f"/v1/workflows/{wf}/triggers", json={"kind": "form", "config": config})
    assert r.status_code == 201, r.text
    return r.json()


async def _send(app, api, trig: dict, website: str = "") -> dict:
    r = await api.post(f"/v1/forms/{trig['secret']}", json={"values": {"who": "Ada"}, "website": website})
    assert r.status_code == 202, r.text
    return r.json()


async def _settled(app) -> None:
    for h in list(app.state.runner.handles.values()):
        await asyncio.wait_for(h.done.wait(), 10)


def _ask(api, token: str):
    return api.post("/v1/form-status", json={"token": token})


async def _read(api, token: str) -> dict:
    r = await _ask(api, token)
    assert r.status_code == 200, r.text
    return r.json()


async def _decide(app, api, approved: bool) -> None:
    [item] = (await api.get("/v1/inbox")).json()
    r = await api.post(f"/v1/inbox/{item['id']}/decision", json={"value": {"approved": approved}})
    assert r.status_code in (200, 202), r.text
    await _settled(app)


def test_a_token_cannot_be_guessed_changed_or_read_and_expires():
    until = datetime.now(UTC) + timedelta(days=1)
    token = form_status.issue(SECRET, "trg_1", "th_secret", until)
    assert form_status.read(SECRET, token) == form_status.Link("trg_1", "th_secret", int(until.timestamp()))
    raw = base64.urlsafe_b64decode(token[3:] + "=" * (-len(token[3:]) % 4))
    assert b"th_secret" not in raw and b"trg_1" not in raw  # sealed: it names nothing to its holder
    assert token != form_status.issue(SECRET, "trg_1", "th_secret", until)
    flipped = form_status.PREFIX + base64.urlsafe_b64encode(raw[:-1] + bytes([raw[-1] ^ 1])).decode()
    for bad in ("", "x", "fs_", "fs_!!", "fs_" + "A" * 80, "fs_é", token[:-2], flipped, "fs_" + "A" * 5000):
        assert form_status.read(SECRET, bad) is None, bad
    assert form_status.read("another-servers-secret-key-0123456789", token) is None
    assert form_status.read(SECRET, token, now=until.timestamp() + 1) is None


async def test_the_visitor_sees_waiting_then_done_with_only_what_was_ticked(app, api_client):
    wf = await make(api_client, job())
    trig = await _form(api_client, wf, status_fields=["reply_text", "who", "nothing"])
    sent = await _send(app, api_client, trig)
    await _settled(app)
    until = datetime.fromisoformat(sent["status_until"])
    assert timedelta(days=29) < until - datetime.now(UTC) <= timedelta(days=form_status.DAYS)
    now = await _read(api_client, sent["status_token"])
    assert (now["title"], now["state"], now["answer"]) == ("Ask us", "waiting", [])  # the reply is not approved yet
    await _decide(app, api_client, True)
    done = await _read(api_client, sent["status_token"])
    assert done["state"] == "done"
    assert done["answer"] == [{"label": "Reply text", "kind": "text", "value": "Dear Ada, yes."}]
    assert set(done) == {"title", "state", "sent_at", "answer", "until", "locale"}
    text = json.dumps([now, done])
    async with app.state.db.sessionmaker() as s:
        thread = await s.scalar(Thread.__table__.select().with_only_columns(Thread.id))
    for hidden in ("internal", "owes", "secret_step", wf, trig["id"], thread, "run_", "usr_"):
        assert hidden not in text, hidden


async def test_a_refused_request_says_so_and_never_what_was_refused(app, api_client):
    wf = await make(api_client, job())
    trig = await _form(api_client, wf, status_fields=["reply_text", "note", "ok"])
    sent = await _send(app, api_client, trig)
    await _settled(app)
    await _decide(app, api_client, False)
    now = await _read(api_client, sent["status_token"])
    assert now["state"] == "declined" and now["answer"] == []


async def test_nothing_ticked_shows_no_output_and_a_failure_says_no_reason(app, api_client):
    wf = await make_greeter(api_client)
    trig = await _form(api_client, wf)
    sent = await _send(app, api_client, trig)
    await _settled(app)
    now = await _read(api_client, sent["status_token"])
    assert now["state"] == "done" and now["answer"] == []
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(Run).values(status="error", error="KeyError: customer 4711"))
        await s.commit()
    r = await _ask(api_client, sent["status_token"])
    assert r.json()["state"] == "stopped" and "4711" not in r.text and "KeyError" not in r.text


async def test_a_form_without_the_page_gives_no_link(app, api_client):
    """Off unless the builder ticks it: a form made before this keeps saying thank you and nothing more."""
    wf = await make_greeter(api_client)
    trig = await _form(api_client, wf, status_page=False)
    sent = await _send(app, api_client, trig)
    assert sent == {"message": "Thank you. We have received your answers."}
    async with app.state.db.sessionmaker() as s:
        thread = await s.scalar(Thread.__table__.select().with_only_columns(Thread.id))
    made = form_status.issue(app.state.settings.secret_key, trig["id"], thread, datetime.now(UTC) + timedelta(days=1))
    assert (await _ask(api_client, made)).status_code == 404


async def test_every_link_that_does_not_open_answers_the_same(app, api_client):
    wf, other = await make_greeter(api_client), await make_greeter(api_client)
    trig, foreign = await _form(api_client, wf), await _form(api_client, other)
    sent = await _send(app, api_client, trig)
    robot = await _send(app, api_client, trig, website="http://spam.example")
    assert robot.keys() == sent.keys() and robot["status_token"].startswith("fs_")  # a robot cannot tell
    assert len(robot["status_token"]) == len(sent["status_token"])
    await _settled(app)
    async with app.state.db.sessionmaker() as s:
        threads = list(await s.scalars(Thread.__table__.select().with_only_columns(Thread.id)))
    assert len(threads) == 1
    later = datetime.now(UTC) + timedelta(days=1)
    key = app.state.settings.secret_key
    bad = [
        "nonsense", robot["status_token"],
        form_status.issue(key, trig["id"], threads[0], datetime.now(UTC) - timedelta(seconds=1)),
        form_status.issue(key, foreign["id"], threads[0], later),  # another form's: its own settings must not open it
        form_status.issue(key, "trg_nothing", threads[0], later),
    ]  # fmt: skip
    answers = [await _ask(api_client, t) for t in bad]
    assert {(a.status_code, a.json()["detail"]) for a in answers} == {(404, form_status.GONE)}
    # the form or its page switched off, then deleted: it stops at once
    assert (await _ask(api_client, sent["status_token"])).status_code == 200
    for on, answer in ((False, 404), (True, 200)):
        assert (await api_client.patch(f"/v1/triggers/{trig['id']}", json={"enabled": on})).status_code == 200
        assert (await _ask(api_client, sent["status_token"])).status_code == answer
    r = await api_client.patch(f"/v1/triggers/{trig['id']}", json={"config": {"status_page": False}})
    assert r.status_code == 200, r.text
    assert (await _ask(api_client, sent["status_token"])).status_code == 404
    async with app.state.db.sessionmaker() as s:
        await s.execute(delete(Trigger).where(Trigger.id == trig["id"]))
        await s.commit()
    assert (await _ask(api_client, sent["status_token"])).status_code == 404


async def test_it_is_limited_like_the_form_and_kept_to_the_allowed_networks(app, api_client, limits):  # noqa: F811
    wf = await make_greeter(api_client)
    sent = await _send(app, api_client, await _form(api_client, wf))
    limits.rate_limit_per_share_client = 1
    try:
        assert (await _ask(api_client, sent["status_token"])).status_code == 200
        assert (await _ask(api_client, sent["status_token"])).status_code == 429
    finally:
        limits.rate_limit_per_share_client = 30
    assert (await allow(api_client, INSIDE)).status_code == 200
    async with outsider(app) as far:
        assert (await _ask(far, sent["status_token"])).status_code == 403


@pytest.mark.parametrize("path", ["/v1/form-status", "/f/status"])
def test_the_link_is_never_in_an_address(path):
    assert redact_path(path) == path  # nothing to mask: the token is in the body, and in the page's fragment
