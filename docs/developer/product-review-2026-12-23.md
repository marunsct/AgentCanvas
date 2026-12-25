# AgentCanvas product review — 2026-12-23

Seven parallel reviews (Fable 5.2), each from one angle: UI/UX, product flow and features, backend reliability,
performance and scalability, security and multi-tenancy, operations and developer experience, Copilot and framework
exports. All read the code and docs; nothing was changed. The Copilot/exports review also fuzzed the code generators,
and the reliability review timed `safe_regex`. Paths are under `apps/api/agentcanvas/` or `apps/web/src/` unless
written in full.

**Checked by hand after the reviews** (the claims everything else leans on): the missing-key path (`adapters/langchain/
nodes.py:403`), run finalisation (`runtime/runner.py:1019`), the sandbox sweep (`sandbox/service.py:304`), the stale
help text (`validation/help.json:333`), SQLite pragmas (`db/session.py:118`), `invalid_tool_calls` (unused anywhere),
autosave failures (`editor/store.ts:196`), `bedrock:` in the hosted edition (`nodes.py:415`, `cloudmodels.py:26`),
`portability()` (`registry/adapters.py:91`) and the missing `membership(user_id)` index. All hold.

## Overall verdict

The control plane is mature: tenant isolation, roles, tokens, links, CSP, run finalisation, conflict handling and
observability are better than most products at this stage, and the security review found no cross-tenant path. The
weak spots are where the product meets the outside world:

1. **Models.** Nothing tells a user that a model cannot answer — no key, a dead local server — until a run fails,
   and then the error says the wrong thing. This is the most likely first-session failure (it is what happened on
   this machine) and it shows up in every review.
2. **Weak local models.** The Copilot assumes a large-context, well-behaved model; on a local 35B it can end turns
   silently or overflow.
3. **Scale-out.** Runs execute on the API's single event loop with no default concurrency cap; several synchronous
   calls can freeze that loop.
4. **Discovery and distribution.** Rich features (evaluation, publishing, triggers) sit in side panels; there are no
   tagged releases or prebuilt images.

## Top 12, in the order I'd do them

