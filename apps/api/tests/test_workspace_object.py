"""OPS-5b: workspaces without a shared volume (AGENTCANVAS_WORKSPACE_STORAGE=object). Every change is published to
the blob store as a git bundle and named by `project.workspace_head`; another server's copy (another folder here)
catches up before it reads, a new server starts from the bundle, two servers' changes never lose each other, a
change the store does not take is undone, and a deleted project's bundles go."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import httpx
import pytest
from fake_s3 import ACCESS_KEY, SECRET_KEY, FakeS3
from sqlalchemy import select

from agentcanvas.db.models import Project
from agentcanvas.errors import Unavailable
from agentcanvas.storage import blob, migrate, rows
from agentcanvas.workspace import Workspace, remote
from agentcanvas.workspace.remote import WorkspaceSync, local_head

P = "/v1/projects/prj_default"


@pytest.fixture
def object_settings(settings, tmp_path):
    return settings.model_copy(
        update={"workspace_storage": "object", "blob_store": "fs", "blob_fs_dir": str(tmp_path / "blobs")}
    )


@pytest.fixture
async def object_app(object_settings):
    from agentcanvas.api.main import create_app

    application = create_app(object_settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(object_app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=object_app), base_url="http://test") as c:
        yield c


def other_server(app, tmp_path: Path, name: str = "pod-b") -> WorkspaceSync:
    """A second server: the same database and blob store, a workspaces folder of its own (its emptyDir)."""
    return WorkspaceSync(app.state.db, app.state.blobs, tmp_path / name, ttl_s=0)


async def head_in_db(app, project_id: str = "prj_default") -> str | None:
    async with app.state.db.sessionmaker() as s:
        return await s.scalar(select(Project.workspace_head).where(Project.id == project_id))


async def bundles(app, project_id: str = "prj_default") -> list[str]:
    return sorted([b.key async for b in app.state.blobs.list(f"workspaces/{project_id}/")])


def log(root: Path) -> list[str]:
    done = subprocess.run(["git", "log", "--format=%s"], cwd=root, capture_output=True, text=True, check=True)
    return done.stdout.split("\n")[:-1]


async def test_a_save_is_published_and_another_server_reads_it(object_app, client, tmp_path):
    r = await client.put(f"{P}/files/scripts/shout.py", json={"content": "def run(s):\n    return {'a': 1}\n"})
    assert r.status_code == 200, r.text
    head = await head_in_db(object_app)
    assert head and head == local_head(Path(object_app.state.projects.settings.workspaces_dir) / "prj_default")
    assert await bundles(object_app) == [f"workspaces/prj_default/{head}.bundle"]

    b = other_server(object_app, tmp_path)
    await b.fresh("prj_default")  # a server that never had the workspace starts from the bundle (a cold start)
    there = Workspace(b.root("prj_default"))
    assert there.read("scripts/shout.py") == "def run(s):\n    return {'a': 1}\n"
    assert local_head(there.root) == head

    # that server changes it; this one catches up before its next read, and the history is one line
    await b.change("prj_default", lambda: there.write("scripts/shout.py", "def run(s):\n    return {'a': 2}\n"))
    got = await client.get(f"{P}/files/scripts/shout.py")
    assert got.json()["content"] == "def run(s):\n    return {'a': 2}\n"
    here = Path(object_app.state.projects.settings.workspaces_dir) / "prj_default"
    assert log(here) == log(there.root) and log(here)[0] == "edit scripts/shout.py"
    # the bundle before the newest stays for a reader still fetching it, older ones go
    assert len(await bundles(object_app)) == 2
    await client.put(f"{P}/files/scripts/other.py", json={"content": "X = 1\n"})
    assert len(await bundles(object_app)) == 2


async def test_files_the_newest_commit_does_not_have_go_from_a_copy(object_app, client, tmp_path):
    b = other_server(object_app, tmp_path)
    await client.put(f"{P}/files/scripts/gone.py", json={"content": "X = 1\n"})
    await b.fresh("prj_default")
    assert (b.root("prj_default") / "scripts" / "gone.py").is_file()
    assert (await client.delete(f"{P}/files/scripts/gone.py")).status_code == 204
    await b.fresh("prj_default")
    assert not (b.root("prj_default") / "scripts" / "gone.py").exists()


async def test_two_servers_changing_at_once_lose_neither_change(object_app, client, tmp_path):
    """On Postgres the advisory lock puts them in turn; without it (SQLite here, another folder) the second to publish
    finds the head moved and is refused, and its retry is made on top of the first."""
    await client.put(f"{P}/files/README.md", json={"content": "start\n"})
    servers = [other_server(object_app, tmp_path, f"pod-{i}") for i in range(3)]

    async def write(i: int, sync: WorkspaceSync) -> None:
        for _ in range(20):
            try:
                await sync.fresh("prj_default")
                ws = Workspace(sync.root("prj_default"))
                await sync.change("prj_default", lambda ws=ws: ws.write(f"scripts/from_{i}.py", f"N = {i}\n"))
                return
            except Unavailable:
                await asyncio.sleep(0.01)
        raise AssertionError(f"server {i} never saved")

    await asyncio.gather(*(write(i, s) for i, s in enumerate(servers)))
    got = await client.get(f"{P}/files")
    names = {f["path"] for f in got.json()}
    assert {"scripts/from_0.py", "scripts/from_1.py", "scripts/from_2.py", "README.md"} <= names
    here = Path(object_app.state.projects.settings.workspaces_dir) / "prj_default"
    assert sorted(m for m in log(here) if m.startswith("edit scripts/from_")) == [
        "edit scripts/from_0.py", "edit scripts/from_1.py", "edit scripts/from_2.py",
    ]  # fmt: skip


async def test_a_change_the_store_refuses_is_undone_and_refused(object_app, client, monkeypatch):
    await client.put(f"{P}/files/scripts/keep.py", json={"content": "X = 1\n"})
    before = await head_in_db(object_app)

    async def down(key: str, data: bytes) -> None:
        raise blob.BlobError(f"fs put {key}: No space left on device")

    monkeypatch.setattr(object_app.state.blobs, "put", down)
    r = await client.put(f"{P}/files/scripts/keep.py", json={"content": "X = 2\n"})
    assert r.status_code == 503, r.text
    monkeypatch.undo()
    assert await head_in_db(object_app) == before
    assert (await client.get(f"{P}/files/scripts/keep.py")).json()["content"] == "X = 1\n"


async def test_a_run_on_another_server_imports_the_published_code(object_app, client, tmp_path):
    """The run's prepare hook brings the copy up to date: a worker that never had the workspace runs its code."""
    from test_workspace import make_wf, run_once, script_workflow

    await client.put(
        f"{P}/files/scripts/shout.py", json={"content": "def run(state):\n    return {'out': state['text'].upper()}\n"}
    )
    wf = await make_wf(client, script_workflow())
    here = Path(object_app.state.projects.settings.workspaces_dir) / "prj_default"
    b = other_server(object_app, tmp_path)
    await b.fresh("prj_default")
    there = Workspace(b.root("prj_default"))
    await b.change("prj_default", lambda: there.write("scripts/shout.py", "def run(state):\n    return {'out': '!'}\n"))
    assert "'!'" not in (here / "scripts" / "shout.py").read_text()  # this server's copy is behind ...
    assert (await run_once(client, wf, "hi"))["output"]["out"] == "!"  # ... until the run starts


