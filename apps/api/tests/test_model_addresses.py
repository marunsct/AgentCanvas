"""A model block with an address of its own (a local server, a company gateway) is only ever called there, and the
provider's key never goes to it: in every framework's export, a designed agent's and the Agent Spec previews."""

from __future__ import annotations

import importlib.util
import io
import itertools
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from agentcanvas import agentspec, bridges, designs
from agentcanvas.adapters import framework_adapter, installed_adapters
from agentcanvas.designs import managed
from agentcanvas.errors import InvalidInput
from agentcanvas.ir.models import Workflow
from agentcanvas.registry import default_registry

OWN = "http://10.1.2.3:4567/v1"
FLOWS = ["openai_agents", "crewai", "google_adk", "pydantic_ai", "agno", "microsoft_agent_framework", "strands",
         "llamaindex", "mastra"]  # fmt: skip


def _wf(*models: dict[str, Any], framework: str = "langchain", type_: str = "core.llm") -> Workflow:
    """One AI step per model, one after another."""
    names = [f"s{i}" for i in range(len(models))]
    config = {"prompt": "Hi {{ state.question }}", "output": "answer"} if type_ == "core.llm" else {}
    path = ["START", *names, "END"]
    return Workflow.model_validate({
        "ir_version": "1.1", "id": "wf_x", "name": "Own address", "framework": framework,
        "state": {"channels": [
            {"name": "messages", "type": {"type": "array"}, "reducer": "add_messages"},
            {"name": "question", "type": {"type": "string"}, "io": "in"},
            {"name": "answer", "type": {"type": "string"}, "io": "out"}]},
        "nodes": [{"id": n, "type": type_, "name": n, "config": config} for n in names],
        "resources": [{"id": f"r{i}", "type": "model.chat", "name": f"model{i}", "config": m}
                      for i, m in enumerate(models)],
        "edges": [
            *({"id": f"e{i}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}
              for i, (a, b) in enumerate(itertools.pairwise(path))),
            *({"id": f"w{i}", "kind": "wiring", "source": {"node": f"r{i}"}, "target": {"node": n, "port": "model"}}
              for i, n in enumerate(names))],
    })  # fmt: skip


def _text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "\n".join(z.read(n).decode("utf8", "replace") for n in z.namelist() if not n.endswith((".md", ".html")))


@pytest.mark.parametrize("framework", FLOWS)
def test_a_flow_export_sends_a_model_to_its_own_address_with_its_own_key(framework, tmp_path):
    wf = _wf({"model": "openai:local-model", "base_url": OWN}, framework=framework)
    _, data = framework_adapter(framework).package(wf, default_registry(), workspace=tmp_path)
    text = _text(data)
    assert OWN in text and "api.openai.com" not in text
    assert "OPENAI_API_KEY" not in text and "MODEL_API_KEY" in text  # OpenAI's key is not for that server


def test_every_framework_is_covered():
    assert set(installed_adapters()) - {"echo", "langchain"} <= set(FLOWS)


@pytest.mark.parametrize("framework", list(designs.AGENT_FRAMEWORKS))
def test_a_designed_agents_export_keeps_address_and_key(framework):
    provider = "anthropic:claude-x" if designs.AGENT_FRAMEWORKS[framework].api == "anthropic" else "openai:local-model"
    for own_key, env in (({}, "MODEL_API_KEY"), ({"api_key": {"$secret": "LAB_KEY"}}, "LAB_KEY")):
        wf = _wf({"model": provider, "base_url": OWN, **own_key}, type_="core.agent")
        code = designs.generate(framework, designs.design_for(wf, wf.nodes[0]))
        assert f'BASE_URL = "{OWN}"' in code and f'API_KEY_ENV = "{env}"' in code
        assert "api.openai.com" not in code and "api.anthropic.com" not in code


def test_managed_agents_refuse_a_model_with_its_own_address():
    wf = _wf({"model": "anthropic:claude-opus-5-5", "base_url": OWN}, type_="core.agent")
    assert any("address of its own" in p for p in managed.export_problems(designs.design_for(wf, wf.nodes[0])))


# ------------------------------------------------------------------ the Agent Spec previews ----
def test_agent_spec_writes_openais_kind_only_for_openais_address():
    """pyagentspec's LangGraph and WayFlow loaders send an `OpenAiConfig` to api.openai.com whatever its url says."""
    doc, _ = agentspec.export_flow(_wf({"model": "openai:a", "base_url": OWN}, {"model": "openai:b"}))
    kinds = {c["model_id"]: (c["component_type"], c.get("url")) for c in doc["$referenced_components"].values()
             if "model_id" in c}  # fmt: skip
    assert kinds == {"a": ("OpenAiCompatibleConfig", OWN), "b": ("OpenAiConfig", None)}


def _flowkit(tmp_path: Path, wf: Workflow, target: str) -> Any:
    files = bridges.export_files(wf, target)
    root = tmp_path / next(iter(files)).split("/")[0]
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    spec = importlib.util.spec_from_file_location("flowkit_x", root / "flowkit.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _models(doc: dict) -> dict[str, tuple[str, str, str]]:
    return {c["model_id"]: (c["component_type"], c["url"], c["api_key"])
            for c in doc["$referenced_components"].values() if "model_id" in c}  # fmt: skip


@pytest.mark.parametrize("target", list(bridges.TARGETS))
def test_a_preview_calls_the_models_own_address_without_the_providers_key(target, tmp_path, monkeypatch):
    monkeypatch.delenv("MODEL_BASE_URL", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
    monkeypatch.setenv("LAB_KEY", "lab")
    wf = _wf({"model": "openai:a", "base_url": OWN}, {"model": "openai:b", "base_url": OWN + "/b",
                                                      "api_key": {"$secret": "LAB_KEY"}})  # fmt: skip
    kit = _flowkit(tmp_path, wf, target)
    assert _models(kit.load()) == {"a": ("OpenAiCompatibleConfig", OWN, "not-needed"),
                                   "b": ("OpenAiCompatibleConfig", OWN + "/b", "lab")}  # fmt: skip


def test_an_older_flow_file_with_an_address_on_openais_kind_goes_to_the_address(tmp_path, monkeypatch):
    monkeypatch.delenv("MODEL_BASE_URL", raising=False)
    kit = _flowkit(tmp_path, _wf({"model": "openai:a", "base_url": OWN}), "langgraph")
    flow = kit.HERE / "flow.json"
    flow.write_text(flow.read_text().replace("OpenAiCompatibleConfig", "OpenAiConfig"))
    assert _models(kit.load())["a"][:2] == ("OpenAiCompatibleConfig", OWN)


def test_the_openai_agents_preview_does_not_send_one_models_prompts_to_anothers_address(tmp_path, monkeypatch):
    """Its generated code has one client for every model."""
    monkeypatch.delenv("MODEL_BASE_URL", raising=False)
    wf = _wf({"model": "openai:a"}, {"model": "openai:b", "base_url": OWN})
    assert any(g.blocks and "one address" in g.text for g in bridges.gaps(wf, "openai_agents"))
    kit = _flowkit(tmp_path, wf, "openai_agents")
    with pytest.raises(ValueError, match="different addresses"):
        kit.one_model(kit.load())


def test_a_model_without_an_address_stops_the_preview(tmp_path, monkeypatch):
    monkeypatch.delenv("MODEL_BASE_URL", raising=False)
    wf = _wf({"model": "azure_openai:gpt"})
    assert any(g.blocks and "no address" in g.text for g in bridges.gaps(wf, "langgraph"))
    with pytest.raises(ValueError, match="has no address"):
        _flowkit(tmp_path, wf, "langgraph").load()


def test_flow_exports_refuse_a_model_without_an_address(tmp_path):
    with pytest.raises(InvalidInput, match="P009"):
        framework_adapter("agno").package(_wf({"model": "azure_openai:gpt"}, framework="agno"), default_registry(),
                                          workspace=tmp_path)  # fmt: skip


def test_the_models_file_names_the_key_of_each_address():
    wf = _wf({"model": "openai:a", "base_url": OWN}, {"model": "openai:b"})
    assert {(m["url"], m["key_env"]) for m in bridges.models(wf).values()} == {
        (OWN, "MODEL_API_KEY"), ("https://api.openai.com/v1", "OPENAI_API_KEY")}  # fmt: skip
    assert "sk-" not in json.dumps(bridges.models(wf))
