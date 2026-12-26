"""Business app blocks on the canvas (COMP-3): a `connector.app` block gives an agent an app's actions as tools, and
actions that change something ask a person first unless the block says otherwise; a `connector.action` step does one
thing in an app with fields filled in from the state. The validator names unknown apps and actions, missing fields, an
app block plugged into nothing and a write action nobody approves; the workflow service says when the organisation has
not switched the app on. Calls go through `connectors.execute` (faked here, and once against the fake provider)."""

from __future__ import annotations

from typing import Any

import pytest
from connector_kit import ALICE, ORG, cclient, connect, enable, provider_for, settings  # noqa: F401 - fixtures
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from test_catalog import MESSAGES, cfg, ch, workflow

from agentcanvas import connectors
from agentcanvas.adapters.langchain.interpreter import abuild_graph
from agentcanvas.adapters.langchain.nodes import Resources
from agentcanvas.connectors import blocks
from agentcanvas.services.triggers import person_connectors
from agentcanvas.testing import scripted, tool_call
from agentcanvas.validation import validate
from agentcanvas.validation.blast import blast_radius, dry_run_tools


@pytest.fixture
def calls(monkeypatch) -> list[tuple[str, str, dict, str]]:
    """Every connector action run, answered without a provider."""
    seen: list[tuple[str, str, dict, str]] = []

    async def execute(connector: str, action: str, args: dict | None = None, identity: str = "starter", **_: Any):
        seen.append((connector, action, dict(args or {}), identity))
        return {"items": [{"number": 7, "title": "Crash on save"}]} if action == "list_issues" else {"ok": True}

    monkeypatch.setattr(connectors, "execute", execute)
    return seen


# the GitHub actions that change something an agent gets whose app block names no actions (newer ones: only by name)
GITHUB_WRITES = ["comment_on_issue", "create_issue"]


def agent_wf(app: dict | None = None, agent: dict | None = None, *, wired: bool = True):
    return workflow(
        channels=[MESSAGES],
        resources=[
            ("model", "model.chat", {"model": "fake:scripted"}),
            ("github", "connector.app", {"connector": "github", **(app or {})}),
        ],
        nodes=[("agent", "core.agent", agent or {})],
        flow=[("START", "agent"), ("agent", "END")],
        wiring=[("model", "agent", "model"), *([("github", "agent", "tools")] if wired else [])],
    )


def step_wf(step: dict):
    return workflow(
        channels=[ch("summary"), ch("posted", "object"), ch("count", "integer")],
        nodes=[("post", "connector.action", step)],
        flow=[("START", "post"), ("post", "END")],
    )


def found(wf) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for d in validate(wf):
        out.setdefault(d.code, []).append(d.message)
    return out


SLACK_POST = {"connector": "slack", "action": "post_message",
              "arguments": {"channel": "C1", "text": "{{ state.summary }}"}, "output": "posted"}  # fmt: skip


# --------------------------------------------------------------------------------------------- validation ----
def test_a_valid_app_block_and_step_have_no_errors_and_writes_ask_by_default():
    agent = found(agent_wf())
    assert not [c for c in agent if c.startswith("E")], agent
    assert "W060" not in agent and "W002" not in agent  # writes ask a person first: nothing to warn about
    step = found(step_wf(SLACK_POST))
    assert not [c for c in step if c.startswith("E")], step


def test_unknown_apps_actions_and_fields_are_errors():
    assert "no business app 'nope'" in found(agent_wf({"connector": "nope"}))["E060"][0]
    assert "GitHub has no action 'merge_everything'" in found(agent_wf({"actions": ["merge_everything"]}))["E061"][0]
    assert "needs an action" in found(step_wf({"connector": "slack"}))["E061"][0]
    missing = found(step_wf({**SLACK_POST, "arguments": {"channel": "C1"}}))["E062"]
    assert missing == ["'post': Post a message needs the field 'text'"]
    extra = found(step_wf({**SLACK_POST, "arguments": {**SLACK_POST["arguments"], "colour": "red"}}))["E062"]
    assert extra == ["'post': Post a message takes no field 'colour'"]


def test_a_sheet_named_like_a_cell_is_warned_about():
    """The row went to the first sheet, and the run succeeded; the list writes the quotes only since then."""

    def warned(sheet: str) -> list[str]:
        row = {"spreadsheet_id": "s" * 30, "range": sheet, "values": "{{ state.summary }}"}
        return found(step_wf({"connector": "google_sheets", "action": "append_row", "arguments": row})).get("W038", [])

    assert "reads Q4 as a cell of the first sheet" in warned("Q4")[0]
    for fine in ("'Q4'", "Leads", "Leads!A1", "2027", "{{ state.summary }}"):
        assert not warned(fine), fine


