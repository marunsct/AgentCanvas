"""A saved version runs the workspace code it was made with (`workspace/versions.py`), wherever it runs."""

from __future__ import annotations

import asyncio
import io
import shutil
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update
from test_publish import P, bearer, make_greeter
from test_worker_tier import pg, server

from agentcanvas.db.models import AuditLog, Run, WorkflowVersion
from agentcanvas.ir.models import Workflow
from agentcanvas.services import version_code
from agentcanvas.services.audit_sink import SECURITY_ACTIONS


async def ok(r: Any, status: int = 200) -> Any:
    got = await r if hasattr(r, "__await__") else r
    assert got.status_code == status, got.text
    return got.json()


def code(answer: str) -> dict:
    return {"content": f"def run(state):\n    return {{'out': '{answer}'}}\n"}


async def save(api, answer: str, path: str = "scripts/say.py") -> None:
    await ok(api.put(f"{P}/files/{path}", json=code(answer)))


async def speaker(api, answer: str = "one") -> str:
    """A workflow whose only step runs `scripts/say.py`."""
    await save(api, answer)
    wf = await make_greeter(api)
    doc = await ok(api.get(f"/v1/workflows/{wf}"))
    step = {"id": doc["ir"]["nodes"][0]["id"], "type": "core.script", "name": "say",
            "config": {"import_path": "scripts.say:run"}}  # fmt: skip
    ir = {**doc["ir"], "nodes": [step]}
    await ok(api.put(f"/v1/workflows/{wf}", json={"ir": ir}, headers={"If-Match": str(doc["version"])}))
    return wf


async def publish(api, wf: str, environment: str = "prod") -> dict:
    return await ok(api.post(f"/v1/workflows/{wf}/publish", json={"environment": environment}))


async def answer(api, published: dict, key: str | None = None) -> str:
    url = f"/v1/deployments/{published['deployment']['id']}/runs/wait"
    r = await ok(api.post(url, json={"input": {"who": "Ada"}}, headers=bearer(key or published["api_key"])))
    return r["output"]["out"]


async def unpin(app, wf: str) -> None:
    """The workflow's versions as a server upgraded from before code was pinned has them."""
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(WorkflowVersion).where(WorkflowVersion.workflow_id == wf).values(code_pinned=False))
        await s.commit()


async def test_publishing_again_pins_a_version_from_before(app, api_client):
    wf = await speaker(api_client)
    first = await publish(api_client, wf)
    again = await publish(api_client, wf)
    assert again["deployment"]["semver"] == first["deployment"]["semver"] == "1.0.0"  # nothing changed
    await unpin(app, wf)
    now = await publish(api_client, wf)
    assert now["deployment"]["semver"] == "1.1.0"
    versions = await ok(api_client.get(f"/v1/workflows/{wf}/versions"))
    assert [(v["semver"], v["code_pinned"]) for v in versions] == [("1.1.0", True), ("1.0.0", False)]
    assert versions[0]["workspace_commit"] == versions[1]["workspace_commit"]


async def test_a_version_keeps_files_changed_outside_the_editor(app, api_client):
    wf = await speaker(api_client)
    one = await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    root = Path(app.state.settings.workspaces_dir) / "prj_default"
    (root / "scripts/say.py").write_text(code("by hand")["content"])
    two = await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    assert two["workspace_commit"] != one["workspace_commit"] and two["code_pinned"]
    saved = await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 409)  # it is in the history now
    assert "nothing changed" in saved["detail"]


