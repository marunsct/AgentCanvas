"""Reads and sign-ins in the audit log without a database write on every request (SEC-6a).

What a request reads (`api/audit.py` `note_read`, as the organisation's `audit_reads` setting asks), the first
request of each identity provider's token (a bearer sign-in), and sign-ins refused in an organisation are noted
here, in memory: the request waits for nothing. Every `interval_s` (2 s) the job writes what was noted, one
transaction per organisation (its hash chain held once, `services/audit_chain.py`), through `AuditRepo.add` like
every entry, so security-relevant ones are forwarded too (`services/audit_sink.py`).

Nothing is sampled away, but repeats are folded:

- the same caller reading the same thing again within `window_s` (60 s) adds nothing: the entry already noted
  stands for it, and counts in `detail.repeats` those noted before it was written;
- a token is announced once per server while it lives (`first_sighting`), not on each of its requests;
- a refused sign-in names an organisation only when that organisation exists (checked as the batch is written), and
  the same refusal from the same address is folded like a read.

At most `max_pending` entries wait; past that, more are dropped and counted (`agentcanvas_audit_noted_dropped_total`)
rather than let memory grow. A server that stops normally writes what waits first; one that is killed loses at most
the last interval's reads. Exports of people's data are not noted here: they are written before the data is sent
(`api/audit.record_read`), so a failure to record refuses them.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Hashable
from datetime import UTC, datetime
from typing import Any

from prometheus_client import Counter
from sqlalchemy import select

from agentcanvas import observability
from agentcanvas.db.models import AuditLog, Organization
from agentcanvas.db.repositories import AuditRepo
from agentcanvas.log import get_logger

log = get_logger(__name__)

WRITTEN = Counter("agentcanvas_audit_noted_written_total", "Reads and sign-ins noted by requests, written in batches")
FOLDED = Counter("agentcanvas_audit_noted_folded_total", "Repeated reads folded into an entry already noted")
DROPPED = Counter("agentcanvas_audit_noted_dropped_total", "Noted entries dropped: too many waiting, or unwritable")

INTERVAL_S = 2.0
WINDOW_S = 60.0
MAX_PENDING = 10_000
MAX_SEEN = 100_000  # folding keys and tokens remembered; past it the expired go, then everything
TOKEN_TTL_S = 3600.0  # a token without an expiry is announced again after this


class ReadAudit:
    def __init__(
        self, db: Any, *, interval_s: float = INTERVAL_S, window_s: float = WINDOW_S, max_pending: int = MAX_PENDING
    ):
        self.db, self.interval_s, self.window_s, self.max_pending = db, interval_s, window_s, max_pending
        self._pending: dict[Hashable, AuditLog] = {}
        self._seen: dict[Hashable, float] = {}  # folding key -> until when a repeat is folded
        self._tokens: dict[bytes, float] = {}  # token digest -> until when it counts as seen
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------------------------------- noting ----
    def note(self, key: Hashable, row: AuditLog) -> bool:
        """Note an entry, folded with one of the same `key` within the window. True when it will be written."""
        now = time.monotonic()
        waiting = self._pending.get(key)
        if waiting is not None:
            waiting.detail = {**waiting.detail, "repeats": int(waiting.detail.get("repeats", 0)) + 1}
            FOLDED.inc()
            return False
        if self._seen.get(key, 0.0) > now:
            FOLDED.inc()
            return False
        if len(self._pending) >= self.max_pending:
            DROPPED.inc()
            return False
        row.created_at = row.created_at or datetime.now(UTC)
        row.detail = dict(row.detail or {})
        self._pending[key] = row
        self._remember(self._seen, key, now + self.window_s)
        return True

    def first_sighting(self, digest: bytes, expires_at: float | None) -> bool:
        """Whether this server sees the token with this digest for the first time (then remembered until it
        expires, `expires_at` a Unix time, or for an hour)."""
        now, wall = time.monotonic(), time.time()
        if self._tokens.get(digest, 0.0) > now:
            return False
        lasts = (expires_at - wall) if expires_at is not None and expires_at > wall else TOKEN_TTL_S
        self._remember(self._tokens, digest, now + min(lasts, 24 * TOKEN_TTL_S))
        return True

    def _remember(self, where: dict[Any, float], key: Any, until: float) -> None:
        if len(where) >= MAX_SEEN:
            now = time.monotonic()
            for k in [k for k, t in where.items() if t <= now]:
                del where[k]
            if len(where) >= MAX_SEEN:
                where.clear()
        where[key] = until

    @property
    def pending(self) -> int:
        return len(self._pending)

    # ------------------------------------------------------------------------------------------ writing ----
    async def flush(self) -> int:
        """Write what was noted, one transaction per organisation; returns the entries written."""
        async with self._lock:
            rows, self._pending = list(self._pending.values()), {}
            now = time.monotonic()
            self._seen = {k: t for k, t in self._seen.items() if t > now}
            if not rows:
                return 0
            by_org: dict[str, list[AuditLog]] = {}
            for r in rows:
                by_org.setdefault(r.org_id or "", []).append(r)
            async with self.db.sessionmaker() as s:  # a refused sign-in may name an organisation that is not there
                known = set((await s.scalars(select(Organization.id).where(Organization.id.in_(list(by_org))))).all())
            written = 0
            for org_id, batch in by_org.items():
                if org_id not in known:
                    DROPPED.inc(len(batch))
                    continue
                try:
                    async with self.db.sessionmaker() as s:
                        for r in sorted(batch, key=lambda r: r.created_at):
                            await AuditRepo(s).add(r, commit=False)
                        await s.commit()
                    written += len(batch)
                except Exception:
                    DROPPED.inc(len(batch))
                    log.exception("audit.noted_write_failed", org_id=org_id, entries=len(batch))
            WRITTEN.inc(written)
            return written

    def start(self) -> None:
        observability.job_started("read_audit")
        self._task = asyncio.create_task(self._loop(), name="read_audit")

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self.interval_s)
            try:
                with observability.job_round("read_audit"):
                    await self.flush()
            except Exception:
                log.exception("audit.noted_flush_failed")

    async def aclose(self) -> None:
        """Stop the job and write what still waits."""
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        try:
            await self.flush()
        except Exception:
            log.exception("audit.noted_flush_failed")


def of(app_state: Any) -> ReadAudit | None:
    return getattr(app_state, "read_audit", None)


def token_expiry(claims: dict[str, Any] | None) -> float | None:
    exp = (claims or {}).get("exp")
    return float(exp) if isinstance(exp, int | float) and not isinstance(exp, bool) else None
