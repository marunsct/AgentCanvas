"""Bulk runs (HELP-7): a spreadsheet of inputs run through an app, one run a row.

A member opens an app (HELP-6), uploads a CSV file or an Excel workbook (`services/workbooks.py`) and says which
column fills which of the form's fields (columns named like a field fill it by themselves). Every row becomes the
input of one run of the app's deployment, started the way the app starts one (`Runner.start`, origin `app`, the member
as its end user `app:<deployment>:<user>`), so the organisation's policies and holds, the deployment's guards and
limits, and each end user's limits hold for every row (AIQ-01, AIQ-09). The file itself is not kept: each row's input
is, beside the row, until the batch is deleted.

The batch job (`BatchJob`) starts the rows, at most `concurrency` of a batch at once (a person may pick fewer than the
server's AGENTCANVAS_BATCH_CONCURRENCY), so one long file does not take every run slot of the organisation. It runs
where runs run (AGENTCANVAS_ROLE all or worker): a round when one of its rows' runs ends, so the next row starts at
once, and every `interval_s` whatever happens (rows another server ran, a limit that is over). Each round one server
claims a batch for a short lease, so two servers never start the same row. A row's conversation id is chosen before its
run starts: a server that stops in between leaves a row another server finds again (a run on that conversation: it
started; none: it starts again).

A row that hits a limit (the deployment's calls a minute, the end user's runs a day, a spending cap) or a hold waits
with the rest of the batch until the limit allows it, and the batch says why. A row refused for any other reason (a
policy, an input the guards stop) did not start, and says why. A row's outcome is its run's: the latest run on its
conversation, so an approval decided later or a run continued after a restart counts. The batch is done once every
row has started and none is still running; rows waiting for an approval wait in the Inbox like any run's.

Stopping a batch starts no more rows and stops the rows still running; rows waiting for an approval stay in the
Inbox, where their approvers can reject them.

**Failed rows again** (`BatchService.retry`), in the same batch once it has ended, so its results file has every row
once: the row goes back in the queue and gets a new conversation, with the deployment's version of now. A row whose
run never started did nothing, so it is safe to repeat. One whose run failed may have sent or written something in the
steps before the error, which nobody can tell from here: it is only repeated when the person says so
(`repeat_started`).
"""

from __future__ import annotations

import asyncio
import contextlib
import csv
import io
import json
import re
import time
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import reduce
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import TimeoutError as NoConnection
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n, observability, schema_check
from agentcanvas.db.models import BatchItem, BatchRun, Deployment, DeploymentApp, Membership, Run, WorkflowRow
from agentcanvas.errors import Conflict, DomainError, InvalidInput, NotFound, TooManyRequests, Unavailable
from agentcanvas.ids import new_id
from agentcanvas.ir.contract import contract
from agentcanvas.ir.files import file_refs
from agentcanvas.ir.models import Workflow
from agentcanvas.log import get_logger
from agentcanvas.runtime.runner import NEVER_STARTED
from agentcanvas.security import run_content
from agentcanvas.services import rollout, workbooks
from agentcanvas.services.apps import end_user, form_shape, pinned, read_from_input, result_of
from agentcanvas.services.experiments import context_for
from agentcanvas.services.forms import left_empty
from agentcanvas.services.run_hold import RunsHeld

log = get_logger(__name__)

MAX_OPEN = 5  # batches one person may have running on one app at once
MAX_PROBLEMS = 20
LEASE_S = 30.0  # how long a server holds a batch while it starts its rows
MIN_PAUSE_S = 0.05  # between two rounds, however quickly rows end
RETRY_S = 60  # a hold or a limit without its own retry time: look again after this
MAX_PREVIEW = 3
MAX_CELL = 20_000  # characters in one cell
CHECK_S = 10.0  # checking all of a file's cells against the form's fields
DELIMITERS = (",", ";", "\t")
# what a row shows as its state, and the word its results file uses
WORDS = {
    "queued": "not started yet", "running": "running", "waiting": "waiting for approval", "success": "done",
    "error": "failed", "cancelled": "stopped",
}  # fmt: skip
STOPPED = "Stopped: rows not started yet will not run."
# a cell a spreadsheet would read as a formula: shown as text (CSV injection; the results hold AI-written text)
_FORMULA = re.compile(r"^[=+\-@\t\r]")


