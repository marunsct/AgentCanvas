"""HELP-9: templates that deliver. The templates that end in a step that acts (send an e-mail, post a message, call a
web service, add a row) open with no error, say what they need on their card, and — approved all the way through on
the key-less demo model — only preview what they would send: nothing leaves, no connection or key is needed."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from test_templates import demo_resources, template_input

from agentcanvas.adapters.langchain import actions as acts
from agentcanvas.db.models import AuditLog
from agentcanvas.services import template_preview
from agentcanvas.services.workflows import TEMPLATES, block_types

P = "/v1/projects/prj_default"
DOCS = {p.name.removesuffix(".ir.json"): json.loads(p.read_text()) for p in sorted(TEMPLATES.glob("*.ir.json"))}
ACTING = sorted(n for n, d in DOCS.items() if any(t.startswith("action.") for t in block_types(d)))


def events(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def test_a_dozen_templates_end_in_steps_that_act_and_each_kind_is_shown():
    assert len(ACTING) >= 10, ACTING
    used = set().union(*(block_types(DOCS[n]) for n in ACTING))
    assert {"action.email", "action.message", "action.http", "action.add_row"} <= used


@pytest.mark.parametrize("name", ACTING)
def test_the_card_says_what_it_does_and_what_to_set_up(name):
    """What its steps that act do, and every connection it names, in words; a Send email step with no connection
    says it uses the server's mail server."""
    doc = DOCS[name]
    needs = template_preview.needs(doc)
    assert needs.actions, name
    for n in (n for n in doc["nodes"] if n["type"].startswith("action.")):
        if c := n["config"].get("connection"):
            assert any(line.startswith(f"'{c}': ") for line in needs.connections), (name, needs.connections)
        elif n["type"] == "action.email":
            assert template_preview.SERVER_MAIL in needs.connections


def test_the_card_words_for_a_template_that_posts_and_one_that_files_rows():
    report = template_preview.needs(DOCS["scheduled_metrics_report"])
    assert report.actions == ["posts a message (after a person approves)"]
    assert report.connections == ["'Team channel': a Slack, Teams or webhook connection"]
    assert report.setup and "switched off" in report.setup[0]
    feedback = template_preview.needs(DOCS["feedback_triage"])
    assert feedback.actions == ["adds a row to the table 'Feedback'"] and feedback.connections == []
    digest = template_preview.needs(DOCS["github_issues_to_slack"])
    assert digest.apps == ["GitHub", "Slack"] and digest.actions == ["Slack: post a message"]


async def test_the_gallery_lists_what_each_template_does_and_needs(api_client):
    infos = {t["id"]: t for t in (await api_client.get("/v1/templates")).json()}
    status = ["'Status channel': a Slack, Teams or webhook connection"]
    assert infos["incident_summary"]["needs"]["connections"] == status
    assert infos["lead_scoring_pro"]["needs"]["connections"][0].startswith(template_preview.SERVER_MAIL[:20])
    assert "'CRM': a web API sign-in" in infos["lead_scoring_pro"]["needs"]["connections"]
    assert infos["chat_assistant"]["needs"]["actions"] == []


@pytest.fixture
def nothing_leaves(app, monkeypatch) -> list[Any]:
    """Every way out refuses: a request, a mail server. Returns what tried."""
    tried: list[Any] = []

    def refuse(request: httpx.Request) -> httpx.Response:
        tried.append(request)
        raise AssertionError(f"a test run sent {request.method} {request.url}")

    def smtp(*a: Any, **kw: Any) -> Any:
        tried.append(a)
        raise AssertionError("a test run opened a mail server")

    app.state.actions.transport = httpx.MockTransport(refuse)
    monkeypatch.setattr(acts, "smtp_connect", smtp)
    return tried


@pytest.mark.parametrize("name", ACTING)
async def test_approved_all_the_way_it_previews_its_actions_and_sends_nothing(app, api_client, name, nothing_leaves):
    demo = demo_resources(app)
    app.state.resources_factory = lambda thread_id, wf: demo
    wf = (await api_client.post(f"{P}/workflows", json={"name": name, "template": name})).json()
    diags = wf["diagnostics"]
    assert not [d for d in diags if d["severity"] == "error"], diags
    assert not [d for d in diags if d["code"] == "W130"], diags  # AI-written text never goes out unchecked
    named = {n["config"]["connection"] for n in DOCS[name]["nodes"] if n["config"].get("connection")}
    assert {d["message"].split("named '")[1].split("'")[0] for d in diags if d["code"] == "W132"} == named

    thread = f"th_{name}"
    text = (await api_client.post(f"/v1/workflows/{wf['id']}/runs/stream",
                                  json={"input": template_input(name), "thread_id": thread})).text  # fmt: skip
    seen = events(text)
    for _ in range(6):  # answer each pause: approve, or give the order number asked for
        last = seen[-1]
        assert last["type"] == "RUN_FINISHED", last
        pauses = last.get("interrupts") or []
        if not pauses:
            break
        kind = pauses[0].get("kind")
        value: Any = {"approved": True} if kind == "approval" else "AB-123456"
        text = (await api_client.post(f"/v1/threads/{thread}/resume", json={"value": value})).text
        seen += events(text)
    previews = [e["value"] for e in seen if e.get("name") == "ac.action"]
    assert previews, f"{name}: no step that acts ran"
    assert {p["mode"] for p in previews} == {"preview"} and {p["status"] for p in previews} == {"preview"}
    assert not nothing_leaves
    async with app.state.db.sessionmaker() as s:
        assert not (await s.scalars(select(AuditLog).where(AuditLog.action == "flow_action"))).all()


@pytest.mark.parametrize("read", [True, False, None])
async def test_the_issues_digest_is_posted_only_when_the_issues_were_read(app, api_client, monkeypatch, read):
    """The agent's "I could not reach the repository" went to the team's Slack channel as the digest. None: a model
    that answers in plain text, without the fields asked for."""
    from test_catalog import scripted, tool_call

    from agentcanvas import connectors

    posted: list[dict[str, Any]] = []

    async def execute(connector: str, action: str, arguments: dict[str, Any], *_: Any, **__: Any) -> dict[str, Any]:
        posted.append(arguments)
        return {"channel": "C0123456789", "ts": "1.1"}

    monkeypatch.setattr(connectors, "execute", execute)
    text = "#7 crash on start" if read else "GitHub answered 404 for acme/website"
    answer = scripted(tool_call("IssueDigest", {"issues_read": read, "digest": text}))
    demo = demo_resources(app, overrides={} if read is None else {"digest_model": answer})
    demo.preview_actions = False  # it does post, to the stand-in above
    app.state.resources_factory = lambda thread_id, wf: demo
    name = "github_issues_to_slack"
    wf = (await api_client.post(f"{P}/workflows", json={"name": name, "template": name})).json()
    r = await api_client.post(f"/v1/workflows/{wf['id']}/runs/stream", json={"input": template_input(name)})
    last = events(r.text)[-1]
    assert last["type"] == "RUN_FINISHED", last
    if read:
        assert text in json.dumps(posted) and not last["output"].get("not_posted")
    else:
        why = "The agent gave no usable answer." if read is None else text
        assert last["output"]["not_posted"] == why and text not in json.dumps(posted)
        assert all("text" not in args for args in posted)  # reading the issues is all that was asked of an app
