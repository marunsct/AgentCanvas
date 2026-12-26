"""Guard providers (AIQ-02a): the built-in checks and outside services behind one interface (`base.py`), and what
a guard does with a provider's verdict (`decide`).

A guard asks a provider about a piece of text and then, as it is set:

- `flag`: the text goes on unchanged and the problem is noted;
- `redact`: the text goes on with what was found hidden (a provider that cannot hide text, such as Azure, blocks);
- `block`: the text does not go on.

A provider that cannot answer lets the text through only when the guard says so (`fail_open`); otherwise it blocks
(fail closed). Used by the External safety check block (`guard.external`, adapters/langchain/nodes.py) and by the
organisation's guards (services/org_guards.py). Shipped with exported apps: imports nothing from the server.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Literal

from agentcanvas.guards.base import (
    BUILTIN,
    DEFAULT_TIMEOUT_S,
    EXTERNAL,
    MAX_TEXT,
    PROVIDER_NAMES,
    PROVIDERS,
    STAGE_NAMES,
    STAGES,
    GuardConnection,
    GuardProvider,
    GuardUnavailable,
    GuardVerdict,
    check_all,
)

__all__ = [
    "ACTIONS",
    "BUILTIN",
    "EXTERNAL",
    "OUTCOMES",
    "PROVIDERS",
    "PROVIDER_NAMES",
    "STAGES",
    "STAGE_NAMES",
    "Decision",
    "GuardConnection",
    "GuardProvider",
    "GuardUnavailable",
    "GuardVerdict",
    "check_connection",
    "connection_from_env",
    "decide",
    "provider",
]

Action = Literal["flag", "redact", "block"]
ACTIONS: tuple[str, ...] = ("block", "redact", "flag")
Outcome = Literal["pass", "flagged", "redacted", "blocked", "error"]
OUTCOMES: tuple[str, ...] = ("pass", "flagged", "redacted", "blocked", "error")
MAX_TIMEOUT_S = 30.0


@dataclass
class Decision:
    """What a guard decided about one text. `text`: what goes on (the redacted text when it redacted); `blocked`:
    the text must not go on; `error`: why the provider could not answer (outcome "error")."""

    outcome: Outcome
    text: str
    blocked: bool
    verdict: GuardVerdict | None = None
    error: str | None = None
    latency_ms: int = 0

    @property
    def categories(self) -> list[str]:
        return list(self.verdict.categories) if self.verdict else []

    @property
    def reasons(self) -> list[str]:
        if self.error:
            return [self.error]
        return list(self.verdict.reasons) if self.verdict else []


def provider(
    kind: str,
    settings: dict[str, Any] | None = None,
    connection: GuardConnection | None = None,
    *,
    public_only: bool = False,
    transport: Any = None,
) -> GuardProvider:
    """The provider `kind`: a built-in one with its `settings`, or an outside one through its `connection`.
    Raises `GuardUnavailable` when it cannot be made (an outside provider without a connection, a bad address)."""
    s = settings or {}
    if kind == "pii":
        from agentcanvas.guards.builtin import PiiProvider

        return PiiProvider(s.get("types"), str(s.get("strategy") or "redact"))
    if kind == "injection":
        from agentcanvas.guards.builtin import InjectionProvider

        return InjectionProvider(float(s.get("threshold", 0.5)))
    if kind == "moderation":
        from agentcanvas.guards.builtin import ModerationProvider

        return ModerationProvider(s.get("categories"), float(s.get("threshold", 0.5)))
    if kind not in EXTERNAL:
        raise GuardUnavailable(f"there is no guard provider '{kind}'")
    if connection is None:
        raise GuardUnavailable(f"a {PROVIDER_NAMES[kind]} guard needs a guard connection")
    if connection.provider != kind:
        raise GuardUnavailable(f"the guard connection '{connection.name}' is not a {PROVIDER_NAMES[kind]} connection")
    if kind == "presidio":
        from agentcanvas.guards.presidio import PresidioProvider

        return PresidioProvider(connection, public_only=public_only, transport=transport)
    if kind == "bedrock":
        from agentcanvas.guards.bedrock import BedrockProvider

        return BedrockProvider(connection, public_only=public_only, transport=transport)
    if kind == "azure":
        from agentcanvas.guards.azure import AzureProvider

        return AzureProvider(connection, public_only=public_only, transport=transport)
    from agentcanvas.guards.webhook import WebhookProvider

    return WebhookProvider(connection, public_only=public_only, transport=transport)


async def decide(
    make: GuardProvider | Exception,
    text: str,
    stage: str,
    *,
    action: str = "block",
    fail_open: bool = False,
    timeout_s: float | None = None,
) -> Decision:
    """Ask the provider about `text` and apply `action` to its verdict (see the module's docstring). `make`: the
    provider, or the error making it raised (a guard whose connection is gone fails like one that cannot answer)."""
    started = time.perf_counter()

    def ms() -> int:
        return round((time.perf_counter() - started) * 1000)

    if isinstance(make, Exception):
        return Decision("error", text, not fail_open, error=str(make)[:300], latency_ms=0)
    limit = min(float(timeout_s or DEFAULT_TIMEOUT_S) * 2, MAX_TIMEOUT_S)  # a backstop above the HTTP timeout
    if len(text) > min(MAX_TEXT, int(getattr(make, "max_chars", MAX_TEXT))):  # several calls (`check_all`)
        limit = MAX_TIMEOUT_S
    try:
        async with asyncio.timeout(limit):
            verdict = await check_all(make, text, stage)
    except GuardUnavailable as exc:
        return Decision("error", text, not fail_open, error=str(exc)[:300], latency_ms=ms())
    except TimeoutError:
        return Decision("error", text, not fail_open, error=f"no answer within {limit:g} s", latency_ms=ms())
    except (TypeError, ValueError, AttributeError, KeyError) as exc:  # an answer of another shape than its API's
        said = f"its answer cannot be read ({type(exc).__name__})"
        return Decision("error", text, not fail_open, error=said, latency_ms=ms())
    if not verdict.flagged:
        return Decision("pass", text, False, verdict, latency_ms=ms())
    if action == "flag":
        return Decision("flagged", text, False, verdict, latency_ms=ms())
    if action == "redact" and verdict.redacted is not None:
        return Decision("redacted", verdict.redacted, False, verdict, latency_ms=ms())
    return Decision("blocked", text, True, verdict, latency_ms=ms())


# --------------------------------------------------------------------------------------------- connections ---
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,99}$")
FIELDS: dict[str, dict[str, tuple[str, ...]]] = {
    "presidio": {
        "config": (
            "endpoint",
            "language",
            "entities",
            "score_threshold",
            "strategy",
            "allow_private_network",
            "timeout_s",
        ),
        "secret": ("token",),
    },
    "bedrock": {
        "config": ("region", "guardrail_id", "guardrail_version", "timeout_s"),
        "secret": ("access_key_id", "secret_access_key", "session_token", "api_key"),
    },
    "azure": {"config": ("endpoint", "check", "categories", "severity", "timeout_s"), "secret": ("key",)},
    "webhook": {"config": ("url", "allow_private_network", "timeout_s"), "secret": ("token",)},
}


class ConnectionInvalid(ValueError):
    """What is wrong with a guard connection's settings (safe to show)."""


def check_connection(kind: str, config: dict[str, Any], *, public_only: bool = False) -> dict[str, Any]:
    """A guard connection's settings as kept, or `ConnectionInvalid` saying what is wrong."""
    from agentcanvas.guards import azure, bedrock

    if kind not in FIELDS:
        raise ConnectionInvalid(f"unknown guard provider '{kind}'; one of: {', '.join(FIELDS)}")
    unknown = set(config) - set(FIELDS[kind]["config"])
    if unknown:
        raise ConnectionInvalid(f"a {kind} connection has no setting {', '.join(sorted(unknown))}")
    out = {k: v for k, v in config.items() if v not in (None, "", [])}
    if "timeout_s" in out:
        t = out["timeout_s"]
        if not isinstance(t, int | float) or isinstance(t, bool) or not 0.5 <= t <= MAX_TIMEOUT_S:
            raise ConnectionInvalid(f"the time limit is 0.5 to {MAX_TIMEOUT_S:g} seconds")
    if "allow_private_network" in out:
        if not isinstance(out["allow_private_network"], bool):
            raise ConnectionInvalid("allow_private_network is true or false")
        if out["allow_private_network"] and public_only:
            raise ConnectionInvalid("this server reaches public addresses only")
    probe = GuardConnection("check", kind, out)
    try:
        if kind == "presidio":
            from agentcanvas.guards.http import endpoint

            endpoint(probe, out.get("endpoint"), public_only=public_only)
            if not isinstance(out.get("entities", []), list) or not all(
                isinstance(e, str) and re.match(r"^[A-Z][A-Z0-9_]{1,40}$", e) for e in out.get("entities", [])
            ):
                raise ConnectionInvalid("entities are Presidio's names, e.g. PERSON, LOCATION, PHONE_NUMBER")
            st = out.get("score_threshold", 0.5)
            if not isinstance(st, int | float) or isinstance(st, bool) or not 0 <= st <= 1:
                raise ConnectionInvalid("the score threshold is from 0 to 1")
            if out.get("strategy", "redact") not in ("redact", "mask", "hash"):
                raise ConnectionInvalid("how to hide it is redact, mask or hash")
            if not re.match(r"^[a-z]{2}$", str(out.get("language", "en"))):
                raise ConnectionInvalid("the language is a two-letter code, e.g. en")
        elif kind == "bedrock":
            bedrock.BedrockProvider(probe)
            if not re.match(r"^[A-Za-z0-9:/._-]{1,200}$", str(out.get("guardrail_id"))):
                raise ConnectionInvalid("the guardrail id is the one the AWS console shows (or its ARN)")
            if not re.match(r"^(?:DRAFT|\d{1,8})$", str(out.get("guardrail_version", "DRAFT"))):
                raise ConnectionInvalid("the guardrail version is DRAFT or a number")
        elif kind == "azure":
            if out.get("check", "harm") not in ("harm", "prompt_shield"):
                raise ConnectionInvalid("the check is harm or prompt_shield")
            cats = out.get("categories", [])
            if not isinstance(cats, list) or any(c not in azure.CATEGORIES for c in cats):
                raise ConnectionInvalid(f"categories are some of: {', '.join(azure.CATEGORIES)}")
            sev = out.get("severity", 2)
            if not isinstance(sev, int) or isinstance(sev, bool) or not 0 <= sev <= 7:
                raise ConnectionInvalid("the severity is a number from 0 to 7")
            azure.AzureProvider(probe, public_only=public_only)
            if not str(out["endpoint"]).startswith("https://"):
                raise ConnectionInvalid("the Azure endpoint is an https address")
        else:
            from agentcanvas.guards.http import endpoint

            endpoint(probe, out.get("url"), public_only=public_only)
    except GuardUnavailable as exc:
        raise ConnectionInvalid(str(exc).replace("'check'", "this connection")) from None
    return out


def missing_secret(kind: str, secret: dict[str, Any]) -> str | None:
    """What a connection still needs before it can be used, or None."""
    if kind == "azure" and not secret.get("key"):
        return "its key"
    if (
        kind == "bedrock"
        and not secret.get("api_key")
        and not (secret.get("access_key_id") and secret.get("secret_access_key"))
    ):
        return "an AWS access key and secret, or a Bedrock API key"
    return None


def connection_from_env(name: str, environ: dict[str, str] | None = None) -> GuardConnection | None:
    """An exported app's guard connection: `AGENTCANVAS_GUARD_<NAME>` (JSON {"provider", "config", "secret"}),
    the name upper-cased with anything but letters and digits as `_`."""
    env = environ if environ is not None else os.environ
    raw = env.get("AGENTCANVAS_GUARD_" + re.sub(r"[^A-Za-z0-9]", "_", name).upper())
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("provider") not in EXTERNAL:
        return None
    return GuardConnection(name, str(data["provider"]), dict(data.get("config") or {}), dict(data.get("secret") or {}))
