"""Steps that act in an exported project of every framework: it sends through a connection from the environment, once,
also when a continuation is tried again; a run with scripted replies (its tests, DEMO_MODE) and what continues it only
says what it would send; an internal address is refused; a table is a CSV file, and GAPS.md says so.

Each project runs as its own process with the framework's own Python (or Node.js); a framework that is not installed
here is checked for its files only."""

from __future__ import annotations

import asyncio
import csv
import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import types
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from agentcanvas import designs
from agentcanvas.adapters import actionkit, create_adapter, deploykit
from agentcanvas.adapters.crewai import crewai_python
from agentcanvas.adapters.google_adk import adk_python
from agentcanvas.adapters.langchain.actions import ActionError
from agentcanvas.adapters.localactions import FlowActions
from agentcanvas.adapters.mastra import mastra_dir, node
from agentcanvas.ir.models import Workflow
from agentcanvas.registry.adapters import all_manifests

FRAMEWORKS = sorted(
    i for i, m in all_manifests().items() if i != "langchain" and m.support("action.email") != "unsupported"
)
SENDS = [
    {"id": "n_row", "type": "action.add_row", "name": "keep", "config": {
        "table": "Orders 2026", "values": {"who": "{{ state.who }}", "text": "{{ state.draft }}"}, "output": "row"}},
    {"id": "n_post", "type": "action.message", "name": "tell", "config": {
        "connection": "Support channel", "text": "{{ state.draft }}", "output": "posted"}},
    {"id": "n_mail", "type": "action.email", "name": "mail", "config": {
        "to": "{{ state.to }}", "subject": "Hello", "body": "{{ state.draft }}", "output": "mailed"}},
]  # fmt: skip


def _wf(framework: str, *nodes: dict[str, Any]) -> Workflow:
    steps = [
        {"id": "n_draft", "type": "core.set", "name": "draft",
         "config": {"values": {"draft": "Hello {{ state.who }}"}}},
        {"id": "n_review", "type": "core.approval", "name": "review", "config": {"show": "draft", "output": "ok"}},
        *nodes,
    ]  # fmt: skip
    ids = ["START", *(n["id"] for n in steps), "END"]
    channels = [{"name": n, "type": {"type": "string"}, "io": "in"} for n in ("who", "to")]
    channels += [{"name": "draft", "type": {"type": "string"}}, {"name": "ok", "type": {"type": "boolean"}}]
    channels += [{"name": n["config"]["output"], "type": {"type": "object"}} for n in nodes]
    return Workflow.model_validate({
        "id": "wf_acts", "name": "Acts", "framework": framework, "state": {"channels": channels}, "nodes": steps,
        "edges": [{"id": f"e{i}", "kind": "flow", "source": {"node": a}, "target": {"node": b}}
                  for i, (a, b) in enumerate(pairwise(ids))],
    })  # fmt: skip


def _unpack(wf: Workflow, tmp_path: Path, cases: list[dict[str, Any]] | None = None) -> Path:
    _, data = create_adapter(wf.framework).package(wf, test_cases=cases, version="1.0.0")
    zipfile.ZipFile(io.BytesIO(data)).extractall(tmp_path / "out")
    return next((tmp_path / "out").iterdir())


def _python(framework: str) -> str | None:
    if framework == "openai_agents":
        return sys.executable
    return {"crewai": crewai_python, "google_adk": adk_python}.get(framework, lambda: designs.part_python(framework))()


def _http_client(tmp_path: Path) -> Path:
    """httpx, which the project asks for (its pyproject.toml): a framework's environment here may lack it."""
    folder = tmp_path / "httpx"
    folder.mkdir()
    for name in ("httpx", "httpcore", "h11", "anyio", "certifi", "idna"):  # Python only: any version of it reads them
        (folder / name).symlink_to(Path(str(importlib.import_module(name).__file__)).parent)
    return folder


@pytest.fixture
def webhook():
    """A service on this machine that takes the messages: what it received."""
    got: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            got.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            self.send_response(200)
            self.send_header("content-length", "0")
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/hook", got
    server.shutdown()
    server.server_close()


