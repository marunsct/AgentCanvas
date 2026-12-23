"""Model providers: any provider's API key from the canvas or a project secret, and local models."""

from __future__ import annotations

import pytest

from agentcanvas.adapters.langchain.nodes import (
    OPENAI_COMPATIBLE,
    OPTIONAL_KEYS,
    PROVIDER_KEYS,
    MissingKey,
    Resources,
    chat_model_args,
)
from agentcanvas.registry import default_registry, installed_providers
from agentcanvas.validation import validate


def codes(wf):
    return sorted(d.code for d in validate(wf))


def test_runtime_tables_match_the_provider_registry():
    providers = {p.id: p for p in default_registry().providers()}
    assert {k: v for k, v in PROVIDER_KEYS.items()} == {p.id: p.key_env for p in providers.values() if p.key_env}
    compatible = {p.id: p.base_url for p in providers.values() if p.module == "langchain_openai" and p.id not in (
        "openai", "azure_openai")}  # fmt: skip
    assert compatible == OPENAI_COMPATIBLE
    assert OPTIONAL_KEYS == {p.id: p.optional_key_env for p in providers.values() if p.optional_key_env}
    assert all(m.provider in providers or m.provider == "fake" for m in default_registry().models())


def test_default_and_example_models_are_listed_and_still_served():
    """A provider's example and the importers' default model are what people start from: neither may be a model
    the provider has stopped serving (DeepSeek discontinued deepseek-chat on 2026-07-24)."""
    from datetime import date

    from agentcanvas.importers import DEFAULT_MODELS

    reg = default_registry()
    ids = [p.example for p in reg.providers() if "<" not in p.example]
    ids += [f"{p}:{m}" for p, m in DEFAULT_MODELS.items() if p in ("deepseek", "xai", "openai", "anthropic")]
    for model in ids:
        info = reg.model(model)
        assert info is not None, model
        assert info.retires is None or info.retires > date.today(), model
    for gone in ("deepseek:deepseek-chat", "deepseek:deepseek-reasoner"):  # DeepSeek's legacy names
        info = reg.model(gone)
        assert info is None or (info.retires is not None and info.retires <= date.today()), gone
        assert gone not in ids


def test_every_listed_provider_is_installed():
    assert [p.id for p in installed_providers() if not p.installed] == []


def test_project_secret_named_after_the_provider_is_the_key():
    model, params = chat_model_args("mistralai:mistral-small-latest", {}, {"MISTRAL_API_KEY": "m-key"})
    assert (model, params) == ("mistralai:mistral-small-latest", {"api_key": "m-key"})
    # an explicit key in the config wins; a provider without a key leaves the params alone
    assert chat_model_args("openai:gpt-5.5", {"api_key": "mine"}, {"OPENAI_API_KEY": "x"})[1] == {
        "api_key": "mine", "stream_usage": True,  # a streamed answer reports its tokens only when asked
    }  # fmt: skip
    assert chat_model_args("ollama:llama3.3", {}, {"OPENAI_API_KEY": "x"}) == ("ollama:llama3.3", {})


@pytest.mark.parametrize("model", ["anthropic:claude-haiku-5-5", "openai:gpt-5.5", "groq:llama-3.3-70b-versatile"])
def test_a_model_without_its_providers_key_says_which_key_and_where(monkeypatch, model):
    """An Anthropic block with no ANTHROPIC_API_KEY used to start and fail at its first call with
    "AnthropicConnectionError: Connection error." and a hint about local servers."""
    key = PROVIDER_KEYS[model.partition(":")[0]]
    monkeypatch.delenv(key, raising=False)
    with pytest.raises(MissingKey, match=f"model '{model}' needs {key}: add it in Settings > Secrets"):
        chat_model_args(model, {}, {})
    with pytest.raises(MissingKey):
        Resources().model("m", {"model": model})
    assert chat_model_args(model, {}, {key: "k"})[1]["api_key"] == "k"  # a project secret
    monkeypatch.setenv(key, "from-env")
    assert "api_key" not in chat_model_args(model, {}, {})[1]  # a server variable: the SDK reads it


