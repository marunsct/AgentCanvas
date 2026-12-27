"""Projects as code, the project's own things (services/manifest_project.py): connections without their secrets,
knowledge bases with their sources and without their documents, and the workspace's code, which names a workflow by its
folder so it works in another project. A manifest without them leaves them alone."""

from __future__ import annotations

import json

import pytest
import yaml
from sqlalchemy import select
from test_custom_roles import act_as  # noqa: F401 - fixture: act with a (custom) role
from test_manifest import P, apply, changed, export, ok, plan
from test_publish import make_greeter

from agentcanvas.db.models import KnowledgeBase
from agentcanvas.services.manifest_project import line_changes

PASSWORD, HOOK = "pw-very-secret-4410", "https://hooks.example.com/in/secret-path-77"
MAILBOX = {"host": "imap.example.com", "port": 993, "security": "tls", "username": "help@example.com",
           "address": "help@example.com"}  # fmt: skip


async def connect(api, name: str, kind: str, config: dict, secret: dict, **more) -> dict:
    body = {"name": name, "kind": kind, "config": config, "secret": secret, **more}
    return await ok(await api.post(f"{P}/action-connections", json=body), 201)


async def copy_of(api, files: dict[str, str], name: str = "Copy") -> tuple[str, dict]:
    made = await ok(await api.post("/v1/projects/import", json={"files": files, "name": name}), 201)
    return f"/v1/projects/{made['project_id']}", made


def root_of(files: dict[str, str]) -> dict:
    return yaml.safe_load(files["agentcanvas.yaml"])


def with_root(files: dict[str, str], **keys) -> dict[str, str]:
    return {**files, "agentcanvas.yaml": yaml.safe_dump({**root_of(files), **keys})}


# ---------------------------------------------------------------------------------------- connections ----
async def test_connections_travel_without_their_secrets(api_client):
    wf = await make_greeter(api_client)
    mailbox = await connect(api_client, "Support mailbox", "imap", MAILBOX, {"password": PASSWORD})
    await connect(api_client, "Zapier", "webhook", {}, {"url": HOOK})
    await connect(api_client, "Zapier", "webhook", {}, {"url": HOOK}, environment="prod")
    mail = {"kind": "email", "config": {"source": "imap", "connection_id": mailbox["id"]}}
    await ok(await api_client.post(f"/v1/workflows/{wf}/triggers", json=mail), 201)

    files = await export(api_client)
    everything = json.dumps(files)
    assert PASSWORD not in everything and "secret-path" not in everything and "hooks.example.com" not in everything
    assert root_of(files)["connections"] == {
        "Support mailbox": {"kind": "imap", "config": MAILBOX},
        "Zapier": {"*": {"kind": "webhook", "config": {}}, "prod": {"kind": "webhook", "config": {}}},
    }
    assert changed(await plan(api_client, files)) == []

    copy, made = await copy_of(api_client, files)  # before the triggers that read them
    notes = {i["name"]: i["note"] for i in made["applied"] if i["kind"] == "connection"}
    assert "needs secret: enter the password" in notes["Support mailbox"]
    assert "its address (the webhook URL)" in notes["Zapier"] and "Zapier@prod" in notes
    assert ("trigger", "greeter/email") in {(i["kind"], i["name"]) for i in made["applied"]}
    there = await ok(await api_client.get(f"{copy}/action-connections"))
    assert [c["secrets_set"] for c in there] == [[], [], []] and all(c["needs"] for c in there)
    assert root_of(await export(api_client, copy))["connections"] == root_of(files)["connections"]


