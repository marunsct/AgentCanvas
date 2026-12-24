"""`python -m agentcanvas.support_bundle`: what helps somebody help, and nothing that is somebody's. Values are planted
wherever a server keeps text, and none may be in the archive."""

from __future__ import annotations

import io
import json
import re
import stat
import sys
import zipfile
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from prometheus_client import REGISTRY

from agentcanvas import observability, support_bundle
from agentcanvas.db.models import AppUser, Organization, Project, Run, Thread, WorkflowRow
from agentcanvas.log import configure_logging, get_logger
from agentcanvas.settings import Settings

PLANTED = "planted"  # in every value that must not come out


def planted_settings(**real: Any) -> Settings:
    """Every setting that holds text, set to something of its owner's."""
    values: dict[str, Any] = {}
    for name, field in Settings.model_fields.items():
        if name in support_bundle.SHOWN or support_bundle._choices(field.annotation) or name in real:
            continue
        value = f"{PLANTED}-{name}-Pa55w0rd"
        annotation = str(field.annotation)
        if "url" in name or "endpoint" in name:
            value = f"https://{PLANTED}-user:{PLANTED}-pw@{name.replace('_', '-')}.{PLANTED}.example.com:8443/{PLANTED}"
        values[name] = [value] if "list" in annotation else {value: 1} if "dict" in annotation else value
    return Settings.model_construct(**{n: f.get_default(call_default_factory=True)
                                       for n, f in Settings.model_fields.items()} | values | real)  # fmt: skip


LOG = [
    {"level": "error", "event": "http.unhandled", "method": "POST", "route": "/v1/workflows/{workflow_id}",
     "timestamp": "2026-12-25T01:02:03.000000Z", "request_id": "req_planted", "path": "/v1/workflows/planted",
     "exception": 'Traceback (most recent call last):\n'
     '  File "/app/agentcanvas/api/main.py", line 7, in planted_is_ours\n    raise ValueError("planted source")\n'
     '  File "/app/.venv/lib/python3.14/site-packages/sqlalchemy/engine/base.py", line 9, in execute\n    planted()\n'
     '  File "/data/workspaces/planted/agentcanvas/tools/planted_acme.py", line 3, in planted_function\n    x\n'
     '  File "/app/.venv/lib/python3.14/site-packages/planted_acme/client.py", line 3, in call\n    x\n'
     'ValueError: planted@example.com is not a customer'},
    {"level": "warning", "event": "handover.failed", "job": "handover", "error": "planted", "user": "planted"},
    {"level": "warning", "event": "handover.failed", "job": "handover", "error": "planted 2"},
    {"level": "warning", "event": "planted said no", "logger": "planted_acme.client"},
    {"level": "error", "event": "Task exception: planted", "logger": "asyncio",
     "exception": "Traceback (most recent call last):\nplanted_acme.PlantedError: planted"},
    {"level": "info", "event": "planted.info"},
]  # fmt: skip


