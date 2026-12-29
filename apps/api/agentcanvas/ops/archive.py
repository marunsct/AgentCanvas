"""What a backup is (OPS-6), shared by `ops.backup` and `ops.restore`.

A backup is three files (with SQLite, four) under one name, `agentcanvas-<UTC time>[-<label>]`, in the backup target
(`AGENTCANVAS_BACKUP_TARGET`: a folder or a bucket):

- `<name>.dump`: the database (`pg_dump --format=custom`; with SQLite, a copy of the database file);
- `<name>.checkpoints.sqlite`, with SQLite only: a copy, of the same instant, of the file beside the database that
  holds the conversations' saved state and long-term memory (Postgres has them in the database). A backup made before
  releases copied it lacks it: it restores all the same, and the restore says what is missing;
- `<name>.workspaces.tar.gz`: the workspaces. With a volume (`AGENTCANVAS_WORKSPACE_STORAGE=volume`) the folder
  itself, every git repository with its history; with `object`, each project's published git bundle
  (`<project>/<commit>.bundle`) and `heads.json`. Either restores into either kind of server;
- `<name>.manifest.json`, written last (a backup without one is incomplete): when, which release and database
  revision, each file's size and sha256 (one file a line, as infra/scripts/backup.sh writes it, so either restore
  reads either), and **what restoring needs to decrypt**, without any key: the ids of the master keys that wrap the
  organisations' data keys (`local:<hash>`, `aws:<key ARN>`...), the organisations' own keys (BYOK references), and
  a check value (an HMAC of a fixed text, from which the key cannot be found) of `AGENTCANVAS_SECRET_KEY` and of
  `LANGGRAPH_AES_KEY`. A restore refuses a server that lacks one of them before it changes anything.

The keys themselves never go into a backup: keep `AGENTCANVAS_SECRET_KEY`, the master key (`AGENTCANVAS_KMS_KEY`'s
file, or access to the KMS key) and `LANGGRAPH_AES_KEY` in your secret manager, apart from the backups.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import re
import tarfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agentcanvas.storage import blob, s3_files

NAME = re.compile(r"^agentcanvas-\d{8}T\d{6}Z(-[a-z0-9][a-z0-9-]{0,40})?$")
DUMP, WORKSPACES, MANIFEST = ".dump", ".workspaces.tar.gz", ".manifest.json"
# never ending in DUMP: an earlier release restoring this backup would take the first such file for the database
CHECKPOINTS = ".checkpoints.sqlite"
SUFFIXES = (MANIFEST, WORKSPACES, CHECKPOINTS, DUMP)
KEY_CHECK = b"agentcanvas backup key check v1"
# beside the workspaces: lock files, probes, a restore that was cut off, and what a disk's file system keeps for itself
SKIP = re.compile(r"^(?:\.(?:.*\.lock|doctor-.*|readyz-.*|restore-.*)|lost\+found)$")


class BackupError(Exception):
    """The backup or restore cannot go on; nothing was changed when it is raised before a restore's first step."""


class Refused(BackupError):
    """A restore refused: a damaged file, a backup newer than this release, or a key this server lacks."""


def new_name(label: str = "", now: datetime | None = None) -> str:
    name = f"agentcanvas-{(now or datetime.now(UTC)).strftime('%Y%m%dT%H%M%SZ')}" + (f"-{label}" if label else "")
    if not NAME.match(name):
        raise BackupError(f"'{label}' cannot label a backup: lower-case letters, digits and dashes")
    return name


def taken_at(name: str) -> str:
    """When a backup was made, from its name (UTC, 20261224T031700Z: later times compare greater)."""
    return name.split("-")[1]


def label_of(name: str) -> str:
    return name.partition("Z-")[2]


def key_check(key: str | None) -> str | None:
    """A check value of a key: equal for equal keys, and the key cannot be found from it."""
    if not key:
        return None
    return hmac.new(key.encode(), KEY_CHECK, hashlib.sha256).hexdigest()[:16]


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------------------------------------ target ----
@dataclass
class Target:
    """Where backups go: a blob store (a folder or a bucket) and nothing else in it but backups."""

    store: blob.BlobStore
    where: str
    part_bytes: int = s3_files.PART  # a file goes to and from a bucket in parts of this size

    async def names(self) -> list[str]:
        """Complete backups (those with a manifest), newest first."""
        found = {i.key.removesuffix(MANIFEST) async for i in self.store.list("") if i.key.endswith(MANIFEST)}
        return sorted((n for n in found if NAME.match(n)), reverse=True)

    async def all_names(self) -> set[str]:
        out = set()
        async for i in self.store.list(""):
            for suffix in SUFFIXES:
                if i.key.endswith(suffix) and NAME.match(base := i.key.removesuffix(suffix)):
                    out.add(base)
        return out

    async def put_file(self, key: str, path: Path) -> None:
        if isinstance(self.store, blob.FsBlobStore):  # a folder: copied in pieces, never whole in memory
            import asyncio
            import shutil
            import tempfile

            dest = self.store.root / key

            def copy() -> None:
                dest.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=blob.TMP_PREFIX)
                with os.fdopen(fd, "wb") as out, path.open("rb") as src:
                    shutil.copyfileobj(src, out, 1 << 20)
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(tmp, dest)

            await asyncio.to_thread(copy)
            return
        await s3_files.upload(self.bucket, key, path, self.part_bytes)

    async def get_file(self, key: str, path: Path) -> None:
        if isinstance(self.store, blob.FsBlobStore):
            import asyncio
            import shutil

            src = self.store.root / blob.check_key(key)
            if not src.is_file():
                raise blob.BlobMissing(f"fs: no blob '{key}'")
            await asyncio.to_thread(shutil.copyfile, src, path)
            return
        await s3_files.download(self.bucket, key, path, self.part_bytes)

    async def abort_stale(self) -> int:
        """Remove the parts a killed backup left in the bucket (nothing in a folder)."""
        return 0 if isinstance(self.store, blob.FsBlobStore) else await s3_files.abort_stale(self.bucket)

    @property
    def bucket(self) -> blob.S3BlobStore:
        assert isinstance(self.store, blob.S3BlobStore)
        return self.store

    async def aclose(self) -> None:
        await self.store.aclose()


