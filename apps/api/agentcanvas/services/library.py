"""The organisation's block library (DEV-9b): its versions in the database, one organisation's at a time.

The files and what a version means for a project are `workspace/library.py`; pinning a version writes them into a
project's workspace (`api/v1/library.py`, under the workspace's lock like any other change of its files).
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from agentcanvas.db.models import LibraryVersion
from agentcanvas.errors import Conflict, InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.workspace import library
from agentcanvas.workspace.store import WorkspaceError


class LibraryService:
    def __init__(self, session: AsyncSession, org_id: str):
        self.s, self.org_id = session, org_id

    def _q(self, *, files: bool = False) -> Any:
        q = select(LibraryVersion).where(LibraryVersion.org_id == self.org_id)
        return q.options(undefer(LibraryVersion.files)) if files else q

    async def page(self, limit: int, cursor: str | None) -> list[LibraryVersion]:
        """Newest first (ids are time-sortable), `limit + 1` rows from after `cursor` (a version's id)."""
        q = self._q().order_by(LibraryVersion.id.desc()).limit(limit + 1)
        if cursor:
            q = q.where(LibraryVersion.id < cursor)
        return list((await self.s.scalars(q)).all())

    async def get(self, tag: str, *, files: bool = False) -> LibraryVersion:
        """A version of this organisation's library (another organisation's is as unknown as a missing one)."""
        row = await self.s.scalar(self._q(files=files).where(LibraryVersion.tag == tag))
        if row is None:
            raise NotFound(f"library version '{tag[:80]}' not found")
        return row

    async def latest(self) -> LibraryVersion | None:
        return await self.s.scalar(self._q().order_by(LibraryVersion.id.desc()).limit(1))

    async def publish(
        self, tag: str, files: dict[str, str], *, message: str, user_id: str | None, source: dict[str, Any]
    ) -> LibraryVersion:
        """Publish `files` as version `tag` (a tag is used once). Refused when a file is not library code, or the
        palette would not list a block of it (a custom block without a valid name)."""
        try:
            tag = library.check_tag(tag)
            files = library.check_files(files)
            found, problems = await asyncio.to_thread(library.blocks, files)
        except WorkspaceError as exc:
            raise InvalidInput(str(exc)) from None
        if problems:
            raise InvalidInput(
                "the library version has problems: " + "; ".join(f"{p['path']}: {p['message']}" for p in problems[:5])
            )
        row = LibraryVersion(
            id=new_id("lib"), org_id=self.org_id, tag=tag, message=message.strip(), files=files,
            meta={"blocks": found, "files": sorted(files), "source": source}, digest=library.digest(files),
            size=sum(len(t.encode()) for t in files.values()), created_by=user_id,
        )  # fmt: skip
        self.s.add(row)
        try:
            await self.s.commit()
        except IntegrityError:
            await self.s.rollback()
            raise Conflict(f"the library has a version '{tag}' already: give the new one another tag") from None
        return await self.get(tag, files=True)

    async def remove(self, tag: str) -> None:
        """Remove a version. Projects that pinned it keep their copy of its files."""
        await self.get(tag)
        await self.s.execute(
            delete(LibraryVersion).where(LibraryVersion.org_id == self.org_id, LibraryVersion.tag == tag)
        )
        await self.s.commit()
