# AgentCanvas product review, second pass — 2026-12-23

The [first review](product-review-2026-12-23.md) of today was handed to nine Opus fix agents (run UX, editor UX,
home and flow, models, Copilot and exports, performance, reliability, security, operations). Their branches were
merged by hand into `claude/review-fixes`, the app was rebuilt with `make docker-matura` and tested live on a local
llama.cpp model. Then the same seven angles were reviewed again by seven Fable 5.2 agents, each asked to check the
first review's findings against the code, and to look for new problems — especially ones from branches meeting.
Paths are under `apps/api/agentcanvas/` or `apps/web/src/` unless written in full.

**State of the branch when reviewed:** web typecheck, lint and 587 unit tests clean; API ruff, format, pyright,
import rules clean and 3,574 tests passing (one timing test fails only under 4-worker load). Not run here:
`tests/test_sandbox_service.py` and `tests/test_sandbox_mcp.py` (refused by auto mode; CI runs them). Live: model
status on Home, the run form (a real 70 s run on the local model), Publish drawer and schedule builder, Copilot Ask
streaming on the local model, Settings › Models health and Test connection, template preview — all worked.

## Fixed during this review

Found by the reviewers (or live) and fixed on the branch, each with a test that fails without it:

| What | Commit |
|---|---|
| W010 "not in the model catalog — check the spelling" on every local-model workflow | `ff9e4b41` |
| Live page empty state and Open tooltip pointed at the old Versions tab | `7b518ff2`, `ca01eba8` |
| **Matura stack backups held an empty workspaces archive**, and restores reported success without restoring them (its `migrate` service did not mount the volume) | `ec75aa44` |
| **CrewAI, Google ADK and Mastra exports stopped with P009** on a backup model they drop anyway, and gave no P009 warning for a main model they cannot reach | `17766ccf` |
| **The guided build led into a failed run**: the run form hid the new `tone` field under More fields, so `{{ state.tone }}` was undefined. A field a block reads and no block writes is now a main field | `4857c8c2` |
| A non-English run's in-memory events outgrew their limit: sizes were added as characters and taken off as `\u` escapes | `58a63a6c` |

## Overall verdict

The fix round held up. Every reviewer found most of the first review's items in their area properly fixed in code,
not only in the changelog: model readiness and keys, the run form, Publish and Live, local-model timeouts and the
Copilot's context budget, the hosted provider allow-list and pinned clients, the light list queries, presence,
budgets, the auth cache, backups, doctor, Helm extras and CI. The security review found no cross-tenant or
authorisation bypass in any of the new endpoints.

What is left falls into four themes:

