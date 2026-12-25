"""The organisation's encryption key (Settings > Organisation > Security; `agentcanvas/security/kms.py`).

Every stored credential of an organisation (project secrets, connections, webhook and callback secrets, share links)
is encrypted with its data key, which the server's master key wraps. An admin may have the organisation's own key
wrap it instead (BYOK): an AWS KMS, Google Cloud KMS, Azure Key Vault or Vault Transit key that this server's
credentials may use. The key is tried before it is saved. Revoking the server's access to it makes the
organisation's secrets unreadable (503) until access is back. Everyone may see which kind of key is used; only
admins see the key's reference (`deps.required_role`: changes are admin-only).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.db.models import OrgDataKey
from agentcanvas.errors import InvalidInput
from agentcanvas.security.kms import Keyring, KeyUnavailable
from agentcanvas.services.tokens import RANK

router = APIRouter(prefix="/org", tags=["organisation"])


class EncryptionKeyOut(BaseModel):
    kind: Literal["server", "aws", "gcp", "azure", "vault"] = Field(
        description="server: the server's master key wraps the organisation's data key; otherwise the kind of the "
        "organisation's own key"
    )
    key: str | None = Field(None, description="the organisation's own key (admins only); null: the server's")
    wrapped_by: str | None = Field(None, description="the id of the key that wraps the data key now (admins only)")
    available: bool = Field(description="false: the data key cannot be unwrapped, so secrets cannot be read")
    error: str | None = Field(None, description="why it cannot be unwrapped (admins only)")
    cipher: str = Field("AES-256-GCM", description="how new values are encrypted with the data key")
    kinds: list[str] = Field(description="the kinds of key this server lets an organisation use as its own")
    created_at: datetime | None = None
    rotated_at: datetime | None = Field(None, description="when the data key was last wrapped again")


class EncryptionKeyIn(BaseModel):
    key: str = Field(
        min_length=5, max_length=500,
        description="aws:arn:aws:kms:<region>:<account>:key/<id>, gcp:projects/…/cryptoKeys/<name>, "
        "azure:https://<vault>.vault.azure.net/keys/<name> or vault:<transit mount>/<key>",
    )  # fmt: skip


def _keyring(request: Request) -> Keyring:
    return request.app.state.keyring


async def _out(request: Request, session: AsyncSession, user: CurrentUser) -> EncryptionKeyOut:
    keyring = _keyring(request)
    error = None
    try:
        await keyring.cipher(session, user.org_id)
    except KeyUnavailable as e:
        error = e.detail
    row = await session.get(OrgDataKey, user.org_id, populate_existing=True)
    spec = row.master_spec if row is not None else None
    admin = RANK.get(user.role, -1) >= RANK["admin"]
    kind = spec.partition(":")[0] if spec else "server"
    return EncryptionKeyOut(
        kind=kind if kind in ("aws", "gcp", "azure", "vault") else "server",  # type: ignore[arg-type]
        key=spec if admin else None, wrapped_by=row.master_key_id if admin and row else None,
        available=error is None, error=error if admin else None, kinds=list(keyring.org_kinds),
        created_at=row.created_at if row else None, rotated_at=row.rotated_at if row else None,
    )  # fmt: skip


@router.get("/encryption-key", response_model=EncryptionKeyOut)
async def get_encryption_key(
    request: Request, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> EncryptionKeyOut:
    """Which key wraps the organisation's data key, and whether it can be unwrapped now."""
    return await _out(request, session, user)


@router.put("/encryption-key", response_model=EncryptionKeyOut)
async def put_encryption_key(
    body: EncryptionKeyIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> EncryptionKeyOut:
    """Use the organisation's own key: it wraps and unwraps a test value first, then wraps the data key (nothing
    else is re-encrypted). 422 saying why when the key cannot be used; nothing changes then."""
    before = await session.get(OrgDataKey, user.org_id)
    previous = (before.master_spec or "server") if before else "server"
    try:
        await _keyring(request).use_org_key(session, user.org_id, body.key)
    except ValueError as e:
        raise InvalidInput(str(e)) from e
    note(request, target="encryption_key", key=body.key.strip(), previous=previous)
    return await _out(request, session, user)


@router.delete("/encryption-key", response_model=EncryptionKeyOut)
async def delete_encryption_key(
    request: Request, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> EncryptionKeyOut:
    """Go back to the server's master key (the organisation's own key must still work to unwrap the data key)."""
    before = await session.get(OrgDataKey, user.org_id)
    previous = (before.master_spec or "server") if before else "server"
    try:
        await _keyring(request).use_org_key(session, user.org_id, None)
    except ValueError as e:
        raise InvalidInput(str(e)) from e
    note(request, target="encryption_key", key="server", previous=previous)
    return await _out(request, session, user)


@router.post("/encryption-key/rewrap", response_model=EncryptionKeyOut)
async def rewrap_encryption_key(
    request: Request, session: AsyncSession = Depends(get_session), user: CurrentUser = Depends(current_user)
) -> EncryptionKeyOut:
    """Wrap the data key again with the key in use: after rotating the organisation's own key, so the newest
    version wraps it (the old version may then be disabled)."""
    row = await _keyring(request).rewrap_org(session, user.org_id)
    note(request, target="encryption_key", key=row.master_spec or "server", rewrapped=True)
    return await _out(request, session, user)