class Project:
    """An unpacked export and its command-line runner."""

    def __init__(self, framework: str, folder: Path, tmp_path: Path, **env: str):
        self.framework, self.folder, self.runs = framework, folder, tmp_path / "runs"
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "RUNS_DIR": str(self.runs),
                    "PYTHON": sys.executable, "NODE_NO_WARNINGS": "1",
                    "AGENTCANVAS_TABLES_DIR": str(tmp_path / "tables"), **env}  # fmt: skip
        if framework == "mastra":
            home, exe = str(mastra_dir()), str(node())
            (folder / "node_modules").symlink_to(Path(home) / "node_modules")
            self.command, self.tests = [exe, "src/main.ts"], [exe, "--test", "tests/workflow.test.ts",
                                                              "tests/service.test.ts"]  # fmt: skip
        else:
            python = str(_python(framework))
            self.env["PYTHONPATH"] = str(_http_client(tmp_path))
            main = "import sys; sys.path.insert(0, 'src'); from acts.__main__ import main; main(sys.argv[1])"
            self.command = [python, "-c", main]
            self.tests = [python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"]

    def run(self, **request: Any) -> dict[str, Any]:
        out = subprocess.run([*self.command, json.dumps({"thread_id": "t1", **request})], cwd=self.folder, env=self.env,
                             capture_output=True, text=True, timeout=120, check=False)  # fmt: skip
        assert out.stdout, out.stderr
        return json.loads(out.stdout.splitlines()[-1])


def _installed(framework: str) -> bool:
    if framework == "mastra":
        return mastra_dir() is not None and node() is not None
    return _python(framework) is not None


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_the_project_carries_what_its_steps_need_and_says_what_differs(framework, tmp_path):
    folder = _unpack(_wf(framework, *SENDS), tmp_path)
    ours = folder / ("python" if framework == "mastra" else "src") / "agentcanvas"
    for rel in [*actionkit.FILES, "adapters/langchain/nodes.py", "expr.py", "working_time.py"]:
        compile((ours / rel).read_text(), rel, "exec")
    assert "langchain_core" not in (ours / "adapters/langchain/nodes.py").read_text()
    needs = (folder / ("python/requirements.txt" if framework == "mastra" else "pyproject.toml")).read_text()
    assert "httpx" in needs.split("[dependency-groups]")[0]
    env = (folder / ".env.example").read_text()
    assert "\nAGENTCANVAS_CONNECTION_SUPPORT_CHANNEL=\n" in env and "\nAGENTCANVAS_SMTP_HOST=\n" in env
    assert "\nAGENTCANVAS_TABLES_DIR=data/tables\n" in env
    assert "Support channel" in (folder / "docs/2-SETUP.md").read_text()
    gaps = (folder / "GAPS.md").read_text()
    assert "`data/tables/Orders_2026.csv`" in gaps and "audit log" in gaps
    kit = json.loads(next(folder.rglob("kit.json")).read_text())
    assert kit["sends"] == ["keep", "tell", "mail"] and kit["example_input"]["to"] == "person@example.com"
    assert "data:/app/data" in (folder / "deploy/local/docker-compose.yml").read_text()  # the rows outlive a restart


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_a_project_without_such_steps_stays_as_it_was(framework, tmp_path):
    folder = _unpack(_wf(framework), tmp_path)
    names = {p.name for p in folder.rglob("*")}
    assert not names & {"localactions.py", "actions.py", "addresses.py", "sidecar.py"}
    assert "AGENTCANVAS_" not in (folder / ".env.example").read_text()


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_an_exported_flow_sends_once_and_previews_in_a_test(framework, tmp_path, webhook):
    if not _installed(framework):
        pytest.skip(f"no {framework} here")
    url, got = webhook
    connection = {"kind": "webhook", "config": {"allow_private_network": True}, "secret": {"url": url}}
    case = {"name": "acts", "input": {"who": "Ada", "to": "ada@example.com"}, "mocks": {},
            "expect": {"status": "interrupted", "channels": {"draft": "Hello Ada"}}}  # fmt: skip
    project = Project(framework, _unpack(_wf(framework, *SENDS[:2]), tmp_path, [case]), tmp_path,
                      AGENTCANVAS_CONNECTION_SUPPORT_CHANNEL=json.dumps(connection))  # fmt: skip
    table = tmp_path / "tables" / "Orders_2026.csv"
    paused = project.runs / "t1.json"
    asked = {"input": {"who": "Ada", "to": "ada@example.com"}}

    # a test: nothing is sent, also when what continues it is told nothing of scripted replies
    assert project.run(**asked, mocks={})["outcome"] == "interrupt"
    last = project.run(resume={"approved": True})
    assert last.get("outcome") == "success" and last["output"]["posted"]["status"] == "preview", last
    assert last["output"]["row"]["status"] == "preview" and not got and not table.exists()

    # for real: a row and a message, once, also when the same answer is tried again
    assert project.run(**asked)["outcome"] == "interrupt"
    saved = paused.read_text()
    last = project.run(resume={"approved": True})
    assert last.get("outcome") == "success" and last["output"]["posted"]["status"] == "sent", last
    paused.write_text(saved)
    last = project.run(resume={"approved": True})
    assert last.get("outcome") == "success" and last["output"]["posted"]["status"] == "duplicate", last
    assert [m["text"] for m in got] == ["Hello Ada"]
    assert [(r["who"], r["text"]) for r in csv.DictReader(table.open())] == [("Ada", "Hello Ada")]

    # another run sends again, up to the cap
    project.env["AGENTCANVAS_MAX_ACTIONS_PER_RUN"] = "1"
    project.run(**asked)
    last = project.run(resume={"approved": True})
    assert "most a run may make" in json.dumps(last) and len(got) == 1, last

    del project.env["AGENTCANVAS_MAX_ACTIONS_PER_RUN"]

    # the project's own tests (the saved case; the service in DEMO_MODE) send nothing either
    done = subprocess.run(project.tests, cwd=project.folder, env=project.env, capture_output=True, text=True,
                          timeout=240, check=False)  # fmt: skip
    if "No module named pytest" not in done.stderr:
        assert done.returncode == 0, done.stdout + done.stderr
    assert len(got) == 1


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_an_exported_flow_reaches_no_internal_address(framework, tmp_path, webhook):
    if not _installed(framework):
        pytest.skip(f"no {framework} here")
    url, got = webhook
    step = {"id": "n_call", "type": "action.http", "name": "call",
            "config": {"method": "POST", "url": url, "body": {"a": "1"}, "output": "answer"}}  # fmt: skip
    project = Project(framework, _unpack(_wf(framework, step), tmp_path), tmp_path)
    project.run(input={"who": "Ada", "to": ""})
    last = project.run(resume={"approved": True})
    assert last["type"] == "RUN_ERROR" and not got, last
    assert "private" in last["message"] or "internal" in last["message"] or "public" in last["message"], last


def test_the_langgraph_project_replays_saved_cases_without_sending(tmp_path, webhook):
    """Its tests used to run the saved cases for real: a case that reaches a Send step would have sent."""
    url, got = webhook
    connection = {"kind": "webhook", "config": {"allow_private_network": True}, "secret": {"url": url}}
    wf = _wf("langchain", SENDS[1])
    wf.nodes = [n for n in wf.nodes if n.id != "n_review"]
    wf.edges = [e for e in wf.edges if e.source.node != "n_review"]
    next(e for e in wf.edges if e.target.node == "n_review").target.node = "n_post"
    case = {"name": "acts", "input": {"who": "Ada", "to": ""}, "mocks": {}, "expect": {"status": "success"}}
    folder = _unpack(wf, tmp_path, [case])
    assert "Support channel" not in (folder / ".env.example").read_text().split("\n", 1)[0]
    env = {**os.environ, "AGENTCANVAS_CONNECTION_SUPPORT_CHANNEL": json.dumps(connection), "PYTHONPATH": "src"}
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:xdist",
                           "tests/test_smoke.py", "-k", "saved_case"], cwd=folder, env=env, capture_output=True,
                          text=True, timeout=240, check=False)  # fmt: skip
    assert done.returncode == 0 and "1 passed" in done.stdout, done.stdout + done.stderr
    assert not got


