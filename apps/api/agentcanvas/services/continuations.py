"""A run that paused goes on as another run: what the runs of one request share.

Answering a pause (in the Inbox, by a link, in a chat, through the API, or a Wait step's time) starts a new run of the
conversation, and so does a server that goes on with a run another server's restart stopped. The new run's labels keep
who asked (`approvers.STARTED_BY`) and which run the request began with (`FIRST_RUN`), so whoever holds the first run's
id can be told what became of it: in its result (`latest`), and by the callback it asked for (`callback_of`).
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any, NamedTuple

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import InterruptTask, Run, RunCallback
from agentcanvas.services.approvers import STARTED_BY, STARTED_BY_CHAT

FIRST_RUN = "agentcanvas_first_run"


class Later(NamedTuple):
    run_id: str
    status: str


def first_of(run_id: str, labels: dict[str, Any] | None, queue_key: str | None) -> str:
    """The run a run's request began with, whose id its caller holds (`queue_key`: the run a hand-over went on with)."""
    return (labels or {}).get(FIRST_RUN) or queue_key or run_id


async def labels_after(
    session: AsyncSession, thread_id: str, answered: Collection[str], handed_over: str | None = None
) -> dict[str, str]:
    """The labels a run keeps of the runs it goes on from: those whose pauses it answers (Inbox item ids), or the one
    whose place in the run queue a hand-over keeps (`handed_over`)."""
    before = select(Run.id, Run.labels, Run.queue_key).where(Run.thread_id == thread_id).order_by(Run.started_at)
    out: dict[str, str] = {}
    if answered:
        paused = select(InterruptTask.run_id).where(InterruptTask.id.in_(list(answered)))
        for r in (await session.execute(before.where(Run.id.in_(paused)))).all():
            out |= _kept(r.labels) | {FIRST_RUN: first_of(r.id, r.labels, r.queue_key)}
    if handed_over:
        same = or_(Run.id == handed_over, Run.queue_key == handed_over)
        for r in (await session.execute(before.where(same))).all():
            out |= _kept(r.labels)
    return out


def _kept(labels: dict[str, Any] | None) -> dict[str, str]:
    return {k: v for k, v in (labels or {}).items() if k in (STARTED_BY, STARTED_BY_CHAT, FIRST_RUN)}


async def latest(session: AsyncSession, run_id: str) -> Later | None:
    """The newest run that went on from this one's pause; None while nobody answered it."""
    q = select(Run.id, Run.thread_id, Run.labels, Run.queue_key).where(Run.id == run_id)
    run = (await session.execute(q)).first()
    if run is None:
        return None
    first = first_of(run.id, run.labels, run.queue_key)
    of_request = select(Run.id, Run.status, Run.error).where(
        Run.thread_id == run.thread_id, Run.labels[FIRST_RUN].as_string() == first
    )
    row = (await session.execute(of_request.order_by(Run.started_at.desc(), Run.id.desc()).limit(1))).first()
    if row is None or row.id == run.id:
        return None
    # stopped by a restart: another server goes on with it
    return Later(row.id, "running" if row.status == "interrupted" and row.error is not None else row.status)


async def callback_of(session: AsyncSession, answered: Collection[str]) -> RunCallback | None:
    """The callback the caller asked for on the run whose pause (Inbox item ids) is answered."""
    if not answered:
        return None
    paused = select(InterruptTask.run_id).where(InterruptTask.id.in_(list(answered)))
    places = select(Run.queue_key).where(Run.id.in_(paused), Run.queue_key.is_not(None))
    q = (
        select(RunCallback)
        .join(Run, Run.id == RunCallback.run_id)
        .where(or_(Run.id.in_(paused), Run.id.in_(places), Run.queue_key.in_(places)))
    )
    return await session.scalar(q.order_by(Run.started_at.desc()).limit(1))
