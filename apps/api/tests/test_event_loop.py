"""Nothing a request or a run start does may hold the event loop: one blocked call stops every request of the process.

In CI the API stopped answering every request, even `GET /v1/auth/config`, for about 3 minutes and then recovered
(decisions log, 2026-12-22). These tests hold the suspects found by the 2026-12-23 review: child processes without a
timeout, workspace walks and pipe writes run on the event loop.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from agentcanvas.errors import Unavailable
from agentcanvas.workspace import Workspace


def _hanging(bin_dir: Path, name: str) -> None:
    """A `name` command on PATH that never answers (within a test)."""
    bin_dir.mkdir(exist_ok=True)
    exe = bin_dir / name
    exe.write_text("#!/bin/sh\nsleep 20\n")
    exe.chmod(0o755)


def test_a_git_that_hangs_is_stopped(tmp_path, monkeypatch):
    """`_git` waited for git forever; every run start (the run gate's workspace) could wait with it."""
    from agentcanvas.workspace import store

    ws = Workspace(tmp_path / "prj_a").ensure()
    _hanging(tmp_path / "bin", "git")
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin")
    monkeypatch.setattr(store, "GIT_TIMEOUT_S", 0.3)
    started = time.monotonic()
    assert ws.head() is None
    ws.write("scripts/a.py", "x = 1\n")  # the save stands; only its commit is lost (best effort, logged)
    assert time.monotonic() - started < 5
    assert ws.read("scripts/a.py") == "x = 1\n"


def test_a_ruff_that_hangs_fails_the_code_view(tmp_path, monkeypatch):
    from agentcanvas.adapters.langchain import codegen

    _hanging(tmp_path / "bin", "ruff")
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin")
    monkeypatch.setattr(codegen, "RUFF_TIMEOUT_S", 0.3)
    started = time.monotonic()
    with pytest.raises(Unavailable, match="took longer"):
        codegen.ruff_format("x = 1\n")
    assert time.monotonic() - started < 5


async def test_the_run_gate_reads_the_workspace_off_the_event_loop():
    """The gate asked for the project's registry and workspace revision (a walk of its folders, `git init` the first
    time) on the event loop at every run start."""
    from agentcanvas.ir.models import Workflow
    from agentcanvas.services.run_gate import RunGate
    from agentcanvas.settings import Settings

    loop_thread, seen = threading.get_ident(), []

    def registry(wf):
        from agentcanvas.registry import default_registry

        seen.append(threading.get_ident())
        return default_registry()

    def revision(wf):
        seen.append(threading.get_ident())
        return "r1"

    wf = Workflow.model_validate({"ir_version": "1.0", "id": "wf_x", "name": "x", "framework": "langchain"})
    await RunGate(Settings(), registry, None, revision)(wf)
    assert len(seen) == 2 and loop_thread not in seen


async def test_the_code_view_is_generated_off_the_event_loop(app, api_client, monkeypatch):
    """`GET /workflows/{id}/code` generated (and ran ruff) on the event loop."""
    from test_publish import make_greeter

    from agentcanvas.adapters.langchain.adapter import LangChainAdapter

    loop_thread, seen = threading.get_ident(), []
    real = LangChainAdapter.generate

    def generate(self, wf, registry=None):
        seen.append(threading.get_ident())
        return real(self, wf, registry)

    monkeypatch.setattr(LangChainAdapter, "generate", generate)
    wf = await make_greeter(api_client)
    r = await api_client.get(f"/v1/workflows/{wf}/code")
    assert r.status_code == 200 and "def " in r.text
    assert seen and loop_thread not in seen


# ---------------------------------------------------------------- worker pipes ----
SLOW_READER = """import json
import sys
import time

print(json.dumps({"ready": True}), flush=True)
time.sleep(3)  # busy: its stdin is not read meanwhile
for line in sys.stdin:
    pass
"""


async def _longest_stall(during) -> float:
    """The longest the event loop went without running a 10 ms ticker while `during` ran."""
    import asyncio

    gaps, last, stop = [0.0], time.monotonic(), asyncio.Event()

    async def tick():
        nonlocal last
        while not stop.is_set():
            await asyncio.sleep(0.01)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    ticker = asyncio.create_task(tick())
    try:
        await during()
    finally:
        stop.set()
        await ticker
    return max(gaps)


async def test_a_large_ask_to_a_busy_part_does_not_block_the_event_loop(tmp_path, monkeypatch):
    """`PartProcess._send` wrote to the worker's stdin on the event loop: a message larger than the pipe (64 KB) to a
    worker that was not reading stopped every request of the server until it read."""
    import asyncio
    import sys

    from agentcanvas.adapters.langchain import parts

    monkeypatch.setattr(parts, "_PROCESSES", {})
    worker = tmp_path / "worker.py"
    worker.write_text(SLOW_READER)
    part = parts.PartModule(sys.executable, source="", worker=worker)

    async def ask():
        asking = asyncio.create_task(part.ask(part.build([]), "x" * 2_000_000))
        await asyncio.sleep(1.5)
        asking.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asking

    try:
        assert await _longest_stall(ask) < 1.0
    finally:
        for p in parts._PROCESSES.values():
            p.proc.kill()


async def test_stopping_a_framework_run_does_not_write_to_its_worker_on_the_event_loop():
    """`CrewWorker.run` told the worker to cancel with a plain blocking write in its `finally`."""
    import subprocess

    from agentcanvas.adapters.crewai import CrewWorker
    from agentcanvas.adapters.langchain.parts import PipeWriter

    worker = CrewWorker.__new__(CrewWorker)
    worker.proc = subprocess.Popen(["sh", "-c", "sleep 3; cat >/dev/null"], stdin=subprocess.PIPE)
    worker._writer = PipeWriter(worker.proc.stdin, name="test-in")
    try:
        started = time.monotonic()
        worker.send({"op": "cancel", "run": "r", "pad": "x" * 2_000_000})
        assert time.monotonic() - started < 1.0
    finally:
        worker.proc.kill()
        worker.proc.wait()


def test_a_worker_that_stopped_refuses_new_messages():
    import subprocess

    from agentcanvas.adapters.langchain.parts import PipeWriter

    proc = subprocess.Popen(["true"], stdin=subprocess.PIPE)
    proc.wait()
    writer = PipeWriter(proc.stdin, name="test-in")
    writer.put(b"x" * 1_000_000)  # the write fails on the writer's thread
    for _ in range(100):
        if writer.failed:
            break
        time.sleep(0.02)
    with pytest.raises(BrokenPipeError):
        writer.put(b"more")


# ------------------------------------------------------------------- diagnosis ----
async def test_a_blocked_event_loop_is_reported_with_the_call_that_blocks_it():
    """The CI stall gave no clue in the API's own logs: the monitor logs `loop.blocked` with every thread's stack while
    the loop is still blocked (so the loop's stack names the blocking call), then `loop.unblocked` with how long."""
    import asyncio

    from structlog.testing import capture_logs

    from agentcanvas import observability

    monitor = observability.LoopLagMonitor(interval_s=0.05, blocked_s=0.3, report_every_s=60)
    with capture_logs() as logs:
        monitor.start()
        try:
            await asyncio.sleep(0.2)
            _hold_the_loop(1.0)
            await asyncio.sleep(0.2)
            _hold_the_loop(1.0)  # a second stall within `report_every_s`: counted, not dumped again
            await asyncio.sleep(0.2)
        finally:
            await monitor.stop()
    blocked = [e for e in logs if e["event"] == "loop.blocked"]
    unblocked = [e for e in logs if e["event"] == "loop.unblocked"]
    assert len(blocked) == 1 and len(unblocked) == 2, logs
    assert "(the event loop)" in blocked[0]["stacks"] and "_hold_the_loop" in blocked[0]["stacks"]
    assert unblocked[0]["seconds"] >= 0.8 and unblocked[0]["reported"] is True
    assert observability.EVENT_LOOP_LAG._value.get() < 0.3  # back to normal


def _hold_the_loop(seconds: float) -> None:
    time.sleep(seconds)


async def test_the_async_liveness_probe_answers_on_the_event_loop(api_client):
    r = await api_client.get("/livez")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
