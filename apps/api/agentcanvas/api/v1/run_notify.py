"""Where a workflow's results and failure alerts go (HELP-2, services/run_notify.py): the Publish drawer's "Results &
alerts" and each schedule's or webhook's "then send the result to…". Viewers read the rules; builders change them.
A Slack, Teams or webhook address is never shown again (only its host); a webhook rule's signing secret is shown
once, when it is made."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import AppUser, Deployment, Project, RunNotice, RunNotifyRule, Trigger, WorkflowRow
from agentcanvas.errors import Conflict, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.services import notifier
from agentcanvas.services import run_notify as rn

router = APIRouter(tags=["workflows"])
Email = Annotated[str, StringConstraints(pattern=r"^[^@\s]+@[^@\s]+$", max_length=320)]
Event = Literal["success", "failure", "could_not_start", "recovery"]
Channel = Literal["email", "slack", "teams", "webhook"]


class NotifyRuleIn(BaseModel):
    id: str | None = Field(None, description="an existing rule's id: keeps its address when `url` is left out")
    events: list[Event] = Field(min_length=1, max_length=4, description="when to send")
    channel: Channel
    to: list[Email] = Field(default_factory=list, max_length=rn.MAX_TO, description="e-mail: who gets it")
    url: str | None = Field(None, max_length=2000, description="Slack, Teams or webhook: where to send it")
    trigger_id: str | None = Field(None, description="only this schedule's or webhook's runs")
    deployment_id: str | None = Field(None, description="only this deployment's runs")
    consecutive: int = Field(1, ge=1, le=20, description="failures: say so only after this many in a row")
    fields: list[Annotated[str, StringConstraints(max_length=100)]] = Field(
        default_factory=list, max_length=rn.MAX_FIELDS, description="the result fields to include; empty: all"
    )
    note: str = Field("", max_length=500, description="a line of your own at the top of each message")
    enabled: bool = True


class NotifyRulesIn(BaseModel):
    rules: list[NotifyRuleIn] = Field(max_length=rn.MAX_RULES)


class NotifyLastMessage(BaseModel):
    event: str
    status: str
    at: datetime
    error: str | None


class NotifyRuleOut(BaseModel):
    id: str
    events: list[str]
    channel: str
    to: list[str]
    target_hint: str = Field(description="where it goes, as may be shown (e-mail addresses, or a URL's host)")
    trigger_id: str | None
    deployment_id: str | None
    consecutive: int
    fields: list[str]
    note: str
    enabled: bool
    alerting: bool = Field(description="a failure alert went out and no run has worked since")
    last: NotifyLastMessage | None = Field(description="the latest message and how it went")


class NotifyRulesOut(BaseModel):
    rules: list[NotifyRuleOut]
    email_available: bool = Field(description="the server has a mail server, so e-mail can be sent")
    secrets: dict[str, str] = Field(
        default_factory=dict, description="new webhook rules' signing secrets by rule id, shown this once"
    )


class NotifyTestIn(BaseModel):
    rule: NotifyRuleIn


class NotifyTestOut(BaseModel):
    ok: bool
    error: str | None


async def _org(session: AsyncSession, wf_id: str) -> tuple[str, str]:
    q = select(Project.org_id, WorkflowRow.name).join(WorkflowRow, WorkflowRow.project_id == Project.id)
    found = (await session.execute(q.where(WorkflowRow.id == wf_id))).first()
    if found is None:
        raise NotFound(f"workflow '{wf_id}' not found")
    return found[0], found[1]


async def _out(session: AsyncSession, request: Request, org_id: str, wf_id: str) -> list[NotifyRuleOut]:
    rows = (
        await session.scalars(
            select(RunNotifyRule)
            .where(RunNotifyRule.workflow_id == wf_id)
            .order_by(RunNotifyRule.created_at, RunNotifyRule.id)
        )
    ).all()
    f = await request.app.state.keyring.fernet(session, org_id) if rows else None
    out = []
    for r in rows:
        target = json.loads(f.decrypt(r.target)) if f else {}
        q = select(RunNotice).where(RunNotice.rule_id == r.id).order_by(RunNotice.created_at.desc()).limit(1)
        n = await session.scalar(q)
        out.append(
            NotifyRuleOut(
                id=r.id, events=list(r.events or []), channel=r.channel, to=list(target.get("to") or []),
                target_hint=r.target_hint, trigger_id=r.trigger_id, deployment_id=r.deployment_id,
                consecutive=r.consecutive, fields=list((r.template or {}).get("fields") or []),
                note=str((r.template or {}).get("note") or ""), enabled=r.enabled, alerting=r.alerting,
                last=NotifyLastMessage(
                    event=n.event, status=n.status, at=n.delivered_at or n.created_at, error=n.last_error,
                ) if n else None,
            )
        )  # fmt: skip
    return out


@router.get("/workflows/{wf_id}/notify-rules", response_model=NotifyRulesOut)
async def get_notify_rules(
    wf_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> NotifyRulesOut:
    """Where this workflow's results and failure alerts go."""
    org_id, _ = await _org(session, wf_id)
    return NotifyRulesOut(
        rules=await _out(session, request, org_id, wf_id),
        email_available=notifier.smtp_ready(request.app.state.settings),
    )


