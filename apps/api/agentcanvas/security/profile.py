"""AGENTCANVAS_PROFILE=enterprise: one value that makes the server refuse to start unless its security settings are
strict (docs/user-guide/security.md, "The enterprise profile").

The settings are checked when the API is created (`check`, called by `create_app`, which every server runs, whatever
its AGENTCANVAS_ROLE: a worker is the same application), and the database's role and policies before it serves or
writes anything (`check_database`). Every problem is listed at once, with the setting, what it is and what it must be;
never a value that could be a secret or an address. `python -m agentcanvas.doctor` says the same before a deploy.

A setting the operator left alone, whose strict value needs nothing from outside, takes that value (`STRICT_DEFAULTS`,
applied by `Settings` itself so that every process agrees). One the operator set is never changed: a weaker value is
refused.

Outside the profile nothing here has any effect.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from agentcanvas.settings import Settings

ENTERPRISE = "enterprise"
# the longest a server in the profile may be set to keep conversations (their runs, events, checkpoints). Those of a
# system marked high risk stay 183 days all the same: the AI Act's floor (services/incidents.py `HIGH_RISK_DAYS`)
MAX_RETENTION_DAYS = 180
MAX_SESSION_HOURS = 168  # the longest a sign-in lasts in the profile: a week
PRODUCTION = ("staging", "prod")  # what security/auth.py treats as production: both refuse the same defaults
SANDBOXES = ("remote", "docker", "langsmith")
SIGN_IN = {"auth_mode", "session_mode", "oidc_issuer", "oidc_client_secret", "saml", "matura_client_secret"}

# what a setting nobody set is in the profile. Only settings whose strict value works without anything from outside;
# the others (a key, an address, a sandbox) are refused when they are missing
STRICT_DEFAULTS: dict[str, Any] = {
    "env": "prod",
    "session_mode": "cookie",
    "audit_reads": "sensitive",
    "encrypt_run_content": True,
    "connector_allow_private": False,
    "approval_links": "open",
    "auto_migrate": False,  # the server's role owns no table, so it could not migrate them
}


@dataclass(frozen=True)
class Problem:
    """A setting that keeps the server from starting, and the sentence that says so."""

    setting: str
    text: str


def enforced(settings: Settings) -> bool:
    return settings.profile == ENTERPRISE


def env_name(setting: str) -> str:
    return "DATABASE_URL" if setting == "database_url" else f"AGENTCANVAS_{setting.upper()}"


def _set(value: object) -> str:
    return "set" if value else "not set"


def _postgres(url: str) -> bool:
    return url.startswith(("postgresql:", "postgresql+", "postgres:"))


def _https(url: str | None) -> bool:
    parts = urlsplit((url or "").strip())
    return parts.scheme == "https" and bool(parts.hostname)


def requirements(s: Settings) -> list[Problem]:
    """What the profile asks of the settings beyond what every production server is refused for."""
    from agentcanvas.services import audit_sink, mfa  # they import the settings, which import this module

    out: list[Problem] = []

    def need(ok: bool, setting: str, now: object, must: str) -> None:
        if not ok:
            shown = str(now).lower() if isinstance(now, bool) else now
            out.append(Problem(setting, f"{env_name(setting)} is {shown}: it must be {must}"))

    need(s.env in PRODUCTION, "env", s.env, "prod (or staging)")
    need(s.auth_mode in ("oidc", "saml"), "auth_mode", s.auth_mode,
         "oidc or saml (the sign-ins that can keep the browser's session in an HttpOnly cookie)")  # fmt: skip
    need(s.session_mode == "cookie", "session_mode", s.session_mode, "cookie (no token in the browser)")
    asked = mfa.one_factor(s)
    need(mfa.enforced(s), "oidc_required_amr", f"{', '.join(asked)} (a password alone)" if asked else "not set",
         "what your provider says of a second factor, such as [\"mfa\"] (or AGENTCANVAS_OIDC_REQUIRED_ACR); for a "
         "provider that enforces one without saying so, state it with AGENTCANVAS_IDENTITY_PROVIDER_MFA")  # fmt: skip
    need(1 <= s.session_max_hours <= MAX_SESSION_HOURS, "session_max_hours", s.session_max_hours,
         f"1 to {MAX_SESSION_HOURS} hours (a sign-in has to end)")  # fmt: skip
    need(s.workload_tokens_once, "workload_tokens_once", s.workload_tokens_once,
         "true (a workload's identity token is traded once)")  # fmt: skip
    need(s.approval_links != "decide", "approval_links", s.approval_links,
         "open or off (a link in an e-mail decides for whoever holds the message, without a sign-in)")  # fmt: skip
    need(s.audit_reads != "off", "audit_reads", s.audit_reads, "sensitive or all")
    need(bool(audit_sink.configured(s)), "audit_syslog_address", "not set, nor another audit destination",
         "set, or one of AGENTCANVAS_AUDIT_SENTINEL_ENDPOINT, _DATADOG_API_KEY, _S3_BUCKET, _SPLUNK_HEC_URL and "
         "_SINK_URL (an audit log only in the database goes with the database)")  # fmt: skip
    need(s.encrypt_run_content, "encrypt_run_content", s.encrypt_run_content, "true")
    need(bool(s.kms_key), "kms_key", _set(s.kms_key),
         "a master key of its own (aws:, gcp:, azure:, vault: or file:), not derived from the secret key")  # fmt: skip

    limit = f"1 to {MAX_RETENTION_DAYS}"
    need(1 <= s.retention_days <= MAX_RETENTION_DAYS, "retention_days", s.retention_days, f"{limit} days")
    # a conversation that waits for a decision is not deleted, so a decision has to expire too
    need(1 <= s.approval_expiry_days <= MAX_RETENTION_DAYS, "approval_expiry_days", s.approval_expiry_days,
         f"{limit} days (a conversation waiting for a decision is kept until the decision expires)")  # fmt: skip
    runs = s.retention_days if 1 <= s.retention_days <= MAX_RETENTION_DAYS else MAX_RETENTION_DAYS
    need(s.audit_retention_days == 0 or s.audit_retention_days >= runs, "audit_retention_days",
         s.audit_retention_days, f"at least {runs} days, as long as runs are kept (or 0, for ever)")  # fmt: skip

    need(_postgres(s.database_url), "database_url", "not a Postgres address",
         "postgresql://… (SQLite has no row-level security)")  # fmt: skip
    need(not s.database_read_url or _postgres(s.database_read_url), "database_read_url", "not a Postgres address",
         "postgresql://…, or unset")  # fmt: skip
    need(not s.persistence_url or _postgres(s.persistence_url), "persistence_url", "not a Postgres address",
         "postgresql://…, or unset (the database of DATABASE_URL)")  # fmt: skip
    need(not s.auto_migrate, "auto_migrate", s.auto_migrate,
         "false: the owner migrates (python -m agentcanvas.db.migrate), the server's role owns no table")  # fmt: skip

    need(s.script_execution in SANDBOXES, "script_execution", s.script_execution,
         "remote (the sandbox service), docker or langsmith")  # fmt: skip
    need(not s.allow_unisolated_scripts, "allow_unisolated_scripts", s.allow_unisolated_scripts, "false")
    need(s.sandbox_mcp or not s.allow_local_mcp, "sandbox_mcp", s.sandbox_mcp,
         "true while AGENTCANVAS_ALLOW_LOCAL_MCP is on (else local app connectors start on the server)")  # fmt: skip
    for name in ("egress_allow_private", "connector_allow_private", "notify_allow_private"):
        need(not getattr(s, name), name, getattr(s, name), "false (outbound requests reach public addresses only)")
    need(_https(s.public_url), "public_url", "not an https address" if s.public_url else "not set",
         "the https:// address people use")  # fmt: skip
    return out


def problems(settings: Settings) -> list[Problem]:
    """Everything that keeps a server in the profile from starting, as far as its settings show: the requirements
    above, and what any production server refuses (security/auth.py). [] outside the profile."""
    from agentcanvas.security.auth import auth_problems

    if not enforced(settings):
        return []
    found = requirements(settings)
    named = {p.setting for p in found}
    if "auth_mode" in named:
        named |= SIGN_IN  # which provider settings are missing depends on the mode still to be chosen
    # ask the production checks as if the settings above were put right: the operator hears of what comes next now,
    # not at the next start
    fixed: dict[str, Any] = {"env": settings.env if settings.env in PRODUCTION else "prod"}
    if "auth_mode" not in named:
        fixed["session_mode"] = "cookie"
    return found + [p for p in auth_problems(settings.model_copy(update=fixed)) if p.setting not in named]


def _refuse(found: list[str]) -> None:
    if found:
        raise RuntimeError(
            f"AGENTCANVAS_PROFILE=enterprise refuses to start, {len(found)} problem(s):\n"
            + "\n".join(f"- {text}" for text in found)
        )


def check(settings: Settings) -> None:
    """Refuse to start (RuntimeError) while a setting is missing or weaker than the profile asks."""
    _refuse([p.text for p in problems(settings)])


async def database_problems(engine: Any) -> list[str]:
    """What the settings cannot show: that the server's database role is held by row-level security."""
    from agentcanvas.db import rls

    use = "connect the server as the role python -m agentcanvas.db.app_role makes, and keep the owner for migrations"
    if await rls.bypasses_policies(engine):  # it may do anything, so what it owns says nothing more
        return [f"the database role of DATABASE_URL skips row-level security (a superuser, or BYPASSRLS): {use}"]
    out = []
    if owned := await rls.owned_tables(engine):
        out.append(
            f"the database role of DATABASE_URL owns {_some(owned)} (itself, or through a role it is a member of), so "
            f"it could switch row-level security off: {use}"
        )
    if bare := await rls.unprotected_tables(engine):
        out.append(f"row-level security is off on {_some(bare)}: run python -m agentcanvas.db.migrate as the owner")
    return out


