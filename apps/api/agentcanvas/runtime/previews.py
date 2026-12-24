"""Which conversations only show what they would do, and that it stays so.

A saved test, an experiment, the Copilot's test runs, a dry run and a rollout's shadow run never act: a step that sends
says what it would send. When such a run pauses, what answers it (a person in the Inbox, a Wait step's time, a hand-over
to another server) starts another run of the conversation, which knows nothing of how the first one was started. So the
conversation keeps it (`thread.preview`), and a run that continues it takes it over. A run given a new input is a new
request: it does what its own caller asked for, and the conversation follows it.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Run, Thread

DRY = "dry_run"
ORIGINS = ("test", "shadow")  # the runner origins whose runs never act


def kept(origin: str, dry_run: bool) -> str | None:
    """What a conversation keeps of the run that begins it."""
    return "+".join([*([origin] if origin in ORIGINS else []), *([DRY] if dry_run else [])]) or None


async def continued(s: AsyncSession, thread: Thread, origin: str, dry_run: bool) -> tuple[str, bool]:
    """The origin and the dry run of a run that continues `thread`: the conversation's own when it only shows."""
    words = (thread.preview or "").split("+")
    if not thread.preview:  # begun before it was kept: the run it continues tells (a dry run of then is not known)
        last = select(Run.origin).where(Run.thread_id == thread.id).order_by(Run.started_at.desc(), Run.id.desc())
        words = [await s.scalar(last.limit(1)) or ""]
    return next((w for w in words if w in ORIGINS), origin), dry_run or DRY in words
