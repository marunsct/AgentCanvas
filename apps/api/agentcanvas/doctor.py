"""Preflight for a server: can it start, and can it reach what its settings name?

    python -m agentcanvas.doctor              # in the image: docker compose exec api python -m agentcanvas.doctor
    python -m agentcanvas.doctor --json       # the same, one JSON object per check
    python -m agentcanvas.doctor --security   # the hardening checklist instead (docs/trust/hardening.md)

Reads the same settings the API reads (environment variables, `.env`) and checks, each within a few seconds: the
settings themselves (refused combinations, misspelt AGENTCANVAS_* names, SMTP without a sender), the database
(reachable, migrated), the workspaces folder (writable), the blob store (a probe written, read back and deleted), the
sandbox service and its token, the egress proxy, the identity provider's discovery document and signing keys (oidc
and matura sign-in), the mail server, that every live version has its workspace code, and
the default model of every project (a local server answers; a hosted
provider's key is in the server's environment). It changes nothing (but for the blob store's probe, deleted at once)
and sends no credentials except the sandbox token, to the sandbox service it belongs to, and the blob store's
signature, to the blob store.

With --security it checks the server's security posture instead: the settings, the database's role (row-level
security), and each item of the hardening checklist the settings show (sign-in, multi-factor, sessions, keys,
encryption, the sandbox, the audit log's forwarding, checkpoints, reads and retention, four eyes, token lifetime,
rotation, https, allow-lists, local connectors, spending caps). It reaches only the database.

Prints a table; exits 1 when a check failed ("error"), 0 otherwise ("warn" is worth reading, not fatal).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import smtplib
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

import httpx

from agentcanvas.settings import Settings, setting_warnings

TIMEOUT_S = 5.0
MAX_MODELS = 10  # distinct default models checked (a server with many projects shares a few)
Status = Literal["ok", "warn", "error", "skip"]


@dataclass
class Check:
    name: str
    status: Status
    detail: str


def _short(exc: BaseException) -> str:
    text = " ".join(str(exc).split())
    return (f"{type(exc).__name__}: {text}" if text else type(exc).__name__)[:200]


def check_settings(settings: Settings, environ: Mapping[str, str]) -> list[Check]:
    from agentcanvas.security import profile
    from agentcanvas.security.auth import check_auth_settings

    out = [Check("settings", "error", problem.text) for problem in profile.problems(settings)]
    if not out:  # the enterprise profile's problems hold these too
        try:
            check_auth_settings(settings)
        except RuntimeError as exc:
            out.append(Check("settings", "error", str(exc)))
    out += [Check("settings", "warn", hint) for _, hint in setting_warnings(settings, environ)]
    if settings.env in ("staging", "prod") and settings.script_execution in ("inprocess", "subprocess"):
        out.append(Check("settings", "warn", "workspace code runs as the API's user: AGENTCANVAS_SCRIPT_EXECUTION"))
    if not out:
        names = sum(1 for n in environ if n.upper().startswith("AGENTCANVAS_"))
        kept = f"profile {settings.profile} (every requirement met), " if settings.profile else ""
        detail = f"{kept}env {settings.env}, sign-in {settings.auth_mode}, {names} AGENTCANVAS_* variables, all known"
        out.append(Check("settings", "ok", detail))
    return out


async def check_database(settings: Settings) -> Check:
    from sqlalchemy import text
    from sqlalchemy.engine import make_url

    from agentcanvas.db.rls import bypasses_policies
    from agentcanvas.db.session import Database, _newer_than_code
    from agentcanvas.security import profile

    where = make_url(settings.database_url).render_as_string(hide_password=True)
    db = Database(settings.database_url)
    try:
        async with asyncio.timeout(TIMEOUT_S * 2):
            async with db.engine.connect() as conn:  # revisions() reads a refused connection as "never migrated"
                await conn.execute(text("SELECT 1"))
            current, heads = await db.revisions()
            bypasses = await bypasses_policies(db.engine)
            refused = await profile.database_problems(db.engine) if profile.enforced(settings) else []
            longer = await profile.longer_retentions(settings, db) if current == heads else []
    except Exception as exc:  # noqa: BLE001 - not reachable, wrong password, no such database: all the answer
        return Check("database", "error", f"{where}: {_short(exc)}")
    finally:
        await db.dispose()
    at, need = ", ".join(sorted(current)) or "none", ", ".join(sorted(heads))
    if refused:  # the server would not start (in the enterprise profile)
        return Check("database", "error", f"{where}: {'; '.join(refused)}")
    if bypasses:  # in every sign-in mode: row-level security keeps organisations apart (db/rls.py)
        return Check(
            "database", "warn",
            f"{where} is migrated to {at}, but its role is a superuser or has BYPASSRLS, so row-level security does "
            "not keep organisations apart: connect the API as an ordinary role (python -m agentcanvas.db.app_role)",
        )  # fmt: skip
    if longer:  # deleting cannot be taken back: say it before the server starts
        return Check(
            "database", "warn",
            f"{where}, migrated ({at}); {len(longer)} organisation(s) keep conversations longer than the profile "
            f"allows ({', '.join(longer[:5])}): what is older than {settings.retention_days} days is deleted when "
            "the server starts, unless a legal hold keeps it",
        )  # fmt: skip
    if current == heads:
        return Check("database", "ok", f"{where}, migrated ({at})")
    if _newer_than_code(current, heads):
        return Check("database", "warn", f"{where} is at {at}, newer than this release ({need}): a rollback?")
    if settings.auto_migrate:
        return Check("database", "warn", f"{where} is at {at}; the API migrates it to {need} when it starts")
    return Check(
        "database", "error", f"{where} is at {at} and this release needs {need}: run python -m agentcanvas.db.migrate"
    )


def check_workspaces(settings: Settings) -> Check:
    root = Path(settings.workspaces_dir)
    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root, prefix=".doctor-"):
            pass
    except OSError as exc:
        return Check("workspaces", "error", f"{root} is not writable: {_short(exc)}")
    if settings.workspace_storage == "object":
        if settings.blob_store == "db":
            return Check(
                "workspaces", "error",
                "AGENTCANVAS_WORKSPACE_STORAGE=object keeps workspaces in the blob store: set AGENTCANVAS_BLOB_STORE",
            )  # fmt: skip
        return Check("workspaces", "ok", f"{root} is writable; each change is kept in the blob store (object)")
    return Check("workspaces", "ok", f"{root} is writable")


def check_version_code(settings: Settings) -> Check:
    """The place of the copies of published versions' workspace files is writable, on a disk, and holds its limit."""
    from agentcanvas.workspace.versions import cache_of

    cache = cache_of(settings)
    if problems := cache.problems():
        status: Status = "error" if any(level == "error" for level, _ in problems) else "warn"
        return Check("code cache", status, "; ".join(text for _, text in problems))
    return Check("code cache", "ok", f"{cache.root} holds up to {settings.version_code_max_mb} MB of copies")


