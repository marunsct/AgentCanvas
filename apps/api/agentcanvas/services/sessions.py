"""Server-side web sessions (`AGENTCANVAS_SESSION_MODE=cookie`) and "sign out everywhere" in every mode.

**Cookie sessions.** A web sign-in (OIDC now, SAML later: both call `issue`) starts a session: a random value in an
HttpOnly, Secure, SameSite=Lax cookie (`__Host-ac_session` over https), of which only the SHA-256 is kept
(`auth_session`). Every request looks its row up (`resolve`), so ending a session takes effect at once on every
server. A session ends when:

- the person signs out (`POST /v1/auth/logout`), signs out everywhere, or ends it from Settings > You > Sessions;
- an admin signs them out (`POST /v1/org/members/{user_id}/sign-out`);
- the identity provider says they signed out there (back-channel logout, by its session id `sid` or the person);
- the identity provider said when it ends (SAML's `SessionNotOnOrAfter`), and that time came;
- nobody used it for `session_idle_minutes`, or `session_max_hours` passed since sign-in. An organisation may set
  shorter ones for requests acting in it (Settings > Organisation > Limits), never longer.

Writes carry a second, readable cookie (`__Host-ac_csrf`) whose value the web app sends back in `X-CSRF-Token`
(double submit). The value is an HMAC of the session cookie under the server's secret key, so a cookie planted by a
sibling domain cannot be paired with a header of the attacker's choosing.

**Bearer tokens.** Signing out everywhere (and an admin's sign-out) also sets `app_user.sessions_valid_after`: the
identity provider's tokens issued (`iat`) before it are refused from then on (`deps._provisioned`). A browser that
still has a session at the provider gets a new token there; to end that too, end it at the provider. Personal API
tokens are not affected: they are revoked one by one (Settings > You > API tokens).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import Response

from agentcanvas.db.models import AppUser, AuthSession
from agentcanvas.db.repositories import provider_subject
from agentcanvas.errors import Forbidden, Unauthorized
from agentcanvas.security import token_hash
from agentcanvas.settings import Settings

SESSION, CSRF, LOGIN = "ac_session", "ac_csrf", "ac_login"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
TOUCH_EVERY = timedelta(minutes=1)  # how often a session's last use is written down
LOGIN_TTL_S = 600  # a sign-in started must come back within this
METHODS = ("oidc", "saml")
KEEP_ENDED = timedelta(days=30)  # ended sessions are listed (and kept for the record) this long, then deleted


def web_base(settings: Settings) -> str:
    """Where people reach the web app (its address, without a trailing slash)."""
    return (settings.public_url or next(iter(settings.cors_origins), "")).rstrip("/")


def secure(settings: Settings) -> bool:
    """Cookies are Secure, and named `__Host-…`, unless the web app is served over plain http (local development)."""
    return not web_base(settings).startswith("http://")


def cookie_name(settings: Settings, base: str) -> str:
    return f"__Host-{base}" if secure(settings) else base


hash_token = token_hash.hash_token  # the hashed-token convention (security/token_hash.py)


def csrf_token(settings: Settings, raw: str) -> str:
    """The CSRF value that goes with a session cookie."""
    mac = hmac.new(settings.secret_key.encode(), b"agentcanvas csrf:" + raw.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def check_csrf(settings: Settings, raw: str, method: str, header: str | None) -> None:
    """A write made with the session cookie must carry the CSRF value (403 otherwise): another site can make the
    browser send the cookie, not read the value."""
    if method in SAFE_METHODS:
        return
    if not header or not hmac.compare_digest(header.encode(), csrf_token(settings, raw).encode()):
        raise Forbidden(f"missing or wrong {CSRF_HEADER}: send the value of the {CSRF} cookie with every change")


@dataclass
class Issued:
    cookie: str  # the session cookie's value: given to the browser once, never stored
    csrf: str
    row: AuthSession


@dataclass(frozen=True)
class Active:
    """A session that `resolve` found live."""

    id: str
    user_id: str
    method: str
    claims: dict[str, Any]
    created_at: datetime
    last_seen_at: datetime


def _utc(when: datetime) -> datetime:
    return when if when.tzinfo else when.replace(tzinfo=UTC)


async def issue(
    s: AsyncSession, settings: Settings, *, user_id: str, method: str, claims: dict[str, Any],
    idp_sid: str | None = None, ip: str | None = None, user_agent: str | None = None, ends: datetime | None = None,
) -> Issued:  # fmt: skip
    """Start a session for a person who just signed in (`method` oidc or saml, `claims` what the sign-in said about
    them: acr, amr, groups; `ends` when the identity provider ends it, if it says so: never later than this server
    would). Committed. The caller sets the cookies (`set_cookies`)."""
    if method not in METHODS:
        raise ValueError(f"unknown sign-in method {method!r}")
    raw = "acs_" + secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    hours = settings.session_max_hours
    limits = [t for t in (now + timedelta(hours=hours) if hours > 0 else None, ends) if t is not None]
    row = AuthSession(
        id="ses_" + secrets.token_hex(8), token_hash=hash_token(raw), user_id=user_id, method=method,
        idp_sid=str(idp_sid)[:512] if idp_sid else None, claims=claims, ip=(ip or None),
        user_agent=(user_agent or "")[:512] or None, created_at=now, last_seen_at=now,
        expires_at=min(limits, default=None),
    )  # fmt: skip
    s.add(row)
    await s.commit()
    return Issued(raw, csrf_token(settings, raw), row)


def set_cookies(response: Response, settings: Settings, issued: Issued) -> None:
    """The session cookie (HttpOnly) and its CSRF value (readable by the web app), for the whole site."""
    hours = settings.session_max_hours
    age = hours * 3600 if hours > 0 else None  # no limit: a browser-session cookie
    sec = secure(settings)
    response.set_cookie(
        cookie_name(settings, SESSION), issued.cookie, max_age=age, path="/", secure=sec, httponly=True, samesite="lax"
    )
    response.set_cookie(
        cookie_name(settings, CSRF), issued.csrf, max_age=age, path="/", secure=sec, httponly=False, samesite="lax"
    )


def clear_cookies(response: Response, settings: Settings) -> None:
    sec = secure(settings)
    for base in (SESSION, CSRF):
        name = cookie_name(settings, base)
        response.delete_cookie(name, path="/", secure=sec, httponly=base == SESSION, samesite="lax")


def session_cookie(settings: Settings, cookies: dict[str, str]) -> str | None:
    return cookies.get(cookie_name(settings, SESSION)) or None


def _ended_by_clock(
    created_at: datetime, last_seen_at: datetime, idle_minutes: int, max_hours: int, now: datetime
) -> str:
    """Why a session has ended by the clock ("" when it has not); 0 is no limit."""
    if max_hours > 0 and _utc(created_at) + timedelta(hours=max_hours) <= now:
        return f"this sign-in is more than {max_hours} hours old: sign in again"
    if idle_minutes > 0 and _utc(last_seen_at) + timedelta(minutes=idle_minutes) <= now:
        return f"this sign-in was not used for {idle_minutes} minutes: sign in again"
    return ""


async def resolve(s: AsyncSession, settings: Settings, raw: str) -> Active:
    """The live session a cookie belongs to (401 for an unknown, ended or timed-out one). Writes nothing: `touch`
    notes its use once the organisation's own timeouts were checked too."""
    row = await s.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(raw)))
    if row is None or not hmac.compare_digest(row.token_hash, hash_token(raw)):
        raise Unauthorized("unknown session: sign in again")
    if row.revoked_at is not None:
        raise Unauthorized("this session was signed out: sign in again")
    now = datetime.now(UTC)
    if row.expires_at is not None and _utc(row.expires_at) <= now:
        raise Unauthorized("this session expired: sign in again")
    if why := _ended_by_clock(
        row.created_at, row.last_seen_at, settings.session_idle_minutes, settings.session_max_hours, now
    ):
        raise Unauthorized(why)
    return Active(row.id, row.user_id, row.method, dict(row.claims or {}), _utc(row.created_at), _utc(row.last_seen_at))