def test_stand_ins_for_a_key_are_accepted(monkeypatch):
    for var in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "AZURE_OPENAI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    assert chat_model_args("google_genai:gemini-2.5-flash", {}, {"GEMINI_API_KEY": "g"})
    assert chat_model_args("google_genai:gemini-2.5-flash", {"vertexai": True}, {})
    assert chat_model_args("azure_openai:gpt-5.5", {"azure_ad_token": "t"}, {})
    with pytest.raises(MissingKey, match="needs AZURE_OPENAI_API_KEY"):
        chat_model_args("azure_openai:gpt-5.5", {}, {})


def test_an_embedding_model_without_its_key_says_so(monkeypatch):
    from agentcanvas.adapters.langchain.nodes import knowledge_embedder

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(MissingKey, match="'openai:text-embedding-3-small' needs OPENAI_API_KEY"):
        knowledge_embedder({"model": "openai:text-embedding-3-small"}, {})


def test_a_backup_model_without_its_key_is_left_out(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    res = Resources(secrets={"OPENAI_API_KEY": "k"})
    model = res.model("m", {"model": "openai:gpt-5.5", "fallbacks": ["anthropic:claude-haiku-5-5"]})
    assert type(model).__name__ == "ChatOpenAI"  # no gateway: its only backup could never answer


def test_local_models_connect_within_seconds_and_wait_for_their_answer():
    """A local server that is not there held the run (Ollama's client has no limit at all, and ignored a block's
    Timeout); one that queues requests must not be cut off while it gets to them."""
    res = Resources(secrets={"OPENAI_API_KEY": "k"})
    ollama = res.model("a", {"model": "ollama:qwen3"})
    timeout = ollama._async_client._client.timeout  # type: ignore[attr-defined]
    assert (timeout.connect, timeout.read) == (10.0, None)
    ollama = res.model("b", {"model": "ollama:qwen3", "timeout": 30})
    assert ollama._async_client._client.timeout.read == 30.0  # type: ignore[attr-defined]  # the block's Timeout
    lan = {"model": "openai:m", "base_url": "http://192.168.1.9:8080/v1", "api_key": "k"}
    for config in ({"model": "llamacpp:m"}, lan):
        client = res.model(config["model"] + "x", config).root_async_client  # type: ignore[attr-defined]
        assert (client.timeout.connect, client.timeout.read) == (10.0, None), config
    assert res.model("d", {"model": "openai:gpt-5.5"}).request_timeout is None  # type: ignore[attr-defined]  # SDK's


def test_openai_compatible_local_servers():
    assert chat_model_args("lmstudio:qwen3-8b", {}, {}) == (
        "openai:qwen3-8b", {"base_url": "http://localhost:1234/v1", "stream_usage": True, "api_key": "not-needed"},
    )  # fmt: skip
    model, params = chat_model_args("vllm:llama", {"base_url": "http://gpu:9000/v1", "api_key": "k"}, {})
    assert (model, params) == ("openai:llama", {"base_url": "http://gpu:9000/v1", "api_key": "k", "stream_usage": True})
    with pytest.raises(ValueError, match="needs a base URL"):
        chat_model_args("openai_compatible:some-model", {}, {})


@pytest.mark.parametrize(
    ("model", "config", "cls"),
    [
        ("openai:gpt-5.5", {"api_key": {"$secret": "MY_KEY"}}, "ChatOpenAI"),
        ("google_genai:gemini-2.5-flash", {"api_key": {"$secret": "MY_KEY"}}, "ChatGoogleGenerativeAI"),
        ("mistralai:mistral-large-latest", {}, "ChatMistralAI"),
        ("groq:llama-3.3-70b-versatile", {"api_key": {"$secret": "MY_KEY"}}, "ChatGroq"),
        ("deepseek:deepseek-v4-pro", {"api_key": {"$secret": "MY_KEY"}}, "ChatDeepSeek"),
        ("xai:grok-4.7", {"api_key": {"$secret": "MY_KEY"}}, "ChatXAI"),
        ("ollama:llama3.3", {}, "ChatOllama"),
        ("lmstudio:local-model", {}, "ChatOpenAI"),
        (
            "openai_compatible:m",
            {"base_url": "https://openrouter.ai/api/v1", "api_key": {"$secret": "MY_KEY"}},
            "ChatOpenAI",
        ),
    ],
)
def test_resources_create_every_provider(monkeypatch, model, config, cls):
    for var in ("OPENAI_API_KEY", "MISTRAL_API_KEY", "GROQ_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    res = Resources(secrets={"MY_KEY": "secret-value", "MISTRAL_API_KEY": "m-key"})
    assert type(res.model("m", {"model": model, **config})).__name__ == cls


def test_validation_flags_a_missing_base_url(triage):
    r = triage.resource("r_fast")
    r.config = {"model": "openai_compatible:my-model"}  # type: ignore[union-attr]
    assert "E017" in codes(triage)
    r.config = {"model": "openai_compatible:my-model", "base_url": "https://openrouter.ai/api/v1"}  # type: ignore[union-attr]
    assert "E017" not in codes(triage) and "W011" not in codes(triage)


def test_judges_accept_any_known_provider():
    reg = default_registry()
    assert reg.usable_model("ollama:anything-pulled") and reg.usable_model("lmstudio:x")
    assert not reg.usable_model("openai_compatible:x") and not reg.usable_model("nowhere:x")


async def test_providers_endpoint(api_client):
    providers = {p["id"]: p for p in (await api_client.get("/v1/model-providers")).json()}
    assert providers["openai"]["key_env"] == "OPENAI_API_KEY" and providers["openai"]["installed"]
    assert providers["ollama"]["local"] and providers["ollama"]["base_url"] == "http://localhost:11434"


def test_local_servers_on_another_host(monkeypatch):
    """In Docker, models on the host computer are reached through AGENTCANVAS_LOCAL_MODELS_HOST."""
    monkeypatch.setenv("AGENTCANVAS_LOCAL_MODELS_HOST", "host.docker.internal")
    assert chat_model_args("ollama:qwen3", {}, {}) == (
        "ollama:qwen3",
        {"base_url": "http://host.docker.internal:11434"},
    )
    assert chat_model_args("lmstudio:m", {}, {})[1]["base_url"] == "http://host.docker.internal:1234/v1"
    assert chat_model_args("ollama:qwen3", {"base_url": "http://gpu:11434"}, {})[1] == {"base_url": "http://gpu:11434"}
    ollama = next(p for p in installed_providers() if p.id == "ollama")
    assert ollama.base_url == "http://host.docker.internal:11434"
    assert next(p for p in installed_providers() if p.id == "openai").base_url is None


def test_local_servers_use_their_optional_key(monkeypatch):
    monkeypatch.delenv("LMSTUDIO_API_KEY", raising=False)
    assert chat_model_args("lmstudio:qwen3-8b", {}, {"LMSTUDIO_API_KEY": "lm-token"})[1]["api_key"] == "lm-token"
    monkeypatch.setenv("VLLM_API_KEY", "from-env")
    assert chat_model_args("vllm:m", {}, {})[1]["api_key"] == "from-env"
    # an explicit key in the config wins; no key anywhere gives the placeholder
    assert chat_model_args("lmstudio:q", {"api_key": "own"}, {"LMSTUDIO_API_KEY": "x"})[1]["api_key"] == "own"
    assert chat_model_args("llamacpp:m", {}, {})[1]["api_key"] == "not-needed"


def test_run_error_help_for_a_missing_key_links_to_secrets():
    from agentcanvas.adapters.langchain.nodes import missing_key_message
    from agentcanvas.validation.help import run_error_help

    found = run_error_help("MissingKey: " + missing_key_message("anthropic:claude-haiku-5-5", "ANTHROPIC_API_KEY"))
    assert found is not None and found["link"] == {"to": "/settings/secrets", "label": "Open Secrets"}
    hosted = run_error_help("AnthropicConnectionError: Connection error.")
    assert hosted is not None and "Ollama" not in hosted["fix"]  # it is not a local server's fault
