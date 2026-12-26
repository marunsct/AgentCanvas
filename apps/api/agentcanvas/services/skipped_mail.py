"""The e-mails a trigger got and did not run, and why: the last few, for whoever asks where a mail went.

Each holds the sender and the subject, so it can be told apart; they are personal data, so they are encrypted with the
organisation's data key (as a trigger's sample is), shown to who may change the workflow, and dropped after a week
(services/retention.py). Kept in the trigger's `state`; a list that cannot be saved never stops the mail.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from cryptography.fernet import InvalidToken
from sqlalchemy import select

from agentcanvas.db.models import Trigger

log = structlog.get_logger()

KEPT = 10  # e-mails a trigger remembers
TTL = timedelta(days=7)
AUTOMATIC, SENDER, TOO_LARGE, HELD, REFUSED = "automatic", "sender", "too_large", "held", "refused"


async def note(svc: Any, trig: Trigger, mail: Any, why: str, detail: str, now: datetime) -> None:
    """Remember an e-mail that did not run. `svc`: a `TriggerService`; `mail`: None when it was too large to read."""
    trigger_id = trig.id
    try:
        row = await svc.s.get(Trigger, trigger_id, populate_existing=True, with_for_update=True)
        if row is None:
            return
        fernet = await svc._org_fernet(row.workflow_id)
        new = {"at": now.isoformat(), "why": why, "detail": detail[:300],
               "sender": mail.sender[:200] if mail else "", "subject": mail.subject[:200] if mail else ""}  # fmt: skip
        kept = [new, *_read(fernet, row, now)][:KEPT]
        enc = fernet.encrypt(json.dumps(kept).encode()).decode()
        row.state = {**(row.state or {}), "skipped_enc": enc, "skipped_at": now.isoformat()}
        await svc.s.commit()
    except Exception:
        await svc.s.rollback()
        log.warning("mail.skip_not_saved", trigger=trigger_id, exc_info=True)


async def listed(svc: Any, trig: Trigger, now: datetime | None = None) -> list[dict[str, Any]]:
    """The e-mails kept for a trigger, newest first."""
    if not (trig.state or {}).get("skipped_enc"):
        return []
    return _read(await svc._org_fernet(trig.workflow_id), trig, now or datetime.now(UTC))


def _read(fernet: Any, trig: Trigger, now: datetime) -> list[dict[str, Any]]:
    enc = (trig.state or {}).get("skipped_enc")
    if not enc:
        return []
    try:
        kept = json.loads(fernet.decrypt(enc.encode()))
    except (InvalidToken, ValueError):  # another key: nothing to show, and the next one starts the list again
        return []
    return [k for k in kept if datetime.fromisoformat(k["at"]) > now - TTL]


async def expire(session: Any, now: datetime) -> int:
    """Drop the lists nothing was added to for a week; returns how many."""
    n = 0
    for row in (await session.scalars(select(Trigger).where(Trigger.kind == "email"))).all():
        at = (row.state or {}).get("skipped_at")
        if at and datetime.fromisoformat(at) <= now - TTL:
            row.state = {k: v for k, v in row.state.items() if k not in ("skipped_enc", "skipped_at")} or None
            n += 1
    await session.commit()
    return n
