"""DEV-11: every export framework gets the deploy kit (the service, deploy files for the chosen target, guides,
doctor and smoke). Offline: the kits are rendered and checked as files (shell syntax, YAML, JSON, Python, the
Dockerfile's shape, `helm template` when helm is here), and the services run on this machine with scripted models,
answering the generated smoke script. Nothing is deployed and no cloud is reached."""

from __future__ import annotations

import http.server
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, ClassVar

import pytest
import yaml
from test_flow_frameworks import ASK, _export_wf

from agentcanvas.adapters import create_adapter, deploykit
from agentcanvas.adapters import mastra as mastra_adapter
from agentcanvas.ir.models import Workflow

FRAMEWORKS = ["openai_agents", "crewai", "google_adk", "pydantic_ai", "agno", "microsoft_agent_framework", "strands",
              "llamaindex", "mastra"]  # fmt: skip
TARGETS = list(deploykit.TARGETS)
TOOL = 'def lookup_order(order_id: str) -> str:\n    """Look up an order."""\n    return f"order {order_id}: shipped"\n'
HELM = shutil.which("helm")


def _wf(framework: str) -> Workflow:
    """A model, an agent with a tool, a drafting step and an approval: the flow every framework exports here."""
    wf = _export_wf(framework)
    if framework == "crewai":  # CrewAI flows cannot ask before a tool call; the approval step still pauses
        agent = next(n for n in wf.nodes if n.id == "n_agent")
        agent.config.pop("approve_tools", None)
    return wf


def _export(framework: str, target: str, tmp: Path, *, workspace: Path | None = None, **kw: Any) -> Path:
    wf = kw.pop("wf", None) or _wf(framework)
    _, data = create_adapter(framework).package(wf, workspace=workspace, target=target, version="1.2.0", **kw)
    out = tmp / f"{framework}-{target}"
    zipfile.ZipFile(io.BytesIO(data)).extractall(out)
    (root,) = list(out.iterdir())
    for script in root.glob("deploy/*/deploy.sh"):  # extractall drops the mode bits the zip carries
        info = zipfile.ZipFile(io.BytesIO(data)).getinfo(f"{root.name}/{script.relative_to(root).as_posix()}")
        assert (info.external_attr >> 16) & 0o111, script  # deploy scripts run as ./deploy.sh
    return root


def _workspace(tmp: Path) -> Path:
    ws = tmp / "ws"
    (ws / "tools").mkdir(parents=True, exist_ok=True)
    (ws / "tools" / "orders.py").write_text(TOOL)
    return ws


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_healthy(url: str, proc: subprocess.Popen[str], timeout: float = 60) -> None:
    import urllib.request

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise AssertionError(f"the service stopped: {proc.stdout.read() if proc.stdout else ''}")
        try:
            with urllib.request.urlopen(f"{url}/healthz", timeout=2) as r:
                if json.loads(r.read())["ok"]:
                    return
        except OSError:
            time.sleep(0.2)
    raise AssertionError("the service did not answer /healthz")


def _dockerfile_ok(text: str, node: bool) -> None:
    """The shape the guides promise: pinned base images, a non-root user, port 8000, a health check."""
    froms = [ln.split()[1] for ln in text.splitlines() if ln.startswith("FROM ")]
    assert froms and all("@sha256:" in f for f in froms), froms
    assert "USER 10001" in text and "EXPOSE 8000" in text and "HEALTHCHECK" in text
    cmd = next(ln for ln in text.splitlines() if ln.startswith("CMD "))
    # port 8000 inside the image whatever PORT says: .env's PORT is the port on the host (Compose maps it to 8000)
    assert '"--port", "8000"' in cmd and (not node or json.loads(cmd[4:])[:2] == ["node", "src/server.ts"])
    if not node:
        assert "uvicorn" in cmd and ".app:app" in cmd
    for ln in text.splitlines():  # every COPY source is in the export (or optional, like uv.lock*)
        if ln.startswith("COPY ") and "--from" not in ln:
            assert len(ln.split()) >= 3, ln


