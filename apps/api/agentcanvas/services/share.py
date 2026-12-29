"""Share links and chat widgets (S23): a published deployment as a chat page anyone with the link can use.

A share link carries an unguessable token (`sh_…`); the token is the only thing a visitor needs, so it is a
capability like an unlisted document link. Builders switch it off or regenerate it to revoke it; regenerating also
ends every conversation started on the old link. The token is kept as `security/token_hash.py` says: its SHA-256
finds the link, and it is encrypted with the organisation's data key so builders can copy it again.

Visitors are anonymous. Each browser keeps a random visitor secret; the conversations it starts are recorded with
the secret's hash, so a visitor continues only their own conversations, and only through the link they used.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.db import rls
from agentcanvas.db.models import Deployment, DeploymentShare, ShareThread, WorkflowVersion
from agentcanvas.db.repositories import ScopeRepo
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ir.contract import contract
from agentcanvas.ir.files import accepts, is_file_schema
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.security import token_hash
from agentcanvas.services import offboarding

if TYPE_CHECKING:
    from agentcanvas.security.kms import Keyring

log = get_logger(__name__)

TOKEN_PREFIX = "sh_"
TEXT_FIELDS = ("message", "question", "query", "input", "text", "request", "prompt", "ticket")
STRONG_ANSWER_FIELDS = ("answer", "reply", "response")
ANSWER_FIELDS = ("output", "result", "summary", "text", "message")
MAX_SUGGESTIONS = 6
MAX_TRANSCRIPT = 200  # messages kept per saved conversation; older ones drop off
# the chat page and widget always show an AI notice (AI Act Art. 50(1)): a link may reword it, never remove it
DEFAULT_AI_NOTICE = "You are chatting with an AI assistant. Answers can be wrong."
# the default for a deployment whose AI-system record says its end users are only the organisation's own staff
INTERNAL_AI_NOTICE = "You are using an AI assistant. Answers can be wrong: check them before you rely on them."
MAX_AI_NOTICE = 200


def new_token() -> str:
    return token_hash.new_token(TOKEN_PREFIX, 24)


async def find(session: AsyncSession, token: str) -> DeploymentShare | None:
    """The share a link's token opens (by the token's SHA-256), or None."""
    if not token:
        return None
    share = await session.scalar(
        select(DeploymentShare).where(DeploymentShare.token_hash == token_hash.hash_token(token))
    )
    return share if share is not None and token_hash.matches(share.token_hash, token) else None


async def migrate_tokens(session: AsyncSession, keyring: Keyring) -> int:
    """Every link still kept in clear (from before SEC-10) moves to its hashed and encrypted form; returns how many.
    `python -m agentcanvas.security.kms rewrap` runs it; a builder opening a link's settings does it for that one."""
    moved = 0
    for share in (
        await session.scalars(select(DeploymentShare).where(DeploymentShare.legacy_token.is_not(None)))
    ).all():
        await ShareService(session, keyring).reveal(share, commit=False)
        moved += 1
    await session.commit()
    return moved


def visitor_hash(visitor: str) -> str:
    return hashlib.sha256(visitor.encode()).hexdigest()


class InputShape(BaseModel):
    field: str | None = Field(default=None, description="the input field the visitor's message goes to")
    chat: bool = Field(default=False, description="true: the field is a message list; each message is appended to it")


MAX_FRAME_ORIGINS = 20
_ORIGIN = re.compile(r"^https?://(\*\.)?[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:\d{1,5})?$")


def clean_origin(value: str) -> str:
    """One site allowed to frame the chat page: `https://example.com`, `https://*.example.com` or
    `http://localhost:3000` (no path; `*` only as the whole first label). Lower-cased, trailing slash dropped."""
    origin = value.strip().rstrip("/").lower()
    if not _ORIGIN.match(origin) or len(origin) > 200:
        raise ValueError(f"'{value}' is not a site origin like https://example.com or https://*.example.com")
    return origin


