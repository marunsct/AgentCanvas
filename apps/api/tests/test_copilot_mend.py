"""What weak and local models write almost right (test by persona, 2026-12-26): miscounted brackets in a long list of
changes, and tool calls written into the answer. The samples are shortened from what a local model sent."""

from __future__ import annotations

import json
import random

import pytest
from test_copilot import SETTINGS, ask, call, new_workflow, of, script

from agentcanvas.copilot.mend import Shown, mended, written_calls
from agentcanvas.copilot.service import sentences

NODE = (
    '{"op": "AddNode", "node": {"id": "n_a", "type": "core.llm", "name": "a", '
    '"config": {"prompt": "x }] {", "output": "y"}'
)
CONNECT = '{"op": "Connect", "edge": {"id": "e1", "source": "START", "target": "n_a"}}'
WHOLE = json.loads(f"[{NODE}}}}}, {CONNECT}]")


@pytest.mark.parametrize(
    "text",
    [
        f"[{NODE}}}, {CONNECT}]",  # one closing bracket missing before the next change
        f"[{NODE}, {CONNECT}]",  # two
        f"[{NODE}}}}}}}, {CONNECT}]",  # one too many
        f"[{NODE}}}}}], {CONNECT}]",  # the list ended too early
        f"[{NODE}}}}}, {CONNECT}",  # and never
        f"[{NODE}}}}}, {CONNECT},]",  # a comma too many
        f"[{NODE}}}}}, {CONNECT[:-2]}]",
    ],
)
def test_miscounted_brackets_are_put_right(text):
    with pytest.raises(ValueError):
        json.loads(text)
    assert mended(text) == WHOLE


def test_an_unclosed_list_inside_a_change_does_not_swallow_the_next():
    text = '[{"op": "AddNode", "node": {"id": "r", "config": {"cases": [{"when": "a", "route": "b"}}}, ' + CONNECT + "]"
    first, second = mended(text)
    assert first["node"]["config"]["cases"] == [{"when": "a", "route": "b"}] and second["op"] == "Connect"


def test_a_bracket_of_the_wrong_kind_is_put_right():
    assert mended('{"extract": ["{\\"a\\": [1]}"}, "draft": ["Hi"]}') == {"extract": ['{"a": [1]}'], "draft": ["Hi"]}


@pytest.mark.parametrize(
    "text",
    [
        '[{"op": "AddNode", "node": {"id": "n_a", "config": {"prompt": "Write a',  # cut off: what is missing is content
        '[{"op": "UpdateMeta", ',
        '[{"op": "AddNode", "node": {"id": "n_a", "config": {"prompt": "Write"',
        '[{"op" "AddNode"}]',
        '{"a": ["x"], "a value without a name"}',
        "[" * 40,
        "",
        "]",
    ],
)
def test_what_is_not_a_slip_of_a_bracket_is_not_guessed(text):
    assert mended(text) is None


def test_mending_keeps_every_name_and_value():
    """Whatever bracket goes missing or is doubled, the names and texts of the result are the ones that were sent."""
    rng = random.Random(7)
    whole = json.dumps(WHOLE).replace("x }] {", "x")  # brackets in the text are text
    places = [i for i, c in enumerate(whole) if c in "{}[]"]
    read = 0
    for _ in range(300):
        i = rng.choice(places)
        text = whole[:i] + whole[i + 1 :] if rng.random() < 0.5 else whole[:i] + whole[i] + whole[i:]
        found = mended(text)
        if found is not None:
            read += 1
            assert set(json.dumps(found).split('"')[1::2]) <= set(whole.split('"')[1::2])
    assert read > 100


# ------------------------------------------------------------------------------------- calls written as text ----
WRITTEN = """Let me update the prompt:<tool_call>
<function=UpdateNode>
<parameter=id>
n_draft
</parameter>
<parameter=patch>
{"config": {"prompt": "Answer:\\n{{ state.message }}"}}
</parameter>
</function>
</tool_call>"""