# ------------------------------------------------------------------------------------------ what a run loads ----
async def test_each_environment_runs_the_code_of_the_version_it_serves(app, api_client):
    """Two versions side by side in one process: their modules are apart, and an edit reaches neither."""
    wf = await speaker(api_client, "one")
    staging = await publish(api_client, wf, "staging")
    await save(api_client, "two")
    prod = await publish(api_client, wf, "prod")
    await save(api_client, "three")
    for _ in range(2):  # the second time from what this process keeps
        got = await asyncio.gather(answer(api_client, staging), answer(api_client, prod))
        assert got == ["one", "two"]
    draft = await ok(api_client.post(f"/v1/workflows/{wf}/runs/stream", json={"input": {}, "stream": False}), 202)
    assert (await app.state.runner.wait(draft["run_id"])).status == "success"
    state = await ok(api_client.get(f"/v1/threads/{draft['thread_id']}"))
    assert state["values"]["out"] == "three"  # the draft follows the editor
    assert app.state.projects.versions._held == {}  # nothing is held once the runs ended


async def test_a_promoted_version_keeps_its_code(app, api_client):
    wf = await speaker(api_client, "one")
    await publish(api_client, wf, "staging")
    await save(api_client, "two")
    body = {"from_environment": "staging", "to_environment": "prod"}
    prod = await ok(api_client.post(f"/v1/workflows/{wf}/promote", json=body))
    assert await answer(api_client, prod) == "one"
    again = await publish(api_client, wf, "prod")  # and a publish takes the workspace as it is
    assert await answer(api_client, again, prod["api_key"]) == "two"
    back = await ok(api_client.post(f"/v1/deployments/{prod['deployment']['id']}/rollback", json={}))
    assert back["deployment"]["semver"] == "1.0.0"
    assert await answer(api_client, prod) == "one"


async def test_code_the_step_imports_and_its_files_come_from_the_version(app, api_client):
    """Not only the step's own file: what it imports, a tool's module and a file it reads beside it."""

    async def write(word: str) -> None:
        await ok(api_client.put(f"{P}/files/scripts/words.py", json={"content": f"WORD = '{word}'\n"}))
        await ok(api_client.put(f"{P}/files/scripts/words.txt", json={"content": word}))

    await write("old")
    wf = await speaker(api_client)
    text = ("from pathlib import Path\nfrom scripts.words import WORD\n\n\ndef run(state):\n    from . import words\n"
            "    kept = (Path(__file__).parent / 'words.txt').read_text()\n"
            "    return {'out': f'{WORD} {words.WORD} {kept}'}\n")  # fmt: skip
    await ok(api_client.put(f"{P}/files/scripts/say.py", json={"content": text}))
    prod = await publish(api_client, wf)
    await write("new")
    assert await answer(api_client, prod) == "old old old"


async def test_an_unpinned_version_runs_the_live_code_until_published_again(app, api_client):
    """What an upgraded server has: nothing changes for it by itself."""
    wf = await speaker(api_client, "one")
    prod = await publish(api_client, wf)
    await unpin(app, wf)
    await save(api_client, "two")
    assert await answer(api_client, prod) == "two"
    again = await publish(api_client, wf)
    await save(api_client, "three")
    assert await answer(api_client, again, prod["api_key"]) == "two"