def default_ai_notice(dep: Deployment | None, locale: str = "en") -> str:
    """The notice wording when nobody reworded it: the internal one when the deployment's AI-system record says its
    end users are only the organisation's own staff, else the public one (in `locale`, HELP-12)."""
    if dep is not None and (dep.system_record or {}).get("end_user_facing") is False:
        return i18n.t("share.aiNoticeInternal", locale)
    return i18n.t("share.aiNotice", locale)


def ai_notice(share: DeploymentShare | None, dep: Deployment | None = None, locale: str = "en") -> str:
    """What the link's chat page says to tell visitors they are chatting with an AI: the builder's own wording, else
    the default in the page's language."""
    return (share.ai_notice if share is not None else "") or default_ai_notice(dep, locale)


def frame_ancestors(share: DeploymentShare | None) -> str:
    """The CSP `frame-ancestors` value for a link's chat page: its allowed sites, `*` when none are set (the
    default), and only the app itself for a link that is unknown or off."""
    if share is None or not share.enabled:
        return "'self'"
    origins = [o for o in (share.frame_origins or []) if isinstance(o, str)]
    return " ".join(["'self'", *origins]) if origins else "*"


class ShareSettingsIn(BaseModel):
    enabled: bool | None = None
    title: str | None = Field(None, max_length=120)
    greeting: str | None = Field(None, max_length=2000)
    suggestions: list[str] | None = Field(None, max_length=MAX_SUGGESTIONS)
    input_field: str | None = Field(None, max_length=63, description="'' picks one from the workflow's inputs")
    frame_origins: list[str] | None = Field(
        None, description="sites allowed to show the chat page in a frame (the chat widget); empty: any site"
    )  # fmt: skip
    ai_notice: str | None = Field(
        None, max_length=MAX_AI_NOTICE,
        description="tells visitors they are chatting with an AI (always shown; may be reworded, not removed)",
    )  # fmt: skip
    voice: bool | None = Field(
        None, description="the chat page offers a microphone button and reading answers aloud, where the browser can"
    )

    @field_validator("ai_notice")
    @classmethod
    def _notice(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("the AI notice cannot be empty: visitors must be told they are chatting with an AI")
        return v.strip() if v is not None else None

    @field_validator("frame_origins")
    @classmethod
    def _origins(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        origins = list(dict.fromkeys(clean_origin(o) for o in v if o.strip()))
        if len(origins) > MAX_FRAME_ORIGINS:
            raise ValueError(f"at most {MAX_FRAME_ORIGINS} sites")
        return origins


def _messages_field(wf: Workflow) -> str | None:
    names = set(contract(wf).input)
    for c in wf.state.channels:
        if c.name in names and (
            c.reducer == "add_messages" or (c.name == "messages" and c.type.get("type") == "array")
        ):
            return c.name
    return None


def input_shape(wf: Workflow, chosen: str | None) -> InputShape:
    """Where a visitor's message goes: the chosen field, else a text input named like a question, else a message
    list, else the workflow's only text input."""
    c = contract(wf)
    messages = _messages_field(wf)
    if chosen and chosen in c.input:
        return InputShape(field=chosen, chat=chosen == messages)
    strings = [k for k, v in c.input.items() if v.get("type") in (None, "string")]
    if named := next((k for k in TEXT_FIELDS if k in strings), None):
        return InputShape(field=named)
    if messages is not None:
        return InputShape(field=messages, chat=True)
    only_in = [k for k in strings if k not in c.output]  # fields that are both in and out are rarely the question
    return InputShape(field=next((group[0] for group in (only_in, strings) if group), None))


def text_inputs(wf: Workflow) -> list[str]:
    """The inputs a visitor's message could go to: the text inputs and the message list, in the contract's order."""
    messages = _messages_field(wf)
    return [k for k, v in contract(wf).input.items() if k == messages or v.get("type") in (None, "string")]


class AttachShape(BaseModel):
    field: str = Field(description="the file input a visitor's attachments go to")
    accept: str | None = Field(default=None, description="the media types it takes, e.g. image/*")
    multiple: bool = Field(default=False, description="true: the field is a list of files")


def attach_shape(wf: Workflow) -> AttachShape | None:
    """The first file input of the workflow (G-5): where a visitor's attached files go."""
    inputs = contract(wf).input
    name = next((k for k, v in inputs.items() if is_file_schema(v)), None)
    if name is None:
        return None
    schema = inputs[name]
    return AttachShape(field=name, accept=accepts(schema), multiple=schema.get("type") == "array")


def run_input(shape: InputShape, text: str) -> dict[str, Any]:
    if shape.field is None:
        raise InvalidInput("this workflow has no text input a chat message could go to")
    if shape.chat:
        return {shape.field: [{"role": "user", "content": text}]}
    return {shape.field: text}


def _content(message: Any) -> str | None:
    if isinstance(message, str):
        return message
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    if isinstance(content, list):  # content blocks: keep the text ones
        parts = [p.get("text", "") if isinstance(p, dict) else str(p) for p in content]
        content = "".join(parts)
    return content if isinstance(content, str) else None


def _last_ai(messages: Any) -> str | None:
    for m in reversed(messages if isinstance(messages, list) else []):
        role = (m.get("role") or m.get("type")) if isinstance(m, dict) else None
        if role in ("assistant", "ai", "AIMessage", "AIMessageChunk") and (text := _content(m)):
            return text
    return None


_CITES = re.compile(r"\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]")
_MARKUP = re.compile(
    r"[\[\]<>`*|\\\s]+"
)  # a title is text of a document: it brings no markup, no mention, no line of its own


def cited(text: str, output: dict[str, Any]) -> str:
    """`text` with the documents it cites under it: `[1]` said nothing to a reader who cannot see the workflow. The
    list is the one a Search knowledge step saves ("Save the sources in"); only the numbers the text cites are named,
    by title and page: a file's path or address stays inside."""
    numbers = {int(n) for m in _CITES.finditer(text) for n in m.group(1).split(",")}
    lines: dict[int, str] = {}
    for v in output.values() if numbers else ():
        if not isinstance(v, list):
            continue
        for s in v:
            # passages have a cite too, and their text: they are what the model read, not the list to show
            if isinstance(s, dict) and s.get("cite") in numbers and "text" not in s and s.get("title"):
                title = _MARKUP.sub(" ", str(s["title"])).strip()[:120]
                lines.setdefault(s["cite"], title + (f", p. {s['page']}" if s.get("page") else ""))
    if not lines or all(title in text for title in lines.values()):  # it names them itself
        return text
    return text.rstrip() + "\n\n" + "\n".join(f"- [{n}] {lines[n]}" for n in sorted(lines))


def answer_text(output: dict[str, Any] | None, shape: InputShape) -> str:
    """The visitor-facing answer in a run's output: the last assistant message of a chat workflow, else the most
    answer-like text field or assistant message (each with the documents it cites), else the output as JSON."""
    out = dict(output or {})
    text = _answer(out, shape)
    if text is not None:
        return cited(text, out)
    return json.dumps(out, indent=2, default=str, ensure_ascii=False) if out else ""


def _answer(out: dict[str, Any], shape: InputShape) -> str | None:
    """The answer among the fields of an output, None when no field reads as one. Takes the question out of `out`."""
    if shape.chat and shape.field:
        return _last_ai(out.get(shape.field)) or ""
    if shape.field:
        out.pop(shape.field, None)  # the question echoed back is not the answer
    strings = {k: v for k, v in out.items() if isinstance(v, str) and v}
    for k in STRONG_ANSWER_FIELDS:
        if k in strings:
            return strings[k]
    for v in out.values():
        if isinstance(v, list) and (text := _last_ai(v)):
            return text
    for k in ANSWER_FIELDS:
        if k in strings:
            return strings[k]
    return next(iter(strings.values())) if len(strings) == 1 else None


def question_of(interrupt: dict[str, Any]) -> str:
    """A pause as a prompt a visitor can answer: the question it asks, or what it waits for."""
    payload = interrupt.get("payload")
    if isinstance(payload, dict):
        for k in ("question", "message", "title", "prompt", "description"):
            if isinstance(payload.get(k), str) and payload[k]:
                return payload[k]
    elif isinstance(payload, str) and payload:
        return payload
    return {
        "approval": "Do you approve?",
        "tool_approval": "May the assistant go ahead with this action?",
    }.get(interrupt.get("kind") or "", "Please answer to continue.")


class ShareService:
    """`keyring`: needed to make a link and to show it again (its token is encrypted with the organisation's key)."""

    def __init__(self, session: AsyncSession, keyring: Keyring | None = None):
        self.s, self.keys = session, keyring

    async def _cipher(self, dep_id: str) -> Any:
        if self.keys is None:
            raise RuntimeError("making or showing a share link needs the keyring")
        org_id = await ScopeRepo(self.s).org_of("deployment", dep_id)
        return await self.keys.cipher(self.s, org_id or "")

    async def _mint(self, share: DeploymentShare) -> None:
        """A new token for the link: only its hash and its encrypted form are kept."""
        token = new_token()
        share.token_hash = token_hash.hash_token(token)
        share.token_enc = (await self._cipher(share.deployment_id)).encrypt(token.encode())
        share.legacy_token = None

    async def reveal(self, share: DeploymentShare | None, commit: bool = True) -> str | None:
        """The link's token, for the builders who hand it out (None: no link). A token kept in clear from before
        SEC-10 is moved to its hashed and encrypted form on the way."""
        if share is None:
            return None
        if share.token_enc is not None:
            from cryptography.fernet import InvalidToken

            try:
                return (await self._cipher(share.deployment_id)).decrypt(share.token_enc).decode()
            except InvalidToken:  # encrypted with another key: the link still works, but cannot be shown again
                log.warning("share.token_undecryptable", deployment_id=share.deployment_id)
                return None
        if share.legacy_token:
            token = share.legacy_token
            share.token_hash = share.token_hash or token_hash.hash_token(token)
            share.token_enc = (await self._cipher(share.deployment_id)).encrypt(token.encode())
            share.legacy_token = None
            if commit:
                await self.s.commit()
                await self.s.refresh(share)
            return token
        return None

    async def get(self, dep_id: str) -> DeploymentShare | None:
        return await self.s.get(DeploymentShare, dep_id)

    async def ensure(self, dep_id: str) -> DeploymentShare:
        """The deployment's share settings, created (switched off) on first use. Two first requests at once both
        try to create them: the loser of the race reads the winner's row."""
        share = await self.get(dep_id)
        if share is None:
            share = DeploymentShare(deployment_id=dep_id, enabled=False, title="", greeting="", suggestions=[])
            await self._mint(share)
            try:
                async with self.s.begin_nested():
                    self.s.add(share)
            except IntegrityError:
                share = await self.s.get(DeploymentShare, dep_id, populate_existing=True)
                if share is None:  # pragma: no cover - the row that clashed was deleted at once
                    raise
        return share

    async def update(
        self, dep_id: str, body: ShareSettingsIn, user_id: str, default_notice: str = DEFAULT_AI_NOTICE
    ) -> DeploymentShare:
        """`default_notice`: the deployment's default wording; saving it keeps the notice following the default."""
        share = await self.ensure(dep_id)
        if share.token_hash is None:  # unpublished since: a new link
            await self._mint(share)
        if body.enabled is not None:
            share.enabled = body.enabled
        if body.title is not None:
            share.title = body.title.strip()
        if body.greeting is not None:
            share.greeting = body.greeting.strip()
        if body.suggestions is not None:
            share.suggestions = [s.strip()[:200] for s in body.suggestions if s.strip()][:MAX_SUGGESTIONS]
        if body.input_field is not None:
            share.input_field = body.input_field or None
        if body.frame_origins is not None:
            share.frame_origins = body.frame_origins
        if body.ai_notice is not None:
            share.ai_notice = "" if body.ai_notice == default_notice else body.ai_notice
        if body.voice is not None:
            share.voice = body.voice
        share.updated_by = user_id
        await self.s.commit()
        await self.s.refresh(share)
        return share

    async def regenerate(self, dep_id: str, user_id: str) -> DeploymentShare:
        """A new link; the old one and every conversation started on it stop working at once."""
        share = await self.ensure(dep_id)
        await self._mint(share)
        share.updated_by = user_id
        await self.s.execute(delete(ShareThread).where(ShareThread.deployment_id == dep_id))
        await self.s.commit()
        await self.s.refresh(share)
        return share

    async def open(self, token: str) -> tuple[DeploymentShare, Deployment, Workflow]:
        """The share, its deployment and pinned workflow for a link; 404 when the link is unknown, switched off or
        its deployment unpublished (all look the same to a visitor)."""
        share = await find(self.s, token)
        dep = await self.s.get(Deployment, share.deployment_id) if share is not None else None
        if share is None or dep is None or not share.enabled or not dep.active:
            raise NotFound("this link does not work any more; ask its owner for a new one")
        org_id = await ScopeRepo(self.s).org_of("deployment", dep.id)
        if await offboarding.closed(self.s, org_id or ""):
            raise NotFound("this link does not work any more; ask its owner for a new one")  # E-7: being deleted
        if org_id:  # the link is checked: from here the database shows this organisation's rows only (F3)
            await rls.scope(self.s, org_id)
        version = await self.s.get(WorkflowVersion, dep.version_id)
        if version is None:
            raise NotFound("this link does not work any more; ask its owner for a new one")
        return share, dep, Workflow.model_validate(version.ir)

    async def check_thread(self, dep_id: str, thread_id: str, visitor: str) -> None:
        """The conversation was started on this link by this visitor (404 otherwise, so ids cannot be probed)."""
        row = await self.s.get(ShareThread, thread_id)
        if (
            row is None
            or row.deployment_id != dep_id
            or not hmac.compare_digest(row.visitor_hash, visitor_hash(visitor))
        ):
            raise NotFound(f"conversation '{thread_id}' not found")

    async def claim_thread(self, dep_id: str, thread_id: str, visitor: str) -> None:
        self.s.add(ShareThread(thread_id=thread_id, deployment_id=dep_id, visitor_hash=visitor_hash(visitor)))
        await self.s.commit()

    async def record(self, thread_id: str, *entries: dict[str, Any]) -> None:
        """Add what the visitor sent or was told to the conversation they will see again after a reload."""
        row = await self.s.get(ShareThread, thread_id, populate_existing=True)
        if row is None:  # the link was regenerated, or the conversation expired, while the run went on
            return
        row.transcript = [*(row.transcript or []), *entries][-MAX_TRANSCRIPT:]
        await self.s.commit()

    async def latest(self, dep_id: str, visitor: str) -> ShareThread | None:
        """The visitor's newest conversation on this link that they have not closed."""
        return await self.s.scalar(
            select(ShareThread)
            .where(
                ShareThread.deployment_id == dep_id,
                ShareThread.visitor_hash == visitor_hash(visitor),
                ShareThread.closed.is_(False),
            )
            .order_by(ShareThread.created_at.desc(), ShareThread.thread_id.desc())
            .limit(1)
        )

    async def close_conversations(self, dep_id: str, visitor: str) -> None:
        """ "New conversation": the visitor's conversations stay (the builders see their runs) but are not shown to
        them again."""
        await self.s.execute(
            update(ShareThread)
            .where(ShareThread.deployment_id == dep_id, ShareThread.visitor_hash == visitor_hash(visitor))
            .values(closed=True)
        )
        await self.s.commit()
