"""At-least-once delivery from an outbox table, by every server: the one seam that run completion callbacks
(services/callbacks.py), organisation event webhooks (services/outbound.py) and run result messages and failure alerts
(services/run_notify.py) share.

A row is one thing to send, written in the transaction of whatever made it. Every server looks for due rows
(`status = 'pending'` and `next_at` passed); a conditional update that moves `attempts` on gives each attempt to
exactly one server and leases the row for `lease_s`, so a server that dies mid-send leaves it to be tried again after
the lease. A failure (no answer, not 2xx) is tried again after growing pauses (30 s, 90 s, 4.5 min, … at most an
hour, with jitter), `max_attempts` times in all, and every attempt's outcome is kept on the row. Finished rows older
than `keep_days` are deleted, so the table stays a recent delivery log rather than a history.

The table needs a single primary key and the columns `status` ('pending' | 'delivered' | 'failed'), `attempts`,
`next_at`, `last_status`, `last_error`, `delivered_at` and `created_at`.

The HTTP helpers here are the ones every outbound address shares: `check_url` (https only, no user name or password,
never the cloud metadata service, and in the hosted edition public addresses only) and `signed_post` (signed like
AgentCanvas's incoming webhooks, `X-AgentCanvas-Signature: sha256=<HMAC-SHA256 of "<timestamp>.<body>">` and
`X-AgentCanvas-Timestamp`, no redirects, the address checked again as the connection is made).
"""

from __future__ import annotations

import asyncio
import contextlib
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
from prometheus_client import Counter
from sqlalchemy import Select, delete, select, update

from agentcanvas import observability
from agentcanvas.errors import InvalidInput
from agentcanvas.log import get_logger
from agentcanvas.security.addresses import is_metadata
from agentcanvas.services.triggers import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign
from agentcanvas.version import VERSION

log = get_logger(__name__)

DELIVERY_HEADER = "X-AgentCanvas-Delivery"
MAX_URL = 2000
TIMEOUT_S = 10.0  # one delivery's whole time: connect, send, answer
PRUNE_EVERY_S = 3600.0

DELIVERIES = Counter(
    "agentcanvas_outbound_deliveries_total",
    "Outbound deliveries (run callbacks, event webhooks, run messages) by kind and outcome (delivered, retry, failed)",
    ["kind", "outcome"],
)


@dataclass(frozen=True)
class Outcome:
    """How one attempt went."""

    status: int | None = None  # the receiver's HTTP status, when it answered
    error: str | None = None  # None: delivered. Safe to store and show (no address that holds a token)
    final: bool = False  # nothing to deliver to any more (deleted, switched off): give up now, do not retry


def backoff_s(attempts: int) -> float:
    """The pause after the `attempts`-th failed attempt: 30 s, 90 s, 4.5 min, … at most an hour (about 3 hours in
    all over 8 attempts), with some jitter so many deliveries to one receiver spread out."""
    return min(30 * 3 ** (attempts - 1), 3600) * random.uniform(0.8, 1.2)


# ------------------------------------------------------------------------------------------------ addresses ---
async def check_url(url: str, public_only: bool, what: str = "the address") -> str:
    """`url` if deliveries may be sent there, else 422 saying why (`what` names the field in the message)."""
    parts = urlsplit(url)
    if len(url) > MAX_URL:
        raise InvalidInput(f"{what} is longer than {MAX_URL} characters")
    if parts.scheme != "https" or not parts.hostname:
        raise InvalidInput(f"{what} must be an https:// address")
    if parts.username or parts.password or parts.fragment:
        raise InvalidInput(f"{what} must not carry a user name, password or #fragment")
    try:
        if is_metadata(parts.hostname):  # the cloud metadata service hands out the server's credentials
            raise InvalidInput(f"{what} points at a link-local or metadata address")
    except ValueError:
        pass  # a host name, not an address
    if public_only:
        from agentcanvas.services.trace_export import internal_address

        if (why := await internal_address(url)) is not None:
            raise InvalidInput(f"{what}: {why} (deliveries go to public addresses only)")
    return url


def default_client(public_only: bool) -> httpx.AsyncClient:
    """The client deliveries use: in the hosted edition the address is checked as the connection is made (DNS
    rebinding); elsewhere never the metadata address. No redirects."""
    if public_only:
        from agentcanvas.adapters.langchain.pinned import public_async_client

        return public_async_client(timeout=TIMEOUT_S, follow_redirects=False)
    from agentcanvas.adapters.langchain.pinned import no_metadata_async_client

    return no_metadata_async_client(timeout=TIMEOUT_S, follow_redirects=False)


async def signed_post(
    client: httpx.AsyncClient, url: str, body: bytes, secret: str, delivery_id: str, agent: str,
    headers: dict[str, str] | None = None,
) -> Outcome:  # fmt: skip
    """POST `body` signed with `secret`; any failure to reach the receiver, or an answer other than 2xx, is a failed
    attempt (only the receiver's status and the error's kind are kept, never what it answered)."""
    stamp = str(int(time.time()))
    sent = {
        "Content-Type": "application/json", "User-Agent": f"AgentCanvas/{VERSION} ({agent})",
        SIGNATURE_HEADER: sign(secret, body, stamp), TIMESTAMP_HEADER: stamp, DELIVERY_HEADER: delivery_id,
        **(headers or {}),
    }  # fmt: skip
    try:
        async with client:
            res = await client.post(url, content=body, headers=sent)
    except Exception as exc:  # noqa: BLE001 - any failure to reach the receiver is a failed attempt
        return Outcome(error=f"{type(exc).__name__}: {str(exc)[:300]}")
    if 200 <= res.status_code < 300:
        return Outcome(status=res.status_code)
    return Outcome(status=res.status_code, error=f"answered {res.status_code}")


