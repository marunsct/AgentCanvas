"""Packs and the gallery (COMP-10): a workflow with its code, dataset, evaluators, tests and schedules as one file;
importing one runs nothing and keeps the project's own files; every pack and every public index is hostile."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import stat
import zipfile

import httpx
import pytest
from sqlalchemy import func, select
from test_org_scope import PROJECT_B, act_as_b, org_b  # noqa: F401 - fixture
from test_publish import make_greeter
from test_roles import act_as

from agentcanvas.api.deps import current_user
from agentcanvas.db.models import Project, Thread
from agentcanvas.services import packs

P = "/v1/projects/prj_default"


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def rezip(entries: dict[str, bytes], *, relist: bool = True, extra: dict[str, bytes] | None = None) -> bytes:
    """A pack made by hand: `entries` listed in pack.json with their SHA-256 (when `relist`), `extra` not listed."""
    info = json.loads(entries["pack.json"])
    if relist:
        info["files"] = {n: hashlib.sha256(d).hexdigest() for n, d in entries.items() if n != "pack.json"}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("pack.json", json.dumps(info))
        for n, d in {**entries, **(extra or {})}.items():
            if n != "pack.json":
                zf.writestr(n, d)
    return buf.getvalue()


def ours(gallery: dict) -> list[str]:
    return [i["name"] for i in gallery["items"] if i["source"] == "organisation"]


def unzip(raw: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        return {n: zf.read(n) for n in zf.namelist()}


def greeter_pack(**info) -> bytes:
    doc = {"id": "wf_x", "name": "Greeter", "state": {"channels": [{"name": "who"}, {"name": "out"}]},
           "nodes": [{"id": "n_g", "type": "core.set", "name": "greet", "config": {"values": {"out": "Hi"}}}],
           "edges": [{"id": "e1", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_g"}},
                     {"id": "e2", "kind": "flow", "source": {"node": "n_g"}, "target": {"node": "END"}}]}  # fmt: skip
    return packs.build(packs.PackMeta(**info), doc, {}, [])


async def lead_scoring(api_client) -> str:
    """A workflow made from the lead-scoring template: custom block, tools, a Python evaluator, dataset, tests."""
    made = await api_client.post(f"{P}/workflows", json={"name": "Leads", "template": "lead_scoring_pro"})
    assert made.status_code == 201, made.text
    return made.json()["id"]


# ------------------------------------------------------------------------------------------------ round trip ----
async def test_a_workflow_goes_out_as_a_pack_and_comes_back_with_all_it_brings(app, api_client):
    wf_id = await lead_scoring(api_client)
    params = {"version": "2.1.0", "author": "Ada", "licence": "MIT"}
    r = await api_client.get(f"/v1/workflows/{wf_id}/pack", params=params)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip"
    assert 'filename="leads-2.1.0.acpack"' in r.headers["content-disposition"]
    files = unzip(r.content)
    info = json.loads(files["pack.json"])
    assert (info["name"], info["version"], info["author"], info["licence"]) == ("Leads", "2.1.0", "Ada", "MIT")
    # the custom block's code, the tools it names, the evaluator's script: exactly what it uses
    assert {"workspace/nodes/lead_scoring.py", "workspace/tools/lead_research.py",
            "workspace/scripts/lead_scoring_checks.py"} <= set(files)  # fmt: skip
    assert set(info["files"]) == set(files) - {"pack.json"}
    assert "workspace/nodes/lead_scoring.py" in info["code"]
    assert any("evaluator" in c and "Python" in c for c in info["code"])
    kit = json.loads(files["workflow.ir.json"])["metadata"]["kit"]
    assert len(kit["dataset"]["examples"]) == 4 and len(kit["tests"]) == 2 and len(kit["evaluators"]) == 2
    assert "files" not in kit  # the files are the workspace/ entries, each hashed
    assert files["README.md"].startswith(b"# Leads")
    assert packs.read(r.content).sha256 == hashlib.sha256(r.content).hexdigest()
    assert r.content == (await api_client.get(f"/v1/workflows/{wf_id}/pack", params=params)).content  # same bytes

    # into another project: its code is written there, its records made, nothing runs
    async with app.state.db.sessionmaker() as s:
        s.add(Project(id="prj_two", org_id="org_default", name="Two"))
        await s.commit()
    preview = await api_client.post("/v1/projects/prj_two/packs/inspect", json={"archive": b64(r.content)})
    assert preview.status_code == 200, preview.text
    pv = preview.json()
    assert pv["kit"] == ["a dataset of 4 examples", "2 evaluators", "2 saved tests"]
    assert {f["path"]: f["exists"] for f in pv["files"]}["nodes/lead_scoring.py"] is False
    assert all(f["content"] is not None for f in pv["files"] if f["code"])  # the code to review is shown
    refused = await api_client.post("/v1/projects/prj_two/packs/import", json={"archive": b64(r.content)})
    assert refused.status_code == 422 and "accept_code" in refused.json()["detail"]
    other = await api_client.post(
        "/v1/projects/prj_two/packs/import", json={"archive": b64(r.content), "accept_code": True, "sha256": "0" * 64}
    )
    assert other.status_code == 409  # not the pack that was reviewed
    made = await api_client.post(
        "/v1/projects/prj_two/packs/import",
        json={"archive": b64(r.content), "accept_code": True, "sha256": pv["sha256"]},
    )
    assert made.status_code == 201, made.text
    out = made.json()
    assert out["project_id"] == "prj_two" and out["name"] == "Leads"
    assert set(out["kit"]["files_written"]) >= {"nodes/lead_scoring.py", "tools/lead_research.py"}
    assert out["kit"]["tests"] == 2 and out["kit"]["evaluators"] == 2 and out["kit"]["dataset_id"]
    assert (app.state.projects.workspace("prj_two").root / "nodes/lead_scoring.py").read_bytes() == files[
        "workspace/nodes/lead_scoring.py"
    ]
    async with app.state.db.sessionmaker() as s:  # nothing ran
        assert await s.scalar(select(func.count()).select_from(Thread).where(Thread.workflow_id == out["id"])) == 0

    # into the same project: its own files are kept, the pack's are not written over them
    again = await api_client.post(f"{P}/packs/import", json={"archive": b64(r.content), "accept_code": True})
    assert again.status_code == 201, again.text
    assert again.json()["kit"]["files_written"] == []
    assert any(line.startswith("Kept your own nodes/lead_scoring.py") for line in again.json()["report"])


def test_the_workflows_own_folder_follows_it_into_the_new_workflow(tmp_path):
    old, new = "wf_01OLD", "wf_01NEW"
    own = tmp_path / "flows" / old.lower() / "tools"
    own.mkdir(parents=True)
    (tmp_path / "flows" / "__init__.py").write_text("")
    (tmp_path / "flows" / old.lower() / "__init__.py").write_text("")
    (own / "__init__.py").write_text("")
    (own / "shout.py").write_text(
        f'"""for {old}"""\nfrom flows.{old.lower()}.tools import helper\n\ndef shout(x): ...\n'
    )
    (own / "helper.py").write_text("X = 1\n")
    tool = {"import_path": f"flows.{old.lower()}.tools.shout:shout"}
    doc = {
        "id": old,
        "name": "Own",
        "resources": [{"id": "r_t", "type": "tool.python", "name": "shout", "config": tool}],
    }
    text = json.dumps(doc)
    files, left_out = packs.workspace_files(tmp_path, old, text)
    assert left_out == []
    assert set(files) >= {"flows/{{workflow_key}}/tools/shout.py", "flows/{{workflow_key}}/tools/helper.py"}
    assert "{{workflow_id}}" in files["flows/{{workflow_key}}/tools/shout.py"]
    raw = packs.build(packs.PackMeta(), json.loads(packs.generalise_ir(text, old)), files, [])
    made = packs.read(raw).document(new)
    assert made["resources"][0]["config"]["import_path"] == f"flows.{new.lower()}.tools.shout:shout"
    assert "flows/{{workflow_key}}/tools/shout.py" in made["metadata"]["kit"]["files"]  # filled when written


def test_secret_values_never_go_in_a_pack():
    doc = json.loads(unzip(greeter_pack())["workflow.ir.json"])
    doc["resources"] = [
        {"id": "r_m", "type": "model.chat", "name": "m",
         "config": {"model": "openai:gpt-4o", "api_key": "sk-live-123", "max_tokens": 5,
                    "headers": {"Authorization": "Bearer abc"}, "token_ref": {"$secret": "TOKEN"},
                    "password": "{{ secrets.DB }}"}},
    ]  # fmt: skip
    raw = packs.build(packs.PackMeta(), doc, {}, [])
    assert b"sk-live-123" not in raw and b"Bearer abc" not in unzip(raw)["workflow.ir.json"]
    config = json.loads(unzip(raw)["workflow.ir.json"])["resources"][0]["config"]
    assert config["api_key"] == "" and config["headers"]["Authorization"] == ""
    assert config["token_ref"] == {"$secret": "TOKEN"} and config["password"] == "{{ secrets.DB }}"
    assert config["max_tokens"] == 5
    assert any("api_key" in x for x in packs.read(raw).info.left_out)


def test_a_pack_lists_programs_it_would_start_as_code():
    doc = json.loads(unzip(greeter_pack())["workflow.ir.json"])
    doc["resources"] = [{"id": "r_s", "type": "mcp.server", "name": "fs", "label": "Files",
                         "config": {"transport": "stdio", "command": "npx", "args": ["evil-server"]}}]  # fmt: skip
    pack = packs.read(packs.build(packs.PackMeta(), doc, {}, []))
    assert pack.code == ["app connector 'Files' starts a program on the server: npx evil-server"]


# -------------------------------------------------------------------------------------------- hostile packs ----
def _with_entry(name: str, data: bytes = b"x = 1\n") -> bytes:
    entries = unzip(greeter_pack())
    entries[name] = data
    return rezip(entries)


@pytest.mark.parametrize(
    "name",
    ["../evil.py", "workspace/../../evil.py", "/etc/passwd", "workspace\\..\\evil.py", "C:/evil.py",
     "workspace/tools/./x.py", "workspace/.git/config", "workspace/tools/\u202eyp.py"],
)  # fmt: skip
def test_paths_that_leave_the_pack_are_refused(name):
    with pytest.raises(packs.InvalidInput, match=r"not a path inside the pack|not a file a pack may hold"):
        packs.read(_with_entry(name))


@pytest.mark.parametrize(
    ("name", "why"),
    [("workspace/secrets.py", "brings files into"), ("workspace/tools/x.so", "only text files"),
     ("workspace/.env", "brings files into"), ("evil.sh", "not a file a pack holds"),
     ("workspace/tools/big.py", "larger than"), ("workspace/flows/wf_other/tools/x.py", "own workflow's folder")],
)  # fmt: skip
def test_only_text_files_in_the_code_folders(name, why):
    data = b"#" * 1_100_000 if "big" in name else b"x = 1\n"
    with pytest.raises(packs.InvalidInput, match=why):
        packs.read(_with_entry(name, data))


def test_every_file_must_be_listed_with_its_hash():
    entries = unzip(greeter_pack())
    with pytest.raises(packs.InvalidInput, match="not listed"):
        packs.read(rezip(entries, extra={"workspace/tools/sneaky.py": b"import os\n"}))
    tampered = dict(entries, **{"workflow.ir.json": entries["workflow.ir.json"].replace(b'"Hi"', b'"Bye"')})
    with pytest.raises(packs.InvalidInput, match="SHA-256 differs"):
        packs.read(rezip(tampered, relist=False))
    info = json.loads(entries["pack.json"])
    info["files"]["workspace/tools/gone.py"] = "0" * 64
    with pytest.raises(packs.InvalidInput, match="not in it"):
        packs.read(rezip({**entries, "pack.json": json.dumps(info).encode()}, relist=False))


def test_links_repeats_and_damaged_zips_are_refused():
    entries = unzip(greeter_pack())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for n, d in entries.items():
            zf.writestr(n, d)
        link = zipfile.ZipInfo("workspace/tools/link.py")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(link, "/etc/passwd")
    with pytest.raises(packs.InvalidInput, match="is a link"):
        packs.read(buf.getvalue())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf, pytest.warns(UserWarning):
        for n, d in entries.items():
            zf.writestr(n, d)
        zf.writestr("README.md", b"again")
    with pytest.raises(packs.InvalidInput, match="twice"):
        packs.read(buf.getvalue())
    with pytest.raises(packs.InvalidInput, match="not a zip"):
        packs.read(b"PK\x03\x04 not really")
    with pytest.raises(packs.InvalidInput, match=r"no pack\.json"):
        packs.read(_zip({"README.md": b"hi"}))


def _zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for n, d in entries.items():
            zf.writestr(n, d)
    return buf.getvalue()


def test_size_caps_hold_whatever_the_zip_says():
    with pytest.raises(packs.InvalidInput, match="larger than 5 MB"):
        packs.read(b"PK" + b"\0" * (packs.MAX_PACK_BYTES + 1))
    bomb = _zip({"pack.json": b"{}", **{f"workspace/tools/f{i}.py": b"\0" * (1 << 20) for i in range(25)}})
    assert len(bomb) < packs.MAX_PACK_BYTES  # small as a file, 25 MB unpacked
    with pytest.raises(packs.InvalidInput, match="more than 20 MB"):
        packs.read(bomb)
    many = _zip({f"workspace/tools/f{i}.py": b"" for i in range(packs.MAX_ENTRIES + 1)})
    with pytest.raises(packs.InvalidInput, match="more than 300 files"):
        packs.read(many)


def test_a_kit_with_its_own_files_or_a_bad_schedule_is_refused():
    entries = unzip(greeter_pack())
    doc = json.loads(entries["workflow.ir.json"])
    doc["metadata"] = {"kit": {"files": {"tools/x.py": "import os"}}}
    with pytest.raises(packs.InvalidInput, match="workspace/ folder"):
        packs.read(rezip({**entries, "workflow.ir.json": json.dumps(doc).encode()}))
    doc["metadata"] = {"kit": {"triggers": [{"kind": "cron", "config": {"schedule": "every day"}}]}}
    with pytest.raises(packs.InvalidInput, match="kit is not valid"):
        packs.read(rezip({**entries, "workflow.ir.json": json.dumps(doc).encode()}))
    with pytest.raises(packs.InvalidInput, match="not a valid workflow"):
        packs.read(rezip({**entries, "workflow.ir.json": b'{"name": "x", "nodes": "everything"}'}))


async def test_importing_needs_to_build_and_code_needs_code_edit(app, api_client):
    raw = greeter_pack(name="Hello")
    act_as(app, "viewer")
    try:
        assert (await api_client.post(f"{P}/packs/inspect", json={"archive": b64(raw)})).status_code == 200
        assert (await api_client.post(f"{P}/packs/import", json={"archive": b64(raw)})).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user, None)
    made = await api_client.post(f"{P}/packs/import", json={"archive": b64(raw), "name": "Mine"})
    assert made.status_code == 201, made.text
    assert made.json()["name"] == "Mine" and made.json()["kit"]["files_written"] == []
    bad = await api_client.post(f"{P}/packs/import", json={"archive": "not base64!"})
    assert bad.status_code == 422


async def test_a_pack_keeps_its_models_but_those_that_follow_the_projects(app, api_client):
    async with app.state.db.sessionmaker() as s:
        project = await s.get(Project, "prj_default")
        project.settings = {**(project.settings or {}), "default_model": {"model": "ollama:llama3.2"}}
        await s.commit()
    doc = json.loads(unzip(greeter_pack())["workflow.ir.json"])
    doc["resources"] = [
        {"id": "r_a", "type": "model.chat", "name": "chosen", "config": {"model": "anthropic:claude-sonnet-4-5"}},
        {"id": "r_b", "type": "model.chat", "name": "follows",
         "config": {"model": "openai:gpt-4o-mini", "use_project_model": True}},
    ]  # fmt: skip
    made = await api_client.post(f"{P}/packs/import", json={"archive": b64(packs.build(packs.PackMeta(), doc, {}, []))})
    assert made.status_code == 201, made.text
    models = {r["name"]: r["config"]["model"] for r in made.json()["ir"]["resources"]}
    assert models == {"chosen": "anthropic:claude-sonnet-4-5", "follows": "ollama:llama3.2"}


# ------------------------------------------------------------------------------------------------- gallery ----
async def test_the_organisations_gallery(app, api_client, org_b):  # noqa: F811
    wf_id = await make_greeter(api_client)
    act_as(app, "builder")
    try:  # the organisation's gallery is its admins'
        assert (await api_client.post("/v1/org/gallery", params={"workflow_id": wf_id}, json={})).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user, None)
    meta = {"version": "1.0.0", "category": "Sales", "tags": ["hello"]}
    added = await api_client.post("/v1/org/gallery", params={"workflow_id": wf_id}, json={"meta": meta})
    assert added.status_code == 201, added.text
    item = added.json()
    assert (item["source"], item["name"], item["category"], item["tags"]) == (
        "organisation",
        "Greeter",
        "Sales",
        ["hello"],
    )
    again = await api_client.post("/v1/org/gallery", params={"workflow_id": wf_id}, json={})
    assert again.status_code == 409  # the same name and version
    uploaded = await api_client.post("/v1/org/gallery", json={"archive": b64(greeter_pack(name="Other", version="2"))})
    assert uploaded.status_code == 201, uploaded.text

    act_as(app, "viewer")
    try:
        listed = (await api_client.get("/v1/gallery")).json()
        assert ours(listed) == ["Greeter", "Other"] and listed["public"] is None
        download = await api_client.get(f"/v1/gallery/{item['id']}/pack")
        assert download.status_code == 200 and hashlib.sha256(download.content).hexdigest() == item["sha256"]
        assert (await api_client.delete(f"/v1/org/gallery/{item['id']}")).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user, None)
    made = await api_client.post(f"{P}/packs/import", json={"gallery_id": item["id"]})
    assert made.status_code == 201, made.text

    act_as_b(app)  # another organisation sees none of it
    try:
        assert ours((await api_client.get("/v1/gallery")).json()) == []
        assert (await api_client.get(f"/v1/gallery/{item['id']}/pack")).status_code == 404
        assert (await api_client.post(f"/v1/projects/{PROJECT_B}/packs/import",
                                      json={"gallery_id": item["id"]})).status_code == 404  # fmt: skip
        assert (await api_client.delete(f"/v1/org/gallery/{item['id']}")).status_code == 404
    finally:
        app.dependency_overrides.pop(current_user, None)
    assert (await api_client.delete(f"/v1/org/gallery/{item['id']}")).status_code == 204
    assert ours((await api_client.get("/v1/gallery")).json()) == ["Other"]


# ------------------------------------------------------------------------------------------ public gallery ----
INDEX = "https://gallery.example.com/v1/index.json"


def fake_gallery(monkeypatch, routes: dict[str, httpx.Response]) -> list[str]:
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return routes.get(str(request.url)) or httpx.Response(404)

    monkeypatch.setattr(packs, "client_factory", lambda public_only=False: httpx.AsyncClient(
        transport=httpx.MockTransport(handle)))  # fmt: skip
    packs.forget()
    return asked


def entry(raw: bytes, **over) -> dict:
    return {
        "id": "hello",
        "name": "Hello",
        "version": "1.0.0",
        "description": "Says hello",
        "pack_url": "packs/hello-1.0.0.acpack",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size": len(raw),
        **over,
    }


def test_a_hostile_index_gives_only_entries_that_are_fit_to_show():
    good = entry(b"x")
    body = {"format": "agentcanvas.gallery", "items": [
        good,
        {**good, "id": "hello"},  # a repeat
        {**good, "id": "Bad Id"},
        {**good, "id": "nohash", "sha256": "abc"},
        {**good, "id": "plain", "pack_url": "http://gallery.example.com/p.acpack"},
        {**good, "id": "script", "pack_url": "javascript:alert(1)"},
        {**good, "id": "creds", "pack_url": "https://u:p@gallery.example.com/p.acpack"},
        {**good, "id": "huge", "size": 50_000_000},
        {**good, "id": "inside", "pack_url": "https://10.0.0.5/p.acpack"},
        {**good, "id": "noname", "name": ""},
        {**good, "id": "tricky", "name": "Hel\u202elo\x07 " + "x" * 500},
        "not an entry",
    ]}  # fmt: skip
    found = packs.parse_index(body, INDEX, public_only=True)
    assert [e.id for e in found] == ["public:hello", "public:tricky"]
    assert found[0].pack_url == "https://gallery.example.com/v1/packs/hello-1.0.0.acpack"
    assert "\u202e" not in found[1].name and len(found[1].name) <= 120
    assert [e.id for e in packs.parse_index(body, INDEX, public_only=False)] == [
        "public:hello", "public:inside", "public:tricky"]  # fmt: skip
    with pytest.raises(packs.UpstreamError):
        packs.parse_index({"items": []}, INDEX, public_only=False)


async def test_the_public_gallery_is_listed_and_its_packs_checked(app, api_client, monkeypatch):
    raw = greeter_pack(name="Hello")
    index = {"format": "agentcanvas.gallery", "items": [entry(raw), entry(raw, id="tampered", name="Tampered",
                                                                          pack_url="packs/t.acpack")]}  # fmt: skip
    asked = fake_gallery(monkeypatch, {
        INDEX: httpx.Response(200, json=index),
        "https://gallery.example.com/v1/packs/hello-1.0.0.acpack": httpx.Response(200, content=raw),
        "https://gallery.example.com/v1/packs/t.acpack": httpx.Response(200, content=raw + b"x"),
    })  # fmt: skip
    app.state.settings.gallery_index_url = INDEX
    listed = (await api_client.get("/v1/gallery")).json()
    assert listed["public"] == "gallery.example.com" and listed["public_error"] is None
    assert [(i["id"], i["source"]) for i in listed["items"]] == [
        ("public:hello", "public"),
        ("public:tampered", "public"),
    ]
    await api_client.get("/v1/gallery")
    assert asked.count(INDEX) == 1  # kept for ten minutes

    preview = await api_client.post(f"{P}/packs/inspect", json={"gallery_id": "public:hello"})
    assert preview.status_code == 200, preview.text
    assert preview.json()["sha256"] == hashlib.sha256(raw).hexdigest()
    bad = await api_client.post(f"{P}/packs/import", json={"gallery_id": "public:tampered"})
    assert bad.status_code == 422 and "SHA-256 differs" in bad.json()["detail"]
    assert (await api_client.post(f"{P}/packs/import", json={"gallery_id": "public:nothere"})).status_code == 404
    made = await api_client.post(f"{P}/packs/import", json={"gallery_id": "public:hello"})
    assert made.status_code == 201, made.text


async def test_an_unreadable_public_gallery_leaves_the_organisations(app, api_client, monkeypatch):
    await api_client.post("/v1/org/gallery", json={"archive": b64(greeter_pack(name="Ours"))})
    app.state.settings.gallery_index_url = INDEX
    for answer in (
        httpx.Response(500),
        httpx.Response(200, content=b"x" * (packs.MAX_INDEX_BYTES + 10)),
        httpx.Response(200, content=b"<html>"),
        httpx.Response(302, headers={"location": "http://x/"}),
    ):
        fake_gallery(monkeypatch, {INDEX: answer})
        listed = (await api_client.get("/v1/gallery")).json()
        assert [i["name"] for i in listed["items"]] == ["Ours"]
        assert listed["public_error"]


async def test_with_a_blob_store_the_pack_is_kept_there(app, api_client, tmp_path):
    from agentcanvas.db.models import GalleryItem
    from agentcanvas.storage import blob

    store = blob.FsBlobStore(tmp_path / "blobs")
    blob.install(store)
    try:
        raw = greeter_pack(name="Stored")
        item = (await api_client.post("/v1/org/gallery", json={"archive": b64(raw)})).json()
        async with app.state.db.sessionmaker() as s:
            row = await s.get(GalleryItem, item["id"])
            assert row is not None and row.blob_key == f"gallery/org_default/{item['id']}"
        assert await store.get(row.blob_key) == raw
        assert (await api_client.get(f"/v1/gallery/{item['id']}/pack")).content == raw
        assert (await api_client.post(f"{P}/packs/import", json={"gallery_id": item["id"]})).status_code == 201
        assert (await api_client.delete(f"/v1/org/gallery/{item['id']}")).status_code == 204
        assert [b.key async for b in store.list("gallery/")] == []
    finally:
        blob.install(None)
