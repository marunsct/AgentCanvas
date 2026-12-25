"""Move attached files and export archives between the database and the blob store (OPS-5a):

    python -m agentcanvas.storage.migrate --status   # where the bytes are now
    python -m agentcanvas.storage.migrate            # database -> the store AGENTCANVAS_BLOB_STORE names
    python -m agentcanvas.storage.migrate --to-db    # the store -> the database (before going back to `db`)
    python -m agentcanvas.storage.migrate --workspaces   # the workspaces folder -> the store (before switching to
                                                         # AGENTCANVAS_WORKSPACE_STORAGE=object)

Reads the same settings as the API. Safe to run while the API serves (each row changes in its own short
transaction, after its blob was written and read back) and to repeat (rows already moved are skipped). Exits 1 when
a row could not be moved; each such row is named and left where it was.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path

from agentcanvas.db.session import Database
from agentcanvas.log import configure_logging
from agentcanvas.settings import Settings
from agentcanvas.storage import blob, rows


async def run(
    settings: Settings, *, status: bool, to_db: bool, batch: int, workspaces: bool = False
) -> dict[str, object]:
    store = None
    db = Database(settings.database_url)
    try:
        if status:
            return {"store": settings.blob_store, **await rows.where_bytes_are(db)}
        store = blob.from_settings(settings)
        if store is None:
            raise SystemExit("AGENTCANVAS_BLOB_STORE is db: set it to fs or s3 (and its settings) first")
        if workspaces:
            return await publish_workspaces(db, store, settings.workspaces_dir)
        moved = await (rows.to_db if to_db else rows.to_store)(db, store, batch=batch)
        return {"direction": "to database" if to_db else f"to {store.describe()}", "files": moved.files,
                "export_parts": moved.parts, "bytes": moved.bytes, "problems": moved.problems}  # fmt: skip
    finally:
        if store is not None:
            await store.aclose()
        await db.dispose()


async def publish_workspaces(db: Database, store: blob.BlobStore, workspaces_dir: str) -> dict[str, object]:
    """Each project's workspace in the folder, as its published bundle (OPS-5b): run once, with the volume still
    mounted, before the servers switch to AGENTCANVAS_WORKSPACE_STORAGE=object. A workspace already published at the
    same commit is skipped; a folder that is no project's is named and left."""
    from sqlalchemy import select

    from agentcanvas.db.models import Project
    from agentcanvas.workspace.remote import WorkspaceSync

    sync = WorkspaceSync(db, store, workspaces_dir)
    async with db.sessionmaker() as s:
        ids = set((await s.scalars(select(Project.id))).all())
    published, problems = 0, []
    root = Path(workspaces_dir)
    for path in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        if path.name not in ids:
            problems.append(f"{path.name}: no project has this id")
            continue
        try:
            if await sync.publish_local(path.name):
                published += 1
        except Exception as exc:  # noqa: BLE001 - named, and the others still go
            problems.append(f"{path.name}: {exc}")
    return {"direction": f"workspaces to {store.describe()}", "workspaces": published, "problems": problems}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m agentcanvas.storage.migrate", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )  # fmt: skip
    parser.add_argument("--status", action="store_true", help="only count where the bytes are")
    parser.add_argument("--to-db", action="store_true", help="bring the bytes back from the store into the database")
    parser.add_argument("--workspaces", action="store_true", help="publish the workspaces folder to the store")
    parser.add_argument("--batch", type=int, default=50, help="rows read at a time (default 50)")
    args = parser.parse_args(argv)
    configure_logging(json=os.getenv("AGENTCANVAS_LOG_JSON", "").lower() in ("1", "true", "yes", "on"))
    out = asyncio.run(
        run(Settings(), status=args.status, to_db=args.to_db, batch=max(1, args.batch), workspaces=args.workspaces)
    )
    print(json.dumps(out, indent=2))
    return 1 if out.get("problems") else 0


if __name__ == "__main__":
    raise SystemExit(main())
