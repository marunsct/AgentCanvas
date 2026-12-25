"""Who a request comes from, remembered for a few seconds (perf review 2026-12-23).

Every signed-in request read the caller's user, memberships, provider groups, the organisation's settings and state
(twice) and their project bindings: eight to ten queries before the route's own. This process keeps each answer for
`TTL_S` (15 s):

- a sign-in (the identity provider's token, or a personal API token): who it is, its organisation and roles;
- an organisation's settings and whether it refuses access (being deleted, suspended, closed by Matura);
- a person's access to the organisation's projects (`services/project_access.py`).

What is still checked on every request: the token's signature and expiry, multi-factor rules, the IP allow-list, an
API token's own expiry, and whether each resource a request names is the organisation's (`deps.org_scope`). Matura
sign-ins are not remembered (`services/matura.py` checks each token against Matura's latest changes).

**When a change takes effect.** Any write in this process to the tables these answers come from (memberships,
people, organisations, projects and their members, SCIM groups, API tokens, service accounts, custom roles) forgets
everything at once, and again once the write is committed, so a role change, a removal, a revoked token or an
organisation's deletion applies to the next request served here. Another replica keeps its answers until they
expire: there such a change takes up to `TTL_S` seconds. `TTL_S = 0` turns the cache off.
"""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Hashable
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine

TTL_S = 15.0
MAX_ENTRIES = 20_000  # per kind; past it, the expired go, and everything when none has

# the tables the remembered answers are read from; a cascade starts at one of them too (deleting an organisation,
# a person, a project or a SCIM group)
WATCHED = frozenset(
    {
        "membership",
        "app_user",
        "organization",
        "project",
        "project_member",
        "scim_group",
        "scim_group_member",
        "personal_token",
        "service_account",
        "org_role",
    }
)
_WRITE = re.compile(r'^\s*(?:INSERT\s+(?:OR\s+\w+\s+)?INTO|UPDATE|DELETE\s+FROM)\s+"?(\w+)"?', re.IGNORECASE)
# an API token's use, noted at most once a minute: changes nobody's access
_TOKEN_USED = re.compile(r"^\s*UPDATE\s+personal_token\s+SET\s+last_used_at\s*=[^,]*?\sWHERE\s", re.IGNORECASE)
_DIRTY = "auth_cache_dirty"


def token_key(token: str) -> bytes:
    """A sign-in's key: its digest, so the cache holds no usable token."""
    return hashlib.sha256(token.encode()).digest()


class AuthCache:
    def __init__(self, ttl: float | None = None):
        self.ttl = TTL_S if ttl is None else ttl
        self.generation = 0  # grows at every change: an answer read before one is not kept
        self._kinds: dict[str, dict[Hashable, tuple[float, int, Any]]] = {}

    def get(self, kind: str, key: Hashable) -> Any | None:
        found = self._kinds.get(kind, {}).get(key)
        if found is None or found[0] <= time.monotonic():
            return None
        return found[2]

    def put(self, kind: str, key: Hashable, value: Any, read_at: int) -> None:
        """Keep `value`, read when `generation` was `read_at`, unless something changed since."""
        if self.ttl <= 0 or read_at != self.generation:
            return
        entries = self._kinds.setdefault(kind, {})
        if len(entries) >= MAX_ENTRIES:
            now = time.monotonic()
            for k in [k for k, (until, _, _) in entries.items() if until <= now]:
                del entries[k]
            if len(entries) >= MAX_ENTRIES:
                entries.clear()
        entries[key] = (time.monotonic() + self.ttl, read_at, value)

    def clear(self) -> None:
        self.generation += 1
        self._kinds.clear()

    def watch(self, engine: Engine) -> None:
        """Forget everything when a statement on `engine` writes a watched table, and again when its transaction
        has ended (the connection goes back to the pool): a request that read in between keeps nothing."""

        def written(conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
            m = _WRITE.match(statement)
            if m and m.group(1).lower() in WATCHED and not _TOKEN_USED.match(statement):
                conn.info[_DIRTY] = True
                self.clear()

        def committed(conn: Any) -> None:
            if conn.info.get(_DIRTY):
                self.clear()

        def returned(_dbapi: Any, record: Any) -> None:
            if record.info.pop(_DIRTY, None):
                self.clear()

        event.listen(engine, "before_cursor_execute", written)
        event.listen(engine, "commit", committed)
        event.listen(engine.pool, "checkin", returned)


def of(app_state: Any) -> AuthCache:
    """The application's cache, made (and set watching its database) on first use."""
    cache = getattr(app_state, "auth_cache", None)
    if cache is None:
        cache = app_state.auth_cache = AuthCache()
        cache.watch(app_state.db.engine.sync_engine)
    return cache
