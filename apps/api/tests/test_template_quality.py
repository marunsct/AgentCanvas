"""What the starter templates have in common, checked in all of them (and in the wizards' own steps): they work with a
small model on one's own computer, which is slower and answers less neatly than the large ones they were written
with, and nobody approves something without seeing where it goes."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest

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
