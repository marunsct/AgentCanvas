"""What the visitor of a public form may learn about what they sent (LAST-H): whether it still waits, is done, was not
accepted or stopped, and once done the output fields the form's builder ticked for them.

The link is a token of its own, given once to whoever sent the form. It names the form and the conversation, sealed
with AES-256-GCM under a key derived from the server's secret for this use only: it can be neither guessed, changed nor
read, nothing of it is stored, and it stops working after `DAYS`, with the form, when the form's status page is
switched off, or when the conversation is deleted (retention).

What it never says: which workflow, step, person or model was involved, a failure's reason, and any output the builder
did not tick. A refused request shows no output at all: what an approver has just refused may still be in it.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import InterruptTask, Run, Thread, Trigger
from agentcanvas.errors import NotFound
from agentcanvas.ir.contract import output_names
from agentcanvas.ir.files import file_refs
from agentcanvas.ir.models import Workflow
from agentcanvas.services import run_summaries
from agentcanvas.services.apps import result_of
from agentcanvas.services.secrets import hide_secrets, to_hide
from agentcanvas.services.triggers import FormConfig

DAYS = 30
PREFIX = "fs_"
MAX_LEN = 1024
GONE = "this link does not open any more: it has expired, or the form is closed"
_AAD = b"agentcanvas form status v1"

State = Literal["waiting", "done", "declined", "stopped"]


class StatusAnswer(BaseModel):
    label: str
    kind: Literal["text", "markdown", "table", "json"]
    value: Any = None


class FormStatus(BaseModel):
    title: str = Field(description="the form's title")
    state: State = Field(description="waiting; done; declined: a person did not accept it; stopped: it did not finish")
    sent_at: datetime
    answer: list[StatusAnswer] = Field(description="what the form's builder shows once it is done")
    until: datetime = Field(description="when this link stops working")
    locale: str = "en"


@dataclass(frozen=True)
class Link:
    trigger_id: str
    thread_id: str
    expires: int  # unix time


def _box(secret: str) -> AESGCM:
    return AESGCM(hashlib.sha256(b"agentcanvas form status link\x00" + secret.encode()).digest())


def issue(secret: str, trigger_id: str, thread_id: str, until: datetime) -> str:
    nonce = os.urandom(12)
    body = json.dumps([trigger_id, thread_id, int(until.timestamp())]).encode()
    return PREFIX + base64.urlsafe_b64encode(nonce + _box(secret).encrypt(nonce, body, _AAD)).rstrip(b"=").decode()


def read(secret: str, token: str, now: float | None = None) -> Link | None:
    """The link a token is; None when this server did not make it, or it has expired."""
    if not token.startswith(PREFIX) or len(token) > MAX_LEN or not token.isascii():
        return None
    text = token[len(PREFIX) :]
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
        trigger_id, thread_id, expires = json.loads(_box(secret).decrypt(raw[:12], raw[12:], _AAD))
    except (InvalidTag, binascii.Error, ValueError):
        return None
    return Link(trigger_id, thread_id, expires) if expires > (time.time() if now is None else now) else None


async def _state(s: AsyncSession, run: Run) -> State:
    if run.status in ("running", "interrupted"):  # a pause, or a restart another server continues
        return "waiting"
    if run.status != "success":
        return "stopped"
    last = await s.scalar(
        select(InterruptTask)
        .where(InterruptTask.thread_id == run.thread_id, InterruptTask.kind == "approval",
               InterruptTask.status == "decided")
        .order_by(InterruptTask.decided_at.desc(), InterruptTask.id.desc()).limit(1)
    )  # fmt: skip
    return "declined" if last is not None and run_summaries.outcome(last) == "rejected" else "done"


def _answer(wf: Workflow, chosen: list[str], output: dict[str, Any]) -> list[StatusAnswer]:
    """The ticked fields that are (still) outputs of the version that ran and hold something, a file by its name."""
    known = set(output_names(wf)) - set(wf.settings.trace_redact)
    layout = [{"field": f, "label": f.replace("_", " ").capitalize()} for f in chosen if f in known]
    if not layout:  # nothing ticked: `result_of` would show every output
        return []
    out = []
    for item in result_of(wf, layout, output):
        if item.value in (None, "", [], {}):
            continue
        if item.kind == "file":
            names = ", ".join(str(r.get("name") or "") for r in file_refs(item.value))
            out.append(StatusAnswer(label=item.label, kind="text", value=names))
        else:
            out.append(StatusAnswer(label=item.label, kind=item.kind, value=item.value))
    return out


async def status(s: AsyncSession, runner: Any, trig: Trigger, link: Link, locale: str) -> FormStatus:
    cfg = FormConfig.model_validate({k: v for k, v in trig.config.items() if k in FormConfig.model_fields})
    thread = await s.get(Thread, link.thread_id)
    run = await s.scalar(select(Run).where(Run.thread_id == link.thread_id).order_by(Run.id.desc()).limit(1))
    if trig.kind != "form" or not trig.enabled or not cfg.status_page or thread is None or run is None:
        raise NotFound(GONE)
    if thread.workflow_id != trig.workflow_id:
        raise NotFound(GONE)
    wf = await run_summaries.workflow_of(s, run, thread)
    state = await _state(s, run)
    output = await run_summaries.output_of(s, runner, wf, run) if state == "done" and cfg.status_fields else None
    answer = _answer(wf, cfg.status_fields, output) if isinstance(output, dict) else []
    out = FormStatus(
        title=cfg.title or wf.name, state=state, sent_at=thread.created_at, answer=answer,
        until=datetime.fromtimestamp(link.expires, UTC), locale=locale,
    )  # fmt: skip
    if not answer:
        return out
    try:
        secrets = to_hide(runner.resources(thread.id, wf))
    except Exception:  # noqa: BLE001 - no resolver: nothing more to mask
        secrets = {}
    return FormStatus.model_validate(hide_secrets(out.model_dump(mode="json"), secrets))
