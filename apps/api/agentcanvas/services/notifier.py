"""Approval notifications (E-6): tell the people who may decide an Inbox item that it waits, and when it expires.

An organisation's admin chooses the channels (Settings > Organisation > Notifications, `OrgNotifier`): e-mail through
the server's SMTP server (`AGENTCANVAS_SMTP_*`), a Slack incoming webhook, a Microsoft Teams workflow webhook, and a
webhook of their own whose requests are signed like webhook triggers (`X-AgentCanvas-Signature: sha256=<HMAC of
"<timestamp>." + body>`). The addresses and the signing secret are encrypted with the organisation's data key. A new
organisation starts with e-mail on (`db.models.new_org_notifier`).

A person may ask for the e-mail themselves, without an admin (`preferences.approval_email`, Settings > You > My
notices): the channel `personal` then writes to those of an item's deciders who asked and whom the organisation's own
e-mail does not already reach.

Every API server runs the job. A tick first announces new Inbox items: it claims each one with a conditional update
(`interrupt_task.noticed`, set only where it is still NULL), so one server wins whatever the number of servers, and in
the same transaction writes one outbox row (`ApprovalNotice`) per channel. Then it sends the outbox rows that are due,
each claimed the same way for a lease, and retries a failure with backoff until it gives up after `MAX_ATTEMPTS`; a
server that dies mid-send leaves the row to be sent again after the lease. Outcomes are counted in
`agentcanvas_approval_notifications_total{channel, outcome}`.

A message names the workflow, the project, the step, who may decide and when the item expires, with a link to the
Inbox; never what the run asks (it can hold personal data). Draft runs a person starts in the editor are not
announced unless their step names who decides them: that person is watching the run. Test and evaluation runs never.

With the organisation's Approve and Deny links on (`OrgNotifier.actions`, services/approval_links.py), an approval's
e-mail goes to each person on their own, with links bound to them (one e-mail to all of them, with links that open the
Inbox, where no link may decide without a sign-in); Slack gets the links as buttons and the webhook as
`actions`, there links that open the item in the Inbox (a channel is not a person).

An announced item still waiting `AGENTCANVAS_APPROVAL_REMINDER_HOURS` before it expires or escalates is announced
once more (event "reminder"), claimed like the announcement (`interrupt_task.reminded_at`); an escalation clears the
claim, so the item's new deadline gets a reminder of its own.
"""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import smtplib
import socket
import ssl
import time
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlsplit

from prometheus_client import Counter
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n, observability
from agentcanvas.adapters.langchain.actions import ascii_address, stamp
from agentcanvas.db.models import (
    ApprovalNotice,
    AppUser,
    AuditLog,
    InterruptTask,
    Membership,
    Organization,
    OrgNotifier,
    Project,
    Run,
    ScimGroup,
    ScimGroupMember,
    Thread,
    WorkflowRow,
)
from agentcanvas.db.repositories import AuditRepo, has_signed_in
from agentcanvas.errors import InvalidInput
from agentcanvas.ids import new_id
from agentcanvas.log import get_logger
from agentcanvas.security.addresses import answering, is_metadata, is_public
from agentcanvas.security.kms import Keyring
from agentcanvas.services import approval_links, outbound, project_access
from agentcanvas.services.approvers import ROLES, Approvers, starters
from agentcanvas.services.triggers import sign
from agentcanvas.settings import Settings

log = get_logger(__name__)

NOTICES = Counter(
    "agentcanvas_approval_notifications_total",
    "Approval notifications by channel and outcome (sent, retry, failed, dropped: decided before it was sent)",
    ["channel", "outcome"],
)
ESCALATED = Counter(
    "agentcanvas_approvals_escalated_total",
    "Inbox items handed to their step's escalation role: nobody decided in time",
)
CHANNELS = ("email", "slack", "teams", "webhook")
PERSONAL = "personal"  # an e-mail to the deciders who asked for one themselves
MAX_ATTEMPTS = 6
BACKOFF_S = (30, 120, 600, 1800, 7200)  # after the 1st, 2nd... failed attempt
LEASE_S = 120  # a claimed notice not finished by then (its server died) is sent again
BATCH = 100
SENDS_AT_ONCE = 8
MAX_RECIPIENTS = 100
MAX_EMAIL_TO = 20
TIMEOUT_S = 10.0
SLACK_HOSTS = ("hooks.slack.com", "hooks.slack-gov.com")
SECRET_MIN = 24


class DeliveryError(Exception):
    """A channel refused or could not take a notification; the text is safe to store (no addresses with tokens)."""


# ------------------------------------------------------------------------------------------- configuration ---
@dataclass
class Channels:
    """An organisation's notification settings, decrypted."""

    email: bool = False
    email_to: list[str] = field(default_factory=list)
    slack_url: str | None = None
    teams_url: str | None = None
    webhook_url: str | None = None
    webhook_secret: str | None = None
    actions: bool = False  # Approve and Deny links
    decide_by_link: bool = True  # a link e-mailed to a person decides (else every link opens the Inbox)

    def enabled(self, smtp: bool, teams: bool = False) -> list[str]:
        """The channels that are on; `teams` for a caller that writes Teams messages (release requests do not)."""
        on = {
            "email": self.email and smtp, "slack": bool(self.slack_url), "teams": teams and bool(self.teams_url),
            "webhook": bool(self.webhook_url and self.webhook_secret),
        }  # fmt: skip
        return [c for c in CHANNELS if on[c]]


