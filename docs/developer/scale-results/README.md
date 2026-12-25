# Scale results

Measured load, queue, soak and chaos results, one file per run, named by its date. Every file says the machine and
the settings it came from: a number without them means nothing. The sizing guide
([sizing.md](../../user-guide/sizing.md)) and the service level objectives ([slo.md](../../user-guide/slo.md)) cite
these files; when a later run changes a number they rely on, update them in the same change.

## The tools

| Tool | What it does | Where it runs |
|---|---|---|
| `infra/load/local-run.sh` | A throwaway Postgres container and one API process with demo models on free ports; mixed load at a few sizes, a queue burst, a short soak; the report as Markdown. Stops everything it started | One machine (a laptop or a workstation): about 9 minutes, a few hundred MB |
| `infra/load/tiers.sh` | Two API servers and two workers (`infra/load/compose.workers.yml` on compose prod, or with `MODE=local` four processes of the checkout), runs started at a steady rate whatever the servers do; `report.md` is the result file. Its own project, networks and volumes, removed at the end | A Docker host with 8 or more free cores and 8 GB: about 12 minutes; `.github/workflows/load.yml` |
| `infra/load/measure.py` | The driver `local-run.sh` and `tiers.sh` use (Python, httpx): the same scenarios as the k6 scripts, plus the API's memory and database connections | Anywhere the API's environment is |
| `infra/load/mixed.js`, `queue.js`, `soak.js` | k6 scenarios against compose prod with demo models (`infra/load/compose.load.yml`): mixed streaming runs and list reads, a burst into a small run queue across two projects, a steady soak | `.github/workflows/load.yml`; any machine with k6 |
| `infra/load/chaos.sh` | Under load, kills an API replica, restarts Postgres, and stops a replica the way an upgrade does; checks every replica is ready again, enough runs finish and no run is left running | `.github/workflows/load.yml`; any Docker host |
| `infra/load/report.py` | Turns either kind of result into the Markdown of a file here | Anywhere |
| `.github/workflows/load.yml` | All of the above on a GitHub-hosted runner, by hand (choose the sizes) and every Sunday (with a two-hour soak); the report is the job summary and an artifact | GitHub Actions |

The demo models never call a provider. `infra/load/demo_server.py` makes each of their calls wait
(`LOAD_MODEL_MS`, 300 ms by default) so a run holds its slot about as long as a short real model call.
Real models are slower and vary more: what these runs measure is what the platform adds around the model.

## Not yet measured (owner, on real hardware)

The runs here come from one machine or one CI runner. Still to do, on hardware like a customer's:

- two API servers and two workers at rising rates (`infra/load/tiers.sh`) on a machine that does nothing else: it ran
  on a shared desktop ([25 December](2026-12-25-two-tiers.md));
- the M and L tiers of the sizing guide: several API pods and a worker tier on Kubernetes, a managed Postgres, a few
  hundred to a thousand users, for an hour each;
- a soak of at least 24 hours (memory, connections, `run_event` and checkpoint growth with retention on);
- chaos on Kubernetes: deleting API and worker pods (hand-over between workers), draining a node, failing over the
  managed Postgres, losing the object store for a minute;
- the read replica (`AGENTCANVAS_DATABASE_READ_URL`) under list and search load.

Add each as a file here with its machine and settings, and move the sizing guide's estimates onto it.
