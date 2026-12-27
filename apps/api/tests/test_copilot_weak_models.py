"""The Copilot on weak and local models (product review 2026-12-23, C1-C3, C7, C8): tool calls it cannot read, empty
replies, a context that must fit a small window, and slow model calls. The loop engine (the default); the model is
scripted (`script`): reply n answers the n-th model call of a turn."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from test_copilot import GREETER, SETTINGS, ask, call, new_workflow, of, script

from agentcanvas.adapters.langchain.testing import DemoResources, ToolFakeModel
from agentcanvas.copilot import service
from agentcanvas.copilot.pack import build_pack
from agentcanvas.copilot.service import COMPACTED, CopilotTurn, compact
from agentcanvas.copilot.settings import ResolvedModel
from agentcanvas.copilot.tools import MAX_RESULT, ToolContext, result_text, run_tool
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import default_registry
from agentcanvas.services.workflows import list_templates
from agentcanvas.settings import Settings
from agentcanvas.validation import validate


@pytest.fixture(autouse=True)
async def copilot_model(api_client):
    r = await api_client.put(SETTINGS, json={"source": "separate", "model": "anthropic:claude-haiku-4-5"})
    assert r.status_code == 200, r.text


class Recording(ToolFakeModel):
    """A scripted model that keeps the messages of every call it answers."""

    seen: list[Any]

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        return await super()._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)


def recorded(app, *replies: AIMessage | str | dict) -> list[list[Any]]:
    """Like `script`, and returns the messages each model call was sent."""
    script(app, *replies)
    scripted_model = app.state.resources_factory("t", None)._overrides["copilot"]
    model = Recording(messages=scripted_model.messages, disable_streaming=True, seen=[])
    app.state.resources_factory = lambda thread_id, wf: DemoResources(overrides={"copilot": model})
    return model.seen  # pydantic copies a list it is given


def broken(name: str, raw: str, call_id: str = "bad_1") -> AIMessage:
    """A reply whose tool call's arguments are not JSON, as LangChain's provider integrations hand it over."""
    return AIMessage(
        content="", invalid_tool_calls=[{"name": name, "args": raw, "id": call_id, "error": "Expecting ',' delimiter"}]
    )


async def test_a_tool_call_with_broken_json_is_sent_back_and_the_model_tries_again(app, api_client):
    wf_id = (await new_workflow(api_client))["id"]
    seen = recorded(
        app,
        broken("propose_changes", '{"summary": "greeter", "commands": [{"op": "AddNode" "node": {}}]}'),
        call("propose_changes", summary="Add a greeter", commands=GREETER),
        "I added a greeter.",
    )
    events = await ask(api_client, wf_id, "make a greeter")
    tools = of(events, "tool")
    assert [(t["name"], t["ok"]) for t in tools] == [("propose_changes", False), ("propose_changes", True)]
    assert "not valid JSON" in tools[0]["error"]
    assert of(events, "proposal") and not of(events, "error")
    # the second call saw its broken call answered with what was wrong, so it could send it again
    told = [m for m in seen[1] if m.type == "tool"]
    assert told and "not valid JSON" in told[0].content and "Expecting ',' delimiter" in told[0].content
    assert of(events, "text")[-1]["text"] == "I added a greeter."


async def test_a_model_that_keeps_sending_broken_calls_is_stopped_with_a_clear_error(app, api_client):
    wf_id = (await new_workflow(api_client))["id"]
    script(app, *[broken("get_workflow", "{oops", f"bad_{i}") for i in range(8)])
    events = await ask(api_client, wf_id, "look")
    assert len(of(events, "tool")) == 4  # the first try and three more
    assert "not valid JSON" in of(events, "error")[0]["message"] and events[-1]["type"] == "done"


async def test_an_empty_reply_is_asked_again_then_reported(app, api_client):
    wf_id = (await new_workflow(api_client))["id"]
    script(app, "", "Hello! What should we build?")
    events = await ask(api_client, wf_id, "hi")
    assert of(events, "text")[-1]["text"] == "Hello! What should we build?" and not of(events, "error")

    script(app, "", "", "", "", "")
    events = await ask(api_client, wf_id, "hi")
    [error] = of(events, "error")
    assert "empty reply" in error["message"] and events[-1]["type"] == "done"


# ------------------------------------------------------------- C2, C3, C8: fitting a small context window ----
LOCAL = {"source": "separate", "model": "llamacpp:qwen3.6-35b"}  # the catalogue does not know it: 32k assumed


def system_of(call: list[Any]) -> list[str]:
    return [m.content if isinstance(m.content, str) else m.content[0]["text"] for m in call if m.type == "system"]


def test_the_slim_pack_is_a_fraction_of_the_full_one_and_still_names_every_block():
    registry = default_registry()
    pack = build_pack(registry, list_templates(Settings(env="test")))
    assert len(pack.slim) < len(pack.text) // 3
    for m in registry.all():
        assert f"`{m.type}`" in pack.slim
    assert "ticket_triage" in pack.slim and "get_block" in pack.slim
    assert "```json" not in pack.slim  # no example templates


async def test_a_local_model_gets_the_slim_pack_in_one_system_message(app, api_client):
    """A 32k local model gets the slim pack, in a single system message (some local chat templates take only one);
    a catalogue model with a large window gets the full pack, cached apart from the turn's context."""
    wf_id = (await new_workflow(api_client, template="ticket_triage"))["id"]
    seen = recorded(app, "Hi.")
    await ask(api_client, wf_id, "hi", mode="ask")
    full = system_of(seen[0])
    assert len(full) == 2 and "Example, the `ticket_triage` template" in full[0]

    assert (await api_client.put(SETTINGS, json=LOCAL)).status_code == 200
    seen = recorded(app, "Hi.")
    await ask(api_client, wf_id, "hi", mode="ask")
    [slim] = system_of(seen[0])
    assert "# Blocks (index)" in slim and "Example, the" not in slim and "<workflow>" in slim
    assert sum(len(str(m.content)) for m in seen[0]) < 32_000 * 3

    # a local server with a larger context, said in the settings: the full pack again
    assert (await api_client.put(SETTINGS, json={**LOCAL, "context_tokens": 200_000})).status_code == 200
    seen = recorded(app, "Hi.")
    await ask(api_client, wf_id, "hi", mode="ask")
    [one] = system_of(seen[0])
    assert "Example, the `ticket_triage` template" in one


