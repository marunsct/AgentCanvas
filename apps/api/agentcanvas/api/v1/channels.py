"""Slack for a deployment (HELP-5a, `services/channels.py`): the builders' settings under
`/v1/deployments/{dep_id}/channels/slack`, and the two addresses Slack calls (public: Slack's signature with the
app's own signing secret is the check, before anything else; an unknown binding is the same 401).

Events are answered 200 at once and handled after the answer (Slack wants an answer within three seconds and sends
an event again when it gets none). A button press decides as the member of the organisation whose e-mail address
Slack has for the person who pressed it, after the Inbox's checks; it is audited as `slack_interaction`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import parse_qsl

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.audit import note, payload_hash
from agentcanvas.api.deps import CurrentUser, current_user, get_session, get_settings_dep
from agentcanvas.api.urls import api_base
from agentcanvas.api.v1.deployments import _continue_on, count_call
from agentcanvas.api.v1.protocols import answer_value
from agentcanvas.api.v1.runs import _context, _not_your_own, _thread, _thread_target
from agentcanvas.db.models import (
    AppUser,
    ChannelBinding,
    ChannelThread,
    InterruptTask,
    Membership,
    Organization,
    Thread,
)
from agentcanvas.db.repositories import has_signed_in
from agentcanvas.errors import (
    Conflict,
    DomainError,
    Forbidden,
    InvalidInput,
    SpendingCapReached,
    TooManyRequests,
    Unauthorized,
)
from agentcanvas.ids import new_id
from agentcanvas.log import get_logger
from agentcanvas.runtime.types import ResumeSpec
from agentcanvas.services import (
    approval_links,
    approvers,
    enduser_limits,
    mfa,
    offboarding,
    org_settings,
    project_access,
    roles,
    rollout,
    teams,
)
from agentcanvas.services import channels as ch
from agentcanvas.services.apps import pinned
from agentcanvas.services.deployments import DeploymentService
from agentcanvas.services.run_hold import RunsHeld
from agentcanvas.services.share import input_shape, question_of, run_input
from agentcanvas.services.webhook_auth import Refused
from agentcanvas.settings import Settings

log = get_logger(__name__)
router = APIRouter(tags=["channels"])
public_router = APIRouter(tags=["channels"])  # Slack's calls: signed with the app's signing secret, no sign-in

TOKEN = re.compile(r"^xoxb-[A-Za-z0-9-]{10,250}$")
SIGNING = re.compile(r"^[A-Za-z0-9]{16,128}$")
SLACK_ID = re.compile(r"^[A-Z0-9]{2,30}$")
NOT_MEMBER = (
    "You cannot decide this: Slack's e-mail address for you is not a member of this organisation in AgentCanvas. "
    "Ask a reviewer, or decide in the AgentCanvas Inbox."
)
NOT_MEMBER_TEAMS = (
    "You cannot decide this: the e-mail address Teams has for you is not a member of this organisation in "
    "AgentCanvas. Ask a reviewer, or decide in the AgentCanvas Inbox."
)
ASKED_ELSEWHERE = "This question is answered in AgentCanvas by the people its workflow names."
SPENT = "This assistant reached its spending limit for now: tell the people who built it."


# ------------------------------------------------------------------------------------------- builders ----
class SlackIn(BaseModel):
    bot_token: str | None = Field(
        default=None, max_length=300, description="the app's Bot User OAuth Token (xoxb-…), from OAuth & Permissions"
    )
    signing_secret: str | None = Field(
        default=None, max_length=200, description="the app's Signing Secret, from Basic Information"
    )
    enabled: bool | None = Field(default=None, description="off: Slack's messages are not answered")
    approvals: bool | None = Field(default=None, description="approvals may be decided with Slack's buttons")


class SlackOut(BaseModel):
    deployment_id: str
    connected: bool = Field(description="a Slack app is set up for this deployment (false: nothing saved yet)")
    id: str | None = None
    enabled: bool = False
    status: str = Field(default="new", description="new: waits for its token and secret; ready; error: see last_error")
    last_error: str | None = None
    token_set: bool = False
    secret_set: bool = False
    approvals: bool = True
    team_id: str | None = Field(default=None, description="the Slack workspace the bot token is for")
    team_name: str | None = None
    bot_user_id: str | None = None
    events_url: str | None = Field(default=None, description="Event Subscriptions > Request URL")
    interactions_url: str | None = Field(default=None, description="Interactivity & Shortcuts > Request URL")
    manifest: dict[str, Any] | None = Field(default=None, description="paste it at api.slack.com/apps")
    updated_at: datetime | None = None


def _urls(request: Request, binding_id: str) -> tuple[str, str]:
    base = f"{api_base(request)}/v1/channels/slack/{binding_id}"
    return f"{base}/events", f"{base}/interactions"


async def _out(request: Request, session: AsyncSession, dep: Any, row: ChannelBinding | None) -> SlackOut:
    if row is None:
        return SlackOut(deployment_id=dep.id, connected=False)
    secret = await ch.secret_of(session, request.app.state.keyring, await _org(session, dep.id), row)
    events, interactions = _urls(request, row.id)
    cfg = row.config or {}
    wf = await pinned(session, dep)
    return SlackOut(
        deployment_id=dep.id, connected=True, id=row.id, enabled=row.enabled, status=row.status,
        last_error=row.last_error, token_set=bool(secret.get("bot_token")),
        secret_set=bool(secret.get("signing_secret")),
        approvals=cfg.get("approvals", True) is not False, team_id=cfg.get("team_id"), team_name=cfg.get("team_name"),
        bot_user_id=cfg.get("bot_user_id"), events_url=events, interactions_url=interactions,
        manifest=ch.manifest(wf.name, events, interactions), updated_at=row.updated_at,
    )  # fmt: skip


async def _org(session: AsyncSession, dep_id: str) -> str:
    from agentcanvas.db.repositories import ScopeRepo

    return await ScopeRepo(session).org_of("deployment", dep_id) or ""


async def _binding(session: AsyncSession, dep_id: str) -> ChannelBinding | None:
    q = select(ChannelBinding).where(ChannelBinding.deployment_id == dep_id, ChannelBinding.kind == "slack")
    return await session.scalar(q)


@router.get("/deployments/{dep_id}/channels/slack", response_model=SlackOut)
async def get_slack_channel(dep_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> SlackOut:
    """The deployment's Slack app: whether it is set up and working, the manifest to create it from, and the two
    addresses Slack calls. Never its token or secret. Reading it creates nothing."""
    dep = await DeploymentService(session).require(dep_id)
    return await _out(request, session, dep, await _binding(session, dep_id))


@router.put("/deployments/{dep_id}/channels/slack", response_model=SlackOut)
async def put_slack_channel(
    dep_id: str,
    body: SlackIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> SlackOut:
    """Set up the deployment's Slack app (the first call makes its addresses and manifest), save the bot token and
    signing secret Slack shows once the app exists (the token is checked with Slack, which says its workspace), switch
    it on or off, or say whether approvals are decided in Slack."""
    dep = await DeploymentService(session).require(dep_id)
    keyring = request.app.state.keyring
    org_id = await _org(session, dep_id)
    row = await _binding(session, dep_id)
    if row is None:
        row = ChannelBinding(id=new_id("chb"), deployment_id=dep_id, kind="slack", config={}, created_by=user.id)
        session.add(row)
    secret = await ch.secret_of(session, keyring, org_id, row)
    cfg = dict(row.config or {})
    if body.bot_token is not None:
        token = body.bot_token.strip()
        if not TOKEN.match(token):
            raise InvalidInput("the bot token starts with xoxb-: copy the Bot User OAuth Token (OAuth & Permissions)")
        try:
            who = await ch.SlackApi(token).call("auth.test")
        except ch.SlackError as exc:
            raise InvalidInput(f"Slack did not accept the bot token: {exc.plain}") from None
        if cfg.get("team_id") and who.get("team_id") != cfg["team_id"]:  # its threads belong to the old workspace
            raise InvalidInput("this token is for another Slack workspace: remove the Slack app here first")
        secret["bot_token"] = token
        cfg |= {"team_id": who.get("team_id"), "team_name": who.get("team"), "bot_user_id": who.get("user_id")}
    if body.signing_secret is not None:
        signing = body.signing_secret.strip()
        if not SIGNING.match(signing):
            raise InvalidInput("that is not a signing secret: copy it from Basic Information > App Credentials")
        secret["signing_secret"] = signing
    if body.approvals is not None:
        cfg["approvals"] = body.approvals
    if body.enabled is not None:
        row.enabled = body.enabled
    row.config = cfg
    if body.bot_token is not None or body.signing_secret is not None:
        row.secret_enc = await ch.seal(session, keyring, org_id, secret)
        row.status = "ready" if secret.get("bot_token") and secret.get("signing_secret") else "new"
        row.last_error = None
    note(request, enabled=body.enabled, approvals=body.approvals, token_changed=body.bot_token is not None,
         secret_changed=body.signing_secret is not None)  # fmt: skip
    await session.commit()
    await session.refresh(row)
    return await _out(request, session, dep, row)


@router.delete("/deployments/{dep_id}/channels/slack", status_code=204)
async def delete_slack_channel(dep_id: str, session: AsyncSession = Depends(get_session)) -> Response:
    """Remove the deployment's Slack app here: its token and secret are deleted and Slack's calls are refused (the
    conversations stay). Remove the app in Slack too."""
    await DeploymentService(session).require(dep_id)
    row = await _binding(session, dep_id)
    if row is not None:
        await session.delete(row)
        await session.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------------------------------- Slack ----
async def _signed(request: Request, session: AsyncSession, binding_id: str) -> tuple[ch.Bound, bytes]:
    raw = await request.body()
    b = await ch.load(session, request.app.state.keyring, binding_id)
    try:
        ch.verify(b, raw, dict(request.headers))
    except (Refused, ValueError) as exc:
        log.info("slack.refused", binding=binding_id[:40], reason=str(exc)[:100])
        raise Unauthorized("the request is not signed by this Slack app") from None
    assert b is not None
    return b, raw


@public_router.post("/channels/slack/{binding_id}/events")
async def slack_events(
    binding_id: str, request: Request, background: BackgroundTasks, session: AsyncSession = Depends(get_session)
) -> Any:
    """Slack's Events API: a mention of the bot or a direct message to it starts (or continues) a conversation with
    the deployment; the answer comes in the thread. Answered at once; Slack's retries start nothing."""
    b, raw = await _signed(request, session, binding_id)
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise InvalidInput("send JSON") from None
    if not isinstance(body, dict):
        raise InvalidInput("send a JSON object")
    if body.get("type") == "url_verification":
        return JSONResponse({"challenge": str(body.get("challenge", ""))})
    msg = ch.incoming(b, body)
    if msg is None or not b.row.enabled:
        return {"ok": True}
    settings = await request.app.state.org_settings.for_project(request.app.state.settings, b.project_id)
    await request.app.state.ratelimit.hit((f"slack:{b.row.id}", settings.rate_limit_per_webhook))
    event_id = str(body.get("event_id") or f"{msg.channel}:{msg.ts}")
    if not await ch.claim(session, b, event_id):  # a retry (X-Slack-Retry-Num) or a replay: answered, nothing runs
        return {"ok": True, "duplicate": True}
    background.add_task(_answer, request, b.row.id, msg)
    return {"ok": True}


