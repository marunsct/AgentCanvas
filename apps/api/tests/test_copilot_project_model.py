"""Model blocks that follow the project's model (`use_project_model`) in the exports the other exports missed and in
the Copilot (AIQ-12): the Agent Spec export, a designed agent's code, the Copilot's `export_plan`, and a proposal
that gives such a block a model of its own (the flag used to stay, so the change had no effect)."""

from __future__ import annotations

import json

import pytest
from test_copilot import SETTINGS, ask, call, new_workflow, of, script
from test_designs import workflow as agent_workflow

from agentcanvas.copilot.tools import ToolContext, run_tool
from agentcanvas.ir.commands import apply_batch, parse_commands
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import default_registry
from agentcanvas.validation import validate

P = "/v1/projects/prj_default"
OLD, NEW = "anthropic:claude-haiku-4-5", "openai:gpt-5.5"


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")


async def following(api_client, ir: dict | None = None) -> str:
    """A workflow whose model block follows the project's model, made while it was OLD; the project then moves
    to NEW."""
    assert (await api_client.put(f"{P}/setup", json={"model": OLD})).status_code == 200
    wf = await new_workflow(api_client)
    doc = {**(ir or agent_workflow()), "id": wf["ir"]["id"]}
    for r in doc["resources"]:
        if r["type"] == "model.chat":
            r["config"] = {"model": OLD, "use_project_model": True}
    r = await api_client.put(f"/v1/workflows/{wf['id']}", json={"ir": doc}, headers={"If-Match": str(wf["version"])})
    assert r.status_code == 200, r.text
    assert (await api_client.put(f"{P}/setup", json={"model": NEW})).status_code == 200
    return wf["id"]


async def test_the_agent_spec_export_uses_the_projects_model(api_client):
    wf_id = await following(api_client)
    out = (await api_client.get(f"/v1/workflows/{wf_id}/agent-spec")).json()
    text = json.dumps(out["spec"])
    assert "gpt-5.5" in text and "claude-haiku" not in text and "use_project_model" not in text


async def test_a_designed_agents_code_uses_the_projects_model(api_client):
    wf_id = await following(api_client)
    base = f"/v1/workflows/{wf_id}/agents/n_a"
    view = (await api_client.get(f"{base}/code")).json()
    assert "gpt-5.5" in view["code"] and "claude-haiku" not in view["code"]
    plain = (await api_client.get(f"{base}/code.py")).text
    assert "gpt-5.5" in plain and "claude-haiku" not in plain
    managed = (await api_client.get(f"{base}/code?framework=claude_managed_agents")).json()["code"]
    assert "claude-haiku" not in managed


async def test_export_plan_reads_the_workflow_as_the_export_gets_it(app, api_client, monkeypatch):
    """The deploy kit's keys come from the project's model, not the block's older copy."""
    from agentcanvas.copilot import service

    seen: list[dict] = []

    async def spy(ctx, name, args, allowed):
        out = await run_tool(ctx, name, args, allowed)
        seen.append(out)
        return out

    monkeypatch.setattr(service, "run_tool", spy)
    await api_client.put(SETTINGS, json={"source": "separate", "model": OLD})
    wf_id = await following(api_client)
    script(app, call("export_plan", target="local"), "Done.")
    events = await ask(api_client, wf_id, "what would an export need?", mode="ask")
    assert [t["ok"] for t in of(events, "tool")] == [True], events
    keys = [k["name"] for k in seen[0]["deploy"]["keys"]]
    assert "OPENAI_API_KEY" in keys and "ANTHROPIC_API_KEY" not in keys, seen[0]["deploy"]


# ------------------------------------------------------------------ proposals that change the model ----
def follows_wf() -> Workflow:
    return Workflow.model_validate({
        "id": "wf_f", "name": "f",
        "resources": [{"id": "r_m", "type": "model.chat", "name": "brain",
                       "config": {"model": OLD, "use_project_model": True, "temperature": 0.1}}],
    })  # fmt: skip


async def check(wf: Workflow):
    return validate(wf, default_registry())


async def test_a_proposal_that_sets_a_followers_model_stops_it_following():
    ctx = ToolContext(follows_wf(), default_registry(), {}, check)
    change = [{"op": "UpdateResource", "id": "r_m", "patch": {"config": {"model": NEW}}}]
    out = await run_tool(ctx, "propose_changes", {"summary": "use GPT", "commands": change}, ["propose_changes"])
    assert out["ok"] and "brain" in out["model_note"], out
    assert ctx.workflow.resources[0].config == {"model": NEW, "temperature": 0.1}
    # the stored command carries the cleared flag, so accepting it on the canvas does the same
    assert ctx.proposal.commands == [
        {"op": "UpdateResource", "id": "r_m", "patch": {"config": {"model": NEW, "use_project_model": None}}}
    ]
    after, _ = apply_batch(follows_wf(), parse_commands(ctx.proposal.commands))
    assert after.resources[0].config == {"model": NEW, "temperature": 0.1}


async def test_other_changes_to_a_follower_keep_it_following():
    ctx = ToolContext(follows_wf(), default_registry(), {}, check)
    for patch in ({"config": {"temperature": 0.5}}, {"config": {"model": NEW, "use_project_model": True}}):
        change = [{"op": "UpdateResource", "id": "r_m", "patch": patch}]
        out = await run_tool(ctx, "propose_changes", {"commands": change}, ["propose_changes"])
        assert out["ok"] and "model_note" not in out, out
    assert ctx.workflow.resources[0].config["use_project_model"] is True


