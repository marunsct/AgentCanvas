"""Server settings an organisation's admin may override (Settings > Organisation): local MCP servers, the rate limits
and two retentions. The server's environment variable stays the default, and where security or the operator's
capacity is at stake it is also the ceiling, applied every time a value is read (so an operator who tightens the
server later tightens every organisation too):

- `allow_local_mcp`: an organisation may switch local (stdio) MCP servers off, never on when the server forbids them;
- `approve_own_runs`: likewise, an organisation may forbid approving a run you started, never allow it when the
  server forbids it;
- `public_run_summaries`: likewise, an organisation may forbid run summary links that open without a sign-in;
- the four rate limits, the concurrent-run limit, the longest a run may take, the longest API token lifetime, the
  two spending caps and the two web session timeouts: an organisation may lower them, never raise them above the
  server's (when the server's is 0, unlimited, any limit is lower);
- `cost_warn_percent`: where a spending cap's alert is raised, any share the organisation likes;
- `default_locale`: the language its members see until they choose one, its public pages and its notifications
  (en, de, or auto: the reader's browser language), any of them;
- `rotation_reminder_days`: when secrets, API tokens and deployment keys are due for rotation, any number of days
  (0: no reminders);
- `audit_retention_days`: an organisation may keep its audit log longer than the server does (0, forever, included),
  never shorter: the log is how the operator and the organisation answer for changes;
- `memory_retention_days`: any number of days (0, forever, included): deleting sooner is the privacy-friendly way;
- `mcp_registry`: who may browse the MCP registry (off < approved < open): an organisation may narrow it, never widen
  it past the server's;
- `audit_reads`: which reads the audit log records (off < sensitive < all, SEC-6a): an organisation may record more
  than the server does, never less;
- `draft_triggers`: whether a trigger may run a draft (unless_rules < no_new < never, services/draft_triggers.py): an
  organisation may be stricter than the server, never looser;
- `approval_links`: what the Approve and Deny links in approval messages do (decide < open < off,
  services/approval_links.py): likewise stricter, never looser;
- `encrypt_run_content`: run content encrypted with the organisation's data key (SEC-8, security/run_content.py): an
  organisation may switch it on, never off when the server has it on;
- `complete_high_risk_records`: releases of high-risk systems with an incomplete AI-system record are refused
  (services/releases.py `record_check`): likewise.

Conversation retention (`Organization.retention_days`) was already an organisation setting and has no ceiling, except
in the enterprise profile, where the server's is the most (`security/profile.py`, `too_long`); a longer one chosen
before the profile was goes on until the operator confirms (`conversation_days`).

The service's operator may also set a ceiling of its own for one organisation (OPS-7a, `PUT
/v1/operator/orgs/{org_id}/quotas`, kept under `settings["operator"]`, which the organisation's own saves keep but
never change): any of the ceilings above, below the server's. The lower of the two applies, to the server's default
too, so an operator's ceiling limits an organisation that set nothing itself.
"""

from __future__ import annotations

import re
import time
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Organization, Project
from agentcanvas.errors import InvalidInput
from agentcanvas.settings import Settings

