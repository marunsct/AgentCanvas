"""`Idempotency-Key` on the requests that create, start or release something (DEV-3, docs/user-guide/api.md#retries).

A client that sends a POST and loses the answer (a timeout, a dropped connection) cannot know whether it was done.
With an `Idempotency-Key` header (any unique value up to 255 printable characters, a UUID say) it can send the same
request again: the server does it once, and a retry gets the first answer again, with `Idempotency-Replayed: true`.

| The key was                                   | The answer                                                   |
|-----------------------------------------------|--------------------------------------------------------------|
| never seen (or more than 24 hours ago)        | the request is done; a 2xx answer is kept for 24 hours       |
| seen with the same request, answered          | the kept answer, `Idempotency-Replayed: true`                |
| seen with the same request, still being done  | 409 `idempotency-key-in-use`, `Retry-After: 1`               |
| seen with another request (method, path, body) | 422 `idempotency-key-reused`                                |

Keys belong to the caller: a person or service account (`user:<id>`, for an API token with its limits, so a narrower
one never gets a wider one's answer), a deployment's key holders or one signed-in
end user of it (`deployment:<id>:<who>`), a webhook (`hook:<id>`). Another caller's key never matches. An answer that
is not a success (4xx, 5xx) is not kept: nothing was done, so the retry runs again. An answer is kept encrypted with
the organisation's data key (it can hold a run's output, or a new key or token, which is shown once: a lost answer is
when its retry needs it most, and only the same caller with the same request gets it, for a day; the audit log says it
was `replayed`); one over `MAX_KEPT_BYTES` is not
kept, and its retries answer 409. The server doing a request says so every `RENEW_EVERY` (a publish that runs test
cases can take longer than `STALE`); one not heard of for `STALE` was lost with its server, and a retry takes it over.

How it fits together: `for_created` runs on every signed-in route and takes the key of each POST that answers 201 or
202, so a new one needs nothing; other signed-in routes ask for it with the `for_user` dependency; the public ones call
`begin` once they know their caller. `begin` claims the key or answers from what is kept. The `Idempotency` middleware
then holds the route's answer until it is kept, so a retry that comes as soon as the answer arrives finds it.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import re
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import Response
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from starlette.datastructures import UploadFile

from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user
from agentcanvas.db import rls
from agentcanvas.db.models import IdempotencyKey
from agentcanvas.errors import Conflict, InvalidInput
from agentcanvas.ids import new_id
from agentcanvas.log import get_logger

log = get_logger(__name__)

HEADER = "Idempotency-Key"
REPLAYED = "Idempotency-Replayed"
KEEP_FOR = timedelta(hours=24)
STALE = timedelta(minutes=10)  # a request not renewed for this long was lost with its server
RENEW_EVERY = timedelta(minutes=2)
MAX_KEPT_BYTES = 1024 * 1024
SWEEP_EVERY = timedelta(minutes=10)
# the answer's own headers a replay sends again (not the request id, cookies, rate limits or lengths)
KEPT_HEADERS = ("content-type", "location", "etag", "x-run-id", "x-thread-id", "x-ai-generated")
_FORM = re.compile(r"^[\x20-\x7e]{1,255}$")


class KeyReused(InvalidInput):
    title, type_ = "Idempotency key reused", "https://agentcanvas.dev/errors/idempotency-key-reused"


class KeyInUse(Conflict):
    title, type_ = "Idempotency key in use", "https://agentcanvas.dev/errors/idempotency-key-in-use"


class Replayed(Exception):
    def __init__(self, response: Response):
        super().__init__("replayed")
        self.response = response


@dataclass
class Claim:
    org_id: str
    row_id: str


@dataclass
class _Served:
    claim: Claim | None = None
    renewing: asyncio.Task[None] | None = None

    async def stop(self) -> None:
        if (task := self.renewing) is not None:
            self.renewing = None
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


# the request being served: the middleware gives each one its own (shared by reference with the route's tasks)
_SERVED: ContextVar[_Served | None] = ContextVar("agentcanvas_idempotency", default=None)


PATTERN = r"^[\x20-\x7e]+$"
HELP = (
    "any unique value (a UUID): a retry with the same key and request is done once, and answers "
    "the first answer again (`Idempotency-Replayed: true`) for 24 hours"
)
# the header as the OpenAPI document declares it on the routes `for_created` covers: what `_key_header` declares
PARAMETER: dict[str, Any] = {
    "name": HEADER, "in": "header", "required": False, "description": HELP,
    "schema": {
        "anyOf": [{"type": "string", "minLength": 1, "maxLength": 255, "pattern": PATTERN}, {"type": "null"}],
        "description": HELP, "title": HEADER,
    },
}  # fmt: skip


def _key_header() -> Any:
    return Header(None, alias=HEADER, min_length=1, max_length=255, pattern=PATTERN, description=HELP)


def accepts_key(idempotency_key: str | None = _key_header()) -> None:
    """A dependency that declares the header (the OpenAPI document lists it) and checks its form (422); the route
    calls `begin` itself once it knows its caller."""
    del idempotency_key


async def for_user(
    request: Request, user: CurrentUser = Depends(current_user), idempotency_key: str | None = _key_header()
) -> None:
    """A dependency for signed-in routes: the key belongs to the person or service account calling."""
    if idempotency_key is not None:
        await begin(request, user.org_id, caller_of(user))


def caller_of(user: CurrentUser) -> str:
    """Whose key it is. A token's limits are part of it (what a route refuses a narrower token it must not get from
    here), the token itself is not: a workload that renewed its token between two tries is the same caller."""
    if user.token_id is None:
        return f"user:{user.id}"
    limits = (user.scopes, user.token_projects, user.token_environments)
    held = json.dumps([user.token_role, *(sorted(x) if x is not None else None for x in limits)])
    return f"user:{user.id}:token:{hashlib.sha256(held.encode()).hexdigest()[:16]}"


CREATED = (201, 202)


async def for_created(request: Request, user: CurrentUser = Depends(current_user)) -> None:
    """Every signed-in POST that creates or starts something (it answers 201 or 202) takes a key. Runs last of the
    signed-in routes' checks (api/v1/__init__.py); `conventions_openapi` declares the header where this reads it."""
    if request.method == "POST" and getattr(request.scope.get("route"), "status_code", None) in CREATED:
        await begin(request, user.org_id, caller_of(user))


