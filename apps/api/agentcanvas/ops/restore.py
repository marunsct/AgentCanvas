"""Restore a backup made by `python -m agentcanvas.ops.backup` (or infra/scripts/backup.sh) (OPS-6).

    python -m agentcanvas.ops.restore list                       # the backups in the target, newest first
    python -m agentcanvas.ops.restore check [--from NAME]        # fetch and verify; changes nothing
    python -m agentcanvas.ops.restore run --from NAME --yes      # check, then the database, then the workspaces
    python -m agentcanvas.ops.restore fetch --from NAME --into DIR   # check, and leave the files in DIR
    python -m agentcanvas.ops.restore database --dir DIR --yes       # one step at a time from a fetched DIR (the Helm
    python -m agentcanvas.ops.restore workspaces --dir DIR --yes     # restore Job: pg_restore runs in its own image)

`--from` is a backup's name or `latest` (the default). Before it changes anything a restore checks each file's size
and sha256 against the manifest, that this release knows the backup's database revision (a backup from a later
release is refused), and that this server has the keys the backup's data was encrypted with (the manifest names
them by id and check value, never the keys): `--ignore-keys` goes on without them, and leaves what they encrypted
unreadable. Exit codes: 0 done, 1 failed, 2 refused (nothing was changed).

**Stop the API and the workers first** (they would write into the database while it is replaced). Postgres is
restored with `pg_restore --clean --if-exists --no-owner --no-privileges --single-transaction` (on the PATH) as the
database's owner (`MIGRATE_DATABASE_URL` when set); extensions are left as they are. Then run
`python -m agentcanvas.db.migrate` (an older backup is brought up to this release) and
`python -m agentcanvas.db.app_role` (the API's role and its grants), which `run` does itself.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy import update

from agentcanvas.ops import archive
from agentcanvas.ops.archive import DUMP, MANIFEST, WORKSPACES, BackupError, Manifest, Refused, Target
from agentcanvas.ops.backup import PG_TIMEOUT_S, owner_url, pg_env, sqlite_path
from agentcanvas.settings import Settings
from agentcanvas.storage import blob


def known_revision(revision: str) -> bool:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from agentcanvas.db.session import MIGRATIONS

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    return not revision or revision in {r.revision for r in ScriptDirectory.from_config(cfg).walk_revisions()}


async def pick(target: Target, name: str | None) -> str:
    names = await target.names()
    if not names:
        raise Refused(f"{target.where} holds no complete backup")
    if not name or name == "latest":
        return names[0]
    if name not in names:
        raise Refused(f"{target.where} has no complete backup '{name}' (python -m agentcanvas.ops.restore list)")
    return name


async def fetch(
    settings: Settings, target: Target, name: str | None, into: Path, *, ignore_keys: bool = False
) -> Manifest:
    """Download a backup into `into` and check it (files, revision, keys); raises Refused, having changed nothing
    but `into`."""
    name = await pick(target, name)
    try:
        manifest = Manifest.parse(name, (await target.store.get(f"{name}{MANIFEST}")).decode())
    except blob.BlobMissing as exc:
        raise Refused(f"{name}{MANIFEST} is missing") from exc
    into.mkdir(parents=True, exist_ok=True)
    (into / "manifest.json").write_text(manifest.render())
    for file in manifest.files:
        path = into / file
        try:
            await target.get_file(file, path)
        except blob.BlobMissing as exc:
            raise Refused(f"{file} is missing from {target.where}") from exc
        await asyncio.to_thread(manifest.check, path)
    if not known_revision(manifest.alembic_revision):
        raise Refused(
            f"the backup's database is at migration {manifest.alembic_revision}, which this release does not know: "
            f"it was made by a later release ({manifest.version}); restore it with that release or a newer one"
        )
    if missing := archive.missing_keys(manifest.keys, archive.server_keys(settings)):
        if not ignore_keys:
            raise Refused("this server lacks what the backup was encrypted with: " + "; ".join(missing))
    return manifest


def _files(into: Path) -> tuple[Manifest, Path, Path | None]:
    manifest_file = into / "manifest.json"
    if not manifest_file.is_file():
        raise BackupError(f"{into} holds no fetched backup (python -m agentcanvas.ops.restore fetch)")
    manifest = Manifest.parse(into.name, manifest_file.read_text())
    dump = next((into / f for f in manifest.files if f.endswith(DUMP)), None)
    ws = next((into / f for f in manifest.files if f.endswith(WORKSPACES)), None)
    if dump is None or not dump.is_file():
        raise BackupError(f"{into} holds no database dump")
    return manifest, dump, ws if ws is not None and ws.is_file() else None


def restore_database(url: str, manifest: Manifest, dump: Path) -> None:
    if manifest.database == "sqlite":
        if not url.startswith("sqlite"):
            raise Refused("the backup is of a SQLite database; this server's database is not SQLite")
        dest = sqlite_path(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        for leftover in (Path(f"{dest}-wal"), Path(f"{dest}-shm")):
            leftover.unlink(missing_ok=True)
        shutil.copyfile(dump, dest)
        return
    if url.startswith("sqlite"):
        raise Refused("the backup is of a Postgres database; this server's database is SQLite")
    if shutil.which("pg_restore") is None:
        raise BackupError("pg_restore is not on the PATH: install the Postgres client (at least as new as the dump)")
    dsn, env = pg_env(url)
    listed = subprocess.run(
        ["pg_restore", "--list", str(dump)], capture_output=True, text=True, check=False, timeout=600
    )
    if listed.returncode != 0:
        raise BackupError(f"pg_restore --list failed: {listed.stderr.strip()[-500:]}")
    with tempfile.NamedTemporaryFile("w", suffix=".list", delete=False) as toc:
        toc.write("\n".join(line for line in listed.stdout.splitlines() if " EXTENSION " not in line) + "\n")
    try:
        done = subprocess.run(
            ["pg_restore", "--clean", "--if-exists", "--no-owner", "--no-privileges", "--single-transaction",
             "--exit-on-error", f"--use-list={toc.name}", f"--dbname={dsn}", str(dump)],
            env=env, capture_output=True, text=True, timeout=PG_TIMEOUT_S, check=False,
        )  # fmt: skip
    finally:
        os.unlink(toc.name)
    if done.returncode != 0:
        raise BackupError(f"pg_restore failed (the database is as it was): {done.stderr.strip()[-800:]}")


async def restore_workspaces(settings: Settings, db: Any, manifest: Manifest, archive_file: Path | None) -> dict:
    """The workspaces as the backup had them, into this server's kind of storage (either kind into either)."""
    from agentcanvas.db.models import Project
    from agentcanvas.workspace import remote

    if archive_file is None or manifest.workspaces == "none":
        return {"workspaces": 0}
    root = Path(settings.workspaces_dir)
    object_mode = settings.workspace_storage == "object"
    store = blob.from_settings(settings) if object_mode else None
    if object_mode and store is None:
        raise BackupError("AGENTCANVAS_WORKSPACE_STORAGE=object needs AGENTCANVAS_BLOB_STORE")
    try:
        if manifest.workspaces == "bundles":
            bundles = await asyncio.to_thread(archive.read_bundles, archive_file)
            for project_id, (head, data) in bundles.items():
                if store is not None:
                    await store.put(remote.bundle_key(project_id, head), data)
                else:
                    await asyncio.to_thread(shutil.rmtree, root / project_id, True)
                    await asyncio.to_thread(remote.apply_bundle, root / project_id, data, head)
            async with db.sessionmaker() as s:  # the database restored names the commits of its own time
                await s.execute(update(Project).values(workspace_head=None))
                for project_id, (head, _) in bundles.items():
                    head_now = head if store is not None else None
                    await s.execute(update(Project).where(Project.id == project_id).values(workspace_head=head_now))
                await s.commit()
            return {"workspaces": len(bundles)}
        # a folder archive
        if store is None:
            await asyncio.to_thread(_replace_folder, archive_file, root)
            async with db.sessionmaker() as s:
                await s.execute(update(Project).values(workspace_head=None))
                await s.commit()
            return {"workspaces": sum(1 for p in root.iterdir() if p.is_dir())}
        with tempfile.TemporaryDirectory(prefix="ac-restore-ws-") as tmp:
            await asyncio.to_thread(archive.extract_folder, archive_file, Path(tmp))
            sync = remote.WorkspaceSync(db, store, tmp, ttl_s=0)
            async with db.sessionmaker() as s:
                await s.execute(update(Project).values(workspace_head=None))
                await s.commit()
            n = 0
            for path in sorted(p for p in Path(tmp).iterdir() if p.is_dir()):
                if await sync.publish_local(path.name, replace=True):
                    n += 1
        return {"workspaces": n}
    finally:
        if store is not None:
            await store.aclose()


