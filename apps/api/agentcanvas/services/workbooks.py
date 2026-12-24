"""Excel workbooks (.xlsx) for bulk runs: a sheet read as rows of text, and results written back.

An uploaded workbook is a zip of XML someone else made, so it is checked before openpyxl sees it: how many files it
packs and how much they unpack to (as declared, which is all zipfile will ever read), no document type (where entity
bombs and outside references live), and no encoding that could hide one. Only values are read: a formula is what Excel
last worked it out to be, macros and links to other workbooks are never opened.

Cells become the text a CSV file of the same sheet would hold, whatever the workbook's display format or language: a
date as 2026-03-31, a date with a time as 2026-03-31T09:30:00, a number without thousands separators (1234.5), yes/no as
true and false.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterable, Iterator
from datetime import date, datetime, time, timedelta
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from agentcanvas.errors import InvalidInput

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_FILES = 2_000  # packed in one workbook
MAX_UNPACKED = 80_000_000  # bytes, all of them together
MAX_COLUMNS = 200
MAX_ROWS = 1_048_576  # Excel's own: a sheet that claims a row beyond is not one
MAX_TEXT = 32_767  # characters in one cell, Excel's own limit
MAX_READ = 20_000_000  # characters in the cells read: a text repeated in many cells is in the file only once
MAX_EXACT = 10**15  # Excel keeps 15 digits of a number: a longer one (an account number) is written as text
CUT = " … (cut here: the CSV file has all of it)"
_BLOCK = 1 << 20
_ENCODING = re.compile(rb"^[^<]{0,8}<\?xml[^>]{0,200}?encoding\s*=\s*[\"']([^\"']+)")
_ENCODINGS = {b"utf-8", b"utf8", b"utf-16", b"us-ascii", b"ascii", b"iso-8859-1", b"windows-1252"}
NOT_ONE = "this is not an Excel workbook that can be read: save it as .xlsx (or CSV) and upload that"


def is_workbook(data: bytes) -> bool:
    """Whether an upload is to be read as a workbook, by its content: a zip, or an old or password-protected Excel
    file (which `read` refuses, saying so)."""
    return data.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"))


def _check(data: bytes) -> None:
    """Refuse what no workbook needs, before any of it is parsed."""
    if not data.startswith(b"PK"):
        raise InvalidInput(
            "this is an old Excel file (.xls) or one with a password: save it as .xlsx without a password and "
            "upload that"
        )
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = z.infolist()
        if "[Content_Types].xml" not in z.namelist():
            raise InvalidInput(NOT_ONE)
        if len(files) > MAX_FILES or sum(f.file_size for f in files) > MAX_UNPACKED:
            raise InvalidInput("this workbook is too large unpacked: keep only the sheet to run, or save it as CSV")
        for f in files:
            _plain_xml(z, f)


def _plain_xml(z: zipfile.ZipFile, f: zipfile.ZipInfo) -> None:
    with z.open(f) as part:
        tail = b""
        first = True
        while block := part.read(_BLOCK):
            text = block.replace(b"\x00", b"")  # UTF-16 reads as ASCII then
            if first and (m := _ENCODING.match(text)) and m[1].lower() not in _ENCODINGS:
                raise InvalidInput(NOT_ONE)
            first = False
            if b"<!DOCTYPE" in tail + text or b"<!ENTITY" in tail + text:
                raise InvalidInput(NOT_ONE)
            tail = text[-16:]


def text_of(value: Any) -> str:
    """A cell's value as text, the same whatever the workbook's language or display format."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        value = _whole_second(value)
        return value.date().isoformat() if value.time() == time() else value.isoformat()
    if isinstance(value, date | time):
        return value.isoformat() if isinstance(value, date) else value.isoformat(timespec="seconds")
    if isinstance(value, timedelta):
        s = round(value.total_seconds())
        return f"{'-' if s < 0 else ''}{abs(s) // 3600}:{abs(s) // 60 % 60:02}:{abs(s) % 60:02}"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() and abs(value) < MAX_EXACT else format(value, ".15g")
    return str(value)


def _whole_second(at: datetime) -> datetime:
    """Excel keeps a time as a fraction of a day, so 09:30 may come back as 09:29:59.999997."""
    return (at + timedelta(microseconds=500_000)).replace(microsecond=0)