RATE_LIMITS = (
    "rate_limit_per_deployment",
    "rate_limit_per_webhook",
    "rate_limit_per_project",
    "rate_limit_per_share_client",
)
# the organisation's may be lower than the server's, not higher
SPENDING_CAPS = ("max_cost_usd_day", "max_cost_usd_month")
# how long a web sign-in lasts (session_mode cookie): an organisation may end its members' sessions sooner
SESSION_TIMEOUTS = ("session_idle_minutes", "session_max_hours")
CEILINGS = (
    *RATE_LIMITS, "max_concurrent_runs", "max_run_seconds", "max_token_days", *SPENDING_CAPS, "max_actions_per_run",
    *SESSION_TIMEOUTS,
)  # fmt: skip
RETENTIONS = ("audit_retention_days", "memory_retention_days")
SWITCHES = (
    "allow_local_mcp",
    "approve_own_runs",
    "public_run_summaries",
)  # the organisation may switch them off, never on
CHOICES = ("cost_warn_percent", "rotation_reminder_days", "default_locale")  # any value: the server's is the default
NARROWED = ("action_email_domains",)  # lists: the organisation may keep some of the server's, never add
# choices in order, from the narrowest: the organisation may pick one up to the server's, never past it
LEVELS: dict[str, tuple[str, ...]] = {"mcp_registry": ("off", "approved", "open")}
# choices in order, from the least: the organisation may pick the server's or more, never less
FLOORS: dict[str, tuple[str, ...]] = {
    "audit_reads": ("off", "sensitive", "all"),
    "draft_triggers": ("unless_rules", "no_new", "never"),
    "approval_links": ("decide", "open", "off"),
}
ENFORCED = ("encrypt_run_content", "complete_high_risk_records")  # the organisation may switch them on, never off
FIELDS = (*SWITCHES, *CEILINGS, *RETENTIONS, *CHOICES, *NARROWED, *LEVELS, *FLOORS, *ENFORCED)
OPERATOR = "operator"  # Organization.settings: the service operator's own values (services/operator.py)
UNITS = {"max_concurrent_runs": " runs at once", "max_run_seconds": " seconds a run", "max_token_days": " days",
         "max_cost_usd_day": " USD a day", "max_cost_usd_month": " USD a month",
         "max_actions_per_run": " actions a run",
         "session_idle_minutes": " minutes without use", "session_max_hours": " hours after sign-in"}  # fmt: skip


