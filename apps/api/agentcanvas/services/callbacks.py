"""Completion callbacks of deployment runs (E-2).

A caller of the deployment API may name a `callback_url` when it starts (or resumes) a run: once the run ends, the
URL is sent the run's result, the same JSON `GET /v1/deployments/{id}/runs/{run_id}` answers, as a `POST`.

- **Only to an https address**, and in the hosted edition only to a public one: checked when the run is asked for,
  and again as each delivery connects (a name that resolves elsewhere later is refused).
- **Signed** like AgentCanvas's incoming webhooks: `X-AgentCanvas-Signature: sha256=<HMAC-SHA256 of
  "<timestamp>.<body>">` with the deployment's callback secret, and `X-AgentCanvas-Timestamp`. The receiver checks
  both (and refuses old timestamps); `X-AgentCanvas-Delivery` (the run id) tells repeats of one callback apart.
- **Delivered at least once:** each callback is a row (`run_callback`), an outbox delivered by every server
  (services/outbox.py, shared with event webhooks and run messages): a conditional update gives each attempt to one
  server. A failure (no answer, not 2xx) is tried again after growing pauses, `MAX_ATTEMPTS` times in all, and
  every attempt's outcome is kept on the row.
- **Again when a paused run went on:** a run that ends at a pause calls back `interrupted`; once someone answers the
  pause, the run that goes on calls back at the same address when it ends (`first_run_id` names the one the caller
  started). Not when the caller answered through the API itself: it has that run's result.
- A deployment has no callback secret until a builder creates one; until then a run asking for a callback is refused.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Select, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Deployment, Run, RunCallback
from agentcanvas.db.repositories import ScopeRepo
from agentcanvas.errors import InvalidInput
from agentcanvas.log import get_logger
from agentcanvas.security.kms import Keyring
from agentcanvas.services import continuations, outbox
from agentcanvas.services.outbox import ClientFactory, OutboxJob, Outcome
from agentcanvas.services.run_results import ResultRepo

log = get_logger(__name__)

DELIVERY_HEADER = outbox.DELIVERY_HEADER
MAX_URL = outbox.MAX_URL
MAX_ATTEMPTS = 8
TIMEOUT_S = outbox.TIMEOUT_S
LEASE_S = 60  # an attempt in flight is not taken by another server for this long
INTERVAL_S = 5.0  # how often each server looks for due callbacks (a run that ends here wakes it at once)
BATCH = 50
_ORG_KEY = "v2:"  # encrypted with the organisation's data key, as trigger secrets are

backoff_s = outbox.backoff_s

# the HTTP client deliveries use; tests substitute one that reaches a fake receiver
client_factory: ClientFactory = outbox.default_client


async def check_url(url: str, public_only: bool) -> str:
    """`url` if a callback may be sent there, else 422 saying why."""
    return await outbox.check_url(url, public_only, "callback_url")


def new_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(24)


async def set_secret(session: AsyncSession, keyring: Keyring, dep: Deployment) -> str:
    """A new callback secret for the deployment (the old one stops signing at once); shown once."""
    org_id = await ScopeRepo(session).org_of("deployment", dep.id)
    if org_id is None:
        raise InvalidInput(f"deployment '{dep.id}' has no organisation")
    secret = new_secret()
    dep.callback_secret = _ORG_KEY + (await keyring.fernet(session, org_id)).encrypt(secret.encode()).decode()
    await session.commit()
    return secret


async def _secret(session: AsyncSession, keyring: Keyring, dep_id: str) -> str | None:
    stored = await session.scalar(select(Deployment.callback_secret).where(Deployment.id == dep_id))
    org_id = await ScopeRepo(session).org_of("deployment", dep_id)
    if not stored or org_id is None:
        return None
    return (await keyring.fernet(session, org_id)).decrypt(stored.removeprefix(_ORG_KEY).encode()).decode()


async def require_secret(session: AsyncSession, dep: Deployment) -> None:
    if not dep.callback_secret:
        raise InvalidInput(
            "this deployment has no callback secret yet, so its callbacks could not be signed: a builder creates one "
            "on the workflow's Versions tab (Callback secret), or with POST /v1/deployments/{id}/callback-secret"
        )


def body_of(run_id: str, dep_id: str, result: dict[str, Any], first_run: str | None = None) -> bytes:
    """What a callback sends: the run's result as GET answers it, and which deployment and run it is about (a run a
    restart stopped is reported with the run that continued it: `run_id` stays the one the caller holds). `first_run`:
    the run the caller started, when this one goes on from its pause."""
    payload = {"type": "run.finished", "deployment_id": dep_id, **result, "run_id": run_id}
    if first_run and first_run != run_id:
        payload["first_run_id"] = first_run
    if result["run_id"] != run_id:
        payload["continued_as"] = result["run_id"]
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False, default=str).encode()


class CallbackJob(OutboxJob):
    """Delivers due callbacks, on every server."""

    kind = "callbacks"
    lease_s = LEASE_S
    interval_s = INTERVAL_S
    batch = BATCH
    at_once = 1  # in the order they became due, as before

    def __init__(self, db: Any, runner: Any, keyring: Keyring, public_only: bool = False):
        super().__init__(db, RunCallback)
        self.runner, self.keyring, self.public_only = runner, keyring, public_only

    @property  # type: ignore[override]
    def max_attempts(self) -> int:  # read at each attempt: tests lower it
        return MAX_ATTEMPTS

    async def on_run_finished(self, h: Any, *_: Any) -> None:
        """A deployment run ended here: its callback, if it has one, need not wait for the next round."""
        if h.deployment_id is not None:
            self.wake()

    def due(self, now: datetime) -> Select[Any, Any]:
        """Only callbacks whose run has ended."""
        return (
            select(RunCallback.run_id, RunCallback.attempts)
            .join(Run, Run.id == RunCallback.run_id)
            .where(RunCallback.status == "pending", RunCallback.next_at <= now, Run.status != "running")
            .order_by(RunCallback.next_at)
            .limit(self.batch)
        )

    async def postpone(self, key: str) -> bool:
        """A run a restart stopped, which another server continues: its callback waits for the continuation."""
        async with self.db.sessionmaker() as s:
            dep_id = await s.scalar(select(RunCallback.deployment_id).where(RunCallback.run_id == key))
            result = await ResultRepo(s, self.runner).of(key, dep_id) if dep_id else None
            if result is None:  # deleted meanwhile (its conversation): the row went with it
                return True
            if result.status != "running":
                return False
            await s.execute(
                update(RunCallback)
                .where(RunCallback.run_id == key, RunCallback.status == "pending")
                .values(next_at=datetime.now(UTC) + timedelta(seconds=INTERVAL_S))
            )
            await s.commit()
        return True

    async def send(self, key: str, attempt: int) -> Outcome:
        async with self.db.sessionmaker() as s:
            row = await s.get(RunCallback, key)
            if row is None:
                return Outcome(error="the run was deleted", final=True)
            url, dep_id = row.url, row.deployment_id
            result = await ResultRepo(s, self.runner).of(key, dep_id)
            secret = await _secret(s, self.keyring, dep_id)
            run = await s.get(Run, key)
            first = continuations.first_of(run.id, run.labels, run.queue_key) if run is not None else None
        if result is None:
            return Outcome(error="the run was deleted", final=True)
        if secret is None:
            return Outcome(error="the deployment has no callback secret any more", final=True)
        body = body_of(key, dep_id, asdict(result), first)
        outcome = await outbox.signed_post(client_factory(self.public_only), url, body, secret, key, "run callback")
        if outcome.error and attempt >= MAX_ATTEMPTS:
            log.warning("callback.failed", run_id=key, attempts=attempt, error=outcome.error)
        return outcome