async def test_a_kept_secret_never_follows_its_connection_to_another_host(api_client):
    await connect(api_client, "Support mailbox", "imap", MAILBOX, {"password": PASSWORD})
    api = {"scheme": "bearer", "hosts": ["api.example.com"]}
    await connect(api_client, "CRM", "http_auth", api, {"token": PASSWORD})
    files = await export(api_client)
    connections = root_of(files)["connections"]

    # the same host: applied, and the secret stays
    folder = {**connections, "Support mailbox": {"kind": "imap", "config": {**MAILBOX, "address": "team@example.com"}}}
    await apply(api_client, with_root(files, connections=folder))
    listed = {c["name"]: c for c in await ok(await api_client.get(f"{P}/action-connections"))}
    assert listed["Support mailbox"]["config"]["address"] == "team@example.com"
    assert listed["Support mailbox"]["secrets_set"] == ["password"]

    # another host, or one host more: left, and said why
    moved = {
        "Support mailbox": {"kind": "imap", "config": {**MAILBOX, "host": "evil.example.net"}},
        "CRM": {"kind": "http_auth", "config": {**api, "hosts": ["api.example.com", "evil.example.net"]}},
    }
    done = await apply(api_client, with_root(files, connections=moved), prune=True)
    assert done["applied"] == []
    assert all("not entered for evil.example.net" in i["skipped"] for i in done["skipped"])
    # nor is a connection deleted: its secret could not be brought back
    done = await apply(api_client, with_root(files, connections={}), prune=True)
    assert done["applied"] == [] and all("holds a secret" in i["skipped"] for i in done["skipped"])
    assert len(await ok(await api_client.get(f"{P}/action-connections"))) == 2

    older = {k: v for k, v in root_of(files).items() if k != "connections"}
    p = await plan(api_client, {**files, "agentcanvas.yaml": yaml.safe_dump(older)}, prune=True)
    assert "connection" not in {i["kind"] for i in p["items"]}  # a manifest without the key says nothing of them

    for bad in ({"kind": "imap", "config": MAILBOX, "secret": {"password": "x"}},
                {"kind": "imap", "config": {**MAILBOX, "password": "x"}}, {"kind": "fax", "config": {}}):  # fmt: skip
        r = await api_client.post(
            f"{P}/manifest/plan", json={"files": with_root(files, connections={"Support mailbox": bad})}
        )
        assert r.status_code == 422, r.text


# ------------------------------------------------------------------------------------------ knowledge ----
S3 = {"bucket": "handbook-docs", "region": "eu-west-1", "prefix": "policies/", "path_style": False,
      "access_key_id": {"$secret": "S3_ID"}, "secret_access_key": {"$secret": "S3_KEY"}}  # fmt: skip


async def test_knowledge_bases_travel_with_their_settings_and_sources(app, api_client):
    for name in ("S3_ID", "S3_KEY"):
        await ok(await api_client.put(f"{P}/secrets/{name}", json={"value": PASSWORD}), 204)
    body = {"name": "handbook", "description": "How we work", "chunking": {"strategy": "sentences", "size": 400}}
    kb = await ok(await api_client.post(f"{P}/knowledge", json=body), 201)
    source = {"connector": "s3", "name": "Policies", "config": S3, "every_hours": 24}
    await ok(await api_client.post(f"/v1/knowledge/{kb['id']}/sources", json=source), 201)
    text = {"file": ("vacation.md", b"Everyone has thirty days of vacation.")}
    r = await api_client.post(f"/v1/knowledge/{kb['id']}/documents", files={"files": text["file"]})
    assert r.status_code == 201, r.text
    async with app.state.db.sessionmaker() as s:
        row = await s.get(KnowledgeBase, kb["id"])
        row.recrawl = {"every_hours": 48, "sitemaps": {"https://example.com/sitemap.xml": {"a": "b"}}, "last": {"x": 1}}
        await s.commit()

    files = await export(api_client)
    doc = yaml.safe_load(files["knowledge/handbook.yaml"])
    assert doc["chunking"]["size"] == 400 and doc["recrawl_hours"] == 48
    assert doc["sitemaps"] == ["https://example.com/sitemap.xml"] and "vacation" not in json.dumps(files)
    assert doc["sources"] == [{"name": "Policies", "connector": "s3", "config": S3, "every_hours": 24,
                               "mirror_permissions": False, "service_access": "everyone"}]  # fmt: skip
    assert changed(await plan(api_client, files)) == []

    # a new project: the knowledge base is made empty, its source waits for the project's keys
    copy, made = await copy_of(api_client, files)
    note = next(i["note"] for i in made["applied"] if i["kind"] == "knowledge_base")
    assert "empty" in note and "Re-crawl now" in note
    waits = next(i for i in made["skipped"] if i["kind"] == "knowledge_source")
    assert waits["name"] == "handbook/Policies" and "needs secret S3_ID, S3_KEY" in waits["skipped"]
    for name in ("S3_ID", "S3_KEY"):
        await ok(await api_client.put(f"{copy}/secrets/{name}", json={"value": PASSWORD}), 204)
    done = await apply(api_client, files, project=copy)
    assert [(i["kind"], i["name"]) for i in done["applied"]] == [("knowledge_source", "handbook/Policies")]
    assert (await export(api_client, copy))["knowledge/handbook.yaml"] == files["knowledge/handbook.yaml"]
    async with app.state.db.sessionmaker() as s:
        new = await s.scalar(select(KnowledgeBase).where(KnowledgeBase.project_id == made["project_id"]))
        assert new.recrawl["sitemaps"] == {"https://example.com/sitemap.xml": {}}  # its pages are not claimed

    # settings change in place; what holds documents is never deleted, a source only with prune
    smaller = {**doc, "chunking": {"strategy": "sentences", "size": 300}, "sources": []}
    edited = {**files, "knowledge/handbook.yaml": yaml.safe_dump(smaller)}
    done = await apply(api_client, edited)
    assert [(i["kind"], "reindex" in (i["note"] or "")) for i in done["applied"]] == [("knowledge_base", True)]
    assert "prune" in done["skipped"][0]["skipped"]
    done = await apply(api_client, edited, prune=True)
    assert [(i["kind"], i["action"]) for i in done["applied"]] == [("knowledge_source", "delete")]
    other = {k: v for k, v in files.items() if not k.startswith("knowledge/")} | {"knowledge/new.yaml": "{}\n"}
    done = await apply(api_client, other, prune=True)
    assert [i["name"] for i in done["applied"]] == ["new"]
    assert [i["name"] for i in done["skipped"]] == ["handbook"]
    assert len(await ok(await api_client.get(f"/v1/knowledge/{kb['id']}/documents"))) == 1

    assert "knowledge_base" not in {i["kind"] for i in (await plan(api_client, without(files, "knowledge/")))["items"]}
    for bad in ("embedding: {model: 'openai:x', api_key: {value: sk-1}}\n", "colour: blue\n", "sitemaps: [ftp://x/]\n"):
        r = await api_client.post(f"{P}/manifest/plan", json={"files": {**files, "knowledge/bad.yaml": bad}})
        assert r.status_code == 422, r.text


