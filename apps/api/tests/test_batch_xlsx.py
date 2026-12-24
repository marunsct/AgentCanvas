"""Bulk runs from an Excel workbook (.xlsx): a sheet read as the text its CSV file would hold, a hostile or damaged file
refused before it costs anything, and results as a workbook whose text is never a formula."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date, datetime, time, timedelta

import pytest
from openpyxl import Workbook, load_workbook
from test_batch_runs import as_user, member_app, settle  # noqa: F401 - fixtures

from agentcanvas.errors import InvalidInput
from agentcanvas.services import workbooks
from agentcanvas.services.batch_runs import read_table


def book(rows: list[list], **more: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "People"
    for row in rows:
        ws.append(row)
    for name, others in more.items():
        extra = wb.create_sheet(name)
        for row in others:
            extra.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def changed(data: bytes, part: str, edit) -> bytes:
    """The workbook with one of its files changed (or added)."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        for name in z.namelist():
            if name != part:
                w.writestr(name, z.read(name))
        w.writestr(part, edit(z.read(part) if part in z.namelist() else b""))
    return out.getvalue()


SHEET = "xl/worksheets/sheet1.xml"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


async def upload(api, dep: str, data: bytes, path: str = "", name: str = "people.xlsx", **form):
    return await api.post(f"/v1/apps/{dep}/batches{path}", files={"file": (name, data, XLSX)}, data=form)


async def test_a_workbooks_sheet_runs_and_its_results_open_in_excel(app, api_client, member_app):  # noqa: F811
    dep = member_app
    both = book([["who"], ["Ada"]], Second=[["who"], ["Bo"], ["@Cy"]])
    r = await upload(api_client, dep, both, "/preview")
    assert r.status_code == 200, r.text
    seen = r.json()
    assert seen["sheets"] == ["People", "Second"] and seen["sheet"] == "People" and seen["rows"] == 1
    r = await upload(api_client, dep, both, "/preview", sheet="Second")
    assert r.json()["sheet"] == "Second" and r.json()["rows"] == 2 and r.json()["mapping"] == {"who": "who"}
    r = await upload(api_client, dep, both, sheet="Second")
    assert r.status_code == 201, r.text
    batch = r.json()
    await settle(app, batch["id"])
    base = f"/v1/apps/{dep}/batches/{batch['id']}/results"
    text = (await api_client.get(base)).text  # CSV unless asked otherwise, as before
    assert text.startswith("\ufeffrow,status,who") and "'@Cy" in text
    res = await api_client.get(base, params={"format": "xlsx"})
    assert res.status_code == 200 and res.headers["content-type"] == XLSX
    assert "people%20results.xlsx" in res.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(res.content)).active
    assert [[c.value for c in row] for row in ws.iter_rows()] == [
        ["row", "status", "who", "Greeting", "error"],
        [1, "done", "Bo", "Hello Bo", None],
        [2, "done", "@Cy", "Hello @Cy", None],
    ]
    assert (await api_client.get(base, params={"format": "pdf"})).status_code == 422
    r = await upload(api_client, dep, both, sheet="Third")
    assert r.status_code == 422 and "no sheet 'Third' (its sheets: People, Second)" in r.text


def test_cells_read_as_the_text_a_csv_file_would_hold():
    head = ["day", "at", "clock", "took", "n", "whole", "long", "yes", "text", "none"]
    row = [date(2026, 3, 31), datetime(2026, 3, 31, 9, 30), time(17, 5), timedelta(hours=26, minutes=3), 1234.5, 180.0,
           0.1 + 0.2, True, "  Zoë\n2nd  ", None]  # fmt: skip
    data = book([["", ""], head, row, [None] * 10, [None] * 7 + [False]])
    sheet = read_table(data, 10)
    assert sheet.columns == head and len(sheet.rows) == 2  # empty rows, before the header too, are left out
    assert sheet.rows[0] == {
        "day": "2026-03-31", "at": "2026-03-31T09:30:00", "clock": "17:05:00", "took": "26:03:00", "n": "1234.5",
        "whole": "180", "long": "0.3", "yes": "true", "text": "  Zoë\n2nd  ", "none": "",
    }  # fmt: skip
    assert sheet.rows[1]["yes"] == "false"
    assert read_table(b"day;n\n2026-03-31;1\n", 10).rows == [{"day": "2026-03-31", "n": "1"}]  # still CSV by content


def test_a_formula_is_its_result_and_one_without_a_result_is_refused():
    data = book([["who", "sum"], ["Ada", "=1+2"]])
    with pytest.raises(InvalidInput, match="cell B2 is a formula without its result: open the file in Excel"):
        read_table(data, 10)
    worked_out = changed(data, SHEET, lambda x: x.replace(b"<v />", b"<v>3</v>").replace(b"<v></v>", b"<v>3</v>"))
    assert read_table(worked_out, 10).rows == [{"who": "Ada", "sum": "3"}]

    def failed(x: bytes) -> bytes:
        x = x.replace(b'<c r="B2">', b'<c r="B2" t="e">')
        return x.replace(b"<v />", b"<v>#DIV/0!</v>").replace(b"<v></v>", b"<v>#DIV/0!</v>")

    broken = changed(data, SHEET, failed)
    with pytest.raises(InvalidInput, match="cell B2 holds the error #DIV/0!"):
        read_table(broken, 10)


