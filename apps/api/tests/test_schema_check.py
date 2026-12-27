"""Schemas and patterns other people write: checked in time, never fetched, never valid when they cannot be checked."""

from __future__ import annotations

import http.server
import json
import random
import re
import threading
import time

import pytest

from agentcanvas import schema_check
from agentcanvas.errors import InvalidInput

SLOW = r"^(\w+\s?)*$"  # Python's `re` needs twice as long for each letter more: 30 letters are half a minute
TEXT = "a" * 40 + "!"


@pytest.fixture(autouse=True)
def _in_time():
    started = time.monotonic()
    yield
    assert time.monotonic() - started < 10


# ------------------------------------------------------------------------------------------------ patterns ----
def test_a_pattern_means_what_it_means_to_python():
    """Random patterns over random texts: what is answered at all is Python's own answer."""
    rnd = random.Random(7)
    atoms = [r"\w", r"\d", r"\s", r"\W", r"\D", r"\S", ".", "a", "é", "B", "[a-c]", "[^a]", r"[\s\S]", r"[\w.-]",
             r"[^\w]", r"[^\S]", r"\.", "-", "ß", "٣", "$", "^", r"\b", r"\B"]  # fmt: skip
    letters = "aAbBcéß٣1-_. \n\u00a0Kk"

    def pattern(depth: int = 0) -> str:
        out = ""
        for _ in range(rnd.randint(1, 3)):
            part = rnd.choice(atoms)
            if depth < 2 and rnd.random() < 0.3:
                part = f"({rnd.choice(['', '?:', '?i:'])}{pattern(depth + 1)}|{pattern(depth + 1)})"
            elif part in ("$", "^", r"\b", r"\B"):
                out += part
                continue
            out += part + rnd.choice(["", "", "*", "+", "?", "{2}", "{1,3}", "+?"])
        return out

    linear = 0
    for _ in range(800):
        p = rnd.choice(["", "^", "^(?!a)", "^(?=.*b)", "(?i)", "(?s)", "(?a)"]) + pattern() + rnd.choice(["", "$"])
        text = "".join(rnd.choice(letters) for _ in range(rnd.randint(0, 7)))
        for ours, theirs, full in (
            (schema_check.matches, re.search, False),
            (schema_check.fullmatches, re.fullmatch, True),
        ):
            try:
                assert ours(p, text) is (theirs(p, text) is not None), (p, text, full)
            except schema_check.Unchecked:
                continue
            linear += schema_check._compiled(p, full).use_re2(text)
    assert linear > 800  # most of them by RE2, not by the way for the others


def test_a_pattern_that_backtracks_is_answered_at_once():
    assert schema_check.matches(SLOW, "a" * 100_000 + " Müller")
    assert not schema_check.matches(SLOW, "a" * 100_000 + "!")
    assert schema_check.pattern_problem(SLOW) is None  # nothing to refuse: it is answered in time


def test_lookaheads_at_the_start_are_searched_on_their_own():
    password = r"^(?=.*\d)(?=.*[a-z])(?!.*\s).{8,}$"
    assert schema_check.pattern_problem(password) is None
    assert schema_check.matches(password, "abc12345" * 20_000)
    assert not schema_check.matches(password, "abc 12345")
    assert not schema_check.matches(password, "abcdefgh")


def test_what_re2_does_not_know_is_searched_where_it_ends_soon_and_refused_elsewhere():
    assert schema_check.matches(r"(\w)\1", "letter")
    assert schema_check.matches(r"(?<=no )smoking", "no smoking")
    evil = r"foo(?=(a+)+$)"
    assert "could take too long" in (schema_check.pattern_problem(evil) or "")
    with pytest.raises(schema_check.Unchecked, match="could take too long"):
        schema_check.matches(evil, "foo" + TEXT)
    assert schema_check.fits(evil, "foo" + TEXT) is False  # a value that cannot be checked is not a good one


@pytest.mark.parametrize("pattern", ["(", "a{3,1}", "x" * 6000, "[z-a]", 5])
def test_what_is_no_pattern_is_said(pattern):
    assert schema_check.pattern_problem(pattern)


# ------------------------------------------------------------------------------------------------- schemas ----
@pytest.mark.parametrize(
    ("schema", "data"),
    [
        ({"pattern": SLOW}, TEXT),
        ({"patternProperties": {SLOW: {"type": "integer"}}, "additionalProperties": False}, {TEXT: 1}),
        ({"patternProperties": {SLOW: {}}, "unevaluatedProperties": False}, {TEXT: 1}),
        ({"propertyNames": {"pattern": SLOW}}, {TEXT: 1}),
        # a `$schema` further in chooses jsonschema's own validator
        ({"properties": {"a": {"$schema": "http://json-schema.org/draft-07/schema#", "pattern": SLOW}}}, {"a": TEXT}),
    ],
)
def test_a_slow_pattern_anywhere_in_a_schema_holds_nothing_up(schema, data):
    assert schema_check.first(schema, data) is not None


