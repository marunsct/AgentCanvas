"""What a test does as the database's owner, when the suite runs as the API's own role (`TEST_DATABASE_ROLE`,
conftest.py): someone with the database's own access changing history, or a migration step. The API's role may do
neither, as in production; without `TEST_DATABASE_ROLE` the API is the owner and nothing differs."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.app_role import ensure
from agentcanvas.db.session import Database, run_alembic
from agentcanvas.settings import Settings

ROLE = os.getenv("TEST_DATABASE_ROLE") if os.getenv("TEST_DATABASE_URL") else None


def owner_url(settings: Settings) -> str:
    return os.environ["TEST_DATABASE_URL"] if ROLE else settings.database_url


@asynccontextmanager
async def owner_session(settings: Settings) -> AsyncIterator[AsyncSession]:
    db = Database(owner_url(settings))
    try:
        async with db.sessionmaker() as s:
            yield s
    finally:
        await db.dispose()


async def migrate(settings: Settings, direction: str, revision: str) -> None:
    """Alembic as the owner; at the head, the API's role gets its rights on the tables it made again (the
    deployment's migration step does the same)."""
    await asyncio.to_thread(run_alembic, owner_url(settings), direction, revision)
    if ROLE and revision == "head":
        await asyncio.to_thread(ensure, owner_url(settings), ROLE, ROLE)