def test_history_and_the_workflow_are_fitted_to_the_window():
    registry = default_registry()
    pack = build_pack(registry, list_templates(Settings(env="test")))
    nodes = [
        {"id": f"n_{i}", "type": "core.llm", "name": f"step_{i}", "config": {"prompt": "x" * 2_000, "output": "o"}}
        for i in range(60)
    ]
    wf = Workflow.model_validate({"id": "wf_big", "name": "big", "nodes": nodes})
    history = [{"role": ("user", "assistant")[i % 2], "content": f"message {i} " + "y" * 9_000} for i in range(24)]

    async def check(w: Workflow):
        return []

    ctx = ToolContext(wf, registry, {}, check)
    turn = CopilotTurn(
        None, None, ResolvedModel(model="llamacpp:qwen", origin="test"), pack, ctx, history=history, proposals=[],
        usage={}, token_cap=1_000_000, base_version=1,
    )  # fmt: skip
    msgs = turn._messages("hello", "build")
    assert sum(len(m["content"]) for m in msgs) < turn.budget.chars * 0.6
    assert msgs[-1]["content"] == "hello" and "message 23" in msgs[-2]["content"]  # the newest earlier ones stay
    assert "get_workflow with node_ids or offset" in msgs[1]["content"]
    assert ctx.result_limit < MAX_RESULT


