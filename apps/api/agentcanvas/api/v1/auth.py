"""Sign-in configuration for the web app and the signed-in user (M7-T1), and the web app's own sign-in when the API
keeps the session (`AGENTCANVAS_SESSION_MODE=cookie`): login, callback, logout, the identity provider's back-channel
logout, and each person's sessions (`services/sessions.py`). SAML sign-in has its own routes (`api/v1/saml.py`) and
finishes here (`complete_sign_in`)."""

from __future__ import annotations

import html
import secrets
from datetime import datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.api import paging
from agentcanvas.api.deps import (
    CurrentUser,
    _authenticator,
    current_user,
    get_session,
    get_settings_dep,
    members_here,
    org_state,
    web_sign_in,
)
from agentcanvas.db.models import AppUser, AuditLog, Organization
from agentcanvas.db.repositories import AuditRepo, UserRepo
from agentcanvas.errors import DomainError, NotFound, Unauthorized
from agentcanvas.log import get_logger
from agentcanvas.security import oidc_code
from agentcanvas.security.auth import identity_for
from agentcanvas.services import matura as matura_svc
from agentcanvas.services import mfa, offboarding, sessions
from agentcanvas.services import operator as operator_svc
from agentcanvas.settings import Settings

log = get_logger(__name__)

public_router = APIRouter(tags=["auth"])
router = APIRouter(tags=["auth"])


class AuthConfig(BaseModel):
    mode: Literal["dev", "oidc", "matura", "saml"]
    # token: the web app signs in itself and sends bearer tokens; cookie: it opens /v1/auth/login and the API keeps the
    # session behind an HttpOnly cookie (writes send the CSRF cookie's value in X-CSRF-Token)
    session: Literal["token", "cookie"] = "token"
    issuer: str | None = None
    client_id: str | None = None
    scopes: str | None = None
    audience: str | None = None
    # matura: where admins manage members and roles, and the sign-in parameter that picks the organisation
    portal_url: str | None = None
    tenant_param: str | None = None


class Preferences(BaseModel):
    """What follows a person from browser to browser. Fields left out of a PUT keep their value."""

    theme: Literal["system", "light", "medium", "dark"] | None = None
    simple_mode: bool | None = Field(default=None, description="the editor opens in Simple mode")
    locale: Literal["en", "de"] | None = Field(
        default=None, description="the web app's language; none: the organisation's default"
    )
    approval_email: bool | None = Field(
        default=None,
        description="e-mail me when something waits for my decision in the Inbox, whatever the organisation's own "
        "notifications say; none: only what the organisation sends",
    )


class MeOut(BaseModel):
    id: str
    email: str
    org_id: str
    role: str
    custom_role: str | None = Field(None, description="a custom or ready-made role on top of `role` (SEC-4)")
    permissions: list[str] = Field(
        default_factory=list, description="what you may do in the organisation (a project may give you more)"
    )
    memberships: dict[str, str]
    org_names: dict[str, str] = {}  # organisation id -> name, for each membership
    # Matura mode: this organisation's page in Matura's customer portal (members, roles, SSO, security settings)
    portal_url: str | None = None
    preferences: Preferences = Field(default_factory=Preferences)
    locale: str = Field(
        "en", description="the language the web app shows: the person's choice, else the organisation's default"
    )
    # an API token's own limits (SEC-5): null when it has none, or for a sign-in
    service_account_id: str | None = Field(None, description="a service account's token: the account")
    scopes: list[str] | None = Field(None, description="the permissions the token may use, at most")
    project_ids: list[str] | None = Field(None, description="the projects the token sees, at most")
    environments: list[str] | None = Field(None, description="where the token may release, at most")
    operator: bool = Field(
        False, description="an operator of this service (AGENTCANVAS_OPERATOR_EMAILS): the operator console is theirs"
    )
    org_closed: str | None = Field(
        None,
        description="why this organisation refuses every other request (suspended, being deleted); only an operator, "
        "or an admin while it is being deleted, still gets this answer then. Null: it is open",
    )