def test_the_doctor_needs_no_connection_for_a_demo(tmp_path):
    folder = _unpack(_wf("openai_agents", *SENDS), tmp_path)
    doctor = [sys.executable, "src/acts/checks.py", "--no-tools"]
    env = {"PATH": "/usr/bin:/bin", "API_KEYS": "k"}
    out = subprocess.run(doctor, cwd=folder, env=env, capture_output=True, text=True, check=False).stdout
    assert "✗ AGENTCANVAS_CONNECTION_SUPPORT_CHANNEL" in out and "! AGENTCANVAS_TABLES_DIR" in out
    out = subprocess.run(doctor, cwd=folder, env={**env, "DEMO_MODE": "true"}, capture_output=True, text=True,
                         check=False).stdout  # fmt: skip
    assert "✗ AGENTCANVAS_" not in out


def test_every_target_hands_the_service_its_connections():
    wf = _wf("openai_agents", *SENDS)
    for target in deploykit.TARGETS.values():
        kit, _ = deploykit.flow_kit(wf, "openai_agents", "acts", "1", [], target.id)
        if target.id not in ("local", "server"):  # Docker Compose hands over the whole .env
            assert any("AGENTCANVAS_CONNECTION_SUPPORT_CHANNEL" in str(v) for k, v in kit.items() if "deploy/" in k)


