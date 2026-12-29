"""Holding new runs (SEC-10): the kill switch's second half.

`Stop all runs` (services/kill_switch.py) stops the runs in flight; a hold keeps new ones from starting while someone
looks into what went wrong. A hold names the organisation, one workflow or one deployment, a reason, and optionally
when it ends by itself (`until`); an admin releases it earlier. While it is on:

- every run start of what it names is refused with 409 `runs-held` (the API, share links, the editor, events, the
  Copilot's test runs), checked in the runner's start path, so nothing that starts runs gets around it;
- schedules and webhooks skip: their delivery is answered and their skip is noted on the trigger (`last_error`) and
  sent as the `trigger.skipped` event, without counting as a failure;
- a run paused at a Wait step waits on: its wake-up is tried again later;
- a run being handed over from a stopped server is not a new run and continues (`Stop all runs` stops those).

Every server reads an organisation's holds at most every `ttl` seconds (15 by default); the one that took the hold
knows at once.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.db.models import RunHold
from agentcanvas.errors import Conflict, NotFound
from agentcanvas.ids import new_id

Scope = Literal["org", "workflow", "deployment"]
TTL_S = 15.0


class RunsHeld(Conflict):
    """New runs of this organisation, workflow or deployment are held: nothing new starts until the hold ends."""

    title, type_ = "New runs are held", "https://agentcanvas.dev/errors/runs-held"
    outside = "outside.held"  # the reason is the admin's, for the organisation's members


@dataclass(frozen=True)
class Hold:
    id: str
    scope: str
    target_id: str | None
    reason: str
    until: datetime | None

    def covers(self, workflow_id: str | None, deployment_id: str | None, now: datetime) -> bool:
        if self.until is not None and self.until <= now:
            return False
        if self.scope == "org":
            return True
        return self.target_id == (workflow_id if self.scope == "workflow" else deployment_id)


def _active(now: datetime) -> Any:
    return (RunHold.released_at.is_(None), or_(RunHold.until.is_(None), RunHold.until > now))


def message(h: Hold) -> str:
    what = i18n.said(f"held.{h.scope if h.scope in ('org', 'workflow') else 'deployment'}")
    if h.until:
        return i18n.said("held.until", what=what, until=h.until.isoformat(timespec="minutes"), reason=h.reason)
    return i18n.said("held.release", what=what, reason=h.reason)


class RunHolds:
    """The holds of each organisation, read at most every `ttl` seconds."""

    def __init__(self, db: Any, ttl: float = TTL_S):
        self.db, self.ttl = db, ttl
        self._by_org: dict[str, tuple[float, list[Hold]]] = {}

    def forget(self, org_id: str | None = None) -> None:
        if org_id is None:
            self._by_org.clear()
        else:
            self._by_org.pop(org_id, None)

    async def of(self, org_id: str) -> list[Hold]:
        now = time.monotonic()
        hit = self._by_org.get(org_id)
        if hit is None or hit[0] < now:
            q = select(RunHold).where(RunHold.org_id == org_id, *_active(datetime.now(UTC)))
            async with self.db.sessionmaker() as s:
                rows = (await s.scalars(q)).all()
            holds = [Hold(r.id, r.scope, r.target_id, r.reason, r.until) for r in rows]
            hit = self._by_org[org_id] = (now + self.ttl, holds)
            if len(self._by_org) > 1000:
                self._by_org = {k: v for k, v in self._by_org.items() if v[0] >= now}
        return hit[1]

    async def holding(self, org_id: str | None, workflow_id: str | None, deployment_id: str | None) -> Hold | None:
        """The hold that keeps such a run from starting, or None."""
        if not org_id:
            return None
        now = datetime.now(UTC)
        return next((h for h in await self.of(org_id) if h.covers(workflow_id, deployment_id, now)), None)

    async def refuse(self, org_id: str | None, workflow_id: str | None, deployment_id: str | None) -> None:
        """Raise `RunsHeld` (409) when a hold covers a run of this workflow (and deployment)."""
        h = await self.holding(org_id, workflow_id, deployment_id)
        if h is not None:
            raise RunsHeld(message(h), hold_id=h.id, scope=h.scope, until=h.until.isoformat() if h.until else None)


async def active(session: AsyncSession, org_id: str) -> list[RunHold]:
    q = select(RunHold).where(RunHold.org_id == org_id, *_active(datetime.now(UTC))).order_by(RunHold.created_at)
    return list((await session.scalars(q)).all())


async def take(
    session: AsyncSession, org_id: str, scope: Scope, target_id: str | None, reason: str, until: datetime | None,
    by: str | None,
) -> RunHold:  # fmt: skip
    """Hold new runs (committed). The same scope held again gets a new hold beside the old: each is released alone."""
    if until is not None and until <= datetime.now(UTC):
        from agentcanvas.errors import InvalidInput

        raise InvalidInput("a hold's end must be in the future")
    row = RunHold(
        id=new_id("rhd"), org_id=org_id, scope=scope, target_id=None if scope == "org" else target_id,
        reason=reason, until=until, created_by=by,
    )  # fmt: skip
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def release(session: AsyncSession, org_id: str, hold_id: str, by: str | None) -> RunHold:
    row = await session.get(RunHold, hold_id)
    if row is None or row.org_id != org_id:
        raise NotFound(f"hold '{hold_id}' not found")
    if row.released_at is None:
        await session.execute(
            update(RunHold).where(RunHold.id == hold_id).values(released_at=datetime.now(UTC), released_by=by)
        )
        await session.commit()
        await session.refresh(row)
    return row