async def _answer(request: Request, binding_id: str, msg: ch.Incoming) -> None:
    """After Slack had its 200: start the run (or resume it with the person's answer), saying so in the thread."""
    app = request.app
    try:
        async with app.state.db.sessionmaker() as s:
            b = await ch.load(s, app.state.keyring, binding_id)
            if b is None:
                return
            await _converse(request, s, b, ch.SlackApi(b.token), msg)
    except Exception:  # Slack has its answer: what failed is logged, and said in the thread when it can be
        log.exception("slack.answer_failed", binding=binding_id)


async def _say_later(request: Request, binding_id: str, reply: ch.Reply) -> None:
    """Post `reply` after Slack had its answer (the request's own session is closed by then)."""
    try:
        async with request.app.state.db.sessionmaker() as s:
            b = await ch.load(s, request.app.state.keyring, binding_id)
            if b is not None:
                await _say(s, b, ch.SlackApi(b.token), reply)
    except Exception:
        log.exception("slack.post_crashed", binding=binding_id)


async def _say(s: AsyncSession, b: ch.Bound, api: ch.SlackApi, reply: ch.Reply) -> str | None:
    try:
        ts = await ch.post(api, reply)
        await ch.works_again(s, b.row)
        return ts
    except ch.SlackError as exc:
        log.warning("slack.post_failed", binding=b.row.id, error=exc.code)
        if exc.code in ch.FINAL:  # the builder sees why nothing is answered
            row = await s.get(ChannelBinding, b.row.id)
            if row is not None:
                row.status, row.last_error = "error", exc.plain
                await s.commit()
        return None