async def check_live_code(settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> Check:
    """Every live version has the workspace commit its runs load: one that does not refuses each run (a workspace
    restored from an older backup than the database, a bucket that lags behind it)."""
    from agentcanvas.db.session import Database
    from agentcanvas.ops.verify import missing_code
    from agentcanvas.storage import blob

    db, store = Database(settings.database_url), None
    try:
        if settings.workspace_storage == "object":
            store = blob.from_settings(settings, transport=transport)
        found = await missing_code(db, settings, store, budget_s=TIMEOUT_S * 4)
    except Exception as exc:  # noqa: BLE001 - an older database, a store that is not set up: said elsewhere too
        return Check("live versions", "warn", f"could not check their workspace code: {_short(exc)}")
    finally:
        if store is not None:
            await store.aclose()
        await db.dispose()
    left = (
        f"; {len(found.unchecked)} project(s) not checked (python -m agentcanvas.ops.verify)" if found.unchecked else ""
    )
    if found.missing:
        named = "; ".join(str(v) for v in found.missing[:5])
        more = f"; and {len(found.missing) - 5} more (python -m agentcanvas.ops.verify)" if found.missing[5:] else ""
        return Check(
            "live versions", "error",
            f"{len(found.missing)} refuse every run, their workspace code is missing: {named}{more}. Publish these "
            f"workflows again, or restore the workspaces with their history{left}",
        )  # fmt: skip
    if found.unchecked:
        return Check("live versions", "warn", f"{found.live} have their workspace code{left}")
    return Check("live versions", "ok", f"{found.live} that keep their own workspace code have it")


async def check_blobs(settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> Check:
    """The blob store takes a probe, gives it back and deletes it (AGENTCANVAS_BLOB_STORE fs or s3)."""
    from agentcanvas.storage import blob

    if settings.blob_store == "db":
        return Check("blobs", "skip", "attached files and exports are kept in the database (AGENTCANVAS_BLOB_STORE)")
    try:
        store = blob.from_settings(settings, transport=transport)
    except ValueError as exc:
        return Check("blobs", "error", str(exc))
    assert store is not None
    probe, key = secrets.token_bytes(16), f"{blob.PROBE}/doctor-{secrets.token_hex(4)}"
    try:
        async with asyncio.timeout(TIMEOUT_S * 2):
            await store.put(key, probe)
            same = await store.get(key) == probe
            await store.delete(key)
    except Exception as exc:  # noqa: BLE001 - refused, unreachable, no credentials: all the answer
        return Check("blobs", "error", f"{store.describe()}: {_short(exc)}")
    finally:
        await store.aclose()
    if not same:
        return Check("blobs", "error", f"{store.describe()} gave back other bytes than it was given")
    return Check("blobs", "ok", f"{store.describe()} takes, gives back and deletes a blob")


async def check_sandbox(settings: Settings, client: httpx.AsyncClient) -> Check:
    mode = settings.script_execution
    if mode != "remote":
        return Check("sandbox", "skip", f"workspace code runs {mode} (AGENTCANVAS_SCRIPT_EXECUTION)")
    if not settings.sandbox_url or not settings.sandbox_token:
        return Check("sandbox", "error", "remote needs AGENTCANVAS_SANDBOX_URL and AGENTCANVAS_SANDBOX_TOKEN")
    base = settings.sandbox_url.rstrip("/")
    try:
        (await client.get(f"{base}/healthz")).raise_for_status()
        # an empty call: the service checks the token before the body, so 401 is a wrong token and 422 a right one
        probe = await client.post(f"{base}/run", json={}, headers={"Authorization": f"Bearer {settings.sandbox_token}"})
    except Exception as exc:  # noqa: BLE001
        return Check("sandbox", "error", f"{base}: {_short(exc)}")
    if probe.status_code == 401:
        return Check("sandbox", "error", f"{base} refuses AGENTCANVAS_SANDBOX_TOKEN: it must be the service's own")
    if probe.status_code != 422:
        return Check("sandbox", "warn", f"{base} answers, but an empty call got {probe.status_code}")
    return Check("sandbox", "ok", f"{base} answers and accepts the token")


async def _tcp(host: str, port: int) -> None:
    _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), TIMEOUT_S)
    writer.close()
    await writer.wait_closed()