# ------------------------------------------------------------------ every framework, every target ----
@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_every_framework_gets_the_kit_for_every_target(framework, tmp_path):
    node = framework == "mastra"
    kit = "kit" if node else "src/support"
    root = tmp_path
    for target in TARGETS:
        root = _export(framework, target, tmp_path)
        names = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        common = {"Makefile", "Dockerfile", ".dockerignore", ".env.example", "workflow.ir.json", f"{kit}/kit.json",
                  f"{kit}/checks.py", f"{kit}/smoke.py", f"deploy/{target}/deploy.sh", "docs/1-PREREQUISITES.md",
                  "docs/2-SETUP.md", "docs/3-DEPLOY.md", "docs/4-VERIFY-AND-OPERATE.md"}  # fmt: skip
        common |= {"src/server.ts", "tests/service.test.ts"} if node else {"src/support/app.py",
                                                                            "tests/test_service.py"}  # fmt: skip
        assert common <= names, (target, common - names)
        assert not {n for n in names if n.startswith("deploy/") and not n.startswith(f"deploy/{target}/")}
        for script in root.glob("deploy/*/deploy.sh"):
            done = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True, check=False)
            assert done.returncode == 0, done.stderr
        for path in root.glob("deploy/*/docker-compose.yml"):
            services = yaml.safe_load(path.read_text())["services"]
            assert ("db" in services) is (not node), target  # a Mastra service keeps paused runs as files
        for path in root.glob("deploy/kubernetes/chart/*.yaml"):
            yaml.safe_load(path.read_text())
        if target == "aws":
            task = (root / "deploy/aws/task-definition.json").read_text()
            health = json.loads(task)["containerDefinitions"][0]["healthCheck"]["command"]
            assert health[1] == ("node" if node else "python"), health
        _dockerfile_ok((root / "Dockerfile").read_text(), node)
        for py in [*root.glob(f"{kit}/*.py"), *root.glob("src/*/app.py"), *root.glob("tests/*.py")]:
            compile(py.read_text(), str(py), "exec")
        k = json.loads((root / kit / "kit.json").read_text())
        assert (k["target"], k["stack"], k["needs_database"]) == (target, "node" if node else "python", True)
        assert k["models"] == [{"resource": "model", "model": "gpt-5.5", "base_url": "https://api.openai.com/v1",
                                "key_env": "OPENAI_API_KEY"}]  # fmt: skip
        assert set(k["demo_mocks"]) == {"model"} and isinstance(k["demo_mocks"]["model"][0], str)
        env = (root / ".env.example").read_text()
        assert "\nAPI_KEYS=\n" in env and "\nOPENAI_API_KEY=\n" in env and "RUNS_DIR=data/runs" in env
        assert ("DATABASE_URL=" in env) is (not node) and "LANGSMITH" not in env
        pre = (root / "docs/1-PREREQUISITES.md").read_text()
        assert "OPENAI_API_KEY" in pre and "api.openai.com" in pre
        make = (root / "Makefile").read_text()
        assert f"python3 {kit.replace('src/support', 'src/$(PKG)')}/checks.py" in make
        assert ("npm test" in make) is node and ("uv run pytest -q" in make) is (not node)
        readme = (root / "README.md").read_text()
        assert "## Run it as a service" in readme and "docs/3-DEPLOY.md" in readme
    if node:
        manifest = json.loads((root / "package.json").read_text())
        assert manifest["scripts"]["test"] == "node --test tests/workflow.test.ts tests/service.test.ts"
        assert manifest["scripts"]["serve"] == "node src/server.ts"
    else:
        pyproject = (root / "pyproject.toml").read_text()
        assert all(json.dumps(d) in pyproject for d in deploykit.FLOW_SERVICE) and '"httpx>=0.27"' in pyproject


