"""An S3-compatible store and AWS STS in-process, for `httpx.MockTransport`: objects in a dict, ListObjectsV2 with
pages, and every request's Signature Version 4 checked against the secret it knows (computed here on its own, not
with agentcanvas/storage/sigv4.py), so a wrongly signed request is refused as S3 would refuse it. With
`object_lock`, the bucket has S3 Object Lock on: a write may lock its object (it needs Content-MD5, as S3 wants), and
a locked object can be neither replaced nor deleted until its date (S3 keeps a new version instead; here, refused)."""

from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, quote, unquote
from xml.sax.saxutils import escape

import httpx

ACCESS_KEY = "AKIDFAKEFAKEFAKE"
SECRET_KEY = "fake-secret/with+chars"
TEMP_ACCESS_KEY = "ASIATEMPORARY"
TEMP_SECRET_KEY = "temporary-secret"
TEMP_TOKEN = "session-token-123"


def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def _error(status: int, code: str) -> httpx.Response:
    return httpx.Response(status, content=f"<Error><Code>{code}</Code><Message>no</Message></Error>".encode())


class FakeS3:
    def __init__(self, bucket: str = "blobs", page_size: int = 1000, secrets: dict[str, str] | None = None):
        self.bucket, self.page_size = bucket, page_size
        self.secrets = secrets if secrets is not None else {ACCESS_KEY: SECRET_KEY, TEMP_ACCESS_KEY: TEMP_SECRET_KEY}
        self.objects: dict[str, tuple[bytes, datetime]] = {}
        self.requests: list[httpx.Request] = []
        self.sts_calls: list[dict[str, str]] = []
        self.sts_expires_in = timedelta(hours=1)
        self.down = False
        self.object_lock = False
        self.locks: dict[str, tuple[str, datetime]] = {}  # key -> (mode, retain until)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    # ------------------------------------------------------------------------------------------------ STS
    def _sts(self, request: httpx.Request) -> httpx.Response:
        form = dict(parse_qsl(request.content.decode()))
        self.sts_calls.append(form)
        if form.get("Action") != "AssumeRoleWithWebIdentity" or form.get("WebIdentityToken") != "k8s-token":
            return _error(403, "AccessDenied")
        expires = (datetime.now(UTC) + self.sts_expires_in).strftime("%Y-%m-%dT%H:%M:%SZ")
        body = (
            '<AssumeRoleWithWebIdentityResponse xmlns="https://sts.amazonaws.com/doc/2011-06-15/">'
            "<AssumeRoleWithWebIdentityResult><Credentials>"
            f"<AccessKeyId>{TEMP_ACCESS_KEY}</AccessKeyId><SecretAccessKey>{TEMP_SECRET_KEY}</SecretAccessKey>"
            f"<SessionToken>{TEMP_TOKEN}</SessionToken><Expiration>{expires}</Expiration>"
            "</Credentials></AssumeRoleWithWebIdentityResult></AssumeRoleWithWebIdentityResponse>"
        )
        return httpx.Response(200, content=body.encode())

    # ------------------------------------------------------------------------------------------ signature
    def _verify(self, request: httpx.Request) -> str | None:
        """None when the signature is right, else S3's error code."""
        auth = request.headers.get("authorization", "")
        if not auth.startswith("AWS4-HMAC-SHA256 "):
            return "AccessDenied"
        fields = dict(part.strip().split("=", 1) for part in auth[len("AWS4-HMAC-SHA256 ") :].split(","))
        akid, date, region, service, terminal = fields["Credential"].split("/")
        secret = self.secrets.get(akid)
        if secret is None or service != "s3" or terminal != "aws4_request":
            return "InvalidAccessKeyId"
        if akid == TEMP_ACCESS_KEY and request.headers.get("x-amz-security-token") != TEMP_TOKEN:
            return "InvalidToken"
        payload = hashlib.sha256(request.content).hexdigest()
        if request.headers.get("x-amz-content-sha256") != payload:
            return "XAmzContentSHA256Mismatch"
        amz_date = request.headers.get("x-amz-date", "")
        if not amz_date.startswith(date):
            return "AccessDenied"
        signed = fields["SignedHeaders"].split(";")
        if "host" not in signed or "x-amz-date" not in signed:
            return "AccessDenied"
        raw_path, _, raw_query = request.url.raw_path.decode().partition("?")
        pairs = sorted(parse_qsl(raw_query, keep_blank_values=True))
        query = "&".join(f"{quote(k, safe='~')}={quote(v, safe='~')}" for k, v in pairs)
        path = quote(unquote(raw_path), safe="/~")
        headers = "".join(f"{h}:{' '.join(request.headers.get(h, '').strip().split())}\n" for h in signed)
        canonical = "\n".join([request.method, path, query, headers, ";".join(signed), payload])
        scope = f"{date}/{region}/s3/aws4_request"
        to_sign = f"AWS4-HMAC-SHA256\n{amz_date}\n{scope}\n{hashlib.sha256(canonical.encode()).hexdigest()}"
        key = _hmac(_hmac(_hmac(_hmac(("AWS4" + secret).encode(), date), region), "s3"), "aws4_request")
        if not hmac.compare_digest(hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest(), fields["Signature"]):
            return "SignatureDoesNotMatch"
        return None

    # ----------------------------------------------------------------------------------------------- S3
    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host.startswith("sts."):
            return self._sts(request)
        if self.down:
            return _error(503, "SlowDown")
        if problem := self._verify(request):
            return _error(403, problem)
        path = unquote(request.url.raw_path.decode().partition("?")[0])
        host_bucket = request.url.host.split(".")[0] if request.url.host.startswith(self.bucket + ".") else None
        if host_bucket:
            bucket, _, key = self.bucket, None, path.lstrip("/")
        else:
            bucket, _, key = path.lstrip("/").partition("/")
        if bucket != self.bucket:
            return _error(404, "NoSuchBucket")
        if not key:
            if request.method != "GET":
                return _error(405, "MethodNotAllowed")
            if "object-lock" in request.url.params:
                if not self.object_lock:
                    return _error(404, "ObjectLockConfigurationNotFoundError")
                return httpx.Response(200, content=b"<ObjectLockConfiguration><ObjectLockEnabled>Enabled"
                                                   b"</ObjectLockEnabled></ObjectLockConfiguration>")  # fmt: skip
            return self._list(dict(request.url.params))
        if (held := self.locks.get(key)) and held[1] > datetime.now(UTC) and request.method in ("PUT", "DELETE"):
            return _error(403, "AccessDenied")  # S3 would keep the locked version and add another
        if request.method == "PUT":
            if mode := request.headers.get("x-amz-object-lock-mode"):
                if not self.object_lock:
                    return _error(400, "InvalidRequest")
                md5 = base64.b64encode(hashlib.md5(request.content).digest()).decode()
                if request.headers.get("content-md5") != md5:
                    return _error(400, "InvalidDigest" if "content-md5" in request.headers else "InvalidRequest")
                until = request.headers["x-amz-object-lock-retain-until-date"]
                self.locks[key] = (mode, datetime.fromisoformat(until.replace("Z", "+00:00")))
            self.objects[key] = (request.content, datetime.now(UTC))
            return httpx.Response(200, headers={"ETag": '"x"'})
        if request.method == "GET":
            if key not in self.objects:
                return _error(404, "NoSuchKey")
            return httpx.Response(200, content=self.objects[key][0])
        if request.method == "DELETE":
            self.objects.pop(key, None)
            return httpx.Response(204)
        return _error(405, "MethodNotAllowed")

    def _list(self, params: dict[str, str]) -> httpx.Response:
        if params.get("list-type") != "2":
            return _error(400, "InvalidArgument")
        prefix = params.get("prefix", "")
        size = min(int(params.get("max-keys", "1000")), self.page_size)
        keys = sorted(k for k in self.objects if k.startswith(prefix))
        start = int(params.get("continuation-token", "0") or 0)
        page = keys[start : start + size]
        more = start + size < len(keys)
        items = "".join(
            f"<Contents><Key>{escape(k)}</Key><Size>{len(self.objects[k][0])}</Size>"
            f"<LastModified>{self.objects[k][1].strftime('%Y-%m-%dT%H:%M:%S.000Z')}</LastModified></Contents>"
            for k in page
        )
        token = f"<NextContinuationToken>{start + size}</NextContinuationToken>" if more else ""
        body = (
            '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            f"<Name>{self.bucket}</Name><Prefix>{escape(prefix)}</Prefix><KeyCount>{len(page)}</KeyCount>"
            f"<IsTruncated>{'true' if more else 'false'}</IsTruncated>{token}{items}</ListBucketResult>"
        )
        return httpx.Response(200, content=body.encode())

    def age(self, key: str, by: timedelta) -> None:
        """Make an object look older (the sweep's grace period)."""
        data, when = self.objects[key]
        self.objects[key] = (data, when - by)
