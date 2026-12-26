"""Talk to a deployment from Slack (HELP-5a).

A builder connects a published deployment to a Slack app of their own (Publish > Share & embed > **Slack**): the
panel gives an app manifest to paste into api.slack.com, and takes the two values Slack then shows, the bot token
and the signing secret. Both are encrypted with the organisation's data key (`channel_binding.secret_enc`).

People then mention the bot in a channel, or write to it directly:

- **Events** (`POST /v1/channels/slack/{binding}/events`): every request is checked against the app's signing
  secret (Slack's `v0` HMAC of the timestamp and the body, at most five minutes old) before anything else; an unknown
  binding is the same 401. Slack's URL check is answered. A message is answered 200 at once, as Slack asks, and
  handled after the answer: Slack's retries (`X-Slack-Retry-Num`) and any event seen before (its `event_id`, in the
  shared dedup table) start nothing. A message starts a run of the deployment, or continues the conversation of its
  Slack thread; an answer to a question the run asked resumes it. Each Slack person is the run's end user
  (`slack:<deployment>:<team>:<user>`), so the deployment's limits per end user count them.
- **Replies**: "Working on it…" is posted in the thread at once, and replaced by the answer when the run ends (the
  server the run ends on renders it, encrypted in the `channel_reply` outbox, and every server posts due replies at
  least once, services/outbox.py). The first reply of a thread says it is an AI. Run text is escaped, so it cannot
  mention `@channel` or make disguised links. A run that waits for an approval posts Approve and Deny buttons.
- **Interactions** (`POST /v1/channels/slack/{binding}/interactions`): a button decides as the person who pressed
  it, with the Inbox's own checks. The Slack person is matched to a member of the organisation by their e-mail
  address (`users.info`); anyone else is told, privately, that they cannot decide. The decision is audited like
  the Inbox's (`slack_interaction`, the member as its actor).

Nothing here reaches any host but slack.com (the pinned-address HTTP path of the flow steps); tests answer from a
fake Slack (`SlackApi.transport`).
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db import rls
from agentcanvas.db.models import (
    ChannelBinding,
    ChannelReply,
    ChannelThread,
    Deployment,
    EventDedup,
    Project,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.ids import new_id
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.security.kms import Keyring
from agentcanvas.services import webhook_auth
from agentcanvas.services.outbox import OutboxJob, Outcome
from agentcanvas.services.run_results import from_handle
from agentcanvas.services.share import answer_text, default_ai_notice, input_shape, question_of

log = get_logger(__name__)

API = "https://slack.com/api/"
HOSTS = ["slack.com"]
DEDUP_S = 86400  # Slack retries for about an hour; an event id is remembered for a day
MAX_TEXT = 3500  # characters of a reply (Slack shows about 4000 before it folds a message)
MAX_DETAIL = 1500  # characters of what an approval shows
MAX_ABOUT = 600  # of each field shown beside what an approval asks
MAX_IN = 8000  # characters of a person's message the run gets
WORKING = "Working on it…"
SORRY = "Something went wrong while this ran. Please try again, or tell the people who built this assistant."
GUARD_BLOCKED = "The answer was withheld by your organisation's safety rules."
STOPPED = "This run was stopped."
RESTARTED = "The service restarted while this ran; please send your message again."
HELD = "This assistant is paused by your organisation's admins for now. Please try again later."
BUSY = "I am still working on your last message in this thread: wait for its answer, then write again."
WAITS_APPROVAL = "This conversation waits for an approval: use the buttons above, or ask a reviewer in AgentCanvas."
TOO_MANY = "Too many messages for now: please try again in a minute."
OFF = "This assistant is not available any more: ask the people who built it."
NO_TEXT_INPUT = "This assistant cannot take messages: its workflow has no text input. Tell the people who built it."
FILES_ONLY = "I cannot read files here: please write your message as text."
FILES_LEFT = "I cannot read files here, so I answer your text only."
ASKS = "Reply in this thread to answer."
TIMER = "This waits before it goes on; the answer comes here when it is done."
SCOPES = ["app_mentions:read", "chat:write", "im:history", "users:read", "users:read.email"]
EVENTS = ["app_mention", "message.im"]
# what Slack's errors mean for the builder, said plainly (the status of the binding, its last error)
ERRORS = {
    "invalid_auth": "Slack did not accept the bot token: copy it again from OAuth & Permissions",
    "not_authed": "Slack did not accept the bot token: copy it again from OAuth & Permissions",
    "token_revoked": "the bot token was revoked: reinstall the app and copy the new one",
    "account_inactive": "the bot's Slack account is deactivated",
    "missing_scope": "the Slack app lacks a permission (scope) it needs: create it from the manifest again",
    "not_in_channel": "the bot is not in that channel: invite it first (/invite @your-bot)",
    "channel_not_found": "Slack has no such channel that the bot can see",
    "ratelimited": "Slack asked to slow down",
}
FINAL = {"invalid_auth", "not_authed", "token_revoked", "account_inactive", "channel_not_found", "not_in_channel",
         "is_archived", "missing_scope", "msg_too_long", "no_text", "invalid_blocks"}  # fmt: skip
GONE = {"message_not_found", "cant_update_message", "edit_window_closed"}  # a "Working on it…" to post anew


class SlackError(Exception):
    """Slack refused a call (`ok: false`), or could not be reached. `code` is Slack's error, or `unreachable`."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}{': ' + detail if detail else ''}")
        self.code = code

    @property
    def plain(self) -> str:
        return ERRORS.get(self.code, f"Slack answered {self.code}")


