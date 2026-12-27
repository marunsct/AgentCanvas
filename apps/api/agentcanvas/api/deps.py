"""FastAPI dependencies: settings, database session, current user, preconditions."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import AsyncIterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.db import rls
from agentcanvas.db.repositories import DEV_ORG, DEV_USER, ScopeRepo, UserRepo
from agentcanvas.db.session import Database
from agentcanvas.errors import Conflict, Forbidden, InvalidInput, NotFound, PreconditionRequired, Unauthorized
from agentcanvas.log import get_logger
from agentcanvas.security import permissions
from agentcanvas.security.auth import Authenticator, identity_for
from agentcanvas.services import (
    auth_cache,
    matura,
    mfa,
    networks,
    offboarding,
    operator,
    org_settings,
    read_audit,
    roles,
    sessions,
    sso_groups,
    tokens,
)
from agentcanvas.services import project_access as project_access_
from agentcanvas.settings import Settings

log = get_logger(__name__)


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    db: Database = request.app.state.db
    async with db.sessionmaker() as s:
        request.state.sessions = [*getattr(request.state, "sessions", []), s]
        yield s


async def get_read_session(request: Request) -> AsyncIterator[AsyncSession]:
    """A session on the database's read-only copy (AGENTCANVAS_DATABASE_READ_URL; the database itself when unset),
    for the lists and reports that may lag a little behind (OPS-12): never write with it. While the copy does not
    answer it is a session on the database."""
    db: Database = request.app.state.db
    async with db.read_session() as s:
        request.state.sessions = [*getattr(request.state, "sessions", []), s]
        yield s


async def release_sessions(request: Request) -> None:
    """Give the request's database connections back to the pool once the response starts: a stream can stay open
    for minutes and must not hold a connection meanwhile (M8-T5). A session used again simply reconnects."""
    for s in getattr(request.state, "sessions", []):
        await s.close()


@dataclass
class CurrentUser:
    # the role this request acts with: in the organisation, then (once `org_scope` saw the project a request names)
    # in that project (services/project_access.py); `org_role` stays the organisation's
    id: str
    org_id: str
    role: str
    email: str = ""
    memberships: dict[str, str] = field(default_factory=dict)  # org id -> role
    token_id: str | None = None  # signed in with a personal API token (G-13), not the identity provider
    # the identity provider's token claims (acr, amr: how the person signed in); None for API tokens and dev mode
    claims: dict[str, Any] | None = field(default=None, repr=False)
    org_role: str = ""  # the role in the organisation (an API token's lowers it)
    member_role: str = ""  # the membership's own role, before an API token lowers it
    token_role: str | None = None  # an API token's own role: the most it may do in any project
    session_id: str | None = None  # signed in with a web session cookie (`services/sessions.py`)
    # the membership's custom or ready-made role on top of `member_role` (SEC-4, `security/permissions.py`)
    custom_role: str | None = None
    # what this request may do, where it acts (the project it names, else the organisation): set by `role_policy`
    permissions: frozenset[str] | None = field(default=None, repr=False)
    # what the caller may do in the project(s) the request names, set by `org_scope`
    project_permissions: frozenset[str] | None = field(default=None, repr=False)
    # SEC-5: a service account's token (`acs_…`): the account; a token's scopes (permissions, or `operator`), the
    # projects and the environments it is confined to. None: no such limit (a sign-in, or a token without one)
    service_account_id: str | None = None
    scopes: frozenset[str] | None = None
    token_projects: frozenset[str] | None = None
    token_environments: frozenset[str] | None = None

    def __post_init__(self) -> None:
        self.org_role = self.org_role or self.role
        self.member_role = self.member_role or self.memberships.get(self.org_id) or self.role

    def can(self, permission: str) -> bool:
        """Whether this request may do what `permission` covers, where it acts (before `role_policy` ran: what the
        built-in role allows)."""
        found = self.permissions if self.permissions is not None else permissions.builtin(self.role)
        return permission in found


def _authenticator(request: Request) -> Authenticator:
    auth = getattr(request.app.state, "authenticator", None)
    if auth is None:
        auth = request.app.state.authenticator = Authenticator(request.app.state.settings)
    return auth


# declared as a security scheme so OpenAPI clients and Swagger UI know how to authenticate; absence is allowed here
# (dev mode needs no token) and turned into 401 problem+json below
bearer_scheme = HTTPBearer(
    auto_error=False, description="the identity provider's access token (OIDC mode), or a personal API token (act_…)"
)


async def current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    org: str | None = Header(None, alias="X-Org-Id", description="organisation to act in (default: last used)"),
    session: AsyncSession = Depends(get_session),
) -> CurrentUser:
    """The signed-in user and the organisation this request acts in, from an address the organisation's IP
    allow-list admits (403 otherwise, `services/networks.py`).

    `auth_mode = dev` (local work, tests): the seeded development admin. `oidc`: the bearer token's
    subject, provisioned on first sign-in; 401 without a valid token, 403 without a membership. `matura`: the
    token's organisation (`tid`) and the role its permissions give (`services/matura.py`). In every mode, a personal
    API token (`act_…`, `services/tokens.py`) acts as its owner in its own organisation, and the request's database
    sessions see only the organisation it acts in (Postgres row-level security, `db/rls.py`).

    A closed organisation refuses everyone (E-7), but for what its admins may still do while it is being deleted
    (`WHILE_DELETING`) and the operator API for the service's operators (`_operators`). A refused sign-in that names
    an organisation (the one it acts in, or the `X-Org-Id` asked for) is noted in that organisation's audit log
    (`sign_in_refused`, SEC-6a).
    """
    user: CurrentUser | None = None
    try:
        user = await _signed_in(request, credentials, org, session)
        own, state = await org_state(request, session, user.org_id)
        networks.check(request, user.org_id, own, "API token" if user.token_id else "sign-in")
        if user.claims is not None:  # the organisation may require multi-factor sign-in (services/mfa.py)
            mfa.check_org(request.app.state.settings, own, user.claims)
        if user.session_id is not None:  # a web session: the organisation's own timeouts, then note its use
            await _session_in_org(request, own)
        if state is not None:
            route = getattr(request.scope.get("route"), "path", request.url.path).removeprefix("/v1")
            # what an admin may still do is only while it is being deleted, not when Matura or the operator closed it
            deleting = state.deleted_at is None and state.by_matura is None and state.by_operator is None
            admin = deleting and user.role == "admin" and (request.method, route) in WHILE_DELETING
            if not admin and not _operators(request, user, route):
                refused = offboarding.refusal(state)
                refused.to_member = True  # they signed in: they are told who closed it, and why
                raise refused
    except (Unauthorized, Forbidden) as exc:
        _note_refusal(request, user, org, exc)
        raise
    if user.token_id and (per_minute := request.app.state.settings.api_token_rate_per_minute) > 0:
        await request.app.state.ratelimit.hit((f"token:{user.token_id}", per_minute))  # DEV-3: 429 when over
    return user


def _operators(request: Request, user: CurrentUser, route: str) -> bool:
    """Whether the request is an operator's of the service, on the operator API or asking who they are: that works
    whatever became of the organisation they work in, or the one who suspends their own could never resume it. The
    organisation's own data stays closed to them like to everyone else."""
    if not (route.startswith("/operator/") or (request.method, route) == ("GET", "/me")):
        return False
    return operator.is_operator(request.app.state.settings, user)