class OrgLimits(BaseModel):
    """What an organisation sets for itself; a field left out keeps its value, null returns it to the server's."""

    allow_local_mcp: bool | None = Field(None, description="false: no local MCP servers, even if the server allows")
    approve_own_runs: bool | None = Field(
        None, description="false: nobody approves or answers an Inbox item of a run they started"
    )
    public_run_summaries: bool | None = Field(
        None,
        description="false: no run summary links that open without a sign-in; those made before stop opening",
    )
    rate_limit_per_deployment: int | None = Field(
        None, ge=1, le=1_000_000, description="calls a minute, each deployment"
    )
    rate_limit_per_webhook: int | None = Field(None, ge=1, le=1_000_000, description="calls a minute per webhook")
    rate_limit_per_project: int | None = Field(None, ge=1, le=1_000_000, description="runs a minute per project")
    rate_limit_per_share_client: int | None = Field(
        None, ge=1, le=1_000_000, description="messages a minute per share-link visitor"
    )
    max_concurrent_runs: int | None = Field(
        None, ge=1, le=100_000, description="runs in flight at once; past it runs wait in a queue by priority"
    )
    max_run_seconds: int | None = Field(
        None, ge=60, le=30 * 86400,
        description="the longest a run may take, in seconds, when its workflow's budget sets no time limit",
    )  # fmt: skip
    max_token_days: int | None = Field(
        None, ge=1, le=3650, description="the longest an API token may live, in days; none may never expire"
    )
    audit_retention_days: int | None = Field(None, ge=0, le=3650, description="not below the server's; 0 = forever")
    memory_retention_days: int | None = Field(None, ge=0, le=3650, description="0 = forever")
    max_cost_usd_day: float | None = Field(
        None, gt=0, le=100_000_000, description="USD a UTC day for the whole organisation; past it runs stop"
    )
    max_cost_usd_month: float | None = Field(
        None, gt=0, le=100_000_000, description="USD a calendar month (UTC) for the whole organisation"
    )
    cost_warn_percent: int | None = Field(
        None, ge=1, le=100, description="the share of a spending cap at which a cost alert is raised"
    )
    max_actions_per_run: int | None = Field(
        None, ge=1, le=1_000_000, description="the most actions (e-mails sent, web requests) one run may make"
    )
    rotation_reminder_days: int | None = Field(
        None, ge=0, le=3650,
        description="remind to rotate secrets, API tokens and deployment keys this many days after they were set "
        "(0: no reminders)",
    )  # fmt: skip
    action_email_domains: list[Annotated[str, StringConstraints(min_length=1, max_length=253)]] | None = Field(
        None, max_length=100, description="the e-mail domains a Send email step may send to (with their subdomains)"
    )
    session_idle_minutes: int | None = Field(
        None, ge=5, le=525_600, description="a web sign-in nobody used for this many minutes ends (cookie sessions)"
    )
    session_max_hours: int | None = Field(
        None, ge=1, le=8_760, description="every web sign-in ends this many hours after it started (cookie sessions)"
    )
    mcp_registry: Literal["off", "approved", "open"] | None = Field(
        None,
        description="who may browse the MCP registry: open = every remote server, approved = only those the "
        "approved connectors allow, off = nobody",
    )
    audit_reads: Literal["off", "sensitive", "all"] | None = Field(
        None,
        description="which reads the audit log records: sensitive = run details and traces, conversation state, "
        "downloads, exports, the audit log, tokens and secret names; all = every read; not less than the server's",
    )
    draft_triggers: Literal["unless_rules", "no_new", "never"] | None = Field(
        None,
        description="whether a trigger may run a workflow's draft: unless_rules = a new one may, unless the project "
        "has release rules; no_new = every new one names an environment; never = those that run a draft are stopped "
        "too; not looser than the server's",
    )
    approval_links: Literal["decide", "open", "off"] | None = Field(
        None,
        description="what the Approve and Deny links in approval messages do (those already sent too): decide = one "
        "e-mailed to a person decides as them without a sign-in, so whoever holds the message can press it; open = "
        "every link opens the item in the Inbox, behind the sign-in; off = messages carry none; not looser than the "
        "server's",
    )
    encrypt_run_content: bool | None = Field(
        None,
        description="true: runs' inputs, answers, events and approvals are stored encrypted with the organisation's "
        "key; not false when the server encrypts every organisation's",
    )
    complete_high_risk_records: bool | None = Field(
        None,
        description="true: a release of a system marked high risk is refused while its AI-system record is incomplete; "
        "not false when the server has it on",
    )
    default_locale: Literal["en", "de", "auto"] | None = Field(
        None,
        description="the language members see until they choose their own, and that public pages and notifications "
        "use: en, de, or auto (the reader's browser language; e-mails then go in English)",
    )


def stored(org_settings: dict[str, Any] | None) -> dict[str, Any]:
    """The organisation's own values (only known fields with a value)."""
    raw = org_settings or {}
    return {k: raw[k] for k in FIELDS if raw.get(k) is not None}


def operator_ceilings(org_settings: dict[str, Any] | None) -> dict[str, float]:
    """The ceilings the service's operator set for this organisation (positive numbers only)."""
    raw = ((org_settings or {}).get(OPERATOR) or {}).get("ceilings") or {}
    return {k: raw[k] for k in CEILINGS if isinstance(raw.get(k), int | float) and not isinstance(raw[k], bool)
            and raw[k] > 0}  # fmt: skip


def ceiling(server: Settings, key: str, org_settings: dict[str, Any] | None) -> float:
    """The most `key` may be for this organisation: the lower of the server's and the operator's (0: no limit)."""
    mine, theirs = getattr(server, key), operator_ceilings(org_settings).get(key)
    if theirs is None:
        return mine
    return theirs if mine <= 0 else min(mine, theirs)