# ------------------------------------------------------------------------------------------- paused conversations ----
def asks_first(wf: str, framework: str | None = None) -> dict:
    """Waits for a person, then runs `scripts/say.py`."""
    ir = {
        "id": wf, "name": "Asks", "state": {"channels": [{"name": n} for n in ("who", "out")] + [
            {"name": "ok", "type": {"type": "object"}}]},
        "nodes": [{"id": "n_ok", "type": "core.approval", "name": "check", "config": {"show": "who", "output": "ok"}},
                  {"id": "n_say", "type": "core.script", "name": "say", "config": {"import_path": "scripts.say:run"}}],
        "edges": [{"id": f"e_{a}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}
                  for a, b in (("START", "n_ok"), ("n_ok", "n_say"), ("n_say", "END"))],
    }  # fmt: skip
    return ir | ({"framework": framework} if framework else {})


async def asker(api, framework: str | None = None) -> str:
    await save(api, "one")
    wf = await ok(api.post(f"{P}/workflows", json={"name": "Asks"}), 201)
    body = {"ir": asks_first(wf["id"], framework)}
    await ok(api.put(f"/v1/workflows/{wf['id']}", json=body, headers={"If-Match": str(wf["version"])}))
    return wf["id"]


async def ask_prod(api, published: dict, thread_id: str | None = None) -> dict:
    url = f"/v1/deployments/{published['deployment']['id']}/runs/wait"
    body = {"input": {"who": "Ada"}} | ({"thread_id": thread_id} if thread_id else {})
    return await ok(api.post(url, json=body, headers=bearer(published["api_key"])))


async def approve(app, api, thread_id: str) -> dict:
    got = await ok(
        api.post(f"/v1/threads/{thread_id}/resume", json={"value": {"approved": True}, "stream": False}), 202
    )
    assert (await app.state.runner.wait(got["run_id"])).status == "success"
    return await ok(api.get(f"/v1/threads/{thread_id}"))


@pytest.mark.parametrize("republished", [False, True])
async def test_a_paused_run_goes_on_with_the_code_it_began_with(app, api_client, republished):
    """After an edit, and also after a new version that could resume it is live: its approval was asked by the old
    code, so the old code acts on the answer. The conversation's next message runs the new version."""
    wf = await asker(api_client)
    prod = await publish(api_client, wf)
    paused = await ask_prod(api_client, prod)
    assert paused["status"] == "interrupted"
    await save(api_client, "two")
    if republished:
        assert (await publish(api_client, wf))["deployment"]["semver"] == "1.1.0"
    done = await approve(app, api_client, paused["thread_id"])
    assert done["values"]["out"] == "one"
    again = await ask_prod(api_client, prod, paused["thread_id"])
    done = await approve(app, api_client, again["thread_id"])
    assert done["values"]["out"] == ("two" if republished else "one")


async def test_a_fork_and_the_saved_state_use_the_versions_code(app, api_client):
    wf = await asker(api_client)
    prod = await publish(api_client, wf)
    thread = (await ask_prod(api_client, prod))["thread_id"]
    await approve(app, api_client, thread)
    root = Path(app.state.settings.workspaces_dir) / "prj_default"
    await ok(api_client.put(f"{P}/files/scripts/say.py", json={"content": "raise RuntimeError('broken draft')\n"}))
    assert "broken" in (root / "scripts/say.py").read_text()
    history = await ok(api_client.get(f"/v1/threads/{thread}/history"))
    assert (await ok(api_client.get(f"/v1/threads/{thread}/explain")))[-1]["text"]
    before_say = next(c for c in history if c["next"] == ["n_say"])
    body = {"checkpoint_id": before_say["checkpoint_id"], "mode": "copy", "stream": False}
    fork = await ok(api_client.post(f"/v1/threads/{thread}/fork", json=body), 202)
    assert (await app.state.runner.wait(fork["run_id"])).status == "success"
    assert (await ok(api_client.get(f"/v1/threads/{fork['thread_id']}")))["values"]["out"] == "one"


async def test_a_run_handed_over_goes_on_with_its_versions_code(app, api_client):
    slow = "import asyncio\n\n\nasync def run(state):\n    await asyncio.sleep({s})\n    return {{'out': '{w}'}}\n"
    wf = await speaker(api_client)
    await ok(api_client.put(f"{P}/files/scripts/say.py", json={"content": slow.format(s=0.5, w="one")}))
    prod = await publish(api_client, wf)
    going = asyncio.create_task(ask_prod(api_client, prod))
    runner = app.state.runner
    while not runner.active():
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.1)
    [stopped] = await runner.drain(0.05)
    await going
    await ok(api_client.put(f"{P}/files/scripts/say.py", json={"content": slow.format(s=0, w="two")}))
    runner.draining = False  # the next server
    [resumed] = await app.state.handover.tick()
    assert resumed != stopped and (await runner.wait(resumed)).status == "success"
    async with app.state.db.sessionmaker() as s:
        run = await s.get(Run, resumed)
    assert (await ok(api_client.get(f"/v1/threads/{run.thread_id}")))["values"]["out"] == "one"


