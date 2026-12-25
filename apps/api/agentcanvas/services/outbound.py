"""Organisation event webhooks (DEV-4): tell an organisation's own systems what happened, as it happens.

An admin adds an https address and picks event types (Settings > Organisation > Event webhooks, `/v1/org/webhooks`),
for every project or for one. Whatever happens calls `emit(session, org_id, project_id, type, data)` in its own
transaction, which writes one `event_delivery` row per subscription that wants the event (an outbox: it is only sent
if the change it reports is committed). Every server then delivers due rows (services/outbox.py): at least once,
tried again with growing pauses, each attempt's outcome kept, so the deliveries are also the webhook's log, and any
one can be sent again (a redelivery keeps the event's `id`).

Each request is a JSON `POST` of the envelope `{"id", "type", "time", "org_id", "project_id", "data"}` with
`X-AgentCanvas-Event: <type>`, `X-AgentCanvas-Delivery: <delivery id>` and the signature of AgentCanvas's incoming
webhooks: `X-AgentCanvas-Signature: sha256=<HMAC-SHA256 of "<X-AgentCanvas-Timestamp>.<body>">` with the
subscription's secret. `data` holds ids, statuses and names of things only, never what a run was asked or answered,
nor an error's text (they can hold personal data): the receiver reads the rest through the API.

Only to https addresses, never the cloud metadata service, and in the hosted edition only to public addresses,
checked when the address is saved and again as each delivery connects.
"""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import EventDelivery, EventSubscription, InterruptTask, Project, WorkflowRow
from agentcanvas.ids import new_id
from agentcanvas.log import get_logger
from agentcanvas.security.kms import Keyring
from agentcanvas.services import outbox
from agentcanvas.services.outbox import ClientFactory, OutboxJob, Outcome

log = get_logger(__name__)

EVENT_HEADER = "X-AgentCanvas-Event"
TEST_EVENT = "webhook.test"
# every event type, with what it means (the events reference in the docs and the settings page list these)
EVENT_TYPES: dict[str, str] = {
    "run.completed": "A run finished successfully (test and evaluation runs are left out).",
    "run.failed": "A run ended with an error.",
    "deployment.published": "A version was published to an environment.",
    "deployment.promoted": "A tested version was promoted to another environment.",
    "deployment.rolled_back": "An environment went back to an earlier version.",
    "deployment.unpublished": "A deployment was unpublished.",
    "release.requested": "Someone asked for a release to be approved.",
    "release.approved": "A release request was approved.",
    "rollout.started": "A staged rollout began trying a candidate version on part of a deployment's traffic.",
    "rollout.advanced": "A staged rollout moved on to its next step.",
    "rollout.completed": "A staged rollout finished: its candidate version serves everyone.",
    "rollout.rolled_back": "A staged rollout broke one of its rules and was rolled back on its own.",
    "rollout.aborted": "A staged rollout was stopped by a person, or because its deployment changed.",
    "gate.failed": "A release gate stopped a publish.",
    "approval.requested": "A run waits for a person's approval or answer in the Inbox.",
    "approval.decided": "Someone decided an Inbox item.",
    "eval.alert": "An online evaluator's score fell below its threshold.",
    "spend_cap.reached": "An organisation or project reached a spending cap.",
    "version.created": "A version of a workflow was saved.",
    "runs.held": "An admin held new runs of the organisation, a workflow or a deployment.",
    "runs.released": "A hold on new runs ended (an admin released it).",
    "trigger.skipped": "A schedule or webhook did not start its run because new runs are held.",
    "trigger.disabled": "An app trigger was switched off: its connection to the app needs to be made again.",
    "run.refused": "A run was refused when it started because it breaks an organisation policy.",
}
MAX_TYPES = len(EVENT_TYPES)
MAX_TEXT = 200  # an event's data carries ids, statuses and names only: anything longer is cut

# the HTTP client deliveries use; tests substitute one that reaches a fake receiver
client_factory: ClientFactory = outbox.default_client
# the delivery jobs running in this process, woken when something is queued (`EventWebhookJob.start`)
_jobs: list[EventWebhookJob] = []


def new_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def _plain(data: dict[str, Any]) -> dict[str, Any]:
    """Ids, statuses, numbers and short names only: a value of any other kind is left out, a long text cut."""
    out: dict[str, Any] = {}
    for k, v in data.items():
        if v is None or isinstance(v, bool | int | float):
            out[k] = v
        elif isinstance(v, str):
            out[k] = v[:MAX_TEXT]
    return out


def envelope(event_id: str, type_: str, org_id: str, project_id: str | None, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": event_id, "type": type_, "time": datetime.now(UTC).isoformat(), "org_id": org_id,
        "project_id": project_id, "data": _plain(data),
    }  # fmt: skip


def wants(sub_project: str | None, sub_types: list[Any], project_id: str | None, type_: str) -> bool:
    """Whether a subscription (of one project, or every one) wants this event."""
    if sub_project is not None and sub_project != project_id:
        return False
    return type_ in sub_types or "*" in sub_types


