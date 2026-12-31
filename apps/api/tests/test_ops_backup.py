"""OPS-6: backups into a folder or a bucket and restores from them (python -m agentcanvas.ops.backup / .restore).

A backup is the database, the workspaces and a manifest written last, with each file's size and sha256 and what a
restore needs to decrypt, by id and check value only. The oldest are deleted past the number kept. A restore refuses,
before changing anything, a damaged file, a backup from a later release and a server without the backup's keys; and
brings the database and the workspaces back, into either kind of workspace storage."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sqlite3
import threading
from itertools import pairwise
from pathlib import Path

import httpx
import pytest
from fake_s3 import ACCESS_KEY, SECRET_KEY, FakeS3
from sqlalchemy import select

from agentcanvas.db.models import Project
from agentcanvas.db.session import checkpoints_beside
from agentcanvas.ops import archive, backup, restore
from agentcanvas.ops.archive import Refused
from agentcanvas.storage import blob
from agentcanvas.workspace import Workspace
from agentcanvas.workspace.remote import WorkspaceSync

P = "/v1/projects/prj_default"


@contextlib.asynccontextmanager
async def server(settings):
    """One API process on these settings (started and stopped around a backup or a restore)."""
    from agentcanvas.api.main import create_app

    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            yield app, c


def s3_settings(settings, fake: FakeS3):
    return settings.model_copy(update={
        "backup_target": "s3", "blob_s3_endpoint": "http://minio.local:9000", "blob_s3_region": "eu-west-1",
        "backup_s3_bucket": fake.bucket, "backup_s3_prefix": "dr", "blob_s3_access_key_id": ACCESS_KEY,
        "blob_s3_secret_access_key": SECRET_KEY,
    })  # fmt: skip


def args(command: str, **kw) -> argparse.Namespace:
    base = {"command": command, "name": "latest", "source": None, "into": "", "dir": "", "ignore_keys": False,
            "wait_idle": 0.0, "before": "", "yes": True}  # fmt: skip
    return argparse.Namespace(**{**base, **kw})


async def seed(c: httpx.AsyncClient, text: str) -> None:
    assert (await c.put(f"{P}/files/scripts/kept.py", json={"content": text})).status_code == 200
    assert (await c.put(f"{P}/secrets/API_TOKEN", json={"value": "tok-backup-secret-123"})).status_code == 204


async def test_a_backup_to_a_bucket_names_its_keys_by_id_and_never_holds_one(settings, monkeypatch):
    monkeypatch.setenv("LANGGRAPH_AES_KEY", "0123456789abcdef0123456789abcdef")
    fake = FakeS3()
    async with server(settings) as (_, c):
        await seed(c, "A = 1\n")
    out = await backup.run(s3_settings(settings, fake), transport=fake.transport())
    name = out["backup"]
    kind = "sqlite" if settings.database_url.startswith("sqlite") else "postgresql"
    assert out["database"] == kind and out["workspaces"] == "volume" and out["projects"] >= 1
    second = [f"{name}.checkpoints.sqlite"] if kind == "sqlite" else []
    assert {k.removeprefix("dr/") for k in fake.objects} == {
        f"{name}.dump", *second, f"{name}.workspaces.tar.gz", f"{name}.manifest.json"}  # fmt: skip
    text = fake.objects[f"dr/{name}.manifest.json"][0].decode()
    manifest = json.loads(text)
    for file, want in manifest["files"].items():
        data = fake.objects[f"dr/{file}"][0]
        assert want["bytes"] == len(data)
        import hashlib

        assert want["sha256"] == hashlib.sha256(data).hexdigest()
        assert f'"{file}": {{"bytes"' in text  # one file a line: infra/scripts/restore.sh reads it so
    keys = manifest["keys"]
    assert keys["master_key"].startswith("local:") and keys["data_keys_wrapped_by"] == [keys["master_key"]]
    assert keys["secret_key_check"] == archive.key_check(settings.secret_key)
    assert keys["checkpoint_key_check"] == archive.key_check("0123456789abcdef0123456789abcdef")
    assert settings.secret_key not in text and "0123456789abcdef" not in text
    assert manifest["alembic_revision"] and manifest["version"]


async def test_the_oldest_backups_go_past_the_number_kept(settings, tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    for old in ("agentcanvas-20240101T000000Z", "agentcanvas-20240102T000000Z", "agentcanvas-20240103T000000Z"):
        for suffix in archive.SUFFIXES:
            (folder / f"{old}{suffix}").write_text("x")
    (folder / "agentcanvas-20240104T000000Z.dump").write_text("a backup that failed half-way")
    (folder / "agentcanvas-29990101T000000Z.dump").write_text("one being written now")
    (folder / "notes.txt").write_text("not a backup: left alone")
    async with server(settings) as (_, c):
        await seed(c, "A = 1\n")
    out = await backup.run(settings, to=f"fs:{folder}", keep=2)
    assert out["deleted"] == [
        "agentcanvas-20240101T000000Z", "agentcanvas-20240102T000000Z", "agentcanvas-20240104T000000Z",
    ]  # fmt: skip
    left = sorted(p.name for p in folder.iterdir())
    assert f"{out['backup']}.manifest.json" in left and "agentcanvas-20240103T000000Z.manifest.json" in left
    assert "agentcanvas-29990101T000000Z.dump" in left and "notes.txt" in left
    gone = ("agentcanvas-20240101", "agentcanvas-20240102", "agentcanvas-20240104")
    assert not [n for n in left if n.startswith(gone)]


def _manifest(revision: str) -> str:
    return archive.Manifest("x", "", "1", revision, "postgresql", "none").render()


@pytest.mark.parametrize("where", ["folder", "bucket"])
async def test_pre_upgrade_backups_never_push_out_nightly_ones_nor_the_one_before_the_migration(
    settings, tmp_path, where
):
    """Every helm upgrade makes a pre-upgrade backup, one that only changes values too: seven in a day left no nightly
    backup, and no backup from before the last migration."""
    fake = FakeS3()
    cfg = s3_settings(settings, fake) if where == "bucket" else settings
    to = "s3" if where == "bucket" else f"fs:{tmp_path / 'backups'}"
    target = archive.target_from(cfg, to, fake.transport())

    async def made(name: str, revision: str = "new") -> None:
        for suffix in (".dump", ".manifest.json"):
            await target.store.put(f"agentcanvas-{name}{suffix}", _manifest(revision).encode())

    nightly = [f"2026122{d}T031700Z" for d in range(1, 5)]
    for n in nightly:
        await made(n, "old")
    await made("20261224T100000Z-pre-upgrade", "older")
    await made("20261224T110000Z-pre-upgrade", "old")  # before the last migration
    for minute in range(10, 17):  # values only
        await made(f"20261224T12{minute}00Z-pre-upgrade")
    assert await backup.prune(target, 2, "pre-upgrade", "new") == [
        "agentcanvas-20261224T100000Z-pre-upgrade",
        *[f"agentcanvas-20261224T12{m}00Z-pre-upgrade" for m in range(10, 15)],
    ]
    left = await target.names()
    assert "agentcanvas-20261224T110000Z-pre-upgrade" in left
    assert [n for n in left if not archive.label_of(n)] == [f"agentcanvas-{n}" for n in reversed(nightly)]
    # and the nightly job counts only its own
    assert await backup.prune(target, 3) == [f"agentcanvas-{nightly[0]}"]
    assert sum(n.endswith("-pre-upgrade") for n in await target.names()) == 3
    await target.aclose()


async def test_a_restore_refuses_a_damaged_file_or_a_later_release_before_changing_anything(settings, tmp_path):
    fake = FakeS3()
    cfg = s3_settings(settings, fake)
    async with server(settings) as (_, c):
        await seed(c, "A = 1\n")
    name = (await backup.run(cfg, transport=fake.transport()))["backup"]
    target = archive.target_from(cfg, transport=fake.transport())
    good = await restore.fetch(cfg, target, "latest", tmp_path / "ok")
    assert good.name == name

    dump_key = f"dr/{name}.dump"
    data, when = fake.objects[dump_key]
    fake.objects[dump_key] = (data[:-1] + bytes([data[-1] ^ 1]), when)
    with pytest.raises(Refused, match="does not match its sha256"):
        await restore.command(cfg, args("run", name=name), transport=fake.transport())
    fake.objects[dump_key] = (data, when)

    key = f"dr/{name}.manifest.json"
    manifest = json.loads(fake.objects[key][0])
    manifest["alembic_revision"], manifest["version"] = "ffffffffffff", "99.0.0"
    fake.objects[key] = (json.dumps(manifest).encode(), fake.objects[key][1])
    with pytest.raises(Refused, match="later release"):
        await restore.fetch(cfg, target, name, tmp_path / "later")
    await target.aclose()
    # the database was never touched: the workspace file and the secret are still there
    async with server(settings) as (_, c):
        assert (await c.get(f"{P}/files/scripts/kept.py")).json()["content"] == "A = 1\n"


async def test_a_restore_refuses_a_server_without_the_backups_keys(settings, tmp_path, monkeypatch):
    monkeypatch.setenv("LANGGRAPH_AES_KEY", "0123456789abcdef0123456789abcdef")
    async with server(settings) as (_, c):
        await seed(c, "A = 1\n")
    folder = tmp_path / "backups"
    await backup.run(settings, to=f"fs:{folder}")
    target = archive.target_from(settings, f"fs:{folder}")
    other = settings.model_copy(update={"secret_key": "another-secret-key-of-at-least-32-characters!!"})
    with pytest.raises(Refused) as refused:
        await restore.fetch(other, target, "latest", tmp_path / "x")
    assert "local:" in str(refused.value) and "AGENTCANVAS_SECRET_KEY" in str(refused.value)
    assert "another-secret-key" not in str(refused.value)
    # the old key kept as a previous master key unwraps the data keys; the secret key still differs
    monkeypatch.delenv("LANGGRAPH_AES_KEY")
    with pytest.raises(Refused, match="LANGGRAPH_AES_KEY is not set"):
        await restore.fetch(settings, target, "latest", tmp_path / "y")
    assert await restore.fetch(settings, target, "latest", tmp_path / "z", ignore_keys=True)


async def test_a_backup_comes_back_whole_after_a_loss(settings, tmp_path):
    """SQLite round trip: what was saved after the backup is gone again, what was before it is back."""
    folder = tmp_path / "backups"
    async with server(settings) as (_, c):
        await seed(c, "A = 1\n")
        wf = (await c.post(f"{P}/workflows", json={"name": "Kept"})).json()["id"]
    await backup.run(settings, to=f"fs:{folder}")
    async with server(settings) as (_, c):
        assert (await c.delete(f"/v1/workflows/{wf}")).status_code == 204
        await c.put(f"{P}/files/scripts/kept.py", json={"content": "A = 2\n"})
        await c.put(f"{P}/files/scripts/after.py", json={"content": "LATER = 1\n"})
    with pytest.raises(Refused, match="--yes"):
        await restore.command(settings, args("run", source=f"fs:{folder}", yes=False))
    out = await restore.command(settings, args("run", source=f"fs:{folder}"))
    assert out["restored"] is True
    async with server(settings) as (_, c):
        assert (await c.get(f"/v1/workflows/{wf}")).status_code == 200
        assert (await c.get(f"{P}/files/scripts/kept.py")).json()["content"] == "A = 1\n"
        assert (await c.get(f"{P}/files/scripts/after.py")).status_code == 404
        names = [s["name"] for s in (await c.get(f"{P}/secrets")).json()]
        assert "API_TOKEN" in names


def approval(wf_id: str) -> dict:
    """Set a word, wait for a person, then set another."""
    set_ = lambda i, name, field: {"id": i, "type": "core.set", "name": name, "config": {"values": {field: name}}}  # noqa: E731
    flow = ["START", "n_a", "n_ok", "n_b", "END"]
    return {
        "id": wf_id, "name": "Asks",
        "state": {"channels": [{"name": "before"}, {"name": "after"}, {"name": "ok", "type": {"type": "boolean"}}]},
        "nodes": [set_("n_a", "first", "before"), set_("n_b", "second", "after"),
                  {"id": "n_ok", "type": "core.approval", "name": "ask", "config": {"show": "before", "output": "ok"}}],
        "edges": [{"id": f"e{i}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}
                  for i, (a, b) in enumerate(pairwise(flow))],
    }  # fmt: skip


def two_files(settings) -> Path:
    """The file beside the SQLite database (Postgres keeps the conversations' state in the database itself)."""
    if not settings.database_url.startswith("sqlite"):
        pytest.skip("SQLite only")
    return checkpoints_beside(Path(backup.sqlite_path(settings.database_url)))


async def paused(c: httpx.AsyncClient, thread: str) -> str:
    wf = (await c.post(f"{P}/workflows", json={"name": "Asks"})).json()["id"]
    r = await c.put(f"/v1/workflows/{wf}", json={"ir": approval(wf)}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    ran = await c.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {}, "thread_id": thread})
    assert '"interrupted"' in ran.text, ran.text
    return wf


