"""Result delivery and failure alerts (HELP-2): send a workflow's results, and tell people when it fails, without code.

A builder adds rules on the Publish drawer ("Results & alerts") or on a schedule or webhook ("then send the result
to…"): which runs (every unattended run of the workflow — a schedule's, a webhook's, an event handler's or a
published deployment's — or only one trigger's or one deployment's), which events, and where to:

- **success**: each run that finished, with its result's readable fields;
- **failure**: a run that ended with an error, with what went wrong and how to fix it (the run-error help the editor
  shows, validation/help.json). With "after N failures in a row" only the N-th says so; while it keeps failing, at
  most one more message an hour;
- **could_not_start**: a schedule's run could not even start (an unpublished deployment, a spending cap…);
- **recovery**: the first run that worked again after a failure alert.

Where: e-mail through the server's mail server, a Slack incoming webhook, a Microsoft Teams workflow webhook (an
Adaptive Card) or a webhook of the builder's own, signed like webhook triggers with the rule's secret. Addresses are
encrypted with the organisation's data key. Draft runs started in the editor and test or evaluation runs are never
sent: someone is watching those. A workflow's "never in a trace" fields are never sent either.

The server a run ends on renders the message (it holds the run's result in memory) and queues it, encrypted, in the
`run_notice` outbox, in the same transaction as the rule's failure count; every server delivers due messages at
least once (services/outbox.py). The same run lifecycle hook feeds the organisation's event webhooks
(`run.completed`, `run.failed`, services/outbound.py).
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.db.models import Project, RunNotice, RunNotifyRule, Trigger, WorkflowRow
from agentcanvas.ids import new_id
from agentcanvas.log import get_logger
from agentcanvas.security.kms import Keyring
from agentcanvas.services import notifier, outbound
from agentcanvas.services.notifier import DeliveryError, slack_escape
from agentcanvas.services.outbox import OutboxJob, Outcome
from agentcanvas.services.run_results import from_handle
from agentcanvas.services.triggers import sign
from agentcanvas.settings import Settings
from agentcanvas.validation.help import run_error_help

log = get_logger(__name__)

EVENTS = ("success", "failure", "could_not_start", "recovery")
CHANNELS = ("email", "slack", "teams", "webhook")
MAX_RULES = 20
MAX_TO = 20
MAX_FIELDS = 20
MAX_VALUE = 1500  # characters of one field's value in a message
MAX_ERROR = 600
REMIND_S = 3600  # while it keeps failing: at most one more alert an hour
UNATTENDED = ("trigger", "event")  # origins of runs nobody watches (and any deployment's run)


# ------------------------------------------------------------------------------------------------- messages ---
@dataclass
class Message:
    """What one message says. Rendered when the run ends, kept encrypted until it is sent."""

    event: str  # success | failure | could_not_start | recovery | test
    workflow_id: str
    workflow_name: str
    project_name: str
    link: str
    run_id: str | None = None
    status: str | None = None
    started_by: str = ""  # "the schedule", "a webhook", "the published API (prod)"…
    fields: list[tuple[str, str]] = field(default_factory=list)
    hidden: list[str] = field(default_factory=list)  # fields left out on purpose
    error: str | None = None
    what: str | None = None  # what went wrong, plainly (run-error help)
    fix: str | None = None  # how to fix it
    streak: int = 0  # failures in a row
    note: str = ""  # the builder's own line
    locale: str = "en"  # the organisation's language when it was queued (HELP-12)

    def _t(self, key: str, **values: Any) -> str:
        return i18n.t(key, self.locale, **values)

    @property
    def subject(self) -> str:
        return " ".join(self._t("result.subject", event=self.event, workflow=self.workflow_name).split())[:200]

    def lead(self) -> str:
        by = self._t("result.by", who=self.started_by) if self.started_by else ""
        wf = self.workflow_name
        if self.event == "failure":
            return self._t("result.failureStreak", workflow=wf, by=by, n=self.streak) if self.streak > 1 else (
                self._t("result.failure", workflow=wf, by=by))  # fmt: skip
        if self.event == "could_not_start":
            return self._t("result.couldNotStart", workflow=wf, by=by)
        if self.event == "recovery":
            return self._t("result.recovery", workflow=wf, by=by)
        if self.event == "test":
            return self._t("result.test", workflow=wf)
        return self._t("result.finished", workflow=wf, by=by)

    def hidden_line(self) -> str:
        return self._t("result.hidden", fields=", ".join(self.hidden))

    def text(self) -> str:
        lines = [self.lead(), *([self.note] if self.note else []), ""]
        for name, value in self.fields:
            lines += [f"{name}:", value, ""]
        if self.hidden:
            lines.append(self.hidden_line())
        if self.error:
            lines.append(f"{self._t('result.what')} {self.what or self.error}")
            if self.what:
                lines.append(f"{self._t('result.error')} {self.error}")
            if self.fix:
                lines.append(f"{self._t('result.fix')} {self.fix}")
        lines.append(f"{self._t('result.open')} {self.link}")
        return "\n".join(lines).strip() + "\n"

    def slack(self) -> dict[str, Any]:
        body = [slack_escape(self.lead()), *([slack_escape(self.note)] if self.note else [])]
        blocks: list[dict[str, Any]] = [
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*{slack_escape(self.subject)}*\n" + "\n".join(body)},
            }
        ]
        for name, value in self.fields[:10]:  # Slack allows 50 blocks; ten fields read well
            blocks.append(
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": f"*{slack_escape(name)}*\n{slack_escape(value)}"},
                }
            )
        if self.hidden:
            blocks.append({"type": "context", "elements": [{"type": "plain_text", "text": self.hidden_line()}]})
        if self.error:
            problem = [f"*{self._t('result.what')}* {slack_escape(self.what or self.error)}"]
            if self.fix:
                problem.append(f"*{self._t('result.fix')}* {slack_escape(self.fix)}")
            blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(problem)}})
        link = f"<{self.link}|{self._t('result.openLink')}>"
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": link}})
        return {"text": slack_escape(self.subject), "blocks": blocks}

    def teams(self) -> dict[str, Any]:
        """An Adaptive Card, as a Teams "Post to a channel when a webhook request is received" workflow takes it."""
        body: list[dict[str, Any]] = [
            {"type": "TextBlock", "text": self.subject, "weight": "Bolder", "size": "Medium", "wrap": True},
            {"type": "TextBlock", "text": self.lead(), "wrap": True},
        ]
        if self.note:
            body.append({"type": "TextBlock", "text": self.note, "wrap": True})
        if self.fields:
            body.append({"type": "FactSet", "facts": [{"title": n, "value": v} for n, v in self.fields[:10]]})
        if self.hidden:
            body.append({"type": "TextBlock", "text": self.hidden_line(), "isSubtle": True, "wrap": True})
        if self.error:
            what = f"{self._t('result.what')} {self.what or self.error}"
            body.append({"type": "TextBlock", "text": what, "wrap": True})
            if self.fix:
                body.append({"type": "TextBlock", "text": f"{self._t('result.fix')} {self.fix}", "wrap": True})
        card = {
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard", "version": "1.4",
            "body": body,
            "actions": [{"type": "Action.OpenUrl", "title": self._t("result.openButton"), "url": self.link}],
        }  # fmt: skip
        return {"type": "message", "attachments": [
            {"contentType": "application/vnd.microsoft.card.adaptive", "content": card},
        ]}  # fmt: skip

    def payload(self, notice_id: str) -> dict[str, Any]:
        return {
            "type": f"run.{self.event}", "id": notice_id,
            "workflow": {"id": self.workflow_id, "name": self.workflow_name},
            "run_id": self.run_id, "status": self.status, "started_by": self.started_by,
            "result": dict(self.fields), "error": self.error,
            "help": {"what": self.what, "fix": self.fix} if self.error else None, "failures_in_a_row": self.streak,
            "url": self.link,
        }  # fmt: skip

    def dump(self) -> bytes:
        return json.dumps(asdict(self), ensure_ascii=False, default=str).encode()

    @classmethod
    def load(cls, raw: bytes) -> Message:
        data = json.loads(raw)
        data["fields"] = [tuple(f) for f in data.get("fields") or []]
        return cls(**data)


def readable(value: Any) -> str:
    """A field's value as a person reads it: text as is, a chat's last message, a file by its name, else JSON."""
    if isinstance(value, str):
        text = value
    elif isinstance(value, list) and value and all(isinstance(m, dict) and "content" in m for m in value):
        text = str(value[-1].get("content"))  # a conversation: its last message
    elif isinstance(value, dict) and (value.get("format") == "file" or "file_id" in value):
        text = f"(file) {value.get('name') or value.get('file_id')}"
    else:
        text = json.dumps(value, ensure_ascii=False, default=str, indent=1)
    return text if len(text) <= MAX_VALUE else text[: MAX_VALUE - 1] + "…"


def result_fields(output: Any, wanted: list[str], hidden: list[str]) -> tuple[list[tuple[str, str]], list[str]]:
    """The output's fields to send (the ones `wanted`, in that order; empty: every one) and those left out because
    they never leave the server (the workflow's "never in a trace" fields)."""
    if not isinstance(output, dict):
        return [], []
    names = [n for n in wanted if n in output] if wanted else list(output)
    shown = [(n, readable(output[n])) for n in names if n not in hidden and output[n] not in (None, "", [], {})]
    return shown[:MAX_FIELDS], [n for n in names if n in hidden]


def started_by(origin: str | None, trigger_kind: str | None, environment: str | None, locale: str = "en") -> str:
    if trigger_kind == "cron":
        return i18n.t("result.by.schedule", locale)
    if trigger_kind == "webhook":
        return i18n.t("result.by.webhook", locale)
    if trigger_kind == "app":
        return i18n.t("result.by.app", locale)
    if origin == "event":
        return i18n.t("result.by.event", locale)
    if environment:
        return i18n.t("result.by.published", locale, environment=environment)
    return ""


def check_target(channel: str, to: list[str], url: str | None, settings: Settings) -> tuple[dict[str, Any], str]:
    """The rule's address as it is kept (encrypted), and what may be shown of it; 422 when it cannot work."""
    from agentcanvas.errors import InvalidInput

    if channel == "email":
        addresses = list(dict.fromkeys(a.strip() for a in to if a.strip()))
        if not addresses:
            raise InvalidInput("say who gets the e-mail: at least one address")
        if len(addresses) > MAX_TO:
            raise InvalidInput(f"at most {MAX_TO} addresses")
        return {"to": addresses}, ", ".join(addresses)
    if not url:
        raise InvalidInput(f"paste the {'Slack' if channel == 'slack' else 'Teams' if channel == 'teams' else ''} "
                           "address to send to".replace("  ", " "))  # fmt: skip
    if channel == "slack":
        url = notifier.check_slack_url(url)
    else:
        url = notifier.check_webhook_url(url, notifier.private_allowed(settings))
    return {"url": url}, urlsplit(url).hostname or ""


async def add_email_rule(
    session: AsyncSession,
    keyring: Keyring,
    settings: Settings,
    org_id: str,
    workflow_id: str,
    events: list[str],
    to: list[str],
    created_by: str | None,
    fields: list[str] | None = None,
    note: str = "",
) -> RunNotifyRule:
    """A new e-mail rule of the workflow (an outcome wizard's, or the Go-live checklist's "send failures to me"),
    added to the session; the caller commits. 422 when the addresses cannot be used; 409 without a mail server."""
    from agentcanvas.errors import Conflict

    if not notifier.smtp_ready(settings):
        raise Conflict("this server has no mail server: ask its operator to set AGENTCANVAS_SMTP_HOST and _FROM")
    target, hint = check_target("email", to, None, settings)
    f = await keyring.fernet(session, org_id)
    row = RunNotifyRule(
        id=new_id("rnr"), workflow_id=workflow_id, created_by=created_by, events=list(dict.fromkeys(events)),
        channel="email", target=f.encrypt(json.dumps(target).encode()), target_hint=hint, consecutive=1,
        template={"fields": list(dict.fromkeys(fields or [])), "note": note.strip()}, enabled=True,
    )  # fmt: skip
    session.add(row)
    return row


# ----------------------------------------------------------------------------------------------------- job ---
class RunNotifyJob(OutboxJob):
    """Queues result messages and failure alerts as runs end, and delivers them, on every server."""

    kind = "run_notices"
    max_attempts = 6
    keep_days = 30

    def __init__(self, db: Any, keyring: Keyring, settings: Settings):
        super().__init__(db, RunNotice)
        self.keyring, self.settings = keyring, settings
        self.transport: Any = None  # tests: an httpx mock transport
        self.mailer: notifier.Mailer = notifier.send_email

    @property
    def base_url(self) -> str:
        return (self.settings.public_url or next(iter(self.settings.cors_origins), "")).rstrip("/")

    def link(self, workflow_id: str, thread_id: str | None) -> str:
        return f"{self.base_url}/workflows/{workflow_id}" + (f"?thread={thread_id}" if thread_id else "")

    # ---------------------------------------------------------------------------------------- lifecycle ---
    async def on_run_finished(self, h: Any, status: str, error: str | None, interrupts: list[dict[str, Any]]) -> None:
        """A run ended here: the organisation's event webhooks hear of it, and the workflow's rules that want it get
        their messages, queued in one transaction."""
        if h.origin in ("test", "eval", "shadow") or status not in ("success", "error"):
            return
        queued = 0
        async with self.db.sessionmaker() as s:
            q = (
                select(Project.org_id, Project.id, Project.name, WorkflowRow.name)
                .join(WorkflowRow, WorkflowRow.project_id == Project.id)
                .where(WorkflowRow.id == h.workflow_id)
            )
            found = (await s.execute(q)).first()
            if found is None:
                return
            org_id, project_id, project_name, workflow_name = found
            data = {
                "run_id": h.run_id, "thread_id": h.thread_id, "workflow_id": h.workflow_id, "status": status,
                "deployment_id": h.deployment_id, "version_id": h.version_id, "trigger_id": h.trigger_id,
                "origin": h.origin,
            }  # fmt: skip
            await outbound.emit(s, org_id, project_id, "run.completed" if status == "success" else "run.failed", data)
            if h.deployment_id is not None or h.origin in UNATTENDED:
                queued = await self._rules_for_run(s, h, status, error, org_id, project_name, workflow_name)
            await s.commit()  # the failure counts too, even when no message is due
        if queued:
            self.wake()

    async def _rules_for_run(
        self, s: AsyncSession, h: Any, status: str, error: str | None, org_id: str, project_name: str,
        workflow_name: str,
    ) -> int:  # fmt: skip
        rules = await self._rules(s, h.workflow_id, h.trigger_id, h.deployment_id)
        if not rules:
            return 0
        kind, environment = await self._origin(s, h.trigger_id, h.deployment_id)
        locale = i18n.resolve(await i18n.org_choice(s, self.settings, org_id))  # e-mail: "auto" is English
        result = from_handle(h, inside=True)
        now, queued = datetime.now(UTC), 0
        for rule in rules:
            if status == "success":
                event = "recovery" if await self._recovered(s, rule) and "recovery" in rule.events else None
                event = event or ("success" if "success" in rule.events else None)
                streak = 0
            else:
                streak, alert = await self._failed(s, rule, now, "failure" in rule.events)
                event = "failure" if alert else None
            if event is None:
                continue
            template = rule.template or {}
            fields, hidden = result_fields(result.output, list(template.get("fields") or []), list(h.trace_redact))
            help_ = run_error_help(error) if error else None
            msg = Message(
                event=event, workflow_id=h.workflow_id, workflow_name=workflow_name, project_name=project_name,
                link=self.link(h.workflow_id, h.thread_id), run_id=h.run_id, status=status,
                started_by=started_by(h.origin, kind, environment, locale),
                fields=fields if status == "success" else [],
                hidden=hidden if status == "success" else [], error=(error or "")[:MAX_ERROR] or None,
                what=(help_ or {}).get("what"), fix=(help_ or {}).get("fix"), streak=streak,
                note=str(template.get("note") or ""), locale=locale,
            )  # fmt: skip
            await self._queue(s, org_id, rule.id, h.run_id, event, msg)
            queued += 1
        return queued

    async def could_not_start(self, trigger_id: str, error: str) -> None:
        """A schedule's run could not start (CronScheduler): the rules that want to know hear of it."""
        try:
            async with self.db.sessionmaker() as s:
                trig = await s.get(Trigger, trigger_id)
                if trig is None:
                    return
                rules = await self._rules(s, trig.workflow_id, trig.id, trig.deployment_id)
                if not rules:
                    return
                q = (
                    select(Project.org_id, Project.name, WorkflowRow.name)
                    .join(WorkflowRow, WorkflowRow.project_id == Project.id)
                    .where(WorkflowRow.id == trig.workflow_id)
                )
                found = (await s.execute(q)).first()
                if found is None:
                    return
                org_id, project_name, workflow_name = found
                _, environment = await self._origin(s, None, trig.deployment_id)
                locale = i18n.resolve(await i18n.org_choice(s, self.settings, org_id))
                now, queued = datetime.now(UTC), 0
                help_ = run_error_help(error) or {}
                for rule in rules:
                    streak, alert = await self._failed(s, rule, now, "could_not_start" in rule.events)
                    if not alert:
                        continue
                    msg = Message(
                        event="could_not_start", workflow_id=trig.workflow_id, workflow_name=workflow_name,
                        project_name=project_name, link=self.link(trig.workflow_id, None), status="error",
                        started_by=started_by("trigger", trig.kind, environment, locale), error=error[:MAX_ERROR],
                        what=help_.get("what"), fix=help_.get("fix") or _start_fix(error, locale), streak=streak,
                        note=str((rule.template or {}).get("note") or ""), locale=locale,
                    )  # fmt: skip
                    await self._queue(s, org_id, rule.id, None, "could_not_start", msg)
                    queued += 1
                await s.commit()
            if queued:
                self.wake()
        except Exception:  # the schedule's own record of the failure stands whatever happens here
            log.exception("run_notify.could_not_start_failed", trigger=trigger_id)

    @staticmethod
    async def _rules(
        s: AsyncSession, workflow_id: str, trigger_id: str | None, deployment_id: str | None
    ) -> list[RunNotifyRule]:
        q = select(RunNotifyRule).where(RunNotifyRule.workflow_id == workflow_id, RunNotifyRule.enabled.is_(True))
        return [
            r for r in (await s.scalars(q.order_by(RunNotifyRule.created_at, RunNotifyRule.id))).all()
            if (r.trigger_id is None or r.trigger_id == trigger_id)
            and (r.deployment_id is None or r.deployment_id == deployment_id)
        ]  # fmt: skip

    @staticmethod
    async def _origin(
        s: AsyncSession, trigger_id: str | None, deployment_id: str | None
    ) -> tuple[str | None, str | None]:
        from agentcanvas.db.models import Deployment

        kind = await s.scalar(select(Trigger.kind).where(Trigger.id == trigger_id)) if trigger_id else None
        env = (
            await s.scalar(select(Deployment.environment).where(Deployment.id == deployment_id))
            if deployment_id
            else None
        )
        return kind, env

    @staticmethod
    async def _recovered(s: AsyncSession, rule: RunNotifyRule) -> bool:
        """A success: the failure count starts again; True when a failure alert was out (claimed once)."""
        res = await s.execute(
            update(RunNotifyRule)
            .where(RunNotifyRule.id == rule.id, RunNotifyRule.alerting.is_(True))
            .values(alerting=False, streak=0)
        )
        if res.rowcount != 1:  # type: ignore[attr-defined]
            await s.execute(
                update(RunNotifyRule).where(RunNotifyRule.id == rule.id, RunNotifyRule.streak != 0).values(streak=0)
            )
            return False
        return True

    @staticmethod
    async def _failed(s: AsyncSession, rule: RunNotifyRule, now: datetime, wanted: bool) -> tuple[int, bool]:
        """A failure: one more in a row (the row stays locked until the caller commits, so runs ending at once on
        several servers each count); returns the count and whether to alert: at the N-th, then at most hourly."""
        await s.execute(
            update(RunNotifyRule).where(RunNotifyRule.id == rule.id).values(streak=RunNotifyRule.streak + 1)
        )
        found = (
            await s.execute(select(RunNotifyRule.streak, RunNotifyRule.alerted_at).where(RunNotifyRule.id == rule.id))
        ).first()
        if found is None:
            return 0, False
        streak, alerted_at = found
        need = max(1, rule.consecutive or 1)
        alert = wanted and (
            streak == need
            or (streak > need and (alerted_at is None or _aware(alerted_at) <= now - timedelta(seconds=REMIND_S)))
        )
        if alert:
            await s.execute(
                update(RunNotifyRule).where(RunNotifyRule.id == rule.id).values(alerting=True, alerted_at=now)
            )
        return streak, alert

    async def _queue(
        self, s: AsyncSession, org_id: str, rule_id: str, run_id: str | None, event: str, msg: Message
    ) -> None:
        f = await self.keyring.fernet(s, org_id)
        s.add(
            RunNotice(
                id=new_id("rnt"), org_id=org_id, rule_id=rule_id, run_id=run_id, event=event,
                message=f.encrypt(msg.dump()), next_at=datetime.now(UTC),
            )
        )  # fmt: skip

    # ------------------------------------------------------------------------------------------ delivery ---
    async def send(self, key: str, attempt: int) -> Outcome:
        async with self.db.sessionmaker() as s:
            row = await s.get(RunNotice, key)
            rule = await s.get(RunNotifyRule, row.rule_id) if row is not None else None
            if row is None or rule is None:
                return Outcome(error="the rule was deleted", final=True)
            if not rule.enabled:
                return Outcome(error="the rule is switched off", final=True)
            f = await self.keyring.fernet(s, row.org_id)
            msg = Message.load(f.decrypt(row.message))
            target = json.loads(f.decrypt(rule.target))
            channel = rule.channel
        try:
            await self.deliver(channel, target, msg, key)
        except DeliveryError as exc:
            return Outcome(error=str(exc))
        return Outcome()

    async def deliver(self, channel: str, target: dict[str, Any], msg: Message, notice_id: str) -> None:
        """Send `msg` on `channel` to `target`; raises DeliveryError saying why it could not."""
        if channel == "email":
            if not notifier.smtp_ready(self.settings):
                raise DeliveryError("the server has no mail server (AGENTCANVAS_SMTP_HOST and AGENTCANVAS_SMTP_FROM)")
            await asyncio.to_thread(self.mailer, self.settings, list(target.get("to") or []), msg.subject, msg.text())
            return
        url = str(target.get("url") or "")
        headers = {"Content-Type": "application/json"}
        if channel == "slack":
            await notifier.post(url, json.dumps(msg.slack()).encode(), headers, False, self.transport)
        elif channel == "teams":
            body = json.dumps(msg.teams()).encode()
            await notifier.post(url, body, headers, notifier.private_allowed(self.settings), self.transport)
        else:
            body = json.dumps(msg.payload(notice_id), ensure_ascii=False, default=str).encode()
            stamp = str(int(time.time()))
            headers |= {
                "User-Agent": "AgentCanvas-Notifier/1.0", "X-AgentCanvas-Event": f"run.{msg.event}",
                "X-AgentCanvas-Delivery": notice_id, "X-AgentCanvas-Timestamp": stamp,
                "X-AgentCanvas-Signature": sign(str(target.get("secret") or ""), body, stamp),
            }  # fmt: skip
            await notifier.post(url, body, headers, notifier.private_allowed(self.settings), self.transport)

    async def test(
        self, workflow_id: str, workflow_name: str, channel: str, target: dict[str, Any], locale: str = "en"
    ) -> str | None:
        """Send a sample message now; None when it went, else why not."""
        msg = Message(
            event="test", workflow_id=workflow_id, workflow_name=workflow_name, project_name="",
            link=self.link(workflow_id, None), fields=[("answer", i18n.t("result.testField", locale))], locale=locale,
        )  # fmt: skip
        try:
            await self.deliver(channel, target, msg, new_id("rnt"))
        except DeliveryError as exc:
            return str(exc)
        return None


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _start_fix(error: str, locale: str = "en") -> str:
    return i18n.t("result.startFix", locale)
