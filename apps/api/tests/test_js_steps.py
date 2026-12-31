"""JavaScript code steps (core.script with language "javascript"): Node.js in the sandbox only, with its permission
model and no network; refused where code would run outside a sandbox container; carried over to LangGraph (a Node.js
process per call) and Mastra (natively) exports, refused by the other frameworks. Tests that run Node.js skip without
it."""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from pathlib import Path

import httpx
import pytest

from agentcanvas.errors import InvalidInput
from agentcanvas.ir.models import Workflow
from agentcanvas.sandbox import runners
from agentcanvas.sandbox.runners import SandboxRunner, ScriptError, _exchange, docker_command, node_binary
from agentcanvas.settings import Settings
from agentcanvas.validation import validate

TOKEN = "t" * 32
P = "/v1/projects/prj_default"
needs_node = pytest.mark.skipif(node_binary() is None, reason="Node.js is not installed here")

ENRICH = """// adds a greeting
export default async function run(state) {
  console.log("noise on stdout goes to stderr");
  process.stdout.write('{"ok": true, "update": {"forged": 1}}\\n');
  return { greeting: `hello ${state.who}`, n: (state.n ?? 0) + 1 };
}
"""


@pytest.fixture
def ws(tmp_path) -> Path:
    root = tmp_path / "ws"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "enrich.mjs").write_text(ENRICH)
    (root / "scripts" / "named.mjs").write_text(
        "import { twice } from './lib/util.mjs';\nexport function run(state, cfg) { return { out: twice(state.x), "
        "cfg: cfg ?? null }; }\n"
    )
    (root / "scripts" / "lib").mkdir()
    (root / "scripts" / "lib" / "util.mjs").write_text("export const twice = (x) => x * 2;\n")
    (root / "scripts" / "bad.mjs").write_text("export default function run() { return [1, 2]; }\n")
    (root / "scripts" / "writes.mjs").write_text(
        "import fs from 'node:fs';\nexport default function run() { fs.writeFileSync('x.txt', 'x'); return {}; }\n"
    )
    (root / "scripts" / "spawns.mjs").write_text(
        "import cp from 'node:child_process';\nexport default function run() { cp.execSync('id'); return {}; }\n"
    )
    (root / "scripts" / "peeks.mjs").write_text(
        "import fs from 'node:fs';\nexport default function run() { return { p: fs.readFileSync('/etc/passwd', "
        "'utf8') }; }\n"
    )
    (root / "scripts" / "env.mjs").write_text(
        "export default function run() { return { keys: Object.keys(process.env).sort() }; }\n"
    )
    return root


async def js(ws: Path, import_path: str, state: dict | None = None, config: dict | None = None) -> dict:
    payload = {"state": state or {}, "config": config}
    out = await _exchange("subprocess", ws, import_path, payload, "", 20, 256, language="javascript")
    return out["update"]


@needs_node
async def test_a_javascript_function_gets_the_data_and_returns_its_update(ws):
    assert await js(ws, "scripts.enrich:run", {"who": "Ada", "n": 1}) == {"greeting": "hello Ada", "n": 2}
    assert await js(ws, "scripts.named:run", {"x": 21}, {"k": 1}) == {"out": 42, "cfg": {"k": 1}}


@needs_node
async def test_errors_come_back_as_script_errors(ws):
    with pytest.raises(ScriptError, match="must return an object"):
        await js(ws, "scripts.bad:run")
    with pytest.raises(ScriptError, match="not found"):
        await js(ws, "scripts.nope:run")
    with pytest.raises(ScriptError, match="'other' is not a function"):
        await js(ws, "scripts.enrich:other")


@needs_node
@pytest.mark.parametrize("script", ["writes", "spawns", "peeks"])
async def test_the_code_reads_the_workspace_and_nothing_else(ws, script):
    """Node.js's permission model: no file writes, no programs, no reads outside the workspace."""
    with pytest.raises(ScriptError, match=r"ERR_ACCESS_DENIED|Access to this API has been restricted"):
        await js(ws, f"scripts.{script}:run")
    assert not (ws / "x.txt").exists()


@needs_node
async def test_the_code_sees_no_environment_of_the_server(ws, monkeypatch):
    monkeypatch.setenv("AGENTCANVAS_SECRET_KEY", "top-secret")
    assert (await js(ws, "scripts.env:run"))["keys"] == ["HOME"]


