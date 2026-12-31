"""Bulk runs (HELP-7): a CSV file run through an app, one run a row, a few rows at a time, each row the member's own
app run under every limit and hold; progress, rows, a results file and stopping, and nobody else's batches."""

from __future__ import annotations

import asyncio
import csv
import io
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from test_approvers import _member
from test_apps import app_on, publish
from test_project_access import act

from agentcanvas import i18n
from agentcanvas.api.deps import current_user
from agentcanvas.db.models import BatchItem, BatchRun, Run, Thread
from agentcanvas.errors import InvalidInput
from agentcanvas.runtime.runner import NEVER_STARTED
from agentcanvas.services import batch_runs
from agentcanvas.services.batch_runs import BatchJob, read_csv

CSV = "who,notes\nAda,first\nBo,second\nCy,third\n"


@pytest.fixture
def as_user(app):
    yield lambda user_id, role, **extra: act(app, user_id, role, **extra)
    app.dependency_overrides.pop(current_user, None)


async def upload(api, app_id: str, text: str = CSV, name: str = "people.csv", **form):
    data = {k: str(v) for k, v in form.items()}
    files = {"file": (name, text.encode(), "text/csv")}
    return await api.post(f"/v1/apps/{app_id}/batches", files=files, data=data)


async def settle(app, batch_id: str, rounds: int = 60) -> dict:
    """Drive the batch job until the batch is no longer running (the runs finish in the background)."""
    for _ in range(rounds):
        await app.state.batches.tick()
        for h in list(app.state.runner.handles.values()):
            await asyncio.wait_for(h.done.wait(), 10)
        async with app.state.db.sessionmaker() as s:
            b = await s.get(BatchRun, batch_id)
            if b is not None and b.status != "running":
                return {"status": b.status, "note": b.note}
        await asyncio.sleep(0.01)
    raise AssertionError("the batch did not finish")


@pytest.fixture
async def member_app(app, api_client, as_user):
    dep = await publish(api_client)
    await app_on(api_client, dep, output_layout=[{"field": "out", "label": "Greeting"}])
    await _member(app, "usr_u", "u@example.com", "user")
    as_user("usr_u", "user")
    return dep


async def test_a_run_only_user_runs_a_csv_through_an_app_one_run_a_row(app, api_client, member_app):
    """HELP-7 AC: the file's columns map to the form by name, every row becomes one of the member's own app runs
    (origin app, end user app:<dep>:<user>, labelled with the batch), and the results file has a line a row."""
    dep = member_app
    files = {"file": ("people.csv", CSV.encode(), "text/csv")}
    preview = (await api_client.post(f"/v1/apps/{dep}/batches/preview", files=files)).json()
    assert preview["columns"] == ["who", "notes"] and preview["rows"] == 3
    assert preview["mapping"] == {"who": "who"} and preview["sample"][0] == {"who": "Ada", "notes": "first"}
    async with app.state.db.sessionmaker() as s:
        assert (await s.scalars(select(BatchRun))).all() == []  # a preview starts nothing

    r = await upload(api_client, dep)
    assert r.status_code == 201, r.text
    batch = r.json()
    assert batch["status"] == "running" and batch["total"] == 3 and batch["counts"]["queued"] == 3
    assert batch["started_by"] == "usr_u" and batch["name"] == "people.csv"

    assert await settle(app, batch["id"]) == {"status": "done", "note": None}
    done = (await api_client.get(f"/v1/apps/{dep}/batches/{batch['id']}")).json()
    assert done["status"] == "done" and done["counts"]["success"] == 3 and done["ended_at"]

    rows = (await api_client.get(f"/v1/apps/{dep}/batches/{batch['id']}/rows")).json()
    assert [(i["position"], i["status"], i["input"]) for i in rows["items"]] == [
        (1, "success", {"who": "Ada"}), (2, "success", {"who": "Bo"}), (3, "success", {"who": "Cy"}),
    ]  # fmt: skip
    assert rows["items"][0]["result"] == [{"field": "out", "label": "Greeting", "kind": "text", "value": "Hello Ada"}]
    async with app.state.db.sessionmaker() as s:
        runs = (await s.execute(select(Run, Thread).join(Thread, Thread.id == Run.thread_id))).all()
    assert len(runs) == 3
    for run, thread in runs:
        assert run.origin == "app" and run.labels == {"channel": "app", "batch": batch["id"]}
        assert thread.deployment_id == dep and thread.end_user == f"app:{dep}:usr_u"
    # each row's run is one of the member's own: the app's run page opens it
    one = rows["items"][1]["run_id"]
    assert (await api_client.get(f"/v1/apps/{dep}/runs/{one}")).json()["result"][0]["value"] == "Hello Bo"

    res = await api_client.get(f"/v1/apps/{dep}/batches/{batch['id']}/results")
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/csv")
    assert "people%20results.csv" in res.headers["content-disposition"]
    lines = list(csv.reader(io.StringIO(res.text.lstrip("\ufeff"))))
    assert lines == [
        ["row", "status", "who", "Greeting", "error"], ["1", "done", "Ada", "Hello Ada", ""],
        ["2", "done", "Bo", "Hello Bo", ""], ["3", "done", "Cy", "Hello Cy", ""],
    ]  # fmt: skip
    mine = (await api_client.get(f"/v1/apps/{dep}/batches")).json()
    assert [b["id"] for b in mine["items"]] == [batch["id"]] and mine["next_cursor"] is None


