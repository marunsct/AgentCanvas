"""What the starter templates have in common, checked in all of them (and in the wizards' own steps): they work with a
small model on one's own computer, which is slower and answers less neatly than the large ones they were written
with, and nobody approves something without seeing where it goes."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

import pytest

from agentcanvas.expr import eval_condition, render_template
from agentcanvas.services import recipes
from agentcanvas.services.workflows import TEMPLATES

DEMO = TEMPLATES.parents[2] / "examples" / "support_triage.ir.json"


def _documents() -> dict[str, dict[str, Any]]:
    """Every workflow a new user starts from: the templates, the demo, and the wizards that bring their own."""
    found = {p.name.removesuffix(".ir.json"): json.loads(p.read_text()) for p in sorted(TEMPLATES.glob("*.ir.json"))}
    found["support_triage"] = json.loads(DEMO.read_text())
    found |= {f"wizard {k}": r.workflow for k, r in recipes.all_recipes().items() if r.workflow}
    return found


DOCS = _documents()


def _nodes(doc: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for n in doc["nodes"]:
        yield n
        inside = (n.get("config") or {}).get("workflow")
        if isinstance(inside, dict):
            yield from _nodes(inside)


@pytest.mark.parametrize("name", DOCS)
def test_a_step_that_asks_a_model_has_time_for_a_long_answer(name):
    """Two pages take a model on one's own computer a minute or two: three tries of a minute each never finished
    (Trip planner, Blog writer), and every try began again."""
    limits = {n["name"]: ((n.get("policies") or {}).get("timeout") or {}).get("run_timeout") for n in _nodes(DOCS[name])
              if n["type"] in ("core.llm", "core.agent", "agent.deep", "core.decide")}  # fmt: skip
    assert not {k: s for k, s in limits.items() if s and s < 300}


def _one_word_steps(name: str) -> dict[str, str]:
    """Data field -> prompt, for each step that asks a model for one word."""
    return {n["config"]["output"]: n["config"]["prompt"] for n in _nodes(DOCS[name])
            if n["type"] == "core.llm" and "word" in n["config"]["prompt"].split("\n\n")[0]
            and "one" in n["config"]["prompt"] and "nothing else" in n["config"]["prompt"]}  # fmt: skip


def _paths_on(name: str, field: str) -> list[tuple[str, str]]:
    return [(c["when"], c["route"]) for n in _nodes(DOCS[name]) if n["type"] == "core.router"
            for c in n["config"]["cases"] if f"state.{field}" in c["when"]]  # fmt: skip


WORDS = {  # template -> the paths its model's word chooses
    "classify_and_route": {"question": "question", "complaint": "complaint", "other": None},
    "event_support_inbox": {"urgent": "urgent", "billing": None},
    "feedback_triage": {"negative": "negative", "positive": "positive", "neutral": None},
    "memory_concierge": {"forget": "forget", "remember": "remember", "answer": None},
    "policy_checker": {"compliant": "compliant", "issues": None, "not compliant": None, "non-compliant": None},
    "support_triage": {"high": "high", "low": None},
    "ticket_triage": {"high": "high", "low": None},
}
SAID = ["{w}", "{W}", " {w}.\n", "**{W}**", "**{W}**\n\nThe text speaks for itself, nothing negative, urgent or high.",
        "_{w}_", "{W}: it reads like one"]  # fmt: skip


@pytest.mark.parametrize("name", DOCS)
def test_a_path_that_follows_a_models_word_takes_it_as_a_model_writes_it(name):
    """Asked for one word, a small model answers "**Positive**", often with a reason after it: compared letter for
    letter, one happy customer in three went down the neutral path, and an urgent ticket was routine."""
    written = {n["config"].get("output") for n in _nodes(DOCS[name]) if n["type"] == "core.llm"}
    paths = {f: p for f in written if f and (p := _paths_on(name, f))}
    assert bool(paths) == (name in WORDS), "a new path on a model's word: add it to WORDS"
    for cases in paths.values():
        for word, route in WORDS[name].items():
            for said in SAID:
                text = said.format(w=word, W=word.capitalize())
                field = next(iter(paths))
                taken = next((r for when, r in cases if eval_condition(when, {field: text})), None)
                assert taken == route, (text, taken)


@pytest.mark.parametrize(("name", "column"), [("feedback_triage", "sentiment"), ("event_support_inbox", "category")])
def test_the_table_gets_the_word_and_not_how_the_model_wrote_it(name, column):
    step = next(n for n in _nodes(DOCS[name]) if n["type"] == "action.add_row")
    for said in SAID:
        assert render_template(step["config"]["values"][column], {column: said.format(w="billing", W="Billing")}) == (
            "billing"
        )
    assert render_template(step["config"]["values"][column], {column: ""}) == ""


def _read_by_people(name: str) -> dict[str, tuple[str, bool]]:
    """Step -> (its prompt, sent as an e-mail), for each AI step whose text a customer or colleague reads: a step
    sends, posts or saves it, or a person approves it. What a model only answers the caller with is not counted."""
    nodes = list(_nodes(DOCS[name]))
    acts = [json.dumps(n["config"]) for n in nodes if n["type"].startswith(("action.", "connector."))]
    mails = [str(n["config"].get("body")) for n in nodes if n["type"] == "action.email"]
    shown = {n["config"].get("show") for n in nodes if n["type"] == "core.approval"}
    out = {}
    for n in nodes:
        field = n["config"].get("output") if n["type"] == "core.llm" else None
        if field and not re.search(r"one (lowercase )?word", n["config"]["prompt"]) and (
            field in shown or any(re.search(rf"state\.{field}\b", a) for a in acts)
        ):  # fmt: skip
            out[n["name"]] = (n["config"]["prompt"], any(f"state.{field} " in m for m in mails))
    return out


READ = [(t, step) for t in DOCS for step in _read_by_people(t)]


@pytest.mark.parametrize(("name", "step"), READ)
def test_a_text_people_read_is_the_text_alone_in_their_language_with_nothing_made_up(name, step):
    """Drafts promised refunds nobody had checked, came in two versions with notes to the reader, held a subject line
    and Markdown a plain-text e-mail shows as it is, and answered German customers in English."""
    prompt, mailed = _read_by_people(name)[step]
    assert "language" in prompt, "say in which language it is written"
    assert re.search(r"[Rr]eply with [^.]* only", prompt), "ask for the text alone"
    assert re.search(
        r"\[check: |never invent|not recorded|only what it says|You do not know more|[Aa]dd nothing", prompt
    ), "no guesses"
    assert not mailed or ("no Markdown" in prompt and "no subject line" in prompt)


@pytest.mark.parametrize("name", ["classify_and_route", "ai_triage", "support_triage"])
def test_an_answer_no_person_reads_first_passes_on_what_it_cannot_know(name):
    prompts = [str(n["config"].get("prompt") or n["config"].get("system_prompt")) for n in _nodes(DOCS[name])]
    assert any("a colleague will check and get back to them" in p for p in prompts)


def _objects(schema: Any) -> Iterator[dict[str, Any]]:
    if isinstance(schema, dict):
        if isinstance(schema.get("properties"), dict):
            yield schema
        for v in schema.values():
            yield from _objects(v)


@pytest.mark.parametrize("name", DOCS)
def test_a_field_a_text_may_not_give_can_be_empty(name):
    """An optional text without null comes back as the word "null" or "None" from a small model, which a table or a
    mail then shows; asked for every time and allowed to be null, it is empty."""
    for n in _nodes(DOCS[name]):
        for schema in _objects(n["config"].get("response_format")):
            optional = set(schema["properties"]) - set(schema.get("required", []))
            assert not [k for k in optional if "string" in str(schema["properties"][k].get("type"))], n["name"]


def test_the_invoice_fields_may_all_be_missing():
    config = next(_nodes(DOCS["data_extraction"]))["config"]
    fields = config["response_format"]["properties"].values()
    assert all("null" in f["type"] for f in fields) and "to null" in config["system_prompt"]