@public_router.get("/auth/config", response_model=AuthConfig)
def auth_config(settings: Settings = Depends(get_settings_dep)) -> AuthConfig:
    """How the web app signs in: `dev` (no sign-in), `oidc` with the public client details, `matura` (the same,
    plus the portal and the parameter that signs in to another organisation), or `saml` (cookie sessions: the web app
    opens `/v1/auth/login`)."""
    if settings.auth_mode == "dev":
        return AuthConfig(mode="dev")
    if settings.auth_mode == "saml":
        return AuthConfig(mode="saml", session="cookie")
    matura = settings.auth_mode == "matura"
    if settings.session_mode == "cookie":  # the browser needs no client details: the API signs it in
        return AuthConfig(mode=settings.auth_mode, session="cookie", issuer=settings.oidc_issuer)
    return AuthConfig(
        mode=settings.auth_mode, issuer=settings.oidc_issuer, client_id=settings.oidc_client_id,
        scopes=matura_svc.sign_in_scopes(settings) if matura else settings.oidc_scopes,
        audience=settings.oidc_audience,
        portal_url=matura_svc.portal_base(settings) if matura else None,
        tenant_param="matura_tenant" if matura else None,
    )  # fmt: skip


@router.get("/me", response_model=MeOut)
async def me(
    request: Request,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> MeOut:
    """The signed-in user, the organisation this request acts in and their role there."""
    rows = await session.execute(
        select(Organization.id, Organization.name).where(Organization.id.in_(user.memberships))
    )
    portal = matura_svc.portal_link(settings, user.org_id) if settings.auth_mode == "matura" else None
    row = await session.get(AppUser, user.id)
    prefs = Preferences.model_validate((row.preferences if row else None) or {})
    closed = (await org_state(request, session, user.org_id))[1]
    accept = request.headers.get("accept-language")
    locale = prefs.locale or i18n.resolve(await i18n.org_choice(session, settings, user.org_id), accept)
    return MeOut(
        id=user.id, email=user.email, org_id=user.org_id, role=user.role, memberships=user.memberships,
        custom_role=user.custom_role, permissions=sorted(user.permissions or ()),
        org_names={i: n for i, n in rows.all()}, portal_url=portal,
        preferences=prefs, locale=locale,
        service_account_id=user.service_account_id, scopes=_listed(user.scopes),
        project_ids=_listed(user.token_projects), environments=_listed(user.token_environments),
        operator=operator_svc.is_operator(settings, user),
        org_closed=offboarding.refusal(closed).detail if closed is not None else None,
    )  # fmt: skip


def _listed(values: frozenset[str] | None) -> list[str] | None:
    return None if values is None else sorted(values)


@router.put("/me/preferences", response_model=Preferences)
async def put_preferences(
    body: Preferences, user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> Preferences:
    """Save the signed-in person's preferences (merged: a field left out keeps its value)."""
    row = await session.get(AppUser, user.id)
    if row is None:
        raise NotFound("this session has no user record to keep preferences in")
    merged = {**(row.preferences or {}), **body.model_dump(include=body.model_fields_set)}
    row.preferences = Preferences.model_validate(merged).model_dump(exclude_none=True)
    await session.commit()
    return Preferences.model_validate(row.preferences)


class InvitationOut(BaseModel):
    org_id: str
    org_name: str
    role: str


@router.get("/me/invitations", response_model=list[InvitationOut])
async def my_invitations(
    user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> list[InvitationOut]:
    """Organisations that invited you while you belong to another one; joining needs your acceptance (S11)."""
    rows = await UserRepo(session).invitations(user.id)
    return [InvitationOut(org_id=o.id, org_name=o.name, role=role) for o, role in rows]


@router.post("/me/invitations/{org_id}/accept", status_code=204, dependencies=[Depends(members_here)])
async def accept_invitation(
    org_id: str, user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> Response:
    """Join the organisation; it becomes your default."""
    await UserRepo(session).answer(user.id, org_id, accept=True)
    return Response(status_code=204)


@router.delete("/me/invitations/{org_id}", status_code=204, dependencies=[Depends(members_here)])
async def decline_invitation(
    org_id: str, user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> Response:
    await UserRepo(session).answer(user.id, org_id, accept=False)
    return Response(status_code=204)


@router.get("/me/export")
async def export_me(
    request: Request, user: CurrentUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> JSONResponse:
    """Your own data as JSON (GDPR Art. 15 and 20): your account and memberships, and in this organisation your API
    tokens (never the secret), app-connector sign-ins, Copilot chats, the conversations you started with each run's
    input, answer and steps, your decisions, long-term memories, files, bulk runs with each row's input and audit
    entries. Audited."""
    from agentcanvas.api.audit import record_read
    from agentcanvas.api.v1.org import download
    from agentcanvas.services import data_subjects

    data = await data_subjects.export_member(
        session, request.app.state.runner, user.org_id, user.id, every_organisation=True
    )
    await record_read(request, "export_member", f"user_id={user.id}")
    return download(data, "agentcanvas-my-data.json")


# --- the web app's sign-in when the API keeps the session (AGENTCANVAS_SESSION_MODE=cookie) -------------------------


def _cookie_mode(settings: Settings) -> None:
    if settings.session_mode != "cookie":
        raise NotFound("the API signs the web app in itself only with AGENTCANVAS_SESSION_MODE=cookie")


def _oidc_mode(settings: Settings) -> None:
    _cookie_mode(settings)
    if settings.auth_mode != "oidc":
        raise NotFound("this server signs people in with SAML: the OpenID Connect routes are off")


def _oidc(request: Request) -> oidc_code.OidcCodeClient:
    client = getattr(request.app.state, "oidc_code", None)
    if client is None:
        client = request.app.state.oidc_code = oidc_code.OidcCodeClient(request.app.state.settings)
    return client


def _callback_url(settings: Settings) -> str:
    return sessions.web_base(settings) + "/api/v1/auth/callback"


def _login_url(settings: Settings, **query: str) -> str:
    return sessions.web_base(settings) + "/api/v1/auth/login" + ("?" + urlencode(query) if query else "")


def _no_store(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    return response


@public_router.get("/auth/login", response_class=RedirectResponse, status_code=302)
async def auth_login(
    request: Request,
    return_to: Annotated[str, Query(max_length=2000, description="the web app's page to come back to")] = "/",
    prompt: Annotated[Literal["login", "select_account", "consent"] | None, Query()] = None,
    acr_values: Annotated[str | None, Query(max_length=200, pattern=r"^[A-Za-z0-9 _.:/-]*$")] = None,
    step: Annotated[bool, Query(description="asked again for a stronger sign-in (not asked a third time)")] = False,
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    """Sign in to the web app (cookie sessions): off to the identity provider (code flow with PKCE), back at
    `/v1/auth/callback`. `prompt=login` and `acr_values` ask the provider for a fresh, stronger sign-in. In SAML
    mode: an AuthnRequest instead (`/v1/auth/saml/login`), back at `/v1/auth/saml/acs`."""
    _cookie_mode(settings)
    if settings.auth_mode == "saml":
        from agentcanvas.api.v1 import saml

        return await saml.start(
            request, settings, return_to=return_to, force=prompt == "login", acr_values=acr_values, step=step
        )
    verifier, challenge = oidc_code.pkce_pair()
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    url = await _oidc(request).authorize_url(
        redirect_uri=_callback_url(settings), state=state, nonce=nonce, challenge=challenge, prompt=prompt,
        acr_values=acr_values or None,
    )  # fmt: skip
    started = {"state": state, "nonce": nonce, "verifier": verifier, "return_to": sessions.safe_return(return_to)}
    if step:
        started["step"] = "1"
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(
        sessions.cookie_name(settings, sessions.LOGIN), sessions.seal_login(settings, started),
        max_age=sessions.LOGIN_TTL_S, path="/", secure=sessions.secure(settings), httponly=True, samesite="lax",
    )  # fmt: skip
    return _no_store(response)


def _sign_in_failed(settings: Settings, exc: DomainError) -> HTMLResponse:
    """A sign-in that did not work: a short page saying why, with a way to try again (it is a browser page)."""
    detail = html.escape(exc.detail)
    again = html.escape(_login_url(settings))
    page = (
        "<!doctype html><meta charset=utf-8><title>Sign-in failed</title>"
        f'<h1>Sign-in failed</h1><p>{detail}</p><p><a href="{again}">Try again</a></p>'
    )
    response = HTMLResponse(page, status_code=exc.status)
    response.headers["Content-Security-Policy"] = "default-src 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.delete_cookie(sessions.cookie_name(settings, sessions.LOGIN), path="/", secure=sessions.secure(settings))
    return _no_store(response)  # type: ignore[return-value]


@public_router.get("/auth/callback", response_class=RedirectResponse, status_code=302)
async def auth_callback(
    request: Request,
    code: Annotated[str | None, Query(max_length=4096)] = None,
    state: Annotated[str | None, Query(max_length=512)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
    error_description: Annotated[str | None, Query(max_length=1000)] = None,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    """Where the identity provider sends the browser back (cookie sessions): the code is exchanged, the ID token
    checked, and a session started; then on to the page the sign-in started from."""
    _oidc_mode(settings)
    try:
        started = sessions.open_login(settings, request.cookies.get(sessions.cookie_name(settings, sessions.LOGIN)))
        if not state or not secrets.compare_digest(state.encode(), str(started.get("state", "")).encode()):
            raise Unauthorized("this sign-in was not started here (state): start again")
        if error:
            raise Unauthorized(f"the identity provider did not sign you in: {error_description or error}")
        if not code:
            raise Unauthorized("the identity provider sent no code: start again")
        tokens = await _oidc(request).exchange(
            code=code, redirect_uri=_callback_url(settings), verifier=str(started["verifier"])
        )
        claims = await oidc_code.sign_in_claims(_authenticator(request), settings, tokens, str(started["nonce"]))
        sid = claims.get("sid")
        return await complete_sign_in(
            request, session, claims, method="oidc", idp_sid=sid if isinstance(sid, str) else None,
            return_to=str(started.get("return_to") or "/"), stepped_up=bool(started.get("step")),
        )  # fmt: skip
    except DomainError as exc:
        log.info("auth.sign_in_failed", reason=type(exc).__name__)
        return _sign_in_failed(settings, exc)


async def complete_sign_in(
    request: Request, session: AsyncSession, claims: dict[str, Any], *, method: str, idp_sid: str | None,
    return_to: str, stepped_up: bool = False, ends: datetime | None = None,
) -> Response:  # fmt: skip
    """Finish a web sign-in whose `claims` were verified (OIDC here, SAML in `api/v1/saml.py`): the server's
    multi-factor rule, the person provisioned as for a bearer token (groups, invitations, the admin bootstrap), a
    session started (`sessions.issue`; `ends`: when the provider ends it, if it says so), the sign-in audited in their
    organisation, the cookies set, and back to `return_to`."""
    settings: Settings = request.app.state.settings
    if not stepped_up and not mfa.meets(claims, settings.oidc_required_acr, settings.oidc_required_amr):
        # ask the provider once for a fresh, stronger sign-in; asked already, `check_server` says why instead of a loop
        acr = " ".join(settings.oidc_required_acr)
        query = {"prompt": "login", "step": "true", "return_to": return_to, **({"acr_values": acr} if acr else {})}
        return _no_store(RedirectResponse(_login_url(settings, **query), status_code=302))
    mfa.check_server(settings, claims)
    user = await web_sign_in(request, session, identity_for(settings, method, claims))
    issued = await sessions.issue(
        session, settings, user_id=user.id, method=method, claims=claims, idp_sid=idp_sid,
        ip=request.client.host if request.client else None, user_agent=request.headers.get("user-agent"), ends=ends,
    )  # fmt: skip
    detail = {"method": method, "session": issued.row.id, "acr": claims.get("acr"), "amr": claims.get("amr")}
    await _audit_person(request, user.id, "sign_in", detail, org_id=user.org_id)
    response = RedirectResponse(sessions.web_base(settings) + sessions.safe_return(return_to), status_code=302)
    sessions.set_cookies(response, settings, issued)
    response.delete_cookie(sessions.cookie_name(settings, sessions.LOGIN), path="/", secure=sessions.secure(settings))
    return _no_store(response)


async def _audit_person(
    request: Request, user_id: str, action: str, detail: dict[str, Any], org_id: str | None = None
) -> None:
    """An audit row of a person's sign-in or sign-out, in `org_id` or their default organisation: a session is a
    person's, the audit log an organisation's. A failure to write it is logged, not raised (the change is done)."""
    try:
        async with request.app.state.db.sessionmaker() as s:
            org_id = org_id or next(iter(await UserRepo(s).memberships(user_id)), None)
            if org_id is None:
                return
            ip = request.client.host if request.client else None
            row = AuditLog(org_id=org_id, actor_id=user_id, action=action, target=f"user_id={user_id}", detail=detail)
            row.ip = ip
            await AuditRepo(s).add(row)
    except Exception:
        log.exception("audit.write_failed", action=action)


class LogoutOut(BaseModel):
    redirect: str = Field(description="where the browser goes next: the identity provider's sign-out, or the app")


@public_router.post("/auth/logout", response_model=LogoutOut)
async def auth_logout(
    request: Request, session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings_dep)
) -> Response:
    """Sign out of the web app (cookie sessions): this session ends and its cookies are cleared. The answer names the
    identity provider's sign-out page, when it has one, so the browser signs out there too (SAML: its single logout,
    with a LogoutRequest). Needs X-CSRF-Token."""
    _cookie_mode(settings)
    raw = sessions.session_cookie(settings, request.cookies)
    row = None
    if raw:
        sessions.check_csrf(settings, raw, request.method, request.headers.get(sessions.CSRF_HEADER))
        row = await sessions.live(session, raw)
        if (user_id := await sessions.end_by_cookie(session, raw, "signed out")) is not None:
            await _audit_person(request, user_id, "auth_logout", {"method": "web"})
    home = sessions.web_base(settings) + "/"
    if settings.auth_mode == "saml":
        from agentcanvas.api.v1 import saml

        redirect = await saml.sign_out_url(request, row, home)
    else:
        redirect = await _oidc(request).end_session_url(home) or home
    response = JSONResponse(LogoutOut(redirect=redirect).model_dump())
    sessions.clear_cookies(response, settings)
    return _no_store(response)


@public_router.post("/auth/backchannel-logout", status_code=200)
async def backchannel_logout(
    request: Request,
    logout_token: Annotated[str, Form(max_length=16_384)],
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    """The identity provider says someone signed out there (OpenID Connect Back-Channel Logout 1.0): the sessions of
    that provider session (`sid`), or all of that person's (`sub`), end. Configure
    `<public URL>/api/v1/auth/backchannel-logout` as the client's back-channel logout URL. Cookie sessions only."""
    _oidc_mode(settings)
    try:
        claims = await oidc_code.verify_logout_token(_authenticator(request), settings, logout_token)
    except Unauthorized as exc:
        log.info("auth.backchannel_refused", reason=exc.detail)
        return _no_store(JSONResponse({"error": "invalid_request"}, status_code=400))
    sid, sub = claims.get("sid"), claims.get("sub")
    ended = await sessions.end_for_provider(
        session, "oidc", sid if isinstance(sid, str) else None, sub if isinstance(sub, str) else None
    )
    for user_id in dict.fromkeys(ended):
        await _audit_person(request, user_id, "backchannel_logout", {"sessions": ended.count(user_id)})
    log.info("auth.backchannel_logout", sessions=len(ended))
    return _no_store(Response(status_code=200))


class SessionOut(BaseModel):
    id: str
    method: str = Field(description="how they signed in: oidc or saml")
    ip: str | None
    user_agent: str | None
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None
    state: Literal["active", "signed out", "expired"]
    current: bool = Field(description="the session this request was made with")


class SignedOutOut(BaseModel):
    sessions: int = Field(description="web sessions ended")


@router.get("/me/sessions", response_model=list[SessionOut])
async def my_sessions(
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
    pages: paging.Pager = paging.pager(),
) -> list[SessionOut]:
    """Your web sessions (cookie sessions): where and when you signed in and last used each, newest first, with
    those that ended in the last 30 days. Empty when the web app keeps its tokens itself (token sessions)."""
    rows = await sessions.of_user(session, settings, user.id)
    return [
        SessionOut(
            id=r.id,
            method=r.method,
            ip=r.ip,
            user_agent=r.user_agent,
            created_at=r.created_at,
            last_seen_at=r.last_seen_at,
            expires_at=r.expires_at,
            revoked_at=r.revoked_at,
            state=sessions.state_of(settings, r),  # type: ignore[arg-type]
            current=r.id == user.session_id,
        )
        for r in pages.window(rows, lambda r: r.id)
    ]


@router.delete("/me/sessions", response_model=SignedOutOut)
async def sign_out_everywhere(
    response: Response,
    others: Annotated[bool, Query(description="keep the session this request was made with")] = False,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> SignedOutOut:
    """Sign out everywhere: every web session of yours ends (with `others=true`, all but this one), and the identity
    provider's bearer tokens issued until now are refused, so other browsers and scripts that use them must sign in
    again. API tokens are not affected (revoke them under API tokens)."""
    ended = await sessions.end_everywhere(session, user.id, "everywhere", keep=user.session_id if others else None)
    if user.session_id is not None and not others:
        sessions.clear_cookies(response, settings)
    return SignedOutOut(sessions=ended)


@router.delete("/me/sessions/{session_id}", status_code=204)
async def end_my_session(
    session_id: str,
    user: CurrentUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    """End one of your web sessions (say, on a computer you no longer use)."""
    if not await sessions.end(session, session_id, "signed out", user_id=user.id):
        raise NotFound(f"session '{session_id}' not found")
    response = Response(status_code=204)
    if session_id == user.session_id:
        sessions.clear_cookies(response, settings)
    return response
