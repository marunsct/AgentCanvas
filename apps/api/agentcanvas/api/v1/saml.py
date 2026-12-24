"""SAML 2.0 sign-in to the web app (`AGENTCANVAS_AUTH_MODE=saml`, SEC-3): our metadata, the sign-in (an AuthnRequest
on the HTTP-Redirect binding), the assertion consumer service where the identity provider posts its answer, and
single logout. The checks of what the provider sends are in `security/saml.py`; a good sign-in continues exactly as
an OpenID Connect one (`api/v1/auth.complete_sign_in`: multi-factor rule, provisioning, groups, session, audit)."""

from __future__ import annotations

import base64
import hashlib
import html
import secrets
from typing import Annotated
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, Depends, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api.deps import get_session, get_settings_dep
from agentcanvas.db.models import AuthSession
from agentcanvas.errors import DomainError, NotFound
from agentcanvas.log import get_logger
from agentcanvas.security import saml
from agentcanvas.services import saml_replay, sessions
from agentcanvas.settings import Settings

log = get_logger(__name__)

public_router = APIRouter(tags=["auth"])


def _saml_mode(settings: Settings) -> None:
    if settings.auth_mode != "saml":
        raise NotFound("SAML sign-in is off: AGENTCANVAS_AUTH_MODE=saml turns it on")


def client(request: Request) -> saml.SamlClient:
    found = getattr(request.app.state, "saml", None)
    if found is None:
        found = request.app.state.saml = saml.SamlClient(request.app.state.settings)
    return found


