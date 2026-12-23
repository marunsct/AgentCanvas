"""The wall-clock backstop (OPS-3): a run whose workflow sets no time limit stops after AGENTCANVAS_MAX_RUN_SECONDS (an
organisation may set less), a framework that will not stop is left behind after AGENTCANVAS_RUN_CLOSE_TIMEOUT_S so
the run is saved anyway, the pod reports its oldest and overdue runs, and publishing a workflow on a local model with
no time limit warns (W097)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest
from test_runs_v1 import events, linear, make, script

from agentcanvas.errors import InvalidInput
from agentcanvas.ir.models import Workflow
from agentcanvas.runtime.runner import OVERDUE_GRACE_S, RunHandle, Runner
from agentcanvas.services import org_settings
from agentcanvas.settings import Settings
from agentcanvas.validation import validate


@pytest.fixture
async def settings(settings):  # the suite's settings, with a backstop short enough to see
    return settings.model_copy(update={"max_run_seconds": 0.4})


async def test_a_run_with_no_time_limit_of_its_own_stops_at_the_servers_limit(api_client):
    """A model server or tool that never answered held the run, its conversation and its slot for ever."""
    wf = await make(api_client, linear(script("n_slow", "examples.scripts:slow"), channels=("out", "seconds")))
    started = time.perf_counter()
    r = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": 30}})
    fin = events(r.text)[-1]
    assert time.perf_counter() - started < 10
    assert fin["type"] == "RUN_ERROR" and fin["code"] == "run_timeout", fin
    assert "longer than 0.4 s" in fin["message"] and "AGENTCANVAS_MAX_RUN_SECONDS" in fin["message"]
    assert (await api_client.get(f"/v1/runs/{fin['runId']}")).json()["status"] == "error"
    # the run-error help explains it in plain words
    from agentcanvas.validation.help import run_error_help

    found = run_error_help(fin["message"])
    assert found and "Seconds per run" in found["fix"]


async def test_the_workflows_own_time_limit_wins_over_the_servers(api_client):
    nodes = [script("n_slow", "examples.scripts:slow")]
    ir = linear(*nodes, channels=("out", "seconds"), settings={"budget": {"max_seconds": 5}})
    wf = await make(api_client, ir)
    r = await api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {"seconds": 0.8}})
    assert events(r.text)[-1]["type"] == "RUN_FINISHED"  # past the server's 0.4 s, within its own 5 s


def test_an_organisation_may_lower_the_longest_run_but_not_raise_it():
    server = Settings(env="test", max_run_seconds=21600)
    assert org_settings.apply_server(server, {"max_run_seconds": 900}).max_run_seconds == 900
    assert org_settings.apply_server(server, {"max_run_seconds": 90000}).max_run_seconds == 21600
    assert org_settings.apply_server(server, None).max_run_seconds == 21600
    with pytest.raises(InvalidInput, match="AGENTCANVAS_MAX_RUN_SECONDS"):
        org_settings.check(server, {"max_run_seconds": 90000})
    unlimited = Settings(env="test", max_run_seconds=0)
    org_settings.check(unlimited, {"max_run_seconds": 90000})  # 0 = no limit: any limit is lower
    assert org_settings.apply_server(unlimited, {"max_run_seconds": 90000}).max_run_seconds == 90000


async def test_a_framework_that_ignores_the_stop_is_left_behind_and_the_run_saved():
    """events.aclose() was awaited without a limit: a framework stuck in a call that swallows cancellation kept the
    run 'running', its conversation busy and its slot taken."""
    finished = asyncio.Event()

    async def stubborn() -> AsyncIterator[dict[str, Any]]:
        try:
            yield {"type": "RUN_STARTED"}
        finally:
            try:
                await asyncio.sleep(2)
            except asyncio.CancelledError:  # swallowed: winds down in its own time
                await asyncio.sleep(0.3)
            finished.set()

    stream = stubborn()
    await anext(stream)
    runner = SimpleNamespace(close_timeout_s=0.1)
    h = SimpleNamespace(run_id="run_stuck")
    started = time.perf_counter()
    await Runner._close_events(runner, h, stream)  # type: ignore[arg-type]
    assert time.perf_counter() - started < 1  # not the 2 s the framework would have taken
    assert not finished.is_set()
    await asyncio.wait_for(finished.wait(), 2)  # it still winds down in the background

    async def polite() -> AsyncIterator[dict[str, Any]]:
        try:
            yield {"type": "RUN_STARTED"}
        finally:
            finished.set()

    finished.clear()
    stream = polite()
    await anext(stream)
    await Runner._close_events(SimpleNamespace(close_timeout_s=5), h, stream)  # type: ignore[arg-type]
    assert finished.is_set()


async def test_the_pod_reports_its_oldest_run_and_the_runs_past_their_limit():
    runner = Runner.__new__(Runner)
    runner.close_timeout_s = 30.0
    now = time.perf_counter()

    def handle(run_id: str, age: float, limit: float | None, **extra: Any) -> RunHandle:
        h = RunHandle(run_id, "th", "wf", admitted_at=now - age, time_limit_s=limit, **extra)
        h.task = object()  # type: ignore[assignment]
        return h

    stuck = 100 + 30 + OVERDUE_GRACE_S + 50
    done = handle("done", 9999, 1)
    done.done.set()
    runner.handles = {  # type: ignore[assignment]
        "a": handle("a", 20, 100),
        "b": handle("b", stuck, 100),  # past its limit, the close timeout and the grace: stuck
        "c": handle("c", 5000, None),  # no limit: long, but not overdue
        "d": done,  # ended: neither
        "e": handle("e", 9000, 1, waiting=True),  # still in the queue: not running yet
    }
    assert runner.overdue_runs() == 1
    assert 4999 < runner.oldest_run_s() < 5100
    runner.handles = {}  # type: ignore[assignment]
    assert runner.oldest_run_s() == 0 and runner.overdue_runs() == 0


def _on(model: str, budget: dict[str, Any] | None = None) -> Workflow:
    ir: dict[str, Any] = {
        "id": "wf_local", "name": "local", "state": {"channels": [{"name": "q"}, {"name": "out"}]},
        "nodes": [{"id": "n_llm", "type": "core.llm", "name": "ask",
                   "config": {"prompt": "{{ state.q }}", "output": "out"}}],
        "resources": [{"id": "r_m", "type": "model.chat", "name": "local_model", "config": {"model": model}}],
        "edges": [
            {"id": "e0", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_llm"}},
            {"id": "e1", "kind": "flow", "source": {"node": "n_llm"}, "target": {"node": "END"}},
            {"id": "w", "kind": "wiring", "source": {"node": "r_m"}, "target": {"node": "n_llm", "port": "model"}},
        ],
    }  # fmt: skip
    if budget:
        ir["settings"] = {"budget": budget}
    return Workflow.model_validate(ir)


def test_publishing_on_a_local_model_with_no_time_limit_warns():
    [w] = [d for d in validate(_on("ollama:llama3.3"), publishing=True) if d.code == "W097"]
    assert w.severity == "warning" and w.node_id == "r_m" and "local_model" in w.message
    assert not [d for d in validate(_on("ollama:llama3.3")) if d.code == "W097"]  # the editor: not yet
    limited = _on("ollama:llama3.3", {"max_seconds": 300})
    assert not [d for d in validate(limited, publishing=True) if d.code == "W097"]
    hosted = _on("anthropic:claude-sonnet-5-5")
    assert not [d for d in validate(hosted, publishing=True) if d.code == "W097"]