def _note_refusal(request: Request, user: CurrentUser | None, org: str | None, exc: Unauthorized | Forbidden) -> None:
    """Note a refused sign-in in the organisation it names (`services/read_audit.py` writes it, if that organisation
    exists). The same refusal from the same address within a minute counts once."""
    from agentcanvas.api.audit import credential_hint
    from agentcanvas.db.models import AuditLog

    noted = read_audit.of(request.app.state)
    org_id = user.org_id if user is not None else org
    if noted is None or not org_id:
        return
    ip = request.client.host if request.client else None
    reason, credential = exc.detail[:300], credential_hint(request)
    route = getattr(request.scope.get("route"), "path", request.url.path)
    detail = {"status": exc.status, "reason": reason, "credential": credential, "method": request.method,
              "route": route}  # fmt: skip
    row = AuditLog(org_id=org_id, actor_id=user.id if user is not None and user.role != "api" else None,
                   action="sign_in_refused", target=f"user_id={user.id}" if user is not None else f"org_id={org_id}",
                   detail=detail, ip=ip)  # fmt: skip
    noted.note(("refused", org_id, user.id if user else None, ip, credential.split(" ")[0], reason), row)


def _note_sign_in(request: Request, user: CurrentUser, token: str, claims: dict[str, Any] | None, how: str) -> None:
    """The first request of an identity provider's token on this server is a sign-in: noted in the organisation it
    acts in (`services/read_audit.py`), once per token while it lives."""
    from agentcanvas.db.models import AuditLog

    noted = read_audit.of(request.app.state)
    digest = auth_cache.token_key(token)
    if noted is None or not noted.first_sighting(digest, read_audit.token_expiry(claims)):
        return
    detail = {"method": how, "token_sha256": digest.hex()[:16], "acr": (claims or {}).get("acr"),
              "amr": (claims or {}).get("amr")}  # fmt: skip
    row = AuditLog(org_id=user.org_id, actor_id=user.id, action="sign_in", target=f"user_id={user.id}",
                   detail=detail, ip=request.client.host if request.client else None)  # fmt: skip
    noted.note(("sign_in", digest), row)


