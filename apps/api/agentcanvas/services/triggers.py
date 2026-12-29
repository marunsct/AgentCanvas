"""Webhook and cron triggers (M6-T5, HELP-3).

- **Webhook** `POST /v1/hooks/{trigger_id}` proves who sent it in one of three ways (`WebhookConfig.auth`):
  - `agentcanvas` (the default): signed with the trigger's secret — `X-AgentCanvas-Timestamp: <unix seconds>` and
    `X-AgentCanvas-Signature: sha256=<hex HMAC-SHA256 of "<timestamp>." + raw body>`; deliveries more than 5 minutes
    old are refused;
  - `token`: a secret address, `POST /v1/hooks/{trigger_id}/{token}`, for senders that cannot sign (a form tool, a
    no-code app). The token is shown once and kept only as its SHA-256;
  - `preset`: the sending app's own scheme (GitHub, Stripe, Slack, Shopify, Zendesk, Typeform, Twilio, Mailgun,
    SendGrid, Postmark, or any HMAC header), described in `registry/webhook_presets.json` and checked by
    `services/webhook_auth.py`.
  Every refusal, an unknown trigger included, is the same 401. A delivery seen before is a 409: the app's delivery
  id when it sends one, else the signature (agentcanvas) or the body's hash. The body is JSON or a URL-encoded form,
  mapped to the workflow input with templates over `body` (and `headers`), e.g.
  `{"ticket": "{{ body.issue.title }}"}`; a template that is one path keeps the value's type. Without a mapping
  the body itself is the input. "Listen for a test delivery" keeps the next delivery (trimmed, encrypted, for 24
  hours) instead of running it, so its fields can be picked for the mapping.
  With `source` it is an instant app trigger (services/push_triggers.py): only that app event starts a run, and
  `body` is the item the polled app trigger gives.
- **Cron**: a 5-field schedule (`*/5 9-17 * * 1-5`, day and month names and `@daily`-style shorthands too) in the
  trigger's IANA time zone (UTC by default), checked by one scheduler task per API process. Across a daylight
  saving change, a time that does not happen that day does not fire, and a set time in the hour that happens twice
  fires on its first pass only (a schedule that runs every hour runs through both). Each
  minute fires at most once across every replica: a scheduler claims it by moving the trigger's `last_fired`
  forward in one conditional UPDATE, and only the replica whose update matched starts the run. An occurrence no
  scheduler ticked in (a restart, an outage, a slow tick) is caught up: the latest one missed within
  `AGENTCANVAS_CRON_CATCHUP_S` fires once, never one before the trigger existed or while it was switched off.

- **E-mail** (HELP-4, services/mail_in.py): each e-mail that arrives in a mailbox (IMAP) or that a mail service
  posts (a Mailgun route, SendGrid Inbound Parse, Postmark inbound) starts a run; a mail service's post arrives at
  `POST /v1/hooks/{trigger_id}` (or a secret address) and is checked as that service's webhooks are.
- **Form** (HELP-4): a public page, `/f/{token}`, that asks for the workflow's input fields and starts a run with
  what is sent (`POST /v1/forms/{token}`). The token is kept as its SHA-256 in `trigger.token_hash` (looked up by
  it) and, so builders can copy the link again, encrypted with the organisation's data key in `config.token_enc`.

A trigger runs its deployment's pinned version when it has one, otherwise the draft (services/draft_triggers.py says
where a trigger must name an environment).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import random
import re
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import structlog
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import observability
from agentcanvas.db import rls
from agentcanvas.db.models import Deployment, EventDedup, Project, Trigger, WorkflowRow, WorkflowVersion
from agentcanvas.db.repositories import ScopeRepo
from agentcanvas.errors import Conflict, DomainError, InvalidInput, NotFound, Unauthorized, Unavailable
from agentcanvas.expr import render_template
from agentcanvas.i18n import said
from agentcanvas.ids import new_id
from agentcanvas.ir.models import Workflow
from agentcanvas.security import token_hash
from agentcanvas.security.kms import Keyring
from agentcanvas.services import draft_triggers, push_triggers, webhook_auth
from agentcanvas.services.push_triggers import PushSource
from agentcanvas.services.run_hold import RunsHeld
from agentcanvas.services.webhook_auth import Delivery, HmacSpec, Refused

log = structlog.get_logger()
SIGNATURE_HEADER = "X-AgentCanvas-Signature"
TIMESTAMP_HEADER = "X-AgentCanvas-Timestamp"
TOLERANCE_S = 300  # how old a signed delivery may be
# every refusal says the same, whatever the trigger checks (or whether it exists)
REFUSED = f"invalid, stale or missing signature ({SIGNATURE_HEADER} / {TIMESTAMP_HEADER}, or the app's own)"
MINUTE = "%Y-%m-%dT%H:%M"  # a cron trigger's `last_fired`: the UTC minute, comparable as text
_ORG_KEY = "v2:"  # webhook secrets encrypted with the organisation's data key; unprefixed = legacy key
_RANGES = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]  # day of week: 0 and 7 are Sunday
_NAMES = [
    {},
    {},
    {},
    {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)},
    {d: i for i, d in enumerate("SUN MON TUE WED THU FRI SAT".split())},
]
_MACROS = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}


# ------------------------------------------------------------------------------------------------- cron ----
def _field(spec: str, lo: int, hi: int, names: dict[str, int]) -> set[int]:
    def num(x: str) -> int:
        return names[x.upper()] if x.upper() in names else int(x)

    out: set[int] = set()
    for part in spec.split(","):
        rng, _, step_s = part.partition("/")
        step = int(step_s) if step_s else 1
        if step < 1:
            raise ValueError(f"bad step in '{part}'")
        if rng == "*":
            a, b = lo, hi
        elif "-" in rng:
            a, b = (num(x) for x in rng.split("-", 1))
            if a > b == 0 and hi == 7:  # FRI-SUN: Sunday, 0 and 7, ends the week here
                b = 7
            if a > b:
                raise ValueError(f"'{part}' runs backwards: write it in two parts, e.g. SAT,SUN-MON or 22-23,0-6")
        else:
            a = num(rng)
            b = hi if step_s else a
        if not (lo <= a <= b <= hi):
            raise ValueError(f"'{part}' is outside {lo}-{hi}")
        out.update(range(a, b + 1, step))
    return out


class Cron:
    """A standard 5-field cron expression (minute hour day-of-month month day-of-week), or a shorthand such as
    `@daily`; `matches` reads the fields off the time it is given, `fires_at` off a UTC minute in a time zone."""

    def __init__(self, expr: str):
        if expr.strip().startswith("@"):
            if expr.strip().lower() not in _MACROS:
                raise ValueError(f"invalid schedule '{expr}': use one of {', '.join(_MACROS)} or 5 fields")
            expr = _MACROS[expr.strip().lower()]
        parts = expr.split()
        if len(parts) != 5:
            raise ValueError("a schedule has 5 fields: minute hour day-of-month month day-of-week")
        try:
            self.fields = [_field(p, lo, hi, names) for p, (lo, hi), names in zip(parts, _RANGES, _NAMES, strict=True)]
        except ValueError as exc:
            raise ValueError(f"invalid schedule '{expr}': {exc}") from None
        self.fields[4] = {d % 7 for d in self.fields[4]}
        self.dom_any, self.dow_any = parts[2] == "*", parts[4] == "*"
        self.hourly = parts[1].startswith("*")  # runs every hour (or every few): not a set time of day

    def fires_at(self, t: datetime, tz: tzinfo) -> bool:
        """Whether the schedule, read in `tz`, fires at the UTC minute `t`. When clocks go back, the hour that
        happens twice fires on its first pass only, unless the schedule runs every hour."""
        local = t.astimezone(tz)
        return self.matches(local) and (not local.fold or self.hourly)

    def matches(self, t: datetime) -> bool:
        minute, hour, dom, month, dow = self.fields
        if t.minute not in minute or t.hour not in hour or t.month not in month:
            return False
        day_ok, wd_ok = t.day in dom, (t.isoweekday() % 7) in dow
        if self.dom_any or self.dow_any:  # cron semantics: both restricted -> either may match
            return day_ok and wd_ok
        return day_ok or wd_ok


# ----------------------------------------------------------------------------------------------- config ----
class WebhookConfig(BaseModel):
    input_mapping: dict[str, str] | None = Field(
        default=None, description="channel -> template over `body`; omit to use the body as the input"
    )
    auth: Literal["agentcanvas", "token", "preset"] = Field(
        default="agentcanvas",
        description="agentcanvas: signed with X-AgentCanvas-Signature; token: a secret address anyone with it may "
        "call; preset: the sending app's own signature (see GET /v1/webhook-presets)",
    )
    preset: str | None = Field(default=None, description="auth=preset: the app, e.g. github, stripe, slack")
    hmac: HmacSpec | None = Field(default=None, description="preset=generic: how the app signs")
    keep_types: bool = Field(
        default=True, description="a mapping template that is one path (`{{ body.n }}`) keeps the value's type"
    )

    @field_validator("input_mapping")
    @classmethod
    def _mapping(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        if v is not None and (len(v) > 200 or any(len(t) > 4000 for t in v.values())):
            raise ValueError("a mapping has at most 200 fields of 4000 characters")
        return v

    source: PushSource | None = Field(
        default=None,
        description="an instant app trigger: the app trigger (connector, trigger, params) whose event this webhook "
        "takes; other deliveries are ignored, and `body` is the item that trigger gives. Goes with auth=preset "
        "(see GET /v1/webhook-push-triggers)",
    )

    def checked(self) -> WebhookConfig:
        if self.source is not None:
            push_triggers.checked(self.source)
            preset = push_triggers.PUSHES[(self.source.connector, self.source.trigger)].preset
            if self.auth != "preset" or self.preset != preset:
                raise InvalidInput(f"an instant {self.source.connector} trigger takes auth=preset, preset={preset}")
        if self.auth == "preset":
            try:
                p = webhook_auth.preset(self.preset or "")
            except ValueError as exc:
                raise InvalidInput(str(exc)) from None
            if self.hmac is not None and not p.configurable:
                raise InvalidInput(f"the {p.label} preset signs its own way: leave out `hmac`")
            if p.configurable and self.hmac is None:
                self.hmac = p.hmac_spec()
        elif self.preset or self.hmac:
            raise InvalidInput("`preset` and `hmac` go with auth=preset")
        return self


class CronConfig(BaseModel):
    schedule: str
    input: dict[str, Any] = Field(default_factory=dict)
    timezone: str = Field(default="UTC", description="IANA time zone the schedule is read in, e.g. Europe/Berlin")

    @field_validator("schedule")
    @classmethod
    def _valid(cls, v: str) -> str:
        Cron(v)
        return v

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str) -> str:
        zone(v)
        return v


def zone(name: str | None) -> ZoneInfo:
    """A schedule's time zone; ValueError for a name that is not an IANA time zone."""
    try:
        return ZoneInfo(name or "UTC")
    except (ValueError, ZoneInfoNotFoundError, OSError):  # OSError: longer than a file name
        raise ValueError(f"'{name}' is not a time zone: use an IANA name such as Europe/Berlin or UTC") from None