def _replace_folder(archive_file: Path, root: Path) -> None:
    """The folder's contents become the archive's (unpacked beside it first, so a bad archive changes nothing)."""
    root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".restore-", dir=root.parent))
    try:
        archive.extract_folder(archive_file, staging)
        for child in list(root.iterdir()):
            shutil.rmtree(child) if child.is_dir() and not child.is_symlink() else child.unlink()
        for child in staging.iterdir():
            shutil.move(str(child), root / child.name)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


async def wait_idle(url: str, seconds: float) -> None:
    """Wait until no other session uses the database (the API and workers are stopped), at most `seconds`."""
    if url.startswith("sqlite") or seconds <= 0:
        return
    from agentcanvas.db.session import Database

    db = Database(url)
    try:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + seconds
        query = (
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() "
            "AND backend_type = 'client backend'"
        )
        from sqlalchemy import text

        while True:
            async with db.engine.connect() as c:
                others = (await c.execute(text(query))).scalar() or 0
            if others == 0:
                return
            if loop.time() >= deadline:
                raise BackupError(
                    f"{others} other connection(s) still use the database: stop the API and the workers first "
                    "(Helm: restore.enabled scales them to 0)"
                )
            await asyncio.sleep(2)
    finally:
        await db.dispose()


async def finish(url: str) -> None:
    """Migrations (an older backup is brought up to this release), then the API's role and grants."""
    from agentcanvas.db.session import Database

    db = Database(url)
    try:
        await db.migrate()
    finally:
        await db.dispose()
    if not url.startswith("sqlite") and os.getenv("APP_DB_USER"):
        from agentcanvas.db import app_role

        old = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = url
        try:
            if app_role.main() != 0:
                raise BackupError("python -m agentcanvas.db.app_role failed")
        finally:
            if old is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = old


