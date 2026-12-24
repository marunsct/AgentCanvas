"""Data growth (OPS-12): old runs' events and recording move to the blob store and read back where people open them;
old finished conversations keep only their latest checkpoint; lists and reports can read a replica."""

from __future__ import annotations

import gzip
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import TEST_DATABASE_URL
from sqlalchemy import select, text, update
from test_publish import make_greeter
from test_retention import age, converse

from agentcanvas.db.models import Run, Thread
from agentcanvas.errors import Unavailable
from agentcanvas.services import run_archive
from agentcanvas.storage import blob

DAYS = 30


@pytest.fixture
async def settings(settings, tmp_path, request):
    """A folder blob store, runs archived after 30 days and checkpoints pruned after 30, unless a test asks for
    other settings (`@pytest.mark.parametrize("settings", [{...}], indirect=True)`)."""
    update_ = {
        "blob_store": "fs",
        "blob_fs_dir": str(tmp_path / "blobs"),
        "run_archive_days": DAYS,
        "checkpoint_prune_days": DAYS,
    }
    return settings.model_copy(update=update_ | getattr(request, "param", {}))


async def ended(app, thread_id: str, days: int) -> list[str]:
    """Make the conversation's runs (and the conversation) look as if they ended `days` ago; their ids."""
    when = datetime.now(UTC) - timedelta(days=days)
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(Run).where(Run.thread_id == thread_id).values(ended_at=when, started_at=when))
        await s.commit()
        ids = list((await s.scalars(select(Run.id).where(Run.thread_id == thread_id).order_by(Run.started_at))).all())
    await age(app, thread_id, days)
    return ids


async def stored(app, run_id: str) -> tuple:
    """What the row itself holds (past the column types)."""
    async with app.state.db.engine.connect() as c:
        sql = text("SELECT events, recording, archive_key, archived_at FROM run WHERE id = :id")
        return tuple((await c.execute(sql, {"id": run_id})).one())


def store() -> blob.BlobStore:
    current = blob.current()
    assert current is not None
    return current


def blob_path(settings, key: str) -> Path:
    return Path(settings.blob_fs_dir) / key


async def test_old_runs_move_to_the_blob_store_and_read_back_where_people_open_them(app, api_client, settings):
    wf = await make_greeter(api_client)
    await converse(api_client, wf, "th_old")
    await converse(api_client, wf, "th_new")
    [old] = await ended(app, "th_old", DAYS + 1)
    [new] = await ended(app, "th_new", DAYS - 1)
    before = (await api_client.get("/v1/threads/th_old/trajectory")).json()
    assert before["runs"][0]["children"]  # its steps, from the events
    events, recording, _, _ = await stored(app, old)
    assert events and recording  # in the row until now

    await app.state.retention.tick(datetime.now(UTC))

    events, recording, key, at = await stored(app, old)
    assert events is None and recording is None and at is not None
    assert key.startswith("runs/org_default/") and key.endswith(f"/{old}.jsonl.gz")
    lines = [json.loads(x) for x in gzip.decompress(blob_path(settings, key).read_bytes()).decode().splitlines()]
    assert lines[0] == {"v": 1, "run": old, "org": "org_default", "events": len(lines) - 2}
    assert lines[1]["recording"]["input"] == {"who": "Ada"}
    assert (await stored(app, new))[2] is None  # 29 days: still in the row

    # the conversation tree, the run's events, a test case from it and the person's own export read it back
    assert (await api_client.get("/v1/threads/th_old/trajectory")).json() == before
    case = await api_client.post(f"/v1/runs/{old}/test-case", json={"name": "from an archived run"})
    assert case.status_code == 201, case.text
    assert case.json()["input"] == {"who": "Ada"}
    export = (await api_client.get("/v1/me/export")).json()
    [run] = [r for c in export["conversations"] if c["id"] == "th_old" for r in c["runs"]]
    assert run["input"] == {"who": "Ada"} and run["output"]["out"] == "Hello Ada" and run["events"]
    replay = await api_client.get(f"/v1/runs/{old}/events")
    assert replay.status_code == 200 and "RUN_FINISHED" in replay.text

    # once is enough: the next tick neither writes it again nor touches the newer run
    blob_path(settings, key).unlink()
    await app.state.retention.tick(datetime.now(UTC))
    assert not blob_path(settings, key).exists() and (await stored(app, new))[2] is None
    with pytest.raises(Unavailable):  # a blob that cannot be read is an outage, never an empty run
        await run_archive.load(key)
    assert (await api_client.get("/v1/threads/th_old/trajectory")).status_code == 503


