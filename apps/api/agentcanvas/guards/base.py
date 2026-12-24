"""What every guard provider is (AIQ-02a): `check(text, stage) -> GuardVerdict`.

A provider looks at one piece of text at one stage of a run and says whether it found a problem (`flagged`), what
kinds (`categories`, never the text itself) and, when it can, the text with what it found hidden (`redacted`).
Built-in providers decide here, in Python (personal data, prompt injection, harmful phrases); the others ask an
outside service (Presidio, Amazon Bedrock Guardrails, Azure AI Content Safety, a webhook of your own) over HTTP.

A provider that cannot answer (a timeout, an HTTP error, an answer it cannot read) raises `GuardUnavailable`; the
caller decides whether that lets the text through (`fail_open`) or stops it.

This package is shipped with exported apps: it imports nothing from the server.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from agentcanvas.guardrails import Verdict

Stage = Literal["input", "output", "tool_result", "retrieval"]
STAGES: tuple[str, ...] = ("input", "output", "tool_result", "retrieval")
STAGE_NAMES = {
    "input": "what people send in",
    "output": "what the AI sends out (answers, messages, e-mails, web requests)",
    "tool_result": "what tools and app connectors give an agent",
    "retrieval": "what knowledge searches find",
}
BUILTIN = ("pii", "injection", "moderation")
EXTERNAL = ("presidio", "bedrock", "azure", "webhook")
PROVIDERS: tuple[str, ...] = BUILTIN + EXTERNAL
PROVIDER_NAMES = {
    "pii": "Personal data (built in)",
    "injection": "Prompt injection (built in)",
    "moderation": "Harmful content (built in)",
    "presidio": "Microsoft Presidio",
    "bedrock": "Amazon Bedrock Guardrails",
    "azure": "Azure AI Content Safety",
    "webhook": "Your own checking service (webhook)",
}
DEFAULT_TIMEOUT_S = 5.0
MAX_TEXT = 100_000  # characters sent to a provider: longer text is checked in its first part only


class GuardUnavailable(Exception):
    """The provider could not be asked or its answer read. The message is safe to show and keep: no secret, no
    checked text."""


@dataclass
class GuardVerdict(Verdict):
    """A provider's verdict: `categories` names what kinds of problem it found; `redacted` is the text with what it
    found hidden, when the provider can hide it (None: it cannot, only flag)."""

    categories: list[str] = field(default_factory=list)
    redacted: str | None = None

    def report(self) -> dict[str, Any]:
        out = super().report()
        if self.categories:
            out["categories"] = list(self.categories)
        return out


@dataclass
class GuardConnection:
    """Where an outside provider is and how to sign in: `config` may be shown, `secret` never is."""

    name: str
    provider: str
    config: dict[str, Any] = field(default_factory=dict)
    secret: dict[str, Any] = field(default_factory=dict, repr=False)
    id: str | None = None


class GuardProvider(Protocol):
    kind: str
    can_redact: bool

    async def check(self, text: str, stage: str) -> GuardVerdict: ...


def clip(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT]
