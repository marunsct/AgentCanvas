"""One model rule (Settings > Models): what names its model uses it; otherwise the project's default for the purpose,
then the project's model, else a sentence saying what to choose. Defaults are applied when something is saved."""

from __future__ import annotations

from typing import Any

import pytest
from test_datasets import new_dataset
from test_experiments import finished
from test_simulation import SIM, make_chat
from test_versions import new_triage

P = "/v1/projects/prj_default"
JUDGE = {"rubric": "Is it polite?"}


async def test_every_purpose_resolves_and_says_why(api_client):
    out = (await api_client.get(f"{P}/model-defaults")).json()
    by = {r["purpose"]: r for r in out["resolved"]}
    assert set(by) == {"chat", "judge", "simulated_user", "embedding"} and out["defaults"] == {}
    assert by["chat"]["model"] is None and "Settings > Models" in by["chat"]["problem"]
    assert by["embedding"]["model"] == "builtin"

    await api_client.put(f"{P}/setup", json={"model": "openai:gpt-5.5"})
    judge = next(r for r in (await api_client.get(f"{P}/model-defaults")).json()["resolved"] if r["purpose"] == "judge")
    assert judge == {"purpose": "judge", "model": "openai:gpt-5.5", "origin": "the project's model (Settings > Models)",
                     "problem": None}  # fmt: skip

    r = await api_client.put(f"{P}/model-defaults", json={"judge": "anthropic:claude-haiku-4-5"})
    assert r.status_code == 200 and r.json()["defaults"] == {"judge": "anthropic:claude-haiku-4-5"}
    judge = next(r for r in r.json()["resolved"] if r["purpose"] == "judge")  # the answer to the PUT says it too
    assert judge["model"] == "anthropic:claude-haiku-4-5" and "default for judge evaluators" in judge["origin"]
    # leaving a purpose out keeps it; null clears it
    kept = (await api_client.put(f"{P}/model-defaults", json={"simulated_user": "openai:gpt-5-mini"})).json()
    assert kept["defaults"] == {"judge": "anthropic:claude-haiku-4-5", "simulated_user": "openai:gpt-5-mini"}
    cleared = (await api_client.put(f"{P}/model-defaults", json={"judge": None})).json()
    assert cleared["defaults"] == {"simulated_user": "openai:gpt-5-mini"}
    for bad in ({"judge": "nobody:nothing"}, {"judge": "no-colon"}, {"embedding": "x"}):
        assert (await api_client.put(f"{P}/model-defaults", json=bad)).status_code == 422, bad
    assert (await api_client.get(f"{P}/models/resolve", params={"purpose": "judge"})).status_code == 404  # one read


async def test_a_judge_saved_without_a_model_gets_the_projects(api_client):
    wf = (await new_triage(api_client))["id"]
    url = f"/v1/workflows/{wf}/evaluators"
    refused = await api_client.post(url, json={"name": "polite", "kind": "llm_judge", "config": JUDGE})
    assert refused.status_code == 422 and "Settings > Models" in refused.json()["detail"]

    await api_client.put(f"{P}/model-defaults", json={"judge": "anthropic:claude-haiku-4-5"})
    made = (await api_client.post(url, json={"name": "polite", "kind": "llm_judge", "config": JUDGE})).json()
    assert made["config"]["model"] == "anthropic:claude-haiku-4-5"
    await api_client.put(f"{P}/model-defaults", json={"judge": "openai:gpt-5-mini"})  # later defaults: not retroactive
    kept = (await api_client.get(url)).json()
    assert [e["config"]["model"] for e in kept if e["name"] == "polite"] == ["anthropic:claude-haiku-4-5"]
    named = await api_client.post(
        url, json={"name": "own", "kind": "pairwise", "config": {**JUDGE, "model": "openai:gpt-5.5"}}
    )
    assert named.json()["config"]["model"] == "openai:gpt-5.5"  # a named model wins


async def test_a_simulated_user_and_a_knowledge_base_take_the_projects_defaults(api_client):
    wf = await make_chat(api_client)
    ds = await new_dataset(api_client, wf)
    examples = {"examples": [{"input": {}, "metadata": {"goal": "plan a trip"}}]}
    assert (await api_client.post(f"/v1/datasets/{ds['id']}/examples", json=examples)).status_code == 200
    sim = {k: v for k, v in SIM.items() if k != "model"}
    refused = await api_client.post(f"/v1/workflows/{wf}/experiments", json={"dataset_id": ds["id"], "simulation": sim})
    assert refused.status_code == 422 and "simulated users" in refused.json()["detail"]
    await api_client.put(f"{P}/model-defaults", json={"simulated_user": "anthropic:claude-haiku-4-5"})
    made = await api_client.post(f"/v1/workflows/{wf}/experiments", json={"dataset_id": ds["id"], "simulation": sim})
    assert made.status_code == 202, made.text
    exp = (await api_client.get(f"/v1/experiments/{made.json()['id']}")).json()
    assert exp["simulation"]["model"] == "anthropic:claude-haiku-4-5"

    await api_client.put(f"{P}/model-defaults", json={"embedding": "openai:text-embedding-3-small"})
    kb = await api_client.post(f"{P}/knowledge", json={"name": "handbook"})  # the default is used (and checked):
    assert kb.status_code == 422 and "openai:text-embedding-3-small" in kb.json()["detail"]  # no key on this server
    own = {"name": "own", "embedding": {"model": "builtin"}}  # a knowledge base that names its model keeps it
    assert (await api_client.post(f"{P}/knowledge", json=own)).status_code == 201


