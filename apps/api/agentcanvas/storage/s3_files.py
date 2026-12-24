"""Large files to and from a bucket, in parts (backups: a database dump may be hundreds of gigabytes).

S3 takes at most 5 GiB in one request, and a request that breaks starts again from nothing. So a file larger than
`PART` is sent as a multipart upload, part after part, with one part in memory at a time; a part that fails is sent
again. Every part carries its SHA-256 (signed with the request) and its MD5, which the store checks as it takes the
part, and the finished object's size is compared with the file's. The caller keeps the whole file's sha256
(the backup's manifest) and checks it when the file comes back.

The parts of an upload that was not finished are kept, and charged for, until someone removes them: a failed upload
removes its own, and `abort_stale` those of a process that was killed. A bucket's lifecycle rule for incomplete
uploads does the same (docs/user-guide/disaster-recovery.md).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from agentcanvas.log import get_logger
from agentcanvas.storage import blob
from agentcanvas.storage.blob import BlobError, BlobMissing, S3BlobStore, check_key

log = get_logger(__name__)

PART = 64 * 2**20
MAX_PARTS = 10_000  # S3's limits
MAX_PART = 5 * 2**30
ATTEMPTS = 5
STALE = timedelta(days=1)  # longer than any backup takes (the Helm Job's deadline, pg_dump's own limit)


class _Again(BlobError):
    """The store did not answer, or said to try again (5xx, 429)."""


async def _asked[T](what: Callable[[], Awaitable[T]], wait_s: float) -> T:
    """`what`, asked again up to ATTEMPTS times, waiting longer each time."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return await what()
        except _Again as exc:
            if attempt == ATTEMPTS:
                raise
            log.warning("blob.part_again", attempt=attempt, error=str(exc))
            await asyncio.sleep(wait_s * 2 ** (attempt - 1))
    raise AssertionError("not reached")


async def _send(store: S3BlobStore, method: str, key: str, ok: tuple[int, ...] = (200,), **kw: Any) -> Any:
    try:
        r = await store._send(method, key, **kw)
    except BlobError as exc:
        raise _Again(str(exc)) if isinstance(exc.__cause__, Exception) else exc from exc
    if r.status_code in ok:
        return r
    if r.status_code == 404 and method in ("GET", "HEAD"):
        raise BlobMissing(f"s3: no blob '{key}'")
    problem = store._fail(method, key, r)
    raise _Again(str(problem)) if r.status_code >= 500 or r.status_code == 429 else problem


async def size_of(store: S3BlobStore, key: str) -> int:
    r = await _send(store, "HEAD", check_key(key))
    return int(r.headers.get("content-length", "-1"))


def _read(path: Path, at: int, length: int) -> bytes:
    with path.open("rb") as fh:
        fh.seek(at)
        return fh.read(length)