# --------------------------------------------------------------------------------------------- Slack's API ---
class SlackApi:
    """Slack Web API calls with one bot token, to slack.com only (the address checked as it is called, no redirects,
    the answer's size capped). `transport`: tests answer from a fake Slack (an httpx transport)."""

    transport: Any = None  # the class default tests set; never a real Slack in tests

    def __init__(self, token: str, transport: Any = None):
        self.token = token
        self._transport = transport if transport is not None else SlackApi.transport

    async def call(self, method: str, **params: Any) -> dict[str, Any]:
        from agentcanvas.adapters.langchain.nodes import ToolException, http_request

        form = {k: json.dumps(v) if isinstance(v, (list, dict)) else str(v) for k, v in params.items() if v is not None}
        try:
            answer = await http_request(
                "POST", API + method, allowed=HOSTS, who="Slack", content=urlencode(form).encode(), timeout=10,
                headers={"Authorization": f"Bearer {self.token}",
                         "Content-Type": "application/x-www-form-urlencoded; charset=utf-8"},
                max_bytes=200_000, transport=self._transport,
            )  # fmt: skip
        except ToolException as exc:
            raise SlackError("refused", str(exc)) from None
        except Exception as exc:  # noqa: BLE001 - a network failure, said plainly
            raise SlackError("unreachable", type(exc).__name__) from None
        if answer.status_code == 429:
            raise SlackError("ratelimited")
        try:
            got = json.loads(answer.text())
        except ValueError:
            raise SlackError("unreadable", f"HTTP {answer.status_code}") from None
        if not isinstance(got, dict) or not got.get("ok"):
            raise SlackError(str((got or {}).get("error") or f"HTTP {answer.status_code}"))
        return got


def escape(text: str) -> str:
    """Run text as Slack shows it: no `@channel`, mentions or disguised links (`<…>` and `&` are escaped)."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def cut(text: str, limit: int = MAX_TEXT) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


_LINK = re.compile(r"<([^<>|]*)(?:\|([^<>]*))?>")


def plain(text: str, bot_user: str | None = None) -> str:
    """A person's Slack message as plain text: the bot's own mention dropped, other mentions, channels and links as
    their names, Slack's escapes undone."""

    def one(m: re.Match[str]) -> str:
        target, label = m.group(1), m.group(2)
        if target.startswith("@"):
            return "" if bot_user and target[1:] == bot_user else f"@{label or target[1:]}"
        if target.startswith("#"):
            return f"#{label or target[1:]}"
        if target.startswith("!"):
            return f"@{label or target[1:].split('^')[0]}"
        return f"{label} ({target})" if label and label != target else target

    out = _LINK.sub(one, text or "")
    out = out.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return re.sub(r"[ \t]+", " ", out).strip()[:MAX_IN]