async def test_runs_still_going_or_waiting_stay_in_the_database(app, api_client):
    wf = await make_greeter(api_client)
    await converse(api_client, wf, "th_wait")
    [run] = await ended(app, "th_wait", DAYS + 5)
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(Run).where(Run.id == run).values(status="interrupted"))
        await s.commit()
    await app.state.retention.tick(datetime.now(UTC))
    assert (await stored(app, run))[2:] == (None, None)


@pytest.mark.parametrize("settings", [{"run_archive_days": 0}, {"blob_store": "db"}], indirect=True)
async def test_nothing_moves_when_it_is_off_or_there_is_no_blob_store(app, api_client):
    wf = await make_greeter(api_client)
    await converse(api_client, wf, "th_a")
    [run] = await ended(app, "th_a", DAYS + 10)
    await app.state.retention.tick(datetime.now(UTC))
    events, recording, key, at = await stored(app, run)
    assert events and recording and key is None and at is None


async def test_a_run_with_nothing_to_move_is_marked_and_not_looked_at_again(app, api_client, settings):
    wf = await make_greeter(api_client)
    await converse(api_client, wf, "th_a")
    [run] = await ended(app, "th_a", DAYS + 1)
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(Run).where(Run.id == run).values(events=None, recording=None))
        await s.commit()
    assert await run_archive.archive_runs(app.state.db, store(), datetime.now(UTC), DAYS, 60) == 0
    _, _, key, at = await stored(app, run)
    assert key is None and at is not None
    assert not (Path(settings.blob_fs_dir) / "runs").exists()


async def test_deleting_the_conversation_deletes_its_archived_runs(app, api_client, settings):
    wf = await make_greeter(api_client)
    await converse(api_client, wf, "th_gone")
    await converse(api_client, wf, "th_orphan")
    [gone] = await ended(app, "th_gone", DAYS + 1)
    [orphan] = await ended(app, "th_orphan", DAYS + 1)
    await app.state.retention.tick(datetime.now(UTC))
    keys = {r: (await stored(app, r))[2] for r in (gone, orphan)}
    assert all(blob_path(settings, k).exists() for k in keys.values())

    # retention deletes the conversation and, after the commit, its run's blob
    await age(app, "th_gone", 400)
    async with app.state.db.sessionmaker() as s:
        await s.execute(text("UPDATE organization SET retention_days = 100"))
        await s.commit()
    assert "th_gone" in await app.state.retention.tick(datetime.now(UTC))
    assert not blob_path(settings, keys[gone]).exists()

    # so does deleting it by hand
    await converse(api_client, wf, "th_by_hand")
    [by_hand] = await ended(app, "th_by_hand", DAYS + 1)
    await app.state.retention.archive_runs(datetime.now(UTC))
    key = (await stored(app, by_hand))[2]
    assert blob_path(settings, key).exists()
    assert (await api_client.delete("/v1/threads/th_by_hand")).status_code == 204
    assert not blob_path(settings, key).exists()

    # a row deleted where the code does not know the key (the whole organisation, say) is the daily sweep's
    async with app.state.db.sessionmaker() as s:
        await s.execute(text("DELETE FROM run WHERE id = :id"), {"id": orphan})
        await s.commit()
    from agentcanvas.storage import rows

    swept = await rows.sweep_orphans(app.state.db, store(), grace=timedelta(0))
    assert swept["runs"] == 1 and not blob_path(settings, keys[orphan]).exists()