async def emit(
    session: AsyncSession, org_id: str | None, project_id: str | None, type_: str, data: dict[str, Any]
) -> int:
    """Queue the event for each of the organisation's webhooks that wants it, in the caller's transaction (it is sent
    once the caller commits, never if it rolls back). Returns how many deliveries were queued."""
    if org_id is None:
        return 0
    if type_ not in EVENT_TYPES:
        raise ValueError(f"unknown event type '{type_}'")
    q = select(EventSubscription.id, EventSubscription.project_id, EventSubscription.types).where(
        EventSubscription.org_id == org_id, EventSubscription.active.is_(True)
    )
    subs = [sid for sid, p, types in (await session.execute(q)).all() if wants(p, list(types or []), project_id, type_)]
    if not subs:
        return 0
    event_id = new_id("evt")
    payload = envelope(event_id, type_, org_id, project_id, data)
    for sid in subs:
        session.add(
            EventDelivery(
                id=new_id("dlv"), org_id=org_id, subscription_id=sid, event_id=event_id, type=type_, payload=payload,
                next_at=datetime.now(UTC),
            )
        )  # fmt: skip
    for job in _jobs:
        job.wake()
    return len(subs)


async def emit_for_workflow(session: AsyncSession, workflow_id: str, type_: str, data: dict[str, Any]) -> int:
    """`emit` for something of a workflow: its project and organisation are looked up."""
    q = select(Project.org_id, Project.id).join(WorkflowRow, WorkflowRow.project_id == Project.id)
    found = (await session.execute(q.where(WorkflowRow.id == workflow_id))).first()
    if found is None:
        return 0
    return await emit(session, found[0], found[1], type_, {"workflow_id": workflow_id, **data})


async def emit_detached(db: Any, org_id: str | None, project_id: str | None, type_: str, data: dict[str, Any]) -> None:
    """`emit` in a session of its own, committed: for hooks that run after the change they report was committed. A
    failure is logged, never raised: an event webhook must not break what it reports."""
    if org_id is None:
        return
    try:
        async with db.sessionmaker() as s:
            if await emit(s, org_id, project_id, type_, data):
                await s.commit()
    except Exception:
        log.exception("outbound.emit_failed", type=type_, org_id=org_id)


async def emit_decided(session: AsyncSession, org_id: str | None, project_id: str | None, ids: list[str]) -> None:
    """`approval.decided` for each Inbox item just decided (in the caller's transaction)."""
    if org_id is None or not ids:
        return
    q = select(InterruptTask.id, InterruptTask.kind, InterruptTask.thread_id, InterruptTask.run_id,
               InterruptTask.decision, InterruptTask.decided_by).where(InterruptTask.id.in_(ids))  # fmt: skip
    for iid, kind, thread_id, run_id, decision, decided_by in (await session.execute(q)).all():
        if kind == "timer":
            continue
        data = {"interrupt_id": iid, "kind": kind, "thread_id": thread_id, "run_id": run_id,
                "decision": decision, "decided_by": decided_by}  # fmt: skip
        await emit(session, org_id, project_id, "approval.decided", data)


class EventWebhookJob(OutboxJob):
    """Delivers due event webhook deliveries, on every server; keeps the log for `keep_days`."""

    kind = "event_webhooks"
    keep_days = 30

    def __init__(self, db: Any, keyring: Keyring, public_only: bool = False):
        super().__init__(db, EventDelivery)
        self.keyring, self.public_only = keyring, public_only

    def start(self) -> None:
        _jobs.append(self)
        super().start()

    async def stop(self) -> None:
        if self in _jobs:
            _jobs.remove(self)
        await super().stop()

    async def send(self, key: str, attempt: int) -> Outcome:
        async with self.db.sessionmaker() as s:
            row = await s.get(EventDelivery, key)
            sub = await s.get(EventSubscription, row.subscription_id) if row is not None else None
            if row is None or sub is None:
                return Outcome(error="the webhook was deleted", final=True)
            if not sub.active:
                return Outcome(error="the webhook is switched off", final=True)
            secret = (await self.keyring.fernet(s, sub.org_id)).decrypt(sub.secret).decode()
            url, type_, payload = sub.url, row.type, row.payload
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False, default=str).encode()
        client = client_factory(self.public_only)
        return await outbox.signed_post(client, url, body, secret, key, "event webhook", {EVENT_HEADER: type_})

    async def queue_test(self, s: AsyncSession, sub: EventSubscription) -> EventDelivery:
        """A `webhook.test` delivery to one webhook, whatever types it wants (committed by the caller)."""
        event_id = new_id("evt")
        data = {"subscription_id": sub.id, "message": "A test event from AgentCanvas"}
        row = EventDelivery(
            id=new_id("dlv"), org_id=sub.org_id, subscription_id=sub.id, event_id=event_id, type=TEST_EVENT,
            payload=envelope(event_id, TEST_EVENT, sub.org_id, sub.project_id, data), next_at=datetime.now(UTC),
        )  # fmt: skip
        s.add(row)
        return row

    @staticmethod
    def redelivery(row: EventDelivery) -> EventDelivery:
        """A new delivery of the same event (same `id` in the body): the receiver may have lost the first."""
        return EventDelivery(
            id=new_id("dlv"), org_id=row.org_id, subscription_id=row.subscription_id, event_id=row.event_id,
            type=row.type, payload=row.payload, next_at=datetime.now(UTC),
        )  # fmt: skip

    async def deliver_now(self, key: str) -> None:
        """Attempt one queued delivery here and now (the test button, a redelivery): its outcome is on the row."""
        async with self.db.sessionmaker() as s:
            attempts = await s.scalar(select(EventDelivery.attempts).where(EventDelivery.id == key))
        if attempts is not None:
            await self.attempt(key, attempts)