_LINE = re.compile(r"^[^\r\n]*$")
MAX_SENDERS = 100


class EmailConfig(BaseModel):
    """An e-mail trigger (services/mail_in.py): where its mail comes from and what of each e-mail fills the input."""

    source: str = Field(
        description="imap: a mailbox (a project connection of kind imap); mailgun, sendgrid, postmark: the mail "
        "service posts each e-mail to the trigger's address"
    )
    connection_id: str | None = Field(default=None, description="imap: the project's mailbox connection")
    folder: str = Field(default="INBOX", min_length=1, max_length=200, description="imap: the folder read")
    senders: list[str] = Field(
        default_factory=list, max_length=MAX_SENDERS,
        description="only mail from these addresses or domains (example.com) starts a run; empty: anyone's",
    )  # fmt: skip
    skip_automatic: bool = Field(default=True, description="auto-replies, bounces and bulk mail start no run")
    input_mapping: dict[str, str] | None = Field(
        default=None, description="input field -> template over `body` (the e-mail: body.subject, body.text, …); "
        "omit to use the e-mail's fields as the input",
    )  # fmt: skip

    @field_validator("folder")
    @classmethod
    def _folder(cls, v: str) -> str:
        if not _LINE.match(v):
            raise ValueError("a folder name is one line")
        return v.strip()

    @field_validator("senders")
    @classmethod
    def _senders(cls, v: list[str]) -> list[str]:
        out = []
        for given in v:
            e = given.strip().lower()
            if not e:
                continue
            if len(e) > 320 or not re.match(r"^([^@\s]+@)?@?[a-z0-9.-]+\.[a-z]{2,}$", e):
                raise ValueError(f"'{given[:80]}' is not an e-mail address or a domain such as example.com")
            out.append(e)
        return out

    @field_validator("input_mapping")
    @classmethod
    def _mapping(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        WebhookConfig(input_mapping=v)
        return v


class FormConfig(BaseModel):
    """A form trigger's page: its wording, and which input fields it asks for (with the labels people see)."""

    title: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=4000, description="shown under the title")
    fields: list[str] | None = Field(
        default=None, max_length=100, description="the input fields it asks for, in order; null: every input field"
    )
    labels: dict[str, str] = Field(default_factory=dict, description="field -> the label people see")
    help: dict[str, str] | None = Field(
        default=None, description="field -> a line shown under it, for the person who fills it in; null (a form "
        "made before this setting): the data fields' own descriptions",
    )  # fmt: skip
    inputs: dict[str, Literal["line", "email", "date", "text"]] = Field(
        default_factory=dict, description="text fields -> what is typed: one line, an e-mail address, a date, or a "
        "longer text "
        "(the default)",
    )  # fmt: skip
    required: list[str] = Field(
        default_factory=list, max_length=100, description="the fields that must be filled in (a box to tick: ticked)"
    )
    submit_label: str = Field(default="Send", min_length=1, max_length=60)
    success_message: str = Field(
        default="Thank you. We have received your answers.", min_length=1, max_length=1000,
        description="what people see once they have sent the form",
    )  # fmt: skip

    status_page: bool = Field(
        default=False, description="give the visitor a private link to a page that says how it went: waiting, done or "
        "not accepted",
    )  # fmt: skip
    status_fields: list[str] = Field(
        default_factory=list, max_length=20, description="the output fields that page shows once it is done (none: it "
        "says only that it is)",
    )  # fmt: skip

    @field_validator("labels")
    @classmethod
    def _labels(cls, v: dict[str, str]) -> dict[str, str]:
        if len(v) > 100 or any(len(k) > 100 or len(t) > 200 or not _LINE.match(t) for k, t in v.items()):
            raise ValueError("at most 100 labels, each one line of at most 200 characters")
        return {k: t.strip() for k, t in v.items() if t.strip()}

    @field_validator("help")
    @classmethod
    def _help(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        if v is None:
            return None
        if len(v) > 100 or any(len(k) > 100 or len(t) > 500 for k, t in v.items()):
            raise ValueError("at most 100 lines under the fields, each at most 500 characters")
        return {k: " ".join(t.split()) for k, t in v.items() if t.strip()}


# what a trigger's config keeps that is never shown: a webhook's secret, a token's or password's hash, a form's
# token (encrypted)
PRIVATE = ("secret", "token_hash", "password_hash", "token_enc")
FORM_PREFIX = "fm_"


class TriggerIn(BaseModel):
    kind: Literal["webhook", "cron", "email", "form", "app"]  # the table also allows channel, for what comes next
    deployment_id: str | None = None
    environment: str | None = Field(
        default=None, max_length=31, description="or the environment whose published version it runs, by name; "
        "neither: the draft, where the project's release rules and the organisation allow it",
    )  # fmt: skip
    config: dict[str, Any] = Field(default_factory=dict)
    secret: str | None = Field(
        default=None, max_length=4096,
        description="webhooks with auth=preset (and e-mail from Mailgun): the app's signing secret (or SendGrid's "
        "public key); never shown again",
    )  # fmt: skip


class TriggerPatch(BaseModel):
    enabled: bool | None = None
    environment: str | None = Field(
        default=None, max_length=31, description="bind it to what this environment serves (its address, secret and "
        "settings stay); null: back to the draft, where that is allowed",
    )  # fmt: skip
    secret: str | None = Field(default=None, max_length=4096, description="webhooks: set the app's signing secret")
    rotate_secret: bool = Field(
        default=False, description="webhooks: make a new secret, token or password (shown once); forms: a new link"
    )
    input_mapping: dict[str, str] | None = Field(
        default=None,
        description="webhooks, e-mail and app triggers: replace the mapping (null: the body, e-mail or item is the "
        "input)",
    )
    config: dict[str, Any] | None = Field(
        default=None, description="e-mail: senders, folder, skip_automatic; forms: the page's wording and fields; app "
        "triggers: params (each given setting replaces the one kept)",
    )  # fmt: skip


def _first_error(exc: ValidationError) -> str:
    err = exc.errors()[0]
    return f"{'.'.join(map(str, err['loc']))}: {err['msg']}"


def _same(expected: str, sent: str) -> bool:
    """`hmac.compare_digest` on text takes ASCII only (TypeError, a 500, otherwise): a header may carry any byte."""
    return hmac.compare_digest(expected.encode(), sent.encode(errors="replace"))


def sign(secret: str, body: bytes, timestamp: int | str) -> str:
    return "sha256=" + hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


_STEP_RE = r"""\.([A-Za-z_][A-Za-z0-9_]*)|\[\s*(?:(\d+)|"([^"\\]*)"|'([^'\\]*)')\s*\]"""
_STEP = re.compile(_STEP_RE)  # `.name`, `[0]`, `["a-b"]`
_GROUPLESS = _STEP_RE.replace("(", "(?:").replace("(?:?:", "(?:")
_PATH = re.compile(r"^\{\{\s*(body|headers)((?:" + _GROUPLESS + r")*)\s*\}\}$")  # a template that is one path
_MISSING = object()


def _one_path(tpl: str, names: dict[str, Any]) -> Any:
    """The value a template that is a single path names (`{{ body.items[0]["unit-price"] }}`), or `_MISSING` when it
    is not one path or the path leads nowhere (then the template renders as text, as before)."""
    m = _PATH.match(tpl.strip())
    if m is None:
        return _MISSING
    value = names.get(m.group(1))
    for step in _STEP.finditer(m.group(2)):
        attr, index, dq, sq = step.groups()
        if index is not None:
            if not isinstance(value, list) or int(index) >= len(value):
                return _MISSING
            value = value[int(index)]
        else:
            key = attr if attr is not None else dq if dq is not None else sq
            if attr is not None and hasattr(dict, attr):  # Jinja reads `.items` as the method: render it as Jinja does
                return _MISSING
            if not isinstance(value, dict) or key not in value:
                return _MISSING
            value = value[key]
    return value


def map_input(
    mapping: dict[str, str] | None, body: Any, *, keep_types: bool = False, headers: dict[str, str] | None = None
) -> dict[str, Any]:
    if mapping is None:
        if not isinstance(body, dict):
            raise InvalidInput("the webhook body must be a JSON object (or configure an input mapping)")
        return body
    names = {"body": body, "headers": headers or {}}
    out: dict[str, Any] = {}
    for name, tpl in mapping.items():
        value = _one_path(tpl, names) if keep_types else _MISSING
        out[name] = render_template(tpl, {}, **names) if value is _MISSING or isinstance(value, str) else value
    return out


# headers a sample or a mapping never sees: credentials and the signatures themselves
_PRIVATE_HEADER = re.compile(r"authorization|cookie|signature|hmac|token|secret|api-key|x-forwarded|x-real-ip", re.I)
SEEN = "this webhook delivery was already received"
SAMPLE_TTL = timedelta(hours=24)
LISTEN_FOR = timedelta(minutes=10)
SAMPLE_BYTES = 64 * 1024


def public_headers(headers: dict[str, str]) -> dict[str, str]:
    """A delivery's headers a mapping may read and a sample may keep (lower-case names), without credentials."""
    return {k.lower(): v[:500] for k, v in list(headers.items())[:50] if not _PRIVATE_HEADER.search(k)}


def trim(value: Any, text: int = 2000, items: int = 50, depth: int = 12) -> Any:
    """A sample small enough to keep and show: long texts cut, long lists shortened, deep nesting dropped."""
    if isinstance(value, str):
        return value if len(value) <= text else value[:text] + "…"
    if depth <= 0 and isinstance(value, (dict, list)):
        return "…"
    if isinstance(value, dict):
        return {str(k)[:200]: trim(v, text, items, depth - 1) for k, v in list(value.items())[: items * 4]}
    if isinstance(value, list):
        return [trim(v, text, items, depth - 1) for v in value[:items]]
    return value


def sample_of(body: Any, raw: bytes, content_type: str, headers: dict[str, str], now: datetime) -> dict[str, Any]:
    """What "Listen for a test delivery" keeps: the body as data (its text when it is not JSON or a form), trimmed
    to at most `SAMPLE_BYTES`."""
    kept = body if body is not None else raw[:4000].decode(errors="replace")
    for text, items in ((2000, 50), (300, 10), (60, 3)):
        sample = {
            "received_at": now.isoformat(), "content_type": content_type,
            "headers": public_headers(headers), "body": trim(kept, text, items),
        }  # fmt: skip
        if len(json.dumps(sample, default=str)) <= SAMPLE_BYTES:
            return sample
    return {**sample, "body": "(too large to keep)"}


@dataclass
class Accepted:
    """A delivery that proved its sender: the trigger, and what makes a redelivery of it the same delivery."""

    trigger: Trigger
    dedup: str
    window_s: int
    preset: webhook_auth.Preset | None = None


AI_STEPS = {"core.llm", "core.agent", "core.decide"}  # steps where a model reads what the run was given


def person_connectors(draft_ir: dict[str, Any] | None) -> list[str]:
    """Names of the app connectors that sign in as the person who started the run (`oauth.identity: starter`), and
    of the business app blocks and steps that act as them (`identity: starter`, their default)."""
    names = []
    for res in (draft_ir or {}).get("resources") or []:
        oauth = (res.get("config") or {}).get("oauth") if res.get("type") == "mcp.server" else None
        if isinstance(oauth, dict) and oauth.get("identity", "starter") == "starter":
            names.append(str(res.get("name") or res.get("id")))
    for el in [*((draft_ir or {}).get("resources") or []), *((draft_ir or {}).get("nodes") or [])]:
        if el.get("type") in ("connector.app", "connector.action") and not el.get("disabled"):
            if (el.get("config") or {}).get("identity", "starter") == "starter":
                names.append(str(el.get("name") or el.get("id")))
    return names


class TriggerService:
    def __init__(self, session: AsyncSession, keyring: Keyring):
        self.s = session
        self.keys = keyring

    async def _org_fernet(self, wf_id: str):
        org_id = await self.s.scalar(
            select(Project.org_id)
            .join(WorkflowRow, WorkflowRow.project_id == Project.id)
            .where(WorkflowRow.id == wf_id)
        )
        if org_id is None:
            raise NotFound(f"workflow '{wf_id}' not found")
        return await self.keys.fernet(self.s, org_id)

    async def create(
        self, wf_id: str, body: TriggerIn, enabled: bool = True, replaces: bool = False, commit: bool = True
    ) -> tuple[Trigger, str | None]:
        """A new trigger and what is shown of its secret once; `enabled` False: made switched off (an outcome
        wizard's, until the Go-live checklist turns it on). `replaces`: it stands in for one that runs the draft
        already (a manifest changed its settings), so it may go on doing so. `commit` False: saved with what the
        caller commits."""
        row = await self.s.get(WorkflowRow, wf_id)
        if row is None:
            raise NotFound(f"workflow '{wf_id}' not found")
        dep: Deployment | None = None
        if body.deployment_id:
            dep = await self.s.get(Deployment, body.deployment_id)
            if dep is None or dep.workflow_id != wf_id:
                raise InvalidInput(f"deployment '{body.deployment_id}' is not a deployment of this workflow")
            if body.environment and dep.environment != body.environment:
                raise InvalidInput(
                    f"that deployment is {dep.environment}'s, not {body.environment}'s: name one of them"
                )
            deployment_id: str | None = dep.id
        elif body.environment:
            deployment_id = (await draft_triggers.bind(self.s, wf_id, body.environment)).id
        else:
            deployment_id = None
            if enabled and not replaces:  # one made switched off is bound when the Go-live list switches it on
                await draft_triggers.refuse_new(self.s, row.project_id, wf_id)
        secret = None
        trig_id = new_id("trg")
        form_hash: str | None = None
        if body.kind == "webhook":
            try:
                hook = WebhookConfig.model_validate(body.config).checked()
            except ValidationError as exc:
                raise InvalidInput(_first_error(exc)) from None
            config = hook.model_dump(exclude_none=True)
            if hook.hmac is not None:
                config["hmac"] = hook.hmac.model_dump()
            secret = await self._set_secret(wf_id, config, body.secret)
        elif body.kind == "email":
            config = await self._email_config(row, body.config)
            if config.get("auth"):  # a mail service posts the e-mail: checked as its webhooks are
                secret = await self._set_secret(wf_id, config, body.secret)
            elif body.secret:
                raise InvalidInput("a mailbox signs in with its connection: leave out `secret`")
        elif body.kind == "form":
            try:
                config = FormConfig.model_validate(body.config).model_dump()
            except ValidationError as exc:
                raise InvalidInput(_first_error(exc)) from None
            secret, form_hash = await self._form_token(wf_id, config)
        elif body.kind == "app":  # COMP-5: services/app_triggers.py polls it
            from agentcanvas.services import app_triggers

            if body.secret:
                raise InvalidInput("an app trigger reads the app with its service connection: leave out `secret`")
            environment = dep.environment if dep else None
            config = await app_triggers.checked_config(self.s, wf_id, body.config, environment)
        else:
            try:
                config = CronConfig.model_validate(body.config).model_dump()
            except ValidationError as exc:
                raise InvalidInput(_first_error(exc)) from None
        trig = Trigger(
            id=trig_id,
            workflow_id=wf_id,
            deployment_id=deployment_id,
            kind=body.kind,
            config=config,
            token_hash=form_hash,
            enabled=enabled,
        )
        self.s.add(trig)
        if commit:
            await self.s.commit()
            await self.s.refresh(trig)
        return trig, secret

    async def _email_config(self, row: WorkflowRow, given: dict[str, Any], kept: dict[str, Any] | None = None) -> dict:
        """An e-mail trigger's config as kept: checked, its mailbox connection one of the workflow's project's, and
        how a mail service's post is checked (`auth`, `preset`) set from its source."""
        from agentcanvas.db.models import Connection as ConnectionRow
        from agentcanvas.services import mail_in

        try:
            cfg = EmailConfig.model_validate(given)
        except ValidationError as exc:
            raise InvalidInput(_first_error(exc)) from None
        config = cfg.model_dump(exclude_none=True)
        if cfg.source in mail_in.PUSH_SOURCES:
            if cfg.connection_id:
                raise InvalidInput(f"{mail_in.SOURCE_LABELS[cfg.source]} posts the e-mail: leave out `connection_id`")
            auth, preset = mail_in.PUSH_SOURCES[cfg.source]
            config["auth"] = auth
            if preset:
                config["preset"] = preset
        elif cfg.source in mail_in.SOURCES:
            conn = await self.s.get(ConnectionRow, cfg.connection_id) if cfg.connection_id else None
            if conn is None or conn.project_id != row.project_id:
                raise InvalidInput("choose the mailbox to read: one of the project's connections (in Settings)")
            if conn.kind not in mail_in.SOURCES[cfg.source].connection_kinds:
                raise InvalidInput(f"the connection '{conn.name}' is not a mailbox")
        else:
            known = sorted({*mail_in.SOURCES, *mail_in.PUSH_SOURCES})
            raise InvalidInput(f"unknown e-mail source '{cfg.source}'; one of: {', '.join(known)}")
        for key in ("mailbox", *PRIVATE):  # what the trigger keeps for itself stays
            if kept and key in kept:
                config[key] = kept[key]
        return config

    async def _form_token(self, wf_id: str, config: dict[str, Any]) -> tuple[str, str]:
        """A new link for a form: its token (shown in the link), kept as its hash and encrypted with the
        organisation's data key (so builders can copy the link again)."""
        token = token_hash.new_token(FORM_PREFIX, 24)
        config["token_enc"] = _ORG_KEY + (await self._org_fernet(wf_id)).encrypt(token.encode()).decode()
        return token, token_hash.hash_token(token)

    async def form_token(self, trig: Trigger) -> str | None:
        """A form's token, for its link (None for any other trigger)."""
        if trig.kind != "form" or not trig.config.get("token_enc"):
            return None
        return await self._decrypt(trig, str(trig.config["token_enc"]))

    async def open_form(self, token: str) -> Trigger:
        """The enabled form trigger with this token. Every failure (an unknown, wrong or switched-off link) is the
        same 404, and from here the database shows the form's organisation's rows only."""
        missing = NotFound("this form does not exist or is closed")
        if not token.startswith(FORM_PREFIX) or len(token) > 200:
            raise missing
        trig = await self.s.scalar(select(Trigger).where(Trigger.token_hash == token_hash.hash_token(token)))
        if trig is None or trig.kind != "form" or not trig.enabled or not token_hash.matches(trig.token_hash, token):
            raise missing
        org_id = await ScopeRepo(self.s).org_of("workflow", trig.workflow_id)
        if org_id:
            await rls.scope(self.s, org_id)
        return trig

    async def _set_secret(self, wf_id: str, config: dict[str, Any], given: str | None) -> str | None:
        """Put a webhook's credential into `config` (encrypted, or only its hash) and return what is shown once: the
        secret AgentCanvas made, the secret address's token, or Postmark's password. An app's own secret (`given`)
        is kept and never shown."""
        for key in ("secret", "token_hash", "password_hash"):
            config.pop(key, None)
        auth = config.get("auth", "agentcanvas")
        if auth == "token":
            if given:
                raise InvalidInput("a secret address makes its own token: leave out `secret`")
            token = "hk_" + secrets.token_urlsafe(32)
            config["token_hash"] = webhook_auth.hash_token(token)
            return token
        p = webhook_auth.preset(config["preset"]) if auth == "preset" else None
        if p is not None and p.scheme == "basic":
            if given:
                raise InvalidInput(f"{p.label} gets a password AgentCanvas makes: leave out `secret`")
            password = secrets.token_urlsafe(24)
            config["password_hash"] = webhook_auth.hash_token(password)
            return password
        if given is not None:
            given = given.strip()
            if p is None:
                raise InvalidInput("AgentCanvas makes the signing secret of its own signature: leave out `secret`")
            if len(given) < 8:
                raise InvalidInput(f"that {p.secret_label.lower()} is too short")
            if p.scheme == "ecdsa":
                try:
                    webhook_auth.load_public_key(given)
                except ValueError as exc:
                    raise InvalidInput(str(exc)) from None
            shown = None
        elif p is not None and p.secret == "vendor":
            return None  # set later, once the app shows it: until then every delivery is refused
        else:
            given = shown = "whsec_" + secrets.token_urlsafe(24)
        config["secret"] = _ORG_KEY + (await self._org_fernet(wf_id)).encrypt(given.encode()).decode()
        return shown

    async def update(self, trigger_id: str, patch: TriggerPatch) -> tuple[Trigger, str | None]:
        """Switch a trigger on or off, and for a webhook set the app's secret, make a new one, or change its
        mapping; returns the trigger and what is shown once (a new secret, token or password)."""
        trig = await self.require(trigger_id)
        shown = None
        changes = patch.model_fields_set - {"enabled", "environment"}
        allowed = {
            "webhook": {"secret", "rotate_secret", "input_mapping"},
            "email": {"secret", "rotate_secret", "input_mapping", "config"} if trig.config.get("auth")
            else {"input_mapping", "config"},
            "form": {"rotate_secret", "config"},
            "app": {"input_mapping", "config"},
        }.get(trig.kind, set())  # fmt: skip
        if changes - allowed:
            what = ", ".join(sorted(changes - allowed))
            raise InvalidInput(f"a {trig.kind} trigger has no {what} to change")
        if trig.kind == "form" and changes:
            config = dict(trig.config)
            if patch.config is not None:
                kept = {k: v for k, v in config.items() if k in FormConfig.model_fields}
                try:
                    merged = FormConfig.model_validate({**kept, **patch.config})
                except ValidationError as exc:
                    raise InvalidInput(_first_error(exc)) from None
                config.update(merged.model_dump())
            if patch.rotate_secret:  # a new link: the old one stops working
                shown, trig.token_hash = await self._form_token(trig.workflow_id, config)
            trig.config = config
            changes = set()
        if trig.kind == "app" and patch.config is not None:
            from agentcanvas.services import app_triggers

            if set(patch.config) - {"params", "connection"}:
                raise InvalidInput(
                    "an app trigger keeps its app and event: make another one to change them; send `params` or "
                    "`connection`"
                )
            environment = await app_triggers.environment_of(self.s, trig)
            config = await app_triggers.checked_config(
                self.s, trig.workflow_id, {**trig.config, **patch.config}, environment
            )
            mine = {"params": config["params"], "connection": config.get("connection")}
            if any(v != trig.config.get(k) for k, v in mine.items()):
                # other items (or another account's): start afresh (the first poll fires nothing)
                trig.state, trig.polled_at = None, None
            trig.config = {k: v for k, v in {**trig.config, **mine}.items() if k != "connection" or v}
            changes = changes - {"config"}
        if trig.kind == "email" and patch.config is not None:
            row = await self.s.get(WorkflowRow, trig.workflow_id)
            assert row is not None
            given = {k: v for k, v in trig.config.items() if k in EmailConfig.model_fields}
            if set(patch.config) & {"source", "connection_id"}:
                raise InvalidInput("an e-mail trigger keeps where its mail comes from: make another one to change it")
            trig.config = await self._email_config(row, {**given, **patch.config}, kept=trig.config)
            changes = changes - {"config"}
        if changes:
            config = dict(trig.config)
            if "input_mapping" in patch.model_fields_set:
                try:
                    WebhookConfig(input_mapping=patch.input_mapping)
                except ValidationError as exc:
                    raise InvalidInput(_first_error(exc)) from None
                config["input_mapping"] = patch.input_mapping
                if patch.input_mapping is not None:  # a mapping saved now is the mapper's: one path keeps its type
                    config["keep_types"] = True
            if patch.secret is not None or patch.rotate_secret:
                if patch.secret is not None and patch.rotate_secret:
                    raise InvalidInput("send either `secret` or `rotate_secret`")
                if config.get("auth", "agentcanvas") == "agentcanvas" and patch.secret is not None:
                    raise InvalidInput("AgentCanvas makes the signing secret of its own signature: use rotate_secret")
                p = webhook_auth.preset(config["preset"]) if config.get("auth") == "preset" else None
                if patch.rotate_secret and p is not None and p.secret == "vendor":
                    raise InvalidInput(f"{p.label} makes this secret: paste the new one as `secret`")
                shown = await self._set_secret(trig.workflow_id, config, patch.secret)
            trig.config = config
        if "environment" in patch.model_fields_set:
            await self.bind(trig, patch.environment)
        if patch.enabled is not None:
            await self.set_enabled(trigger_id, patch.enabled, commit=False)
        await self.s.commit()
        await self.s.refresh(trig)
        return trig, shown

    async def warnings(self, wf_id: str) -> list[str]:
        """What a schedule or webhook of this workflow would hit: a trigger starts runs no person started, so a
        connector that signs in as the starter has no connection to use and its calls fail (N-5); and a model
        whose provider's key is not set fails every run (W033)."""
        row = await self.s.get(WorkflowRow, wf_id)
        return [
            said("trigger.warn.person", name=name) for name in person_connectors(row.draft_ir if row else None)
        ] + await self._model_keys(row)

    async def trigger_warnings(self, trig: Trigger) -> list[str]:
        """What is risky about this trigger in particular: an e-mail, form or app trigger takes text from anyone, so
        a workflow whose AI reads it without a prompt-injection check first can be steered by what is sent; an app
        trigger whose connector or service connection does not work."""
        found: list[str] = []
        if trig.kind == "app":
            from agentcanvas.services import app_triggers

            found = await app_triggers.warnings(self.s, trig)
        instant = trig.kind == "webhook" and bool((trig.config or {}).get("source"))
        if instant:
            from agentcanvas.services import app_triggers

            found = await app_triggers.switched_off(self.s, trig.workflow_id, trig.config["source"]["connector"])
        if trig.kind not in ("email", "form", "app") and not instant:
            return found
        row = await self.s.get(WorkflowRow, trig.workflow_id)
        nodes = [n for n in ((row.draft_ir if row else None) or {}).get("nodes") or [] if not n.get("disabled")]
        types = {str(n.get("type") or "") for n in nodes}
        ai = any(t in AI_STEPS or t.startswith(("agent.", "crewai.")) for t in types)
        if not ai or "guard.injection" in types:
            return found
        return [*found, said("trigger.warn.injection", kind="app" if instant else trig.kind)]

    async def _model_keys(self, row: WorkflowRow | None) -> list[str]:
        """W033 for a trigger: its runs start unattended, so a model with no key fails where nobody sees it."""
        from agentcanvas.services import projects
        from agentcanvas.services.workflows import (
            missing_key_text,
            missing_keys,
            project_default_model,
            with_project_model,
        )

        registry = projects.CURRENT
        if row is None or registry is None or registry.resources_class is not None:  # the demo server: all answer
            return []
        wf = Workflow.model_validate(row.draft_ir)
        wf = with_project_model(wf, await project_default_model(self.s, row.project_id))  # as its runs see it
        found = missing_keys(wf.model_dump(mode="json"), registry.secrets.get(row.project_id, {}))
        return [missing_key_text(str(b.get("name")), m, k, backup) for b, m, k, backup in found]

    async def list(self, wf_id: str) -> list[Trigger]:
        q = select(Trigger).where(Trigger.workflow_id == wf_id).order_by(Trigger.id)
        return list((await self.s.scalars(q)).all())

    async def require(self, trigger_id: str) -> Trigger:
        trig = await self.s.get(Trigger, trigger_id)
        if trig is None:
            raise NotFound(f"trigger '{trigger_id}' not found")
        return trig

    async def delete(self, trigger_id: str) -> None:
        await self.s.delete(await self.require(trigger_id))
        await self.s.commit()

    async def bind(self, trig: Trigger, environment: str | None) -> None:
        """Run what `environment` serves from now on (None: the draft, where that is allowed). Does not commit."""
        if environment is not None:
            trig.deployment_id = (await draft_triggers.bind(self.s, trig.workflow_id, environment)).id
        elif trig.deployment_id is not None:
            await draft_triggers.refuse_new(self.s, await self.project_of(trig), trig.workflow_id)
            trig.deployment_id = None

    async def set_enabled(self, trigger_id: str, enabled: bool, commit: bool = True) -> Trigger:
        trig = await self.require(trigger_id)
        if enabled and not trig.enabled and trig.deployment_id is None:  # it starts running the draft: as a new one
            await draft_triggers.refuse_new(self.s, await self.project_of(trig), trig.workflow_id)
        if enabled and not trig.enabled and trig.kind == "cron":  # what it missed while off is not caught up
            before = (datetime.now(UTC) - timedelta(minutes=1)).strftime(MINUTE)
            trig.last_fired = max(trig.last_fired or before, before)
        if enabled and not trig.enabled and trig.kind == "app":  # likewise: the first poll after starts nothing
            trig.state, trig.polled_at = None, None
        trig.enabled = enabled
        if commit:
            await self.s.commit()
        return trig

    async def listen(self, trigger_id: str, on: bool, now: datetime | None = None) -> Trigger:
        """Keep the next delivery as a sample instead of running it (for up to `LISTEN_FOR`), or stop listening."""
        trig = await self.require(trigger_id)
        if trig.kind not in ("webhook", "email"):
            raise InvalidInput("only webhooks and e-mail triggers receive deliveries")
        trig.listen_until = ((now or datetime.now(UTC)) + LISTEN_FOR) if on else None
        if on:
            trig.sample_enc, trig.sample_at = None, None
        await self.s.commit()
        await self.s.refresh(trig)
        return trig

    async def sample(self, trig: Trigger, now: datetime | None = None) -> dict[str, Any] | None:
        """The delivery "Listen" kept, if it is less than a day old."""
        if not trig.sample_enc or trig.sample_at is None:
            return None
        at = trig.sample_at if trig.sample_at.tzinfo else trig.sample_at.replace(tzinfo=UTC)
        if (now or datetime.now(UTC)) - at > SAMPLE_TTL:
            return None
        f = await self._org_fernet(trig.workflow_id)
        return json.loads(f.decrypt(trig.sample_enc.encode()))

    async def keep_sample(self, trig: Trigger, sample: dict[str, Any], now: datetime) -> bool:
        """Keep a listened-for delivery (once: the listening stops). False when another delivery got there first."""
        f = await self._org_fernet(trig.workflow_id)
        kept = await self.s.execute(
            update(Trigger)
            .where(Trigger.id == trig.id, Trigger.listen_until.is_not(None), Trigger.listen_until > now)
            .values(sample_enc=f.encrypt(json.dumps(sample, default=str).encode()).decode(), sample_at=now,
                    listen_until=None)
        )  # fmt: skip
        await self.s.commit()
        return kept.rowcount == 1  # type: ignore[attr-defined]

    async def verify(
        self, trigger_id: str, body: bytes, signature: str | None, timestamp: str | None, now: float | None = None
    ) -> Trigger:
        """The enabled webhook trigger this delivery is signed for. Every failure, an unknown trigger included,
        is the same 401, so callers cannot probe for trigger ids."""
        refused = Unauthorized(REFUSED)
        trig = await self.s.get(Trigger, trigger_id)
        if trig is None or trig.kind != "webhook" or not trig.enabled or not signature or not timestamp:
            raise refused
        try:
            age = abs((now if now is not None else datetime.now(UTC).timestamp()) - int(timestamp))
        except (ValueError, OverflowError):  # not a number, or hundreds of digits
            raise refused from None
        if trig.config.get("auth", "agentcanvas") != "agentcanvas" or not trig.config.get("secret"):
            raise refused
        secret = await self._decrypt(trig, trig.config["secret"])
        if age > TOLERANCE_S or not _same(sign(secret, body, timestamp), signature.strip()):
            raise refused
        org_id = await ScopeRepo(self.s).org_of("workflow", trig.workflow_id)
        if org_id:  # the signature is checked: from here the database shows this organisation's rows only (F3)
            await rls.scope(self.s, org_id)
        return trig

    async def authenticate(
        self, trigger_id: str, d: Delivery, token: str | None = None, now: float | None = None
    ) -> Accepted:
        """The enabled webhook trigger this delivery proves it is for, however the trigger checks its sender, and
        what identifies the delivery. Every failure, an unknown trigger included, is the same 401."""
        now = now if now is not None else datetime.now(UTC).timestamp()
        refused = Unauthorized(REFUSED)
        trig = await self.s.get(Trigger, trigger_id)
        if trig is None or trig.kind not in ("webhook", "email") or not trig.enabled:
            raise refused
        if trig.kind == "email" and not trig.config.get("auth"):  # a mailbox's trigger is read, never posted to
            raise refused
        auth = trig.config.get("auth", "agentcanvas")
        if (token is not None) != (auth == "token"):  # a secret address only with its token, and the reverse
            raise refused
        p: webhook_auth.Preset | None = None
        own_id: str | None = None
        try:
            if auth == "agentcanvas":
                signature = d.header(SIGNATURE_HEADER)
                await self.verify(trigger_id, d.body, signature, d.header(TIMESTAMP_HEADER), now=now)
                return Accepted(trig, (signature or "").strip(), 2 * TOLERANCE_S)
            if auth == "token":
                if not webhook_auth.same(trig.config.get("token_hash", ""), webhook_auth.hash_token(token or "")):
                    raise Refused("wrong token")
            else:
                p = webhook_auth.preset(trig.config.get("preset", ""))
                if p.scheme == "basic":
                    secret = trig.config.get("password_hash", "")
                else:
                    stored = trig.config.get("secret")
                    if not stored:
                        raise Refused("the app's secret is not set yet")
                    secret = await self._decrypt(trig, stored)
                own_id = webhook_auth.check(p, secret, d, now, trig.config.get("hmac"))
        except (Refused, ValueError, KeyError) as exc:
            log.info("webhook.refused", trigger=trigger_id, reason=str(exc)[:100])
            raise refused from None
        org_id = await ScopeRepo(self.s).org_of("workflow", trig.workflow_id)
        if org_id:  # the sender is checked: from here the database shows this organisation's rows only (F3)
            await rls.scope(self.s, org_id)
        return Accepted(trig, *self._dedup(trig, p, d, own_id), preset=p)

    @staticmethod
    def _dedup(trig: Trigger, p: webhook_auth.Preset | None, d: Delivery, own_id: str | None) -> tuple[str, int]:
        """What makes a redelivery the same delivery, and how long it is remembered: the app's delivery id (a
        header, or one its scheme or its body carries), else an `Idempotency-Key` header when the sender sends one,
        else the body's hash. The app's own id comes first: no signature covers the header, so a copy of a signed
        delivery sent with a new one would count as another delivery."""
        window = p.dedup_window_s if p is not None else 2 * TOLERANCE_S
        sent = d.header(*p.dedup_header) if p is not None and p.dedup_header else None
        if sent:
            return "id:" + sent.strip()[:200], max(window, 86400)
        if own_id:
            return "id:" + own_id[:200], max(window, 86400)
        if p is not None and p.dedup_field:
            try:
                found = webhook_auth.at_path(webhook_auth.parse_body(d, p.form_json_field), p.dedup_field)
            except ValueError:
                found = None
            if isinstance(found, (str, int)) and str(found):
                return f"id:{found}"[:203], max(window, 86400)
        if (key := d.header("Idempotency-Key")) and not (p is not None and p.dedup_header):
            return "id:" + key.strip()[:200], max(window, 86400)
        return "sha256:" + hashlib.sha256(d.body).hexdigest(), window

    async def _decrypt(self, trig: Trigger, stored: str) -> str:
        if stored.startswith(_ORG_KEY):
            f = await self._org_fernet(trig.workflow_id)
            return f.decrypt(stored.removeprefix(_ORG_KEY).encode()).decode()
        return self.keys.legacy.decrypt(stored.encode()).decode()

    async def claim_delivery(self, trig: Trigger, signature: str, window_s: int = 2 * TOLERANCE_S) -> str:
        """Refuse a replay: each delivery starts one run. AgentCanvas's own signature covers the timestamp, so a
        signature is remembered for twice the tolerance (older deliveries are refused as stale); an app's delivery
        id for a day, or as long as the app may send it again. Remembered in the events' dedup table, so every
        replica sees it; returns the claim's id."""
        project_id = await self.s.scalar(select(WorkflowRow.project_id).where(WorkflowRow.id == trig.workflow_id))
        if project_id is None:  # not a replay: there is nothing left to run
            raise NotFound("the workflow of this webhook no longer exists")
        handler = f"webhook:{trig.id}" if window_s == 2 * TOLERANCE_S else f"webhook:{trig.id}:{window_s}s"
        cutoff = datetime.now(UTC) - timedelta(seconds=window_s)
        seen = select(EventDedup.id).where(  # also by a server that remembered it for another time
            EventDedup.project_id == project_id, EventDedup.value == signature.strip(),
            EventDedup.handler.startswith(f"webhook:{trig.id}:", autoescape=True), EventDedup.created_at >= cutoff,
        )  # fmt: skip
        if await self.s.scalar(seen.limit(1)):
            raise Conflict(SEEN)
        await self.s.execute(
            delete(EventDedup).where(
                EventDedup.project_id == project_id, EventDedup.handler == handler, EventDedup.created_at < cutoff
            )
        )
        claim = EventDedup(
            id=new_id("dd"), project_id=project_id, handler=handler, value=signature.strip(), event_id=""
        )
        self.s.add(claim)
        try:
            await self.s.commit()
        except IntegrityError:
            await self.s.rollback()
            raise Conflict(SEEN) from None
        return claim.id

    async def release_delivery(self, claim_id: str) -> None:
        """Forget a claimed delivery whose run did not start, so the sender's retry is accepted."""
        await self.s.execute(delete(EventDedup).where(EventDedup.id == claim_id))
        await self.s.commit()

    async def started(self, trigger_id: str, run_id: str) -> None:
        """Keep the run a trigger last started (and that it started: no error any more)."""
        await self.s.execute(
            update(Trigger).where(Trigger.id == trigger_id).values(last_run_id=run_id, last_error=None, failures=0)
        )
        await self.s.commit()

    async def project_of(self, trig: Trigger) -> str:
        """The project a trigger's workflow belongs to (the workflow id when it no longer exists)."""
        return await self.s.scalar(select(WorkflowRow.project_id).where(WorkflowRow.id == trig.workflow_id)) or (
            trig.workflow_id
        )

    async def target(self, trig: Trigger) -> tuple[Workflow, dict[str, Any]]:
        """The workflow a trigger runs (its deployment's version, or the draft) and `Runner.start` kwargs."""
        from agentcanvas.services.projects import PROJECT_OF

        row = await self.s.get(WorkflowRow, trig.workflow_id)
        if row is None:
            raise NotFound("the trigger's workflow no longer exists")
        PROJECT_OF[row.id] = row.project_id
        if trig.deployment_id:
            dep = await self.s.get(Deployment, trig.deployment_id)
            if dep is None or not dep.active:
                raise InvalidInput("the trigger's deployment is unpublished")
            ver = await self.s.get(WorkflowVersion, dep.version_id)
            assert ver is not None
            from agentcanvas.services import rollout

            # each of its runs starts a conversation: a canary's share of them runs its candidate (AIQ-03)
            wf, version_id = await rollout.serve(self.s, dep, Workflow.model_validate(ver.ir))
            return wf, {"deployment_id": dep.id, "version_id": version_id}
        await draft_triggers.refuse_run(self.s, row.project_id)
        return Workflow.model_validate(row.draft_ir), {}


# ------------------------------------------------------------------------------------------- scheduler ----
FIRE_CONCURRENCY = 8  # cron starts at once per replica


def skipped(exc: RunsHeld) -> str:
    """What a trigger that skipped its run under a hold shows as its last outcome."""
    return f"skipped: {exc.detail}"[:500]


async def mark_skipped(db: Any, trigger_id: str, text: str) -> None:
    """Show a skip as the trigger's last outcome (not a failure: `failures` stays). Never raises."""
    try:
        async with db.sessionmaker() as s:
            await s.execute(update(Trigger).where(Trigger.id == trigger_id).values(last_error=text))
            await s.commit()
    except Exception:
        log.warning("trigger.skip_not_saved", trigger=trigger_id, exc_info=True)


async def note_skipped(db: Any, trig: Trigger, data: dict[str, Any]) -> None:
    """Send `trigger.skipped` for a trigger that did not start its run under a hold (its own session, never raises:
    the event must not turn the skip into a failure)."""
    try:
        async with db.sessionmaker() as s:
            found = (await s.execute(
                select(Project.org_id, Project.id).join(WorkflowRow, WorkflowRow.project_id == Project.id)
                .where(WorkflowRow.id == trig.workflow_id)
            )).first()  # fmt: skip
    except Exception:
        log.warning("trigger.skip_not_sent", trigger=trig.id, exc_info=True)
        return
    if found is not None:
        payload = {"trigger_id": trig.id, "workflow_id": trig.workflow_id, "kind": trig.kind, **data}
        from agentcanvas.services import outbound  # here: outbound -> outbox imports this module

        await outbound.emit_detached(db, found[0], found[1], "trigger.skipped", payload)


def _passing(exc: BaseException) -> bool:
    """A start that may work if tried again soon: the server is restarting (Unavailable), or an error that is not
    the product refusing the run (the database or the network failed). A refusal (the deployment is unpublished,
    the workflow breaks a rule, a spending cap) stays one, and its minute is not retried."""
    return isinstance(exc, Unavailable) or not isinstance(exc, DomainError)


def _rule(trig: Trigger) -> str:
    return f"{trig.config['schedule']} {trig.config.get('timezone') or 'UTC'}"


class CronScheduler:
    """Fires due cron triggers once per minute, across replicas (see module docstring)."""

    def __init__(
        self, db: Any, runner: Any, keyring: Keyring, tick_s: float = 15.0, catchup_s: int = 3600,
        jitter_s: float = 0.0,
    ):  # fmt: skip
        self.db, self.runner, self.keyring, self.tick_s, self.catchup_s = db, runner, keyring, tick_s, catchup_s
        self.jitter_s = jitter_s  # each due start waits up to this long, so a busy minute does not start all at once
        self._task: asyncio.Task | None = None
        # trigger -> (schedule and zone, the last minute this replica looked at): a tick checks the minutes since
        self._seen: dict[str, tuple[str, datetime]] = {}
        # called with (trigger id, why) when a run could not start for good (run_notify: "could not start" alerts)
        self.start_failed_hooks: list[Callable[[str, str], Awaitable[None]]] = []
        # red-team schedules (services/red_teaming.py RedTeamScheduler), polled each tick after the triggers
        self.red_team: Any = None

    def start(self) -> None:
        observability.job_started("cron")
        self._task = asyncio.create_task(self._loop(), name="cron-scheduler")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round("cron"):
                    await self.tick(datetime.now(UTC))
            except Exception:
                log.exception("cron.tick_failed")
            await asyncio.sleep(self.tick_s)

    def _due(self, trig: Trigger, now: datetime) -> datetime | None:
        """The minute `trig` fires for at `now`: the current one when the schedule matches it, else the latest it
        missed since it last fired, within the catch-up window and not before the trigger existed."""
        cron, tz = Cron(trig.config["schedule"]), zone(trig.config.get("timezone"))
        current = now.replace(second=0, microsecond=0)
        if cron.fires_at(current, tz):
            return current
        since = current - timedelta(seconds=self.catchup_s)
        created = trig.created_at.replace(second=0, microsecond=0) - timedelta(minutes=1)
        last = datetime.strptime(trig.last_fired, MINUTE).replace(tzinfo=UTC) if trig.last_fired else None
        seen = self._seen.get(trig.id)
        for floor in (created, last, seen[1] if seen and seen[0] == _rule(trig) else None):
            if floor is not None and floor > since:
                since = floor
        t = current - timedelta(minutes=1)
        while t > since:  # a minute at a time, but only since this replica last looked
            if cron.fires_at(t, tz):
                return t
            t -= timedelta(minutes=1)
        return None

    async def tick(self, now: datetime) -> list[str]:
        """Start the runs due at `now` (up to `FIRE_CONCURRENCY` at once); returns their run ids."""
        due: list[tuple[Trigger, datetime]] = []
        async with self.db.sessionmaker() as s:
            rows = (await s.scalars(select(Trigger).where(Trigger.kind == "cron", Trigger.enabled))).all()
        self._seen = {t.id: self._seen[t.id] for t in rows if t.id in self._seen}  # deleted ones are dropped
        for trig in rows:
            try:  # one schedule that no longer parses must not stop every other trigger
                minute = self._due(trig, now)
            except Exception as exc:  # noqa: BLE001 - also a missing or non-text schedule or time zone
                log.warning("cron.bad_schedule", trigger=trig.id, error=str(exc))
                continue
            if minute is None:
                self._seen[trig.id] = (_rule(trig), now.replace(second=0, microsecond=0))
            else:
                due.append((trig, minute))
        # one at a time, a schedule whose start is slow (a cold framework worker, a busy database) held back every
        # other trigger due that minute
        gate = asyncio.Semaphore(FIRE_CONCURRENCY)
        fired = await asyncio.gather(
            *(self._fire(trig, minute, now, gate) for trig, minute in due), return_exceptions=True
        )
        for (trig, _), outcome in zip(due, fired, strict=True):
            if isinstance(outcome, Exception):  # its minute was not claimed (the claim failed): the next tick tries
                log.warning("cron.claim_failed", trigger=trig.id, error=str(outcome) or type(outcome).__name__)
        if self.red_team is not None:
            try:
                await self.red_team.tick(now)
            except Exception:  # the triggers have run: a red-team failure only waits for the next tick
                log.exception("cron.red_team_failed")
        return [run_id for run_id in fired if isinstance(run_id, str)]

    async def _fire(self, trig: Trigger, due: datetime, now: datetime, gate: asyncio.Semaphore) -> str | None:
        """Claim the trigger's minute and start its run; the run's id, or None when another replica claimed it or the
        start failed. A start that failed for a passing reason (this server is restarting, the database did not
        answer) gives the minute back, so the next tick (here or on another replica) catches it up."""
        async with gate:
            if self.jitter_s:
                await asyncio.sleep(random.uniform(0, self.jitter_s))
            minute, previous, seen = due.strftime(MINUTE), trig.last_fired, self._seen.get(trig.id)
            async with self.db.sessionmaker() as s:
                claimed = await self._claim(s, trig.id, minute)
            self._seen[trig.id] = (_rule(trig), now.replace(second=0, microsecond=0))
            if not claimed:
                return None
            # nothing below holds a connection while the run starts, or while the claim is given back in another task
            try:
                async with self.db.sessionmaker() as s:
                    wf, kw = await TriggerService(s, self.keyring).target(trig)
                h = await self.runner.start(  # the schedule's input is a builder's: any of the project's files
                    wf,
                    input=dict(trig.config.get("input") or {}),
                    origin="trigger",
                    project_files=True,
                    trigger_id=trig.id,
                    **kw,
                )
            except asyncio.CancelledError:  # stopped between the claim and the start (a shutdown)
                await asyncio.shield(self._release(trig.id, minute, previous, seen))
                raise
            except RunsHeld as exc:  # an admin holds new runs: the minute is skipped, not failed (SEC-10)
                log.info("cron.held", trigger=trig.id, minute=minute)
                await mark_skipped(self.db, trig.id, skipped(exc))
                await note_skipped(self.db, trig, {"minute": minute})
                return None
            except Exception as exc:  # noqa: BLE001
                passing = _passing(exc)
                log.warning("cron.failed", trigger=trig.id, error=str(exc), retried=passing)
                if passing:
                    await self._release(trig.id, minute, previous, seen)
                outcome: dict[str, Any] = {
                    "last_error": str(exc)[:500] or type(exc).__name__, "failures": Trigger.failures + 1,
                }  # fmt: skip
                await self._outcome(trig.id, outcome)
                if not passing:  # a refusal, not a restart: tell who asked to hear of it
                    for hook in self.start_failed_hooks:
                        await hook(trig.id, str(exc)[:500] or type(exc).__name__)
                return None
        log.info("cron.fired", trigger=trig.id, run=h.run_id, minute=minute)
        await self._outcome(trig.id, {"last_run_id": h.run_id, "last_error": None, "failures": 0})
        return h.run_id

    async def _release(
        self, trigger_id: str, minute: str, previous: str | None, seen: tuple[str, datetime] | None
    ) -> None:
        """Give a claimed minute back (only if no later one was claimed meanwhile), and let this replica look at it
        again. Its own session: the firing's may hold a failed transaction."""
        if seen is None:
            self._seen.pop(trigger_id, None)
        else:
            self._seen[trigger_id] = seen
        try:
            async with self.db.sessionmaker() as s:
                await s.execute(
                    update(Trigger)
                    .where(Trigger.id == trigger_id, Trigger.last_fired == minute)
                    .values(last_fired=previous)
                )
                await s.commit()
        except Exception:  # the minute stays claimed: lost, as before, but said
            log.warning("cron.release_failed", trigger=trigger_id, minute=minute, exc_info=True)

    async def _outcome(self, trigger_id: str, values: dict[str, Any]) -> None:
        """Keep how the trigger's last start went, for the trigger list: a schedule that keeps failing is seen, not
        only logged. Its own session: the scheduler's may hold a failed transaction."""
        try:
            async with self.db.sessionmaker() as s:
                await s.execute(update(Trigger).where(Trigger.id == trigger_id).values(**values))
                await s.commit()
        except Exception:  # the run started (or not) whatever this says
            log.warning("cron.outcome_not_saved", trigger=trigger_id, exc_info=True)

    @staticmethod
    async def _claim(s: AsyncSession, trigger_id: str, minute: str) -> bool:
        """True for exactly one scheduler per trigger and minute, however many replicas tick."""
        claimed = await s.execute(
            update(Trigger)
            .where(Trigger.id == trigger_id, or_(Trigger.last_fired.is_(None), Trigger.last_fired < minute))
            .values(last_fired=minute)
        )
        await s.commit()
        return claimed.rowcount == 1  # type: ignore[attr-defined]