# ------------------------------------------------------------------------------------------- a missing commit ----
async def rewrite_history(app, wf: str) -> None:
    """The version names a commit the workspace no longer has, on a server that kept no copy of it."""
    async with app.state.db.sessionmaker() as s:
        await s.execute(update(WorkflowVersion).where(WorkflowVersion.workflow_id == wf)
                        .values(workspace_commit="0123456789" * 4))  # fmt: skip
        await s.commit()


async def test_a_version_whose_commit_is_gone_is_refused_and_audited(app, api_client):
    wf = await speaker(api_client)
    prod = await publish(api_client, wf)
    await rewrite_history(app, wf)
    url = f"/v1/deployments/{prod['deployment']['id']}/runs/wait"
    for _ in range(3):
        r = await api_client.post(url, json={"input": {"who": "Ada"}}, headers=bearer(prod["api_key"]))
        assert r.status_code == 409 and r.json()["title"] == "Workspace code missing", r.text
        assert "publish the workflow again" in r.json()["detail"]
    async with app.state.db.sessionmaker() as s:
        rows = (await s.scalars(select(AuditLog).where(AuditLog.action == "run_code_missing"))).all()
        assert (await s.scalars(select(Run))).all() == []  # nothing ran, not even with the live code
    [row] = rows  # one an hour, not one a call
    assert row.target == f"wf_id={wf}" and row.detail["version_id"] == prod["deployment"]["version_id"]
    assert row.detail["commit"].startswith("0123456789")
    assert "run_code_missing" in SECURITY_ACTIONS
    assert app.state.runner.active_by_thread == {}
    again = await publish(api_client, wf)  # the way out it names
    assert await answer(api_client, again, prod["api_key"]) == "one"


async def test_a_version_without_workspace_code_runs_although_its_commit_is_gone(app, api_client):
    wf = await make_greeter(api_client)
    prod = await publish(api_client, wf)
    await rewrite_history(app, wf)
    assert await answer(api_client, prod) == "Hello Ada"


# ------------------------------------------------------------------------------------- tests, experiments, exports ----
async def test_the_tests_and_experiments_of_a_version_run_its_code(app, api_client):
    wf = await speaker(api_client, "one")
    case = {"name": "says one", "input": {"who": "Ada"}, "expect": {"channels": {"out": "one"}}}
    await ok(api_client.post(f"/v1/workflows/{wf}/test-cases", json=case), 201)
    await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    await save(api_client, "two")
    assert (await ok(api_client.post(f"/v1/workflows/{wf}/test-cases/run", json={"version": "1.0.0"})))["passed"] == 1
    assert (await ok(api_client.post(f"/v1/workflows/{wf}/test-cases/run", json={})))["failed"] == 1
    body = {"version": "1.0.0", "to_environment": "prod"}  # so a promotion's tests judge what will run
    prod = await ok(api_client.post(f"/v1/workflows/{wf}/promote", json=body))
    assert await answer(api_client, prod) == "one"
    refused = await api_client.post(f"/v1/workflows/{wf}/publish", json={"environment": "prod"})
    assert refused.status_code == 422, refused.text  # and a publish's judge the workspace as it is


async def test_the_export_of_a_version_holds_its_code(app, api_client):
    wf = await speaker(api_client, "one")
    await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    await save(api_client, "two")

    async def exported(query: str) -> str:
        r = await api_client.get(f"/v1/workflows/{wf}/export.zip{query}")
        assert r.status_code == 200, r.text
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            [name] = [n for n in z.namelist() if n.endswith("scripts/say.py")]
            return z.read(name).decode()

    assert "'one'" in await exported("?version=1.0.0") and "'two'" in await exported("")