async def upload(store: S3BlobStore, key: str, path: Path, part: int = PART, wait_s: float = 1.0) -> None:
    """The file as one object; when it fails, no part of it stays."""
    size = path.stat().st_size
    if size <= part:
        await store.put(check_key(key), await asyncio.to_thread(path.read_bytes))
        return
    part = max(part, -(-size // MAX_PARTS))
    if part > MAX_PART:
        raise BlobError(f"s3 PUT {key}: {size} bytes are more than a bucket takes in one object")
    r = await _asked(lambda: _send(store, "POST", check_key(key), query={"uploads": ""}), wait_s)
    upload_id = blob._find(r.content, "UploadId")
    if not upload_id:
        raise BlobError(f"s3 POST {key}: the store began no multipart upload")
    try:
        etags = []
        for number, at in enumerate(range(0, size, part), start=1):
            data = await asyncio.to_thread(_read, path, at, part)
            md5 = base64.b64encode(hashlib.md5(data, usedforsecurity=False).digest()).decode()
            q = {"partNumber": str(number), "uploadId": upload_id}
            r = await _asked(
                lambda q=q, data=data, md5=md5: _send(
                    store, "PUT", key, query=q, body=data, headers={"content-md5": md5}
                ),
                wait_s,
            )
            etags.append(r.headers.get("etag", ""))
        await _complete(store, key, upload_id, etags, size, wait_s)
    except BaseException:
        await asyncio.shield(_abort(store, key, upload_id))
        raise
    log.info("blob.uploaded", key=key, bytes=size, parts=len(etags))


async def _complete(store: S3BlobStore, key: str, upload_id: str, etags: list[str], size: int, wait_s: float) -> None:
    parts = "".join(
        f"<Part><PartNumber>{n}</PartNumber><ETag>{escape(tag)}</ETag></Part>" for n, tag in enumerate(etags, start=1)
    )
    body = f"<CompleteMultipartUpload>{parts}</CompleteMultipartUpload>".encode()

    async def finish() -> None:
        r = await _send(store, "POST", key, query={"uploadId": upload_id}, body=body)
        # S3 answers 200 before it has put the parts together, and may still say in the body that it could not
        if (root := blob._xml(r.content)) is None or blob._strip(root.tag) == "Error":
            raise _Again(f"s3 POST {key}: the parts were not put together: {blob._error_code(r.content)}".rstrip(": "))

    try:
        await _asked(finish, wait_s)
    except BlobError:
        # an answer that was lost: asked again, the store no longer knows the upload it finished
        try:
            if await size_of(store, key) == size:
                return
        except BlobError:
            pass
        raise
    if (there := await size_of(store, key)) != size:
        await store.delete(key)
        raise BlobError(f"s3 PUT {key}: the store has {there} bytes of {size}")


async def _abort(store: S3BlobStore, key: str, upload_id: str) -> bool:
    try:
        await _asked(lambda: _send(store, "DELETE", key, (200, 204, 404), query={"uploadId": upload_id}), 0.2)
        return True
    except Exception as exc:  # noqa: BLE001 - what made the upload fail is the error to show
        log.warning("blob.parts_left", key=key, upload_id=upload_id, error=str(exc))
        return False


async def abort_stale(store: S3BlobStore, older_than: timedelta = STALE) -> int:
    """Remove the parts of uploads under the store's prefix that began before `older_than` ago and never ended.
    Returns how many uploads; a store that does not list them is left alone."""
    cutoff, gone, marker = datetime.now(UTC) - older_than, 0, {}
    while True:
        r = await store._send("GET", None, query={"uploads": "", "prefix": store.prefix, **marker})
        root = blob._xml(r.content) if r.status_code == 200 else None
        if root is None:
            log.info("blob.uploads_not_listed", status=r.status_code)
            return gone
        for item in (el for el in root if blob._strip(el.tag) == "Upload"):
            f = {blob._strip(c.tag): c.text or "" for c in item}
            key, began = f.get("Key", ""), f.get("Initiated", "").replace("Z", "+00:00")
            if key.startswith(store.prefix) and began and datetime.fromisoformat(began) < cutoff:
                gone += await _abort(store, key[len(store.prefix) :], f.get("UploadId", ""))
        top = {blob._strip(el.tag): el.text or "" for el in root if len(el) == 0}
        if top.get("IsTruncated") != "true" or not top.get("NextKeyMarker"):
            return gone
        marker = {"key-marker": top["NextKeyMarker"], "upload-id-marker": top.get("NextUploadIdMarker", "")}


async def download(store: S3BlobStore, key: str, path: Path, part: int = PART, wait_s: float = 1.0) -> None:
    """The object into the file, `part` bytes at a time (one that breaks is asked for again)."""
    size = await _asked(lambda: size_of(store, key), wait_s)
    with path.open("wb") as out:
        for at in range(0, size, part):
            end = min(at + part, size) - 1

            async def piece(at: int = at, end: int = end) -> bytes:
                r = await _send(store, "GET", key, (206,), headers={"range": f"bytes={at}-{end}"})
                if len(r.content) != end - at + 1:
                    raise _Again(f"s3 GET {key}: {len(r.content)} bytes of {end - at + 1}")
                return r.content

            await asyncio.to_thread(out.write, await _asked(piece, wait_s))
