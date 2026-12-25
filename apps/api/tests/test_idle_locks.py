"""Per-key locks and wake-up events are dropped once nobody uses them, and workspace changes are ordered across
replicas, not only within one process (2026-12-23 review)."""

from __future__ import annotations

import asyncio
import gc

import pytest

from agentcanvas.workspace import Workspace, locks


async def test_a_workflows_wake_event_is_dropped_when_nobody_watches_it(app):
    """`PresenceHub._wake` kept an event for every workflow ever opened in the editor, for the server's lifetime."""
    from agentcanvas.services.presence import PresenceHub

    hub = PresenceHub(app.state.db, poll_s=0.05)
    stream = hub.stream("wf_watched")
    await anext(stream)
    await hub.leave("wf_other", "usr_a", "session-1")  # wakes the workflow's streams: there are none
    assert set(hub._wake) == {"wf_watched"}  # the watched one stays while its stream is open
    await stream.aclose()
    del stream
    gc.collect()
    assert not hub._wake


def test_an_oauth_refresh_lock_is_dropped_when_idle():
    """The OAuth services kept a lock for every connection (and issuer) ever refreshed."""
    from agentcanvas.services.deployment_oauth import AccessTokens
    from agentcanvas.services.oauth import ConnectionTokens
    from agentcanvas.settings import Settings

    for locks_of, key in ((ConnectionTokens(None, None)._locks, ("org", "me", "r")),  # type: ignore[arg-type]
                          (AccessTokens(Settings())._locks, "https://issuer.test")):  # fmt: skip
        lock = locks_of.setdefault(key, asyncio.Lock())  # type: ignore[arg-type]
        assert len(locks_of) == 1
        del lock
        gc.collect()
        assert not locks_of


async def test_a_workspace_change_waits_for_another_replicas(app, tmp_path):
    """Workspace changes took a lock in this process only: two replicas on one volume committed into one repository
    at once (git's `index.lock`, or one's files in the other's commit)."""
    ws = Workspace(tmp_path / "prj_shared").ensure()
    order: list[str] = []
    first_in = asyncio.Event()

    async def replica(name: str, hold: float) -> None:
        async with locks.across_replicas(ws.root, app.state.db):  # another process: its own local lock
            order.append(f"{name} in")
            first_in.set()
            await asyncio.sleep(hold)
            order.append(f"{name} out")

    a = asyncio.create_task(replica("a", 0.3))
    await first_in.wait()
    b = asyncio.create_task(replica("b", 0))
    await asyncio.gather(a, b)
    assert order == ["a in", "a out", "b in", "b out"]


async def test_a_workspace_lock_nobody_holds_is_dropped(tmp_path):
    ws = Workspace(tmp_path / "prj_once").ensure()
    async with locks.held(ws.root):
        assert str(ws.root) in locks._LOCAL
    gc.collect()
    assert str(ws.root) not in locks._LOCAL


async def test_a_workspace_held_too_long_is_reported_busy(app, tmp_path, monkeypatch):
    from agentcanvas.errors import Unavailable

    monkeypatch.setattr(locks, "WAIT_S", 0.2)
    ws = Workspace(tmp_path / "prj_busy").ensure()
    for db in (None, app.state.db):  # the file lock, and on Postgres the advisory lock with its time limit
        async with asyncio.timeout(10), locks.across_replicas(ws.root, db):
            with pytest.raises(Unavailable, match="busy"):
                async with locks.across_replicas(ws.root, db):
                    pass