async def _session_in_org(request: Request, own: dict[str, Any] | None) -> None:
    """A web session acting in an organisation that set shorter timeouts than the server's must be within them; then
    its use is noted (at most once a minute, `services/sessions.py`)."""
    active: sessions.Active = request.state.auth_session
    if own and any(own.get(k) is not None for k in org_settings.SESSION_TIMEOUTS):
        sessions.check_org(active, org_settings.effective(request.app.state.settings, own))
    if sessions.touch_due(active):
        async with request.app.state.db.sessionmaker() as s:
            await sessions.touch(s, active)


async def org_state(
    request: Request, session: AsyncSession, org_id: str
) -> tuple[dict[str, Any] | None, offboarding.Closed | None]:
    """The organisation's settings and why it refuses access (None when open): read once per request, and kept
    for a few seconds (`services/auth_cache.py`)."""
    found = getattr(request.state, "org_state", None)
    if found is not None and found[0] == org_id:
        return found[1]
    cache = auth_cache.of(request.app.state)
    state = cache.get("org", org_id)
    if state is None:
        read_at = cache.generation
        state = await offboarding.state(session, org_id)
        cache.put("org", org_id, state, read_at)
    request.state.org_state = (org_id, state)
    return state


# what an admin of an organisation being deleted may still do: see who they are, read, take back or carry out the
# deletion's grace period (exporting the organisation's data)
WHILE_DELETING = {
    ("GET", "/me"),
    ("GET", "/org/deletion"),
    ("DELETE", "/org/deletion"),
    ("POST", "/org/export"),
    ("GET", "/org/export"),
    ("GET", "/org/export/{export_id}"),
    ("POST", "/org/export/{export_id}/link"),
    # a legal hold placed in the grace period keeps the organisation from being deleted (SEC-6a)
    ("GET", "/org/legal-holds"),
    ("POST", "/org/legal-holds"),
    ("POST", "/org/legal-holds/{legal_hold_id}/release"),
}


async def _signed_in(
    request: Request, credentials: HTTPAuthorizationCredentials | None, org: str | None, session: AsyncSession
) -> CurrentUser:
    """Who is calling and in which organisation; from here the request's database sessions see that organisation's
    rows only (Postgres row-level security, `db/rls.py`), in every sign-in mode."""
    user = await _caller(request, credentials, org, session)
    await rls.scope(session, user.org_id)
    return user


async def _caller(
    request: Request, credentials: HTTPAuthorizationCredentials | None, org: str | None, session: AsyncSession
) -> CurrentUser:
    settings: Settings = request.app.state.settings
    if credentials is not None and tokens.is_api_token(credentials.credentials):
        caller = await _token_caller(request, session, credentials.credentials)
        if org and org != caller.org_id:
            raise Forbidden(f"this API token acts in organisation '{caller.org_id}' only")
        return CurrentUser(
            id=caller.user_id, org_id=caller.org_id, email=caller.email,
            role=permissions.within(caller.role, caller.scopes),  # a narrowed admin token is no admin (SEC-5)
            memberships={caller.org_id: caller.role}, token_id=caller.token_id,
            member_role=caller.member_role or caller.role, token_role=caller.token_role or None,
            custom_role=caller.custom_role, service_account_id=caller.service_account_id, scopes=caller.scopes,
            token_projects=caller.project_ids, token_environments=caller.environments,
        )  # fmt: skip
    if settings.auth_mode == "dev":
        return CurrentUser(id=DEV_USER, org_id=DEV_ORG, role="admin", memberships={DEV_ORG: "admin"})
    if credentials is None or not credentials.credentials:
        if settings.session_mode == "cookie" and (raw := sessions.session_cookie(settings, request.cookies)):
            return await _session_caller(request, session, raw, org)
        if settings.session_mode == "cookie":
            raise Unauthorized("sign in: open /api/v1/auth/login, or send Authorization: Bearer <token>")
        raise Unauthorized("sign in: send Authorization: Bearer <token>")
    if settings.auth_mode == "saml":  # SAML signs in the web app only: no token of the identity provider is accepted
        raise Unauthorized("this server signs people in with SAML: use the web app, or an API token (act_…)")
    identity = await _authenticator(request).verify(credentials.credentials)
    mfa.check_server(settings, identity.claims)  # before anyone is provisioned from a token that lacks it
    if settings.auth_mode == "matura":  # the token names the organisation and the permissions (TS9a)
        uid, org_id, role, email, memberships = await matura.sign_in(
            session, identity.claims, org, matura.portal_base(settings)
        )
        found = CurrentUser(
            id=uid, org_id=org_id, role=role, email=email, memberships=memberships, claims=identity.claims
        )
        _note_sign_in(request, found, credentials.credentials, identity.claims, "matura")
        return found
    cache = auth_cache.of(request.app.state)
    key = (auth_cache.token_key(credentials.credentials), org)
    if (known := cache.get("sign_in", key)) is not None:
        return replace(known, memberships=dict(known.memberships), claims=identity.claims)
    read_at = cache.generation
    user = await _provisioned(request, session, identity, org, bearer=True)
    cache.put("sign_in", key, replace(user, claims=None), read_at)
    _note_sign_in(request, user, credentials.credentials, identity.claims, "bearer")
    return user


