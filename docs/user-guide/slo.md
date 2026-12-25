# Service level objectives

This page is for the people who run an AgentCanvas server. It names four service level objectives (SLOs), says how
each is measured, where its target comes from, and what to do when one of its alerts fires. The rules are in
`infra/observability/slo-rules.yaml`; the Helm chart installs them next to the other alerts
(`observability.prometheusRule.enabled`, with `observability.prometheusRule.slo`, on by default), and the Grafana
dashboard (`infra/observability/grafana-dashboard.json`) has a row for them.

The targets below are a starting point, not a promise made for you: they come from load runs on **one machine**
(see [Where the targets come from](#where-the-targets-come-from)). Change them to what you promise your own users.

## The four objectives

Each one is a share of good events over 30 days. The share of bad events the target allows is the **error budget**:
with 99.5 %, 0.5 % of requests may fail in a month.

| Objective | Good event | Target (30 days) | Objective rule |
|---|---|---|---|
| Availability | an API request answered without a server error (5xx). `/livez`, `/healthz`, `/readyz` and `/metrics` are left out | 99.5 % | `agentcanvas:slo_objective:availability` |
| Run success | a run that ends without an error. Paused (waiting for a person), stopped and finished runs are good | 99 % | `agentcanvas:slo_objective:run_success` |
| Time to first event | a run whose workflow sends its first event within 2.5 s of the run taking its slot in the run queue | 99 % | `agentcanvas:slo_objective:first_event` |
| Queue wait | a run that begins within 30 s: no wait in the run queue, or a wait of 30 s at most (a run that gives up waiting is bad) | 99 % | `agentcanvas:slo_objective:queue_wait` |

What each one reads:

- **Availability**: `agentcanvas_http_requests_total` by `status`.
- **Run success**: `agentcanvas_runs_finished_total` by `status`. It counts every error, whatever its cause: a model
  provider that is down, a budget or spending cap reached, a bug in a workflow. A provider's bad day uses your budget;
  that is on purpose, because your users see it. Look at the run errors' codes before you blame the platform.
- **Time to first event**: `agentcanvas_run_first_event_seconds`, from the run's slot to its workflow's first event
  (a step starting, usually). It is what the platform adds before the work begins: loading the conversation, building
  the workflow, the start checks a worker repeats. Model time comes after it, so a slow model does not count here.
  Waiting in the run queue has its own objective.
- **Queue wait**: `agentcanvas_run_queue_wait_seconds` (runs that had to wait) and
  `agentcanvas_run_queue_timeouts_total`, out of `agentcanvas_runs_started_total`. Runs held back by an
  organisation's own runs-at-once limit count too: an organisation that sets a low limit and then starts a burst of
  runs uses this budget. If your organisations do that on purpose, raise the threshold (another bucket edge of the
  histogram: 60, 120 or 300 s) or the target.

The thresholds, 2.5 s and 30 s, are bucket edges of their histograms, so the shares are exact, not estimated. To
change a target, change its `agentcanvas:slo_objective:*` rule only: the alerts read it.

## The alerts

Each objective has four alerts, the multi-window, multi-burn-rate set of the Google SRE workbook for a 30-day budget.
The **burn rate** is how fast the budget goes: 1 uses it in exactly 30 days, 14.4 in about two days. An alert fires
only when a long window and a short one are both over the line, so it stops soon after the cause does.

| Alert (per objective) | Fires when | Severity |
|---|---|---|
| `AgentCanvas<Objective>BudgetBurnFast` | burn rate above 14.4 over 1 h and 5 min (2 % of the month's budget in an hour) | page |
| `AgentCanvas<Objective>BudgetBurn` | above 6 over 6 h and 30 min (5 % in six hours) | page |
| `AgentCanvas<Objective>BudgetBurnSlow` | above 3 over 1 day and 2 h (10 % in a day) | ticket |
| `AgentCanvas<Objective>BudgetBurnSteady` | above 1 over 3 days and 6 h (10 % in three days) | ticket |

`<Objective>` is `Availability`, `RunSuccess`, `FirstEvent` or `QueueWait`; each alert has the labels `severity` and
`slo`. With no traffic there is no share, and no alert. They add to the alerts of `infra/observability/alerts.yaml`
([Observability](operations.md#observability)), which watch causes (a stuck run, a slow sandbox, a failing job);
these watch what users feel. `scripts/slo-check.sh` runs `promtool check rules` and the rules' unit tests
(`infra/observability/slo-rules.test.yaml`); CI runs it on every change.

The dashboard's row shows, for each objective, the share met over 30 days next to its target, the error budget left,
and the 1-hour burn rate of all four.

## When an SLO alert fires

A page means users feel it now; a ticket means the month's budget will run out if nothing changes.

1. **Which objective, and since when.** The dashboard's burn-rate panel shows where it started. A deploy, a publish
   or a provider incident at that time is the first suspect.
2. **Availability.** The server errors by route: `sum by (route, status) (rate(agentcanvas_http_requests_total{status=~"5.."}[5m]))`.
   Then the [runbooks](operations.md#runbooks): the database, the API pods' restarts and readiness, the event loop
   (`agentcanvas_event_loop_lag_seconds`, `loop.blocked` in the logs).
3. **Run success.** The failing runs' error codes (Runs, filtered by status; or `run.crashed` in the logs). Codes
   `budget_exceeded`, `spending_cap` and `run_timeout` are limits doing their job; model errors with
   `AgentCanvasModelFailover` firing point at a provider; `internal` is ours, with a traceback in the log.
4. **Time to first event.** Usually a saturated process: CPU near one core per API or worker process, a high
   `agentcanvas_event_loop_lag_seconds`, slow database queries. Add replicas (or workers), or check the database. A
   single workflow that builds slowly (very large, many connectors) shows on its own runs only.
5. **Queue wait.** `GET /v1/org/queue` or Settings › Organisation › General › Run queue: which organisation and
   project wait. Too low a runs-at-once limit (server or organisation), a project filling the queue, runs that hold
   their slots long, or too few workers (`agentcanvas_run_queue_depth` against `agentcanvas_run_room`). See also
   `AgentCanvasRunQueueSlow`.
6. **After the cause is fixed**, the alert clears within its short window (5 min to 6 h). Write down what used the
   budget; if it was a planned change, say so to whoever reads the monthly numbers.

## Where the targets come from

The load runs of 24 December 2026 ([scale results](../developer/scale-results/2026-12-24.md)): one API process with
demo models that wait 300 ms per call, Postgres 16 in a container, on one desktop machine (Intel Core Ultra 7 265K,
20 cores, 91 GiB, shared with other work), five runs. In short:

- **Availability, run success:** no server error and no failed run in the mixed and soak load (16,993 runs and 3,996
  list reads at 5 to 50 users at once). One defect showed: 48 runs started at the same instant on one process can use
  up its database connections: in two of the three tries that finished, about 30 of the 48 failed with a server error
  (see the results' findings). The targets assume that defect is fixed, and leave room for what one machine cannot
  show: restarts, database failovers, providers' errors.
- **Time to first event:** under 2.5 s for every run while the process had headroom, for 99.93 % in a 5-minute soak,
  and for 95.8 % in one run where the process was at its limit (one CPU core). So 99 % holds while a process has
  headroom, and this alert is how you hear that it has none.
- **Queue wait:** with 48 runs started at once against a limit of 8, every run began within 30 s (about half within
  5 s), and the two projects' runs took turns.

They are measured on one machine, with a model that answers in 300 ms: real models are slower and vary more, and a
cluster has failures one machine does not. Treat them as defaults to adjust once your own dashboards have a month of
data.
