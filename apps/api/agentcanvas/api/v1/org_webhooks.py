"""An organisation's event webhooks (DEV-4, services/outbound.py; Settings > Organisation > Event webhooks): add an
https address and the event types it gets, see each delivery and how it went, send a test or a delivery again.
Admins only (`deps.required_role`). The signing secret is shown once, when it is made or replaced."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import AppUser, EventDelivery, EventSubscription, Project
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.services import outbound, outbox

router = APIRouter(prefix="/org", tags=["organisation"])
MAX_WEBHOOKS = 20
EventType = Annotated[str, StringConstraints(max_length=64)]


def _types(v: list[str]) -> list[str]:
    unknown = [t for t in v if t != "*" and t not in outbound.EVENT_TYPES]
    if unknown:
        raise ValueError(f"unknown event types: {', '.join(unknown)} (GET /v1/org/webhook-event-types lists them)")
    return list(dict.fromkeys(v))


class WebhookEventTypeOut(BaseModel):
    type: str
    description: str


class WebhookOut(BaseModel):
    id: str
    url: str
    types: list[str] = Field(description="the event types it gets ('*': every one)")
    project_id: str | None = Field(description="only this project's events; null: every project's")
    active: bool
    description: str
    created_at: datetime
    updated_at: datetime


class WebhookSaved(WebhookOut):
    secret: str | None = Field(None, description="the signing secret, shown this once when it was made or replaced")


class WebhookIn(BaseModel):
    url: str = Field(max_length=outbox.MAX_URL)
    types: list[EventType] = Field(min_length=1, max_length=outbound.MAX_TYPES + 1)
    project_id: str | None = None
    active: bool = True
    description: str = Field("", max_length=200)

    @field_validator("types")
    @classmethod
    def _known(cls, v: list[str]) -> list[str]:
        return _types(v)


class WebhookPatch(BaseModel):
    """Only what is sent changes."""

    url: str | None = Field(None, max_length=outbox.MAX_URL)
    types: list[EventType] | None = Field(None, min_length=1, max_length=outbound.MAX_TYPES + 1)
    project_id: str | None = None
    active: bool | None = None
    description: str | None = Field(None, max_length=200)
    new_secret: bool = Field(False, description="replace the signing secret (the old one stops at once)")

    @field_validator("types")
    @classmethod
    def _known(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _types(v)


class WebhookDeliveryOut(BaseModel):
    id: str
    event_id: str
    type: str
    status: str = Field(description="pending (to send or to try again), delivered or failed (gave up)")
    attempts: int
    last_status: int | None = Field(description="the HTTP status the receiver last answered")
    last_error: str | None
    created_at: datetime
    delivered_at: datetime | None
    next_at: datetime | None = Field(description="pending: when it is tried (again)")
    payload: dict = Field(description="what was sent")


def _out(row: EventSubscription, secret: str | None = None) -> WebhookSaved:
    return WebhookSaved(
        id=row.id, url=row.url, types=list(row.types or []), project_id=row.project_id, active=row.active,
        description=row.description or "", created_at=row.created_at, updated_at=row.updated_at, secret=secret,
    )  # fmt: skip


def _delivery(d: EventDelivery) -> WebhookDeliveryOut:
    return WebhookDeliveryOut(
        id=d.id, event_id=d.event_id, type=d.type, status=d.status, attempts=d.attempts, last_status=d.last_status,
        last_error=d.last_error, created_at=d.created_at, delivered_at=d.delivered_at,
        next_at=d.next_at if d.status == "pending" else None, payload=d.payload,
    )  # fmt: skip


async def _hook(session: AsyncSession, user: CurrentUser, hook_id: str) -> EventSubscription:
    row = await session.get(EventSubscription, hook_id)
    if row is None or row.org_id != user.org_id:
        raise NotFound(f"webhook '{hook_id}' not found")
    return row


async def _project(session: AsyncSession, user: CurrentUser, project_id: str | None) -> str | None:
    if project_id is None:
        return None
    org = await session.scalar(select(Project.org_id).where(Project.id == project_id))
    if org != user.org_id:
        raise NotFound(f"project '{project_id}' not found")
    return project_id


def _public_only(request: Request) -> bool:
    return request.app.state.settings.edition == "hosted"


@router.get("/webhook-event-types", response_model=list[WebhookEventTypeOut])
async def webhook_event_types() -> list[WebhookEventTypeOut]:
    """Every event type a webhook can get, with what it means."""
    return [WebhookEventTypeOut(type=t, description=d) for t, d in outbound.EVENT_TYPES.items()]


@router.get("/webhooks", response_model=list[WebhookOut])
async def list_webhooks(
    session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> list[WebhookSaved]:
    """The organisation's event webhooks."""
    q = select(EventSubscription).where(EventSubscription.org_id == user.org_id).order_by(EventSubscription.created_at)
    return [_out(r) for r in (await session.scalars(q)).all()]