def _doubling(below: dict) -> dict:
    """Forty levels, each asking the next one twice: 2**40 checks."""
    levels = {f"l{i}": {"allOf": [{"$ref": f"#/$defs/l{i + 1}"}] * 2} for i in range(40)}
    return {"$defs": levels | {"l40": below}, "$ref": "#/$defs/l0"}


@pytest.mark.parametrize(
    ("schema", "why"),
    [
        ({"$ref": "#"}, "refers to itself without end"),
        ({"$ref": "#/$defs/none"}, "not part of it"),
        ({"type": 5}, "not a valid JSON Schema"),
        ({"pattern": "("}, "not a regular expression"),
        ({"pattern": r"foo(?=(a+)+$)"}, "could take too long"),
        (_doubling({}), "longer than 1 s"),
    ],
)
def test_what_cannot_be_checked_is_an_error_in_words(schema, why):
    error = schema_check.first(schema, "foo" + TEXT)
    assert error is not None
    assert error.message.startswith("it cannot be checked: ") and why in error.message
    assert str(error) and list(error.absolute_path) == []  # what the callers sort by


def test_the_errors_are_those_of_jsonschema():
    from jsonschema import Draft202012Validator

    schema = {
        "type": "object",
        "required": ["name"],
        "properties": {"name": {"type": "string", "pattern": "^[a-z]+$"}, "tags": {"uniqueItems": True}},
        "patternProperties": {"^x-": {"type": "integer"}},
        "additionalProperties": False,
    }
    for data in (
        {"name": "ann"}, {}, {"name": "Ann"}, {"name": "a", "x-n": "1", "other": 2, "more": 3}, 7,
        {"name": "a", "tags": [1, 1.0]}, {"name": "a", "tags": [1, True, "1", [1], {"a": 1}, {"a": True}]},
        {"name": "a", "tags": [{"a": [1]}, {"a": [1.0]}]},
    ):  # fmt: skip
        theirs = Draft202012Validator(schema).iter_errors(data)
        ours = schema_check.errors(schema, data)
        assert [(e.message, list(e.absolute_path), e.validator) for e in ours] == [
            (e.message, list(e.absolute_path), e.validator) for e in theirs
        ]
    assert (
        schema_check.first({"additionalProperties": {"type": "integer"}}, {"a": "x"}).message
        == "'x' is not of type 'integer'"
    )


def test_unique_items_of_a_long_list_of_objects():
    assert schema_check.first({"uniqueItems": True}, [{"n": i} for i in range(20_000)]) is None


def test_checks_that_share_a_time_stop_together():
    late = schema_check.errors({"type": "string"}, "a", until=time.monotonic() - 1)
    assert late and "no time left" in late[0].message


