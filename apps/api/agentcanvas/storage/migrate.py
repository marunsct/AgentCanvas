"""Move attached files and export archives between the database and the blob store (OPS-5a):

    python -m agentcanvas.storage.migrate --status   # where the bytes are now
    python -m agentcanvas.storage.migrate            # database -> the store AGENTCANVAS_BLOB_STORE names
    python -m agentcanvas.storage.migrate --to-db    # the store -> the database (before going back to `db`)

Reads the same settings as the API. Safe to run while the API serves (each row changes in its own short
transaction, after its blob was written and read back) and to repeat (rows already moved are skipped). Exits 1 when
a row could not be moved; each such row is named and left where it was.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os

from agentcanvas.db.session import Database
from agentcanvas.log import configure_logging
from agentcanvas.settings import Settings
from agentcanvas.storage import blob, rows


async def run(settings: Settings, *, status: bool, to_db: bool, batch: int) -> dict[str, object]:
    store = None
    db = Database(settings.database_url)
    try:
        if status:
            return {"store": settings.blob_store, **await rows.where_bytes_are(db)}
        store = blob.from_settings(settings)
        if store is None:
            raise SystemExit("AGENTCANVAS_BLOB_STORE is db: set it to fs or s3 (and its settings) first")
        moved = await (rows.to_db if to_db else rows.to_store)(db, store, batch=batch)
        return {"direction": "to database" if to_db else f"to {store.describe()}", "files": moved.files,
                "export_parts": moved.parts, "bytes": moved.bytes, "problems": moved.problems}  # fmt: skip
    finally:
        if store is not None:
            await store.aclose()
        await db.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m agentcanvas.storage.migrate", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )  # fmt: skip
    parser.add_argument("--status", action="store_true", help="only count where the bytes are")
    parser.add_argument("--to-db", action="store_true", help="bring the bytes back from the store into the database")
    parser.add_argument("--batch", type=int, default=50, help="rows read at a time (default 50)")
    args = parser.parse_args(argv)
    configure_logging(json=os.getenv("AGENTCANVAS_LOG_JSON", "").lower() in ("1", "true", "yes", "on"))
    out = asyncio.run(run(Settings(), status=args.status, to_db=args.to_db, batch=max(1, args.batch)))
    print(json.dumps(out, indent=2))
    return 1 if out.get("problems") else 0


if __name__ == "__main__":
    raise SystemExit(main())
