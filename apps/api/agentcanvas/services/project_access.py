"""Access per project (E-10): who sees a project, and with what role.

A project's members (`project_member`) are people or SCIM groups, each with a role there: viewer, reviewer, builder
or admin. What they give depends on the organisation's setting `private_projects` (Settings > Organisation >
Security, off by default):

- **off (shared projects)**, as before: every member of the organisation sees every project with their organisation
  role. A project binding can only raise it there (an organisation viewer who builds one team's workflows).
- **on (private projects)**: organisation admins see every project as admin; anyone else sees only the projects
  they are bound to, directly or through a SCIM group, with the highest of those bindings as their role there. A
  project they are not bound to answers 404, like one of another organisation.

A binding may be above the person's organisation role: their organisation role governs the organisation's own pages
(members, settings, audit log, spending), the project role governs the project and everything in it. An API token
never does more than the role it was made with, in any project. Project admins manage their project's members and
spending caps; renaming or deleting a project, moving it between workspaces and sending its traces elsewhere stay the
organisation admins'.

The check is made once per request, in `api/deps.org_scope`, for every id a request names, so every route that takes
a project, workflow, deployment, conversation, run, dataset, file or secret is covered; lists without an id filter by
`visible_projects`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import ColumnElement, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import AppUser, Membership, Organization, Project, ProjectMember, ScimGroup, ScimGroupMember
from agentcanvas.db.repositories import has_signed_in
from agentcanvas.security import permissions
from agentcanvas.security.permissions import RoleDef

KEY = "private_projects"  # in `organization.settings`
ROLES = permissions.ROLES
RANK = permissions.RANK


def capped(perms: frozenset[str], role: str, token_role: str | None) -> frozenset[str]:
    """What an API token may do of `perms` (its owner's, with `role`): a token made with a lower role than theirs
    does no more than that role's built-in permissions; one made with their own role acts as them, custom role
    included."""
    if token_role and RANK.get(token_role, -1) < RANK.get(role, -1):
        return perms & permissions.builtin(token_role)
    return perms


def private(org_settings: dict[str, Any] | None) -> bool:
    return bool((org_settings or {}).get(KEY))


def stronger(a: str | None, b: str | None) -> str | None:
    if a is None or b is None:
        return a or b
    return a if RANK[a] >= RANK[b] else b


def weaker(a: str, b: str) -> str:
    return a if RANK[a] <= RANK[b] else b


@dataclass
class Access:
    """One person's access to the projects of one organisation."""

    member_role: str  # their organisation role (not lowered by an API token)
    private: bool
    bound: dict[str, str] = field(default_factory=dict)  # project id -> their highest binding there
    token_role: str | None = None  # an API token's own role: the most it may do anywhere
    # what the organisation role may do (a custom role's permissions, SEC-4); None: its built-in role's
    member_perms: frozenset[str] | None = None
    # project id -> what the bindings there give (all of them together); a project missing: its built-in role's
    bound_perms: dict[str, frozenset[str]] = field(default_factory=dict)
    # a token confined to some projects (SEC-5): it sees no other; None: no such limit
    only: frozenset[str] | None = None
    # a scoped token (SEC-5): it does no more than these permissions anywhere; None: not scoped
    scopes: frozenset[str] | None = None

    @property
    def sees_all(self) -> bool:
        return self.only is None and (not self.private or self.member_role == "admin")

    def role_in(self, project_id: str) -> str | None:
        """Their role in the project, None when they may not see it."""
        if self.only is not None and project_id not in self.only:
            return None
        role = self._role_in(project_id)
        if role is None:
            return None
        return weaker(role, self.token_role) if self.token_role else role

    def _role_in(self, project_id: str) -> str | None:
        own = self.bound.get(project_id)
        if self.member_role == "admin":
            return "admin"
        if self.private:
            return own
        return stronger(self.member_role, own)

    def permissions_in(self, project_id: str | None) -> frozenset[str] | None:
        """What they may do in the project (None: in the organisation itself), None when they may not see it. Like
        the role: an organisation admin's everywhere; with private projects, what the bindings give; otherwise the
        organisation role's and the bindings' together. An API token made with a lower role than theirs there does no
        more than that role (`capped`)."""
        own = self.member_perms if self.member_perms is not None else permissions.builtin(self.member_role)
        if project_id is None:
            return permissions.narrowed(capped(own, self.member_role, self.token_role), self.scopes)
        if self.only is not None and project_id not in self.only:
            return None
        role = self._role_in(project_id)
        if role is None:
            return None
        if self.member_role == "admin":
            perms = own
        else:
            here = self.bound_perms.get(project_id)
            if here is None and project_id in self.bound:
                here = permissions.builtin(self.bound[project_id])
            perms = (here or frozenset()) if self.private else own | (here or frozenset())
        return permissions.narrowed(capped(perms, role, self.token_role), self.scopes)

    def project_filter(self) -> ColumnElement[bool]:
        """A WHERE clause on `Project.id` keeping the projects they see."""
        if self.sees_all:
            return true()
        seen = None if not self.private or self.member_role == "admin" else set(self.bound)
        if self.only is not None:
            seen = set(self.only) if seen is None else seen & self.only
        return Project.id.in_(sorted(seen or ()))


async def bindings(session: AsyncSession, org_id: str, user_id: str) -> dict[str, str]:
    """Project id -> the highest role a person's bindings give them there (directly or through a SCIM group)."""
    return (await _bindings(session, org_id, user_id))[0]


async def _bindings(
    session: AsyncSession, org_id: str, user_id: str, defs: dict[str, RoleDef] | None = None
) -> tuple[dict[str, str], dict[str, frozenset[str]]]:
    """Project id -> the highest role a person's bindings give them there (directly or through a SCIM group), and,
    for the projects where a binding has a custom role, what all of them give together."""
    groups = (
        select(ScimGroupMember.group_id)
        .join(ScimGroup, ScimGroup.id == ScimGroupMember.group_id)
        .where(ScimGroupMember.user_id == user_id, ScimGroup.org_id == org_id)
    )
    q = (
        select(ProjectMember.project_id, ProjectMember.role, ProjectMember.custom_role)
        .join(Project, Project.id == ProjectMember.project_id)
        .where(Project.org_id == org_id, or_(ProjectMember.user_id == user_id, ProjectMember.group_id.in_(groups)))
    )
    out: dict[str, str] = {}
    perms: dict[str, frozenset[str]] = {}
    custom: set[str] = set()
    for project_id, role, key in (await session.execute(q)).all():
        out[project_id] = stronger(out.get(project_id), role) or role
        perms[project_id] = perms.get(project_id, frozenset()) | permissions.of(role, key, defs)
        if key:
            custom.add(project_id)
    return out, {p: perms[p] for p in custom}


async def is_private(session: AsyncSession, org_id: str) -> bool:
    return private(await session.scalar(select(Organization.settings).where(Organization.id == org_id)))


async def load(
    session: AsyncSession,
    org_id: str,
    user_id: str,
    member_role: str,
    token_role: str | None = None,
    private: bool | None = None,
    custom_role: str | None = None,
    defs: dict[str, RoleDef] | None = None,
    only: frozenset[str] | None = None,
    scopes: frozenset[str] | None = None,
) -> Access:
    """A person's access; an organisation admin's needs no lookup of their bindings. `private`: the organisation's
    setting, when the caller has read it already; `custom_role`: their organisation role's custom (or ready-made)
    role, and `defs` the organisation's custom roles (SEC-4). `only` and `scopes`: an API token's projects and
    permissions, when it is confined to some (SEC-5)."""
    if private is None:
        private = await is_private(session, org_id)
    own = permissions.of(member_role, custom_role, defs) if custom_role else None
    if member_role == "admin":
        return Access(member_role, private, token_role=token_role, member_perms=own, only=only, scopes=scopes)
    bound, bound_perms = await _bindings(session, org_id, user_id, defs)
    return Access(member_role, private, bound, token_role, own, bound_perms, only, scopes)


async def member_roles(session: AsyncSession, org_id: str, project_id: str) -> dict[str, str]:
    """User id -> role in the project, for every active member of the organisation who sees it (who may be told
    about, and decide, what waits there). Not someone invited who has not signed in yet."""
    found = await session.execute(
        select(Membership.user_id, Membership.role)
        .join(AppUser, AppUser.id == Membership.user_id)
        .where(Membership.org_id == org_id, Membership.accepted.is_(True), Membership.suspended.is_(False))
        .where(has_signed_in())
    )
    org_roles = dict(found.tuples().all())
    shared = not await is_private(session, org_id)
    bound: dict[str, str] = {}
    direct = await session.execute(
        select(ProjectMember.user_id, ProjectMember.role).where(
            ProjectMember.project_id == project_id, ProjectMember.user_id.is_not(None)
        )
    )
    via_groups = await session.execute(
        select(ScimGroupMember.user_id, ProjectMember.role)
        .join(ProjectMember, ProjectMember.group_id == ScimGroupMember.group_id)
        .where(ProjectMember.project_id == project_id)
    )
    for uid, role in [*direct.tuples().all(), *via_groups.tuples().all()]:
        if uid is not None:
            bound[uid] = stronger(bound.get(uid), role) or role
    out: dict[str, str] = {}
    for uid, org_role in org_roles.items():
        role = Access(org_role, not shared, {project_id: bound[uid]} if uid in bound else {}).role_in(project_id)
        if role is not None:
            out[uid] = role
    return out


def lowest(roles: Iterable[str]) -> str:
    return min(roles, key=RANK.__getitem__)
