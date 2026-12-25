"""Azure AI Content Safety: harmful content (`check: harm`, text:analyze: hate, self-harm, sexual, violence, each
from severity 0 to 7) or prompt attacks (`check: prompt_shield`, text:shieldPrompt: a person's message is checked as
the user's prompt, tool results and knowledge as documents). It never rewrites text: a guard set to redact blocks
instead.

Connection: `config.endpoint` (https://<resource>.cognitiveservices.azure.com), `config.check`, `config.categories`
(Hate, SelfHarm, Sexual, Violence; empty: all), `config.severity` (flag from this severity on, default 2);
`secret.key`, the resource's key.
"""

from __future__ import annotations

from typing import Any

from agentcanvas.guards.base import GuardConnection, GuardUnavailable, GuardVerdict, clip
from agentcanvas.guards.http import endpoint, post_json

API_VERSION = "2024-09-01"
CATEGORIES = ("Hate", "SelfHarm", "Sexual", "Violence")
CHUNK = 10_000  # the most characters text:analyze takes in one call
NAMES = {"Hate": "hate", "SelfHarm": "self_harm", "Sexual": "sexual", "Violence": "violence"}


class AzureProvider:
    kind, can_redact = "azure", False
    max_chars = CHUNK  # the most either of its checks takes in one call

    def __init__(self, conn: GuardConnection, *, public_only: bool = False, transport: Any = None):
        self.conn, self.public_only, self.transport = conn, public_only, transport
        self.base = endpoint(conn, conn.config.get("endpoint"), public_only=public_only)
        self.mode = "prompt_shield" if conn.config.get("check") == "prompt_shield" else "harm"
        cats = [c for c in conn.config.get("categories") or [] if c in CATEGORIES]
        self.categories = cats or list(CATEGORIES)
        self.severity = int(conn.config.get("severity", 2))

    def _headers(self) -> dict[str, str]:
        key = self.conn.secret.get("key")
        if not key:
            raise GuardUnavailable(f"the guard connection '{self.conn.name}' has no key")
        return {"Ocp-Apim-Subscription-Key": str(key)}

    async def check(self, text: str, stage: str) -> GuardVerdict:
        text = clip(text)
        if not text.strip():
            return GuardVerdict(False)
        if self.mode == "prompt_shield":
            return await self._shield(text, stage)
        worst: dict[str, int] = {}
        for i in range(0, len(text), CHUNK):
            body = {"text": text[i : i + CHUNK], "categories": self.categories, "outputType": "FourSeverityLevels"}
            got = await post_json(
                self.conn, f"{self.base}/contentsafety/text:analyze?api-version={API_VERSION}", body,
                headers=self._headers(), public_only=self.public_only, transport=self.transport,
            )  # fmt: skip
            rows = got.get("categoriesAnalysis") if isinstance(got, dict) else None
            if not isinstance(rows, list):
                raise GuardUnavailable(f"{self.conn.name}: Azure's answer cannot be read")
            for r in rows:
                if isinstance(r, dict) and r.get("category") in CATEGORIES:
                    worst[r["category"]] = max(worst.get(r["category"], 0), int(r.get("severity") or 0))
            if isinstance(got.get("blocklistsMatch"), list) and got["blocklistsMatch"]:
                worst["Blocklist"] = 7
        hits = sorted(c for c, s in worst.items() if s >= self.severity)
        cats = [NAMES.get(c, c.lower()) for c in hits]
        reasons = [f"{NAMES.get(c, c.lower()).replace('_', '-')} (severity {worst[c]})" for c in hits]
        return GuardVerdict(bool(hits), reasons, None, {"severity": {NAMES.get(c, c): s for c, s in worst.items()}},
                            categories=cats)  # fmt: skip

    async def _shield(self, text: str, stage: str) -> GuardVerdict:
        as_document = stage in ("tool_result", "retrieval")
        body = {"userPrompt": "" if as_document else text, "documents": [text] if as_document else []}
        got = await post_json(
            self.conn, f"{self.base}/contentsafety/text:shieldPrompt?api-version={API_VERSION}", body,
            headers=self._headers(), public_only=self.public_only, transport=self.transport,
        )  # fmt: skip
        if not isinstance(got, dict):
            raise GuardUnavailable(f"{self.conn.name}: Azure's answer cannot be read")
        user = (got.get("userPromptAnalysis") or {}).get("attackDetected") is True
        docs = any(isinstance(d, dict) and d.get("attackDetected") is True for d in got.get("documentsAnalysis") or [])
        if not (user or docs):
            return GuardVerdict(False)
        return GuardVerdict(True, ["Azure Prompt Shields found a prompt attack"], None, {},
                            categories=["prompt_injection"])  # fmt: skip
