"""The time limits of a model at a private address reach its client in the form that client takes. The OpenAI SDK's HTTP
library (httpx2) refuses httpx's `Timeout` from version 2.17 on; other clients take only seconds."""

from __future__ import annotations

import pytest
from langchain.chat_models import init_chat_model

from agentcanvas.adapters.langchain.nodes import CONNECT_TIMEOUT_S, call_timeouts, chat_model_args

URL = "http://10.1.2.3:4567/v1"


@pytest.mark.parametrize("seconds", [None, 30, 5.0])
@pytest.mark.parametrize("model", ["openai:m", "openai_compatible:m", "lmstudio:m", "vllm:m"])
def test_the_openai_sdk_gets_a_timeout_of_its_own(model, seconds):
    import openai

    config = {"base_url": URL, "api_key": "made-up", **({"timeout": seconds} if seconds else {})}
    model_id, args = chat_model_args(model, config, {})
    args = call_timeouts(model, model_id, args)
    chat = init_chat_model(model_id, **args)
    limit = chat.root_async_client.timeout
    assert type(limit) is openai.Timeout
    assert limit.read == seconds and limit.connect == min(CONNECT_TIMEOUT_S, seconds or CONNECT_TIMEOUT_S)


@pytest.mark.parametrize("seconds", [None, 30])
@pytest.mark.parametrize("model", ["anthropic:m", "mistralai:m", "google_genai:m", "ollama:m", "groq:m", "deepseek:m"])
def test_every_other_client_can_be_built_at_a_private_address(model, seconds):
    config = {"base_url": URL, "api_key": "made-up", **({"timeout": seconds} if seconds else {})}
    if model.startswith("ollama"):
        del config["api_key"]
    pytest.importorskip({"google_genai": "langchain_google_genai"}.get(p := model.partition(":")[0], f"langchain_{p}"))
    model_id, args = chat_model_args(model, config, {})
    init_chat_model(model_id, **call_timeouts(model, model_id, args))


@pytest.mark.parametrize("seconds", [None, 300])
@pytest.mark.parametrize("model", ["openai_compatible:m", "lmstudio:m", "openai:m", "deepseek:m"])
def test_a_local_server_may_be_silent_for_longer_than_the_librarys_two_minutes(model, seconds):
    """A server that queues requests said nothing for 120 s: "the model did not answer within 20 minutes"."""
    config = {"base_url": URL, "api_key": "made-up", **({"timeout": seconds} if seconds else {})}
    model_id, args = chat_model_args(model, config, {})
    assert init_chat_model(model_id, **call_timeouts(model, model_id, args)).stream_chunk_timeout == seconds


def test_a_hosted_model_keeps_the_librarys_limit():
    model_id, args = chat_model_args("openai:m", {"api_key": "made-up"}, {})
    assert "stream_chunk_timeout" not in call_timeouts("openai:m", model_id, args)