def test_an_app_block_plugged_into_nothing_is_a_warning():
    assert "not plugged into an agent" in found(agent_wf(wired=False))["W061"][0]


def test_a_write_action_nobody_approves_is_a_warning_and_the_agent_s_own_list_counts():
    never = found(agent_wf({"approval": "none"}))
    assert sorted(m.split("action '")[1].split("'")[0] for m in never["W060"]) == GITHUB_WRITES
    approved = found(agent_wf({"approval": "none", "actions": ["create_issue"]},
                              {"approve_tools": ["github_create_issue"]}))  # fmt: skip
    assert "W060" not in approved and "E033" not in approved  # the connector's tool names are known tools
    assert "E033" in found(agent_wf({"actions": ["list_issues"]}, {"approve_tools": ["github_create_issue"]}))


def test_dry_runs_record_write_actions_and_triggers_name_starter_blocks():
    wf = agent_wf()
    assert dry_run_tools(wf) == {f"github_{name}" for name in GITHUB_WRITES}
    doc = {**step_wf(SLACK_POST).model_dump(mode="json")}
    doc["resources"] = [
        {"id": "g", "type": "connector.app", "name": "github", "config": {"connector": "github", "identity": "service"}}
    ]
    assert person_connectors(doc) == ["post"]  # the step acts as its starter; the service block does not


# ------------------------------------------------------------------------------------------------ runtime ----
async def test_an_agent_reads_with_an_app_action_without_asking(calls):
    wf = agent_wf({"actions": ["list_issues", "create_issue"]})
    model = scripted(tool_call("github_list_issues", {"owner": "acme", "repo": "app"}), "One issue: Crash on save.")
    graph = await abuild_graph(wf, Resources(overrides={"model": model}), checkpointer=InMemorySaver())
    out = await graph.ainvoke({"messages": [("user", "open issues?")]}, cfg())
    assert calls == [("github", "list_issues", {"owner": "acme", "repo": "app"}, "starter")]
    assert "Crash on save" in next(m for m in out["messages"] if m.type == "tool").content
    assert out["messages"][-1].content == "One issue: Crash on save."


async def test_a_write_action_pauses_for_a_person_by_default_and_runs_once_approved(calls):
    wf = agent_wf({"actions": ["create_issue"], "identity": "service"})
    model = scripted(tool_call("github_create_issue", {"owner": "acme", "repo": "app", "title": "Bug"}), "Opened.")
    graph = await abuild_graph(wf, Resources(overrides={"model": model}), checkpointer=InMemorySaver())
    paused = await graph.ainvoke({"messages": [("user", "file it")]}, cfg("w1"))
    assert "__interrupt__" in paused and calls == []  # nothing was sent before a person said yes
    await graph.ainvoke(Command(resume={"decisions": [{"type": "approve"}]}), cfg("w1"))
    assert calls == [("github", "create_issue", {"owner": "acme", "repo": "app", "title": "Bug"}, "service")]


async def test_approval_none_lets_the_agent_write_without_asking(calls):
    wf = agent_wf({"actions": ["create_issue"], "approval": "none"})
    model = scripted(tool_call("github_create_issue", {"owner": "acme", "repo": "app", "title": "Bug"}), "Opened.")
    graph = await abuild_graph(wf, Resources(overrides={"model": model}), checkpointer=InMemorySaver())
    out = await graph.ainvoke({"messages": [("user", "file it")]}, cfg("w2"))
    assert "__interrupt__" not in out and len(calls) == 1


async def test_a_failed_action_is_told_to_the_model(monkeypatch):
    async def refused(*_: Any, **__: Any):
        raise connectors.ConnectorOff("GitHub is not switched on: an admin switches it on in Settings > Connectors")

    monkeypatch.setattr(connectors, "execute", refused)
    model = scripted(tool_call("github_list_issues", {"owner": "a", "repo": "b"}), "Sorry.")
    graph = await abuild_graph(agent_wf({"actions": ["list_issues"]}), Resources(overrides={"model": model}))
    out = await graph.ainvoke({"messages": [("user", "issues?")]}, cfg("f1"))
    told = next(m for m in out["messages"] if m.type == "tool").content
    assert "GitHub (list_issues)" in told and "not switched on" in told


