"""Microsoft Presidio (the analyzer's REST API): finds personal data, names and addresses included, with its own
language models; the text is hidden here, from the spans it returns.

Connection: `config.endpoint` (the analyzer, e.g. http://presidio-analyzer:3000 inside the cluster, with
`allow_private_network`), optional `language` (en), `entities` (Presidio's names, e.g. PERSON, LOCATION; empty: all
it knows), `score_threshold` (0.5); `secret.token`, sent as a bearer token when the analyzer sits behind a gateway.
"""

from __future__ import annotations

from typing import Any

from agentcanvas import guardrails as g
from agentcanvas.guards.base import GuardConnection, GuardUnavailable, GuardVerdict, clip
from agentcanvas.guards.http import endpoint, post_json


class PresidioProvider:
    kind, can_redact = "presidio", True

    def __init__(self, conn: GuardConnection, *, public_only: bool = False, transport: Any = None):
        self.conn, self.public_only, self.transport = conn, public_only, transport
        self.url = endpoint(conn, conn.config.get("endpoint"), public_only=public_only) + "/analyze"
        self.strategy = str(conn.config.get("strategy") or "redact")

    async def check(self, text: str, stage: str) -> GuardVerdict:
        text = clip(text)
        if not text.strip():
            return GuardVerdict(False)
        c = self.conn.config
        body: dict[str, Any] = {"text": text, "language": str(c.get("language") or "en")}
        if c.get("entities"):
            body["entities"] = [str(e) for e in c["entities"]]
        body["score_threshold"] = float(c.get("score_threshold", 0.5))
        token = self.conn.secret.get("token")
        headers = {"Authorization": f"Bearer {token}"} if token else None
        found = await post_json(self.conn, self.url, body, headers=headers, public_only=self.public_only,
                                transport=self.transport)  # fmt: skip
        if not isinstance(found, list):
            raise GuardUnavailable(f"{self.conn.name}: Presidio's answer is not a list of findings")
        spans: list[g.PiiMatch] = []
        for f in found:
            try:
                start, end, kind = int(f["start"]), int(f["end"]), str(f["entity_type"]).lower()
            except (KeyError, TypeError, ValueError):
                raise GuardUnavailable(f"{self.conn.name}: a finding in Presidio's answer cannot be read") from None
            if 0 <= start < end <= len(text):
                spans.append(g.PiiMatch(kind, start, end))
        matches: list[g.PiiMatch] = []
        for m in sorted(spans, key=lambda m: (m.start, -m.end)):  # its findings overlap: an address, and its city
            if not matches or m.start >= matches[-1].end:
                matches.append(m)
            elif m.end > matches[-1].end:  # what only the second one covers is hidden with the first
                matches[-1] = g.PiiMatch(matches[-1].kind, matches[-1].start, m.end)
        v = g.pii_verdict(matches)
        return GuardVerdict(
            v.flagged, v.reasons, None, v.details, categories=sorted({m.kind for m in matches}),
            redacted=g.redact(text, matches, self.strategy),
        )  # fmt: skip