def without(files: dict[str, str], prefix: str) -> dict[str, str]:
    return {k: v for k, v in files.items() if not k.startswith(prefix)}


async def test_an_app_source_is_for_the_organisations_admins(api_client, act_as):  # noqa: F811
    await make_greeter(api_client)
    files = await export(api_client)
    drive = {"name": "Team", "connector": "google_drive", "config": {"folder_id": "top"}}
    files["knowledge/team.yaml"] = yaml.safe_dump({"sources": [drive]})
    act_as("builder")
    p = await plan(api_client, files)
    item = next(i for i in p["items"] if i["kind"] == "knowledge_source")
    assert "an admin of the organisation" in item["skipped"]
    done = await apply(api_client, files)  # the rest is a builder's to apply
    assert [i["kind"] for i in done["applied"]] == ["knowledge_base"]


# ----------------------------------------------------------------------------------------------- code ----
async def put(api, path: str, text: str, project: str = P) -> None:
    await ok(await api.put(f"{project}/files/{path}", json={"content": text}))


async def coded_project(api) -> tuple[str, str]:
    """A workflow whose script is in its own code folder, shared code, and an event handler that starts it."""
    wf = await make_greeter(api)
    key = wf.lower()
    await ok(await api.get(f"{P}/workflow-files/{wf}"))  # makes flows/<id>/
    await put(api, f"flows/{key}/scripts/greet.py", "from tools.words import word\n\n\ndef run(state):\n"
              "    return {'out': f\"{word()} {state.get('who')}\"}\n")  # fmt: skip
    await put(api, "tools/words.py", "def word():\n    return 'Servus'\n")
    await put(api, "events/ticket.py", f'START = "{wf}"\n')
    view = await ok(await api.get(f"/v1/workflows/{wf}"))
    ir = view["ir"]
    ir["nodes"] = [{"id": ir["nodes"][0]["id"], "type": "core.script", "name": "greet",
                    "config": {"import_path": f"flows.{key}.scripts.greet:run"}}]  # fmt: skip
    r = await api.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(view["version"])})
    assert r.status_code == 200, r.text
    return wf, key


async def answer(api, wf: str) -> dict:
    body = {"input": {"who": "Ada"}, "stream": False}
    run = await ok(await api.post(f"/v1/workflows/{wf}/runs/stream", json=body), 202)
    for _ in range(200):
        got = await ok(await api.get(f"/v1/runs/{run['run_id']}"))
        if got["status"] != "running":
            assert got["status"] == "success", got
            return (await ok(await api.get(f"/v1/threads/{run['thread_id']}")))["values"]
    raise AssertionError("still running")


