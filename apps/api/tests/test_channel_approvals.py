"""N6: an approval in a Slack or Teams conversation reads as text and labelled fields, never as a JSON string, and
nothing in it can mention people, hide an address or show a picture."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from agentcanvas.services import channels, teams

REQUEST = "**Who:** Sam Lee (sam@example.com)\n**What for:** a second monitor\n**Cost:** 180 EUR"


def _paused(payload: dict) -> tuple[str, str]:
    """The approval as Slack and as Teams show it."""
    res, items = (
        SimpleNamespace(status="interrupted", output=None),
        [{"id": "i1", "kind": "approval", "payload": payload}],
    )
    slack = channels.render(res, None, items, None, None)[1][0]["text"]["text"]
    card = teams.render(res, None, items, None, None)[1]
    shown = [b for b in card["body"] if b["type"] == "TextBlock"][1:]
    assert all("fontType" not in b for b in shown)
    return slack, "".join(b["text"] for b in shown)


def test_text_is_shown_as_text_with_its_lines():
    slack, card = _paused({"value": REQUEST})
    assert slack == ("*Do you approve?*\n*Who:* Sam Lee (sam@example.com)\n*What for:* a second monitor\n"
                     "*Cost:* 180 EUR")  # fmt: skip
    assert card == REQUEST.replace("\n", "\n\n")


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ({"cost_eur": 180, "urgent": True, "note": None}, "**Cost eur:** 180\n**Urgent:** Yes\n**Note:** -"),
        (["monitor", 2], "- monitor\n- 2"),
        ({"who": {"name": "Sam"}}, "**Who:** **Name:** Sam"),
        ({"text": "a\nb"}, "**Text:** \n  a\n  b"),
        ('{"a": 1}', '{"a": 1}'),
        (42, "42"),
        (0, "0"),
        (False, "No"),
        (None, ""),
        ("", ""),
    ],
)
def test_every_kind_of_value_reads_in_words(value, text):
    assert channels.asked({"value": value}) == text


def test_tool_calls_name_the_tool_and_its_arguments():
    calls = {"action_requests": [{"name": "send_email", "args": {"to": "sam@example.com"}}, {"name": "ping"}]}
    assert channels.asked(calls) == "**send_email**\n**To:** sam@example.com\n\n**ping**"


def test_nothing_in_a_value_mentions_people_or_hides_an_address():
    slack, card = _paused({"value": "<!channel> [your bank](https://evil.example/x) ![p](https://evil.example/p.png)"})
    assert "<!channel>" not in slack and "&lt;!channel&gt;" in slack
    for text in (slack, card):
        assert "your bank (https://evil.example/x)" in text and "](" not in text


def test_a_long_or_deep_value_is_cut():
    deep = json.loads('{"a":' * 60 + "1" + "}" * 60)
    assert '{"a": {' in channels.detail(deep)
    assert len(channels.detail({"x": "y" * 9000, "z": "y" * 9000})) <= channels.MAX_DETAIL
