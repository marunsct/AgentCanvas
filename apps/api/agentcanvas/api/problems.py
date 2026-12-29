"""RFC 9457 problem+json error responses (ADR 0009)."""

from __future__ import annotations

import json
import re
import urllib.parse
from traceback import walk_tb
from typing import Any

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout
from sqlalchemy.exc import DataError, IntegrityError, StatementError
from sqlalchemy.exc import TimeoutError as NoConnection
from starlette.exceptions import HTTPException as StarletteHTTPException
from structlog.contextvars import get_contextvars

from agentcanvas import i18n, outside
from agentcanvas.errors import DomainError, InvalidInput
from agentcanvas.log import get_logger

MEDIA = "application/problem+json"
log = get_logger(__name__)
HALF_CHARACTER = (
    "a text holds half a character (a lone UTF-16 surrogate, as when an emoji is cut in two): it cannot be stored"
)
RETRY_BUSY_S = 5  # Retry-After when every database connection is in use


def problem(status: int, title: str, detail: str, type_: str = "about:blank", **extra: Any) -> JSONResponse:
    body = {"type": type_, "title": title, "status": status, "detail": detail, **extra}
    return JSONResponse(body, status_code=status, media_type=MEDIA)


def unexpected_error(request_id: str | None) -> JSONResponse:
    """A bug's answer: the same problem document as every other error (not a text page), with the request id to
    quote; what went wrong stays in the server's log."""
    return problem(
        500,
        "Internal error",
        "something went wrong on the server; quote the request id when you report it",
        "https://agentcanvas.dev/errors/internal",
        request_id=request_id,
    )


def no_connection(exc: Exception) -> JSONResponse | None:
    """The answer when no database connection came free in time (the control database's pool, or the run store's):
    a 503 to retry, not a 500, for nothing is wrong with the request. None for any other error."""
    if not isinstance(exc, NoConnection | PoolTimeout):
        return None
    log.warning("db.no_connection", error=str(exc)[:300])
    resp = problem(
        503,
        "Unavailable",
        f"the server is busy: no database connection came free in time; retry in {RETRY_BUSY_S} s",
        "https://agentcanvas.dev/errors/unavailable",
        retry_after=RETRY_BUSY_S,
    )
    resp.headers["Retry-After"] = str(RETRY_BUSY_S)
    return resp


_SURROGATE = re.compile(rb"\\u[dD][89a-fA-F]|\xed[\xa0-\xbf]")  # either half of a pair, written out or as bytes


def whole_text(request: Request) -> None:
    """422 for a JSON body with half a character in it. SQLite's JSON columns keep one, and then no answer that shows
    the row can be written, and no page that lists it (Postgres refuses it, as this does)."""
    held = vars(request)  # what FastAPI read for the route: nothing for a file, or a body the route reads itself
    if "_json" in held and _SURROGATE.search(held.get("_body") or b""):  # rare, and mostly whole pairs
        try:
            json.dumps(held["_json"], ensure_ascii=False).encode()
        except UnicodeEncodeError:
            raise InvalidInput(HALF_CHARACTER) from None