async def begin(request: Request, org: str | Callable[[], Awaitable[str | None]], scope: str) -> None:
    """Claim the request's `Idempotency-Key` for the caller `scope` in organisation `org` (or what finds it, called
    only when a key was sent). Raises `Replayed` with the kept answer, `KeyReused` (422) or `KeyInUse` (409). Nothing
    without a key, or outside the app's middleware."""
    key = request.headers.get(HEADER)
    served = _SERVED.get()
    if key is None or served is None or served.claim is not None:
        return
    if not _FORM.match(key):
        raise InvalidInput(f"{HEADER} must be 1 to 255 printable ASCII characters")
    org_id = org if isinstance(org, str) else await org()
    if not org_id:
        return
    digest = await fingerprint(request)
    store = store_of(request.app)
    served.claim = await store.claim(org_id, scope, key, digest)
    served.renewing = asyncio.create_task(store.keep_claimed(served.claim))


async def fingerprint(request: Request) -> str:
    h = hashlib.sha256()
    body = await _sent(request)
    for part in (request.method.encode(), request.url.path.encode(), request.url.query.encode(), *body):
        h.update(len(part).to_bytes(8, "big") + part)
    return h.hexdigest()


async def _sent(request: Request) -> list[bytes]:
    """What the request sent: its body, or, when its form was read already (an upload), each field and file."""
    try:
        return [await request.body()]
    except RuntimeError:  # the stream is gone: Starlette keeps the form it read
        out = []
        for name, value in (await request.form()).multi_items():
            if isinstance(value, str):
                out += [name.encode(), b"field", value.encode()]
            else:
                out += [name.encode(), b"file " + (value.filename or "").encode(), await _digest(value)]
        return out


async def _digest(upload: UploadFile) -> bytes:
    h = hashlib.sha256()
    await upload.seek(0)
    while chunk := await upload.read(1024 * 1024):
        h.update(chunk)
    await upload.seek(0)  # the route reads it from the start
    return h.digest()