1. **"Never cut off" needs a backstop.** Local model calls now have no answer limit (the owner's queueing server),
   and nothing else bounds a run: a server that accepts and stalls pins a run, a thread and one of the
   organisation's 50 run slots for ever, and an every-minute schedule fills all 50 in under an hour.
2. **Readiness means "chosen", not "answers", where the user commits.** Gates pass a dead model; a block that
   follows the project model shows the stale copy's status.
3. **Half-finished moves.** Test vs Run wording, Versions vs Publish pointers in docs and one error message, the
   schedule form still raw JSON, Publish drawer not coordinated with the side panel.
4. **The shared sandbox's remaining residue** (`/dev/shm`, SysV IPC, signals to PID 1), and the two sandbox test
   files that have never run on this branch.

## Top 12, in the order I'd do them

1. **A wall-clock backstop for runs** (reliability N1): `AGENTCANVAS_MAX_RUN_SECONDS` (hours) when a workflow sets no
   `max_seconds`, at least for trigger and deployment runs; a timeout around `events.aclose()`; an "oldest running
   run" metric and alert. Warn when a trigger targets a local model with no limit.
2. **Run the sandbox tests in CI on Linux and clear the rest of the sandbox** (security 1, 3): sweep `/dev/shm`,
   `/dev/mqueue` and SysV IPC; `ipc: private`; run children under another uid (or a tiny init as PID 1) so a
   script cannot SIGTERM the shared service.
3. **Readiness = answers** (flow N3, N4): use model health in the gates and beside ▶ Run; show the project's model
   (status, hint, Test connection) on blocks that follow it.
4. **One outbound-error policy** (security 2, 4, 5): Test connection and setup's test return the error class and
   status only, count spend and rate-limit; resolve hosts once for providers that cannot be pinned; send a server
   variable's key only to the provider's default address.
5. **Framework workers follow the same timeout policy** (reliability N2): CrewAI/ADK workers end runs after 600 s
   of silence (a queued local model fails there) and a hung worker is never killed.
6. **Finish the vocabulary** (UI 3, flow N5): ▶ Run everywhere, "Run" heading; Versions → Publish in docs,
   `services/callbacks.py:127` and the Copilot's knowledge copies; Publish in the command palette, Help and tutor.
7. **One input component for runs, schedules and test cases** (UI 1, flow): schema-driven with a JSON toggle,
   validation that disables Schedule on a bad cron, a toast on create, drafts kept per workflow across tabs.
8. **Copilot correctness on following blocks and exports** (Copilot N2, N4): resolve `use_project_model` on the
   Agent Spec and single-agent exports and in `export_plan`; clear the flag when a proposal changes the model.
9. **Cron retries only for transient errors** (reliability N4), with a cap and backoff; jitter outside the semaphore.
10. **Auth cost for Matura sign-ins and the 5 s inbox poll** (performance 1, 3): cache `sign_in` 15 s by token
    digest; a count-only, visibility-aware inbox poll.
11. **`/live` and Home in constant time** (performance 2): denormalise the last run onto `workflow`, page by the
    visible ids.
12. **A self-checking Helm chart** (ops N2, N5): `enableServiceLinks: false` (32 false unknown-setting warnings for a
    release named `agentcanvas`), render every optional template in CI, liveness on `/livez`, a `helm test` hook
    running the doctor.

## By angle

### UI and UX
Fixed: viewer read-only, stale lists, tabs and keyboard, toasts, `window.confirm`, Copilot review (before/after,
file diffs, confirm with errors). Partial: Test/Run wording (`editor/EditorPage.tsx:194`, `run/RunPanel.tsx:89`,
`run/RunHistory.tsx:34,49`); the Evaluation page's bare tablist (`evaluation/EvaluationPage.tsx:55`). Not fixed:
the Copilot input is disabled while it answers (`copilot/CopilotPanel.tsx:345`).

- **M** Schedule form: one-line raw JSON, raw `JSON.parse` errors, "+ Schedule" enabled on an invalid cron or time
  zone, no confirmation, saved schedules don't show their input, no loading/error state
  (`release/TriggersSection.tsx`).
- **M** Publish drawer covers the side panel, but ▶ Test, ✦ Copilot and the palette only switch side tabs, so they
  seem to do nothing; no `aria-modal` or focus trap; its capture-phase Escape closes it over an open `<select>`.
- **M** ModelPicker's "Other…" box unmounts mid-typing when the text matches a listed id; it flashes while loading;
  a health probe per keystroke (`ui/ModelPicker.tsx:22`, `inspector/widgets.tsx:120`).
- **M** Two primary buttons side by side; the top bar's hidden-scrollbar overflow can push Publish off-screen
  (1280 px fit unmeasured).
- **L** Run form loses typed input on a tab switch; radiogroups without arrow keys; Chat offered with no `messages`
  channel; TemplatePreview has no Cancel when gated; Copilot `lineDiff` is O(n·m) on every render; ARIA labels that
  differ from visible ones.

### Product flow and features
Fixed: Copilot box on Home, sample input in all 38 templates, run form, template preview, guided build's first
result, Publish, Live, workflow list, Knowledge vs Memory. Not fixed: Evaluation reachable only inside a workflow;
hard-to-find features (importers, pins, time travel, red team).

- **H, fixed** Guided build into a failed run (above).
- **M** Home Copilot gate's "Continue anyway" always dead-ends without a project model (creates an empty workflow,
  then "the Copilot needs a model"; `app/HomePage.tsx:160`, `copilot/settings.py:97`).
- **M** Blocks following the project model show the stale copy's status (`inspector/widgets.tsx:113`).
- **M** Gates pass a dead model (`app/ModelGate.tsx:12`); the Run tab shows no status before a run.
- **L–M** The beginner Help drawer opens over the guided build and the Copilot build (both start from an empty
  workflow); guided-build progress is lost on leaving the editor; each click makes another "My first workflow".
- **L** Publish and trigger changes don't refresh Live; no success state after publishing; the curl example sends
  `{}` not the sample; Runs "From" shows only API or Editor; the Home Copilot box shows when the Copilot is off.

### Backend reliability
Fixed: finalisation, SQLite WAL and busy timeout, publish's session, cron claim, pipe writes, unbounded dicts,
budget reads, presence, recording cap, loop-lag instrumentation. Partial: blocking calls (`Workspace.revision()`'s
file walk and `ws.list()` still on the loop); the run cap is per organisation, not per process. The CI stall's cause
is still not found; the watchdog and `LoopLagMonitor` will capture it next time.

- **H** Hung local model pins a run for ever (theme 1).
- **M** Framework workers: 600 s idle limit contradicts "never cut off"; tool calls don't pause it; a hung worker is
  never killed (`adapters/crewai/__init__.py:287,444`).
- **M, fixed** Non-ASCII event sizes (above).
- **M** Cron's `_passing` releases the claim for any non-domain exception, so a deterministic failure retries every
  15 s for ever (`services/triggers.py:376`).
- **M–L** Copilot Accept writes and commits files before the workflow save; a failed save leaves them
  (`api/v1/copilot.py:625`).
- **L** A cancelled flock wait leaks the lock (`workspace/locks.py:66`); a dead presence poller leaves zombie streams.
- Helm liveness still probes the thread-pool `/healthz` (`infra/helm/agentcanvas/templates/api.yaml:63`), not
  `/livez`.