@router.post("/webhooks", response_model=WebhookSaved, status_code=201)
async def create_webhook(
    body: WebhookIn, request: Request, session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> WebhookSaved:  # fmt: skip
    """Add an event webhook; its signing secret is returned this once."""
    count = len(
        (await session.scalars(select(EventSubscription.id).where(EventSubscription.org_id == user.org_id))).all()
    )
    if count >= MAX_WEBHOOKS:
        raise InvalidInput(f"an organisation has at most {MAX_WEBHOOKS} event webhooks")
    url = await outbox.check_url(body.url.strip(), _public_only(request), "the webhook's address")
    secret = outbound.new_secret()
    f = await request.app.state.keyring.fernet(session, user.org_id)
    row = EventSubscription(
        id=new_id("ewh"), org_id=user.org_id, project_id=await _project(session, user, body.project_id), url=url,
        types=body.types, secret=f.encrypt(secret.encode()), active=body.active, description=body.description.strip(),
        created_by=user.id if await session.get(AppUser, user.id) else None,
    )  # fmt: skip
    session.add(row)
    await session.commit()
    await session.refresh(row)
    note(request, target=f"webhook_id={row.id}", host=urlsplit(url).hostname, types=row.types)
    return _out(row, secret)


@router.patch("/webhooks/{hook_id}", response_model=WebhookSaved)
async def update_webhook(
    hook_id: str, body: WebhookPatch, request: Request, session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> WebhookSaved:  # fmt: skip
    """Change an event webhook; `new_secret` replaces its signing secret, returned this once."""
    row = await _hook(session, user, hook_id)
    sent = body.model_fields_set
    if body.url is not None:
        row.url = await outbox.check_url(body.url.strip(), _public_only(request), "the webhook's address")
    if body.types is not None:
        row.types = body.types
    if "project_id" in sent:
        row.project_id = await _project(session, user, body.project_id)
    if body.active is not None:
        row.active = body.active
    if body.description is not None:
        row.description = body.description.strip()
    made = None
    if body.new_secret:
        made = outbound.new_secret()
        row.secret = (await request.app.state.keyring.fernet(session, user.org_id)).encrypt(made.encode())
    await session.commit()
    await session.refresh(row)
    note(request, target=f"webhook_id={row.id}", changed=sorted(sent), host=urlsplit(row.url).hostname,
         secret_made=made is not None)  # fmt: skip
    return _out(row, made)


@router.delete("/webhooks/{hook_id}", status_code=204)
async def delete_webhook(
    hook_id: str, request: Request, session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> None:  # fmt: skip
    """Delete an event webhook and its delivery log."""
    row = await _hook(session, user, hook_id)
    await session.delete(row)
    await session.commit()
    note(request, target=f"webhook_id={hook_id}")


@router.post("/webhooks/{hook_id}/test", response_model=WebhookDeliveryOut)
async def test_webhook(
    hook_id: str, request: Request, session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> WebhookDeliveryOut:  # fmt: skip
    """Send a `webhook.test` event now and say how it went (tried again later like any delivery, if it failed)."""
    job: outbound.EventWebhookJob = request.app.state.event_webhooks
    row = await job.queue_test(session, await _hook(session, user, hook_id))
    await session.commit()
    await job.deliver_now(row.id)
    note(request, target=f"webhook_id={hook_id}")
    return _delivery(await _reload(session, row.id))


@router.get("/webhooks/{hook_id}/deliveries", response_model=list[WebhookDeliveryOut])
async def list_deliveries(
    hook_id: str, request: Request, response: Response,
    session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user),
    status: str | None = Query(None, pattern="^(pending|delivered|failed)$"),
    before: datetime | None = Query(
        None, deprecated=True, description="page: deliveries made before this time; use `cursor`"
    ),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = paging.cursor_query(),
) -> list[WebhookDeliveryOut]:  # fmt: skip
    """The webhook's deliveries, newest first (kept 30 days), a page at a time (the next page's cursor:
    `X-Next-Cursor`, `Link`)."""
    await _hook(session, user, hook_id)
    q = select(EventDelivery).where(EventDelivery.subscription_id == hook_id)
    if status is not None:
        q = q.where(EventDelivery.status == status)
    if cursor:
        last = await session.get(EventDelivery, cursor)
        if last is None or last.subscription_id != hook_id:  # another webhook's delivery is unknown here too
            raise InvalidInput(f"unknown cursor '{cursor}': start again without one")
        at = select(EventDelivery.created_at).where(EventDelivery.id == cursor).scalar_subquery()
        q = q.where(or_(EventDelivery.created_at < at, and_(EventDelivery.created_at == at, EventDelivery.id < cursor)))
    elif before is not None:
        q = q.where(EventDelivery.created_at < before)
    q = q.order_by(EventDelivery.created_at.desc(), EventDelivery.id.desc()).limit(limit + 1)
    rows, next_cursor = paging.page((await session.scalars(q)).all(), limit, lambda d: d.id)
    paging.next_link(request, response, next_cursor)
    return [_delivery(d) for d in rows]


@router.post(
    "/webhooks/{hook_id}/deliveries/{delivery_id}/redeliver", response_model=WebhookDeliveryOut, status_code=201
)
async def redeliver(
    hook_id: str, delivery_id: str, request: Request, session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> WebhookDeliveryOut:  # fmt: skip
    """Send a delivery's event again, now, as a new delivery with the same event `id`."""
    await _hook(session, user, hook_id)
    old = await session.get(EventDelivery, delivery_id)
    if old is None or old.subscription_id != hook_id:
        raise NotFound(f"delivery '{delivery_id}' not found")
    job: outbound.EventWebhookJob = request.app.state.event_webhooks
    row = job.redelivery(old)
    session.add(row)
    await session.commit()
    await job.deliver_now(row.id)
    note(request, target=f"webhook_id={hook_id}", delivery_id=delivery_id, event_id=old.event_id)
    return _delivery(await _reload(session, row.id))


async def _reload(session: AsyncSession, delivery_id: str) -> EventDelivery:
    row = await session.get(EventDelivery, delivery_id, populate_existing=True)
    assert row is not None
    return row