async def test_a_deleted_project_takes_its_bundles_and_the_sweep_takes_strays(object_app, client):
    pid = (await client.post("/v1/projects", json={"name": "Doomed"})).json()["id"]
    assert (await client.put(f"/v1/projects/{pid}/files/scripts/x.py", json={"content": "X = 1\n"})).status_code == 200
    assert await bundles(object_app, pid)
    assert (await client.delete(f"/v1/projects/{pid}")).status_code == 204
    assert await bundles(object_app, pid) == []

    store = object_app.state.blobs
    await store.put(f"workspaces/prj_gone/{'a' * 40}.bundle", b"left by a deleted organisation")
    await client.put(f"{P}/files/scripts/y.py", json={"content": "Y = 1\n"})
    from datetime import timedelta

    swept = await rows.sweep_orphans(object_app.state.db, store, grace=timedelta(0))
    assert swept["workspaces"] == 1
    assert await bundles(object_app)  # the living project's stay


async def test_a_volume_moves_into_the_store_once(app, api_client, tmp_path):
    """python -m agentcanvas.storage.migrate --workspaces, run with the volume still mounted, before the switch."""
    await api_client.put(f"{P}/files/scripts/old.py", json={"content": "OLD = 1\n"})
    store = blob.FsBlobStore(tmp_path / "blobs")
    out = await migrate.publish_workspaces(app.state.db, store, app.state.projects.settings.workspaces_dir)
    assert out["workspaces"] == 1 and out["problems"] == []
    assert await head_in_db(app) is not None
    again = await migrate.publish_workspaces(app.state.db, store, app.state.projects.settings.workspaces_dir)
    assert again["workspaces"] == 1  # the same commit: nothing new is written
    b = WorkspaceSync(app.state.db, store, tmp_path / "pod-b", ttl_s=0)
    await b.fresh("prj_default")
    assert Workspace(b.root("prj_default")).read("scripts/old.py") == "OLD = 1\n"


