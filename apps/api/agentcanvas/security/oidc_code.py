"""The web app's sign-in as a confidential OIDC client (`AGENTCANVAS_SESSION_MODE=cookie`).

In cookie mode the browser holds no token of the identity provider. `GET /v1/auth/login` sends it to the provider's
authorization endpoint (code flow with PKCE S256, a `state` and a `nonce`); `GET /v1/auth/callback` exchanges the
code at the token endpoint with the client secret, verifies the ID token (signature from the provider's keys, issuer,
audience = our client id, expiry, nonce) and starts a server-side session (`services/sessions.py`). The tokens are
used once, to learn who signed in, and are not kept.

The provider's addresses come from its discovery document (`<issuer>/.well-known/openid-configuration`), whose
`issuer` must be the configured one. An `https` issuer's endpoints must be `https` too. The provider is the
operator's own choice, so these calls are not restricted to public addresses (an identity provider on the private
network is normal), unlike calls that a workflow's author chooses.

`POST /v1/auth/backchannel-logout` takes the provider's logout token (OpenID Connect Back-Channel Logout 1.0),
verified here like an ID token, and ends the sessions it names.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import secrets
import time
from typing import Any
from urllib.parse import quote_plus, urlencode, urlsplit

import httpx
import jwt

from agentcanvas.errors import Unauthorized, Unavailable
from agentcanvas.security.auth import ALGORITHMS, Authenticator
from agentcanvas.settings import Settings

BACKCHANNEL_EVENT = "http://schemas.openid.net/event/backchannel-logout"
TIMEOUT_S = 10.0


def pkce_pair() -> tuple[str, str]:
    """A code verifier (RFC 7636: 43+ characters) and its S256 challenge."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def scopes(settings: Settings) -> str:
    """The scopes the web sign-in asks for: the configured ones, without `offline_access` (no refresh token is kept,
    so none is asked for)."""
    asked = [s for s in settings.oidc_scopes.split() if s != "offline_access"]
    return " ".join(["openid", *[s for s in asked if s != "openid"]])


class OidcCodeClient:
    """The provider's endpoints for the code flow. Tests pass `transport` (an `httpx.MockTransport`)."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.transport = transport
        self._metadata: dict[str, Any] | None = None
        self._fetched = 0.0
        self._lock = asyncio.Lock()

    def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=TIMEOUT_S, transport=self.transport, follow_redirects=False)

    async def metadata(self) -> dict[str, Any]:
        """The provider's discovery document, kept for `oidc_jwks_cache_s` seconds."""
        async with self._lock:
            if self._metadata is not None and time.monotonic() - self._fetched < self.settings.oidc_jwks_cache_s:
                return self._metadata
            issuer = (self.settings.oidc_issuer or "").rstrip("/")
            try:
                async with self._http() as client:
                    r = await client.get(f"{issuer}/.well-known/openid-configuration")
                    r.raise_for_status()
                    found = r.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise Unavailable(f"cannot reach the identity provider's discovery document: {exc}") from None
            if not isinstance(found, dict) or str(found.get("issuer", "")).rstrip("/") != issuer:
                raise Unavailable("the identity provider's discovery document names another issuer")
            for key in ("authorization_endpoint", "token_endpoint", "end_session_endpoint"):
                url = found.get(key)
                if url is not None and not _same_security(issuer, url):
                    raise Unavailable(f"the identity provider's {key} is not https")
            if not found.get("authorization_endpoint") or not found.get("token_endpoint"):
                raise Unavailable("the identity provider's discovery document has no authorization or token endpoint")
            self._metadata, self._fetched = found, time.monotonic()
            return found

    async def authorize_url(
        self, *, redirect_uri: str, state: str, nonce: str, challenge: str, prompt: str | None = None,
        acr_values: str | None = None,
    ) -> str:  # fmt: skip
        meta = await self.metadata()
        s = self.settings
        query: dict[str, str] = {
            "response_type": "code", "client_id": s.oidc_client_id or "", "redirect_uri": redirect_uri,
            "scope": scopes(s), "state": state, "nonce": nonce, "code_challenge": challenge,
            "code_challenge_method": "S256",
        }  # fmt: skip
        if s.oidc_audience and s.oidc_audience != s.oidc_client_id:
            query["audience"] = s.oidc_audience  # Auth0 and others: the access token's audience is the API's
        if prompt:
            query["prompt"] = prompt
        if acr_values:
            query["acr_values"] = acr_values
        endpoint = str(meta["authorization_endpoint"])
        return endpoint + ("&" if "?" in endpoint else "?") + urlencode(query)

    async def exchange(self, *, code: str, redirect_uri: str, verifier: str) -> dict[str, Any]:
        """The token endpoint's answer to the code (401 when the provider refuses it)."""
        meta = await self.metadata()
        s = self.settings
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        }
        methods = meta.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
        auth: httpx.BasicAuth | None = None
        client_id, secret = s.oidc_client_id or "", s.oidc_client_secret or ""
        if "client_secret_basic" in methods or "client_secret_post" not in methods:
            # RFC 6749 2.3.1: the id and secret are form-encoded before they are put in the header
            auth = httpx.BasicAuth(_form(client_id), _form(secret))
        else:
            form.update(client_id=client_id, client_secret=secret)
        try:
            async with self._http() as client:
                r = await client.post(str(meta["token_endpoint"]), data=form, auth=auth or httpx.USE_CLIENT_DEFAULT)
        except httpx.HTTPError as exc:
            raise Unavailable(f"cannot reach the identity provider's token endpoint: {exc}") from None
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code != 200 or not isinstance(body, dict):
            error = body.get("error") if isinstance(body, dict) else None
            raise Unauthorized(f"the identity provider refused the sign-in ({error or f'HTTP {r.status_code}'})")
        if not isinstance(body.get("id_token"), str):
            raise Unauthorized("the identity provider sent no ID token: is 'openid' among AGENTCANVAS_OIDC_SCOPES?")
        return body

    async def end_session_url(self, post_logout_redirect_uri: str) -> str | None:
        """Where the browser goes to sign out at the provider too (RP-initiated logout), or None without one."""
        try:
            meta = await self.metadata()
        except Unavailable:
            return None
        endpoint = meta.get("end_session_endpoint")
        if not endpoint:
            return None
        query = {"client_id": self.settings.oidc_client_id or "", "post_logout_redirect_uri": post_logout_redirect_uri}
        return str(endpoint) + ("&" if "?" in str(endpoint) else "?") + urlencode(query)


