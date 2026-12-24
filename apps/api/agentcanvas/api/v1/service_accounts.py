"""Service accounts (SEC-5): Settings > Organisation > Service accounts, their tokens, and the token exchange.

Admins (`tokens.manage`) manage accounts and their tokens, with a sign-in: an API token cannot make credentials,
or a leaked one could outlive its revocation (`refuse_token`). A token is shown once. `POST /v1/auth/token-exchange`
is public: a workload's own identity token (GitHub Actions, Kubernetes) is its credential, and the answer is a
one-hour token of the account (`services/workload_identity.py`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session, own_permissions, refuse_token
from agentcanvas.api.public import client_network
from agentcanvas.db.models import AuditLog, Organization, PersonalToken, ServiceAccount
from agentcanvas.db.repositories import AuditRepo
from agentcanvas.errors import Forbidden, InvalidInput
from agentcanvas.security import permissions
from agentcanvas.services import networks, org_settings
from agentcanvas.services import service_accounts as sa
from agentcanvas.services.tokens import TokenService

router = APIRouter(prefix="/org", tags=["service accounts"])
public_router = APIRouter(tags=["service accounts"])
Role = Literal["admin", "builder", "reviewer", "viewer", "user"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
RANK = permissions.RANK


class FederationRule(BaseModel):
    """An outside identity token the account trusts (workload identity federation)."""

    issuer: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = Field(
        description="the token's `iss`, e.g. https://token.actions.githubusercontent.com"
    )
    audience: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = Field(
        description="the `aud` the token must carry, e.g. your server's address"
    )
    subject: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = Field(
        description="the pattern `sub` must match (* is any run of characters), e.g. "
        "repo:my-org/my-repo:ref:refs/heads/main or system:serviceaccount:ci:deployer"
    )
    claims: dict[
        Annotated[str, StringConstraints(max_length=100)], Annotated[str, StringConstraints(max_length=500)]
    ] = Field(default_factory=dict, description="other claims that must match a pattern, e.g. repository_owner_id")


class TokenLimits(BaseModel):
    scopes: list[Annotated[str, StringConstraints(max_length=40)]] | None = Field(
        None, max_length=len(permissions.PERMISSIONS), description="permissions it may use; null: all of its role's"
    )
    project_ids: list[Short] | None = Field(None, max_length=200, description="projects it sees; null: all")
    environments: list[Short] | None = Field(None, max_length=50, description="where it may release; null: anywhere")


class ServiceAccountIn(TokenLimits):
    name: Name
    description: Annotated[str, StringConstraints(max_length=500)] = ""
    role: Role = "builder"
    federations: list[FederationRule] = Field(default_factory=list, max_length=10)


class ServiceAccountChange(BaseModel):
    """Fields left out keep their value; `null` for a limit removes it."""

    name: Name | None = None
    description: Annotated[str, StringConstraints(max_length=500)] | None = None
    role: Role | None = None
    scopes: list[Annotated[str, StringConstraints(max_length=40)]] | None = None
    project_ids: list[Short] | None = None
    environments: list[Short] | None = None
    federations: list[FederationRule] | None = Field(None, max_length=10)
    disabled: bool | None = Field(None, description="true: every token of the account stops working at once")


class ServiceAccountOut(BaseModel):
    id: str
    name: str
    description: str
    role: Role
    scopes: list[str] | None
    project_ids: list[str] | None
    environments: list[str] | None
    federations: list[FederationRule]
    disabled_at: datetime | None
    created_by: str | None
    created_at: datetime
    active_tokens: int = 0


class ServiceAccountTokenIn(TokenLimits):
    name: Name
    role: Role | None = Field(None, description="the most it may do; default: the account's role")
    expires_in_days: int | None = Field(90, ge=1, le=3650, description="null: never expires")


class ServiceAccountTokenOut(BaseModel):
    id: str
    name: str
    prefix: str
    role: Role
    scopes: list[str] | None
    project_ids: list[str] | None
    environments: list[str] | None
    exchanged: bool = Field(description="issued by a token exchange (one hour)")
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None


class ServiceAccountTokenCreated(ServiceAccountTokenOut):
    token: str = Field(description="the token itself (acs_…): shown this once, store it now")


class TokenExchangeIn(BaseModel):
    service_account_id: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    subject_token: Annotated[str, StringConstraints(min_length=1, max_length=16_384)] = Field(
        description="the workload's own identity token (a JWT), e.g. GitHub Actions' or a Kubernetes service account's"
    )
    scopes: list[Annotated[str, StringConstraints(max_length=40)]] | None = Field(
        None, max_length=len(permissions.PERMISSIONS), description="narrower than the account's, if wanted"
    )
    project_ids: list[Short] | None = Field(None, max_length=200)
    environments: list[Short] | None = Field(None, max_length=50)


class TokenExchangeOut(BaseModel):
    access_token: str = Field(description="send it as Authorization: Bearer acs_…")
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int = Field(description="seconds")
    expires_at: datetime
    token_id: str
    org_id: str


def _account(row: ServiceAccount, active: int = 0) -> ServiceAccountOut:
    return ServiceAccountOut(
        id=row.id, name=row.name, description=row.description or "", role=row.role,  # type: ignore[arg-type]
        scopes=row.scopes, project_ids=row.project_ids, environments=row.environments,
        federations=[FederationRule.model_validate(f) for f in row.federations or []], disabled_at=row.disabled_at,
        created_by=row.created_by, created_at=row.created_at, active_tokens=active,
    )  # fmt: skip


def _token(t: PersonalToken) -> ServiceAccountTokenOut:
    return ServiceAccountTokenOut(
        id=t.id, name=t.name, prefix=t.prefix, role=t.role, scopes=t.scopes,  # type: ignore[arg-type]
        project_ids=t.project_ids, environments=t.environments, exchanged=bool(t.exchanged),
        created_at=t.created_at, expires_at=t.expires_at, last_used_at=t.last_used_at, revoked_at=t.revoked_at,
    )  # fmt: skip


async def _holder(request: Request, session: AsyncSession, user: CurrentUser, role: str) -> frozenset[str]:
    """What the caller may give: no role above their own, no permission they lack."""
    have, base = await own_permissions(request, session, user)
    if RANK[role] > RANK[base]:
        raise Forbidden(f"you cannot give a role above your own ('{base}')")
    return have


@router.get("/service-accounts", response_model=list[ServiceAccountOut])
async def list_service_accounts(
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    pages: paging.Pager = paging.pager(),
) -> list[ServiceAccountOut]:
    """The organisation's service accounts, by name (admins)."""
    svc = sa.ServiceAccountService(session)
    active = await svc.active_tokens(user.org_id)
    return [_account(r, active.get(r.id, 0)) for r in pages.window(await svc.list(user.org_id), lambda r: r.id)]


