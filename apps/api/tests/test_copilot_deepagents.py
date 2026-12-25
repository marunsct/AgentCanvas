"""What the Deep Agents engine adds over the loop (product-plan-2026-10.md §2): text as it is generated, the agent's
plan as a live to-do list, the full workflow as a file, the whole conversation instead of the last 24 messages, and no
shell."""

from __future__ import annotations

import json
from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import Field
from test_copilot import ask, new_workflow, of

from agentcanvas.testing import DemoResources


class Streamer(BaseChatModel):
    """Scripted replies, streamed word by word; remembers the tools it was offered and the messages it was sent."""

    replies: list[AIMessage]
    offered: list[list[str]] = Field(default_factory=list)
    received: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "streamer"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Streamer:  # type: ignore[override]
        self.offered.append([getattr(t, "name", None) or t.get("name") or t["function"]["name"] for t in tools])
        return self

    def _reply(self, messages: list[BaseMessage]) -> AIMessage:
        self.received.append(list(messages))
        turn = sum(1 for m in messages if m.type == "ai" and m.response_metadata.get("streamer"))
        reply = self.replies[min(turn, len(self.replies) - 1)]
        return reply.model_copy(update={"response_metadata": {"streamer": True}})

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._reply(messages))])

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        reply = self._reply(messages)
        if reply.tool_calls:
            chunks = [{"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": i}
                      for i, c in enumerate(reply.tool_calls)]  # fmt: skip
            yield ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=chunks,
                                                             response_metadata={"streamer": True}))  # fmt: skip
            return
        words = reply.content.split(" ")
        for i, word in enumerate(words):
            piece = word if i == len(words) - 1 else word + " "
            yield ChatGenerationChunk(message=AIMessageChunk(content=piece, response_metadata={"streamer": True}))


def use(app, *replies: AIMessage | str) -> Streamer:
    model = Streamer(replies=[r if isinstance(r, AIMessage) else AIMessage(content=r) for r in replies])
    model.offered, model.received = [], []
    app.state.resources_factory = lambda thread_id, wf: DemoResources(overrides={"copilot": model})
    return model


def tool(name: str, call_id: str = "c1", **args) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


@pytest.fixture(autouse=True)
def deepagents(settings):
    settings.copilot_engine = "deepagents"


async def test_text_streams_and_the_plan_is_live(app, api_client):
    wf = (await new_workflow(api_client, template="ticket_triage"))["id"]
    todos = [
        {"content": "Read the workflow", "status": "completed"},
        {"content": "Explain it", "status": "in_progress"},
    ]
    model = use(app, tool("write_todos", todos=todos), "It sorts support tickets into three queues.")
    events = await ask(api_client, wf, "what does this do?", mode="ask")
    assert events[0]["engine"] == "deepagents"
    assert of(events, "todos")[0]["todos"] == todos  # the agent's plan, for the panel's checklist
    deltas = "".join(e["text"] for e in of(events, "text_delta"))
    assert len(of(events, "text_delta")) > 3 and deltas == "It sorts support tickets into three queues."
    assert of(events, "text")[-1]["text"] == deltas and events[-1]["type"] == "done"
    assert "execute" not in model.offered[0] and {"write_todos", "read_file", "get_workflow"} <= set(model.offered[0])
    assert "propose_changes" not in model.offered[0]  # Ask mode: the tools that change things are not offered
    convo = (await api_client.get(f"/v1/workflows/{wf}/copilot")).json()
    assert convo["messages"][-1] == {**convo["messages"][-1], "role": "assistant", "content": deltas}


async def test_the_full_workflow_is_a_file_and_the_whole_conversation_is_sent(app, api_client):
    wf = (await new_workflow(api_client, template="ticket_triage"))["id"]
    for i in range(30):  # more than the loop's 24-message window
        use(app, f"answer {i}")
        await ask(api_client, wf, f"question {i}", mode="ask")
    model = use(app, tool("read_file", file_path="/workflow.json"), "Read it.")
    events = await ask(api_client, wf, "read the whole workflow", mode="ask")
    assert of(events, "text")[-1]["text"] == "Read it."
    sent = model.received[0]
    assert sum(1 for m in sent if m.type == "human") == 31  # every earlier question, then this one
    read = [m for m in model.received[-1] if m.type == "tool"]
    assert read and '"n_' in read[0].content  # the file holds the workflow's nodes


