"""A small load driver for one machine (OPS-10): what k6 measures in CI (mixed.js, queue.js, soak.js), with nothing
to install beyond the API's own environment (httpx). It drives an API that answers with demo models — never a real
model provider — and prints one JSON document of what it measured; infra/load/local-run.sh starts such an API on
free ports, runs the scenarios and turns their documents into docs/developer/scale-results/<date>.md.

    uv run --project apps/api python infra/load/measure.py mixed --base http://127.0.0.1:PORT --vus 20 --seconds 60
    uv run --project apps/api python infra/load/measure.py queue --base ... --runs 48 --limit 8
    uv run --project apps/api python infra/load/measure.py soak  --base ... --vus 10 --seconds 600 --pid <api pid>

    uv run --project apps/api python infra/load/measure.py rate  --base URL,URL --rate 20 --seconds 120

Scenarios
- rate: `rate` runs a second started for `seconds`, whatever the servers do (an open loop), each on the next of the
  `base` servers, and a list read for every fourth; how far the servers keep up shows in the times. `late` is how long
  after its moment a run was started: more than a few ms means this driver, not the servers, was the limit.
- mixed: `vus` users back to back; four in five iterations stream a run of the classify-and-route template (two
  model calls, a router, two set steps), one in five reads lists (threads, workflows, the run queue).
- queue: the organisation's runs-at-once limit set to `limit`, then `runs` runs started at once across two projects;
  every run must finish, and the projects' runs must interleave (fair queueing), not one project's first.
- soak: as mixed, for longer, sampling the API's memory (VmRSS of `pid`) and the database's connections (`pg`: the
  Postgres container's name) every 10 s; a flat line is the pass.

Times are what the client sees: `ttfb` until the stream's first byte (RUN_STARTED), `first_step` until the first
event of the workflow itself, `run` until RUN_FINISHED. The server's own view (/metrics) is read before and after:
the SLO histograms' shares under their thresholds come from there.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import re
import statistics
import subprocess
import sys
import time
from typing import Any

import httpx

JSON = {"Content-Type": "application/json"}


def pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))] * 1000, 1)


def summary(values: list[float]) -> dict[str, Any]:
    return {
        "n": len(values),
        "p50_ms": pct(values, 50),
        "p95_ms": pct(values, 95),
        "p99_ms": pct(values, 99),
        "max_ms": round(max(values) * 1000, 1) if values else None,
        "mean_ms": round(statistics.fmean(values) * 1000, 1) if values else None,
    }


def metrics(text: str) -> dict[str, float]:
    """Counter and histogram samples of the API's /metrics, keyed by name and labels."""
    out: dict[str, float] = {}
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        key, _, value = line.rpartition(" ")
        try:
            out[key] = float(value)
        except ValueError:
            continue
    return out


def under(before: dict[str, float], after: dict[str, float], hist: str, le: str) -> dict[str, Any]:
    """How many observations of `hist` the run added, and the share at or under the bucket edge `le`."""
    count = sum(v for k, v in after.items() if k.startswith(f"{hist}_count")) - sum(
        v for k, v in before.items() if k.startswith(f"{hist}_count")
    )
    edge = f'{hist}_bucket{{le="{le}"}}'
    good = after.get(edge, 0.0) - before.get(edge, 0.0)
    return {"observed": int(count), f"share_le_{le}s": round(good / count, 4) if count else None}