async def approve(c: httpx.AsyncClient, thread: str) -> str:
    return (await c.post(f"/v1/threads/{thread}/resume", json={"value": {"approved": True}})).text


async def test_a_run_waiting_for_a_person_goes_on_after_a_restore(settings, tmp_path, capsys):
    """T-8: with SQLite the state a paused run goes on from is in a second file, which no backup had."""
    source, beside = f"fs:{tmp_path / 'backups'}", two_files(settings)
    async with server(settings) as (_, c):
        await paused(c, "th_asks")
        made = await backup.run(settings, to=source)  # while the server runs
    for f in tmp_path.glob("**/*.db*"):  # the disk is lost
        f.unlink()
    assert not beside.exists()
    out = await restore.command(settings, args("run", source=source))
    async with server(settings) as (_, c):
        text = await approve(c, "th_asks")
        assert "RUN_FINISHED" in text and '"after":"second"' in text.replace(" ", ""), text
    assert made["conversations"] == "file" and "missing" not in out and out["check"]["paused_without_state"] == 0


async def test_a_backup_from_before_the_second_file_restores_and_says_what_is_missing(settings, tmp_path, capsys):
    folder, beside = tmp_path / "backups", two_files(settings)
    async with server(settings) as (_, c):
        await paused(c, "th_old")
    name = (await backup.run(settings, to=f"fs:{folder}"))["backup"]
    (folder / f"{name}.checkpoints.sqlite").unlink()  # as an earlier release made it
    manifest = json.loads((folder / f"{name}.manifest.json").read_text())
    del manifest["conversations"], manifest["files"][f"{name}.checkpoints.sqlite"]
    (folder / f"{name}.manifest.json").write_text(json.dumps(manifest))
    main = Path(backup.sqlite_path(settings.database_url))
    kept = beside.read_bytes()
    out = await restore.command(settings, args("run", source=f"fs:{folder}"))
    assert out["restored"] and "waiting for a person" in out["missing"]
    assert beside.read_bytes() == kept  # all there is left of it: not thrown away
    assert out["check"]["paused_without_state"] == 0
    listed = await restore.command(settings, args("list", source=f"fs:{folder}"))
    assert "saved state" in listed["backups"][0]["missing"]

    for f in main.parent.glob(f"{main.stem}*"):  # onto a new disk
        f.unlink()
    capsys.readouterr()
    out = await restore.command(settings, args("run", source=f"fs:{folder}"))
    assert out["restored"] and out["check"] == {**out["check"], "complete": False, "paused_without_state": 1}
    assert "Asks, conversation th_old" in capsys.readouterr().err


