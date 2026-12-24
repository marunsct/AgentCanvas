"""Limits per end user of a deployment (AIQ-09).

A deployment's rate limit is shared by everyone who calls it, so one heavy user of a public assistant can use up the
budget of all the others. A builder may also limit each end user (Publish > Limits, `PUT /v1/deployments/{id}/limits`):

- `requests_per_minute`: calls that start or continue a run, in fixed one-minute windows (services/ratelimit.py);
- `runs_per_day`: runs started since midnight UTC;
- `usd_per_day`: what their runs spent since midnight UTC (their saved cost, so a run still going counts what it
  spent when it last saved).

An end user is a person signed in with OAuth, the `user_id` a key holder passes (the API, AG-UI's `user_id`), or a
share link's visitor (by the hash of their visitor secret). A call that names no end user is counted only against the
deployment's own limits. Over a limit, the call is refused with 429 and `Retry-After`, before the run starts.

A share link visitor can make a new visitor secret at any time: the per-visitor limits slow one browser down, and the
link's per-client limit (by network address) still applies.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Deployment, Run, ShareThread, Thread
from agentcanvas.errors import TooManyRequests


class EndUserLimits(BaseModel):
    """Each end user's limits on one deployment; null: no limit."""

    requests_per_minute: int | None = Field(None, ge=1, le=100_000, description="calls a minute, each end user")
    runs_per_day: int | None = Field(None, ge=1, le=10_000_000, description="runs a UTC day, each end user")
    usd_per_day: float | None = Field(
        None, gt=0, le=1_000_000, description="USD their runs may spend a UTC day, each end user"
    )

    @property
    def empty(self) -> bool:
        return self.requests_per_minute is None and self.runs_per_day is None and self.usd_per_day is None


def of(dep: Deployment) -> EndUserLimits:
    try:
        return EndUserLimits.model_validate(dep.limits or {})
    except ValidationError:  # a damaged value limits nothing rather than refusing every call
        return EndUserLimits.model_validate({})


def _key(dep_id: str, who: str) -> str:
    return hashlib.sha256(f"{dep_id}:{who}".encode()).hexdigest()[:24]


async def used_today(session: AsyncSession, dep_id: str, who: str, *, visitor: bool) -> tuple[int, float]:
    """How many runs an end user (`visitor`: a share link visitor's hash) started today on the deployment, and what
    they spent."""
    day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    q = select(func.count(Run.id), func.coalesce(func.sum(Run.cost_usd), 0)).join(Thread, Thread.id == Run.thread_id)
    if visitor:
        q = q.join(ShareThread, ShareThread.thread_id == Thread.id).where(
            ShareThread.deployment_id == dep_id, ShareThread.visitor_hash == who
        )
    else:
        q = q.where(Thread.deployment_id == dep_id, Thread.end_user == who)
    mine = or_(Run.origin.is_(None), Run.origin != "shadow")  # a rollout's shadow runs are not the end user's (AIQ-03)
    runs, spent = (await session.execute(q.where(Run.started_at >= day, mine))).one()
    return int(runs), float(spent)


def _until_tomorrow() -> int:
    now = datetime.now(UTC)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((tomorrow - now).total_seconds()) + 1)


async def check(
    request: Any, session: AsyncSession, dep: Deployment, who: str | None, *, visitor: bool = False
) -> None:
    """Count one call of end user `who` (an end-user label, or a share visitor's hash) and refuse it (429) when it
    is over one of the deployment's limits for each end user. Nothing to do without limits or an end user."""
    limits = of(dep)
    if who is None or limits.empty:
        return
    if limits.requests_per_minute:
        await request.app.state.ratelimit.hit((f"enduser:{dep.id}:{_key(dep.id, who)}", limits.requests_per_minute))
    if limits.runs_per_day is None and limits.usd_per_day is None:
        return
    runs, spent = await used_today(session, dep.id, who, visitor=visitor)
    if limits.runs_per_day is not None and runs >= limits.runs_per_day:
        raise TooManyRequests(
            f"this end user reached the deployment's limit of {limits.runs_per_day} runs a day; it resets at "
            "midnight UTC", retry_after=_until_tomorrow(), limit="enduser:runs_per_day",
        )  # fmt: skip
    if limits.usd_per_day is not None and spent >= limits.usd_per_day:
        raise TooManyRequests(
            f"this end user reached the deployment's limit of {limits.usd_per_day:g} USD a day; it resets at "
            "midnight UTC", retry_after=_until_tomorrow(), limit="enduser:usd_per_day",
        )  # fmt: skip