class Driver:
    def __init__(self, base: str, timeout: float = 120.0) -> None:
        limits = httpx.Limits(max_connections=1000, max_keepalive_connections=200)
        self.http = httpx.AsyncClient(base_url=base, timeout=timeout, limits=limits)
        self.servers = [self.http]
        self.ttfb: list[float] = []
        self.first_step: list[float] = []
        self.run: list[float] = []
        self.reads: list[float] = []
        self.ok = 0
        self.failed: dict[str, int] = {}

    def reset(self) -> None:
        """Forget what the warm-up measured."""
        self.ttfb, self.first_step, self.run, self.reads = [], [], [], []
        self.ok, self.failed = 0, {}

    def fail(self, why: str) -> None:
        self.failed[why] = self.failed.get(why, 0) + 1

    async def check(self, r: httpx.Response, what: str) -> dict[str, Any]:
        if r.status_code >= 300:
            raise SystemExit(f"{what}: {r.status_code} {r.text[:300]}")
        return r.json()

    async def workflow(self, project: str = "prj_default") -> str:
        wf = await self.check(
            await self.http.post(
                f"/v1/projects/{project}/workflows",
                json={"name": f"Load {int(time.time() * 1000)}", "template": "classify_and_route"},
            ),
            "create the workflow",
        )
        return wf["id"]

    async def project(self, name: str) -> str:
        p = await self.check(await self.http.post("/v1/projects", json={"name": name}), "create a project")
        return p["id"]

    async def stream(self, wf: str, tag: str, http: httpx.AsyncClient | None = None) -> tuple[bool, float]:
        """One streamed run; True when it finished with success. Returns when the stream ends."""
        t0 = time.perf_counter()
        seen_first = False
        status = None
        try:
            async with (http or self.http).stream(
                "POST", f"/v1/workflows/{wf}/runs/stream", json={"input": {"request": f"Invoice question {tag}"}}
            ) as r:
                if r.status_code != 200:
                    await r.aread()
                    self.fail(f"http {r.status_code}")
                    return False, time.perf_counter() - t0
                first = True
                async for line in r.aiter_lines():
                    if first:
                        self.ttfb.append(time.perf_counter() - t0)
                        first = False
                    if not line.startswith("data:"):
                        continue
                    ev = json.loads(line[5:])
                    kind = ev.get("type")
                    if not seen_first and kind not in ("RUN_STARTED", "CUSTOM"):
                        seen_first = True
                        self.first_step.append(time.perf_counter() - t0)
                    if kind == "RUN_FINISHED":
                        status = ev.get("status")
                    elif kind == "RUN_ERROR":
                        status = f"error {ev.get('code')}"
        except httpx.HTTPError as exc:
            self.fail(type(exc).__name__)
            return False, time.perf_counter() - t0
        took = time.perf_counter() - t0
        if status == "success":
            self.ok += 1
            self.run.append(took)
            return True, took
        self.fail(str(status))
        return False, took

    async def read(self, wf: str) -> None:
        path = random.choice(["/v1/threads?limit=20", "/v1/projects/prj_default/workflows", "/v1/org/queue"])
        t0 = time.perf_counter()
        try:
            r = await self.http.get(path)
        except httpx.HTTPError as exc:
            self.fail(f"read {type(exc).__name__}")
            return
        if r.status_code != 200:
            self.fail(f"read http {r.status_code}")
            return
        self.reads.append(time.perf_counter() - t0)

    async def scrape(self) -> dict[str, float]:
        r = await self.http.get("/metrics")
        return metrics(r.text) if r.status_code == 200 else {}

    def result(self, seconds: float) -> dict[str, Any]:
        runs = self.ok + sum(v for k, v in self.failed.items() if not k.startswith("read"))
        return {
            "runs": runs,
            "runs_ok": self.ok,
            "runs_per_s": round(self.ok / seconds, 2) if seconds else None,
            "reads": len(self.reads),
            "failures": self.failed,
            "ttfb": summary(self.ttfb),
            "first_step": summary(self.first_step),
            "run": summary(self.run),
            "read": summary(self.reads),
        }


def rss_mb(pid: int | None) -> float | None:
    if not pid:
        return None
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        return None
    return None


