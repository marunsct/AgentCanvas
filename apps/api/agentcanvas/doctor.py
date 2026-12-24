"""Preflight for a server: can it start, and can it reach what its settings name?

    python -m agentcanvas.doctor              # in the image: docker compose exec api python -m agentcanvas.doctor
    python -m agentcanvas.doctor --json       # the same, one JSON object per check

Reads the same settings the API reads (environment variables, `.env`) and checks, each within a few seconds: the
settings themselves (refused combinations, misspelt AGENTCANVAS_* names, SMTP without a sender), the database
(reachable, migrated), the workspaces folder (writable), the blob store (a probe written, read back and deleted), the
sandbox service and its token, the egress proxy, the identity provider's discovery document and signing keys (oidc
and matura sign-in), the mail server, and the default model of every project (a local server answers; a hosted
provider's key is in the server's environment). It changes nothing (but for the blob store's probe, deleted at once)
and sends no credentials except the sandbox token, to the sandbox service it belongs to, and the blob store's
signature, to the blob store.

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
    from agentcanvas.security.auth import check_auth_settings

    out = []
    try:
        check_auth_settings(settings)
    except RuntimeError as exc:
        out.append(Check("settings", "error", str(exc)))
    out += [Check("settings", "warn", hint) for _, hint in setting_warnings(settings, environ)]
    if settings.env in ("staging", "prod") and settings.script_execution in ("inprocess", "subprocess"):
        out.append(Check("settings", "warn", "workspace code runs as the API's user: AGENTCANVAS_SCRIPT_EXECUTION"))
    if not out:
        names = sum(1 for n in environ if n.upper().startswith("AGENTCANVAS_"))
        detail = f"env {settings.env}, sign-in {settings.auth_mode}, {names} AGENTCANVAS_* variables, all known"
        out.append(Check("settings", "ok", detail))
    return out


async def check_database(settings: Settings) -> Check:
    from sqlalchemy import text
    from sqlalchemy.engine import make_url

    from agentcanvas.db.rls import bypasses_policies
    from agentcanvas.db.session import Database, _newer_than_code

    where = make_url(settings.database_url).render_as_string(hide_password=True)
    db = Database(settings.database_url)
    try:
        async with asyncio.timeout(TIMEOUT_S * 2):
            async with db.engine.connect() as conn:  # revisions() reads a refused connection as "never migrated"
                await conn.execute(text("SELECT 1"))
            current, heads = await db.revisions()
            bypasses = await bypasses_policies(db.engine)
    except Exception as exc:  # noqa: BLE001 - not reachable, wrong password, no such database: all the answer
        return Check("database", "error", f"{where}: {_short(exc)}")
    finally:
        await db.dispose()
    at, need = ", ".join(sorted(current)) or "none", ", ".join(sorted(heads))
    if bypasses:  # in every sign-in mode: row-level security keeps organisations apart (db/rls.py)
        return Check(
            "database", "warn",
            f"{where} is migrated to {at}, but its role is a superuser or has BYPASSRLS, so row-level security does "
            "not keep organisations apart: connect the API as an ordinary role (python -m agentcanvas.db.app_role)",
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
        idp = saml.read_metadata(data)
    except Exception as exc:  # noqa: BLE001
        return Check("sign-in", "error", f"the SAML identity provider's metadata: {_short(exc)}")
    now = datetime.now(UTC)
    valid = [c for c in idp.certs if c.not_valid_before_utc <= now < c.not_valid_after_utc]
    if not valid:
        return Check("sign-in", "error", f"{idp.entity_id}: no signing certificate is within its validity dates")
    ends = max(c.not_valid_after_utc for c in valid)
    detail = f"{idp.entity_id}: {len(idp.certs)} signing certificate(s), valid until {ends:%Y-%m-%d}"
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


async def run_checks(
    settings: Settings, environ: Mapping[str, str], transport: httpx.AsyncBaseTransport | None = None
) -> list[Check]:
    checks = [*check_settings(settings, environ), database := await check_database(settings)]
    checks.append(check_workspaces(settings))
    checks.append(await check_blobs(settings, transport))
    async with httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False, transport=transport) as client:
        services = [check_sandbox(settings, client), check_egress(settings), check_sign_in(settings, client),
                    check_mail(settings)]  # fmt: skip
        checks += await asyncio.gather(*services)
        if database.status == "error" or " is at none" in database.detail:  # no projects to read yet
            checks.append(Check("models", "skip", "the database has no tables yet"))
            return checks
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
    args = parser.parse_args(argv)
    environ = os.environ if environ is None else environ
    try:
        settings = Settings()
    except Exception as exc:  # noqa: BLE001 - a value of the wrong type: the API would not start either
        checks = [Check("settings", "error", " ".join(str(exc).split())[:500])]
    else:
        checks = asyncio.run(run_checks(settings, environ))
    if args.json:
        print("\n".join(json.dumps(asdict(c)) for c in checks))
    else:
        print(table(checks))
        failed = sum(c.status == "error" for c in checks)
        print(f"\n{failed} check(s) failed" if failed else "\nno check failed")
    return 1 if any(c.status == "error" for c in checks) else 0


if __name__ == "__main__":
    sys.exit(main())
