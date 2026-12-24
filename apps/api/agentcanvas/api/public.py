"""What every page that opens without a sign-in does once its link (or its deployment) is known: the organisation's
allowed networks, a limit a minute for each client network, and the database narrowed to that organisation.

A public route calls `admit` itself, or does the same through the check of its own credential (a deployment key, a
share link, a form, a webhook's signature). tests/test_public_routes.py lists every route that needs no sign-in with
the protections it has, and fails when a new one has none.
"""

from __future__ import annotations

import ipaddress

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db import rls
from agentcanvas.db.models import Organization
from agentcanvas.services import networks, org_settings
from agentcanvas.settings import Settings

# reads that start no run (a share page's texts, a deployment's card) may come this many times as often as messages:
# one office is one client network, and each of its people opens the page
READS = 10


def client_network(request: Request) -> str:
    """Whom a public page's per-client limits count: the caller's IPv4 address, or its IPv6 /64 (one subscriber
    holds a whole /64, and would otherwise have 2^64 budgets)."""
    ip = networks.client_ip(request)
    if ip is None:
        return "unknown"
    if isinstance(ip, ipaddress.IPv6Address):
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


async def admit(
    request: Request, session: AsyncSession, org_id: str, *, what: str, key: str, times: int = 1
) -> Settings:
    """Let a caller without a sign-in read something of `org_id`: 403 outside its allowed networks, 429 past
    `rate_limit_per_share_client` requests a minute (`times` as many for a cheap read) from one client network to
    `key`; from here the database shows this organisation's rows only. Returns the organisation's settings. `what`
    names the credential in the log."""
    own = await session.scalar(select(Organization.settings).where(Organization.id == org_id))
    networks.check(request, org_id, own, what)
    settings = org_settings.apply_server(request.app.state.settings, own)
    limit = settings.rate_limit_per_share_client * times
    await request.app.state.ratelimit.hit((f"{key}:{client_network(request)}", limit))
    await rls.scope(session, org_id)
    return settings