def pg_connections(container: str | None) -> int | None:
    if not container:
        return None
    done = subprocess.run(
        ["docker", "exec", container, "psql", "-U", "agentcanvas", "-tAc",
         "SELECT count(*) FROM pg_stat_activity WHERE datname = 'agentcanvas'"],
        capture_output=True, text=True, timeout=10, check=False,
    )  # fmt: skip
    return int(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip().isdigit() else None


async def sampler(args: argparse.Namespace, samples: list[dict[str, Any]], stop: asyncio.Event, t0: float) -> None:
    while not stop.is_set():
        conns = await asyncio.to_thread(pg_connections, args.pg)
        samples.append({"t_s": round(time.perf_counter() - t0), "rss_mb": rss_mb(args.pid), "pg_connections": conns})
        try:
            await asyncio.wait_for(stop.wait(), args.sample_s)
        except TimeoutError:
            pass


def cpu_s(pid: int) -> float | None:
    """The processor time a process has used, in seconds."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            fields = f.read().rsplit(")", 1)[1].split()
    except OSError:
        return None
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def containers(prefix: str) -> dict[str, dict[str, float]]:
    """CPU (% of a core) and memory of every container whose name starts with `prefix`, from docker stats."""
    done = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}},{{.CPUPerc}},{{.MemUsage}}"],
                          capture_output=True, text=True, timeout=30, check=False)  # fmt: skip
    out = {}
    units = {"B": 1 / 2**20, "KiB": 1 / 1024, "MiB": 1.0, "GiB": 1024.0}
    for line in done.stdout.splitlines():
        name, cpu, mem = [*line.split(","), "", ""][:3]
        used = re.match(r"\s*([\d.]+)([KMG]?i?B)", mem)
        if name.startswith(prefix) and used and used[2] in units and cpu.rstrip("%").replace(".", "", 1).isdigit():
            out[name[len(prefix) :]] = {"cpu_pct": float(cpu.rstrip("%")), "rss_mb": float(used[1]) * units[used[2]]}
    return out


async def watch_servers(args: argparse.Namespace, seen: dict[str, dict[str, list[float]]], conns: list[int]) -> None:
    """Every `sample_s`: each server's CPU and memory, and the database's connections. Until cancelled."""
    procs = dict(p.split("=", 1) for p in args.procs.split(",")) if args.procs else {}
    last = {name: (time.perf_counter(), cpu_s(int(pid))) for name, pid in procs.items()}
    db = None
    if args.pg_url:
        import psycopg  # of the API's environment

        db = await psycopg.AsyncConnection.connect(args.pg_url, autocommit=True)
    try:
        while True:
            await asyncio.sleep(args.sample_s)
            now: dict[str, dict[str, float]] = {}
            for name, pid in procs.items():
                at, used, mem = time.perf_counter(), cpu_s(int(pid)), rss_mb(int(pid))
                before_at, before = last[name]
                if used is not None and before is not None and mem is not None:
                    now[name] = {"cpu_pct": 100 * (used - before) / (at - before_at), "rss_mb": mem}
                last[name] = (at, used)
            if args.containers:
                now = await asyncio.to_thread(containers, args.containers)
            for name, sample in now.items():
                for key, value in sample.items():
                    seen.setdefault(name, {}).setdefault(key, []).append(value)
            if db is not None:
                cur = await db.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")
                row = await cur.fetchone()
                conns.append(int(row[0]) - 1 if row else 0)  # not this one
            elif (n := await asyncio.to_thread(pg_connections, args.pg)) is not None:
                conns.append(n)
    finally:
        if db is not None:
            await db.close()


async def rate(args: argparse.Namespace) -> dict[str, Any]:
    bases = args.base.split(",")
    d = Driver(bases[0], timeout=300.0)
    d.servers += [httpx.AsyncClient(base_url=b, timeout=300.0, limits=httpx.Limits(max_connections=1000))
                  for b in bases[1:]]  # fmt: skip
    wf = await d.workflow()
    for _ in range(4):  # every server builds and caches the graph once, and it is not part of the measurement
        await asyncio.gather(*(d.stream(wf, "warm-up", http) for http in d.servers))
    d.reset()
    scraped = args.metrics.split(",") if args.metrics else []

    async def scrape() -> dict[str, float]:
        """Every server's samples, added up."""
        total: dict[str, float] = {}
        async with httpx.AsyncClient(timeout=30) as http:
            for url in scraped:
                for key, value in metrics((await http.get(f"{url}/metrics")).text).items():
                    total[key] = total.get(key, 0.0) + value
        return total

    before = await scrape()
    seen: dict[str, dict[str, list[float]]] = {}
    conns: list[int] = []
    late: list[float] = []
    watch = asyncio.create_task(watch_servers(args, seen, conns))
    started: list[asyncio.Task[Any]] = []
    t0 = time.perf_counter()
    for i in range(int(args.rate * args.seconds)):
        due = t0 + i / args.rate
        if (wait := due - time.perf_counter()) > 0:
            await asyncio.sleep(wait)
        late.append(max(0.0, time.perf_counter() - due))
        started.append(asyncio.create_task(d.stream(wf, f"r{i}", d.servers[i % len(d.servers)])))
        if i % 4 == 3:
            started.append(asyncio.create_task(d.read(wf)))
    sending = time.perf_counter() - t0
    in_flight = sum(not t.done() for t in started)
    await asyncio.gather(*started)
    took = time.perf_counter() - t0
    if watch.done() and (problem := watch.exception()):
        print(f"measure: the servers were not sampled to the end: {problem}", file=sys.stderr)
    watch.cancel()
    await asyncio.gather(watch, return_exceptions=True)
    after = await scrape()
    for http in d.servers:
        await http.aclose()
    out = {"scenario": "rate", "rate": args.rate, "seconds": round(sending, 1), "drained_s": round(took - sending, 1),
           "in_flight_at_end": in_flight, "started": len(late), **d.result(took), "late": summary(late)}  # fmt: skip
    if scraped:
        out["server"] = {
            "first_event": under(before, after, "agentcanvas_run_first_event_seconds", "2.5"),
            "queue_wait": under(before, after, "agentcanvas_run_queue_wait_seconds", "5.0"),
        }
    out["servers"] = {
        name: {"cpu_pct_mean": round(statistics.fmean(s["cpu_pct"])), "cpu_pct_max": round(max(s["cpu_pct"])),
               "rss_mb_max": round(max(s["rss_mb"]))}
        for name, s in sorted(seen.items())
    }  # fmt: skip
    if conns:
        out["pg_connections"] = {"min": min(conns), "max": max(conns), "last": conns[-1]}
    return out


async def mixed(args: argparse.Namespace) -> dict[str, Any]:
    d = Driver(args.base)
    wf = await d.workflow()
    await d.stream(wf, "warm-up")  # the first run builds and caches the graph: not part of the measurement
    d.reset()
    before = await d.scrape()
    samples: list[dict[str, Any]] = []
    stop = asyncio.Event()
    t0 = time.perf_counter()
    watch = asyncio.create_task(sampler(args, samples, stop, t0))
    deadline = t0 + args.seconds

    async def user(n: int) -> None:
        await asyncio.sleep(n * args.ramp_s / max(args.vus, 1))  # spread the start
        i = 0
        while time.perf_counter() < deadline:
            if i % 5 == 4:
                await d.read(wf)
            else:
                await d.stream(wf, f"{n}-{i}")
            i += 1

    await asyncio.gather(*(user(n) for n in range(args.vus)))
    took = time.perf_counter() - t0
    stop.set()
    await watch
    after = await d.scrape()
    await d.http.aclose()
    out = {"scenario": args.scenario, "vus": args.vus, "seconds": round(took, 1), **d.result(took)}
    out["server"] = {
        "first_event": under(before, after, "agentcanvas_run_first_event_seconds", "2.5"),
        "queue_wait": under(before, after, "agentcanvas_run_queue_wait_seconds", "30.0"),
    }
    out["samples"] = samples
    if samples and samples[0]["rss_mb"] is not None:
        rss = [s["rss_mb"] for s in samples if s["rss_mb"] is not None]
        half = len(rss) // 2 or 1
        out["rss_mb"] = {"first": rss[0], "max": max(rss), "last": rss[-1],
                         "first_half_mean": round(statistics.fmean(rss[:half]), 1),
                         "second_half_mean": round(statistics.fmean(rss[half:] or rss), 1)}  # fmt: skip
    conns = [s["pg_connections"] for s in samples if s["pg_connections"] is not None]
    if conns:
        out["pg_connections"] = {"min": min(conns), "max": max(conns), "last": conns[-1]}
    return out


async def queue(args: argparse.Namespace) -> dict[str, Any]:
    d = Driver(args.base, timeout=max(300.0, args.runs * 5.0))
    r = await d.http.put("/v1/org/settings", json={"limits": {"max_concurrent_runs": args.limit}})
    await d.check(r, "set the organisation's runs-at-once limit")
    try:
        other = await d.project(f"Load B {int(time.time())}")
        wfs = [await d.workflow(), await d.workflow(other)]
        for wf in wfs:
            await d.stream(wf, "warm-up")
        d.reset()
        before = await d.scrape()
        finished: list[tuple[float, int]] = []
        t0 = time.perf_counter()

        async def one(i: int) -> None:
            # project A's runs all arrive first, then project B's: fair queueing still serves them in turn
            await asyncio.sleep(0 if i < args.runs // 2 else 0.2)
            ok, _ = await d.stream(wfs[0 if i < args.runs // 2 else 1], f"q{i}")
            if ok:
                finished.append((time.perf_counter() - t0, 0 if i < args.runs // 2 else 1))

        await asyncio.gather(*(one(i) for i in range(args.runs)))
        took = time.perf_counter() - t0
        after = await d.scrape()
    finally:
        await d.http.put("/v1/org/settings", json={"limits": {"max_concurrent_runs": None}})
    await d.http.aclose()
    order = [p for _, p in sorted(finished)]
    first_half = order[: len(order) // 2]
    out = {"scenario": "queue", "runs_started": args.runs, "limit": args.limit, "seconds": round(took, 1),
           **d.result(took)}  # fmt: skip
    out["fairness"] = {
        # with one project's runs queued first, a FIFO queue would finish them all before any of the other's
        "project_b_share_of_first_half": round(first_half.count(1) / len(first_half), 2) if first_half else None,
    }
    out["server"] = {
        "first_event": under(before, after, "agentcanvas_run_first_event_seconds", "2.5"),
        "queue_wait": under(before, after, "agentcanvas_run_queue_wait_seconds", "30.0"),
        "queue_wait_le_5s": under(before, after, "agentcanvas_run_queue_wait_seconds", "5.0"),
    }
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("scenario", choices=["mixed", "queue", "soak", "rate"])
    ap.add_argument("--base", default=os.environ.get("BASE_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--vus", type=int, default=10)
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--ramp-s", type=float, default=5)
    ap.add_argument("--runs", type=int, default=48)
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--pid", type=int, default=None, help="the API process, whose memory is sampled")
    ap.add_argument("--pg", default=None, help="the Postgres container, whose connections are counted")
    ap.add_argument("--sample-s", type=float, default=10)
    ap.add_argument("--rate", type=float, default=5, help="rate: runs started a second")
    ap.add_argument("--metrics", default=None, help="rate: the servers whose /metrics are read, comma-separated")
    ap.add_argument("--procs", default=None, help="rate: name=pid of each server process, comma-separated")
    ap.add_argument("--containers", default=None, help="rate: the servers' containers, by the start of their names")
    ap.add_argument("--pg-url", default=None, help="rate: the database whose connections are counted")
    args = ap.parse_args()
    run = {"queue": queue, "rate": rate}.get(args.scenario, mixed)
    out = asyncio.run(run(args))
    json.dump(out, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
