"""What a restore or a failover may have left behind: does everything the database names still exist?

    python -m agentcanvas.ops.verify            # a table of what is missing; exits 1 when something is
    python -m agentcanvas.ops.verify --json     # all of it, as JSON

The database, the workspaces and the blob store come back separately (a backup holds no blobs; a replicated bucket may
be minutes behind the database), so the database can name what is not there:

- **code**: the versions that are live (deployments switched on, and the candidates of their rollouts) and use workspace
  code, whose commit is not in the project's workspace history. Every run of them is refused ("Workspace code
  missing") until the workflow is published again or the workspace comes back with its history;
- **blobs**: the attached files, archived runs, gallery packs, export parts and published workspaces (object storage)
  that a row names and the blob store does not have. A row's key and the store's list are read in the same order side by
  side, so this takes little memory whatever their number.

It changes nothing. A restore (`ops/restore.py`) runs it at its end and prints what it found; the doctor runs the code
part. It reads every organisation's rows: connect it as the API does, or as the database's owner.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import time
from collections import defaultdict
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import collate, or_, select

from agentcanvas.db.models import (
    Deployment,
    DeploymentRollout,
    GalleryItem,
    OrgExportPart,
    Project,
    Run,
    StoredFile,
    WorkflowRow,
    WorkflowVersion,
)
from agentcanvas.settings import Settings
from agentcanvas.storage import blob
from agentcanvas.workspace import remote, versions

SHOWN = 20  # of each kind, in the table
PAGE = 2000


@dataclass
class LiveVersion:
    """A deployment that serves (or tries out, in a rollout) a version whose workspace commit is gone."""

    project_id: str
    workflow_id: str
    workflow: str
    environment: str
    version: str
    deployment_id: str
    commit: str

    def __str__(self) -> str:
        return (f"{self.workflow} {self.version} in {self.environment} (project {self.project_id}, workflow "
                f"{self.workflow_id}, commit {self.commit[:12] or 'none'})")  # fmt: skip


@dataclass
class CodeReport:
    live: int = 0  # live versions that name a commit of their own
    missing: list[LiveVersion] = field(default_factory=list)
    unchecked: list[str] = field(default_factory=list)  # projects there was no time for, or whose store did not answer


@dataclass
class BlobReport:
    named: int = 0  # rows that name a blob
    missing: list[str] = field(default_factory=list)  # their keys


# ---------------------------------------------------------------------------------------------------- code ----
async def missing_code(
    db: Any, settings: Settings, store: blob.BlobStore | None = None, budget_s: float | None = None
) -> CodeReport:
    """The live versions whose commit the workspace's history does not have. `store`: with object workspaces, where a
    project's history is fetched from when this server's copy lacks the commit. `budget_s`: stop looking after it."""
    until = None if budget_s is None else time.monotonic() + budget_s
    version = WorkflowVersion.id
    served = or_(Deployment.version_id == version, DeploymentRollout.candidate_version_id == version)
    q = (
        select(WorkflowRow.project_id, WorkflowRow.id, WorkflowRow.name, Deployment.environment, Deployment.id,
               WorkflowVersion.id, WorkflowVersion.semver, WorkflowVersion.workspace_commit)
        .select_from(Deployment)
        .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
        .outerjoin(DeploymentRollout, (DeploymentRollout.deployment_id == Deployment.id)
                   & DeploymentRollout.status.in_(("pending", "active")))
        .join(WorkflowVersion, served)
        .where(Deployment.active.is_(True), WorkflowVersion.code_pinned.is_(True))
        .order_by(WorkflowRow.project_id, WorkflowRow.id, Deployment.environment)
    )  # fmt: skip
    out = CodeReport()
    projects: dict[str, list[tuple[str, LiveVersion]]] = defaultdict(list)
    async with db.sessionmaker() as s:
        for project_id, wf, name, env, dep, version_id, semver, commit in (await s.execute(q)).all():
            live = LiveVersion(project_id, wf, name, env, semver, dep, commit or "")
            projects[project_id].append((version_id, live))
        heads: dict[str, str | None] = {}
        if settings.workspace_storage == "object":
            named = await s.execute(select(Project.id, Project.workspace_head).where(Project.id.in_(projects)))
            heads = {row[0]: row[1] for row in named.all()}
    for project_id, found in projects.items():
        if until is not None and time.monotonic() > until:
            out.unchecked.append(project_id)
            continue
        repo = Path(settings.workspaces_dir) / project_id
        gone = await asyncio.to_thread(_gone, repo, {v.commit for _, v in found})
        if gone and (head := heads.get(project_id)) and store is not None:  # this server's copy may only be behind
            try:
                gone = await _gone_from_bundle(store, project_id, head, gone)
            except blob.BlobMissing:
                pass  # the published workspace itself is not in the store
            except (blob.BlobError, RuntimeError, OSError):
                out.unchecked.append(project_id)
                continue
        # a version that uses no workspace code runs all the same: what its workflow holds is read only when needed
        uses = await _using_code(db, [v for v, live in found if live.commit in gone])
        out.live += len(found)
        out.missing += [live for v, live in found if live.commit in gone and v in uses]
    return out


def _gone(repo: Path, commits: set[str]) -> set[str]:
    return {c for c in commits if not versions.has_commit(repo, c)}


async def _gone_from_bundle(store: blob.BlobStore, project_id: str, head: str, commits: set[str]) -> set[str]:
    data = await store.get(remote.bundle_key(project_id, head))

    def look() -> set[str]:
        with tempfile.TemporaryDirectory(prefix="ac-verify-") as tmp:
            remote.apply_bundle(Path(tmp) / "w", data, head)
            return _gone(Path(tmp) / "w", commits)

    return await asyncio.to_thread(look)


async def _using_code(db: Any, version_ids: list[str]) -> set[str]:
    using = set()
    async with db.sessionmaker() as s:
        for version_id in version_ids:
            if versions.uses_code(await s.scalar(select(WorkflowVersion.ir).where(WorkflowVersion.id == version_id))):
                using.add(version_id)
    return using


# --------------------------------------------------------------------------------------------------- blobs ----
KINDS: dict[str, tuple[str, Any]] = {  # what it is called here -> the prefix of its keys, the column that names them
    "attached files": ("files/", StoredFile.blob_key),
    "archived runs": ("runs/", Run.archive_key),
    "gallery packs": ("gallery/", GalleryItem.blob_key),
    "export parts": ("exports/", OrgExportPart.blob_key),
}
WORKSPACES = "published workspaces"


async def _named(db: Any, column: Any) -> AsyncIterator[str]:
    """The keys rows name, in the order of their bytes (the store's own order)."""
    by = collate(column, "C") if db.is_postgres else column
    q = select(column).where(column.is_not(None)).order_by(by).execution_options(yield_per=PAGE)
    # a connection, not a session: a session's is given back when the same task opens another (db/held.py), and the
    # cursor would go with it
    async with db.engine.connect() as conn:
        async for key in await conn.stream_scalars(q):
            yield key


async def _absent(named: AsyncIterator[str], store: blob.BlobStore, prefix: str) -> BlobReport:
    """Both in the same order: the keys named that the store's list passes by."""
    out = BlobReport()
    listed: AsyncIterator[blob.BlobInfo] | None = None
    at: str | None = ""
    async for key in named:  # the rows are read first: a blob is always written before its row
        out.named += 1
        listed = listed or store.list(prefix)
        while at is not None and at < key:
            found = await anext(listed, None)
            at = None if found is None else found.key
        if at != key:
            out.missing.append(key)
    return out


async def missing_blobs(db: Any, settings: Settings, store: blob.BlobStore | None) -> dict[str, BlobReport]:
    """For each kind of blob, how many rows name one and which of those the store does not have."""
    out: dict[str, BlobReport] = {}
    for kind, (prefix, column) in KINDS.items():
        if store is None:  # rows name blobs, but the server's settings name no store: none can be read
            out[kind] = BlobReport()
            async for key in _named(db, column):
                out[kind].named += 1
                out[kind].missing.append(key)
            continue
        report = await _absent(_named(db, column), store, prefix)
        # deleted while this looked (its row went first): not missing
        for at in range(0, len(report.missing), 500):
            batch = report.missing[at : at + 500]
            async with db.sessionmaker() as s:
                still = set((await s.scalars(select(column).where(column.in_(batch)))).all())
            report.missing[at : at + 500] = [k if k in still else "" for k in batch]
        report.missing = [k for k in report.missing if k]
        out[kind] = report
    if settings.workspace_storage == "object" and store is not None:
        async with db.sessionmaker() as s:
            q = select(Project.id, Project.workspace_head).where(Project.workspace_head.is_not(None))
            keys = sorted(remote.bundle_key(pid, head) for pid, head in (await s.execute(q)).all())

        async def each() -> AsyncIterator[str]:
            for key in keys:
                yield key

        out[WORKSPACES] = await _absent(each(), store, remote.PREFIX)
    return out


# -------------------------------------------------------------------------------------------------- report ----
@dataclass
class Report:
    code: CodeReport
    blobs: dict[str, BlobReport]

    @property
    def complete(self) -> bool:
        return not self.code.missing and not self.code.unchecked and not any(b.missing for b in self.blobs.values())

    def as_dict(self) -> dict[str, Any]:
        return {"complete": self.complete, "code": asdict(self.code),
                "blobs": {kind: asdict(b) for kind, b in self.blobs.items()}}  # fmt: skip

    def text(self) -> str:
        lines = [f"live versions: {self.code.live}, {len(self.code.missing)} without the workspace code they run"]
        lines += _some([str(v) for v in self.code.missing])
        if self.code.missing:
            lines.append("  their runs are refused: publish these workflows again, or bring back a workspace that has "
                         "the commits (docs/user-guide/disaster-recovery.md#after-a-restore)")  # fmt: skip
        if self.code.unchecked:
            lines.append(f"  not checked: {', '.join(self.code.unchecked)}")
        for kind, b in self.blobs.items():
            lines.append(f"{kind}: {b.named} in the blob store, {len(b.missing)} not there")
            lines += _some(b.missing)
        return "\n".join(lines)


def _some(found: list[str]) -> list[str]:
    more = [f"  … and {len(found) - SHOWN} more (--json has them all)"] if len(found) > SHOWN else []
    return [f"  {x}" for x in found[:SHOWN]] + more


async def check(db: Any, settings: Settings) -> Report:
    store = blob.from_settings(settings)
    try:
        return Report(await missing_code(db, settings, store), await missing_blobs(db, settings, store))
    finally:
        if store is not None:
            await store.aclose()


async def _run(settings: Settings) -> Report:
    from agentcanvas.db.session import Database

    db = Database(settings.database_url)
    try:
        return await check(db, settings)
    finally:
        await db.dispose()


def main(argv: list[str] | None = None) -> int:
    from agentcanvas.log import configure_logging

    parser = argparse.ArgumentParser(
        prog="python -m agentcanvas.ops.verify", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )  # fmt: skip
    parser.add_argument("--json", action="store_true", help="everything that is missing, as JSON")
    args = parser.parse_args(argv)
    configure_logging(json=os.getenv("AGENTCANVAS_LOG_JSON", "").lower() in ("1", "true", "yes", "on"))
    try:
        report = asyncio.run(_run(Settings()))
    except Exception as exc:  # noqa: BLE001 - no database, no store: say it, as the other commands do
        print(f"could not check: {type(exc).__name__}: {' '.join(str(exc).split())[:500]}", file=sys.stderr)
        return 2
    print(json.dumps(report.as_dict(), indent=2) if args.json else report.text())
    return 0 if report.complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