def test_the_blob_keeps_events_and_recording_as_they_were():
    events = [{"type": "STEP_STARTED", "node": "n"}, {"type": "RUN_FINISHED", "output": {"x": 1}}]
    data = run_archive.pack("run_1", "org_a", events, {"input": {"q": "é"}})
    assert run_archive.unpack(data) == (
        {"v": 1, "run": "run_1", "org": "org_a", "events": 2},
        events,
        {"input": {"q": "é"}},
    )
    assert run_archive.unpack(run_archive.pack("run_2", "org_a", None, None))[1:] == (None, None)
    assert run_archive.unpack(run_archive.pack("run_3", "org_a", [], None))[1] == []
    with pytest.raises(ValueError):
        run_archive.unpack(gzip.compress(b'{"v": 99}\n'))


@pytest.mark.parametrize("settings", [{"encrypt_run_content": True}], indirect=True)
async def test_an_organisations_encrypted_run_content_stays_encrypted_in_the_blob(app, api_client, settings):
    wf = await make_greeter(api_client)
    await converse(api_client, wf, "th_secret")
    [run] = await ended(app, "th_secret", DAYS + 1)
    await app.state.retention.tick(datetime.now(UTC))
    key = (await stored(app, run))[2]
    raw = gzip.decompress(blob_path(settings, key).read_bytes()).decode()
    assert "Ada" not in raw and '"$enc":"g1"' in raw
    events, recording = await run_archive.load(key)
    assert recording["input"] == {"who": "Ada"} and events


# ------------------------------------------------------------------------------------------ checkpoints ----
postgres = pytest.mark.skipif(not TEST_DATABASE_URL, reason="only Postgres's checkpoint saver prunes")


async def history(api, thread_id: str) -> list:
    r = await api.get(f"/v1/threads/{thread_id}/history")
    assert r.status_code == 200, r.text
    return r.json()


@postgres
async def test_old_finished_conversations_keep_only_their_latest_checkpoint(app, api_client):
    wf = await make_greeter(api_client)
    for t in ("th_old", "th_recent", "th_waiting"):
        await converse(api_client, wf, t)
        await converse(api_client, wf, t)
    assert len(await history(api_client, "th_old")) > 1
    await age(app, "th_old", DAYS + 1)
    await age(app, "th_recent", DAYS - 1)
    await age(app, "th_waiting", DAYS + 1, status="interrupted")
    async with app.state.db.sessionmaker() as s:
        before = await s.scalar(select(Thread.updated_at).where(Thread.id == "th_old"))
    state = (await api_client.get("/v1/threads/th_old")).json()["values"]

    assert await app.state.retention.prune_checkpoints(datetime.now(UTC), ["org_default"]) == ["th_old"]

    assert len(await history(api_client, "th_old")) == 1
    assert (await api_client.get("/v1/threads/th_old")).json()["values"] == state  # where it was
    assert len(await history(api_client, "th_recent")) > 1 and len(await history(api_client, "th_waiting")) > 1
    async with app.state.db.sessionmaker() as s:
        thread = await s.get(Thread, "th_old")
        assert thread is not None and thread.pruned_at is not None
        assert thread.updated_at == before  # retention still counts from its last activity
    # done once; a conversation that carries on is pruned again only after it goes quiet again
    assert await app.state.retention.prune_checkpoints(datetime.now(UTC), ["org_default"]) == []
    await converse(api_client, wf, "th_old")
    assert len(await history(api_client, "th_old")) > 1


