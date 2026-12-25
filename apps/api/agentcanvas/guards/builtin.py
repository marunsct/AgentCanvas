"""The built-in providers: the checks of the safety blocks (guardrails.py), with no outside service.

- `pii`: personal data (`types`, default the six a Hide personal data block looks for; `strategy` redact, mask or
  hash). Can hide what it finds.
- `injection`: prompt injection by fixed signals (`threshold`, 0.5).
- `moderation`: harmful content by fixed phrases (`categories`, `threshold` 0.5).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from agentcanvas import guardrails as g
from agentcanvas.guards.base import GuardVerdict, clip


def _types(value: Any) -> list[str]:
    if not isinstance(value, list) or not value:
        return list(g.PII_TYPES)
    return [t for t in value if t in g.ALL_PII_TYPES] or list(g.PII_TYPES)


class PiiProvider:
    kind, can_redact = "pii", True

    def __init__(self, types: Sequence[str] | None = None, strategy: str = "redact"):
        self.types = _types(list(types) if types else None)
        self.strategy = strategy if strategy in ("redact", "mask", "hash") else "redact"

    async def check(self, text: str, stage: str) -> GuardVerdict:
        text = clip(text)
        matches = await g.find_pii(text, self.types)
        v = g.pii_verdict(matches)
        kinds = sorted({m.kind for m in matches})
        return GuardVerdict(
            v.flagged, v.reasons, v.score, v.details, categories=kinds, redacted=g.redact(text, matches, self.strategy)
        )


class InjectionProvider:
    kind, can_redact = "injection", False

    def __init__(self, threshold: float = 0.5):
        self.threshold = float(threshold)

    async def check(self, text: str, stage: str) -> GuardVerdict:
        v = g.injection_verdict(clip(text), self.threshold)
        cats = ["prompt_injection"] if v.flagged else []
        return GuardVerdict(v.flagged, v.reasons, v.score, v.details, categories=cats)


class ModerationProvider:
    kind, can_redact = "moderation", False

    def __init__(self, categories: Sequence[str] | None = None, threshold: float = 0.5):
        cats = [c for c in (categories or ()) if c in g.MODERATION_CATEGORIES]
        self.categories = cats or list(g.MODERATION_CATEGORIES)
        self.threshold = float(threshold)

    async def check(self, text: str, stage: str) -> GuardVerdict:
        v = g.moderation_verdict(g.keyword_scores(clip(text)), self.categories, self.threshold)
        return GuardVerdict(v.flagged, v.reasons, v.score, v.details, categories=v.details["flagged_categories"])
