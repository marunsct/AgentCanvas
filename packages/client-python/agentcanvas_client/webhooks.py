"""What AgentCanvas sends to your address: event webhooks, run callbacks and release notices (hand-written).

Each is a signed `POST`: `X-AgentCanvas-Signature` is `sha256=` and the hex HMAC-SHA256, with the secret, of the
`X-AgentCanvas-Timestamp` value, a `.` and the body exactly as it was sent.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from collections.abc import Iterable, Mapping
from typing import Any

TOLERANCE = 300.0  # seconds: how old a delivery may be, and how far ahead the sender's clock

_STAMP = re.compile(r"[0-9]{1,12}")  # Unix seconds, in ASCII digits


class WebhookError(ValueError):
    """AgentCanvas did not sign this delivery with your secret, or not lately: answer 401 and do nothing with it."""


def verify_webhook(
    secret: str | Iterable[str],
    body: bytes | str,
    headers: Mapping[str, Any],
    *,
    tolerance: float = TOLERANCE,
    now: float | None = None,
) -> dict[str, Any]:
    """The delivery's JSON, once its signature and its time are checked; `WebhookError` when either is wrong.

        event = verify_webhook(os.environ["AGENTCANVAS_WEBHOOK_SECRET"], request.body, request.headers)

    `secret`: the webhook's signing secret or the deployment's callback secret, or several while you change it.
    `body`: the request's body as it arrived; JSON that was read and written again has another signature.
    `headers`: the request's, in any case. `tolerance`: seconds a delivery may be old. A delivery can still come twice
    within that time (every retry has the same `id`, a callback the same `X-AgentCanvas-Delivery`): keep the ones you
    have seen.
    """
    secrets = [secret] if isinstance(secret, str) else list(secret)
    if not secrets or not all(secrets):
        raise TypeError("verify_webhook needs the secret: an empty one would accept what anyone signs")
    raw = body.encode() if isinstance(body, str) else bytes(memoryview(body))  # a TypeError for parsed JSON
    stamp, signature = _header(headers, "x-agentcanvas-timestamp"), _header(headers, "x-agentcanvas-signature")
    if not _STAMP.fullmatch(stamp) or not signature:
        raise WebhookError("the request has no AgentCanvas signature")
    signed = stamp.encode() + b"." + raw
    given = signature.encode(errors="replace")
    # every secret is tried, each compared in constant time
    good = [
        hmac.compare_digest(b"sha256=" + hmac.new(s.encode(), signed, hashlib.sha256).hexdigest().encode(), given)
        for s in secrets
    ]
    if not any(good):
        raise WebhookError("the signature does not match: another secret, or the body was changed on its way")
    if abs((time.time() if now is None else now) - int(stamp)) > tolerance:
        raise WebhookError("the delivery is too old (or this server's clock is wrong)")
    return json.loads(raw)


def _header(headers: Mapping[str, Any], name: str) -> str:
    """One header's value; none when it is missing or sent twice."""
    found = [v for k, v in headers.items() if str(k).lower() == name]
    return found[0] if len(found) == 1 and isinstance(found[0], str) else ""