async def check_egress(settings: Settings) -> Check:
    if not settings.egress_proxy:
        return Check("egress", "skip", "no AGENTCANVAS_EGRESS_PROXY: sandboxed code has no network")
    host, _, port = settings.egress_proxy.removeprefix("http://").rstrip("/").rpartition(":")
    try:
        await _tcp(host or settings.egress_proxy, int(port or 3128))
    except Exception as exc:  # noqa: BLE001
        return Check("egress", "error", f"{settings.egress_proxy}: {_short(exc)}")
    return Check("egress", "ok", f"{settings.egress_proxy} accepts connections")


async def check_sign_in(settings: Settings, client: httpx.AsyncClient) -> Check:
    if settings.auth_mode == "dev":
        return Check("sign-in", "skip", "dev: every request is the built-in admin")
    if settings.auth_mode == "saml":
        return await check_saml(settings, client)
    if not settings.oidc_issuer:
        return Check("sign-in", "error", f"{settings.auth_mode} needs AGENTCANVAS_OIDC_ISSUER")
    issuer = settings.oidc_issuer.rstrip("/")
    discovery: dict[str, Any] = {}
    problem = ""
    try:
        r = await client.get(f"{issuer}/.well-known/openid-configuration")
        r.raise_for_status()
        discovery = r.json()
    except Exception as exc:  # noqa: BLE001
        problem = f"the issuer's discovery document: {_short(exc)}"
    jwks = settings.oidc_jwks_url or discovery.get("jwks_uri")
    if not jwks:  # the API needs one or the other
        return Check("sign-in", "error", problem or f"{issuer}'s discovery document names no jwks_uri")
    try:
        r = await client.get(jwks)
        r.raise_for_status()
        keys = len(r.json().get("keys", []))
    except Exception as exc:  # noqa: BLE001
        return Check("sign-in", "error", f"signing keys at {jwks}: {_short(exc)}")
    if not keys:
        return Check("sign-in", "error", f"{jwks} lists no signing keys")
    if problem:  # the API reads the keys from AGENTCANVAS_OIDC_JWKS_URL and does not need the document
        return Check("sign-in", "warn", f"{keys} signing key(s) at {jwks}; {problem}")
    return Check("sign-in", "ok", f"{issuer}: discovery and {keys} signing key(s)")