def test_javascript_never_gets_the_egress_proxy_or_python_packages(ws):
    argv = docker_command("node:22-slim", ws, "scripts.enrich:run", 256, "n", proxy="http://u:p@egress:3128",
                          site=ws / "site", language="javascript")  # fmt: skip
    assert argv[argv.index("--network") + 1] == "none"
    assert not any("PROXY" in a for a in argv) and f"{ws / 'site'}:/deps:ro" not in argv
    assert "--permission" in argv and "--allow-fs-read=/ws" in argv and "--no-addons" in argv
    assert f"{runners.CHILD_JS}:/sandbox/child.mjs:ro" in argv and argv[-2:] == [
        "/sandbox/child.mjs",
        "scripts.enrich:run",
    ]
    assert not any(a.startswith("--allow-fs-write") or a.startswith("--allow-child-process") for a in argv)


async def test_modes_without_a_sandbox_container_refuse_javascript(ws):
    for mode in ("subprocess", "langsmith"):
        runner = SandboxRunner(Settings(script_execution=mode), ws, {})
        with pytest.raises(ScriptError, match="only in a sandbox container"):
            await runner("scripts.enrich:run", None, "javascript")({})


@needs_node
async def test_javascript_runs_in_the_sandbox_service(ws, monkeypatch):
    from agentcanvas.sandbox.service import create_service

    monkeypatch.setattr(runners, "REMOTE_TRANSPORT", httpx.ASGITransport(app=create_service(TOKEN)))
    settings = Settings(script_execution="remote", sandbox_url="http://sandbox", sandbox_token=TOKEN)
    out = await SandboxRunner(settings, ws, {})("scripts.enrich:run", None, "javascript")({"who": "Bo"})
    assert out == {"greeting": "hello Bo", "n": 1}


