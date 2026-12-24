"""Personal API tokens (G-13): Settings > You > API tokens, and the organisation's list for admins.

A token is shown once, when it is made; afterwards only its first characters are. Making a token needs a real
sign-in: a token cannot make another one (that would let a leaked token outlive its revocation). For the same reason a
token cannot make the SCIM token, invite or remove members, or change the groups-to-roles table (`refuse_token`).

A token may be narrowed (SEC-5): to some of the permissions its role has (`scopes`), to some of the projects its
owner sees, and to some environments. An operator of the service may make a token with the single scope
`operator`, for the operator API alone (`api/v1/operator.py`): it can do nothing in any organisation.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session, own_permissions, project_access, refuse_token
from agentcanvas.db.models import PersonalToken
from agentcanvas.errors import Forbidden, InvalidInput
from agentcanvas.security import permissions
from agentcanvas.services import operator, org_settings
from agentcanvas.services import service_accounts as sa
from agentcanvas.services.tokens import RANK, TokenService

router = APIRouter(tags=["tokens"])
Role = Literal["admin", "builder", "reviewer", "viewer", "user"]


class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=100, description="what the token is for, e.g. 'CI pipeline'")
    role: Role | None = Field(None, description="the most it may do; default: your role now")
    expires_in_days: int | None = Field(90, ge=1, le=3650, description="null: never expires")
    scopes: list[Annotated[str, StringConstraints(max_length=40)]] | None = Field(
        None, max_length=len(permissions.SCOPES),
        description="the permissions it may use (of its role's); null: all of them. ['operator'] alone: the operator "
        "API only, for the service's operators",
    )  # fmt: skip
    project_ids: list[Annotated[str, StringConstraints(min_length=1, max_length=200)]] | None = Field(
        None, max_length=200, description="the projects it sees (of yours); null: all you see"
    )
    environments: list[Annotated[str, StringConstraints(min_length=1, max_length=200)]] | None = Field(
        None, max_length=50, description="where it may publish, promote, roll back or take down; null: anywhere"
    )


class TokenOut(BaseModel):
    id: str
    name: str
    prefix: str = Field(description="the token's first characters, to tell tokens apart")
    role: Role
    user_id: str
    email: str
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None
    scopes: list[str] | None = None
    project_ids: list[str] | None = None
    environments: list[str] | None = None


class TokenCreated(TokenOut):
    token: str = Field(description="the token itself: shown this once, store it now")


def _out(t: PersonalToken, email: str) -> TokenOut:
    return TokenOut(
        id=t.id, name=t.name, prefix=t.prefix, role=t.role, user_id=t.user_id, email=email,  # type: ignore[arg-type]
        created_at=t.created_at, expires_at=t.expires_at, last_used_at=t.last_used_at, revoked_at=t.revoked_at,
        scopes=t.scopes, project_ids=t.project_ids, environments=t.environments,
    )  # fmt: skip


async def _scopes(request: Request, session: AsyncSession, user: CurrentUser, role: str, scopes: list[str] | None):
    """The token's scopes as stored: permissions the token's role and its maker have, or the operator API's alone."""
    if scopes is None:
        return None
    if permissions.OPERATOR in scopes:
        if set(scopes) != {permissions.OPERATOR}:
            raise InvalidInput("the operator scope stands alone: such a token does nothing in the organisation")
        if not operator.is_operator(request.app.state.settings, user):
            raise Forbidden(
                "only the operators of this service (AGENTCANVAS_OPERATOR_EMAILS) may", code="operator_only"
            )
        return [permissions.OPERATOR]
    have, _ = await own_permissions(request, session, user)
    if RANK[role] < RANK[user.org_role]:  # a token of a lower role has no more than that role's built-in permissions
        have = have & permissions.builtin(role)
    unknown = sorted(set(scopes) - permissions.SCOPES)
    if unknown:
        raise InvalidInput("unknown permissions: " + ", ".join(unknown))
    if beyond := sorted(set(scopes) - have):
        raise InvalidInput("a token cannot have permissions you (or its role) do not: " + ", ".join(beyond))
    return sorted(set(scopes))