async def test_the_restored_files_belong_together(settings, tmp_path):
    """What the server wrote after the backup, its unfinished write-ahead logs included, does not come through."""
    source, beside = f"fs:{tmp_path / 'backups'}", two_files(settings)
    async with server(settings) as (_, c):
        await paused(c, "th_one")
    beside.unlink()
    assert (await backup.run(settings, to=source))["conversations"] == "none"  # a server that never saved any
    async with server(settings) as (_, c):
        await paused(c, "th_two")
    Path(f"{beside}-wal").write_bytes(b"left")
    assert "missing" not in await restore.command(settings, args("run", source=source))
    assert not beside.exists() and not Path(f"{beside}-wal").exists()


def test_both_files_are_copied_as_they_were_at_one_instant(tmp_path):
    """A server that writes one file and then the other, all the time: the copies never disagree by more than the
    write that was going on."""
    files = [tmp_path / "a.db", tmp_path / "a.checkpoints.db"]
    for f in files:
        conn = sqlite3.connect(f)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE t (n INTEGER)")
        conn.execute("INSERT INTO t VALUES (0)")
        conn.execute("CREATE TABLE big (x BLOB)")
        conn.executemany("INSERT INTO big VALUES (?)", [(bytes(1_000_000),)] * 30)  # a copy that takes a while
        conn.commit()
        conn.close()
    stop = threading.Event()
    failed: list[Exception] = []

    def write() -> None:
        conns = [sqlite3.connect(f, timeout=15) for f in files]
        n = 0
        try:
            while not stop.is_set():
                n += 1
                for conn in conns:
                    conn.execute("UPDATE t SET n = ?", (n,))
                    conn.commit()
        except Exception as exc:  # noqa: BLE001
            failed.append(exc)
        finally:
            for conn in conns:
                conn.close()

    writer = threading.Thread(target=write)
    writer.start()
    try:
        for i in range(5):
            copies = [tmp_path / f"copy{i}.{k}" for k in range(2)]
            backup.snapshot(list(zip(files, copies, strict=True)))
            seen = []
            for copy in copies:
                conn = sqlite3.connect(copy)
                seen.append(conn.execute("SELECT n FROM t").fetchone()[0])
                assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                conn.close()
            assert 0 <= seen[0] - seen[1] <= 1, seen
    finally:
        stop.set()
        writer.join()
    assert not failed and seen[0] > 0


