"""What a person is told when a model call fails (the Copilot, its code help and Ask about runs, the playground).

A provider's error text is not for the person: it can hold its internals (request ids, organisation ids, stack
frames), a fragment of the key it was sent, or the address of a private model server. The person gets a plain
message for the kind of failure (the key was refused, a rate limit, the server cannot be reached…) with a reference;
the server log gets the whole error under the same reference, so an administrator can find it.

AgentCanvas's own refusals before any call (a model with no key set, no base URL) are already written for the person
and pass through, without any address they name.
"""

from __future__ import annotations

import re
import secrets
from typing import Any

from agentcanvas.log import get_logger

URL = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s'\"<>)]+", re.I)
KINDS: list[tuple[str, re.Pattern[str], tuple[int, ...], str]] = [
    # (kind, what the error's class name or text says, HTTP statuses, the person's message)
    (
        "auth",
        re.compile(r"authenticat|permissiondenied|unauthori[sz]ed|forbidden|api.?key|x-api-key|credential", re.I),
        (401, 403),
        "the model provider refused the credentials: check the model's API key (Settings > Secrets)",
    ),
    (
        "rate_limit",
        re.compile(r"rate.?limit|too many requests|quota|resource.?exhausted|insufficient.?balance", re.I),
        (429,),
        "the model provider is limiting requests (a rate limit or a spending quota): wait a little and try again",
    ),
    (
        "context",
        re.compile(
            r"context.{0,24}(length|window|size|limit)|maximum context|prompt is too long|too many tokens"
            r"|input is too long|exceeds? the (available )?context|n_ctx|reduce the length",
            re.I,
        ),
        (413,),
        "the request did not fit the model's context window: start a new chat, or choose a model with a larger one",
    ),
    (
        "timeout",
        re.compile(r"timeout|timed out", re.I),
        (408, 504),
        "the model did not answer in time: try again, or choose another model",
    ),
    (
        "unreachable",
        re.compile(
            r"connecterror|connectionerror|apiconnection|connection (refused|error|reset|aborted)|could not connect"
            r"|name or service not known|nodename nor servname|failed to establish|no route to host|getaddrinfo",
            re.I,
        ),
        (),
        "the model's server could not be reached: check that it is running and that its address is right",
    ),
    (
        "not_found",
        re.compile(r"notfound|not found|does not exist|unknown model|no such model", re.I),
        (404,),
        "the model provider does not know this model: check the model's name",
    ),
    (
        "provider",
        re.compile(r"internalserver|serviceunavailable|overloaded|bad gateway|server error", re.I),
        (500, 502, 503, 529),
        "the model provider had a problem on its side: try again in a little while",
    ),
    (
        "refused",
        re.compile(r"badrequest|invalid.?request|unprocessable", re.I),
        (400, 422),
        "the model provider refused the request: try again, or choose another model",
    ),
]
UNKNOWN = "something went wrong while calling the model: try again, or choose another model"


def _chain(exc: BaseException) -> list[BaseException]:
    """The error and those it was raised from (a LangChain or SDK wrapper keeps the provider's as its cause)."""
    out: list[BaseException] = []
    cur: BaseException | None = exc
    while cur is not None and cur not in out and len(out) < 6:
        out.append(cur)
        cur = cur.__cause__ or cur.__context__
    return out


def _status(exc: BaseException) -> int | None:
    for holder in (exc, getattr(exc, "response", None)):
        for name in ("status_code", "status", "code"):
            value = getattr(holder, name, None)
            if isinstance(value, int) and 100 <= value < 600:
                return value
    return None


def _ours(exc: BaseException) -> bool:
    """A refusal AgentCanvas raised itself before calling a provider (a missing key or base URL): written for the
    person already. Only a ValueError whose innermost frame is AgentCanvas code counts."""
    if not isinstance(exc, ValueError) or exc.__cause__ is not None:
        return False
    tb = exc.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    return tb is not None and str(tb.tb_frame.f_globals.get("__name__", "")).startswith("agentcanvas.")


def kind_of(exc: BaseException) -> tuple[str, str]:
    """(kind, the person's message) for a failed model call."""
    if _ours(exc):
        return "agentcanvas", URL.sub("its address", str(exc))[:300]
    chain = _chain(exc)
    statuses = [s for s in (_status(e) for e in chain) if s is not None]
    for kind, _words, codes, message in KINDS:
        if any(s in codes for s in statuses):
            return kind, message
    for e in chain:
        if isinstance(e, TimeoutError):
            return "timeout", KINDS[3][3]
        if isinstance(e, ConnectionError):
            return "unreachable", KINDS[4][3]
    text = " ".join(f"{type(e).__name__} {e}" for e in chain)
    for kind, words, _codes, message in KINDS:
        if words.search(text):
            return kind, message
    return "unknown", UNKNOWN


def safe_failure(exc: BaseException, *, where: str, prefix: str = "the model call failed", **context: Any) -> str:
    """The message the person sees for `exc` ("<prefix>: <plain words> (reference …)"); the whole error goes to the
    server log under that reference. `where` names the feature (copilot, code_help, runs_ask, playground)."""
    kind, plain = kind_of(exc)
    reference = secrets.token_hex(4)
    get_logger(__name__).warning(  # a logger of the moment: never one bound before logging was configured
        "model.call_failed", where=where, kind=kind, reference=reference,
        error=f"{type(exc).__name__}: {exc}"[:4000], exc_info=exc, **context,
    )  # fmt: skip
    return f"{prefix}: {plain} (reference {reference})"