async def check_saml(settings: Settings, client: httpx.AsyncClient) -> Check:
    """SAML: the identity provider's metadata reads, and its signing certificates are within their dates."""
    from datetime import UTC, datetime, timedelta

    from agentcanvas.security import saml

    try:
        if settings.saml_idp_metadata_file:
            data = Path(settings.saml_idp_metadata_file).read_bytes()
        else:
            r = await client.get(settings.saml_idp_metadata_url or "")
            r.raise_for_status()
            data = r.content
        idp = saml.read_metadata(data, saml.metadata_certs(settings))
    except Exception as exc:  # noqa: BLE001
        return Check("sign-in", "error", f"the SAML identity provider's metadata: {_short(exc)}")
    now = datetime.now(UTC)
    valid = [c for c in idp.certs if c.not_valid_before_utc <= now < c.not_valid_after_utc]
    if not valid:
        return Check("sign-in", "error", f"{idp.entity_id}: no signing certificate is within its validity dates")
    ends = max(c.not_valid_after_utc for c in valid)
    detail = f"{idp.entity_id}: {len(idp.certs)} signing certificate(s), valid until {ends:%Y-%m-%d}"
    detail += "; the metadata's own signature verifies" if settings.saml_idp_metadata_cert else ""
    if ends - now < timedelta(days=30):
        return Check("sign-in", "warn", detail + ": renew it at the provider soon")
    return Check("sign-in", "ok", detail)


def _smtp(settings: Settings) -> str:
    host = settings.smtp_host or ""
    kind = smtplib.SMTP_SSL if settings.smtp_security == "tls" else smtplib.SMTP
    with kind(host, settings.smtp_port, timeout=TIMEOUT_S) as server:
        code, _ = server.ehlo()
        tls = settings.smtp_security == "starttls"
        if tls and not server.has_extn("starttls"):
            raise smtplib.SMTPException("the server does not offer STARTTLS (AGENTCANVAS_SMTP_SECURITY)")
    return f"{host}:{settings.smtp_port} answers ({code}, {settings.smtp_security})"


async def check_mail(settings: Settings) -> Check:
    if not settings.smtp_host:
        return Check("e-mail", "skip", "no AGENTCANVAS_SMTP_HOST: e-mail notifications are not offered")
    try:
        detail = await asyncio.to_thread(_smtp, settings)
    except Exception as exc:  # noqa: BLE001
        return Check("e-mail", "error", f"{settings.smtp_host}:{settings.smtp_port}: {_short(exc)}")
    if not settings.smtp_from:
        return Check("e-mail", "warn", f"{detail}, but AGENTCANVAS_SMTP_FROM is not set")
    return Check("e-mail", "ok", detail)


async def _default_models(settings: Settings) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from agentcanvas.db.models import Project
    from agentcanvas.db.session import Database

    db = Database(settings.database_url)
    try:
        async with db.sessionmaker() as s:
            rows = (await s.scalars(select(Project.settings))).all()
    finally:
        await db.dispose()
    seen: dict[tuple[str, str | None], dict[str, Any]] = {}
    for row in rows:
        dm = (row or {}).get("default_model") or {}
        if dm.get("model"):
            seen.setdefault((dm["model"], dm.get("base_url")), dm)
    return list(seen.values())[:MAX_MODELS]


