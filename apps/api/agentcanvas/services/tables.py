"""A project's tables (HELP-1b): rows that Add row steps write, shown on the Tables page and downloaded as CSV.

A table is a name and its columns, in order; a row is column -> text, with the run and step that added it. A step
that names a table the project does not have makes it with its first row, and a column it brings that the table
lacks is added at the end. Limits: MAX_ROWS rows a table, `actions.MAX_COLUMNS` columns, `actions.MAX_CELL`
characters a cell. Builders manage tables (api/v1/tables.py); everyone in the project reads them.
"""

from __future__ import annotations

import csv
import io
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.adapters.langchain.actions import MAX_CELL, MAX_COLUMNS, TABLE_NAME, csv_safe
from agentcanvas.db.models import DataRow, DataTable
from agentcanvas.errors import Conflict, InvalidInput
from agentcanvas.ids import new_id

MAX_ROWS = 100_000  # a table's rows: past this, Add row fails until rows are removed (or the table is downloaded)
MAX_TABLES = 200  # a project's tables
BATCH = 1_000  # rows read at a time for a download


class TableFull(Exception):
    """The table has MAX_ROWS rows already (the text says so plainly)."""


def check_name(name: str) -> str:
    name = name.strip()
    if not TABLE_NAME.match(name):
        raise InvalidInput(f"'{name[:100]}' is not a table name: letters, digits, spaces, _ . - (at most 100)")
    return name


def check_columns(columns: list[str]) -> list[str]:
    out: list[str] = []
    for given in columns:
        c = str(given).strip()
        if not c or len(c) > 100 or "\n" in c or "\r" in c:
            raise InvalidInput(f"'{c[:100]}' is not a column name (one line, at most 100 characters)")
        if c not in out:
            out.append(c)
    if len(out) > MAX_COLUMNS:
        raise InvalidInput(f"a table has at most {MAX_COLUMNS} columns")
    return out


async def count_rows(s: AsyncSession, table_id: str) -> int:
    return int(await s.scalar(select(func.count()).select_from(DataRow).where(DataRow.table_id == table_id)) or 0)


async def create(s: AsyncSession, project_id: str, name: str, columns: list[str], created_by: str | None) -> DataTable:
    name, columns = check_name(name), check_columns(columns)
    made = await s.scalar(select(func.count()).select_from(DataTable).where(DataTable.project_id == project_id))
    if int(made or 0) >= MAX_TABLES:
        raise InvalidInput(f"a project has at most {MAX_TABLES} tables: delete one first")
    row = DataTable(id=new_id("tbl"), project_id=project_id, name=name, columns=columns, created_by=created_by)
    s.add(row)
    try:
        await s.commit()
    except IntegrityError:
        await s.rollback()
        raise Conflict(f"this project has a table named '{name}' already") from None
    await s.refresh(row)
    return row


async def add_row(
    s: AsyncSession, project_id: str, name: str, values: dict[str, str], *, run_id: str | None, step: str | None
) -> dict[str, Any]:
    """Add a row to the project's table `name` (made now if it has none by that name); returns {table, row_id}."""
    name = check_name(name)
    columns = check_columns(list(values))
    query = select(DataTable).where(DataTable.project_id == project_id, DataTable.name == name)
    table = await s.scalar(query.with_for_update())  # one writer at a time: the count and the columns stay right
    if table is None:
        try:
            await create(s, project_id, name, columns, None)
        except Conflict:  # another run made it a moment ago
            pass
        table = await s.scalar(query.with_for_update())
        if table is None:  # pragma: no cover - deleted again at once
            raise InvalidInput(f"the table '{name}' could not be made")
    if await count_rows(s, table.id) >= MAX_ROWS:
        raise TableFull(
            f"the table '{name}' has {MAX_ROWS} rows, the most a table keeps: download it and empty it, or use "
            "another table"
        )
    wider = [c for c in columns if c not in (table.columns or [])]
    if wider:
        if len(table.columns or []) + len(wider) > MAX_COLUMNS:
            raise InvalidInput(f"the table '{name}' would have more than {MAX_COLUMNS} columns")
        table.columns = [*(table.columns or []), *wider]
    table.updated_at = datetime.now(UTC)
    row = DataRow(
        id=new_id("trw"),
        table_id=table.id,
        values={k: str(v)[:MAX_CELL] for k, v in values.items()},
        run_id=run_id,
        step=step,
    )
    s.add(row)
    await s.commit()
    return {"table": name, "row_id": row.id}


async def newest(s: AsyncSession, project_id: str, name: str, limit: int) -> dict[str, Any] | None:
    """The newest `limit` rows of the project's table `name`, oldest first, for a Read rows step: {table, columns,
    rows, total}, each row with `added_at`. None when the project has no such table."""
    table = await s.scalar(select(DataTable).where(DataTable.project_id == project_id, DataTable.name == name.strip()))
    if table is None:
        return None
    columns = list(table.columns or [])
    latest = select(DataRow).where(DataRow.table_id == table.id)
    rows = (await s.scalars(latest.order_by(DataRow.created_at.desc(), DataRow.id.desc()).limit(limit))).all()
    return {
        "table": table.name,
        "columns": columns,
        "rows": [
            {**{c: str((r.values or {}).get(c, "")) for c in columns}, "added_at": r.created_at.isoformat()}
            for r in reversed(rows)
        ],
        "total": await count_rows(s, table.id),
    }


async def clear(s: AsyncSession, table_id: str) -> int:
    gone = await s.execute(delete(DataRow).where(DataRow.table_id == table_id))
    await s.commit()
    return int(getattr(gone, "rowcount", 0) or 0)


def _line(cells: list[str]) -> str:
    out = io.StringIO()
    csv.writer(out).writerow(cells)
    return out.getvalue()


async def csv_lines(db: Any, table_id: str, columns: list[str]) -> AsyncIterator[str]:
    """The table as CSV, a line at a time (oldest row first), read in its own session (the download outlives the
    request's): its columns, then when each row was added and by which run. A cell a spreadsheet would run as a
    formula starts with ' (CSV injection)."""
    yield "\ufeff" + _line([csv_safe(c) for c in [*columns, "Added at", "Run"]])  # a BOM: Excel reads UTF-8
    after: tuple[datetime, str] | None = None
    while True:
        q = select(DataRow).where(DataRow.table_id == table_id)
        if after is not None:
            q = q.where((DataRow.created_at > after[0]) | ((DataRow.created_at == after[0]) & (DataRow.id > after[1])))
        async with db.sessionmaker() as s:
            rows = (await s.scalars(q.order_by(DataRow.created_at, DataRow.id).limit(BATCH))).all()
        if not rows:
            return
        for r in rows:
            cells = [str((r.values or {}).get(c, "")) for c in columns]
            yield _line([csv_safe(v) for v in [*cells, r.created_at.isoformat(), r.run_id or ""]])
        after = (rows[-1].created_at, rows[-1].id)
