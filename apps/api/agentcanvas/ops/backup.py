"""Back up AgentCanvas into a folder or a bucket (OPS-6): the database, the workspaces and a manifest.

    python -m agentcanvas.ops.backup                      # to AGENTCANVAS_BACKUP_TARGET (fs: AGENTCANVAS_BACKUP_DIR)
    python -m agentcanvas.ops.backup --to s3 --label pre-upgrade
    python -m agentcanvas.ops.backup --dump /work/db.dump # a dump pg_dump made elsewhere (the Helm CronJob)

Reads the same settings as the API; connect it as the database's owner (`MIGRATE_DATABASE_URL` is used when set),
which sees every organisation's rows. Postgres is dumped with `pg_dump --format=custom` (on the PATH, at least as
new as the server) unless `--dump` names one already made. Then the workspaces (agentcanvas/ops/archive.py), the
manifest last, and the oldest backups past `AGENTCANVAS_BACKUP_KEEP` of the same label are deleted: backups made
before upgrades never push out the nightly ones, which have no label. Prints what it wrote as JSON;
exits 1 when anything failed (the backup is then incomplete: no manifest, and the next run deletes its files).

With SQLite an installation is two files, the database and the conversations' saved state beside it: both are copied as
they were at one instant, also while the server runs (`snapshot`).

The dump and the workspaces are taken one after the other, not at one instant: a workspace saved in between may be
newer than the dump. Files people attached (`AGENTCANVAS_BLOB_STORE` fs or s3) are not copied: keep that bucket
versioned and replicated (docs/user-guide/disaster-recovery.md).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import make_url

from agentcanvas.db.session import checkpoints_beside
from agentcanvas.ops import archive
from agentcanvas.ops.archive import CHECKPOINTS, DUMP, MANIFEST, WORKSPACES, BackupError, Manifest, Target
from agentcanvas.settings import Settings
from agentcanvas.storage import blob

PG_TIMEOUT_S = 6 * 3600
LOCK_WAIT_S, LOCK_TRIES = 10.0, 6  # for a SQLite file's write lock, which the server holds for moments


def owner_url(settings: Settings) -> str:
    return os.getenv("MIGRATE_DATABASE_URL") or settings.database_url


def pg_env(url: str) -> tuple[str, dict[str, str]]:
    """A libpq connection string without the password, and the environment that carries it (never on the command
    line, where `ps` shows it); `agentcanvas.all_tenants=on` so row-level security shows every organisation."""
    u = make_url(url)
    env = {**os.environ, "PGOPTIONS": "-c agentcanvas.all_tenants=on"}
    if u.password:
        env["PGPASSWORD"] = str(u.password)
    plain = u._replace(drivername="postgresql", password=None)
    return plain.render_as_string(hide_password=False), env


def sqlite_path(url: str) -> Path:
    return Path(make_url(url).database or "")


def snapshot(files: list[tuple[Path, Path]]) -> None:
    """Copy SQLite files, (file, copy) each, as they all were at one instant, while a server writes to them: with
    every file's write lock held for a moment, a reader of each begins, and the copies are made from what those see.
    So a run is never in one copy and missing from the other; the server only waits for that moment."""
    readers: list[sqlite3.Connection] = []
    for attempt in range(LOCK_TRIES):
        try:
            readers = _readers([src for src, _ in files])
            break
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or attempt == LOCK_TRIES - 1:
                raise BackupError(f"the database cannot be read as one with its conversations: {exc}") from exc
    try:
        for reader, (_, out) in zip(readers, files, strict=True):
            dst = sqlite3.connect(out)
            try:
                reader.backup(dst)
            finally:
                dst.close()
    except sqlite3.Error as exc:
        raise BackupError(f"the database could not be copied: {exc}") from exc
    finally:
        for reader in readers:
            reader.close()


def _readers(paths: list[Path]) -> list[sqlite3.Connection]:
    """A connection to each file, in a read transaction; all of them began while nothing could be written to any."""
    writers: list[sqlite3.Connection] = []
    readers: list[sqlite3.Connection] = []
    try:
        for path in paths:
            writers.append(sqlite3.connect(path, timeout=LOCK_WAIT_S, isolation_level=None, check_same_thread=False))
            writers[-1].execute("BEGIN IMMEDIATE")
        for path in paths:
            readers.append(sqlite3.connect(path, timeout=LOCK_WAIT_S, isolation_level=None, check_same_thread=False))
            readers[-1].execute("BEGIN")
            readers[-1].execute("SELECT count(*) FROM sqlite_master").fetchone()
        return readers
    except BaseException:
        for reader in readers:
            reader.close()
        raise
    finally:
        for writer in writers:
            writer.close()  # nothing was written: the lock goes


def dump_database(url: str, out: Path, checkpoints: Path) -> tuple[str, str]:
    """The database into `out` and, with SQLite, the conversations' saved state into `checkpoints`; returns the
    database's kind and where that state is (`Manifest.conversations`)."""
    if url.startswith("sqlite"):
        main = sqlite_path(url)
        if not main.is_file():
            raise BackupError(f"there is no database file {main} (DATABASE_URL)")
        beside = checkpoints_beside(main)
        files = [(main, out)] + ([(beside, checkpoints)] if beside.is_file() else [])
        snapshot(files)
        return "sqlite", "file" if len(files) == 2 else "none"
    if shutil.which("pg_dump") is None:
        raise BackupError(
            "pg_dump is not on the PATH: install the Postgres client, or pass --dump with a dump made by it"
        )
    dsn, env = pg_env(url)
    done = subprocess.run(
        ["pg_dump", "--format=custom", "--enable-row-security", f"--file={out}", f"--dbname={dsn}"],
        env=env, capture_output=True, text=True, timeout=PG_TIMEOUT_S, check=False,
    )  # fmt: skip
    if done.returncode != 0:
        raise BackupError(f"pg_dump failed: {done.stderr.strip()[-500:]}")
    return "postgresql", "database"


