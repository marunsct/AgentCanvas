"""Per-key locks and wake-up events are dropped once nobody uses them (2026-12-23 review)."""

from __future__ import annotations

import asyncio
import gc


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
