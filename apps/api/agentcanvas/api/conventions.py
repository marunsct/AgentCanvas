"""The API's shared conventions, in the answers and in the OpenAPI document (DEV-3, docs/user-guide/api.md).

- **Rate limits.** The answer to a request counted against a rate limit (`services/ratelimit.py`) carries
  `RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset`, a 429's too (with `Retry-After`).
- **Deprecation.** A route marked with `deprecate(...)` answers `Deprecation` (RFC 9745) and, once its end is
  set, `Sunset` (RFC 8594); the OpenAPI document marks it `deprecated` and says since when and what replaces it.
- **The document.** `conventions_openapi` declares those headers where they are sent: the page headers of a
  bare-array list (`api/paging.py`), `Idempotency-Replayed` where an `Idempotency-Key` is taken
  (`api/idempotency.py`), the rate-limit headers where a 429 is declared, and the deprecation headers.

`tests/test_api_conventions.py` walks the document and fails on a list, a run-starting route or a counted route
that breaks them.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from email.utils import format_datetime
from typing import Any

from agentcanvas.api.idempotency import CREATED, PARAMETER
from agentcanvas.api.paging import PAGE_HEADERS
from agentcanvas.services.ratelimit import SEEN, tightest

_PROBLEM = {"application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}}
RATE_HEADERS: dict[str, Any] = {
    "RateLimit-Limit": {"description": "requests allowed in the window", "schema": {"type": "integer"}},
    "RateLimit-Remaining": {"description": "requests left in the window", "schema": {"type": "integer"}},
    "RateLimit-Reset": {"description": "seconds until the window ends", "schema": {"type": "integer"}},
}
# `responses=` of a router whose every route is counted against a rate limit (api/v1/__init__.py)
RATE_LIMITED: dict[int | str, dict[str, Any]] = {
    429: {
        "description": "Too many requests: wait `Retry-After` seconds (a problem document)",
        "headers": {**RATE_HEADERS, "Retry-After": {"description": "seconds to wait", "schema": {"type": "integer"}}},
        "content": _PROBLEM,
    }
}
REPLAYED_HEADER: dict[str, Any] = {
    "Idempotency-Replayed": {
        "description": "`true` when this is the kept answer to an earlier request with the same `Idempotency-Key`",
        "schema": {"type": "string", "enum": ["true"]},
    }
}
DEPRECATION_HEADERS: dict[str, Any] = {
    "Deprecation": {
        "description": "since when this is deprecated (RFC 9745: `@<unix time>`)",
        "schema": {"type": "string"},
    },
    "Sunset": {"description": "when it stops working (RFC 8594), once that is decided", "schema": {"type": "string"}},
}


def deprecate(since: date, *, use: str, sunset: date | None = None) -> dict[str, Any]:
    """The route arguments that deprecate it: `@router.get(..., **deprecate(date(2027, 1, 1), use="GET /v1/…"))`.
    It keeps working until `sunset` (at least the release after the one that deprecates it, docs/user-guide/api.md)."""
    extra: dict[str, Any] = {"x-deprecated-since": since.isoformat(), "x-replaced-by": use}
    if sunset is not None:
        extra["x-sunset"] = sunset.isoformat()
    return {"deprecated": True, "openapi_extra": extra}


def _deprecation_headers(route: Any) -> list[tuple[bytes, bytes]]:
    extra = getattr(route, "openapi_extra", None) or {}
    if not getattr(route, "deprecated", False) or "x-deprecated-since" not in extra:
        return []
    since = datetime.combine(date.fromisoformat(extra["x-deprecated-since"]), time(), UTC)
    out = [(b"deprecation", f"@{int(since.timestamp())}".encode())]
    if sunset := extra.get("x-sunset"):
        end = datetime.combine(date.fromisoformat(sunset), time(), UTC)
        out.append((b"sunset", format_datetime(end, usegmt=True).encode()))
    return out


class ConventionHeaders:
    """Adds the rate-limit headers of a counted request and the deprecation headers of a deprecated route."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        seen: list[Any] = []
        token = SEEN.set(seen)

        async def with_headers(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                added = _deprecation_headers(scope.get("route"))
                if (quota := tightest(seen)) is not None:
                    added += [(k.lower().encode(), v.encode()) for k, v in quota.headers().items()]
                if added:
                    names = {k for k, _ in added}
                    kept = [(k, v) for k, v in message.get("headers", []) if k.lower() not in names]
                    message = {**message, "headers": kept + added}
            await send(message)

        try:
            await self.app(scope, receive, with_headers)
        finally:
            SEEN.reset(token)


def conventions_openapi(doc: dict[str, Any]) -> dict[str, Any]:
    """Declare in the OpenAPI document the headers the conventions above send."""
    for item in doc.get("paths", {}).values():
        for method, op in item.items():
            if not isinstance(op, dict) or "responses" not in op:
                continue
            responses = op["responses"]
            ok = [r for code, r in responses.items() if code.startswith("2") and isinstance(r, dict)]
            params = op.get("parameters", [])
            query = {p["name"] for p in params if p.get("in") == "query"}
            header = {p["name"].lower() for p in params if p.get("in") == "header"}
            if method == "post" and "x-org-id" in header and "idempotency-key" not in header:
                if {str(c) for c in CREATED} & set(responses):  # what `idempotency.for_created` reads
                    op["parameters"] = [*params, dict(PARAMETER)]
                    header.add("idempotency-key")
            added: dict[str, Any] = {}
            if method == "get" and "cursor" in query and _array(responses.get("200")):
                added |= PAGE_HEADERS
            if "idempotency-key" in header:
                added |= REPLAYED_HEADER
            if "429" in responses:
                added |= RATE_HEADERS
            if op.get("deprecated") and "x-deprecated-since" in op:
                added |= DEPRECATION_HEADERS
            for r in ok if added else []:
                r.setdefault("headers", {}).update(added)
    return doc


def _array(response: dict[str, Any] | None) -> bool:
    schema = ((response or {}).get("content", {}).get("application/json", {}) or {}).get("schema", {})
    return schema.get("type") == "array"
