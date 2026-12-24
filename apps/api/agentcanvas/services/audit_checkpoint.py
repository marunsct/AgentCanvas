"""Checkpoints of each organisation's audit hash chain, kept where nobody can change them (SEC-6b).

The hash chain (`audit_chain.py`) shows an entry that was changed or removed from the middle, but someone able to
write the whole table could rewrite every hash after a change, or cut the newest entries off the end. A checkpoint
fixes what the chain looked like at a moment outside the database: every `AGENTCANVAS_AUDIT_CHECKPOINT_INTERVAL_S`
(an hour), for each organisation whose chain moved, the last entry's id and hash and the number of entries up to it,
signed with HMAC-SHA256 (`AGENTCANVAS_AUDIT_CHECKPOINT_HMAC_KEY`) and, optionally, Ed25519, written to an S3 bucket
with Object Lock on (`AGENTCANVAS_AUDIT_CHECKPOINT_S3_*`), locked for `..._S3_RETENTION_DAYS`. Its object:

    <prefix>/<org id>/<last entry id, 16 digits>.json
    {"checkpoint": {"kind": "agentcanvas.audit.checkpoint", "version": 1, "org_id": ..., "through_id": ...,
                    "head_hash": ..., "head_at": ..., "entries": ..., "anchor": {"through_id", "last_hash"} | null,
                    "written_at": ...},
     "signatures": {"hmac_sha256": hex, "hmac_key": id, "ed25519": base64, "ed25519_key": id}}

The signatures cover the checkpoint's canonical JSON (keys sorted, no spaces, UTF-8). `python -m agentcanvas.audit
verify --checkpoints` reads them back and compares: the entry each one ends at must still be there with the same
hash (else the chain was rewritten, or entries were deleted from its end), and the number of entries up to it must
be the same while retention has not deleted any since. One whose signature does not match was not written here.

Every API server runs the job; `audit_checkpoint` (one row per organisation) says when the last one was written, so
they take turns. Two servers may rarely write the same checkpoint at once: the same name and the same contents.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import observability
from agentcanvas.db.models import AuditAnchor, AuditCheckpoint, AuditLog, Organization
from agentcanvas.log import get_logger

log = get_logger(__name__)

KIND = "agentcanvas.audit.checkpoint"
VERSION = 1
ROUND_MAX = 500  # organisations checkpointed in one round at most (the rest are next round's)
READ_AT_ONCE = 16  # checkpoints read from the bucket at the same time when verifying
MIN_HMAC_KEY = 32


# ------------------------------------------------------------------------------------------------ keys ----
def _text(value: str) -> str:
    return value.strip().replace("\\n", "\n")  # a PEM in an environment variable often has its newlines escaped


def _ed_private(value: str) -> Any:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    text = _text(value)
    try:
        if text.startswith("-----BEGIN"):
            key = serialization.load_pem_private_key(text.encode(), password=None)
        else:
            key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(text, validate=True))
    except ValueError as exc:
        raise ValueError("AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_KEY is not an Ed25519 private key") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_KEY is not an Ed25519 private key")
    return key


def _ed_public(value: str) -> Any:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    text = _text(value)
    try:
        if text.startswith("-----BEGIN"):
            key = serialization.load_pem_public_key(text.encode())
        else:
            key = Ed25519PublicKey.from_public_bytes(base64.b64decode(text, validate=True))
    except ValueError as exc:
        raise ValueError("AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_PUBLIC_KEY is not an Ed25519 public key") from exc
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_PUBLIC_KEY is not an Ed25519 public key")
    return key


def _raw_public(key: Any) -> bytes:
    from cryptography.hazmat.primitives import serialization

    return key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


@dataclass(frozen=True)
class Keys:
    """What signs checkpoints (and checks them): the HMAC key, the Ed25519 private key, its public key."""

    hmac_key: bytes | None = None
    ed25519_private: Any = None
    ed25519_public: Any = None

    @classmethod
    def from_settings(cls, settings: Any) -> Keys:
        secret = settings.audit_checkpoint_hmac_key
        if secret is not None and len(secret) < MIN_HMAC_KEY:
            raise ValueError(f"AGENTCANVAS_AUDIT_CHECKPOINT_HMAC_KEY needs {MIN_HMAC_KEY} characters or more")
        private = _ed_private(settings.audit_checkpoint_ed25519_key) if settings.audit_checkpoint_ed25519_key else None
        public = (
            _ed_public(settings.audit_checkpoint_ed25519_public_key)
            if settings.audit_checkpoint_ed25519_public_key
            else (private.public_key() if private is not None else None)
        )
        if private is not None and _raw_public(private.public_key()) != _raw_public(public):
            raise ValueError(
                "AGENTCANVAS_AUDIT_CHECKPOINT_ED25519_PUBLIC_KEY is not the public key of AGENTCANVAS_AUDIT_CHECKPOINT_"
                "ED25519_KEY"
            )
        return cls(secret.encode() if secret else None, private, public)

    @property
    def hmac_id(self) -> str | None:
        """Which HMAC key signed: a hash of it (never the key), so a rotated key is told from a forged signature."""
        if self.hmac_key is None:
            return None
        return hashlib.sha256(b"agentcanvas audit checkpoint key\0" + self.hmac_key).hexdigest()[:16]

    @property
    def ed25519_id(self) -> str | None:
        return hashlib.sha256(_raw_public(self.ed25519_public)).hexdigest()[:16] if self.ed25519_public else None

    @property
    def can_check(self) -> bool:
        return self.hmac_key is not None or self.ed25519_public is not None


def canonical(body: dict[str, Any]) -> bytes:
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sign(body: dict[str, Any], keys: Keys) -> dict[str, str]:
    payload = canonical(body)
    out: dict[str, str] = {}
    if keys.hmac_key is not None:
        out["hmac_sha256"] = hmac.new(keys.hmac_key, payload, hashlib.sha256).hexdigest()
        out["hmac_key"] = keys.hmac_id or ""
    if keys.ed25519_private is not None:
        out["ed25519"] = base64.b64encode(keys.ed25519_private.sign(payload)).decode()
        out["ed25519_key"] = keys.ed25519_id or ""
    return out


def document(body: dict[str, Any], keys: Keys) -> bytes:
    """The object written to the bucket: the checkpoint and its signatures."""
    return json.dumps({"checkpoint": body, "signatures": sign(body, keys)}, sort_keys=True, indent=1).encode()


# ------------------------------------------------------------------------------------------- checkpoint ----
@dataclass
class Checkpoint:
    """A checkpoint read back from the bucket; `problem` says why it cannot be trusted (None: its signatures match
    this server's keys)."""

    key: str
    body: dict[str, Any]
    problem: str | None = None

    @property
    def org_id(self) -> str | None:
        return self.body.get("org_id")

    @property
    def through_id(self) -> int:
        value = self.body.get("through_id")
        return value if isinstance(value, int) else 0

    @property
    def head_hash(self) -> str | None:
        return self.body.get("head_hash")

    @property
    def entries(self) -> int | None:
        value = self.body.get("entries")
        return value if isinstance(value, int) else None

    @property
    def anchor_through_id(self) -> int:
        anchor = self.body.get("anchor")
        value = anchor.get("through_id") if isinstance(anchor, dict) else None
        return value if isinstance(value, int) else 0


def _signature_problem(body: dict[str, Any], sigs: dict[str, Any], keys: Keys) -> str | None:
    payload = canonical(body)
    if keys.hmac_key is not None:
        if sigs.get("hmac_key") != keys.hmac_id:
            return "it was signed with another HMAC key than this server's (rotated?), or not at all"
        expected = hmac.new(keys.hmac_key, payload, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, str(sigs.get("hmac_sha256") or "")):
            return "its HMAC does not match: it was changed, or not written by AgentCanvas"
    if keys.ed25519_public is not None:
        from cryptography.exceptions import InvalidSignature

        try:
            keys.ed25519_public.verify(base64.b64decode(str(sigs.get("ed25519") or ""), validate=True), payload)
        except (InvalidSignature, ValueError):
            return "its Ed25519 signature does not match: it was changed, or not written by AgentCanvas"
    return None


def parse(key: str, data: bytes, keys: Keys) -> Checkpoint:
    try:
        doc = json.loads(data)
    except ValueError:
        doc = None
    if not isinstance(doc, dict) or not isinstance(doc.get("checkpoint"), dict):
        return Checkpoint(key, {}, "it is not a checkpoint (not the JSON AgentCanvas writes)")
    body, sigs = doc["checkpoint"], doc.get("signatures")
    if body.get("kind") != KIND or not isinstance(body.get("through_id"), int):
        return Checkpoint(key, body, "it is not a checkpoint (not the JSON AgentCanvas writes)")
    return Checkpoint(key, body, _signature_problem(body, sigs if isinstance(sigs, dict) else {}, keys))


def _time(at: datetime) -> str:
    return (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


async def _anchor(session: AsyncSession, org_id: str) -> AuditAnchor | None:
    q = select(AuditAnchor).where(AuditAnchor.org_id == org_id).order_by(AuditAnchor.id.desc()).limit(1)
    return (await session.scalars(q)).first()


async def make(session: AsyncSession, org_id: str, now: datetime) -> dict[str, Any] | None:
    """The organisation's checkpoint now, or None when its chain has no entry yet."""
    head = (
        await session.execute(
            select(AuditLog.id, AuditLog.row_hash, AuditLog.created_at)
            .where(AuditLog.org_id == org_id, AuditLog.row_hash.is_not(None))
            .order_by(AuditLog.id.desc())
            .limit(1)
        )
    ).first()
    if head is None:
        return None
    entries = await session.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.org_id == org_id, AuditLog.id <= head.id)
    )
    anchor = await _anchor(session, org_id)
    return {
        "kind": KIND, "version": VERSION, "org_id": org_id, "through_id": head.id, "head_hash": head.row_hash,
        "head_at": _time(head.created_at), "entries": int(entries or 0),
        "anchor": {"through_id": anchor.through_id, "last_hash": anchor.last_hash} if anchor is not None else None,
        "written_at": _time(now),
    }  # fmt: skip


