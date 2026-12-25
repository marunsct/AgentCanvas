"""The database's side of the blob store: which blobs rows still name (the sweep), and moving rows' bytes between
the database and the store (`python -m agentcanvas.storage.migrate`). Background work: sessions see every
organisation (`db/rls.py` BACKGROUND_JOBS)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, tuple_, update
from sqlalchemy.orm import undefer

from agentcanvas.db.models import GalleryItem, OrgExportPart, StoredFile
from agentcanvas.log import get_logger
from agentcanvas.storage import blob

log = get_logger(__name__)

SWEEP_GRACE = timedelta(hours=6)  # a blob younger than this may belong to a row not committed yet


def file_key(project_id: str, file_id: str) -> str:
    return f"files/{project_id}/{file_id}"


def part_key(export_id: str, seq: int) -> str:
    return f"exports/{export_id}/{seq:06d}"


def gallery_key(org_id: str, item_id: str) -> str:
    """A pack in an organisation's gallery (COMP-10)."""
    return f"gallery/{org_id}/{item_id}"


async def _named(db: Any, column: Any, keys: list[str]) -> set[str]:
    async with db.sessionmaker() as s:
        return {k for k in (await s.scalars(select(column).where(column.in_(keys)))).all() if k}


async def sweep_orphans(db: Any, store: blob.BlobStore, grace: timedelta = SWEEP_GRACE) -> dict[str, int]:
    """Delete the blobs no row names any more (their project, deployment or organisation was deleted)."""
    out = {}
    for prefix, column in (
        ("files/", StoredFile.blob_key), ("exports/", OrgExportPart.blob_key), ("gallery/", GalleryItem.blob_key),
    ):  # fmt: skip
        out[prefix.rstrip("/")] = await blob.sweep(
            store, prefix, lambda keys, c=column: _named(db, c, keys), grace=grace
        )
    from agentcanvas.services import run_archive

    # runs' archived content (OPS-12) of conversations deleted without the code knowing the keys (a project or an
    # organisation deleted with them)
    out["runs"] = await blob.sweep(store, run_archive.PREFIX, lambda keys: run_archive.named(db, keys), grace=grace)
    from agentcanvas.workspace import remote

    # workspace bundles (OPS-5b) of projects deleted with their organisation (a project's own delete removes them)
    out["workspaces"] = await blob.sweep(store, remote.PREFIX, lambda keys: remote.named(db, keys), grace=grace)
    return out


@dataclass
class Moved:
    files: int = 0
    parts: int = 0
    bytes: int = 0
    problems: list[str] = field(default_factory=list)


async def where_bytes_are(db: Any) -> dict[str, int]:
    """How many files and export parts keep their bytes in the database, and how many in the blob store."""
    out: dict[str, int] = {}
    async with db.sessionmaker() as s:
        for name, model in (("files", StoredFile), ("export_parts", OrgExportPart)):
            in_db = select(func.count(), func.coalesce(func.sum(func.length(model.data)), 0)).where(
                model.blob_key.is_(None)
            )
            n, size = (await s.execute(in_db)).one()
            out[f"{name}_in_database"], out[f"{name}_database_bytes"] = int(n), int(size)
            out[f"{name}_in_store"] = int(
                await s.scalar(select(func.count()).select_from(model).where(model.blob_key.is_not(None))) or 0
            )
    return out


async def to_store(db: Any, store: blob.BlobStore, *, batch: int = 50) -> Moved:
    """Copy the bytes rows keep in the database into the store, read them back, then empty the rows' `data`. A file
    whose bytes do not match its sha256 stays where it is (and is reported)."""
    moved, after = Moved(), ""
    while True:
        async with db.sessionmaker() as s:
            rows = (
                await s.scalars(
                    select(StoredFile).options(undefer(StoredFile.data))
                    .where(StoredFile.blob_key.is_(None), StoredFile.id > after).order_by(StoredFile.id).limit(batch)
                )
            ).all()  # fmt: skip
            for row in rows:
                after, data = row.id, bytes(row.data or b"")
                if hashlib.sha256(data).hexdigest() != row.sha256:
                    moved.problems.append(f"file {row.id}: its bytes do not match its sha256; left in the database")
                    continue
                key = file_key(row.project_id, row.id)
                await store.put(key, data)
                if await store.get(key) != data:
                    moved.problems.append(f"file {row.id}: the store gave other bytes back; left in the database")
                    continue
                await s.execute(
                    update(StoredFile).where(StoredFile.id == row.id, StoredFile.blob_key.is_(None))
                    .values(blob_key=key, data=None)
                )  # fmt: skip
                moved.files, moved.bytes = moved.files + 1, moved.bytes + len(data)
            await s.commit()
        if len(rows) < batch:
            break
    last: tuple[str, int] = ("", -1)
    while True:
        async with db.sessionmaker() as s:
            parts = (
                await s.scalars(
                    select(OrgExportPart)
                    .where(OrgExportPart.blob_key.is_(None), tuple_(OrgExportPart.export_id, OrgExportPart.seq) > last)
                    .order_by(OrgExportPart.export_id, OrgExportPart.seq).limit(batch)
                )
            ).all()  # fmt: skip
            for part in parts:
                last, data = (part.export_id, part.seq), bytes(part.data or b"")
                key = part_key(part.export_id, part.seq)
                await store.put(key, data)
                part.data, part.blob_key = None, key
                moved.parts, moved.bytes = moved.parts + 1, moved.bytes + len(data)
            await s.commit()
        if len(parts) < batch:
            break
    return moved


async def to_db(db: Any, store: blob.BlobStore, *, batch: int = 50) -> Moved:
    """Bring the bytes back from the store into the rows (before switching back to `db`, or a downgrade); the blobs
    stay until the sweep."""
    moved, after = Moved(), ""
    while True:
        async with db.sessionmaker() as s:
            rows = (
                await s.scalars(
                    select(StoredFile).where(StoredFile.blob_key.is_not(None), StoredFile.id > after)
                    .order_by(StoredFile.id).limit(batch)
                )
            ).all()  # fmt: skip
            for row in rows:
                after = row.id
                try:
                    data = await store.get(row.blob_key or "")
                except blob.BlobMissing:
                    moved.problems.append(f"file {row.id}: '{row.blob_key}' is not in the store")
                    continue
                row.data, row.blob_key = data, None
                moved.files, moved.bytes = moved.files + 1, moved.bytes + len(data)
            await s.commit()
        if len(rows) < batch:
            break
    last: tuple[str, int] = ("", -1)
    while True:
        async with db.sessionmaker() as s:
            parts = (
                await s.scalars(
                    select(OrgExportPart)
                    .where(OrgExportPart.blob_key.is_not(None),
                           tuple_(OrgExportPart.export_id, OrgExportPart.seq) > last)
                    .order_by(OrgExportPart.export_id, OrgExportPart.seq).limit(batch)
                )
            ).all()  # fmt: skip
            for part in parts:
                last = (part.export_id, part.seq)
                try:
                    data = await store.get(part.blob_key or "")
                except blob.BlobMissing:
                    moved.problems.append(f"export part {part.export_id}/{part.seq}: not in the store")
                    continue
                part.data, part.blob_key = data, None
                moved.parts, moved.bytes = moved.parts + 1, moved.bytes + len(data)
            await s.commit()
        if len(parts) < batch:
            break
    return moved
