"""Model prices: checked list prices in the catalog, and AGENTCANVAS_MODEL_PRICES for the rest (W015's remedy)."""

import pytest

from agentcanvas.registry import ModelInfo, default_registry, priced
from agentcanvas.runtime.runner import price, tokens_of, usage_cost

CATALOG = [ModelInfo(id="openai:gpt-5.5", label="GPT-5.5", provider="openai")]


def test_the_catalog_prices_the_claude_models_it_lists():
    assert price("anthropic:claude-haiku-4-5", 1_000_000, 1_000_000) == pytest.approx(6.0)
    assert default_registry().model("anthropic:claude-opus-5-5").price_out_per_mtok == 20.0  # type: ignore[union-attr]


def test_an_operator_prices_any_catalog_model():
    [m] = priced(CATALOG, '{"openai:gpt-5.5": [1.25, 10]}')
    assert (m.price_in_per_mtok, m.price_out_per_mtok) == (1.25, 10.0)
    assert priced(CATALOG, None) == CATALOG


@pytest.mark.parametrize(
    ("raw", "says"),
    [("not json", "must be JSON"), ('{"openai:gpt-5.5": 3}', "must be JSON"), ('{"openai:gpt-5.5": [1, 2, 3]}', "or"),
     ('{"acme:x": [1, 2]}', "not in the catalog"), ('{"openai:gpt-5.5": [-1, 2]}', "negative")],
)  # fmt: skip
def test_a_bad_price_table_is_refused_not_ignored(raw, says):
    with pytest.raises(ValueError, match=says):
        priced(CATALOG, raw)


def test_the_server_does_not_start_with_a_bad_price_table(monkeypatch):
    from agentcanvas.api.main import create_app
    from agentcanvas.settings import Settings

    monkeypatch.setenv("AGENTCANVAS_MODEL_PRICES", '{"acme:x": [1, 2]}')
    default_registry.cache_clear()
    try:
        with pytest.raises(ValueError, match="not in the catalog"):
            create_app(Settings(database_url="sqlite+aiosqlite://"))
    finally:
        monkeypatch.delenv("AGENTCANVAS_MODEL_PRICES")
        default_registry.cache_clear()


def test_prompt_cache_reads_and_writes_are_priced_apart():
    """E-1: LangChain's input count includes the cached part; reads cost a fraction, writes a little more."""
    # Sonnet 5.5: $2 in, $0.20 cache read, $2.50 cache write, $10 out per million
    assert price("anthropic:claude-sonnet-5-5", 1_000_000, 0, cache_read=900_000) == pytest.approx(0.2 + 0.18)
    assert price("anthropic:claude-sonnet-5-5", 1_000_000, 0, cache_write=1_000_000) == pytest.approx(2.5)
    [m] = priced(CATALOG, '{"openai:gpt-5.5": [5, 30, 0.5, 5]}')
    assert (m.price_cache_read_per_mtok, m.price_cache_write_per_mtok) == (0.5, 5.0)
    [m] = priced(CATALOG, '{"openai:gpt-5.5": [5, 30]}')
    assert m.price_cache_read_per_mtok is None  # unknown: charged as ordinary input, never as free


def test_anthropic_cache_writes_reported_by_their_lifetime_are_counted():
    """langchain-anthropic reports cache writes under their lifetime (5 minutes, 1 hour) and sets the generic count to
    0, so they were priced as plain input. Both the reported cost and a run's spending limit count them."""
    from anthropic.types import Usage
    from langchain_anthropic.chat_models import _create_usage_metadata

    from agentcanvas.adapters.langchain.spend import _counts
    from agentcanvas.registry import token_counts

    for five, hour in ((15000, 0), (0, 15000), (10000, 5000)):
        ttl = {"ephemeral_5m_input_tokens": five, "ephemeral_1h_input_tokens": hour}
        usage = Usage(input_tokens=200, output_tokens=500, cache_creation_input_tokens=15000, cache_read_input_tokens=0,
                      cache_creation=ttl)  # type: ignore[arg-type]  # fmt: skip
        meta = _create_usage_metadata(usage)
        assert token_counts(meta)["cache_write_tokens"] == 15000 == _counts(meta)["cache_write_tokens"]
    generic = {"input_tokens": 100, "input_token_details": {"cache_creation": 40}}  # other providers, older versions
    assert token_counts(generic)["cache_write_tokens"] == 40 == _counts(generic)["cache_write_tokens"]