def manifest(name: str, events_url: str, interactions_url: str) -> dict[str, Any]:
    """The Slack app manifest a builder pastes at api.slack.com/apps > Create New App > From a manifest."""
    short = re.sub(r"\s+", " ", name).strip()[:35] or "AgentCanvas assistant"
    return {
        "display_information": {"name": short, "description": "An AgentCanvas assistant"},
        "features": {
            "bot_user": {"display_name": short, "always_online": True},
            "app_home": {"messages_tab_enabled": True, "messages_tab_read_only_enabled": False},
        },
        "oauth_config": {"scopes": {"bot": SCOPES}},
        "settings": {
            "event_subscriptions": {"request_url": events_url, "bot_events": EVENTS},
            "interactivity": {"is_enabled": True, "request_url": interactions_url},
            "org_deploy_enabled": False,
            "socket_mode_enabled": False,
            "token_rotation_enabled": False,
        },
    }


# ------------------------------------------------------------------------------------------------ bindings ---
@dataclass
class Bound:
    """A binding with what handling its requests needs, read once: its deployment, organisation and secrets."""

    row: ChannelBinding
    dep: Deployment
    org_id: str
    project_id: str
    secret: dict[str, Any] = field(repr=False)

    @property
    def token(self) -> str:
        return str(self.secret.get("bot_token") or "")

    @property
    def bot_user(self) -> str | None:
        return (self.row.config or {}).get("bot_user_id")


async def secret_of(session: AsyncSession, keyring: Keyring, org_id: str, row: ChannelBinding) -> dict[str, Any]:
    if not row.secret_enc:
        return {}
    return json.loads((await keyring.cipher(session, org_id)).decrypt(row.secret_enc))


async def seal(session: AsyncSession, keyring: Keyring, org_id: str, secret: dict[str, Any]) -> bytes:
    return (await keyring.cipher(session, org_id)).encrypt(json.dumps(secret).encode())


async def load(session: AsyncSession, keyring: Keyring, binding_id: str, kind: str = "slack") -> Bound | None:
    """The binding (of `kind`), its deployment and organisation; the session is narrowed to that organisation (F3)."""
    found = (
        await session.execute(
            select(ChannelBinding, Deployment, Project.org_id, Project.id)
            .join(Deployment, Deployment.id == ChannelBinding.deployment_id)
            .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
            .join(Project, Project.id == WorkflowRow.project_id)
            .where(ChannelBinding.id == binding_id, ChannelBinding.kind == kind)
        )
    ).first()
    if found is None:
        return None
    row, dep, org_id, project_id = found
    await rls.scope(session, org_id)
    return Bound(row, dep, org_id, project_id, await secret_of(session, keyring, org_id, row))


SLACK = webhook_auth.preset("slack")


def verify(b: Bound | None, body: bytes, headers: dict[str, str], now: float | None = None) -> None:
    """Slack's signature (`X-Slack-Signature: v0=HMAC-SHA256(signing secret, "v0:<timestamp>:<body>")`, the
    timestamp at most five minutes away); raises `webhook_auth.Refused` for anything else, an unknown binding too."""
    if b is None:
        raise webhook_auth.Refused("no such binding")
    secret = str(b.secret.get("signing_secret") or "")
    if not secret:
        raise webhook_auth.Refused("the signing secret is not set yet")
    delivery = webhook_auth.Delivery(body=body, headers=headers)
    webhook_auth.check(SLACK, secret, delivery, now if now is not None else datetime.now(UTC).timestamp())