# ----------------------------------------------------------------------------------------------------- job ---
class OutboxJob:
    """Delivers an outbox table's due rows, on every server. Subclasses say how to send one row (`send`) and may
    narrow what is due (`due`) or hold a row back without spending an attempt (`postpone`)."""

    kind = "outbox"  # the job's name in metrics and logs
    max_attempts = 8
    lease_s = 60.0  # an attempt in flight is not taken by another server for this long
    interval_s = 5.0  # how often each server looks for due rows (`wake` makes it look at once)
    batch = 50
    at_once = 8  # deliveries in flight at once per server
    keep_days: int | None = None  # finished rows older than this are deleted; None: kept

    def __init__(self, db: Any, table: Any):
        self.db, self.table = db, table
        self.key = table.__mapper__.primary_key[0]
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self._pruned = 0.0

    # ---------------------------------------------------------------------------------------------- loop ---
    def start(self) -> None:
        observability.job_started(self.kind)
        self._task = asyncio.create_task(self._loop(), name=self.kind)

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    def wake(self) -> None:
        """Something was queued here: deliver it now rather than at the next round."""
        self._wake.set()

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round(self.kind):
                    await self.tick()
            except Exception:
                log.exception("outbox.tick_failed", kind=self.kind)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), self.interval_s)
            self._wake.clear()

    # -------------------------------------------------------------------------------------------- rounds ---
    def due(self, now: datetime) -> Select[Any, Any]:
        """The (key, attempts) of the rows to attempt now, oldest due first."""
        t = self.table
        return (
            select(self.key, t.attempts)
            .where(t.status == "pending", t.next_at <= now)
            .order_by(t.next_at)
            .limit(self.batch)
        )

    async def tick(self, now: datetime | None = None) -> list[str]:
        """Attempt every due row (up to `at_once` at a time); returns the keys this server attempted."""
        now = now or datetime.now(UTC)
        async with self.db.sessionmaker() as s:
            due = (await s.execute(self.due(now))).all()
        gate = asyncio.Semaphore(self.at_once)

        async def one(key: str, attempts: int) -> str | None:
            async with gate:
                return key if await self.attempt(key, attempts) else None

        done = await asyncio.gather(*(one(k, a) for k, a in due))
        await self._prune(now)
        return [k for k in done if k is not None]

    async def attempt(self, key: str, attempts: int) -> bool:
        """Claim the row's next attempt and make it; False when another server claimed it or it was held back."""
        if await self.postpone(key):
            return False
        if not await self.claim(key, attempts):
            return False
        try:
            outcome = await self.send(key, attempts + 1)
        except Exception as exc:  # a crash in one delivery must not stop the others, nor lose the row
            log.exception("outbox.send_crashed", kind=self.kind, key=key)
            outcome = Outcome(error=f"{type(exc).__name__} (see the server log)")
        await self.record(key, attempts + 1, outcome)
        return True

    async def claim(self, key: str, attempts: int) -> bool:
        """One server per attempt: whoever moves `attempts` on first; the row is leased meanwhile."""
        t = self.table
        async with self.db.sessionmaker() as s:
            claimed = await s.execute(
                update(t)
                .where(self.key == key, t.status == "pending", t.attempts == attempts)
                .values(attempts=attempts + 1, next_at=datetime.now(UTC) + timedelta(seconds=self.lease_s))
            )
            await s.commit()
        return claimed.rowcount == 1  # type: ignore[attr-defined]

    async def record(self, key: str, attempt: int, outcome: Outcome) -> None:
        """Keep how the attempt went: delivered, tried again after a pause, or given up."""
        now = datetime.now(UTC)
        if outcome.error is None:
            result, values = "delivered", {"status": "delivered", "delivered_at": now, "last_error": None}
        elif outcome.final or attempt >= self.max_attempts:
            result, values = "failed", {"status": "failed", "last_error": outcome.error}
            log.warning("outbox.gave_up", kind=self.kind, key=key, attempts=attempt, error=outcome.error)
        else:
            result = "retry"
            values = {"next_at": now + timedelta(seconds=self.backoff_s(attempt)), "last_error": outcome.error}
        async with self.db.sessionmaker() as s:
            await s.execute(update(self.table).where(self.key == key).values(last_status=outcome.status, **values))
            await s.commit()
        DELIVERIES.labels(kind=self.kind, outcome=result).inc()

    def backoff_s(self, attempts: int) -> float:
        return backoff_s(attempts)

    async def _prune(self, now: datetime) -> None:
        """Delete finished rows older than `keep_days`, at most once an hour per server."""
        if self.keep_days is None or (self._pruned and time.monotonic() - self._pruned < PRUNE_EVERY_S):
            return
        self._pruned = time.monotonic()
        t = self.table
        try:
            async with self.db.sessionmaker() as s:
                old = now - timedelta(days=self.keep_days)
                await s.execute(delete(t).where(t.status != "pending", t.created_at < old))
                await s.commit()
        except Exception:  # the log stays a little longer
            log.warning("outbox.prune_failed", kind=self.kind, exc_info=True)

    # ----------------------------------------------------------------------------------------- subclasses ---
    async def postpone(self, key: str) -> bool:
        """Hold the row back without spending an attempt (e.g. its run still goes on elsewhere)."""
        return False

    async def send(self, key: str, attempt: int) -> Outcome:  # pragma: no cover - every subclass sends
        raise NotImplementedError


ClientFactory = Callable[[bool], httpx.AsyncClient]