async def command(settings: Settings, args: argparse.Namespace, transport: Any = None) -> dict[str, Any]:
    from agentcanvas.db.session import Database

    url = owner_url(settings)
    if args.command in ("list", "check", "fetch", "run"):
        target = archive.target_from(settings, args.source, transport)
        try:
            if args.command == "list":
                out = []
                for name in await target.names():
                    m = Manifest.parse(name, (await target.store.get(f"{name}{MANIFEST}")).decode())
                    out.append({"backup": name, "created": m.created, "version": m.version,
                                "alembic_revision": m.alembic_revision, "workspaces": m.workspaces})  # fmt: skip
                return {"target": target.where, "backups": out}
            if args.command == "fetch":
                m = await fetch(settings, target, args.name, Path(args.into), ignore_keys=args.ignore_keys)
                return {"backup": m.name, "checked": sorted(m.files), "into": str(args.into)}
            with tempfile.TemporaryDirectory(prefix="ac-restore-") as tmp:
                m = await fetch(settings, target, args.name, Path(tmp), ignore_keys=args.ignore_keys)
                if args.command == "check":
                    return {"backup": m.name, "checked": sorted(m.files), "version": m.version,
                            "alembic_revision": m.alembic_revision, "ok": True}  # fmt: skip
                _confirm(args)
                await wait_idle(url, args.wait_idle)
                manifest, dump, ws = _files(Path(tmp))
                await asyncio.to_thread(restore_database, url, manifest, dump)
                await finish(url)
                db = Database(url)
                try:
                    done = await restore_workspaces(settings, db, manifest, ws)
                finally:
                    await db.dispose()
                return {"backup": m.name, "restored": True, **done}
        finally:
            await target.aclose()
    _confirm(args)
    manifest, dump, ws = _files(Path(args.dir))
    if args.command == "database":
        await wait_idle(url, args.wait_idle)
        await asyncio.to_thread(restore_database, url, manifest, dump)
        return {"database": "restored", "backup": manifest.created}
    db = Database(url)
    try:
        return await restore_workspaces(settings, db, manifest, ws)
    finally:
        await db.dispose()


def _confirm(args: argparse.Namespace) -> None:
    if not args.yes:
        raise Refused("a restore replaces the database (and the workspaces): add --yes once the API is stopped")


def main(argv: list[str] | None = None) -> int:
    from agentcanvas.log import configure_logging

    parser = argparse.ArgumentParser(
        prog="python -m agentcanvas.ops.restore", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )  # fmt: skip
    parser.add_argument("command", choices=["list", "check", "fetch", "run", "database", "workspaces"])
    parser.add_argument("--from", dest="name", default="latest", help="a backup's name, or latest")
    parser.add_argument("--source", help="fs:<folder> or s3 (default AGENTCANVAS_BACKUP_TARGET)")
    parser.add_argument("--into", default="./restore", help="fetch: the folder the checked files go to")
    parser.add_argument("--dir", default="./restore", help="database, workspaces: a folder fetch filled")
    parser.add_argument("--ignore-keys", action="store_true", help="restore although this server lacks a key")
    parser.add_argument("--wait-idle", type=float, default=0, help="seconds to wait for other sessions to end")
    parser.add_argument("--yes", action="store_true", help="the API and workers are stopped: replace the data")
    args = parser.parse_args(argv)
    configure_logging(json=os.getenv("AGENTCANVAS_LOG_JSON", "").lower() in ("1", "true", "yes", "on"))
    try:
        out = asyncio.run(command(Settings(), args))
    except Refused as exc:
        print(f"restore refused, nothing was changed: {exc}", file=sys.stderr)
        return 2
    except (BackupError, blob.BlobError, OSError) as exc:
        print(f"restore failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