### Performance and scalability
Fixed: blob-free lists, budget read, membership index, presence fan-in, ELK worker, run cap default, cron
concurrency, run-row caps. Partial: versions paging exists but no caller uses it; `GET /runs/{id}/trace` still loads
the whole row; a stream on the wrong replica falls back to 3 s polling for the rest of the run. Deferred: lazy
per-project secret loading (every replica polls every project's secret version every 10 s).

- **M** The auth cache skips Matura sign-ins, the mode this app runs in: ~5–6 queries per request
  (`api/deps.py:164`, `services/matura.py:568`).
- **M** `GET /projects/{id}/live` window-scans every run of the project on each Home and Live load
  (`services/live.py:147`).
- **M–L** Every tab polls `/inbox` every 5 s, and the route loads up to 100 full drafts for step labels.
- **L** Model health holds a DB connection through a 5 s probe, without single-flight; any watched write clears the
  whole auth cache; some project caches are never evicted; Home pages 10,000 workflows client-side.

### Security and multi-tenancy
Fixed: hosted allow-list, sandbox `/tmp` and sweep (in code, untested), metadata guards for OpenAI-SDK and Ollama
clients, MCP/callbacks/OAuth/trace export, share quotas, CEL limits, health-check token, secret-key refusal,
webhook signatures. Partial: other providers get a literal-only metadata check; error echo remains in two places;
share spend is bounded only through the rate; uvicorn's access log still records `/s/<token>`. Declared, not done:
RLS in OIDC mode (L2), memory namespace per project (L3). Checked sound: the 15 s auth cache, `/live`, the
use-project-model routes, Copilot accept, `/readyz?verbose`, doctor, exported web API tools.

- **M** Shared sandbox residue outside `/tmp`: `/dev/shm`, `/dev/mqueue`, SysV IPC survive the sweep.
- **M–L** Test connection takes any `base_url`, echoes 300 characters of the error (an internal service's response
  body, outside the hosted edition), isn't counted against spending caps and isn't rate-limited
  (`api/v1/model_choices.py:274`).
- **L** Sandboxed code can SIGTERM the shared service (same uid as PID 1); decimal and DNS forms of metadata
  addresses pass the literal check; a server variable's key goes to whatever address a builder saves; `backup.sh`
  writes world-readable dumps; the Helm backup CronJob loads the whole app secret.

### Operations and developer experience
Fixed: settings warnings, doctor, FRAMEWORKS, Docker backups, readyz, nginx re-resolve (in code), Helm HPA,
ServiceMonitor and PrometheusRule (all render), CI xdist and lint, frameworks image layer, docs. The concurrent
index migration is correct. Not fixed: per-provider model metrics and a server-wide default model-call timeout.

- **H, fixed** Matura backups without workspaces (above).
- **M** A Helm release named `agentcanvas` gets 32 false unknown-setting warnings from Kubernetes service links.
- **M** The Matura stack has no `doctor` or `dumps` make target; CI never renders the new Helm templates.
- **L–M** The doctor's sign-in WARN is a false alarm when the JWKS URL is set (the issuer is the browser's address).
- **L** ServiceMonitor plus pod annotations scrape twice; backup image not pinned by digest; wrong deployment name in
  `operations.md`; `make test-api` still serial.

### Copilot and framework exports
Fixed: invalid tool-call retries, context budget and slim pack (for windows of 32k and up), paging, merged system
messages, streaming, timeouts, lease renewal, review UI, portability through the validator, P010/P011, generators
refusing invalid workflows. Partial: accept atomicity; evals still structural, and `project_model()` passes no key.

- **H, fixed** CrewAI/ADK/Mastra P009 (above).
- **M** `use_project_model` isn't resolved on the Agent Spec export, the three single-agent endpoints (incl. the
  Managed Agents bundle) or the Copilot's `export_plan` (`api/v1/designs.py:92`, `api/v1/workflows.py:353`).
- **M** Ollama gets a 32k budget it doesn't serve (no `num_ctx`); silent truncation. Windows of 16k or less can't
  fit the fixed prompt; say so up front.
- **M** The Copilot can change a following block's model with no effect (the flag stays); the guide doesn't mention
  the flag.
- **M–L** The Deep Agents engine got none of the hardening; `code_help` and `ask_runs` have no timeout.

## Product bets (from the reviewers' top-3 lists)
- **Close the loop after publishing**: a success state with Share / Schedule / See it on Live, deep links into the
  Publish drawer (`?publish=triggers`), on/off toggles on Live.
- **Evaluation as a project-level page from Runs**: failed run → dataset → compare. Still the hidden differentiator.
- **A per-call disposable sandbox** (fresh uid or user namespace, private IPC) instead of sweeping a shared one.
- **One place per framework for export facts** (reaches models over the OpenAI API, keeps backups, keeps the time
  limit), read by both the validator and the packagers: P009's regression came from the two disagreeing.