async def test_object_workspaces_are_backed_up_as_bundles_and_restored_into_either_storage(settings, tmp_path):
    obj = settings.model_copy(update={
        "workspace_storage": "object", "blob_store": "fs", "blob_fs_dir": str(tmp_path / "blobs"),
    })  # fmt: skip
    folder = tmp_path / "backups"
    async with server(obj) as (_, c):
        await seed(c, "A = 1\n")
    out = await backup.run(obj, to=f"fs:{folder}")
    assert out["workspaces"] == "bundles" and out["projects"] == 1
    async with server(obj) as (app, c):
        await c.put(f"{P}/files/scripts/kept.py", json={"content": "A = 2\n"})
        async with app.state.db.sessionmaker() as s:
            later = await s.scalar(select(Project.workspace_head).where(Project.id == "prj_default"))
    await restore.command(obj, args("run", source=f"fs:{folder}"))
    async with server(obj) as (app, c):
        async with app.state.db.sessionmaker() as s:
            head = await s.scalar(select(Project.workspace_head).where(Project.id == "prj_default"))
        assert head and head != later
        # this server's copy was newer: it goes back to the backup's commit before its next read
        assert (await c.get(f"{P}/files/scripts/kept.py")).json()["content"] == "A = 1\n"
        pod = WorkspaceSync(app.state.db, app.state.blobs, tmp_path / "new-pod", ttl_s=0)
        await pod.fresh("prj_default")
        assert Workspace(pod.root("prj_default")).read("scripts/kept.py") == "A = 1\n"
    # the same backup into a server with a volume: the bundles become the folder's repositories
    vol = settings.model_copy(update={"workspaces_dir": str(tmp_path / "volume")})
    await restore.command(vol, args("run", source=f"fs:{folder}"))
    assert Workspace(tmp_path / "volume" / "prj_default").read("scripts/kept.py") == "A = 1\n"


