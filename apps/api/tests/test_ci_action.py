"""DEV-7: the GitHub Action (.github/actions/agentcanvas) and the CI job that runs it.

The action's file is checked for its steps and for inputs that reach scripts only as environment variables. Its
script (run.py) runs the real `agentcanvas` command line against the API in process (test_cli's bridge): the step's
outputs, the job summary and the pull request comment are checked, and so is what the server's text cannot do there
(add links, HTML or @-mentions to the summary, or act as a workflow command in the log). GitHub's API is a scripted
fake. No network.
"""

from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_cli import Cli, cli  # noqa: F401  (the fixture: the command line against the app)
from test_manifest import rich_project

ROOT = Path(__file__).resolve().parents[3]
ACTION = ROOT / ".github" / "actions" / "agentcanvas"
_spec = importlib.util.spec_from_file_location("agentcanvas_action", ACTION / "run.py")
assert _spec and _spec.loader
action = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(action)


def outputs(path: Path) -> dict[str, str]:
    """$GITHUB_OUTPUT as the runner reads it: `name<<DELIMITER`, the value's lines, the delimiter."""
    out: dict[str, str] = {}
    lines = path.read_text().splitlines()
    i = 0
    while i < len(lines):
        name, delimiter = lines[i].split("<<", 1)
        end = lines.index(delimiter, i + 1)
        out[name] = "\n".join(lines[i + 1 : end])
        i = end + 1
    return out


class Step:
    """One run of the action's step: its environment (the inputs as action.yml passes them), files and log."""

    def __init__(self, tmp: Path, runner: Cli | None = None, answer: tuple[int, str, str] | None = None):
        self.tmp, self.cli, self.answer = tmp, runner, answer
        self.calls: list[tuple[list[str], dict[str, str]]] = []
        self.requests: list[tuple[str, str, dict[str, str], Any]] = []
        self.github: list[tuple[int, Any]] = []

    def invoke(self, argv: list[str], env: dict[str, str]) -> tuple[int, str, str]:
        self.calls.append((argv, env))
        if self.answer is not None:
            return self.answer
        assert self.cli is not None
        return self.cli.run(*argv, **{k: v for k, v in env.items() if k.startswith("AGENTCANVAS_")})

    def request(self, method: str, url: str, headers: Any, body: bytes | None) -> tuple[int, Any]:
        self.requests.append((method, url, dict(headers), json.loads(body) if body else None))
        return self.github.pop(0)

    def run(self, command: str, **inputs: str) -> tuple[int, str]:
        self.output = self.tmp / f"output-{len(self.calls)}"
        self.summary = self.tmp / "summary.md"
        env = {"INPUT_COMMAND": command, "RUNNER_TEMP": str(self.tmp), "GITHUB_OUTPUT": str(self.output),
               "GITHUB_STEP_SUMMARY": str(self.summary), "PATH": "/usr/bin"}  # fmt: skip
        # lower case: an input, as action.yml passes it; upper case: the job's own environment
        env |= {(f"INPUT_{k.upper()}" if k.islower() else k): v for k, v in inputs.items()}
        log = io.StringIO()
        code = action.main(env, self.invoke, self.request, log)
        return code, log.getvalue()

    async def arun(self, command: str, **inputs: str) -> tuple[int, str]:
        return await asyncio.to_thread(self.run, command, **inputs)

    def outputs(self) -> dict[str, str]:
        return outputs(self.output)


# ------------------------------------------------------------------ the action's files ----
def test_the_action_is_composite_and_its_inputs_reach_scripts_only_as_environment():
    doc = yaml.safe_load((ACTION / "action.yml").read_text())
    assert doc["runs"]["using"] == "composite"
    assert {"command", "url", "project", "org", "service-account", "audience", "token", "install", "comment",
            "github-token", "fail-on-error", "working-directory"} <= set(doc["inputs"])  # fmt: skip
    assert doc["inputs"]["command"]["required"] is True
    steps = doc["runs"]["steps"]
    assert [s["name"] for s in steps] == ["Install the agentcanvas command line", "Run the command"]
    install, run = steps
    assert install["if"] == "inputs.install == 'true'"
    assert "packages/client-python" in install["run"] and "packages/cli" in install["run"]
    assert '>> "$GITHUB_PATH"' in install["run"]
    for step in steps:
        assert "${{" not in step["run"], "an input pasted into a script could run code: pass it in env"
    passed = {k: v for k, v in run["env"].items() if k.startswith("INPUT_")}
    names = {re.fullmatch(r"\$\{\{ inputs\.([a-z-]+) \}\}", v).group(1) for v in passed.values()}  # type: ignore[union-attr]
    assert names == set(doc["inputs"]) - {"install", "python", "working-directory"}
    assert {k.removeprefix("INPUT_").lower().replace("_", "-") for k in passed} == names
    assert run["id"] == "run" and "run.py" in run["run"] and " -I " in run["run"]
    assert {v["value"] for v in doc["outputs"].values()} == {
        f"${{{{ steps.run.outputs.{k} }}}}" for k in ("exit-code", "ok", "result", "result-file", "summary-file")
    }


