"""Bulk runs (HELP-7): a CSV file or Excel sheet run through an app, one run a row (see `services/batch_runs.py`).

The people who use an app upload the file, follow its progress, download its results and stop it under
`/v1/apps/{app_id}/batches` (only `apps.use`, like the rest of `/apps`: the run-only `user` role may), and see only
their own. The project's builders see every bulk run of the project's apps on the Live page
(`/v1/projects/{project_id}/batches`) and may stop one or download its results (`/v1/batches/{batch_id}`).
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from types import SimpleNamespace
from typing import Annotated, Any, Literal, cast
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas import i18n
from agentcanvas.api.audit import note
from agentcanvas.api.deps import CurrentUser, current_user, get_session
from agentcanvas.api.paging import check_cursor, cursor_query, int_cursor
from agentcanvas.api.v1.apps import _open
from agentcanvas.api.v1.deployments import count_call
from agentcanvas.api.v1.files import file_service, read_upload
from agentcanvas.api.v1.runs import stop_run
from agentcanvas.db.models import BatchRun, Deployment, DeploymentApp, WorkflowRow
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ir.models import Workflow
from agentcanvas.services import batch_runs, enduser_limits, workbooks
from agentcanvas.services.apps import Found, ResultItem, form_shape, pinned, result_of
from agentcanvas.services.batch_runs import BatchPreview, BatchService

router = APIRouter(tags=["apps"])
MAX_ROWS_PAGE = 100
RESULTS: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {}, workbooks.MEDIA_TYPE: {}}}}


async def admit_row(state: Any, session: AsyncSession, dep: Deployment, wf: Workflow, who: str) -> None:
    """What every call that starts one of a deployment's runs counts against, for one row of a bulk run: the
    deployment's and the project's calls a minute, and the end user's own limits (AIQ-09). Raises 429 when over."""
    call = cast(Any, SimpleNamespace(app=SimpleNamespace(state=state)))
    await count_call(call, session, dep, wf)
    await enduser_limits.check(call, session, dep, who)


class BatchOut(BaseModel):
    id: str
    app_id: str = Field(description="the app (its deployment) the rows run through")
    title: str = Field(description="the app's title")
    name: str = Field(description="the uploaded file's name")
    status: str = Field(description="running, done (every row started and none runs) or cancelled")
    total: int
    counts: dict[str, int] = Field(description="rows by state: queued, running, waiting, success, error, cancelled")
    never_started: int = Field(
        0, description="of the rows in error, those whose run never started: they did nothing, so a retry is safe"
    )
    concurrency: int = Field(description="the most rows that run at once")
    note: str | None = Field(default=None, description="why its rows wait, or why it stopped")
    waiting_until: datetime | None = Field(default=None, description="its rows wait for a limit or a hold until then")
    started_by: str = Field(description="the member whose runs these are")
    created_at: datetime
    ended_at: datetime | None = None


class BatchPage(BaseModel):
    items: list[BatchOut]
    next_cursor: str | None = None


class BatchRowOut(BaseModel):
    position: int = Field(description="its row in the file, the first row after the column names being 1")
    status: str = Field(description="queued, running, waiting (for an approval), success, error or cancelled")
    input: dict[str, Any]
    result: list[ResultItem] = Field(default_factory=list, description="a finished row's result, as the app shows it")
    run_id: str | None = None
    error: str | None = Field(default=None, description="why it did not start, or what went wrong, in a sentence")


class BatchRowPage(BaseModel):
    items: list[BatchRowOut]
    next_cursor: str | None = None


async def _out(session: AsyncSession, b: BatchRun, title: str) -> BatchOut:
    counts, never_started = await batch_runs.counts(session, b.id)
    return BatchOut(
        id=b.id, app_id=b.deployment_id, title=title, name=b.name, status=b.status, total=b.total,
        counts=counts, never_started=never_started, concurrency=b.concurrency, note=b.note,
        waiting_until=b.not_before if b.status == "running" else None, started_by=b.created_by,
        created_at=b.created_at, ended_at=b.ended_at,
    )  # fmt: skip