async def claim(session: AsyncSession, b: Bound, event_id: str) -> bool:
    """Whether this event is new (it is remembered, in the table every replica shares, for a day): Slack (and Teams)
    send an event again when they did not get our 200 in time."""
    handler = f"{b.row.kind}:{b.row.id}"
    cutoff = datetime.now(UTC) - timedelta(seconds=DEDUP_S)
    await session.execute(
        delete(EventDedup).where(
            EventDedup.project_id == b.project_id, EventDedup.handler == handler, EventDedup.created_at < cutoff
        )
    )
    session.add(EventDedup(id=new_id("dd"), project_id=b.project_id, handler=handler, value=event_id, event_id=""))
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return False
    return True


# ------------------------------------------------------------------------------------------------ messages ---
@dataclass
class Incoming:
    """A person's message to the bot: where it was written and what it says."""

    team: str
    channel: str
    user: str
    ts: str
    thread_ts: str  # the thread it belongs to (its own ts when it starts one)
    text: str
    files: bool = False  # it came with files, which are not read

    @property
    def key(self) -> str:
        return f"{self.team}:{self.channel}:{self.thread_ts}"


def incoming(b: Bound, body: dict[str, Any]) -> Incoming | None:
    """The message an event carries, if it is one to answer: a mention of the bot, or a direct message to it. The
    bot's own messages, other bots', edits, deletions and other workspaces' are not. One with files, or sent to the
    channel from a thread too, is a person's message like any other."""
    ev = body.get("event")
    if not isinstance(ev, dict) or body.get("type") != "event_callback":
        return None
    team = str(body.get("team_id") or ev.get("team") or "")
    expected = (b.row.config or {}).get("team_id")
    if expected and team != expected:
        return None
    kind = ev.get("type")
    if kind == "message" and ev.get("channel_type") != "im":
        return None
    if kind not in ("app_mention", "message") or ev.get("bot_id"):
        return None
    if ev.get("subtype") not in (None, "", "file_share", "thread_broadcast"):
        return None
    user = str(ev.get("user") or "")
    if not user or user == b.bot_user:
        return None
    text = plain(str(ev.get("text") or ""), b.bot_user)
    ts, channel = str(ev.get("ts") or ""), str(ev.get("channel") or "")
    files = bool(ev.get("files"))
    if not (text or files) or not ts or not channel:
        return None
    return Incoming(team, channel, user, ts, str(ev.get("thread_ts") or ts), text, files)


def end_user(dep_id: str, team: str, user: str) -> str:
    """The run's end user: one Slack person of one workspace, for this deployment."""
    return f"slack:{dep_id}:{team}:{user}"


async def works_again(s: AsyncSession, binding: ChannelBinding) -> None:
    """A message went out: whatever stopped the connection before is over, and the panel no longer says so."""
    if binding.status == "error":
        binding.status, binding.last_error = "ready", None
        await s.commit()


@dataclass
class Reply:
    """One message to post: where (channel and thread; `ts` replaces that message) and what. Kept encrypted in the
    outbox until it is sent."""

    channel: str
    thread_ts: str | None
    text: str
    blocks: list[dict[str, Any]] | None = None
    ts: str | None = None  # replace this message ("Working on it…", an approval once decided)
    user: str | None = None  # an ephemeral message, seen only by this Slack person

    def dump(self) -> bytes:
        return json.dumps(asdict(self)).encode()

    @classmethod
    def load(cls, raw: bytes) -> Reply:
        return cls(**json.loads(raw))


