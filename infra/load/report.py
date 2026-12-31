"""Turn what a load run left in one directory into the Markdown of docs/developer/scale-results/<date>.md: the
machine, the settings, and a table per scenario. Either the JSON documents of infra/load/measure.py (as
infra/load/local-run.sh writes them) or, with --k6, k6's summaries (k6-mixed-<users>.json, k6-queue.json,
k6-soak.json), soak-stats.csv and chaos.md, as .github/workflows/load.yml writes them.

    python3 infra/load/report.py .ci-tmp/load/2026-12-24 --model-ms 300 > docs/developer/scale-results/2026-12-24.md
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
from pathlib import Path
from typing import Any


def machine() -> list[str]:
    cpu = next(
        (line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
         if line.startswith("model name")),
        platform.processor() or "unknown",
    ) if Path("/proc/cpuinfo").exists() else platform.processor()  # fmt: skip
    mem = ""
    if Path("/proc/meminfo").exists():
        kb = int(Path("/proc/meminfo").read_text().split("MemTotal:")[1].split()[0])
        mem = f"{kb / 1024 / 1024:.0f} GiB"
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False)
    return [
        f"- CPU: {cpu}, {os.cpu_count()} logical cores; memory {mem} (shared with other work, see below)",
        f"- OS: {platform.system()} {platform.release()}; Python {platform.python_version()}",
        f"- Commit: {commit.stdout.strip() or 'unknown'}",
    ]


def ms(v: Any) -> str:
    return "-" if v is None else f"{v:g}"


def mixed_rows(docs: list[dict[str, Any]]) -> list[str]:
    rows = [
        "| Users | Runs ok | Failed | Runs/s | First byte p50 / p95 / p99 (ms) | First step p95 (ms) "
        "| Run p50 / p95 / p99 (ms) | Reads p95 (ms) | Server: first event ≤ 2.5 s | API memory max (MB) "
        "| DB connections max |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for d in docs:
        t, r = d["ttfb"], d["run"]
        fe = d["server"]["first_event"]
        rows.append(
            f"| {d['vus']} | {d['runs_ok']} | {sum(d['failures'].values())} | {d['runs_per_s']} "
            f"| {ms(t['p50_ms'])} / {ms(t['p95_ms'])} / {ms(t['p99_ms'])} | {ms(d['first_step']['p95_ms'])} "
            f"| {ms(r['p50_ms'])} / {ms(r['p95_ms'])} / {ms(r['p99_ms'])} | {ms(d['read']['p95_ms'])} "
            f"| {fe.get('share_le_2.5s')} of {fe['observed']} | {d.get('rss_mb', {}).get('max', '-')} "
            f"| {d.get('pg_connections', {}).get('max', '-')} |"
        )
    return rows


def k6_trend(d: dict[str, Any], name: str, *stats: str) -> str:
    values = d["metrics"].get(name, {}).get("values", {})
    return " / ".join("-" if values.get(s) is None else f"{values[s]:.0f}" for s in stats)


def k6_report(directory: Path, model_ms: int) -> list[str]:
    """The tables of a k6 run (.github/workflows/load.yml): compose prod, two API replicas, nginx in front."""
    out = ["## Machine", *machine(), "", "## Settings",
           "- Compose prod (`infra/compose.prod.yml` with `infra/load/compose.load.yml`): two API replicas behind "
           f"nginx, Postgres, the sandbox; demo models that wait {model_ms} ms per call; dev sign-in.",
           "- Workflow: the classify-and-route template, streamed; k6 on the same runner.", ""]  # fmt: skip
    mixed = sorted(directory.glob("k6-mixed-*.json"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
    if mixed:
        out += ["## Mixed load (4 in 5 iterations stream a run, 1 in 5 reads a list)",
                "| Users | Runs finished | Requests/s | First byte p50 / p95 / p99 (ms) | Run p50 / p95 / p99 (ms) "
                "| Reads p95 (ms) | Failed requests |", "|---|---|---|---|---|---|---|"]  # fmt: skip
        for path in mixed:
            d = json.loads(path.read_text())
            m = d["metrics"]
            out.append(
                f"| {path.stem.rsplit('-', 1)[1]} | {m['runs_finished']['values']['rate']:.4f} "
                f"| {m['http_reqs']['values']['rate']:.1f} | {k6_trend(d, 'first_byte_ms', 'med', 'p(95)', 'p(99)')} "
                f"| {k6_trend(d, 'run_ms', 'med', 'p(95)', 'p(99)')} | {k6_trend(d, 'read_ms', 'p(95)')} "
                f"| {m['http_req_failed']['values']['rate']:.4f} |"
            )
        out.append("")
    for name, title in (("k6-queue.json", "Run queue (200 runs at once, limit 20)"), ("k6-soak.json", "Soak")):
        if (directory / name).exists():
            d = json.loads((directory / name).read_text())
            out += [f"## {title}", "| Runs finished | Run p50 / p95 / p99 (ms) | First byte p99 (ms) |",
                    "|---|---|---|", f"| {d['metrics']['runs_finished']['values']['rate']:.4f} "
                    f"| {k6_trend(d, 'run_ms', 'med', 'p(95)', 'p(99)')} | {k6_trend(d, 'first_byte_ms', 'p(99)')} |",
                    ""]  # fmt: skip
    if (directory / "soak-stats.csv").exists():
        rows = (directory / "soak-stats.csv").read_text().splitlines()[1:]
        out += ["Memory of each API replica and the database's connections, sampled every minute:", "",
                "| Minute | Replica | Memory | DB connections |", "|---|---|---|---|"]  # fmt: skip
        for row in rows[:: max(1, len(rows) // 24)]:  # at most about 24 lines
            t, name, mem, conns = [*row.split(","), "", "", "", ""][:4]
            out.append(f"| {int(t) // 60 if t.isdigit() else t} | {name} | {mem} | {conns} |")
        out.append("")
    if (directory / "chaos.md").exists():
        out += [(directory / "chaos.md").read_text(), ""]
    if (directory / "crossed.txt").exists():
        out += ["## Thresholds crossed", "```", (directory / "crossed.txt").read_text().strip(), "```", ""]
    return out


def tiers_report(docs: list[dict[str, Any]], args: argparse.Namespace) -> list[str]:
    """The result file of infra/load/tiers.sh: API servers and workers apart, one line per rate."""
    how = ("containers of compose prod (`infra/load/compose.workers.yml`), through nginx" if args.mode == "compose"
           else "processes of this checkout, each API server asked directly")  # fmt: skip
    short = sum(d["seconds"] for d in docs) < 300
    out = ["# Two tiers under a steady rate", ""]
    if short:
        out += ["**A smoke, not a measurement:** less than five minutes in all. It shows the tools work.", ""]
    machine_ = [line.replace(", see below", "") for line in machine()]
    out += ["## Machine", *machine_, "", "## Settings",
            f"- {args.apis} API servers (`AGENTCANVAS_ROLE=api`) and {args.workers} workers (`worker`, at most "
            f"{args.slots} runs at once each): {how}. One Postgres; the API connects as its own role.",
            f"- Demo models that wait {args.model_ms} ms per call; no model provider is called.",
            "- Workflow: the classify-and-route template (two model calls, a router, two set steps), streamed. Runs "
            "start at a fixed rate whatever the servers do, and a list is read for every fourth.",
            "- Driver: `infra/load/measure.py rate` on the same machine (it competes for the same CPU).", "",
            "## Results",
            "| Runs started/s | For (s) | Finished | Errors | Finished/s | First byte p50 / p95 / p99 (ms) "
            "| Run p50 / p95 / p99 (ms) | Reads p95 (ms) | Going when the last started | Database connections max |",
            "|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for d in docs:
        t, r = d["ttfb"], d["run"]
        out.append(
            f"| {d['rate']:g} | {d['seconds']:g} | {d['runs_ok']} of {d['started']} | {sum(d['failures'].values())} "
            f"| {d['runs_per_s']} | {ms(t['p50_ms'])} / {ms(t['p95_ms'])} / {ms(t['p99_ms'])} "
            f"| {ms(r['p50_ms'])} / {ms(r['p95_ms'])} / {ms(r['p99_ms'])} | {ms(d['read']['p95_ms'])} "
            f"| {d['in_flight_at_end']} | {d.get('pg_connections', {}).get('max', '-')} |"
        )
    names = sorted({n for d in docs for n in d["servers"]})
    if names:
        out += ["", "Each server's CPU (% of one core, mean / max) and most memory (MB):", "",
                "| Runs started/s | " + " | ".join(names) + " |", "|---" * (len(names) + 1) + "|"]  # fmt: skip
        for d in docs:
            found = [d["servers"].get(n) for n in names]
            cells = [f"{c['cpu_pct_mean']} / {c['cpu_pct_max']} %, {c['rss_mb_max']}" if c else "-" for c in found]
            out.append(f"| {d['rate']:g} | " + " | ".join(cells) + " |")
    errors = [f"- {d['rate']:g}/s: {why}, {n} times" for d in docs for why, n in sorted(d["failures"].items())]
    if errors:
        out += ["", "Errors:", "", *errors]
    not_carried = args.dir / "not-carried.txt"
    if not_carried.is_file():
        out += ["", f"**Not carried:** {not_carried.read_text().strip()}; higher rates were not tried."]
    late = max(((d["late"]["p99_ms"] or 0) for d in docs), default=0)
    out += ["", f"The driver started runs at most {late:g} ms late (p99 of the worst rate)"
            + ("." if late < 50 else ": **the driver was busy too: the times are partly its own.**"), ""]  # fmt: skip
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tiers", action="store_true", help="rate-*.json of infra/load/tiers.sh")
    ap.add_argument("--mode", default="compose")
    ap.add_argument("--apis", type=int, default=2)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--slots", type=int, default=50)
    ap.add_argument("dir", type=Path)
    ap.add_argument("--model-ms", type=int, default=300)
    ap.add_argument("--k6", action="store_true", help="k6 summaries (.github/workflows/load.yml)")
    args = ap.parse_args()
    if args.k6:
        print("\n".join(k6_report(args.dir, args.model_ms)))
        return
    if args.tiers:
        docs = sorted((json.loads(p.read_text()) for p in args.dir.glob("rate-*.json")), key=lambda d: d["rate"])
        print("\n".join(tiers_report(docs, args)))
        return
    load = lambda name: json.loads((args.dir / name).read_text())  # noqa: E731
    mixed = sorted((load(p.name) for p in args.dir.glob("mixed-*.json")), key=lambda d: d["vus"])
    out = ["## Machine", *machine(), "", "## Settings",
           "- One API process (uvicorn, no workers) with demo models that wait "
           f"{args.model_ms} ms per call (`infra/load/demo_server.py`); no model provider is called.",
           "- Postgres 16 (pgvector image) in a container on the same machine; the API connects as its own role, "
           "so row-level security applies.",
           "- Workflow: the classify-and-route template (two model calls, a router, two set steps), streamed.",
           "- Driver: `infra/load/measure.py` on the same machine (it competes for the same CPU).", ""]  # fmt: skip
    if mixed:
        out += ["## Mixed load (4 in 5 iterations stream a run, 1 in 5 reads a list)", *mixed_rows(mixed), ""]
    if (args.dir / "queue.json").exists():
        q = load("queue.json")
        s = q["server"]
        out += [
            "## Run queue",
            f"{q['runs_started']} runs started at once, half from each of two projects (project A's first), with the "
            f"organisation's limit at {q['limit']} runs at once.",
            "",
            "| Runs ok | Failed | Took (s) | Run p50 / p95 (ms) | Queue wait ≤ 5 s | Queue wait ≤ 30 s "
            "| Project B's share of the first half finished |",
            "|---|---|---|---|---|---|---|",
            f"| {q['runs_ok']} | {sum(q['failures'].values())} | {q['seconds']} | {ms(q['run']['p50_ms'])} / "
            f"{ms(q['run']['p95_ms'])} | {s['queue_wait_le_5s'].get('share_le_5.0s')} "
            f"| {s['queue_wait'].get('share_le_30.0s')} of {s['queue_wait']['observed']} "
            f"| {q['fairness']['project_b_share_of_first_half']} |",
            "",
        ]
    if (args.dir / "soak.json").exists():
        k = load("soak.json")
        rss, pg = k.get("rss_mb", {}), k.get("pg_connections", {})
        out += [
            f"## Soak ({k['vus']} users for {k['seconds']:g} s)",
            "| Runs ok | Failed | Runs/s | Run p95 (ms) | API memory first → last, max (MB) "
            "| Memory mean, first half → second half (MB) | DB connections min-max |",
            "|---|---|---|---|---|---|---|",
            f"| {k['runs_ok']} | {sum(k['failures'].values())} | {k['runs_per_s']} | {ms(k['run']['p95_ms'])} "
            f"| {rss.get('first')} → {rss.get('last')}, {rss.get('max')} "
            f"| {rss.get('first_half_mean')} → {rss.get('second_half_mean')} | {pg.get('min')}-{pg.get('max')} |",
            "",
        ]
    print("\n".join(out))


if __name__ == "__main__":
    main()
