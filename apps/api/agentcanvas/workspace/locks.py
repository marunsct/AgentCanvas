"""One workspace change at a time, across replicas too.

A change is files plus a git commit; two at once in one repository fail (`index.lock`) or mix their files into each
other's commits. In one process an `asyncio.Lock` per workspace orders them. Replicas share the workspaces volume, so
they also take a lock the others see: a Postgres advisory lock (per project) when the database is Postgres, else an
exclusive `flock` on a file beside the workspace (one host, or a volume whose locks reach every host: NFSv4, EFS).
"""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import hashlib
import os
import time
import weakref
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from agentcanvas.errors import Unavailable

WAIT_S = 60.0  # longer than any one change takes; a lock held longer than this is stuck
_POLL_S = 0.05
# workspace root -> its lock in this process; a lock nobody holds or waits for is dropped (weak values)
_LOCAL: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()


def _local(root: Path) -> asyncio.Lock:
    lock = _LOCAL.get(str(root))
    if lock is None:
        lock = _LOCAL[str(root)] = asyncio.Lock()
    return lock


def advisory_key(root: Path) -> int:
    """A signed 64-bit key for `pg_advisory_xact_lock`, the same on every replica."""
    digest = hashlib.sha256(f"agentcanvas.workspace:{root.name}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


@contextlib.asynccontextmanager
async def held(root: Path, db: Any = None) -> AsyncIterator[None]:
    """Hold the workspace at `root` for one change: this process's lock, then the replicas' (`db`: the server's
    `Database`; Postgres takes an advisory lock, anything else a file lock)."""
    async with _local(root):
        async with across_replicas(root, db):
            yield


@contextlib.asynccontextmanager
async def across_replicas(root: Path, db: Any = None) -> AsyncIterator[None]:
    if db is not None and getattr(db, "is_postgres", False):
        from sqlalchemy import text

        async with db.engine.begin() as c:  # released when the transaction ends, however it ends
            await c.execute(text("SELECT set_config('lock_timeout', :wait, true)"), {"wait": f"{int(WAIT_S * 1000)}ms"})
            try:
                await c.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": advisory_key(root)})
            except Exception as exc:  # the wait timed out (another replica holds it), or the database failed
                raise Unavailable("the workspace is busy with another change: try again") from exc
            yield
        return
    fd = await asyncio.to_thread(_flock, root)
    try:
        yield
    finally:
        os.close(fd)  # closing the file releases its lock


def _flock(root: Path) -> int:
    path = root.parent / f".{root.name}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + WAIT_S
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            if time.monotonic() >= deadline:
                os.close(fd)
                raise Unavailable("the workspace is busy with another change: try again") from None
            time.sleep(_POLL_S)
        except OSError:  # a volume without locks: this process's lock is all there is
            return fd