def _title(f: Found) -> str:
    return f.app.title or f.wf.name


def _mapping(raw: str | None, wf: Workflow, sheet: batch_runs.Sheet) -> dict[str, str]:
    if not raw:
        return batch_runs.suggest(wf, sheet.columns)
    try:
        given = json.loads(raw)
    except ValueError:
        raise InvalidInput(i18n.said("bulk.mapping")) from None
    if not isinstance(given, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in given.items()):
        raise InvalidInput(i18n.said("bulk.mapping"))
    return {k: v for k, v in given.items() if v}


async def _table(request: Request, data: bytes, sheet: str | None) -> batch_runs.Sheet:
    # off the event loop: a large workbook takes seconds to unpack and read
    return await asyncio.to_thread(
        batch_runs.read_table, data, request.app.state.settings.batch_max_rows, sheet or None
    )


def _bulk_form(f: Found) -> None:
    if f.app.mode != "form":
        raise InvalidInput(i18n.said("bulk.chatApp"))
    if form_shape(f.wf).attachments is not None and not form_shape(f.wf).fields:
        raise InvalidInput(i18n.said("bulk.filesOnly"))


TableFile = Annotated[
    UploadFile,
    File(description="a CSV file or an Excel workbook (.xlsx): its first row names the columns, each next is a run"),
]
SheetName = Annotated[
    str | None,
    Form(max_length=100, description="which sheet of an Excel workbook (default: its first not hidden)"),
]
ResultsFormat = Annotated[Literal["csv", "xlsx"], Query(alias="format", description="a CSV file or an Excel workbook")]


