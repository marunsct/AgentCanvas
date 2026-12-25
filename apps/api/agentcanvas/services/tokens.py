"""Personal API tokens (G-13): a person's own credential for scripts and CI, next to their sign-in.

`Authorization: Bearer act_…` acts as the person who made the token, in the one organisation it was made in, with
the lower of the role chosen then and the role they hold now: a token never outlives its owner's membership, and a
demotion applies to it at once. Like deployment keys, only the token's SHA-256 is stored and compared in constant
time; the token itself is shown once. Tokens may expire, and are revoked by their owner or an admin.

A token may also be narrowed (SEC-5): to some permissions (`scopes`), some projects (it sees no other: 404) and some
environments (it releases nowhere else). A service account's tokens (`acs_…`, `services/service_accounts.py`) are
rows of the same table: they act as the account, with the lower of the token's and the account's role now, and with
what both narrow to; a disabled account's tokens stop at once.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import AppUser, Membership, PersonalToken, ServiceAccount
from agentcanvas.errors import Forbidden, NotFound, Unauthorized
from agentcanvas.ids import new_id
from agentcanvas.security import permissions, token_hash

PREFIX = "act_"
SERVICE_PREFIX = "acs_"  # a service account's token (SEC-5)
RANK = permissions.RANK  # the built-in roles, weakest first (`user` included, SEC-4)
USED_EVERY = timedelta(minutes=1)  # how often a token's last use is written down


def new_token(prefix: str = PREFIX) -> str:
    return token_hash.new_token(prefix)


hash_token = token_hash.hash_token  # the hashed-token convention (security/token_hash.py)


def is_personal(token: str) -> bool:
    return token.startswith(PREFIX)


def is_api_token(token: str) -> bool:
    """A person's API token or a service account's."""
    return token.startswith((PREFIX, SERVICE_PREFIX))


def narrow(a: list[Any] | frozenset[str] | None, b: list[Any] | frozenset[str] | None) -> frozenset[str] | None:
    """Two limits together (None: no limit)."""
    if a is None:
        return None if b is None else frozenset(b)
    if b is None:
        return frozenset(a)
    return frozenset(a) & frozenset(b)


def _sorted(values: list[str] | frozenset[str] | None) -> list[str] | None:
    return None if values is None else sorted(set(values))


@dataclass
class TokenCaller:
    """Who a valid token acts as."""

    token_id: str
    user_id: str
    org_id: str
    role: str  # the lower of the token's and the person's role in the organisation
    email: str
    member_role: str = ""  # the person's role in the organisation
    token_role: str = ""  # the most the token may do, in any project too
    expires_at: datetime | None = None
    custom_role: str | None = None  # the person's custom role in the organisation (SEC-4), on top of `member_role`
    service_account_id: str | None = None  # a service account's token (SEC-5)
    scopes: frozenset[str] | None = None  # the permissions it may use, at most (None: its role's)
    project_ids: frozenset[str] | None = None  # the projects it sees, at most (None: its role's)
    environments: frozenset[str] | None = None  # where it may release, at most (None: anywhere)


class TokenService:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def create(
        self,
        org_id: str,
        user_id: str,
        *,
        name: str,
        role: str,
        holder_role: str,
        expires_in_days: int | None,
        scopes: list[str] | frozenset[str] | None = None,
        project_ids: list[str] | frozenset[str] | None = None,
        environments: list[str] | frozenset[str] | None = None,
        service_account_id: str | None = None,
        expires_at: datetime | None = None,
        exchanged: bool = False,
    ) -> tuple[PersonalToken, str]:
        """A new token and its value (returned this once). It may not do more than its holder may now; the caller
        has checked `scopes`, `project_ids` and `environments` against what the holder may (`api/v1/tokens.py`).
        `expires_at`: instead of `expires_in_days` (a token exchange's hour)."""
        if RANK[role] > RANK[holder_role]:
            raise Forbidden(f"a token cannot have more rights than you: your role is '{holder_role}'")
        value = new_token(SERVICE_PREFIX if service_account_id else PREFIX)
        expires = datetime.now(UTC) + timedelta(days=expires_in_days) if expires_in_days else expires_at
        row = PersonalToken(
            id=new_id("tok"), org_id=org_id, user_id=user_id, name=name, token_hash=hash_token(value),
            prefix=value[:10], role=role, expires_at=expires, service_account_id=service_account_id,
            scopes=_sorted(scopes), project_ids=_sorted(project_ids), environments=_sorted(environments),
            exchanged=exchanged,
        )  # fmt: skip
        self.s.add(row)
        await self.s.commit()
        return row, value

    async def list(
        self, org_id: str, user_id: str | None = None, service_account_id: str | None = None
    ) -> list[tuple[PersonalToken, str]]:
        """The organisation's people's tokens (one person's, with `user_id`) and their owners' emails, newest first;
        with `service_account_id`, that account's tokens instead (exchanged ones too)."""
        q = (
            select(PersonalToken, AppUser.email)
            .join(AppUser, AppUser.id == PersonalToken.user_id)
            .where(PersonalToken.org_id == org_id)
            .order_by(PersonalToken.created_at.desc(), PersonalToken.id.desc())
        )
        if service_account_id is None:
            q = q.where(PersonalToken.service_account_id.is_(None))
        else:
            q = q.where(PersonalToken.service_account_id == service_account_id)
        if user_id is not None:
            q = q.where(PersonalToken.user_id == user_id)
        return [(t, email) for t, email in (await self.s.execute(q)).all()]

    async def revoke(
        self, org_id: str, token_id: str, user_id: str | None = None, service_account_id: str | None = None
    ) -> PersonalToken:
        """Revoke a token of the organisation (only one's own, with `user_id`; only the account's, with
        `service_account_id`). Revoking twice is a no-op."""
        row = await self.s.get(PersonalToken, token_id)
        if (
            row is None
            or row.org_id != org_id
            or (user_id is not None and row.user_id != user_id)
            or (service_account_id is not None and row.service_account_id != service_account_id)
        ):
            raise NotFound(f"token '{token_id}' not found")
        if row.revoked_at is None:
            row.revoked_at = datetime.now(UTC)
            await self.s.commit()
        return row

    async def authenticate(self, token: str) -> TokenCaller:
        """Who a token acts as (401 for an unknown, revoked or expired token, one whose owner left, or one of a
        disabled service account)."""
        row = await self.s.scalar(select(PersonalToken).where(PersonalToken.token_hash == hash_token(token)))
        if row is None or not hmac.compare_digest(row.token_hash, hash_token(token)):
            raise Unauthorized("unknown API token")
        now = datetime.now(UTC)
        if row.revoked_at is not None:
            raise Unauthorized("this API token was revoked")
        if row.expires_at is not None and row.expires_at <= now:
            raise Unauthorized("this API token expired")
        if row.service_account_id is not None or token.startswith(SERVICE_PREFIX):
            caller = await self._service_account(row, token)
        else:
            caller = await self._person(row)
        if row.last_used_at is None or row.last_used_at <= now - USED_EVERY:
            await self.s.execute(update(PersonalToken).where(PersonalToken.id == row.id).values(last_used_at=now))
            await self.s.commit()
        return caller

    async def _service_account(self, row: PersonalToken, token: str) -> TokenCaller:
        """A service account's token acts as the account, while it is enabled and in the token's organisation."""
        account = await self.s.get(ServiceAccount, row.service_account_id) if row.service_account_id else None
        if account is None or not token.startswith(SERVICE_PREFIX) or account.org_id != row.org_id:
            raise Unauthorized("unknown API token")
        if account.disabled_at is not None:
            raise Unauthorized("the service account this API token belongs to is disabled")
        return TokenCaller(
            row.id, account.user_id, row.org_id, min(row.role, account.role, key=RANK.__getitem__), "",
            account.role, row.role, row.expires_at, None, account.id, narrow(row.scopes, account.scopes),
            narrow(row.project_ids, account.project_ids), narrow(row.environments, account.environments),
        )  # fmt: skip

    async def _person(self, row: PersonalToken) -> TokenCaller:
        member = await self.s.get(Membership, (row.org_id, row.user_id))
        if member is None or not member.accepted or member.suspended:
            raise Unauthorized("the person this API token belongs to is no longer an active member of its organisation")
        if member.support_until is not None:  # the operator's support seat (OPS-7a): signed in only, never a token
            raise Unauthorized("support access works with a sign-in, not an API token")
        user = await self.s.get(AppUser, row.user_id)
        role = min(row.role, member.role, key=RANK.__getitem__)
        return TokenCaller(
            row.id, row.user_id, row.org_id, role, user.email if user else "", member.role, row.role, row.expires_at,
            member.custom_role, None, narrow(row.scopes, None), narrow(row.project_ids, None),
            narrow(row.environments, None),
        )  # fmt: skip
