"""OPS-10: the load tools in infra/load keep working: the templates the scripts create exist, the demo model of the
load server waits and then answers as the demo model does, and the report reads what the drivers write."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from langchain_core.messages import HumanMessage

ROOT = Path(__file__).resolve().parents[3]
LOAD = ROOT / "infra" / "load"


def load_module(name: str):
    spec = importlib.util.spec_from_file_location(f"load_{name}", LOAD / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_template_the_load_scripts_create_exists_and_takes_the_input_they_send():
    """runs.js once asked for a template that never existed (support_triage) and measured an empty workflow."""
    from agentcanvas.services.workflows import list_templates
    from agentcanvas.settings import Settings

    templates = list_templates(Settings())
    scripts = [*LOAD.glob("*.js"), *LOAD.glob("lib/*.js"), LOAD / "measure.py"]
    used = {name for path in scripts for name in re.findall(r'template["\']?:\s*["\'](\w+)["\']', path.read_text())}
    assert used == {"classify_and_route"}, used
    channels = {c["name"] for c in templates["classify_and_route"]["state"]["channels"] if c.get("io") == "in"}
    for path in scripts:
        for field in re.findall(r"input[\"']?:\s*\{\s*[\"']?(\w+)", path.read_text()):
            if field != "question":  # deployment.js builds its own workflow
                assert field in channels, (path.name, field)


async def test_the_load_servers_demo_model_waits_and_then_answers_as_the_demo_model_does(monkeypatch):
    from agentcanvas.adapters.langchain import testing

    original = testing.DemoChatModel
    monkeypatch.setenv("LOAD_MODEL_MS", "50")
    try:
        server = load_module("demo_server")
        slow = testing.DemoChatModel()
        assert isinstance(slow, server.SlowDemoChatModel)
        began = time.perf_counter()
        reply = await slow.ainvoke([HumanMessage("Greet Ada")])
        assert time.perf_counter() - began >= 0.05
        assert reply.content == (await original().ainvoke([HumanMessage("Greet Ada")])).content
    finally:
        testing.DemoChatModel = original  # the module patched it for the whole process


def test_the_report_reads_what_the_drivers_write(tmp_path):
    measure = load_module("measure")
    before = {
        'agentcanvas_run_first_event_seconds_bucket{le="2.5"}': 10.0,
        "agentcanvas_run_first_event_seconds_count": 10.0,
    }
    after = {
        'agentcanvas_run_first_event_seconds_bucket{le="2.5"}': 28.0,
        "agentcanvas_run_first_event_seconds_count": 30.0,
    }
    assert measure.under(before, after, "agentcanvas_run_first_event_seconds", "2.5") == {
        "observed": 20,
        "share_le_2.5s": 0.9,
    }
    assert measure.summary([0.1, 0.2, 0.3])["p50_ms"] == 200.0
    run = {"n": 2, "p50_ms": 800.0, "p95_ms": 900.0, "p99_ms": 950.0, "max_ms": 990.0, "mean_ms": 850.0}
    doc = {
        "scenario": "mixed", "vus": 5, "seconds": 60, "runs": 300, "runs_ok": 299, "runs_per_s": 5.0, "reads": 70,
        "failures": {"http 503": 1}, "ttfb": run, "first_step": run, "run": run, "read": run,
        "server": {"first_event": {"observed": 299, "share_le_2.5s": 1.0}},
        "rss_mb": {"max": 350.0}, "pg_connections": {"max": 14},
    }  # fmt: skip
    (tmp_path / "mixed-5.json").write_text(json.dumps(doc))
    done = subprocess.run(
        [sys.executable, str(LOAD / "report.py"), str(tmp_path)], capture_output=True, text=True, check=True
    )
    assert "| 5 | 299 | 1 | 5.0 | 800 / 900 / 950 |" in done.stdout and "1.0 of 299" in done.stdout

    k6 = tmp_path / "k6"
    k6.mkdir()
    trend = {"med": 800, "p(95)": 900, "p(99)": 950}
    summary = {"metrics": {"runs_finished": {"values": {"rate": 1}}, "http_reqs": {"values": {"rate": 12.5}},
                           "first_byte_ms": {"values": trend}, "run_ms": {"values": trend},
                           "read_ms": {"values": trend}, "http_req_failed": {"values": {"rate": 0}}}}  # fmt: skip
    (k6 / "k6-mixed-20.json").write_text(json.dumps(summary))
    (k6 / "chaos.md").write_text("## Chaos\nResult: **pass**")
    done = subprocess.run(
        [sys.executable, str(LOAD / "report.py"), str(k6), "--k6"], capture_output=True, text=True, check=True
    )
    assert "| 20 | 1.0000 | 12.5 | 800 / 900 / 950 |" in done.stdout and "Result: **pass**" in done.stdout


async def test_the_rate_scenario_starts_runs_on_every_server_and_names_what_failed(monkeypatch, tmp_path):
    """tiers.sh's driver: an open loop over several servers. One of the two here refuses its runs."""
    import argparse

    import httpx

    measure = load_module("measure")
    asked: dict[str, int] = {}

    async def server(request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        if path.endswith("/runs/stream"):
            asked[host] = asked.get(host, 0) + 1
            if host == "b" and asked[host] > 4:  # after the warm-up
                return httpx.Response(503)
            return httpx.Response(200, text='data: {"type": "RUN_STARTED"}\n\ndata: {"type": "STEP_STARTED"}\n\n'
                                            'data: {"type": "RUN_FINISHED", "status": "success"}\n\n')  # fmt: skip
        if path == "/metrics":
            return httpx.Response(200, text="agentcanvas_run_queue_wait_seconds_count 1\n")
        return httpx.Response(200, json={"id": "wf_1"})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        measure.httpx, "AsyncClient", lambda **kw: real(**{**kw, "transport": httpx.MockTransport(server)})
    )
    args = argparse.Namespace(base="http://a,http://b", rate=100, seconds=0.2, metrics="http://a,http://b", procs=None,
                              containers=None, pg=None, pg_url=None, sample_s=60)  # fmt: skip
    doc = await measure.rate(args)
    assert doc["started"] == 20 and doc["runs_ok"] == 10 and doc["failures"] == {"http 503": 10}
    assert asked == {"a": 14, "b": 14} and doc["reads"] == 5

    doc["servers"] = {"api-1": {"cpu_pct_mean": 40, "cpu_pct_max": 55, "rss_mb_max": 350}}
    (tmp_path / "rate-100.json").write_text(json.dumps(doc))
    done = subprocess.run([sys.executable, str(LOAD / "report.py"), str(tmp_path), "--tiers", "--mode", "local"],
                          capture_output=True, text=True, check=True)  # fmt: skip
    assert "| 100 | 0.2 | 10 of 20 | 10 |" in done.stdout and "- 100/s: http 503, 10 times" in done.stdout
    assert (
        "40 / 55 %, 350" in done.stdout and "A smoke, not a measurement" in done.stdout and "- Commit: " in done.stdout
    )


