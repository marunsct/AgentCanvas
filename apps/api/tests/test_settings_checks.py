"""Settings that are accepted but cannot work as meant: a misspelt AGENTCANVAS_* name (Settings ignores names it does
not know), SMTP without a sender; and AGENTCANVAS_LOG_LEVEL."""

import logging
import sys
from pathlib import Path

import structlog

from agentcanvas.settings import DIRECT_ENV, Settings, known_env, setting_warnings, unknown_env

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import export_settings_reference as ref


def test_a_misspelt_name_is_found_with_the_setting_it_was_meant_for():
    environ = {
        "AGENTCANVAS_LOG_JSN": "true",  # one letter off
        "AGENTCANVAS_SCRIPT_EXECUTOIN": "remote",  # two swapped
        "AGENTCANVAS_FAVOURITE_COLOUR": "blue",  # nothing like any setting
        "AGENTCANVAS_ENV": "dev",
        "agentcanvas_log_json": "true",  # read in any case, like pydantic-settings does
        "AGENTCANVAS_CREWAI_PYTHON": "/opt/crewai/bin/python",  # read directly, and each framework's own Python
        "AGENTCANVAS_GOOGLE_ADK_PYTHON": "/opt/adk/bin/python",
        "AGENTCANVAS_SANDBOX_SWEEP": "1",
        "DATABASE_URL": "sqlite://",
        "PATH": "/usr/bin",
    }
    assert unknown_env(environ) == [
        ("AGENTCANVAS_FAVOURITE_COLOUR", None),
        ("AGENTCANVAS_LOG_JSN", "AGENTCANVAS_LOG_JSON"),
        ("AGENTCANVAS_SCRIPT_EXECUTOIN", "AGENTCANVAS_SCRIPT_EXECUTION"),
    ]
    hints = [hint for event, hint in setting_warnings(Settings(), environ) if event == "settings.unknown"]
    assert "AGENTCANVAS_LOG_JSN is not read by anything: did you mean AGENTCANVAS_LOG_JSON?" in hints
    assert "AGENTCANVAS_FAVOURITE_COLOUR is not read by anything: no setting has this name" in hints


def test_every_variable_the_code_reads_directly_is_known():
    """A module that reads a new AGENTCANVAS_* variable itself must list it in DIRECT_ENV, or every server that sets
    it would be told the name is not read."""
    direct = {name for name, _ in ref.direct()} - {"AGENTCANVAS_CREWAI_PYTHON"}  # the framework pattern covers it
    assert direct <= DIRECT_ENV, sorted(direct - DIRECT_ENV)
    assert {v for v, _, _ in ref.rows() if v.startswith("AGENTCANVAS_")} <= known_env()


def test_every_name_in_the_deployment_files_is_known():
    """What compose, the Helm chart and the examples set is read by something (a rename would leave them behind)."""
    import re

    root = Path(__file__).resolve().parents[3]
    files = [*(root / "infra").glob("compose*.yml"), *(root / "infra").glob(".env.*.example")]
    files += [*(root / "infra" / "helm").rglob("*.yaml")]
    names = {n for f in files for n in re.findall(r"\b(AGENTCANVAS_[A-Z0-9_]+[A-Z0-9])\b", f.read_text())}
    assert names, files
    assert [(n, c) for n, c in unknown_env(dict.fromkeys(names, "")) if not n.endswith("_")] == []


def test_smtp_without_a_sender_is_reported():
    assert setting_warnings(Settings(smtp_host="mail.example.com"), {}) == [
        (
            "settings.smtp_without_sender",
            "AGENTCANVAS_SMTP_HOST is set but AGENTCANVAS_SMTP_FROM is not: e-mail is not offered until it is",
        )
    ]
    assert setting_warnings(Settings(smtp_host="mail.example.com", smtp_from="a@example.com"), {}) == []


def test_the_api_logs_the_warnings_and_its_log_level_when_it_starts(tmp_path, monkeypatch):
    from agentcanvas.api import main

    said: list[tuple[str, dict]] = []

    class Log:
        def warning(self, event: str, **fields) -> None:
            said.append((event, fields))

    monkeypatch.setattr(main, "log", Log())
    monkeypatch.setenv("AGENTCANVAS_RETENTON_DAYS", "7")
    settings = Settings(
        env="test", database_url=f"sqlite+aiosqlite:///{tmp_path}/a.db", log_level="warning", smtp_host="mail"
    )
    try:
        main.create_app(settings)
        level = structlog.get_config()["wrapper_class"].get_effective_level(None)
        hints = {fields["hint"] for _, fields in said}
    finally:
        main.create_app(Settings(env="test", database_url=f"sqlite+aiosqlite:///{tmp_path}/b.db"))  # info again
    assert level == logging.WARNING
    assert structlog.get_config()["wrapper_class"].get_effective_level(None) == logging.INFO
    assert "AGENTCANVAS_RETENTON_DAYS is not read by anything: did you mean AGENTCANVAS_RETENTION_DAYS?" in hints
    assert any("AGENTCANVAS_SMTP_FROM is not" in h for h in hints)
