"""The time limit of conditions, templates and schema checks counts work, not the clock: a machine that stands still
for a second ended runs ("the condition took longer than 1 s")."""

from __future__ import annotations

import time

import pytest

from agentcanvas import expr, schema_check, working_time


def _naps(monkeypatch) -> None:
    """Every sum in a condition stands still for longer than the condition's limit."""
    add = expr._BoundedEvaluator.addition

    def slow(self, tree):
        if len(tree.children) == 2:
            time.sleep(0.3)
        return add(self, tree)

    monkeypatch.setattr(expr._BoundedEvaluator, "addition", slow)


def test_a_condition_outlives_a_machine_that_stands_still(monkeypatch):
    monkeypatch.setattr(expr, "CEL_SECONDS", 0.2)
    _naps(monkeypatch)
    assert expr.eval_condition("state.n + 1 == 2 && state.n + 2 == 3 && state.n == 1", {"n": 1}) is True


def test_a_template_outlives_a_machine_that_stands_still(monkeypatch):
    monkeypatch.setattr(expr, "RENDER_SECONDS", 0.2)
    text = expr.render_template("{% for i in [1, 2] %}{{ state.nap() }}{{ i }}{% endfor %}",
                                {"nap": lambda: time.sleep(0.3) or ""})  # fmt: skip
    assert text == "12"


def test_a_schema_check_outlives_a_machine_that_stands_still(monkeypatch):
    class Slow(dict):
        def __contains__(self, key):
            time.sleep(0.3)
            return super().__contains__(key)

    monkeypatch.setattr(schema_check, "MAX_SECONDS", 0.2)
    schema = {"required": ["a"], "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}}}
    assert schema_check.first(schema, Slow(a=1, b=2)) is None


@pytest.mark.parametrize(
    ("steps", "spent"),
    [
        ([0.1, 5.0, 0.1], False),  # one long pause that the machine charged as work is left out
        ([0.4, 0.4, 0.4], False),  # 0.8 s without the longest
        ([0.4, 0.4, 0.4, 0.4], True),  # work that goes on is stopped
        ([5.0, 5.0], True),  # and so is a second long step
    ],
)
def test_only_the_longest_gap_is_left_out(monkeypatch, steps, spent):
    now = [100.0]
    monkeypatch.setattr(working_time.time, "thread_time", lambda: now[0])
    budget = working_time.Budget(1.0)
    got = False
    for step in steps:
        now[0] += step
        got = budget.spent()
    assert got is spent