def test_the_worker_overlay_splits_the_tiers_and_calls_no_real_model():
    import yaml

    overlay = yaml.safe_load((LOAD / "compose.workers.yml").read_text())["services"]
    assert overlay["api"]["environment"]["AGENTCANVAS_ROLE"] == "api"
    worker = overlay["worker"]
    assert worker["environment"]["AGENTCANVAS_ROLE"] == "worker" and "demo_server:app" in worker["command"]
    assert worker["extends"] == {"file": "compose.prod.yml", "service": "api"}  # its settings, limits and volumes
    subprocess.run(["bash", "-n", str(LOAD / "tiers.sh")], check=True)
    # real provider keys never reach it: compose.prod.yml would read them from infra/.env.prod
    script = (LOAD / "tiers.sh").read_text()
    assert script.index("[ ! -e infra/.env.prod ]") < script.index("compose up -d")


def test_a_rate_the_servers_cannot_carry_is_reported_and_the_k6_runs_can_write_their_summaries(tmp_path):
    """The first weekly load run (2026-12-27) lost both reports: 30 runs/s did not drain, and tiers.sh's timeout ended
    the script before its report; k6 (its image's own user) could not write its summaries, so chaos.sh found none,
    and chaos.sh was handed the workflow's list of sizes ("20 50 100") as its one number of users."""
    import yaml

    (tmp_path / "not-carried.txt").write_text("30 runs/s did not finish within 600 s\n")
    done = subprocess.run([sys.executable, str(LOAD / "report.py"), str(tmp_path), "--tiers"],
                          capture_output=True, text=True, check=True)  # fmt: skip
    assert "**Not carried:** 30 runs/s did not finish within 600 s; higher rates were not tried." in done.stdout
    script = (LOAD / "tiers.sh").read_text()
    assert script.index("not-carried.txt") < script.index("report.py") < script.rindex("exit 1")

    job = yaml.safe_load((ROOT / ".github" / "workflows" / "load.yml").read_text())["jobs"]["load"]
    runs = "\n".join(step.get("run", "") for step in job["steps"])
    assert runs.index('chmod a+rwx "$OUT"') < runs.index('"$K6_IMAGE" run') and "VUS=20 infra/load/chaos.sh" in runs
    env = {"PATH": "/usr/bin:/bin", "VUS": "20 50 100", "OUT": str(tmp_path / "chaos")}
    chaos = subprocess.run(["bash", str(LOAD / "chaos.sh")], env=env, capture_output=True, text=True, check=False)
    assert chaos.returncode == 2 and "one number of users" in chaos.stderr