async def post(api: SlackApi, reply: Reply) -> str | None:
    """Post a reply (replace its message, post it in the thread, or show it to one person); returns its ts."""
    common = {"channel": reply.channel, "text": reply.text, "blocks": reply.blocks}
    if reply.user:
        await api.call("chat.postEphemeral", user=reply.user, thread_ts=reply.thread_ts, **common)
        return None
    if reply.ts:
        try:
            got = await api.call("chat.update", ts=reply.ts, **common)
            return str(got.get("ts") or reply.ts)
        except SlackError as exc:
            if exc.code not in GONE:  # someone deleted "Working on it…": the answer goes in the thread anew
                raise
    got = await api.call("chat.postMessage", thread_ts=reply.thread_ts, unfurl_links="false", **common)
    return str(got.get("ts") or "") or None


def _section(text: str) -> dict[str, Any]:
    return {"type": "section", "text": {"type": "mrkdwn", "text": cut(text, 2900) or " "}}


def _notice(text: str) -> dict[str, Any]:
    return {"type": "context", "elements": [{"type": "mrkdwn", "text": escape(text)}]}


def detail(value: Any, depth: int = 0) -> str:
    """What an approval shows, to be read by a person: text as it is, an object as `**Label:** value` lines, a list
    as `- item` lines; what is nested deeper than that as JSON on its line."""
    if value is None or value == "":
        return ""
    if isinstance(value, str):
        return cut(value, MAX_DETAIL)
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, int | float):
        return str(value)
    if depth > 1 or not isinstance(value, dict | list):
        return cut(json.dumps(value, ensure_ascii=False, default=str), MAX_DETAIL)
    lines = []
    for name, v in value.items() if isinstance(value, dict) else [(None, v) for v in value]:
        text = detail(v, depth + 1) or "-"
        if "\n" in text:
            text = "\n" + "\n".join(f"  {line}" for line in text.splitlines())
        lines.append(f"- {text.strip()}" if name is None else f"**{_label(str(name))}:** {text}")
    return cut("\n".join(lines), MAX_DETAIL)


def _label(name: str) -> str:
    words = name.replace("_", " ").strip()
    return words[:1].upper() + words[1:] or name


def asked(payload: dict[str, Any]) -> str:
    """`detail` of an approval's value, or of the tool calls it asks for."""
    calls = payload.get("action_requests")
    if "value" in payload or not isinstance(calls, list):
        beside = payload.get("about")  # what a person reads to judge it: before it, and short, as the value must show
        read = detail({k: cut(detail(v, 1), MAX_ABOUT) for k, v in beside.items()}) if isinstance(beside, dict) else ""
        return cut("\n\n".join(x for x in (read, detail(payload.get("value"))) if x), MAX_DETAIL)
    shown = [f"**{c.get('name')}**\n{detail(c.get('args') or {})}".strip() for c in calls if isinstance(c, dict)]
    return cut("\n\n".join(shown), MAX_DETAIL)


def mrkdwn(text: str) -> str:
    """Markdown as Slack writes it: escaped first, so nothing in it can mention people or hide an address; bold in
    Slack's way, and a link as its words and its address."""
    out = _MD_LINK.sub(lambda m: f"{m[1]} ({m[2]})" if m[1] != m[2] else m[2], escape(text))
    return re.sub(r"\*\*(?=\S)([^*\n]+?)\*\*", r"*\1*", out)


_MD_LINK = re.compile(r"!?\[([^\[\]]*)\]\(\s*([^()\s]*)\s*\)")