def channels_on(row: OrgNotifier, smtp: bool) -> list[str]:
    """The channels an organisation has on, from its columns alone (nothing to decrypt)."""
    on = {"email": row.email and smtp, "slack": row.slack_url is not None, "teams": row.teams_url is not None,
          "webhook": bool(row.webhook_url) and row.webhook_secret is not None}  # fmt: skip
    return [c for c in CHANNELS if on[c]]


def smtp_ready(settings: Settings) -> bool:
    return bool(settings.smtp_host and settings.smtp_from)


async def load(session: AsyncSession, keyring: Keyring, org_id: str) -> Channels | None:
    row = await session.get(OrgNotifier, org_id)
    if row is None:
        return None
    f = await keyring.fernet(session, org_id) if row.slack_url or row.teams_url or row.webhook_secret else None
    return Channels(
        email=row.email, email_to=list(row.email_to or []), webhook_url=row.webhook_url, actions=row.actions,
        slack_url=f.decrypt(row.slack_url).decode() if f and row.slack_url else None,
        teams_url=f.decrypt(row.teams_url).decode() if f and row.teams_url else None,
        webhook_secret=f.decrypt(row.webhook_secret).decode() if f and row.webhook_secret else None,
    )  # fmt: skip


def check_slack_url(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or parts.hostname not in SLACK_HOSTS or not parts.path.startswith("/services/"):
        raise InvalidInput("a Slack incoming webhook address looks like https://hooks.slack.com/services/…")
    return url.strip()


def check_teams_url(url: str) -> str:
    from agentcanvas.adapters.langchain.actions import TEAMS_HOSTS, _host_allowed

    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not _host_allowed(parts.hostname or "", TEAMS_HOSTS):
        raise InvalidInput(
            "a Teams workflow webhook address looks like https://….logic.azure.com/workflows/… or "
            "https://….api.powerplatform.com/…: in Teams, add the workflow “Post to a channel when a webhook request "
            "is received” and copy its address"
        )
    return url.strip()


def private_allowed(settings: Any) -> bool:
    """Whether webhooks may go to private addresses: the operator's AGENTCANVAS_NOTIFY_ALLOW_PRIVATE, never in the
    hosted edition, whose private network is the operator's, not a tenant's."""
    return bool(settings.notify_allow_private) and settings.edition != "hosted"


def check_webhook_url(url: str, allow_private: bool) -> str:
    """The address's form, and its host when it is written as an IP address; a name is checked when it is called
    (each call resolves it again and connects to the address it checked)."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise InvalidInput("the webhook needs an http(s) address")
    if parts.scheme == "http" and not allow_private:
        raise InvalidInput("the webhook needs an https address")
    if parts.username or parts.password:
        raise InvalidInput("put no user name or password in the webhook's address: it is signed instead")
    if _is_ip(parts.hostname):
        try:
            _allowed(parts.hostname, parts.hostname, allow_private)
        except DeliveryError as exc:
            raise InvalidInput(str(exc)) from None
    return url.strip()


def new_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


# ------------------------------------------------------------------------------------------------ messages ---
@dataclass
class Notice:
    """What a notification says about one Inbox item."""

    interrupt_id: str
    event: str  # waiting | escalated | reminder
    kind: str  # approval | tool_approval | input
    org_id: str
    project_id: str
    project_name: str
    workflow_id: str
    workflow_name: str
    step: str
    thread_id: str
    run_id: str
    deciders: str
    created_at: datetime
    expires_at: datetime | None
    link: str
    escalates_at: datetime | None = None  # when nobody deciding sends it to `escalate_to`
    escalate_to: str | None = None
    item_expires: datetime | None = None  # when it expires, escalating first or not: its links' end
    sample: bool = False  # the test notification: no item to decide
    locale: str = "en"  # the organisation's language (HELP-12)

    @property
    def decidable(self) -> bool:
        """A button can decide it (an approval; a question needs an answer written in the Inbox)."""
        return self.kind in approval_links.KINDS and not self.sample

    @property
    def subject(self) -> str:
        return _one_line(
            i18n.t("notice.subject", self.locale, kind=self.kind, event=self.event, workflow=self.workflow_name,
                   step=self.step)
        )  # fmt: skip

    @property
    def text(self) -> str:
        return self.body()

    def body(self, links: Links | None = None) -> str:
        """The message; with `links`, Approve and Deny before the Inbox link (always the last line)."""
        loc = self.locale
        lines = [
            *([i18n.t("notice.reminder", loc)] if self.event == "reminder" else []),
            i18n.t("notice.waiting", loc, workflow=self.workflow_name, project=self.project_name, kind=self.kind,
                   step=self.step),
            *([i18n.t("notice.escalated", loc)] if self.event == "escalated" else []),
            i18n.t("notice.deciders", loc, who=self.deciders),
            i18n.t("notice.escalates", loc, when=i18n.when(self.escalates_at, loc), role=self.escalate_to)
            if self.escalates_at
            else i18n.t("notice.expires", loc, when=i18n.when(self.expires_at, loc))
            if self.expires_at
            else i18n.t("notice.waits", loc),
            *(links.lines(loc) if links else []),
            i18n.t("notice.open", loc, link=self.link),
        ]  # fmt: skip
        return "\n".join(lines) + "\n"

    def payload(self, notice_id: str, links: Links | None = None) -> dict[str, Any]:
        return {
            **({"actions": {"approve": links.approve, "deny": links.deny}} if links else {}),
            "type": f"approval.{self.event}", "id": notice_id, "interrupt_id": self.interrupt_id, "kind": self.kind,
            "organisation_id": self.org_id, "project": {"id": self.project_id, "name": self.project_name},
            "workflow": {"id": self.workflow_id, "name": self.workflow_name}, "step": self.step,
            "thread_id": self.thread_id, "run_id": self.run_id, "deciders": self.deciders,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "escalates_at": self.escalates_at.isoformat() if self.escalates_at else None,
            "escalate_to": self.escalate_to if self.escalates_at else None, "url": self.link,
        }  # fmt: skip


@dataclass(frozen=True)
class Links:
    """An item's Approve and Deny links for one recipient (`personal`) or for a channel."""

    approve: str
    deny: str
    expires: datetime
    personal: bool

    def lines(self, locale: str = "en") -> list[str]:
        how = "links.personal" if self.personal else "links.channel"
        return [
            i18n.t("links.approve", locale, link=self.approve), i18n.t("links.deny", locale, link=self.deny),
            i18n.t(how, locale, when=i18n.when(self.expires, locale)),
        ]  # fmt: skip


def _one_line(text: str) -> str:
    return " ".join(text.split())[:250]


def slack_escape(text: str) -> str:
    """Names someone typed cannot mention @channel or make links in Slack."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def slack_body(n: Notice, links: Links | None = None) -> dict[str, Any]:
    lines = [slack_escape(line) for line in n.text.strip().splitlines()[:-1]]
    head = {"type": "section", "text": {"type": "mrkdwn", "text": f"*{slack_escape(n.subject)}*\n" + "\n".join(lines)}}
    loc = n.locale
    if links is None:
        inbox = f"<{n.link}|{i18n.t('slack.openInbox', loc)}>"
        return {"text": slack_escape(n.subject), "blocks": [
            head, {"type": "section", "text": {"type": "mrkdwn", "text": inbox}},
        ]}  # fmt: skip
    # link buttons (no Slack app needed): each opens AgentCanvas, where the person signs in and confirms
    buttons = [
        {"type": "button", "action_id": "approve", "style": "primary", "url": links.approve,
         "text": {"type": "plain_text", "text": i18n.t("slack.approve", loc)}},
        {"type": "button", "action_id": "deny", "style": "danger", "url": links.deny,
         "text": {"type": "plain_text", "text": i18n.t("slack.deny", loc)}},
        {"type": "button", "action_id": "open", "url": n.link,
         "text": {"type": "plain_text", "text": i18n.t("slack.open", loc)}},
    ]  # fmt: skip
    note = i18n.t("slack.note", loc, when=i18n.when(links.expires, loc))
    context = {"type": "context", "elements": [{"type": "plain_text", "text": note}]}
    return {"text": slack_escape(n.subject), "blocks": [head, {"type": "actions", "elements": buttons}, context]}


def teams_card(subject: str, lines: list[str], links: list[tuple[str, str]]) -> dict[str, Any]:
    """A Teams message: an Adaptive Card with a heading, a paragraph a line and a button a link (label, address). Plain
    text blocks: names someone typed cannot mention people or make links."""
    body = [{"type": "TextBlock", "text": _plain(subject), "weight": "Bolder", "size": "Medium", "wrap": True}]
    body += [{"type": "TextBlock", "text": _plain(line), "wrap": True} for line in lines]
    card = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard", "version": "1.4",
        "body": body, "actions": [{"type": "Action.OpenUrl", "title": title, "url": url} for title, url in links],
    }  # fmt: skip
    return {"type": "message", "attachments": [
        {"contentType": "application/vnd.microsoft.card.adaptive", "content": card},
    ]}  # fmt: skip


def _plain(text: str) -> str:
    """Text a card shows as it is: Teams reads Markdown links and emphasis in a TextBlock."""
    return re.sub(r"([\\\[\]*_`~])", r"\\\1", text)


def teams_body(n: Notice, links: Links | None = None) -> dict[str, Any]:
    loc = n.locale
    lines = n.text.strip().splitlines()[:-1]
    if links is None:
        return teams_card(n.subject, lines, [(i18n.t("slack.openInbox", loc), n.link)])
    lines.append(i18n.t("slack.note", loc, when=i18n.when(links.expires, loc)))
    return teams_card(n.subject, lines, [
        (i18n.t("slack.approve", loc), links.approve), (i18n.t("slack.deny", loc), links.deny),
        (i18n.t("slack.open", loc), n.link),
    ])  # fmt: skip


# ------------------------------------------------------------------------------------------------ delivery ---
def _is_ip(host: str) -> bool:
    try:
        socket.inet_pton(socket.AF_INET6 if ":" in host else socket.AF_INET, host.strip("[]"))
    except OSError:
        return False
    return True


def _allowed(host: str, address: str, allow_private: bool) -> None:
    if is_metadata(address):
        raise DeliveryError(f"'{host}' resolves to a link-local or metadata address; refused")
    if not allow_private and not is_public(address):
        raise DeliveryError(f"'{host}' resolves to a private or internal address; refused")


async def _address(host: str, port: int, allow_private: bool) -> str:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise DeliveryError(f"cannot resolve '{host}'") from None
    answers = [str(i[4][0]) for i in infos]
    for a in answers:
        _allowed(host, a, allow_private)
    if not answers:
        raise DeliveryError(f"'{host}' does not resolve")
    return await answering(answers, port)


async def post(url: str, body: bytes, headers: dict[str, str], allow_private: bool, transport: Any = None) -> None:
    """POST to an address checked the moment it is called: the name is resolved here, every answer must be allowed,
    and the request goes to the address that was checked (TLS still checks the name). Redirects are not followed."""
    import httpx

    parts = urlsplit(url)
    host = parts.hostname or ""
    target, extensions = url, {}
    if transport is None:  # tests answer from a mock transport
        port = parts.port or (443 if parts.scheme == "https" else 80)
        ip = await _address(host, port, allow_private)
        headers = {**headers, "Host": parts.netloc.rsplit("@", 1)[-1]}
        extensions["sni_hostname"] = host
        target = parts._replace(netloc=f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}").geturl()
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport, follow_redirects=False) as client:
            r = await client.post(target, content=body, headers=headers, extensions=extensions or None)
    except httpx.HTTPError as exc:
        raise DeliveryError(f"{host}: {type(exc).__name__}") from None
    if not 200 <= r.status_code < 300:
        raise DeliveryError(f"{host} answered HTTP {r.status_code}")


def send_email(settings: Settings, to: list[str], subject: str, text: str) -> None:
    """One message to every recipient, each in Bcc (they do not see one another), through the server's SMTP server.
    Blocking: run it in a thread."""
    if not (settings.smtp_host and settings.smtp_from):
        raise DeliveryError("the server has no mail server (AGENTCANVAS_SMTP_HOST and AGENTCANVAS_SMTP_FROM)")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, "undisclosed-recipients:;", _one_line(subject)
    stamp(msg, settings.smtp_from)
    msg["Auto-Submitted"] = "auto-generated"  # no out-of-office reply to it, and no e-mail trigger runs it
    msg.set_content(text)
    context = ssl.create_default_context()
    try:
        if settings.smtp_security == "tls":
            server: smtplib.SMTP = smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_S, context=context
            )
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_S)
        with server:
            if settings.smtp_security == "starttls":
                server.starttls(context=context)
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password or "")
            server.send_message(msg, to_addrs=[_deliverable(a) for a in to])
    except (OSError, smtplib.SMTPException) as exc:
        raise DeliveryError(f"the mail server: {type(exc).__name__}: {str(exc)[:200]}") from None


def _deliverable(address: str) -> str:
    try:
        return ascii_address(address)
    except ValueError:  # the mail server says what is wrong with it
        return address


Mailer = Callable[[Settings, list[str], str, str], None]


# ---------------------------------------------------------------------------------------------- escalation ---
async def escalate(s: AsyncSession, items: list[tuple[str, str, str]], now: datetime, smtp: bool) -> int:
    """Hand each Inbox item (id, role, why) to its step's escalation role: members with that role may decide it too
    and its expiry counts from now. Claimed with a conditional update, so one server escalates it once, whatever the
    number of servers and jobs (the notifier at the step's own time, retention at the expiry); the item is audited
    and its "escalated" notifications queued in the same transaction, which the caller commits. Returns how many."""
    n = 0
    for interrupt_id, role, why in items:
        res = await s.execute(
            update(InterruptTask)
            .where(
                InterruptTask.id == interrupt_id,
                InterruptTask.status == "pending",
                InterruptTask.escalated_at.is_(None),
            )
            .values(assignee_role=role, escalated_at=now, escalate_at=None, reminded_at=None)
        )
        if res.rowcount != 1:  # type: ignore[attr-defined]
            continue  # decided meanwhile, or another server escalated it
        q = (
            select(Project.org_id)
            .join(WorkflowRow, WorkflowRow.project_id == Project.id)
            .join(Thread, Thread.workflow_id == WorkflowRow.id)
            .join(InterruptTask, InterruptTask.thread_id == Thread.id)
            .where(InterruptTask.id == interrupt_id)
        )
        org_id = await s.scalar(q)
        if org_id is None:
            continue
        escalated = AuditLog(org_id=org_id, action="approval_escalated", target=f"interrupt_id={interrupt_id}",
                             detail={"role": role, "why": why})  # fmt: skip
        await AuditRepo(s).add(escalated, commit=False)  # in the caller's transaction, with the claim
        on = (await org_channels(s, {org_id}, smtp)).get(org_id, [])
        NotifierJob._queue(s, org_id, interrupt_id, "escalated", on, now)
        log.info("notifier.escalated", interrupt_id=interrupt_id, role=role, why=why)
        n += 1
    ESCALATED.inc(n)
    return n


# -------------------------------------------------------------------------------------------------- people ---
def _asked() -> Any:
    """People who asked to be told of what waits for them (`preferences.approval_email`)."""
    return AppUser.preferences["approval_email"].as_boolean().is_(True)


async def asked_to_be_told(session: AsyncSession, user_ids: list[str]) -> set[str]:
    """Those of `user_ids` who asked for an e-mail when something waits for them, and have an address."""
    if not user_ids:
        return set()
    q = select(AppUser.id).where(AppUser.id.in_(user_ids), AppUser.email != "", _asked())
    return set((await session.scalars(q)).all())


async def org_channels(session: AsyncSession, org_ids: set[str], smtp: bool) -> dict[str, list[str]]:
    """Each organisation's channels for a waiting item: those it has on, and `personal` when a member asked for the
    e-mail and the organisation's own does not go to everyone who may decide."""
    if not org_ids:
        return {}
    found = await session.scalars(select(OrgNotifier).where(OrgNotifier.org_id.in_(org_ids)))
    rows = {row.org_id: row for row in found.all()}
    out = {org_id: channels_on(rows[org_id], smtp) if org_id in rows else [] for org_id in org_ids}
    if not smtp:
        return out
    q = (
        select(Membership.org_id)
        .join(AppUser, AppUser.id == Membership.user_id)
        .where(Membership.org_id.in_(org_ids), Membership.accepted.is_(True), Membership.suspended.is_(False), _asked())
        .distinct()
    )
    for org_id in (await session.scalars(q)).all():
        if "email" not in out[org_id] or rows[org_id].email_to:
            out[org_id].append(PERSONAL)
    return out


async def deciders_of(
    session: AsyncSession,
    org_id: str,
    policy: Approvers,
    assignee_role: str | None,
    started: Collection[str],
    project_id: str | None = None,
) -> list[str]:
    """The user ids of the organisation's active members who may decide an item: those it names (with the role it
    was escalated to), else every member with the reviewer role or above. Of `project_id`'s, only those who see the
    project, by their role there (services/project_access.py): a private project's item is not sent to the rest.
    Nobody who is invited but has not signed in yet."""
    if project_id is not None:
        roles = await project_access.member_roles(session, org_id, project_id)
    else:
        found = await session.execute(
            select(Membership.user_id, Membership.role)
            .join(AppUser, AppUser.id == Membership.user_id)
            .where(Membership.org_id == org_id, Membership.accepted.is_(True), Membership.suspended.is_(False))
            .where(has_signed_in())
        )
        roles = dict(found.tuples().all())
    wanted = [*policy.roles, *([assignee_role] if assignee_role else [])] if policy.named else list(ROLES)
    ids = {uid for uid, role in roles.items() if role in wanted}
    if policy.named and policy.people:
        people = {p.strip().lower() for p in policy.people}
        q = select(AppUser.id).where(AppUser.id.in_(list(roles)), func.lower(AppUser.email).in_(people))
        ids |= set((await session.scalars(q)).all())
    if policy.named and policy.groups:
        groups = {g.casefold() for g in policy.groups}
        q = (
            select(ScimGroupMember.user_id, ScimGroup.display_name)
            .join(ScimGroup, ScimGroup.id == ScimGroupMember.group_id)
            .where(ScimGroup.org_id == org_id)
        )
        ids |= {uid for uid, name in (await session.execute(q)).all() if name.casefold() in groups and uid in roles}
    if policy.not_initiator:
        ids -= set(started)
    return sorted(ids)


# ----------------------------------------------------------------------------------------------------- job ---
class NotifierJob:
    def __init__(self, db: Any, keyring: Keyring, settings: Settings):
        self.db, self.keyring, self.settings = db, keyring, settings
        self.transport: Any = None  # tests: an httpx mock transport
        self.mailer: Mailer = send_email
        # other notifications sent through the same channels, each a round of this loop (weekly run digests)
        self.rounds: list[Callable[[datetime], Awaitable[int]]] = []
        self._task: asyncio.Task | None = None

    @property
    def base_url(self) -> str:
        return (self.settings.public_url or next(iter(self.settings.cors_origins), "")).rstrip("/")

    def start(self) -> None:
        observability.job_started("notifier")
        self._task = asyncio.create_task(self._loop(), name="notifier")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round("notifier"):
                    await self.tick(datetime.now(UTC))
            except Exception:
                log.exception("notifier.tick_failed")
            await asyncio.sleep(self.settings.notify_interval_s)

    async def tick(self, now: datetime) -> int:
        """Escalate what waited past its step's own time, announce new Inbox items and send what is due; returns
        the notifications sent."""
        await self.escalate_due(now)
        await self.announce(now)
        await self.remind(now)
        sent = await self.deliver(now)
        for more in self.rounds:
            try:
                sent += await more(now)
            except Exception:  # approvals still go out when another kind of notification fails
                log.exception("notifier.round_failed", round=getattr(more, "__qualname__", "?"))
        return sent

    async def escalate_due(self, now: datetime) -> int:
        """Escalate the items whose step's "escalate after" ran out (an escalation at the approval expiry is the
        retention job's). Returns how many."""
        async with self.db.sessionmaker() as s:
            q = (
                select(InterruptTask.id, InterruptTask.approvers)
                .where(
                    InterruptTask.status == "pending",
                    InterruptTask.escalate_at <= now,
                    InterruptTask.escalated_at.is_(None),
                )
                .order_by(InterruptTask.escalate_at, InterruptTask.id)
                .limit(BATCH)
            )
            items = []
            for interrupt_id, stored in (await s.execute(q)).all():
                policy = Approvers.of(stored)
                if policy.escalate_to:
                    why = f"nobody decided within {policy.escalate_after_hours} hours"
                    items.append((interrupt_id, policy.escalate_to, why))
            n = await escalate(s, items, now, smtp_ready(self.settings))
            await s.commit()
        return n

    def deadline(self, item: InterruptTask) -> datetime | None:
        """When an item escalates, else expires (None: it waits until someone decides it), as its messages say."""
        days = self.settings.approval_expiry_days
        expires = (item.escalated_at or item.created_at) + timedelta(days=days) if days > 0 else None
        if item.escalated_at or not Approvers.of(item.approvers).escalate_to:
            return expires
        return item.escalate_at or expires

    # ------------------------------------------------------------------------------------------ announce ---
    async def announce(self, now: datetime) -> int:
        """Claim each Inbox item not announced yet and queue one notification per channel of its organisation.
        Returns the notifications queued."""
        smtp = smtp_ready(self.settings)
        async with self.db.sessionmaker() as s:
            q = (
                select(
                    InterruptTask.id,
                    InterruptTask.approvers,
                    Thread.deployment_id,
                    Run.origin,
                    Project.org_id,
                    Project.id.label("project_id"),
                    InterruptTask.kind,
                    InterruptTask.thread_id,
                    InterruptTask.run_id,
                )
                .join(Thread, Thread.id == InterruptTask.thread_id)
                .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
                .join(Project, Project.id == WorkflowRow.project_id)
                .outerjoin(Run, Run.id == InterruptTask.run_id)
                .where(InterruptTask.status == "pending", InterruptTask.noticed.is_(None))
                .order_by(InterruptTask.created_at, InterruptTask.id)  # every server locks rows in the same order
                .limit(BATCH)
            )
            rows = (await s.execute(q)).all()
            configs = await org_channels(s, {r.org_id for r in rows}, smtp)
            queued = 0
            for r in rows:
                channels = configs.get(r.org_id, [])
                quiet = r.origin in ("test", "eval", "shadow") or (
                    r.deployment_id is None and r.origin in ("user", None) and not Approvers.of(r.approvers).routed
                )
                state = "quiet" if quiet else "waiting" if channels else "off"
                claimed = await s.execute(
                    update(InterruptTask)
                    .where(InterruptTask.id == r.id, InterruptTask.noticed.is_(None))
                    .values(noticed=state)
                )
                if claimed.rowcount != 1:  # type: ignore[attr-defined]
                    continue  # another server announced it
                if r.kind != "timer" and r.origin not in ("test", "eval", "shadow"):  # the organisation's webhooks
                    data = {"interrupt_id": r.id, "kind": r.kind, "thread_id": r.thread_id, "run_id": r.run_id,
                            "deployment_id": r.deployment_id}  # fmt: skip
                    await outbound.emit(s, r.org_id, r.project_id, "approval.requested", data)
                if state != "waiting":
                    continue
                queued += self._queue(s, r.org_id, r.id, "waiting", channels, now)
            await s.commit()
        return queued

    async def remind(self, now: datetime) -> int:
        """Claim the reminder of each announced item that is due one (its deadline is within the reminder hours) and
        queue it on the organisation's channels. An item whose whole wait is shorter than twice the reminder hours,
        or whose deadline passed already, is claimed without a reminder. Returns the notifications queued."""
        lead_h = self.settings.approval_reminder_hours
        if lead_h <= 0:
            return 0
        lead, days = timedelta(hours=lead_h), self.settings.approval_expiry_days
        near = [InterruptTask.escalate_at <= now + lead]  # its step's own escalation time
        if days > 0:  # else its expiry (or an escalation then)
            start = func.coalesce(InterruptTask.escalated_at, InterruptTask.created_at)
            near.append(InterruptTask.escalate_at.is_(None) & (start <= now + lead - timedelta(days=days)))
        smtp = smtp_ready(self.settings)
        async with self.db.sessionmaker() as s:
            q = (
                select(InterruptTask, Project.org_id)
                .join(Thread, Thread.id == InterruptTask.thread_id)
                .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
                .join(Project, Project.id == WorkflowRow.project_id)
                .where(
                    InterruptTask.status == "pending",
                    InterruptTask.noticed == "waiting",
                    InterruptTask.reminded_at.is_(None),
                    or_(*near),
                )
                .order_by(InterruptTask.created_at, InterruptTask.id)
                .limit(BATCH)
            )
            rows = (await s.execute(q)).all()
            configs = await org_channels(s, {org_id for _, org_id in rows}, smtp)
            queued = 0
            for item, org_id in rows:
                due = self.deadline(item)
                if due is None or due - lead > now:
                    continue  # not yet (an escalation at the expiry instead of its own time)
                start = item.escalated_at or item.created_at
                worth = due > now and due - lead - start >= lead  # not a moment after its first message
                claimed = await s.execute(
                    update(InterruptTask)
                    .where(
                        InterruptTask.id == item.id,
                        InterruptTask.status == "pending",
                        InterruptTask.reminded_at.is_(None),
                    )
                    .values(reminded_at=now)
                )
                if claimed.rowcount == 1 and worth:  # type: ignore[attr-defined]
                    queued += self._queue(s, org_id, item.id, "reminder", configs.get(org_id, []), now)
            await s.commit()
        return queued

    @staticmethod
    def _queue(s: AsyncSession, org_id: str, interrupt_id: str, event: str, channels: list[str], now: datetime) -> int:
        for channel in channels:
            s.add(
                ApprovalNotice(
                    id=new_id("ntc"), org_id=org_id, interrupt_id=interrupt_id, event=event, channel=channel,
                    next_at=now,
                )
            )  # fmt: skip
        return len(channels)

    # ------------------------------------------------------------------------------------------- deliver ---
    async def deliver(self, now: datetime) -> int:
        """Send the notifications that are due, each claimed for a lease first; returns how many were sent."""
        async with self.db.sessionmaker() as s:
            due = (ApprovalNotice.status == "pending", ApprovalNotice.next_at <= now)
            q = select(ApprovalNotice.id).where(*due).order_by(ApprovalNotice.next_at, ApprovalNotice.id).limit(BATCH)
            ids = list(await s.scalars(q))
            mine: list[str] = []
            for notice_id in ids:
                res = await s.execute(
                    update(ApprovalNotice)
                    .where(ApprovalNotice.id == notice_id, *due)
                    .values(next_at=now + timedelta(seconds=LEASE_S), attempts=ApprovalNotice.attempts + 1)
                )
                if res.rowcount == 1:  # type: ignore[attr-defined]
                    mine.append(notice_id)
            await s.commit()
        gate = asyncio.Semaphore(SENDS_AT_ONCE)

        async def one(notice_id: str) -> bool:
            async with gate:
                return await self._send(notice_id, now)

        return sum(await asyncio.gather(*(one(i) for i in mine)))

    async def _send(self, notice_id: str, now: datetime) -> bool:
        async with self.db.sessionmaker() as s:
            row = await s.get(ApprovalNotice, notice_id)
            if row is None:
                return False
            channel, attempts = row.channel, row.attempts
            notice = await self.notice(s, row.interrupt_id, row.event)
            channels = await load(s, self.keyring, row.org_id)
            if channels is not None and channels.actions:  # what its links may do now (AGENTCANVAS_APPROVAL_LINKS)
                own = await s.scalar(select(Organization.settings).where(Organization.id == row.org_id))
                channels.actions = approval_links.level(self.settings, own) != approval_links.OFF
                channels.decide_by_link = approval_links.why_sign_in(self.settings, own) is None
            to: list[tuple[str, str | None]] = []
            if channel == "email":
                to = await self._recipients(s, row.interrupt_id, row.org_id, channels, row.event)
            elif channel == PERSONAL:
                to = await self._who_asked(s, row.interrupt_id, row.org_id, channels, row.event)
        outcome, error = "sent", None
        if notice is None or (channel == PERSONAL and not to):
            outcome = "dropped"  # decided, expired or deleted before it was sent, or no decider asked: nothing to tell
        else:
            try:
                await self._deliver(channel, notice, notice_id, channels, to)
            except DeliveryError as exc:
                error = str(exc)
            except Exception as exc:  # a channel's failure must not stop the others
                error = f"{type(exc).__name__} (see the server log)"
                log.exception("notifier.send_crashed", notice_id=notice_id, channel=channel)
        values: dict[str, Any]
        if error is None:
            values = {"status": outcome, "sent_at": now if outcome == "sent" else None, "last_error": None}
        elif attempts >= MAX_ATTEMPTS:
            outcome, values = "failed", {"status": "failed", "last_error": error}
            log.warning("notifier.gave_up", notice_id=notice_id, channel=channel, attempts=attempts, error=error)
        else:
            outcome = "retry"
            delay = BACKOFF_S[min(attempts, len(BACKOFF_S)) - 1]
            values = {"next_at": now + timedelta(seconds=delay), "last_error": error}
            log.info("notifier.retry", notice_id=notice_id, channel=channel, attempts=attempts, error=error)
        async with self.db.sessionmaker() as s:
            await s.execute(update(ApprovalNotice).where(ApprovalNotice.id == notice_id).values(**values))
            await s.commit()
        NOTICES.labels(channel=channel, outcome=outcome).inc()
        return outcome == "sent"

    def links(self, n: Notice, recipient: str | None) -> Links:
        """Approve and Deny links to `n`'s item, for one person (their user id) or, with None, for a channel."""
        expires = approval_links.expiry(n.item_expires, datetime.now(UTC))
        secret = self.settings.secret_key
        approve, deny = (
            f"{self.base_url}/approve#{approval_links.issue(secret, n.interrupt_id, a, recipient, expires)}"
            for a in approval_links.ACTIONS
        )
        return Links(approve, deny, expires, personal=recipient is not None)

    async def _deliver(
        self, channel: str, n: Notice, notice_id: str, channels: Channels | None, to: list[tuple[str, str | None]]
    ) -> None:
        """Send `n` on `channel`; `to`: the e-mail recipients, each with their user id (None: a team address)."""
        smtp = smtp_ready(self.settings)
        if channel == PERSONAL:  # each person's own choice: nothing of the organisation's has to be on
            if not smtp:
                raise DeliveryError("the server has no mail server any more")
            channels = channels or Channels()
        elif channels is None or channel not in channels.enabled(smtp, teams=True):
            raise DeliveryError(f"the organisation no longer sends {channel} notifications")
        actions = channels.actions and n.decidable
        if channel in ("email", PERSONAL):
            if not to:
                raise DeliveryError("nobody to send it to: no member may decide it")
            if not (actions and channels.decide_by_link):  # one message, everyone in Bcc
                text = n.body(self.links(n, None)) if actions else n.text
                await asyncio.to_thread(self.mailer, self.settings, [e for e, _ in to], n.subject, text)
                return
            # each person their own links (a team address gets the channel's); a failure part way sends them all
            # again on the retry, which is harmless: an item is decided once
            for email, user_id in to:
                text = n.body(self.links(n, user_id))
                await asyncio.to_thread(self.mailer, self.settings, [email], n.subject, text)
        elif channel == "slack":
            assert channels.slack_url
            body = json.dumps(slack_body(n, self.links(n, None) if actions else None)).encode()
            await post(channels.slack_url, body, {"Content-Type": "application/json"}, False, self.transport)
        elif channel == "teams":
            assert channels.teams_url
            body = json.dumps(teams_body(n, self.links(n, None) if actions else None)).encode()
            await post(channels.teams_url, body, {"Content-Type": "application/json"}, False, self.transport)
        else:
            assert channels.webhook_url and channels.webhook_secret
            body = json.dumps(n.payload(notice_id, self.links(n, None) if actions else None)).encode()
            stamp = str(int(time.time()))
            headers = {
                "Content-Type": "application/json", "User-Agent": "AgentCanvas-Notifier/1.0",
                "X-AgentCanvas-Event": f"approval.{n.event}", "X-AgentCanvas-Delivery": notice_id,
                "X-AgentCanvas-Timestamp": stamp, "X-AgentCanvas-Signature": sign(channels.webhook_secret, body, stamp),
            }  # fmt: skip
            await post(channels.webhook_url, body, headers, private_allowed(self.settings), self.transport)

    async def _recipients(
        self, s: AsyncSession, interrupt_id: str, org_id: str, channels: Channels | None, event: str
    ) -> list[tuple[str, str | None]]:
        """Who gets the e-mail: each address with its person's user id (None: an address of the organisation's)."""
        item = await s.get(InterruptTask, interrupt_id)
        if item is None:
            return []
        policy = Approvers.of(item.approvers)
        if event == "escalated" and item.assignee_role:  # the role it went to: the others were told already
            policy = Approvers(roles=[item.assignee_role], not_initiator=policy.not_initiator)
        elif not policy.named and channels is not None and channels.email_to:
            # the organisation's team address for steps naming nobody
            return [(e, None) for e in channels.email_to[:MAX_RECIPIENTS]]
        return await self._deciders(s, item, org_id, policy)

    async def _who_asked(
        self, s: AsyncSession, interrupt_id: str, org_id: str, channels: Channels | None, event: str
    ) -> list[tuple[str, str | None]]:
        """Who gets the `personal` e-mail: those of the item's deciders who asked for it, without anyone the
        organisation's own e-mail reaches."""
        item = await s.get(InterruptTask, interrupt_id)
        if item is None:
            return []
        reached: set[str] = set()
        if channels is not None and "email" in channels.enabled(smtp_ready(self.settings)):
            reached = {e.lower() for e, _ in await self._recipients(s, interrupt_id, org_id, channels, event)}
        policy = Approvers.of(item.approvers)
        if event == "escalated" and item.assignee_role:
            policy = Approvers(roles=[item.assignee_role], not_initiator=policy.not_initiator)
        people = await self._deciders(s, item, org_id, policy)
        asked = await asked_to_be_told(s, [uid for _, uid in people if uid])
        return [(e, uid) for e, uid in people if uid in asked and e.lower() not in reached]

    @staticmethod
    async def _deciders(
        s: AsyncSession, item: InterruptTask, org_id: str, policy: Approvers
    ) -> list[tuple[str, str | None]]:
        """The people who may decide `item` by `policy`: each address with its person's user id."""
        project_id = await s.scalar(
            select(WorkflowRow.project_id)
            .join(Thread, Thread.workflow_id == WorkflowRow.id)
            .where(Thread.id == item.thread_id)
        )
        started = (await starters(s, [item.id])).get(item.id, frozenset())
        ids = await deciders_of(s, org_id, policy, item.assignee_role, started, project_id)
        found = await s.execute(select(AppUser.email, AppUser.id).where(AppUser.id.in_(ids)))
        people: dict[str | None, str] = {email: uid for email, uid in found.all()}
        emails = sorted(e for e in people if e)
        if len(emails) > MAX_RECIPIENTS:
            log.warning("notifier.too_many_recipients", interrupt_id=item.id, recipients=len(emails))
        return [(e, people[e]) for e in emails[:MAX_RECIPIENTS]]

    async def notice(self, s: AsyncSession, interrupt_id: str, event: str) -> Notice | None:
        """What to say about a waiting Inbox item; None once it is no longer waiting."""
        q = (
            select(InterruptTask, Thread.workflow_id, WorkflowRow.name, WorkflowRow.draft_ir, Project)
            .join(Thread, Thread.id == InterruptTask.thread_id)
            .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
            .join(Project, Project.id == WorkflowRow.project_id)
            .where(InterruptTask.id == interrupt_id, InterruptTask.status == "pending")
        )
        found = (await s.execute(q)).first()
        if found is None:
            return None
        item, workflow_id, workflow_name, ir, project = found
        node = next((n for n in (ir or {}).get("nodes", []) if n.get("id") == item.canvas_node_id), None) or {}
        policy, days = Approvers.of(item.approvers), self.settings.approval_expiry_days
        expires = (item.escalated_at or item.created_at) + timedelta(days=days) if days > 0 else None
        escalates = None if item.escalated_at or not policy.escalate_to else item.escalate_at or expires
        # the organisation's language (an e-mail has no browser to ask: "auto" is English)
        locale = i18n.resolve(await i18n.org_choice(s, self.settings, project.org_id))
        return Notice(
            interrupt_id=item.id, event=event, kind=item.kind, org_id=project.org_id, project_id=project.id,
            project_name=project.name, workflow_id=workflow_id, workflow_name=workflow_name,
            step=node.get("label") or str(node.get("name") or item.canvas_node_id).replace("_", " "),
            thread_id=item.thread_id, run_id=item.run_id,
            deciders=policy.summary(item.assignee_role, locale), created_at=item.created_at,
            expires_at=None if escalates else expires, link=f"{self.base_url}/inbox?item={item.id}",
            escalates_at=escalates, escalate_to=policy.escalate_to, item_expires=expires, locale=locale,
        )  # fmt: skip

    async def test(self, s: AsyncSession, org_id: str, email: str | None) -> list[dict[str, Any]]:
        """Send a sample notification on each channel the organisation has on (e-mail to the admin asking); returns
        what each said."""
        channels = await load(s, self.keyring, org_id)
        if channels is None:
            return []
        loc = i18n.resolve(await i18n.org_choice(s, self.settings, org_id))
        n = Notice(
            interrupt_id="test", event="waiting", kind="approval", org_id=org_id, project_id="-",
            project_name=i18n.t("notice.test.project", loc), workflow_id="-",
            workflow_name=i18n.t("notice.test.workflow", loc), step=i18n.t("notice.test.step", loc),
            thread_id="-", run_id="-", deciders=i18n.t("notice.test.deciders", loc), created_at=datetime.now(UTC),
            expires_at=None, link=f"{self.base_url}/inbox", sample=True, locale=loc,
        )  # fmt: skip
        out = []
        for channel in channels.enabled(smtp_ready(self.settings), teams=True):
            try:
                await self._deliver(channel, n, new_id("ntc"), channels, [(email, None)] if email else [])
                out.append({"channel": channel, "ok": True, "error": None})
            except DeliveryError as exc:
                out.append({"channel": channel, "ok": False, "error": str(exc)})
        return out