def test_a_hidden_sheet_is_not_the_first():
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title, ws.sheet_state = "Lists", "hidden"
    ws.append(["secret"])
    shown = wb.create_sheet("People")
    shown.append(["who"])
    shown.append(["Ada"])
    out = io.BytesIO()
    wb.save(out)
    assert read_table(out.getvalue(), 10).sheet == "People"


def test_too_much_of_anything_is_refused(monkeypatch):
    with pytest.raises(InvalidInput, match="more than 2 rows"):
        read_table(book([["who"], ["a"], ["b"], ["c"]]), 2)
    with pytest.raises(InvalidInput, match="more than 200 columns"):
        read_table(book([[f"c{n}" for n in range(201)], ["x"]]), 2)
    repeated = book([["a", "b"], *[["x" * 30_000] * 100] * 7])  # one text, kept once and shown 700 times
    assert len(repeated) < 50_000
    with pytest.raises(InvalidInput, match="too much text"):
        read_table(repeated, 10)
    good = book([["who"], ["Ada"]])
    bomb = changed(good, "xl/media/big.bin", lambda _: b"\0" * (workbooks.MAX_UNPACKED + 1))
    assert len(bomb) < 200_000  # small on the wire, 80 MB unpacked: refused by what it declares, before any reading
    monkeypatch.setattr(workbooks, "_plain_xml", lambda *_: pytest.fail("it was unpacked"))
    with pytest.raises(InvalidInput, match="too large unpacked"):
        read_table(bomb, 10)
    monkeypatch.setattr(workbooks, "MAX_FILES", 5)
    with pytest.raises(InvalidInput, match="too large unpacked"):
        read_table(good, 10)


def test_a_sheet_that_claims_a_far_row_does_not_spin():
    far = changed(book([["who"], ["Ada"]]), SHEET, lambda x: x.replace(b'<row r="2"', b'<row r="99999999999999"'))
    with pytest.raises(InvalidInput):
        read_table(far, 10)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_entities_and_outside_references_are_refused(encoding):
    """No workbook needs a document type: it is where entity bombs and references to files and addresses live."""

    def edit(x: bytes) -> bytes:
        body = x.decode().split("?>", 1)[-1].replace("Ada", "&a;")
        return (f'<?xml version="1.0" encoding="{encoding}"?><!DOCTYPE x [<!ENTITY a "boom">]>' + body).encode(encoding)

    for part in (SHEET, "xl/sharedStrings.xml", "xl/workbook.xml", "[Content_Types].xml"):
        with pytest.raises(InvalidInput, match="not an Excel workbook"):
            read_table(changed(book([["who"], ["Ada"]]), part, edit), 10)
    odd = changed(
        book([["who"], ["Ada"]]), "xl/x.xml", lambda _: b'<?xml version="1.0" encoding="cp037"?>' + b"\x4c\x5a"
    )
    with pytest.raises(InvalidInput, match="not an Excel workbook"):  # an encoding that would hide one
        read_table(odd, 10)


def test_what_is_no_workbook_says_what_to_do():
    good = book([["who"], ["Ada"]])
    other = io.BytesIO()
    with zipfile.ZipFile(other, "w") as z:
        z.writestr("word/document.xml", "<x/>")
    for bad in (other.getvalue(), good[: len(good) // 2], changed(good, "xl/workbook.xml", lambda _: b"<nothing/>")):
        with pytest.raises(InvalidInput, match=r"save it as \.xlsx"):
            read_table(bad, 10)
    with pytest.raises(InvalidInput, match=r"old Excel file \(\.xls\) or one with a password"):
        read_table(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600, 10)
    with pytest.raises(InvalidInput, match="is empty"):
        read_table(book([]), 10)


def test_written_text_is_text_and_numbers_are_numbers():
    long = "x" * 40_000
    line = ["=HYPERLINK(1)", "+49 30", 12.5, True, None, 12345678901234567, "a\x07b", long, float("nan")]
    [got] = load_workbook(io.BytesIO(workbooks.write([line], "Results"))).active.iter_rows()
    assert [c.value for c in got[:7]] == ["=HYPERLINK(1)", "+49 30", 12.5, True, None, "12345678901234567", "ab"]
    assert (
        got[0].data_type == "s" and len(got[7].value) <= workbooks.MAX_TEXT and got[7].value.endswith("has all of it)")
    )
    assert got[8].value == "nan"


async def test_the_same_key_with_another_sheet_is_another_request(app, api_client, member_app):  # noqa: F811
    data = book([["who"], ["Ada"]], Second=[["who"], ["Bo"]])
    headers = {"Idempotency-Key": "k-1"}
    url = f"/v1/apps/{member_app}/batches"
    first = await api_client.post(url, files={"file": ("p.xlsx", data, XLSX)}, headers=headers)
    again = await api_client.post(url, files={"file": ("p.xlsx", data, XLSX)}, headers=headers)
    assert again.json()["id"] == first.json()["id"]
    r = await api_client.post(url, files={"file": ("p.xlsx", data, XLSX)}, data={"sheet": "Second"}, headers=headers)
    assert r.status_code == 422, json.dumps(r.json())
