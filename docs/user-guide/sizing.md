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
  *Estimate:* a process spends most of a slow run waiting, so plan on 50 runs in flight per process, and measure your
  own workflows before going further.
- **The chart's defaults are smaller than that:** `worker.maxRunsPerServer` is 8, so two workers hold 16 runs and the
  ten the autoscaler allows hold 80. That suits runs that keep a core busy (workspace code, large documents). For runs
  that mostly wait for a model, raise it as below.

## Two API servers and two workers

Measured with `infra/load/tiers.sh` on the same desktop, all parts on the one machine ([scale results, 25 December
2026](../developer/scale-results/2026-12-25-two-tiers.md)): the same short workflow, started at a steady rate. The
ranges are two runs.

| Runs started per second | Finished | Run p50 / p95 | A worker's CPU | Postgres's CPU |
|---|---|---|---|---|
| 10 | all | 0.8 s / 0.8 s | 0.25 of a core | 0.3 of a core |
| 20 | all | 0.8 s / 0.8 to 3.5 s | 0.5 | 0.55 |
| 30 | all | 0.8 to 0.9 s / 0.8 to 7.4 s | 0.7 | 0.8 to 1.0 |
| 40 | all, but later: 33 a second | 0.9 s / 17.7 s | 0.75, at times a full core | 1.0 |

- **Two workers carry 30 short runs a second** on fast cores. At 40 the queue grows and runs take longer; none failed.
- The higher p95 values are from the first run only; the machine was doing other work.
- Postgres becomes the busiest part at about the same time as the workers: give it two cores before adding a third
  and a fourth worker.

## Three sizes

*Estimates*, from the per-process figures above; the M and L sizes have not been load-tested yet (an owner item on
real hardware, [scale results](../developer/scale-results/README.md)). "Runs a second" means short runs like the
measured one; divide by your workflows' share of model time if they are longer.