async def test_a_step_fills_its_fields_from_the_state_and_keeps_the_answer(calls):
    step = {
        "connector": "github",
        "action": "comment_on_issue",
        "output": "posted",
        "arguments": {"owner": "acme", "repo": "app", "number": "{{ state.count }}", "body": "{{ state.summary }}"},
    }
    graph = await abuild_graph(step_wf(step), Resources())
    out = await graph.ainvoke({"summary": "Fixed in 1.2", "count": 7})
    assert calls == [("github", "comment_on_issue", {"owner": "acme", "repo": "app", "number": 7,
                                                     "body": "Fixed in 1.2"}, "starter")]  # fmt: skip
    assert out["posted"] == {"ok": True}  # the number field became a number, as the action takes it


async def test_a_step_set_to_ask_first_pauses_and_a_rejection_skips_it(calls):
    graph = await abuild_graph(step_wf({**SLACK_POST, "approve": True}), Resources(), checkpointer=InMemorySaver())
    paused = await graph.ainvoke({"summary": "Release is out"}, cfg("s1"))
    card = paused["__interrupt__"][0].value
    assert card["value"] == {"app": "Slack", "action": "Post a message", "effect": "write",
                             "fields": {"channel": "C1", "text": "Release is out"}}  # fmt: skip
    out = await graph.ainvoke(Command(resume={"approved": False}), cfg("s1"))
    assert calls == [] and out.get("posted") is None


async def test_the_step_runs_against_the_fake_provider_with_the_person_s_connection(app, cclient, monkeypatch):  # noqa: F811
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    await connect(cclient, fake, "slack")
    fake.script = [{"request": {"method": "POST", "url": "https://slack.com/api/chat.postMessage",
                                "json": {"channel": "C1", "text": "Release is out"}},
                    "response": {"json": {"ok": True, "channel": "C1", "ts": "1.2"}}}]  # fmt: skip
    from test_connector_oauth import user_id

    graph = await abuild_graph(step_wf(SLACK_POST), Resources())
    with connectors.acting_as(ORG, await user_id(app, "alice-sub")):
        out = await graph.ainvoke({"summary": "Release is out"})
    assert out["posted"] == {"channel": "C1", "ts": "1.2"}


async def test_the_editor_says_when_the_app_is_not_switched_on_or_the_service_is_not_connected(
    app, cclient, monkeypatch  # noqa: F811
):  # fmt: skip
    doc = agent_wf({"identity": "service"}).model_dump(mode="json")
    r = await cclient.post("/v1/projects/prj_default/workflows", json={"name": "apps"}, headers=ALICE)
    assert r.status_code == 201, r.text
    wf_id = r.json()["id"]
    r = await cclient.put(f"/v1/workflows/{wf_id}", json={"ir": {**doc, "id": wf_id}},
                          headers={**ALICE, "If-Match": str(r.json()["version"])})  # fmt: skip
    assert r.status_code == 200, r.text
    w062 = [d["message"] for d in r.json()["diagnostics"] if d["code"] == "W062"]
    assert w062 == ["'github': GitHub is not switched on in this organisation, so its runs fail"]
    provider_for(monkeypatch, "github")
    await enable(cclient, "github")
    r = await cclient.post(f"/v1/workflows/{wf_id}/validate", headers=ALICE)
    assert [d["message"] for d in r.json() if d["code"] == "W062"] == [
        "'github' acts as the organisation's GitHub service connection, which is not connected yet"
    ]


def test_approval_names_follow_the_block_s_policy():
    every = {"connector": "github", "approval": "all", "actions": ["list_issues", "create_issue"]}
    assert blocks.approval_names("gh", every) == ["gh_create_issue", "gh_list_issues"]  # the app's order
    assert blocks.approvals(["mine"], [("connector.app", "gh", {"connector": "github", "actions": ["create_issue"]}),
                                       ("tool.http", "web", {})]) == ["mine", "gh_create_issue"]  # fmt: skip


def test_the_system_record_lists_business_apps_and_their_default_approvals():
    from types import SimpleNamespace

    from agentcanvas.registry import default_registry
    from agentcanvas.services.system_record import approvals_of, tools_of

    wf = agent_wf({"actions": ["list_issues", "create_issue"]})
    wf.nodes.append(step_wf(SLACK_POST).nodes[0])
    tools = {t.name: t for t in tools_of(wf, SimpleNamespace(tool_drift=None), default_registry())}
    assert tools["github"].address == "api.github.com"
    assert [p.name for p in tools["github"].pinned] == ["create_issue", "list_issues"]  # the app's order
    assert tools["post"].type == "connector.action" and tools["post"].address == "slack.com"
    (agent,) = approvals_of(wf, default_registry())
    assert agent.step == "agent" and "github_create_issue" in agent.what


