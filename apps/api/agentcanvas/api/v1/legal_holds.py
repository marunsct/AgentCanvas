"""Legal holds (SEC-6a, `services/legal_holds.py`): keep data from retention, erasure and deletion while a legal matter
is open. Needs the `legal.hold` permission (admins, or a custom role given it); placing and releasing are audited."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import LegalHold
from agentcanvas.db.repositories import ScopeRepo
from agentcanvas.errors import NotFound
from agentcanvas.services import legal_holds
from agentcanvas.services.data_subjects import is_or_was_member

router = APIRouter(prefix="/org", tags=["organisation"])
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class LegalHoldIn(BaseModel):
    scope: legal_holds.Scope = Field(
        description="org: everything in the organisation; project, workflow, deployment: what it holds; user: a "
        "member's (or a former member's) data; end_user: a deployment end user's, by the `user_id` the deployment "
        "API was sent, in every deployment"
    )
    target_id: str | None = Field(
        None, min_length=1, max_length=500, description="what is held: its id (none for the organisation)"
    )
    reason: Reason = Field(description="the matter, for the audit log and whoever reads the list")

    @model_validator(mode="after")
    def _target(self) -> LegalHoldIn:
        if (self.scope == "org") != (self.target_id is None):
            raise ValueError("name a target_id for every scope but org, and none for org")
        return self


class ReleaseIn(BaseModel):
    reason: Reason = Field(description="why the hold ends (the matter closed, say), for the audit log")


class LegalHoldOut(BaseModel):
    id: str
    scope: legal_holds.Scope
    target_id: str | None
    reason: str
    created_by: str | None
    created_at: datetime
    released_at: datetime | None
    released_by: str | None
    release_reason: str | None


class LegalHoldPage(BaseModel):
    items: list[LegalHoldOut]
    next_cursor: str | None


def _out(row: object) -> LegalHoldOut:
    return LegalHoldOut.model_validate(row, from_attributes=True)


async def _check_target(session: AsyncSession, org_id: str, body: LegalHoldIn) -> None:
    """The project, workflow, deployment or member a hold names must be the organisation's (404 like a missing one).
    An end user's id is the deployment caller's own: it cannot be looked up."""
    target = body.target_id or ""
    if body.scope in ("project", "workflow", "deployment"):
        if await ScopeRepo(session).org_of(body.scope, target) != org_id:
            raise NotFound(f"{body.scope} '{target}' not found")
    elif body.scope == "user" and not await is_or_was_member(session, org_id, target):
        raise NotFound(f"user '{target}' is not a member")


@router.get("/legal-holds", response_model=LegalHoldPage)
async def list_legal_holds(
    released: bool = Query(False, description="also the holds released before"),
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = paging.cursor_query(),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> LegalHoldPage:
    """The organisation's legal holds in force (with `released`, those released before too), newest first."""
    await paging.check_cursor(session, cursor, LegalHold.id == cursor, LegalHold.org_id == user.org_id)
    rows = await legal_holds.list_holds(session, user.org_id, released=released, after=cursor, limit=limit + 1)
    kept, next_cursor = paging.page(rows, limit, lambda r: r.id)
    return LegalHoldPage(items=[_out(r) for r in kept], next_cursor=next_cursor)


@router.post("/legal-holds", response_model=LegalHoldOut, status_code=201)
async def create_legal_hold(
    body: LegalHoldIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> LegalHoldOut:
    """Place a legal hold: from now on retention, data-subject erasure and deletions leave what it covers alone, until
    it is released. Holding the organisation (or anything in it) also keeps the organisation from being deleted, and
    stops a deletion already scheduled. Audited with its reason."""
    await _check_target(session, user.org_id, body)
    row = await legal_holds.place(session, user.org_id, body.scope, body.target_id, body.reason, user.id)
    target = "org_id=" + user.org_id if body.scope == "org" else f"{body.scope}={body.target_id}"
    if body.scope == "end_user":  # as erasures name end users in the log: by a hash of their id
        from agentcanvas.api.v1.org import end_user_ref

        target = end_user_ref(body.target_id or "")
    note(request, target=target, reason=body.reason, legal_hold_id=row.id, scope=body.scope)
    return _out(row)


@router.post("/legal-holds/{legal_hold_id}/release", response_model=LegalHoldOut)
async def release_legal_hold(
    legal_hold_id: str,
    body: ReleaseIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> LegalHoldOut:
    """Release a legal hold: what only it kept follows retention again, and may be erased or deleted. Releasing one
    already released changes nothing. Audited with its reason."""
    row = await legal_holds.release(session, user.org_id, legal_hold_id, user.id, body.reason)
    note(request, target=f"legal_hold_id={row.id}", reason=body.reason, scope=row.scope)
    return _out(row)