def render(
    res: Any, wf: Workflow | None, interrupts: list[dict[str, Any]], code: str | None, notice: str | None
) -> tuple[str, list[dict[str, Any]]]:
    """A finished run as a Slack message: the answer, the question it asks, or the approval it waits for (with
    Approve and Deny buttons); `notice` (the AI notice) under it on a thread's first reply."""
    blocks: list[dict[str, Any]] = []
    approvals = [i for i in interrupts if i.get("kind") in ("approval", "tool_approval")]
    questions = [i for i in interrupts if (i.get("kind") or "input") == "input"]
    if res.status == "error":
        text = GUARD_BLOCKED if code == "guard_blocked" else SORRY
        blocks.append(_section(text))
    elif res.status == "cancelled":
        text = STOPPED
        blocks.append(_section(text))
    elif approvals:
        text = "This needs an approval before it goes on."
        for i in approvals[:5]:
            payload: dict[str, Any] = i["payload"] if isinstance(i.get("payload"), dict) else {}
            shown = asked(payload)
            body = f"*{escape(question_of(i))}*" + (f"\n{mrkdwn(shown)}" if shown else "")
            blocks.append(_section(body))
            blocks.append({
                "type": "actions", "block_id": f"decide:{i.get('id')}",
                "elements": [
                    {"type": "button", "action_id": "approve", "value": str(i.get("id")), "style": "primary",
                     "text": {"type": "plain_text", "text": "Approve"}},
                    {"type": "button", "action_id": "deny", "value": str(i.get("id")), "style": "danger",
                     "text": {"type": "plain_text", "text": "Deny"}},
                ],
            })  # fmt: skip
    elif questions:
        text = question_of(questions[0])
        blocks.append(_section(f"{escape(text)}\n_{ASKS}_"))
    elif interrupts:  # a Wait step
        text = TIMER
        blocks.append(_section(text))
    else:
        answer = answer_text(res.output, input_shape(wf, None)) if wf is not None and res.output else ""
        text = escape(cut(answer or "Done."))
        blocks.append(_section(text))
    if notice:
        blocks.append(_notice(notice))
    return cut(text), blocks


# ---------------------------------------------------------------------------------------------- the outbox ---
@dataclass
class Route:
    """Where a run's reply goes in Slack."""

    binding_id: str
    channel: str
    thread_ts: str
    progress: str | None = None  # the "Working on it…" message the answer replaces
    notice: bool = False  # the thread's first reply: says it is an AI


def labels(binding_id: str, msg_channel: str, thread_ts: str, progress: str | None, notice: bool) -> dict[str, str]:
    """The run labels that say where its reply goes (the Runs page shows the run came from Slack)."""
    out = {"channel": "slack", "slack_binding": binding_id, "slack_channel": msg_channel, "slack_thread": thread_ts}
    if progress:
        out["slack_progress"] = progress
    if notice:
        out["slack_notice"] = "1"
    return out