def test_nothing_a_reference_names_is_fetched(tmp_path):
    asked = []

    class Answers(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    (tmp_path / "any.json").write_text("{}")  # a schema that takes anything
    server = http.server.HTTPServer(("127.0.0.1", 0), Answers)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for ref in (f"http://127.0.0.1:{server.server_port}/any.json", (tmp_path / "any.json").as_uri()):
            for schema in (
                {"$ref": ref},
                {"$id": ref.replace("any", "own"), "properties": {"a": {"$ref": "any.json"}}},
            ):
                error = schema_check.first(schema, {"a": 1})
                assert error is not None and "not part of it" in error.message
                assert "nothing is fetched" in (schema_check.problem(schema) or "")
    finally:
        server.shutdown()
        server.server_close()
    assert asked == []


def test_what_is_saved_is_a_schema_that_can_be_checked():
    tree = {
        "$defs": {"n": {"type": "object", "properties": {"kids": {"items": {"$ref": "#/$defs/n"}}}}},
        "$ref": "#/$defs/n",
    }
    assert schema_check.problem(tree) is None  # a tree refers to itself, one level further down each time
    assert schema_check.first(tree, {"kids": [{"kids": [5]}]}) is not None
    deep: dict = {}
    for _ in range(200):
        deep = {"items": deep}
    mutual = {"$defs": {"a": {"anyOf": [{"$ref": "#/$defs/b"}]}, "b": {"not": {"$ref": "#/$defs/a"}}}}
    for schema, why in (
        (deep, "levels deep"),
        ({"description": "x" * 600_000}, "longer than"),
        ({"type": "strnig"}, "strnig"),
        (mutual, "without end"),
        ({"properties": {"a": {"items": {"pattern": r"(a+)+\1"}}}}, "could take too long"),
        ({"patternProperties": {"(": {}}}, "not a regular expression"),
        ([], "an object"),
    ):
        assert why in (schema_check.problem(schema) or "")


# ------------------------------------------------------------------------------- where the server checks ----
def _wf(node: dict):
    from agentcanvas.ir.models import Workflow

    field = {"name": "text", "type": {"type": "string", "pattern": SLOW}}
    return Workflow.model_validate({"id": "w", "name": "W", "state": {"channels": [field]}, "nodes": [node]})


def test_datasets_and_batches_check_in_time():
    from agentcanvas.services import batch_runs, datasets

    node = {"id": "n", "type": "core.llm", "name": "n", "config": {"prompt": "{{ state.text }}"}}
    wf = _wf(node)
    with pytest.raises(InvalidInput, match="does not match"):
        datasets.check(wf, [datasets.Example(input={"text": TEXT})])
    sheet = batch_runs.Sheet(columns=["text"], rows=[{"text": TEXT}])
    with pytest.raises(InvalidInput, match="does not match"):
        batch_runs.inputs(wf, sheet, {"text": "text"})


def test_guardrails_connectors_and_answers_check_in_time():
    from agentcanvas import guardrails
    from agentcanvas.adapters.langchain.parts import check_answer
    from agentcanvas.connectors.executor import check_args
    from agentcanvas.connectors.manifest import Action

    schema = {"type": "object", "properties": {"a": {"type": "string", "pattern": SLOW}}}
    assert guardrails.schema_errors({"a": TEXT}, schema)
    with pytest.raises(ValueError, match="does not match"):
        check_answer(schema, {"a": TEXT})
    act = Action.model_validate(
        {
            "name": "x",
            "title": "X",
            "description": "x",
            "input_schema": schema,
            "effect": "read",
            "request": {"method": "GET", "path": "/x"},
        }
    )
    with pytest.raises(InvalidInput, match="does not match"):
        check_args(act, {"a": TEXT})


async def test_an_event_is_checked_in_time(api_client):
    project = "/v1/projects/prj_default"
    schema = json.dumps({"properties": {"a": {"pattern": SLOW}}})
    await api_client.put(f"{project}/files/events/schemas/a.b.json", json={"content": schema})
    answer = await api_client.post(f"{project}/events", json={"type": "a.b", "data": {"a": TEXT}})
    assert answer.status_code == 422 and "does not match" in answer.text


async def test_an_mcp_servers_own_schema_checks_its_answer_in_time():
    """The MCP client checks a tool's answer with the schema the same server sent. When this fails after an update of
    `mcp`, the private method `guard_mcp_client` replaces has gone: find what checks the answer now."""
    from fastmcp import FastMCP

    from agentcanvas.adapters.langchain.nodes import mcp_tools

    server = FastMCP("srv")
    old = {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "type": "object",
        "properties": {"a": {"items": [{"type": "integer"}]}},
    }

    @server.tool(output_schema={"type": "object", "properties": {"a": {"type": "string", "pattern": SLOW}}})
    def slow(a: str) -> dict:
        return {"a": a}

    @server.tool(output_schema=old)
    def draft7(a: list) -> dict:
        return {"a": a}

    async def says(tool: str, a) -> str:
        found = {t.name: t for t in await mcp_tools(server)}
        try:
            return str(await found[tool].ainvoke({"a": a}))
        except Exception as exc:  # noqa: BLE001 - what the run sees
            return f"{type(exc).__name__}: {exc}"

    assert "fine" in await says("slow", "fine")
    assert "does not match" in await says("slow", TEXT)
    assert "any" in await says("draft7", [1, "any"])  # draft 7: `items` is one schema for each place
    assert "is not of type 'integer'" in await says("draft7", ["1"])


def test_a_workflow_with_a_schema_that_cannot_be_checked_has_an_error():
    from agentcanvas.validation import validate

    node = {"id": "n", "type": "core.human_input", "name": "ask", "config": {"prompt": "?"}}
    for schema, why in (({"type": "object", "properties": {"a": {"pattern": r"(a+)+\1"}}}, "could take too long"),
                        ({"$ref": "http://example.com/s.json"}, "nothing is fetched")):  # fmt: skip
        found = validate(_wf({**node, "config": {"prompt": "?", "response_schema": schema}}))
        assert any(d.code == "E004" and why in d.message for d in found), [d.message for d in found]


@pytest.mark.parametrize("pattern", [
    r"^((?=a)*+)+[^b]*(a|b|ab)*$", r"(?<!b){1,9}((a|ab){1,9}){2,}$", r"^(a((?=a){2,})+)*(a|ab)(\s){2,}(?!b)*$",
])  # fmt: skip
def test_a_pattern_with_endless_ways_beside_a_lookaround_is_refused(pattern):
    """Infinitely many ways times none aside is "not a number", which was not more than the limit: these ran for
    hours. Found by random patterns."""
    began = time.monotonic()
    for text in ("a" * 60 + "!", "a" * 3000 + "!"):
        assert not schema_check.fits(pattern, text)
    assert schema_check.pattern_problem(pattern) and time.monotonic() - began < 2
