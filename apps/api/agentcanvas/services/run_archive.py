"""Old runs' content out of the database (OPS-12).

A run's `events` (its steps, as the Run panel and the conversation tree replay them) and `recording` (its input,
every model reply and tool output, for replays and test cases) are most of what a busy installation's database holds,
and nobody reads them once a run is a few weeks old. With `AGENTCANVAS_RUN_ARCHIVE_DAYS` set and a blob store
(`AGENTCANVAS_BLOB_STORE` fs or s3), the retention job moves them, for each run that ended (success, error, cancelled)
that many days ago, into one blob per run and empties the two columns; `run.archive_key` names the blob and
`run.archived_at` says when. A run with neither gets `archived_at` only.

**The blob.** `runs/<organisation>/<yyyy>/<mm>/<run id>.jsonl.gz`: gzipped JSON lines, a header
(`{"v": 1, "run": ..., "org": ..., "events": <count or null>}`), then `{"recording": ...}` and one `{"event": ...}`
line per event. Each value is sealed as the columns seal it (`db/sealed.py`): encrypted with the organisation's data
key when its run content is encrypted (SEC-8), so moving it out of the database never makes it plain text. The key is
the same whoever writes it, so two servers archiving the same run write the same blob, and the row update is
conditional (`archived_at IS NULL`).

**Reading it back.** `hydrate` puts an archived run's events and recording back on loaded `Run` objects (as if read
from the row, nothing to save), and `content` does it for a query that selected the columns; the run's page, its
conversation tree, the run's events after it ended, replays and test cases from it, annotation, Copilot's look at a
run and a person's data export (GDPR) go through them. What only looks at recent runs (online evaluation, go-live
checks, run search's indexing, a summary's earlier turns) sees an archived run as one without a recording. A blob that
cannot be read is a 503 (the store is down), never an empty run.

**Deleting it.** Deleting the run (retention, a conversation or project deleted, a person's erasure) deletes its
blob after the commit where the code knows the keys (`delete_thread_rows`), and the daily orphan sweep
(storage/rows.py) removes the rest. Backups do not hold the blob store: replicate the bucket
(docs/user-guide/disaster-recovery.md).
"""

from __future__ import annotations

import gzip
import json
import time
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from prometheus_client import Counter
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import attributes

from agentcanvas.db import sealed
from agentcanvas.db.models import Project, Run, Thread, WorkflowRow
from agentcanvas.errors import Unavailable
from agentcanvas.log import get_logger
from agentcanvas.security import run_content
from agentcanvas.storage import blob

log = get_logger(__name__)

PREFIX = "runs/"
FORMAT = 1
ENDED = ("success", "error", "cancelled")  # an interrupted run may still be answered: its row keeps changing
BATCH = 200
ARCHIVED = Counter("agentcanvas_runs_archived_total", "Runs whose events and recording moved to the blob store")


def key_for(org_id: str, run_id: str, ended_at: datetime) -> str:
    return f"{PREFIX}{org_id}/{ended_at:%Y/%m}/{run_id}.jsonl.gz"


def pack(run_id: str, org_id: str, events: list[Any] | None, recording: Any) -> bytes:
    """The blob of a run's content, each value sealed for `org_id` when its run content is encrypted."""
    with run_content.as_org(org_id):
        lines = [{"v": FORMAT, "run": run_id, "org": org_id, "events": None if events is None else len(events)}]
        lines.append({"recording": sealed.seal_json(recording, "run_archive")})
        lines += [{"event": sealed.seal_json(e, "run_archive")} for e in events or []]
    body = "\n".join(json.dumps(line, separators=(",", ":"), default=str) for line in lines) + "\n"
    return gzip.compress(body.encode(), compresslevel=6)


def _lines(data: bytes) -> list[dict[str, Any]]:
    lines = [json.loads(line) for line in gzip.decompress(data).decode().splitlines() if line.strip()]
    if not lines or lines[0].get("v") != FORMAT:
        raise ValueError("not a run archive this version can read")
    return lines


def _open(lines: list[dict[str, Any]]) -> tuple[list[Any] | None, Any]:
    events, recording = [], None
    for line in lines[1:]:
        if "event" in line:
            events.append(sealed.open_json(line["event"]))
        elif "recording" in line:
            recording = sealed.open_json(line["recording"])
    return (None if lines[0].get("events") is None else events), recording


def unpack(data: bytes) -> tuple[dict[str, Any], list[Any] | None, Any]:
    """(header, events, recording) of a blob `pack` wrote, opened (KeyUnavailable when the key is not at hand)."""
    lines = _lines(data)
    return lines[0], *_open(lines)