def target_from(settings: Any, to: str | None = None, transport: Any = None) -> Target:
    """`to`: `fs:<folder>`, `s3`, or None (the settings: AGENTCANVAS_BACKUP_TARGET and its options)."""
    kind, _, arg = (to or settings.backup_target).partition(":")
    if kind == "fs":
        folder = arg or settings.backup_dir
        return Target(blob.FsBlobStore(folder), f"folder {folder}")
    if kind != "s3":
        raise BackupError(f"a backup target is fs:<folder> or s3, not {to!r}")
    bucket = settings.backup_s3_bucket or settings.blob_s3_bucket
    if not settings.blob_s3_endpoint or not bucket:
        raise BackupError(
            "AGENTCANVAS_BACKUP_TARGET=s3 needs AGENTCANVAS_BLOB_S3_ENDPOINT and AGENTCANVAS_BACKUP_S3_BUCKET "
            "(or AGENTCANVAS_BLOB_S3_BUCKET)"
        )
    creds = blob.CredentialChain(
        settings.blob_s3_region, settings.blob_s3_access_key_id, settings.blob_s3_secret_access_key
    )
    store = blob.S3BlobStore(
        settings.blob_s3_endpoint, bucket, settings.blob_s3_region, settings.backup_s3_prefix, creds,
        virtual_hosted=settings.blob_s3_virtual_hosted, transport=transport,
    )  # fmt: skip
    return Target(store, store.describe())


# ---------------------------------------------------------------------------------------------- manifest ----
@dataclass
class Manifest:
    name: str
    created: str
    version: str
    alembic_revision: str
    database: str  # postgresql | sqlite
    workspaces: str  # volume | bundles | none
    files: dict[str, dict[str, Any]] = field(default_factory=dict)  # file name -> {bytes, sha256}
    keys: dict[str, Any] = field(default_factory=dict)
    blob_store: str = "db"
    # where the conversations' saved state is: "database" (Postgres: in the dump), "file" (SQLite: CHECKPOINTS),
    # "none" (SQLite: the server had none yet), "" (not known: made by backup.sh or an earlier release)
    conversations: str = ""

    @property
    def lacks(self) -> str | None:
        """What this backup should hold and does not, in words."""
        if self.database != "sqlite" or self.conversations in ("file", "none"):
            return None
        return ("the backup lacks the conversations' saved state and long-term memory (the .checkpoints file beside a "
                "SQLite database, which it was made without): runs that were waiting for a person or a time cannot go "
                "on, and conversations start without what was said before")  # fmt: skip

    def render(self) -> str:
        """JSON with each file on one line (restore.sh reads a file's sha256 from its line)."""
        head = {
            "created": self.created, "version": self.version, "alembic_revision": self.alembic_revision,
            "database": self.database, "workspaces": self.workspaces, "blob_store": self.blob_store,
            "conversations": self.conversations,
        }  # fmt: skip
        lines = [f"  {json.dumps(k)}: {json.dumps(v)}," for k, v in head.items()]
        lines.append(f'  "keys": {json.dumps(self.keys, sort_keys=True)},')
        files = [f"    {json.dumps(n)}: {json.dumps(f)}" for n, f in sorted(self.files.items())]
        return "{\n" + "\n".join(lines) + '\n  "files": {\n' + ",\n".join(files) + "\n  }\n}\n"

    @classmethod
    def parse(cls, name: str, text: str) -> Manifest:
        try:
            data = json.loads(text)
            return cls(
                name=name, created=str(data.get("created", "")), version=str(data.get("version", "")),
                alembic_revision=str(data.get("alembic_revision", "")),
                database=str(data.get("database", "postgresql")),
                workspaces=str(data.get("workspaces", "volume")), files=dict(data["files"]),
                keys=dict(data.get("keys") or {}), blob_store=str(data.get("blob_store", "db")),
                conversations=str(data.get("conversations", "")),
            )  # fmt: skip
        except (ValueError, KeyError, TypeError) as exc:
            raise Refused(f"{name}{MANIFEST} is not a backup manifest: {exc}") from exc

    def check(self, path: Path) -> None:
        """Raise Refused unless the file has the size and sha256 the manifest gives it."""
        want = self.files.get(path.name)
        if want is None:
            raise Refused(f"{path.name} is not in the backup's manifest")
        if path.stat().st_size != int(want.get("bytes", -1)) or sha256_of(path) != want.get("sha256"):
            raise Refused(
                f"{path.name} does not match its sha256 in the manifest: it is damaged or not the file backed up"
            )