async def check_model(dm: dict[str, Any], environ: Mapping[str, str], client: httpx.AsyncClient) -> Check:
    from agentcanvas.registry import installed_providers

    model = str(dm["model"])
    name = f"model {model}"
    provider = next((p for p in installed_providers() if p.id == model.partition(":")[0]), None)
    if provider is None:
        return Check(name, "error", "no such provider on this server")
    if not provider.installed:
        return Check(name, "error", f"its integration ({provider.package}) is not installed")
    if provider.local or provider.base_url_required:
        base = (dm.get("base_url") or provider.base_url or "").rstrip("/")
        if not base:
            return Check(name, "error", "no base URL")
        url = base + ("/api/tags" if provider.id == "ollama" else "/models")
        try:
            r = await client.get(url)
        except Exception as exc:  # noqa: BLE001
            return Check(name, "error", f"{base} does not answer: {_short(exc)}")
        if r.status_code in (401, 403):
            return Check(name, "ok", f"{base} answers (and asks for its key)")
        if r.status_code >= 400:
            return Check(name, "warn", f"{base} answers {r.status_code} to {url}")
        return Check(name, "ok", f"{base} answers")
    if provider.key_env:
        if environ.get(provider.key_env):
            return Check(name, "ok", f"{provider.key_env} is in the server's environment (not sent anywhere)")
        hint = "each project needs it as a secret (Settings > Secrets); not checked here"
        return Check(name, "warn", f"{provider.key_env} is not in the server's environment: {hint}")
    return Check(name, "skip", f"{provider.label}: credentials come from the cloud account, not checked here")


# --security: the hardening checklist (docs/trust/hardening.md) as far as the server's settings show it. Each check
# reads settings only (no network); "warn" names the setting that would close the gap. What a server refuses to start
# with is the settings check's "error", not repeated here.


def _web_url(settings: Settings) -> str:
    return (settings.public_url or next(iter(settings.cors_origins), "")).rstrip("/")


def sec_environment(settings: Settings, environ: Mapping[str, str]) -> Check:
    if settings.env in ("staging", "prod"):
        return Check("environment", "ok", f"AGENTCANVAS_ENV={settings.env}: development defaults are refused")
    return Check("environment", "warn", f"AGENTCANVAS_ENV={settings.env} lets development defaults through: set prod")


def sec_identity(settings: Settings, environ: Mapping[str, str]) -> Check:
    if settings.auth_mode == "dev":
        return Check("identity", "warn", "AGENTCANVAS_AUTH_MODE=dev makes every request the built-in admin")
    return Check("identity", "ok", f"people sign in through an identity provider ({settings.auth_mode})")


def sec_multi_factor(settings: Settings, environ: Mapping[str, str]) -> Check:
    from agentcanvas.services import mfa

    if settings.auth_mode == "dev":
        return Check("multi-factor", "skip", "no identity provider (AGENTCANVAS_AUTH_MODE=dev)")
    if weak := mfa.one_factor(settings):
        return Check(
            "multi-factor", "warn",
            f"AGENTCANVAS_OIDC_REQUIRED_ACR or _AMR lists {', '.join(weak)}: a password alone meets the requirement",
        )  # fmt: skip
    if settings.oidc_required_acr or settings.oidc_required_amr:
        return Check("multi-factor", "ok", "every sign-in must show AGENTCANVAS_OIDC_REQUIRED_ACR or _AMR")
    if settings.identity_provider_mfa:
        return Check(
            "multi-factor", "ok",
            "the operator states that the identity provider asks for a second factor at every sign-in "
            "(AGENTCANVAS_IDENTITY_PROVIDER_MFA=true): not checked here, keep the provider's policy as evidence",
        )  # fmt: skip
    return Check(
        "multi-factor", "warn",
        "no server-wide requirement (AGENTCANVAS_OIDC_REQUIRED_ACR or _AMR, or AGENTCANVAS_IDENTITY_PROVIDER_MFA "
        "for a provider that enforces it without saying so); an organisation may still require a second factor of its "
        "members",
    )  # fmt: skip


def sec_sessions(settings: Settings, environ: Mapping[str, str]) -> Check:
    if settings.auth_mode == "dev":
        return Check("sessions", "skip", "no identity provider (AGENTCANVAS_AUTH_MODE=dev)")
    if settings.session_mode != "cookie":
        return Check(
            "sessions", "warn",
            "the browser holds the identity provider's tokens: AGENTCANVAS_SESSION_MODE=cookie keeps them on the "
            "server, with idle and absolute timeouts",
        )  # fmt: skip
    idle, most = settings.session_idle_minutes, settings.session_max_hours
    if not idle or not most:
        endless = "AGENTCANVAS_SESSION_IDLE_MINUTES" if not idle else "AGENTCANVAS_SESSION_MAX_HOURS"
        return Check("sessions", "warn", f"server-side sessions, but {endless}=0: they never end on that count")
    return Check("sessions", "ok", f"server-side sessions end after {idle} idle minutes and {most} hours at most")


