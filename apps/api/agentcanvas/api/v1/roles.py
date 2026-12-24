"""Permissions and roles (SEC-4): the permissions there are, the organisation's roles, and its own custom roles.

Everyone who reads the organisation sees its roles; defining them needs `members.manage`, and nobody defines or
changes a role that can do more than they can (`services/roles.py`)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session, org_roles, own_permissions, refuse_token
from agentcanvas.security import permissions
from agentcanvas.security.permissions import PERMISSIONS, READY_MADE, ROLES, RoleDef
from agentcanvas.services import roles

router = APIRouter(prefix="/org", tags=["organisation"])
Base = Literal["admin", "builder", "reviewer", "viewer", "user"]
PermissionKey = Annotated[str, StringConstraints(min_length=1, max_length=40)]
BUILTIN_NAMES = {
    "user": ("User", "runs the apps shared with them; sees nothing else"),
    "viewer": ("Viewer", "reads everything, changes nothing"),
    "reviewer": ("Reviewer", "reads, and decides inbox items and releases"),
    "builder": ("Builder", "builds, runs and publishes"),
    "admin": ("Admin", "everything, members and settings included"),
}


class PermissionOut(BaseModel):
    key: str
    label: str
    description: str
    level: Base = Field(description="the weakest built-in role that has it")
    admin_only: bool = Field(description="never granted to a role below admin")


class RoleOut(BaseModel):
    key: str = Field(description="what a member's or project binding's role names")
    name: str
    description: str
    kind: Literal["builtin", "ready_made", "custom"]
    base: Base = Field(description="the built-in role it builds on: its rank wherever roles are compared")
    grants: list[str] = Field(description="permissions it has beyond its base")
    denies: list[str] = Field(description="permissions of its base it does not have")
    permissions: list[str] = Field(description="everything it may do")
    members: int = Field(0, description="members of the organisation who have it")


class RoleIn(BaseModel):
    key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)] = Field(
        description="lowercase letters, digits, - and _; members and bindings name the role by it"
    )
    name: Annotated[str, StringConstraints(max_length=100)]
    description: Annotated[str, StringConstraints(max_length=500)] = ""
    base: Base
    grants: list[PermissionKey] = Field(default_factory=list, max_length=len(PERMISSIONS))
    denies: list[PermissionKey] = Field(default_factory=list, max_length=len(PERMISSIONS))


class RoleChange(BaseModel):
    name: Annotated[str, StringConstraints(max_length=100)] | None = None
    description: Annotated[str, StringConstraints(max_length=500)] | None = None
    grants: list[PermissionKey] = Field(default_factory=list, max_length=len(PERMISSIONS))
    denies: list[PermissionKey] = Field(default_factory=list, max_length=len(PERMISSIONS))


def _role(d: RoleDef, kind: Literal["builtin", "ready_made", "custom"], members: int = 0) -> RoleOut:
    return RoleOut(
        key=d.key, name=d.name, description=d.description, kind=kind, base=d.base,  # type: ignore[arg-type]
        grants=sorted(d.grants), denies=sorted(d.denies), permissions=sorted(d.permissions), members=members,
    )  # fmt: skip


def _builtin(role: str) -> RoleDef:
    name, description = BUILTIN_NAMES[role]
    return RoleDef(role, name, role, description=description)


@router.get("/permissions", response_model=list[PermissionOut])
async def list_permissions() -> list[PermissionOut]:
    """Every permission a role may have, weakest level first."""
    found = sorted(PERMISSIONS.values(), key=lambda p: permissions.RANK[p.level])
    return [_permission(p) for p in found]


def _permission(p: permissions.Permission) -> PermissionOut:
    return PermissionOut(
        key=p.key, label=p.label, description=p.description, level=p.level,  # type: ignore[arg-type]
        admin_only=p.key in permissions.ADMIN_ONLY,
    )  # fmt: skip


@router.get("/roles", response_model=list[RoleOut])
async def list_roles(
    request: Request, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> list[RoleOut]:
    """The roles a member or project binding may have: the five built-in ones, the ready-made auditor and
    publisher, then the organisation's own."""
    counts = await roles.counts(session, user.org_id)
    out = [_role(_builtin(r), "builtin", counts.get(r, 0)) for r in ROLES]
    out += [_role(d, "ready_made", counts.get(k, 0)) for k, d in READY_MADE.items()]
    defs = await roles.definitions(session, user.org_id)
    out += [_role(d, "custom", counts.get(k, 0)) for k, d in sorted(defs.items(), key=lambda kv: kv[1].name.lower())]
    return out


@router.post("/roles", response_model=RoleOut, status_code=201)
async def create_role(
    body: RoleIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> RoleOut:
    """Define a role: a built-in base, plus the permissions it grants, minus those it denies. Nobody defines a role
    that can do more than they can."""
    refuse_token(user, "define roles")
    have, base = await own_permissions(request, session, user)
    wanted = RoleDef(body.key, body.name, body.base, frozenset(body.grants), frozenset(body.denies))
    if not permissions.check_definition(body.base, body.grants, body.denies):
        roles.check_within(have, base, roles.Resolved(body.base, body.key, wanted.permissions), "define")
    row = await roles.create(
        session, user.org_id, key=body.key, name=body.name, description=body.description, base=body.base,
        grants=body.grants, denies=body.denies, by=user.id,
    )  # fmt: skip
    note(request, target=f"role={row.key}", base=row.base, grants=row.grants, denies=row.denies)
    return _role((await roles.definitions(session, user.org_id))[row.key], "custom")


@router.put("/roles/{role_key}", response_model=RoleOut)
async def update_role(
    role_key: str,
    body: RoleChange,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> RoleOut:
    """Change a role's name, description and permissions; its base stays. Its members get the change at once."""
    refuse_token(user, "change roles")
    row = await roles.require(session, user.org_id, role_key)
    have, base = await own_permissions(request, session, user)
    before = (await org_roles(request, session, user.org_id)).get(row.key) or roles.as_def(row)
    roles.check_within(have, base, roles.Resolved(row.base, row.key, before.permissions), "change")
    after = RoleDef(row.key, row.name, row.base, frozenset(body.grants), frozenset(body.denies))
    if not permissions.check_definition(row.base, body.grants, body.denies):
        changed = roles.Resolved(row.base, row.key, after.permissions)
        roles.check_within(have, base, changed, "give these permissions to")
    was = {"grants": list(row.grants or []), "denies": list(row.denies or [])}
    row = await roles.update(
        session, row, name=body.name, description=body.description, grants=body.grants, denies=body.denies
    )
    note(request, target=f"role={row.key}", grants=row.grants, denies=row.denies, before=was)
    members, _ = await roles.uses(session, user.org_id, row.key)
    return _role(roles.as_def(row), "custom", members)


@router.delete("/roles/{role_key}", status_code=204)
async def delete_role(
    role_key: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """Delete a role nobody has (409 while a member or a project binding has it)."""
    refuse_token(user, "delete roles")
    row = await roles.require(session, user.org_id, role_key)
    have, base = await own_permissions(request, session, user)
    roles.check_within(have, base, roles.Resolved(row.base, row.key, roles.as_def(row).permissions), "delete")
    await roles.delete(session, row)
    note(request, target=f"role={role_key}")
    return Response(status_code=204)
