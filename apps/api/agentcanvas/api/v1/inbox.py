"""The Inbox beyond one item at a time: whether you are told when something waits (N5).

An organisation's admin chooses its channels (Settings > Organisation > Notifications); a person who may decide turns
on their own e-mail with `approval_email` in `PUT /v1/me/preferences`, whatever the organisation chose.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.deps import CurrentUser, current_user, get_session, get_settings_dep, org_permissions
from agentcanvas.db.models import AppUser, OrgNotifier
from agentcanvas.services import notifier
from agentcanvas.settings import Settings

router = APIRouter(tags=["inbox"])


class InboxNotices(BaseModel):
    mail: bool = Field(description="the server can send e-mail")
    organisation: list[str] = Field(description="where the organisation sends what waits: email, slack, teams, webhook")
    mine: bool = Field(description="you asked for an e-mail yourself")
    address: str | None = Field(description="where your own e-mail goes; none: your account has no address")
    may_set_organisation: bool = Field(description="you may change where the organisation sends it")


@router.get("/inbox/notices", response_model=InboxNotices)
async def inbox_notices(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    user: CurrentUser = Depends(current_user),
) -> InboxNotices:
    """Whether anybody is told when something waits for you: by the organisation, or because you asked."""
    smtp = notifier.smtp_ready(settings)
    row = await session.get(OrgNotifier, user.org_id)
    me = await session.get(AppUser, user.id)
    return InboxNotices(
        mail=smtp, organisation=notifier.channels_on(row, smtp) if row else [],
        mine=bool(((me.preferences if me else None) or {}).get("approval_email")),
        address=(me.email or None) if me else None,
        may_set_organisation="org.settings" in await org_permissions(request, session, user),
    )  # fmt: skip