@dataclass
class Talk:
    """A person's message to a deployment from a chat app (Slack, Teams), and how to answer in its thread."""

    b: ch.Bound
    key: str  # the chat app's thread (channel_thread.external_key)
    user: str  # the person, as the chat app names them (channel_thread.started_by)
    text: str
    me: str  # the run's end user
    channel: str  # channel_thread.channel and .thread_ts: where the replies go
    thread_ts: str
    say: Callable[[str, str | None], Awaitable[str | None]]  # (text, the message it replaces) -> the posted one
    labels: Callable[[str | None, bool], dict[str, str]]  # (the "Working on it…" message, AI notice) -> run labels
    email: Callable[[], Awaitable[str]]  # the address the chat app has for the person ("": it did not say)
    files: bool  # the message came with files, which are not read: the person is told


async def _converse(request: Request, s: AsyncSession, b: ch.Bound, api: ch.SlackApi, msg: ch.Incoming) -> None:
    async def say(text: str, ts: str | None) -> str | None:
        return await _say(s, b, api, ch.Reply(msg.channel, msg.thread_ts, text, ts=ts))

    def labels(progress: str | None, notice: bool) -> dict[str, str]:
        return ch.labels(b.row.id, msg.channel, msg.thread_ts, progress, notice)

    async def email() -> str:
        try:
            return _profile_email(await _slack_person(api, msg.user))
        except ch.SlackError:
            return ""

    me = ch.end_user(b.dep.id, msg.team, msg.user)
    talk = Talk(b, msg.key, msg.user, msg.text, me, msg.channel, msg.thread_ts, say, labels, email, msg.files)
    await _talk(request, s, talk)


async def _asked_by(s: AsyncSession, talk: Talk) -> dict[str, str]:
    """The run labels that say who asked, for the rules against deciding one's own run (`approvers.starters`): the
    person as the chat app names them, and the member with the address it has for them. That address may be another
    workspace's word: here it only keeps someone from deciding."""
    out = {approvers.STARTED_BY_CHAT: talk.user}
    email = await talk.email()
    member = await approvers.member_with(s, email) if email else approvers.UNKNOWN
    return out | ({approvers.STARTED_BY: member} if member else {})


