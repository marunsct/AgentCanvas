"""OPS-9: the sandbox service's capacity. A replica runs one call at a time; it is ready (/readyz) only while its slot
is free, answers a call that may not wait (X-Sandbox-Wait: 0, as the API sends) with 503 at once, and the API tries
again with a growing pause, on a new connection, so a call never queues at a busy replica while another is free.
Both sides report what the autoscaler and the AgentCanvasSandboxSaturated alert read."""

from __future__ import annotations

import asyncio
import base64
import itertools
import socket
import time
import urllib.request
from pathlib import Path

import httpx
import pytest
from prometheus_client import generate_latest

from agentcanvas import observability as obs
from agentcanvas.sandbox import runners
from agentcanvas.sandbox import service as svc
from agentcanvas.sandbox.runners import WAIT_HEADER, SandboxRunner, ScriptError
from agentcanvas.sandbox.service import create_service, pack_workspace
from agentcanvas.settings import Settings

TOKEN = "t" * 32
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _value(metric, suffix: str = "") -> float:
    """A metric's current value from the API's own (default) registry."""
    for family in metric.collect():
        for sample in family.samples:
            if sample.name == family.name + suffix:
                return sample.value
    raise AssertionError(f"no sample {suffix!r}")


def _sandbox_metric(app, name: str) -> float:
    for line in generate_latest(app.state.metrics).decode().splitlines():
        if line.startswith(name + " "):
            return float(line.split()[1])
    raise AssertionError(name)


class Gate:
    """A `run` for the service that holds its slot until released."""

    def __init__(self) -> None:
        self.release = asyncio.Event()
        self.started = asyncio.Event()

    async def __call__(self, *args, **kwargs):
        self.started.set()
        await self.release.wait()
        return {"ok": True, "update": {"by": "gate"}}


async def _free(*args, **kwargs):
    return {"ok": True, "update": {"by": "free"}}


def _body() -> dict:
    ws = Path(__file__).parent / "importers"
    return {"import_path": "scripts.hi:run", "payload": {"state": {}},
            "workspace": base64.b64encode(pack_workspace(ws)).decode()}  # fmt: skip


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "ws"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "hi.py").write_text("def run(state):\n    return {}\n")
    return root


def _runner(ws: Path) -> SandboxRunner:
    return SandboxRunner(Settings(script_execution="remote", sandbox_url="http://sandbox", sandbox_token=TOKEN), ws, {})


class Balancer(httpx.AsyncBaseTransport):
    """A Kubernetes Service in front of several replicas: each new connection goes to the next one, or is refused
    (no ready endpoint) when `refuse` says so."""

    def __init__(self, *apps, refuse=lambda: False) -> None:
        self.replicas = itertools.cycle([httpx.ASGITransport(app=a) for a in apps])
        self.refuse = refuse
        self.seen: list[str | None] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request.headers.get(WAIT_HEADER))
        if self.refuse():
            raise httpx.ConnectError("[Errno 111] Connection refused")
        return await next(self.replicas).handle_async_request(request)


async def test_a_replica_is_ready_only_while_its_slot_is_free():
    gate = Gate()
    app = create_service(TOKEN, run=gate)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://s", headers=AUTH) as c:
        assert (await c.get("/readyz")).status_code == 200
        call = asyncio.create_task(c.post("/run", json=_body()))
        await gate.started.wait()
        busy = await c.get("/readyz")
        assert busy.status_code == 503 and busy.json() == {"status": "busy"}
        assert (await c.get("/healthz")).status_code == 200  # alive all the same: liveness is not readiness
        assert _sandbox_metric(app, "agentcanvas_sandbox_slots_busy") == 1
        gate.release.set()
        assert (await call).status_code == 200
        assert (await c.get("/readyz")).status_code == 200
        assert _sandbox_metric(app, "agentcanvas_sandbox_slots_busy") == 0
        assert _sandbox_metric(app, "agentcanvas_sandbox_slots") == 1


async def test_a_busy_replica_answers_a_call_that_may_not_wait_at_once():
    """Without the header (an API from before), a call waits for the slot as it always did (test_sandbox_service)."""
    gate = Gate()
    app = create_service(TOKEN, run=gate)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://s", headers=AUTH) as c:
        call = asyncio.create_task(c.post("/run", json=_body()))
        await gate.started.wait()
        started = time.monotonic()
        busy = await c.post("/run", json=_body(), headers={WAIT_HEADER: "0"})
        assert busy.status_code == 503 and "busy" in busy.json()["detail"]
        assert time.monotonic() - started < 1  # QUEUE_WAIT_S is 60
        assert _sandbox_metric(app, "agentcanvas_sandbox_rejections_total") == 1
        gate.release.set()
        await call
        count = _sandbox_metric(app, "agentcanvas_sandbox_slot_wait_seconds_count")
        assert count == 1  # the call that got the slot


