"""Signed statements that work once (`saml_replay`): SAML assertions that signed someone in (security/saml.py) and
workloads' identity tokens traded for a service account's (services/workload_identity.py). Each is kept as a hash, in
the database every server shares, until its own time limits pass (after which it is refused anyway), then deleted by
the retention job."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import SamlReplay
from agentcanvas.errors import Unauthorized
from agentcanvas.security import saml


async def use(s: AsyncSession, issuer: str, assertion_id: str, until: datetime) -> None:
    """Note that the assertion signed someone in (committed); 401 when it already did, on any server."""
    s.add(SamlReplay(id=saml.replay_key(issuer, assertion_id), expires_at=until))
    try:
        await s.commit()
    except IntegrityError:
        await s.rollback()
        raise Unauthorized("the SAML sign-in was refused: this assertion was used already (start again)") from None


async def seen(s: AsyncSession, key: str) -> bool:
    """Whether the statement with this hash was used already."""
    return await s.get(SamlReplay, key) is not None


async def claim(s: AsyncSession, key: str, until: datetime) -> bool:
    """Note the statement with this hash as used, in the caller's transaction; False when it already was (on any
    server: of two at once, one waits for the other's commit). The transaction is rolled back then."""
    s.add(SamlReplay(id=key, expires_at=until))
    try:
        await s.flush()
    except IntegrityError:
        await s.rollback()
        return False
    return True


async def purge(s: AsyncSession, now: datetime | None = None) -> int:
    """Delete the statements whose time limits have passed. Committed."""
    done = await s.execute(delete(SamlReplay).where(SamlReplay.expires_at < (now or datetime.now(UTC))))
    await s.commit()
    return int(getattr(done, "rowcount", 0) or 0)