async def facts(db: Any, *, heads: bool) -> dict[str, Any]:
    """The database revision, the keys its data keys need (ids only) and, with `heads`, each project's published
    workspace commit. Read with plain SQL, each on its own: a pre-upgrade backup runs this release's code on the
    previous release's database, which may lack a column."""

    async def rows(sql: str) -> list[Any]:
        try:
            async with db.sessionmaker() as s:
                return list((await s.execute(text(sql))).all())
        except Exception:  # noqa: BLE001 - an older schema: what it lacks was not there to back up
            return []

    revision = next((r[0] for r in await rows("SELECT version_num FROM alembic_version")), "")
    keys = await rows("SELECT master_key_id, master_spec FROM org_data_key")
    if not keys:
        keys = [(r[0], None) for r in await rows("SELECT master_key_id FROM org_data_key")]
    found = await rows("SELECT id, workspace_head FROM project WHERE workspace_head IS NOT NULL") if heads else []
    return {
        "revision": revision,
        "wrapped_by": sorted({str(r[0]) for r in keys if not r[1]}),
        "own_keys": sorted({str(r[1]) for r in keys if r[1]}),
        "heads": {r[0]: r[1] for r in found},
    }


async def run(
    settings: Settings, *, to: str | None = None, label: str = "", dump: Path | None = None,
    keep: int | None = None, transport: Any = None,
) -> dict[str, Any]:  # fmt: skip
    from agentcanvas import version
    from agentcanvas.db.session import Database

    url = owner_url(settings)
    name = archive.new_name(label)
    target = archive.target_from(settings, to, transport)
    db = Database(url)
    store = None
    try:
        with tempfile.TemporaryDirectory(prefix="ac-backup-") as tmp:
            work = Path(tmp)
            dump_file, state_file = work / f"{name}{DUMP}", work / f"{name}{CHECKPOINTS}"
            if dump is not None:
                await asyncio.to_thread(_link_or_copy, dump, dump_file)
                kind, state = ("sqlite", "") if url.startswith("sqlite") else ("postgresql", "database")
                if kind == "sqlite" and (beside := checkpoints_beside(dump)).is_file():  # copied together, by hand
                    await asyncio.to_thread(_link_or_copy, beside, state_file)
                    state = "file"
            else:
                kind, state = await asyncio.to_thread(dump_database, url, dump_file, state_file)
            known = await facts(db, heads=settings.workspace_storage == "object")
            ws_file = work / f"{name}{WORKSPACES}"
            if settings.workspace_storage == "object":
                store = blob.from_settings(settings)
                if store is None:
                    raise BackupError("AGENTCANVAS_WORKSPACE_STORAGE=object needs AGENTCANVAS_BLOB_STORE")
                bundles = [
                    (pid, head, await store.get(f"workspaces/{pid}/{head}.bundle"))
                    for pid, head in sorted(known["heads"].items())
                ]
                projects = await asyncio.to_thread(archive.tar_bundles, bundles, ws_file)
                ws_kind = "bundles"
            elif Path(settings.workspaces_dir).is_dir():
                projects = await asyncio.to_thread(archive.tar_folder, Path(settings.workspaces_dir), ws_file)
                ws_kind = "volume"
            else:
                projects, ws_kind = 0, "none"
            files = [dump_file, *([state_file] if state == "file" else []), *([ws_file] if ws_kind != "none" else [])]
            manifest = Manifest(
                name=name, created=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), version=version.VERSION,
                alembic_revision=known["revision"], database=kind, workspaces=ws_kind,
                files={f.name: {"bytes": f.stat().st_size, "sha256": archive.sha256_of(f)} for f in files},
                keys={**archive.server_keys(settings), "data_keys_wrapped_by": known["wrapped_by"],
                      "organisation_keys": known["own_keys"]},
                blob_store=settings.blob_store, conversations=state,
            )  # fmt: skip
            if manifest.lacks:
                print(f"incomplete: {manifest.lacks}", file=sys.stderr)
            await _tidy(target)
            for f in files:
                await target.put_file(f.name, f)
            await target.store.put(f"{name}{MANIFEST}", manifest.render().encode())  # last: the backup is whole
        deleted = await prune(target, keep or settings.backup_keep, label, known["revision"])
        return {
            "backup": name, "target": target.where, "database": kind, "alembic_revision": known["revision"],
            "conversations": state,
            "workspaces": ws_kind, "projects": projects, "bytes": sum(int(f["bytes"]) for f in manifest.files.values()),
            "deleted": deleted,
        }  # fmt: skip
    finally:
        if store is not None:
            await store.aclose()
        await target.aclose()
        await db.dispose()