# ----------------------------------------------------------------------------------------------- verify ----
async def check(session: AsyncSession, report: Any, checkpoints: Sequence[Checkpoint]) -> None:
    """Compare the organisation's log with its checkpoints, into `report` (an `audit_chain.Report`, verified
    already): each problem names the entry the checkpoint ends at."""
    anchor = report.anchor or {}
    anchor_through = anchor.get("through_id") or 0
    report.checkpoints = len(checkpoints)
    for cp in sorted(checkpoints, key=lambda c: (c.through_id, c.key)):
        where = f"checkpoint {cp.key}"
        if cp.problem is not None:
            report.problem(cp.through_id, "checkpoint_forged", f"{where}: {cp.problem}")
            continue
        if cp.org_id != report.org_id:
            report.problem(cp.through_id, "checkpoint_forged", f"{where} is another organisation's ({cp.org_id})")
            continue
        report.last_checkpoint = {"key": cp.key, "through_id": cp.through_id, "written_at": cp.body.get("written_at")}
        if cp.through_id <= anchor_through:  # retention deleted the entry it ends at, on purpose
            if cp.through_id == anchor_through and anchor.get("last_hash") != cp.head_hash:
                report.problem(cp.through_id, "checkpoint_changed",
                               f"{where}: retention's record of where the chain starts does not match it")  # fmt: skip
            continue
        row_hash = await session.scalar(
            select(AuditLog.row_hash).where(AuditLog.org_id == report.org_id, AuditLog.id == cp.through_id)
        )
        if row_hash is None:
            report.problem(cp.through_id, "checkpoint_missing",
                           f"{where}: the entry it ends at is gone: entries up to it were deleted")  # fmt: skip
        elif row_hash != cp.head_hash:
            report.problem(cp.through_id, "checkpoint_changed",
                           f"{where}: the entry it ends at has another hash: the chain was rewritten")  # fmt: skip
        elif cp.anchor_through_id == anchor_through and cp.entries is not None:  # no retention since: same count
            n = await session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.org_id == report.org_id, AuditLog.id <= cp.through_id)
            )
            if n != cp.entries:
                report.problem(cp.through_id, "checkpoint_count",
                               f"{where}: it counted {cp.entries} entries up to this one, the log has {n}")  # fmt: skip