def test_http_code_is_the_node_library_s_own():
    """The vendored functions are cut from the real module: they stand alone (every name they use is there)."""
    module = types.ModuleType("vendored_nodes")
    sys.modules[module.__name__] = module  # a dataclass looks its module up
    space = vars(module)
    source = actionkit.http_module()
    exec(compile(source, "nodes.py", "exec"), space)
    for name in actionkit.HTTP_NAMES:
        assert name in space
    linted = subprocess.run([shutil.which("ruff") or "ruff", "check", "--isolated", "--select", "F821", "-"],
                            input=source, capture_output=True, text=True, check=False)  # fmt: skip
    assert linted.returncode == 0, linted.stdout


# --------------------------------------------------------------------------------- where claims are kept ----
POSTGRES = os.getenv("TEST_DATABASE_URL") or ""


async def test_claims_outlive_the_process_as_files(tmp_path, monkeypatch):
    env = {"RUNS_DIR": str(tmp_path)}
    assert await FlowActions(env).claim("k" * 64, "r") is True
    other = FlowActions(env)  # after a restart, or another copy with the same folder
    assert await other.claim("k" * 64, "r") is False
    await other.release("k" * 64)  # it certainly did not leave: a retry may send
    assert await FlowActions(env).claim("k" * 64, "r") is True
    old = tmp_path / "actions" / "old"
    old.touch()
    os.utime(old, (1, 1))
    await FlowActions(env).claim("n" * 64, "r")
    assert not old.exists() and (tmp_path / "actions" / ("k" * 64)).exists()


async def test_an_unreachable_database_sends_nothing():
    env = {"DATABASE_URL": "postgresql://nobody@127.0.0.1:1/none"}
    gateway = FlowActions(env)
    for _ in range(2):  # the second try is no "already sent"
        with pytest.raises(ActionError, match="nothing was sent"):
            await gateway.claim("k", "r")


@pytest.mark.skipif(not POSTGRES.startswith("postgres"), reason="needs Postgres (TEST_DATABASE_URL)")
async def test_copies_of_the_service_share_their_claims_in_postgres():
    env = {"DATABASE_URL": POSTGRES.replace("+asyncpg", "").replace("+psycopg", "")}
    key = uuid.uuid4().hex
    first = await asyncio.gather(*(FlowActions(env).claim(key, "r") for _ in range(4)))
    assert sorted(first) == [False, False, False, True]
    await FlowActions(env).release(key)
    assert await FlowActions(env).claim(key, "r") is True
