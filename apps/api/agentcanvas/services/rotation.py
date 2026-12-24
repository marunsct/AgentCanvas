"""Rotation reminders (SEC-7b): which stored credentials are older than an organisation wants them to be.

`rotation_reminder_days` (the server's `AGENTCANVAS_ROTATION_REMINDER_DAYS`, which an organisation may change; 0, the
default, is no reminders) applies to project secrets with a stored value, API tokens (people's and service
accounts') and deployment keys. A secret may have its own period (`Secret.rotate_after_days`), counted from when its
value was last set. A secret read from a secret manager (`Secret.reference`) is rotated there and gets no reminder;
neither do revoked or expired tokens and keys.

The reminders are shown where the credentials are (Settings > Secrets marks a secret due; Settings > Organisation >
Security lists everything due), and each project's weekly run digest names what is due in it. Nothing is rotated or
revoked here: a reminder only says so. Names only, never a value.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import (
    AppUser,
    Deployment,
    DeploymentKey,
    Organization,
    PersonalToken,
    Project,
    Secret,
    WorkflowRow,
)
from agentcanvas.services import org_settings
from agentcanvas.settings import Settings

LIMIT = 500  # items of each kind one list holds


def org_days(server: Settings, org: Organization | None) -> int:
    """The organisation's `rotation_reminder_days` (0: no reminders)."""
    return int(org_settings.effective(server, org.settings if org else None).get("rotation_reminder_days") or 0)


async def days_of_project(session: AsyncSession, server: Settings, project_id: str) -> int:
    org_id = await session.scalar(select(Project.org_id).where(Project.id == project_id))
    return org_days(server, await session.get(Organization, org_id) if org_id else None)


def secret_due_at(row: Secret, days: int) -> datetime | None:
    """When the secret is due for rotation (None: no reminder): its own period or the organisation's, after it was
    last set. A reference is rotated at its secret manager."""
    if row.reference is not None:
        return None
    period = row.rotate_after_days or days
    if not period:
        return None
    return aware(row.last_rotated_at or row.created_at) + timedelta(days=period)


def aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


async def due(
    session: AsyncSession, server: Settings, org_id: str, now: datetime | None = None, project_id: str | None = None
) -> list[dict[str, Any]]:
    """What is due for rotation in the organisation (or one project: its secrets and deployment keys), oldest first:
    `kind` secret | token | deployment_key, its name and where it is, `since` (set or made) and `due_at`."""
    now = now or datetime.now(UTC)
    days = org_days(server, await session.get(Organization, org_id))
    out: list[dict[str, Any]] = []
    q = (
        select(Secret, Project.name)
        .join(Project, Project.id == Secret.project_id)
        .where(Project.org_id == org_id, Secret.reference.is_(None))
        .order_by(Secret.created_at)
        .limit(LIMIT * 4)
    )
    if project_id is not None:
        q = q.where(Secret.project_id == project_id)
    if days == 0:  # only the secrets with a period of their own can be due
        q = q.where(Secret.rotate_after_days.is_not(None))
    for row, project_name in (await session.execute(q)).all():
        at = secret_due_at(row, days)
        if at is not None and aware(at) <= now:
            out.append({
                "kind": "secret", "id": row.id, "name": row.name, "project_id": row.project_id,
                "project_name": project_name, "environment": row.environment,
                "since": aware(row.last_rotated_at or row.created_at), "due_at": aware(at),
            })  # fmt: skip
    if days > 0:
        before = now - timedelta(days=days)
        live = or_(DeploymentKey.expires_at.is_(None), DeploymentKey.expires_at > now)
        q2 = (
            select(DeploymentKey, Deployment.environment, WorkflowRow.project_id, Project.name, WorkflowRow.name)
            .join(Deployment, Deployment.id == DeploymentKey.deployment_id)
            .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
            .join(Project, Project.id == WorkflowRow.project_id)
            .where(Project.org_id == org_id, DeploymentKey.revoked_at.is_(None), live,
                   DeploymentKey.created_at <= before)
            .order_by(DeploymentKey.created_at)
            .limit(LIMIT)
        )  # fmt: skip
        if project_id is not None:
            q2 = q2.where(WorkflowRow.project_id == project_id)
        for key, env, pid, project_name, workflow_name in (await session.execute(q2)).all():
            out.append({
                "kind": "deployment_key", "id": key.id, "name": key.name, "project_id": pid,
                "project_name": project_name, "environment": env, "deployment_id": key.deployment_id,
                "workflow_name": workflow_name, "since": aware(key.created_at),
                "due_at": aware(key.created_at) + timedelta(days=days),
            })  # fmt: skip
        if project_id is None:
            alive = or_(PersonalToken.expires_at.is_(None), PersonalToken.expires_at > now)
            q3 = (
                select(PersonalToken, AppUser.email)
                .join(AppUser, AppUser.id == PersonalToken.user_id)
                .where(PersonalToken.org_id == org_id, PersonalToken.revoked_at.is_(None), alive,
                       PersonalToken.created_at <= before)
                .order_by(PersonalToken.created_at)
                .limit(LIMIT)
            )  # fmt: skip
            for token, email in (await session.execute(q3)).all():
                out.append({
                    "kind": "token", "id": token.id, "name": token.name, "prefix": token.prefix,
                    "user_id": token.user_id, "email": email,
                    "service_account_id": getattr(token, "service_account_id", None),
                    "since": aware(token.created_at), "due_at": aware(token.created_at) + timedelta(days=days),
                })  # fmt: skip
    out.sort(key=lambda item: item["due_at"])
    return out