def test_older_tool_results_are_left_out_first_when_the_turn_grows():
    msgs: list[dict[str, Any]] = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    for i in range(3):
        msgs.append({"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "name": "x", "args": {}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": f"result {i} " + "z" * 5_000})
    compact(msgs, [], 8_000)
    assert [m["content"][:8] for m in msgs if m["role"] == "tool"] == [COMPACTED[:8], COMPACTED[:8], "result 2"]


async def test_get_workflow_pages_a_large_workflow_instead_of_cutting_its_json():
    nodes = [
        {"id": f"n_{i}", "type": "core.llm", "name": f"step_{i}", "config": {"prompt": "p" * 400, "output": "o"}}
        for i in range(40)
    ]
    edges = [
        {"id": f"e_{i}", "kind": "flow", "source": {"node": f"n_{i}"}, "target": {"node": f"n_{i + 1}"}}
        for i in range(39)
    ]
    wf = Workflow.model_validate({"id": "wf_big", "name": "big", "nodes": nodes, "edges": edges})

    async def check(w: Workflow):
        return validate(w, default_registry())

    ctx = ToolContext(wf, default_registry(), {}, check, result_limit=6_000)
    allowed = ["get_workflow"]
    outline = await run_tool(ctx, "get_workflow", {}, allowed)
    assert "outline" in outline and len(outline["outline"]["blocks"]) == 40 and "node_ids" in outline["note"]
    assert "e_3: n_3 -> n_4" in outline["outline"]["arrows"]

    two = await run_tool(ctx, "get_workflow", {"node_ids": ["n_5", "step_6", "n_nope"]}, allowed)
    assert [b["id"] for b in two["blocks"]] == ["n_5", "n_6"] and two["missing"] == ["n_nope"]
    assert {e["id"] for e in two["arrows"]} == {"e_4", "e_5", "e_6"}

    seen, offset = [], 0
    while offset is not None:
        page = await run_tool(ctx, "get_workflow", {"offset": offset}, allowed)
        text = result_text(page, ctx.result_limit)
        assert len(text) <= ctx.result_limit and json.loads(text)["blocks"]
        seen += [b["id"] for b in page["blocks"]]
        offset = page.get("next_offset")
    assert seen == [f"n_{i}" for i in range(40)]


def test_a_tool_result_too_long_stays_valid_json_and_says_what_was_left_out():
    result = {"ok": True, "content": "a" * 30_000, "runs": [{"id": f"run_{i}", "error": "b" * 300} for i in range(200)]}
    text = result_text(result, 4_000)
    doc = json.loads(text)
    assert len(text) <= 4_000 and doc["ok"] is True
    assert doc["content"].endswith("…(cut)")
    shown = len(doc["runs"]) - 1
    assert doc["runs"][-1] == f"…({200 - shown} more left out)"


class Overflowing(ToolFakeModel):
    """Refuses a request larger than `room` characters as a llama.cpp server does, then answers from its script."""

    room: int
    seen: list[Any]

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
        if sum(len(str(m.content)) for m in messages) > self.room:
            raise ValueError("Error code: 400 - the request exceeds the available context size, try increasing it")
        return await super()._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)


async def test_a_context_overflow_is_trimmed_and_tried_once_more(app, api_client):
    assert (await api_client.put(SETTINGS, json={**LOCAL, "context_tokens": 200_000})).status_code == 200
    wf_id = (await new_workflow(api_client, template="ticket_triage"))["id"]
    model = Overflowing(messages=iter([AIMessage(content="Fits now.")]), disable_streaming=True, room=40_000, seen=[])
    app.state.resources_factory = lambda thread_id, wf: DemoResources(overrides={"copilot": model})
    events = await ask(api_client, wf_id, "hi", mode="ask")
    assert of(events, "text")[-1]["text"] == "Fits now." and not of(events, "error")
    assert len(model.seen) == 2 and "# Blocks (index)" in system_of(model.seen[1])[0]

    model = Overflowing(messages=iter([AIMessage(content="never")]), disable_streaming=True, room=100, seen=[])
    events = await ask(api_client, wf_id, "hi", mode="ask")
    [error] = of(events, "error")
    assert "context window" in error["message"] and "200,000" in error["message"] and len(model.seen) == 2