async def _session_caller(request: Request, session: AsyncSession, raw: str, org: str | None) -> CurrentUser:
    """The person a web session cookie belongs to (`AGENTCANVAS_SESSION_MODE=cookie`, `services/sessions.py`). The
    session is looked up on every request, so one that ended is refused at once on every server; who the person is
    in which organisation is kept for a few seconds, as for a bearer token. A change needs the CSRF value too."""
    settings: Settings = request.app.state.settings
    active = await sessions.resolve(session, settings, raw)
    sessions.check_csrf(settings, raw, request.method, request.headers.get(sessions.CSRF_HEADER))
    mfa.check_server(settings, active.claims)  # the server may have asked for more since they signed in
    request.state.auth_session = active
    cache = auth_cache.of(request.app.state)
    key = ("session", active.id, org)
    if (known := cache.get("sign_in", key)) is not None:
        return replace(known, memberships=dict(known.memberships), claims=active.claims)
    read_at = cache.generation
    user = await _provisioned(request, session, identity_for(settings, active.method, active.claims), org)
    if user.id != active.user_id:  # the provider's subject now names someone else: never act as them
        raise Unauthorized("this session belongs to another account: sign in again")
    user.session_id = active.id
    cache.put("sign_in", key, replace(user, claims=None), read_at)
    return user


async def web_sign_in(request: Request, session: AsyncSession, identity: Any) -> CurrentUser:
    """A person who just signed in to the web app (cookie sessions, `api/v1/auth.py`): provisioned exactly as a bearer
    token's caller is, in their default organisation."""
    return await _provisioned(request, session, identity, None)


async def _token_caller(request: Request, session: AsyncSession, token: str) -> tokens.TokenCaller:
    """Who a personal API token acts as, kept for a few seconds (`services/auth_cache.py`); its expiry is checked
    every time."""
    cache = auth_cache.of(request.app.state)
    key = auth_cache.token_key(token)
    known: tokens.TokenCaller | None = cache.get("token", key)
    if known is not None and (known.expires_at is None or known.expires_at > datetime.now(UTC)):
        return known
    read_at = cache.generation
    caller = await tokens.TokenService(session).authenticate(token)
    cache.put("token", key, caller, read_at)
    return caller


async def _provisioned(
    request: Request, session: AsyncSession, identity: Any, org: str | None, *, bearer: bool = False
) -> CurrentUser:
    """The OIDC caller from the database: provisioned on first sign-in, roles from the provider's groups. A `bearer`
    token issued before the person last signed out everywhere (or an admin signed them out) is refused."""
    settings: Settings = request.app.state.settings
    repo = UserRepo(session)
    # only a verified email is stored: invitations and the admin bootstrap match people by it
    email = identity.email if identity.email_verified else ""
    kind = getattr(identity, "kind", "oidc")  # oidc or saml: each keeps its own subjects
    user, first = await repo.provision(identity.subject, email, identity.name, identity.email_verified, kind=kind)
    uid, user_email = user.id, user.email  # read before anything below commits or rolls back
    if bearer and user.sessions_valid_after is not None:
        issued = identity.claims.get("iat")
        valid_after = user.sessions_valid_after
        valid_after = valid_after if valid_after.tzinfo else valid_after.replace(tzinfo=UTC)
        if not isinstance(issued, int | float) or isinstance(issued, bool) or issued < valid_after.timestamp():
            raise Unauthorized("this sign-in was ended (signed out everywhere, or by an admin): sign in again")
    await sso_groups.apply(  # the provider's groups decide roles (G-13)
        session, uid, identity.claims, add_members=settings.sso_groups_add_members
    )
    memberships = await repo.memberships(uid)
    # bootstrap happens once, at the first sign-in with a verified email (a first try without one, e.g. Entra ID
    # before AGENTCANVAS_OIDC_TRUST_EMAIL, must not lose it): removing a bootstrap admin later sticks
    if (
        first
        and not memberships
        and identity.email_verified
        and identity.email.lower() in {e.lower() for e in settings.bootstrap_admin_emails}
    ):
        memberships = await repo.bootstrap_admin(uid, DEV_ORG)
    if not memberships and (invited := await repo.invitations(uid)):
        # nowhere else to be: the first invitation needs no acceptance (it does when it would move them)
        await repo.answer(uid, invited[0][0].id, accept=True)
        memberships = await repo.memberships(uid)
    if not memberships:
        if not identity.email_verified and kind == "saml":
            log.warning("saml.no_email", email_attr=settings.saml_email_attr)
            raise Forbidden(
                "you are not a member of any organisation, and your SAML sign-in carries no email to match an "
                "invitation by: ask the operator to have the identity provider send an email attribute (or name it in "
                "AGENTCANVAS_SAML_EMAIL_ATTR)"
            )
        if not identity.email_verified:  # invitations and the admin bootstrap match people by a verified email
            log.warning("oidc.email_unverified", email_claim=settings.oidc_email_claim, has_email=bool(identity.email))
            raise Forbidden(
                "you are not a member of any organisation, and your sign-in carries no verified email to match an "
                f"invitation by ('{settings.oidc_email_claim}' claim"
                + (" without email_verified" if identity.email else " missing")
                + "): ask the operator to check the provider's token, or to set AGENTCANVAS_OIDC_TRUST_EMAIL=true "
                "if it never sends email_verified (Entra ID)"
            )
        raise Forbidden("you are not a member of any organisation; ask an admin to invite you")
    # the organisation used last, passing over one being deleted when there is another
    closed = await offboarding.closed_among(session, list(memberships)) if len(memberships) > 1 else set()
    default = next((o for o in memberships if o not in closed), next(iter(memberships)))
    org_id = org or default
    if org_id not in memberships:
        raise Forbidden(f"you are not a member of organisation '{org_id}'")
    if org_id != default:
        await repo.used(uid, org_id)  # choosing another organisation makes it the default
    return CurrentUser(
        id=uid, org_id=org_id, role=memberships[org_id], email=user_email, memberships=memberships,
        claims=identity.claims, custom_role=await repo.custom_role(uid, org_id),
    )  # fmt: skip


