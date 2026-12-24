"""Project variables API (DEV-2): plain settings that differ between environments, referred to as
{"$var": "NAME"}. Everyone in the project sees them; builders set and delete them. A variable has a value for every
environment, and may have its own value in an environment (`?environment=prod`), which runs there use instead."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.confined import may_change
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import AppUser
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.ir.models import SECRET_NAME
from agentcanvas.services.environments import require_environment
from agentcanvas.services.variables import MAX_VALUE, VariableService

router = APIRouter(prefix="/projects/{project_id}/variables", tags=["variables"])
NAME = Path(pattern=SECRET_NAME.pattern, description="an UPPER_SNAKE_CASE name, e.g. CRM_URL")
ENVIRONMENT = Query(
    None, pattern=r"^[a-z][a-z0-9-]{0,30}$",
    description="the environment whose own value this is (e.g. prod); left out: the value for every environment",
)  # fmt: skip


class VariableOut(BaseModel):
    name: str
    environment: str | None = Field(description="null: every environment's value; else that environment's own")
    value: str
    updated_at: datetime


class VariableIn(BaseModel):
    value: str = Field(max_length=MAX_VALUE, description="shown to everyone in the project: no keys or passwords")


@router.get("", response_model=list[VariableOut])
async def list_variables(
    project_id: str, session: AsyncSession = Depends(get_session), pages: paging.Pager = paging.pager()
) -> list[VariableOut]:
    """The project's variables: each value for every environment and each environment's own, by name."""
    await ProjectRepo(session).require(project_id)
    rows = await VariableService(session).list(project_id)
    return [
        VariableOut(name=r.name, environment=r.environment, value=r.value, updated_at=r.updated_at)
        for r in pages.window(rows, lambda r: r.id)
    ]


@router.put("/{name}", response_model=VariableOut)
async def put_variable(
    project_id: str,
    body: VariableIn,
    request: Request,
    name: str = NAME,
    environment: str | None = ENVIRONMENT,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> VariableOut:
    """Set a variable's value for every environment, or (with `environment`) that environment's own."""
    may_change(user, environment)  # a token confined to some environments: only their own values
    await ProjectRepo(session).require(project_id)
    environment = await require_environment(session, user.org_id, environment)
    by = user.id if await session.get(AppUser, user.id) else None
    row = await VariableService(session).put(project_id, name, body.value, by, environment)
    await request.app.state.secrets.refresh(project_id)  # runs here see it right away, other instances soon
    note(request, environment=environment or "every")
    return VariableOut(name=row.name, environment=row.environment, value=row.value, updated_at=row.updated_at)


@router.delete("/{name}", status_code=204)
async def delete_variable(
    project_id: str,
    request: Request,
    name: str = NAME,
    environment: str | None = ENVIRONMENT,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Delete a variable's value for every environment, or (with `environment`) that environment's own."""
    may_change(user, environment)
    await VariableService(session).delete(project_id, name, environment)
    await request.app.state.secrets.refresh(project_id)
    note(request, environment=environment or "every")
    return Response(status_code=204)
