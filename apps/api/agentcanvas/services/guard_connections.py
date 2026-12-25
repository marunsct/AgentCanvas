"""The organisation's guard connections (AIQ-02a): where its outside guard providers are and how to sign in. The key
is kept encrypted with the organisation's data key (`secret_enc`) and never read back; admins manage them on the
Safety page (api/v1/org_guards.py)."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import GuardConnection
from agentcanvas.security.kms import Keyring


async def decrypt(session: AsyncSession, keyring: Keyring, org_id: str, row: GuardConnection) -> dict[str, Any]:
    if not row.secret_enc:
        return {}
    f = await keyring.fernet(session, org_id)
    return json.loads(f.decrypt(row.secret_enc))


async def encrypt(session: AsyncSession, keyring: Keyring, org_id: str, secret: dict[str, Any]) -> bytes | None:
    if not secret:
        return None
    f = await keyring.fernet(session, org_id)
    return f.encrypt(json.dumps(secret).encode())