async def _projects(request: Request, session: AsyncSession, user: CurrentUser, ids: list[str] | None):
    """Projects the maker sees (another organisation's, or a private one they are not in, is unknown)."""
    if ids is None:
        return None
    found = await sa.check_projects(session, user.org_id, ids)
    access = await project_access(request, session, user)
    if hidden := [p for p in found or [] if access.role_in(p) is None]:
        raise InvalidInput("no such project: " + ", ".join(hidden))
    return found


@router.get("/me/tokens", response_model=list[TokenOut])
async def my_tokens(
    request: Request,
    response: Response,
    limit: int | None = Query(None, ge=1, le=500, description="at most this many (default: every token)"),
    cursor: str | None = paging.cursor_query(),
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[TokenOut]:
    """Your API tokens in this organisation, newest first (revoked ones too, marked); a page at a time with `limit`
    and `cursor` (`X-Next-Cursor`, `Link`)."""
    found = await TokenService(session).list(user.org_id, user.id)
    rows, next_cursor = paging.window(found, limit, cursor, lambda te: te[0].id)
    paging.next_link(request, response, next_cursor)
    return [_out(t, e) for t, e in rows]


@router.post("/me/tokens", response_model=TokenCreated, status_code=201)
async def create_token(
    body: TokenIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TokenCreated:
    """Make an API token that acts as you in this organisation (`Authorization: Bearer act_…`)."""
    refuse_token(user, "make an API token")
    cap = (await org_settings.of_org(session, request.app.state.settings, user.org_id)).max_token_days
    if cap and (body.expires_in_days is None or body.expires_in_days > cap):
        raise InvalidInput(f"your organisation allows API tokens of at most {cap} days: choose a shorter lifetime")
    role = body.role or user.role
    if RANK[role] > RANK[user.role]:
        raise Forbidden(f"a token cannot have more rights than you: your role is '{user.role}'")
    row, value = await TokenService(session).create(
        user.org_id, user.id, name=body.name.strip() or "API token", role=role,
        holder_role=user.role, expires_in_days=body.expires_in_days,
        scopes=await _scopes(request, session, user, role, body.scopes),
        project_ids=await _projects(request, session, user, body.project_ids),
        environments=await sa.check_environments(session, user.org_id, body.environments),
    )  # fmt: skip
    note(
        request, target=f"token_id={row.id}", name=row.name, role=row.role, expires_at=str(row.expires_at),
        scopes=row.scopes, project_ids=row.project_ids, environments=row.environments,
    )  # fmt: skip
    return TokenCreated(**_out(row, user.email).model_dump(), token=value)


@router.delete("/me/tokens/{token_id}", status_code=204)
async def revoke_my_token(
    token_id: str, user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> Response:
    """Revoke one of your tokens: it stops working at once."""
    await TokenService(session).revoke(user.org_id, token_id, user.id)
    return Response(status_code=204)


@router.get("/org/tokens", response_model=list[TokenOut])
async def org_tokens(
    request: Request,
    response: Response,
    limit: int | None = Query(None, ge=1, le=500, description="at most this many (default: every token)"),
    cursor: str | None = paging.cursor_query(),
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> list[TokenOut]:
    """Every member's API tokens in this organisation (admins); a page at a time with `limit` and `cursor`
    (`X-Next-Cursor`, `Link`)."""
    rows, next_cursor = paging.window(await TokenService(session).list(user.org_id), limit, cursor, lambda te: te[0].id)
    paging.next_link(request, response, next_cursor)
    return [_out(t, e) for t, e in rows]


@router.delete("/org/tokens/{token_id}", status_code=204)
async def revoke_org_token(
    token_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Revoke any member's token (admins), e.g. one that leaked."""
    row = await TokenService(session).revoke(user.org_id, token_id)
    note(request, owner=row.user_id)
    return Response(status_code=204)