class SlackReplies(OutboxJob):
    """Renders a run's reply when it ends on this server and posts due replies, on every server: to Slack, and to
    Teams (HELP-5b, services/teams.py) for a Teams binding."""

    kind = "channel_replies"
    max_attempts = 6
    keep_days = 7

    def __init__(self, db: Any, keyring: Keyring):
        super().__init__(db, ChannelReply)
        self.keyring = keyring

    async def route(self, s: AsyncSession, h: Any) -> Route | None:
        got = getattr(h, "labels", None) or {}
        if got.get("channel") == "slack" and got.get("slack_binding"):
            return Route(
                got["slack_binding"], got.get("slack_channel", ""), got.get("slack_thread", ""),
                got.get("slack_progress"), got.get("slack_notice") == "1",
            )  # fmt: skip
        if got.get("channel") == "teams" and got.get("teams_binding"):
            conversation = got.get("teams_conversation", "")
            return Route(got["teams_binding"], conversation, conversation, got.get("teams_progress"),
                         got.get("teams_notice") == "1")  # fmt: skip
        if not getattr(h, "deployment_id", None):
            return None
        # a run of a Slack conversation started elsewhere (approved in the Inbox, a Wait step that came due)
        ct = await s.scalar(select(ChannelThread).where(ChannelThread.thread_id == h.thread_id).limit(1))
        return Route(ct.binding_id, ct.channel, ct.thread_ts) if ct is not None else None

    async def on_run_finished(self, h: Any, status: str, error: str | None, interrupts: list[dict[str, Any]]) -> None:
        if getattr(h, "origin", None) in ("test", "eval"):
            return
        res = from_handle(h)
        if res.status == "running":  # stopped by a restart: the run goes on elsewhere and replies from there
            return
        code = next((ev.get("code") for ev in reversed(h.events) if ev.get("type") == "RUN_ERROR"), None)
        async with self.db.sessionmaker() as s:
            where = await self.route(s, h)
            if where is None:
                return
            found = (
                await s.execute(
                    select(ChannelBinding, Deployment, Project.org_id)
                    .join(Deployment, Deployment.id == ChannelBinding.deployment_id)
                    .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
                    .join(Project, Project.id == WorkflowRow.project_id)
                    .where(ChannelBinding.id == where.binding_id)
                )
            ).first()
            if found is None:
                return
            binding, dep, org_id = found
            ver = await s.get(WorkflowVersion, h.version_id) if h.version_id else None
            wf = Workflow.model_validate(ver.ir) if ver is not None else None
            notice = default_ai_notice(dep) if where.notice else None
            if binding.kind == "teams":
                from agentcanvas.services import teams

                said, card = teams.render(res, wf, res.interrupts or interrupts, code, notice)
                message: bytes = teams.Reply(where.channel, said, card, replace=where.progress).dump()
            else:
                text, blocks = render(res, wf, res.interrupts or interrupts, code, notice)
                message = Reply(where.channel, where.thread_ts, text, blocks, ts=where.progress).dump()
            s.add(ChannelReply(
                id=new_id("chr"), org_id=org_id, binding_id=binding.id, run_id=h.run_id,
                message=await seal(s, self.keyring, org_id, json.loads(message)),
            ))  # fmt: skip
            await s.commit()
        self.wake()

    async def queue(self, s: AsyncSession, b: Bound, reply: Any) -> None:
        """Post `reply` (a Slack or a Teams one, as the binding is) from the outbox (a message to say when posting it
        now failed)."""
        s.add(ChannelReply(id=new_id("chr"), org_id=b.org_id, binding_id=b.row.id,
                           message=await seal(s, self.keyring, b.org_id, json.loads(reply.dump()))))  # fmt: skip
        await s.commit()
        self.wake()

    async def send(self, key: str, attempt: int) -> Outcome:
        async with self.db.sessionmaker() as s:
            row = await s.get(ChannelReply, key)
            binding = await s.get(ChannelBinding, row.binding_id) if row is not None else None
            if row is None or binding is None:
                return Outcome(error="the connection was removed", final=True)
            if not binding.enabled:
                return Outcome(error="the connection is switched off", final=True)
            cipher = await self.keyring.cipher(s, row.org_id)
            raw = cipher.decrypt(row.message)
            secret = await secret_of(s, self.keyring, row.org_id, binding)
        out = await (self._send_teams if binding.kind == "teams" else self._send_slack)(binding, secret, raw)
        if out.error is None and binding.status == "error":
            async with self.db.sessionmaker() as s:
                if (now := await s.get(ChannelBinding, binding.id)) is not None:
                    await works_again(s, now)
        return out

    async def _send_slack(self, binding: ChannelBinding, secret: dict[str, Any], raw: bytes) -> Outcome:
        token = str(secret.get("bot_token") or "")
        if not token:
            return Outcome(error="the Slack connection has no bot token", final=True)
        try:
            await post(SlackApi(token), Reply.load(raw))
        except SlackError as exc:
            return Outcome(error=exc.plain, final=exc.code in FINAL)
        return Outcome()

    async def _send_teams(self, binding: ChannelBinding, secret: dict[str, Any], raw: bytes) -> Outcome:
        from agentcanvas.services import teams

        cfg = binding.config or {}
        if not secret.get("app_password"):
            return Outcome(error="the Teams connection has no client secret", final=True)
        api = teams.TeamsApi(str(cfg.get("app_id") or ""), str(cfg.get("tenant_id") or ""),
                             str(secret["app_password"]), cfg.get("service_url"))  # fmt: skip
        try:
            await teams.post(api, teams.Reply.load(raw))
        except teams.TeamsError as exc:
            return Outcome(status=exc.status, error=exc.plain, final=exc.code in teams.FINAL)
        return Outcome()
