"""AGENTCANVAS_PROFILE=enterprise (security/profile.py): one value, and the server refuses to start unless its security
settings are strict, naming every one that is not. Settings nobody set take their strict value; without the profile
nothing changes. The database's role is checked on Postgres (TEST_DATABASE_URL)."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest
from sqlalchemy import text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from test_publish import make_greeter
from test_retention import age, converse

from agentcanvas import doctor
from agentcanvas.api.main import create_app
from agentcanvas.api.v1.server import server_settings
from agentcanvas.db.models import Organization
from agentcanvas.db.session import async_url
from agentcanvas.security import profile
from agentcanvas.settings import Settings

URL = os.getenv("TEST_DATABASE_URL") or ""
postgres = pytest.mark.skipif(not URL.startswith("postgres"), reason="database roles need Postgres")
ROLE = "agentcanvas_ent1_app"  # roles belong to the whole Postgres server: a name of these tests' own

# all an operator sets: the rest is the profile's
COMPLETE: dict[str, Any] = {
    "profile": "enterprise", "secret_key": "k" * 64, "kms_key": "aws:arn:aws:kms:eu-west-1:111122223333:key/abc",
    "auth_mode": "oidc", "oidc_issuer": "https://login.example.com/realms/acme", "oidc_audience": "agentcanvas",
    "oidc_client_id": "agentcanvas", "oidc_client_secret": "s" * 32, "public_url": "https://canvas.example.com",
    "database_url": "postgresql://app:hunter2-secret@db:5432/agentcanvas",
    "script_execution": "remote", "sandbox_url": "http://sandbox:8090", "sandbox_token": "t" * 32,
    "oidc_required_amr": ["mfa"], "audit_syslog_address": "tls://siem.example.com:6514",
}  # fmt: skip

WEAKER: list[tuple[str, dict[str, Any]]] = [
    ("AGENTCANVAS_ENV", {"env": "dev"}),
    ("AGENTCANVAS_AUTH_MODE", {"auth_mode": "dev"}),
    ("AGENTCANVAS_AUTH_MODE", {"auth_mode": "matura"}),
    ("AGENTCANVAS_SESSION_MODE", {"session_mode": "token"}),
    ("AGENTCANVAS_APPROVAL_LINKS", {"approval_links": "decide"}),
    ("AGENTCANVAS_WORKLOAD_TOKENS_ONCE", {"workload_tokens_once": False}),
    ("AGENTCANVAS_AUDIT_READS", {"audit_reads": "off"}),
    ("AGENTCANVAS_OIDC_REQUIRED_AMR", {"oidc_required_amr": ["mfa", "pwd"]}),
    ("AGENTCANVAS_SESSION_MAX_HOURS", {"session_max_hours": 0}),
    ("AGENTCANVAS_SESSION_MAX_HOURS", {"session_max_hours": 169}),
    ("AGENTCANVAS_ENCRYPT_RUN_CONTENT", {"encrypt_run_content": False}),
    ("AGENTCANVAS_SECRET_KEY", {"secret_key": "dev-only-change-me"}),
    ("AGENTCANVAS_SECRET_KEY", {"secret_key": "short"}),
    ("AGENTCANVAS_KMS_KEY", {"kms_key": ""}),
    ("AGENTCANVAS_RETENTION_DAYS", {"retention_days": 181}),
    ("AGENTCANVAS_RETENTION_DAYS", {"retention_days": 0}),
    ("AGENTCANVAS_APPROVAL_EXPIRY_DAYS", {"approval_expiry_days": 0}),
    ("AGENTCANVAS_AUDIT_RETENTION_DAYS", {"retention_days": 60, "audit_retention_days": 59}),
    ("DATABASE_URL", {"database_url": "sqlite+aiosqlite:///./x.db"}),
    ("AGENTCANVAS_DATABASE_READ_URL", {"database_read_url": "sqlite+aiosqlite:///./x.db"}),
    ("AGENTCANVAS_PERSISTENCE_URL", {"persistence_url": "memory"}),
    ("AGENTCANVAS_AUTO_MIGRATE", {"auto_migrate": True}),
    ("AGENTCANVAS_SCRIPT_EXECUTION", {"script_execution": "inprocess"}),
    ("AGENTCANVAS_SCRIPT_EXECUTION", {"script_execution": "subprocess"}),
    ("AGENTCANVAS_ALLOW_UNISOLATED_SCRIPTS", {"allow_unisolated_scripts": True}),
    ("AGENTCANVAS_SANDBOX_MCP", {"allow_local_mcp": True}),
    ("AGENTCANVAS_EGRESS_ALLOW_PRIVATE", {"egress_allow_private": True}),
    ("AGENTCANVAS_CONNECTOR_ALLOW_PRIVATE", {"connector_allow_private": True}),
    ("AGENTCANVAS_NOTIFY_ALLOW_PRIVATE", {"notify_allow_private": True}),
    ("AGENTCANVAS_PUBLIC_URL", {"public_url": "http://canvas.example.com"}),
]
MISSING = [
    ("AGENTCANVAS_AUTH_MODE", "auth_mode"), ("AGENTCANVAS_OIDC_ISSUER", "oidc_issuer"),
    ("AGENTCANVAS_OIDC_CLIENT_SECRET", "oidc_client_secret"), ("AGENTCANVAS_SECRET_KEY", "secret_key"),
    ("AGENTCANVAS_KMS_KEY", "kms_key"), ("DATABASE_URL", "database_url"),
    ("AGENTCANVAS_SCRIPT_EXECUTION", "script_execution"), ("AGENTCANVAS_SANDBOX_TOKEN", "sandbox_token"),
    ("AGENTCANVAS_PUBLIC_URL", "public_url"), ("AGENTCANVAS_OIDC_REQUIRED_AMR", "oidc_required_amr"),
    ("AGENTCANVAS_AUDIT_SYSLOG_ADDRESS", "audit_syslog_address"),
]  # fmt: skip


@pytest.fixture(autouse=True)
def only_these_settings(monkeypatch, tmp_path):
    """What is not in COMPLETE is unset, whatever the shell (or an .env beside the tests) says."""
    monkeypatch.chdir(tmp_path)
    for name in [n for n in os.environ if n.startswith("AGENTCANVAS_")] + ["DATABASE_URL"]:
        monkeypatch.delenv(name, raising=False)


def refusal(**settings: Any) -> list[str]:
    """What `create_app` refuses to start with, a problem a line."""
    with pytest.raises(RuntimeError, match="AGENTCANVAS_PROFILE=enterprise refuses to start") as refused:
        create_app(Settings(**settings))
    head, *lines = str(refused.value).splitlines()
    assert f"{len(lines)} problem(s)" in head and all(line.startswith("- ") for line in lines)
    return lines


# ---------------------------------------------------------------------------------------------- the settings ----
@pytest.mark.parametrize("role", ["all", "api", "worker"])
def test_a_complete_configuration_starts_and_what_was_left_unset_is_strict(role):
    settings = Settings(**COMPLETE, role=role)
    assert create_app(settings).state.settings is settings
    assert settings.env == "prod" and settings.session_mode == "cookie" and settings.audit_reads == "sensitive"
    assert settings.encrypt_run_content and not settings.connector_allow_private and not settings.auto_migrate
    assert settings.approval_links == "open"
    assert settings.retention_days == 90 and settings.audit_retention_days == 400
    assert settings.run_role == role


def test_stricter_or_other_allowed_values_are_kept():
    chosen = {"env": "staging", "approval_links": "off", "audit_reads": "all", "retention_days": 30,
              "audit_retention_days": 0,
              "script_execution": "docker", "allow_local_mcp": True, "sandbox_mcp": True}  # fmt: skip
    settings = Settings(**COMPLETE | chosen)
    create_app(settings)
    assert {k: getattr(settings, k) for k in chosen} == chosen
    create_app(Settings(**COMPLETE, retention_days=180, audit_retention_days=180))
    saml = {k: v for k, v in COMPLETE.items() if not k.startswith("oidc_")}
    saml |= {"auth_mode": "saml", "saml_idp_metadata_url": "https://login.example.com/metadata"}
    create_app(Settings(**saml, identity_provider_mfa=True))
    classes = "urn:oasis:names:tc:SAML:2.0:ac:classes:"
    create_app(Settings(**saml, oidc_required_acr=[classes + "MobileTwoFactorContract"]))
    (line,) = refusal(**saml)
    assert "AGENTCANVAS_IDENTITY_PROVIDER_MFA" in line
    (line,) = refusal(**saml, oidc_required_acr=[classes + "PasswordProtectedTransport"], identity_provider_mfa=True)
    assert "a password alone" in line  # what the sign-in must show says otherwise than the statement


@pytest.mark.parametrize("other", [
    {"audit_sink_url": "https://siem.example.com/in", "audit_sink_secret": "x" * 32},
    {"audit_splunk_hec_url": "https://splunk.example.com", "audit_splunk_hec_token": "x"},
    {"audit_s3_bucket": "audit"}, {"audit_datadog_api_key": "x"},
])  # fmt: skip
def test_any_audit_destination_outside_the_database_will_do(other):
    assert (
        profile.problems(Settings(**{k: v for k, v in COMPLETE.items() if k != "audit_syslog_address"} | other)) == []
    )


@pytest.mark.parametrize(("name", "update"), WEAKER, ids=[f"{n}-{i}" for i, (n, _) in enumerate(WEAKER)])
def test_a_weaker_value_is_refused_and_not_changed(name, update):
    (line,) = refusal(**COMPLETE | update)  # that one, and nothing else
    assert line.removeprefix("- ").startswith(name)
    settings = Settings(**COMPLETE | update)
    assert {k: getattr(settings, k) for k in update} == update


@pytest.mark.parametrize(("name", "setting"), MISSING, ids=[n for n, _ in MISSING])
def test_a_missing_value_only_the_operator_knows_is_refused(name, setting):
    (line,) = refusal(**{k: v for k, v in COMPLETE.items() if k != setting})
    assert name in line


def test_a_worker_refuses_to_start_too(monkeypatch):
    """A worker is the same application with AGENTCANVAS_ROLE=worker, its settings read from the environment."""
    for key, value in COMPLETE.items():
        shown = value if isinstance(value, str) else json.dumps(value)
        monkeypatch.setenv("DATABASE_URL" if key == "database_url" else f"AGENTCANVAS_{key.upper()}", shown)
    monkeypatch.setenv("AGENTCANVAS_ROLE", "worker")
    create_app(Settings())
    monkeypatch.setenv("AGENTCANVAS_AUDIT_READS", "off")
    monkeypatch.setenv("AGENTCANVAS_CONNECTOR_ALLOW_PRIVATE", "true")
    assert len(refusal()) == 2


def test_every_problem_is_listed_at_once_without_a_secret():
    weak = {k: v for _, update in WEAKER for k, v in update.items() if k not in ("auth_mode", "secret_key")}
    weak |= {"retention_days": 0, "auth_mode": "oidc", "secret_key": "hunter2-short", "oidc_client_secret": ""}
    lines = refusal(**COMPLETE | weak)
    named = {n for line in lines for n in re.findall(r"^- (?:AGENTCANVAS_\w+|DATABASE_URL)", line)}
    assert {f"- {name}" for name, _ in WEAKER} - {"- AGENTCANVAS_AUTH_MODE"} <= named
    assert any("AGENTCANVAS_OIDC_CLIENT_SECRET" in line for line in lines)
    assert "hunter2" not in "".join(lines) and "canvas.example.com" not in "".join(lines)
    # with no sign-in chosen, what one kind of provider needs is not asked for yet
    alone = refusal(profile="enterprise")
    assert not [line for line in alone if "OIDC_ISSUER" in line or "SAML" in line]


def test_without_the_profile_nothing_changes():
    fields = Settings.model_fields
    assert Settings().model_dump() == {n: f.get_default(call_default_factory=True) for n, f in fields.items()}
    assert fields["profile"].default == "" and profile.problems(Settings()) == []
    weak = {k: v for k, v in COMPLETE.items() if k not in ("profile", "kms_key", "public_url")}
    settings = Settings(**weak | {"env": "prod", "database_url": "sqlite+aiosqlite:///./x.db", "retention_days": 0})
    create_app(settings)  # a production server without the profile: as before
    assert settings.session_mode == "token" and settings.audit_reads == "off" and settings.connector_allow_private
    assert profile.conversation_days(settings, 0) == 0 and profile.conversation_days(settings, 3650) == 3650


# --------------------------------------------------------------------------------------------- the preflight ----
def test_the_doctor_says_what_the_server_would_refuse():
    checks = doctor.check_settings(Settings(**COMPLETE | {"audit_reads": "off", "kms_key": ""}), {})
    assert [c.status for c in checks] == ["error", "error"]
    assert "AGENTCANVAS_AUDIT_READS" in checks[0].detail and "AGENTCANVAS_KMS_KEY" in checks[1].detail
    (fine,) = doctor.check_settings(Settings(**COMPLETE), {})
    assert fine.status == "ok" and "profile enterprise" in fine.detail


# -------------------------------------------------------------------------- what an organisation chose for itself ----
def in_profile(app, **changes: Any) -> None:
    """The running test server as one in the profile (its own settings would not start here: SQLite, no sign-in)."""
    app.state.settings = app.state.settings.model_copy(update={"profile": "enterprise", **changes})
    app.state.retention.server = app.state.settings


async def test_an_organisation_keeps_conversations_for_less_than_the_server_never_longer(app, api_client):
    async def put(days: int | None):
        return await api_client.put("/v1/org/settings", json={"retention_days": days})

    assert (await put(3650)).status_code == 200  # set before the profile was
    in_profile(app)
    for confirmed, effective in ((False, 3650), (True, 90)):  # its own number until the operator confirms
        in_profile(app, retention_shorten_confirmed=confirmed)
        got = (await api_client.get("/v1/org/settings")).json()
        assert got["retention_days"] == 3650 and got["effective_retention_days"] == effective
        assert (await put(3650)).status_code == 200  # the page sends the stored value back with the rest
        for longer in (0, 91, 3649):
            refused = await put(longer)
            assert refused.status_code == 422 and "90 days at most" in refused.text
    assert (await put(30)).json()["effective_retention_days"] == 30
    assert (await put(None)).json()["effective_retention_days"] == 90


async def test_the_profile_shortens_no_retention_before_the_operator_confirms(app, api_client):
    wf = await make_greeter(api_client)
    for thread in ("th_old", "th_recent"):
        await converse(api_client, wf, thread)
    await age(app, "th_old", 91)
    await age(app, "th_recent", 89)

    async def keep(days: int) -> None:
        async with app.state.db.sessionmaker() as s:
            await s.execute(update(Organization).values(retention_days=days))
            await s.commit()

    async def doctor_says(*words: str) -> None:
        check = await doctor.check_database(app.state.settings)
        if app.state.db.engine.dialect.name == "sqlite":  # (on Postgres the test's role is refused first)
            assert check.status == "warn" and all(w in check.detail for w in ("org_default", *words)), check.detail

    await keep(0)  # for ever
    now = datetime.now(UTC)
    assert await app.state.retention.tick(now) == []
    assert await profile.longer_retentions(app.state.settings, app.state.db) == []
    in_profile(app)  # switched on, and nothing more: not one conversation goes
    for days in (3650, 0):
        await keep(days)
        assert await profile.longer_retentions(app.state.settings, app.state.db) == ["org_default"]
        assert await app.state.retention.tick(now) == []
    await doctor_says("nothing of theirs is shortened yet", "AGENTCANVAS_RETENTION_SHORTEN_CONFIRMED=true")

    in_profile(app, retention_shorten_confirmed=True)
    await doctor_says("older than 90 days is deleted")
    assert await app.state.retention.tick(now) == ["th_old"]
    assert await app.state.retention.tick(now + timedelta(days=2)) == ["th_recent"]


async def test_the_server_settings_show_the_profile_and_whether_it_holds(app, api_client):
    rows = (await api_client.get("/v1/server/settings")).json()
    row = next(r for r in rows if r["env"] == "AGENTCANVAS_PROFILE")
    assert row["group"] == "Server" and row["value"].startswith("none")

    async def shown(settings: Settings) -> str:  # asked directly: such a server would want a sign-in
        state = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings)))
        return next(r.value for r in await server_settings(cast(Any, state)) if r.env == "AGENTCANVAS_PROFILE")

    assert await shown(Settings(**COMPLETE)) == "enterprise: enforced, every requirement met"
    assert await shown(Settings(**COMPLETE | {"audit_reads": "off"})) == "enterprise: 1 requirement(s) not met"


# ------------------------------------------------------------------------------------------ the database's role ----
def _as(role: str) -> str:
    return make_url(async_url(URL)).set(username=role, password=role).render_as_string(hide_password=False)


async def _owner(*statements: str) -> None:
    engine = create_async_engine(async_url(URL))
    async with engine.begin() as conn:
        for sql in statements:
            await conn.execute(text(sql))
    await engine.dispose()


@pytest.fixture
async def start(app, tmp_path):
    """Starts a server in the profile on the (migrated) test database, as the role given."""
    from agentcanvas.db.app_role import ensure

    ensure(URL, ROLE, ROLE)  # what the migration step runs, as the owner
    key = tmp_path / "master.key"
    key.write_text("m" * 48)

    async def run(as_owner: bool = False, **settings: Any) -> None:
        url = async_url(URL) if as_owner else _as(ROLE)
        real = {"database_url": url, "kms_key": f"file:{key}", "workspaces_dir": str(tmp_path / "ws"),
                "version_code_dir": str(tmp_path / "versions")}  # fmt: skip
        server = create_app(Settings(**COMPLETE | real | settings))
        async with server.router.lifespan_context(server):
            assert server.state.settings.profile == "enterprise"

    yield run
    owner = make_url(URL).username
    await _owner(
        f"REASSIGN OWNED BY {ROLE} TO {owner}", f"DROP OWNED BY {ROLE}", f"DROP ROLE {ROLE}",
    )  # fmt: skip


@postgres
@pytest.mark.parametrize("role", ["all", "worker"])
async def test_a_server_whose_role_the_policies_hold_starts(start, role):
    await start(role=role)


@postgres
async def test_a_role_that_skips_row_level_security_is_refused(start):
    with pytest.raises(RuntimeError, match="skips row-level security"):
        await start(as_owner=True)  # the owner, which the Postgres image makes a superuser


@postgres
async def test_a_role_that_owns_the_tables_is_refused(start):
    owner = make_url(URL).username
    await _owner(f"ALTER TABLE project OWNER TO {ROLE}")
    try:
        with pytest.raises(RuntimeError, match=r"owns project .*switch row-level security off"):
            await start()
        check = await doctor.check_database(Settings(**COMPLETE | {"database_url": _as(ROLE)}))
        assert check.status == "error" and "owns project" in check.detail
    finally:
        await _owner(f"ALTER TABLE project OWNER TO {owner}", f"GRANT ALL ON project TO {ROLE}")
    await start()
    await _owner(f"GRANT {owner} TO {ROLE}")  # not the owner, but it may become it
    with pytest.raises(RuntimeError, match=r"owns .* more tables"):
        await start()


@postgres
async def test_a_table_without_row_level_security_is_refused(start):
    await _owner("ALTER TABLE project DISABLE ROW LEVEL SECURITY")
    try:
        with pytest.raises(RuntimeError, match="row-level security is off on project"):
            await start()
    finally:
        await _owner("ALTER TABLE project ENABLE ROW LEVEL SECURITY")