async def _talk(request: Request, s: AsyncSession, talk: Talk) -> None:
    """Start the run of a person's message (or resume it with their answer), saying so in their thread."""
    b, me = talk.b, talk.me
    if not b.dep.active:
        await talk.say(ch.OFF, None)
        return
    wf = await pinned(s, b.dep)
    if input_shape(wf, None).field is None:
        await talk.say(ch.NO_TEXT_INPUT, None)
        return
    if not talk.text:
        await talk.say(ch.FILES_ONLY, None)
        return
    ct = await s.scalar(
        select(ChannelThread).where(ChannelThread.binding_id == b.row.id, ChannelThread.external_key == talk.key)
    )
    thread = await s.get(Thread, ct.thread_id) if ct is not None else None
    asked: InterruptTask | None = None
    if thread is not None:
        pending = list(
            await s.scalars(
                select(InterruptTask)
                .where(InterruptTask.thread_id == thread.id, InterruptTask.status == "pending")
                .order_by(InterruptTask.created_at.desc())
            )
        )
        if any(t.kind in approval_links.KINDS for t in pending):
            await talk.say(ch.WAITS_APPROVAL, None)
            return
        if thread.status == "running" or thread.id in request.app.state.runner.active_by_thread:
            await talk.say(ch.BUSY, None)
            return
        asked = next((t for t in pending if (t.kind or "input") == "input"), None)
    try:
        await count_call(request, s, b.dep, wf)  # the deployment's and the project's rate limits
        await enduser_limits.check(request, s, b.dep, me)  # and each Slack person's (AIQ-09)
    except TooManyRequests:
        await talk.say(ch.TOO_MANY, None)
        return
    if talk.files:
        await talk.say(ch.FILES_LEFT, None)
    progress = await talk.say(ch.WORKING, None)
    new = thread is None
    thread_id = thread.id if thread is not None else new_id("th")
    labels = talk.labels(progress, new)
    version_id = b.dep.version_id
    if not new:
        wf, version_id = await _continue_on(s, b.dep, wf, thread_id)
    else:  # a new conversation: a canary's share of them runs its candidate (AIQ-03)
        wf, version_id = await rollout.serve(s, b.dep, wf, me)
    runner = request.app.state.runner
    try:
        if asked is not None:
            iid = await approvers.check_pending(s, thread_id, asked.id, approvers.CALLER)
            value = answer_value({"kind": asked.kind, "payload": asked.payload}, None, talk.text, None)
            await runner.start(
                wf, thread_id=thread_id, resume=ResumeSpec(value, iid), deployment_id=b.dep.id, version_id=version_id,
                labels=labels, decided_by=None,
            )  # fmt: skip
        else:
            labels |= await _asked_by(s, talk)
            context = _context(wf, {}, CurrentUser(id=me, org_id=b.org_id, role="api"))
            await runner.start(
                wf, thread_id=thread_id, input=run_input(input_shape(wf, None), talk.text), context=context,
                deployment_id=b.dep.id, version_id=version_id, labels=labels, end_user=me,
            )  # fmt: skip
    except Exception as exc:
        text = (
            ch.HELD if isinstance(exc, RunsHeld) else SPENT if isinstance(exc, SpendingCapReached)
            else ch.TOO_MANY if isinstance(exc, TooManyRequests) else ch.BUSY if isinstance(exc, Conflict)
            else ASKED_ELSEWHERE if isinstance(exc, Forbidden)
            else ch.SORRY
        )  # fmt: skip
        if not isinstance(exc, DomainError):
            log.exception(f"{b.row.kind}.start_failed", binding=b.row.id)
        await talk.say(text, progress)
        return
    if new:
        s.add(ChannelThread(
            id=new_id("cht"), binding_id=b.row.id, external_key=talk.key, thread_id=thread_id, channel=talk.channel,
            thread_ts=talk.thread_ts, started_by=talk.user,
        ))  # fmt: skip
        try:
            await s.commit()
        except IntegrityError:  # the same chat thread started twice at once: this run still replies by its labels
            await s.rollback()


def _obj(value: Any) -> dict[str, Any]:
    """A part of Slack's payload that should be an object (anything else counts as an empty one)."""
    return value if isinstance(value, dict) else {}


class Refusal(Exception):
    """Why a Slack person may not decide: shown to them only."""