# ------------------------------------------------------------------------------------- people ----
@router.post("/apps/{app_id}/batches/preview", response_model=BatchPreview)
async def preview_batch(
    app_id: str,
    request: Request,
    file: TableFile,
    sheet: SheetName = None,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> BatchPreview:
    """What a CSV file or an Excel workbook's sheet would run: its columns, how many rows, its first rows and which
    column would fill which of the app's fields (columns named like a field). Starts nothing."""
    f = await _open(request, session, user, app_id)
    _bulk_form(f)
    data = await read_upload(file, file_service(request, session))
    return batch_runs.preview(f.wf, await _table(request, data, sheet))


@router.post("/apps/{app_id}/batches", response_model=BatchOut, status_code=201)
async def start_batch(
    app_id: str,
    request: Request,
    file: TableFile,
    mapping: Annotated[
        str | None, Form(max_length=20_000, description='JSON: field -> column, e.g. {"email": "E-mail address"}')
    ] = None,
    concurrency: Annotated[int | None, Form(ge=1, le=50, description="rows at once (at most the server's)")] = None,
    sheet: SheetName = None,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> BatchOut:
    """Run the app once for every row of a CSV file or of an Excel workbook's sheet, a few rows at a time. Each row's
    run is yours as the app's end user: the organisation's policies and holds, the app's limits and your own
    limits hold for each. Every row is checked before any starts (422 lists the first problems)."""
    f = await _open(request, session, user, app_id)
    _bulk_form(f)
    data = await read_upload(file, file_service(request, session))
    table = await _table(request, data, sheet)
    chosen = _mapping(mapping, f.wf, table)
    values = batch_runs.inputs(f.wf, table, chosen)
    cap = request.app.state.settings.batch_concurrency
    batch = await BatchService(session).create(
        f.dep, user.org_id, user.id, file.filename or "rows.csv", values, chosen, min(concurrency or cap, cap)
    )
    request.app.state.batches.wake()
    note(request, app=f.dep.id, batch=batch.id, rows=batch.total)
    return await _out(session, batch, _title(f))


@router.get("/apps/{app_id}/batches", response_model=BatchPage)
async def list_batches(
    app_id: str,
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = cursor_query(),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> BatchPage:
    """Your bulk runs of this app, newest first: nobody else's."""
    f = await _open(request, session, user, app_id)
    mine = (BatchRun.deployment_id == f.dep.id, BatchRun.created_by == user.id)
    await check_cursor(session, cursor, BatchRun.id == cursor, *mine)
    found, nxt = await BatchService(session).list(dep_id=f.dep.id, user_id=user.id, limit=limit, cursor=cursor)
    return BatchPage(items=[await _out(session, b, _title(f)) for b in found], next_cursor=nxt)


async def _own(request: Request, session: AsyncSession, user: CurrentUser, app_id: str, batch_id: str):
    f = await _open(request, session, user, app_id)
    return f, await BatchService(session).own(f.dep.id, user.id, batch_id)


@router.get("/apps/{app_id}/batches/{app_batch_id}", response_model=BatchOut)
async def get_batch(
    app_id: str,
    app_batch_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> BatchOut:
    """One of your bulk runs: how far it is, and why its rows wait if they do."""
    f, b = await _own(request, session, user, app_id, app_batch_id)
    return await _out(session, b, _title(f))


@router.get("/apps/{app_id}/batches/{app_batch_id}/rows", response_model=BatchRowPage)
async def list_batch_rows(
    app_id: str,
    app_batch_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=MAX_ROWS_PAGE),
    cursor: str | None = cursor_query(),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> BatchRowPage:
    """The rows of one of your bulk runs, in the file's order: each one's state, input and result. Open a row's run
    with `GET /v1/apps/{app_id}/runs/{run_id}`."""
    f, b = await _own(request, session, user, app_id, app_batch_id)
    found = await batch_runs.rows(session, b.id, after=int_cursor(cursor) or 0, limit=limit + 1, with_output=True)
    wf = f.wf
    items = [
        BatchRowOut(
            position=r.position,
            status=r.state,
            input=r.input,
            run_id=r.run_id,
            error=r.error,
            result=result_of(wf, f.app.output_layout, r.output) if r.output else [],
        )
        for r in found[:limit]
    ]
    return BatchRowPage(items=items, next_cursor=str(found[limit - 1].position) if len(found) > limit else None)


@router.post("/apps/{app_id}/batches/{app_batch_id}/cancel", response_model=BatchOut)
async def cancel_batch(
    app_id: str,
    app_batch_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> BatchOut:
    """Stop one of your bulk runs: no more rows start, and the rows running now stop. Rows waiting for an approval
    stay in the Inbox."""
    f, b = await _own(request, session, user, app_id, app_batch_id)
    await _stop(request, session, b)
    return await _out(session, b, _title(f))


class RetryIn(BaseModel):
    repeat_started: bool = Field(
        False,
        description="also the rows whose run started and failed: what their steps did before the error "
        "(a message sent, a record written) is done again",
    )


@router.post("/apps/{app_id}/batches/{app_batch_id}/retry", response_model=BatchOut)
async def retry_batch(
    app_id: str,
    app_batch_id: str,
    request: Request,
    body: RetryIn | None = None,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> BatchOut:
    """Run the failed rows of one of your ended bulk runs again, in the same bulk run and with the app as it is now;
    the other rows keep their results. Rows whose run never started are always repeated. Rows whose run failed on the
    way are only repeated with `repeat_started`, since nobody can tell what they did before the error; when there are
    no others the answer is 409 and says so. 409 too while the bulk run is running, or when no row failed."""
    f, b = await _own(request, session, user, app_id, app_batch_id)
    fresh, started = await BatchService(session).retry(b, body.repeat_started if body else False)
    request.app.state.batches.wake()
    note(request, app=f.dep.id, batch=b.id, rows=fresh + started, started_before=started)
    return await _out(session, b, _title(f))


async def _stop(request: Request, session: AsyncSession, b: BatchRun) -> None:
    runner = request.app.state.runner
    stopped = await BatchService(session).cancel(b, lambda run_id: stop_run(session, runner, run_id))
    note(request, batch=b.id, stopped=len(stopped))


def _download(name: str, data: bytes | str, ext: str, media_type: str) -> Response:
    stem = (name.rsplit(".", 1)[0] or "rows")[:100]
    disposition = f"attachment; filename*=UTF-8''{quote(f'{stem} results.{ext}', safe='')}"
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": disposition, "Cache-Control": "private, no-store",
                 "X-Content-Type-Options": "nosniff"},
    )  # fmt: skip


async def _results(session: AsyncSession, b: BatchRun, app: DeploymentApp | None, wf: Workflow, fmt: str) -> Response:
    found = await batch_runs.rows(session, b.id, with_output=True)
    fields = [f.name for f in form_shape(wf).fields if f.name in (b.mapping or {})]
    lines = batch_runs.results_table(wf, app.output_layout if app else None, found, fields)
    if fmt == "xlsx":
        return _download(b.name, await asyncio.to_thread(batch_runs.results_xlsx, lines), "xlsx", workbooks.MEDIA_TYPE)
    # Excel reads the byte-order mark as UTF-8
    return _download(b.name, "\ufeff" + batch_runs.results_csv(lines), "csv", "text/csv; charset=utf-8")


@router.get(
    "/apps/{app_id}/batches/{app_batch_id}/results",
    response_class=Response,
    responses=RESULTS,
)
async def get_batch_results(
    app_id: str,
    app_batch_id: str,
    request: Request,
    fmt: ResultsFormat = "csv",
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> Response:
    """The results of one of your bulk runs as a CSV file or an Excel workbook: a line a row, with its state, its
    input and its result (as it is now: rows decided later show their result once they have one)."""
    f, b = await _own(request, session, user, app_id, app_batch_id)
    return await _results(session, b, f.app, f.wf, fmt)


# ----------------------------------------------------------------------------------- builders ----
async def _titled(session: AsyncSession, b: BatchRun) -> BatchOut:
    app = await session.get(DeploymentApp, b.deployment_id)
    title = app.title if app is not None and app.title else ""
    if not title:
        dep = await session.get(Deployment, b.deployment_id)
        row = await session.get(WorkflowRow, dep.workflow_id) if dep else None
        title = row.name if row else ""
    return await _out(session, b, title)


@router.get("/projects/{project_id}/batches", response_model=BatchPage)
async def list_project_batches(
    project_id: str,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = cursor_query(),
    session: AsyncSession = Depends(get_session),
) -> BatchPage:
    """Every bulk run of the project's apps, newest first: who started it, how far it is, why it waits."""
    here = select(Deployment.id).join(WorkflowRow, WorkflowRow.id == Deployment.workflow_id)
    here = here.where(WorkflowRow.project_id == project_id)
    await check_cursor(session, cursor, BatchRun.id == cursor, BatchRun.deployment_id.in_(here))
    found, nxt = await BatchService(session).list(project_id=project_id, limit=limit, cursor=cursor)
    return BatchPage(items=[await _titled(session, b) for b in found], next_cursor=nxt)


async def _batch(session: AsyncSession, batch_id: str) -> BatchRun:
    b = await session.get(BatchRun, batch_id)
    if b is None:
        raise NotFound(i18n.said("bulk.notFound", id=batch_id))
    return b


@router.get("/batches/{batch_id}", response_model=BatchOut)
async def get_project_batch(batch_id: str, session: AsyncSession = Depends(get_session)) -> BatchOut:
    """One bulk run of the project's apps."""
    return await _titled(session, await _batch(session, batch_id))


@router.post("/batches/{batch_id}/cancel", response_model=BatchOut)
async def cancel_project_batch(
    batch_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> BatchOut:
    """Stop a bulk run of the project's apps (whoever started it): no more rows start, and the rows running now
    stop."""
    b = await _batch(session, batch_id)
    await _stop(request, session, b)
    return await _titled(session, b)


@router.get("/batches/{batch_id}/results", response_class=Response, responses=RESULTS)
async def get_project_batch_results(
    batch_id: str, fmt: ResultsFormat = "csv", session: AsyncSession = Depends(get_session)
) -> Response:
    """A bulk run's results as a CSV file or an Excel workbook, as its starter downloads them."""
    b = await _batch(session, batch_id)
    dep = await session.get(Deployment, b.deployment_id)
    if dep is None:
        raise NotFound(i18n.said("bulk.notFound", id=batch_id))
    app = await session.get(DeploymentApp, b.deployment_id)
    return await _results(session, b, app, await pinned(session, dep), fmt)
