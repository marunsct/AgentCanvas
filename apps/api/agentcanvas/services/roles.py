"""An organisation's roles (SEC-4, Settings > Organisation > Roles): the built-in and ready-made ones, its own custom
roles, and who may give which role to whom.

A custom role is a built-in base role plus the permissions it grants, minus those it denies
(`security/permissions.py`). Its key is what members and project bindings name in `custom_role`; their `role` keeps
the base, so everything that compares roles by rank keeps working.

**No escalation.** Nobody hands out more than they have: defining or changing a role, or giving one to someone
(or changing the role of someone who has one), needs every permission that role has, and a base no higher than one's
own. An organisation admin has every permission, so for them nothing changes. Some permissions are never granted
below admin (`permissions.ADMIN_ONLY`). A role still in use cannot be deleted: its members would silently get their
base role's permissions, which may be more than the role allowed.

**Separation of duties.** With `separate_publish` on (Settings > Organisation > Security), whoever may build in a
project may not publish there (`permissions.separated`): a publisher, or an admin, releases what builders made.
It composes with `approve_own_runs` (nobody approves a run they started) and the environments' release rules.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Membership, OrgRole, Project, ProjectMember
from agentcanvas.errors import Conflict, Forbidden, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.security import permissions
from agentcanvas.security.permissions import READY_MADE, RESERVED, ROLES, RoleDef

SEPARATE_PUBLISH = "separate_publish"  # in `organization.settings`
KEY = re.compile(r"^[a-z][a-z0-9_-]{1,39}$")
MAX_ROLES = 50


def separate_publish(org_settings: dict[str, Any] | None) -> bool:
    return bool((org_settings or {}).get(SEPARATE_PUBLISH))


def is_custom(key: str | None) -> bool:
    """`key` names an organisation's own role (not a built-in or ready-made one)."""
    return bool(key) and key not in RESERVED


def as_def(row: OrgRole) -> RoleDef:
    known = set(permissions.PERMISSIONS)
    return RoleDef(
        row.key, row.name, row.base, frozenset(g for g in row.grants or [] if g in known),
        frozenset(d for d in row.denies or [] if d in known), row.description or "",
    )  # fmt: skip


async def definitions(session: AsyncSession, org_id: str) -> dict[str, RoleDef]:
    """The organisation's own roles, by key."""
    rows = await session.scalars(select(OrgRole).where(OrgRole.org_id == org_id))
    return {r.key: as_def(r) for r in rows}


@dataclass(frozen=True)
class Resolved:
    """A role as given to someone: its built-in base, the custom or ready-made key (None for a built-in role), and
    what it allows."""

    base: str
    key: str | None
    permissions: frozenset[str]

    @property
    def name(self) -> str:
        return self.key or self.base


async def resolve(session: AsyncSession, org_id: str, role: str) -> Resolved:
    """The role named `role` in the organisation: built-in, ready-made or its own (InvalidInput when none is)."""
    if role in ROLES:
        return Resolved(role, None, permissions.builtin(role))
    found = READY_MADE.get(role) or (await definitions(session, org_id)).get(role)
    if found is None:
        raise InvalidInput(f"there is no role '{role}': choose one of Settings > Organisation > Roles")
    return Resolved(found.base, found.key, found.permissions)


def current(base: str, key: str | None, defs: dict[str, RoleDef]) -> Resolved:
    """The role someone has now (a key on another base, or gone, counts as the base)."""
    found = permissions.definition(key, defs)
    if found is None or found.base != base:
        return Resolved(base, None, permissions.builtin(base))
    return Resolved(base, found.key, found.permissions)


def check_within(have: frozenset[str], base: str, other: Resolved, what: str) -> None:
    """Refuse handing out (or acting on someone with) a role that can do more than the caller: they need every
    permission it has, and a base no higher than their own."""
    missing = sorted(other.permissions - have)
    if missing or permissions.RANK[other.base] > permissions.RANK.get(base, -1):
        above = f": its base '{other.base}' is above yours"
        detail = f": it has {', '.join(missing)}, which you do not" if missing else above
        raise Forbidden(f"you cannot {what} the role '{other.name}'{detail}")