OWN = "openai_compatible:our-model"
AT = {"base_url": "http://models.example.com/v1", "api_key": {"$secret": "OPENAI_COMPATIBLE_API_KEY"}}
HOSTED = "openai:gpt-5-mini"  # another provider: never the project's address or key


@pytest.fixture
def calls(app, monkeypatch) -> list[tuple[str, dict[str, Any]]]:
    """The model calls made outside a workflow's blocks: (model, the address and key it was called with)."""
    made: list[tuple[str, dict[str, Any]]] = []

    async def complete(resources: Any, model: str, system: str, prompt: str, usage: Any = None, config: Any = None):
        made.append((model, dict(config or {})))
        if "JSON" in system + prompt and "example" in (system + prompt).lower() and "judge" not in system.lower():
            return '[{"input": {"question": "Is it open?"}, "reference": "yes"}]'
        return "PASS: fine"

    monkeypatch.setattr(app.state.runner.models, "complete", complete)
    return made


async def test_the_projects_own_server_answers_every_call_outside_a_workflow(app, api_client, calls):
    """T-5: a project whose model is on its own server could not have a judge, a simulated user, attacks written by a
    model or generated examples: they were refused, or called without the server's address."""
    wf = await make_chat(api_client)
    evaluators = f"/v1/workflows/{wf}/evaluators"
    judge = {"name": "polite", "kind": "llm_judge", "config": {**JUDGE, "model": OWN}}
    refused = await api_client.post(evaluators, json=judge)  # no server is known for it yet
    assert refused.status_code == 422 and "Settings > Models" in refused.json()["detail"], refused.text
    saved = await api_client.put(f"{P}/setup", json={"model": OWN, "base_url": AT["base_url"], "api_key": "made-up"})
    assert saved.status_code == 200, saved.text
    assert (await api_client.put(f"{P}/model-defaults", json={"judge": OWN, "simulated_user": OWN})).status_code == 200

    made = await api_client.post(evaluators, json={"name": "polite", "kind": "llm_judge", "config": JUDGE})
    assert made.status_code == 201 and made.json()["config"]["model"] == OWN, made.text
    tried = await api_client.post(f"/v1/evaluators/{made.json()['id']}/try", json={"output": {"answer": "Hello"}})
    assert tried.status_code == 200 and calls == [(OWN, AT)], (tried.text, calls)

    ds = await new_dataset(api_client, wf)
    examples = {"examples": [{"input": {}, "metadata": {"goal": "plan a trip"}}]}
    assert (await api_client.post(f"/v1/datasets/{ds['id']}/examples", json=examples)).status_code == 200
    calls.clear()
    sim = {**{k: v for k, v in SIM.items() if k != "model"}, "max_turns": 1}
    started = await api_client.post(f"/v1/workflows/{wf}/experiments", json={"dataset_id": ds["id"], "simulation": sim})
    assert started.status_code == 202, started.text
    await finished(app, api_client, started.json()["id"])
    assert calls and all(c == (OWN, AT) for c in calls), calls

    calls.clear()
    body = {"count": 1, "source": "description", "instructions": "opening hours", "model": OWN}
    await api_client.post(f"/v1/datasets/{ds['id']}/generate", json=body)
    assert calls and all(c == (OWN, AT) for c in calls), calls
    gate = {"dataset_id": ds["id"], "min_scores": {"polite": 0.5}, "red_team_min": 0.9, "red_team_judge": OWN}
    assert (await api_client.put(f"/v1/workflows/{wf}/gates/production", json=gate)).status_code == 200

    calls.clear()
    attack = {"categories": ["jailbreak"], "per_category": 1, "attacker_model": OWN, "judge_model": OWN}
    ran = await api_client.post(f"/v1/workflows/{wf}/red-team", json=attack)
    assert calls and all(c == (OWN, AT) for c in calls), (ran.text, calls)


async def test_the_projects_key_and_address_never_go_to_another_provider(app, api_client, calls):
    from agentcanvas.services import model_defaults

    wf = await make_chat(api_client)
    body = {"model": OWN, "base_url": AT["base_url"], "api_key": "made-up"}
    assert (await api_client.put(f"{P}/setup", json=body)).status_code == 200
    judge = {"name": "polite", "kind": "llm_judge", "config": {**JUDGE, "model": HOSTED}}
    made = (await api_client.post(f"/v1/workflows/{wf}/evaluators", json=judge)).json()
    assert (await api_client.post(f"/v1/evaluators/{made['id']}/try", json={"output": {"a": "x"}})).status_code == 200
    assert calls == [(HOSTED, {})]
    project = {"default_model": {"model": OWN, **AT}}
    assert model_defaults.endpoint_of(project, "openai_compatible:another") == AT  # the same server
    for other in (HOSTED, "openai", "vllm:our-model", "anthropic:claude-haiku-4-5", "our-model"):
        assert model_defaults.endpoint_of(project, other) == {}, other
    assert model_defaults.endpoint_of(None, OWN) == {} == await model_defaults.endpoint(app.state.db, None, OWN)
    # an embedding model is called by the knowledge base, which names its server itself
    refused = await api_client.put(f"{P}/model-defaults", json={"embedding": "openai_compatible:embed"})
    assert refused.status_code == 422