def effective(server: Settings, org_settings: dict[str, Any] | None) -> dict[str, Any]:
    """What applies to the organisation: its own value within the server's (and the operator's) ceilings, else the
    server's, lowered to the operator's ceiling."""
    own = stored(org_settings)
    out: dict[str, Any] = {k: getattr(server, k) for k in FIELDS}
    for key in SWITCHES:
        if own.get(key) is False:
            out[key] = False
    operator = operator_ceilings(org_settings)
    for key in CEILINGS:
        top = ceiling(server, key, org_settings)
        if key in own:
            out[key] = own[key] if top <= 0 else min(own[key], top)
        elif key in operator:
            out[key] = top
    if "audit_retention_days" in own:
        floor, days = server.audit_retention_days, own["audit_retention_days"]
        if floor > 0:  # the server deletes at some age: the organisation may keep longer (0 is forever)
            out["audit_retention_days"] = 0 if days == 0 else max(days, floor)
    if "memory_retention_days" in own:
        out["memory_retention_days"] = own["memory_retention_days"]
    for key in CHOICES:
        if key in own:
            out[key] = own[key]
    for key in NARROWED:
        if key in own:
            wider = list(getattr(server, key))
            kept = [d for d in own[key] if not wider or within(d, wider)]
            out[key] = kept or wider  # nothing of the server's left: the server's applies
    for key, order in LEVELS.items():
        if own.get(key) in order and order.index(own[key]) < order.index(getattr(server, key)):
            out[key] = own[key]
    for key in FLOORS:
        out[key] = floor_level(server, key, own)
    for key in ENFORCED:
        out[key] = bool(getattr(server, key)) or own.get(key) is True
    return out


def floor_level(server: Settings, key: str, own: dict[str, Any] | None) -> str:
    """A `FLOORS` choice that applies: the organisation's when it is the server's or more, else the server's."""
    order, least, mine = FLOORS[key], getattr(server, key), (own or {}).get(key)
    if mine in order and least in order and order.index(mine) > order.index(least):
        return mine
    return least


def audit_reads(server: Settings, own: dict[str, Any] | None) -> str:
    """Which reads the organisation's audit log records (on every read request: no other setting is worked out)."""
    return floor_level(server, "audit_reads", own)


# a mail domain: labels of letters, digits and hyphens with a dot between them, or this computer's own name
DOMAIN = re.compile(r"localhost|([^\W_]([\w-]*[^\W_])?\.)+[^\W_]([\w-]*[^\W_])?\.?", re.IGNORECASE)


def within(domain: str, domains: list[str]) -> bool:
    """`domain` is one of `domains` or a subdomain of one."""
    d = domain.lower().strip().rstrip(".")
    return any(d == w.lower().strip() or d.endswith("." + w.lower().strip()) for w in domains)


