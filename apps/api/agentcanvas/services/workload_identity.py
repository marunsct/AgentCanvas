"""Workload identity federation (SEC-5): a workload trades its platform's own identity token for a service account's.

A CI job on GitHub Actions, or a pod with a Kubernetes service account, already holds a signed OIDC token that says
who it is (`sub`: `repo:my-org/my-repo:ref:refs/heads/main`, `system:serviceaccount:ci:deployer`) and for whom it
was made (`aud`). A service account trusts such tokens through its `federations`: each names an issuer, the audience
the token must carry, a pattern its subject must match (`*`: any run of characters) and, optionally, other claims
that must match too (`repository_owner_id`, `environment`…). `POST /v1/auth/token-exchange` checks the token and
answers a one-hour token of the account (`api/v1/service_accounts.py`): no long-lived secret is stored in CI.

The token is checked like a sign-in's (`security/auth.py`): an asymmetric signature (no `none`, no shared-secret
algorithms) by a key the issuer publishes, issuer, audience, expiry and not-before. The issuer's discovery document
and key set are fetched over https only, through the pinned-address client (`adapters/langchain/pinned.py`: never
the cloud metadata address; on the hosted edition, public addresses only), without redirects, at most
`MAX_DOCUMENT_BYTES`, and kept `KEYS_TTL_S` seconds per issuer.

A token is traded once (`AGENTCANVAS_WORKLOAD_TOKENS_ONCE`): whoever finds it later, in a job's log say, gets nothing
for it. `replay_key` (its issuer and `jti`, or a hash of the token when it has none) is kept in the database until the
token ends, so it holds across servers and restarts, and a token that would end later than `MAX_LIFE_S` from now is
refused, so what is kept stays bounded.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
import jwt
from jwt import PyJWKSet

from agentcanvas.errors import InvalidInput, Unauthorized
from agentcanvas.log import get_logger
from agentcanvas.security.auth import ALGORITHMS
from agentcanvas.services.oauth import secure_url

log = get_logger(__name__)

KEYS_TTL_S = 300.0  # an issuer's key set is fetched again after this
REFETCH_AFTER_S = 30.0  # a token signed with a key not yet seen fetches the set again, at most this often
MAX_DOCUMENT_BYTES = 512 * 1024
LEEWAY_S = 60
MAX_LIFE_S = 7 * 86400  # an identity token ends within this: platforms' last minutes to a day
MAX_FEDERATIONS = 10
MAX_CLAIMS = 10
MAX_WILDCARDS = 4  # each * is a `.*`: a few keep matching linear enough on any subject
REFUSED = "this identity token is not one the service account trusts"  # the same answer whatever did not match


def _default_client(public_only: bool) -> httpx.AsyncClient:
    if public_only:  # the hosted edition: every address an issuer names must be public, checked on connect
        from agentcanvas.adapters.langchain.pinned import public_async_client

        return public_async_client(timeout=10, follow_redirects=False)
    from agentcanvas.adapters.langchain.pinned import no_metadata_async_client  # never the metadata address

    return no_metadata_async_client(timeout=10, follow_redirects=False)


# the HTTP client for discovery documents and key sets; tests substitute one that reaches a fake issuer
client_factory: Callable[[bool], httpx.AsyncClient] = _default_client


# ------------------------------------------------------------------------------------------------- rules ----
def pattern(value: str) -> re.Pattern[str]:
    """A subject or claim pattern: `*` is any run of characters, everything else is itself."""
    return re.compile("^" + ".*".join(re.escape(part) for part in value.split("*")) + "$", re.DOTALL)


def matches(value: str, glob: str) -> bool:
    return pattern(glob).match(value) is not None


def check_rule(rule: Mapping[str, Any]) -> dict[str, Any]:
    """A federation rule as stored (InvalidInput when it would trust too much or cannot work)."""
    issuer = str(rule.get("issuer") or "").strip()
    audience = str(rule.get("audience") or "").strip()
    subject = str(rule.get("subject") or "").strip()
    claims = dict(rule.get("claims") or {})
    secure_url(issuer, "the issuer")
    if issuer.endswith("/.well-known/openid-configuration"):
        raise InvalidInput("the issuer is the token's `iss`, without /.well-known/openid-configuration")
    if not audience:
        raise InvalidInput("say which audience (`aud`) the identity tokens must carry")
    # a pattern that starts with * would trust every subject of the issuer: every repository on GitHub
    if not subject or subject.startswith("*"):
        raise InvalidInput("the subject pattern must start with a fixed part, e.g. repo:my-org/my-repo:*")
    if any(p.count("*") > MAX_WILDCARDS for p in (subject, *(str(v) for v in claims.values()))):
        raise InvalidInput(f"a pattern has at most {MAX_WILDCARDS} *")
    if len(claims) > MAX_CLAIMS or not all(isinstance(k, str) and k and isinstance(v, str) for k, v in claims.items()):
        raise InvalidInput(f"claims: at most {MAX_CLAIMS} names, each with a text pattern")
    if {"iss", "aud", "sub", "exp", "nbf", "iat"} & set(claims):
        raise InvalidInput("claims: issuer, audience, subject and times are checked already; name other claims")
    return {"issuer": issuer, "audience": audience, "subject": subject, "claims": claims}


def _claims_match(rule: Mapping[str, Any], claims: Mapping[str, Any]) -> bool:
    if not matches(str(claims.get("sub", "")), str(rule["subject"])):
        return False
    for name, glob in (rule.get("claims") or {}).items():
        found = claims.get(name)
        if found is None or isinstance(found, dict | list) or not matches(str(found), glob):
            return False
    return True


# -------------------------------------------------------------------------------------------------- keys ----
@dataclass
class _Fetched:
    at: float
    keys: PyJWKSet


class IssuerKeys:
    """Each issuer's signing keys, from its discovery document, kept for `KEYS_TTL_S`."""

    def __init__(self) -> None:
        self._found: dict[tuple[str, bool], _Fetched] = {}
        self._lock = asyncio.Lock()

    def clear(self) -> None:
        self._found.clear()

    async def key(self, issuer: str, kid: str | None, public_only: bool) -> Any:
        found = await self._keys(issuer, public_only, fresh=False)
        key = _pick(found.keys, kid)
        if key is None and time.monotonic() - found.at > REFETCH_AFTER_S:  # the issuer may have rotated its keys
            key = _pick((await self._keys(issuer, public_only, fresh=True)).keys, kid)
        if key is None:
            raise Unauthorized(REFUSED)
        return key

    async def _keys(self, issuer: str, public_only: bool, *, fresh: bool) -> _Fetched:
        async with self._lock:
            found = self._found.get((issuer, public_only))
            if found is not None and not fresh and time.monotonic() - found.at < KEYS_TTL_S:
                return found
            try:
                keys = await _fetch(issuer, public_only)
            except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError, jwt.PyJWTError, InvalidInput) as exc:
                log.warning("workload_identity.keys_failed", issuer=issuer, error=type(exc).__name__)
                raise Unauthorized("the identity token's issuer did not publish usable signing keys") from None
            found = self._found[(issuer, public_only)] = _Fetched(time.monotonic(), keys)
            return found


