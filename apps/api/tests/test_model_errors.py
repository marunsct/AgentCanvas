"""A failed model call is told to the person in plain words (AIQ-12): never the provider's own text, which can hold
its internals, a fragment of the key and a private server's address. The server log keeps the whole error under the
reference the message gives. The Copilot (both engines), its code help, Ask about runs and the playground."""

from __future__ import annotations

import json
from collections.abc import MutableMapping, Sequence
from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel
from structlog.testing import capture_logs
from test_copilot import SETTINGS, ask, new_workflow, of

from agentcanvas.adapters.langchain.testing import DemoResources
from agentcanvas.model_errors import kind_of, safe_failure

P = "/v1/projects/prj_default"
KEY = "sk-proj-AbCdEf0123456789"
LEAK = (
    f"Error code: 401 - {{'error': {{'message': 'Incorrect API key provided: {KEY}. You can find your API key at "
    "https://platform.example.com/account/api-keys.', 'type': 'invalid_request_error', 'org': 'org-Zx81'}}"
)


class ProviderError(Exception):
    """What an SDK raises: its status, and a message that echoes the request."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class Failing(BaseChatModel):
    """A model whose every call fails with `error`."""

    error: Any

    @property
    def _llm_type(self) -> str:
        return "failing"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Failing:  # type: ignore[override]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise self.error

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        raise self.error

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        raise self.error
        yield  # pragma: no cover


def failing(app, error: BaseException | None = None) -> None:
    model = Failing(error=error or ProviderError(LEAK, 401))
    app.state.resources_factory = lambda thread_id, wf: DemoResources(overrides={"copilot": model})


def plain(message: str) -> None:
    """Nothing of the provider's text: no key, no address, no class names or ids."""
    for leaked in (KEY, "sk-proj", "https://", "platform.example.com", "org-Zx81", "ProviderError", "Error code"):
        assert leaked not in message, message
    assert "reference " in message


def logged(logs: Sequence[MutableMapping[str, Any]], message: str) -> MutableMapping[str, Any]:
    reference = message.rsplit("reference ", 1)[1].rstrip(")")
    entry = next(e for e in logs if e.get("event") == "model.call_failed" and e.get("reference") == reference)
    assert "platform.example.com" in entry["error"] and "ProviderError" in entry["error"]  # the whole error, here
    return entry


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (ProviderError(LEAK, 401), "auth"),
        (ProviderError("Rate limit reached for gpt-x in organization org-1 on tokens per min", 429), "rate_limit"),
        (RuntimeError("rate limited"), "rate_limit"),
        (ProviderError("upstream connect error at http://10.0.0.7:11434/api/chat", 503), "provider"),
        (ConnectionRefusedError("[Errno 111] Connection refused"), "unreachable"),
        (TimeoutError(), "timeout"),
        (ProviderError("model 'gpt-9' not found", 404), "not_found"),
        (RuntimeError("something odd at http://internal:9000/x"), "unknown"),
    ],
)
def test_each_kind_of_failure_has_its_own_plain_message(error, kind):
    found, message = kind_of(error)
    assert found == kind
    assert "http" not in message and "org-" not in message and "10.0.0.7" not in message


def test_a_wrapped_provider_error_is_known_by_its_cause():
    try:
        try:
            raise ProviderError(LEAK, 401)
        except ProviderError as inner:
            raise RuntimeError("the chain failed") from inner
    except RuntimeError as outer:
        assert kind_of(outer)[0] == "auth"


def test_agentcanvas_s_own_refusal_before_a_call_is_kept():
    from agentcanvas.adapters.langchain.nodes import chat_model_args

    with pytest.raises(ValueError) as caught:
        chat_model_args("anthropic:claude-haiku-4-5", {"base_url": "https://proxy.example.com/v1"}, {})
    kind, message = kind_of(caught.value)
    assert kind == "agentcanvas" and "needs its own key" in message and "proxy.example.com" not in message


def test_the_log_has_the_whole_error_under_the_reference():
    with capture_logs() as logs:
        message = safe_failure(ProviderError(LEAK, 401), where="test")
    plain(message)
    assert "refused the credentials" in message
    assert logged(logs, message)["where"] == "test"


@pytest.mark.parametrize("engine", ["loop", "deepagents"])
async def test_the_copilot_says_what_failed_without_the_provider_s_text(app, api_client, settings, engine):
    settings.copilot_engine = engine
    await api_client.put(SETTINGS, json={"source": "separate", "model": "anthropic:claude-haiku-4-5"})
    wf_id = (await new_workflow(api_client))["id"]
    failing(app)
    with capture_logs() as logs:
        events = await ask(api_client, wf_id, "hi", mode="ask")
    errors = of(events, "error")
    assert errors and events[-1]["type"] == "done", events
    message = errors[0]["message"]
    plain(message)
    assert "refused the credentials" in message and "API key" in message
    assert logged(logs, message)["where"] == "copilot"
    text = json.dumps((await api_client.get(f"/v1/workflows/{wf_id}/copilot")).json())
    assert KEY not in text and "platform.example.com" not in text  # nor kept in the conversation


async def test_code_help_says_what_failed_without_the_provider_s_text(app, api_client):
    await api_client.put(SETTINGS, json={"source": "separate", "model": "anthropic:claude-haiku-4-5"})
    wf_id = (await new_workflow(api_client))["id"]
    failing(app, ProviderError("Rate limit reached for org-Zx81, see https://platform.example.com/limits", 429))
    with capture_logs() as logs:
        r = await api_client.post(
            f"/v1/workflows/{wf_id}/copilot/code", json={"action": "explain", "path": "scripts/a.py", "content": "x=1"}
        )
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    plain(detail)
    assert "limiting requests" in detail
    assert logged(logs, detail)["where"] == "code_help"


async def test_ask_about_runs_says_what_failed_without_the_provider_s_text(app, api_client):
    await api_client.put(SETTINGS, json={"source": "separate", "model": "anthropic:claude-haiku-4-5"})
    failing(app)
    with capture_logs() as logs:
        r = await api_client.post(f"{P}/runs/ask", json={"question": "failed runs last week"})
    assert r.status_code == 200, r.text
    error = r.json()["error"]
    plain(error)
    assert logged(logs, error)["where"] == "runs_ask"


async def test_the_playground_says_what_failed_without_the_provider_s_text(app, api_client):
    assert (await api_client.put(f"{P}/setup", json={"model": "anthropic:claude-haiku-4-5"})).status_code == 200
    failing(app)
    body = {"messages": [{"role": "user", "content": "hi"}]}
    with capture_logs() as logs:
        r = await api_client.post(f"{P}/playground/chat", json=body)
        streamed = await api_client.post(f"{P}/playground/chat/stream", json=body)
    assert r.status_code == 422
    plain(r.json()["detail"])
    assert "refused the credentials" in r.json()["detail"]
    logged(logs, r.json()["detail"])
    events = [json.loads(line[5:]) for line in streamed.text.splitlines() if line.startswith("data:")]
    assert events[-1]["type"] == "error"
    plain(events[-1]["message"])
    assert logged(logs, events[-1]["message"])["where"] == "playground"