# ------------------------------------------------------------------------------------- the file ----
@dataclass
class Sheet:
    columns: list[str]
    rows: list[dict[str, str]]
    sheets: list[str] = field(default_factory=list)  # a workbook's, by name
    sheet: str | None = None  # the one read


def read_table(data: bytes, max_rows: int, sheet: str | None = None) -> Sheet:
    """The columns and rows of an uploaded file, a CSV file or an Excel workbook as its content says (`sheet`: which of
    the workbook's, else its first)."""
    if not workbooks.is_workbook(data):
        return read_csv(data, max_rows)
    rows, sheets, read = workbooks.read(data, sheet, max_rows)
    if not rows:
        raise InvalidInput(i18n.said("bulk.emptySheet", sheet=read))
    table = _table(iter(rows), max_rows)
    return Sheet(table.columns, table.rows, sheets=sheets, sheet=read)


def read_csv(data: bytes, max_rows: int) -> Sheet:
    """The file's columns and rows: UTF-8 (with or without Excel's byte-order mark), else Windows-1252 as Excel writes
    it; comma, semicolon or tab between cells (as the first line shows). Empty rows are skipped. 422 for a file that
    is no table, has a column named twice or more than `max_rows` rows."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    if "\x00" in text:
        raise InvalidInput(i18n.said("bulk.notCsv"))
    first = text.split("\n", 1)[0]
    delimiter = max(DELIMITERS, key=first.count) if any(d in first for d in DELIMITERS) else ","
    csv.field_size_limit(max(csv.field_size_limit(), len(text) + 1))  # only ever raised (the limit is global)
    try:
        return _table(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), max_rows)
    except csv.Error as exc:
        raise InvalidInput(i18n.said("bulk.badCsv", why=str(exc))) from None


def _table(lines: Iterator[list[str]], max_rows: int) -> Sheet:
    header = next(lines, None)
    if not header or not any(c.strip() for c in header):
        raise InvalidInput(i18n.said("bulk.emptyFile"))
    columns = [c.strip() for c in header]
    if dup := sorted({c for c in columns if c and columns.count(c) > 1}):
        raise InvalidInput(i18n.said("bulk.sameColumn", names=", ".join(repr(c) for c in dup)))
    rows: list[dict[str, str]] = []
    for cells in lines:
        if not any(c.strip() for c in cells):
            continue
        if len(rows) >= max_rows:
            raise InvalidInput(i18n.said("bulk.manyRows", n=max_rows))
        rows.append({c: (cells[i] if i < len(cells) else "") for i, c in enumerate(columns) if c})
    if not rows:
        raise InvalidInput(i18n.said("bulk.noRows"))
    return Sheet(columns=[c for c in columns if c], rows=rows)


def _norm(name: str) -> str:
    return re.sub(r"[\s_\-]+", "", name).lower()


def suggest(wf: Workflow, columns: list[str]) -> dict[str, str]:
    """Which column fills which field when nobody said: a column named like the field (case, spaces, dashes and
    underscores aside)."""
    by_norm = {_norm(c): c for c in columns}
    return {f.name: by_norm[_norm(f.name)] for f in form_shape(wf).fields if _norm(f.name) in by_norm}


def _coerce(cell: str, schema: dict[str, Any]) -> Any:
    """A cell as its field's type: text stays text; a number, true/false or JSON is read as one (left as text when
    it is not, for the check to say so)."""
    kind = schema.get("type")
    if kind in (None, "string") or (isinstance(kind, list) and "string" in kind):
        return cell
    raw = cell.strip()
    if kind == "boolean" and raw.lower() in ("yes", "no", "true", "false", "1", "0"):
        return raw.lower() in ("yes", "true", "1")
    try:
        return json.loads(raw)
    except ValueError:
        return cell


def inputs(wf: Workflow, sheet: Sheet, mapping: dict[str, str]) -> list[dict[str, Any]]:
    """Each row's run input: the mapped cells, each as its field's type, checked against the workflow's input
    contract. An empty cell is an empty value where a block reads the field, else it fills nothing. 422 listing the
    first problems, by row (the file's first row after its header is row 1)."""
    fields = {f.name for f in form_shape(wf).fields}
    if bad := sorted(set(mapping) - fields):
        names = ", ".join(repr(b) for b in bad)
        raise InvalidInput(i18n.said("bulk.noField", names=names, fields=", ".join(sorted(fields))))
    if missing := sorted({c for c in mapping.values() if c not in sheet.columns}):
        raise InvalidInput(i18n.said("bulk.noColumn", names=", ".join(repr(c) for c in missing)))
    if not mapping:
        raise InvalidInput(i18n.said("bulk.noMapping"))
    schemas = contract(wf).input
    until = time.monotonic() + CHECK_S
    out: list[dict[str, Any]] = []
    problems: list[i18n.Said] = []
    for n, row in enumerate(sheet.rows, start=1):
        given: dict[str, Any] = {}
        for name, column in mapping.items():
            cell = row.get(column, "")
            if cell == "":
                continue
            if len(cell) > MAX_CELL:
                problems.append(i18n.said("bulk.row.long", row=n, column=column, n=MAX_CELL))
                continue
            value = _coerce(cell, schemas.get(name, {}))
            if errors := schema_check.errors(schemas.get(name, {}), value, until=until):
                problems.append(i18n.said("bulk.row.wrong", row=n, column=column, field=name, why=errors[0].message))
            given[name] = value
        if not given:
            problems.append(i18n.said("bulk.row.empty", row=n))
        out.append(given)
        if len(problems) >= MAX_PROBLEMS:
            break
    if problems:
        some = problems[:MAX_PROBLEMS]
        raise InvalidInput(reduce(lambda a, b: i18n.said("bulk.and", a=a, b=b), some), problems=some)
    needed = read_from_input(wf) & set(mapping)
    return [left_empty([c for c in wf.state.channels if c.name in needed], given) for given in out]


class BatchPreview(BaseModel):
    columns: list[str]
    rows: int = Field(description="how many runs the file makes")
    sample: list[dict[str, str]] = Field(description="its first rows, as read")
    fields: list[str] = Field(description="the app's form fields a column may fill")
    mapping: dict[str, str] = Field(description="field -> column: the columns named like a field")
    sheets: list[str] = Field(default_factory=list, description="an Excel workbook's sheets, by name")
    sheet: str | None = Field(default=None, description="the sheet these rows are from (its first, or the one named)")


def preview(wf: Workflow, sheet: Sheet) -> BatchPreview:
    return BatchPreview(
        columns=sheet.columns, rows=len(sheet.rows), sample=sheet.rows[:MAX_PREVIEW],
        fields=[f.name for f in form_shape(wf).fields], mapping=suggest(wf, sheet.columns),
        sheets=sheet.sheets, sheet=sheet.sheet,
    )  # fmt: skip


# ------------------------------------------------------------------------------------ the rows ----
@dataclass
class Row:
    position: int
    state: str  # queued, running, waiting, success, error, cancelled
    input: dict[str, Any]
    run_id: str | None
    thread_id: str | None
    error: str | None
    output: dict[str, Any] | None = None

    @property
    def never_started(self) -> bool:
        """It failed and did nothing: refused before it had a run, or its server stopped before the run's first step."""
        return self.state == "error" and (self.run_id is None or self.error == NEVER_STARTED)


def _state(stored: str, run_status: str | None, run_error: str | None) -> str:
    if stored == "queued":
        return "queued"
    if stored in ("starting",):
        return "running"
    if stored == "cancelled":
        return "cancelled"
    if stored == "not_started":
        return "error"
    if run_status is None or run_status == "running":
        return "running"
    if run_status == "interrupted":  # stopped by a restart (an error kept): another server continues it
        return "running" if run_error is not None else "waiting"
    return run_status  # success, error, cancelled


def _latest(batch_id: str) -> Any:
    """The latest run of each of the batch's conversations (run ids sort by time)."""
    threads = select(BatchItem.thread_id).where(BatchItem.batch_id == batch_id, BatchItem.thread_id.is_not(None))
    return (
        select(Run.thread_id, func.max(Run.id).label("run_id"))
        .where(Run.thread_id.in_(threads))
        .group_by(Run.thread_id)
        .subquery()
    )


async def rows(
    s: AsyncSession, batch_id: str, *, after: int = 0, limit: int | None = None, with_output: bool = False
) -> list[Row]:
    """The batch's rows (from position `after` + 1, at most `limit`), each with its state."""
    latest = _latest(batch_id)
    cols: list[Any] = [
        BatchItem.position, BatchItem.status, BatchItem.input, BatchItem.thread_id, BatchItem.error, Run.id,
        Run.status, Run.error,
    ]  # fmt: skip
    if with_output:
        cols.append(Run.output)
    q = (
        select(*cols)
        .outerjoin(latest, latest.c.thread_id == BatchItem.thread_id)
        .outerjoin(Run, Run.id == latest.c.run_id)
        .where(BatchItem.batch_id == batch_id, BatchItem.position > after)
        .order_by(BatchItem.position)
    )
    if limit is not None:
        q = q.limit(limit)
    out = []
    for r in (await s.execute(q)).all():
        state = _state(r[1], r[6], r[7])
        error = r[4] if r[1] == "not_started" else (r[7] if state == "error" else None)
        out.append(
            Row(
                position=r[0], state=state, input=r[2] or {}, run_id=r[5], thread_id=r[3], error=error,
                output=(r[8] if with_output and state == "success" else None),
            )
        )  # fmt: skip
    return out


async def counts(s: AsyncSession, batch_id: str) -> tuple[dict[str, int], int]:
    """How many rows are in each state; and of those that failed, how many never started."""
    found = {k: 0 for k in WORDS}
    never = 0
    for r in await rows(s, batch_id):
        found[r.state] += 1
        never += r.never_started
    return found, never


async def in_flight(s: AsyncSession, batch_id: str) -> int:
    """Rows starting or running now (a row waiting for an approval holds no place): `_state` "running", counted by the
    database, since this is asked each time a row ends."""
    latest = _latest(batch_id)
    q = (
        select(func.count())
        .select_from(BatchItem)
        .outerjoin(latest, latest.c.thread_id == BatchItem.thread_id)
        .outerjoin(Run, Run.id == latest.c.run_id)
        .where(BatchItem.batch_id == batch_id, or_(
            BatchItem.status == "starting",
            and_(BatchItem.status == "started", or_(
                Run.status.is_(None), Run.status == "running",
                and_(Run.status == "interrupted", Run.error.is_not(None)))),
        ))
    )  # fmt: skip
    return await s.scalar(q) or 0


# --------------------------------------------------------------------------------- the results ----
def _text(value: Any) -> str:
    if value is None:
        return ""
    if refs := file_refs(value):
        return ", ".join(str(r.get("name") or r.get("id")) for r in refs)
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)


