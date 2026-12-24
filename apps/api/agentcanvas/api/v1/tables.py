"""A project's tables (HELP-1b, services/tables.py): what Add row steps wrote. Everyone in the project sees them and
downloads them as CSV; builders make, rename, empty and delete them, and remove rows."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.api import paging
from agentcanvas.api.deps import CurrentUser, attachment, current_user, get_session
from agentcanvas.db.models import AppUser, DataRow, DataTable, Project
from agentcanvas.errors import Conflict, NotFound
from agentcanvas.services import tables

router = APIRouter(prefix="/projects/{project_id}/tables", tags=["tables"])


class TableIn(BaseModel):
    name: str = Field(min_length=1, max_length=100, description="e.g. Leads; letters, digits, spaces, _ . -")
    columns: list[str] = Field(default_factory=list, max_length=50, description="the columns, in order")


class TablePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    columns: list[str] | None = Field(
        None, max_length=50, description="the columns shown, in order (a row keeps a value of a column left out)"
    )


class TableOut(BaseModel):
    id: str
    name: str
    columns: list[str]
    rows: int = Field(description="how many rows it has")
    created_at: datetime
    updated_at: datetime


class RowOut(BaseModel):
    id: str
    values: dict[str, str]
    run_id: str | None = Field(description="the run that added it")
    step: str | None = Field(description="the step that added it")
    created_at: datetime


class RowsOut(BaseModel):
    columns: list[str]
    rows: list[RowOut] = Field(description="newest first")
    total: int


async def _project(session: AsyncSession, project_id: str) -> None:
    if await session.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise NotFound(f"project '{project_id}' not found")


async def _table(session: AsyncSession, project_id: str, table_id: str) -> DataTable:
    row = await session.get(DataTable, table_id)
    if row is None or row.project_id != project_id:
        raise NotFound(f"table '{table_id}' not found")
    return row


async def _out(session: AsyncSession, t: DataTable) -> TableOut:
    return TableOut(
        id=t.id, name=t.name, columns=list(t.columns or []), rows=await tables.count_rows(session, t.id),
        created_at=t.created_at, updated_at=t.updated_at,
    )  # fmt: skip


@router.get("", response_model=list[TableOut])
async def list_tables(
    project_id: str, session: AsyncSession = Depends(get_session), pages: paging.Pager = paging.pager()
) -> list[TableOut]:
    """The project's tables, by name, with how many rows each has."""
    await _project(session, project_id)
    counts = (
        select(DataRow.table_id, func.count().label("n")).group_by(DataRow.table_id).subquery()
    )  # one query, not one per table
    found = await session.execute(
        select(DataTable, counts.c.n)
        .outerjoin(counts, counts.c.table_id == DataTable.id)
        .where(DataTable.project_id == project_id)
        .order_by(DataTable.name)
    )
    return [
        TableOut(
            id=t.id,
            name=t.name,
            columns=list(t.columns or []),
            rows=int(n or 0),
            created_at=t.created_at,
            updated_at=t.updated_at,
        )
        for t, n in pages.window(found.all(), lambda f: f[0].id)
    ]


@router.post("", response_model=TableOut, status_code=201)
async def create_table(
    project_id: str,
    body: TableIn,
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(current_user),
) -> TableOut:
    """Make an empty table (an Add row step also makes the table it names, with its first row)."""
    await _project(session, project_id)
    who = user.id if await session.get(AppUser, user.id) else None
    return await _out(session, await tables.create(session, project_id, body.name, body.columns, who))


@router.patch("/{table_id}", response_model=TableOut)
async def update_table(
    project_id: str, table_id: str, body: TablePatch, session: AsyncSession = Depends(get_session)
) -> TableOut:
    """Rename a table (steps that name the old name make a new one), or change its columns' order and names shown."""
    t = await _table(session, project_id, table_id)
    if body.name is not None:
        t.name = tables.check_name(body.name)
    if body.columns is not None:
        t.columns = tables.check_columns(body.columns)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise Conflict(f"this project has a table named '{body.name}' already") from None
    await session.refresh(t)
    return await _out(session, t)


@router.delete("/{table_id}", status_code=204)
async def delete_table(project_id: str, table_id: str, session: AsyncSession = Depends(get_session)) -> Response:
    """Delete a table and its rows."""
    t = await _table(session, project_id, table_id)
    await session.delete(t)
    await session.commit()
    return Response(status_code=204)


@router.get("/{table_id}/rows", response_model=RowsOut)
async def list_table_rows(
    project_id: str,
    table_id: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0, le=tables.MAX_ROWS),
    session: AsyncSession = Depends(get_session),
) -> RowsOut:
    """A page of the table's rows, newest first."""
    t = await _table(session, project_id, table_id)
    rows = (
        await session.scalars(
            select(DataRow)
            .where(DataRow.table_id == t.id)
            .order_by(DataRow.created_at.desc(), DataRow.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return RowsOut(
        columns=list(t.columns or []),
        rows=[
            RowOut(
                id=r.id,
                values={k: str(v) for k, v in (r.values or {}).items()},
                run_id=r.run_id,
                step=r.step,
                created_at=r.created_at,
            )
            for r in rows
        ],
        total=await tables.count_rows(session, t.id),
    )


@router.delete("/{table_id}/rows", status_code=204)
async def clear_table_rows(project_id: str, table_id: str, session: AsyncSession = Depends(get_session)) -> Response:
    """Remove every row of the table (the table and its columns stay)."""
    t = await _table(session, project_id, table_id)
    await tables.clear(session, t.id)
    return Response(status_code=204)


@router.delete("/{table_id}/rows/{row_id}", status_code=204)
async def delete_table_row(
    project_id: str, table_id: str, row_id: str, session: AsyncSession = Depends(get_session)
) -> Response:
    """Remove one row."""
    t = await _table(session, project_id, table_id)
    row = await session.get(DataRow, row_id)
    if row is None or row.table_id != t.id:
        raise NotFound(f"row '{row_id}' not found")
    await session.delete(row)
    await session.commit()
    return Response(status_code=204)


@router.get("/{table_id}/csv", response_class=StreamingResponse)
async def download_table(
    project_id: str, table_id: str, request: Request, session: AsyncSession = Depends(get_session)
) -> StreamingResponse:
    """The whole table as a CSV file (opens in Excel and Google Sheets), oldest row first."""
    t = await _table(session, project_id, table_id)
    columns, name = list(t.columns or []), t.name
    await session.close()
    return StreamingResponse(
        tables.csv_lines(request.app.state.db, t.id, columns),
        media_type="text/csv; charset=utf-8",
        headers=attachment(f"{name}.csv"),
    )
