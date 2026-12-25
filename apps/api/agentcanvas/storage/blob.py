"""Where large bytes are kept (OPS-5a): files people attach to runs and organisation export archives, and later
workspaces and backups. `AGENTCANVAS_BLOB_STORE` chooses:

- `db` (default, as before): the bytes stay in the database, in `stored_file.data` and `org_export_part.data`;
- `fs`: files under `AGENTCANVAS_BLOB_FS_DIR` (a volume every replica mounts, or one server);
- `s3`: an S3-compatible bucket (AWS S3, MinIO, Ceph, Google Cloud Storage with HMAC keys, Cloudflare R2), reached
  with plain HTTPS and Signature Version 4 (`sigv4.py`), no SDK. Credentials, first found wins:
  `AGENTCANVAS_BLOB_S3_ACCESS_KEY_ID` and `..._SECRET_ACCESS_KEY`; the standard `AWS_ACCESS_KEY_ID`,
  `AWS_SECRET_ACCESS_KEY` (and `AWS_SESSION_TOKEN`); or a Kubernetes service account's web identity
  (`AWS_ROLE_ARN` and `AWS_WEB_IDENTITY_TOKEN_FILE`, as EKS IRSA sets them), exchanged at AWS STS for temporary
  keys that are fetched again before they expire.

A row keeps its blob's key (`blob_key`); its `data` column is then empty. Rows written before a switch keep their
bytes where they were and are still read from there; `python -m agentcanvas.storage.migrate` moves them across.
Keys are made by the server (`files/<project>/<file>`, `exports/<export>/<part>`), never taken from a caller, and
checked anyway (`check_key`). A row deleted with its parent (a project, a deployment, an organisation) leaves its
blob behind; the retention job deletes blobs no row names (`sweep`), after a grace period that covers a blob
written just before its row is committed.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import os
import re
import tempfile
import time
import xml.etree.ElementTree as ET
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import httpx

from agentcanvas.log import get_logger
from agentcanvas.storage import sigv4

log = get_logger(__name__)

MAX_KEY = 512
_KEY = re.compile(r"[A-Za-z0-9._\-/]+")
PROBE = ".probe"  # the key the checks write (fs) or look for (s3)
TMP_PREFIX = ".tmp-"
EPOCH = "1970-01-01T00:00:00+00:00"


class BlobError(Exception):
    """The store refused or did not answer; the message names the operation and key, never a credential."""


class BlobMissing(BlobError):
    """No blob has this key."""


@dataclass(frozen=True)
class BlobInfo:
    key: str
    size: int
    modified: datetime


def check_key(key: str) -> str:
    """A key the server made: letters, digits, `._-` and `/` between non-empty segments, none of them `.` or `..`."""
    if not key or len(key) > MAX_KEY or not _KEY.fullmatch(key) or key.startswith("/") or key.endswith("/"):
        raise ValueError(f"not a blob key: {key[:80]!r}")
    if any(part in ("", ".", "..") for part in key.split("/")):
        raise ValueError(f"not a blob key: {key[:80]!r}")
    return key


class BlobStore(Protocol):
    kind: str

    async def put(self, key: str, data: bytes) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None:
        """Delete the blob; nothing happens when there is none."""
        ...

    def list(self, prefix: str) -> AsyncIterator[BlobInfo]: ...

    async def check(self) -> str:
        """Raise unless the store answers (and, for `fs`, takes a file); returns a short "ok"."""
        ...

    def describe(self) -> str:
        """Where the bytes go, for the doctor and Settings > Server (no credential)."""
        ...

    async def aclose(self) -> None: ...


# ------------------------------------------------------------------------------------------------- folder ----
class FsBlobStore:
    """Blobs as files under `root`, written to a temporary name and renamed, so a reader never sees half a file."""

    kind = "fs"

    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        return self.root.joinpath(*check_key(key).split("/"))

    async def put(self, key: str, data: bytes) -> None:
        path = self._path(key)

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=TMP_PREFIX)
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp, path)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise

        try:
            await asyncio.to_thread(write)
        except OSError as exc:
            raise BlobError(f"fs put {key}: {exc.strerror or type(exc).__name__}") from exc

    async def get(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError:
            raise BlobMissing(f"fs: no blob '{key}'") from None
        except OSError as exc:
            raise BlobError(f"fs get {key}: {exc.strerror or type(exc).__name__}") from exc

    async def delete(self, key: str) -> None:
        path = self._path(key)
        try:
            await asyncio.to_thread(path.unlink, True)
        except OSError as exc:
            raise BlobError(f"fs delete {key}: {exc.strerror or type(exc).__name__}") from exc

    async def list(self, prefix: str) -> AsyncIterator[BlobInfo]:
        def walk() -> list[BlobInfo]:
            if not self.root.is_dir():
                return []
            found = []
            for path in self.root.rglob("*"):
                if path.name.startswith((TMP_PREFIX, PROBE)) or not path.is_file() or path.is_symlink():
                    continue
                key = path.relative_to(self.root).as_posix()
                if key.startswith(prefix):
                    st = path.stat()
                    found.append(BlobInfo(key, st.st_size, datetime.fromtimestamp(st.st_mtime, UTC)))
            return sorted(found, key=lambda b: b.key)

        for info in await asyncio.to_thread(walk):
            yield info

    async def check(self) -> str:
        def touch() -> None:
            self.root.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.root, prefix=PROBE):
                pass

        await asyncio.to_thread(touch)
        return "ok"

    def describe(self) -> str:
        return f"files under {self.root}"

    async def aclose(self) -> None:
        return None


# ---------------------------------------------------------------------------------------------- S3 bucket ----
CredentialSource = Callable[[httpx.AsyncClient], Awaitable[sigv4.Credentials]]


class CredentialChain:
    """Static keys (the settings', else the AWS_* environment's), or a web identity exchanged at STS and kept until
    five minutes before it expires."""

    REFRESH_BEFORE = timedelta(minutes=5)

    def __init__(
        self,
        region: str,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        environ: Mapping[str, str] | None = None,
    ):
        env = os.environ if environ is None else environ
        self.region = region
        self.static: sigv4.Credentials | None = None
        if access_key_id and secret_access_key:
            self.static = sigv4.Credentials(access_key_id, secret_access_key)
        elif env.get("AWS_ACCESS_KEY_ID") and env.get("AWS_SECRET_ACCESS_KEY"):
            self.static = sigv4.Credentials(
                env["AWS_ACCESS_KEY_ID"], env["AWS_SECRET_ACCESS_KEY"], env.get("AWS_SESSION_TOKEN") or None
            )
        self.role_arn = env.get("AWS_ROLE_ARN") or None
        self.token_file = env.get("AWS_WEB_IDENTITY_TOKEN_FILE") or None
        self.sts_endpoint = (env.get("AWS_ENDPOINT_URL_STS") or f"https://sts.{region}.amazonaws.com").rstrip("/")
        self._temporary: sigv4.Credentials | None = None
        self._lock = asyncio.Lock()

    @property
    def source(self) -> str:
        if self.static is not None:
            return "access key"
        if self.role_arn and self.token_file:
            return "web identity"
        return "none"

    async def __call__(self, client: httpx.AsyncClient) -> sigv4.Credentials:
        if self.static is not None:
            return self.static
        if not (self.role_arn and self.token_file):
            raise BlobError(
                "s3: no credentials (AGENTCANVAS_BLOB_S3_ACCESS_KEY_ID and _SECRET_ACCESS_KEY, AWS_ACCESS_KEY_ID and "
                "AWS_SECRET_ACCESS_KEY, or AWS_ROLE_ARN with AWS_WEB_IDENTITY_TOKEN_FILE)"
            )
        async with self._lock:
            now = datetime.now(UTC)
            kept = self._temporary
            if kept is None or (kept.expires_at is not None and kept.expires_at - self.REFRESH_BEFORE <= now):
                kept = self._temporary = await self._assume(client)
            return kept

    async def _assume(self, client: httpx.AsyncClient) -> sigv4.Credentials:
        try:
            token = (await asyncio.to_thread(Path(self.token_file or "").read_text)).strip()
        except OSError as exc:
            raise BlobError(f"s3: cannot read AWS_WEB_IDENTITY_TOKEN_FILE: {exc.strerror}") from exc
        form = {"Action": "AssumeRoleWithWebIdentity", "Version": "2011-06-15", "RoleArn": self.role_arn or "",
                "RoleSessionName": "agentcanvas", "WebIdentityToken": token, "DurationSeconds": "3600"}  # fmt: skip
        try:
            r = await client.post(f"{self.sts_endpoint}/", data=form, headers={"Accept": "application/xml"})
        except httpx.HTTPError as exc:
            raise BlobError(f"s3: STS did not answer: {type(exc).__name__}") from exc
        if r.status_code != 200:
            raise BlobError(f"s3: STS refused the web identity: HTTP {r.status_code} {_error_code(r.content)}")
        found = {k: _find(r.content, k) for k in ("AccessKeyId", "SecretAccessKey", "SessionToken", "Expiration")}
        if not (found["AccessKeyId"] and found["SecretAccessKey"] and found["SessionToken"]):
            raise BlobError("s3: STS answered without credentials")
        expires = None
        if found["Expiration"]:
            expires = datetime.fromisoformat(found["Expiration"].replace("Z", "+00:00"))
        log.info("blob.web_identity", role=self.role_arn, expires_at=expires.isoformat() if expires else None)
        return sigv4.Credentials(found["AccessKeyId"], found["SecretAccessKey"], found["SessionToken"], expires)


def _strip(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xml(body: bytes) -> ET.Element | None:
    """An S3 answer's XML, or None. The bucket may be an organisation's own (an S3 knowledge source), so its answers
    are untrusted: one with a document type (where entities are declared, and so XML bombs) is refused, as S3 never
    sends one; ElementTree never fetches external entities."""
    if b"<!DOCTYPE" in body or b"<!ENTITY" in body:
        return None
    try:
        return ET.fromstring(body)  # no DTD (refused above): no entity to expand or fetch
    except ET.ParseError:
        return None


def _find(body: bytes, name: str) -> str | None:
    root = _xml(body)
    if root is None:
        return None
    return next((el.text for el in root.iter() if _strip(el.tag) == name), None)


def _error_code(body: bytes) -> str:
    return (_find(body, "Code") or "")[:80]


class S3BlobStore:
    """An S3-compatible bucket. Path-style addresses (`<endpoint>/<bucket>/<key>`) by default, which MinIO, Ceph and
    GCS take and AWS still serves; `virtual_hosted` uses `<bucket>.<endpoint host>` instead."""

    kind = "s3"

    def __init__(
        self,
        endpoint: str,
        bucket: str,
        region: str = "us-east-1",
        prefix: str = "",
        credentials: CredentialSource | None = None,
        *,
        virtual_hosted: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_s: float = 30.0,
    ):
        url = httpx.URL(endpoint.rstrip("/"))
        if url.scheme not in ("http", "https") or not url.host:
            raise ValueError(f"AGENTCANVAS_BLOB_S3_ENDPOINT must be an http(s) address, not {endpoint!r}")
        if not bucket or "/" in bucket:
            raise ValueError("AGENTCANVAS_BLOB_S3_BUCKET must be a bucket name")
        self.endpoint, self.bucket, self.region = url, bucket, region
        self.prefix = (prefix.strip("/") + "/") if prefix.strip("/") else ""
        if self.prefix:
            check_key(self.prefix.rstrip("/"))
        self.credentials = credentials or CredentialChain(region)
        self.virtual_hosted = virtual_hosted
        self._client = httpx.AsyncClient(transport=transport, timeout=timeout_s, follow_redirects=False)

    def _target(self, key: str | None) -> tuple[str, str, str]:
        """(base URL, Host header, encoded path) for a key, or for the bucket itself when `key` is None."""
        host = self.endpoint.netloc.decode()
        base_path = self.endpoint.path.rstrip("/")
        name = "" if key is None else sigv4.uri_encode(self.prefix + key, keep_slash=True)
        if self.virtual_hosted:
            host = f"{self.bucket}.{host}"
            path = f"{base_path}/{name}"
        else:
            path = f"{base_path}/{self.bucket}" + (f"/{name}" if key is not None else "")
        return f"{self.endpoint.scheme}://{host}", host, path or "/"

    async def _send(
        self,
        method: str,
        key: str | None,
        *,
        query: Mapping[str, str] | None = None,
        body: bytes = b"",
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        base, host, path = self._target(key)
        q = dict(query or {})
        creds = await self.credentials(self._client)
        signed = sigv4.sign(method, host, path, q, body, creds, self.region, extra_headers=headers)
        url = base + path + (f"?{sigv4.canonical_query(q)}" if q else "")
        try:
            return await self._client.request(method, url, content=body or None, headers=signed)
        except httpx.HTTPError as exc:
            raise BlobError(f"s3 {method} {key or self.bucket}: {type(exc).__name__}") from exc

    def _fail(self, method: str, key: str | None, r: httpx.Response) -> BlobError:
        return BlobError(f"s3 {method} {key or self.bucket}: HTTP {r.status_code} {_error_code(r.content)}".rstrip())

    async def put(self, key: str, data: bytes, headers: Mapping[str, str] | None = None) -> None:
        """`headers`: more request headers, signed with the rest (S3 Object Lock's, Content-MD5)."""
        r = await self._send("PUT", check_key(key), body=data, headers=headers)
        if r.status_code != 200:
            raise self._fail("PUT", key, r)

    async def put_locked(self, key: str, data: bytes, mode: str, until: datetime) -> None:
        """Write an object S3 Object Lock keeps unchanged and undeleted until `until` (`mode`: COMPLIANCE or
        GOVERNANCE). The bucket must have Object Lock on; S3 wants the body's MD5 with a lock."""
        md5 = base64.b64encode(hashlib.md5(data, usedforsecurity=False).digest()).decode()
        retain = until.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        lock = {"x-amz-object-lock-mode": mode.upper(), "x-amz-object-lock-retain-until-date": retain}
        await self.put(key, data, {"content-md5": md5, **lock})

    async def object_lock(self) -> str | None:
        """The bucket's Object Lock: "Enabled", or None when it has none (or the store does not say)."""
        r = await self._send("GET", None, query={"object-lock": ""})
        if r.status_code in (404, 400, 501):  # ObjectLockConfigurationNotFoundError, or a store without the feature
            return None
        if r.status_code != 200:
            raise self._fail("GET object-lock", None, r)
        return _find(r.content, "ObjectLockEnabled")

    async def get(self, key: str) -> bytes:
        r = await self._send("GET", check_key(key))
        if r.status_code == 404:
            raise BlobMissing(f"s3: no blob '{key}'")
        if r.status_code != 200:
            raise self._fail("GET", key, r)
        return r.content

    async def delete(self, key: str) -> None:
        r = await self._send("DELETE", check_key(key))
        if r.status_code not in (200, 204, 404):
            raise self._fail("DELETE", key, r)

    async def list(self, prefix: str) -> AsyncIterator[BlobInfo]:
        token: str | None = None
        while True:
            q = {"list-type": "2", "prefix": self.prefix + prefix}
            if token:
                q["continuation-token"] = token
            r = await self._send("GET", None, query=q)
            if r.status_code != 200:
                raise self._fail("LIST", prefix or None, r)
            root = _xml(r.content)
            if root is None:
                raise BlobError(f"s3 LIST {prefix}: not an XML answer")
            for item in (el for el in root if _strip(el.tag) == "Contents"):
                fields = {_strip(c.tag): c.text or "" for c in item}
                key = fields.get("Key", "")
                if not key.startswith(self.prefix):
                    continue
                key = key[len(self.prefix) :]
                if key.startswith(PROBE):
                    continue
                modified = datetime.fromisoformat(fields.get("LastModified", "").replace("Z", "+00:00") or EPOCH)
                yield BlobInfo(key, int(fields.get("Size") or 0), modified)
            truncated = next((el.text for el in root if _strip(el.tag) == "IsTruncated"), "false")
            token = next((el.text for el in root if _strip(el.tag) == "NextContinuationToken"), None)
            if truncated != "true" or not token:
                return

    async def check(self) -> str:
        r = await self._send("GET", None, query={"list-type": "2", "max-keys": "1", "prefix": self.prefix + PROBE})
        if r.status_code != 200:
            raise self._fail("LIST", None, r)
        return "ok"

    def describe(self) -> str:
        where = f"{self.endpoint}/{self.bucket}" + (f"/{self.prefix}" if self.prefix else "")
        source = getattr(self.credentials, "source", "")
        return f"S3 bucket {where} ({self.region}" + (f", {source})" if source else ")")

    async def aclose(self) -> None:
        await self._client.aclose()


# ------------------------------------------------------------------------------------------------ process ----
_store: BlobStore | None = None


def install(store: BlobStore | None) -> None:
    """Set at start-up from the settings (the API, the command line tools); None keeps bytes in the database."""
    global _store  # noqa: PLW0603 - one store per process, chosen by the server's settings
    _store = store


def current() -> BlobStore | None:
    """The store new bytes go to, or None: in the database (`AGENTCANVAS_BLOB_STORE=db`)."""
    return _store


def from_settings(
    settings: Any, environ: Mapping[str, str] | None = None, transport: httpx.AsyncBaseTransport | None = None
) -> BlobStore | None:
    """The store the settings name (None for `db`); ValueError for an incomplete configuration."""
    kind = settings.blob_store
    if kind == "db":
        return None
    if kind == "fs":
        return FsBlobStore(settings.blob_fs_dir)
    if not settings.blob_s3_endpoint or not settings.blob_s3_bucket:
        raise ValueError("AGENTCANVAS_BLOB_STORE=s3 needs AGENTCANVAS_BLOB_S3_ENDPOINT and AGENTCANVAS_BLOB_S3_BUCKET")
    creds = CredentialChain(
        settings.blob_s3_region, settings.blob_s3_access_key_id, settings.blob_s3_secret_access_key, environ
    )
    return S3BlobStore(
        settings.blob_s3_endpoint, settings.blob_s3_bucket, settings.blob_s3_region, settings.blob_s3_prefix, creds,
        virtual_hosted=settings.blob_s3_virtual_hosted, transport=transport,
    )  # fmt: skip


async def read(store: BlobStore | None, key: str | None, data: bytes | None, what: str) -> bytes:
    """A row's bytes: from the store when it names a key, else its own `data`."""
    if key:
        if store is None:
            raise BlobError(f"{what} is kept in a blob store ('{key}'), but AGENTCANVAS_BLOB_STORE is db")
        return await store.get(key)
    if data is None:
        raise BlobMissing(f"{what} has no bytes")
    return bytes(data)


async def delete_quietly(store: BlobStore | None, keys: list[str]) -> None:
    """Delete blobs whose rows are gone; a failure is logged and left to `sweep`."""
    if store is None:
        return
    for key in keys:
        try:
            await store.delete(key)
        except Exception:
            log.warning("blob.delete_failed", key=key, exc_info=True)


Named = Callable[[list[str]], Awaitable[set[str]]]  # keys -> those a row still names


async def sweep(store: BlobStore, prefix: str, named: Named, *, grace: timedelta, batch: int = 200) -> int:
    """Delete blobs under `prefix` that no row names and that are older than `grace` (a blob is written just before
    its row commits). Returns how many were deleted."""
    cutoff = datetime.now(UTC) - grace
    deleted, page = 0, []

    async def flush() -> int:
        keep = await named([b.key for b in page])
        gone = [b.key for b in page if b.key not in keep]
        for key in gone:
            await store.delete(key)
        return len(gone)

    started = time.monotonic()
    async for info in store.list(prefix):
        if info.modified >= cutoff:
            continue
        page.append(info)
        if len(page) >= batch:
            deleted += await flush()
            page = []
    if page:
        deleted += await flush()
    if deleted:
        log.info("blob.swept", prefix=prefix, deleted=deleted, ms=round((time.monotonic() - started) * 1000))
    return deleted