def _cell(value: Any) -> str:
    """A value in a CSV file: one a spreadsheet would run as a formula is written as text."""
    text = _text(value)
    return "'" + text if _FORMULA.match(text) else text


def results_table(wf: Workflow, layout: list[Any] | None, batch_rows: list[Row], fields: list[str]) -> list[list[Any]]:
    """The results file's lines: each row's number, state, input fields, the result's fields (as the app shows them)
    and what went wrong, under a header. A number or yes/no is itself, anything else text."""
    labels: list[tuple[str, str]] = []
    for r in batch_rows:  # the result's fields, in the app's order, as the rows have them
        for item in result_of(wf, layout, r.output):
            if (item.field, item.label) not in labels:
                labels.append((item.field, item.label))
    if not labels:
        labels = [(i.field, i.label) for i in result_of(wf, layout, dict.fromkeys(contract(wf).output, ""))]

    def own(value: Any) -> Any:
        return value if isinstance(value, bool | int | float) else _text(value)

    lines: list[list[Any]] = [["row", "status", *fields, *(label for _, label in labels), "error"]]
    for r in batch_rows:
        shown = {i.field: i.value for i in result_of(wf, layout, r.output)} if r.output else {}
        lines.append([r.position, WORDS[r.state], *(own(r.input.get(f)) for f in fields),
                      *(own(shown.get(f)) for f, _ in labels), own(r.error)])  # fmt: skip
    return lines