| # | What | Why | Effort |
|---|---|---|---|
| 1 | **Missing key = clear error and a validation warning.** In `chat_model_args`, raise "model X needs ANTHROPIC_API_KEY: add it in Settings › Secrets" when the key is nowhere; add a W-code like W028 for every keyed provider; check it in the publish checklist and at trigger creation. | Today an Anthropic block with no key fails with "AnthropicConnectionError: Connection error." and a hint about local servers (`nodes.py:403`, `help.json` `connect(ion)? error`). | S |
| 2 | **One "is this model ready?" signal everywhere**: status on Home, Settings › Models and the model block (answering / not reachable / no key), a cached background probe, "Test connection" on the block; the canvas model picker and Playground use the "set up here" list like Settings and Copilot already do. | A dead `host.docker.internal:2001` or a keyless default is silent today (`HomePage.tsx`, `inspector/widgets.tsx:97`, `PlaygroundPage.tsx:113`). | M |
| 3 | **"Project default" as a model value, plus a bulk switch.** Blocks reference the project model instead of copying it; offer "switch all model blocks" when the default changes. | Blocks copy the model at creation (`canvas/Canvas.tsx:389`, `with_default_model`), so changing provider strands every workflow — this is what had to be scripted by hand on this machine. | M |
| 4 | **Stop dropping edits on transient save failures.** Only 4xx is a refusal; on network errors and 5xx keep the batch, show "Not saved — retrying", back off. | `editor/store.ts:196`: any non-409 failure discards the batch as "Edit rejected". The only data-loss bug found. | M |
| 5 | **Fix the stale help and raw errors.** "Open Model (home page)" and "Workspace → Secrets" moved to Settings; give `Help` a link; apply `runErrorHelp` in Playground, Runs and History; show a failed run's error when opened from Runs. | `help.json:333` and two more; `run/session.ts:71` shows "TypeError: Failed to fetch". | S |
| 6 | **Copilot survives weak local models**: feed `invalid_tool_calls` back and retry; error when a reply is empty; budget the context by model size with a slim knowledge pack; page `get_workflow`; give `propose_changes` a real JSON schema; merge the two system messages; stream and add a per-call timeout. | Malformed tool JSON ends the turn silently (`adapters/langchain/models.py:83`, `copilot/service.py:268`); the pack alone is ~17–20k tokens. | M |
| 7 | **Take blocking calls off the event loop**: timeouts and `to_thread` for `_git` (`workspace/store.py:247`) and `ruff_format` (`adapters/langchain/codegen.py:104`); worker pipe writes through a writer thread (`adapters/langchain/parts.py:152`, `adapters/crewai/__init__.py:467`); the workspace `revision()` walk off the loop (`workspace/store.py:182`). | Any one can freeze every request; top candidates for the CI stall; the file walk hurts on NFS in Helm. | S–M |
| 8 | **Run finalisation can't be skipped**: `aclose()` in its own try before `_finish` (`runtime/runner.py:1019`). | A cleanup exception leaves the run "running" until the orphan sweep re-runs it. | S |
| 9 | **Hosted-edition security**: allow-list providers in `public_only_args` (a `bedrock:` model runs on the operator's AWS identity); make the sandbox sweep loop until no descendants remain and wipe all of `/tmp` (a backdated file survives to the next tenant); dev-edition model `base_url` and `/server-models` refuse metadata addresses. | H1, H2, M1, M2 of the security review. | S–M |
| 10 | **Shorter path to first success**: Copilot prompt box on Home; templates keep and pre-fill their `sample_input`; a form for run input instead of raw JSON; gate templates and the guided build on a working model (skipping setup leaves all 38 templates on Anthropic/OpenAI). | `api/v1/catalog.py:83` vs `without_gallery`; `RunPanel.tsx` "Input (JSON)"; `setup.py` `skip_setup`. | S–M |
| 11 | **A real Publish surface**: a top-bar Publish button opening API / Share / Triggers / Export; friendly scheduler with next/last run; status columns on the workflow list and a Deployments page. | Publishing lives at the bottom of a tab called "Versions" (`release/VersionsPanel.tsx`); cron is a bare text box. | M |
| 12 | **CI and image speed**: pytest-xdist with a database per worker (35 → ~12 min); drop `e2e`/`export` waiting on `api`; framework layers built before `COPY . .` in `Dockerfile.api`; cache Playwright browsers; `retries: 1` in CI. | Slowest feedback loop in the project. | M |

## By angle

### UI and UX
- **Viewers get edit controls that fail on use** — the config form is never read-only, Delete/Run tests/Record shown
  to viewers, Undo/Redo always enabled (`inspector/ConfigForm.tsx:38`, `Inspector.tsx:106`, `release/TestsPanel.tsx:36`,
  `editor/EditorPage.tsx:165`). S.
- **Stale lists**: Runs never refreshes a "running" row (no polling, focus refetch off); saving a secret doesn't
  invalidate the model lists, so a model still reads "not set up" (`runs/RunsPage.tsx:49`,
  `settings/SecretsSettings.tsx:18`). S.
- **Naming drift**: "▶ Test" opens "Run" headed "Test run" next to "Tests"; blocks are also widgets, nodes and steps
  on one screen (`canvas/Palette.tsx:73`). S.
- **Accessibility**: clickable `<tr>` rows unreachable by keyboard (`run/RunHistory.tsx:34`, `app/AuditPage.tsx:97`);
  `role="tab"` without tabpanels or arrow keys. S.
- **Feedback gaps**: no "Stopping…", no success notice on Save version/Restore, Copilot input disabled while it
  answers, four `window.confirm` left (one removes a release gate). S each.
- Good: consistent loading/error/empty states, focus-trapping dialogs, token-based themes, phone layouts.

### Product flow and features
- Template cards create on click with no preview of what they need (tools, knowledge, approvals).
- The guided build teaches state channels first; the first result comes at step 5 (`tutor/steps.ts`).
- No project-wide view of what is live (deployments, schedules, webhooks, share links); the workflow list shows
  5 per page with no status, folders or trash.
- Evaluation (LangSmith-level depth) is reachable only from inside a workflow; failed run → dataset → experiment
  takes many steps.
- Knowledge vs Memory overlap: the RAG template is documented against a memory space.
- Hard-to-find features: Playground → workflow, importers (n8n/Flowise/Langflow/Agent Builder), dry run, pins and
  mocks, time travel, backup models, answer cache, red team, release gates, Share as app/widget, MCP/A2A serving.
- Outside the app: no tagged release, no prebuilt image or one-line `docker run`, no hosted demo; licence direction
  still open. Comparable products all have these.

### Backend reliability
- Missing key and finalisation: top-12 #1 and #8.
- **SQLite runs with defaults** — no WAL, 5 s busy timeout, a dozen background writers (`db/session.py:118`). Set
  `journal_mode=WAL`, `busy_timeout=15000`, `synchronous=NORMAL`. S.
- **Publish holds its DB session while test cases run** (up to 120 s each) (`api/v1/deployments.py:186`). Commit
  first. S.
- **A schedule firing is lost** if the start fails after the claim commits (`services/triggers.py:413`). Release the
  claim on transient failure. M. SUSPECTED.
- Small unbounded dicts: presence wake events, workspace locks, OAuth locks. S.
- Sound: thread claims, interrupt decisions, SSE keepalives, background loops all guarded.

### The 3-minute CI stall — what to look for next
Not found yet; the watchdog's next report should decide it.
1. **The probes can't tell a blocked loop from a full thread pool**: `/v1/auth/config` and `/healthz` are sync
   handlers (anyio's 40 threads). Add an `async def` probe and have `scripts/e2e-watchdog.sh` hit both.
2. Most likely class: a synchronous child process or pipe write on the loop — `_git`/`ruff_format` without timeouts,
   worker stdin writes (top-12 #7). Fits "total freeze, recovers when the child moves".
3. DB pool exhaustion (15 connections, 30 s timeout) — publish holding sessions; look for `QueuePool limit`.
4. Default executor saturation (6 threads on a 2-core runner) — fits publish, not `/me`.
5. Synchronous stdout logging blocked by an undrained pipe (`log.py:43`). Low.
Watchdog improvements: log when the API recovers (stall length), emit a `::warning::`, upload the file, `py-spy
--native`, and add an event-loop-lag gauge in the app itself so production can see it too.

### Performance and scalability
- **Runs execute in the API process on one event loop, no default cap** (`settings.py:187` `max_concurrent_runs=0`,
  single uvicorn process, Helm 2 × 500m CPU, no HPA). ~100 streaming runs per 2 pods saturate the loop, fail
  liveness, and the hand-over doubles the other pod's load. Ship a default cap and an HPA; long term, run workers. S/L.
- **Budgets re-aggregate the month's runs on every model call** (`runtime/runner.py:911`, `workflow_spend`). Cache or
  keep a counter. M.
- **Lists load blobs they don't return**: versions list loads every IR with no limit (`services/versions.py:39`);
  workflow list loads `draft_ir` for 201 rows; `GET /runs/{id}` loads events and recording (`api/v1/runs.py:378`).
  Use `load_only`/`LIGHT_RUN`, paginate. S.
- **Auth costs ~8–10 queries per request; `membership(user_id)` has no index** (`api/deps.py:84`,
  `db/repositories.py:131`). Add the index; cache identity 15–30 s. S+M.
- Presence polls the DB every 2 s per open editor; live run events exist only on the replica running them (no
  reconnect in `run/session.ts:79`); all projects' secrets decrypted into every replica and polled every 10 s;
  workspace git writes locked per process only on a shared volume; cron starts due runs one by one; run rows hold
  events/recording with no size cap (~5 GB/day at 100k runs/day).
- Frontend is in good shape (all pages lazy, ELK lazy, ~294 kB entry). Fix `useRun()` without a selector re-rendering
  the Run panel per token, and run ELK in a worker for big graphs.

### Security and multi-tenancy
No critical finding; no IDOR, authz bypass, XSS or weak token.
- **H1** `bedrock:`/`anthropic_bedrock:`/`huggingface:` pass the hosted gate and use the operator's cloud identity
  (`nodes.py:415`; only `bedrock_converse` is checked). S.
- **H2** Shared sandbox: one-pass process sweep can be outrun by a forking script; `mcp_child.py` is dumpable with
  connector secrets in its environment (`sandbox/service.py:304`). M.
- **M1** Sandbox `/tmp` clean-up skips files with a backdated mtime. S.
- **M2/M3** Dev edition (the shipped default for compose.prod and Helm): model `base_url`, `/server-models`, remote
  MCP, callbacks and OAuth discovery don't refuse metadata addresses; error text reflects up to 300 chars. M.
- **M4/M5** Share-link visitors can fill the project's 1 GB file quota in minutes and use the deployment's whole
  rate/spend budget. S–M.
- **M6** CEL conditions have no time/step limit (0.97 s at nesting depth 3, ~40× per level). M.
- Low: sandbox token visible to scripts via the compose healthcheck's environment; RLS narrows only in Matura mode;
  memory namespaced by org not project; default secret key accepted when `AGENTCANVAS_ENV` unset with real sign-in;
  IP allow-list skipped on three public paths; share token in logs on 401/403; non-ASCII webhook signature → 500.

### Operations and developer experience
- Strong already: request ids in logs, Prometheus metrics and alerts, advisory-locked migrations, startup refusal of
  unsafe prod config, backup/restore tested in CI.
- **Model endpoints**: no per-provider metric, no probe, suspected no default model-call timeout (a hung local
  server holds the run). M.
- **Settings that fail silently**: misspelt `AGENTCANVAS_*` ignored (`extra="ignore"`); ~20 variables read straight
  from `os.environ`; SMTP without `smtp_from` disables e-mail silently; `FRAMEWORKS` in `.env.local` overridden by
  the Makefile; no log-level setting. Add a startup did-you-mean warning and a `python -m agentcanvas.doctor`
  preflight. M.
- **Backups** cover compose.prod only; nothing for `make docker-up` users or Helm; no dump before auto-migrate. M.
- Health: compose never calls `/readyz`; `/readyz` skips sandbox and volume; nginx may hold stale API IPs after a
  config-only recreate. S.
- Docs drift: run-locally says three containers (it's six); `.PHONY` incomplete; no `docker-matura-logs`.
- Helm: no HPA, ServiceMonitor or PrometheusRule templates. S.

### Copilot and framework exports
- **Exports: no code injection found.** 22 fields × 9 hostile strings × 10 generators, plus 784 LangGraph generations
  from mutated templates: all parsed clean.
- **A1** "N of 9 frameworks can run this" checks top-level block types only (`registry/adapters.py:91`);
  `mixed_team` is claimed portable everywhere but fails on all 9. Compute it by validating a swapped-framework copy. S.
- **A2** Bedrock/Azure/Vertex models export to `http://localhost:8000/v1` for flow frameworks with no error
  (`adapters/openai_agents/packager.py:50`). S.
- **A3** Structured output with `anyOf`/`$ref` silently dropped on Pydantic AI and Strands (`adapters/flowgen.py:180`). S.
- **A4** Lost features (backup models, cache, budgets, model timeout) appear only in GAPS.md inside the zip; make
  them validator warnings. S–M.
- **A5** The 7 "flow" frameworks vendor AgentCanvas's own orchestration; say so in the picker. S.
- Copilot accept is not atomic: a 409 on the file write leaves the canvas half-changed and the proposal stuck
  (`copilot/copilot.ts:306`). One server-side accept. M.
- Review UI: `UpdateMeta` labelled "Change the layout" when it renames or switches framework; no before/after on
  settings; partial accept can save an invalid workflow (`copilot/review.ts:36`). M.
- Evals check structure only; `make copilot-evals` defaults to `ollama:qwen3` and falls back to the demo Copilot.

## Product bets (beyond fixes)
1. **Model readiness as a first-class concept** (top-12 #1–3, #5).
2. **Five-minute first success** (#10, Copilot on Home, guided build that runs in 60 seconds).
3. **A real Publish surface and project-wide "what's live" view** (#11).
4. **A short evaluation loop**: failed run → dataset → draft-vs-live comparison, from Runs and the top bar — the
   differentiator against n8n and Flowise, currently hidden.
5. **Distribution**: tagged releases, prebuilt images, `docker run` quick start, hosted demo, settled licence.