async def test_every_row_is_checked_before_any_starts(app, api_client, member_app):
    dep = member_app
    r = await upload(api_client, dep, "name\nAda\n")
    assert r.status_code == 422 and "no column is named like" in r.text
    r = await upload(api_client, dep, "name\nAda\n", mapping='{"who": "nom"}')
    assert r.status_code == 422 and "no column 'nom'" in r.text
    r = await upload(api_client, dep, "name\nAda\n", mapping='{"whom": "name"}')
    assert r.status_code == 422 and "no field 'whom'" in r.text
    r = await upload(api_client, dep, "who\nAda\n\n,\n")  # empty rows are skipped, not run
    assert r.status_code == 201 and r.json()["total"] == 1, r.text
    r = await upload(api_client, dep, "who,x\n,1\nBo,2\n")
    assert r.status_code == 422 and "row 1: every mapped cell is empty" in r.text
    r = await upload(api_client, dep, "who,who\nA,B\n")
    assert r.status_code == 422 and "two columns are named 'who'" in r.text
    app.state.settings.batch_max_rows = 2
    try:
        r = await upload(api_client, dep, "who\nA\nB\nC\n")
        assert r.status_code == 422 and "more than 2 rows" in r.text
    finally:
        app.state.settings.batch_max_rows = 1000
    assert (await upload(api_client, dep, "\x00\x01binary")).status_code == 422


async def test_a_refused_file_is_explained_in_the_readers_language(api_client, member_app):
    async def said(text: str, **headers: str) -> dict:
        files = {"file": ("people.csv", text.encode(), "text/csv")}
        r = await api_client.post(f"/v1/apps/{member_app}/batches", files=files, headers=headers)
        assert r.status_code == 422, r.text
        return r.json()

    german = {i18n.READER: "de"}
    assert (await said("who,who\nA,B\n", **german))["detail"] == "zwei Spalten heißen 'who': Benennen Sie eine um"
    two = "who,x\n,1\n,2\n"
    assert (await said(two))["detail"] == "row 1: every mapped cell is empty; row 2: every mapped cell is empty"
    told = await said(two, **german)
    assert told["problems"] == [f"Zeile {n}: Alle zugeordneten Zellen sind leer" for n in (1, 2)]
    assert told["detail"] == "; ".join(told["problems"])


