"""What GET /readyz checks besides the database and the run store: the workspaces folder takes a file, the sandbox
service answers (when workspace code runs there), and the blob store answers (when there is one). Each result is
kept for a few seconds, so a probe every second (or anyone calling the public endpoint in a loop) costs one file and
one request per interval. (The database's read-only copy is checked by itself: db/replica.py.)"""

from __future__ import annotations

import asyncio
import tempfile
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx

from agentcanvas.settings import Settings

KEEP_S = 5.0


class ReadyChecks:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.settings = settings
        self.transport = transport  # tests answer for the sandbox service here
        self._last: dict[str, tuple[float, str | BaseException]] = {}
        self._running: dict[str, asyncio.Future[str]] = {}

    async def _kept(self, name: str, check: Callable[[], Awaitable[str]]) -> str:
        now = time.monotonic()
        if (last := self._last.get(name)) and now - last[0] < KEEP_S:
            if isinstance(last[1], BaseException):
                raise last[1]
            return last[1]
        task = self._running.get(name)
        if task is None or task.done():  # one at a time: a hung folder (NFS) must not start a thread per probe
            task = self._running[name] = asyncio.ensure_future(check())
        try:
            result: str | BaseException = await asyncio.shield(task)  # the probe's timeout leaves it running
        except Exception as exc:  # noqa: BLE001 - kept, then raised to the probe like the check's own answer
            result = exc
        self._last[name] = (now, result)
        if isinstance(result, BaseException):
            raise result
        return result

    async def workspaces(self) -> str:
        """A file can be made (and removed) in the workspaces folder: a full or read-only volume fails every save."""

        def touch() -> str:
            root = Path(self.settings.workspaces_dir)
            root.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=root, prefix=".readyz-"):
                pass
            return "ok"

        return await self._kept("workspaces", lambda: asyncio.to_thread(touch))  # NFS can be slow: off the loop

    async def sandbox(self) -> str:
        if self.settings.script_execution != "remote" or not self.settings.sandbox_url:
            return "skipped"

        async def get() -> str:
            async with httpx.AsyncClient(timeout=2, transport=self.transport) as client:
                r = await client.get(f"{(self.settings.sandbox_url or '').rstrip('/')}/healthz")
            r.raise_for_status()
            return "ok"

        return await self._kept("sandbox", get)

    async def blobs(self) -> str:
        """The blob store (AGENTCANVAS_BLOB_STORE fs or s3) answers: a folder takes a file, a bucket can be listed."""
        from agentcanvas.storage import blob

        store = blob.current()
        if store is None:
            return "skipped"
        return await self._kept("blobs", store.check)
