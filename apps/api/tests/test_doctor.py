"""`python -m agentcanvas.doctor`: the preflight that says what a server's settings cannot reach, before people do."""

import asyncio
import json

import httpx
import pytest

from agentcanvas import doctor
from agentcanvas.db.models import Project
from agentcanvas.services.projects import DEFAULT_PROJECT
from agentcanvas.settings import Settings

TOKEN = "sandbox-token-0123456789abcdef"
ISSUER = "https://login.example.com/realms/acme"


def world(requests: list[str]) -> httpx.MockTransport:
    """The sandbox service, the identity provider and an Ollama, as the doctor reaches them."""

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(f"{request.method} {request.url}")
        url = str(request.url)
        if url == "http://sandbox:8090/healthz":
            return httpx.Response(200, json={"status": "ok"})
        if url == "http://sandbox:8090/run":
            right = request.headers.get("authorization") == f"Bearer {TOKEN}"
            return httpx.Response(422 if right else 401)
        if url == f"{ISSUER}/.well-known/openid-configuration":
            return httpx.Response(200, json={"issuer": ISSUER, "jwks_uri": f"{ISSUER}/certs"})
        if url == f"{ISSUER}/certs":
            return httpx.Response(200, json={"keys": [{"kid": "a"}, {"kid": "b"}]})
        if url == "http://localhost:11434/api/tags":
            return httpx.Response(200, json={"models": [{"name": "llama3.3"}]})
        raise httpx.ConnectError("connection refused", request=request)

    return httpx.MockTransport(answer)


def by_name(checks: list[doctor.Check]) -> dict[str, tuple[str, str]]:
    return {c.name: (c.status, c.detail) for c in checks}


async def set_default_model(app, model: str) -> None:
    async with app.state.db.sessionmaker() as s:
        project = await s.get(Project, DEFAULT_PROJECT)
        assert project is not None
        project.settings = {**(project.settings or {}), "default_model": {"model": model}}
        await s.commit()


async def _ordinary_role(engine) -> bool:
    return False


async def _superuser(engine) -> bool:
    return True


