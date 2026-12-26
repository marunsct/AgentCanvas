"""Who started a run, for the rules against deciding one's own ("Not the person who started the run" on a step, the
organisation's "Approving your own runs"): also when nobody signed in here started it, but a message in Slack or
Teams, an e-mail or a call of the published API for that person. Judged the same on every way to decide."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from test_approval_links import SECRET
from test_approvers import _member
from test_channel_slack import (
    chat_ir,
    connect,
    mention,
    press,
    send,
    settle,
    slack,  # noqa: F401 - fixture
)
from test_channel_teams import AAD1, AAD2, TENANT, activity, card_text
from test_channel_teams import connect as connect_teams
from test_channel_teams import ms as ms  # fixture
from test_channel_teams import press as teams_press
from test_channel_teams import send as teams_send
from test_mail_in import T0, _mailbox_trigger, _poller, message
from test_mail_in import box as box  # fixture
from test_publish import bearer
from test_roles import act_as

from agentcanvas.api.deps import current_user
from agentcanvas.db.models import InterruptTask, Run
from agentcanvas.services import approval_links, approvers

FOUR_EYES = {"not_initiator": True}
ALLOW = {"value": {"approved": True}}


@pytest.fixture
async def people(app):
    """Bo, who asks, and Lee; both may decide."""
    await _member(app, "usr_bo", "bo@example.com", "reviewer")
    await _member(app, "usr_lee", "lee@example.com", "reviewer")
    yield
    app.dependency_overrides.pop(current_user, None)


async def _pending(app) -> InterruptTask:
    async with app.state.db.sessionmaker() as s:
        [item] = (await s.scalars(select(InterruptTask).where(InterruptTask.status == "pending"))).all()
        return item


async def _by_link(app, api, monkeypatch, iid: str, user: str):
    monkeypatch.setattr(app.state.settings, "secret_key", SECRET)
    monkeypatch.setattr(app.state.settings, "smtp_host", "mail.example.com")
    monkeypatch.setattr(app.state.settings, "smtp_from", "AgentCanvas <approvals@example.com>")
    r = await api.put("/v1/org/notifications", json={"actions": True, "email": True})
    assert r.status_code == 200, r.text
    link = approval_links.issue(SECRET, iid, "approve", user, datetime.now(UTC) + timedelta(hours=1))
    return await api.post("/v1/approval-links/decision", json={"token": link})


async def _only_lee_decides(app, api, monkeypatch, iid: str, why: str = "started the run") -> None:
    """Bo is refused in the Inbox, by resuming the conversation and by an e-mailed link; is neither shown the item
    as theirs to decide nor written to about it; and Lee may."""
    item = await _pending(app)
    assert item.id == iid
    act_as(app, "reviewer", "usr_bo")
    [listed] = (await api.get("/v1/inbox")).json()
    assert listed["may_decide"] is False and why in listed["why_not"], listed
    for path in (f"/v1/inbox/{iid}/decision", f"/v1/threads/{item.thread_id}/resume"):
        r = await api.post(path, json=ALLOW)
        assert r.status_code == 403 and why in r.json()["detail"], r.text
    act_as(app, "admin")
    r = await _by_link(app, api, monkeypatch, iid, "usr_bo")
    assert r.status_code == 403 and why in r.json()["detail"], r.text
    async with app.state.db.sessionmaker() as s:
        told = await app.state.notifier._deciders(s, item, "org_default", approvers.Approvers.of(item.approvers))
    assert "lee@example.com" in [e for e, _ in told] and "bo@example.com" not in [e for e, _ in told]
    act_as(app, "reviewer", "usr_lee")
    [listed] = (await api.get("/v1/inbox")).json()
    assert listed["may_decide"] is True, listed
    r = await api.post(f"/v1/inbox/{iid}/decision", json=ALLOW)
    assert r.status_code in (200, 202), r.text


async def test_who_wrote_in_slack_cannot_approve_what_they_asked_for(app, api_client, slack, people, monkeypatch):  # noqa: F811
    _, binding = await connect(api_client, slack, approval=True, approvers=FOUR_EYES)
    slack.emails |= {"U1": "Bo@Example.com", "U2": "lee@example.com"}
    await send(api_client, binding, mention("refund order 7", "1700000000.000100"))
    await settle(app)
    iid = (await _pending(app)).id
    await press(api_client, binding, "approve", iid, "U1")
    assert "person who asked for it" in slack.of("chat.postEphemeral")[-1]["text"]
    await _only_lee_decides(app, api_client, monkeypatch, iid)


async def test_in_a_shared_thread_it_is_who_wrote_the_message_not_who_began_the_thread(app, api_client, slack, people):  # noqa: F811
    _, binding = await connect(api_client, slack, approval=True, approvers=FOUR_EYES)
    slack.emails |= {"U1": "lee@example.com", "U2": "bo@example.com"}
    await send(api_client, binding, mention("hello", "1700000000.000100"))
    await settle(app)
    await press(api_client, binding, "deny", (await _pending(app)).id, "U2")
    await settle(app)
    again = mention("refund order 7", "1700000000.000200", thread_ts="1700000000.000100", user="U2")
    await send(api_client, binding, again)
    await settle(app)
    iid = (await _pending(app)).id
    await press(api_client, binding, "approve", iid, "U2")
    assert "person who asked for it" in slack.of("chat.postEphemeral")[-1]["text"]
    await press(api_client, binding, "approve", iid, "U1")
    async with app.state.db.sessionmaker() as s:
        assert (await s.get(InterruptTask, iid)).decided_by == "usr_lee"


async def test_it_stays_their_run_after_a_question_in_between(app, api_client, slack, people, monkeypatch):  # noqa: F811
    _, binding = await connect(api_client, slack, ask=True, approval=True, approvers=FOUR_EYES)
    slack.emails["U1"] = "bo@example.com"
    await send(api_client, binding, mention("refund order 7", "1700000000.000100"))
    await settle(app)
    await send(api_client, binding, mention("Sales", "1700000000.000200", thread_ts="1700000000.000100", user="U2"))
    await settle(app)
    await _only_lee_decides(app, api_client, monkeypatch, (await _pending(app)).id)


async def test_a_person_slack_does_not_name_leaves_nobody_told_apart_from_them(app, api_client, slack, people):  # noqa: F811
    _, binding = await connect(api_client, slack, approval=True, approvers=FOUR_EYES)
    slack.fail["users.info"] = "missing_scope"
    await send(api_client, binding, mention("refund order 7", "1700000000.000100"))
    await settle(app)
    iid = (await _pending(app)).id
    act_as(app, "reviewer", "usr_bo")
    r = await api_client.post(f"/v1/inbox/{iid}/decision", json=ALLOW)
    assert r.status_code == 403 and "could not find out who started" in r.json()["detail"], r.text


async def test_the_organisations_own_rule_holds_for_a_chat_run_too(app, api_client, slack, people, monkeypatch):  # noqa: F811
    r = await api_client.put("/v1/org/settings", json={"limits": {"approve_own_runs": False}})
    assert r.status_code == 200, r.text
    _, binding = await connect(api_client, slack, approval=True)
    slack.emails["U1"] = "bo@example.com"
    await send(api_client, binding, mention("refund order 7", "1700000000.000100"))
    await settle(app)
    iid = (await _pending(app)).id
    act_as(app, "reviewer", "usr_bo")
    r = await api_client.post(f"/v1/inbox/{iid}/decision", json=ALLOW)
    assert r.status_code == 403 and "a run you started" in r.json()["detail"], r.text
    act_as(app, "reviewer", "usr_lee")
    assert (await api_client.post(f"/v1/inbox/{iid}/decision", json=ALLOW)).status_code in (200, 202)


async def test_who_wrote_in_teams_cannot_approve_what_they_asked_for(app, api_client, ms, people, monkeypatch):
    _, binding = await connect_teams(api_client, ms, approval=True, approvers=FOUR_EYES)
    who = {"tenantId": TENANT, "userRole": "user"}
    first = activity("refund order 7")
    ms.members |= {
        first["from"]["id"]: {**who, "aadObjectId": AAD1, "email": "bo@example.com"},
        "29:u2": {**who, "aadObjectId": AAD2, "email": "lee@example.com"},
    }
    await teams_send(api_client, binding, first, ms=ms)
    await settle(app)
    iid = (await _pending(app)).id
    await teams_send(api_client, binding, teams_press(iid, "approve", first["from"]["id"], AAD1, "p1"), ms=ms)
    await settle(app)
    assert "person who asked for it" in card_text(ms.of("POST")[-1][1])
    await _only_lee_decides(app, api_client, monkeypatch, iid)


async def _workflow(api, **kind) -> str:
    wf = (await api.post("/v1/projects/prj_default/workflows", json={"name": "Refunds"})).json()["id"]
    r = await api.put(f"/v1/workflows/{wf}", json={"ir": chat_ir(wf, **kind)}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    return wf


async def test_who_sent_the_e_mail_cannot_approve_what_it_asks_for(app, api_client, box, people, monkeypatch):
    wf = await _workflow(api_client, approval=True, approvers=FOUR_EYES)
    await _mailbox_trigger(api_client, wf, input_mapping={"question": "{{ body.subject }}"})
    await _poller(app).tick(T0)
    box.add(message(mid="r1", subject="Refund order 7", sender="Bo <Bo@example.com>"))
    assert len(await _poller(app).tick(T0 + timedelta(minutes=1))) == 1
    await settle(app)
    await _only_lee_decides(app, api_client, monkeypatch, (await _pending(app)).id)


@pytest.mark.parametrize("named", ["bo@example.com", "BO@example.com", "usr_bo"])
async def test_who_the_api_was_called_for_cannot_approve_it(app, api_client, people, monkeypatch, named):
    wf = await _workflow(api_client, approval=True, approvers=FOUR_EYES)
    pub = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()
    r = await api_client.post(
        f"/v1/deployments/{pub['deployment']['id']}/runs", headers=bearer(pub["api_key"]),
        json={"input": {"question": "refund"}, "user_id": named},
    )  # fmt: skip
    assert r.status_code == 202, r.text
    await settle(app)
    await _only_lee_decides(app, api_client, monkeypatch, (await _pending(app)).id)


async def test_the_runs_after_a_decision_still_say_who_asked(app, api_client, slack, people):  # noqa: F811
    _, binding = await connect(api_client, slack, approval=True)
    slack.emails |= {"U1": "bo@example.com", "U2": "lee@example.com"}
    await send(api_client, binding, mention("refund order 7", "1700000000.000100"))
    await settle(app)
    await press(api_client, binding, "approve", (await _pending(app)).id, "U2")
    await settle(app)
    async with app.state.db.sessionmaker() as s:
        runs = (await s.scalars(select(Run))).all()
    assert len(runs) == 2 and {r.labels[approvers.STARTED_BY] for r in runs} == {"usr_bo"}