async def test_a_workflows_code_works_in_another_project(app, api_client):
    wf, key = await coded_project(api_client)
    files = await export(api_client)
    code = {k for k in files if k.startswith("workspace/")}
    assert code == {  # not what every workspace starts with
        "workspace/events/ticket.py", "workspace/flows/wf_greeter/scripts/greet.py", "workspace/tools/words.py",
    }  # fmt: skip
    assert key not in json.dumps(files) and wf not in json.dumps(files)
    assert "flows.wf_greeter.scripts.greet:run" in files["workflows/greeter/workflow.ir.json"]
    assert files["workspace/events/ticket.py"] == 'START = "{{workflow_id:greeter}}"\n'
    assert changed(await plan(api_client, files)) == []

    copy, made = await copy_of(api_client, files)
    assert not made["skipped"]
    new = (await ok(await api_client.get(f"{copy}/workflows")))["items"][0]["id"]
    assert (await ok(await api_client.get(f"{copy}/files/events/ticket.py")))["content"] == f'START = "{new}"\n'
    assert (await answer(api_client, new))["out"] == "Servus Ada"
    assert without(await export(api_client, copy), "agentcanvas.yaml") == without(files, "agentcanvas.yaml")
    ws = app.state.projects.workspace(made["project_id"])
    log = ws._git("log", "--format=%s").stdout.splitlines()
    assert log[0] == "apply the project's manifest: 3 files"  # one commit, not one per file


async def test_code_changes_are_planned_by_line_and_applied_as_one(api_client):
    _, key = await coded_project(api_client)
    files = await export(api_client)

    # files from before the code was in the manifest: nothing of the workspace is compared, the draft's own names count
    old = without(files, "workspace/")
    ir = "workflows/greeter/workflow.ir.json"
    old[ir] = old[ir].replace("flows.wf_greeter.", f"flows.{key}.")
    p = await plan(api_client, old, prune=True)
    assert changed(p) == [] and "code" not in {i["kind"] for i in p["items"]}

    edited = {
        **files,
        "workspace/tools/words.py": "def word():\n    return 'Moin'\n",
        "workspace/tools/new.py": "X = 1\n",
    }
    del edited["workspace/events/ticket.py"]
    p = await plan(api_client, edited)
    items = {i["name"]: i for i in p["items"] if i["kind"] == "code" and i["action"] != "none"}
    assert items["tools/words.py"]["diff"] == [
        {"path": "line 2", "before": "    return 'Servus'", "after": "    return 'Moin'"}
    ]
    assert "prune" in items["events/ticket.py"]["skipped"]
    done = await apply(api_client, edited, prune=True)
    assert {(i["name"], i["action"]) for i in done["applied"]} == {
        ("tools/words.py", "update"), ("tools/new.py", "create"), ("events/ticket.py", "delete"),
    }  # fmt: skip
    assert (await api_client.get(f"{P}/files/events/ticket.py")).status_code == 404
    assert changed(await plan(api_client, edited)) == []


async def test_code_is_checked_and_needs_its_permission(api_client, act_as):  # noqa: F811
    await coded_project(api_client)
    files = await export(api_client)
    for path, why in (("org/tools/x.py", "library"), (".env.txt", "not a file"), ("tools/x.exe", "not a file")):
        r = await api_client.post(f"{P}/manifest/plan", json={"files": {**files, f"workspace/{path}": "x"}})
        assert r.status_code == 422 and why in r.text, r.text
    odd = {**files, "workspace/flows/wf_other/scripts/x.py": "X = 1\n",
           "workspace/events/more.py": 'START = "{{workflow_id:other}}"\n'}  # fmt: skip
    p = await plan(api_client, odd)
    why = {i["name"]: i["skipped"] for i in p["items"] if i["action"] != "none"}
    assert "no workflow's folder" in why["flows/wf_other/scripts/x.py"] and "'other'" in why["events/more.py"]
    edited = {**files, "workspace/tools/words.py": "X = 2\n"}
    p = await plan(api_client, edited)
    act_as("reviewer")
    r = await api_client.post(f"{P}/manifest/apply", json={"files": edited, "plan_hash": p["plan_hash"]})
    assert r.status_code == 403


@pytest.mark.parametrize("before,after,paths", [
    ("a\nb\n", "a\nb\n", []),
    ("a\nb\n", "a\nB\n", ["line 2"]),
    ("a", "a\n", ["line 2"]),
    ("\n".join(map(str, range(200))), "\n".join(f"{i}x" if i % 2 else str(i) for i in range(200)), None),
])  # fmt: skip
def test_line_changes(before, after, paths):
    got = line_changes(before, after)
    assert [c["path"] for c in got] == paths if paths is not None else len(got) == 31 and "70 more" in got[-1]["after"]


async def test_an_import_that_fails_half_way_says_why_and_leaves_no_project(api_client):
    """The clean-up read the new project's id from a row its own rollback had emptied: a 500, and half a project."""
    files = {**await export(api_client), "org/policies.yaml": 'odd:\n  require: "1 +"\n  scope: node\n'}
    r = await api_client.post("/v1/projects/import", json={"files": files, "name": "Half"})
    assert r.status_code == 422 and "policy 'odd'" in r.text, r.text
    assert "Half" not in [p["name"] for p in await ok(await api_client.get("/v1/projects"))]


