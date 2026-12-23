"""Google Sheets: a sheet's rows as numbered records keyed by the header row, for `read_rows` and the `new_row`
trigger. The Sheets API gives rows as bare lists with no row numbers; the number of each comes from where the answer's
`range` starts, and it is what the trigger's cursor follows (rows are added at the end of a sheet)."""

from __future__ import annotations

import re
from typing import Any

SHAPED = {"read_rows"}
_START = re.compile(r"!\$?[A-Za-z]*\$?(\d+)")


def _first_row(a1: Any) -> int:
    m = _START.search(str(a1 or ""))
    return int(m.group(1)) if m else 1


def _header(cells: list[Any]) -> list[str]:
    """Column names from the header row: a blank or repeated one becomes `column_<n>` (n counts from 1)."""
    names: list[str] = []
    for i, cell in enumerate(cells):
        name = str(cell).strip() if cell is not None else ""
        if not name or name in names:
            name = f"column_{i + 1}"
        names.append(name)
    return names


def rows(body: dict[str, Any]) -> dict[str, Any]:
    """`{sheet_range, header, rows: [{row, values, fields}], last_row}`: the first row of the range is the header;
    empty rows are left out. `last_row` (the trigger's next cursor) is the number of the range's last row with
    anything in it, the header's on a sheet with no rows yet, so the first row ever added is new."""
    values = body.get("values") or []
    start = _first_row(body.get("range"))
    if not isinstance(values, list) or not values:
        return {"sheet_range": body.get("range"), "header": [], "rows": [], "last_row": start}
    header = _header(values[0] if isinstance(values[0], list) else [])
    out = []
    for offset, row in enumerate(values[1:], start=1):
        if not isinstance(row, list) or all(c in (None, "") for c in row):
            continue
        fields = {name: (row[i] if i < len(row) else "") for i, name in enumerate(header)}
        out.append({"row": start + offset, "values": row, "fields": fields})
    return {"sheet_range": body.get("range"), "header": header, "rows": out, "last_row": start + len(values) - 1}


def shape(kind: str, name: str, body: Any) -> Any:
    if isinstance(body, dict) and (kind, name) in (("action", "read_rows"), ("trigger", "new_row")):
        return rows(body)
    return body