async def test_rows_run_a_few_at_a_time_and_two_servers_never_start_one_row_twice(app, api_client, member_app,
                                                                                  monkeypatch):  # fmt: skip
    """At most `concurrency` rows of a batch run at once (a row still running holds its place), whichever servers
    tick; each round a batch is one server's."""
    started: list[str] = []

    async def start(wf, **kw):  # the run is accepted and keeps running
        started.append(kw["thread_id"])

    monkeypatch.setattr(app.state.runner, "start", start)
    batch = (await upload(api_client, member_app, "who\n" + "\n".join(f"P{n}" for n in range(6)), concurrency=2)).json()
    assert batch["concurrency"] == 2
    other = BatchJob(app.state.db, app.state.runner, app.state.batches.admit)
    counted = await asyncio.gather(app.state.batches.tick(), other.tick())
    assert sorted(counted) == [0, 2] and len(started) == 2 and len(set(started)) == 2
    assert await app.state.batches.tick() == 0  # the two still run: no room
    got = (await api_client.get(f"/v1/apps/{member_app}/batches/{batch['id']}")).json()
    assert got["counts"]["running"] == 2 and got["counts"]["queued"] == 4

    app.state.settings.batch_concurrency = 3  # a person may ask for fewer than the server allows, never more
    try:
        assert (await upload(api_client, member_app, "who\nA\n", concurrency=9)).json()["concurrency"] == 3
    finally:
        app.state.settings.batch_concurrency = 4


async def test_the_next_row_starts_when_one_ends_not_at_the_next_look(app, api_client, member_app, monkeypatch):
    """Quick rows waited for the job's next look, so a bulk run did a few rows every two seconds however short they
    were. The rows at once stay within the batch's limit, and no row runs twice, also with a second server looking."""
    dep, runner = member_app, app.state.runner
    going: set[str] = set()
    most = 0
    real = runner.start

    async def start(*a, **kw):
        nonlocal most
        h = await real(*a, **kw)
        going.add(h.run_id)
        async with app.state.db.sessionmaker() as s:
            most = max(most, await batch_runs.in_flight(s, kw["labels"]["batch"]))
        return h

    monkeypatch.setattr(runner, "start", start)
    app.state.batches.interval_s = 60.0
    other = BatchJob(app.state.db, runner, app.state.batches.admit, 60.0)
    if hook := getattr(other, "on_run_finished", None):
        runner.finish_hooks.append(hook)
    app.state.batches.start()
    try:
        text = "who\n" + "".join(f"P{n}\n" for n in range(20))
        batch = (await upload(api_client, dep, text, concurrency=2)).json()
        other.start()  # both look when a row ends, at the same time
        async with asyncio.timeout(20):
            while (await api_client.get(f"/v1/apps/{dep}/batches/{batch['id']}")).json()["counts"]["success"] < 20:
                await asyncio.sleep(0.05)
    finally:
        await app.state.batches.stop()
        await other.stop()
    assert most <= 2 and len(going) == 20
    async with app.state.db.sessionmaker() as s:
        assert len((await s.scalars(select(Run.id))).all()) == 20


async def test_a_row_left_starting_by_a_stopped_server_starts_once(app, api_client, member_app):
    batch = (await upload(api_client, member_app, "who\nAda\nBo\n")).json()
    old = datetime.now(UTC) - timedelta(minutes=5)
    async with app.state.db.sessionmaker() as s:  # row 1: its run never started; row 2: it did
        await s.execute(
            update(BatchItem).where(BatchItem.batch_id == batch["id"], BatchItem.position == 1)
            .values(status="starting", thread_id="th_lost", started_at=old)
        )  # fmt: skip
        await s.commit()
    from agentcanvas.ir.models import Workflow
    from agentcanvas.services.apps import pinned

    async with app.state.db.sessionmaker() as s:
        from agentcanvas.db.models import Deployment

        wf = await pinned(s, await s.get(Deployment, member_app))
    h = await app.state.runner.start(wf, thread_id="th_ran", input={"who": "Bo"}, deployment_id=member_app)
    await asyncio.wait_for(h.done.wait(), 10)
    async with app.state.db.sessionmaker() as s:
        await s.execute(
            update(BatchItem).where(BatchItem.batch_id == batch["id"], BatchItem.position == 2)
            .values(status="starting", thread_id="th_ran", started_at=old)
        )  # fmt: skip
        await s.commit()
    assert isinstance(wf, Workflow)
    assert (await settle(app, batch["id"]))["status"] == "done"
    async with app.state.db.sessionmaker() as s:
        items = (await s.scalars(select(BatchItem).where(BatchItem.batch_id == batch["id"]))).all()
        ran = (await s.scalars(select(Run.thread_id))).all()
    assert {i.position: i.status for i in items} == {1: "started", 2: "started"}
    assert items[0].thread_id != "th_lost" and ran.count("th_ran") == 1 and len(ran) == 2