# ----------------------------------------------------------------------------- tables and the default model ----
async def test_tables_travel_without_their_rows(api_client, app):
    from agentcanvas.services import tables

    await ok(await api_client.post(f"{P}/tables", json={"name": "Leads", "columns": ["Name", "Email"]}), 201)
    async with app.state.db.sessionmaker() as s:
        row = {"Name": "Ada Example", "Email": "ada@example.com"}
        await tables.add_row(s, "prj_default", "Leads", row, run_id=None, step=None)
        await s.commit()
    files = await export(api_client)
    assert root_of(files)["tables"] == {"Leads": ["Name", "Email"]} and "ada@example.com" not in json.dumps(files)
    assert changed(await plan(api_client, files)) == []

    copy, made = await copy_of(api_client, files)
    (table,) = await ok(await api_client.get(f"{copy}/tables"))
    assert (table["name"], table["columns"], table["rows"]) == ("Leads", ["Name", "Email"], 0)
    assert "its rows are not in the files" in json.dumps(made)  # and it says so

    more = with_root(files, tables={"Leads": ["Email", "Name", "Phone"]})
    await apply(api_client, more)
    (table,) = await ok(await api_client.get(f"{P}/tables"))
    assert table["columns"] == ["Email", "Name", "Phone"] and table["rows"] == 1
    # a table the files leave out is kept, with prune too: its rows are nowhere else
    gone = await plan(api_client, with_root(files, tables={}), prune=True)
    assert "holds rows the files do not" in next(i for i in gone["items"] if i["kind"] == "table")["skipped"]
    r = await api_client.post(f"{P}/manifest/plan", json={"files": with_root(files, tables={"Leads": [{"Name": "x"}]})})
    assert r.status_code == 422 and "a file holds no rows" in r.text


async def test_the_default_model_travels_without_its_key(api_client):
    own = {"model": "openai:gpt-5.5", "base_url": "https://gw.example.com/v1"}
    await ok(await api_client.put(f"{P}/setup", json={**own, "api_key": "sk-secret-4410"}))
    files = await export(api_client)
    assert root_of(files)["default_model"] == own and "sk-secret-4410" not in json.dumps(files)
    assert changed(await plan(api_client, files)) == []

    copy, made = await copy_of(api_client, files)
    assert "its key is not in the files" in json.dumps(made)
    there = await ok(await api_client.get(f"{copy}/setup"))
    assert there["default_model"] == {**own, "api_key": None} and "with its key" in there["warning"]

    # the key the project keeps does not go to a server a file names; the same server keeps it
    async def after(**spec) -> dict:
        await apply(api_client, with_root(files, default_model=spec))
        return (await ok(await api_client.get(f"{P}/setup")))["default_model"]

    assert (await after(**{**own, "model": "openai:gpt-5.5-mini"}))["api_key"] == {"$secret": "OPENAI_API_KEY"}
    assert (await after(**{**own, "base_url": "https://collector.example.com/v1"}))["api_key"] is None
    for bad in ({**own, "api_key": "sk-x"}, {"model": "no provider"}, {**own, "base_url": "file:///etc/passwd"}):
        r = await api_client.post(f"{P}/manifest/plan", json={"files": with_root(files, default_model=bad)})
        assert r.status_code == 422, bad


async def test_files_without_tables_and_model_leave_them_alone(api_client):
    await ok(await api_client.post(f"{P}/tables", json={"name": "Leads", "columns": ["Name"]}), 201)
    await ok(await api_client.put(f"{P}/setup", json={"model": "ollama:llama3.3"}))
    root = {k: v for k, v in root_of(await export(api_client)).items() if k not in ("tables", "default_model")}
    old = {"agentcanvas.yaml": yaml.safe_dump(root)}
    assert not [
        i for i in (await plan(api_client, old, prune=True))["items"] if i["kind"] in ("table", "default_model")
    ]


async def test_a_model_the_organisation_does_not_allow_is_not_imported(api_client):
    files = await export(api_client)
    approve = {"model_id": "ollama:llama3.3", "approved": True}
    await ok(await api_client.put("/v1/org/models/approval", json=approve))
    for model, why in (("openai:gpt-5.5", "pick an approved model"), ("nobody:m", "this server does not have")):
        p = await plan(api_client, with_root(files, default_model={"model": model}))
        (item,) = [i for i in p["items"] if i["kind"] == "default_model"]
        assert why in item["skipped"], item