def store_of(app: Any) -> IdempotencyStore:
    store = getattr(app.state, "idempotency", None)
    if store is None:
        store = app.state.idempotency = IdempotencyStore(app.state.db, app.state.keyring)
    return store


class IdempotencyStore:
    def __init__(self, db: Any, keyring: Any):
        self.db, self.keyring = db, keyring
        self._swept: datetime | None = None

    async def claim(self, org_id: str, scope: str, key: str, digest: str, now: datetime | None = None) -> Claim:
        now = now or datetime.now(UTC)
        await self.sweep(now)
        async with self.db.sessionmaker() as s:
            await rls.scope(s, org_id)
            where = (IdempotencyKey.org_id == org_id, IdempotencyKey.scope == scope, IdempotencyKey.key == key)
            for _ in range(3):
                row = await s.scalar(select(IdempotencyKey).where(*where))
                if row is None:
                    row = IdempotencyKey(
                        id=new_id("idk"), org_id=org_id, scope=scope, key=key, request_hash=digest, state="started",
                        started_at=now, expires_at=now + KEEP_FOR,
                    )  # fmt: skip
                    s.add(row)
                    try:
                        await s.commit()
                    except IntegrityError:  # another request with this key claimed it at the same moment
                        await s.rollback()
                        continue
                    return Claim(org_id, row.id)
                if row.expires_at <= now:  # kept long enough: the key is new again
                    await s.execute(delete(IdempotencyKey).where(IdempotencyKey.id == row.id))
                    await s.commit()
                    continue
                if row.request_hash != digest:
                    raise KeyReused(f"this {HEADER} was used with another request: use a new key for a new request")
                if row.state == "done":
                    raise Replayed(await self._answer(s, row))
                if row.started_at > now - STALE:
                    raise KeyInUse(f"a request with this {HEADER} is still being done: retry", retry_after=1)
                # the request was lost with the server that took it: this one takes it over
                taken = await s.execute(
                    update(IdempotencyKey)
                    .where(IdempotencyKey.id == row.id, IdempotencyKey.state == "started",
                           IdempotencyKey.started_at == row.started_at)
                    .values(started_at=now)
                )  # fmt: skip
                await s.commit()
                if getattr(taken, "rowcount", 0) == 1:
                    log.info("idempotency.taken_over", scope=scope.split(":", 1)[0])
                    return Claim(org_id, row.id)
                s.expire_all()
            raise KeyInUse(f"a request with this {HEADER} is still being done: retry", retry_after=1)

    async def keep_claimed(self, claim: Claim) -> None:
        """Say every `RENEW_EVERY` that the request is still being done, until cancelled (it answered or failed)."""
        while True:
            await asyncio.sleep(RENEW_EVERY.total_seconds())
            try:
                await self.renew(claim)
            except Exception as exc:  # noqa: BLE001 - the next one may do
                log.warning("idempotency.renew_failed", error=type(exc).__name__)

    async def renew(self, claim: Claim, now: datetime | None = None) -> None:
        async with self.db.sessionmaker() as s:
            await rls.scope(s, claim.org_id)
            await s.execute(
                update(IdempotencyKey).where(IdempotencyKey.id == claim.row_id, IdempotencyKey.state == "started")
                .values(started_at=now or datetime.now(UTC))
            )  # fmt: skip
            await s.commit()

    async def _answer(self, s: Any, row: IdempotencyKey) -> Response:
        if row.body_enc is None:
            raise Conflict(
                f"the request with this {HEADER} was done, but its answer was too large to keep: read what it made "
                "instead (by its id), or send a new key to do it again"
            )
        cipher = await self.keyring.cipher(s, row.org_id)
        headers = {**(row.headers or {}), REPLAYED: "true"}
        return Response(content=cipher.decrypt(row.body_enc), status_code=row.status_code or 200, headers=headers)

    async def finish(self, claim: Claim, status: int, headers: dict[str, str], body: bytes | None) -> None:
        """Keep a success's answer (None: too large to keep); forget the key after any other answer, so the retry
        runs again."""
        if not 200 <= status < 400:
            await self.release(claim)
            return
        async with self.db.sessionmaker() as s:
            await rls.scope(s, claim.org_id)
            enc = (await self.keyring.cipher(s, claim.org_id)).encrypt(body) if body is not None else None
            await s.execute(
                update(IdempotencyKey).where(IdempotencyKey.id == claim.row_id)
                .values(state="done", status_code=status, headers=headers, body_enc=enc)
            )  # fmt: skip
            await s.commit()

    async def release(self, claim: Claim) -> None:
        async with self.db.sessionmaker() as s:
            await rls.scope(s, claim.org_id)
            await s.execute(delete(IdempotencyKey).where(IdempotencyKey.id == claim.row_id))
            await s.commit()

    async def sweep(self, now: datetime) -> None:
        """Drop keys kept long enough, at most every `SWEEP_EVERY` on each server (as rate windows are)."""
        if self._swept is not None and now - self._swept < SWEEP_EVERY:
            return
        self._swept = now
        async with self.db.sessionmaker() as s, rls.all_tenants(s, "every organisation's expired keys: a delete"):
            await s.execute(delete(IdempotencyKey).where(IdempotencyKey.expires_at <= now))
            await s.commit()


