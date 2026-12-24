"""Rate limits on the public API (S12, closes the S30 gap left in S11).

nginx limits each client address. These limits follow the caller's identity instead: a deployment's API key, a
webhook trigger, and the project they belong to. Requests are counted in fixed one-minute windows in the control
database, so the limits hold across API instances without a separate store. A request over a limit answers 429
with `Retry-After` (the seconds left in the window) and is not counted against the other keys.

Every answer to a counted request says where the caller stands (DEV-3), in the headers of the IETF draft
"RateLimit header fields for HTTP": `RateLimit-Limit` (requests per window), `RateLimit-Remaining` and
`RateLimit-Reset` (seconds until the window ends), for the tightest of the limits the request was counted against.
`hit` notes them for the request; `api/limits.py` RateLimitHeaders adds them to the answer, a 429's included.
"""

from __future__ import annotations

import time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from agentcanvas.db.models import RateWindow
from agentcanvas.errors import TooManyRequests

WINDOW_S = 60


@dataclass(frozen=True)
class Quota:
    """Where a caller stands against one limit: `limit` requests per window, `remaining` of them, the window ends in
    `reset` seconds."""

    limit: int
    remaining: int
    reset: int

    def headers(self) -> dict[str, str]:
        return {"RateLimit-Limit": str(self.limit), "RateLimit-Remaining": str(self.remaining),
                "RateLimit-Reset": str(self.reset)}  # fmt: skip


# the quotas of the request being served: a list the middleware gives each request (shared by reference, so a
# route's dependencies running in another context still add to it)
SEEN: ContextVar[list[Quota] | None] = ContextVar("agentcanvas_rate_quotas", default=None)


def tightest(quotas: list[Quota]) -> Quota | None:
    """The quota the caller meets first: the fewest remaining (then the smallest limit)."""
    return min(quotas, key=lambda q: (q.remaining, q.limit)) if quotas else None


class RateLimiter:
    def __init__(self, db: Any, window_s: int = WINDOW_S):
        self.db, self.window_s = db, window_s
        self._swept = -1

    async def hit(self, *limits: tuple[str, int], now: float | None = None) -> Quota | None:
        """Count one request for each `(key, limit)`; raise `TooManyRequests` when one is over its limit.
        A limit of 0 (or less) is not checked. The tightest quota is the answer, and noted for the response's
        `RateLimit-*` headers."""
        limits = tuple((k, n) for k, n in limits if n > 0)
        if not limits:
            return None
        now = time.time() if now is None else now
        window = int(now // self.window_s)
        reset = max(1, int((window + 1) * self.window_s - now))
        insert = pg_insert if self.db.engine.dialect.name == "postgresql" else sqlite_insert
        async with self.db.sessionmaker() as s:
            if window != self._swept:  # once per window and instance: drop finished windows
                await s.execute(delete(RateWindow).where(RateWindow.slot < window))
                self._swept = window
            counts = []
            for key, _ in limits:
                stmt = insert(RateWindow).values(key=key, slot=window, count=1)
                stmt = stmt.on_conflict_do_update(
                    index_elements=[RateWindow.key, RateWindow.slot], set_={"count": RateWindow.count + 1}
                ).returning(RateWindow.count)
                counts.append((await s.execute(stmt)).scalar_one())
            pairs = list(zip(limits, counts, strict=True))
            over = [key for (key, limit), count in pairs if count > limit]
            if over:
                await s.rollback()  # a refused request does not use up anyone's budget
                refused = next(limit for (key, limit), _ in pairs if key == over[0])
                _note(Quota(refused, 0, reset))
                retry = max(1, int((window + 1) * self.window_s - now) + 1)
                kind = over[0].split(":", 1)[0]
                raise TooManyRequests(
                    f"too many requests for this {kind}; retry in {retry} s", retry_after=retry, limit=over[0]
                )
            await s.commit()
        quota = tightest([Quota(limit, max(0, limit - count), reset) for (_, limit), count in pairs])
        if quota is not None:
            _note(quota)
        return quota


def _note(quota: Quota) -> None:
    seen = SEEN.get()
    if seen is not None:
        seen.append(quota)