def test_ci_runs_the_action_against_the_api_with_fake_models():
    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
    job = ci["jobs"]["action"]
    text = json.dumps(job)
    assert "agentcanvas.dev.fake_server:app" in text
    used = [s for s in job["steps"] if s.get("uses") == "./.github/actions/agentcanvas"]
    commands = [s["with"]["command"] for s in used]
    assert commands[:4] == ["pull project", "push project --check", "validate", "test"]
    assert any(c.startswith("publish ") for c in commands) and any(c.startswith("promote ") for c in commands)
    drift = next(s for s in used if s.get("id") == "drift")
    assert drift["with"]["fail-on-error"] == "false"
    assert "steps.drift.outputs.exit-code" in text and "steps.same.outputs.exit-code" in text


# ------------------------------------------------------------------ against the API ----
async def test_plan_drift_and_test_reach_the_outputs_and_the_summary(api_client, cli, tmp_path):  # noqa: F811
    await rich_project(api_client)
    step = Step(tmp_path, cli)
    folder = tmp_path / "project"
    code, _ = await step.arun(f"pull '{folder}'")
    assert code == 0 and (folder / "agentcanvas.yaml").is_file()

    code, log = await step.arun(f"agentcanvas push '{folder}' --check")
    out = step.outputs()
    assert code == 0 and out["exit-code"] == "0" and out["ok"] == "true"
    assert json.loads(out["result"])["changes"] == 0
    assert json.loads(Path(out["result-file"]).read_text())["command"] == "push"
    assert "nothing to change" in Path(out["summary-file"]).read_text()

    triggers = folder / "workflows/greeter/triggers.yaml"
    triggers.write_text(triggers.read_text().replace("0 9 * * 1-5", "30 8 * * 1-5"))
    code, log = await step.arun(f"push '{folder}' --check", fail_on_error="false")
    out = step.outputs()
    assert code == 0 and out["exit-code"] == "1" and out["ok"] == "false"  # kept going: the outputs say it
    assert "::warning title=agentcanvas push::exit code 1" in log
    summary = step.summary.read_text()
    assert "| update | trigger | `greeter/cron` |" in summary and "The project differs from the files." in summary
    code, log = await step.arun(f"push '{folder}' --check")
    assert code == 1 and "::error title=agentcanvas push::" in log

    code, _ = await step.arun("test")
    assert code == 0 and "| `greeter` |" in step.summary.read_text()
    assert step.summary.read_text().count("### AgentCanvas:") == 5  # each step adds its own


async def test_inputs_become_the_command_lines_settings_and_are_not_passed_on(tmp_path):
    answer = json.dumps({"command": "validate", "ok": True, "exit_code": 0, "workflows": [], "errors": 0})
    step = Step(tmp_path, answer=(0, answer + "\n", ""))
    code, log = step.run(
        "--project Support validate -w 'support bot'", url="https://ac.example/api", token="act_secret-value",
        service_account="", AGENTCANVAS_SERVICE_ACCOUNT="sa_from_job_env", INPUT_GITHUB_TOKEN="ghs_x",
    )  # fmt: skip
    assert code == 0
    argv, env = step.calls[0]
    assert argv == ["--project", "Support", "validate", "-w", "support bot"]
    assert env["AGENTCANVAS_URL"] == "https://ac.example/api" and env["AGENTCANVAS_TOKEN"] == "act_secret-value"
    assert env["AGENTCANVAS_SERVICE_ACCOUNT"] == "sa_from_job_env"  # an empty input keeps the job's env
    assert env["AGENTCANVAS_OUTPUT"] == "json" and not any(k.startswith("INPUT_") for k in env)
    assert "act_secret-value" not in log and "act_secret-value" not in step.summary.read_text()


@pytest.mark.parametrize(
    ("command", "why"),
    [
        ("", "names no command"),
        ("--output json", "names no command"),
        ("login --token-stdin", "`login` is for terminals"),
        ("agentcanvas logout", "nothing to log out"),
        ('eval --dataset "unclosed', "does not split into words"),
    ],
)
def test_commands_the_action_does_not_run(tmp_path, command, why):
    step = Step(tmp_path, answer=(0, "", ""))
    code, log = step.run(command)
    assert code == 2 and why in log and log.startswith("::error title=agentcanvas") and step.calls == []