@postgres
async def test_a_legal_hold_keeps_every_checkpoint(app, api_client):
    from test_legal_hold import hold

    wf = await make_greeter(api_client)
    await converse(api_client, wf, "th_held")
    await converse(api_client, wf, "th_held")
    await age(app, "th_held", DAYS + 1)
    await hold(api_client, "workflow", wf)
    assert await app.state.retention.prune_checkpoints(datetime.now(UTC), ["org_default"]) == []
    assert len(await history(api_client, "th_held")) > 1


@pytest.mark.parametrize("settings", [{"checkpoint_prune_days": 0}], indirect=True)
async def test_every_checkpoint_stays_by_default_and_on_sqlite(app, api_client, settings):
    wf = await make_greeter(api_client)
    await converse(api_client, wf, "th_a")
    await converse(api_client, wf, "th_a")
    await age(app, "th_a", 400)
    async with app.state.db.sessionmaker() as s:
        await s.execute(text("UPDATE organization SET retention_days = 0"))
        await s.commit()
    await app.state.retention.tick(datetime.now(UTC))
    assert len(await history(api_client, "th_a")) > 1
    async with app.state.db.sessionmaker() as s:
        assert (await s.get(Thread, "th_a")).pruned_at is None  # type: ignore[union-attr]


def test_settings_say_what_will_not_happen():
    from agentcanvas.settings import Settings, setting_warnings

    def codes(**kw) -> set[str]:
        return {code for code, _ in setting_warnings(Settings(**kw), {})}

    assert "settings.run_archive_without_store" in codes(run_archive_days=30)
    assert "settings.run_archive_without_store" not in codes(run_archive_days=30, blob_store="fs", blob_fs_dir="/tmp/b")
    assert "settings.checkpoint_prune_needs_postgres" in codes(checkpoint_prune_days=30)
    pg = "postgresql://u:p@db/agentcanvas"
    assert "settings.checkpoint_prune_needs_postgres" not in codes(checkpoint_prune_days=30, database_url=pg)
    assert not {"settings.run_archive_without_store", "settings.checkpoint_prune_needs_postgres"} & codes()


# --------------------------------------------------------------------------------------- a read replica ----
@pytest.fixture
async def replica(settings, tmp_path):
    """A second SQLite file standing in for a streaming replica (a copy taken now: later writes never reach it)."""
    if not settings.database_url.startswith("sqlite"):
        pytest.skip("a file copy plays the replica on SQLite only")
    return tmp_path / "replica.db"


async def test_lists_and_reports_read_the_replica_and_everything_else_the_database(settings, replica, api_client):
    from agentcanvas.api.main import create_app

    wf = await make_greeter(api_client)
    await converse(api_client, wf, "th_before")
    source = Path(settings.database_url.split("///", 1)[1])
    shutil.copy(source, replica)
    for suffix in ("-wal", "-shm"):
        if Path(f"{source}{suffix}").exists():
            shutil.copy(f"{source}{suffix}", f"{replica}{suffix}")
    import httpx

    second = create_app(settings.model_copy(update={"database_read_url": f"sqlite+aiosqlite:///{replica}"}))
    async with (
        second.router.lifespan_context(second),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=second), base_url="http://test") as api,
    ):
        assert second.state.db.read_engine is not None
        await converse(api, wf, "th_after")  # written to the database, never to the copy
        assert (await api.get("/v1/threads/th_after")).status_code == 200  # a single conversation: the database
        listed = [t["id"] for t in (await api.get("/v1/threads")).json()["items"]]
        assert listed == ["th_before"]  # the list: the replica, as it was when copied
        spent = (await api.get("/v1/org/spending")).json()
        assert spent["total"]["runs"] == 1  # the report too


async def test_without_a_replica_the_lists_read_the_database(app, api_client):
    assert app.state.db.read_engine is None and app.state.db.read_sessionmaker is app.state.db.sessionmaker
    wf = await make_greeter(api_client)
    await converse(api_client, wf, "th_a")
    assert [t["id"] for t in (await api_client.get("/v1/threads")).json()["items"]] == ["th_a"]
