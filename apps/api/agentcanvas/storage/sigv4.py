"""AWS Signature Version 4, the request signing every S3-compatible store accepts (AWS S3, MinIO, Ceph, Google Cloud
Storage's XML API with HMAC keys, Cloudflare R2, ...), and what AWS STS needs. Small on purpose: header signing of
one request at a time, with the payload's SHA-256 signed too (no presigned URLs, no chunked uploads).

https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_sigv-create-signed-request.html
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import quote

ALGORITHM = "AWS4-HMAC-SHA256"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


@dataclass(frozen=True)
class Credentials:
    access_key_id: str
    secret_access_key: str
    session_token: str | None = None
    expires_at: datetime | None = None  # temporary credentials (web identity): fetched again before then

    def __repr__(self) -> str:  # never the secret, in a log line or a traceback
        return f"Credentials(access_key_id={self.access_key_id[:4]}…, temporary={self.session_token is not None})"


def uri_encode(value: str, *, keep_slash: bool) -> str:
    """RFC 3986 encoding as SigV4 wants it: everything but unreserved characters, and `/` too unless it separates a
    path's segments."""
    return quote(value, safe="/~" if keep_slash else "~")


def canonical_query(params: Mapping[str, str]) -> str:
    return "&".join(
        f"{uri_encode(k, keep_slash=False)}={uri_encode(v, keep_slash=False)}" for k, v in sorted(params.items())
    )


def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def signing_key(secret: str, date: str, region: str, service: str) -> bytes:
    k = _hmac(("AWS4" + secret).encode(), date)
    k = _hmac(k, region)
    k = _hmac(k, service)
    return _hmac(k, "aws4_request")


def canonical_request(
    method: str, path: str, query: Mapping[str, str], headers: Mapping[str, str], payload_sha256: str
) -> tuple[str, str]:
    """The canonical request and its signed-header list. `path` is already URI-encoded (as sent); header names are
    lower-cased and values trimmed."""
    lowered = {k.lower(): " ".join(v.strip().split()) for k, v in headers.items()}
    names = sorted(lowered)
    signed = ";".join(names)
    text = "\n".join(
        [method.upper(), path or "/", canonical_query(query), "".join(f"{n}:{lowered[n]}\n" for n in names), signed,
         payload_sha256]
    )  # fmt: skip
    return text, signed


def sign(
    method: str,
    host: str,
    path: str,
    query: Mapping[str, str],
    payload: bytes,
    creds: Credentials,
    region: str,
    service: str = "s3",
    *,
    now: datetime | None = None,
    extra_headers: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """The headers to send with the request (Host, X-Amz-Date, X-Amz-Content-Sha256, the session token, and
    Authorization), `extra_headers` signed with them."""
    when = (now or datetime.now(UTC)).astimezone(UTC)
    amz_date, date = when.strftime("%Y%m%dT%H%M%SZ"), when.strftime("%Y%m%d")
    digest = hashlib.sha256(payload).hexdigest() if payload else EMPTY_SHA256
    headers = {"host": host, "x-amz-date": amz_date, "x-amz-content-sha256": digest, **(extra_headers or {})}
    if creds.session_token:
        headers["x-amz-security-token"] = creds.session_token
    request, signed = canonical_request(method, path, query, headers, digest)
    scope = f"{date}/{region}/{service}/aws4_request"
    to_sign = "\n".join([ALGORITHM, amz_date, scope, hashlib.sha256(request.encode()).hexdigest()])
    signature = hmac.new(signing_key(creds.secret_access_key, date, region, service), to_sign.encode(), hashlib.sha256)
    headers["authorization"] = (
        f"{ALGORITHM} Credential={creds.access_key_id}/{scope}, SignedHeaders={signed}, "
        f"Signature={signature.hexdigest()}"
    )
    return headers
