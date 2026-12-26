"""Environment names for a project's values (DEV-2): secrets, variables and connections may have their own value in
one of the organisation's environments."""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Deployment, Organization, Project, WorkflowRow
from agentcanvas.errors import InvalidInput
from agentcanvas.services.secrets import check_environment
from agentcanvas.validation.policies import DRAFT

DEFAULT_ENVIRONMENTS = ["dev", "staging", "prod"]  # offered while an organisation keeps no list of its own


async def require_environment(session: AsyncSession, org_id: str, environment: str | None) -> str | None:
    """None (every environment), or an environment of the organisation's list when it keeps one (any well-formed
    name otherwise, as publishing allows); raises InvalidInput."""
    environment = check_environment(environment)
    if environment is None:
        return None
    org = await session.get(Organization, org_id)
    if org is not None and org.environments and environment not in org.environments:
        raise InvalidInput(
            f"'{environment}' is not one of this organisation's environments ({', '.join(org.environments)}); "
            "an admin adds it in Settings > Organisation"
        )
    return environment


async def policy_environments(session: AsyncSession, org_id: str) -> list[str]:
    """The names a policy can apply to: the organisation's environments, `draft` (runs of a draft) and any other
    environment something is deployed to (one taken off the list keeps its deployments)."""
    org = await session.get(Organization, org_id)
    offered = org.environments if org is not None and org.environments else DEFAULT_ENVIRONMENTS
    in_use = (
        select(Deployment.environment)
        .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
        .join(Project, Project.id == WorkflowRow.project_id)
        .where(Project.org_id == org_id)
        .distinct()
    )
    return list(dict.fromkeys([*offered, DRAFT, *sorted((await session.scalars(in_use)).all())]))


async def check_policy_environments(
    session: AsyncSession, org_id: str, names: Iterable[str], kept: Iterable[str] = ()
) -> list[str]:
    """A policy's environments, without repeats; raises InvalidInput for one that is none of the organisation's: such
    a policy would look on and protect nothing. `kept`: the names the policy already has, so that one whose
    environment was removed can still be changed or switched off."""
    wanted = list(dict.fromkeys(n.strip() for n in names))
    known = await policy_environments(session, org_id)
    if unknown := [n for n in wanted if n not in known and n not in set(kept)]:
        raise InvalidInput(
            f"{', '.join(repr(n) for n in unknown)}: not one of this organisation's environments "
            f"({', '.join(known)}), so the policy would apply nowhere; an admin adds one in Settings > Organisation"
        )
    return wanted
