# Sizing

This page is for the people who plan an AgentCanvas server: how many API pods, workers and database you need for
the load you expect. It starts from what was **measured** (on one machine, so far) and marks every figure that is an
**estimate** from those measurements. The [reference architectures](reference-architectures.md) say how the pieces
fit together; [Service level objectives](slo.md) say how to tell when a size is no longer enough.

## What one API process does

Measured with `infra/load/local-run.sh` ([scale results, 24 December 2026](../developer/scale-results/2026-12-24.md)):
one API process (uvicorn, one event loop), Postgres 16 in a container, demo models that wait 300 ms per call, a
workflow of two model calls, a router and two set steps, streamed; four in five requests start a run, one in five
reads a list. On an Intel Core Ultra 7 265K desktop (a fast core; the machine was shared with other work), over five
runs:

| Users at once | Runs finished per second | Run p50 / p95 | Stream's first byte p95 | API memory | Database connections |
|---|---|---|---|---|---|
| 5 | 4.6 to 6.6 | 0.7 to 0.8 s / 0.8 to 1.4 s | 0.11 to 0.15 s | 350 to 358 MB | 14 to 18 |
| 20 | 15 to 24 | 0.75 to 1.0 s / 1.0 to 3.4 s | 0.14 to 0.43 s | 369 to 371 MB | 15 to 22 |
| 35 (one run) | 21 | 1.6 s / 2.0 s | 0.51 s | 376 MB | 21 |
| 50 | 19 to 25 (6.3 in one run) | 2.0 to 2.4 s / 2.3 to 3.5 s | 0.45 to 0.78 s | 372 to 381 MB | 14 to 27 |

What that says:

- **One process tops out at about one CPU core**, 19 to 25 short runs a second here (the process used 92 to 96 % of a
  core at 50 users). Past that, runs wait for the event loop: they take longer rather than fail. One of five runs at
  50 users fell to 6.3 runs a second while the machine was busy with other work. Plan for each API or worker process
  to stay under about 70 % of a core at your peak, and add processes, not cores per process. *Estimate:* a cloud vCPU
  is often half as fast as this desktop core, so plan on **about 10 short runs a second per process** there.
- **Memory is flat**: about 340 MB idle and 380 MB at 50 runs at once, with no growth over a 5-minute soak at 10 users
  (2,876 runs). Real workflows keep more in memory (long conversations, large tool results, other frameworks): the
  chart's request of 1 GiB and limit of 2 GiB leave room.
- **Database connections are few in steady load**: at most 27 from one process. The pools allow up to 50 (10 + 20 +
  20, see [Deploy](deploy.md)), so size `max_connections` by those, not by the measured figure.
- **Bursts wait, they do not fail.** 48 runs started at the same instant on one process all succeeded: their first
  byte came within 1.0 s and they finished within 2.0 s. With 100 at once (50 allowed to run together) all succeeded
  too, within 5.1 s ([ten bursts](../developer/scale-results/2026-12-24.md#after-the-fix-the-burst-again-25-december)).
  Before that fix, such a burst could use up the control-database pool, and half to three quarters of its starts
  failed with a server error after 30 s.
- **When every connection is in use for another reason** (a slow database, a very small pool), a request waits up to
  30 s and is then answered 503 with `Retry-After`: callers should retry after that time. Many of these mean the
  process has too few connections or too much work: add processes, or raise `AGENTCANVAS_DB_MAX_OVERFLOW` (and
  Postgres's `max_connections` with it).
- **Real models change the picture.** A model call of several seconds holds the run's slot that long, so the limit
  becomes runs in flight, not runs a second: runs in flight = runs a second × run duration. The run queue holds runs
  past `AGENTCANVAS_MAX_CONCURRENT_RUNS` (50) per organisation and `AGENTCANVAS_MAX_RUNS_PER_SERVER` per process.
  *Estimate:* a process spends most of a slow run waiting, so 50 to 100 runs in flight per process is reasonable;
  measure your own workflows before going further.

## Three sizes

*Estimates*, from the per-process figures above; the M and L sizes have not been load-tested yet (an owner item on
real hardware, [scale results](../developer/scale-results/README.md)). "Runs a second" means short runs like the
measured one; divide by your workflows' share of model time if they are longer.

| | S: one team | M: a department | L: a company or a hosted service |
|---|---|---|---|
| Expected load | up to 5 runs a second, 100 runs in flight, a few hundred users | up to 30 runs a second, 1,000 in flight | 100 runs a second and more, several thousand in flight |
| [Architecture](reference-architectures.md) | Compose, one host | Kubernetes, one region, HA | Kubernetes, several zones, warm standby |
| API | 2 replicas (the Compose default) | 3 pods, autoscaling 3 to 6 | 4 to 12 pods (`api.role: api`) |
| Run workers | none (the API pods run the runs) | 2 to 6 workers (`worker.enabled`), scaled on `agentcanvas_run_queue_depth` | 6 to 30 workers, `worker.maxRunsPerServer` set |
| CPU and memory per process | 1 vCPU, 1 to 2 GB | 1 vCPU request, 1 GiB request, 2 GiB limit (chart defaults) | as M; more memory for large conversations |
| Host or nodes | 4 vCPU, 8 GB, SSD (Postgres on the same host) | 3 nodes of 4 vCPU, 16 GB | 6 or more nodes of 8 vCPU, 32 GB, over three zones |
| Postgres | in Compose; `max_connections` 200 | managed, 4 vCPU, 16 GB, 100 GB SSD; `max_connections` 400 or a pooler in session mode | managed, 8 to 16 vCPU, 64 GB, a read replica (`AGENTCANVAS_DATABASE_READ_URL`); a pooler |
| Sandbox (workspace code) | 1 to 2 replicas | 2 to 6, `sandbox.autoscaling` | 4 to 20, `sandbox.autoscaling` |
| Storage | a local volume | object storage for files and workspaces (`AGENTCANVAS_BLOB_STORE=s3`, `workspaces.storage: object`) | as M, and old runs archived (`AGENTCANVAS_RUN_ARCHIVE_DAYS`) |
| Run events | in memory | shared (`AGENTCANVAS_RUN_EVENTS=shared`, set by the chart) | shared |

How to read a size against your own load:

1. **Runs a second at peak.** From your current traffic, or users × runs per user per hour ÷ 3,600, times 3 for the
   peak. Divide by about 10 for the number of run-executing processes (API pods with no worker tier, else workers).
2. **Runs in flight.** Runs a second × your workflows' typical duration. Keep each process under
   `AGENTCANVAS_MAX_RUNS_PER_SERVER` (set it: 50 is a sound start) and each organisation under its runs-at-once limit.
3. **Database connections.** Processes × 50 (the pools' maximum) must fit `max_connections`, or put a pooler in front.
4. **Check after a week**: the [SLO](slo.md) row of the dashboard, the run queue (`agentcanvas_run_queue_depth`), the
   processes' CPU and `agentcanvas_event_loop_lag_seconds`. A process near a full core is the first thing to fix.

## Measure your own

`infra/load/local-run.sh` repeats the measurements above on any machine with Docker (about 9 minutes, a few hundred
MB, demo models only). `.github/workflows/load.yml` runs the k6 scenarios (`infra/load/mixed.js`, `queue.js`,
`soak.js`) and the chaos script (`infra/load/chaos.sh`) against compose prod on a CI runner. To load-test your own
cluster, point k6 at it with a demo-model deployment (`infra/load/compose.load.yml` shows the settings), never at
production with real model keys: every run would be billed.