def test_a_dataset_called_login_is_not_the_login_command(tmp_path):
    step = Step(tmp_path, answer=(0, "{}\n", ""))
    assert step.run("eval -w bot --dataset login --min-score exact=0.9")[0] == 0
    assert step.calls[0][0] == ["eval", "-w", "bot", "--dataset", "login", "--min-score", "exact=0.9"]


def test_the_servers_text_cannot_link_mention_or_command(tmp_path):
    hostile = "<img src=x onerror=alert(1)> @acme/admins [click](https://evil.example) `x` | y\n::add-mask::z"
    answer = {
        "command": "validate", "ok": False, "exit_code": 1, "errors": 1,
        "workflows": [{"workflow": hostile, "workflow_id": "wf_1", "ok": False, "diagnostics": [
            {"severity": "error", "code": "bad", "message": hostile}]}],
    }  # fmt: skip
    step = Step(tmp_path, answer=(1, json.dumps(answer) + "\n", "::set-env name=X::1\n"))
    code, log = step.run("validate")
    assert code == 1
    summary = step.summary.read_text()
    # a name is inline code (no backtick of its own ends it); a message is text, escaped
    assert (
        "| `<img src=x onerror=alert(1)> @acme/admins [click](https://evil.example) 'x' \\| y ::add-mask::z` |"
        in summary
    )
    prose = re.sub(r"`[^`\n]*`", "", summary)
    assert "<img" not in prose and "&lt;img" in prose
    assert "@acme" not in prose and "@\u200bacme" in prose  # no one is notified
    assert "](https://" not in prose and "\\[click\\]" in prose
    assert not any(line.startswith("::") for line in summary.splitlines())
    # in the log the server's text sits between ::stop-commands:: and its token: none of it is a workflow command
    fenced = r"::stop-commands::([0-9a-f]{32})\n.*?\n::\1::\n"
    assert "::set-env name=X::1" in "".join(m.group(0) for m in re.finditer(fenced, log, re.S))
    rest = re.sub(fenced, "", log, flags=re.S)
    commands = [line.split("::")[1].split(" ")[0] for line in rest.splitlines() if line.startswith("::")]
    assert set(commands) <= {"group", "endgroup", "error"}, rest


def test_eval_publish_and_errors_are_summarised(tmp_path):
    exp = {"id": "exp_1", "status": "done"}
    answer = {"command": "eval", "ok": False, "exit_code": 1, "workflow": "bot", "experiment": exp,
              "scores": {"exact": 0.7, "helpful": 0.95}, "min_scores": {"*": 0.8},
              "failures": ["exact: 0.700 is below 0.8"]}  # fmt: skip
    step = Step(tmp_path, answer=(1, json.dumps(answer) + "\n", ""))
    step.run("eval -w bot --dataset smoke --min-score 0.8")
    summary = step.summary.read_text()
    assert "| `exact` | 0.700 | 0.800 | **below** |" in summary and "| `helpful` | 0.950 | 0.800 | ok |" in summary

    request = {"id": "rr_1", "semver": "1.2.0", "environment": "prod", "required_approvals": 2}
    pending = {"command": "publish", "ok": True, "exit_code": 0, "status": "pending", "request": request}
    step = Step(tmp_path, answer=(0, json.dumps(pending) + "\n", ""))
    step.run("publish -w bot")
    assert "Waits for approval: `1.2.0` to `prod`, 2 needed (request `rr_1`)." in step.summary.read_text()

    checklist = [{"name": "validation", "ok": False, "detail": "2 errors"}, {"name": "secrets", "ok": True}]
    error = {"status": 422, "title": "Release checklist failed", "detail": "fix the checklist", "checklist": checklist}
    refused = {"command": "publish", "ok": False, "exit_code": 1, "error": error}
    step = Step(tmp_path, answer=(1, json.dumps(refused) + "\n", ""))
    code, log = step.run("publish -w bot")
    summary = step.summary.read_text()
    assert code == 1 and "**Error**: 422 Release checklist failed: fix the checklist" in summary
    assert "- **failed** `validation`: 2 errors" in summary and "`secrets`" not in summary
    assert "(fix the checklist)" in log

    step = Step(tmp_path, answer=(4, "not json\n```\n", "boom"))
    assert step.run("validate")[0] == 4
    summary = step.summary.read_text()
    assert "gave no JSON answer" in summary and summary.count("```") == 2