# -------------------------------------------------------------------------------------------------- keys ----
def server_keys(settings: Any) -> dict[str, Any]:
    """What this server decrypts with, as ids and check values only."""
    from agentcanvas.security import kms

    def master_id(spec: str) -> str:
        if not spec or spec.startswith("file:"):
            try:
                return kms.master_key(spec, settings.secret_key).id
            except (OSError, ValueError) as exc:
                return f"unreadable ({type(exc).__name__})"
        kind, _, ref = spec.partition(":")
        return f"{kind}:{ref}"  # a cloud key's id is its reference (kms.AwsKmsKey.id), no client needed

    return {
        "master_key": master_id(settings.kms_key),
        "previous_master_keys": [master_id(s) for s in settings.kms_previous_keys],
        "secret_key_check": key_check(settings.secret_key),
        "checkpoint_key_check": key_check(os.getenv("LANGGRAPH_AES_KEY")),
    }


def missing_keys(backup: dict[str, Any], here: dict[str, Any]) -> list[str]:
    """What a server with `here` lacks to read a backup with `backup` (empty: it has all of it)."""
    if not backup:
        return []  # a backup made by infra/scripts/backup.sh: nothing to compare
    have = {here.get("master_key"), *here.get("previous_master_keys", [])}
    out = [
        f"the organisations' data keys are wrapped by {mid}, which is neither AGENTCANVAS_KMS_KEY nor in "
        "AGENTCANVAS_KMS_PREVIOUS_KEYS here"
        for mid in backup.get("data_keys_wrapped_by", [])
        if mid not in have
    ]
    if backup.get("secret_key_check") and backup["secret_key_check"] != here.get("secret_key_check"):
        out.append("AGENTCANVAS_SECRET_KEY differs from the one the backup was made with (secrets saved before "
                   "envelope encryption, and the development master key, come from it)")  # fmt: skip
    if backup.get("checkpoint_key_check") != here.get("checkpoint_key_check"):
        what = "is not set" if not here.get("checkpoint_key_check") else "differs from the backup's"
        if backup.get("checkpoint_key_check"):
            out.append(f"LANGGRAPH_AES_KEY {what}: the conversations in the backup cannot be read without it")
    return out


# -------------------------------------------------------------------------------------------- workspaces ----
def tar_folder(root: Path, out: Path) -> int:
    """The workspaces folder (every repository with its history) as a tar.gz; returns how many projects."""
    projects = 0
    with tarfile.open(out, "w:gz") as tar:
        for child in sorted(root.iterdir()) if root.is_dir() else []:
            if SKIP.match(child.name):
                continue
            tar.add(child, arcname=child.name, filter=_no_cache)
            projects += child.is_dir()
    return projects


def _no_cache(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
    return None if "__pycache__" in info.name.split("/") else info


def tar_bundles(bundles: Iterable[tuple[str, str, bytes]], out: Path) -> int:
    """(project, commit, bundle) as `<project>/<commit>.bundle` and `heads.json`; returns how many."""
    heads: dict[str, str] = {}
    with tarfile.open(out, "w:gz") as tar:
        for project_id, head, data in bundles:
            _add(tar, f"{project_id}/{head}.bundle", data)
            heads[project_id] = head
        _add(tar, "heads.json", json.dumps(heads, indent=2, sort_keys=True).encode())
    return len(heads)


def _add(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size, info.mtime, info.mode = len(data), int(datetime.now(UTC).timestamp()), 0o600
    tar.addfile(info, io.BytesIO(data))


def read_bundles(archive: Path) -> dict[str, tuple[str, bytes]]:
    """project -> (commit, bundle) from an archive of bundles."""
    with tarfile.open(archive, "r:gz") as tar:
        member = tar.extractfile("heads.json")
        if member is None:
            raise Refused("the workspaces archive has no heads.json")
        heads: dict[str, str] = json.loads(member.read())
        out = {}
        for project_id, head in heads.items():
            f = tar.extractfile(f"{project_id}/{head}.bundle")
            if f is None:
                raise Refused(f"the workspaces archive lacks the bundle of {project_id}")
            out[project_id] = (head, f.read())
    return out


def extract_folder(archive: Path, root: Path) -> None:
    """Unpack a workspaces folder archive into `root`, refusing members that would land outside it."""
    root.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(root, filter="data")