@pytest.mark.skipif(HELM is None, reason="helm is not installed")
@pytest.mark.parametrize("framework", ["crewai", "mastra"])
def test_the_helm_chart_renders(framework, tmp_path):
    root = _export(framework, "kubernetes", tmp_path)
    done = subprocess.run(
        [str(HELM), "template", "x", str(root / "deploy/kubernetes/chart"), "--set", "image.repository=example/app",
         "--set", "ingress.enabled=true", "--set", "ingress.host=a.example.com"],
        capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    kinds = {d["kind"]: d for d in yaml.safe_load_all(done.stdout) if d}
    assert {"Deployment", "Service", "Ingress"} <= set(kinds)
    # a Mastra service keeps paused runs on its own disk: one copy, no autoscaling
    assert ("HorizontalPodAutoscaler" in kinds) is (framework != "mastra")
    if framework == "mastra":
        assert kinds["Deployment"]["spec"]["replicas"] == 1


def test_paused_runs_on_disk_run_one_copy_everywhere(tmp_path):
    """A Mastra flow that pauses keeps its paused runs as files: every target runs one copy of the service."""
    for target, files in {
        "cloudrun": ("deploy/cloudrun/deploy.sh", "--max-instances 1 "),
        "aws": ("deploy/aws/deploy.sh", "--desired-count 1 "),
        "azure": ("deploy/azure/deploy.sh", "--max-replicas 1 "),
        "kubernetes": ("deploy/kubernetes/chart/values.yaml", "replicas: 1"),
    }.items():
        assert files[1] in (_export("mastra", target, tmp_path) / files[0]).read_text(), target
        assert files[1] not in (_export("crewai", target, tmp_path) / files[0]).read_text(), target
    chart = _export("mastra", "kubernetes", tmp_path) / "deploy/kubernetes/chart"
    values = yaml.safe_load((chart / "values.yaml").read_text())
    assert values["autoscaling"]["enabled"] is False
    compose = yaml.safe_load((_export("mastra", "local", tmp_path) / "deploy/local/docker-compose.yml").read_text())
    assert compose["services"]["app"]["volumes"] == ["data:/app/data"] and "data" in compose["volumes"]
    # no DATABASE_URL to store anywhere: the cloud scripts hand over only what the service reads
    stored = (_export("mastra", "cloudrun", tmp_path) / "deploy/cloudrun/deploy.sh").read_text()
    assert "for var in API_KEYS OPENAI_API_KEY; do" in stored and "DATABASE_URL=" not in stored
    assert (
        "for var in API_KEYS OPENAI_API_KEY DATABASE_URL; do"
        in (_export("crewai", "cloudrun", tmp_path) / "deploy/cloudrun/deploy.sh").read_text()
    )


def test_demo_replies_fit_a_typed_answer():
    """DEMO_MODE scripts one reply per model block; a block serving a step with a typed answer replies with a value
    the step's schema accepts, never a tool call."""
    data = _export_wf("pydantic_ai").model_dump(mode="json")
    props = {"category": {"enum": ["billing", "other"]}, "urgent": {"type": "boolean"}, "n": {"type": "integer"},
             "tags": {"type": "array"}}  # fmt: skip
    schema = {"type": "object", "properties": props, "required": ["category", "urgent"]}
    data["resources"].append({"id": "r_typed", "type": "model.chat", "name": "typed",
                              "config": {"model": "openai:gpt-5.5"}})  # fmt: skip
    data["nodes"].append({"id": "n_cls", "type": "core.llm", "name": "classify",
                          "config": {"prompt": "Classify", "output": "draft", "response_schema": schema}})  # fmt: skip
    data["edges"].append({"id": "w_typed", "kind": "wiring", "source": {"node": "r_typed"},
                          "target": {"node": "n_cls", "port": "model"}})  # fmt: skip
    wf = Workflow.model_validate(data)
    stack = deploykit.stack_for(wf)
    assert stack is not None
    mocks = deploykit.demo_mocks(wf, stack)
    assert mocks["model"] == [deploykit.DEMO_REPLY]
    assert json.loads(mocks["typed"][0]) == {"category": "billing", "urgent": True, "n": 1, "tags": []}


def test_frameworks_without_a_kit_and_the_stack_of_each():
    wf = _wf("crewai")
    assert deploykit.stack_for(wf, "echo") is None  # the Echo demo engine runs only inside AgentCanvas
    assert deploykit.stack_for(wf, "langchain") is deploykit.LANGGRAPH
    stack = deploykit.stack_for(wf, "google_adk")
    assert stack is not None and (stack.kind, stack.flow_module, stack.flow_object) == ("python", "workflow", "CANVAS")
    mastra = deploykit.stack_for(wf, "mastra")
    assert mastra is not None and mastra.kind == "node"
    with pytest.raises(Exception, match="no deploy target"):
        deploykit.flow_kit(wf, "crewai", "support", "1.0.0", [], "mainframe")


# ------------------------------------------------------------------ the services, with scripted models ----
def _env(tmp: Path, **more: str) -> dict[str, str]:
    keep = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "LANG")}
    return {**keep, "HOME": str(tmp), "NODE_NO_WARNINGS": "1", **more}