def test_cache_reads_do_not_use_up_a_token_cap():
    from agentcanvas.registry import billed_tokens, token_counts

    meta = {"input_tokens": 15_000, "output_tokens": 300,
            "input_token_details": {"cache_read": 14_000, "cache_creation": 0}}  # fmt: skip
    counts = token_counts(meta)
    assert counts == {"input_tokens": 15_000, "output_tokens": 300, "cache_read_tokens": 14_000,
                      "cache_write_tokens": 0}  # fmt: skip
    assert billed_tokens(counts) == 1_300
    assert token_counts(None) == {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
                                  "cache_write_tokens": 0}  # fmt: skip


async def test_the_copilot_counts_what_came_from_the_prompt_cache():
    from langchain_core.messages import AIMessage

    from agentcanvas.adapters.langchain.models import LangChainModels

    class Cached:
        def bind_tools(self, specs):
            return self

        async def ainvoke(self, messages):
            return AIMessage(content="ok", usage_metadata={
                "input_tokens": 15_000, "output_tokens": 200, "total_tokens": 15_200,
                "input_token_details": {"cache_read": 14_000, "cache_creation": 500},
            })  # fmt: skip

    class Res:
        def model(self, name, config):
            return Cached()

    usage: dict[str, int] = {}
    await LangChainModels().chat(Res(), "anthropic:claude-sonnet-5-5", [{"role": "user", "content": "hi"}], [], usage)
    assert tokens_of(usage) == {"input_tokens": 15_000, "output_tokens": 200, "cache_read_tokens": 14_000,
                                "cache_write_tokens": 500}  # fmt: skip
    assert usage_cost("anthropic:claude-sonnet-5-5", usage) == pytest.approx(
        price("anthropic:claude-sonnet-5-5", 15_000, 200, cache_read=14_000, cache_write=500)
    )


def test_models_that_refuse_sampling_settings_are_not_sent_them():
    """Current Claude models answer 400 to a non-default temperature, and GPT-5 takes only the default: every template
    set temperature 0, so with a Claude or GPT-5 key the first model call failed."""
    from agentcanvas.adapters.langchain.nodes import chat_model_args
    from agentcanvas.registry import without_sampling
    from agentcanvas.services.workflows import with_default_model

    keys = {"ANTHROPIC_API_KEY": "a-key", "OPENAI_API_KEY": "o-key"}
    _, args = chat_model_args("anthropic:claude-sonnet-5-5", {"temperature": 0, "max_tokens": 900}, keys)
    assert "temperature" not in args and args["max_tokens"] == 900
    _, args = chat_model_args("openai:gpt-4.1", {"temperature": 0}, keys)
    assert args["temperature"] == 0  # a model that takes it keeps it
    _, args = chat_model_args("ollama:llama3.3", {"temperature": 0.3}, {})
    assert args["temperature"] == 0.3
    assert without_sampling("openai:gpt-5-mini", {"top_p": 0.5, "x": 1}) == ({"x": 1}, ["top_p"])
    doc = {"type": "model.chat", "config": {"model": "lmstudio:m", "temperature": 0, "max_tokens": 5}}
    swapped = with_default_model(doc, {"model": "anthropic:claude-sonnet-5-5"})
    assert swapped["config"] == {"max_tokens": 5, "model": "anthropic:claude-sonnet-5-5", "use_project_model": True}


