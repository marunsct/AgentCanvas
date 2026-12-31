"""`python -m agentcanvas.ops.verify`: what the database names and is not there after a restore or a failover, and the
doctor's, the restore's and the metrics' part of it."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, select, update
from test_ops_backup import args, server
from test_publish import P, bearer
from test_version_code import ok, publish, rewrite_history, save, speaker

from agentcanvas import doctor
from agentcanvas.db.models import Run, StoredFile
from agentcanvas.ops import backup, restore, verify
from agentcanvas.services import version_code
from agentcanvas.storage import blob


async def start(api, published: dict) -> int:
    url = f"/v1/deployments/{published['deployment']['id']}/runs/wait"
    return (await api.post(url, json={"input": {"who": "Ada"}}, headers=bearer(published["api_key"]))).status_code


async def test_the_live_versions_without_their_commit_are_listed_and_no_other(app, api_client, settings):
    lost, fine = await speaker(api_client), await speaker(api_client)
    prod, staging = await publish(api_client, lost), await publish(api_client, lost, "staging")
    await publish(api_client, fine)
    db = app.state.db
    assert (await verify.missing_code(db, settings)).missing == []
    await rewrite_history(app, lost)
    report = await verify.missing_code(db, settings)
    assert report.live == 3 and {(v.workflow_id, v.environment) for v in report.missing} == {
        (lost, "prod"), (lost, "staging")}  # fmt: skip
    check = await doctor.check_live_code(settings)
    assert check.status == "error" and "2 refuse every run" in check.detail and "in staging" in check.detail

    before = version_code.MISSING._value.get()
    assert await start(api_client, prod) == 409
    assert version_code.MISSING._value.get() == before + 1
    # the ways out: published again, or unpublished
    await publish(api_client, lost)
    assert (await api_client.delete(f"/v1/deployments/{staging['deployment']['id']}")).status_code == 204
    assert (await verify.missing_code(db, settings)).missing == []
    assert (await doctor.check_live_code(settings)).status == "ok"


async def test_a_version_that_uses_no_workspace_code_is_not_missing_any(app, api_client, settings):
    from test_publish import make_greeter

    wf = await make_greeter(api_client)
    await publish(api_client, wf)
    await rewrite_history(app, wf)
    assert (await verify.missing_code(app.state.db, settings)).missing == []


async def test_a_server_whose_copy_is_behind_looks_in_the_bucket_before_it_says_missing(settings, tmp_path):
    obj = settings.model_copy(update={"workspace_storage": "object", "blob_store": "fs",
                                      "blob_fs_dir": str(tmp_path / "blobs")})  # fmt: skip
    async with server(obj) as (app, api):
        wf = await speaker(api)
        await publish(api, wf)
        await save(api, "two")
        pod = obj.model_copy(update={"workspaces_dir": str(tmp_path / "a-new-pod")})  # `helm test`: an empty folder
        assert (await verify.check(app.state.db, pod)).complete
        assert (await verify.missing_code(app.state.db, pod, app.state.blobs, budget_s=-1)).unchecked == ["prj_default"]
        # the bucket lags behind: the published workspace is not there
        for bundle in (tmp_path / "blobs" / "workspaces").rglob("*.bundle"):
            bundle.unlink()
        report = await verify.check(app.state.db, pod)
        assert len(report.code.missing) == 1 and len(report.blobs[verify.WORKSPACES].missing) == 1
        assert "not there" in report.text() and "publish these workflows again" in report.text()


async def upload(api, name: str) -> str:
    got = await ok(api.post(f"{P}/uploads", files={"file": (name, f"text of {name}".encode(), "text/plain")}), 201)
    return got["id"]


async def test_attached_files_and_archived_runs_the_bucket_does_not_have_are_listed(settings, tmp_path):
    cfg = settings.model_copy(update={"blob_store": "fs", "blob_fs_dir": str(tmp_path / "blobs")})
    async with server(cfg) as (app, api):
        db, store = app.state.db, app.state.blobs
        ids = [await upload(api, f"{i}.txt") for i in range(7)]
        await store.put("files/prj_default/zzz-no-row-names-it", b"x")
        wf = await speaker(api)
        prod = await publish(api, wf)
        assert await start(api, prod) == 200 and await start(api, prod) == 200
        async with db.sessionmaker() as s:
            runs = list((await s.scalars(select(Run.id).order_by(Run.id))).all())
            for r in runs:
                await s.execute(update(Run).where(Run.id == r).values(archive_key=f"runs/org/2026/01/{r}.jsonl.gz",
                                                                      archived_at=datetime.now(UTC)))  # fmt: skip
            await s.commit()
        await store.put(f"runs/org/2026/01/{runs[0]}.jsonl.gz", b"x")
        report = await verify.check(db, cfg)
        assert report.blobs["attached files"].named == 7 and report.blobs["attached files"].missing == []
        assert report.blobs["archived runs"].missing == [f"runs/org/2026/01/{runs[1]}.jsonl.gz"]
        gone = sorted([ids[0], ids[3], ids[6]])  # the first, one between and the last
        for f in gone:
            await store.delete(f"files/prj_default/{f}")
        report = await verify.check(db, cfg)
        assert report.blobs["attached files"].missing == [f"files/prj_default/{f}" for f in gone]
        assert not report.complete and f"files/prj_default/{gone[0]}" in report.text()
        assert json.loads(json.dumps(report.as_dict()))["complete"] is False
        # a server whose settings name no store can read none of them
        assert len((await verify.missing_blobs(db, settings, None))["attached files"].missing) == 7


async def test_a_file_deleted_while_it_looks_is_not_missing(settings, tmp_path):
    cfg = settings.model_copy(update={"blob_store": "fs", "blob_fs_dir": str(tmp_path / "blobs")})
    async with server(cfg) as (app, api):
        kept, going = await upload(api, "a.txt"), await upload(api, "b.txt")
        store = app.state.blobs

        class Slow(blob.FsBlobStore):
            async def list(self, prefix: str):
                if prefix == "files/":
                    async with app.state.db.sessionmaker() as s:
                        await s.execute(delete(StoredFile).where(StoredFile.id == going))
                        await s.commit()
                    await self.delete(f"files/prj_default/{going}")
                async for info in super().list(prefix):
                    yield info

        found = await verify.missing_blobs(app.state.db, cfg, Slow(store.root))
        assert found["attached files"].missing == [] and kept


async def test_a_restore_says_what_did_not_come_back(settings, tmp_path, capsys):
    """The database of now with the workspaces of before: what a lost volume and point-in-time recovery give."""
    folder = tmp_path / "backups"
    async with server(settings) as (_, api):
        wf = await speaker(api)
        await publish(api, wf)
    await backup.run(settings, to=f"fs:{folder}")
    out = await restore.command(settings, args("run", source=f"fs:{folder}"))
    assert out["check"] == {
        "complete": True,
        "versions_without_code": 0,
        "paused_without_state": 0,
        "blobs_missing": {},
    }
    repo = Path(settings.workspaces_dir) / "prj_default"
    shutil.rmtree(repo / ".git")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    [archive] = folder.glob("*.workspaces.tar.gz")
    into = tmp_path / "fetched"
    await restore.command(settings, args("fetch", source=f"fs:{folder}", into=str(into)))
    (into / archive.name).unlink()  # the workspaces are not in this one
    capsys.readouterr()
    out = await restore.command(settings, args("workspaces", dir=str(into)))
    assert out["check"]["complete"] is False and out["check"]["versions_without_code"] == 1
    assert "publish these workflows again" in capsys.readouterr().err


async def test_a_store_that_does_not_answer_does_not_fail_a_finished_restore(settings, tmp_path, monkeypatch, capsys):
    async def down(*_a):
        raise blob.BlobError("s3 LIST: ConnectError")

    monkeypatch.setattr(verify, "check", down)
    assert await restore.after(settings, None) == {"complete": None}
    assert "python -m agentcanvas.ops.verify" in capsys.readouterr().err


def test_the_command_lists_and_exits_1_when_something_is_missing(settings, monkeypatch, capsys):
    whole = verify.Report(verify.CodeReport(live=2), {"attached files": verify.BlobReport(3)})
    lost = verify.LiveVersion("prj_a", "wf_a", "Triage", "prod", "1.2.0", "dep_a", "0123456789abcdef")
    broken = verify.Report(verify.CodeReport(2, [lost]), {"attached files": verify.BlobReport(30, ["files/a/b"] * 25)})
    for report, code in ((whole, 0), (broken, 1)):

        async def run(_s, report=report):
            return report

        monkeypatch.setattr(verify, "_run", run)
        assert verify.main([]) == code
        assert verify.main(["--json"]) == code
    out = capsys.readouterr().out
    assert "Triage 1.2.0 in prod (project prj_a, workflow wf_a, commit 0123456789ab)" in out and "and 5 more" in out

    async def refused(_s):
        raise ConnectionError("no database")

    monkeypatch.setattr(verify, "_run", refused)
    assert verify.main([]) == 2 and "no database" in capsys.readouterr().err