def _link_or_copy(src: Path, dest: Path) -> None:
    """The dump under its backup's name, without a second copy of it where the disk allows (a large database)."""
    try:
        os.link(src, dest)
    except OSError:  # another disk
        shutil.copyfile(src, dest)


async def _tidy(target: Target) -> None:
    try:
        if gone := await target.abort_stale():
            print(f"removed the parts of {gone} upload(s) that never ended", file=sys.stderr)
    except blob.BlobError as exc:  # never a reason to have no backup
        print(f"could not look for the parts of uploads that never ended: {exc}", file=sys.stderr)


PRE_UPGRADE = "pre-upgrade"  # the label of the backup the Helm chart makes before an upgrade's migrations


async def prune(target: Target, keep: int, label: str = "", revision: str = "") -> list[str]:
    """Delete the backups labelled `label` (none: the nightly ones) past their newest `keep` complete ones, and their
    incomplete ones older than the newest kept (one being written now is newer, and stays). Other labels' backups are
    left alone. Of the pre-upgrade ones, the newest from before the database reached `revision` is kept as well:
    upgrades that only change values make one each, and must not push out the one from before the last migration."""
    complete = [n for n in await target.names() if archive.label_of(n) == label]
    kept = set(complete[:keep])
    if not kept:
        return []
    if label == PRE_UPGRADE:
        for n in complete:
            manifest = Manifest.parse(n, (await target.store.get(f"{n}{MANIFEST}")).decode())
            if manifest.alembic_revision != revision:
                kept.add(n)
                break
    newest = max(kept)
    gone = sorted(n for n in await target.all_names() if archive.label_of(n) == label and n not in kept and n < newest)
    for n in gone:
        for suffix in archive.SUFFIXES:  # the manifest first: what is left of it is incomplete, never "whole"
            await target.store.delete(f"{n}{suffix}")
    return gone


def main(argv: list[str] | None = None) -> int:
    from agentcanvas.log import configure_logging

    parser = argparse.ArgumentParser(
        prog="python -m agentcanvas.ops.backup", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )  # fmt: skip
    parser.add_argument("--to", help="fs:<folder> or s3 (default AGENTCANVAS_BACKUP_TARGET)")
    parser.add_argument("--label", default="", help="added to the backup's name, e.g. pre-upgrade")
    parser.add_argument("--dump", type=Path, help="a pg_dump --format=custom file made already, instead of pg_dump")
    parser.add_argument("--keep", type=int, help="backups of this label kept (default AGENTCANVAS_BACKUP_KEEP)")
    args = parser.parse_args(argv)
    configure_logging(json=os.getenv("AGENTCANVAS_LOG_JSON", "").lower() in ("1", "true", "yes", "on"))
    try:
        out = asyncio.run(run(Settings(), to=args.to, label=args.label, dump=args.dump, keep=args.keep))
    except (BackupError, blob.BlobError, OSError) as exc:
        print(f"backup failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
