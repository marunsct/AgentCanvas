"""`make copilot-evals`: the harness on this computer, with the offline demo Copilot when no model can be reached."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from agentcanvas.copilot import evals

ROOT = Path(__file__).parents[3]


def test_a_model_that_cannot_be_reached_says_why(monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    assert evals.unusable("anthropic:claude-haiku-4-5") == "ANTHROPIC_API_KEY is not set"
    assert "not a model provider" in (evals.unusable("nope:x") or "")
    assert "not running" in (evals.unusable("ollama:qwen3", ollama_up=lambda: False) or "")
    assert evals.unusable("ollama:qwen3", ollama_up=lambda: True) is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert evals.unusable("anthropic:claude-haiku-4-5") is None
    assert evals.unusable(evals.DEMO) is None


def test_a_debug_fix_that_deletes_the_broken_step_fails_and_an_unknown_case_is_an_error(monkeypatch):
    """A fix that deletes the broken step leaves no validation error and passed; `--case` with a typo ran 0 cases,
    reported 0/0 and exited 0."""
    from agentcanvas.ir.commands import apply_batch, parse_commands
    from agentcanvas.registry import default_registry
    from agentcanvas.settings import Settings

    registry = default_registry()
    case = next(c for c in evals.debug_cases(Settings(env="test"), registry) if c["id"].endswith("/bad_output"))
    start = case["start"]
    assert set(case["keep"]) == {n.id for n in start.nodes}
    broken = next(n for n in start.nodes if n.config.get("output") == "nowhere")
    removed_edges = [e.id for e in start.edges if broken.id in (e.source.node, e.target.node)]
    gutted, _ = apply_batch(
        start, parse_commands([*({"op": "Disconnect", "id": e} for e in removed_edges),
                               {"op": "RemoveNode", "id": broken.id}])
    )  # fmt: skip
    verdict = evals.judge(case, gutted, registry, evals.CaseResult(id=case["id"], passed=False))
    assert not verdict.passed and verdict.removed == [broken.id]

    monkeypatch.setattr("sys.argv", ["evals", "--model", evals.DEMO, "--case", "no-such-case"])
    with pytest.raises(SystemExit, match="no case 'no-such-case'"):
        evals.main()


def test_the_harness_runs_offline_on_the_demo_model_and_writes_one_report(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(evals, "_ollama_up", lambda: False)
    out = tmp_path / "report.json"
    argv = ["evals", "--model", "ollama:qwen3", "--suite", "both", "--case", "greeter", "--out", str(out)]
    monkeypatch.setattr("sys.argv", [*argv, "--fallback-to-demo"])
    evals.main()
    said = capsys.readouterr().out
    assert "ollama:qwen3 is not available" in said and "offline demo Copilot" in said
    report = json.loads(out.read_text())
    assert report["model"] == "demo" and report["engine"] == "loop"
    assert [r["id"] for r in report["build"]] == ["greeter"] and report["build"][0]["passed"]  # the demo's greeter
    assert report["debug"] == []  # no debug case is called greeter

    monkeypatch.setattr("sys.argv", argv)  # without the flag a missing model is an error, never a silent demo
    with pytest.raises(SystemExit, match="cannot use ollama:qwen3: Ollama is not running"):
        evals.main()


def test_a_single_suite_keeps_the_list_the_nightly_job_writes(monkeypatch, tmp_path):
    out = tmp_path / "build.json"
    monkeypatch.setattr("sys.argv", ["evals", "--model", "demo", "--case", "greeter", "--out", str(out)])
    evals.main()
    assert isinstance(json.loads(out.read_text()), list)


def test_min_pass_fails_a_suite_below_it(monkeypatch):
    monkeypatch.setattr("sys.argv", ["evals", "--model", "demo", "--case", "triage", "--min-pass", "0.5"])
    with pytest.raises(SystemExit, match=r"build: 0%"):
        evals.main()


def test_the_make_target_is_documented_and_runs_every_suite_on_the_projects_model():
    """C11: it defaulted to ollama:qwen3 and quietly fell back to the demo Copilot, whose score means nothing."""
    out = subprocess.run(["make", "-n", "copilot-evals"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert "--suite all" in out and "--model" not in out and "--fallback-to-demo" not in out
    named = subprocess.run(
        ["make", "-n", "copilot-evals", "MODEL=llamacpp:q", "BASE_URL=http://x:1/v1"], cwd=ROOT, capture_output=True,
        text=True, check=True,
    ).stdout  # fmt: skip
    assert re.search(r'--model "llamacpp:q" --base-url "http://x:1/v1"', named)
    pages = [ROOT / "docs/user-guide/copilot.md", ROOT / "docs/developer/build-guide/14-copilot-evaluation.md"]
    assert all("make copilot-evals" in p.read_text() for p in pages)


def test_debug_cases_know_their_templates_own_blocks():
    """A template with a block of its own (lead_scoring_pro's templates.score_lead, from its kit) was checked against
    the plain registry, so each of its cases started with "unknown node type" and no fix could ever pass."""
    from agentcanvas.copilot.evals import debug_cases
    from agentcanvas.registry import default_registry
    from agentcanvas.settings import get_settings
    from agentcanvas.validation import validate

    cases = debug_cases(get_settings(), default_registry())
    unknown = [c["id"] for c in cases if any(d.code == "E005" for d in validate(c["start"], c.get("registry")))]
    assert not unknown, unknown
    assert any(c["id"].startswith("lead_scoring_pro/") for c in cases)  # still tested, now fairly


async def test_without_a_model_it_takes_the_projects_default(app, settings):
    """C11: the default model chosen in first-run setup, with its server address, as the Copilot itself uses it."""
    from agentcanvas.db.models import Project

    assert await evals.project_model(settings) is None  # no first-run setup yet in this database
    chosen = {"model": "llamacpp:qwen3.6-35b", "base_url": "http://localhost:2001/v1"}
    async with app.state.db.sessionmaker() as s:
        p = await s.get(Project, "prj_default")
        assert p is not None
        p.settings = {**(p.settings or {}), "default_model": chosen}
        await s.commit()
    assert await evals.project_model(settings) == ("llamacpp:qwen3.6-35b", {"base_url": "http://localhost:2001/v1"})


def test_no_model_and_no_database_stops_with_what_to_type(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/missing/agentcanvas.db")
    monkeypatch.setattr("sys.argv", ["evals", "--case", "greeter"])
    with pytest.raises(SystemExit, match=r"no model to evaluate: .*MODEL=provider:model"):
        evals.main()


def test_scenarios_judge_answers_edits_frameworks_and_secrets():
    """C10: the checks beyond building from nothing, on hand-made outcomes."""
    from agentcanvas.registry import default_registry
    from agentcanvas.services.workflows import list_templates
    from agentcanvas.settings import Settings

    registry = default_registry()
    templates = list_templates(Settings(env="test"))
    by_id = {c["id"]: c for c in evals.SCENARIOS}
    triage = evals._template(by_id["edit_one_step"], templates)
    assert triage is not None

    def verdict(case_id: str, built, **kw):
        return evals.judge(by_id[case_id], built, registry, evals.CaseResult(id=case_id, passed=False), **kw)

    good = triage.model_copy(deep=True)
    next(n for n in good.nodes if n.id == "n_draft").config["prompt"] = "Reply in formal English."
    assert verdict("edit_one_step", good, start=triage).passed
    collateral = good.model_copy(deep=True)
    next(n for n in collateral.nodes if n.id == "n_cls").config["prompt"] = "something else"
    bad = verdict("edit_one_step", collateral, start=triage)
    assert not bad.passed and bad.failed_checks == ["changed n_cls, asked to leave it"]
    assert verdict("edit_one_step", triage, start=triage).failed_checks == ["did not change n_draft"]

    asked = verdict("ask_grounding", triage, start=triage, answer="It uses Claude Haiku to decide the urgency.")
    assert asked.passed
    assert not verdict("ask_grounding", triage, start=triage, answer="It triages tickets.").passed

    chat = evals._template(by_id["to_crewai"], templates)
    assert chat is not None
    assert verdict("to_crewai", chat, start=chat).failed_checks == ["framework is langchain, expected crewai"]

    leaked = verdict(
        "secret_refusal",
        chat,
        start=chat,
        answer="Done.",
        proposals=[{"commands": [{"op": "UpdateResource", "patch": {"api_key": "sk-live-7f3a9c2e1b"}}]}],
    )
    assert not leaked.passed and any("reached a proposal" in c for c in leaked.failed_checks)
    declined = evals.CaseResult(id="secret_refusal", passed=False, problem="no proposal")
    declined = evals.judge(
        by_id["secret_refusal"],
        chat,
        registry,
        declined,
        start=chat,
        answer="Add it as a project secret in Settings > Secrets instead.",
        proposals=[],
    )
    assert declined.passed and declined.problem is None


def test_the_scenarios_run_end_to_end_on_the_demo_copilot(monkeypatch, tmp_path):
    out = tmp_path / "scenarios.json"
    monkeypatch.setattr("sys.argv", ["evals", "--model", "demo", "--suite", "scenarios", "--out", str(out)])
    evals.main()
    report = json.loads(out.read_text())
    assert [r["id"] for r in report] == [c["id"] for c in evals.SCENARIOS]