async def test_the_copilot_says_when_its_proposal_stops_a_block_following(app, api_client):
    await api_client.put(SETTINGS, json={"source": "separate", "model": OLD})
    wf_id = await following(api_client)
    change = [{"op": "UpdateResource", "id": "r_m", "patch": {"config": {"model": "openai:gpt-5.4"}}}]
    script(app, call("propose_changes", summary="Use GPT-5.4", commands=change), "Done.")
    proposal = of(await ask(api_client, wf_id, "use gpt-5.4"), "proposal")[0]["proposal"]
    assert proposal["commands"][0]["patch"]["config"] == {"model": "openai:gpt-5.4", "use_project_model": None}
    model = next(r for r in proposal["preview"]["resources"] if r["id"] == "r_m")
    assert model["config"] == {"model": "openai:gpt-5.4"}


# ------------------------------------------------------------------ test runs and the project's model ----
LOCAL = {"model": "llamacpp:Qwen", "base_url": "http://models.example:2001/v1"}


class Runs:
    """Records what a test run was given; the saved draft is empty."""

    def __init__(self):
        self.workflow = Workflow.model_validate({"id": "wf_f", "name": "f"})
        self.given: list[dict | None] = []

    async def test(self, wf, input, *, mocks=None, expect=None):
        self.given.append(mocks)
        return {"ok": True}


def proposing(project_model: dict | None = None) -> ToolContext:
    return ToolContext(Runs().workflow, default_registry(), {}, check, runs=Runs(), project_model=project_model)  # type: ignore[arg-type]


async def add_brain(ctx: ToolContext, config: dict) -> dict:
    add = [{"op": "AddResource", "resource": {"id": "r_m", "type": "model.chat", "name": "brain", "config": config}}]
    return await run_tool(ctx, "propose_changes", {"commands": add}, ["propose_changes"])


GUESS = {"model": "anthropic:claude-sonnet-5-5", "use_project_model": True, "temperature": 0.2}


async def test_a_proposed_follower_keeps_a_copy_of_the_projects_model_not_of_a_guess():
    """The Copilot wrote a Claude name into a block that follows a project on a local model: the canvas, the panel's
    question and the Copilot itself then took the workflow for one that needs an Anthropic key."""
    ctx = proposing(LOCAL)
    assert (await add_brain(ctx, GUESS))["ok"]
    assert ctx.workflow.resources[0].config == {**LOCAL, "use_project_model": True, "temperature": 0.2}
    assert ctx.proposal.commands[0]["resource"]["config"]["model"] == LOCAL["model"]
    assert (await run_tool(ctx, "list_secrets", {}, ["list_secrets"]))["model_keys"] == []


async def test_a_test_run_on_the_projects_own_local_model_needs_no_permission():
    ctx = proposing(LOCAL)
    await add_brain(ctx, GUESS)
    out = await run_tool(ctx, "run_test", {"input": {}}, ["run_test"])
    assert out["ok"], out  # the project's address is nobody's surprise, and a call to it costs nothing
    assert ctx.events == [] and ctx.runs.given == [None]  # type: ignore[union-attr]


async def test_a_paid_project_model_is_asked_for_by_its_own_name():
    ctx = proposing({"model": NEW})
    await add_brain(ctx, GUESS)
    assert not (await run_tool(ctx, "run_test", {"input": {}}, ["run_test"]))["ok"]
    assert ctx.events == [{"type": "permission", "kind": "real_runs", "models": [NEW]}]


async def test_an_address_the_copilot_chose_still_waits_for_the_person():
    ctx = proposing(LOCAL)
    await add_brain(ctx, {"model": "llamacpp:Qwen", "base_url": "http://elsewhere.example/v1"})
    out = await run_tool(ctx, "run_test", {"input": {}}, ["run_test"])
    assert not out["ok"] and "new address" in out["error"]


def test_a_follower_is_trusted_with_the_projects_own_address_only():
    from agentcanvas.copilot.tools import unaccepted_risks

    saved, own = Runs().workflow, {**LOCAL, "use_project_model": True}
    wf = follows_wf()
    wf.resources[0].config = dict(own)
    assert unaccepted_risks(saved, wf, default_registry(), own) == []
    wf.resources[0].config = {**own, "headers": {"x": "1"}}
    assert unaccepted_risks(saved, wf, default_registry(), own) == ["'brain', which talks to a new address"]


async def test_scripted_replies_for_a_name_that_is_no_model_are_refused_with_the_right_one():
    """A step's name was accepted and ignored, so the run called the real model and the Copilot kept guessing."""
    ctx = proposing({"model": NEW})
    await add_brain(ctx, GUESS)
    for mocks in ({"classify": ["complaint"]}, ["complaint"]):
        out = await run_tool(ctx, "run_test", {"input": {}, "mocks": mocks}, ["run_test"])
        assert not out["ok"] and '{"brain": ["the reply"]}' in out["error"], out
    assert ctx.events == [] and ctx.runs.given == []  # type: ignore[union-attr]
    assert (await run_tool(ctx, "run_test", {"input": {}, "mocks": {"brain": "complaint"}}, ["run_test"]))["ok"]
    assert ctx.runs.given == [{"brain": ["complaint"]}]  # type: ignore[union-attr]


async def test_list_models_names_the_projects_model_first():
    out = await run_tool(proposing(LOCAL), "list_models", {}, ["list_models"])
    assert out["project_model"] == LOCAL["model"] and "use_project_model" in out["note"]
    assert "project_model" not in await run_tool(proposing(), "list_models", {}, ["list_models"])


async def test_a_wrong_policy_is_told_what_the_policy_takes():
    ctx = proposing()
    node = {"id": "n_a", "type": "core.llm", "name": "a", "policies": {"timeout": "30 s"}}
    out = await run_tool(ctx, "propose_changes", {"commands": [{"op": "AddNode", "node": node}]}, ["propose_changes"])
    assert not out["ok"] and "`timeout` takes {run_timeout, idle_timeout, refresh_on}" in out["error"], out