async def _check_scope(session: AsyncSession, wf_id: str, rule: NotifyRuleIn) -> None:
    if rule.trigger_id is not None:
        t = await session.get(Trigger, rule.trigger_id)
        if t is None or t.workflow_id != wf_id:
            raise InvalidInput(f"trigger '{rule.trigger_id}' is not one of this workflow's")
    if rule.deployment_id is not None:
        d = await session.get(Deployment, rule.deployment_id)
        if d is None or d.workflow_id != wf_id:
            raise InvalidInput(f"deployment '{rule.deployment_id}' is not one of this workflow's")


def _target(rule: NotifyRuleIn, kept: dict | None, request: Request) -> tuple[dict, str, str | None]:
    """The address to keep, its hint, and a new signing secret (webhooks) to show once."""
    settings = request.app.state.settings
    if rule.channel == "email" and not notifier.smtp_ready(settings):
        raise Conflict("this server has no mail server: ask its operator to set AGENTCANVAS_SMTP_HOST and _FROM")
    if rule.channel != "email" and not rule.url and kept and kept.get("url"):
        target, hint = dict(kept), urlsplit(kept["url"]).hostname or ""
    else:
        target, hint = rn.check_target(rule.channel, list(rule.to), rule.url, settings)
    made = None
    if rule.channel == "webhook":
        if kept and kept.get("secret"):
            target["secret"] = kept["secret"]
        else:
            made = target["secret"] = notifier.new_secret()
    return target, hint, made


@router.put("/workflows/{wf_id}/notify-rules", response_model=NotifyRulesOut)
async def put_notify_rules(
    wf_id: str, body: NotifyRulesIn, request: Request, session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> NotifyRulesOut:  # fmt: skip
    """Replace the workflow's rules with these (a rule sent with its `id` keeps its address unless a new one is sent,
    and its failure count). A new webhook rule's signing secret is returned this once."""
    org_id, _ = await _org(session, wf_id)
    f = await request.app.state.keyring.fernet(session, org_id)
    existing = {
        r.id: r for r in (await session.scalars(select(RunNotifyRule).where(RunNotifyRule.workflow_id == wf_id))).all()
    }
    creator = user.id if await session.get(AppUser, user.id) else None
    kept_ids, secrets = set(), {}
    for rule in body.rules:
        await _check_scope(session, wf_id, rule)
        row = existing.get(rule.id or "")
        if rule.id and row is None:
            raise InvalidInput(f"rule '{rule.id}' is not one of this workflow's")
        old_target = json.loads(f.decrypt(row.target)) if row is not None and row.channel == rule.channel else None
        target, hint, made = _target(rule, old_target, request)
        if row is None:
            row = RunNotifyRule(id=new_id("rnr"), workflow_id=wf_id, created_by=creator, target=b"")
            session.add(row)
        row.events, row.channel = list(dict.fromkeys(rule.events)), rule.channel
        row.target, row.target_hint = f.encrypt(json.dumps(target).encode()), hint
        row.trigger_id, row.deployment_id, row.consecutive = rule.trigger_id, rule.deployment_id, rule.consecutive
        row.template = {"fields": list(dict.fromkeys(rule.fields)), "note": rule.note.strip()}
        row.enabled = rule.enabled
        kept_ids.add(row.id)
        if made:
            secrets[row.id] = made
    for rid, row in existing.items():
        if rid not in kept_ids:
            await session.delete(row)
    await session.commit()
    # what changed, never an address
    note(request, rules=len(body.rules), channels=sorted({r.channel for r in body.rules}),
         removed=len(set(existing) - kept_ids))  # fmt: skip
    return NotifyRulesOut(
        rules=await _out(session, request, org_id, wf_id),
        email_available=notifier.smtp_ready(request.app.state.settings), secrets=secrets,
    )  # fmt: skip


@router.post("/workflows/{wf_id}/notify-rules/test", response_model=NotifyTestOut)
async def test_notify_rule(
    wf_id: str, body: NotifyTestIn, request: Request, session: AsyncSession = Depends(get_session)
) -> NotifyTestOut:
    """Send a sample message to a rule's address now (a saved rule's, by `id`, when no new address is given)."""
    org_id, name = await _org(session, wf_id)
    rule = body.rule
    kept = None
    if rule.id:
        row = await session.get(RunNotifyRule, rule.id)
        if row is None or row.workflow_id != wf_id:
            raise InvalidInput(f"rule '{rule.id}' is not one of this workflow's")
        if row.channel == rule.channel:
            kept = json.loads((await request.app.state.keyring.fernet(session, org_id)).decrypt(row.target))
    target, _, _ = _target(rule, kept, request)
    locale = i18n.resolve(await i18n.org_choice(session, request.app.state.settings, org_id))
    error = await request.app.state.run_notify.test(wf_id, name, rule.channel, target, locale)
    return NotifyTestOut(ok=error is None, error=error)
