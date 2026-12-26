"""Conditions over whole and decimal numbers: a score of 1 is at least 0.8, on every framework and in every export."""

from __future__ import annotations

import json

import pytest
from test_catalog import workflow
from test_flow_frameworks import _run
from test_mastra import _node
from test_mastra import installed as with_mastra

from agentcanvas.adapters import create_adapter
from agentcanvas.adapters import supersteps as rt
from agentcanvas.expr import ExpressionError, eval_condition, eval_expression
from agentcanvas.ir.models import Workflow
from agentcanvas.validation.policies import Policy, check_policies

STATE = {"score": 1, "zero": 0, "amount": 150, "half": 0.5, "exact": 2.0, "big": 9007199254740993, "list": [1, 0.5],
         "group": {"n": 1}, "text": "a"}  # fmt: skip
HOLDS = [
    "state.score >= 0.8", "!(state.zero >= 0.8)", "state.amount > 100.0", "state.zero < 0.1", "state.score <= 1.0",
    "0.8 < state.score", "state.half < 1", "state.half > 0", "state.half != 1", "state.exact == 2", "2 == state.exact",
    "state.score == 1.0", "state.score != 1.5", "state.zero != 0.5",
    # nested
    "state.half >= 0.8 || state.score >= 0.8", "state.half >= 0.4 && state.score >= 0.8",
    "state.score > 0.5 ? state.amount > 100.0 : false", "state.list.exists(x, x > 0.8)", "state.list.all(x, x >= 0.5)",
    "state.list.filter(x, x > 0.8).size() == 1",
    # lists and groups
    "state.score in [0.5, 1.0]", "state.exact in [1, 2]", "!(state.half in [0, 1])", "!(state.zero in [0.5])",
    "state.list == [1.0, 0.5]", "state.list != [1.5, 0.5]", "state.group == {'n': 1.0}", "'n' in state.group",
    # exactly: as a decimal number, 9007199254740993 would be 9007199254740992
    "9007199254740993 > 9007199254740992.0", "9007199254740993 != 9007199254740992.0", "1u == 1", "2u == 2.0",
    "state.big > 9007199254740992.0", "!(state.big == 9007199254740992.0)", "!(state.big in [9007199254740992.0])",
    # sums of both are decimal
    "state.amount * 1.19 > 178.4", "state.amount * 1.19 < 178.6", "state.score / 2.0 == 0.5", "state.half + 1 == 1.5",
    "1 - state.half == 0.5", "state.score - 0.5 > 0", "0.5 + state.score * 2 == 2.5", "state.amount % 100.0 == 50",
    "5.5 % 2 == 1.5", "7 / 2 == 3",
]  # fmt: skip


@pytest.mark.parametrize("condition", HOLDS)
def test_whole_and_decimal_numbers_go_together(condition):
    assert eval_condition(condition, STATE) is True


@with_mastra
def test_an_exported_typescript_project_reads_them_the_same_way(tmp_path):
    holds = [c for c in HOLDS if "state.big" not in c]  # JavaScript's own numbers round one that long in the data
    asked = [*holds, "state.half % 0.0 == 1", "state.score * 'a' == 1"]
    script = f"""
import {{ condition }} from "./flow.ts";
const state = {json.dumps(STATE)};
console.log(JSON.stringify({json.dumps(asked)}.map((c: string) => {{
  try {{ return condition(c, state); }} catch (e) {{ return "ERR " + (e as Error).message; }}
}})));
"""
    got = _node(tmp_path, script)
    assert dict(zip(holds, got, strict=False)) == dict.fromkeys(holds, True)
    assert all(str(x).startswith("ERR ") for x in got[-2:])


def test_what_is_no_number_is_still_not_compared():
    for condition in ("state.text > 0.5", "state.score == 'a'", "state.half % 0.0 == 1", "state.score * 'a' == 1"):
        with pytest.raises(ExpressionError):
            eval_condition(condition, STATE)


def _loop(framework: str) -> Workflow:
    """Again and again until the score is good; the router's rules are decimal and the score is whole."""
    wf = workflow(
        channels=[{"name": "score", "type": {"type": "integer"}}, {"name": "out"}],
        nodes=[
            ("route", "core.router", {"cases": [{"when": "state.score >= 0.8", "route": "good"}], "default": "bad"}),
            ("good", "core.set", {"values": {"out": "good"}}),
            ("bad", "core.set", {"values": {"out": "bad"}}),
        ],
        flow=[("START", "route"), ("route", "good", "good"), ("route", "bad", "bad"), ("good", "END"), ("bad", "END")],
    )
    return wf.model_copy(update={"framework": framework})


@pytest.mark.parametrize("framework", ["langchain", "echo", "openai_agents"])
async def test_a_router_takes_the_right_path(framework):
    adapter = create_adapter(framework)
    async with adapter.persistence(None):
        for score, out in ((1, "good"), (0, "bad")):
            [events] = await _run(adapter, _loop(framework), {"score": score}, {})
            assert events[-1]["output"]["out"] == out, events[-1]


async def test_a_loop_ends_at_a_decimal_limit():
    async def more(state, run):
        return {"n": 1}

    again = rt.Step("again", "core.router", None, cases=[("state.n < 2.5", "loop")], default="done")
    steps = {"more": rt.Step("more", "core.set", more), "again": again}
    flow = rt.Flow("x", steps, ["more"], {"more": ["again"], "again": {"loop": ["more"], "done": ["END"]}},
                   {"n": ("sum", 0)}, ["n"], recursion_limit=20)  # fmt: skip
    end = [ev async for ev in rt.run(flow, None, rt.Run, input={})][-1]  # type: ignore[arg-type]
    assert end["outcome"] == "success" and end["output"]["n"] == 3


def test_an_event_filter_and_a_policy_compare_them_too():
    assert eval_expression("event.data.amount > 100.5", {"event": {"data": {"amount": 500}}})
    policy = Policy(name="few steps", scope="workflow", require="size(workflow.nodes) < 2.5")
    [found] = check_policies(_loop("langchain"), [policy])
    assert found.code == "E095"
    kept = policy.model_copy(update={"require": "size(workflow.nodes) < 3.5"})
    assert not check_policies(_loop("langchain"), [kept])
