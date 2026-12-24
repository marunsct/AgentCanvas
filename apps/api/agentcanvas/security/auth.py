"""OIDC bearer-token authentication (M7-T1).

The SPA signs in with authorization code + PKCE and sends the ID provider's access token as
`Authorization: Bearer <jwt>`. The API checks signature (JWKS, cached), issuer, audience and expiry,
then maps the token's subject to an `app_user` row, creating it on first sign-in.

`auth_mode = "dev"` keeps the seeded development admin for local work and tests; production
environments refuse to start in that mode (see `check_auth_settings`).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

import httpx
import jwt
from jwt import PyJWKClient, PyJWKSet

from agentcanvas.errors import Unauthorized
from agentcanvas.security.profile import Problem
from agentcanvas.settings import Settings

ALGORITHMS = ["RS256", "RS384", "RS512", "ES256", "ES384", "PS256"]


@dataclass
class Identity:
    """Who the token says the caller is (claims already verified)."""

    subject: str
    email: str
    name: str | None
    email_verified: bool
    claims: dict[str, Any] = field(default_factory=dict, repr=False)  # all of them (Matura reads `tid`, `perms`)
    kind: str = "oidc"  # the kind of identity provider: oidc, or saml (security/saml.py); people are keyed by both


# sign-in modes in which people sign in through the server's own identity provider (not dev, not Matura): invitations,
# groups mapped to roles and SCIM provisioning work in both
PROVIDER_MODES = ("oidc", "saml")


DEV_SECRET_KEY = "dev-only-change-me"


def check_auth_settings(settings: Settings) -> None:
    """Fail fast on configurations that would leave the API open or unable to verify tokens."""
    for problem in auth_problems(settings):
        raise RuntimeError(problem.text)


def auth_problems(settings: Settings) -> list[Problem]:
    """Every such configuration, the first being the one `check_auth_settings` refuses to start with."""
    out: list[Problem] = []

    def refuse(setting: str, text: str) -> None:
        out.append(Problem(setting, text))

    if settings.auth_mode == "dev" and (settings.env in ("staging", "prod") or settings.edition == "hosted"):
        refuse(
            "auth_mode",
            "AGENTCANVAS_AUTH_MODE=dev gives every request admin rights; set AGENTCANVAS_AUTH_MODE=oidc "
            "with AGENTCANVAS_OIDC_ISSUER and AGENTCANVAS_OIDC_AUDIENCE for staging, prod or the hosted edition",
        )
    if settings.auth_mode in ("oidc", "matura") and not (settings.oidc_issuer and settings.oidc_audience):
        refuse(
            "oidc_issuer",
            f"AGENTCANVAS_AUTH_MODE={settings.auth_mode} needs AGENTCANVAS_OIDC_ISSUER and AGENTCANVAS_OIDC_AUDIENCE",
        )
    if settings.session_mode == "cookie" and settings.auth_mode not in PROVIDER_MODES:
        refuse(
            "session_mode",
            "AGENTCANVAS_SESSION_MODE=cookie signs people in through an identity provider: it needs "
            f"AGENTCANVAS_AUTH_MODE=oidc or saml (it is {settings.auth_mode})",
        )
    if settings.auth_mode == "saml":
        from agentcanvas.security import saml

        try:
            saml.check_settings(settings)
        except RuntimeError as exc:
            refuse("saml", str(exc))
    if (
        settings.session_mode == "cookie"
        and settings.auth_mode == "oidc"
        and not (settings.oidc_client_id and settings.oidc_client_secret)
    ):
        refuse(
            "oidc_client_secret",
            "AGENTCANVAS_SESSION_MODE=cookie signs people in as a confidential client: set AGENTCANVAS_OIDC_CLIENT_ID "
            "and AGENTCANVAS_OIDC_CLIENT_SECRET (a client whose redirect URI is <public URL>/api/v1/auth/callback)",
        )
    web = (settings.public_url or next(iter(settings.cors_origins), "")).rstrip("/")
    if settings.session_mode == "cookie" and settings.env in ("staging", "prod") and not web.startswith("https://"):
        refuse(
            "public_url",
            "AGENTCANVAS_SESSION_MODE=cookie in staging or prod needs AGENTCANVAS_PUBLIC_URL on https: the session "
            "cookie is Secure only there",
        )
    if settings.auth_mode == "matura" and settings.matura_url and not settings.matura_client_secret:
        refuse(
            "matura_client_secret",
            "AGENTCANVAS_MATURA_URL needs AGENTCANVAS_MATURA_CLIENT_SECRET to read the change feed",
        )
    production = settings.env in ("staging", "prod") or settings.edition == "hosted"
    # real sign-in means real people's data whatever AGENTCANVAS_ENV says (left unset, it is "dev"): the key signs
    # links and sessions and, without a KMS, wraps the secrets' keys (L4). Only the test suite's "test" is let off
    signed_in = settings.auth_mode != "dev" and settings.env != "test"
    if (production or signed_in) and (settings.secret_key == DEV_SECRET_KEY or len(settings.secret_key) < 32):
        refuse(
            "secret_key",
            "AGENTCANVAS_SECRET_KEY is the development default or shorter than 32 characters; set 64+ random "
            "characters for staging, prod, the hosted edition or any sign-in other than local mode",
        )
    if settings.edition == "hosted" and settings.script_execution not in ("docker", "langsmith", "remote"):
        refuse(
            "script_execution",
            "the hosted edition runs workspace scripts in a sandbox: set AGENTCANVAS_SCRIPT_EXECUTION=remote "
            "(the sandbox service), docker or langsmith",
        )
    if (
        settings.env in ("staging", "prod")
        and settings.script_execution in ("inprocess", "subprocess")
        and not settings.allow_unisolated_scripts
    ):
        refuse(
            "script_execution",
            f"AGENTCANVAS_SCRIPT_EXECUTION={settings.script_execution} runs workspace code as the API's own user, with "
            "its database password and keys in reach: set it to remote (the sandbox service), docker or langsmith, "
            "or AGENTCANVAS_ALLOW_UNISOLATED_SCRIPTS=true when only people you trust edit workspaces",
        )
    if settings.sandbox_mcp and settings.script_execution not in ("docker", "remote"):
        refuse(
            "sandbox_mcp",
            "AGENTCANVAS_SANDBOX_MCP runs local app connectors in the sandbox, which needs "
            f"AGENTCANVAS_SCRIPT_EXECUTION=docker or remote (it is {settings.script_execution})",
        )
    if settings.script_execution == "remote" and not (settings.sandbox_url and settings.sandbox_token):
        refuse(
            "sandbox_url",
            "AGENTCANVAS_SCRIPT_EXECUTION=remote needs AGENTCANVAS_SANDBOX_URL and AGENTCANVAS_SANDBOX_TOKEN",
        )
    return out


class Authenticator:
    """Verifies bearer JWTs against the issuer's signing keys.

    Keys come from `oidc_jwks_url`, or from the issuer's discovery document when that is unset.
    Tests pass `jwks` (a JWK Set dict) to skip the network.
    """

    def __init__(self, settings: Settings, jwks: dict[str, Any] | None = None):
        self.settings = settings
        self._static = PyJWKSet.from_dict(jwks) if jwks is not None else None
        self._client: PyJWKClient | None = None
        self._lock = asyncio.Lock()

    async def _jwks_client(self) -> PyJWKClient:
        async with self._lock:
            if self._client is None:
                url = self.settings.oidc_jwks_url or await self._discover_jwks_url()
                # only the JWK Set is cached, and it expires: a key the issuer drops stops verifying after the lifespan
                self._client = PyJWKClient(
                    url, cache_jwk_set=True, cache_keys=False, lifespan=self.settings.oidc_jwks_cache_s
                )
            return self._client

    async def _discover_jwks_url(self) -> str:
        issuer = (self.settings.oidc_issuer or "").rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(f"{issuer}/.well-known/openid-configuration")
                r.raise_for_status()
                return r.json()["jwks_uri"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise Unauthorized(f"cannot load the identity provider's signing keys: {exc}") from None

    async def signing_key(self, token: str) -> Any:
        """The issuer's key that signed `token` (an access, ID or logout token), by its `kid` (401 when unknown)."""
        return await self._key(token)

    async def _key(self, token: str) -> Any:
        try:
            kid = jwt.get_unverified_header(token).get("kid")
        except jwt.PyJWTError:
            raise Unauthorized("malformed bearer token") from None
        if self._static is not None:
            for key in self._static.keys:
                if kid is None or key.key_id == kid:
                    return key.key
            raise Unauthorized("token signed with an unknown key")
        client = await self._jwks_client()
        try:  # PyJWKClient fetches with urllib: keep it off the event loop
            return (await asyncio.to_thread(client.get_signing_key_from_jwt, token)).key
        except jwt.PyJWTError as exc:
            raise Unauthorized(f"cannot find the token's signing key: {exc}") from None

    async def verify(self, token: str) -> Identity:
        key = await self._key(token)
        s = self.settings
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=ALGORITHMS,
                audience=s.oidc_audience,
                issuer=s.oidc_issuer,
                leeway=s.oidc_leeway_s,
                options={"require": ["exp", "iss", "sub"]},
            )
        except jwt.ExpiredSignatureError:
            raise Unauthorized("token expired") from None
        except jwt.PyJWTError as exc:
            raise Unauthorized(f"invalid token: {exc}") from None
        if s.auth_mode == "matura":
            check_access_token(jwt.get_unverified_header(token), claims)
        return identity_of(s, claims)