@router.post("/service-accounts", response_model=ServiceAccountOut, status_code=201)
async def create_service_account(
    body: ServiceAccountIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ServiceAccountOut:
    """A service account: an identity for CI and workloads with a role, and optionally the permissions, projects and
    environments it is confined to, and the outside identity tokens it trusts. Nobody gives one more than they have."""
    refuse_token(user, "make a service account")
    holder = await _holder(request, session, user, body.role)
    scopes = sa.check_scopes(body.scopes, body.role, holder)
    row = await sa.ServiceAccountService(session).create(
        user.org_id, user.id, name=body.name, description=body.description, role=body.role, scopes=scopes,
        project_ids=await sa.check_projects(session, user.org_id, body.project_ids),
        environments=await sa.check_environments(session, user.org_id, body.environments),
        federations=sa.check_federations(f.model_dump() for f in body.federations),
    )  # fmt: skip
    note(request, target=f"service_account={row.id}", name=row.name, role=row.role, scopes=row.scopes,
         project_ids=row.project_ids, environments=row.environments,
         federations=[f["issuer"] + " " + f["subject"] for f in row.federations])  # fmt: skip
    return _account(row)


@router.get("/service-accounts/{sa_id}", response_model=ServiceAccountOut)
async def get_service_account(
    sa_id: str, user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> ServiceAccountOut:
    svc = sa.ServiceAccountService(session)
    row = await svc.get(user.org_id, sa_id)
    return _account(row, (await svc.active_tokens(user.org_id)).get(row.id, 0))


@router.patch("/service-accounts/{sa_id}", response_model=ServiceAccountOut)
async def update_service_account(
    sa_id: str,
    body: ServiceAccountChange,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ServiceAccountOut:
    """Change an account; its tokens follow at once (a narrower role, scope or project list applies to them too)."""
    refuse_token(user, "change a service account")
    svc = sa.ServiceAccountService(session)
    row = await svc.get(user.org_id, sa_id)
    given = body.model_fields_set
    role = body.role or row.role
    holder = await _holder(request, session, user, role)
    changes: dict[str, object] = {}
    for k in ("name", "description", "disabled"):
        if k in given and getattr(body, k) is not None:
            changes[k] = getattr(body, k)
    if "role" in given and body.role is not None:
        changes["role"] = body.role
    if "role" in changes or "scopes" in given:
        changes["scopes"] = sa.check_scopes(body.scopes if "scopes" in given else row.scopes, role, holder)
    if "project_ids" in given:
        changes["project_ids"] = await sa.check_projects(session, user.org_id, body.project_ids)
    if "environments" in given:
        changes["environments"] = await sa.check_environments(session, user.org_id, body.environments)
    if "federations" in given:
        changes["federations"] = sa.check_federations(f.model_dump() for f in body.federations or [])
    row = await svc.update(row, changes)
    note(request, target=f"service_account={row.id}", changed=sorted(changes))
    return _account(row, (await svc.active_tokens(user.org_id)).get(row.id, 0))


@router.delete("/service-accounts/{sa_id}", status_code=204)
async def delete_service_account(
    sa_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Delete an account and its tokens (they stop at once). What it did stays attributed to it."""
    refuse_token(user, "delete a service account")
    svc = sa.ServiceAccountService(session)
    row = await svc.get(user.org_id, sa_id)
    note(request, target=f"service_account={row.id}", name=row.name)
    await svc.delete(row)
    return Response(status_code=204)


@router.get("/service-accounts/{sa_id}/tokens", response_model=list[ServiceAccountTokenOut])
async def list_service_account_tokens(
    sa_id: str,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    pages: paging.Pager = paging.pager(),
) -> list[ServiceAccountTokenOut]:
    """The account's tokens, newest first: revoked, expired and exchanged ones too."""
    row = await sa.ServiceAccountService(session).get(user.org_id, sa_id)
    found = await TokenService(session).list(user.org_id, service_account_id=row.id)
    return [_token(t) for t, _ in pages.window(found, lambda te: te[0].id)]


@router.post("/service-accounts/{sa_id}/tokens", response_model=ServiceAccountTokenCreated, status_code=201)
async def create_service_account_token(
    sa_id: str,
    body: ServiceAccountTokenIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ServiceAccountTokenCreated:
    """A token of the account (`Authorization: Bearer acs_…`), within the account's role and limits."""
    refuse_token(user, "make a service account's token")
    row = await sa.ServiceAccountService(session).get(user.org_id, sa_id)
    cap = (await org_settings.of_org(session, request.app.state.settings, user.org_id)).max_token_days
    if cap and (body.expires_in_days is None or body.expires_in_days > cap):
        raise InvalidInput(f"your organisation allows API tokens of at most {cap} days: choose a shorter lifetime")
    role = body.role or row.role
    if RANK[role] > RANK[row.role]:
        raise InvalidInput(f"a token cannot have more rights than its account: its role is '{row.role}'")
    await _holder(request, session, user, role)
    scopes = sa.check_scopes(body.scopes, role) if body.scopes is not None else None
    sa.within(scopes, row.scopes, "permissions")
    projects = await sa.check_projects(session, user.org_id, body.project_ids)
    sa.within(projects, row.project_ids, "projects")
    environments = await sa.check_environments(session, user.org_id, body.environments)
    sa.within(environments, row.environments, "environments")
    token, value = await TokenService(session).create(
        user.org_id, row.user_id, name=body.name, role=role, holder_role=row.role,
        expires_in_days=body.expires_in_days, scopes=scopes, project_ids=projects, environments=environments,
        service_account_id=row.id,
    )  # fmt: skip
    note(request, target=f"token_id={token.id}", service_account=row.id, role=role, scopes=scopes,
         project_ids=projects, environments=environments, expires_at=str(token.expires_at))  # fmt: skip
    return ServiceAccountTokenCreated(**_token(token).model_dump(), token=value)


@router.delete("/service-accounts/{sa_id}/tokens/{token_id}", status_code=204)
async def revoke_service_account_token(
    sa_id: str,
    token_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Revoke one of the account's tokens: it stops working at once."""
    row = await sa.ServiceAccountService(session).get(user.org_id, sa_id)
    await TokenService(session).revoke(user.org_id, token_id, service_account_id=row.id)
    note(request, service_account=row.id)
    return Response(status_code=204)


# ------------------------------------------------------------------------------------------- exchange ----
@public_router.post("/auth/token-exchange", response_model=TokenExchangeOut)
async def token_exchange(
    body: TokenExchangeIn, request: Request, session: AsyncSession = Depends(get_session)
) -> TokenExchangeOut:
    """Trade a workload's own identity token (GitHub Actions' OIDC token, a Kubernetes service account's) for a
    one-hour token of a service account that trusts it. No sign-in: the identity token is the credential. Every
    exchange is in the organisation's audit log, with the token's issuer and subject. An identity token is traded
    once: ask the platform for a new one for the next exchange."""
    settings = request.app.state.settings
    limiter = getattr(request.app.state, "ratelimit", None)
    if limiter is not None:  # by where the caller is, not by what it says: naming other accounts gives no new budget
        await limiter.hit((f"token-exchange-client:{client_network(request)}", sa.EXCHANGE_TRIES_PER_MINUTE))

    async def admit(org_id: str) -> None:  # the token it makes is refused outside them too
        own = await session.scalar(select(Organization.settings).where(Organization.id == org_id))
        networks.check(request, org_id, own, "workload identity")
        if limiter is not None:  # only what the account's own workloads ask: a stranger cannot use its budget up
            await limiter.hit((f"token-exchange:{body.service_account_id}", sa.EXCHANGES_PER_MINUTE))

    account, token, value, verified = await sa.ServiceAccountService(session).exchange(
        body.service_account_id, body.subject_token, public_only=settings.edition == "hosted", admit=admit,
        scopes=body.scopes, project_ids=body.project_ids, environments=body.environments,
        once=settings.workload_tokens_once,
    )  # fmt: skip
    await AuditRepo(session).add(
        AuditLog(
            org_id=account.org_id, actor_id=account.user_id, action="token_exchange", target=f"token_id={token.id}",
            detail={
                "method": "POST", "path": request.url.path, "status": 200, "caller": "workload identity",
                "service_account": account.id, "issuer": verified.rule["issuer"], "subject": verified.subject[:300],
            },
            ip=request.client.host if request.client else None,
        )
    )  # fmt: skip
    assert token.expires_at is not None  # an exchange's token always expires
    return TokenExchangeOut(
        access_token=value, expires_in=int(sa.EXCHANGED_TTL.total_seconds()), expires_at=token.expires_at,
        token_id=token.id, org_id=account.org_id,
    )  # fmt: skip
