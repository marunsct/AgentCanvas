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
    # a block that follows the project's model is checked with the project's model, not its older copy
    await api_client.put(f"{P}/setup", json={"model": "ollama:qwen3"})
    follows = await make(api_client, "anthropic:claude-haiku-5-5", use_project_model=True)
    pub = (await api_client.post(f"/v1/workflows/{follows}/publish", json={})).json()
    assert next(c for c in pub["checklist"] if c["name"] == "model keys")["items"] == []
    r = await api_client.post(f"/v1/workflows/{follows}/triggers", json={"kind": "webhook", "config": {}})
    assert r.json()["warnings"] == []


# --------------------------------------------------------------------------- following the project's model ----
async def test_blocks_follow_the_projects_model_in_checks_exports_and_bulk(api_client, monkeypatch):
    """Blocks copied the project's model when they were made, so changing the provider stranded every workflow (it
    took a script on the owner's machine). A block now follows the project's model; one action switches them all."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    setup = f"{P}/setup"
    assert (await api_client.put(setup, json={"model": "anthropic:claude-haiku-5-5"})).status_code == 200
    made = (await api_client.post(f"{P}/workflows", json={"name": "t", "template": "ticket_triage"})).json()
    configs = [r["config"] for r in made["ir"]["resources"] if r["type"] == "model.chat"]
    assert configs and all(c["use_project_model"] and c["model"] == "anthropic:claude-haiku-5-5" for c in configs)
    assert w033(made)  # no Anthropic key here

    # the project switches to OpenAI: checks and exports use it at once, with no edit of the workflow
    assert (await api_client.put(setup, json={"model": "openai:gpt-5.5"})).status_code == 200
    view = (await api_client.get(f"/v1/workflows/{made['id']}")).json()
    assert view["version"] == made["version"] and w033(view) == []  # OPENAI_API_KEY is set
    code = (await api_client.get(f"/v1/workflows/{made['id']}/code")).text
    assert "openai:gpt-5.5" in code and "claude-haiku" not in code and "use_project_model" not in code

    # a workflow whose blocks name their own model: one action makes them follow the project's
    own = await make(api_client, "anthropic:claude-haiku-5-5", temperature=0.2, max_tokens=50)
    r = await api_client.post(f"/v1/workflows/{own}/use-project-model", headers={"If-Match": "2"})
    assert r.status_code == 200, r.text
    assert r.json() == {"workflows": 1, "blocks": 1, "version": 3}
    config = (await api_client.get(f"/v1/workflows/{own}")).json()["ir"]["resources"][0]["config"]
    # its other settings stay, but a temperature GPT-5.5 refuses is left out (W020)
    assert config == {"model": "openai:gpt-5.5", "use_project_model": True, "max_tokens": 50}
    stale = await api_client.post(f"/v1/workflows/{own}/use-project-model", headers={"If-Match": "2"})
    assert stale.status_code == 409  # the normal save path: an edit at an old version is refused

    # the whole project: blocks that do not follow it yet, and copies of the model older than the project's
    other = await make(api_client, "ollama:qwen3")
    r = (await api_client.post(f"{P}/use-project-model")).json()
    assert r == {"workflows": 2, "blocks": len(configs) + 1, "version": None}  # `own` is up to date already
    assert (await api_client.get(f"/v1/workflows/{other}")).json()["ir"]["resources"][0]["config"]["model"] == (
        "openai:gpt-5.5"
    )


async def test_a_run_uses_the_projects_model_as_it_is_when_the_run_starts(app, api_client):
    from agentcanvas.ir.models import Workflow
    from agentcanvas.services.routing import route_run

    await api_client.put(f"{P}/setup", json={"model": "ollama:qwen3"})
    wf = Workflow.model_validate(with_model("wf_x", "anthropic:claude-haiku-5-5", use_project_model=True))
    async with app.state.db.sessionmaker() as s:
        routed, _ = await route_run(app, s, wf, "prj_default")
    assert routed.resources[0].config == {"model": "ollama:qwen3", "use_project_model": True}


def test_the_flag_never_reaches_the_provider():
    from agentcanvas.adapters.langchain.nodes import chat_model_args

    assert chat_model_args("ollama:qwen3", {"use_project_model": True}, {}) == ("ollama:qwen3", {})


async def test_without_a_project_model_there_is_nothing_to_follow(api_client):
    wf = await make(api_client, "ollama:qwen3")
    r = await api_client.post(f"/v1/workflows/{wf}/use-project-model", headers={"If-Match": "2"})
    assert r.status_code == 422 and "Settings > Models" in r.json()["detail"]