def check(server: Settings, changes: dict[str, Any], org_settings: dict[str, Any] | None = None) -> None:
    """Refuse a new value the server's ceiling (or the operator's for this organisation, in `org_settings`) would not
    let apply: the save says why instead of ignoring it."""
    if changes.get("allow_local_mcp") is True and not server.allow_local_mcp:
        raise InvalidInput(
            "local MCP servers are off on this server (AGENTCANVAS_ALLOW_LOCAL_MCP): an organisation cannot switch "
            "them on, only the operator can"
        )
    if changes.get("approve_own_runs") is True and not server.approve_own_runs:
        raise InvalidInput(
            "approving your own runs is off on this server (AGENTCANVAS_APPROVE_OWN_RUNS): an organisation cannot "
            "switch it on, only the operator can"
        )
    if changes.get("public_run_summaries") is True and not server.public_run_summaries:
        raise InvalidInput(
            "run summary links for anyone are off on this server (AGENTCANVAS_PUBLIC_RUN_SUMMARIES): an organisation "
            "cannot switch them on, only the operator can"
        )
    operator = operator_ceilings(org_settings)
    for key in CEILINGS:
        value, top = changes.get(key), ceiling(server, key, org_settings)
        if value is not None and top > 0 and value > top:
            unit = UNITS.get(key, " a minute")
            if key in operator and top == operator[key]:
                raise InvalidInput(
                    f"the operator of this service limits this to {top:g}{unit} for your organisation: lower it, "
                    "not higher"
                )
            raise InvalidInput(
                f"the server limits this to {top:g}{unit} (AGENTCANVAS_{key.upper()}): lower it, not higher"
            )
    domains, wider = changes.get("action_email_domains"), server.action_email_domains
    if bad := [d for d in domains or [] if not DOMAIN.fullmatch(d.strip())]:
        raise InvalidInput(f"not a domain: {', '.join(bad)} (give domains such as example.com)")
    if domains is not None and wider and (outside := [d for d in domains if not within(d, wider)]):
        raise InvalidInput(
            f"the server lets Send email steps reach {', '.join(wider)} only (AGENTCANVAS_ACTION_EMAIL_DOMAINS): "
            f"{', '.join(outside)} is not among them"
        )
    for key, order in LEVELS.items():
        value, widest = changes.get(key), getattr(server, key)
        if value in order and order.index(value) > order.index(widest):
            raise InvalidInput(
                f"the server sets this to {widest} (AGENTCANVAS_{key.upper()}): an organisation may narrow it, not "
                "widen it"
            )
    for key, order in FLOORS.items():
        value, least = changes.get(key), getattr(server, key)
        if value in order and order.index(value) < order.index(least):
            how = "record more, not less" if key == "audit_reads" else "be stricter, not looser"
            raise InvalidInput(
                f"the server sets this to {least} (AGENTCANVAS_{key.upper()}): an organisation may {how}"
            )
    for key in ENFORCED:
        if changes.get(key) is False and getattr(server, key):
            what = (
                "encrypts every organisation's run content"
                if key == "encrypt_run_content"
                else ("requires complete records of every organisation's high-risk systems")
            )
            raise InvalidInput(f"this server {what} (AGENTCANVAS_{key.upper()}): an organisation cannot switch it off")
    days = changes.get("audit_retention_days")
    floor = server.audit_retention_days
    if days is not None and days != 0 and floor <= 0:
        raise InvalidInput("the server keeps the audit log forever: an organisation cannot shorten that")
    if days is not None and days != 0 and days < floor:
        raise InvalidInput(f"the server keeps the audit log {floor} days: an organisation may keep it longer")


def apply_server(server: Settings, org_settings: dict[str, Any] | None) -> Settings:
    """A copy of the server's settings with the organisation's effective values in place of its own."""
    return server.model_copy(update=effective(server, org_settings))


async def of_org(session: AsyncSession, server: Settings, org_id: str) -> Settings:
    org = await session.get(Organization, org_id)
    return apply_server(server, org.settings if org else None)


async def of_project(session: AsyncSession, server: Settings, project_id: str | None) -> Settings:
    """The effective settings of the organisation a project belongs to (the server's when there is none)."""
    if not project_id:
        return server
    own = await session.scalar(
        select(Organization.settings).join(Project, Project.org_id == Organization.id).where(Project.id == project_id)
    )
    return apply_server(server, own)


class OrgSettingsCache:
    """The organisations' own values by project, for the paths every call takes (rate limits, the run gate): read
    from the database at most every `ttl` seconds per project. A save forgets them at once on its own replica; the
    others see it within `ttl`."""

    def __init__(self, db: Any, ttl: float = 15.0):
        self.db, self.ttl = db, ttl
        self._by_project: dict[str, tuple[float, dict[str, Any] | None]] = {}

    def forget(self) -> None:
        self._by_project.clear()

    async def for_project(self, server: Settings, project_id: str | None) -> Settings:
        if not project_id:
            return server
        now = time.monotonic()
        hit = self._by_project.get(project_id)
        if hit is None or hit[0] < now:
            async with self.db.sessionmaker() as s:
                own = await s.scalar(
                    select(Organization.settings)
                    .join(Project, Project.org_id == Organization.id)
                    .where(Project.id == project_id)
                )
            hit = self._by_project[project_id] = (now + self.ttl, own)
            if len(self._by_project) > 1000:  # a long-running server with many projects
                self._by_project = {k: v for k, v in self._by_project.items() if v[0] >= now}
        return apply_server(server, hit[1])
