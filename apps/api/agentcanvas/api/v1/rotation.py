"""What is due for rotation in the organisation (SEC-7b, services/rotation.py): project secrets with a stored value,
API tokens and deployment keys older than the organisation's `rotation_reminder_days` (or a secret's own period).
Admins only, like everyone's tokens (`deps.required_role`); names and dates, never a value."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import Organization
from agentcanvas.services import rotation

router = APIRouter(prefix="/org", tags=["organisation"])


class RotationItem(BaseModel):
    kind: Literal["secret", "token", "deployment_key"]
    id: str
    name: str
    since: datetime = Field(description="when it was set (a secret) or made (a token, a key)")
    due_at: datetime
    project_id: str | None = None
    project_name: str | None = None
    environment: str | None = Field(None, description="a secret's environment (null: every one), a key's deployment's")
    deployment_id: str | None = None
    workflow_name: str | None = None
    prefix: str | None = Field(None, description="a token's first characters")
    user_id: str | None = None
    email: str | None = Field(None, description="whose token it is")
    service_account_id: str | None = None


class RotationOut(BaseModel):
    days: int = Field(description="the organisation's rotation_reminder_days (0: no reminders but secrets' own)")
    items: list[RotationItem]


@router.get("/rotation", response_model=RotationOut)
async def rotation_due(
    request: Request, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> RotationOut:
    settings = request.app.state.settings
    days = rotation.org_days(settings, await session.get(Organization, user.org_id))
    items = await rotation.due(session, settings, user.org_id)
    return RotationOut(days=days, items=[RotationItem(**item) for item in items])