def _no_store(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    return response


@public_router.get("/auth/saml/metadata", response_class=Response)
def saml_metadata(settings: Settings = Depends(get_settings_dep)) -> Response:
    """This service's SAML metadata, for the identity provider: its entity id, the assertion consumer service
    (HTTP-POST) and single logout addresses, and its signing certificate when it has one."""
    _saml_mode(settings)
    return Response(saml.sp_metadata(settings), media_type="application/samlmetadata+xml")


@public_router.get("/auth/saml/login", response_class=RedirectResponse, status_code=302)
async def saml_login(
    request: Request,
    return_to: Annotated[str, Query(max_length=2000, description="the web app's page to come back to")] = "/",
    prompt: Annotated[str | None, Query(pattern="^login$", description="sign in again at the provider")] = None,
    acr_values: Annotated[str | None, Query(max_length=500, pattern=r"^[A-Za-z0-9 _.:/#-]*$")] = None,
    step: Annotated[bool, Query(description="asked again for a stronger sign-in (not asked a third time)")] = False,
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    """Sign in with SAML: off to the identity provider with an AuthnRequest, back at `/v1/auth/saml/acs`.
    `prompt=login` asks the provider for a fresh sign-in (ForceAuthn), `acr_values` for these authentication
    contexts. `GET /v1/auth/login` comes here too in SAML mode."""
    _saml_mode(settings)
    return await start(request, settings, return_to=return_to, force=prompt == "login", acr_values=acr_values,
                       step=step)  # fmt: skip


async def start(
    request: Request, settings: Settings, *, return_to: str, force: bool, acr_values: str | None, step: bool
) -> Response:
    """The redirect to the provider, and the signed cookie that ties its answer to this browser (the request's ID).
    The cookie is SameSite=None (over https): the answer comes back as a cross-site POST, which a Lax one misses."""
    from agentcanvas.api.v1.auth import _sign_in_failed

    try:
        idp = await client(request).idp()
    except DomainError as exc:
        log.warning("saml.metadata_unavailable", reason=exc.detail)
        return _sign_in_failed(settings, exc)
    request_id, relay = saml.new_id(), secrets.token_urlsafe(18)
    xml = saml.authn_request(settings, idp, request_id, force=force or step, acr=(acr_values or "").split())
    started = {"saml": request_id, "relay": relay, "return_to": sessions.safe_return(return_to)}
    if step:
        started["step"] = "1"
    response = RedirectResponse(saml.redirect_url(settings, idp.sso_url, "SAMLRequest", xml, relay), status_code=302)
    secure = sessions.secure(settings)
    response.set_cookie(
        sessions.cookie_name(settings, sessions.LOGIN), sessions.seal_login(settings, started),
        max_age=sessions.LOGIN_TTL_S, path="/", secure=secure, httponly=True, samesite="none" if secure else "lax",
    )  # fmt: skip
    return _no_store(response)


def _started(settings: Settings, request: Request, relay_state: str | None) -> dict | None:
    """The sign-in this browser started, when the answer's RelayState is that sign-in's (None otherwise)."""
    try:
        started = sessions.open_login(settings, request.cookies.get(sessions.cookie_name(settings, sessions.LOGIN)))
    except DomainError:
        return None
    relay = str(started.get("relay") or "")
    if not started.get("saml") or not relay or not relay_state:
        return None
    return started if secrets.compare_digest(relay_state.encode(), relay.encode()) else None


@public_router.post("/auth/saml/acs", response_class=RedirectResponse, status_code=302)
async def saml_acs(
    request: Request,
    saml_response: Annotated[str, Form(alias="SAMLResponse", max_length=1_000_000)],
    relay_state: Annotated[str | None, Form(alias="RelayState", max_length=2000)] = None,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    """The assertion consumer service: the identity provider posts its answer here (HTTP-POST binding). A good,
    signed assertion for this service that answers the sign-in this browser started starts a session; then on to the
    page the sign-in started from. Anything else gets a short page saying why."""
    from agentcanvas.api.v1.auth import _sign_in_failed, complete_sign_in

    _saml_mode(settings)
    try:
        started = _started(settings, request, relay_state)
        idp = await client(request).idp()
        assertion = saml.check_response(
            saml.decode_post(saml_response), idp, sp_entity_id=saml.sp_entity_id(settings),
            acs_url=saml.acs_url(settings), request_id=str(started["saml"]) if started else None,
            allow_unsolicited=settings.saml_allow_idp_initiated, leeway_s=settings.saml_leeway_s,
        )  # fmt: skip
        await saml_replay.use(session, assertion.issuer, assertion.id, assertion.expires_at)
        if started:
            return_to, stepped_up = str(started.get("return_to") or "/"), bool(started.get("step"))
        else:  # started at the provider: its RelayState may name a page of the app
            return_to, stepped_up = sessions.safe_return(relay_state), False
        return await complete_sign_in(
            request, session, saml.claims_of(settings, assertion), method="saml", idp_sid=assertion.session_index,
            return_to=return_to, stepped_up=stepped_up, ends=assertion.session_ends,
        )  # fmt: skip
    except DomainError as exc:
        log.info("auth.saml_refused", reason=exc.detail)
        return _sign_in_failed(settings, exc)


# --- single logout ------------------------------------------------------------------------------------------------


async def sign_out_url(request: Request, row: AuthSession | None, home: str) -> str:
    """Where the browser goes after signing out of a SAML session here: the identity provider's single logout (a
    LogoutRequest naming the person and the provider's session), or `home` when it has none."""
    settings: Settings = request.app.state.settings
    claims = (row.claims or {}) if row is not None and row.method == "saml" else {}
    if not claims.get("sub"):
        return home
    try:
        idp = await client(request).idp()
    except DomainError:
        return home
    if not idp.slo_url:
        return home
    xml = saml.logout_request(
        settings, idp, saml.new_id(), name_id=str(claims["sub"]), name_id_format=claims.get("name_id_format"),
        session_index=row.idp_sid if row is not None else None,
    )  # fmt: skip
    return saml.redirect_url(settings, idp.slo_url, "SAMLRequest", xml)


async def _end_sessions(request: Request, session: AsyncSession, logout: saml.LogoutRequest) -> None:
    from agentcanvas.api.v1.auth import _audit_person

    ended: list[str] = []
    for sid in logout.session_indexes or (None,):
        ended += await sessions.end_for_provider(session, "saml", sid, logout.name_id)
    for user_id in dict.fromkeys(ended):
        detail = {"sessions": ended.count(user_id), "method": "saml"}
        await _audit_person(request, user_id, "backchannel_logout", detail)
    log.info("auth.saml_logout", sessions=len(ended))


_SUBMIT = "document.forms[0].submit()"
_SUBMIT_HASH = base64.b64encode(hashlib.sha256(_SUBMIT.encode()).digest()).decode()


def _post_form(action: str, fields: dict[str, str]) -> HTMLResponse:
    """A page that posts `fields` to `action` at once (the HTTP-POST binding); a button when scripts are off."""
    inputs = "".join(
        f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(v)}">' for k, v in fields.items() if v
    )
    page = (
        "<!doctype html><meta charset=utf-8><title>Signing out</title>"
        f'<form method="post" action="{html.escape(action)}">{inputs}<noscript><button>Continue</button></noscript>'
        f"</form><script>{_SUBMIT}</script>"
    )
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(action))
    response = HTMLResponse(page)
    response.headers["Content-Security-Policy"] = (
        f"default-src 'none'; script-src 'sha256-{_SUBMIT_HASH}'; form-action {origin}"
    )
    return response


def _signed_out_page(settings: Settings) -> HTMLResponse:
    home = html.escape(sessions.web_base(settings) + "/")
    page = "<!doctype html><meta charset=utf-8><title>Signed out</title><h1>Signed out</h1>"
    response = HTMLResponse(f'{page}<p><a href="{home}">Back to the app</a></p>')
    response.headers["Content-Security-Policy"] = "default-src 'none'"
    return response


async def _answer_logout(
    request: Request, settings: Settings, idp: saml.IdpMetadata, logout: saml.LogoutRequest, relay_state: str | None
) -> Response:
    """The LogoutResponse, back to the provider on whichever binding it offers."""
    if idp.slo_response_url:
        xml = saml.logout_response(settings, logout.id, idp.slo_response_url)
        url = saml.redirect_url(settings, idp.slo_response_url, "SAMLResponse", xml, relay_state)
        response: Response = RedirectResponse(url, status_code=303)
    elif idp.slo_post_url:
        xml = saml.logout_response(settings, logout.id, idp.slo_post_url)
        fields = {"SAMLResponse": base64.b64encode(xml).decode(), "RelayState": relay_state or ""}
        response = _post_form(idp.slo_post_url, fields)
    else:
        response = _signed_out_page(settings)
    sessions.clear_cookies(response, settings)
    return _no_store(response)


def _refused(exc: DomainError) -> Response:
    log.info("auth.saml_logout_refused", reason=exc.detail)
    page = "<!doctype html><meta charset=utf-8><title>Sign-out refused</title><p>The sign-out request was refused."
    return _no_store(HTMLResponse(page, status_code=400, headers={"Content-Security-Policy": "default-src 'none'"}))


@public_router.get("/auth/saml/slo", response_class=RedirectResponse, status_code=303)
async def saml_slo_redirect(
    request: Request, session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings_dep)
) -> Response:
    """Single logout on the HTTP-Redirect binding. A LogoutRequest from the identity provider (its query string
    signed) ends that person's sessions from that provider session, and the browser goes back with our
    LogoutResponse; the provider's LogoutResponse to our own sign-out leads back to the app."""
    _saml_mode(settings)
    query = request.url.query
    params = parse_qs(query)
    if "SAMLResponse" in params and "SAMLRequest" not in params:  # the session here ended before we sent it
        return _no_store(RedirectResponse(sessions.web_base(settings) + "/", status_code=303))
    try:
        idp = await client(request).idp()
        logout = saml.check_logout_redirect(
            query, idp, destination=saml.slo_url(settings), leeway_s=settings.saml_leeway_s
        )
    except DomainError as exc:
        return _refused(exc)
    await _end_sessions(request, session, logout)
    relay = params.get("RelayState", [None])[0]
    return await _answer_logout(request, settings, idp, logout, relay)