def test_a_step_that_only_reads_from_its_app_does_not_count_as_one_that_acts():
    """The Run tab names the steps that send or change something; a read was named too."""
    read = {"connector": "slack", "action": "list_channels", "arguments": {}, "output": "posted"}
    assert [n.name for n in blast_radius(step_wf(SLACK_POST)).nodes] == ["post"]
    assert blast_radius(step_wf(read)).nodes == []


async def test_a_step_the_app_refused_is_tried_again_when_the_run_goes_on(app, cclient, monkeypatch):  # noqa: F811
    """Slack refuses with 200 and "ok": false. The refusal was kept as a send that may have happened, so continuing
    the run posted nothing and reported success."""
    fake = provider_for(monkeypatch, "slack")
    await enable(cclient, "slack")
    await connect(cclient, fake, "slack")
    post = {"method": "POST", "url": "https://slack.com/api/chat.postMessage"}
    refused = {"request": post, "response": {"json": {"ok": False, "error": "not_in_channel"}}}
    posted = {"request": post, "response": {"json": {"ok": True, "channel": "C1", "ts": "1.2"}}}
    fake.script = [refused, posted]
    from test_connector_oauth import user_id

    graph = await abuild_graph(step_wf(SLACK_POST), Resources(), checkpointer=InMemorySaver())
    with connectors.acting_as(ORG, await user_id(app, "alice-sub")):
        with pytest.raises(RuntimeError, match="not_in_channel"):
            await graph.ainvoke({"summary": "Release is out"}, cfg("again"))
        out = await graph.ainvoke(None, cfg("again"))
    assert out["posted"] == {"channel": "C1", "ts": "1.2"} and fake.script == []


def _failure(detail: str, status: int | None = None, **known: Any) -> connectors.ConnectorError:
    exc = connectors.ConnectorError(detail, status)
    for name, value in known.items():
        setattr(exc, name, value)
    return exc


def _retried(step: dict, **policy: Any):
    doc = step_wf(step).model_dump(mode="json")
    doc["nodes"][0]["policies"] = {"retry": {"max_attempts": 3, "initial_interval": 0, "jitter": False, **policy}}
    return type(step_wf(step)).model_validate(doc)


LIST_ISSUES = {"connector": "github", "action": "list_issues", "arguments": {"owner": "acme", "repo": "app"},
               "output": "posted"}  # fmt: skip


@pytest.mark.parametrize(("step", "failure", "tries"), [
    (LIST_ISSUES, _failure("GitHub answered 500", 500), 3),  # a read of an app that is down
    (LIST_ISSUES, connectors.RateLimited("GitHub is limiting requests", None), 3),
    (LIST_ISSUES, _failure("GitHub answered 404", 404, sent=False), 1),  # it stays so
    (LIST_ISSUES, connectors.RateLimited("GitHub is limiting requests", 3600), 1),
    (SLACK_POST, _failure("cannot reach slack.com", sent=False, passing=True), 3),
    (SLACK_POST, connectors.RateLimited("Slack is limiting requests", 5), 3),
    (SLACK_POST, _failure("Slack answered 500", 500), 1),  # it may have posted: never twice
    (SLACK_POST, _failure("Slack refused the call", 200, sent=False), 1),
])  # fmt: skip
async def test_retries_try_an_app_step_again_when_that_may_help_and_repeats_nothing(monkeypatch, step, failure, tries):
    """The retries set on the step did nothing: one 500 and the run failed."""
    asked = []

    async def execute(connector: str, action: str, *_: Any, **__: Any):
        asked.append(action)
        if len(asked) < 3:
            raise failure
        return {"ok": True}

    monkeypatch.setattr(connectors, "execute", execute)
    graph = await abuild_graph(_retried(step), Resources(), checkpointer=InMemorySaver())
    run = graph.ainvoke({"summary": "Release is out"}, cfg("r"))
    if tries == 3:
        assert (await run)["posted"] == {"ok": True}
    else:
        with pytest.raises(RuntimeError, match="failed: "):
            await run
    assert len(asked) == tries


async def test_a_retry_named_for_every_error_does_not_repeat_a_write_that_may_be_done(monkeypatch):
    """With `retry_on` the second try found the first one's claim and reported success, though nothing was known."""
    asked = []

    async def execute(connector: str, action: str, *_: Any, **__: Any):
        asked.append(action)
        raise _failure("slack.com gave no answer in time", passing=True)

    monkeypatch.setattr(connectors, "execute", execute)
    graph = await abuild_graph(_retried(SLACK_POST, retry_on=["Exception"]), Resources(), checkpointer=InMemorySaver())
    with pytest.raises(RuntimeError, match="no answer in time"):
        await graph.ainvoke({"summary": "Release is out"}, cfg("r2"))
    assert asked == ["post_message"]