def _form(value: str) -> str:
    return quote_plus(value)


def _same_security(issuer: str, url: Any) -> bool:
    """An https issuer's endpoints must be https (a plain-http one, a local test provider, is let be)."""
    if not isinstance(url, str):
        return False
    return urlsplit(issuer).scheme != "https" or urlsplit(url).scheme == "https"


def _decode(settings: Settings, token: str, key: Any, require: list[str]) -> dict[str, Any]:
    try:
        return jwt.decode(
            token, key, algorithms=ALGORITHMS, audience=settings.oidc_client_id, issuer=settings.oidc_issuer,
            leeway=settings.oidc_leeway_s, options={"require": require},
        )  # fmt: skip
    except jwt.ExpiredSignatureError:
        raise Unauthorized("the identity provider's token expired") from None
    except jwt.PyJWTError as exc:
        raise Unauthorized(f"invalid token from the identity provider: {exc}") from None


async def verify_id_token(auth: Authenticator, settings: Settings, id_token: str, nonce: str) -> dict[str, Any]:
    """The ID token's claims, verified: signature, issuer, audience (our client id), expiry and the nonce we sent."""
    claims = _decode(settings, id_token, await auth.signing_key(id_token), ["exp", "iat", "iss", "sub", "aud"])
    if not hmac.compare_digest(str(claims.get("nonce", "")).encode(), nonce.encode()):
        raise Unauthorized("the ID token is not for this sign-in (nonce)")
    aud = claims.get("aud")
    if isinstance(aud, list) and len(aud) > 1 and claims.get("azp") != settings.oidc_client_id:
        raise Unauthorized("the ID token was issued to another client (azp)")
    return claims


async def sign_in_claims(auth: Authenticator, settings: Settings, tokens: dict[str, Any], nonce: str) -> dict[str, Any]:
    """What a web sign-in says about the person: the ID token's claims and, when the access token is a JWT for this
    API (as bearer sign-ins send it), its claims over them, so groups, `acr` and `amr` are read as in token mode."""
    claims = await verify_id_token(auth, settings, str(tokens["id_token"]), nonce)
    access = tokens.get("access_token")
    if isinstance(access, str) and access.count(".") == 2:
        try:
            more = (await auth.verify(access)).claims
        except Unauthorized:
            more = None  # an access token for another audience, or opaque: the ID token says enough
        if more is not None and more.get("sub") == claims.get("sub"):
            claims = {**claims, **more}
    for name in ("nonce", "at_hash", "c_hash"):  # about the exchange, not the person
        claims.pop(name, None)
    return claims


async def verify_logout_token(auth: Authenticator, settings: Settings, token: str) -> dict[str, Any]:
    """A back-channel logout token's claims, verified (OpenID Connect Back-Channel Logout 1.0, section 2.6): signed by
    the provider, for our client, with the logout event, a `sub` or `sid`, and no `nonce`."""
    claims = _decode(settings, token, await auth.signing_key(token), ["iat", "iss", "aud"])
    events = claims.get("events")
    if not isinstance(events, dict) or BACKCHANNEL_EVENT not in events:
        raise Unauthorized("not a logout token (no back-channel logout event)")
    if "nonce" in claims:
        raise Unauthorized("not a logout token (it has a nonce)")
    if not (isinstance(claims.get("sub"), str) and claims["sub"]) and not (
        isinstance(claims.get("sid"), str) and claims["sid"]
    ):
        raise Unauthorized("the logout token names no session (sid) and no person (sub)")
    return claims