def _some(tables: list[str]) -> str:
    more = f" and {len(tables) - 3} more tables" if len(tables) > 3 else ""
    return ", ".join(tables[:3]) + more


async def check_database(settings: Settings, engine: Any) -> None:
    if enforced(settings):
        _refuse(await database_problems(engine))


def conversation_days(settings: Settings, own: int | None, default: int | None = None) -> int:
    """The days an organisation's conversations are kept (0 = for ever): its own number, else the server's. In the
    profile the server's is the most, once the operator confirmed it (`retention_shorten_confirmed`): until then a
    longer number chosen before the profile was goes on, because what is deleted does not come back. A high-risk
    system's are kept 183 days whatever this says (services/retention.py)."""
    server = settings.retention_days if default is None else default
    if own is None:
        return server
    if enforced(settings) and settings.retention_shorten_confirmed:
        return min(own or server, server)
    return own


def too_long(settings: Settings, own: int | None) -> bool:
    """Whether the profile lets no organisation choose this number of days (0 = for ever)."""
    return enforced(settings) and own is not None and (own == 0 or own > settings.retention_days)


async def longer_retentions(settings: Settings, db: Any) -> list[str]:
    """The organisations whose own retention, set before the profile was, is longer than it allows. [] outside the
    profile. What happens to them: `longer_text`."""
    from sqlalchemy import select

    from agentcanvas.db.models import Organization

    if not enforced(settings):
        return []
    async with db.sessionmaker() as s:
        rows = (await s.execute(select(Organization.id, Organization.retention_days).order_by(Organization.id))).all()
    return [org_id for org_id, own in rows if too_long(settings, own)]


def longer_text(settings: Settings, orgs: list[str]) -> str:
    """What the operator is told of the organisations of `longer_retentions`: what happens, and what to set."""
    named = ", ".join(orgs[:5]) + (f" and {len(orgs) - 5} more" if len(orgs) > 5 else "")
    who = f"{len(orgs)} organisation(s) chose to keep conversations longer than the profile allows ({named})"
    if settings.retention_shorten_confirmed:
        return (
            f"{who}: what is older than {settings.retention_days} days is deleted, unless a legal hold or a high-risk "
            "system's 183 days keep it (AGENTCANVAS_RETENTION_SHORTEN_CONFIRMED is true)"
        )
    return (
        f"{who}: nothing of theirs is shortened yet. Export what they need, then set "
        f"AGENTCANVAS_RETENTION_SHORTEN_CONFIRMED=true: their conversations older than {settings.retention_days} days "
        "are then deleted for good. Or let them choose fewer days themselves"
    )


def describe(settings: Settings) -> str:
    """For Settings > Server: which profile, and whether it holds; no values."""
    if not enforced(settings):
        return "none (each setting is the operator's choice)"
    if found := problems(settings):
        return f"enterprise: {len(found)} requirement(s) not met"
    return "enterprise: enforced, every requirement met"