# ------------------------------------------------------------------------------------------------- CRUD ----
def _clean(grants: Iterable[str], denies: Iterable[str], base: str) -> tuple[list[str], list[str]]:
    grants, denies = sorted(set(grants)), sorted(set(denies))
    if problems := permissions.check_definition(base, grants, denies):
        raise InvalidInput("; ".join(problems))
    if both := sorted(set(grants) & set(denies)):
        raise InvalidInput("a permission is granted or denied, not both: " + ", ".join(both))
    have = permissions.builtin(base)
    # keep only what changes something: a grant the base has already, or a denial it does not have, is dropped
    return [g for g in grants if g not in have], [d for d in denies if d in have]


async def create(
    session: AsyncSession, org_id: str, *, key: str, name: str, description: str, base: str,
    grants: Iterable[str], denies: Iterable[str], by: str,
) -> OrgRole:  # fmt: skip
    if not KEY.match(key):
        raise InvalidInput("a role's key is 2 to 40 lowercase letters, digits, - or _, starting with a letter")
    if key in RESERVED:
        raise Conflict(f"'{key}' is a built-in role: choose another key")
    count = await session.scalar(select(func.count()).select_from(OrgRole).where(OrgRole.org_id == org_id))
    if (count or 0) >= MAX_ROLES:
        raise Conflict(f"an organisation has at most {MAX_ROLES} roles of its own")
    if await session.scalar(select(OrgRole.id).where(OrgRole.org_id == org_id, OrgRole.key == key)):
        raise Conflict(f"the organisation has a role '{key}' already")
    kept_grants, kept_denies = _clean(grants, denies, base)
    row = OrgRole(
        id=new_id("orl"), org_id=org_id, key=key, name=name.strip() or key, description=description.strip(), base=base,
        grants=kept_grants, denies=kept_denies, created_by=by,
    )  # fmt: skip
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def require(session: AsyncSession, org_id: str, key: str) -> OrgRole:
    row = await session.scalar(select(OrgRole).where(OrgRole.org_id == org_id, OrgRole.key == key))
    if row is None:
        if key in RESERVED:
            raise Conflict(f"'{key}' is a built-in role: it cannot be changed or deleted")
        raise NotFound(f"role '{key}' not found")
    return row


async def update(
    session: AsyncSession, row: OrgRole, *, name: str | None, description: str | None, grants: Iterable[str],
    denies: Iterable[str],
) -> OrgRole:  # fmt: skip
    """Change a role's name, description and permissions (its base stays: its members' rank would change)."""
    row.grants, row.denies = _clean(grants, denies, row.base)
    if name is not None:
        row.name = name.strip() or row.key
    if description is not None:
        row.description = description.strip()
    await session.commit()
    await session.refresh(row)
    return row


async def uses(session: AsyncSession, org_id: str, key: str) -> tuple[int, int]:
    """How many members, and how many project bindings, have the role."""
    members = await session.scalar(
        select(func.count()).select_from(Membership).where(Membership.org_id == org_id, Membership.custom_role == key)
    )
    bindings = await session.scalar(
        select(func.count())
        .select_from(ProjectMember)
        .join(Project, Project.id == ProjectMember.project_id)
        .where(Project.org_id == org_id, ProjectMember.custom_role == key)
    )
    return int(members or 0), int(bindings or 0)


async def counts(session: AsyncSession, org_id: str) -> dict[str, int]:
    """Role key (built-in, ready-made or custom) -> how many members have it in the organisation."""
    rows = await session.execute(
        select(Membership.role, Membership.custom_role, func.count())
        .where(Membership.org_id == org_id)
        .group_by(Membership.role, Membership.custom_role)
    )
    out: dict[str, int] = {}
    for base, key, n in rows.all():
        out[key or base] = out.get(key or base, 0) + int(n)
    return out


async def delete(session: AsyncSession, row: OrgRole) -> None:
    members, bindings = await uses(session, row.org_id, row.key)
    if members or bindings:
        raise Conflict(
            f"the role '{row.key}' is in use ({members} members, {bindings} project bindings): give them another "
            "role first"
        )
    await session.delete(row)
    await session.commit()