@public_router.post("/auth/saml/slo", response_class=RedirectResponse, status_code=303)
async def saml_slo_post(
    request: Request,
    saml_request: Annotated[str | None, Form(alias="SAMLRequest", max_length=1_000_000)] = None,
    saml_response: Annotated[str | None, Form(alias="SAMLResponse", max_length=1_000_000)] = None,
    relay_state: Annotated[str | None, Form(alias="RelayState", max_length=2000)] = None,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings_dep),
) -> Response:
    """Single logout on the HTTP-POST binding: a signed LogoutRequest from the identity provider ends that person's
    sessions from that provider session (the answer goes back to the provider); a LogoutResponse to our own sign-out
    leads back to the app."""
    _saml_mode(settings)
    if not saml_request:
        if saml_response:
            return _no_store(RedirectResponse(sessions.web_base(settings) + "/", status_code=303))
        return _refused(DomainError("no SAMLRequest"))
    try:
        idp = await client(request).idp()
        logout = saml.check_logout_post(
            saml.decode_post(saml_request), idp, destination=saml.slo_url(settings), leeway_s=settings.saml_leeway_s
        )
    except DomainError as exc:
        return _refused(exc)
    await _end_sessions(request, session, logout)
    return await _answer_logout(request, settings, idp, logout, relay_state)