# path/query parameters that name a resource, and its kind (M7-T2)
SCOPED_PARAMS = {
    "project_id": "project",
    "wf_id": "workflow",
    "workflow_id": "workflow",
    "thread_id": "thread",
    "run_id": "run",
    "dep_id": "deployment",
    "trigger_id": "trigger",
    "interrupt_id": "interrupt",
    "ds_id": "dataset",
    "evaluator_id": "evaluator",
    "exp_id": "experiment",
    "oev_id": "online_evaluator",
    "aq_id": "annotation_queue",
    "item_id": "annotation_item",
    "kb_id": "knowledge_base",
    "req_id": "release_request",
    "batch_id": "batch",
}


async def project_access(request: Request, session: AsyncSession, user: CurrentUser) -> project_access_.Access:
    """The caller's access to the organisation's projects, looked up once per request and kept for a few seconds
    (`services/auth_cache.py`)."""
    found = getattr(request.state, "project_access", None)
    if found is None:
        cache = auth_cache.of(request.app.state)
        key = (
            user.org_id, user.id, user.member_role, user.token_role, user.custom_role, user.service_account_id,
            user.token_projects, user.scopes,
        )  # fmt: skip
        found = cache.get("access", key)
        if found is None:
            read_at = cache.generation
            own, _ = await org_state(request, session, user.org_id)
            if user.service_account_id is not None:  # no bindings: the projects it was given are its own (SEC-5)
                only = user.token_projects
                found = project_access_.Access(
                    user.member_role, project_access_.private(own), {p: user.member_role for p in only or ()},
                    user.token_role, only=only, scopes=user.scopes,
                )  # fmt: skip
            else:
                found = await project_access_.load(
                    session, user.org_id, user.id, user.member_role, user.token_role,
                    private=project_access_.private(own), custom_role=user.custom_role,
                    defs=await org_roles(request, session, user.org_id), only=user.token_projects, scopes=user.scopes,
                )  # fmt: skip
            cache.put("access", key, found, read_at)
        request.state.project_access = found
    return found


async def org_roles(request: Request, session: AsyncSession, org_id: str) -> dict[str, permissions.RoleDef]:
    """The organisation's custom roles (SEC-4), kept for a few seconds like the rest (`services/auth_cache.py`)."""
    cache = auth_cache.of(request.app.state)
    found = cache.get("roles", org_id)
    if found is None:
        read_at = cache.generation
        found = await roles.definitions(session, org_id)
        cache.put("roles", org_id, found, read_at)
    return found


async def own_permissions(request: Request, session: AsyncSession, user: CurrentUser) -> tuple[frozenset[str], str]:
    """What the caller's role in the organisation has (a custom role's permissions, SEC-4; an API token made with a
    lower role, no more than that role's), and the built-in base it ranks as: the most they may hand out to anyone."""
    defs = await org_roles(request, session, user.org_id) if roles.is_custom(user.custom_role) else None
    perms = permissions.of(user.member_role, user.custom_role, defs)
    perms = permissions.narrowed(project_access_.capped(perms, user.member_role, user.token_role), user.scopes)
    return perms, user.org_role


