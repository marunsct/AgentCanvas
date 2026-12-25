"""Amazon Bedrock Guardrails (the ApplyGuardrail API): a guardrail made in the AWS console checks the text, with its
content filters, denied topics, word lists and sensitive-information filters. When it only masked (anonymised)
personal data, its masked text is the redacted text; when it blocked, the text is flagged.

Connection: `config.region` (us-east-1), `config.guardrail_id` and `config.guardrail_version` (DRAFT or a number);
`secret.access_key_id` and `secret.secret_access_key` (and `session_token`), signed with AWS Signature Version 4
here (no AWS SDK needed), or `secret.api_key`, a Bedrock API key sent as a bearer token.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlsplit

from agentcanvas.guards.base import GuardConnection, GuardUnavailable, GuardVerdict, clip
from agentcanvas.guards.http import post_json

REGION = re.compile(r"^[a-z]{2}(?:-[a-z]+)+-\d$")
SERVICE = "bedrock"


def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def sigv4_headers(
    method: str,
    url: str,
    body: bytes,
    *,
    region: str,
    service: str,
    access_key: str,
    secret_key: str,
    session_token: str | None = None,
    headers: dict[str, str] | None = None,
    now: datetime | None = None,
) -> dict[str, str]:
    """The headers that sign one request with AWS Signature Version 4 (`headers` given are signed too)."""
    parts = urlsplit(url)
    when = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    day = when[:8]
    out = {k: v for k, v in (headers or {}).items()}
    out["host"] = parts.netloc
    out["x-amz-date"] = when
    if session_token:
        out["x-amz-security-token"] = session_token
    names = sorted(k.lower() for k in out)
    canonical_headers = "".join(f"{n}:{' '.join(str(_get(out, n)).split())}\n" for n in names)
    signed = ";".join(names)
    path = quote(parts.path or "/", safe="/~")  # the path as sent is encoded once; signing encodes it again
    query = "&".join(
        sorted(
            f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}"
            for k, _, v in (p.partition("=") for p in parts.query.split("&") if p)
        )
    )
    payload = hashlib.sha256(body).hexdigest()
    canonical = "\n".join([method.upper(), path, query, canonical_headers, signed, payload])
    scope = f"{day}/{region}/{service}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", when, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    key = _hmac(_hmac(_hmac(_hmac(f"AWS4{secret_key}".encode(), day), region), service), "aws4_request")
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    out["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed}, Signature={signature}"
    )
    return {k: v for k, v in out.items() if k != "host"}  # the HTTP client sends Host itself


def _get(headers: dict[str, str], lower: str) -> str:
    return next(v for k, v in headers.items() if k.lower() == lower)


def _categories(assessments: Any) -> tuple[list[str], bool]:
    """What kinds the guardrail acted on, and whether it blocked anything (rather than only masking)."""
    cats: list[str] = []
    blocked = False

    def walk(value: Any) -> None:
        nonlocal blocked
        if isinstance(value, dict):
            action = value.get("action")
            if isinstance(action, str) and action not in ("NONE", ""):
                blocked = blocked or action == "BLOCKED"
                name = value.get("type") or value.get("name")
                if isinstance(name, str) and name:
                    cats.append(name.lower())
            for k, v in value.items():
                if k not in ("match", "text"):  # what it matched is the checked text: never kept
                    walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    walk(assessments)
    return sorted(set(cats)), blocked


class BedrockProvider:
    kind, can_redact = "bedrock", True
    max_chars = 25_000  # 25 text units, a call's default limit

    def __init__(self, conn: GuardConnection, *, public_only: bool = False, transport: Any = None):
        self.conn, self.public_only, self.transport = conn, public_only, transport
        c = conn.config
        region = str(c.get("region") or "us-east-1")
        if not REGION.match(region):
            raise GuardUnavailable(f"the guard connection '{conn.name}' has no valid AWS region")
        gid, version = str(c.get("guardrail_id") or ""), str(c.get("guardrail_version") or "DRAFT")
        if not gid:
            raise GuardUnavailable(f"the guard connection '{conn.name}' names no guardrail")
        self.region = region
        host = f"https://bedrock-runtime.{region}.amazonaws.com"
        self.url = f"{host}/guardrail/{quote(gid, safe='')}/version/{quote(version, safe='')}/apply"

    def _headers(self, body: bytes) -> dict[str, str]:
        s = self.conn.secret
        base = {"Content-Type": "application/json"}
        if s.get("api_key"):
            return {**base, "Authorization": f"Bearer {s['api_key']}"}
        if not (s.get("access_key_id") and s.get("secret_access_key")):
            raise GuardUnavailable(f"the guard connection '{self.conn.name}' has no AWS key")
        return sigv4_headers(
            "POST",
            self.url,
            body,
            region=self.region,
            service=SERVICE,
            access_key=str(s["access_key_id"]),
            secret_key=str(s["secret_access_key"]),
            session_token=s.get("session_token") or None,
            headers=base,
        )

    async def check(self, text: str, stage: str) -> GuardVerdict:
        text = clip(text)
        if not text.strip():
            return GuardVerdict(False)
        source = "OUTPUT" if stage == "output" else "INPUT"
        body = json.dumps({"source": source, "content": [{"text": {"text": text}}]}).encode()
        got = await post_json(
            self.conn,
            self.url,
            None,
            headers=self._headers(body),
            content=body,
            public_only=self.public_only,
            transport=self.transport,
        )
        if not isinstance(got, dict) or "action" not in got:
            raise GuardUnavailable(f"{self.conn.name}: Bedrock's answer cannot be read")
        if got["action"] != "GUARDRAIL_INTERVENED":
            return GuardVerdict(False)
        cats, blocked = _categories(got.get("assessments"))
        outputs = got.get("outputs") or []
        masked = outputs[0].get("text") if outputs and isinstance(outputs[0], dict) else None
        reasons = [
            f"the Bedrock guardrail {'blocked' if blocked else 'masked'} it" + (f" ({', '.join(cats)})" if cats else "")
        ]
        return GuardVerdict(
            True,
            reasons,
            None,
            {"action": "blocked" if blocked else "masked"},
            categories=cats,
            redacted=masked if not blocked and isinstance(masked, str) else None,
        )
