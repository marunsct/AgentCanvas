"""Project secrets API (M5-T6): names only ever leave the server. A secret has a value for every environment, and
may have its own value in an environment (`?environment=prod`, DEV-2), which runs there use instead."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.ir.models import SECRET_NAME
from agentcanvas.services.environments import require_environment
from agentcanvas.services.secrets import SecretService

router = APIRouter(prefix="/projects/{project_id}/secrets", tags=["secrets"])
NAME = Path(pattern=SECRET_NAME.pattern, description="a variable-safe name")


class SecretOut(BaseModel):
    name: str
    environment: str | None = Field(description="null: every environment's value; else that environment's own")
    created_at: datetime


ENVIRONMENT = Query(
    None, pattern=r"^[a-z][a-z0-9-]{0,30}$",
    description="the environment whose own value this is (e.g. prod); left out: the value for every environment",
)  # fmt: skip


class SecretIn(BaseModel):
    value: str = Field(max_length=65536, description="at most 64 KB (a key, a token, a certificate or a JSON key file)")


def service(request: Request, session: AsyncSession = Depends(get_session)) -> SecretService:
    return SecretService(session, request.app.state.keyring)


@router.get("", response_model=list[SecretOut])
async def list_secrets(
    project_id: str, svc: SecretService = Depends(service), session: AsyncSession = Depends(get_session)
) -> list[SecretOut]:
    await ProjectRepo(session).require(project_id)
    return [
        SecretOut(name=s.name, environment=s.environment, created_at=s.created_at) for s in await svc.names(project_id)
    ]


@router.put("/{name}", status_code=204)
async def put_secret(
    project_id: str,
    body: SecretIn,
    request: Request,
    name: str = NAME,
    environment: str | None = ENVIRONMENT,
    svc: SecretService = Depends(service),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    await ProjectRepo(session).require(project_id)
    if environment is not None:
        await require_environment(session, user.org_id, environment)
    await svc.put(project_id, name, body.value, user.id, environment)
    note(request, environment=environment or "every")
    await request.app.state.secrets.refresh(project_id)  # runs here see it right away, other instances soon
    return Response(status_code=204)


@router.delete("/{name}", status_code=204)
async def delete_secret(
    project_id: str,
    request: Request,
    name: str = NAME,
    environment: str | None = ENVIRONMENT,
    svc: SecretService = Depends(service),
) -> Response:
    await svc.delete(project_id, name, environment)
    note(request, environment=environment or "every")
    await request.app.state.secrets.refresh(project_id)
    return Response(status_code=204)