async def test_a_bucket_keeps_the_bundles(app, api_client, tmp_path):
    """The same against an S3-compatible bucket (the in-process fake, which checks every signature)."""
    fake = FakeS3()
    creds = blob.CredentialChain("eu-west-1", ACCESS_KEY, SECRET_KEY)
    store = blob.S3BlobStore(
        "http://minio.local:9000", fake.bucket, "eu-west-1", "ac", creds, transport=fake.transport()
    )
    a = WorkspaceSync(app.state.db, store, app.state.projects.settings.workspaces_dir, ttl_s=0)
    ws = app.state.projects.workspace("prj_default")
    await a.change("prj_default", lambda: ws.write("scripts/s3.py", "S3 = True\n"))
    head = await head_in_db(app)
    assert f"ac/workspaces/prj_default/{head}.bundle" in fake.objects
    b = WorkspaceSync(app.state.db, store, tmp_path / "pod-b", ttl_s=0)
    await b.fresh("prj_default")
    assert Workspace(b.root("prj_default")).read("scripts/s3.py") == "S3 = True\n"
    await store.aclose()


async def test_object_storage_needs_a_blob_store(settings):
    from agentcanvas.api.main import create_app

    application = create_app(settings.model_copy(update={"workspace_storage": "object"}))
    with pytest.raises(RuntimeError, match="AGENTCANVAS_BLOB_STORE"):
        async with application.router.lifespan_context(application):
            pass
    assert remote.current() is None


async def test_a_volume_keeps_workspaces_as_before(app, api_client):
    assert remote.current() is None
    await api_client.put(f"{P}/files/scripts/v.py", json={"content": "V = 1\n"})
    assert await head_in_db(app) is None


@pytest.mark.parametrize("project_id", ["..", ".", "", "../other", "a/../b", "a/b", "/etc"])
def test_a_workspace_is_a_folder_directly_inside_the_workspaces_folder(tmp_path, project_id):
    sync = WorkspaceSync(None, blob.FsBlobStore(tmp_path / "blobs"), tmp_path / "ws")
    assert sync.root("prj_1") == (tmp_path / "ws" / "prj_1").resolve()
    with pytest.raises(ValueError, match="invalid project id"):
        sync.root(project_id)
