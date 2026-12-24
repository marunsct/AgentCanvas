"""Environment names for a project's values (DEV-2): secrets, variables and connections may have their own value in
one of the organisation's environments."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Organization
from agentcanvas.errors import InvalidInput
from agentcanvas.services.secrets import check_environment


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