def check_org(active: Active, effective: dict[str, Any]) -> None:
    """The timeouts of the organisation a request acts in, when it set shorter ones than the server's (401)."""
    idle, longest = int(effective.get("session_idle_minutes") or 0), int(effective.get("session_max_hours") or 0)
    if why := _ended_by_clock(active.created_at, active.last_seen_at, idle, longest, datetime.now(UTC)):
        raise Unauthorized(why.replace(": sign in", " (this organisation's limit): sign in"))


def touch_due(active: Active) -> bool:
    """Whether the session's last use is old enough to write down again."""
    return active.last_seen_at <= datetime.now(UTC) - TOUCH_EVERY


async def touch(s: AsyncSession, active: Active) -> None:
    """Note the session's use, at most once a minute (the idle timeout counts from it). Committed."""
    now = datetime.now(UTC)
    await s.execute(
        update(AuthSession)
        .where(AuthSession.id == active.id, AuthSession.last_seen_at <= now - TOUCH_EVERY)
        .values(last_seen_at=now)
    )
    await s.commit()


def _live() -> Any:
    return AuthSession.revoked_at.is_(None)


async def end(s: AsyncSession, session_id: str, reason: str, user_id: str | None = None) -> bool:
    """End one session (only one of `user_id`'s when given). Committed. False when there was no such live one."""
    q = update(AuthSession).where(AuthSession.id == session_id, _live())
    if user_id is not None:
        q = q.where(AuthSession.user_id == user_id)
    done = await s.execute(q.values(revoked_at=datetime.now(UTC), revoked_reason=reason))
    await s.commit()
    return bool(getattr(done, "rowcount", 0))