@pytest.mark.parametrize(
    "model",
    [
        "anthropic:claude-haiku-4-5",
        "anthropic:claude-sonnet-4-5",
        "anthropic:claude-opus-4-1",
        "anthropic:claude-some-future-model",
    ],
)
def test_every_claude_model_refuses_sampling_settings(model):
    """The locked Anthropic SDK (2.x) sends API version 2026-10-21, which answers a temperature with a 400 on every
    Claude model, older or not in the catalog: runs, exports and W020 leave it out for the whole provider."""
    from test_frameworks import GREETER

    from agentcanvas.adapters.langchain.nodes import chat_model_args
    from agentcanvas.ir.models import Workflow
    from agentcanvas.registry import without_sampling
    from agentcanvas.sampling import refuses
    from agentcanvas.validation import validate

    assert refuses(model)
    assert without_sampling(model, {"temperature": 0, "top_k": 3}) == ({}, ["temperature", "top_k"])
    _, args = chat_model_args(model, {"temperature": 0.2, "max_tokens": 9}, {"ANTHROPIC_API_KEY": "a-key"})
    assert "temperature" not in args and args["max_tokens"] == 9
    res = {"id": "r", "type": "model.chat", "name": "m", "config": {"model": model, "temperature": 0}}
    wf = Workflow.model_validate({"id": "wf_s", "name": "s", **GREETER, "resources": [res]})
    assert [d.code for d in validate(wf) if d.code == "W020"] == ["W020"]
    info = default_registry().model(model)
    assert info is None or info.sampling is False  # the catalog says so too (the playground reads it)


def test_w020_names_a_sampling_setting_a_model_ignores():
    from test_frameworks import GREETER

    from agentcanvas.ir.models import Workflow
    from agentcanvas.validation import validate

    model = {"id": "r", "type": "model.chat", "name": "m",
             "config": {"model": "anthropic:claude-sonnet-5-5", "temperature": 0}}  # fmt: skip
    wf = Workflow.model_validate({"id": "wf_s", "name": "s", **GREETER, "resources": [model]})
    found = [d for d in validate(wf) if d.code == "W020"]
    assert len(found) == 1 and "temperature" in found[0].message


def test_the_catalog_lists_current_models_with_prices():
    reg = default_registry()
    for model in (
        "anthropic:claude-haiku-5-5",
        "anthropic:claude-fable-5-1",
        "openai:gpt-6.1-sol",
        "openai:gpt-6-luna",
    ):
        info = reg.model(model)
        assert info is not None and info.price_in_per_mtok is not None, model
    assert price("anthropic:claude-haiku-5-5", 100_000, 1_000_000) == pytest.approx(0.01 + 0.5)


def test_every_claude_model_the_platform_serves_is_priced_and_refuses_sampling():
    """Claude Managed Agents takes these ids (designs/managed.py), and a canvas may use any of them: an id missing
    from the catalog was priced at nothing, so a budget never stopped a run on it."""
    from agentcanvas.designs import managed

    reg = default_registry()
    for name in managed.MODELS:
        info = reg.model(f"anthropic:{name}")
        assert info is not None, name
        assert None not in (info.price_in_per_mtok, info.price_out_per_mtok, info.price_cache_read_per_mtok,
                            info.price_cache_write_per_mtok), name  # fmt: skip
        assert info.sampling is False, name
    assert reg.model("anthropic:claude-sonnet-5-5").price_cache_read_per_mtok == 0.2  # type: ignore[union-attr]
    assert price("anthropic:claude-opus-4-7", 1_000_000, 0) == pytest.approx(5.0)