async def test_rows_wait_for_the_end_users_limits_and_for_holds(app, api_client, member_app, as_user):
    """AIQ-01 and AIQ-09 hold for every row: past the end user's runs a day the rest wait, and the batch says why;
    a hold on the deployment holds the rows back until it is released."""
    app.dependency_overrides.pop(current_user)
    assert (await api_client.put(f"/v1/deployments/{member_app}/limits", json={"runs_per_day": 2})).status_code == 200
    as_user("usr_u", "user")
    batch = (await upload(api_client, member_app)).json()
    for _ in range(5):
        await app.state.batches.tick()
        for h in list(app.state.runner.handles.values()):
            await asyncio.wait_for(h.done.wait(), 10)
    got = (await api_client.get(f"/v1/apps/{member_app}/batches/{batch['id']}")).json()
    assert got["status"] == "running" and got["counts"] == {**got["counts"], "success": 2, "queued": 1}
    assert got["note"].startswith("Waiting: ") and "2 runs a day" in got["note"] and got["waiting_until"]

    app.dependency_overrides.pop(current_user)
    await api_client.put(f"/v1/deployments/{member_app}/limits", json={})
    from agentcanvas.services import run_hold

    async with app.state.db.sessionmaker() as s:
        await run_hold.take(s, "org_default", "deployment", member_app, "checking", None, "usr_admin")
    app.state.run_holds.forget("org_default")
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(BatchRun).values(not_before=None))
        await s.commit()
    await app.state.batches.tick()
    as_user("usr_u", "user")
    got = (await api_client.get(f"/v1/apps/{member_app}/batches/{batch['id']}")).json()
    assert got["counts"]["queued"] == 1 and "checking" in got["note"], got


async def test_stopping_a_batch_starts_no_more_rows_and_stops_running_ones(app, api_client, member_app, monkeypatch):
    stopped: list[str] = []
    from agentcanvas.api.v1 import batches as api

    async def stop(session, runner, run_id):
        stopped.append(run_id)
        return {"cancelled": True}

    monkeypatch.setattr(api, "stop_run", stop)
    batch = (await upload(api_client, member_app, concurrency=1)).json()
    await app.state.batches.tick()  # row 1 starts (and finishes: its state is its run's)
    for h in list(app.state.runner.handles.values()):
        await asyncio.wait_for(h.done.wait(), 10)
    async with app.state.db.sessionmaker() as s:  # pretend row 1's run still runs
        item = await s.get(BatchItem, (batch["id"], 1))
        await s.execute(update(Run).where(Run.thread_id == item.thread_id).values(status="running"))
        await s.commit()
    r = await api_client.post(f"/v1/apps/{member_app}/batches/{batch['id']}/cancel")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "cancelled" and out["counts"]["cancelled"] == 2 and len(stopped) == 1
    assert await app.state.batches.tick() == 0  # nothing more starts
    lines = list(csv.reader(io.StringIO((await api_client.get(
        f"/v1/apps/{member_app}/batches/{batch['id']}/results")).text.lstrip("\ufeff"))))  # fmt: skip
    assert [line[1] for line in lines[1:]] == ["running", "stopped", "stopped"]


