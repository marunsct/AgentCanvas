"""Project secrets API (M5-T6): names only ever leave the server. A secret has a value for every environment, and
may have its own value in an environment (`?environment=prod`, DEV-2), which runs there use instead. A secret may
name where its value lives in a secret manager instead (`reference`, SEC-7b, services/secret_refs.py), and may have a
rotation reminder of its own (services/rotation.py)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.confined import may_change
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.repositories import ProjectRepo
from agentcanvas.ir.models import SECRET_NAME
from agentcanvas.services import rotation
from agentcanvas.services.environments import require_environment
from agentcanvas.services.secrets import UNSET, SecretService

router = APIRouter(prefix="/projects/{project_id}/secrets", tags=["secrets"])
NAME = Path(pattern=SECRET_NAME.pattern, description="a variable-safe name")


class SecretOut(BaseModel):
    name: str
    environment: str | None = Field(description="null: every environment's value; else that environment's own")
    created_at: datetime
    reference: str | None = Field(
        None, description="where the value is read from (vault://, azurekv://, awssm://, gcpsm://); null: stored here"
    )
    reference_error: str | None = Field(None, description="why this server could not read the reference last time")
    rotate_after_days: int | None = Field(None, description="its own rotation reminder; null: the organisation's")
    last_rotated_at: datetime | None = Field(None, description="when the value (or reference) was last set")
    rotation_due_at: datetime | None = Field(
        None, description="when it is due for rotation; null: no reminder (a reference is rotated at its provider)"
    )
    rotation_due: bool = Field(False, description="it is due for rotation now")


ENVIRONMENT = Query(
    None, pattern=r"^[a-z][a-z0-9-]{0,30}$",
    description="the environment whose own value this is (e.g. prod); left out: the value for every environment",
)  # fmt: skip


class SecretIn(BaseModel):
    """A value, or a reference to read it from; or neither, to change only the rotation reminder of a secret that is
    set."""

    value: str | None = Field(
        None, max_length=65536, description="at most 64 KB (a key, a token, a certificate or a JSON key file)"
    )
    reference: str | None = Field(
        None, max_length=1000,
        description="read the value from a secret manager instead: vault://<mount>/<path>#<field>, "
        "azurekv://<vault>/<name>, awssm://<region>/<name>[#<key>] or gcpsm://<project>/<secret>[#<key>], as far "
        "as the server allows (AGENTCANVAS_SECRET_REFS); it is read once when saved",
    )  # fmt: skip
    rotate_after_days: int | None = Field(
        None, ge=1, le=3650, description="remind to rotate it this many days after it is set; null: the organisation's"
    )


def service(request: Request, session: AsyncSession = Depends(get_session)) -> SecretService:
    return SecretService(session, request.app.state.keyring, getattr(request.app.state, "secret_refs", None))


@router.get("", response_model=list[SecretOut])
async def list_secrets(
    project_id: str, request: Request, svc: SecretService = Depends(service),
    session: AsyncSession = Depends(get_session), pages: paging.Pager = paging.pager(),
) -> list[SecretOut]:  # fmt: skip
    project = await ProjectRepo(session).require(project_id)
    days = await rotation.days_of_project(session, request.app.state.settings, project_id)
    refs, now = svc.refs, datetime.now(UTC)
    out = []
    for s in pages.window(await svc.names(project_id), lambda s: s.id):
        due_at = rotation.secret_due_at(s, days)
        error = refs.error(project.org_id, s.reference) if refs is not None and s.reference else None
        out.append(
            SecretOut(
                name=s.name, environment=s.environment, created_at=s.created_at, reference=s.reference,
                reference_error=error, rotate_after_days=s.rotate_after_days, last_rotated_at=s.last_rotated_at,
                rotation_due_at=due_at, rotation_due=due_at is not None and rotation.aware(due_at) <= now,
            )
        )  # fmt: skip
    return out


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
    may_change(user, environment)  # a token confined to some environments: only their own values
    await ProjectRepo(session).require(project_id)
    if environment is not None:
        await require_environment(session, user.org_id, environment)
    days = body.rotate_after_days if "rotate_after_days" in body.model_fields_set else UNSET
    await svc.put(project_id, name, body.value, user.id, environment, reference=body.reference, rotate_after_days=days)
    kind = "reference" if body.reference is not None else "value" if body.value is not None else "reminder"
    where = {"reference": body.reference.strip()} if body.reference else {}  # where, never a value
    note(request, environment=environment or "every", kind=kind, **where)
    await request.app.state.secrets.refresh(project_id)  # runs here see it right away, other instances soon
    return Response(status_code=204)


@router.delete("/{name}", status_code=204)
async def delete_secret(
    project_id: str,
    request: Request,
    name: str = NAME,
    environment: str | None = ENVIRONMENT,
    svc: SecretService = Depends(service),
    user: CurrentUser = Depends(current_user),
) -> Response:
    may_change(user, environment)
    await svc.delete(project_id, name, environment)
    note(request, environment=environment or "every")
    await request.app.state.secrets.refresh(project_id)
    return Response(status_code=204)