@pytest.fixture(autouse=True)
def elsewhere(tmp_path, monkeypatch):
    """The doctor makes the folders the settings name: the planted ones are relative, and landed in the repository."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def world() -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        body = observability.generate_latest().decode()
        body += '# TYPE agentcanvas_x gauge\nagentcanvas_x{customer="planted"} 1\n# TYPE planted_y gauge\nplanted_y 1\n'
        return httpx.Response(200, text=body)

    return httpx.MockTransport(answer)


async def plant(db: Any) -> None:
    now = datetime.now(UTC)
    async with db.sessionmaker() as s:
        s.add(Organization(id="org_planted", name="Planted Ltd"))
        s.add(
            AppUser(
                id="usr_planted", oidc_subject="planted", email="planted@example.com", display_name="Planted Person"
            )
        )
        await s.flush()
        s.add(Project(id="prj_planted", org_id="org_planted", name="Planted project"))
        await s.flush()
        s.add(
            WorkflowRow(
                id="wf_planted", project_id="prj_planted", name="Planted workflow", ir_hash="planted", draft_ir={}
            )
        )
        await s.flush()
        s.add(Thread(id="th_planted", workflow_id="wf_planted", title="planted question", status="running"))
        await s.flush()
        for i, (status, error) in enumerate([
            ("error", "ValueError: planted@example.com owes 12"), ("error", "PlantedAcmeError: planted"),
            ("error", "planted: no such customer"), ("error", "openai.RateLimitError: planted"), ("running", None),
        ]):  # fmt: skip
            s.add(Run(id=f"run_planted{i}", thread_id="th_planted", ir_hash="planted", status=status, error=error,
                      recording={"input": "planted"}, started_at=now))  # fmt: skip
        await s.commit()


async def test_nothing_planted_comes_out_and_what_helps_does(app, api_client, settings, world, monkeypatch):
    await plant(app.state.db)
    real = {"database_url": settings.database_url, "workspaces_dir": settings.workspaces_dir, "env": "test"}
    observability.ONLINE_SCORE.labels(deployment="dep_planted", evaluator="planted").set(1)
    monkeypatch.setattr(support_bundle.doctor, "TIMEOUT_S", 0.5)
    environ = {"OPENAI_API_KEY": "sk-planted-key", "LANGGRAPH_AES_KEY": "planted-aes", "AGENTCANVAS_PLANTD": "planted"}
    try:
        files = await support_bundle.collect(
            planted_settings(**real), environ, logs=[f"api-1  | {json.dumps(e)}\n" for e in LOG], transport=world
        )
    finally:
        observability.ONLINE_SCORE.clear()
    for name, content in files.items():
        lines = [line for line in content.splitlines() if PLANTED in line.lower()]
        # a function of our own file is named; everything else would be somebody's
        assert [line for line in lines if "agentcanvas/api/main.py:7 planted_is_ours" not in line] == [], name
        assert not re.search(r"[\w.]+@[\w.]+", content), name
        assert settings.workspaces_dir not in content and settings.database_url not in content, name

    assert set(files) == {"README.txt", "doctor.json", "settings.json", "versions.json", "state.json", "errors.json",
                          "metrics.txt"}  # fmt: skip
    shown = json.loads(files["settings.json"])
    assert set(shown) == set(Settings.model_fields)
    assert shown["env"] == "test" and shown["db_pool_size"] == 10 and shown["smtp_password"] == "(set, hidden)"
    assert shown["oidc_issuer"] == "(set, hidden)" and shown["public_url"] == "(https, hidden)"
    versions = json.loads(files["versions.json"])
    assert (
        versions["agentcanvas"] and versions["database"]["revision"] == versions["database"]["revision_of_this_release"]
    )
    state = json.loads(files["state.json"])
    assert state["runs_going"]["all"] == 1 and state["runs_of_the_last_day"] == {"error": 4, "running": 1}
    errors = json.loads(files["errors.json"])
    assert {e["error"]: e["runs"] for e in errors["runs"]["failed_runs_of_the_last_week"]} == {
        "ValueError": 1, "openai.RateLimitError": 1, "other": 2,
    }  # fmt: skip
    crash = next(e for e in errors["log"] if e["event"] == "http.unhandled")
    assert crash["exception"] == "ValueError" and crash["route"] == "/v1/workflows/{workflow_id}"
    assert crash["frames"] == ["agentcanvas/api/main.py:7 planted_is_ours", "sqlalchemy/engine/base.py:9 execute"]
    assert next(e for e in errors["log"] if e["event"] == "handover.failed")["times"] == 2
    assert {e["event"] for e in errors["log"]} == {"http.unhandled", "handover.failed", "(from a library)",
                                                   "(from asyncio)"}  # fmt: skip
    doctor = {c["name"]: c for c in json.loads(files["doctor.json"])}
    assert doctor["database"]["status"] in ("ok", "warn") and "environment" in doctor
    assert "agentcanvas_runs_active " in files["metrics.txt"] and "deployment=" not in files["metrics.txt"]


async def test_a_database_url_that_is_none_still_gives_a_bundle(world):
    files = await support_bundle.collect(planted_settings(), {}, transport=world)
    assert json.loads(files["state.json"]) == {"not_available": "sqlalchemy.exc.NoSuchModuleError"}
    assert not any(PLANTED in c.lower() for c in files.values())


async def test_a_broken_server_still_gives_a_bundle(tmp_path, monkeypatch):
    """The database is gone and nothing answers for the metrics: each part says so, by the error's class only."""
    monkeypatch.setattr(support_bundle.doctor, "TIMEOUT_S", 0.5)

    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("planted", request=request)

    gone = planted_settings(database_url=f"sqlite+aiosqlite:///{tmp_path}/no/planted.db", workspaces_dir=str(tmp_path))
    files = await support_bundle.collect(gone, {}, transport=httpx.MockTransport(refused))
    assert json.loads(files["metrics.txt"]) == {"not_available": "httpx.ConnectError"}
    assert json.loads(files["state.json"]) == {"not_available": "sqlalchemy.exc.OperationalError"}
    assert json.loads(files["errors.json"])["log"].startswith("not given")
    assert not any(PLANTED in c.lower() for c in files.values())