async def test_failed_rows_run_again_in_the_same_batch_and_started_ones_only_when_asked(
    app, api_client, member_app, as_user, monkeypatch
):
    """A bulk run with failed rows could only be repeated whole. A row that never started did nothing, so it is safe to
    repeat; one that failed on the way may have sent something, so it takes the person's word."""
    dep, runner = member_app, app.state.runner
    url = f"/v1/apps/{dep}/batches"
    real = runner.start

    async def start(*a, **kw):
        if "Bo" in str(a) + str(kw):
            raise InvalidInput("the policy refuses Bo")
        return await real(*a, **kw)

    monkeypatch.setattr(runner, "start", start)
    batch = (await upload(api_client, dep)).json()["id"]
    r = await api_client.post(f"{url}/{batch}/retry")
    assert r.status_code == 409 and "still going" in r.text
    await settle(app, batch)
    monkeypatch.setattr(runner, "start", real)

    async def fails(position: int) -> str:
        async with app.state.db.sessionmaker() as s:
            thread = await s.scalar(
                select(BatchItem.thread_id).where(BatchItem.batch_id == batch, BatchItem.position == position)
            )
            await s.execute(update(Run).where(Run.thread_id == thread).values(status="error", error="mail server gone"))
            await s.commit()
            return await s.scalar(select(Run.id).where(Run.thread_id == thread))

    async def state() -> tuple[dict, list]:
        one = (await api_client.get(f"{url}/{batch}")).json()
        items = (await api_client.get(f"{url}/{batch}/rows")).json()["items"]
        return one, [(i["status"], i["run_id"]) for i in items]

    third = await fails(3)
    one, before = await state()
    assert one["counts"]["error"] == 2 and one["never_started"] == 1

    as_user("usr_v", "user")
    assert (await api_client.post(f"{url}/{batch}/retry")).status_code == 404  # another person's
    as_user("usr_u", "user")

    r = await api_client.post(f"{url}/{batch}/retry")  # only Bo, whose run never started
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "running" and r.json()["ended_at"] is None and r.json()["counts"]["queued"] == 1
    assert (await settle(app, batch))["status"] == "done"
    one, after = await state()
    assert after[0] == before[0] and after[1][0] == "success" and after[2] == ("error", third)
    assert one["counts"]["error"] == 1 and one["never_started"] == 0

    async with app.state.db.sessionmaker() as s:  # its server stopped before the run's first step: nothing ran
        await s.execute(update(Run).where(Run.id == third).values(error=NEVER_STARTED))
        await s.commit()
    assert (await state())[0]["never_started"] == 1
    await fails(3)

    r = await api_client.post(f"{url}/{batch}/retry")
    assert r.status_code == 409 and "would be done again" in r.text
    assert (await state())[1] == after  # nothing was queued
    r = await api_client.post(f"{url}/{batch}/retry", json={"repeat_started": True})
    assert r.status_code == 200, r.text
    await settle(app, batch)
    one, last = await state()
    assert last[:2] == after[:2] and last[2][0] == "success" and last[2][1] != third
    assert one["counts"]["success"] == 3 and one["total"] == 3
    r = await api_client.post(f"{url}/{batch}/retry", json={"repeat_started": True})
    assert r.status_code == 409 and "no row" in r.text