# ------------------------------------------------------------------------------------------------ bucket ----
class Store:
    """The checkpoint bucket: S3 with Object Lock (`lock_mode` COMPLIANCE or GOVERNANCE for `retention_days`, or
    None: the bucket's own default retention)."""

    def __init__(self, s3: Any, lock_mode: str | None = "COMPLIANCE", retention_days: int = 400):
        self.s3, self.lock_mode, self.retention_days = s3, lock_mode, retention_days

    @classmethod
    def from_settings(cls, settings: Any, transport: Any = None) -> Store:
        from agentcanvas.services.audit_sink import s3_store

        s3 = s3_store(
            settings, settings.audit_checkpoint_s3_bucket, settings.audit_checkpoint_s3_prefix,
            "AGENTCANVAS_AUDIT_CHECKPOINT_S3_BUCKET", transport,
        )  # fmt: skip
        mode = None if settings.audit_checkpoint_s3_lock_mode == "bucket" else settings.audit_checkpoint_s3_lock_mode
        return cls(s3, mode.upper() if mode else None, settings.audit_checkpoint_s3_retention_days)

    @staticmethod
    def key(org_id: str, through_id: int) -> str:
        return f"{org_id}/{through_id:016d}.json"

    async def write(self, key: str, data: bytes, now: datetime) -> None:
        if self.lock_mode:
            await self.s3.put_locked(key, data, self.lock_mode, now + timedelta(days=self.retention_days))
        else:
            await self.s3.put(key, data)

    async def keys(self, org_id: str, since: datetime | None = None) -> list[str]:
        return sorted([i.key async for i in self.s3.list(f"{org_id}/") if since is None or i.modified >= since])

    async def read(self, org_id: str, keys: Keys, since: datetime | None = None) -> list[Checkpoint]:
        """Every checkpoint of the organisation (written since `since`), a few read at a time."""
        gate = asyncio.Semaphore(READ_AT_ONCE)

        async def one(key: str) -> Checkpoint:
            async with gate:
                return parse(key, await self.s3.get(key), keys)

        return list(await asyncio.gather(*(one(k) for k in await self.keys(org_id, since))))

    async def describe_lock(self) -> str | None:
        return await self.s3.object_lock()

    async def aclose(self) -> None:
        await self.s3.aclose()