| | S: one team | M: a department | L: a company or a hosted service |
|---|---|---|---|
| Expected load | up to 5 runs a second, 100 in flight, a few hundred users | up to 30 runs a second, 300 in flight | up to 100 runs a second, 1,500 in flight |
| [Architecture](reference-architectures.md) | Compose, one host | Kubernetes, one region, HA | Kubernetes, several zones, warm standby |
| API | 2 replicas (the Compose default) | 3 to 6 pods, autoscaled | 4 to 12 pods, autoscaled (`api.role: api`) |
| Run workers | none (the API pods run the runs) | 3 to 6 (`worker.enabled`, `worker.autoscaling`) | 10 to 30, autoscaled |
| Runs at once per process | 50 (`AGENTCANVAS_MAX_RUNS_PER_SERVER=50`) | `worker.maxRunsPerServer: 50`, `worker.autoscaling.runsPerWorker: 30` | as M |
| CPU and memory per process | 1 vCPU, 1 to 2 GB | 1 vCPU request, 1 GiB request, 2 GiB limit | as M; more memory for large conversations |
| Host or nodes | 4 vCPU, 8 GB, SSD (Postgres on the same host) | 3 nodes of 4 vCPU, 16 GB | 6 or more nodes of 8 vCPU, 32 GB, over three zones |
| Postgres | in Compose; `max_connections` 200 | managed, 4 vCPU, 16 GB, 100 GB SSD; `max_connections` 700 | managed, 8 to 16 vCPU, 64 GB, a read replica (`readReplica.enabled`); `max_connections` 2,300, or 1,200 with [a pooler](#a-connection-pooler) |
| Sandbox (workspace code) | 1 to 2 replicas | 2 to 6, `sandbox.autoscaling` | 4 to 20, `sandbox.autoscaling` |
| Storage | a local volume | object storage for files and workspaces (`AGENTCANVAS_BLOB_STORE=s3`, `workspaces.storage: object`) | as M, and old runs archived (`AGENTCANVAS_RUN_ARCHIVE_DAYS`) |
| Run events | in memory | shared (`AGENTCANVAS_RUN_EVENTS=shared`, set by the chart) | shared |

**Copies of published versions' workspace files.** Each API and worker pod keeps the workspace files of the versions it
runs, in a volume of its own on the node's disk: up to 512 MB of them (`versionCode.maxMb`) in 1 GiB
(`versionCode.volumeMb`). In Compose the containers share the `versions` volume (`AGENTCANVAS_VERSION_CODE_MAX_MB`). Most
workspaces are a few MB, so this is enough for a hundred versions and more. Count: versions that run at the same time ×
the size of a project's workspace. A version in use is never removed; one there is no room for is refused (503) and
its run can be started again. Raise both values together, `volumeMb` by a tenth more at least, and plan the nodes'
disks for `volumeMb` × pods. The server says at its start (`workspace.versions_place`) and in
`python -m agentcanvas.doctor` (`code cache`) when the limit does not fit the disk, or the folder is in memory.

How to read a size against your own load:

Each row follows from the per-process figures: M's 6 workers at 50 runs each hold 300 and at 10 runs a second finish
60; L's 30 hold 1,500. For more in flight, add a worker for every 50 (`worker.autoscaling.maxReplicas`) and its
connections. With the HorizontalPodAutoscaler keep `runsPerWorker` below `maxRunsPerServer`, or full workers do not
ask for more.

1. **Runs a second at peak.** From your current traffic, or users × runs per user per hour ÷ 3,600, times 3 for the
   peak. Divide by about 10 for the number of run-executing processes (API pods with no worker tier, else workers).
2. **Runs in flight.** Runs a second × your workflows' typical duration. Keep each process under
   `AGENTCANVAS_MAX_RUNS_PER_SERVER` (set it: 50 is a sound start) and each organisation under its runs-at-once limit.
3. **Database connections.** Processes × 52 must fit `max_connections`, with 10 to spare for migrations and backups: each
   API or worker process opens at most 10 + 20 to the control database, 20 for the run store, and 2 that listen for
   notices. M at its largest is 12 processes, 634; L is 42, 2,194. The most measured from one process is 27, so the
   usual figure is about half. With a read replica each process may open 30 more, there.
4. **Check after a week**: the [SLO](slo.md) row of the dashboard, the run queue (`agentcanvas_run_queue_depth`), the
   processes' CPU and `agentcanvas_event_loop_lag_seconds`. A process near a full core is the first thing to fix.

## A connection pooler

You need none until the sum above passes what your Postgres takes; try a larger `max_connections` or smaller pools
(`AGENTCANVAS_DB_POOL_SIZE`, `AGENTCANVAS_DB_MAX_OVERFLOW`, `AGENTCANVAS_PERSISTENCE_POOL_SIZE`) first. PgBouncer 1.21 or later works in **transaction mode for the control database only**:

| What the API uses | Transaction mode | Why |
|---|---|---|
| Row-level security settings | safe | a request's organisation is set for one transaction (`set_config(…, true)`), so it never reaches the next user of the connection. The background work's `agentcanvas.all_tenants=on` cannot be a startup option there: set it on the API's role, or in PgBouncer's `connect_query`. The API refuses to start without it |
| Locks (run queue, workspaces) | safe | they last for one transaction |
| Other settings (`SET LOCAL`) | safe | they last for one transaction |
| Prepared statements | safe with `max_prepared_statements = 200` | PgBouncer keeps track of them |
| `LISTEN` | does nothing | notices do not arrive, so workers take new runs by polling (`AGENTCANVAS_DISPATCH_POLL_S`, 2 s) and a run streamed from another server is up to 250 ms behind |
| The run store (`AGENTCANVAS_PERSISTENCE_URL`) | **do not** | it holds a session lock while it upgrades its tables: point it at Postgres itself |
| Migrations, backups, restores | **do not** | `MIGRATE_DATABASE_URL` goes to Postgres itself |

**Session mode** is safe for everything, notices too, but saves little: the API's own pools keep their connections
open, and each holds one of Postgres's. **Statement mode** does not work: the API needs transactions. The settings are
in the [runbook](operations.md#runbooks) (DB connection exhaustion).

**In the chart** it is `pooler.enabled` (off by default): two PgBouncers in transaction mode with the settings above, made
from the Secret's `DATABASE_URL`.

1. Add a key `POOLED_DATABASE_URL` (`pooler.secretKey`) to the Secret: `DATABASE_URL` with the host
   `<release>-agentcanvas-pooler`, the port 6432 and `sslmode=disable`. (That stretch, inside the cluster, is not
   encrypted; a NetworkPolicy lets only the API and worker pods in. PgBouncer keeps `DATABASE_URL`'s `sslmode` towards
   Postgres.) A release named `agentcanvas` has the host `agentcanvas-pooler`.
2. Set `pooler.enabled: true` and `pooler.poolSize`, the connections each of the two opens (50), then `helm upgrade`. Only the
   API and worker pods go through it; the run store (the address under `pooler.runStoreKey`), migrations, backups and restores
   go to Postgres itself. If the Secret has an `AGENTCANVAS_PERSISTENCE_URL`, name it in `runStoreKey`.
3. After a change of the database password: `kubectl rollout restart deployment/<release>-agentcanvas-pooler`.

The image (`pooler.image`) is not AgentCanvas's: mirror it, or name your own with a `pgbouncer` in it. To go back, set
`pooler.enabled: false`.

With a pooler of 200 connections, L needs 42 × 20 for the run store, 200 and 10: about 1,050. Checked with PgBouncer
1.26 in transaction mode: 60 tasks of three kinds (two organisations and background work) over two server connections
each saw exactly their own rows.

## Measure your own

`infra/load/local-run.sh` repeats the measurements above on any machine with Docker (about 9 minutes, a few hundred
MB, demo models only). `.github/workflows/load.yml` runs the k6 scenarios (`infra/load/mixed.js`, `queue.js`,
`soak.js`) and the chaos script (`infra/load/chaos.sh`) against compose prod on a CI runner. `infra/load/tiers.sh` measures
the two tiers apart: two API servers and two workers in containers of their own, runs started at a steady rate (5, 10,
20, 30 and 40 a second, two minutes each), and a result file with the machine, the commit, and per rate the runs finished,
the p50, p95 and p99 times, the errors and each server's CPU and memory. `RATES="2" HOLD_S=60` is a one-minute smoke. To load-test your own
cluster, point k6 at it with a demo-model deployment (`infra/load/compose.load.yml` shows the settings), never at
production with real model keys: every run would be billed.