async def test_each_person_sees_only_their_own_batches_and_builders_see_the_projects(app, api_client, member_app,
                                                                                     as_user):  # fmt: skip
    batch = (await upload(api_client, member_app)).json()
    await _member(app, "usr_v", "v@example.com", "user")
    as_user("usr_v", "user")
    assert (await api_client.get(f"/v1/apps/{member_app}/batches")).json()["items"] == []
    for path in ("", "/rows", "/results"):
        assert (await api_client.get(f"/v1/apps/{member_app}/batches/{batch['id']}{path}")).status_code == 404
    assert (await api_client.post(f"/v1/apps/{member_app}/batches/{batch['id']}/cancel")).status_code == 404
    assert (await api_client.get("/v1/projects/prj_default/batches")).status_code == 403  # a user is no builder
    assert (await api_client.post(f"/v1/batches/{batch['id']}/cancel")).status_code == 403

    app.dependency_overrides.pop(current_user)  # the builder
    live = (await api_client.get("/v1/projects/prj_default/batches")).json()
    assert [(b["id"], b["started_by"], b["title"]) for b in live["items"]] == [(batch["id"], "usr_u", "Greeter")]
    assert (await api_client.get(f"/v1/batches/{batch['id']}")).json()["total"] == 3
    await settle(app, batch["id"])
    assert "Hello Cy" in (await api_client.get(f"/v1/batches/{batch['id']}/results")).text
    r = await api_client.post(f"/v1/batches/{batch['id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "done"  # already done: stopping changes nothing


async def test_an_app_switched_off_stops_its_batches(app, api_client, member_app, as_user):
    batch = (await upload(api_client, member_app)).json()
    app.dependency_overrides.pop(current_user)
    await app_on(api_client, member_app, enabled=False)
    await app.state.batches.tick()
    async with app.state.db.sessionmaker() as s:
        b = await s.get(BatchRun, batch["id"])
        assert b.status == "cancelled" and "switched off" in (b.note or "")
        assert {i.status for i in (await s.scalars(select(BatchItem))).all()} == {"cancelled"}


async def test_a_retried_upload_with_the_same_idempotency_key_makes_one_batch(app, api_client, member_app):
    files = {"file": ("people.csv", CSV.encode(), "text/csv")}
    first = await api_client.post(f"/v1/apps/{member_app}/batches", files=files, headers={"Idempotency-Key": "k-1"})
    again = await api_client.post(f"/v1/apps/{member_app}/batches", files=files, headers={"Idempotency-Key": "k-1"})
    assert first.status_code == again.status_code == 201
    assert again.headers.get("idempotency-replayed") == "true" and again.json()["id"] == first.json()["id"]
    async with app.state.db.sessionmaker() as s:
        assert len((await s.scalars(select(BatchRun))).all()) == 1


async def test_a_chat_app_takes_no_csv(app, api_client):
    dep = await publish(api_client)
    await app_on(api_client, dep, mode="chat")
    r = await upload(api_client, dep, "message\nhi\n")
    assert r.status_code == 422 and "bulk runs are for form apps" in r.text


def test_the_file_is_read_as_spreadsheets_write_it():
    excel = "\ufeffwho;notes\r\nZoë;a\r\n".encode()  # UTF-8 with Excel's mark, semicolons (a European locale)
    assert read_csv(excel, 10).rows == [{"who": "Zoë", "notes": "a"}]
    windows = "who\tnotes\nZo\xeb\tb\n".encode("cp1252")  # Windows-1252, tabs
    assert read_csv(windows, 10).rows == [{"who": "Zoë", "notes": "b"}]
    quoted = b'who,notes\n"Ada, Countess","line one\nline two"\nBo\n'
    assert read_csv(quoted, 10).rows == [
        {"who": "Ada, Countess", "notes": "line one\nline two"}, {"who": "Bo", "notes": ""}
    ]  # fmt: skip


def test_a_result_a_spreadsheet_would_run_as_a_formula_is_written_as_text():
    """CSV injection: the results hold AI-written text, and a cell starting with = + - @ is a formula in Excel."""
    for evil in ('=HYPERLINK("http://x")', "+1", "-2+3", "@SUM(A1)", "\t=1"):
        assert batch_runs._cell(evil) == "'" + evil
    assert batch_runs._cell("Hello") == "Hello" and batch_runs._cell({"a": 1}) == '{"a": 1}'
    assert batch_runs._cell([{"kind": "file", "id": "fil_1", "name": "a.pdf"}]) == "a.pdf"


async def test_bulk_runs_go_with_the_organisations_retention(app, api_client, member_app):
    batch = (await upload(api_client, member_app, "who\nAda\n")).json()
    await settle(app, batch["id"])
    job = app.state.retention
    assert await job.expire_batches(datetime.now(UTC), [("org_default", 30)]) == 0  # ended just now: kept
    later = datetime.now(UTC) + timedelta(days=31)
    assert await job.expire_batches(later, [("org_default", 0)]) == 0  # kept for ever
    assert await job.expire_batches(later, [("org_default", 30)]) == 1
    async with app.state.db.sessionmaker() as s:
        assert (await s.scalars(select(BatchItem))).all() == []


async def test_a_legal_hold_keeps_its_bulk_runs_from_retention(app, api_client, member_app):
    from agentcanvas.db.models import LegalHold

    batch = (await upload(api_client, member_app, "who\nAda\n")).json()
    await settle(app, batch["id"])
    later = datetime.now(UTC) + timedelta(days=31)
    for scope, target in (("deployment", member_app), ("user", "usr_u"), ("org", None)):
        async with app.state.db.sessionmaker() as s:
            s.add(LegalHold(id=f"lgh_{scope}", org_id="org_default", scope=scope, target_id=target, reason="matter"))
            await s.commit()
        assert await app.state.retention.expire_batches(later, [("org_default", 30)]) == 0, scope
        async with app.state.db.sessionmaker() as s:
            await s.execute(update(LegalHold).where(LegalHold.id == f"lgh_{scope}").values(released_at=later))
            await s.commit()
    assert await app.state.retention.expire_batches(later, [("org_default", 30)]) == 1  # released: it goes


async def test_erasing_a_member_deletes_their_batches_rows_and_all_unless_held(app, api_client, member_app):
    """FIX-1 (HELP-7 follow-up): a bulk run's rows keep their inputs; erasing the member who started it deletes them,
    except in a deployment a legal hold covers."""
    r = await upload(api_client, member_app)
    assert r.status_code == 201, r.text
    batch = r.json()["id"]
    app.dependency_overrides.pop(current_user, None)  # the admin erases
    held = await api_client.post("/v1/org/legal-holds", json={"scope": "deployment", "target_id": member_app,
                                                              "reason": "Matter 7"})  # fmt: skip
    assert held.status_code == 201, held.text
    r = await api_client.post("/v1/org/members/usr_u/erase", json={"reason": "DSAR"})
    assert r.status_code == 200, r.text
    assert (r.json()["batches"], r.json()["held"]) == (0, 1)  # kept with what the hold covers
    async with app.state.db.sessionmaker() as s:
        assert await s.get(BatchRun, batch) is not None
    r = await api_client.post(f"/v1/org/legal-holds/{held.json()['id']}/release", json={"reason": "closed"})
    assert r.status_code == 200, r.text
    r = await api_client.post("/v1/org/members/usr_u/erase", json={"reason": "DSAR"})
    assert r.status_code == 200, r.text
    assert (r.json()["batches"], r.json()["held"]) == (1, 0)
    async with app.state.db.sessionmaker() as s:
        assert await s.get(BatchRun, batch) is None
        assert (await s.scalars(select(BatchItem).where(BatchItem.batch_id == batch))).all() == []


async def test_a_members_data_export_lists_their_bulk_runs_with_each_rows_input(app, api_client, member_app):
    """FIX-2 (GDPR Art. 15, FIX-1 follow-up): erasure deletes a member's bulk runs, so their export shows them: the
    batch and each row with its input (decrypted, as the member sent it), in the export they ask for themselves and
    in the one an admin downloads; another member's batches stay out."""
    r = await upload(api_client, member_app)
    assert r.status_code == 201, r.text
    batch = r.json()["id"]
    mine = (await api_client.get("/v1/me/export")).json()
    assert [b["id"] for b in mine["bulk_runs"]] == [batch]
    got = mine["bulk_runs"][0]
    assert (got["deployment_id"], got["name"], got["total"]) == (member_app, "people.csv", 3)
    assert [(i["position"], i["input"]) for i in got["rows"]] == [
        (1, {"who": "Ada"}), (2, {"who": "Bo"}), (3, {"who": "Cy"})
    ]  # fmt: skip
    app.dependency_overrides.pop(current_user, None)  # the admin answers the request
    theirs = (await api_client.get("/v1/org/members/usr_u/export")).json()
    assert theirs["bulk_runs"] == mine["bulk_runs"]
    await _member(app, "usr_v", "v@example.com", "user")
    assert (await api_client.get("/v1/org/members/usr_v/export")).json()["bulk_runs"] == []