@pytest.mark.parametrize("engine", ["loop", "deepagents"])
async def test_stop_keeps_what_was_said(engine):
    """Stop (or a dropped connection) ends the turn; the conversation keeps the part already said, marked stopped."""
    from agentcanvas.adapters import model_service
    from agentcanvas.adapters.langchain.copilot import DeepAgentTurn
    from agentcanvas.adapters.langchain.testing import scripted
    from agentcanvas.copilot.pack import build_pack
    from agentcanvas.copilot.service import CopilotTurn
    from agentcanvas.copilot.settings import ResolvedModel
    from agentcanvas.copilot.tools import ToolContext
    from agentcanvas.ir.models import Workflow
    from agentcanvas.registry import default_registry
    from agentcanvas.services.workflows import list_templates
    from agentcanvas.settings import Settings
    from agentcanvas.validation import validate

    registry, templates = default_registry(), list_templates(Settings())

    async def check(wf):
        return validate(wf, registry)

    first = AIMessage(content="Looking at it now.", tool_calls=[{"name": "get_workflow", "args": {}, "id": "c1"}])
    resources = DemoResources(overrides={"copilot": scripted(first, "All done.")})
    history: list = []
    turn = (CopilotTurn if engine == "loop" else DeepAgentTurn)(
        model_service(), resources, ResolvedModel(model="anthropic:claude-haiku-4-5", origin="test"),
        build_pack(registry, templates), ToolContext(Workflow(id="wf_t", name="t"), registry, templates, check),
        history=history, proposals=[], usage={}, token_cap=1_000_000, base_version=1,
    )  # fmt: skip
    events = turn.run("look at it", "ask")
    async for event in events:
        if event["type"] == "text":
            break  # the person presses Stop after the first words
    await events.aclose()
    assert history[0]["role"] == "user"
    assert history[-1]["role"] == "assistant" and history[-1]["stopped"] is True
    assert history[-1]["content"] == "Looking at it now."


async def test_skills_are_offered_and_read_on_demand(app, api_client):
    """The harness lists the skills (name and when to use them) in the prompt; the agent reads one's SKILL.md."""
    wf = (await new_workflow(api_client, template="ticket_triage"))["id"]
    model = use(app, tool("read_file", file_path="/skills/debug-a-run/SKILL.md"), "Done.")
    await ask(api_client, wf, "why did my last run fail?", mode="ask")
    system = next(m for m in model.received[0] if m.type == "system").content
    text = system if isinstance(system, str) else " ".join(b.get("text", "") for b in system if isinstance(b, dict))
    for name in ("debug-a-run", "human-approval", "answer-from-documents", "write-tests", "model-reliability"):
        assert name in text, name
    read = [m for m in model.received[-1] if m.type == "tool"]
    assert read and "reproduce_run" in read[0].content


async def test_a_side_question_goes_to_a_read_only_specialist(app, api_client):
    """`task` hands the question to the investigator, which has only read tools; its report comes back."""
    wf = (await new_workflow(api_client, template="ticket_triage"))["id"]
    # the main agent delegates; the investigator (same scripted model) looks at the problems and reports
    model = use(
        app,
        tool("task", subagent_type="investigator", description="why does the last run fail?"),
        tool("get_problems", "c2"),
        "The router has no failing case.",
        "The investigator found nothing wrong.",
    )
    events = await ask(api_client, wf, "why does it fail?", mode="ask")
    assert any(e["type"] == "tool" and e["name"] == "get_problems" for e in events)
    assert any(e["type"] == "tool" and e["name"] == "task" for e in events)
    offered_to_investigator = [
        o for o in model.offered if "get_run" in o and "propose_changes" not in o and "task" not in o
    ]
    assert offered_to_investigator, model.offered


# ---------------------------------------------- AIQ-12: the hardening the loop had (C1-C3, C7) ----
LOCAL = {"source": "separate", "model": "llamacpp:qwen3.6-35b"}  # the catalogue does not know it: 32k assumed


async def test_a_small_window_gets_the_slim_pack_and_shorter_tool_results(app, api_client):
    from agentcanvas.copilot.service import Budget

    assert (await api_client.put("/v1/projects/prj_default/copilot-settings", json=LOCAL)).status_code == 200
    wf = (await new_workflow(api_client, template="ticket_triage"))["id"]
    get = AIMessage(content="", tool_calls=[{"name": "get_template", "args": {"name": "ticket_triage"}, "id": "c1"}])
    model = use(app, get, "It is the triage template.")
    events = await ask(api_client, wf, "show me the template", mode="ask")
    assert of(events, "text")[-1]["text"] == "It is the triage template."
    system = str(model.received[0][0].content)
    assert "# Blocks (index)" in system and "Example, the" not in system  # the slim pack, as the loop sends
    result = next(m for m in model.received[-1] if m.type == "tool" and m.name == "get_template")
    assert len(str(result.content)) <= Budget(32_000).result + 200


async def test_a_model_call_that_does_not_answer_ends_the_turn(app, api_client, monkeypatch):
    from test_copilot_weak_models import slow

    from agentcanvas.copilot import service

    monkeypatch.setattr(service, "CALL_TIMEOUT_S", 0.2)
    monkeypatch.setattr(service, "LOCAL_CALL_TIMEOUT_S", 0.3)
    wf = (await new_workflow(api_client, template="ticket_triage"))["id"]
    model = slow(app, 5)
    events = await ask(api_client, wf, "hi", mode="ask")
    assert len(model.calls) == 2 and "did not answer within" in of(events, "error")[0]["message"], events
    assert events[-1]["type"] == "done"
    assert (await api_client.put("/v1/projects/prj_default/copilot-settings", json=LOCAL)).status_code == 200
    model = slow(app, 5)
    events = await ask(api_client, wf, "hi", mode="ask")
    assert len(model.calls) == 1 and "busy with other requests" in of(events, "error")[0]["message"], events
