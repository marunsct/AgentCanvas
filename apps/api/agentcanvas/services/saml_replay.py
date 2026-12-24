"""SAML assertions already used to sign in (`saml_replay`, security/saml.py): an assertion signs in once. Kept until
its own time limits pass (after which it is refused anyway), then deleted by the retention job."""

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


async def purge(s: AsyncSession, now: datetime | None = None) -> int:
    """Delete the assertions whose time limits have passed. Committed."""
    done = await s.execute(delete(SamlReplay).where(SamlReplay.expires_at < (now or datetime.now(UTC))))
    await s.commit()
    return int(getattr(done, "rowcount", 0) or 0)