def install_problem_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(request: Request, exc: DomainError) -> JSONResponse:
        locale = i18n.reader(request)
        detail, fields = exc.detail, exc.extra
        if exc.outside is not None and not (exc.to_member or getattr(request.state, "user", None) is not None):
            detail, fields = outside.refusal(exc)
            log.info("request.refused", path=request.url.path, type=exc.type_, reason=str(exc.detail)[:500])
        extra = {
            k: [i18n.tell(x, locale) if isinstance(x, str) else x for x in v] if isinstance(v, list) else v
            for k, v in fields.items() if k != "challenge"
        }  # fmt: skip
        # a refusal that knows its message is told in the language of the page that asked (P6); others are English
        resp = problem(exc.status, exc.title, i18n.tell(detail, locale), exc.type_, **extra)
        if (challenge := exc.extra.get("challenge")) is not None:  # what a 401 asks for (WWW-Authenticate)
            resp.headers["WWW-Authenticate"] = challenge
        if (retry := exc.extra.get("retry_after")) is not None:
            resp.headers["Retry-After"] = str(retry)
        return resp

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": ".".join(str(p) for p in e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        return problem(
            422,
            "Invalid request",
            f"{len(errors)} invalid field(s)",
            "https://agentcanvas.dev/errors/invalid",
            errors=errors,
        )

    def _out_of_range() -> JSONResponse:
        return problem(
            422,
            "Invalid input",
            "a value contains something the database cannot store (a NUL character, a number out of range)",
            "https://agentcanvas.dev/errors/invalid",
        )

    @app.exception_handler(DataError)
    @app.exception_handler(psycopg.DataError)  # LangGraph's Postgres store talks psycopg directly (the memory routes)
    async def _data(_: Request, exc: Exception) -> JSONResponse:
        # the database refused a value as such: a NUL character in a name or id (Postgres text cannot hold one), a
        # number out of range, text longer than a column. The client's input is at fault; the SQL stays in the log.
        return _out_of_range()

    @app.exception_handler(IntegrityError)
    async def _integrity(request: Request, exc: IntegrityError) -> JSONResponse:
        # a uniqueness or reference the database enforces, met by a request that raced another (two saves of one
        # name, a row deleted meanwhile) where the code did not expect it: a conflict to retry, not a 500. The
        # constraint stays in the log, where a real bug shows up too.
        log.warning("db.integrity_conflict", path=request.url.path, error=str(exc.orig)[:300])
        return problem(
            409,
            "Conflict",
            "this conflicts with a change saved at the same moment, or with something that already exists; "
            "reload and try again",
            "https://agentcanvas.dev/errors/conflict",
        )

    @app.exception_handler(NoConnection)
    @app.exception_handler(PoolTimeout)
    async def _no_connection(_: Request, exc: Exception) -> JSONResponse:
        answer = no_connection(exc)
        assert answer is not None
        return answer

    @app.exception_handler(StatementError)
    async def _statement(request: Request, exc: StatementError) -> JSONResponse:
        # a column type refused a value (run content whose organisation's key cannot be had: db/sealed.py), which
        # SQLAlchemy wraps: the domain error's own answer (503). Anything else wrapped is a bug: the 500 below.
        if isinstance(exc.orig, DomainError):
            return await _domain(request, exc.orig)
        if isinstance(exc.orig, OverflowError):  # a day before year 1 or after 9999 in UTC
            return _out_of_range()
        raise exc

    @app.exception_handler(OverflowError)
    async def _overflow(_: Request, exc: OverflowError) -> JSONResponse:
        # SQLite's way of saying DataError ("Python int too large to convert to SQLite INTEGER"): the same cause and
        # answer. Any other overflow is a bug and goes on to the 500 below. (Registered for this class, not left to the
        # `Exception` handler, which runs outside the middleware that would let the answer replace the failure.)
        # A date sent at the very edge of the calendar has no UTC time ("date value out of range").
        if "SQLite" not in str(exc) and "date value" not in str(exc):
            raise exc
        return _out_of_range()

    @app.exception_handler(ValueError)
    async def _value(request: Request, exc: ValueError) -> JSONResponse:
        # an address nobody can read ("http://[x", a port over 65535): urllib refuses it with a bare ValueError
        # wherever it is first taken apart. Any other ValueError is a bug: the 500 below.
        if isinstance(exc, UnicodeEncodeError) and "surrogates" in exc.reason:
            return await _domain(request, InvalidInput(HALF_CHARACTER))
        frames = walk_tb(exc.__traceback__)
        if isinstance(exc, UnicodeError) or not any(f.f_code.co_filename == urllib.parse.__file__ for f, _ in frames):
            raise exc
        log.info("request.unreadable_address", path=request.url.path, error=str(exc)[:200])
        return problem(
            422,
            "Invalid input",
            f"an address cannot be read: {str(exc)[:200]}",
            "https://agentcanvas.dev/errors/invalid",
        )

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        # the request middleware answers a route's crash itself (counted, logged with its id); this one is left for
        # a failure in a middleware outside it, and Starlette logs the traceback after answering
        return unexpected_error(get_contextvars().get("request_id"))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "request failed"
        extra = {} if isinstance(exc.detail, str) else {"errors": exc.detail}
        return problem(exc.status_code, _TITLES.get(exc.status_code, "Error"), detail, **extra)


# the error body every status sends (ADR 0009); `type` identifies the kind of error, `errors` lists the invalid fields
# of a 422, and some errors add fields of their own (`request_id` of a 500, `retry_after` of a 429)
PROBLEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "title": "Problem",
    "description": "An RFC 9457 problem document, sent as application/problem+json with every error status.",
    "required": ["type", "title", "status", "detail"],
    "properties": {
        "type": {"type": "string", "description": "identifies the kind of error, e.g. .../errors/not-found"},
        "title": {"type": "string", "description": "a short summary of the kind of error"},
        "status": {"type": "integer", "description": "the HTTP status"},
        "detail": {"type": "string", "description": "what went wrong with this request, in plain words"},
        "errors": {
            "type": "array",
            "description": "with a 422: the invalid fields (`loc`, `msg`) or the workflow's errors (`code`, `message`)",
            "items": {
                "type": "object",
                "properties": {
                    "loc": {"type": "string", "description": "an invalid field, as a dotted path: body.nodes.0.name"},
                    "msg": {"type": "string"},
                    "code": {"type": "string", "description": "a workflow error's rule, e.g. E001"},
                    "message": {"type": "string"},
                },
                "additionalProperties": True,
            },
        },
        "request_id": {"type": ["string", "null"], "description": "a 500's request id, to quote when reporting it"},
        "retry_after": {"type": "integer", "description": "a 429's seconds to wait (also the Retry-After header)"},
    },
    "additionalProperties": True,
}
_PROBLEM = {"application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}}


def problem_responses(doc: dict[str, Any]) -> dict[str, Any]:
    """Make the OpenAPI document say what errors really look like: FastAPI declares its own 422 body
    (`HTTPValidationError`, application/json), which the handler above never sends. Every operation gets the 422 as a
    problem document where FastAPI listed one, and a `default` response with the same schema: every error status a
    route does not declare itself (401, 403, 404, 409, 429, 5xx...)."""
    schemas = doc.setdefault("components", {}).setdefault("schemas", {})
    for name in ("HTTPValidationError", "ValidationError"):
        schemas.pop(name, None)
    schemas["Problem"] = PROBLEM_SCHEMA
    for item in doc.get("paths", {}).values():
        for op in item.values():
            if not isinstance(op, dict) or "responses" not in op:
                continue
            responses = op["responses"]
            if "422" in responses:
                responses["422"] = {"description": "Invalid request", "content": _PROBLEM}
            responses["default"] = {"description": "An error (a problem document)", "content": _PROBLEM}
    return doc


_TITLES = {
    400: "Bad request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not found",
    405: "Method not allowed",
    409: "Conflict",
    422: "Invalid input",
    500: "Internal error",
}