def test_a_python_flow_service_runs_and_make_smoke_passes(tmp_path):
    """The OpenAI Agents SDK flow's service (its SDK is installed here): its own tests pass, then it runs as a process
    in DEMO_MODE, `make smoke` (smoke.py) passes against it, and a paused run outlives a restart (RUNS_DIR)."""
    root = _export("openai_agents", "local", tmp_path, workspace=_workspace(tmp_path))
    env = _env(tmp_path, PYTHONPATH=str(root / "src"))
    tests = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_service.py"],
                           cwd=root, env=env, capture_output=True, text=True, timeout=180, check=False)  # fmt: skip
    assert tests.returncode == 0 and "3 passed" in tests.stdout, tests.stdout[-3000:] + tests.stderr[-2000:]

    port, runs = _free_port(), tmp_path / "runs"
    service_env = {**env, "API_KEYS": "k-smoke", "DEMO_MODE": "true", "RUNS_DIR": str(runs)}

    def serve() -> subprocess.Popen[str]:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "support.app:app", "--app-dir", "src", "--port", str(port)],
            cwd=root, env=service_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )  # fmt: skip
        _wait_healthy(f"http://127.0.0.1:{port}", proc)
        return proc

    proc = serve()
    try:
        smoke = subprocess.run([sys.executable, "src/support/smoke.py", f"http://127.0.0.1:{port}"], cwd=root,
                               env={**env, "API_KEYS": "k-smoke"}, capture_output=True, text=True, timeout=120,
                               check=False)  # fmt: skip
        assert smoke.returncode == 0, smoke.stdout + smoke.stderr
        assert "✓ a run finished (success)" in smoke.stdout and "it asks (approval)" in smoke.stdout, smoke.stdout
        bad = subprocess.run([sys.executable, "src/support/smoke.py", f"http://127.0.0.1:{port}"], cwd=root,
                             env={**env, "SMOKE_API_KEY": "wrong"}, capture_output=True, text=True, timeout=60,
                             check=False)  # fmt: skip
        assert bad.returncode == 1 and "refused" in bad.stdout, bad.stdout
        paused = _call(port, "k-smoke", "/v1/deployments/support/runs/wait", {"input": {"messages": [ASK]}})
        assert paused["status"] == "interrupted" and paused["interrupts"][0]["kind"] == "approval", paused
    finally:
        proc.terminate()
        proc.wait(timeout=30)
    assert (runs / "paused" / f"{paused['thread_id']}.json").is_file()
    proc = serve()  # another process (a restart, or another copy sharing RUNS_DIR) continues the paused run
    try:
        first = paused["interrupts"][0]
        done = _call(port, "k-smoke", f"/v1/deployments/support/threads/{paused['thread_id']}/resume",
                     {"value": {"approved": True}, "interrupt_id": first["id"]})  # fmt: skip
        assert done["status"] == "success" and done["output"]["ok"] is True, done
        again = _call(port, "k-smoke", f"/v1/deployments/support/threads/{paused['thread_id']}/resume",
                      {"value": {"approved": True}}, expect=409)  # fmt: skip
        assert "no pending question" in again["detail"]
    finally:
        proc.terminate()
        proc.wait(timeout=30)
    assert not (runs / "paused" / f"{paused['thread_id']}.json").exists()


def _call(port: int, key: str, path: str, body: dict[str, Any], expect: int = 200) -> dict[str, Any]:
    import urllib.error
    import urllib.request

    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(), method="POST",
                                 headers=headers)  # fmt: skip
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, out = r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        status, out = e.code, json.loads(e.read())
    assert status == expect, (status, out)
    return out


def test_a_python_flow_service_stops_on_missing_settings_with_a_plain_message(tmp_path):
    root = _export("openai_agents", "local", tmp_path)
    proc = subprocess.run(
        [sys.executable, "-c", "import sys; sys.path.insert(0, 'src'); from fastapi.testclient import TestClient; "
         "from support.app import app; TestClient(app).__enter__()"],
        cwd=root, env=_env(tmp_path), capture_output=True, text=True, timeout=120, check=False,
    )  # fmt: skip
    assert proc.returncode == 3, proc.stderr
    assert "The service cannot start yet" in proc.stderr and "OPENAI_API_KEY: missing" in proc.stderr
    assert "API_KEYS: missing" in proc.stderr


@pytest.mark.skipif(not (os.environ.get("TEST_DATABASE_URL") or "").startswith("postgresql"),
                    reason="needs Postgres (TEST_DATABASE_URL)")  # fmt: skip