async def end_by_cookie(s: AsyncSession, raw: str, reason: str) -> str | None:
    """End the session of a cookie. Committed. Returns whose it was (None when there was no such live one)."""
    row = await s.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(raw), _live()))
    if row is None:
        return None
    user_id = row.user_id
    await s.execute(
        update(AuthSession)
        .where(AuthSession.id == row.id, _live())
        .values(revoked_at=datetime.now(UTC), revoked_reason=reason)
    )
    await s.commit()
    return user_id


async def live(s: AsyncSession, raw: str) -> AuthSession | None:
    """The session of a cookie while it has not been ended (to sign out at the identity provider too)."""
    return await s.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(raw), _live()))


async def end_everywhere(s: AsyncSession, user_id: str, reason: str, keep: str | None = None) -> int:
    """End every session of a person (but `keep`, the one asking, when given) and refuse the identity provider's
    tokens issued until now. Committed. Returns how many sessions ended."""
    now = datetime.now(UTC)
    q = update(AuthSession).where(AuthSession.user_id == user_id, _live())
    if keep is not None:
        q = q.where(AuthSession.id != keep)
    done = await s.execute(q.values(revoked_at=now, revoked_reason=reason))
    # whole seconds, as a token's `iat`: one issued in the same second as the sign-out still counts
    await s.execute(
        update(AppUser).where(AppUser.id == user_id).values(sessions_valid_after=now.replace(microsecond=0))
    )
    await s.commit()
    return int(getattr(done, "rowcount", 0) or 0)


async def end_for_provider(s: AsyncSession, method: str, sid: str | None, subject: str | None) -> list[str]:
    """The identity provider says someone signed out there (back-channel logout): end the sessions of that provider
    session (`sid`, of that person when `subject` is given too) or, without one, all of that person's sessions from
    that provider. `method` oidc or saml also says whose `subject` it is (an OIDC `sub`, a SAML NameID). Committed.
    Returns whose sessions ended (a person once per session)."""
    if not sid and not subject:
        return []
    q = select(AuthSession.id, AuthSession.user_id).where(AuthSession.method == method, _live())
    if sid:
        q = q.where(AuthSession.idp_sid == sid)
    if subject:
        person = select(AppUser.id).where(AppUser.oidc_subject == provider_subject(method, subject))
        q = q.where(AuthSession.user_id.in_(person))
    found = (await s.execute(q)).all()
    if not found:
        return []
    await s.execute(
        update(AuthSession)
        .where(AuthSession.id.in_([i for i, _ in found]), _live())
        .values(revoked_at=datetime.now(UTC), revoked_reason="provider")
    )
    await s.commit()
    return [u for _, u in found]