async def load(key: str) -> tuple[list[Any] | None, Any]:
    """(events, recording) of an archived run. Unavailable (503) when the blob store cannot give them."""
    try:
        lines = _lines(await blob.read(blob.current(), key, None, f"archived run '{key}'"))
    except (blob.BlobError, OSError, ValueError) as exc:
        log.warning("run_archive.unreadable", key=key, error=str(exc))
        raise Unavailable("this run's content is archived in the blob store, which cannot be read now") from exc
    await run_content.ready(lines[0].get("org"))  # its key at hand before an encrypted value is opened
    return _open(lines)


async def hydrate(runs: Iterable[Run]) -> None:
    """Put archived runs' events and recording back on the loaded objects, as if read from their rows (nothing to
    save: the session does not see a change)."""
    for run in runs:
        if run is None or not run.archive_key:
            continue
        events, recording = await load(run.archive_key)
        attributes.set_committed_value(run, "events", events)
        attributes.set_committed_value(run, "recording", recording)


async def get_run(session: AsyncSession, run_id: str, options: Iterable[Any] = ()) -> Run | None:
    """`session.get(Run, ...)` with an archived run's content read back."""
    run = await session.get(Run, run_id, options=list(options))
    if run is not None:
        await hydrate([run])
    return run


async def content(archive_key: str | None, events: Any, recording: Any) -> tuple[Any, Any]:
    """(events, recording) for a query that selected the columns: from the blob when the run is archived."""
    if not archive_key:
        return events, recording
    return await load(archive_key)


# --------------------------------------------------------------------------------------------- the job ----
async def archive_runs(db: Any, store: blob.BlobStore, now: datetime, days: int, budget_s: float) -> int:
    """Move the content of runs that ended more than `days` ago to `store`, oldest first, within `budget_s`; the rest
    waits for the next tick. Returns how many runs were archived."""
    cutoff, until, done = now - timedelta(days=days), time.monotonic() + budget_s, 0
    while time.monotonic() < until:
        async with db.sessionmaker() as s:
            batch = (
                await s.execute(
                    select(Run.id, Run.ended_at, Project.org_id)
                    .join(Thread, Thread.id == Run.thread_id)
                    .join(WorkflowRow, WorkflowRow.id == Thread.workflow_id)
                    .join(Project, Project.id == WorkflowRow.project_id)
                    .where(Run.archived_at.is_(None), Run.ended_at.is_not(None), Run.ended_at < cutoff)
                    .where(Run.status.in_(ENDED))
                    .order_by(Run.ended_at, Run.id)
                    .limit(BATCH)
                )
            ).all()
        for run_id, ended_at, org_id in batch:
            if time.monotonic() >= until:
                break
            try:
                done += await archive_one(db, store, run_id, org_id, ended_at, now)
            except Exception:  # one run's key or blob failing never stops the others; it is tried next tick
                log.warning("run_archive.failed", run_id=run_id, exc_info=True)
        if len(batch) < BATCH:
            break
    if done:
        ARCHIVED.inc(done)
        log.info("run_archive.archived", runs=done, days=days)
    return done


async def archive_one(
    db: Any, store: blob.BlobStore, run_id: str, org_id: str, ended_at: datetime, now: datetime
) -> int:
    """Archive one run (1), or mark one with nothing to move (0). The blob is written before the row changes, and the
    row only if no other server got there first; a blob whose row went meanwhile is the sweep's."""
    async with run_content.for_org(org_id), db.sessionmaker() as s:
        row = (await s.execute(select(Run.events, Run.recording).where(Run.id == run_id))).first()
        if row is None:
            return 0
        events, recording = row
        still = (Run.id == run_id, Run.archived_at.is_(None))
        if events is None and recording is None:
            await s.execute(update(Run).where(*still).values(archived_at=now))
            await s.commit()
            return 0
        key = key_for(org_id, run_id, ended_at)
        await store.put(key, pack(run_id, org_id, events, recording))
        moved = await s.execute(
            update(Run).where(*still).values(archive_key=key, archived_at=now, events=None, recording=None)
        )
        await s.commit()
        return 1 if moved.rowcount else 0  # type: ignore[attr-defined]


async def named(db: Any, keys: list[str]) -> set[str]:
    """Of `keys`, those a run still names (the orphan sweep keeps them)."""
    async with db.sessionmaker() as s:
        return {k for k in (await s.scalars(select(Run.archive_key).where(Run.archive_key.in_(keys)))).all() if k}