# ------------------------------------------------------------------------------- other frameworks, other sandboxes ----
@pytest.fixture
async def frameworks(monkeypatch, settings):
    monkeypatch.setenv("AGENTCANVAS_ADAPTERS", "langchain,echo,pydantic_ai")
    from agentcanvas.api.main import create_app

    application = create_app(settings)
    async with application.router.lifespan_context(application):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://test") as c:
            yield application, c


class StandInWorker:
    """A framework's worker process: like the real ones, it asks the server to run the workflow's Script step."""

    async def run(self, run_id: str, request: dict, handle: Any):
        out = await handle("script", {"import_path": "scripts.say:run", "state": request["input"]})
        yield {"type": "RUN_FINISHED", "outcome": "success", "output": out}


@pytest.mark.parametrize("framework", ["echo", "pydantic_ai"])
async def test_the_workers_of_other_frameworks_run_the_versions_code(frameworks, monkeypatch, framework):
    _, api = frameworks
    if framework == "pydantic_ai":
        from agentcanvas.adapters import framework_adapter

        kind = type(framework_adapter("pydantic_ai"))
        monkeypatch.setattr(kind, "python", lambda self: "python")
        monkeypatch.setattr(kind, "worker", lambda self, python: StandInWorker())
    wf = await speaker(api, "one")
    doc = await ok(api.get(f"/v1/workflows/{wf}"))
    body = {"ir": {**doc["ir"], "framework": framework}}
    await ok(api.put(f"/v1/workflows/{wf}", json=body, headers={"If-Match": str(doc["version"])}))
    first = await publish(api, wf, "staging")
    await save(api, "two")
    second = await publish(api, wf, "prod")
    await save(api, "three")
    assert [await answer(api, first), await answer(api, second), await answer(api, first)] == ["one", "two", "one"]


async def test_the_docker_sandbox_mounts_the_versions_files(app, api_client, monkeypatch):
    """Without Docker: the command a call would run mounts the version's read-only folder, not the live one."""
    from agentcanvas.sandbox import runners

    wf = await speaker(api_client, "one")
    projects = app.state.projects
    projects.settings = projects.settings.model_copy(update={"script_execution": "docker"})
    mounted: list[str] = []

    async def exchange(mode: str, workspace: Path, import_path: str, payload: dict, image: str, *a: Any, **kw: Any):
        argv = runners.docker_command(image, workspace, import_path)
        mounted.append(next(m for m in argv if m.endswith(":/ws:ro")).removesuffix(":/ws:ro"))
        file = Path(mounted[-1]) / "scripts/say.py"
        assert mode == "docker" and file.stat().st_mode & 0o444 == 0o444  # the sandbox's user reads it
        return {"update": {"out": "one" if "'one'" in file.read_text() else "the live code"}}

    monkeypatch.setattr(runners, "_exchange", exchange)
    prod = await publish(api_client, wf)
    await save(api_client, "two")
    assert await answer(api_client, prod) == "one"
    assert mounted and all(Path(m).parent == projects.versions.root / "prj_default" for m in mounted)


async def test_a_deleted_projects_versions_go_with_it(app, api_client):
    project = await ok(api_client.post("/v1/projects", json={"name": "Short-lived"}), 201)
    wf = await ok(api_client.post(f"/v1/projects/{project['id']}/workflows", json={"name": "W"}), 201)
    code_ = app.state.version_code
    version = await ok(api_client.post(f"/v1/workflows/{wf['id']}/versions", json={}), 201)
    async with code_.using(Workflow.model_validate(wf["ir"]), project["id"], version["id"]):
        root = version_code.CURRENT.get().root
        assert (root / "README.md").is_file()
    r = await api_client.delete(f"/v1/projects/{project['id']}")
    assert r.status_code in (200, 204), r.text
    assert not root.parent.exists()