def test_a_setting_is_hidden_until_somebody_names_it():
    """A new text setting is masked by itself; adding one to `SHOWN` is a decision, made here too."""
    assert support_bundle.SHOWN == {
        "audit_datadog_site", "blob_s3_region", "ocr", "ocr_languages", "oidc_email_claim", "oidc_scopes",
    }  # fmt: skip
    assert set(Settings.model_fields) >= support_bundle.SHOWN
    shown = support_bundle.shown_settings(planted_settings())
    text = {n for n, f in Settings.model_fields.items() if not support_bundle._choices(f.annotation)}
    for name in text - support_bundle.SHOWN:
        assert re.fullmatch(r"\((set|\d+ set|[a-z+]+), hidden\)", str(shown[name])), (name, shown[name])


def test_every_metric_label_was_looked_at():
    """A label the bundle does not know is left out: one with fixed values belongs in `LABELS`."""
    import agentcanvas.api.main  # noqa: F401 - registers every metric

    own = {"deployment", "evaluator"}
    for metric in set(REGISTRY._names_to_collectors.values()):
        names = set(getattr(metric, "_labelnames", ()))
        if str(getattr(metric, "_name", "")).startswith("agentcanvas_"):
            assert names - own <= support_bundle.LABELS, metric


def test_sentences_lose_addresses_hosts_paths_and_the_settings_values():
    settings = planted_settings(database_url="postgresql://acme_owner:s3cr%2Ft99@db01:5432/acme")
    scrub = support_bundle.Scrub(settings, {"ANTHROPIC_API_KEY": "sk-ant-1", "HOME": "/home/x"})
    said = scrub(
        'connection to server at "db01" (10.1.2.3), user "acme_owner", password s3cr/t99, sk-ant-1; fe80::1; '
        "postgresql://acme_owner:***@db01:5432/acme, migrated; "
        'database "acme" does not exist; '
        "smtp:587: refused at 12:34:56; "
        "https://idp.acme.io/realms/a?x=y ann@acme.io /srv/acme/ws login.acme.io key a1b2c3d4e5f6a7b8c9d0e1f2a3b4; "
        "run python -m agentcanvas.db.app_role, set AGENTCANVAS_AUDIT_CHECKPOINT_S3_BUCKET2"
    )
    for gone in ("db01", "10.1.2.3", "acme", "s3cr", "sk-ant", "fe80", "ann@", "a1b2c3"):
        assert gone not in said, (gone, said)
    assert "postgresql://<hidden>, migrated" in said and "smtp:587: refused at 12:34:56" in said
    assert "python -m agentcanvas.db.app_role" in said and "AGENTCANVAS_AUDIT_CHECKPOINT_S3_BUCKET2" in said


def test_the_command_writes_a_private_file_or_only_the_archive_to_the_output(
    tmp_path, monkeypatch, settings, capfdbinary
):
    async def files(*_a: Any, **_k: Any) -> dict[str, str]:
        get_logger("t").warning("replica.down")  # a log line must not land in the archive
        return {"README.txt": "x"}

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(support_bundle, "collect", files)
    assert support_bundle.main([], {}) == 0
    (made,) = tmp_path.glob("agentcanvas-support-*.zip")
    assert stat.S_IMODE(made.stat().st_mode) == 0o600
    capfdbinary.readouterr()
    sink = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", SimpleNamespace(buffer=sink, write=lambda *_: None, flush=lambda: None))
    assert support_bundle.main(["--out", "-"], {}) == 0
    with zipfile.ZipFile(io.BytesIO(sink.getvalue())) as z:
        assert [n.split("/", 1)[1] for n in z.namelist()] == ["README.txt"]


def test_refused_settings_are_named_without_their_values(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTCANVAS_DB_POOL_SIZE", "planted")
    out = tmp_path / "b.zip"
    assert support_bundle.main(["--out", str(out)], {}) == 0
    with zipfile.ZipFile(out) as z:
        content = {n.split("/", 1)[1]: z.read(n).decode() for n in z.namelist()}
    assert json.loads(content["settings.json"])["refused"] == ["db_pool_size"]
    assert not any("planted" in c for c in content.values())


def test_warnings_and_errors_are_counted_by_event():
    def count(level: str, event: str) -> float:
        return REGISTRY.get_sample_value("agentcanvas_log_events_total", {"level": level, "event": event}) or 0

    configure_logging()
    before = count("warning", "replica.down")
    log = get_logger("t")
    log.warning("replica.down", error="planted")
    log.info("replica.down")
    log.warning("a sentence with planted in it")
    assert count("warning", "replica.down") == before + 1
    assert "sentence" not in observability.generate_latest().decode()