def test_a_python_flow_service_keeps_paused_runs_in_postgres(tmp_path):
    """With DATABASE_URL every copy of the service sees a paused run: the service's own tests, against Postgres."""
    root = _export("openai_agents", "kubernetes", tmp_path, workspace=_workspace(tmp_path))
    url = os.environ["TEST_DATABASE_URL"]
    script = (
        "import asyncio, sys; sys.path.insert(0, 'src')\n"
        "import psycopg\n"
        "from support.app import Postgres\n"
        "def drop():  # leave the test database as it was: its schema belongs to AgentCanvas's migrations\n"
        "    with psycopg.connect(sys.argv[1], autocommit=True) as c:\n"
        "        c.execute('DROP TABLE IF EXISTS agentcanvas_paused, agentcanvas_runs')\n"
        "async def main():\n"
        "    a, b = Postgres(sys.argv[1]), Postgres(sys.argv[1])\n"
        "    await a.start(); await b.start()\n"
        "    await a.add_run('run_1', 'th_pg'); await a.pause('th_pg', '{\"x\": 1}')\n"
        "    assert await b.known('th_pg') and await b.thread_of('run_1') == 'th_pg'\n"
        "    assert await b.paused('th_pg') == '{\"x\": 1}'\n"
        "    await b.pause('th_pg', '{\"x\": 2}'); assert await a.paused('th_pg') == '{\"x\": 2}'\n"
        "    await b.unpause('th_pg'); assert await a.paused('th_pg') is None and not await a.known('th_other')\n"
        "    print('ok')\n"
        "drop()\n"
        "try:\n"
        "    asyncio.run(main())\n"
        "finally:\n"
        "    drop()\n"
    )
    done = subprocess.run([sys.executable, "-c", script, url], cwd=root, env=_env(tmp_path), capture_output=True,
                          text=True, timeout=120, check=False)  # fmt: skip
    assert done.returncode == 0 and "ok" in done.stdout, done.stderr