def results_csv(lines: list[list[Any]]) -> str:
    """The results as CSV."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    for line in lines:
        w.writerow([_cell(v) for v in line])
    return buf.getvalue()


def results_xlsx(lines: list[list[Any]]) -> bytes:
    """The results as an Excel workbook."""
    return workbooks.write(lines, "Results")


# -------------------------------------------------------------------------------- the requests ----
class BatchService:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def create(
        self, dep: Deployment, org_id: str, user_id: str, name: str, values: list[dict[str, Any]],
        mapping: dict[str, str], concurrency: int,
    ) -> BatchRun:  # fmt: skip
        """A new batch of `values` (one run input a row), running from now on. Commits."""
        await self._room(dep.id, user_id)
        batch = BatchRun(
            id=new_id("bat"), deployment_id=dep.id, org_id=org_id, created_by=user_id, name=name[:200],
            total=len(values), concurrency=concurrency, mapping=mapping,
        )  # fmt: skip
        self.s.add(batch)
        await self.s.flush()
        self.s.add_all(BatchItem(batch_id=batch.id, position=n, input=v) for n, v in enumerate(values, start=1))
        async with run_content.for_org(org_id):  # the rows' inputs are the organisation's run content (SEC-8)
            await self.s.flush()
        await self.s.commit()
        await self.s.refresh(batch)
        return batch

    async def _room(self, dep_id: str, user_id: str) -> None:
        q = select(func.count(BatchRun.id)).where(
            BatchRun.deployment_id == dep_id, BatchRun.created_by == user_id, BatchRun.status == "running"
        )
        if (await self.s.scalar(q) or 0) >= MAX_OPEN:
            raise TooManyRequests(i18n.said("bulk.tooMany", n=MAX_OPEN), retry_after=60)

    async def retry(self, batch: BatchRun, repeat_started: bool) -> tuple[int, int]:
        """Queue the failed rows of an ended batch again: those that never started and, with `repeat_started`, those
        whose run failed. Returns how many of each. Commits."""
        if batch.status == "running":
            raise Conflict(i18n.said("bulk.retryRunning"))
        failed = [r for r in await rows(self.s, batch.id) if r.state == "error"]
        fresh = [r.position for r in failed if r.never_started]
        started = [r.position for r in failed if not r.never_started]
        if not failed:
            raise Conflict(i18n.said("bulk.retryNone"))
        if not fresh and not repeat_started:
            raise Conflict(i18n.said("bulk.retryStarted", n=len(started)))
        await self._room(batch.deployment_id, batch.created_by)
        again = await self.s.execute(  # two clicks: one of them wins
            update(BatchRun)
            .where(BatchRun.id == batch.id, BatchRun.status != "running")
            .values(status="running", note=None, ended_at=None, not_before=None, lease_until=None)
        )
        if again.rowcount != 1:  # type: ignore[attr-defined]
            raise Conflict(i18n.said("bulk.retryRunning"))
        chosen = fresh + (started if repeat_started else [])
        for at in range(0, len(chosen), 500):
            await self.s.execute(
                update(BatchItem)
                .where(BatchItem.batch_id == batch.id, BatchItem.position.in_(chosen[at : at + 500]))
                .values(status="queued", thread_id=None, error=None, started_at=None)
            )
        await self.s.commit()
        await self.s.refresh(batch)
        return len(fresh), len(started) if repeat_started else 0

    async def own(self, dep_id: str, user_id: str, batch_id: str) -> BatchRun:
        """One of the person's batches of this app; another's, or another app's, is the same 404 as a missing one."""
        batch = await self.s.get(BatchRun, batch_id)
        if batch is None or batch.deployment_id != dep_id or batch.created_by != user_id:
            raise NotFound(i18n.said("bulk.notFound", id=batch_id))
        return batch

    async def list(
        self, *, project_id: str | None = None, dep_id: str | None = None, user_id: str | None = None,
        limit: int = 20, cursor: str | None = None,
    ) -> tuple[list[BatchRun], str | None]:  # fmt: skip
        """Batches (of a project's deployments, of one deployment, of one person), newest first (by id, which sorts
        by time), a page at a time."""
        q = select(BatchRun)
        if dep_id is not None:
            q = q.where(BatchRun.deployment_id == dep_id)
        if project_id is not None:
            q = (
                q.join(Deployment, Deployment.id == BatchRun.deployment_id)
                .join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
                .where(WorkflowRow.project_id == project_id)
            )
        if user_id is not None:
            q = q.where(BatchRun.created_by == user_id)
        if cursor:
            q = q.where(BatchRun.id < cursor)
        found = list((await self.s.scalars(q.order_by(BatchRun.id.desc()).limit(limit + 1))).all())
        if len(found) <= limit:
            return found, None
        return found[:limit], found[limit - 1].id

    async def cancel(self, batch: BatchRun, stop: Callable[[str], Awaitable[Any]], note: str = STOPPED) -> list[str]:
        """Start no more of its rows and stop those running (`stop(run_id)`); returns the runs asked to stop."""
        await self.s.execute(
            update(BatchRun)
            .where(BatchRun.id == batch.id, BatchRun.status == "running")
            .values(status="cancelled", note=note, ended_at=datetime.now(UTC), not_before=None)
        )
        await self.s.execute(
            update(BatchItem)
            .where(BatchItem.batch_id == batch.id, BatchItem.status == "queued")
            .values(status="cancelled")
        )
        await self.s.commit()
        running = [r.run_id for r in await rows(self.s, batch.id) if r.state == "running" and r.run_id]
        for run_id in running:
            await stop(run_id)
        await self.s.refresh(batch)
        return running


