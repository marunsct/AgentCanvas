"""The organisation's block library (DEV-9b): versions published from a project's code, pinned per project as a copy
under `org/`; two projects use one block, a pin holds when the library moves on, exports carry the code, and the
validator names a missing pin."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from test_org_scope import PROJECT_B, act_as_b, org_b  # noqa: F401 - fixture
from test_roles import act_as

from agentcanvas.api.deps import current_user
from agentcanvas.workspace import Workspace, WorkspaceError
from agentcanvas.workspace import library as lib
from agentcanvas.workspace.bundle import collect
from agentcanvas.workspace.catalog import scan

P = "/v1/projects/prj_default"
TIDY = 'from .fmt import mark\n\n\ndef run(state: dict) -> dict:\n    """Tidy the text."""\n    return {"text": mark(str(state.get("text") or "").strip())}\n'  # noqa: E501
FMT_V1 = 'def mark(text):\n    return f"[{text}]"\n'
FMT_V2 = 'def mark(text):\n    return f"<{text}>"\n'
CRM = '''from langchain_core.tools import tool


@tool
def lookup(customer: str) -> str:
    """Look a customer up in the CRM."""
    return f"{customer}: gold"
'''
ENRICH = '''from agentcanvas.sdk import canvas_node


@canvas_node(name="acme.enrich", label="Enrich", writes=["text"])
def enrich(state: dict, cfg: dict) -> dict:
    """Adds a suffix."""
    return {"text": f"{state.get('text')}!"}
'''


async def put(api, project: str, path: str, text: str) -> None:
    r = await api.put(f"/v1/projects/{project}/files/{path}", json={"content": text})
    assert r.status_code == 200, r.text


async def publish(api, project: str = "prj_default", **body) -> dict:
    r = await api.post(f"/v1/projects/{project}/library/versions", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def pin(api, project: str, tag: str | None) -> dict:
    r = await api.put(f"/v1/projects/{project}/library", json={"tag": tag})
    assert r.status_code == 200, r.text
    return r.json()


async def script_flow(api, project: str, name: str, import_path: str) -> dict:
    """START -> a script step -> END, with a `text` field."""
    wf = (await api.post(f"/v1/projects/{project}/workflows", json={"name": name})).json()
    ir = {
        **wf["ir"],
        "state": {"channels": [{"name": "text"}]},
        "nodes": [{"id": "n_s", "type": "core.script", "name": "tidy", "config": {"import_path": import_path}}],
        "edges": [
            {"id": "e1", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_s"}},
            {"id": "e2", "kind": "flow", "source": {"node": "n_s"}, "target": {"node": "END"}},
        ],
    }
    r = await api.put(f"/v1/workflows/{wf['id']}", json={"ir": ir}, headers={"If-Match": str(wf["version"])})
    assert r.status_code == 200, r.text
    return r.json()


async def run_text(api, wf_id: str, text: str) -> str:
    r = await api.post(f"/v1/workflows/{wf_id}/runs/stream", json={"input": {"text": text}})
    last = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")][-1]
    assert "output" in last, last
    return last["output"]["text"]


async def first_version(api) -> dict:
    await put(api, "prj_default", "scripts/tidy.py", TIDY)
    await put(api, "prj_default", "scripts/fmt.py", FMT_V1)
    await put(api, "prj_default", "tools/crm.py", CRM)
    await put(api, "prj_default", "nodes/enrich.py", ENRICH)
    return await publish(
        api, tag="v1", message="first", paths=["scripts/tidy.py", "scripts/fmt.py", "tools/crm.py", "nodes/enrich.py"]
    )


# ------------------------------------------------------------------------------------- publish and pin ----
async def test_two_projects_use_one_block_and_each_pin_holds(api_client):
    v1 = await first_version(api_client)
    assert v1["tag"] == "v1" and v1["digest"].startswith("sha256:")
    assert {"scripts/tidy.py", "scripts/fmt.py", "tools/crm.py", "nodes/enrich.py", "__init__.py"} <= set(v1["files"])
    kinds = {(b["kind"], b.get("type") or b["import_path"]) for b in v1["blocks"]}
    assert {("tool", "org.tools.crm:lookup"), ("block", "org.acme.enrich"), ("script", "org.scripts.tidy:run")} <= kinds
    two = (await api_client.post("/v1/projects", json={"name": "Second"})).json()["id"]

    for project in ("prj_default", two):
        status = await pin(api_client, project, "v1")
        assert status["tag"] == "v1" and status["latest"] == "v1" and not status["update_available"]
        assert not status["modified"] and status["digest"] == v1["digest"]
        cat = (await api_client.get(f"/v1/projects/{project}/workspace/catalog")).json()
        tool = next(t for t in cat["tools"] if t["import_path"] == "org.tools.crm:lookup")
        assert tool["library"] is True and tool["workflow"] is None
        assert any(s["import_path"] == "org.scripts.tidy:run" and s["library"] for s in cat["scripts"])
        assert "org.acme.enrich" in cat["nodes"]
        types = {m["type"]: m for m in (await api_client.get("/v1/node-types", params={"project_id": project})).json()}
        assert types["org.acme.enrich"]["category"] == "Organisation library"
        assert types["org.acme.enrich"]["impl"] == "org.nodes.enrich:enrich"

    one_wf = await script_flow(api_client, "prj_default", "Tidy one", "org.scripts.tidy:run")
    two_wf = await script_flow(api_client, two, "Tidy two", "org.scripts.tidy:run")
    assert not [d for d in one_wf["diagnostics"] if d["severity"] == "error"], one_wf["diagnostics"]
    assert await run_text(api_client, one_wf["id"], " hi ") == "[hi]"
    assert await run_text(api_client, two_wf["id"], " hi ") == "[hi]"

    # a new version, from v1 with one file changed: nobody's code moves until they pin it
    await put(api_client, "prj_default", "scripts/fmt.py", FMT_V2)
    v2 = await publish(api_client, tag="v2", paths=["scripts/fmt.py"], message="angle brackets")
    assert set(v2["files"]) == set(v1["files"]) and v2["digest"] != v1["digest"]
    assert await run_text(api_client, two_wf["id"], "x") == "[x]"
    status = (await api_client.get(f"/v1/projects/{two}/library")).json()
    assert status["tag"] == "v1" and status["latest"] == "v2" and status["update_available"]

    await pin(api_client, two, "v2")
    assert await run_text(api_client, two_wf["id"], "x") == "<x>"
    assert await run_text(api_client, one_wf["id"], "x") == "[x]"  # the other project still pins v1

    # the copy is read-only; unpinning removes it
    files = {f["path"] for f in (await api_client.get(f"/v1/projects/{two}/files")).json()}
    assert {"org/block.yaml", "org/scripts/tidy.py", "org/__init__.py"} <= files
    edit = await api_client.put(f"/v1/projects/{two}/files/org/scripts/fmt.py", json={"content": "x = 1\n"})
    assert edit.status_code == 422 and "pin" in edit.json()["detail"]
    gone = await api_client.delete(f"/v1/projects/{two}/files/org/scripts/fmt.py")
    assert gone.status_code == 422
    move = {"path": "scripts/example.py", "to": "org/x.py"}
    moved = await api_client.post(f"/v1/projects/{two}/files-move", json=move)
    assert moved.status_code == 422
    assert (await pin(api_client, two, None))["tag"] is None
    files = {f["path"] for f in (await api_client.get(f"/v1/projects/{two}/files")).json()}
    assert not any(p.startswith("org/") for p in files)


async def test_the_versions_list_reads_and_removes(api_client):
    await first_version(api_client)
    await publish(api_client, tag="v2", files={"README.md": "# Our blocks\n"})
    page = (await api_client.get("/v1/org/library", params={"limit": 1})).json()
    assert [v["tag"] for v in page["items"]] == ["v2"] and page["next_cursor"]
    rest = (await api_client.get("/v1/org/library", params={"limit": 1, "cursor": page["next_cursor"]})).json()
    assert [v["tag"] for v in rest["items"]] == ["v1"] and rest["next_cursor"] is None
    one = (await api_client.get("/v1/org/library/v1")).json()
    assert one["contents"]["scripts/fmt.py"] == FMT_V1 and one["source"]["project_id"] == "prj_default"

    await pin(api_client, "prj_default", "v1")
    assert (await api_client.delete("/v1/org/library/v1")).status_code == 204
    assert (await api_client.get("/v1/org/library/v1")).status_code == 404
    status = (await api_client.get(f"{P}/library")).json()
    assert status["tag"] == "v1" and not status["available"]  # the project keeps its copy
    assert (await api_client.put(f"{P}/library", json={"tag": "v1"})).status_code == 404


async def test_publishing_refuses_what_is_not_library_code(api_client):
    await first_version(api_client)
    url = f"{P}/library/versions"
    again = await api_client.post(url, json={"tag": "v1", "files": {"README.md": "x"}})
    assert again.status_code == 409
    await put(api_client, "prj_default", "tools/uses_project.py", "from scripts.fmt import mark\n\nX = mark('a')\n")
    r = await api_client.post(url, json={"tag": "v9", "paths": ["tools/uses_project.py"]})
    assert r.status_code == 422 and "scripts.fmt" in r.json()["detail"] and "org.tools" in r.json()["detail"]
    for files in ({"../x.py": "x"}, {"events/on.py": "x"}, {"tools/.hidden.py": "x"}, {"tools/bad-name.py": "x"},
                  {"tools/broken.py": "def (:\n"}):  # fmt: skip
        r = await api_client.post(url, json={"tag": "v9", "files": files, "base": None})
        assert r.status_code == 422, (files, r.text)
    bad_node = ENRICH.replace("acme.enrich", "Bad Name")
    r = await api_client.post(url, json={"tag": "v9", "files": {"nodes/bad.py": bad_node}})
    assert r.status_code == 422 and "nodes/bad.py" in r.json()["detail"]
    r = await api_client.post(url, json={"tag": "has space", "files": {"README.md": "x"}})
    assert r.status_code == 422
    r = await api_client.post(url, json={"tag": "v9", "paths": ["events/__init__.py"]})
    assert r.status_code == 422
    r = await api_client.post(url, json={"tag": "v9", "remove": ["tools/nope.py"]})
    assert r.status_code == 422 and "tools/nope.py" in r.json()["detail"]
    r = await api_client.post(url, json={"tag": "v9", "base": None, "files": {"README.md": "only words"}})
    assert r.status_code == 422 and "needs code" in r.json()["detail"]
    assert [v["tag"] for v in (await api_client.get("/v1/org/library")).json()["items"]] == ["v1"]


# ---------------------------------------------------------------------------------- exports and checks ----
async def test_an_export_carries_the_pinned_code(api_client):
    await first_version(api_client)
    await pin(api_client, "prj_default", "v1")
    wf = await script_flow(api_client, "prj_default", "Export tidy", "org.scripts.tidy:run")
    resp = await api_client.get(f"/v1/workflows/{wf['id']}/export.zip")
    assert resp.status_code == 200, resp.text
    with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
        names = {n.split("/", 1)[1] for n in z.namelist()}
        block = next(z.read(n).decode() for n in z.namelist() if n.endswith("src/org/block.yaml"))
    assert {"src/org/scripts/tidy.py", "src/org/scripts/fmt.py", "src/org/block.yaml", "src/org/__init__.py"} <= names
    assert "src/org/tools/crm.py" not in names  # what it uses, not the whole library
    assert "library: v1" in block

    pack = await api_client.get(f"/v1/workflows/{wf['id']}/pack", params={"version": "1.0.0"})
    assert pack.status_code == 200, pack.text
    with zipfile.ZipFile(io.BytesIO(pack.content)) as z:
        info = json.loads(z.read("pack.json"))
        assert not [n for n in z.namelist() if n.startswith("workspace/org/")]
    assert any("organisation library" in x and "v1" in x for x in info.get("left_out") or []), info


async def test_the_validator_names_a_missing_pin(api_client):
    wf = await script_flow(api_client, "prj_default", "No pin", "org.scripts.tidy:run")
    found = [d for d in wf["diagnostics"] if d["code"] == "E150"]
    assert found and "pins no version" in found[0]["message"] and found[0]["node_id"] == "n_s"
    assert found[0]["severity"] == "error"

    await first_version(api_client)
    await publish(api_client, tag="v2", remove=["scripts/tidy.py"])
    await pin(api_client, "prj_default", "v2")
    checked = (await api_client.post(f"/v1/workflows/{wf['id']}/validate")).json()
    found = [d for d in checked if d["code"] == "E150"]
    assert found and "version v2 (pinned here) does not have" in found[0]["message"], checked

    await pin(api_client, "prj_default", "v1")
    checked = (await api_client.post(f"/v1/workflows/{wf['id']}/validate")).json()
    assert not [d for d in checked if d["code"] == "E150"], checked


# ------------------------------------------------------------------------------------------ who may ----
async def test_who_may_publish_pin_and_remove(app, api_client):
    await first_version(api_client)
    try:
        act_as(app, "viewer")
        assert (await api_client.get("/v1/org/library")).status_code == 200
        assert (await api_client.get(f"{P}/library")).status_code == 200
        r = await api_client.post(f"{P}/library/versions", json={"tag": "v2", "paths": ["scripts/fmt.py"]})
        assert r.status_code == 403
        assert (await api_client.put(f"{P}/library", json={"tag": "v1"})).status_code == 403
        act_as(app, "builder")
        assert (await api_client.put(f"{P}/library", json={"tag": "v1"})).status_code == 200
        await publish(api_client, tag="v2", paths=["scripts/fmt.py"])
        assert (await api_client.delete("/v1/org/library/v2")).status_code == 403
    finally:
        app.dependency_overrides.pop(current_user, None)
    assert (await api_client.delete("/v1/org/library/v2")).status_code == 204


async def test_another_organisation_sees_none_of_it(app, api_client, org_b):  # noqa: F811
    await first_version(api_client)
    act_as_b(app)
    try:
        assert (await api_client.get("/v1/org/library")).json()["items"] == []
        assert (await api_client.get("/v1/org/library/v1")).status_code == 404
        assert (await api_client.delete("/v1/org/library/v1")).status_code == 404
        r = await api_client.put(f"/v1/projects/{PROJECT_B}/library", json={"tag": "v1"})
        assert r.status_code == 404
        r = await api_client.put(f"{P}/library", json={"tag": "v1"})
        assert r.status_code == 404
    finally:
        app.dependency_overrides.pop(current_user, None)


# ------------------------------------------------------------------------------------------- the files ----
def test_the_copy_is_changed_only_by_a_pin(tmp_path):
    ws = Workspace(tmp_path / "w").ensure()
    with pytest.raises(WorkspaceError):
        ws.write("org/tools/x.py", "X = 1\n")
    files = lib.check_files({"tools/crm.py": CRM, "scripts/tidy.py": TIDY, "scripts/fmt.py": FMT_V1})
    assert {"__init__.py", "tools/__init__.py", "scripts/__init__.py"} <= set(files)
    found, problems = lib.blocks(files)
    assert not problems and {b["import_path"] for b in found} >= {"org.tools.crm:lookup", "org.scripts.tidy:run"}
    ws.replace_library(lib.copy_files("v1", files, found), "pin v1")
    assert lib.pinned(ws.root) == lib.Pin("v1", lib.digest(files), found)
    cat = scan(ws.root)
    assert {t["import_path"] for t in cat.tools if t.get("library")} == {"org.tools.crm:lookup"}
    with pytest.raises(WorkspaceError):
        ws.delete("org/tools/crm.py")
    ws.write("requirements.txt", "httpx==0.28.1\n")
    ws.replace_library({**lib.copy_files("v1", files, found), "requirements.txt": "rapidfuzz==3.9.0\n"}, "pin")
    bundle = collect(ws.root, "wf_x", '{"import_path": "org.scripts.tidy:run"}')
    assert {"org/scripts/tidy.py", "org/scripts/fmt.py", "org/block.yaml"} <= set(bundle.files)
    assert bundle.requirements == ["httpx==0.28.1", "rapidfuzz==3.9.0"] and not bundle.missing

    # a project's own org/ folder from before the library is neither overwritten nor locked
    other = Workspace(tmp_path / "o").ensure()
    (other.root / "org").mkdir()
    (other.root / "org" / "notes.md").write_text("mine\n")
    with pytest.raises(WorkspaceError, match="its own 'org/' folder"):
        other.replace_library(lib.copy_files("v1", files, found), "pin")
    other.delete("org/notes.md")


def test_a_library_file_path_must_be_one(tmp_path):
    assert lib.check_path("/tools/crm.py") == "tools/crm.py"
    for bad in ("tools", "flows/wf/tools/x.py", "tools/../x.py", "tools/x.exe", "tools/.git/x.py", "nodes/a b.py"):
        with pytest.raises(WorkspaceError):
            lib.check_path(bad)
    ws = Workspace(tmp_path / "w").ensure()
    own = ws.ensure_workflow("wf_ONE")
    ws.write(f"{own}/tools/look.py", "X = 1\n")
    assert lib.from_project(ws.root, [f"{own}/tools/look.py"]) == {"tools/look.py": "X = 1\n"}
    with pytest.raises(WorkspaceError):
        lib.from_project(ws.root, ["sandbox.json"])
    with pytest.raises(FileNotFoundError):
        lib.from_project(ws.root, ["tools/none.py"])


# ------------------------------------------------------------------------------ projects as code (FIX-2) ----
async def manifest_files(api, project: str = "prj_default") -> dict[str, str]:
    r = await api.get(f"/v1/projects/{project}/manifest", params={"format": "json"})
    assert r.status_code == 200, r.text
    return r.json()["files"]


async def push(api, files: dict[str, str], prune: bool = False, project: str = "prj_default") -> dict:
    """Plan, then apply exactly that plan; the plan and what was applied."""
    url = f"/v1/projects/{project}/manifest"
    plan = (await api.post(f"{url}/plan", json={"files": files, "prune": prune})).json()
    done = await api.post(f"{url}/apply", json={"files": files, "prune": prune, "plan_hash": plan["plan_hash"]})
    assert done.status_code == 200, done.text
    return {"plan": plan, **done.json()}


def with_library(files: dict[str, str], tag: str | None) -> dict[str, str]:
    import yaml

    root = yaml.safe_load(files["agentcanvas.yaml"])
    return {**files, "agentcanvas.yaml": yaml.safe_dump({**root, "library": tag})}


async def test_a_manifest_carries_the_library_pin_and_push_pins_it(api_client):
    """DEV-9b follow-up: agentcanvas.yaml says which version of the organisation library the project pins (the tag,
    never the library's files); push pins another through the same path as the pin route, and unpins with prune."""
    import yaml

    assert "library" not in yaml.safe_load((await manifest_files(api_client))["agentcanvas.yaml"])  # no pin yet
    await first_version(api_client)
    await pin(api_client, "prj_default", "v1")
    files = await manifest_files(api_client)
    assert yaml.safe_load(files["agentcanvas.yaml"])["library"] == "v1"
    assert not [p for p in files if p.startswith("org/") and p != "org/policies.yaml"]  # only the tag
    # the library's copy stays out; the project's own scripts it was published from are the project's code
    assert not [p for p in files if p.startswith("workspace/org/")]
    assert [p for p, text in files.items() if "def mark" in text] == ["workspace/scripts/fmt.py"]
    files = {p: text for p, text in files.items() if not p.startswith("workspace/")}  # the pin alone, from here on
    same = (await api_client.post(f"{P}/manifest/plan", json={"files": files})).json()
    assert same["summary"]["create"] + same["summary"]["update"] + same["summary"]["delete"] == 0, same

    await put(api_client, "prj_default", "scripts/fmt.py", FMT_V2)
    await publish(api_client, tag="v2", paths=["scripts/fmt.py"])
    done = await push(api_client, with_library(files, "v2"))
    item = next(i for i in done["plan"]["items"] if i["kind"] == "library")
    assert (item["name"], item["action"], item["diff"]) == (
        "org", "update", [{"path": "tag", "before": "v1", "after": "v2"}]
    )  # fmt: skip
    assert [(i["kind"], i["action"]) for i in done["applied"]] == [("library", "update")]
    status = (await api_client.get(f"{P}/library")).json()
    assert status["tag"] == "v2" and not status["modified"]
    fmt = (await api_client.get(f"{P}/files/org/scripts/fmt.py")).json()["content"]
    assert fmt == FMT_V2

    missing = (await api_client.post(f"{P}/manifest/plan", json={"files": with_library(files, "v9")})).json()
    item = next(i for i in missing["items"] if i["kind"] == "library")
    assert "no version 'v9'" in item["skipped"]
    bad = await api_client.post(f"{P}/manifest/plan", json={"files": with_library(files, "../x")})
    assert bad.status_code == 422

    kept = await push(api_client, with_library(files, None))  # without prune nothing is deleted
    assert kept["applied"] == [] and "prune" in kept["skipped"][0]["skipped"]
    assert (await api_client.get(f"{P}/library")).json()["tag"] == "v2"
    gone = await push(api_client, with_library(files, None), prune=True)
    assert [(i["kind"], i["action"]) for i in gone["applied"]] == [("library", "delete")]
    assert (await api_client.get(f"{P}/library")).json()["tag"] is None

    # a project made from a manifest pins its version too
    made = await api_client.post("/v1/projects/import", json={"files": with_library(files, "v1"), "name": "Copy"})
    assert made.status_code == 201, made.text
    assert (await api_client.get(f"/v1/projects/{made.json()['project_id']}/library")).json()["tag"] == "v1"


def test_pinning_from_a_manifest_needs_edit_code():
    """The pin route's permission (a custom role may build workflows without editing code)."""
    from agentcanvas.errors import Forbidden
    from agentcanvas.services import manifest

    ctx = manifest.Ctx(None, "org_default", "prj_default", "usr_dev", "builder",  # type: ignore[arg-type]
                       can=lambda p: p != "code.edit", org_can=lambda _: False)  # fmt: skip
    plan = manifest.Plan([manifest.Item("library", "org", "create", after={"tag": "v1"})], [], False)
    with pytest.raises(Forbidden) as err:
        manifest.check_permissions(ctx, plan)
    assert "code.edit" in err.value.detail
