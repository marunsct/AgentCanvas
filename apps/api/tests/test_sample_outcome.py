"""N6: "Try the sample" says what a job would really do (the draft, message or row it would send), with nothing sent,
and a test run's pause decided in the Inbox stays a test."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from test_actions import CHANNELS, DRAFT, READ, email_step, linear, make, smtp  # noqa: F401 - smtp: fixture
from test_recipes import KEYS, P, _answers, smtp_server  # noqa: F401 - fixture
from test_templates import demo_resources

from agentcanvas.db.models import InterruptTask, Run, TestCase


async def _sample(app, api, key: str) -> tuple[str, str]:
    r = await api.post(f"{P}/recipes/{key}/apply", json={"answers": await _answers(app, api, key)})
    assert r.status_code == 201, r.text
    demo = demo_resources(app)
    if key == "docs_answers":
        demo.knowledge = app.state.projects.knowledge.for_project("prj_default")
    demo.actions = app.state.actions.for_project("prj_default")  # the project's own tables
    app.state.resources_factory = lambda thread_id, wf: demo
    return r.json()["workflow_id"], r.json()["test_id"]


@pytest.mark.parametrize("key", KEYS)
async def test_each_wizards_sample_says_what_it_would_do(app, api_client, smtp_server, key):  # noqa: F811
    wf, test = await _sample(app, api_client, key)
    r = await api_client.post(f"/v1/workflows/{wf}/test-cases/run", json={"ids": [test], "outcome": True})
    assert r.status_code == 200, r.text
    [res] = r.json()["results"]
    out = res["outcome"]
    assert res["passed"] and out["stopped"] is None, res
    kinds = [s["kind"] for s in out["sends"]]
    if key == "approve_requests":
        [asked] = out["waits_for"]
        assert asked["kind"] == "approval" and isinstance(asked["value"], str) and asked["value"]
        assert kinds == ["email", "row"]
        assert out["sends"][0]["fields"]["subject"] == "Your request was approved"
        assert out["sends"][1]["fields"]["table"] == "Requests"
    elif key in ("support_inbox", "morning_report"):
        assert out["waits_for"] and ("email" if key == "support_inbox" else "message") in kinds
    elif key == "form_submissions":
        assert not out["waits_for"] and "row" in kinds
    elif key in ("folder_digest", "ticket_drafts"):  # through a business app: approved first, or an internal note
        assert bool(out["waits_for"]) == (key == "folder_digest") and kinds == ["connector"]
        assert out["sends"][0]["summary"]
    else:
        assert not kinds and out["answer"]
    async with app.state.db.sessionmaker() as s:
        assert not (await s.scalars(select(InterruptTask.id).where(InterruptTask.status == "pending"))).all()
        assert set((await s.scalars(select(Run.origin))).all()) == {"test"}
        assert "outcome" not in (await s.get(TestCase, test)).last_result


APPROVE = {"id": "n_ok", "type": "core.approval", "name": "check", "config": {"show": "reply", "output": "decision"}}


async def _paused_test(app, api) -> tuple[str, str]:
    """A saved test of a job that e-mails after an approval, run once: it waits in the Inbox."""
    app.state.settings.__dict__.update({"smtp_host": "mail.internal", "smtp_from": "AgentCanvas <bot@example.com>"})
    wf = await make(api, linear(DRAFT, APPROVE, READ, email_step(), channels=CHANNELS))
    body = {"name": "s", "input": {"who": "Ada", "to": "ada@example.com"}, "expect": {"status": "interrupted"}}
    case = await api.post(f"/v1/workflows/{wf}/test-cases", json=body)
    assert case.status_code == 201, case.text
    return wf, case.json()["id"]


async def test_the_whole_sample_sends_nothing(app, api_client, smtp):  # noqa: F811
    wf, test = await _paused_test(app, api_client)
    r = await api_client.post(f"/v1/workflows/{wf}/test-cases/run", json={"ids": [test], "outcome": True})
    [res] = r.json()["results"]
    assert res["passed"] and res["status"] == "interrupted"
    [mail] = res["outcome"]["sends"]
    assert mail["kind"] == "email" and mail["fields"]["to"] == ["ada@example.com"] and smtp.sent == []
    assert (await api_client.get("/v1/inbox")).json() == []
    # as before without `outcome`: it stops at the approval
    r = await api_client.post(f"/v1/workflows/{wf}/test-cases/run", json={"ids": [test]})
    assert r.json()["results"][0]["outcome"] is None and len((await api_client.get("/v1/inbox")).json()) == 1


@pytest.mark.parametrize("way", ["inbox", "resume"])
async def test_approving_a_tests_pause_sends_nothing_either(app, api_client, smtp, way):  # noqa: F811
    wf, test = await _paused_test(app, api_client)
    await api_client.post(f"/v1/workflows/{wf}/test-cases/run", json={"ids": [test]})
    [item] = (await api_client.get("/v1/inbox")).json()
    if way == "inbox":
        r = await api_client.post(f"/v1/inbox/{item['id']}/decision?stream=true", json={"value": {"approved": True}})
    else:
        r = await api_client.post(f"/v1/threads/{item['thread_id']}/resume", json={"value": {"approved": True}})
    assert r.status_code == 200 and "RUN_FINISHED" in r.text, r.text
    assert smtp.sent == [], "a sample's e-mail went out"
    async with app.state.db.sessionmaker() as s:
        assert set((await s.scalars(select(Run.origin))).all()) == {"test"}