def sec_master_key(settings: Settings, environ: Mapping[str, str]) -> Check:
    kind = settings.kms_key.partition(":")[0]
    if not settings.kms_key:
        return Check(
            "master key", "warn",
            "the master key is derived from AGENTCANVAS_SECRET_KEY: set AGENTCANVAS_KMS_KEY (a KMS, an HSM or a file)",
        )  # fmt: skip
    where = {"file": "a key file", "aws": "AWS KMS", "gcp": "Google Cloud KMS", "azure": "Azure Key Vault",
             "vault": "Vault Transit"}.get(kind, kind)  # fmt: skip
    return Check("master key", "ok", f"organisations' data keys are wrapped by {where} (AGENTCANVAS_KMS_KEY)")


def sec_checkpoints(settings: Settings, environ: Mapping[str, str]) -> Check:
    if len(environ.get("LANGGRAPH_AES_KEY", "")) in (16, 24, 32):
        return Check("checkpoints", "ok", "conversation checkpoints are encrypted (LANGGRAPH_AES_KEY)")
    return Check("checkpoints", "warn", "conversation checkpoints are stored plain: set LANGGRAPH_AES_KEY (32 chars)")


def sec_run_content(settings: Settings, environ: Mapping[str, str]) -> Check:
    if settings.encrypt_run_content:
        return Check("run content", "ok", "run content is encrypted with each organisation's data key")
    return Check(
        "run content", "warn",
        "runs' inputs, answers and events are plain in the database unless an organisation switches encryption on: "
        "AGENTCANVAS_ENCRYPT_RUN_CONTENT",
    )  # fmt: skip


def sec_workspace_code(settings: Settings, environ: Mapping[str, str]) -> Check:
    mode = settings.script_execution
    if mode in ("remote", "docker", "langsmith"):
        return Check("workspace code", "ok", f"workspace code runs in a sandbox ({mode})")
    return Check(
        "workspace code", "warn",
        f"workspace code runs as the API's own user ({mode}): AGENTCANVAS_SCRIPT_EXECUTION=remote",
    )  # fmt: skip


def sec_sandbox_network(settings: Settings, environ: Mapping[str, str]) -> Check:
    if settings.script_execution not in ("remote", "docker"):
        return Check("sandbox network", "skip", f"no sandbox container ({settings.script_execution})")
    if settings.egress_allow_private:
        return Check(
            "sandbox network", "warn",
            "AGENTCANVAS_EGRESS_ALLOW_PRIVATE lets sandboxed code reach private addresses (the database's network too)",
        )  # fmt: skip
    return Check("sandbox network", "ok", "sandboxed code reaches only listed public hosts, through the egress proxy")


def sec_row_level_security(settings: Settings, environ: Mapping[str, str]) -> Check:
    if settings.database_url.startswith("sqlite"):
        return Check("row-level security", "warn", "SQLite has no row-level security: use Postgres (DATABASE_URL)")
    return Check(
        "row-level security", "ok",
        "Postgres: every tenant table has a policy (the database check says whether the API's role skips them)",
    )  # fmt: skip


def sec_audit_forwarding(settings: Settings, environ: Mapping[str, str]) -> Check:
    from agentcanvas.services import audit_sink

    named = audit_sink.configured(settings)
    if not named:
        return Check(
            "audit forwarding", "warn",
            "the audit log is only in the database: forward security events to a SIEM "
            "(AGENTCANVAS_AUDIT_SYSLOG_ADDRESS, _SENTINEL_ENDPOINT, _DATADOG_API_KEY, _S3_BUCKET, "
            "_SPLUNK_HEC_URL or _SINK_URL)",
        )  # fmt: skip
    return Check("audit forwarding", "ok", "security events are forwarded to " + ", ".join(named))


def sec_audit_checkpoints(settings: Settings, environ: Mapping[str, str]) -> Check:
    if not settings.audit_checkpoint_s3_bucket:
        return Check(
            "audit checkpoints", "warn",
            "no signed checkpoints outside the database: AGENTCANVAS_AUDIT_CHECKPOINT_S3_BUCKET (under Object Lock)",
        )  # fmt: skip
    signed = "HMAC and Ed25519" if settings.audit_checkpoint_ed25519_key else "HMAC"
    return Check("audit checkpoints", "ok", f"each chain head is signed ({signed}) into an Object Lock bucket")


