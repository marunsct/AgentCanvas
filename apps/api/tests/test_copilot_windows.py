"""The Copilot and a model's context window (AIQ-12): an Ollama server is asked for the window the Copilot fits its
requests into (it otherwise serves a few thousand tokens and drops the start of the request without a word), and a
window of 16k tokens or less, too small for a turn, is said up front instead of failing after a model call."""

from __future__ import annotations

from typing import Any

import pytest
from test_copilot import SETTINGS, ask, new_workflow, of, script
from test_model_errors import Failing

from agentcanvas.adapters.langchain.nodes import chat_model_args
from agentcanvas.adapters.langchain.testing import DemoResources
from agentcanvas.copilot.service import DEFAULT_WINDOW, sized, window_problem
from agentcanvas.copilot.settings import ResolvedModel
from agentcanvas.registry import default_registry

OLLAMA = {"source": "separate", "model": "ollama:qwen3-coder"}


def test_ollama_is_asked_for_the_window_the_turn_is_fitted_to():
    registry = default_registry()
    plain = sized(ResolvedModel(model="ollama:qwen3-coder", origin="t"), registry)
    assert plain.config["num_ctx"] == DEFAULT_WINDOW
    told = sized(ResolvedModel(model="ollama:qwen3-coder", origin="t", context_tokens=65_536), registry)
    assert told.config["num_ctx"] == 65_536
    own = sized(ResolvedModel(model="ollama:qwen3-coder", origin="t", config={"num_ctx": 8192}), registry)
    assert own.config["num_ctx"] == 8192  # the model's own setting stays
    cloud = sized(ResolvedModel(model="anthropic:claude-haiku-4-5", origin="t"), registry)
    assert "num_ctx" not in cloud.config
    # and it reaches Ollama's client as its own setting
    assert chat_model_args("ollama:qwen3-coder", {"num_ctx": 32_000}, {})[1]["num_ctx"] == 32_000


def test_a_small_window_is_named():
    assert window_problem(32_000) is None and window_problem(16_001) is None
    problem = window_problem(16_000)
    assert problem and "16,000 tokens" in problem and "Copilot settings" in problem


async def test_every_copilot_call_to_ollama_carries_the_window(app, api_client, monkeypatch):
    assert (await api_client.put(SETTINGS, json={**OLLAMA, "context_tokens": 40_000})).status_code == 200
    wf_id = (await new_workflow(api_client, template="ticket_triage"))["id"]
    configs: list[dict[str, Any]] = []
    real = app.state.models.chat

    async def chat(resources, model, messages, tools, usage=None, config=None, **kw):
        configs.append(dict(config or {}))
        return await real(resources, model, messages, tools, usage=usage, config=config, **kw)

    monkeypatch.setattr(app.state.models, "chat", chat)
    script(app, "Hi.")
    assert of(await ask(api_client, wf_id, "hi", mode="ask"), "text")[-1]["text"] == "Hi."
    script(app, "It reads the ticket.")
    r = await api_client.post(
        f"/v1/workflows/{wf_id}/copilot/code", json={"action": "explain", "path": "scripts/a.py", "content": "x=1"}
    )
    assert r.status_code == 200, r.text
    script(app, "None matched.")
    r = await api_client.post("/v1/projects/prj_default/runs/ask", json={"question": "failed runs"})
    assert r.status_code == 200, r.text
    assert [c.get("num_ctx") for c in configs] == [40_000, 40_000, 40_000]


@pytest.mark.parametrize("engine", ["loop", "deepagents"])
async def test_a_window_too_small_is_said_before_any_model_call(app, api_client, settings, engine):
    settings.copilot_engine = engine
    assert (await api_client.put(SETTINGS, json={**OLLAMA, "context_tokens": 12_000})).status_code == 200
    wf_id = (await new_workflow(api_client, template="ticket_triage"))["id"]
    conv = (await api_client.get(f"/v1/workflows/{wf_id}/copilot")).json()
    assert conv["model"]["model"] == "ollama:qwen3-coder" and "too small" in conv["model"]["problem"]
    model = Failing(error=AssertionError("the model must not be called"))
    app.state.resources_factory = lambda thread_id, wf: DemoResources(overrides={"copilot": model})
    events = await ask(api_client, wf_id, "hi", mode="ask")
    assert [e["type"] for e in events] == ["start", "error", "done"], events
    assert "12,000 tokens" in events[1]["message"]
    assert (await api_client.put(SETTINGS, json={**OLLAMA, "context_tokens": 32_000})).status_code == 200
    assert (await api_client.get(f"/v1/workflows/{wf_id}/copilot")).json()["model"]["problem"] is None