# ------------------------------------------------------------------------------- the batch job ----
Admit = Callable[[AsyncSession, Deployment, Workflow, str], Awaitable[None]]


class BatchJob:
    """Starts the rows of running batches, a few of each at a time (every server where runs run does it: each round,
    a batch is one server's for a short lease)."""

    def __init__(self, db: Any, runner: Any, admit: Admit, interval_s: float = 2.0, lease_s: float = LEASE_S):
        self.db, self.runner, self.admit = db, runner, admit
        self.interval_s, self.lease_s = interval_s, lease_s
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()

    def wake(self) -> None:
        """Look now, not at the next interval: a batch was made, or one of its rows ended."""
        self._wake.set()

    async def on_run_finished(self, h: Any, *_: Any) -> None:
        """Runner finish hook (its row is saved): a row ended or waits for a person: the next may start."""
        if h.origin == "app" and (h.labels or {}).get("batch"):
            self.wake()

    def start(self) -> None:
        observability.job_started("batch_runs")
        self._task = asyncio.create_task(self._loop(), name="batch-runs")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def _loop(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            self._wake.clear()  # before the round: what ends while it looks gets another
            began = loop.time()
            try:
                with observability.job_round("batch_runs"):
                    await self.tick()
            except Exception:
                log.exception("batch_runs.tick_failed")
            # rows that end together share a round, and rounds never take more than half the time
            pause = min(self.interval_s, max(MIN_PAUSE_S, loop.time() - began))
            await asyncio.sleep(pause)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), max(0.0, self.interval_s - pause))

    async def tick(self, now: datetime | None = None) -> int:
        """Start what the running batches have room for; returns how many rows started."""
        if self.runner.draining:
            return 0
        now = now or datetime.now(UTC)
        free = or_(BatchRun.lease_until.is_(None), BatchRun.lease_until < now)
        due = or_(BatchRun.not_before.is_(None), BatchRun.not_before <= now)
        async with self.db.sessionmaker() as s:
            q = select(BatchRun.id).where(BatchRun.status == "running", free, due).order_by(BatchRun.id).limit(50)
            ids = list((await s.scalars(q)).all())
        started = 0
        for batch_id in ids:
            async with self.db.sessionmaker() as s:
                claimed = await s.execute(  # one server a round: exactly one wins the conditional update
                    update(BatchRun)
                    .where(BatchRun.id == batch_id, BatchRun.status == "running", free)
                    .values(lease_until=now + timedelta(seconds=self.lease_s))
                )
                await s.commit()
            if claimed.rowcount != 1:  # type: ignore[attr-defined]
                continue
            try:
                started += await self._advance(batch_id, now)
            except Exception:
                log.exception("batch_runs.advance_failed", batch_id=batch_id)
            finally:
                async with self.db.sessionmaker() as s:
                    await s.execute(update(BatchRun).where(BatchRun.id == batch_id).values(lease_until=None))
                    await s.commit()
        return started

    async def _end(self, s: AsyncSession, batch: BatchRun, status: str, note: str | None) -> None:
        await s.execute(
            update(BatchRun)
            .where(BatchRun.id == batch.id, BatchRun.status == "running")
            .values(status=status, note=note, ended_at=datetime.now(UTC), not_before=None)
        )
        if status == "cancelled":
            await s.execute(
                update(BatchItem)
                .where(BatchItem.batch_id == batch.id, BatchItem.status == "queued")
                .values(status="cancelled")
            )
        await s.commit()
        log.info("batch_run.ended", batch_id=batch.id, status=status)

    async def _advance(self, batch_id: str, now: datetime) -> int:
        async with self.db.sessionmaker() as s:
            batch = await s.get(BatchRun, batch_id)
            if batch is None or batch.status != "running":
                return 0
            dep = await s.get(Deployment, batch.deployment_id)
            app = await s.get(DeploymentApp, batch.deployment_id)
            if dep is None or not dep.active or app is None or not app.enabled:
                await self._end(s, batch, "cancelled", "The app was switched off or taken down: rows not started "
                                "yet will not run.")  # fmt: skip
                return 0
            member = await s.get(Membership, (batch.org_id, batch.created_by))
            if member is None or not member.accepted or member.suspended:
                await self._end(s, batch, "cancelled", "Its starter is no longer a member: rows not started yet "
                                "will not run.")  # fmt: skip
                return 0
            await self._recover(s, batch.id, now)
            room = batch.concurrency - await in_flight(s, batch.id)
            queued = (
                await s.scalars(
                    select(BatchItem)
                    .where(BatchItem.batch_id == batch.id, BatchItem.status == "queued")
                    .order_by(BatchItem.position)
                    .limit(max(room, 1))
                )
            ).all()
            if not queued:
                if room >= batch.concurrency:  # nothing left to start, and nothing running
                    await self._end(s, batch, "done", None)
                return 0
            if room <= 0:
                return 0
            wf = await pinned(s, dep)
        who = end_user(batch.deployment_id, batch.created_by)
        started, waits = 0, False
        for item in queued:
            outcome = await self._start(batch, dep, wf, who, item)
            if outcome == "wait":
                waits = True
                break
            started += outcome == "started"
        if started and not waits:  # rows start again: what they waited for is over
            async with self.db.sessionmaker() as s:
                await s.execute(
                    update(BatchRun).where(BatchRun.id == batch.id, BatchRun.status == "running").values(note=None)
                )
                await s.commit()
        return started

    async def _recover(self, s: AsyncSession, batch_id: str, now: datetime) -> None:
        """Rows a stopped server left starting: started if a run is on their conversation, else queued again."""
        stale = now - timedelta(seconds=self.lease_s)
        q = select(BatchItem).where(
            BatchItem.batch_id == batch_id, BatchItem.status == "starting", BatchItem.started_at < stale
        )
        for item in (await s.scalars(q)).all():
            ran = await s.scalar(select(Run.id).where(Run.thread_id == item.thread_id).limit(1))
            if ran is not None:
                item.status = "started"
            else:
                item.status, item.thread_id, item.started_at = "queued", None, None
        await s.commit()

    async def _start(self, batch: BatchRun, dep: Deployment, wf: Workflow, who: str, item: BatchItem) -> str:
        """Start one row's run: 'started', 'refused' (it did not start, and says why) or 'wait' (a limit or a hold:
        the batch waits, this row first)."""
        thread_id = new_id("th")
        async with self.db.sessionmaker() as s:
            mine = await s.execute(
                update(BatchItem)
                .where(and_(BatchItem.batch_id == batch.id, BatchItem.position == item.position,
                            BatchItem.status == "queued"))
                .values(status="starting", thread_id=thread_id, started_at=datetime.now(UTC))
            )  # fmt: skip
            await s.commit()
            if mine.rowcount != 1:  # type: ignore[attr-defined]  # stopped meanwhile
                return "refused"
            try:
                await self.admit(s, dep, wf, who)  # the deployment's and the end user's limits
            except Exception as exc:  # noqa: BLE001 - sorted below like the start's own refusals
                return await self._refused(batch, item, exc)
            # each row is a new conversation: a canary's share runs its candidate, the same for all of one person's
            run_wf, version_id = await rollout.serve(s, dep, wf, who)
        try:
            await self.runner.start(
                run_wf, thread_id=thread_id, input=dict(item.input or {}),
                context=context_for(run_wf, {}, batch.created_by, batch.org_id), deployment_id=dep.id,
                version_id=version_id, origin="app", labels={"channel": "app", "batch": batch.id},
                user_id=batch.created_by, end_user=who,
            )  # fmt: skip
        except Exception as exc:  # noqa: BLE001 - every refusal is the row's, said on it
            return await self._refused(batch, item, exc)
        async with self.db.sessionmaker() as s:
            await s.execute(
                update(BatchItem)
                .where(BatchItem.batch_id == batch.id, BatchItem.position == item.position)
                .values(status="started")
            )
            await s.commit()
        return "started"

    async def _refused(self, batch: BatchRun, item: BatchItem, exc: Exception) -> str:
        waits = isinstance(exc, TooManyRequests | RunsHeld | Unavailable | NoConnection)
        async with self.db.sessionmaker() as s:
            where = and_(BatchItem.batch_id == batch.id, BatchItem.position == item.position)
            if waits:  # the row goes back, and the batch waits until the limit or the hold allows it
                await s.execute(update(BatchItem).where(where).values(status="queued", thread_id=None, started_at=None))
                retry = (exc.extra.get("retry_after") if isinstance(exc, DomainError) else None) or RETRY_S
                note = None if isinstance(exc, Unavailable | NoConnection) else f"Waiting: {exc}"[:500]
                await s.execute(
                    update(BatchRun)
                    .where(BatchRun.id == batch.id, BatchRun.status == "running")
                    .values(not_before=datetime.now(UTC) + timedelta(seconds=float(retry)), note=note)
                )
            else:
                if isinstance(exc, DomainError):
                    why = exc.detail
                else:
                    log.warning("batch_run.row_failed", batch_id=batch.id, row=item.position, error=type(exc).__name__)
                    why = "it could not start"
                await s.execute(update(BatchItem).where(where).values(status="not_started", error=why[:500]))
            await s.commit()
        return "wait" if waits else "refused"
