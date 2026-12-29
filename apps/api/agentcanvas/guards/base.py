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

import asyncio
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from agentcanvas.guardrails import Verdict

Stage = Literal["input", "output", "tool_result", "retrieval"]
STAGES: tuple[str, ...] = ("input", "output", "tool_result", "retrieval")
STAGE_NAMES = {
    "input": "what people send in",
    "output": "what the AI sends out (answers, messages, e-mails, web requests)",
    "tool_result": "what tools, app connectors and outside steps bring in",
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
MAX_TEXT = 100_000  # characters one call of a provider reads: longer text is checked piece by piece (`check_all`)
MAX_CHECKED = 1_000_000  # characters of one text a guard checks at all: a longer one cannot be checked (fail closed)
SEAM = 500  # characters each side of the cut between two pieces, checked again together: nothing hides in a cut
AT_ONCE = 8  # pieces of one text asked about at the same time


class GuardUnavailable(Exception):
    """The provider could not be asked or its answer read. The message is safe to show and keep: no secret, no
    checked text."""

    ends_run = True  # also when it comes up inside a tool an agent called (`nodes.ends_run`)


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
    """`max_chars` (optional; default `MAX_TEXT`): the most characters its service takes in one call."""

    kind: str
    can_redact: bool

    async def check(self, text: str, stage: str) -> GuardVerdict: ...


async def check_all(provider: GuardProvider, text: str, stage: str) -> GuardVerdict:
    """`provider`'s verdict on the whole of `text`. A text longer than one call takes is checked in pieces, and then
    again around each cut, so what a cut would hide is found too. Longer than `MAX_CHECKED`: `GuardUnavailable`, the
    guard could not check it (before, everything past the first `MAX_TEXT` characters went on unchecked)."""
    size = min(MAX_TEXT, int(getattr(provider, "max_chars", MAX_TEXT)))
    if len(text) <= size:
        return await provider.check(text, stage)
    if len(text) > MAX_CHECKED:
        raise GuardUnavailable(f"the text is too long to be checked (more than {MAX_CHECKED:,} characters)")
    slots = asyncio.Semaphore(AT_ONCE)

    async def one(piece: str) -> GuardVerdict:
        async with slots:
            await asyncio.sleep(0)  # the built-in checks are pure computing: other requests get their turn
            return await provider.check(piece, stage) if piece.strip() else GuardVerdict(False)

    parts = [text[i : i + size] for i in range(0, len(text), size)]
    verdicts = list(await asyncio.gather(*(one(p) for p in parts)))
    hidden = True  # every problem found could be hidden
    for i, v in enumerate(verdicts):
        if v.flagged and v.redacted is None:
            hidden = False
        elif v.flagged:
            parts[i] = str(v.redacted)
    for i in range(1, len(parts)):
        left, right = parts[i - 1][-SEAM:], parts[i][:SEAM]
        v = await one(left + right)
        if not v.flagged:
            continue
        verdicts.append(v)
        if v.redacted is None:
            hidden = False
        else:  # the cut's text as it goes on, in the piece before it
            parts[i - 1] = parts[i - 1][: len(parts[i - 1]) - len(left)] + v.redacted
            parts[i] = parts[i][len(right) :]
    found = [v for v in verdicts if v.flagged]
    if not found:
        return GuardVerdict(False)
    scores = [v.score for v in found if v.score is not None]
    return GuardVerdict(
        True,
        list(dict.fromkeys(r for v in found for r in v.reasons))[:10],
        max(scores) if scores else None,
        dict(found[0].details),
        categories=sorted({c for v in found for c in v.categories}),
        redacted="".join(parts) if hidden else None,
    )


def clip(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT]