def test_a_long_prompt_is_charged_the_long_context_tier():
    """Claude Haiku 5.5 costs $0.10 / $0.50 per MTok up to 100K prompt tokens and $0.50 / $2.50 above that."""
    assert price("anthropic:claude-haiku-5-5", 100_000, 10_000) == pytest.approx((100_000 * 0.1 + 10_000 * 0.5) / 1e6)
    assert price("anthropic:claude-haiku-5-5", 100_001, 10_000) == pytest.approx((100_001 * 0.5 + 10_000 * 2.5) / 1e6)
    cached = price("anthropic:claude-haiku-5-5", 200_000, 0, cache_read=150_000)
    assert cached == pytest.approx((50_000 * 0.5 + 150_000 * 0.05) / 1e6)  # cache reads scaled like the input
    assert price("anthropic:claude-opus-5-5", 900_000, 0) == pytest.approx(3.6)  # no tier: one price


def test_a_judges_calls_are_priced_one_by_one():
    """Two judge calls of 80K prompt tokens each stay under Claude Haiku 5.5's 100K long-context threshold: they cost
    twice one call, not the long-context price of 160K."""
    from agentcanvas.runtime.runner import add_call
    from agentcanvas.services.online import judge_cost

    model = "anthropic:claude-haiku-5-5"
    usage: dict[str, int] = {}
    for _ in range(2):
        add_call(usage, model, {"input_tokens": 80_000, "output_tokens": 1_000, "cache_read_tokens": 20_000})
    one = price(model, 80_000, 1_000, cache_read=20_000)
    assert one is not None and judge_cost({model: usage}) == (162_000, round(2 * one, 6))


def test_a_dated_version_of_a_model_refuses_sampling_like_its_catalog_entry():
    from agentcanvas.sampling import refuses

    assert refuses("openai:gpt-5-mini-2025-08-07") and refuses("openai:gpt-6.1-sol-preview")
    assert not refuses("openai:gpt-4.1") and not refuses("ollama:llama3.3") and not refuses("openai:gpt-5.5x")


def test_templates_use_the_current_quick_model():
    import json

    from agentcanvas.services.workflows import TEMPLATES

    text = " ".join(p.read_text() for p in TEMPLATES.glob("*.ir.json"))
    assert "claude-haiku-4-5" not in text and "claude-haiku-5-5" in text
    assert all(json.loads(p.read_text()) for p in TEMPLATES.glob("*.ir.json"))


def test_w023_warns_about_a_model_the_provider_retires():
    from test_frameworks import GREETER

    from agentcanvas.ir.models import Workflow
    from agentcanvas.validation import validate

    config = {"model": "anthropic:claude-haiku-5-5", "fallbacks": ["anthropic:claude-sonnet-4-5"]}
    model = {"id": "r", "type": "model.chat", "name": "m", "config": config}
    wf = Workflow.model_validate({"id": "wf_r", "name": "r", **GREETER, "resources": [model]})
    [found] = [d for d in validate(wf) if d.code == "W023"]
    assert "2026-11-30" in found.message and found.path == "config.fallbacks[0]"


async def test_a_retiring_model_is_not_offered_for_new_choices(app, api_client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    ids = [m["id"] for m in (await api_client.get("/v1/projects/prj_default/chat-models")).json()]
    assert "anthropic:claude-haiku-5-5" in ids and "anthropic:claude-sonnet-4-5" not in ids


def test_the_catalog_knows_when_providers_stop_serving_a_model():
    """OpenAI shuts GPT-5 mini down on 2026-12-11 and Google routes Gemini 2.5 away on 2026-12-01: W023 warns, new
    choices do not offer them, and their replacements are listed (unpriced until their list prices are checked)."""
    from datetime import date

    reg = default_registry()
    for model, day in (("openai:gpt-5-mini", "2026-12-11"), ("google_genai:gemini-2.5-pro", "2026-12-01"),
                       ("google_genai:gemini-2.5-flash", "2026-12-01")):  # fmt: skip
        info = reg.model(model)
        assert info is not None and info.retires == date.fromisoformat(day), model
    for model in ("openai:gpt-5.6-sol", "openai:gpt-5.6-terra", "openai:gpt-5.6-luna", "google_genai:gemini-3.8-flash"):
        info = reg.model(model)
        assert info is not None and info.retires is None, model
