"""HELP-10: no engineer vocabulary where a beginner reads. The editor says "data field" for a state channel, and
"+ Data field" for the button that adds one; the help for every problem, the guide, the in-app help and the guided
tour use the same words, and the beginner's guide needs no JSON at all."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
GUIDE = ROOT / "docs" / "user-guide"
HELP = ROOT / "apps" / "api" / "agentcanvas" / "validation" / "help.json"
WEB = ROOT / "apps" / "web" / "src"
# what the editor no longer says: the words for a data field and its button, and a template language's name
EVERYWHERE = [r"\bstate channels?\b", r"\+ Channel\b", r"\bJinja\b"]
# the pages and texts a first-time user meets: no JSON, no channels (Slack's and Teams' are fine), no reducers
BEGINNER = [*EVERYWHERE, r"\bJSON\b", r"(?<!Slack )(?<!Teams )\bchannels?\b", r"\breducers?\b", r"\bpayloads?\b"]
IN_APP = [
    WEB / "help" / "HelpDrawer.tsx",
    WEB / "tutor" / "steps.ts",
    WEB / "inspector" / "StateDesigner.tsx",
    WEB / "app" / "wizards" / "WizardsPage.tsx",  # the outcome wizards and the Go-live checklist (HELP-8)
    WEB / "release" / "GoLive.tsx",
]


def _found(text: str, words: list[str]) -> list[str]:
    return [m.group(0) for w in words for m in re.finditer(w, text)]


def _strings(x: object) -> list[str]:
    if isinstance(x, dict):
        return [s for v in x.values() for s in _strings(v)]
    if isinstance(x, list):
        return [s for v in x for s in _strings(v)]
    return [x] if isinstance(x, str) else []


def test_the_help_for_every_problem_uses_the_editor_s_words():
    texts = _strings(json.loads(HELP.read_text()))
    bad = {t[:80]: _found(t, EVERYWHERE) for t in texts if _found(t, EVERYWHERE)}
    assert not bad, bad


@pytest.mark.parametrize("page", sorted(p.name for p in GUIDE.glob("*.md")))
def test_the_user_guide_uses_the_editor_s_words(page: str):
    assert not _found((GUIDE / page).read_text(), EVERYWHERE), page


def test_the_beginner_s_guide_needs_no_json_and_no_engineer_words():
    assert not _found((GUIDE / "beginner-guide.md").read_text(), BEGINNER)


@pytest.mark.parametrize("path", IN_APP, ids=lambda p: p.name)
def test_the_in_app_help_the_tour_and_the_data_fields_panel_use_the_editor_s_words(path: Path):
    text = path.read_text()
    shown = re.findall(r">([^<>{}]+)<|\"([^\"]{12,})\"|“([^”]+)”", text)  # text in markup, long strings, quoted names
    words = " ".join(part for parts in shown for part in parts)
    assert not _found(words, EVERYWHERE), path.name


def test_the_validator_says_data_field():
    from agentcanvas.ir.models import Workflow
    from agentcanvas.validation import validate

    wf = Workflow.model_validate({"id": "wf_v", "name": "v", "state": {"channels": [{"name": "out"}]}, "nodes": [
        {"id": "n", "type": "core.set", "name": "fill", "config": {"values": {"summary": "{{ state.ticket }}"}}}],
        "edges": [{"id": "e1", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n"}},
                  {"id": "e2", "kind": "flow", "source": {"node": "n"}, "target": {"node": "END"}}]})  # fmt: skip
    said = [d.message for d in validate(wf) if d.code in ("E021", "E023")]
    assert said and all("which is not a data field of this workflow" in m for m in said), said
    assert not [m for m in said if "channel" in m]


def test_every_problem_has_one_help_entry():
    """W028 was given to two problems (a browser agent acting without approval, a cloud model without credentials):
    help.json kept both keys, JSON loading kept the last, and the browser warning showed the cloud model's help."""
    keys: list[str] = []

    def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
        keys.extend(k for k, _ in items if re.fullmatch(r"[EW]\d{3}", k))
        return dict(items)

    json.loads(HELP.read_text(), object_pairs_hook=pairs)
    assert not sorted({k for k in keys if keys.count(k) > 1})