async def org_permissions(request: Request, session: AsyncSession, user: CurrentUser) -> frozenset[str]:
    """What the caller may do in the organisation itself: `own_permissions`, without publishing for those who build
    when the organisation separates the two (`security/permissions.separated`)."""
    perms, base = await own_permissions(request, session, user)
    own, _ = await org_state(request, session, user.org_id)
    return permissions.separated(perms, base, roles.separate_publish(own))


async def org_scope(
    request: Request, user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> None:
    """Every resource a request names must belong to the caller's organisation, and to a project they may see.

    Another organisation's resource, or a private project's the caller is not a member of (E-10), answers 404,
    exactly like a missing one, so ids cannot be probed. The caller's role becomes their role in that project
    (`user.role`; the organisation's stays in `user.org_role`). Runs on every signed-in route, before `role_policy`;
    list endpoints without an id filter by `user.org_id` and the projects the caller sees themselves.
    """
    named = {**request.query_params, **request.path_params}
    repo = ScopeRepo(session)
    found: list[str] = []
    perms: frozenset[str] | None = None
    for param, kind in SCOPED_PARAMS.items():
        rid = named.get(param)
        if not rid:
            continue
        owner = await repo.owner(kind, rid)
        if owner is None or owner[0] != user.org_id:
            raise NotFound(f"{kind} '{rid}' not found")
        access = await project_access(request, session, user)
        role = access.role_in(owner[1])
        if role is None:
            raise NotFound(f"{kind} '{rid}' not found")
        found.append(role)
        here = access.permissions_in(owner[1]) or frozenset()
        perms = here if perms is None else perms & here
    if found:
        user.role = permissions.within(project_access_.lowest(found), user.scopes)
        own, _ = await org_state(request, session, user.org_id)
        user.project_permissions = permissions.separated(perms or frozenset(), user.role, roles.separate_publish(own))


# Roles (M7-T3, SEC-4), weakest first. user: runs the apps shared with them. viewer: read only. reviewer: read and
# answer inbox items. builder: build, run, publish. admin: everything, including members. What each may do is a set of
# permissions (`security/permissions.py`); the tables below say the weakest built-in role each request needs, and
# every permission's level matches them (tests/test_permissions.py)
ROLES = permissions.ROLES
RANK = permissions.RANK
# requests that need something other than the default (reads: viewer; any other method: builder)
ROLE_EXCEPTIONS = {
    ("POST", "/workflows/{wf_id}/validate"): "viewer",  # read-only checks
    ("POST", "/expressions/check"): "viewer",
    ("POST", "/inbox/{interrupt_id}/decision"): "reviewer",
    ("POST", "/workflows/{wf_id}/inbox/decisions"): "reviewer",
    ("POST", "/threads/{thread_id}/resume"): "reviewer",
    ("POST", "/annotation-queues/{aq_id}/items"): "reviewer",  # reviewers add runs by hand and review them (S13)
    ("POST", "/annotation-items/{item_id}/annotations"): "reviewer",
    ("POST", "/me/invitations/{org_id}/accept"): "user",  # anyone answers their own invitations
    ("DELETE", "/me/invitations/{org_id}"): "user",
    ("PUT", "/me/preferences"): "user",  # anyone keeps their own preferences
    ("POST", "/me/tokens"): "user",  # anyone makes API tokens for themselves, with at most their own role
    ("DELETE", "/me/tokens/{token_id}"): "user",  # and revokes them
    ("DELETE", "/me/sessions"): "user",  # anyone signs themselves out everywhere
    ("DELETE", "/me/sessions/{session_id}"): "user",  # and ends one of their own web sessions
    # anyone connects their own app connector (a reviewer resumes a run with their own connection); the endpoints
    # check ownership, keep the service identity for admins and refuse API tokens for the sign-in (G-7)
    ("POST", "/connections/authorize"): "user",
    ("POST", "/connections/callback"): "user",
    ("DELETE", "/connections/{connection_id}"): "user",
    # business connectors likewise: connect your own (OAuth or a key) and test it; the service identity is admins'
    ("POST", "/connectors/{connector_id}/authorize"): "user",
    ("PUT", "/connectors/{connector_id}/credentials"): "user",
    ("POST", "/connectors/{connector_id}/test"): "user",
    ("POST", "/connectors/{connector_id}/options/{action}"): "builder",  # what a field may be: read, not changed
    ("GET", "/connectors/{connector_id}/browse"): "builder",  # a knowledge source's folder (admins: the endpoint)
    ("PUT", "/org/connectors/{connector_id}"): "admin",  # which connectors the organisation uses, and its OAuth apps
    ("POST", "/org/connectors/from-openapi"): "admin",  # the organisation's own connector, from an OpenAPI document
    ("DELETE", "/org/connectors/{connector_id}"): "admin",  # and removing it
    ("POST", "/workflows/{wf_id}/copilot/messages"): "viewer",  # Ask mode for everyone; Build checks for builder
    ("POST", "/workflows/{wf_id}/copilot/stop"): "viewer",  # stop your own answer, in either mode
    ("POST", "/projects/{project_id}/runs/ask"): "viewer",  # a question about runs everyone may read; changes nothing
    ("POST", "/projects/{project_id}/manifest/plan"): "viewer",  # what applying files would change; changes nothing
    ("POST", "/projects/import/plan"): "viewer",  # what a new project from files would hold; makes nothing
    ("POST", "/projects/{project_id}/packs/inspect"): "viewer",  # what a pack holds (COMP-10); changes nothing
    ("DELETE", "/workflows/{wf_id}/copilot"): "viewer",  # anyone starts their own chat over
    ("POST", "/workflows/{wf_id}/copilot/threads/{conv_id}/open"): "viewer",  # their own conversations
    ("PATCH", "/workflows/{wf_id}/copilot/threads/{conv_id}"): "viewer",
    ("DELETE", "/workflows/{wf_id}/copilot/threads/{conv_id}"): "viewer",
    ("PUT", "/workflows/{wf_id}/gates/{environment}"): "admin",  # a builder must not lower the bar they publish over
    ("DELETE", "/workflows/{wf_id}/gates/{environment}"): "admin",
    ("PUT", "/projects/{project_id}/trace-export"): "admin",  # run inputs and outputs leave the server
    ("DELETE", "/projects/{project_id}/trace-export"): "admin",
    ("GET", "/deployments/{dep_id}/share"): "builder",  # the link is a capability: builders hand it out (S23)
    ("GET", "/deployments/{dep_id}/keys"): "builder",  # who holds which key, and when each was last used
    ("POST", "/workflows/{wf_id}/presence"): "viewer",  # anyone who has the editor open is shown as being here (G-4)
    ("DELETE", "/workflows/{wf_id}/presence/{session_id}"): "viewer",
    ("POST", "/knowledge/{kb_id}/search"): "viewer",
    ("DELETE", "/org"): "admin",  # deleting the organisation (E-7)
    ("GET", "/status"): "user",  # public: the service's status for a status page (OPS-7a)
    ("POST", "/auth/token-exchange"): "user",  # public: a workload's identity token is the check (SEC-5)
    ("PATCH", "/projects/{project_id}"): "admin",  # a project's name and existence are the organisation's
    ("DELETE", "/projects/{project_id}"): "admin",  # a read: what a Search knowledge block would find (S24)
    ("PUT", "/projects/{project_id}/workspace"): "admin",  # which Matura workspace a project lives in
    ("GET", "/projects/{project_id}/spending-caps"): "admin",  # spending caps are the (project) admin's control
    ("PUT", "/projects/{project_id}/spending-caps"): "admin",
    ("PUT", "/projects/{project_id}/run-limit"): "admin",  # its share of the organisation's run queue (OPS-4)
    ("PUT", "/projects/{project_id}/members"): "admin",  # who works in a project: its admins (E-10)
    ("DELETE", "/projects/{project_id}/members/{member_id}"): "admin",
    # a release's approvers: admins, or the roles the environment's rule names (services/releases.py checks which)
    ("POST", "/release-requests/{req_id}/approve"): "reviewer",
    ("POST", "/release-requests/{req_id}/reject"): "reviewer",
}


def required_role(method: str, path: str) -> str:
    """The weakest role allowed `method` on the route template `path` (with or without the /v1 prefix)."""
    path = path.removeprefix("/v1")
    # the log, spending, everyone's tokens, service accounts, the SCIM token, where notifications and event webhooks
    # go, which runs a guard stopped, the organisation's deletion and its export, legal holds, every project's
    # workflows that use a retiring model or that a policy would refuse: admins only
    if path.startswith((
        "/org/audit", "/org/spending", "/org/tokens", "/org/service-accounts", "/org/scim", "/org/notifications",
        "/org/deletion", "/org/export", "/org/webhooks", "/org/guards/events", "/org/rotation",
        "/org/legal-holds", "/org/models/retiring", "/org/policies/blocking-preview", "/server/",
    )):  # fmt: skip
        return "admin"
    if path.startswith("/org/") and path.endswith("/export"):  # someone else's data (E-7)
        return "admin"
    if path.startswith("/org/connectors/") and "/connections" in path:  # the organisation's app accounts, who uses them
        return "admin"
    # your own account, the apps shared with you, what waits for you by name, the user guide
    if path in ("/me", "/apps", "/waiting", "/guide") or path.startswith(("/me/", "/apps/", "/waiting/", "/guide/")):
        return "user"
    if path.startswith("/operator/"):  # the service's operators, whatever their role (api/v1/operator.py checks)
        return "user"
    if path.startswith("/org/"):
        return "viewer" if method == "GET" else "admin"
    if (method, path) in ROLE_EXCEPTIONS:
        return ROLE_EXCEPTIONS[(method, path)]
    return "viewer" if method in ("GET", "HEAD", "OPTIONS") else "builder"


# requests where the organisation role counts, not the role in the project they name: a project's name, existence and
# workspace are the organisation's, and so is where its traces (run inputs and outputs) may be sent
ORG_ROLE_ROUTES = {
    ("PATCH", "/projects/{project_id}"),
    ("DELETE", "/projects/{project_id}"),
    ("PUT", "/projects/{project_id}/workspace"),
    ("PUT", "/projects/{project_id}/trace-export"),
    ("DELETE", "/projects/{project_id}/trace-export"),
}


async def role_policy(
    request: Request,
    user: CurrentUser = Depends(current_user),
    _scope: None = Depends(org_scope),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Every signed-in route needs the permission its method and path call for (403 otherwise,
    `security/permissions.required`): what the caller's role allows in the project the request names (after
    `org_scope`), else in the organisation. The built-in roles allow exactly what `required_role` says."""
    request.state.user = user  # the audit log's actor (M7-T4)
    route = request.scope.get("route")
    path = getattr(route, "path", request.url.path).removeprefix("/v1")
    needed = permissions.required(request.method, path)
    org_level = (
        path in ("/org", "/me")
        or path.startswith(("/org/", "/server/", "/me/", "/operator/"))
        or (request.method, path) in ORG_ROLE_ROUTES
    )
    in_project = not org_level and user.project_permissions is not None
    perms = user.project_permissions if in_project else await org_permissions(request, session, user)
    if not in_project and user.token_projects is not None:  # a token confined to projects (SEC-5) reads around them
        perms = (perms or frozenset()) & CONFINED_OUTSIDE
    user.permissions = perms
    if needed is None or needed in (perms or frozenset()):
        return
    if user.scopes is not None and needed not in user.scopes:  # a token's own limit, whatever its role
        raise Forbidden(i18n.said("role.token", needed=needed))
    role = user.role if in_project else user.org_role
    name = user.custom_role if user.custom_role and role == user.org_role else role  # a project's own role: its base
    where = "project" if in_project else "org"
    level = permissions.level(needed)
    if RANK.get(role, -1) >= RANK[level]:  # the role's rank would do: a custom role or the organisation took it away
        raise Forbidden(i18n.said(f"role.permission.{where}", name=name, needed=needed))
    raise Forbidden(i18n.said(f"role.level.{where}", name=name, level=level, needed=needed))


def also(user: CurrentUser, needed: str, said: str, **values: Any) -> None:
    """The request does something besides what its route is for (saves a secret, writes code, makes tests), and that
    needs its own permission as if it had been asked for alone (`permissions.SIDE_EFFECTS` lists where). `said`: the
    message that says what, and what to do without it. Call it before anything is written."""
    if needed not in (user.permissions or frozenset()):
        raise Forbidden(i18n.said(said, needed=needed, **values), permissions=[needed])


# what a token confined to some projects (SEC-5) may do where a request names none of them: read (the project list
# and the organisation's pages show it only what it may see) and use the apps shared with it, never change anything
CONFINED_OUTSIDE = frozenset({"workspace.read", "apps.use"})


def refuse_token(user: CurrentUser, what: str) -> None:
    """`what` hands out access that would outlive the caller's API token being revoked (another token, the SCIM
    token, a seat, a role through groups): it needs a real sign-in."""
    if user.token_id:
        raise Forbidden(f"sign in to {what}: an API token cannot, so a leaked one cannot outlive its revocation")


def members_here(settings: Settings = Depends(get_settings_dep)) -> None:
    """With Matura, members, invitations and roles are managed there: the local endpoints refuse changes."""
    if settings.auth_mode == "matura":
        raise Conflict("members and roles are managed" + matura.portal_hint(matura.portal_base(settings)))


def if_match(if_match: str | None = Header(default=None, alias="If-Match")) -> int:
    """Parse `If-Match: "<version>"` (optimistic locking). Missing header -> 428."""
    if if_match is None:
        raise PreconditionRequired("send If-Match with the workflow version you edited (from ETag)")
    try:
        return int(if_match.strip().removeprefix("W/").strip('"'))
    except ValueError as exc:
        raise InvalidInput(f"If-Match must be a version number, got '{if_match}'") from exc


def attachment(filename: str) -> dict[str, str]:
    """The `Content-Disposition` of a download: an ASCII `filename` for every client and, when the name has other
    characters, the real one as `filename*` (RFC 6266/5987). A header is Latin-1 only: a raw "日本" would be a 500."""
    plain = unicodedata.normalize("NFKD", filename).encode("ascii", "ignore").decode()
    plain = re.sub(r"\s+", " ", re.sub(r'["\\\x00-\x1f\x7f]', "_", plain)).strip() or "download"
    if plain == filename:
        return {"Content-Disposition": f'attachment; filename="{plain}"'}
    return {"Content-Disposition": f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(filename, safe='')}"}
