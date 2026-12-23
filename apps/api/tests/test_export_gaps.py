"""What an export to another framework would get wrong or leave out (product review 2026-12-23, A2-A4): said in the
Problems list (P009-P011) and the Copilot's export plan, not only in GAPS.md inside the zip."""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any

import pytest

from agentcanvas.adapters import framework_adapter
from agentcanvas.copilot.tools import ToolContext, run_tool
from agentcanvas.errors import InvalidInput
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import adapters, default_registry
from agentcanvas.services.workflows import list_templates
from agentcanvas.settings import Settings
from agentcanvas.validation import validate

FLOW = {"id": "e1", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_agent"}}
END = {"id": "e2", "kind": "flow", "source": {"node": "n_agent"}, "target": {"node": "END"}}
WIRE = {"id": "w1", "kind": "wiring", "source": {"node": "r_model"}, "target": {"node": "n_agent", "port": "model"}}


def _wf(framework: str, model: dict[str, Any], agent: dict[str, Any] | None = None, **settings: Any) -> Workflow:
    channels: list[dict[str, Any]] = [{"name": "messages", "type": {"type": "array"}, "reducer": "add_messages"}]
    if (agent or {}).get("response_format"):
        channels.append({"name": "structured_response", "type": {"type": "object"}})
    return Workflow.model_validate({
        "id": "wf_gaps", "name": "Gaps", "framework": framework, "state": {"channels": channels},
        "settings": settings,
        "resources": [{"id": "r_model", "type": "model.chat", "name": "model", "config": model}],
        "nodes": [{"id": "n_agent", "type": "core.agent", "name": "support",
                   "config": {"system_prompt": "Help.", **(agent or {})}}],
        "edges": [FLOW, END, WIRE],
    })  # fmt: skip


def _codes(wf: Workflow) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for d in validate(wf, default_registry()):
        out.setdefault(d.code, []).append(d.message)
    return out


def _host(zipped: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(zipped)) as z:
        return next(z.read(n).decode() for n in z.namelist() if n.endswith("/host.py"))


@pytest.mark.parametrize("framework", ["openai_agents", "pydantic_ai"])
def test_a_model_the_openai_api_cannot_reach_stops_the_export_instead_of_pointing_at_localhost(framework):
    """A2: Bedrock, Azure and Vertex models were exported to http://localhost:8000/v1 without a word."""
    bedrock = _wf(framework, {"model": "bedrock_converse:anthropic.claude-sonnet", "region": "us-east-1"})
    [warned] = _codes(bedrock)["P009"]
    assert "'bedrock_converse'" in warned and "export stops" in warned
    with pytest.raises(
        InvalidInput, match=r"P009 .*'model' uses 'bedrock_converse:anthropic.claude-sonnet'.*LangGraph"
    ):
        framework_adapter(framework).package(bedrock)

    azure = _wf(framework, {"model": "azure_openai:gpt-5-mini"})
    assert "P009" in _codes(azure)
    with pytest.raises(InvalidInput, match=r"P009 .*Base URL"):
        framework_adapter(framework).package(azure)
    proxied = _wf(framework, {"model": "azure_openai:gpt-5-mini", "base_url": "http://proxy:4000/v1"})
    assert "P009" not in _codes(proxied)
    _, zipped = framework_adapter(framework).package(proxied)
    assert "http://proxy:4000/v1" in _host(zipped) and "localhost:8000" not in _host(zipped)

    assert "P009" not in _codes(_wf("langchain", {"model": "bedrock_converse:anthropic.claude-sonnet"}))


@pytest.mark.parametrize("framework", ["crewai", "google_adk", "mastra"])
def test_flows_that_reach_models_over_the_openai_api_warn_before_the_export_stops_and_ignore_dropped_backups(framework):
    """Their flows build every model as `openai/<model>` at the block's address: a Bedrock model stopped the export
    (P009) with no warning beforehand, and so did a Bedrock *backup*, which these exports leave out anyway (P011)."""
    bedrock = {"model": "bedrock_converse:anthropic.claude-sonnet", "region": "us-east-1"}
    assert "P009" in _codes(_wf(framework, bedrock))
    with pytest.raises(InvalidInput, match="P009"):
        framework_adapter(framework).package(_wf(framework, bedrock))
    backup = _wf(framework, {"model": "openai:gpt-5.5", "fallbacks": ["bedrock_converse:anthropic.claude-sonnet"]})
    codes = _codes(backup)
    assert "P009" not in codes and any("backup models" in m for m in codes["P011"])
    framework_adapter(framework).package(backup)  # exports, without its backups


@pytest.mark.parametrize("framework", ["pydantic_ai", "strands", "openai_agents", "crewai"])
def test_structured_output_a_framework_cannot_take_is_a_warning(framework):
    """A3: an anyOf or $ref schema was dropped without a word and the agent answered in plain text."""
    schema = {"type": "object", "properties": {"when": {"anyOf": [{"type": "string"}, {"type": "integer"}]}}}
    model = {"model": "openai:gpt-5-mini"}
    [warned] = _codes(_wf(framework, model, {"response_format": schema}))["P010"]
    assert "plain text" in warned and "when" in warned
    plain = {"type": "object", "properties": {"category": {"type": "string"}}}
    assert "P010" not in _codes(_wf(framework, model, {"response_format": plain}))
    assert "P010" not in _codes(_wf("langchain", model, {"response_format": schema}))


def test_what_an_export_leaves_out_is_a_warning_and_the_time_limit_is_kept_where_the_framework_can():
    """A4: backup models, the cheapest model, the answer cache, the budget and the time limit were said only in
    GAPS.md inside the zip; the time limit was dropped by every export."""
    model = {"model": "openai:gpt-5-mini", "fallbacks": ["anthropic:claude-haiku-5-5"], "cheapest_of":
             ["openai:gpt-5-mini", "openai:gpt-5-nano"], "cache_ttl": 600, "timeout": 45}  # fmt: skip
    budget = {"budget": {"max_cost_usd": 1.5}}
    pai = _codes(_wf("pydantic_ai", model, **budget))["P011"]
    assert any("backup models" in m for m in pai) and any("cheapest" in m for m in pai)
    assert any("answer cache" in m for m in pai) and any("budget (cost per run)" in m for m in pai)
    assert not any("time limit" in m for m in pai)  # carried through
    maf = _codes(_wf("microsoft_agent_framework", model))["P011"]
    assert any("time limit (45 s)" in m for m in maf)
    sdk = _codes(_wf("openai_agents", model))["P011"]
    assert not any("backup models" in m or "time limit" in m for m in sdk)  # its export keeps both
    assert "P011" not in _codes(_wf("langchain", model, **budget))

    _, zipped = framework_adapter("openai_agents").package(_wf("openai_agents", model))
    host = _host(zipped)
    models = json.loads(host.split("MODELS: dict[str, dict[str, Any]] = ", 1)[1].split("\nTOOLS", 1)[0])
    assert models["model"]["timeout"] == 45.0 and "**limit" in host
    for framework in ("pydantic_ai", "agno", "strands", "llamaindex"):
        _, zipped = framework_adapter(framework).package(_wf(framework, model))
        assert '"timeout": 45.0' in _host(zipped) and 'spec.get("timeout")' in _host(zipped), framework
    assert adapters.OPENAI_API_EXPORTS - {"openai_agents", "crewai", "google_adk", "mastra"} == set(_flow_targets())


def _flow_targets() -> list[str]:
    from agentcanvas.adapters.flowpackager import TARGETS

    return list(TARGETS)


async def test_the_copilots_export_plan_says_what_the_export_leaves_out():
    async def check(wf: Workflow):
        return validate(wf, default_registry())

    templates = list_templates(Settings(env="test"))
    wf = _wf("langchain", {"model": "bedrock_converse:anthropic.claude-sonnet", "cache_ttl": 60})
    ctx = ToolContext(wf, default_registry(), templates, check)
    plan = await run_tool(ctx, "export_plan", {"framework": "pydantic_ai"}, ["export_plan"])
    assert plan["ok"] and any("'bedrock_converse'" in g for g in plan["gaps"])
    assert any("answer cache" in g for g in plan["gaps"])