@public_router.post("/channels/slack/{binding_id}/interactions")
async def slack_interaction(
    binding_id: str,
    request: Request,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> Any:
    """Slack's interactivity: Approve and Deny decide as the member of the organisation whose e-mail address Slack has
    for the person who pressed the button, after the same checks as the Inbox. Anyone else is told so, privately."""
    b, raw = await _signed(request, session, binding_id)
    own = await request.app.state.org_settings.for_project(settings, b.project_id)
    await request.app.state.ratelimit.hit((f"slack-press:{b.row.id}", own.rate_limit_per_webhook))
    try:
        payload = json.loads(dict(parse_qsl(raw.decode(), max_num_fields=20)).get("payload") or "{}")
    except (ValueError, UnicodeDecodeError):
        raise InvalidInput("send Slack's interaction payload") from None
    if not isinstance(payload, dict) or payload.get("type") != "block_actions":
        return Response(status_code=200)
    actions = payload.get("actions") if isinstance(payload.get("actions"), list) else []
    action = actions[0] if actions and isinstance(actions[0], dict) else {}
    pressed = str(action.get("action_id") or "")
    if pressed not in ("approve", "deny"):
        return Response(status_code=200)
    user, container, message = _obj(payload.get("user")), _obj(payload.get("container")), _obj(payload.get("message"))
    who = str(user.get("id") or "")
    team = str(_obj(payload.get("team")).get("id") or user.get("team_id") or "")
    channel = str(_obj(payload.get("channel")).get("id") or container.get("channel_id") or "")
    thread_ts = str(message.get("thread_ts") or container.get("thread_ts") or "") or None
    if not SLACK_ID.match(who) or not channel or (b.row.config or {}).get("team_id") not in (None, team):
        return Response(status_code=200)
    api = ch.SlackApi(b.token)

    async def identify(ct: ChannelThread) -> str:
        return await _slack_email(api, ct, who)

    def labels(ct: ChannelThread) -> dict[str, str]:
        return ch.labels(b.row.id, ct.channel, ct.thread_ts, None, False)

    try:
        await _decide(request, session, settings, b, str(action.get("value") or ""), pressed, who, identify, labels)
    except Refusal as why:
        background.add_task(_say_later, request, b.row.id, ch.Reply(channel, thread_ts, str(why), user=who))
        return Response(status_code=200)
    done = f"{'Approved' if pressed == 'approve' else 'Denied'} by <@{who}>."
    shown = message.get("blocks")
    blocks = [
        blk for blk in (shown if isinstance(shown, list) else [])
        if isinstance(blk, dict) and blk.get("block_id") != f"decide:{action.get('value')}"
    ]  # fmt: skip
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": done}]})
    if message.get("ts"):
        background.add_task(
            _say_later, request, b.row.id, ch.Reply(channel, thread_ts, done, blocks=blocks, ts=str(message["ts"]))
        )
    return Response(status_code=200)


async def _slack_person(api: ch.SlackApi, who: str) -> dict[str, Any]:
    return _obj((await api.call("users.info", user=who)).get("user"))


def _profile_email(person: dict[str, Any]) -> str:
    return str(_obj(person.get("profile")).get("email") or "").strip().lower()


async def _slack_email(api: ch.SlackApi, ct: ChannelThread, who: str) -> str:
    """The e-mail address Slack has for its person `who`, when it can be trusted; else `Refusal`."""
    try:
        found = await _slack_person(api, who)
    except ch.SlackError:
        raise Refusal("Slack could not say who you are just now: try again, or decide in the Inbox.") from None
    email = _profile_email(found)
    # a person of another workspace (Slack Connect) has an address that workspace's admins set: never trusted
    if not email or found.get("is_bot") or found.get("deleted") or found.get("team_id") not in (None, ct_team(ct)):
        raise Refusal(NOT_MEMBER)
    return email


async def _decide(
    request: Request, s: AsyncSession, settings: Settings, b: ch.Bound, iid: str, pressed: str, who: str,
    identify: Callable[[ChannelThread], Awaitable[str]], labels: Callable[[ChannelThread], dict[str, str]],
) -> InterruptTask:  # fmt: skip
    """Decide `iid` as the member the chat app's person `who` is (`identify` gives their e-mail address, or raises
    `Refusal`), or raise `Refusal` saying why not. `labels`: where the resumed run replies."""
    task = await s.get(InterruptTask, iid) if iid else None
    ct = (
        await s.scalar(
            select(ChannelThread).where(ChannelThread.binding_id == b.row.id, ChannelThread.thread_id == task.thread_id)
        )
        if task is not None
        else None
    )
    if task is None or ct is None:  # another assistant's (or no longer there): the same answer
        raise Refusal("This approval is no longer there: its conversation was deleted.")
    inbox = f"{(settings.public_url or '').rstrip('/')}/inbox?item={task.id}"
    if (b.row.config or {}).get("approvals") is False:
        raise Refusal(f"Approvals of this assistant are decided in the AgentCanvas Inbox: {inbox}")
    if task.kind not in approval_links.KINDS:
        raise Refusal(f"This needs an answer written in the AgentCanvas Inbox: {inbox}")
    if task.status == "expired":
        raise Refusal("This approval expired: nobody answered it in time, and its run was cancelled.")
    if task.status != "pending":
        raise Refusal(f"This was already {task.status}.")
    own = await s.scalar(select(Organization.settings).where(Organization.id == b.org_id))
    if settings.auth_mode == "matura" or mfa.server_requires(settings) or mfa.org_requires(own):
        raise Refusal(f"Your organisation decides approvals after a multi-factor sign-in: {inbox}")
    email = await identify(ct)
    uid = await s.scalar(select(AppUser.id).where(func.lower(AppUser.email) == email, has_signed_in()).limit(1))
    member = (
        await s.execute(
            select(Membership.role, Membership.custom_role).where(
                Membership.org_id == b.org_id, Membership.user_id == uid, Membership.accepted.is_(True),
                Membership.suspended.is_(False),
            )
        )
    ).first() if uid else None  # fmt: skip
    if uid is None or member is None:
        raise Refusal(NOT_MEMBER if b.row.kind == "slack" else NOT_MEMBER_TEAMS)
    if (closed := await offboarding.closed(s, b.org_id)) is not None:
        raise Refusal(offboarding.refusal(closed).detail)
    member_role, custom_role = member
    defs = await roles.definitions(s, b.org_id)
    access = await project_access.load(s, b.org_id, uid, member_role, custom_role=custom_role, defs=defs)
    role = access.role_in(b.project_id)
    policy = approvers.Approvers.of(task.approvers)
    if role is None or not approvers.entitled(policy, role, access.permissions_in(b.project_id) or ()):
        raise Refusal("Your role in this project cannot decide approvals: it needs reviewer or above.")
    user = CurrentUser(id=uid, org_id=b.org_id, role=role, email=email, memberships={b.org_id: member_role})
    t = await _thread(s, task.thread_id)
    asked_by = (await approvers.asked_labels(s, [task.id])).get(approvers.STARTED_BY_CHAT) or ct.started_by
    if asked_by == who:  # known without an address: the chat app names the same person
        if not (await org_settings.of_org(s, settings, b.org_id)).approve_own_runs:
            raise Refusal("Your organisation does not let you approve a request you made: ask another reviewer.")
        if policy.not_initiator:
            raise Refusal("This step may not be decided by the person who asked for it: ask another reviewer.")
    try:
        await _not_your_own(s, settings, user, [task])
        await approvers.check(s, [task], approvers.Decider(uid, role, b.org_id))
    except Forbidden as exc:
        raise Refusal(exc.detail[:1].upper() + exc.detail[1:] + ".") from None
    value = approval_links.decision(task.kind, task.payload, pressed, None)
    request.state.user = user  # the audit log's actor: the member who pressed the button
    note(request, target=f"interrupt_id={task.id}", kind=task.kind, action=pressed, via=b.row.kind,
         payload_sha256=payload_hash(value))  # fmt: skip
    wf, target_kw = await _thread_target(s, settings, t)
    try:
        await request.app.state.runner.start(
            wf, thread_id=t.id, resume=ResumeSpec(value, task.id), user_id=uid, decided_by=uid, labels=labels(ct),
            **target_kw,
        )  # fmt: skip
    except DomainError as exc:
        request.state.user = None  # nothing was decided
        request.state.audit = {}
        raise Refusal(ch.HELD if isinstance(exc, RunsHeld) else f"This could not be decided: {exc.detail}") from None
    return task


def ct_team(ct: ChannelThread) -> str:
    """The Slack workspace (or Teams tenant) of a binding's thread (its key starts with it)."""
    return ct.external_key.split(":", 1)[0]


# =========================================================================================== Teams (HELP-5b) ===
SECRET = re.compile(r"^[\x21-\x7e]{10,200}$")  # a client secret: printable, no spaces


class TeamsIn(BaseModel):
    app_id: str | None = Field(
        default=None, max_length=36, description="the Azure Bot's Microsoft App ID (Configuration), a GUID"
    )
    tenant_id: str | None = Field(
        default=None, max_length=36, description="the Directory (tenant) ID the bot's app registration is in"
    )
    app_password: str | None = Field(
        default=None, max_length=200, description="a client secret of the app registration (Certificates & secrets)"
    )
    enabled: bool | None = Field(default=None, description="off: Teams messages are not answered")
    approvals: bool | None = Field(default=None, description="approvals may be decided with the cards' buttons")


class TeamsOut(BaseModel):
    deployment_id: str
    connected: bool = Field(description="a Teams bot is set up for this deployment (false: nothing saved yet)")
    id: str | None = None
    enabled: bool = False
    status: str = Field(default="new", description="new: waits for its App ID, tenant and secret; ready; error")
    last_error: str | None = None
    app_id: str | None = None
    tenant_id: str | None = None
    secret_set: bool = False
    approvals: bool = True
    messaging_url: str | None = Field(default=None, description="the Azure Bot's Configuration > Messaging endpoint")
    updated_at: datetime | None = None


async def _teams_binding(session: AsyncSession, dep_id: str) -> ChannelBinding | None:
    q = select(ChannelBinding).where(ChannelBinding.deployment_id == dep_id, ChannelBinding.kind == "teams")
    return await session.scalar(q)


async def _teams_out(request: Request, session: AsyncSession, dep: Any, row: ChannelBinding | None) -> TeamsOut:
    if row is None:
        return TeamsOut(deployment_id=dep.id, connected=False)
    secret = await ch.secret_of(session, request.app.state.keyring, await _org(session, dep.id), row)
    cfg = row.config or {}
    return TeamsOut(
        deployment_id=dep.id, connected=True, id=row.id, enabled=row.enabled, status=row.status,
        last_error=row.last_error, app_id=cfg.get("app_id"), tenant_id=cfg.get("tenant_id"),
        secret_set=bool(secret.get("app_password")), approvals=cfg.get("approvals", True) is not False,
        messaging_url=f"{api_base(request)}/v1/channels/teams/{row.id}/messages", updated_at=row.updated_at,
    )  # fmt: skip


@router.get("/deployments/{dep_id}/channels/teams", response_model=TeamsOut)
async def get_teams_channel(dep_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> TeamsOut:
    """The deployment's Teams bot: whether it is set up and working, and the messaging endpoint for its Azure Bot.
    Never its client secret. Reading it creates nothing."""
    dep = await DeploymentService(session).require(dep_id)
    return await _teams_out(request, session, dep, await _teams_binding(session, dep_id))


@router.put("/deployments/{dep_id}/channels/teams", response_model=TeamsOut)
async def put_teams_channel(
    dep_id: str,
    body: TeamsIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> TeamsOut:
    """Set up the deployment's Teams bot (the first call makes its messaging endpoint), save its App ID, tenant ID
    and client secret (checked with Microsoft's sign-in once all three are known), switch it on or off, or say
    whether approvals are decided in Teams."""
    dep = await DeploymentService(session).require(dep_id)
    keyring = request.app.state.keyring
    org_id = await _org(session, dep_id)
    row = await _teams_binding(session, dep_id)
    if row is None:
        row = ChannelBinding(id=new_id("chb"), deployment_id=dep_id, kind="teams", config={}, created_by=user.id)
        session.add(row)
    secret = await ch.secret_of(session, keyring, org_id, row)
    cfg = dict(row.config or {})
    changed = False
    for name in ("app_id", "tenant_id"):
        value = getattr(body, name)
        if value is None:
            continue
        value = value.strip().lower()
        if not teams.GUID.match(value):
            what = "App ID" if name == "app_id" else "tenant ID"
            raise InvalidInput(f"the {what} is a GUID like 00000000-0000-0000-0000-000000000000: copy it again")
        if name == "tenant_id" and cfg.get("tenant_id") not in (None, value) and row.status == "ready":
            raise InvalidInput("this bot answers another tenant already: remove Teams here first")
        changed |= cfg.get(name) != value
        cfg[name] = value
    if body.app_password is not None:
        password = body.app_password.strip()
        if not SECRET.match(password):
            raise InvalidInput("that is not a client secret: copy its Value (not its ID) from Certificates & secrets")
        secret["app_password"] = password
        changed = True
    if changed and cfg.get("app_id") and cfg.get("tenant_id") and secret.get("app_password"):
        try:
            await teams.TeamsApi(cfg["app_id"], cfg["tenant_id"], secret["app_password"]).token(fresh=True)
        except teams.TeamsError as exc:
            raise InvalidInput(f"Microsoft did not sign the bot in: {exc.plain}") from None
    if body.approvals is not None:
        cfg["approvals"] = body.approvals
    if body.enabled is not None:
        row.enabled = body.enabled
    row.config = cfg
    if changed:
        row.secret_enc = await ch.seal(session, keyring, org_id, secret)
        row.status = "ready" if cfg.get("app_id") and cfg.get("tenant_id") and secret.get("app_password") else "new"
        row.last_error = None
    note(request, enabled=body.enabled, approvals=body.approvals, app_id=cfg.get("app_id"),
         tenant_id=cfg.get("tenant_id"), secret_changed=body.app_password is not None)  # fmt: skip
    await session.commit()
    await session.refresh(row)
    return await _teams_out(request, session, dep, row)


@router.delete("/deployments/{dep_id}/channels/teams", status_code=204)
async def delete_teams_channel(dep_id: str, session: AsyncSession = Depends(get_session)) -> Response:
    """Remove the deployment's Teams bot here: its client secret is deleted and Teams' calls are refused (the
    conversations stay). Remove the app in Teams and the Azure Bot too."""
    await DeploymentService(session).require(dep_id)
    row = await _teams_binding(session, dep_id)
    if row is not None:
        await session.delete(row)
        await session.commit()
    return Response(status_code=204)


@router.get(
    "/deployments/{dep_id}/channels/teams/package",
    responses={200: {"content": {"application/zip": {}}, "description": "the Teams app package"}},
)
async def get_teams_package(dep_id: str, request: Request, session: AsyncSession = Depends(get_session)) -> Response:
    """The Teams app package (manifest.json and two icons, in a zip) to upload in Teams (Apps > Manage your apps >
    Upload an app) or the Teams admin centre. Needs the bot's App ID; it holds no secret."""
    dep = await DeploymentService(session).require(dep_id)
    row = await _teams_binding(session, dep_id)
    app_id = (row.config or {}).get("app_id") if row is not None else None
    if not app_id:
        raise InvalidInput("save the bot's App ID first")
    wf = await pinned(session, dep)
    website = (request.app.state.settings.public_url or "").rstrip("/") or api_base(request)
    data = teams.package(teams.manifest(wf.name, app_id, website))
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", wf.name).strip("-")[:40] or "assistant"
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}-teams.zip"'})  # fmt: skip


async def _teams_say(s: AsyncSession, b: ch.Bound, api: teams.TeamsApi, reply: teams.Reply) -> str | None:
    try:
        posted = await teams.post(api, reply)
        await ch.works_again(s, b.row)
        return posted
    except teams.TeamsError as exc:
        log.warning("teams.post_failed", binding=b.row.id, error=exc.code)
        if exc.code in teams.FINAL and exc.code != "not_found":  # the builder sees why nothing is answered
            row = await s.get(ChannelBinding, b.row.id)
            if row is not None:
                row.status, row.last_error = "error", exc.plain
                await s.commit()
        return None


async def _teams_later(request: Request, binding_id: str, reply: teams.Reply) -> None:
    """Post `reply` after Teams had its answer (the request's own session is closed by then)."""
    try:
        async with request.app.state.db.sessionmaker() as s:
            b = await ch.load(s, request.app.state.keyring, binding_id, kind="teams")
            if b is not None:
                await _teams_say(s, b, teams.api_for(b), reply)
    except Exception:
        log.exception("teams.post_crashed", binding=binding_id)


async def _teams_answer(request: Request, binding_id: str, msg: teams.Incoming) -> None:
    """After Teams had its answer: start the run (or resume it with the person's answer), saying so in the chat."""
    app = request.app
    try:
        async with app.state.db.sessionmaker() as s:
            b = await ch.load(s, app.state.keyring, binding_id, kind="teams")
            if b is None:
                return
            api = teams.api_for(b)

            async def say(text: str, replace: str | None) -> str | None:
                return await _teams_say(s, b, api, teams.Reply(msg.conversation, text, replace=replace))

            def labels(progress: str | None, notice: bool) -> dict[str, str]:
                return teams.labels(b.row.id, msg.conversation, progress, notice)

            async def email() -> str:
                try:
                    return str((await api.member(msg.conversation, msg.user)).get("email") or "").strip().lower()
                except teams.TeamsError:
                    return ""

            me = teams.end_user(b.dep.id, msg.tenant, msg.aad, msg.user)
            talk = Talk(
                b, msg.key, msg.user, msg.text, me, msg.conversation, msg.conversation, say, labels, email, msg.files
            )
            await _talk(request, s, talk)
    except Exception:  # Teams has its answer: what failed is logged, and said in the chat when it can be
        log.exception("teams.answer_failed", binding=binding_id)


async def _teams_email(api: teams.TeamsApi, ct: ChannelThread, msg: teams.Incoming) -> str:
    """The e-mail address Teams has for the person who pressed a button, when it can be trusted; else `Refusal`."""
    try:
        found = await api.member(msg.conversation, msg.user)
    except teams.TeamsError:
        raise Refusal("Teams could not say who you are just now: try again, or decide in the Inbox.") from None
    email = str(found.get("email") or "").strip().lower()
    tenant = str(found.get("tenantId") or msg.tenant).lower()
    # a guest, or a person of another tenant, has an address another directory vouches for: never trusted
    if (
        not email
        or found.get("userRole") == "guest"
        or tenant != ct_team(ct).lower()
        or (msg.aad and found.get("aadObjectId") not in (None, msg.aad))
    ):
        raise Refusal(NOT_MEMBER_TEAMS)
    return email


@public_router.post("/channels/teams/{binding_id}/messages")
async def teams_messages(
    binding_id: str,
    request: Request,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> Any:
    """Teams' Bot Connector: a person's message to the bot (a personal chat, or a mention in a channel or a group
    chat) starts or continues a conversation with the deployment, answered in the same place; a card's Approve or
    Deny decides as the matching member, after the Inbox's checks. Every request carries Microsoft's signed token,
    checked before anything else. Answered at once; a message seen before starts nothing."""
    raw = await request.body()
    try:
        activity = json.loads(raw or b"{}")
    except ValueError:
        activity = None
    act: dict[str, Any] = activity if isinstance(activity, dict) else {}
    b = await ch.load(session, request.app.state.keyring, binding_id, kind="teams")
    try:
        await teams.verify(b, request.headers.get("authorization", ""), act)
    except Refused as exc:
        log.info("teams.refused", binding=binding_id[:40], reason=str(exc)[:100])
        raise Unauthorized("the request is not signed by Microsoft for this bot") from None
    assert b is not None
    msg = teams.incoming(b, act)
    if msg is None or not b.row.enabled:
        return Response(status_code=200)
    if not teams.service_ok(msg.service_url):  # signed, yet not Microsoft's Bot Connector: the token never goes there
        log.warning("teams.service_refused", binding=b.row.id)
        return Response(status_code=200)
    cfg = b.row.config or {}
    if cfg.get("service_url") != msg.service_url:  # where this tenant's Bot Connector is (it may move)
        b.row.config = {**cfg, "service_url": msg.service_url}
        await session.commit()
    own = await request.app.state.org_settings.for_project(request.app.state.settings, b.project_id)
    await request.app.state.ratelimit.hit((f"teams:{b.row.id}", own.rate_limit_per_webhook))
    if not await ch.claim(session, b, f"{msg.conversation}:{msg.activity_id}"):  # sent again: nothing runs
        return Response(status_code=200)
    if msg.value is not None:
        await _teams_press(request, session, settings, background, b, msg)
        return Response(status_code=200)
    background.add_task(_teams_answer, request, b.row.id, msg)
    return Response(status_code=200)


async def _teams_press(
    request: Request, s: AsyncSession, settings: Settings, background: BackgroundTasks, b: ch.Bound,
    msg: teams.Incoming,
) -> None:  # fmt: skip
    """A card's Approve or Deny: decided as the member Teams' person is, or they are told why not."""
    value = msg.value or {}
    pressed, iid = str(value.get("decision") or ""), str(value.get("interrupt") or "")[:100]
    if pressed not in ("approve", "deny") or not iid:
        return
    api = teams.api_for(b)

    async def identify(ct: ChannelThread) -> str:
        return await _teams_email(api, ct, msg)

    def labels(ct: ChannelThread) -> dict[str, str]:
        return teams.labels(b.row.id, ct.channel, None, False)

    try:
        task = await _decide(request, s, settings, b, iid, pressed, msg.user, identify, labels)
    except Refusal as why:  # Teams cannot show a bot's message to one person in a channel: it names them
        who = msg.name or "Sorry"
        background.add_task(_teams_later, request, b.row.id, teams.Reply(msg.conversation, f"{who}: {why}"))
        return
    if msg.reply_to:
        done = teams.decided(question_of({"kind": task.kind, "payload": task.payload}), pressed, msg.name)
        done.conversation, done.replace = msg.conversation, msg.reply_to
        background.add_task(_teams_later, request, b.row.id, done)