def sec_audit_reads(settings: Settings, environ: Mapping[str, str]) -> Check:
    if settings.audit_reads == "off":
        return Check(
            "audit reads", "warn",
            "reads are not in the audit log unless an organisation asks: AGENTCANVAS_AUDIT_READS=sensitive",
        )  # fmt: skip
    return Check("audit reads", "ok", f"the audit log records {settings.audit_reads} reads")


def sec_audit_retention(settings: Settings, environ: Mapping[str, str]) -> Check:
    days = settings.audit_retention_days
    if days and days < 365:
        return Check("audit retention", "warn", f"audit entries go after {days} days: AGENTCANVAS_AUDIT_RETENTION_DAYS")
    return Check("audit retention", "ok", f"audit entries are kept {f'{days} days' if days else 'forever'}")


def sec_four_eyes(settings: Settings, environ: Mapping[str, str]) -> Check:
    if settings.approve_own_runs:
        return Check(
            "four eyes", "warn",
            "people may approve what their own runs ask (an organisation may forbid it): AGENTCANVAS_APPROVE_OWN_RUNS",
        )  # fmt: skip
    return Check("four eyes", "ok", "nobody approves what a run they started asks")


def sec_approval_links(settings: Settings, environ: Mapping[str, str]) -> Check:
    if settings.approval_links == "decide":
        return Check(
            "approval links", "warn",
            "where an organisation adds approval links to messages, one in an e-mail decides without a sign-in, for "
            "whoever holds the message: AGENTCANVAS_APPROVAL_LINKS=open",
        )  # fmt: skip
    what = "messages carry none" if settings.approval_links == "off" else "they only open the Inbox"
    return Check("approval links", "ok", f"no approval link decides without a sign-in ({what})")


def sec_token_lifetime(settings: Settings, environ: Mapping[str, str]) -> Check:
    if not settings.max_token_days:
        return Check("token lifetime", "warn", "API tokens may never expire: AGENTCANVAS_MAX_TOKEN_DAYS")
    return Check("token lifetime", "ok", f"API tokens live at most {settings.max_token_days} days")


def sec_rotation_reminders(settings: Settings, environ: Mapping[str, str]) -> Check:
    if not settings.rotation_reminder_days:
        return Check(
            "rotation reminders", "warn", "no reminder to rotate secrets and keys: AGENTCANVAS_ROTATION_REMINDER_DAYS"
        )
    return Check(
        "rotation reminders", "ok", f"secrets, tokens and keys are due after {settings.rotation_reminder_days} days"
    )


def sec_https(settings: Settings, environ: Mapping[str, str]) -> Check:
    web = _web_url(settings)
    if web.startswith("https://"):
        return Check("https", "ok", f"people reach {web}")
    return Check("https", "warn", f"people reach {web or 'the web app'} without TLS: AGENTCANVAS_PUBLIC_URL on https")


def sec_network_lists(settings: Settings, environ: Mapping[str, str]) -> Check:
    if settings.ignore_org_networks:
        return Check(
            "network allow-lists", "warn",
            "AGENTCANVAS_IGNORE_ORG_NETWORKS ignores every organisation's IP allow-list: switch it off again",
        )  # fmt: skip
    return Check("network allow-lists", "ok", "organisations' IP allow-lists apply")


def sec_local_connectors(settings: Settings, environ: Mapping[str, str]) -> Check:
    if not settings.allow_local_mcp:
        return Check("local connectors", "ok", "no app connector starts a process (AGENTCANVAS_ALLOW_LOCAL_MCP)")
    if settings.sandbox_mcp:
        return Check("local connectors", "ok", "local app connectors run in the sandbox")
    return Check(
        "local connectors", "warn",
        "local app connectors start processes on the API server: AGENTCANVAS_SANDBOX_MCP runs them in the sandbox",
    )  # fmt: skip


