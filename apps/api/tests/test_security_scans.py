"""SAST and secret scanning (SEC-11): CodeQL, Semgrep, gitleaks and ruff's bandit rules run on every pull request
and on main, from pinned versions, and only a new finding fails a pull request."""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps" / "api" / "scripts"))

import ruff_security  # noqa: E402  # pyright: ignore[reportMissingImports]


def _workflow() -> dict:
    loaded = yaml.safe_load((ROOT / ".github" / "workflows" / "security.yml").read_text())
    loaded["on"] = loaded.pop(True, loaded.get("on"))  # YAML 1.1 reads the key `on` as true
    return loaded


def test_every_scan_runs_on_pull_requests_and_main_with_pinned_tools():
    wf = _workflow()
    assert "pull_request" in wf["on"] and wf["on"]["push"] == {"branches": ["main"]} and "schedule" in wf["on"]
    assert wf["permissions"] == {"contents": "read"}
    assert set(wf["jobs"]) == {"codeql", "semgrep", "gitleaks", "ruff-security"}
    assert wf["jobs"]["codeql"]["strategy"]["matrix"]["language"] == ["python", "javascript-typescript"]
    for name in ("SEMGREP_IMAGE", "GITLEAKS_IMAGE"):  # a tool image by digest, like Trivy's in ci.yml
        assert re.search(r":[\w.]+@sha256:[0-9a-f]{64}$", wf["env"][name]), name
    for job in ("codeql", "semgrep"):  # uploading SARIF is the only write any job has
        assert wf["jobs"][job]["permissions"] == {"contents": "read", "security-events": "write"}, job


def test_a_pull_request_fails_only_on_what_its_own_commits_add():
    jobs = _workflow()["jobs"]
    semgrep = "\n".join(s.get("run", "") for s in jobs["semgrep"]["steps"])
    assert '--baseline-commit "$BASE" --error' in semgrep and "--metrics=off" in semgrep
    gitleaks = jobs["gitleaks"]["steps"][-1]
    assert "github.event.pull_request.base.sha" in gitleaks["env"]["RANGE"] and "'HEAD'" in gitleaks["env"]["RANGE"]
    for job in ("semgrep", "gitleaks"):  # history for the baseline and the commit range
        assert jobs[job]["steps"][0]["with"]["fetch-depth"] == 0, job
    ruff = "\n".join(s.get("run", "") for s in jobs["ruff-security"]["steps"])
    assert "scripts/ruff_security.py" in ruff


def test_the_secret_scan_keeps_the_default_rules_and_allows_only_reviewed_findings():
    config = (ROOT / ".gitleaks.toml").read_text()
    assert "useDefault = true" in config
    assert "paths" not in config  # no path is exempt: a real key in a test file is still found
    rows = [r for r in (ROOT / ".gitleaksignore").read_text().splitlines() if r and not r.startswith("#")]
    assert rows
    for row in rows:  # exact findings by commit, never a wildcard
        assert re.fullmatch(r"[0-9a-f]{40}:[\w./-]+:[\w-]+:\d+", row), row


def test_a_new_bandit_finding_fails_and_a_moved_one_does_not():
    key = ("S608", "agentcanvas/x.py", 'f"SELECT * FROM {table}"')
    baseline = Counter([key])
    assert ruff_security.compare([(key, "agentcanvas/x.py:9 S608")], baseline) == ([], [])  # any line number
    new, gone = ruff_security.compare([(key, "a:1"), (key, "a:2")], baseline)
    assert new == ["a:2"] and gone == []  # a second copy of a reviewed line is new
    other = ("S602", "agentcanvas/x.py", "subprocess.run(cmd, shell=True)")
    new, gone = ruff_security.compare([(other, "agentcanvas/x.py:3 S602")], baseline)
    assert new == ["agentcanvas/x.py:3 S602"] and gone == [key]


def test_the_api_package_has_no_bandit_finding_outside_the_baseline():
    now = ruff_security.findings()
    new, _ = ruff_security.compare(now, ruff_security.load())
    assert new == [], new
    assert all(rule != "S101" for (rule, _, _), _ in now)  # asserts are not security checks here


def test_the_security_policy_says_how_the_code_is_checked():
    policy = (ROOT / ".github" / "SECURITY.md").read_text()
    for needed in ("CodeQL", "Semgrep", "gitleaks", "ruff-security-baseline.json", "Trivy"):
        assert needed in policy, needed