def test_the_pull_request_comment_is_added_then_updated(tmp_path):
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"pull_request": {"number": 12}}))
    answer = json.dumps({"command": "test", "ok": True, "exit_code": 0, "workflows": [], "failed": 0})
    pr = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_EVENT_PATH": str(event), "GITHUB_REPOSITORY": "acme/agents",
          "GITHUB_API_URL": "https://api.github.com", "comment": "true", "github_token": "ghs_token"}  # fmt: skip

    step = Step(tmp_path, answer=(0, answer + "\n", ""))
    step.github = [(200, [{"id": 1, "body": "someone else's"}]), (201, {"id": 2})]
    code, log = step.run("test", **pr)
    assert code == 0 and "Pull request: comment added." in log
    (m1, u1, _, _), (m2, u2, h2, body) = step.requests
    assert (m1, u1) == ("GET", "https://api.github.com/repos/acme/agents/issues/12/comments?per_page=100&page=1")
    assert (m2, u2) == ("POST", "https://api.github.com/repos/acme/agents/issues/12/comments")
    assert h2["Authorization"] == "Bearer ghs_token" and "ghs_token" not in log
    marker = "<!-- agentcanvas-action: test -->"
    assert body["body"].startswith(marker + "\n### AgentCanvas: `agentcanvas test` passed")

    step = Step(tmp_path, answer=(0, answer + "\n", ""))
    step.github = [(200, [{"id": 1, "body": "x"}, {"id": 7, "body": marker + "\nold"}]), (200, {"id": 7})]
    step.run("test", **pr)
    assert step.requests[1][:2] == ("PATCH", "https://api.github.com/repos/acme/agents/issues/comments/7")

    step = Step(tmp_path, answer=(0, answer + "\n", ""))
    step.github = [(200, []), (403, None)]
    code, log = step.run("test", **pr)
    assert code == 0 and "pull-requests: write" in log  # a comment that cannot be written fails nothing

    step = Step(tmp_path, answer=(0, answer + "\n", ""))
    code, log = step.run("test", **(pr | {"GITHUB_EVENT_NAME": "push"}))
    assert "not a pull request" in log and step.requests == []


def test_the_answer_is_read_whatever_characters_a_model_wrote(tmp_path):
    answer = {"command": "run", "ok": True, "output": {"out": "one\u2028two\x85three"}}
    assert action.parse('{"event": {}}\r\n' + json.dumps(answer, ensure_ascii=False) + "\n") == answer
    assert action.parse("Traceback…\n") is None and action.parse("") is None and action.parse("[1]\n") is None


def test_outputs_cannot_be_broken_by_their_values(tmp_path):
    path = tmp_path / "out"
    action.set_outputs(str(path), {"result": "line\nother<<EOF\nEOF\nmore", "ok": "true"})
    assert outputs(path) == {"result": "line\nother<<EOF\nEOF\nmore", "ok": "true"}


def test_ci_restores_a_helm_backup_on_a_cluster():
    """The restore Job had never run anywhere: it failed on every installation with a workspaces volume."""
    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
    steps = ci["jobs"]["restore-drill"]["steps"]
    (image,) = [s["with"]["tags"] for s in steps if "build-push-action" in s.get("uses", "")]
    assert any("kind-action" in s.get("uses", "") for s in steps)
    assert steps[-1]["run"] == f"API_IMAGE={image} scripts/restore-drill.sh chart-testing"
    script = ROOT / "scripts" / "restore-drill.sh"
    assert os.access(script, os.X_OK)
    subprocess.run(["bash", "-n", str(script)], check=True)
    text = script.read_text()
    assert "restore.enabled=true" in text and "set -euo pipefail" in text
    # every value it sets exists in the chart (a renamed one would drill something else)
    values = yaml.safe_load((ROOT / "infra/helm/agentcanvas/values.yaml").read_text())
    for key in re.findall(r'--set "?([\w.]+)=', text):
        node = values
        for part in key.split("."):
            assert part in node, key
            node = node[part]


def test_a_runs_answer_and_a_secret_stay_out_of_the_summary():
    ran = {
        "command": "run",
        "run_id": "run_1",
        "workflow": "greeter",
        "status": "success",
        "output": {"out": "private"},
    }
    md = action.summary(["run", "-w", "greeter"], ran, 0)
    assert "success" in md and "private" not in md
    put = {"command": "secrets set", "name": "API_KEY", "environment": None}
    assert "every environment" in action.summary(["secrets", "set", "API_KEY"], put, 0)
    assert action.command_word(["--timeout", "60", "run", "-w", "greeter"]) == "run"