def identity_for(settings: Settings, method: str, claims: dict[str, Any]) -> Identity:
    """Who a web session's claims say the person is: by how they signed in (`auth_session.method`)."""
    if method == "saml":
        from agentcanvas.security import saml

        return saml.identity(claims)
    return identity_of(settings, claims)


def identity_of(settings: Settings, claims: dict[str, Any]) -> Identity:
    """Who verified claims say the person is: a bearer token's, or a web sign-in's (`security/oidc_code.py`)."""
    if not str(claims.get("sub") or "").strip():  # identities are keyed by subject: a blank one would be everybody's
        raise Unauthorized("invalid token: the subject is empty")
    email = claims.get(settings.oidc_email_claim) or claims.get("email") or ""
    return Identity(
        subject=str(claims["sub"]),
        email=str(email),
        name=claims.get("name") or claims.get("preferred_username"),
        email_verified=_verified(claims.get("email_verified"), trust_absent=settings.oidc_trust_email),
        claims=claims,
    )


def check_access_token(header: dict[str, Any], claims: dict[str, Any]) -> None:
    """Matura mode: refuse the other tokens the realm signs with the same keys (Matura's contract, section 2.1). An ID
    token names the app's client as its audience too, so signature, issuer, audience and expiry do not tell it apart:
    401 for a JWT header `typ` other than `JWT`, `at+jwt` or `application/at+jwt`; a `typ` claim other than `Bearer`
    (`ID`, `Refresh`, `Offline`, `Logout`, `DPoP`); or, with no `typ` claim, a `nonce`, `at_hash`, `c_hash` or
    `events` claim. A token with none of these is accepted: test issuers may omit `typ`."""
    if "typ" in header:
        h = header["typ"]
        if not isinstance(h, str) or h.lower() not in ("jwt", "at+jwt", "application/at+jwt"):
            raise Unauthorized(f"invalid token: not an access token (header typ {h})")
    if "typ" in claims:
        if claims["typ"] != "Bearer":
            raise Unauthorized(f"invalid token: not an access token (typ {claims['typ']})")
        return
    for marker in ("nonce", "at_hash", "c_hash", "events"):
        if marker in claims:
            raise Unauthorized(f'invalid token: not an access token (it has the "{marker}" claim)')


def _verified(claim: Any, *, trust_absent: bool) -> bool:
    """`email_verified` must be boolean true; with `oidc_trust_email`, a missing claim counts as verified
    (never an explicit false or a string)."""
    if claim is None:
        return trust_absent
    return claim is True


def bearer(authorization: str | None) -> str:
    """The token of an `Authorization: Bearer …` header (401 when missing or of another scheme)."""
    if not authorization:
        raise Unauthorized("sign in: send Authorization: Bearer <token>")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise Unauthorized("expected Authorization: Bearer <token>")
    return token.strip()