def read(data: bytes, sheet: str | None, max_rows: int) -> tuple[list[list[str]], list[str], str]:
    """The sheet's rows as text, empty ones left out, its first being the header; the names of the workbook's sheets;
    and the one read (`sheet`, else the first one that is not hidden). 422 for what cannot be read, a cell that holds
    an error, or a formula Excel never worked out. At most one row more than `max_rows` under the header is read."""
    try:
        _check(data)
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    except InvalidInput:
        raise
    except Exception:  # noqa: BLE001 - whatever a damaged or hostile file makes the readers trip over
        raise InvalidInput(NOT_ONE) from None
    try:
        names = [ws.title for ws in book.worksheets]
        shown = [ws.title for ws in book.worksheets if ws.sheet_state == "visible"] or names
        if not names:
            raise InvalidInput(NOT_ONE)
        if sheet is not None and sheet not in names:
            raise InvalidInput(f"this workbook has no sheet {sheet!r} (its sheets: {', '.join(names)})")
        name = sheet if sheet is not None else shown[0]
        rows, numbers = _rows(book[name], max_rows)
        if any(None in r for r in rows):
            _worked_out(data, name, rows, numbers)
        return [[c or "" for c in r] for r in rows], names, name
    except InvalidInput:
        raise
    except Exception:  # noqa: BLE001 - the same, in the sheet itself
        raise InvalidInput(NOT_ONE) from None
    finally:
        book.close()


def _cells(ws: Any) -> Iterator[tuple[int, tuple[Any, ...]]]:
    ws.reset_dimensions()  # what the sheet says its size is may be wrong: read what it holds
    return enumerate(ws.iter_rows(max_row=MAX_ROWS, max_col=MAX_COLUMNS + 1), start=1)


def _rows(ws: Any, max_rows: int) -> tuple[list[list[str | None]], list[int]]:
    """The rows with something in them (None: an empty cell), and where each is in the sheet."""
    rows: list[list[str | None]] = []
    numbers: list[int] = []
    size = 0
    for n, cells in _cells(ws):
        row = [None if c.value is None else text_of(c.value) for c in cells]
        if not any(v and v.strip() for v in row):
            continue
        if len(cells) > MAX_COLUMNS and row[MAX_COLUMNS]:
            raise InvalidInput(f"the sheet has more than {MAX_COLUMNS} columns: keep only the ones to run")
        for c in cells:
            if c.data_type == "e":
                raise InvalidInput(f"cell {c.coordinate} holds the error {c.value}: correct it in Excel and save again")
        size += sum(len(v) for v in row if v)
        if size > MAX_READ:
            raise InvalidInput("the sheet holds too much text: keep only the columns to run, or split it")
        rows.append(row)
        numbers.append(n)
        if len(rows) > max_rows + 1:
            break
    return rows, numbers


def _worked_out(data: bytes, name: str, rows: list[list[str | None]], numbers: list[int]) -> None:
    """A program that writes workbooks may leave a formula without its result, which reads as an empty cell: say so
    rather than run the row without it."""
    book = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        at = dict(zip(numbers, rows, strict=True))
        for n, cells in _cells(book[name]):
            if n > numbers[-1]:
                break
            for value, c in zip(at.get(n, ()), cells, strict=False):
                if value is None and c.data_type == "f":
                    raise InvalidInput(
                        f"cell {c.coordinate} is a formula without its result: open the file in Excel, save it and "
                        "upload it again"
                    )
    finally:
        book.close()


def write(rows: Iterable[list[Any]], title: str) -> bytes:
    """A workbook with one sheet. Text is written as text, never as a formula, whatever it starts with; numbers and
    yes/no as themselves."""
    book = Workbook(write_only=True)
    ws = book.create_sheet(title)
    ws.freeze_panes = "A2"
    for row in rows:
        ws.append([_written(ws, v) for v in row])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _written(ws: Any, value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int | float) and abs(value) < MAX_EXACT:  # not inf, nor nan (which compares as false)
        return value
    text = ILLEGAL_CHARACTERS_RE.sub("", str(value))
    cell = WriteOnlyCell(ws, text if len(text) <= MAX_TEXT else text[: MAX_TEXT - len(CUT)] + CUT)
    cell.data_type = "s"  # "=1+1" is what was written, not a sum to work out
    return cell