def sec_connector_addresses(settings: Settings, environ: Mapping[str, str]) -> Check:
    from agentcanvas.connectors import public_only

    if not settings.connectors_enabled:
        return Check("connector addresses", "skip", "business connectors are off (AGENTCANVAS_CONNECTORS_ENABLED)")
    if public_only(settings):
        return Check("connector addresses", "ok", "business connectors reach public addresses only")
    return Check(
        "connector addresses", "warn",
        "an organisation's admin can make a connector to an address on this server's private network: "
        "AGENTCANVAS_CONNECTOR_ALLOW_PRIVATE=false",
    )  # fmt: skip


def sec_spending_caps(settings: Settings, environ: Mapping[str, str]) -> Check:
    if settings.max_cost_usd_day or settings.max_cost_usd_month:
        return Check("spending caps", "ok", "every organisation has a server-wide spending cap")
    return Check(
        "spending caps", "warn",
        "no server-wide cap on model spending (organisations may set their own): "
        "AGENTCANVAS_MAX_COST_USD_DAY or _MONTH",
    )  # fmt: skip


SECURITY_CHECKS = (
    sec_environment, sec_identity, sec_multi_factor, sec_sessions, sec_master_key, sec_checkpoints, sec_run_content,
    sec_workspace_code, sec_sandbox_network, sec_row_level_security, sec_audit_forwarding, sec_audit_checkpoints,
    sec_audit_reads, sec_audit_retention, sec_four_eyes, sec_approval_links, sec_token_lifetime,
    sec_rotation_reminders, sec_https, sec_network_lists, sec_local_connectors, sec_connector_addresses,
    sec_spending_caps,
)  # fmt: skip


def security_checks(settings: Settings, environ: Mapping[str, str]) -> list[Check]:
    return [check(settings, environ) for check in SECURITY_CHECKS]


async def run_security_checks(settings: Settings, environ: Mapping[str, str]) -> list[Check]:
    """`--security`: the settings check, the database (its role must not skip row-level security), then the
    hardening checklist."""
    return [*check_settings(settings, environ), await check_database(settings), *security_checks(settings, environ)]


async def run_checks(
    settings: Settings, environ: Mapping[str, str], transport: httpx.AsyncBaseTransport | None = None
) -> list[Check]:
    checks = [*check_settings(settings, environ), database := await check_database(settings)]
    checks.append(check_workspaces(settings))
    checks.append(check_version_code(settings))
    checks.append(await check_blobs(settings, transport))
    async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False, transport=transport) as client:
        services = [check_sandbox(settings, client), check_egress(settings), check_sign_in(settings, client),
                    check_mail(settings)]  # fmt: skip
        checks += await asyncio.gather(*services)
        if database.status == "error" or " is at none" in database.detail:  # no projects to read yet
            checks.append(Check("models", "skip", "the database has no tables yet"))
            return checks
        checks.append(await check_live_code(settings, transport))
        try:
            models = await _default_models(settings)
        except Exception as exc:  # noqa: BLE001 - an older database: say so, the rest still holds
            return [*checks, Check("models", "warn", f"could not read the projects' default models: {_short(exc)}")]
        if not models:
            return [*checks, Check("models", "skip", "no project has a default model yet (the first-run screen)")]
        checks += await asyncio.gather(*(check_model(dm, environ, client) for dm in models))
    return checks


def table(checks: list[Check]) -> str:
    width = max(len(c.name) for c in checks)
    marks = {"ok": "ok   ", "warn": "WARN ", "error": "ERROR", "skip": "-    "}
    return "\n".join(f"{c.name.ljust(width)}  {marks[c.status]}  {c.detail}" for c in checks)


def main(argv: list[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m agentcanvas.doctor", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--json", action="store_true", help="one JSON object per check, one per line")
    parser.add_argument(
        "--security", action="store_true", help="the hardening checklist: security posture from the settings"
    )
    args = parser.parse_args(argv)
    environ = os.environ if environ is None else environ
    try:
        settings = Settings()
    except Exception as exc:  # noqa: BLE001 - a value of the wrong type: the API would not start either
        checks = [Check("settings", "error", " ".join(str(exc).split())[:500])]
    else:
        checks = asyncio.run((run_security_checks if args.security else run_checks)(settings, environ))
    if args.json:
        print("\n".join(json.dumps(asdict(c)) for c in checks))
    else:
        print(table(checks))
        failed = sum(c.status == "error" for c in checks)
        print(f"\n{failed} check(s) failed" if failed else "\nno check failed")
    return 1 if any(c.status == "error" for c in checks) else 0


if __name__ == "__main__":
    sys.exit(main())
