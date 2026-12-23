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