def test_a_change_written_as_a_tool_call_is_a_proposed_change():
    text, calls = written_calls(WRITTEN)
    assert text == "Let me update the prompt:"
    patch = {"config": {"prompt": "Answer:\n{{ state.message }}"}}
    changes = [{"op": "UpdateNode", "id": "n_draft", "patch": patch}]
    assert calls == [{"name": "propose_changes", "args": {"commands": changes}}]


def test_other_ways_of_writing_a_call_are_read_too():
    two = "<function=get_block><parameter=type>core.llm</parameter></function><function=list_models></function>"
    assert written_calls(two) == (
        "",
        [{"name": "get_block", "args": {"type": "core.llm"}}, {"name": "list_models", "args": {}}],
    )
    hermes = 'I look.\n<tool_call>\n{"name": "get_block", "arguments": {"type": "core.llm"}}\n</tool_call>'
    assert written_calls(hermes) == ("I look.", [{"name": "get_block", "args": {"type": "core.llm"}}])
    assert written_calls("Use a < b and <b>bold</b>.") == ("Use a < b and <b>bold</b>.", [])


def test_the_markup_is_never_shown_while_it_is_written():
    for size in (1, 3, 7, 1000):
        shown = Shown()
        pieces = [shown.add(WRITTEN[i : i + size]) for i in range(0, len(WRITTEN), size)]
        assert "".join([*pieces, shown.rest()]) == "Let me update the prompt:"
    shown = Shown()
    assert "".join([*map(shown.add, "if a <b and a <"), shown.rest()]) == "if a <b and a <"


def test_a_turns_summaries_read_as_sentences():
    assert (
        sentences(["Set up the model.", "Add the steps", " Connect them; "])
        == "Set up the model. Add the steps. Connect them."
    )
    assert sentences(["Add the steps"]) == "Add the steps"


# -------------------------------------------------------------------------------------------- in a whole turn ----
@pytest.fixture
async def copilot_model(api_client):
    r = await api_client.put(SETTINGS, json={"source": "separate", "model": "anthropic:claude-haiku-4-5"})
    assert r.status_code == 200, r.text


async def test_a_turn_uses_what_the_model_wrote_almost_right(app, api_client, copilot_model):
    wf = (await new_workflow(api_client))["id"]
    meta = '[{"op": "UpdateMeta", "description": "greets"}'  # no closing bracket
    written = (
        "Now its name.<tool_call>\n<function=UpdateMeta>\n<parameter=name>\nGreeter two\n</parameter>\n</function>\n"
        "</tool_call>"
    )
    script(app, call("propose_changes", commands=meta, summary="Describe it"), written, "Done.")
    events = await ask(api_client, wf, "improve it")
    assert [(e["name"], e["ok"]) for e in of(events, "tool")] == [("propose_changes", True), ("propose_changes", True)]
    said = "".join(e["text"] for e in [*of(events, "text"), *of(events, "text_delta")])
    assert "<" not in said and "Now its name." in said
    [proposal] = [e["proposal"] for e in of(events, "proposal")]
    assert [c["op"] for c in proposal["commands"]] == ["UpdateMeta", "UpdateMeta"]


async def test_a_new_blocks_fields_written_beside_it_go_into_it(app, api_client, copilot_model):
    wf = (await new_workflow(api_client))["id"]
    node = {"id": "n_note", "type": "core.set", "name": "note", "config": {"values": {"greeting": "hi"}}}
    policies = {"retry": {"max_attempts": 2}, "timeout": 60}
    script(app, call("propose_changes", commands=[{"op": "AddNode", "node": node, "policies": policies}]), "Done.")
    events = await ask(api_client, wf, "add a note")
    assert [e["ok"] for e in of(events, "tool")] == [True], of(events, "tool")
    [proposal] = [e["proposal"] for e in of(events, "proposal")]
    assert proposal["commands"][0]["node"]["policies"]["retry"]["max_attempts"] == 2
    assert proposal["commands"][0]["node"]["policies"]["timeout"]["run_timeout"] == 60