async def test_a_project_another_server_deleted_leaves_no_files_here(app, api_client):
    """Each server keeps its own copies: the retention tick of the others removes theirs."""
    prod = await publish(api_client, await speaker(api_client))
    assert await answer(api_client, prod) == "one"
    kept = app.state.projects.versions.root
    (kept / "prj_gone" / ("a" * 40)).mkdir(parents=True)
    await app.state.retention.tick(datetime.now(UTC))
    assert not (kept / "prj_gone").exists() and (kept / "prj_default").is_dir()


# ----------------------------------------------------------------------------------------- what a release changes ----
async def needs_approval(api, environment: str = "prod") -> None:
    body = {"required_approvals": 1, "allow_self": True}
    await ok(api.put(f"/v1/org/environments/{environment}/rule", json=body))


async def test_a_release_request_names_the_workspace_files_that_change(app, api_client):
    wf = await speaker(api_client, "one")
    await ok(api_client.put(f"{P}/files/scripts/old.py", json={"content": "X = 1\n"}))
    first = await publish(api_client, wf)
    await save(api_client, "two")
    await ok(api_client.put(f"{P}/files/tools/fresh.py", json={"content": "Y = 1\n"}))
    assert (await api_client.delete(f"{P}/files/scripts/old.py")).status_code == 204
    await needs_approval(api_client)
    asked = await ok(api_client.post(f"/v1/workflows/{wf}/publish", json={}), 202)
    code_ = asked["request"]["evidence"]["diff"]["code"]
    assert [code_[k] for k in ("added", "changed", "removed")] == [1, 1, 1] and not code_["unpinned"]
    assert [(f["path"], f["change"]) for f in code_["files"]] == [
        ("scripts/old.py", "removed"), ("scripts/say.py", "changed"), ("tools/fresh.py", "added")]  # fmt: skip
    await save(api_client, "three")  # the diff is of the two versions, not of the workspace
    pair = f"/v1/workflows/{wf}/versions/{first['deployment']['semver']}/diff/{asked['request']['semver']}"
    assert (await ok(api_client.get(pair)))["code"] == code_
    said = await ok(api_client.get(f"{pair}/files/scripts/say.py"))
    assert "'one'" in said["before"] and "'two'" in said["after"]
    assert (await ok(api_client.get(f"{pair}/files/tools/fresh.py")))["before"] is None
    assert (await ok(api_client.get(f"{pair}/files/scripts/old.py")))["after"] is None
    for path in ("../../etc/passwd", "%2e%2e/%2e%2e/etc/passwd", "/etc/passwd", ".git/config", "nope.py"):
        assert (await api_client.get(f"{pair}/files/{path}")).status_code == 404
    draft = await ok(api_client.get(f"/v1/workflows/{wf}/versions/1.1.0/diff/draft"))
    assert [f["path"] for f in draft["code"]["files"]] == ["scripts/say.py"]


async def test_a_workflow_without_code_has_no_file_changes_to_name(app, api_client):
    wf = await make_greeter(api_client)
    await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    await save(api_client, "two")
    assert (await ok(api_client.get(f"/v1/workflows/{wf}/versions/1.0.0/diff/draft")))["code"] is None


async def test_the_comparison_says_when_a_versions_files_are_gone(app, api_client):
    wf = await speaker(api_client, "one")
    await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    await rewrite_history(app, wf)
    got = await ok(api_client.get(f"/v1/workflows/{wf}/versions/1.0.0/diff/draft"))
    assert got["code"]["missing"] == ["1.0.0"] and got["code"]["files"] == []


