"""What the starter templates have in common, checked in all of them (and in the wizards' own steps): they work with a
small model on one's own computer, which is slower and answers less neatly than the large ones they were written
with, and nobody approves something without seeing where it goes."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

import pytest
from test_templates import demo_resources

from agentcanvas.expr import eval_condition, render_template
from agentcanvas.services import recipes
from agentcanvas.services.workflows import TEMPLATES

P = "/v1/projects/prj_default"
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


def _recipients(name: str) -> set[str]:
    """The data fields that say where a step sends to."""
    found: set[str] = set()
    for n in _nodes(DOCS[name]):
        config = {**n["config"], **(n["config"].get("arguments") or {})}
        if n["type"].startswith(("action.", "connector.")):
            for key in ("to", "channel", "channel_id"):
                found |= set(re.findall(r"state\.(\w+)", str(config.get(key) or "")))
    return found


@pytest.mark.parametrize("name", DOCS)
def test_whoever_approves_sees_where_it_goes(name):
    """The follow-up of a meeting was approved without a word on who gets it."""
    for n in _nodes(DOCS[name]):
        if n["type"] == "core.approval":
            shown = {n["config"]["show"], *n["config"].get("also_show", [])}
            assert _recipients(name) <= shown, n["name"]


NOBODY = {  # template -> its input without the recipient, the recipient's field and one to answer with
    "email_reply": ({"email": "Where is my order?", "subject": "Order"}, "customer_email", "jo@example.com"),
    "meeting_notes": ({"transcript": "Ben: I'll do it.", "attendees": ""}, "attendees", "ben@example.com"),
    "quote_follow_up": ({"request": "Twenty notebooks", "customer": " "}, "customer", "ana@example.com"),
    "folder_digest": ({"folder_id": "1AbC", "days": "7"}, "slack_channel", "C0123456789"),
    "event_support_inbox": ({"subject": "Late", "email": "Where is AB-482913?"}, "sender", "jo@example.com"),
}


def test_every_template_that_sends_to_an_address_of_its_input_is_tried_without_one():
    asks = {t for t in DOCS if any(n["type"] == "core.approval" for n in _nodes(DOCS[t])) and _recipients(t)}
    assert asks == {*NOBODY, "lead_scoring_pro", "wizard approve_requests"}  # its form requires the address


@pytest.mark.parametrize("name", NOBODY)
async def test_a_missing_recipient_is_asked_for_before_anyone_approves(app, api_client, name):
    """An empty To failed after a person had read and approved the text: their decision was lost."""
    demo = demo_resources(app)
    app.state.resources_factory = lambda thread_id, wf: demo
    given, field, answer = NOBODY[name]
    wf = (await api_client.post(f"{P}/workflows", json={"name": name, "template": name})).json()

    async def step(path: str, body: dict[str, Any]) -> dict[str, Any]:
        text = (await api_client.post(path, json={**body, "dry_run": True, "mode": "debug"})).text
        return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")][-1]

    last = await step(f"/v1/workflows/{wf['id']}/runs/stream", {"input": given})
    asked = last["interrupts"][0]["payload"]
    assert asked["kind"] == "input" and "ype the" in asked["prompt"], asked
    again = await step(f"/v1/threads/{last['threadId']}/resume", {"value": " "})
    assert again["interrupts"][0]["payload"]["kind"] == "input"
    then = await step(f"/v1/threads/{last['threadId']}/resume", {"value": answer})
    seen = then["interrupts"][0]["payload"]
    assert seen["kind"] == "approval" and seen["about"][field] == answer, seen
    done = await step(f"/v1/threads/{last['threadId']}/resume", {"value": {"approved": True}})
    assert done["type"] == "RUN_FINISHED", done  # nothing else that was left out stops it after the decision


async def test_a_hot_lead_without_an_address_gets_no_draft_nobody_can_send(app, api_client):
    demo = demo_resources(app)
    app.state.resources_factory = lambda thread_id, wf: demo
    lead = {**DOCS["lead_scoring_pro"]["metadata"]["gallery"]["sample_input"]["lead"], "email": ""}
    wf = (await api_client.post(f"{P}/workflows", json={"name": "Leads", "template": "lead_scoring_pro"})).json()
    body = {"input": {"lead": lead}, "dry_run": True, "mode": "debug"}
    text = (await api_client.post(f"/v1/workflows/{wf['id']}/runs/stream", json=body)).text
    last = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")][-1]
    assert last["type"] == "RUN_FINISHED" and not last.get("interrupts"), last
    assert "without an e-mail address" in last["output"]["next_step"]


async def test_an_editor_who_sends_a_post_back_says_what_should_change(app, api_client):
    """Reject only sent the draft round again: the writer was not told why."""
    demo = demo_resources(app)
    app.state.resources_factory = lambda thread_id, wf: demo
    wf = (await api_client.post(f"{P}/workflows", json={"name": "Post", "template": "blog_writer"})).json()

    async def step(path: str, body: dict[str, Any]) -> dict[str, Any]:
        text = (await api_client.post(path, json=body)).text
        return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")][-1]

    last = await step(f"/v1/workflows/{wf['id']}/runs/stream", {"input": {"topic": "Tea", "audience": "all"}})
    resume = f"/v1/threads/{last['threadId']}/resume"
    asked = await step(resume, {"value": {"approved": False}})
    assert asked["interrupts"][0]["payload"]["prompt"].startswith("What should change")
    again = await step(resume, {"value": "Shorter, please"})
    assert again["interrupts"][0]["payload"]["kind"] == "approval"
    writer = next(n for n in _nodes(DOCS["blog_writer"]) if n["id"] == "n_revise")
    assert "{{ state.changes }}" in writer["config"]["prompt"]


def test_a_crew_that_cannot_look_anything_up_names_no_sources():
    """Asked for "facts with where they come from" and given no tool, the crew's researcher made up studies, their
    authors and percentages, which the editor kept."""
    crew, edit = [n["config"] for n in _nodes(DOCS["editorial_crew"]) if n["type"].startswith("crewai.")]
    for text in [t["description"] for t in crew["tasks"]] + [edit["description"]]:
        assert "[check: " in text and "language" in text, text
    assert "cannot look anything up" in crew["tasks"][0]["description"]
    assert "[check: " in edit["guardrail"]  # which used to send marked passages back
    notes, brief = [n["config"]["system_prompt"] for n in _nodes(DOCS["mixed_team"]) if n["type"] == "core.agent"]
    assert "cannot look anything up" in notes and "[check: " in notes and "[check: " in brief


def test_without_a_model_key_the_support_triage_still_gets_its_one_word():
    """The demo model knew the prompt's older words only: the whole prompt came back as the urgency."""
    from langchain_core.messages import HumanMessage

    from agentcanvas.adapters.langchain.testing import DemoChatModel

    asked = [str(n["config"].get("prompt")) for name in ("support_triage", "ticket_triage") for n in _nodes(DOCS[name])]
    asked = [p for p in asked if "high or low" in p]
    assert asked and all(DemoChatModel().invoke([HumanMessage(p)]).content == "low" for p in asked)