class Idempotency:
    """Holds the answer of a request that claimed a key until it is kept (or the key released), then sends it."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope.get("method") not in ("POST", "PUT", "PATCH", "DELETE"):
            await self.app(scope, receive, send)
            return
        served = _Served()
        token = _SERVED.set(served)
        held: list[dict[str, Any]] = []
        chunks: list[bytes] = []
        size, status, headers, finished = 0, 0, {}, False

        async def holding(message: dict[str, Any]) -> None:
            nonlocal size, status, headers, finished
            claim = served.claim
            if claim is None or finished:
                await send(message)
                return
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = {k.decode().lower(): v.decode() for k, v in message.get("headers", [])}
                held.append(message)
                return
            if message["type"] != "http.response.body":
                await send(message)
                return
            chunk = message.get("body", b"")
            if size <= MAX_KEPT_BYTES:
                size += len(chunk)
                chunks.append(chunk)
            held.append(message)
            if message.get("more_body", False):
                if size > MAX_KEPT_BYTES:  # too large to keep: send what is held, go on without holding
                    while held:
                        await send(held.pop(0))
                return
            finished = True
            kept = {k: v for k, v in headers.items() if k in KEPT_HEADERS}
            body = b"".join(chunks) if size <= MAX_KEPT_BYTES else None
            await _keep(store_of(scope["app"]), claim, status, kept, body)
            served.claim = None
            while held:
                await send(held.pop(0))

        try:
            await self.app(scope, receive, holding)
        except BaseException:
            if served.claim is not None:  # the request failed: nothing was kept, the retry runs again
                await store_of(scope["app"]).release(served.claim)
            raise
        else:
            if served.claim is not None:  # it never answered in full
                await store_of(scope["app"]).release(served.claim)
        finally:
            _SERVED.reset(token)
            await served.stop()


async def _keep(
    store: IdempotencyStore, claim: Claim, status: int, headers: dict[str, str], body: bytes | None
) -> None:
    """Keep the answer; when that fails (the database or the organisation's key is unreachable), the answer still
    goes out, for the work is done, and the key is forgotten: a retry would do it again, which is no worse than not
    having sent a key."""
    try:
        await store.finish(claim, status, headers, body)
    except Exception as exc:  # noqa: BLE001 - whatever failed, the answer goes out
        log.warning("idempotency.keep_failed", error=type(exc).__name__)
        try:
            await store.release(claim)
        except Exception as again:  # noqa: BLE001 - the key then expires with the day
            log.warning("idempotency.release_failed", error=type(again).__name__)


def install(app: FastAPI) -> None:
    """The middleware, and the answer a replay sends."""

    async def _replayed(request: Request, exc: Exception) -> Response:
        assert isinstance(exc, Replayed)
        note(request, replayed=True)  # nothing was done again, but the answer (a new key, say) was given again
        return exc.response

    app.add_exception_handler(Replayed, _replayed)
    app.add_middleware(Idempotency)