async def of_user(s: AsyncSession, settings: Settings, user_id: str) -> list[AuthSession]:
    """A person's sessions, newest first: the live ones, then those that ended in the last `KEEP_ENDED`."""
    since = datetime.now(UTC) - KEEP_ENDED
    rows = await s.scalars(
        select(AuthSession)
        .where(AuthSession.user_id == user_id, or_(_live(), AuthSession.revoked_at > since))
        .order_by(AuthSession.created_at.desc())
        .limit(200)
    )
    return list(rows)


def state_of(settings: Settings, row: AuthSession, now: datetime | None = None) -> str:
    """ "active", "signed out" or "expired"."""
    if row.revoked_at is not None:
        return "signed out"
    now = now or datetime.now(UTC)
    if row.expires_at is not None and _utc(row.expires_at) <= now:
        return "expired"
    idle, longest = settings.session_idle_minutes, settings.session_max_hours
    if _ended_by_clock(row.created_at, row.last_seen_at, idle, longest, now):
        return "expired"
    return "active"


async def purge(s: AsyncSession, now: datetime | None = None) -> int:
    """Delete sessions that ended (or expired) more than `KEEP_ENDED` ago. Committed."""
    cutoff = (now or datetime.now(UTC)) - KEEP_ENDED
    done = await s.execute(
        delete(AuthSession).where(
            or_(AuthSession.revoked_at < cutoff, AuthSession.expires_at < cutoff, AuthSession.last_seen_at < cutoff)
        )
    )
    await s.commit()
    return int(getattr(done, "rowcount", 0) or 0)


# --- a sign-in in progress: what the callback must find again, in a signed cookie --------------------------------


def _mac(settings: Settings, body: bytes) -> bytes:
    return hmac.new(settings.secret_key.encode(), b"agentcanvas login:" + body, hashlib.sha256).digest()


def seal_login(settings: Settings, data: dict[str, Any]) -> str:
    """A sign-in's state, nonce, code verifier and return path, signed, for the callback (good for `LOGIN_TTL_S`)."""
    body = json.dumps({**data, "exp": int(time.time()) + LOGIN_TTL_S}, separators=(",", ":")).encode()
    enc = base64.urlsafe_b64encode
    return f"{enc(body).rstrip(b'=').decode()}.{enc(_mac(settings, body)).rstrip(b'=').decode()}"


def open_login(settings: Settings, value: str | None) -> dict[str, Any]:
    """The sign-in `seal_login` sealed (401 when missing, tampered with or too old)."""
    if not value or "." not in value:
        raise Unauthorized("this sign-in was not started here, or took too long: start again")
    body_b64, _, tag_b64 = value.partition(".")
    try:
        body = base64.urlsafe_b64decode(body_b64 + "=" * (-len(body_b64) % 4))
        tag = base64.urlsafe_b64decode(tag_b64 + "=" * (-len(tag_b64) % 4))
        data = json.loads(body)
    except ValueError:
        raise Unauthorized("this sign-in was not started here: start again") from None
    if not hmac.compare_digest(tag, _mac(settings, body)) or not isinstance(data, dict):
        raise Unauthorized("this sign-in was not started here: start again")
    if int(data.get("exp", 0)) < time.time():
        raise Unauthorized("this sign-in took too long: start again")
    return data


def safe_return(path: str | None) -> str:
    """Where to send the browser after signing in: a path of the web app only (never another site)."""
    if not path or not path.startswith("/") or path.startswith(("//", "/\\")) or any(c in path for c in "\r\n\\"):
        return "/"
    return path[:2000]