def _pick(keys: PyJWKSet, kid: str | None) -> Any:
    for k in keys.keys:
        if kid is None or k.key_id == kid:
            return k.key
    return None


async def _get_json(client: httpx.AsyncClient, url: str) -> dict[str, Any]:
    r = await client.get(url, headers={"Accept": "application/json"})
    r.raise_for_status()
    if len(r.content) > MAX_DOCUMENT_BYTES:
        raise ValueError("document too large")
    found = r.json()
    if not isinstance(found, dict):
        raise ValueError("not a JSON object")
    return found


async def _fetch(issuer: str, public_only: bool) -> PyJWKSet:
    async with client_factory(public_only) as client:
        doc = await _get_json(client, issuer.rstrip("/") + "/.well-known/openid-configuration")
        if doc.get("issuer") != issuer:  # OpenID Connect Discovery 4.3: the document must name the same issuer
            raise ValueError("the discovery document names another issuer")
        jwks_uri = secure_url(str(doc["jwks_uri"]), "the issuer's jwks_uri")
        return PyJWKSet.from_dict(await _get_json(client, jwks_uri))


keys = IssuerKeys()


# ---------------------------------------------------------------------------------------------- checking ----
@dataclass(frozen=True)
class Verified:
    rule: dict[str, Any]
    claims: dict[str, Any]
    replay_key: str  # what makes it this token, hashed (services/saml_replay.py)

    @property
    def ends(self) -> datetime:
        """From when on the token is refused for its age."""
        return datetime.fromtimestamp(int(self.claims["exp"]) + LEEWAY_S + 1, UTC)

    @property
    def subject(self) -> str:
        return str(self.claims.get("sub", ""))


def replay_key(token: str, claims: Mapping[str, Any]) -> str:
    """A hash of what makes a verified token itself: its issuer and `jti`, else what was signed (never the signature:
    one text can have several valid ones)."""
    jti = claims.get("jti")
    own = f"jti\0{jti}" if isinstance(jti, str) and jti else f"token\0{token.rpartition('.')[0]}"
    return hashlib.sha256(f"workload\0{claims['iss']}\0{own}".encode()).hexdigest()


async def verify(token: str, rules: list[dict[str, Any]], *, public_only: bool) -> Verified:
    """The rule that trusts `token`, and its verified claims (401, always with the same answer, when none does)."""
    try:
        header = jwt.get_unverified_header(token)
        # read only to find whose keys to check with; the claims used are the verified ones of `jwt.decode` below
        issuer = jwt.decode(token, options={"verify_signature": False}).get("iss")  # nosemgrep: unverified-jwt-decode
    except jwt.PyJWTError:
        raise Unauthorized(REFUSED) from None
    candidates = [r for r in rules if isinstance(issuer, str) and r.get("issuer") == issuer]
    if not candidates or header.get("alg") not in ALGORITHMS:
        raise Unauthorized(REFUSED)
    key = await keys.key(issuer, header.get("kid"), public_only)  # type: ignore[arg-type]
    for rule in candidates:
        try:
            claims = jwt.decode(
                token, key, algorithms=ALGORITHMS, audience=rule["audience"], issuer=issuer, leeway=LEEWAY_S,
                options={"require": ["exp", "iss", "sub", "aud"]},
            )  # fmt: skip
        except jwt.ExpiredSignatureError:
            raise Unauthorized("this identity token expired") from None
        except jwt.InvalidAudienceError:
            continue
        except jwt.PyJWTError:
            raise Unauthorized(REFUSED) from None
        if _claims_match(rule, claims):
            if int(claims["exp"]) > time.time() + MAX_LIFE_S:
                raise Unauthorized(f"this identity token lasts too long: at most {MAX_LIFE_S // 86400} days")
            return Verified(rule, claims, replay_key(token, claims))
    raise Unauthorized(REFUSED)