# --------------------------------------------------------------------------------------------------- job ----
class CheckpointJob:
    """Writes each organisation's checkpoint when its chain moved and its last one is `interval_s` old (every API
    server runs one; `audit_checkpoint` keeps them in turn)."""

    def __init__(self, db: Any, store: Store, keys: Keys, interval_s: float = 3600.0):
        self.db, self.store, self.keys, self.interval_s = db, store, keys, interval_s
        self._task: asyncio.Task | None = None
        self._lock_checked = False

    @classmethod
    def from_settings(cls, db: Any, settings: Any, store: Store | None = None) -> CheckpointJob | None:
        """None without a checkpoint bucket; ValueError for a half-made configuration (it stops the start)."""
        if not settings.audit_checkpoint_s3_bucket:
            return None
        keys = Keys.from_settings(settings)
        if keys.hmac_key is None:
            raise ValueError("AGENTCANVAS_AUDIT_CHECKPOINT_S3_BUCKET needs AGENTCANVAS_AUDIT_CHECKPOINT_HMAC_KEY")
        return cls(db, store or Store.from_settings(settings), keys, settings.audit_checkpoint_interval_s)

    def start(self) -> None:
        observability.job_started("audit_checkpoint")
        self._task = asyncio.create_task(self._loop(), name="audit_checkpoint")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def aclose(self) -> None:
        await self.stop()
        await self.store.aclose()

    async def _loop(self) -> None:
        while True:
            try:
                with observability.job_round("audit_checkpoint"):
                    await self.tick(datetime.now(UTC))
            except Exception:
                log.exception("audit_checkpoint.round_failed")
            await asyncio.sleep(min(self.interval_s / 4, 600.0))  # rounds often enough for the stale-job alert

    async def check_lock(self) -> None:
        """Say once, loudly, when the bucket has no Object Lock: its checkpoints could then be deleted or replaced."""
        if self._lock_checked:
            return
        self._lock_checked = True
        try:
            state = await self.store.describe_lock()
        except Exception as exc:  # noqa: BLE001 - only a warning: the writes say what is wrong
            log.warning("audit_checkpoint.lock_unknown", error=str(exc)[:300])
            return
        if state != "Enabled":
            log.error(
                "audit_checkpoint.no_object_lock",
                hint="the checkpoint bucket has no S3 Object Lock: create it with Object Lock on, or checkpoints can "
                "be deleted or replaced",
            )  # fmt: skip

    async def due(self, now: datetime, force: bool = False) -> list[str]:
        """Organisations whose chain moved since their last checkpoint (or that have none yet) and whose last one is
        `interval_s` old (`force`: however old), the longest waiting first. An organisation where nothing happened
        is not due, however old its checkpoint: it would only say the same again."""
        cutoff = now - timedelta(seconds=self.interval_s)
        moved = (
            select(AuditLog.id)
            .where(AuditLog.org_id == Organization.id, AuditLog.row_hash.is_not(None))
            .where((AuditCheckpoint.through_id.is_(None)) | (AuditLog.id > AuditCheckpoint.through_id))
            .exists()
        )
        async with self.db.sessionmaker() as s:
            q = (
                select(Organization.id)
                .outerjoin(AuditCheckpoint, AuditCheckpoint.org_id == Organization.id)
                .where(moved)
                .order_by(AuditCheckpoint.written_at.is_not(None), AuditCheckpoint.written_at, Organization.id)
                .limit(ROUND_MAX)
            )
            if not force:
                q = q.where((AuditCheckpoint.org_id.is_(None)) | (AuditCheckpoint.written_at <= cutoff))
            return list((await s.scalars(q)).all())

    async def tick(self, now: datetime, force: bool = False) -> int:
        """One round: the checkpoints that are due (`force`: every organisation's whose chain moved); how many were
        written. A round with a failed write raises at its end (counted as a failed round), after trying the rest."""
        await self.check_lock()
        written, failed = 0, 0
        for org_id in await self.due(now, force):
            try:
                written += await self.write(org_id, now)
            except Exception as exc:  # noqa: BLE001 - the others still get theirs
                failed += 1
                observability.AUDIT_CHECKPOINTS.labels(outcome="failed").inc()
                log.warning("audit_checkpoint.write_failed", org_id=org_id, error=str(exc)[:300])
        if failed:
            raise RuntimeError(f"{failed} audit checkpoint(s) could not be written (audit_checkpoint.write_failed)")
        return written

    async def write(self, org_id: str, now: datetime) -> int:
        """The organisation's checkpoint, when its chain moved since the last one: 1 when written, else 0."""
        async with self.db.sessionmaker() as s:
            last = await s.get(AuditCheckpoint, org_id)
            body = await make(s, org_id, now)
            last_through = last.through_id if last is not None else None
        if body is None or body["through_id"] == last_through:
            return 0
        key = Store.key(org_id, body["through_id"])
        await self.store.write(key, document(body, self.keys), now)
        values = {
            "through_id": body["through_id"], "head_hash": body["head_hash"], "entries": body["entries"],
            "object_key": key, "written_at": now,
        }  # fmt: skip
        async with self.db.sessionmaker() as s:
            changed = await s.execute(
                update(AuditCheckpoint)
                .where(AuditCheckpoint.org_id == org_id, AuditCheckpoint.through_id <= body["through_id"])
                .values(**values)
            )
            if not changed.rowcount:  # type: ignore[attr-defined]
                s.add(AuditCheckpoint(org_id=org_id, **values))
            try:
                await s.commit()
            except IntegrityError:  # another server recorded one at the same moment
                await s.rollback()
        observability.AUDIT_CHECKPOINTS.labels(outcome="written").inc()
        log.info("audit_checkpoint.written", org_id=org_id, through_id=body["through_id"], key=key)
        return 1
