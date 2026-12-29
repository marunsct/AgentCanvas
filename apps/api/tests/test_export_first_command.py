"""The commands an exported project's README starts with work as written, in a folder that has nothing else set up.

`uv` is a stand-in: `uv run` starts the framework's own Python here with the environment it was given, which is what the
real one does (it does not put `src/` on the path of a project that is not a package)."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from agentcanvas import designs
from agentcanvas.adapters import create_adapter
from agentcanvas.ir.models import Workflow

FRAMEWORKS = ["langchain", "openai_agents", "crewai", "google_adk", "pydantic_ai", "agno", "microsoft_agent_framework",
              "strands", "llamaindex"]  # fmt: skip


def _wf(framework: str) -> Workflow:
    def flow(a: str, b: str) -> dict:
        return {"id": f"{a}_{b}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}

    return Workflow.model_validate({
        "id": "wf_first", "name": "Order's help", "framework": framework,
        "state": {"channels": [{"name": "question", "io": "in"}, {"name": "draft"},
                               {"name": "ok", "type": {"type": "boolean"}}]},
        "resources": [{"id": "r_model", "type": "model.chat", "name": "model", "config": {"model": "openai:gpt-5.5"}}],
        "nodes": [
            {"id": "n_draft", "type": "core.llm", "name": "draft_reply",
             "config": {"prompt": "Reply to: {{ state.question }}", "output": "draft"}},
            {"id": "n_ok", "type": "core.approval", "name": "check", "config": {"show": "draft", "output": "ok"}},
        ],
        "edges": [flow("START", "n_draft"), flow("n_draft", "n_ok"), flow("n_ok", "END"),
                  {"id": "w", "kind": "wiring", "source": {"node": "r_model"},
                   "target": {"node": "n_draft", "port": "model"}}],
    })  # fmt: skip


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_the_readmes_first_commands_run_the_flow(framework, tmp_path):
    python = sys.executable if framework in ("langchain", "openai_agents") else designs.part_python(framework)
    if python is None:
        pytest.skip(f"no {framework} here (make framework)")
    cases = [{"name": "asks", "input": {"question": "where's it?"}, "mocks": {"model": ["It shipped."]}}]
    _, data = create_adapter(framework).package(_wf(framework), test_cases=cases)
    zipfile.ZipFile(io.BytesIO(data)).extractall(tmp_path)
    [project] = [p.parent for p in tmp_path.glob("*/pyproject.toml")]
    readme = (project / "README.md").read_text()
    blocks = [b for b in re.findall(r"```bash\n(.*?)```", readme, re.S) if "python -m" in b]
    commands = blocks[0].strip().splitlines()
    assert commands[0] == "uv sync" and "cp .env.example .env" in commands[1]
    (tmp_path / "bin").mkdir()
    uv = tmp_path / "bin" / "uv"
    uv.write_text(f'#!/bin/sh\n[ "$1" = run ] || exit 0\nshift 2\nexec {python} "$@"\n')
    uv.chmod(0o755)
    env = {"PATH": f"{uv.parent}:/usr/bin:/bin", "HOME": str(tmp_path)}

    def run(command: str) -> str:
        done = subprocess.run(["bash", "-c", command], cwd=project, env=env, capture_output=True, text=True,
                              timeout=180, check=False)  # fmt: skip
        assert done.returncode == 0, f"$ {command}\n{done.stdout[-1500:]}{done.stderr[-1500:]}"
        return done.stdout

    for command in commands[:2]:
        run(command)
    settings = project / ".env"  # "or DEMO_MODE=true: made-up replies, no keys", as the README says
    settings.write_text(settings.read_text().replace("DEMO_MODE=false", "DEMO_MODE=true"))
    out = run(commands[2])
    if framework == "langchain":  # one turn, without what it saves
        assert json.loads(out)["draft"] and "__interrupt__" in out
        return
    last = json.loads(out.splitlines()[-1])
    assert last["outcome"] == "interrupt" and last["output"]["draft"], last
    assert (project / Path("data/runs/t1.json")).is_file()  # where the README says
    last = json.loads(run(blocks[1].strip()).splitlines()[-1])
    assert last["outcome"] == "success" and last["output"]["ok"] is True, last