# ------------------------------------------------------------- C9: propose_changes says what a command is ----
def test_propose_changes_carries_the_commands_real_schema():
    from typing import get_args

    import jsonschema

    from agentcanvas.copilot.tools import TOOLS
    from agentcanvas.ir.commands import Command

    items = TOOLS["propose_changes"].parameters["properties"]["commands"]["items"]
    ops = {v["properties"]["op"]["enum"][0] for v in items["anyOf"]}
    assert ops == {c.model_fields["op"].default for c in get_args(get_args(Command)[0])}
    text = json.dumps(items)
    assert "$ref" not in text and len(text) < 8_000  # inlined, and small enough for a local model's context
    for cmd in [*GREETER, {"op": "UpdateMeta", "framework": "crewai"}]:
        jsonschema.validate(cmd, items)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"op": "AddNode", "node": {"id": "n_x"}}, items)  # no type or name


# ------------------------------------------------------------- C7: slow models, streaming, the lease ----
class Slow(ToolFakeModel):
    """Says its words one by one after `delay` seconds; counts its calls."""

    delay: float
    calls: list[int]

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        from langchain_core.messages import AIMessageChunk
        from langchain_core.outputs import ChatGenerationChunk

        self.calls.append(1)
        await asyncio.sleep(self.delay)
        for word in ("Here ", "it ", "is."):
            yield ChatGenerationChunk(message=AIMessageChunk(content=word))


def slow(app, delay: float) -> Slow:
    model = Slow(messages=iter([]), delay=delay, calls=[])
    app.state.resources_factory = lambda thread_id, wf: DemoResources(overrides={"copilot": model})
    return model


async def test_the_loop_streams_its_text_as_it_is_written(app, api_client):
    wf_id = (await new_workflow(api_client, template="ticket_triage"))["id"]
    slow(app, 0)
    events = await ask(api_client, wf_id, "hi", mode="ask")
    assert [e["text"] for e in of(events, "text_delta")] == ["Here ", "it ", "is."]
    assert of(events, "text")[-1]["text"] == "Here it is."


async def test_a_cloud_model_that_does_not_answer_in_time_is_asked_once_more(app, api_client, monkeypatch):
    monkeypatch.setattr(service, "CALL_TIMEOUT_S", 0.2)
    wf_id = (await new_workflow(api_client, template="ticket_triage"))["id"]
    model = slow(app, 5)
    events = await ask(api_client, wf_id, "hi", mode="ask")
    assert len(model.calls) == 2 and "did not answer within" in of(events, "error")[0]["message"]


async def test_a_local_model_is_given_long_and_never_asked_twice(app, api_client, monkeypatch):
    """A local server queues requests: a second one would only wait behind the first."""
    assert service.LOCAL_CALL_TIMEOUT_S >= 600
    monkeypatch.setattr(service, "CALL_TIMEOUT_S", 0.05)
    monkeypatch.setattr(service, "LOCAL_CALL_TIMEOUT_S", 0.3)
    assert (await api_client.put(SETTINGS, json=LOCAL)).status_code == 200
    wf_id = (await new_workflow(api_client, template="ticket_triage"))["id"]
    model = slow(app, 0.1)  # longer than a cloud model's limit, well within a local one's
    assert of(await ask(api_client, wf_id, "hi", mode="ask"), "text")[-1]["text"] == "Here it is."
    model = slow(app, 5)
    events = await ask(api_client, wf_id, "hi", mode="ask")
    assert len(model.calls) == 1 and "busy with other requests" in of(events, "error")[0]["message"]


class Sleeper(ToolFakeModel):
    """Answers only after `delay` seconds."""

    delay: float

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        await asyncio.sleep(self.delay)
        return await super()._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)


