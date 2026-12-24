"""What a failed outbound call says back to the caller (SEC-10: no error echo).

A Test button sends a request to an address the caller typed (a model server, an OpenAI-compatible API). If its
answer were shown as the error, the address field would be a way to read what the API server can reach: an internal
service's error page, a metadata endpoint's reply, a stack trace. So the caller is told only the error's class, the
HTTP status when there was one, and a hint from a fixed list. The full error is never sent back nor logged (it may
hold a key); the class and status are logged.
"""

from __future__ import annotations

from typing import Any

from agentcanvas.log import get_logger

log = get_logger(__name__)

HINTS = {
    400: "the server refused the request: check the model name and settings",
    401: "the key was refused: check it",
    403: "the key may not use this model or address",
    404: "not found: check the model name and the address (…/v1 for OpenAI-compatible servers)",
    408: "the server did not answer in time",
    413: "the request was too large",
    422: "the server refused the request: check the model name and settings",
    429: "rate-limited or out of credit: try again later, or check the account",
}


def _status(exc: BaseException) -> int | None:
    for attr in ("status_code", "status", "code", "http_status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int) and 100 <= value <= 599:
            return value
    response: Any = getattr(exc, "response", None)
    value = getattr(response, "status_code", None)
    return value if isinstance(value, int) and 100 <= value <= 599 else None


def _chain(exc: BaseException) -> list[BaseException]:
    """The error and what caused it (SDKs and LangChain wrap the HTTP error), at most four deep."""
    out: list[BaseException] = []
    current: BaseException | None = exc
    while current is not None and len(out) < 4 and current not in out:
        out.append(current)
        current = current.__cause__ or current.__context__
    return out


def describe(exc: BaseException, what: str = "outbound") -> str:
    """`ErrorClass (status): hint` — never the server's answer or the error's own text."""
    import httpx

    from agentcanvas.adapters.langchain.nodes import MissingKey
    from agentcanvas.adapters.langchain.pinned import RefusedAddress
    from agentcanvas.errors import DomainError, UpstreamError

    chain = _chain(exc)
    own = isinstance(exc, RefusedAddress | MissingKey | DomainError) and not isinstance(exc, UpstreamError)
    if own:  # our own words (an address not allowed, a key to add), never a server's answer
        return str(exc)[:300]
    for e in chain[1:]:
        if isinstance(e, RefusedAddress):
            return str(e)[:300]
    status = next((s for e in chain if (s := _status(e)) is not None), None)
    name = type(exc).__name__
    log.info("outbound.failed", what=what, error_class=name, status=status)
    if status is not None:
        hint = HINTS.get(status) or ("the server failed: try again later" if status >= 500 else "the call failed")
        return f"{name} ({status}): {hint}"
    if any(isinstance(e, TimeoutError | httpx.TimeoutException) for e in chain) or "Timeout" in name:
        return f"{name}: the server did not answer in time"
    connect = (httpx.ConnectError, httpx.UnsupportedProtocol, httpx.InvalidURL, ConnectionError)
    if any(isinstance(e, connect) for e in chain) or "Connection" in name:
        return f"{name}: could not connect: is the server running, and is this its address?"
    return f"{name}: the call failed"
