"""Your own checking service: it is sent `{"text", "stage"}` and answers
`{"flagged": true|false, "categories": [...], "reasons": [...], "text": "..."}`, where `text`, when given, is the
text with what it found hidden (so a guard set to redact can use it).

Connection: `config.url`; `secret.token`, sent as a bearer token (optional).
"""

from __future__ import annotations

from typing import Any

from agentcanvas.guards.base import GuardConnection, GuardUnavailable, GuardVerdict, clip
from agentcanvas.guards.http import endpoint, post_json


class WebhookProvider:
    kind, can_redact = "webhook", True

    def __init__(self, conn: GuardConnection, *, public_only: bool = False, transport: Any = None):
        self.conn, self.public_only, self.transport = conn, public_only, transport
        self.url = endpoint(conn, conn.config.get("url"), public_only=public_only)

    async def check(self, text: str, stage: str) -> GuardVerdict:
        token = self.conn.secret.get("token")
        headers = {"Authorization": f"Bearer {token}"} if token else None
        got = await post_json(self.conn, self.url, {"text": clip(text), "stage": stage}, headers=headers,
                              public_only=self.public_only, transport=self.transport)  # fmt: skip
        if not isinstance(got, dict) or not isinstance(got.get("flagged"), bool):
            raise GuardUnavailable(f"{self.conn.name}: the answer has no flagged true or false")
        cats = [str(c)[:60] for c in got.get("categories") or [] if isinstance(c, str)][:20]
        reasons = [str(r)[:200] for r in got.get("reasons") or [] if isinstance(r, str)][:10]
        redacted = got.get("text") if isinstance(got.get("text"), str) else None
        score = got.get("score") if isinstance(got.get("score"), int | float) else None
        return GuardVerdict(got["flagged"], reasons, score, {}, categories=cats, redacted=redacted)
