"""Regular expressions written by users, searched with a time limit.

Python's `re` holds the GIL for the whole match, so a catastrophic pattern such as `(a+)+$` would freeze the event
loop (and its heartbeats) for minutes; a thread does not help. Searches run in a small pool of worker processes
instead, and a search that runs out of time terminates the pool (the others it was running start again).
"""

from __future__ import annotations

import asyncio
import atexit
import multiprocessing
import re
import threading
import time
from collections.abc import Callable
from multiprocessing.pool import Pool
from typing import Any

TIMEOUT_S = 2.0
START_S = 60.0  # how long a new pool's workers may take to start: not counted in a search's time limit
MAX_TEXT = 100_000  # characters searched by `search` (longer text is cut), and per window by `spans`
OVERLAP = 10_000  # characters each `spans` window shares with the next: matches up to this long are found whole
MAX_MATCHES = 100_000  # spans returned by `spans`: past that many, the rest of the text counts as one more
POLL_S = 0.25  # how often a waiting search checks that its pool is still there

_state: dict[str, Pool] = {}
_lock = threading.Lock()


def _ready() -> bool:
    return True


def _search(pattern: str, text: str) -> bool:
    return re.search(pattern, text) is not None


def _spans(pattern: str, text: str) -> list[tuple[int, int]]:
    """Every match in the whole text, searched in overlapping windows of MAX_TEXT characters: the cost of a
    pattern that is slow on long input stays bounded per window, and nothing after the first window is missed
    (redaction must see all of the text). A match starting in a window's overlap is left to the next window. The
    windows are places in the one text, not cut out of it, so `^` and lookbehinds see what comes before."""
    compiled = re.compile(pattern)
    found: list[tuple[int, int]] = []
    step = MAX_TEXT - OVERLAP
    start = 0
    while True:
        last = start + MAX_TEXT >= len(text)
        for m in compiled.finditer(text, start, start + MAX_TEXT):
            if m.end() > m.start() and (last or m.start() < start + step):
                found.append(m.span())
                if len(found) >= MAX_MATCHES:
                    return [*found, (m.end(), len(text))]
        if last:
            return found
        start += step


def _get_pool() -> Pool:
    with _lock:
        if "pool" not in _state:
            _state["pool"] = multiprocessing.get_context("spawn").Pool(2)
            atexit.register(_state["pool"].terminate)
        return _state["pool"]


def _discard(pool: Pool) -> None:
    with _lock:
        if _state.get("pool") is pool:
            del _state["pool"]
    pool.terminate()


async def _started_pool() -> Pool:
    """The pool, once a worker of it answers. Starting one (a fresh Python process per worker, `spawn`) took longer
    than a search's whole time limit on a loaded machine, so a trivial pattern timed out (CI, 2026-12-26): a search's
    clock starts only once the pool can run it."""
    pool = _get_pool()
    if _state.get("started") is not pool:
        warm = pool.apply_async(_ready)
        await asyncio.to_thread(warm.wait, START_S)
        if not warm.ready():
            _discard(pool)
            raise TimeoutError(f"the pattern could not run: its worker did not start within {START_S:g} s")
        with _lock:
            if _state.get("pool") is pool:
                _state["started"] = pool
    return pool


async def _run(fn: Callable[..., Any], args: tuple[Any, ...], timeout: float | None) -> Any:
    """Run one search in the pool. A search that runs out of time terminates the pool; the other searches it was
    running are not at fault, so each of them starts again once on a fresh pool instead of failing too."""
    timeout = TIMEOUT_S if timeout is None else timeout
    for _attempt in range(2):
        pool = await _started_pool()
        pending = pool.apply_async(fn, args)
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            await asyncio.to_thread(pending.wait, min(POLL_S, max(remaining, 0.0)))
            if pending.ready():
                return pending.get()
            if _state.get("pool") is not pool:  # another search's timeout ended the pool: try again
                break
            if remaining <= 0:
                _discard(pool)
                raise TimeoutError(f"the pattern took longer than {timeout:g} s")
    raise TimeoutError(f"the pattern could not run: other searches kept timing out (limit {timeout:g} s)")


async def search(pattern: str, text: str, timeout: float | None = None) -> bool:
    """Whether `pattern` is found in `text`; TimeoutError when the search takes longer than `timeout` seconds."""
    return await _run(_search, (pattern, text[:MAX_TEXT]), timeout)


async def spans(pattern: str, text: str, timeout: float | None = None) -> list[tuple[int, int]]:
    """The (start, end) of each non-empty match of `pattern` in `text`, all of the text searched (after MAX_MATCHES
    the rest is one more span: nothing is left out unseen); TimeoutError when the search takes longer than `timeout`
    seconds."""
    return await _run(_spans, (pattern, text), timeout)