class _FakeOpenAI(http.server.BaseHTTPRequestHandler):
    """An OpenAI-compatible endpoint on 127.0.0.1 that answers every chat completion with OK."""

    seen: ClassVar[list[tuple[str, str]]] = []

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append((self.path, f"{self.headers['Authorization']} {body['model']}"))
        out = json.dumps({"choices": [{"message": {"role": "assistant", "content": "OK"}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, format: str, *args: Any) -> None:
        return None


def test_make_doctor_for_a_flow_names_what_is_missing_and_calls_each_model(tmp_path):
    root = _export("crewai", "kubernetes", tmp_path)
    env = _env(tmp_path)
    doctor = [sys.executable, "src/support/checks.py", "--no-tools"]
    proc = subprocess.run(doctor, cwd=root, env=env, capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 1, proc.stdout
    assert "OPENAI_API_KEY: missing" in proc.stdout and "2-SETUP.md" in proc.stdout
    assert "DATABASE_URL: missing: this workflow keeps paused runs" in proc.stdout  # several copies share them
    subprocess.run([*doctor[:2], "--init"], cwd=root, env=env, check=True, capture_output=True)
    assert "API_KEYS=\n" not in (root / ".env").read_text()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeOpenAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        live = {**env, "OPENAI_API_KEY": "sk-test", "MODEL_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1"}
        proc = subprocess.run([*doctor, "--live"], cwd=root, env=live, capture_output=True, text=True, timeout=60,
                              check=False)  # fmt: skip
        assert "✓ model gpt-5.5: answered: 'OK'" in proc.stdout, proc.stdout
        assert _FakeOpenAI.seen[-1] == ("/v1/chat/completions", "Bearer sk-test gpt-5.5")
    finally:
        server.shutdown()


# ------------------------------------------------------------------ the Mastra service on Node.js ----
STUB_RUNTIME = """
export type Event = Record<string, any>;
export type Paused = { interrupt_id: string; values: Record<string, any> };
/** A stand-in flow: it drafts with the scripted reply, asks for an approval, then finishes. */
export async function* run(flow: any, host: any, opts: { input?: any; resume?: [Paused, any] | null; runId?: string }) {
  yield { type: "STEP_STARTED", stepName: "draft_reply", canvas_node_id: "n_draft" };
  if (!opts.resume) {
    if (opts.input?.fail) throw new Error("the model is down");
    const info = { id: `${opts.runId}:n_ok`, kind: "approval", canvas_node_id: "n_ok", payload: { kind: "approval" } };
    yield { type: "RUN_FINISHED", outcome: "interrupt", interrupts: [info], output: { draft: host.reply },
      paused: { interrupt_id: info.id, values: { draft: host.reply } } };
    return;
  }
  const [paused, answer] = opts.resume;
  const output = { ...paused.values, ok: answer?.approved === true };
  yield { type: "RUN_FINISHED", outcome: "success", interrupts: [], output };
}
"""
STUB_HOST = """
export class Host {
  reply = "";
  static async create(mocks: Record<string, any[]> = {}): Promise<Host> {
    const host = new Host();
    host.reply = String(Object.values(mocks)[0]?.[0] ?? "no demo reply");
    return host;
  }
  close(): void {}
}
"""


@pytest.mark.skipif(mastra_adapter.node() is None, reason="no Node.js 22.18+ here")
def test_the_mastra_service_answers_the_api_and_make_smoke_passes(tmp_path):
    """The generated Node.js service and its own tests, with the flow and its host stood in for (no npm packages):
    auth, run and pause, a resume by interrupt id, feedback, a stream, hostile ids; then `make smoke` against it."""
    node = mastra_adapter.node()
    assert node is not None
    root = _export("mastra", "local", tmp_path)
    for name in ("server.ts", "workflow.ts", "runtime.ts", "host.ts"):
        assert (root / "src" / name).is_file(), name
    (root / "src/runtime.ts").write_text(STUB_RUNTIME)
    (root / "src/host.ts").write_text(STUB_HOST)
    (root / "src/workflow.ts").write_text("export const FLOW = {};\n")
    env = _env(tmp_path, PATH=f"{Path(node).parent}:/usr/bin:/bin")
    tests = subprocess.run([node, "--test", "tests/service.test.ts"], cwd=root, env=env, capture_output=True,
                           text=True, timeout=120, check=False)  # fmt: skip
    assert tests.returncode == 0, tests.stdout[-3000:] + tests.stderr[-2000:]
    assert "pass 3" in tests.stdout and "fail 0" in tests.stdout, tests.stdout

    # startup: missing settings stop it with a plain message
    stopped = subprocess.run([node, "src/server.ts"], cwd=root, env=env, capture_output=True, text=True, timeout=60,
                             check=False)  # fmt: skip
    assert stopped.returncode == 3 and "API_KEYS: missing" in stopped.stderr, stopped.stderr
    assert "OPENAI_API_KEY: missing" in stopped.stderr

    port, runs = _free_port(), tmp_path / "runs"
    proc = subprocess.Popen(
        [node, "src/server.ts", "--port", str(port)], cwd=root, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,  # as the image runs it: --port wins over PORT, which is the host's port in .env
        env={**env, "API_KEYS": "k-node", "DEMO_MODE": "true", "RUNS_DIR": str(runs), "PORT": "9"},
    )  # fmt: skip
    try:
        _wait_healthy(f"http://127.0.0.1:{port}", proc)
        smoke = subprocess.run([sys.executable, "kit/smoke.py", f"http://127.0.0.1:{port}"], cwd=root,
                               env={**env, "API_KEYS": "k-node"}, capture_output=True, text=True, timeout=60,
                               check=False)  # fmt: skip
        assert smoke.returncode == 0, smoke.stdout + smoke.stderr
        assert "✓ a run finished (success)" in smoke.stdout and '"ok": true' in smoke.stdout, smoke.stdout
        assert f'"draft": "{deploykit.DEMO_REPLY}"' in smoke.stdout  # DEMO_MODE's scripted reply reached the flow
        failed = _call(port, "k-node", "/v1/deployments/x/runs/wait", {"input": {"fail": True}})
        assert failed["status"] == "error" and "the model is down" in failed["error"], failed
        assert not list((runs / "paused").glob("*.json"))  # a run that failed leaves nothing waiting
        _call(port, "k-node", "/v1/deployments/x/runs/wait", {"input": [1]}, expect=422)
        _call(port, "k-node", "/v1/deployments/x/runs/r%2F..%2Fx/feedback", {"rating": "up"}, expect=404)
    finally:
        proc.terminate()
        proc.wait(timeout=30)