async def test_code_help_and_ask_about_runs_end_a_call_that_does_not_answer(app, api_client, monkeypatch):
    """AIQ-12: they had no time limit, so a model that never answered held the request (and a server worker)."""
    monkeypatch.setattr(service, "CALL_TIMEOUT_S", 0.2)
    wf_id = (await new_workflow(api_client, template="ticket_triage"))["id"]
    model = Sleeper(messages=iter([AIMessage(content="late")] * 4), delay=5)
    app.state.resources_factory = lambda thread_id, wf: DemoResources(overrides={"copilot": model})
    started = asyncio.get_running_loop().time()
    r = await api_client.post(
        f"/v1/workflows/{wf_id}/copilot/code", json={"action": "explain", "path": "scripts/a.py", "content": "x=1"}
    )
    assert r.status_code == 422 and "did not answer within" in r.json()["detail"], r.text
    r = await api_client.post("/v1/projects/prj_default/runs/ask", json={"question": "failed runs"})
    assert r.status_code == 200 and "did not answer within" in r.json()["error"], r.text
    assert asyncio.get_running_loop().time() - started < 4  # neither waited for the model


async def test_a_long_turn_keeps_renewing_its_lease(app, api_client, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from agentcanvas.api.v1 import copilot as copilot_api
    from agentcanvas.db.models import CopilotConversation

    monkeypatch.setattr(copilot_api, "LEASE", timedelta(seconds=1))
    monkeypatch.setattr(copilot_api, "RENEW_S", 0.1)
    wf_id = (await new_workflow(api_client, template="ticket_triage"))["id"]
    slow(app, 2.5)
    sending = asyncio.create_task(ask(api_client, wf_id, "hi", mode="ask"))
    await asyncio.sleep(1.8)  # past the first lease
    busy = await api_client.post(f"/v1/workflows/{wf_id}/copilot/messages", json={"text": "again", "mode": "ask"})
    assert busy.status_code == 409, busy.text
    conv_id = (await api_client.get(f"/v1/workflows/{wf_id}/copilot")).json()["id"]
    async with app.state.db.sessionmaker() as s:
        until = (await s.get(CopilotConversation, conv_id)).busy_until  # type: ignore[union-attr]
    assert until is not None and until.replace(tzinfo=UTC) > datetime.now(UTC)
    events = await asyncio.wait_for(sending, 10)
    assert of(events, "text")[-1]["text"] == "Here it is."
    async with app.state.db.sessionmaker() as s:  # given back when the turn ends
        assert (await s.get(CopilotConversation, conv_id)).busy_until is None  # type: ignore[union-attr]


async def test_a_list_sent_as_a_string_of_json_is_read():
    """A local model (Qwen) quoted its whole list of commands: it was refused as "send a non-empty list", sent the
    same way again, and the turn ran out of steps."""
    from agentcanvas.copilot.tools import ToolContext, run_tool
    from agentcanvas.ir.models import Workflow
    from agentcanvas.registry import default_registry

    async def check(_wf):
        return []

    ctx = ToolContext(Workflow(id="wf_q", name="q"), default_registry(), {}, check)
    commands = [{"op": "UpdateMeta", "name": "Triage"}]
    out = await run_tool(ctx, "propose_changes", {"commands": json.dumps(commands)}, ["propose_changes"])
    assert out["ok"] and ctx.workflow.name == "Triage", out
    out = await run_tool(ctx, "propose_changes", {"commands": '[{"op": "UpdateMeta", '}, ["propose_changes"])
    assert not out["ok"] and "`commands` is not valid JSON" in out["error"] and "<HERE>" in out["error"], out


async def test_disconnecting_what_removing_a_block_took_away_is_no_error():
    from agentcanvas.copilot.tools import ToolContext, run_tool
    from agentcanvas.ir.models import Workflow
    from agentcanvas.registry import default_registry

    async def check(_wf):
        return []

    node = {"id": "n_a", "type": "core.set", "name": "a", "config": {}}
    edge = {"id": "e_a", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_a"}}
    wf = Workflow.model_validate({"id": "wf_q", "name": "q", "nodes": [node], "edges": [edge]})
    ctx = ToolContext(wf, default_registry(), {}, check)
    tidy = [{"op": "RemoveNode", "id": "n_a"}, {"op": "Disconnect", "id": "e_a"}]
    out = await run_tool(ctx, "propose_changes", {"commands": tidy}, ["propose_changes"])
    assert out["ok"] and out["applied"] == 1 and not ctx.workflow.edges, out
    out = await run_tool(ctx, "propose_changes", {"commands": [{"op": "Disconnect", "id": "e_x"}]}, ["propose_changes"])
    assert not out["ok"] and "unknown edge" in out["error"], out  # one that never was still is


def _proposed(nodes: list[dict[str, Any]], edges: list[tuple[str, str]], **more: Any) -> dict[str, str]:
    """name -> io of each field, as a proposal of these steps leaves them (all `inout` but the message)."""
    from agentcanvas.copilot.asked import results_not_questions
    from agentcanvas.ir.commands import apply_batch, parse_commands

    async def check(_wf):
        return []

    channels = [{"name": "message", "io": "in"}, *({"name": n} for n in ("category", "reply"))]
    commands = [
        {"op": "SetChannels", "channels": more.get("channels", channels)},
        *({"op": "AddNode", "node": n} for n in nodes),
        *(
            {
                "op": "Connect",
                "edge": {"id": f"e_{a}_{b}", "kind": "flow", "source": {"node": a}, "target": {"node": b}},
            }
            for a, b in edges
        ),
    ]
    before = Workflow(id="wf_q", name="q")
    working, _ = apply_batch(before, parse_commands(commands))
    ctx = ToolContext(working, default_registry(), {}, check)
    ctx.proposal.commands, ctx.proposal.tests = commands, more.get("tests", [])
    results_not_questions(ctx, before)
    accepted, _ = apply_batch(before, parse_commands(ctx.proposal.commands))
    assert accepted.state == ctx.workflow.state  # what is shown is what accepting it saves
    return {c.name: c.io for c in accepted.state.channels}


def _set(key: str, field: str, value: str, **more: Any) -> dict[str, Any]:
    return {"id": f"n_{key}", "type": "core.set", "name": key, "config": {"values": {field: value}}, **more}


SORT = _set("sort", "category", "{{ state.message }}")
ANSWER = _set("answer", "reply", "{{ state.category }}")
LINE = [("START", "n_sort"), ("n_sort", "n_answer"), ("n_answer", "END")]


def test_a_field_that_a_step_fills_is_not_asked_of_the_person():
    """The run form asked for the category the AI was about to work out: `inout` is the default."""
    assert _proposed([SORT, ANSWER], LINE) == {"message": "in", "category": "out", "reply": "out"}


def test_a_field_whose_given_value_can_matter_is_still_asked_for():
    # read before it is filled (a loop's first round), or on a way around the step that fills it
    first = _proposed([ANSWER, SORT], [("START", "n_answer"), ("n_answer", "n_sort"), ("n_sort", "END")])
    assert first["category"] == "inout"
    beside = _proposed([SORT, ANSWER], [("START", "n_sort"), ("START", "n_answer"), ("n_answer", "END")])
    assert beside["category"] == "inout"
    # the step that fills it is off, or may fail on to the one that reads it
    assert _proposed([{**SORT, "disabled": True}, ANSWER], LINE)["category"] == "inout"
    failing = {**SORT, "policies": {"error_route": "n_answer"}}
    assert _proposed([failing, ANSWER], LINE)["category"] == "inout"
    # it starts from a value, or a saved test gives it one
    channels = [{"name": "message", "io": "in"}, {"name": "category", "default": "other"}, {"name": "reply"}]
    assert _proposed([SORT, ANSWER], LINE, channels=channels)["category"] == "inout"
    assert _proposed([SORT, ANSWER], LINE, tests=[{"input": {"category": "x"}}])["category"] == "inout"
    checked = [{"input": {"message": "x"}, "expect": {"category": "y"}}]  # looked at, not given
    assert _proposed([SORT, ANSWER], LINE, tests=checked)["category"] == "out"


async def test_a_new_model_without_a_key_is_refused_once_when_the_project_has_its_own():
    """The local model wrote a Claude model into one step: the accepted workflow failed its first run on a key."""
    from agentcanvas.validation.engine import warning

    async def check(wf):
        return [
            warning("W033", f"'{r.name}' needs ANTHROPIC_API_KEY", node_id=r.id)
            for r in wf.resources if str(r.config.get("model")).startswith("anthropic:")
        ]  # fmt: skip

    def add(key: str) -> dict[str, Any]:
        block = {"id": f"r_{key}", "type": "model.chat", "name": key, "config": {"model": "anthropic:claude-haiku-4-5"}}
        return {"commands": [{"op": "AddResource", "resource": block}]}

    ctx = ToolContext(Workflow(id="wf_q", name="q"), default_registry(), {}, check, project_model={"model": "ollama:q"})
    out = await run_tool(ctx, "propose_changes", add("a"), ["propose_changes"])
    assert not out["ok"] and "`ollama:q`" in out["error"] and not ctx.workflow.resources, out
    out = await run_tool(ctx, "propose_changes", add("a"), ["propose_changes"])
    assert out["ok"] and len(ctx.workflow.resources) == 1, out  # sent again: the person named it
    ctx = ToolContext(Workflow(id="wf_q", name="q"), default_registry(), {}, check)  # no model of its own to use
    assert (await run_tool(ctx, "propose_changes", add("a"), ["propose_changes"]))["ok"]


async def test_a_turn_that_says_done_and_proposed_nothing_is_asked_once_more(app, api_client):
    """6 of 32 turns with a local model: "Done, accept the proposal", with no proposal there."""
    wf_id = (await new_workflow(api_client))["id"]
    seen = recorded(
        app, "Done. Accept the proposal.", call("propose_changes", summary="Add a greeter", commands=GREETER), "Added."
    )
    events = await ask(api_client, wf_id, "make a greeter")
    assert of(events, "proposal") and not of(events, "error")
    assert seen[1][-1].content == service.NUDGE_NOTHING
    last = (await api_client.get(f"/v1/workflows/{wf_id}/copilot")).json()["messages"][-1]
    assert "unchanged" not in last


async def test_an_answer_to_a_question_is_kept_and_says_that_nothing_was_proposed(app, api_client):
    wf_id = (await new_workflow(api_client))["id"]
    seen = recorded(app, "It greets people.", "As I said, it greets people.")
    events = await ask(api_client, wf_id, "what does it do?")
    assert [t["text"] for t in of(events, "text")] == ["It greets people."] and len(seen) == 2
    assert "As I said" not in "".join(t["text"] for t in of(events, "text_delta"))
    last = (await api_client.get(f"/v1/workflows/{wf_id}/copilot")).json()["messages"][-1]
    assert last["content"] == "It greets people." and last["unchanged"] is True


async def test_a_question_back_to_the_person_is_an_answer(app, api_client):
    wf_id = (await new_workflow(api_client))["id"]
    seen = recorded(app, "Who should get the e-mail?", "Never asked for.")
    await ask(api_client, wf_id, "send an e-mail every morning")
    assert len(seen) == 1
    last = (await api_client.get(f"/v1/workflows/{wf_id}/copilot")).json()["messages"][-1]
    assert "unchanged" not in last


async def test_asking_once_more_cannot_spoil_an_answer(app, api_client):
    wf_id = (await new_workflow(api_client))["id"]
    script(app, "It greets people.")  # the second call fails: the script has no more replies
    events = await ask(api_client, wf_id, "what does it do?")
    assert not of(events, "error") and of(events, "text")[-1]["text"] == "It greets people."
