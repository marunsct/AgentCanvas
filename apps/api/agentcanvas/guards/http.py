"""How a provider calls its service: one JSON request through the flows' pinned HTTP path (nodes.http_request).

The address is checked the moment the call is made (security/addresses.py): a public one, or, when the connection
allows the company's network (`allow_private_network`, never on the hosted edition), any but a link-local or cloud
metadata one. Plain http is allowed only then (a Presidio container inside the cluster). Redirects are not
followed; at most 1 MB of the answer is read.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlsplit

from agentcanvas.guards.base import DEFAULT_TIMEOUT_S, GuardConnection, GuardUnavailable

MAX_ANSWER = 1_000_000


def endpoint(conn: GuardConnection, value: Any, *, public_only: bool) -> str:
    """The connection's address, checked: https (http only on the company's network), with a host."""
    url = str(value or "").strip().rstrip("/")
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname or parts.port == 0:
            parts = None
    except ValueError:  # "https://[x", a port out of range
        parts = None
    private = bool(conn.config.get("allow_private_network")) and not public_only
    if parts is None:
        raise GuardUnavailable(f"the guard connection '{conn.name}' has no valid address")
    if parts.scheme == "http" and not private:
        raise GuardUnavailable(f"the guard connection '{conn.name}' must use https (or allow the private network)")
    if parts.username or parts.password:
        raise GuardUnavailable(f"the guard connection '{conn.name}' has a user name in its address; use its key")
    return url


async def post_json(
    conn: GuardConnection,
    url: str,
    body: Any,
    *,
    headers: dict[str, str] | None = None,
    content: bytes | None = None,
    public_only: bool = False,
    transport: Any = None,
) -> Any:
    """POST `body` (or the raw `content`) to `url`; the answer's JSON. Raises `GuardUnavailable` for anything but a
    2xx JSON answer, saying what happened without the text checked."""
    from agentcanvas.adapters.langchain.nodes import ToolException, http_request

    host = urlsplit(url).hostname or ""
    timeout = float(conn.config.get("timeout_s") or DEFAULT_TIMEOUT_S)
    private = bool(conn.config.get("allow_private_network")) and not public_only
    try:
        answer = await http_request(
            "POST", url, allowed=[host], who=f"the guard connection '{conn.name}'", headers=headers,
            json_body=None if content is not None else body, content=content, private_ok=private, timeout=timeout,
            max_bytes=MAX_ANSWER, transport=transport,
        )  # fmt: skip
    except ToolException as exc:
        raise GuardUnavailable(str(exc)) from None
    except TimeoutError:
        raise GuardUnavailable(f"{conn.name}: no answer within {timeout:g} s") from None
    except Exception as exc:  # noqa: BLE001 - a network failure, said plainly (httpx timeouts included)
        name = type(exc).__name__
        if "Timeout" in name:
            raise GuardUnavailable(f"{conn.name}: no answer within {timeout:g} s") from None
        raise GuardUnavailable(f"{conn.name}: {name}") from None
    if not 200 <= answer.status_code < 300:
        raise GuardUnavailable(f"{conn.name} answered HTTP {answer.status_code}")
    try:
        return json.loads(answer.text())
    except ValueError:
        raise GuardUnavailable(f"{conn.name} answered something that is not JSON") from None