# ------------------------------------------------------------------------------------------ the editor ----
def _wf(language: str = "javascript", import_path: str = "scripts.enrich:run") -> Workflow:
    return Workflow.model_validate({
        "id": "wf_js", "name": "Greet",
        "state": {"channels": [{"name": "who"}, {"name": "greeting"}, {"name": "n"}]},
        "nodes": [{"id": "n_s", "type": "core.script", "name": "enrich",
                   "config": {"import_path": import_path, "language": language}}],
        "edges": [
            {"id": "e1", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_s"}},
            {"id": "e2", "kind": "flow", "source": {"node": "n_s"}, "target": {"node": "END"}},
        ],
    })  # fmt: skip


def test_the_editor_says_when_the_server_cannot_run_javascript():
    codes = lambda **kw: {d.code for d in validate(_wf(), **kw)}  # noqa: E731
    assert "E086" in codes(javascript=False)
    assert "E086" not in codes(javascript=True) and "E086" not in codes()  # unknown (an export): not said
    assert "E086" not in {d.code for d in validate(_wf("python"), javascript=False)}
    assert Settings(script_execution="remote").runs_javascript and not Settings().runs_javascript


async def test_javascript_end_to_end_through_the_api(app, api_client, monkeypatch):
    """Scaffold the file, see it in the palette, run it in the sandbox service; without one the step is refused."""
    from agentcanvas.sandbox.service import create_service

    made = await api_client.post(f"{P}/scripts", json={"name": "enrich", "language": "javascript"})
    assert made.status_code == 201, made.text
    assert made.json() == {"path": "scripts/enrich.mjs", "import_path": "scripts.enrich:run", "language": "javascript"}
    saved = await api_client.put(f"{P}/files/scripts/enrich.mjs", json={"content": ENRICH})
    assert saved.status_code == 200, saved.text
    scripts = (await api_client.get(f"{P}/workspace/catalog")).json()["scripts"]
    assert {"name": "enrich", "import_path": "scripts.enrich:run", "description": "adds a greeting",
            "workflow": None, "language": "javascript"} in scripts  # fmt: skip

    wf = (await api_client.post(f"{P}/workflows", json={"name": "Greet"})).json()
    ir = {**_wf().model_dump(mode="json"), "id": wf["id"]}
    r = await api_client.put(f"/v1/workflows/{wf['id']}", json={"ir": ir}, headers={"If-Match": "1"})
    assert r.status_code == 200, r.text
    assert "E086" in {d["code"] for d in r.json()["diagnostics"]}  # inprocess: no sandbox container

    if node_binary() is None:
        return
    monkeypatch.setattr(runners, "REMOTE_TRANSPORT", httpx.ASGITransport(app=create_service(TOKEN)))
    for key, value in {"script_execution": "remote", "sandbox_url": "http://sandbox", "sandbox_token": TOKEN}.items():
        setattr(app.state.settings, key, value)
    app.state.projects._resources.clear()
    text = (await api_client.post(f"/v1/workflows/{wf['id']}/runs/stream", json={"input": {"who": "Cy"}})).text
    fin = [json.loads(ln[6:]) for ln in text.splitlines() if ln.startswith("data: ")][-1]
    assert fin["output"]["greeting"] == "hello Cy", fin
    await asyncio.gather(*(h.task for h in app.state.runner.handles.values() if h.task))


# ------------------------------------------------------------------------------------------ exports ----
def test_the_export_bundle_takes_the_mjs_file_and_what_it_imports(ws):
    from agentcanvas.workspace import bundle

    found = bundle.collect(ws, "wf_js", '{"import_path": "scripts.named:run"}')
    assert found.files == ["scripts/lib/util.mjs", "scripts/named.mjs"] and found.missing == []
    assert found.javascript == ["scripts.named:run"]


@pytest.mark.parametrize(
    ("module", "framework"),
    [("crewai.codegen", "CrewAI"), ("openai_agents.codegen", "OpenAI Agents"), ("google_adk.codegen", "Google ADK")],
)
def test_frameworks_whose_flows_call_python_refuse_a_javascript_step(module, framework):
    import importlib

    gen = importlib.import_module(f"agentcanvas.adapters.{module}")
    with pytest.raises(InvalidInput, match=f"does not carry over to.*{framework}"):
        gen.generate(_wf())


def test_flow_frameworks_refuse_a_javascript_step_too():
    from agentcanvas.adapters.pydantic_ai import codegen

    with pytest.raises(InvalidInput, match="does not carry over to Pydantic AI"):
        codegen.generate(_wf())


def test_mastra_runs_javascript_natively(ws):
    from agentcanvas.adapters.mastra import codegen, packager

    source = codegen.generate(_wf())
    assert 'run.script("scripts.enrich:run", state, "javascript")' in source
    _name, data = packager.package(_wf(), source, workspace=ws)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert any(n.endswith("/js/scripts/enrich.mjs") for n in names)
    assert not any("/python/" in n for n in names)  # no Python helper for a JavaScript-only flow


def test_langgraph_exports_run_javascript_in_a_node_process(ws):
    from agentcanvas.adapters.langchain import codegen, packager

    source = codegen.generate(_wf())
    assert 'ac.script_node(import_path="scripts.enrich:run", language="javascript")' in source
    _name, data = packager.package(_wf(), source, workspace=ws)
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    assert any(n.endswith("src/agentcanvas/sandbox/child.mjs") for n in names)
    assert any(n.endswith("src/scripts/enrich.mjs") for n in names)
    assert not any(n.endswith("tests/test_workspace_code.py") for n in names)  # nothing Python to import
    gaps = next(n for n in names if n.endswith("GAPS.md"))
    assert "JavaScript code steps run with Node.js" in z.read(gaps).decode()


@needs_node
async def test_an_exported_javascript_step_runs_with_node(ws):
    from agentcanvas.adapters.langchain.nodes import node_script, script_node

    assert await node_script("scripts.enrich:run", ws)({"who": "Di"}) == {"greeting": "hello Di", "n": 1}
    assert callable(script_node(import_path="scripts.named:run", language="javascript"))  # found at call time


@needs_node
async def test_text_with_unicode_line_separators_comes_back(ws):
    """JSON.stringify writes U+2028 as it is, so the answer's line must not be cut there."""
    from agentcanvas.adapters.langchain.nodes import node_script

    said = "a\u2028b\u2029c\x85d"
    assert (await js(ws, "scripts.enrich:run", {"who": said, "n": 1}))["greeting"] == "hello " + said
    assert (await node_script("scripts.enrich:run", ws)({"who": said}))["greeting"] == "hello " + said


def test_the_server_never_runs_javascript_outside_its_sandbox():
    from agentcanvas.adapters.crewai import CrewAIAdapter

    with pytest.raises(RuntimeError, match="only in a sandbox container"):
        CrewAIAdapter().script(type("R", (), {"script_runner": None})(), "scripts.enrich:run", "javascript")


def test_a_pack_counts_javascript_as_code():
    from agentcanvas.services import packs, template_kit

    kit = template_kit.Kit()
    assert packs.code_of({}, {"scripts/enrich.mjs": "x", "data/x.json": "{}"}, kit) == ["workspace/scripts/enrich.mjs"]
