"""N6: "Try the sample" says what a job would really do (the draft, message or row it would send), with nothing sent,
and a test run's pause decided in the Inbox stays a test."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select
from test_actions import CHANNELS, DRAFT, READ, email_step, linear, make, smtp  # noqa: F401 - smtp: fixture
from test_recipes import KEYS, P, _answers, smtp_server  # noqa: F401 - fixture
from test_templates import demo_resources

from agentcanvas.db.models import InterruptTask, Run, TestCase
from agentcanvas.ir.models import Workflow
from agentcanvas.services import sample_outcome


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


class FakeRunner:
    """Answers each resume with the next of `runs` (a list of events, an error to raise, or "slow")."""

    def __init__(self, *runs: Any):
        self.runs, self.answers, self.cancelled = list(runs), [], []

    async def start(self, wf: Workflow, *, resume: Any, dry_run: bool, **_: Any) -> Any:
        assert dry_run
        self.answers.append(resume)
        events = self.runs.pop(0)
        if isinstance(events, Exception):
            raise events

        async def done_within(_: float) -> str | None:
            return "run" if events == "slow" else None

        return SimpleNamespace(run_id=f"run_{len(self.answers)}", events=events, done_within=done_within)

    async def cancel(self, run_id: str) -> None:
        self.cancelled.append(run_id)


def ended(status: str = "success", *asked: dict, **output: Any) -> list[dict]:
    return [{"type": "RUN_FINISHED", "status": status, "output": output, "interrupts": list(asked)}]


def ask(kind: str, payload: Any, n: int = 1) -> dict:
    return {"id": f"int_{n}", "kind": kind, "canvas_node_id": "n_ok", "payload": payload}


async def follow(first: list[dict], *then: Any) -> tuple[sample_outcome.Outcome, FakeRunner]:
    wf = Workflow.model_validate({"id": "wf_x", **linear(DRAFT, APPROVE, channels=CHANNELS)})
    runner = FakeRunner(*then)
    case = TestCase(input={}, mocks={}, pins={})
    return await sample_outcome.follow(runner, wf, case, first, "th_x", "usr_dev", 5.0), runner


async def test_a_sample_goes_past_each_approval_and_stops_at_a_question():
    tools = {"action_requests": [{"name": "a"}, {"name": "b"}]}
    out, runner = await follow(
        ended("interrupted", ask("input", {"prompt": "Which?"}, 1), ask("tool_approval", tools, 2)),
        ended("interrupted", ask("approval", "just text", 3)),
        ended("interrupted", ask("input", {"question": "Which one?"}, 4)),
    )
    assert [(w.step, w.kind, w.value) for w in out.waits_for] == [
        ("Check", "tool_approval", tools["action_requests"]),  # an approval first: a question ends it
        ("Check", "approval", "just text"),
        ("Check", "input", "Which one?"),
    ]
    assert [(a.interrupt_id, a.value) for a in runner.answers] == [
        ("int_2", {"decisions": [{"type": "approve"}, {"type": "approve"}]}),
        ("int_3", {"approved": True}),
    ]
    assert out.stopped is None and not out.answer


@pytest.mark.parametrize(
    ("then", "why"),
    [
        (ValueError("no such model"), "no such model"),
        ("slow", "longer than 5 s"),
        ([{"type": "RUN_ERROR", "message": "the mail server said no"}], "the mail server said no"),
        ([{"type": "RUN_ERROR"}], "the run failed"),
        ([], "the run was stopped"),
        (ended("cancelled"), "ended as cancelled"),
    ],
)
async def test_why_a_sample_could_not_be_followed_is_said(then, why):
    out, runner = await follow(ended("interrupted", ask("approval", {"value": "Send it?"})), then)
    assert why in out.stopped and [w.value for w in out.waits_for] == ["Send it?"]
    assert runner.cancelled == (["run_1"] if then == "slow" else [])  # not left running


async def test_a_sample_that_never_stops_asking_is_left():
    again = ended("interrupted", ask("approval", {"value": "Again?"}))
    out, runner = await follow(again, *[again] * 20)
    assert "more than 5 times" in out.stopped and len(runner.answers) == sample_outcome.MAX_STOPS


async def test_what_it_would_send_is_kept_from_every_leg_and_empty_fields_are_left_out():
    def preview(node: str, **fields: Any) -> dict:
        value = {
            "status": "preview",
            "canvas_node_id": node,
            "kind": "email",
            "summary": "To Ada",
            "would_send": fields,
        }
        return {"type": "CUSTOM", "name": "ac.action", "value": value}

    out, _ = await follow(
        [preview("n_ok", to=["ada@example.com"], cc=[], subject="", retries=0), {"type": "CUSTOM", "value": "x"},
         *ended("interrupted", ask("approval", {"value": "ok?"}))],
        [preview("gone"), {"type": "CUSTOM", "name": "ac.dry_run", "value": {"tool": "search", "args": 1}}, *ended()],
    )  # fmt: skip
    assert [(s.step, s.kind, s.fields) for s in out.sends] == [
        ("Check", "email", {"to": ["ada@example.com"], "retries": 0}),
        ("", "email", {}),
        ("search", "tool", {}),
    ]
    assert out.answer == "" and out.result == []  # what it sends says what came of it