async def test_a_volume_backup_restores_into_object_storage(settings, tmp_path):
    folder = tmp_path / "backups"
    async with server(settings) as (_, c):
        await seed(c, "VOLUME = 1\n")
    await backup.run(settings, to=f"fs:{folder}")
    obj = settings.model_copy(update={
        "workspace_storage": "object", "blob_store": "fs", "blob_fs_dir": str(tmp_path / "blobs"),
        "workspaces_dir": str(tmp_path / "pod-a"),
    })  # fmt: skip
    out = await restore.command(obj, args("run", source=f"fs:{folder}"))
    assert out["workspaces"] >= 1
    async with server(obj) as (_, c):
        assert (await c.get(f"{P}/files/scripts/kept.py")).json()["content"] == "VOLUME = 1\n"


def test_the_command_line_lists_checks_and_says_why_it_refuses(settings, tmp_path, monkeypatch, capsys):
    import asyncio

    folder = tmp_path / "backups"

    async def made() -> None:
        async with server(settings) as (_, c):
            await seed(c, "A = 1\n")
        await backup.run(settings, to=f"fs:{folder}", label="pre-upgrade")

    asyncio.run(made())
    capsys.readouterr()  # the server's own lines
    monkeypatch.setenv("DATABASE_URL", settings.database_url)
    monkeypatch.setenv("AGENTCANVAS_WORKSPACES_DIR", settings.workspaces_dir)
    monkeypatch.setenv("AGENTCANVAS_BACKUP_DIR", str(folder))
    assert restore.main(["list"]) == 0
    out = capsys.readouterr().out
    listed = json.loads(out[out.index("{\n") :])
    assert listed["backups"][0]["backup"].endswith("-pre-upgrade")
    assert restore.main(["check"]) == 0
    out = capsys.readouterr().out
    assert json.loads(out[out.index("{\n") :])["ok"] is True
    assert restore.main(["run"]) == 2  # no --yes
    assert "--yes" in capsys.readouterr().err
    assert restore.main(["check", "--from", "agentcanvas-20000101T000000Z"]) == 2
    monkeypatch.setenv("AGENTCANVAS_BACKUP_TARGET", "s3")
    assert backup.main([]) == 1  # no bucket named: said, not a traceback
    assert "AGENTCANVAS_BACKUP_S3_BUCKET" in capsys.readouterr().err


