"""Service accounts (SEC-5, Settings > Organisation > Service accounts): an organisation's identities that are not
people, for CI pipelines, the command line on a build server and workloads.

An account has a built-in role and may be confined to some permissions (`scopes`, `security/permissions.py`), some
projects and some environments; its tokens (`acs_…`, `services/tokens.py`) may narrow those further, never widen
them, and a change to the account applies to its tokens at once. Disabling it stops every token; deleting it
deletes them. Its actions are attributed to an identity of its own (`app_user`, subject `service-account:<id>`) that
has no membership: it is never a member or a seat, never signs in, and is not offboarded with any person. Only admins
manage accounts (`tokens.manage`), with a sign-in (a token cannot make credentials), and nobody gives an account
more than they hold.

A workload can also get a one-hour token without any stored secret, by trading its platform's identity token
(`services/workload_identity.py`, `exchange`).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db import rls
from agentcanvas.db.models import AppUser, Organization, PersonalToken, Project, ServiceAccount
from agentcanvas.errors import Conflict, Forbidden, InvalidInput, NotFound, Unauthorized
from agentcanvas.ids import new_id
from agentcanvas.security import permissions
from agentcanvas.services import saml_replay, workload_identity
from agentcanvas.services.tokens import TokenService

RANK = permissions.RANK
SUBJECT = "service-account:"  # the accounts' identities: no provider's subject is stored like this (`oidc:<sub>`)
EXCHANGED_TTL = timedelta(hours=1)  # a token exchange's token
KEEP_EXCHANGED = timedelta(days=1)  # expired exchanged tokens are deleted after this (each exchange cleans up)
MAX_ACCOUNTS = 200
EXCHANGES_PER_MINUTE = 60  # each account's, counted once its workload is known
# tries from one client network, whatever account they name: before anything is looked up or checked
EXCHANGE_TRIES_PER_MINUTE = 120
USED = "this identity token was traded already: it works once, so ask the platform for a new one"


def subject_of(account_id: str) -> str:
    return SUBJECT + account_id


# --------------------------------------------------------------------------------------------- checking ----
def check_scopes(scopes: Iterable[str] | None, role: str, holder: frozenset[str] | None = None) -> list[str] | None:
    """`scopes` (None: the role's own) as stored: known permissions the role holds, and that the one giving them
    holds too (`holder`). The operator API's scope is a person's own, never an account's."""
    if scopes is None:
        if holder is not None and (missing := sorted(permissions.builtin(role) - holder)):
            raise Forbidden("you cannot give an account permissions you do not have: " + ", ".join(missing))
        return None
    found = sorted(set(scopes))
    if unknown := [s for s in found if s not in permissions.PERMISSIONS]:
        raise InvalidInput("unknown permissions: " + ", ".join(unknown))
    if beyond := [s for s in found if s not in permissions.builtin(role)]:
        raise InvalidInput(f"the role '{role}' does not have " + ", ".join(beyond))
    if holder is not None and (missing := [s for s in found if s not in holder]):
        raise Forbidden("you cannot give permissions you do not have: " + ", ".join(missing))
    return found


async def check_projects(session: AsyncSession, org_id: str, project_ids: Iterable[str] | None) -> list[str] | None:
    """Projects of the organisation (the same answer for another organisation's as for a missing one)."""
    if project_ids is None:
        return None
    wanted = sorted(set(project_ids))
    if not wanted:
        raise InvalidInput("name at least one project, or leave the projects out for all of them")
    found = set(await session.scalars(select(Project.id).where(Project.org_id == org_id, Project.id.in_(wanted))))
    if missing := [p for p in wanted if p not in found]:
        raise InvalidInput("no such project: " + ", ".join(missing))
    return wanted


async def check_environments(
    session: AsyncSession, org_id: str, environments: Iterable[str] | None
) -> list[str] | None:
    """Environments the organisation keeps, when it keeps a list (any name otherwise)."""
    if environments is None:
        return None
    wanted = sorted({e.strip() for e in environments if e.strip()})
    if not wanted:
        raise InvalidInput("name at least one environment, or leave the environments out for all of them")
    org = await session.get(Organization, org_id)
    known = org.environments if org is not None else None
    if known and (unknown := [e for e in wanted if e not in known]):
        raise InvalidInput("not one of this organisation's environments: " + ", ".join(unknown))
    return wanted


def within(narrower: list[str] | None, wider: list[str] | None, what: str) -> None:
    """A token's limit is inside its account's (None: no limit; a token without one takes the account's)."""
    if narrower is None or wider is None:
        return
    if beyond := sorted(set(narrower) - set(wider)):
        raise InvalidInput(f"the service account may not use these {what}: " + ", ".join(beyond))


def check_federations(rules: Iterable[Any]) -> list[dict[str, Any]]:
    found = [workload_identity.check_rule(r) for r in rules]
    if len(found) > workload_identity.MAX_FEDERATIONS:
        raise InvalidInput(f"at most {workload_identity.MAX_FEDERATIONS} trusted identity providers per account")
    return found


# -------------------------------------------------------------------------------------------- accounts ----
class ServiceAccountService:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def list(self, org_id: str) -> list[ServiceAccount]:
        rows = await self.s.scalars(
            select(ServiceAccount).where(ServiceAccount.org_id == org_id).order_by(ServiceAccount.name)
        )
        return list(rows)

    async def get(self, org_id: str, account_id: str) -> ServiceAccount:
        row = await self.s.get(ServiceAccount, account_id)
        if row is None or row.org_id != org_id:
            raise NotFound(f"service account '{account_id}' not found")
        return row

    async def create(
        self, org_id: str, created_by: str, *, name: str, description: str, role: str, scopes: list[str] | None,
        project_ids: list[str] | None, environments: list[str] | None, federations: list[dict[str, Any]],
    ) -> ServiceAccount:  # fmt: skip
        count = await self.s.scalar(
            select(func.count()).select_from(ServiceAccount).where(ServiceAccount.org_id == org_id)
        )
        if (count or 0) >= MAX_ACCOUNTS:
            raise Conflict(f"an organisation has at most {MAX_ACCOUNTS} service accounts")
        account_id = new_id("sa")
        self.s.add(AppUser(id=account_id, oidc_subject=subject_of(account_id), email="", display_name=name))
        await self.s.flush()
        row = ServiceAccount(
            id=account_id, org_id=org_id, user_id=account_id, name=name, description=description, role=role,
            scopes=scopes, project_ids=project_ids, environments=environments, federations=federations,
            created_by=created_by,
        )  # fmt: skip
        self.s.add(row)
        try:
            await self.s.commit()
        except IntegrityError:
            await self.s.rollback()
            raise Conflict(f"a service account named '{name}' exists already") from None
        return row

    async def update(self, row: ServiceAccount, changes: dict[str, Any]) -> ServiceAccount:
        if "name" in changes:
            user = await self.s.get(AppUser, row.user_id)
            if user is not None:
                user.display_name = changes["name"]
        if "disabled" in changes:
            disabled = changes.pop("disabled")
            row.disabled_at = (row.disabled_at or datetime.now(UTC)) if disabled else None
        for k, v in changes.items():
            setattr(row, k, v)
        try:
            await self.s.commit()
        except IntegrityError:
            await self.s.rollback()
            raise Conflict(f"a service account named '{changes.get('name')}' exists already") from None
        await self.s.refresh(row)
        return row

    async def delete(self, row: ServiceAccount) -> None:
        """The account and its tokens. Its identity stays, so what it did is still attributed to it by name."""
        await self.s.execute(delete(PersonalToken).where(PersonalToken.service_account_id == row.id))
        await self.s.delete(row)
        await self.s.commit()

    async def active_tokens(self, org_id: str) -> dict[str, int]:
        """Account id -> how many of its tokens work now."""
        now = datetime.now(UTC)
        q = (
            select(PersonalToken.service_account_id, func.count())
            .where(
                PersonalToken.org_id == org_id, PersonalToken.service_account_id.is_not(None),
                PersonalToken.revoked_at.is_(None),
                (PersonalToken.expires_at.is_(None)) | (PersonalToken.expires_at > now),
            )
            .group_by(PersonalToken.service_account_id)
        )  # fmt: skip
        return {a: n for a, n in (await self.s.execute(q)).tuples().all() if a}

    # ------------------------------------------------------------------------------------------ exchange ----
    async def exchange(
        self, account_id: str, subject_token: str, *, public_only: bool,
        admit: Callable[[str], Awaitable[None]] | None = None, scopes: list[str] | None = None,
        project_ids: list[str] | None = None, environments: list[str] | None = None, once: bool = True,
    ) -> tuple[ServiceAccount, PersonalToken, str, workload_identity.Verified]:  # fmt: skip
        """A one-hour token of the account for a workload's identity token one of its federations trusts. The
        caller is not signed in: the account names the organisation, and once the identity token is verified the
        session is narrowed to it, after `admit` (the organisation's allowed networks, the account's rate limit) let
        the caller through. With `once` an identity token that was traded before is refused, on every server."""
        row = await self.s.get(ServiceAccount, account_id)
        if row is None or row.disabled_at is not None or not row.federations:
            raise Unauthorized(workload_identity.REFUSED)  # the same answer: account ids cannot be probed
        verified = await workload_identity.verify(subject_token, list(row.federations), public_only=public_only)
        if once and await saml_replay.seen(self.s, verified.replay_key):
            raise Unauthorized(USED)
        if admit is not None:
            await admit(row.org_id)
        await rls.scope(self.s, row.org_id)
        within(scopes, row.scopes, "permissions")
        within(project_ids, row.project_ids, "projects")
        within(environments, row.environments, "environments")
        if scopes is not None:
            check_scopes(scopes, row.role)
        now = datetime.now(UTC)
        # committed with the token it is traded for: a request that fails before that has not used it up
        if once and not await saml_replay.claim(self.s, verified.replay_key, verified.ends):
            raise Unauthorized(USED)
        await self.s.execute(  # the account's exchanged tokens that expired a while ago
            delete(PersonalToken).where(
                PersonalToken.service_account_id == row.id, PersonalToken.exchanged.is_(True),
                PersonalToken.expires_at < now - KEEP_EXCHANGED,
            )
        )  # fmt: skip
        token, value = await TokenService(self.s).create(
            row.org_id, row.user_id, name=f"exchanged: {verified.subject}"[:100], role=row.role, holder_role=row.role,
            expires_in_days=None, expires_at=now + EXCHANGED_TTL, scopes=scopes, project_ids=project_ids,
            environments=environments, service_account_id=row.id, exchanged=True,
        )  # fmt: skip
        return row, token, value, verified