async def test_a_server_whose_services_answer_passes(app, settings, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr("agentcanvas.db.rls.bypasses_policies", _ordinary_role)  # the test database's may be one
    await set_default_model(app, "ollama:llama3.3")
    server = settings.model_copy(update={
        "script_execution": "remote", "sandbox_url": "http://sandbox:8090", "sandbox_token": TOKEN,
        "auth_mode": "oidc", "oidc_issuer": ISSUER, "oidc_audience": "agentcanvas",
    })  # fmt: skip
    seen: list[str] = []
    checks = by_name(await doctor.run_checks(server, {"AGENTCANVAS_ENV": "test"}, world(seen)))
    assert checks["settings"][0] == "ok"
    assert checks["database"][0] == "ok" and "migrated" in checks["database"][1]
    assert checks["workspaces"][0] == "ok"
    assert checks["sandbox"] == ("ok", "http://sandbox:8090 answers and accepts the token")
    assert checks["sign-in"] == ("ok", f"{ISSUER}: discovery and 2 signing key(s)")
    assert checks["model ollama:llama3.3"] == ("ok", "http://localhost:11434 answers")
    assert checks["egress"][0] == checks["e-mail"][0] == "skip"
    assert "GET http://localhost:11434/api/tags" in seen


async def test_what_cannot_work_is_an_error_and_says_why(app, settings, tmp_path):
    await set_default_model(app, "anthropic:claude-sonnet-5-5")
    blocked = tmp_path / "a-file"
    blocked.write_text("not a folder")
    server = settings.model_copy(update={
        "script_execution": "remote", "sandbox_url": "http://sandbox:8090", "sandbox_token": "wrong-token-0123456789",
        "auth_mode": "matura", "oidc_issuer": "https://elsewhere.example.com", "oidc_audience": "agentcanvas",
        "egress_proxy": "127.0.0.1:9", "workspaces_dir": str(blocked / "ws"), "smtp_host": "127.0.0.1", "smtp_port": 9,
    })  # fmt: skip
    environ = {"AGENTCANVAS_SANDBOX_TOKN": "x"}
    checks = await doctor.run_checks(server, environ, world([]))
    named = by_name(checks)
    assert named["sandbox"] == (
        "error",
        "http://sandbox:8090 refuses AGENTCANVAS_SANDBOX_TOKEN: it must be the service's own",
    )
    assert named["sign-in"][0] == "error" and "discovery document" in named["sign-in"][1]
    assert named["egress"][0] == "error" and named["workspaces"][0] == "error"
    assert named["e-mail"][0] == "error"
    assert named["model anthropic:claude-sonnet-5-5"][0] in ("ok", "warn")  # the key is a project secret or not
    warnings = [c.detail for c in checks if c.name == "settings" and c.status == "warn"]
    assert "AGENTCANVAS_SANDBOX_TOKN is not read by anything: did you mean AGENTCANVAS_SANDBOX_TOKEN?" in warnings
    assert any("AGENTCANVAS_SMTP_FROM is not" in w for w in warnings)


async def test_a_listening_egress_proxy_passes():
    server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server:
        check = await doctor.check_egress(Settings(egress_proxy=f"127.0.0.1:{port}"))
    assert check.status == "ok"


async def test_signing_keys_named_directly_are_enough_when_discovery_is_out_of_reach():
    """The Docker app with Matura: the issuer is localhost to the browser, the keys are at keycloak:6002 for the API."""
    settings = Settings(
        auth_mode="matura", oidc_issuer="http://localhost:6002/realms/x", oidc_jwks_url=f"{ISSUER}/certs"
    )
    async with httpx.AsyncClient(transport=world([])) as client:
        check = await doctor.check_sign_in(settings, client)
    assert check.status == "warn" and check.detail.startswith(f"2 signing key(s) at {ISSUER}/certs")


def test_the_command_prints_a_table_and_fails_on_an_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/missing/folder/x.db")
    monkeypatch.setenv("AGENTCANVAS_WORKSPACES_DIR", str(tmp_path / "ws"))
    assert doctor.main([], environ={}) == 1
    out = capsys.readouterr().out
    assert "database    ERROR" in out and "workspaces  ok" in out and "1 check(s) failed" in out
    assert doctor.main(["--json"], environ={}) == 1
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert {"name": "models", "status": "skip", "detail": "the database has no tables yet"} in lines


@pytest.mark.parametrize("value", ["sqlite+aiosqlite:///./x.db", "postgresql://u:hunter2-secret@db:5432/app"])
def test_the_database_password_is_never_printed(value, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("DATABASE_URL", value.replace("./x.db", f"{tmp_path}/no/x.db"))
    monkeypatch.setenv("AGENTCANVAS_WORKSPACES_DIR", str(tmp_path / "ws"))
    doctor.main([], environ={})
    assert "hunter2" not in capsys.readouterr().out


@pytest.mark.parametrize("mode", ["dev", "oidc", "matura"])
async def test_a_database_role_that_bypasses_row_level_security_is_a_warning_in_every_sign_in_mode(
    app, settings, monkeypatch, mode
):
    """Row-level security keeps organisations apart in every sign-in mode (SEC-1), not only with Matura."""
    monkeypatch.setattr("agentcanvas.db.rls.bypasses_policies", _superuser)
    check = await doctor.check_database(settings.model_copy(update={"auth_mode": mode}))
    assert check.status == "warn" and "BYPASSRLS" in check.detail and "agentcanvas.db.app_role" in check.detail


HARDENED = {
    "env": "prod", "auth_mode": "oidc", "oidc_issuer": ISSUER, "oidc_audience": "agentcanvas",
    "oidc_client_id": "agentcanvas", "oidc_client_secret": "s" * 32, "secret_key": "k" * 64,
    "public_url": "https://canvas.example.com", "session_mode": "cookie", "oidc_required_amr": ["mfa"],
    "kms_key": "aws:arn:aws:kms:eu-west-1:111122223333:key/abc", "encrypt_run_content": True,
    "script_execution": "remote", "sandbox_url": "http://sandbox:8090", "sandbox_token": TOKEN,
    "database_url": "postgresql://agentcanvas:pw@db:5432/agentcanvas", "audit_syslog_address": "tls://siem:6514",
    "audit_checkpoint_s3_bucket": "audit-checkpoints", "audit_checkpoint_hmac_key": "h" * 32,
    "audit_reads": "sensitive", "approve_own_runs": False, "max_token_days": 90, "rotation_reminder_days": 90,
    "max_cost_usd_month": 500.0, "connector_allow_private": False, "approval_links": "open",
}  # fmt: skip


def test_a_hardened_server_passes_every_security_check():
    """`--security`: the hardening checklist (docs/trust/hardening.md) as the settings show it."""
    checks = doctor.security_checks(Settings(**HARDENED), {"LANGGRAPH_AES_KEY": "a" * 32})
    assert [c.name for c in checks if c.status != "ok"] == []
    assert len({c.name for c in checks}) == len(doctor.SECURITY_CHECKS)  # one check each, each its own name


def test_the_defaults_are_named_with_the_setting_that_closes_each_gap():
    named = by_name(doctor.security_checks(Settings(), {}))
    assert named["environment"][0] == named["identity"][0] == "warn"
    assert named["multi-factor"][0] == named["sessions"][0] == "skip"  # dev sign-in: no identity provider
    for name, setting in [
        ("master key", "AGENTCANVAS_KMS_KEY"), ("checkpoints", "LANGGRAPH_AES_KEY"),
        ("run content", "AGENTCANVAS_ENCRYPT_RUN_CONTENT"), ("workspace code", "AGENTCANVAS_SCRIPT_EXECUTION"),
        ("row-level security", "DATABASE_URL"), ("audit forwarding", "AGENTCANVAS_AUDIT_SYSLOG_ADDRESS"),
        ("audit checkpoints", "AGENTCANVAS_AUDIT_CHECKPOINT_S3_BUCKET"), ("audit reads", "AGENTCANVAS_AUDIT_READS"),
        ("four eyes", "AGENTCANVAS_APPROVE_OWN_RUNS"), ("token lifetime", "AGENTCANVAS_MAX_TOKEN_DAYS"),
        ("rotation reminders", "AGENTCANVAS_ROTATION_REMINDER_DAYS"), ("https", "AGENTCANVAS_PUBLIC_URL"),
        ("spending caps", "AGENTCANVAS_MAX_COST_USD_DAY"), ("approval links", "AGENTCANVAS_APPROVAL_LINKS"),
        ("connector addresses", "AGENTCANVAS_CONNECTOR_ALLOW_PRIVATE"),
    ]:  # fmt: skip
        assert named[name][0] == "warn" and setting in named[name][1], (name, named[name])
    assert named["audit retention"] == ("ok", "audit entries are kept 400 days")
    assert named["network allow-lists"][0] == named["local connectors"][0] == "ok"
    assert named["sandbox network"][0] == "skip"


def test_a_provider_that_enforces_a_second_factor_silently_is_the_operator_s_word():
    stated = Settings(**HARDENED | {"oidc_required_amr": [], "identity_provider_mfa": True})
    status, detail = by_name(doctor.security_checks(stated, {}))["multi-factor"]
    assert status == "ok" and "the operator states" in detail and "AGENTCANVAS_IDENTITY_PROVIDER_MFA" in detail
    weak = Settings(**HARDENED | {"oidc_required_amr": ["pwd"], "identity_provider_mfa": True})
    status, detail = by_name(doctor.security_checks(weak, {}))["multi-factor"]
    assert status == "warn" and "a password alone" in detail


def test_each_security_check_sees_its_own_gap():
    hardened = Settings(**HARDENED)
    for update, name in [
        ({"session_mode": "token"}, "sessions"), ({"session_idle_minutes": 0}, "sessions"),
        ({"egress_allow_private": True}, "sandbox network"), ({"audit_retention_days": 90}, "audit retention"),
        ({"ignore_org_networks": True}, "network allow-lists"), ({"allow_local_mcp": True}, "local connectors"),
        ({"oidc_required_amr": []}, "multi-factor"), ({"connector_allow_private": True}, "connector addresses"),
    ]:  # fmt: skip
        named = by_name(doctor.security_checks(hardened.model_copy(update=update), {"LANGGRAPH_AES_KEY": "a" * 32}))
        assert named[name][0] == "warn", (update, named[name])
    sandboxed = hardened.model_copy(update={"allow_local_mcp": True, "sandbox_mcp": True})
    assert by_name(doctor.security_checks(sandboxed, {}))["local connectors"][0] == "ok"
    assert by_name(doctor.security_checks(hardened, {"LANGGRAPH_AES_KEY": "short"}))["checkpoints"][0] == "warn"


def test_the_security_mode_prints_the_checklist_and_reaches_only_the_database(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/missing/folder/x.db")
    monkeypatch.setenv("AGENTCANVAS_WORKSPACES_DIR", str(tmp_path / "ws"))
    assert doctor.main(["--security", "--json"], environ={}) == 1  # the database cannot be reached: an error
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    names = [line["name"] for line in lines]
    assert names[:2] == ["settings", "database"] and "sandbox" not in names and "models" not in names
    assert set(names[2:]) == {c(Settings(), {}).name for c in doctor.SECURITY_CHECKS}
