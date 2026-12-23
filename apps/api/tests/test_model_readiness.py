"""Model readiness: a model that cannot answer for want of its provider's key is reported before a run (W033), in
the editor, the publish checklist and a trigger's warnings."""

from __future__ import annotations

import pytest
from test_publish import greeter

P = "/v1/projects/prj_default"
KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY")


@pytest.fixture(autouse=True)
def no_server_keys(monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)


def with_model(wf_id: str, model: str, **config) -> dict:
    ir = greeter(wf_id, "Hi")
    ir["resources"] = [{"id": "r_m", "type": "model.chat", "name": "brain", "config": {"model": model, **config}}]
    return ir


async def make(api, model: str, **config) -> str:
    wf = (await api.post(f"{P}/workflows", json={"name": "Models"})).json()
    r = await api.put(f"/v1/workflows/{wf['id']}", json={"ir": with_model(wf["id"], model, **config)},
                      headers={"If-Match": "1"})  # fmt: skip
    assert r.status_code == 200, r.text
    return wf["id"]


def w033(view: dict) -> list[dict]:
    return [d for d in view["diagnostics"] if d["code"] == "W033"]


async def test_a_model_without_its_key_is_a_warning_until_the_key_is_saved(api_client):
    wf = await make(api_client, "anthropic:claude-haiku-5-5", fallbacks=["openai:gpt-5.5", "ollama:qwen3"])
    found = w033((await api_client.get(f"/v1/workflows/{wf}")).json())
    assert [(d["node_id"], d["path"], d["severity"]) for d in found] == [
        ("r_m", "config.model", "warning"), ("r_m", "config.fallbacks", "warning"),
    ]  # fmt: skip
    assert "'brain': model 'anthropic:claude-haiku-5-5' needs ANTHROPIC_API_KEY" in found[0]["message"]
    assert "backup model 'openai:gpt-5.5' needs OPENAI_API_KEY" in found[1]["message"]
    assert found[0]["hint"].startswith("Add the key in Settings > Secrets")
    assert (await api_client.put(f"{P}/secrets/ANTHROPIC_API_KEY", json={"value": "sk-ant-x"})).status_code == 204
    found = w033((await api_client.get(f"/v1/workflows/{wf}")).json())
    assert [d["path"] for d in found] == ["config.fallbacks"]  # the backup still has no key


async def test_a_server_variable_or_the_blocks_own_key_is_enough(api_client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-the-server")
    server = await make(api_client, "anthropic:claude-haiku-5-5")
    assert w033((await api_client.get(f"/v1/workflows/{server}")).json()) == []
    own = await make(api_client, "openai:gpt-5.5", api_key={"$secret": "MY_OPENAI"})
    assert w033((await api_client.get(f"/v1/workflows/{own}")).json()) == []
    local = await make(api_client, "ollama:qwen3")
    assert w033((await api_client.get(f"/v1/workflows/{local}")).json()) == []


async def test_publishing_and_triggers_warn_of_a_model_without_its_key(api_client):
    wf = await make(api_client, "anthropic:claude-haiku-5-5")
    pub = (await api_client.post(f"/v1/workflows/{wf}/publish", json={})).json()
    check = next(c for c in pub["checklist"] if c["name"] == "model keys")
    assert check["ok"] and check["detail"].startswith("warning: 1 model(s)")  # published: the key can come later
    assert check["items"] == ["'brain': model 'anthropic:claude-haiku-5-5' needs ANTHROPIC_API_KEY, which is not set "
                              "here, so its calls will fail"]  # fmt: skip
    r = await api_client.post(f"/v1/workflows/{wf}/triggers", json={"kind": "webhook", "config": {}})
    assert r.status_code == 201, r.text
    assert any("needs ANTHROPIC_API_KEY" in w for w in r.json()["warnings"])