async def test_latest_is_the_newest_backup_made_before_the_restore_began_and_says_so(settings, tmp_path, capsys):
    """The Helm Job gives the time its upgrade began: a backup made meanwhile (a nightly one that was under way) is of
    the data being replaced."""
    folder = tmp_path / "backups"
    folder.mkdir()
    old, good, during = "20261223T031700Z", "20261224T031700Z-pre-upgrade", "20261224T120500Z"
    for name in (old, good, during):
        (folder / f"agentcanvas-{name}.manifest.json").write_text('{"files": {}}')
    target = archive.target_from(settings, f"fs:{folder}")
    assert await restore.pick(target, "latest") == f"agentcanvas-{during}"
    capsys.readouterr()
    assert await restore.pick(target, "latest", "20261224T120000Z") == f"agentcanvas-{good}"
    said = capsys.readouterr().err
    assert (
        said.startswith(f"latest is agentcanvas-{good};")
        and f"left out, made since 20261224T120000Z: agentcanvas-{during}" in said
    )
    assert await restore.pick(target, f"agentcanvas-{during}", "20261224T120000Z") == f"agentcanvas-{during}"  # named
    with pytest.raises(Refused, match="name the one to restore"):
        await restore.pick(target, "latest", "20261223T000000Z")
    assert (await restore.fetch(settings, target, "latest", tmp_path / "in")).name == f"agentcanvas-{during}"
    # the Helm Job's Postgres image runs the script from beside the backup
    assert (tmp_path / "in" / "restore-database.sh").read_text() == restore.SCRIPT.read_text()
    with pytest.raises(SystemExit):
        restore.main(["check", "--before", "yesterday"])