async def test_what_is_live_on_an_unpinned_version_says_so_until_published_again(app, api_client):
    wf = await speaker(api_client, "one")
    prod = await publish(api_client, wf)
    dep = prod["deployment"]["id"]
    plain = await make_greeter(api_client)
    await publish(api_client, plain)

    async def told() -> list[bool]:
        live = {w["id"]: w for w in await ok(api_client.get(f"{P}/live"))}
        assert live[plain]["deployments"][0]["runs_live_code"] is False  # it uses no code: nothing to say
        [listed] = await ok(api_client.get(f"/v1/workflows/{wf}/deployments"))
        history = await ok(api_client.get(f"/v1/deployments/{dep}/releases"))
        checks = {c["id"]: c for c in (await ok(api_client.get(f"/v1/workflows/{wf}/go-live")))["checks"]}
        check = checks["published"]["status"] == "warn" and "publish it again" in checks["published"]["why"]
        return [live[wf]["deployments"][0]["runs_live_code"], listed["runs_live_code"], history[0]["runs_live_code"],
                check]  # fmt: skip

    assert await told() == [False] * 4
    await unpin(app, plain)
    await unpin(app, wf)
    version_code._USES.clear()
    assert await told() == [True] * 4
    await save(api_client, "two")
    got = await ok(api_client.get(f"/v1/workflows/{wf}/versions/1.0.0/diff/draft"))
    assert got["code"]["unpinned"] == ["1.0.0"] and got["code"]["files"] == []  # both run the workspace as it is
    await publish(api_client, wf)
    assert await told() == [False] * 4


# -------------------------------------------------------------------------------------------- several servers ----
@pytest.mark.parametrize("behind", [False, True])
async def test_another_server_builds_the_versions_files_from_the_store(settings, tmp_path, behind):
    """Workspaces in object storage: a server that has none of the workspace, or an older copy, fetches the version's
    commit before its first run of it."""
    first = settings.model_copy(update={"workspace_storage": "object", "blob_store": "fs",
                                        "blob_fs_dir": str(tmp_path / "blobs")})  # fmt: skip
    second = first.model_copy(update={"workspaces_dir": str(tmp_path / "pod-b"),
                                      "version_code_dir": str(tmp_path / "pod-b-versions")})  # fmt: skip
    async with server(first) as (_, api):
        wf = await speaker(api, "early")
        if behind:
            shutil.copytree(first.workspaces_dir, second.workspaces_dir)
        await save(api, "one")
        prod = await publish(api, wf)
        await save(api, "two")
    async with server(second) as (app, api):
        assert await answer(api, prod) == "one"
        assert list((tmp_path / "pod-b-versions" / "prj_default").glob("[0-9a-f]*"))
        assert app.state.projects.versions.root == tmp_path / "pod-b-versions"


@pg
async def test_a_worker_runs_the_versions_code(settings, tmp_path):
    """An api server checks and saves the run; the worker that takes it has a cache of its own."""
    apart = {"version_code_dir": str(tmp_path / "worker-versions")}
    async with (server(settings, role="api") as (first, api),
                server(settings, role="worker", **apart) as (worker, _)):  # fmt: skip
        wf = await speaker(api, "one")
        prod = await publish(api, wf)
        await save(api, "two")
        going = asyncio.create_task(answer(api, prod))
        for _ in range(500):
            if await worker.state.dispatch.tick():
                break
            await asyncio.sleep(0.02)
        assert await asyncio.wait_for(going, 20) == "one"
        assert first.state.projects.versions._held == {} == worker.state.projects.versions._held


async def test_a_canary_runs_each_version_with_its_own_code(app, api_client):
    """The live version and the candidate answer in turn, in one process, while a third state is in the editor."""
    wf = await speaker(api_client, "one")
    prod = await publish(api_client, wf)
    await save(api_client, "two")
    new = await ok(api_client.post(f"/v1/workflows/{wf}/versions", json={}), 201)
    await save(api_client, "three")
    body = {"version": new["semver"], "mode": "canary", "steps": [50]}
    await ok(api_client.post(f"/v1/deployments/{prod['deployment']['id']}/rollout", json=body), 201)
    said = [await answer(api_client, prod) for _ in range(24)]  # each a conversation of its own, put on one by chance
    assert set(said) == {"one", "two"}