def test_a_caller_cannot_wait_longer_than_the_service_allows():
    assert svc._wait_of({}) == svc.QUEUE_WAIT_S
    assert svc._wait_of({"x-sandbox-wait": "0"}) == 0
    assert svc._wait_of({"x-sandbox-wait": "5"}) == 5
    for asked in ("9999", "inf", "nan", "soon"):
        assert svc._wait_of({"x-sandbox-wait": asked}) == svc.QUEUE_WAIT_S
    assert svc._wait_of({"x-sandbox-wait": "-3"}) == 0


async def test_a_call_that_reaches_a_busy_replica_goes_to_a_free_one(ws, monkeypatch):
    gate = Gate()
    busy, free = create_service(TOKEN, run=gate), create_service(TOKEN, run=_free)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=busy), base_url="http://s", headers=AUTH) as c:
        hold = asyncio.create_task(c.post("/run", json=_body()))
        await gate.started.wait()
        balancer = Balancer(busy, free)
        monkeypatch.setattr(runners, "REMOTE_TRANSPORT", balancer)
        waited = _value(obs.SANDBOX_WAIT, "_count")
        started = time.monotonic()
        assert await _runner(ws)("scripts.hi:run")({}) == {"by": "free"}
        assert time.monotonic() - started < 2  # not the busy replica's 60 s
        assert balancer.seen == ["0", "0"]  # it asked not to wait, then tried again
        assert _value(obs.SANDBOX_WAIT, "_count") == waited + 1
        assert _value(obs.SANDBOX_WAITING) == 0
        gate.release.set()
        await hold


async def test_with_every_replica_busy_the_call_waits_for_one_to_come_back(ws, monkeypatch):
    """Kubernetes takes every busy replica out of the Service, so a call finds none to connect to: it tries again
    until one is free, instead of failing at once as "not reachable"."""
    refused = iter([True, True, True])
    balancer = Balancer(create_service(TOKEN, run=_free), refuse=lambda: next(refused, False))
    monkeypatch.setattr(runners, "REMOTE_TRANSPORT", balancer)
    assert await _runner(ws)("scripts.hi:run")({}) == {"by": "free"}
    assert len(balancer.seen) == 4


async def test_a_call_gives_up_when_no_replica_is_free_in_time(ws, monkeypatch):
    monkeypatch.setattr(runners, "QUEUE_WAIT_S", 0.4)
    gate = Gate()
    app = create_service(TOKEN, run=gate)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://s", headers=AUTH) as c:
        hold = asyncio.create_task(c.post("/run", json=_body()))
        await gate.started.wait()
        balancer = Balancer(app)
        monkeypatch.setattr(runners, "REMOTE_TRANSPORT", balancer)
        gave_up = _value(obs.SANDBOX_GAVE_UP, "_total")
        with pytest.raises(ScriptError, match="every sandbox was busy"):
            await _runner(ws)("scripts.hi:run")({})
        assert len(balancer.seen) >= 3  # it kept trying, with pauses
        assert _value(obs.SANDBOX_GAVE_UP, "_total") == gave_up + 1
        assert _value(obs.SANDBOX_WAITING) == 0
        gate.release.set()
        await hold


async def test_a_sandbox_url_whose_name_does_not_resolve_fails_at_once(ws, monkeypatch):
    def unknown(request):
        try:
            raise socket.gaierror(-2, "Name or service not known")
        except socket.gaierror as exc:
            raise httpx.ConnectError(str(exc)) from exc

    monkeypatch.setattr(runners, "REMOTE_TRANSPORT", httpx.MockTransport(unknown))
    started = time.monotonic()
    with pytest.raises(ScriptError, match="not reachable"):
        await _runner(ws)("scripts.hi:run")({})
    assert time.monotonic() - started < 1


def test_the_replicas_metrics_are_served_on_a_port_of_their_own():
    app = create_service(TOKEN, run=_free)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server, thread = svc.serve_metrics(app, port, addr="127.0.0.1")
    try:
        text = urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5).read().decode()
    finally:
        server.shutdown()
        thread.join(5)
    assert "agentcanvas_sandbox_slots 1.0" in text and "agentcanvas_sandbox_slots_busy 0.0" in text
    assert "agentcanvas_runs_started_total" not in text  # the replica's own registry, nothing of the API's


def test_the_saturation_alert_reads_the_apis_sandbox_metrics():
    import yaml

    root = Path(__file__).resolve().parents[3]
    rules = yaml.safe_load((root / "infra" / "observability" / "alerts.yaml").read_text())
    alert = next(r for g in rules["groups"] for r in g["rules"] if r.get("alert") == "AgentCanvasSandboxSaturated")
    assert "agentcanvas_sandbox_wait_seconds_bucket" in alert["expr"]
    assert "agentcanvas_sandbox_busy_total" in alert["expr"]
    assert alert["annotations"]["runbook"].startswith("docs/user-guide/operations.md#")