def test_backup_names_and_key_checks():
    assert archive.NAME.match(archive.new_name("pre-upgrade"))
    with pytest.raises(archive.BackupError):
        archive.new_name("Bad Label")
    assert archive.key_check("k" * 64) == archive.key_check("k" * 64) != archive.key_check("j" * 64)
    assert archive.key_check(None) is None
    assert archive.missing_keys({}, {"master_key": "local:x"}) == []  # a backup.sh backup: nothing to compare
    assert blob.check_key("agentcanvas-20240101T000000Z.manifest.json")
    assert archive.SKIP.match(".prj_default.lock") and not archive.SKIP.match("prj_default")


def test_pg_dump_gets_the_password_from_the_environment_never_the_command_line():
    dsn, env = backup.pg_env("postgresql+psycopg://owner:s3cr%40t@db.internal:5432/agentcanvas?sslmode=require")
    assert "s3cr" not in dsn and dsn.startswith("postgresql://owner@db.internal:5432/agentcanvas")
    assert "sslmode=require" in dsn
    assert env["PGPASSWORD"] == "s3cr@t" and env["PGOPTIONS"] == "-c agentcanvas.all_tenants=on"


def test_restoring_needs_a_known_revision():
    assert restore.known_revision("a9d2f4c7e1b3") and restore.known_revision("")
    assert not restore.known_revision("ffffffffffff")


def test_a_workspaces_archive_cannot_write_outside_the_folder(tmp_path):
    import io
    import tarfile

    def made(member: str) -> Path:
        bad = tmp_path / "bad.tar.gz"
        with tarfile.open(bad, "w:gz") as tar:
            info = tarfile.TarInfo(member)
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
        return bad

    with pytest.raises(tarfile.TarError):
        archive.extract_folder(made("../escape.txt"), tmp_path / "root")
    assert not (tmp_path / "escape.txt").exists()
    archive.extract_folder(made("/abs/evil"), tmp_path / "root")  # an absolute name lands inside, made relative
    assert (tmp_path / "root" / "abs" / "evil").is_file() and not Path("/abs/evil").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write anywhere")
def test_the_workspaces_come_back_where_only_their_volume_can_be_written(tmp_path):
    """The Helm Job's root file system is read-only: unpacking beside the volume failed, with the database already
    restored. A disk's own lost+found, which only root may read, is neither backed up nor touched."""
    root = tmp_path / "data" / "workspaces"
    (root / "prj_a").mkdir(parents=True)
    (root / "prj_a" / "kept.py").write_text("A = 1")
    (root / "lost+found").mkdir(mode=0)
    file = tmp_path / "ws.tar.gz"
    assert archive.tar_folder(root, file) == 1
    (root / "prj_a" / "kept.py").write_text("A = 2")
    (root / "prj_b").mkdir()
    (root / ".restore-cut-off").mkdir()
    root.parent.chmod(0o500)
    try:
        restore._replace_folder(file, root)
    finally:
        root.parent.chmod(0o700)
    assert (root / "prj_a" / "kept.py").read_text() == "A = 1"
    assert sorted(p.name for p in root.iterdir()) == ["lost+found", "prj_a"]


def test_the_manifest_reads_one_made_by_backup_sh():
    text = Path(__file__).resolve().parents[3].joinpath("infra", "scripts", "backup.sh").read_text()
    assert '"alembic_revision"' in text and '"files"' in text
    sh = '{\n  "created": "2026-01-01T00:00:00Z",\n  "version": "1.0.0",\n  "alembic_revision": "a9d2f4c7e1b3",\n'
    sh += '  "files": {\n    "x.dump": {"bytes": 3, "sha256": "ab"}\n  }\n}\n'
    m = archive.Manifest.parse("x", sh)
    assert m.database == "postgresql" and m.workspaces == "volume" and m.keys == {}
