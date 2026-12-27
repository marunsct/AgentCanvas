/* Every API operation as a method of AgentCanvasClient. Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_clients.py (make clients). Do not edit. */
import { BaseClient, type CallOptions, type EventStream, type KeyedOptions } from "./runtime.ts";
import type * as S from "./schema.ts";

export const VERSION = "0.32.3";

/** The AgentCanvas API: one method per operation (see the README for the options and conventions). */
export class AgentCanvasClient extends BaseClient {
  /**
   * A2A Card (`GET /v1/deployments/{dep_id}/a2a/.well-known/agent-card.json`).
   *
   * The deployment's A2A agent card. Public, as A2A clients read it before they authenticate: it names the
   * workflow and its input fields; running it needs the key. Cached as A2A 1.0 section 8.6 asks; its shape depends
   * on `A2A-Version`, so caches keep one per version.
   */
  a2aCard(depId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("GET", "/v1/deployments/{dep_id}/a2a/.well-known/agent-card.json", { ...options, path: { dep_id: depId } });
  }

  /**
   * A2A Card (`GET /v1/deployments/{dep_id}/a2a/.well-known/agent.json`).
   *
   * The deployment's A2A agent card. Public, as A2A clients read it before they authenticate: it names the
   * workflow and its input fields; running it needs the key. Cached as A2A 1.0 section 8.6 asks; its shape depends
   * on `A2A-Version`, so caches keep one per version.
   */
  a2aCardAgentJson(depId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("GET", "/v1/deployments/{dep_id}/a2a/.well-known/agent.json", { ...options, path: { dep_id: depId } });
  }

  /**
   * A2A Endpoint (`POST /v1/deployments/{dep_id}/a2a`).
   *
   * The deployment as an A2A agent (JSON-RPC): A2A 1.0's methods (`SendMessage`, `GetTask`, …) and 0.3's
   * (`message/send`, `tasks/get`), told apart by name as the reference SDK does.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  a2aEndpoint(depId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("POST", "/v1/deployments/{dep_id}/a2a", { ...options, path: { dep_id: depId }, holdMs: 330000 });
  }

  /**
   * Abort Rollout (`POST /v1/deployments/{dep_id}/rollout/abort`).
   *
   * Stop the rollout: new conversations get the live version again (it never stopped serving), and shadow runs
   * stop. Conversations that began on the candidate continue on the live version when it can resume them. A pending
   * rollout's release request is withdrawn with it.
   */
  abortRollout(depId: string, body?: S.AbortIn | null, options: CallOptions = {}): Promise<S.RolloutOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/rollout/abort", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Accept Invitation (`POST /v1/me/invitations/{org_id}/accept`).
   *
   * Join the organisation; it becomes your default.
   */
  acceptInvitation(orgId: string, options: CallOptions = {}): Promise<null> {
    return this.request("POST", "/v1/me/invitations/{org_id}/accept", { ...options, path: { org_id: orgId } });
  }

  /**
   * Accept Proposal (`POST /v1/workflows/{wf_id}/copilot/proposals/{proposal_id}/accept`).
   *
   * Accept a proposal, or the ticked part of it, all or nothing: the kept changes are applied to the draft the
   * editor has (`If-Match`), its tests and notes saved, its triggers made (switched off), its workspace files
   * written and the proposal marked accepted, or none of it happens. Refused (409) when the draft or a file changed
   * since in a way the proposal no longer fits; refused (422) when leaving changes out would break the
   * workflow (a step without the field it writes, a wire without its step).
   */
  acceptProposal(wfId: string, proposalId: string, body: S.AcceptIn, options: CallOptions & { ifMatch?: string | null } = {}): Promise<S.AcceptOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/copilot/proposals/{proposal_id}/accept", { ...options, path: { wf_id: wfId, proposal_id: proposalId }, headers: { ...options.headers, "If-Match": options.ifMatch }, body, bodyKind: "json" });
  }

  /** Add Examples (`POST /v1/datasets/{ds_id}/examples`). */
  addExamples(dsId: string, body: S.ExamplesIn, options: KeyedOptions = {}): Promise<S.DatasetDetail> {
    return this.request("POST", "/v1/datasets/{ds_id}/examples", { ...options, path: { ds_id: dsId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Add Gallery Item (`POST /v1/org/gallery`).
   *
   * Add a pack to the organisation's gallery, made from one of its workflows or uploaded; everyone in the
   * organisation may then import it. A name and version are added once (remove the old one to replace it).
   */
  addGalleryItem(body: S.GalleryAddIn, options: KeyedOptions & { query?: { workflow_id?: string | null } } = {}): Promise<S.GalleryEntry> {
    return this.request("POST", "/v1/org/gallery", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Add Items (`POST /v1/annotation-queues/{aq_id}/items`).
   *
   * Add runs of the queue's workflow by hand (runs already in the queue are skipped).
   */
  addItems(aqId: string, body: S.ItemsIn, options: KeyedOptions = {}): Promise<S.ItemOut[]> {
    return this.request("POST", "/v1/annotation-queues/{aq_id}/items", { ...options, path: { aq_id: aqId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Add Online (`POST /v1/deployments/{dep_id}/online-evaluators`).
   *
   * Score a sample of this deployment's finished runs with one of the workflow's evaluators.
   */
  addOnline(depId: string, body: S.OnlineIn, options: KeyedOptions = {}): Promise<S.OnlineOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/online-evaluators", { ...options, path: { dep_id: depId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Add Prompt Version (`POST /v1/projects/{project_id}/prompts/{prompt_name}/versions`).
   *
   * Save the prompt's next version (409 when its text is the newest version's), moving `labels` to it. Drafts
   * whose blocks follow 'latest' or a moved label use it in their next test run; published versions do not change.
   */
  addPromptVersion(projectId: string, promptName: string, body: S.PromptVersionIn, options: KeyedOptions = {}): Promise<S.PromptVersionOut> {
    return this.request("POST", "/v1/projects/{project_id}/prompts/{prompt_name}/versions", { ...options, path: { project_id: projectId, prompt_name: promptName }, body, bodyKind: "json", keyed: true });
  }

  /** Add Runs (`POST /v1/datasets/{ds_id}/examples/from-runs`). */
  addRuns(dsId: string, body: S.FromRunsIn, options: KeyedOptions = {}): Promise<S.DatasetDetail> {
    return this.request("POST", "/v1/datasets/{ds_id}/examples/from-runs", { ...options, path: { ds_id: dsId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Add Sitemap (`POST /v1/knowledge/{kb_id}/documents/sitemap`).
   *
   * Add every page of a sitemap (up to 500, on the sitemap's own host) and keep following it: a re-crawl adds
   * its new pages and removes the ones that left it. Private and internal addresses are refused.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  addSitemap(kbId: string, body: S.SitemapIn, options: KeyedOptions = {}): Promise<S.RecrawlResult> {
    return this.request("POST", "/v1/knowledge/{kb_id}/documents/sitemap", { ...options, path: { kb_id: kbId }, body, bodyKind: "json", keyed: true, holdMs: 900000 });
  }

  /**
   * Add Test Case (`POST /v1/workflows/{wf_id}/test-cases`).
   *
   * Save an input and what the run must produce (typically from a finished run: "Save as test case").
   */
  addTestCase(wfId: string, body: S.TestCaseIn, options: KeyedOptions = {}): Promise<S.TestCaseOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/test-cases", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true });
  }

  /** Add Test Cases (`POST /v1/datasets/{ds_id}/examples/from-test-cases`). */
  addTestCases(dsId: string, body: S.FromTestCasesIn, options: KeyedOptions = {}): Promise<S.DatasetDetail> {
    return this.request("POST", "/v1/datasets/{ds_id}/examples/from-test-cases", { ...options, path: { ds_id: dsId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Add Text (`POST /v1/knowledge/{kb_id}/documents/text`).
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  addText(kbId: string, body: S.TextIn, options: KeyedOptions = {}): Promise<S.DocumentOut> {
    return this.request("POST", "/v1/knowledge/{kb_id}/documents/text", { ...options, path: { kb_id: kbId }, body, bodyKind: "json", keyed: true, holdMs: 330000 });
  }

  /**
   * Add Url (`POST /v1/knowledge/{kb_id}/documents/url`).
   *
   * Add a public web page or document by its address (private and internal addresses are refused).
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  addUrl(kbId: string, body: S.UrlIn, options: KeyedOptions = {}): Promise<S.DocumentOut> {
    return this.request("POST", "/v1/knowledge/{kb_id}/documents/url", { ...options, path: { kb_id: kbId }, body, bodyKind: "json", keyed: true, holdMs: 330000 });
  }

  /**
   * Advance Rollout (`POST /v1/deployments/{dep_id}/rollout/advance`).
   *
   * Move a canary to its next step; at its last step (and for a shadow rollout) complete it: the candidate is
   * released to the deployment and serves everyone (the quick checks run once more; a rollout an environment's
   * approvers approved is released with their approvals).
   */
  advanceRollout(depId: string, body?: S.AdvanceIn | null, options: CallOptions = {}): Promise<S.RolloutOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/rollout/advance", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Agent Code (`GET /v1/workflows/{wf_id}/agents/{node_id}/code`).
   *
   * An Agent block as a native agent for `framework` (default: the block's engine): the code that runs, with the
   * project's model where the block's model follows it (as the export).
   */
  agentCode(wfId: string, nodeId: string, options: CallOptions & { query?: { framework?: string | null } } = {}): Promise<S.AgentCodeOut> {
    return this.request("GET", "/v1/workflows/{wf_id}/agents/{node_id}/code", { ...options, path: { wf_id: wfId, node_id: nodeId } });
  }

  /** Agent Code File (`GET /v1/workflows/{wf_id}/agents/{node_id}/code.py`). */
  agentCodeFile(wfId: string, nodeId: string, options: CallOptions & { query?: { framework?: string | null } } = {}): Promise<string> {
    return this.request("GET", "/v1/workflows/{wf_id}/agents/{node_id}/code.py", { ...options, path: { wf_id: wfId, node_id: nodeId } });
  }

  /**
   * Agent Export (`GET /v1/workflows/{wf_id}/agents/{node_id}/export.zip`).
   *
   * One Agent block as a native project for its framework: runner, pinned packages, README and tests; for Claude
   * Managed Agents, the files `ant apply` reads with a session runner, `make doctor` and tests.
   */
  agentExport(wfId: string, nodeId: string, options: CallOptions & { query?: { framework?: string | null } } = {}): Promise<null> {
    return this.request("GET", "/v1/workflows/{wf_id}/agents/{node_id}/export.zip", { ...options, path: { wf_id: wfId, node_id: nodeId } });
  }

  /**
   * Annotate (`POST /v1/annotation-items/{item_id}/annotations`).
   *
   * Score the run on every rubric criterion, with a comment; optionally add it, with a corrected reference, to
   * one of the workflow's datasets (a new dataset version) in the same step.
   */
  annotate(itemId: string, body: S.AnnotateIn, options: CallOptions = {}): Promise<S.ItemDetail> {
    return this.request("POST", "/v1/annotation-items/{item_id}/annotations", { ...options, path: { item_id: itemId }, body, bodyKind: "json" });
  }

  /**
   * Api Ag Ui (`POST /v1/deployments/{dep_id}/ag-ui`).
   *
   * Run the published version for an AG-UI client (CopilotKit and others): the request is a `RunAgentInput`, the
   * answer a stream of AG-UI 1.0 events (SSE). A new `threadId` starts a conversation, a known one continues it;
   * `resume` entries and tool messages answer what the last run waits for.
   *
   * Answers its server-sent events as they come.
   */
  apiAgUi(depId: string, body: S.RunAgentInput, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("POST", "/v1/deployments/{dep_id}/ag-ui", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Api Erase End User (`POST /v1/deployments/{dep_id}/end-users/erase`).
   *
   * Erase one of your end users (GDPR Art. 17), by the `user_id` you sent with their runs: their conversations on
   * this deployment (with feedback), long-term memories and the files their runs used. Answers the counts; an
   * end user with nothing left answers zeros. A person signed in with OAuth erases their own.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  apiEraseEndUser(depId: string, body: S.ApiEndUserIn, options: CallOptions = {}): Promise<S.ErasedEndUserOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/end-users/erase", { ...options, path: { dep_id: depId }, body, bodyKind: "json", holdMs: 900000 });
  }

  /**
   * Api Export End User (`POST /v1/deployments/{dep_id}/end-users/export`).
   *
   * One of your end users' data as JSON (GDPR Art. 15 and 20), by the `user_id` you sent with their runs: their
   * conversations on this deployment with each run's input, answer and steps, long-term memories and the files their
   * runs used (names and sizes). A person signed in with OAuth exports their own.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  apiExportEndUser(depId: string, body: S.ApiEndUserIn, options: CallOptions = {}): Promise<unknown> {
    return this.request("POST", "/v1/deployments/{dep_id}/end-users/export", { ...options, path: { dep_id: depId }, body, bodyKind: "json", holdMs: 900000 });
  }

  /**
   * Api Feedback (`POST /v1/deployments/{dep_id}/runs/{run_id}/feedback`).
   *
   * Your end user's thumbs up or down on a run's answer (a later rating replaces the earlier one). A thumbs-down
   * puts the run in the annotation queues that ask for them.
   */
  apiFeedback(depId: string, runId: string, body: S.FeedbackIn, options: CallOptions = {}): Promise<null> {
    return this.request("POST", "/v1/deployments/{dep_id}/runs/{run_id}/feedback", { ...options, path: { dep_id: depId, run_id: runId }, body, bodyKind: "json" });
  }

  /**
   * Api Resume (`POST /v1/deployments/{dep_id}/threads/{thread_id}/resume`).
   *
   * Answer a pending interrupt (approval, input) of a conversation this deployment started (signed in: one of
   * your own).
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  apiResume(depId: string, threadId: string, body: S.ApiResumeIn, options: KeyedOptions = {}): Promise<S.ApiResult> {
    return this.request("POST", "/v1/deployments/{dep_id}/threads/{thread_id}/resume", { ...options, path: { dep_id: depId, thread_id: threadId }, body, bodyKind: "json", keyed: true, holdMs: 330000 });
  }

  /**
   * Api Run Cancel (`POST /v1/deployments/{dep_id}/runs/{run_id}/cancel`).
   *
   * Stop a run of this deployment, wherever it runs. A run that already ended answers `cancelled: false`.
   */
  apiRunCancel(depId: string, runId: string, options: CallOptions = {}): Promise<S.CancelOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/runs/{run_id}/cancel", { ...options, path: { dep_id: depId, run_id: runId } });
  }

  /**
   * Api Run Get (`GET /v1/deployments/{dep_id}/runs/{run_id}`).
   *
   * A run of this deployment: `running` while it works (or waits for a run slot), then its output, the pauses it
   * waits for, or its error. A paused run stays `interrupted`; once its pause is answered, `continued_as` names the
   * run that went on: read that one for the final output. Any server answers; a run another deployment made (or,
   * signed in, another person) is not found.
   */
  apiRunGet(depId: string, runId: string, options: CallOptions = {}): Promise<S.ApiResult> {
    return this.request("GET", "/v1/deployments/{dep_id}/runs/{run_id}", { ...options, path: { dep_id: depId, run_id: runId } });
  }

  /**
   * Api Run Start (`POST /v1/deployments/{dep_id}/runs`).
   *
   * Start a run of the published version and answer at once (202, `status: running`): read its result later with
   * `GET .../runs/{run_id}` (its address is in `Location`), from any server.
   */
  apiRunStart(depId: string, body: S.ApiRunIn, options: KeyedOptions = {}): Promise<S.ApiResult> {
    return this.request("POST", "/v1/deployments/{dep_id}/runs", { ...options, path: { dep_id: depId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Api Run Stream (`POST /v1/deployments/{dep_id}/runs/stream`).
   *
   * Run the published version, streaming canonical events (SSE); RUN_FINISHED carries `generated_by`. When a
   * safety block or an organisation output guard checks the answer, only the steps and the checked outcome stream
   * (no text, state or tool calls written before the check).
   *
   * Answers its server-sent events as they come.
   */
  apiRunStream(depId: string, body: S.ApiRunIn, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("POST", "/v1/deployments/{dep_id}/runs/stream", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Api Run Wait (`POST /v1/deployments/{dep_id}/runs/wait`).
   *
   * Run the published version and return its final state (or its pending interrupts). After 5 minutes it answers
   * `status: running`; the result is then read with `GET .../runs/{run_id}`.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  apiRunWait(depId: string, body: S.ApiRunIn, options: KeyedOptions = {}): Promise<S.ApiResult> {
    return this.request("POST", "/v1/deployments/{dep_id}/runs/wait", { ...options, path: { dep_id: depId }, body, bodyKind: "json", keyed: true, holdMs: 330000 });
  }

  /**
   * Api Upload (`POST /v1/deployments/{dep_id}/files`).
   *
   * Upload a file for the workflow's file input, with the deployment's key: the answer is the reference to
   * put in the run's input, instead of sending the bytes inline as base64. Its media types and the size limit are the
   * ones of the file input; only a workflow that has one takes files.
   */
  apiUpload(depId: string, body: FormData, options: CallOptions = {}): Promise<S.FilesFileOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/files", { ...options, path: { dep_id: depId }, body, bodyKind: "multipart" });
  }

  /**
   * App Resume (`POST /v1/apps/{app_id}/threads/{app_thread_id}/resume`).
   *
   * Answer the question one of your runs of this app asks, streaming what follows (SSE). Approvals are not given
   * here: they wait for the people who decide them (Inbox).
   *
   * Answers its server-sent events as they come.
   */
  appResume(appId: string, appThreadId: string, body: S.AppResumeIn, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("POST", "/v1/apps/{app_id}/threads/{app_thread_id}/resume", { ...options, path: { app_id: appId, app_thread_id: appThreadId }, body, bodyKind: "json" });
  }

  /**
   * App Run Stream (`POST /v1/apps/{app_id}/runs/stream`).
   *
   * Run the app: a form's values (`input`), or a chat's message (`message`, `thread_id` to go on with one of your
   * conversations), streaming what you see of it (SSE). The run checks the organisation's policies and holds, its
   * guards, and the deployment's limits, yours included as its end user.
   *
   * Answers its server-sent events as they come.
   */
  appRunStream(appId: string, body: S.AppRunIn, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("POST", "/v1/apps/{app_id}/runs/stream", { ...options, path: { app_id: appId }, body, bodyKind: "json" });
  }

  /**
   * App Upload (`POST /v1/apps/{app_id}/files`).
   *
   * Attach a file to the app's file input: only your own runs of this app may use it (its media types and the
   * size limit are the input's).
   */
  appUpload(appId: string, body: FormData, options: KeyedOptions = {}): Promise<S.FilesFileOut> {
    return this.request("POST", "/v1/apps/{app_id}/files", { ...options, path: { app_id: appId }, body, bodyKind: "multipart", keyed: true });
  }

  /** Apply Commands (`POST /v1/workflows/{wf_id}/commands`). */
  applyCommands(wfId: string, body: S.CommandBatch, options: CallOptions & { ifMatch?: string | null } = {}): Promise<S.CommandResult> {
    return this.request("POST", "/v1/workflows/{wf_id}/commands", { ...options, path: { wf_id: wfId }, headers: { ...options.headers, "If-Match": options.ifMatch }, body, bodyKind: "json" });
  }

  /**
   * Apply Manifest (`POST /v1/projects/{project_id}/manifest/apply`).
   *
   * Do what the plan with `plan_hash` said (409 when planning the same files now gives another plan: plan again
   * and review it). Each change needs its own permission (gates and policies an admin's, datasets and evaluators
   * evaluation's, …): 403 before anything changes. Stops at the first failure, saying what was already done.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  applyManifest(projectId: string, body: S.ManifestApplyIn, options: KeyedOptions = {}): Promise<S.ManifestApplyOut> {
    return this.request("POST", "/v1/projects/{project_id}/manifest/apply", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true, holdMs: 900000 });
  }

  /**
   * Apply Recipe (`POST /v1/projects/{project_id}/recipes/{recipe_key}/apply`).
   *
   * Make what the wizard's answers describe: a workflow, its trigger (switched off: the Go-live checklist turns it
   * on), who hears when it fails, who gets its results, and a saved test with a sample. All of it or nothing.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  applyRecipe(projectId: string, recipeKey: string, body: S.ApplyIn, options: KeyedOptions = {}): Promise<S.RecipeApplied> {
    return this.request("POST", "/v1/projects/{project_id}/recipes/{recipe_key}/apply", { ...options, path: { project_id: projectId, recipe_key: recipeKey }, body, bodyKind: "json", keyed: true, holdMs: 330000 });
  }

  /**
   * Approve Release (`POST /v1/release-requests/{req_id}/approve`).
   *
   * Approve a release (admins, or the roles the environment's rule names; not the requester unless the rule allows
   * it). The last approval needed releases the pinned version, after the quick checks run once more.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  approveRelease(reqId: string, body?: S.DecisionIn | null, options: CallOptions = {}): Promise<S.ApproveOut> {
    return this.request("POST", "/v1/release-requests/{req_id}/approve", { ...options, path: { req_id: reqId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Ask About Runs (`POST /v1/projects/{project_id}/runs/ask`).
   *
   * Ask the Copilot about the project's runs (the Runs page's Ask box): it searches them with `search_runs` only
   * and answers in a few sentences, with the runs it found. Nothing is kept. Counts against the spending caps.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  askAboutRuns(projectId: string, body: S.RunAskIn, options: CallOptions = {}): Promise<S.RunAskOut> {
    return this.request("POST", "/v1/projects/{project_id}/runs/ask", { ...options, path: { project_id: projectId }, body, bodyKind: "json", holdMs: 900000 });
  }

  /**
   * Audit Log (`GET /v1/org/audit`).
   *
   * The organisation's audit log, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`,
   * `Link`).
   */
  auditLog(options: CallOptions & { query?: { action?: string | null; actor_id?: string | null; target?: string | null; before?: number | null; since?: string | null; until?: string | null; limit?: number; cursor?: string | null } } = {}): Promise<S.AuditOut[]> {
    return this.request("GET", "/v1/org/audit", { ...options });
  }

  /** Every item of `auditLog`, a page (`limit` items) at a time. */
  iterAuditLog(options: CallOptions & { query?: { action?: string | null; actor_id?: string | null; target?: string | null; since?: string | null; until?: string | null; limit?: number } } = {}): AsyncGenerator<S.AuditOut> {
    return this.paginate("GET", "/v1/org/audit", { ...options }, false);
  }

  /**
   * Auth Callback (`GET /v1/auth/callback`).
   *
   * Where the identity provider sends the browser back (cookie sessions): the code is exchanged, the ID token
   * checked, and a session started; then on to the page the sign-in started from.
   */
  authCallback(options: CallOptions & { query?: { code?: string | null; state?: string | null; error?: string | null; error_description?: string | null } } = {}): Promise<string | null> {
    return this.request("GET", "/v1/auth/callback", { ...options });
  }

  /**
   * Auth Config (`GET /v1/auth/config`).
   *
   * How the web app signs in: `dev` (no sign-in), `oidc` with the public client details, `matura` (the same,
   * plus the portal and the parameter that signs in to another organisation), or `saml` (cookie sessions: the web app
   * opens `/v1/auth/login`).
   */
  authConfig(options: CallOptions = {}): Promise<S.AuthConfig> {
    return this.request("GET", "/v1/auth/config", { ...options });
  }

  /**
   * Auth Login (`GET /v1/auth/login`).
   *
   * Sign in to the web app (cookie sessions): off to the identity provider (code flow with PKCE), back at
   * `/v1/auth/callback`. `prompt=login` and `acr_values` ask the provider for a fresh, stronger sign-in. In SAML
   * mode: an AuthnRequest instead (`/v1/auth/saml/login`), back at `/v1/auth/saml/acs`.
   */
  authLogin(options: CallOptions & { query?: { return_to?: string; prompt?: "login" | "select_account" | "consent" | null; acr_values?: string | null; step?: boolean } } = {}): Promise<string | null> {
    return this.request("GET", "/v1/auth/login", { ...options });
  }

  /**
   * Auth Logout (`POST /v1/auth/logout`).
   *
   * Sign out of the web app (cookie sessions): this session ends and its cookies are cleared. The answer names the
   * identity provider's sign-out page, when it has one, so the browser signs out there too (SAML: its single logout,
   * with a LogoutRequest). Needs X-CSRF-Token.
   */
  authLogout(options: CallOptions = {}): Promise<S.LogoutOut> {
    return this.request("POST", "/v1/auth/logout", { ...options });
  }

  /**
   * Authorize (`POST /v1/connections/authorize`).
   *
   * Start signing in to an app connector's server: the address to send the browser to.
   */
  authorize(body: S.AuthorizeIn, options: CallOptions = {}): Promise<S.AuthorizeOut> {
    return this.request("POST", "/v1/connections/authorize", { ...options, body, bodyKind: "json" });
  }

  /**
   * Authorize Connector (`POST /v1/connectors/{connector_id}/authorize`).
   *
   * Start signing in to an OAuth connector's provider: the address to send the browser to. It comes back
   * through `POST /connections/callback`.
   */
  authorizeConnector(connectorId: string, body: S.ConnectorConnectIn, options: CallOptions = {}): Promise<S.AuthorizeOut> {
    return this.request("POST", "/v1/connectors/{connector_id}/authorize", { ...options, path: { connector_id: connectorId }, body, bodyKind: "json" });
  }

  /**
   * Backchannel Logout (`POST /v1/auth/backchannel-logout`).
   *
   * The identity provider says someone signed out there (OpenID Connect Back-Channel Logout 1.0): the sessions of
   * that provider session (`sid`), or all of that person's (`sub`), end. Configure
   * `<public URL>/api/v1/auth/backchannel-logout` as the client's back-channel logout URL. Cookie sessions only.
   */
  backchannelLogout(body: URLSearchParams | Record<string, string>, options: CallOptions = {}): Promise<unknown> {
    return this.request("POST", "/v1/auth/backchannel-logout", { ...options, body, bodyKind: "form" });
  }

  /**
   * Backfill Scores (`POST /v1/deployments/{dep_id}/scores/backfill`).
   *
   * Score the deployment's past runs with its online evaluators (one added later, or runs a full backlog left
   * out): the runs are queued, and workers score them like new ones. Asking again queues only what is neither
   * scored nor waiting.
   */
  backfillScores(depId: string, body: S.BackfillIn, options: KeyedOptions = {}): Promise<S.BackfillOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/scores/backfill", { ...options, path: { dep_id: depId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Bridge Export (`GET /v1/workflows/{wf_id}/bridges/{target}/export.zip`).
   *
   * The workflow as a project for `target` (preview): flow.json, a runner, steps.py, README, GAPS.md and tests.
   */
  bridgeExport(wfId: string, target: string, options: CallOptions & { query?: { version?: string | null } } = {}): Promise<null> {
    return this.request("GET", "/v1/workflows/{wf_id}/bridges/{target}/export.zip", { ...options, path: { wf_id: wfId, target: target } });
  }

  /**
   * Browse Connector (`GET /v1/connectors/{connector_id}/browse`).
   *
   * The folders inside the folder `path` (left out: the top level, My Drive for Google Drive), as the organisation's
   * service connection sees them: to pick the folder a knowledge source follows. Admins only, as it is their
   * connection.
   */
  browseConnector(connectorId: string, options: CallOptions & { query?: { path?: string | null; project_id?: string | null } } = {}): Promise<S.FolderOut[]> {
    return this.request("GET", "/v1/connectors/{connector_id}/browse", { ...options, path: { connector_id: connectorId } });
  }

  /**
   * Browse Registry (`GET /v1/mcp-registry`).
   *
   * Remote MCP servers from the MCP registry that an App connector block can use, ten minutes old at most. Each
   * says who published it, where it points and whether the organisation's approved connectors allow it; with the
   * organisation's registry set to `approved`, only those are listed. Nothing is added by listing it.
   */
  browseRegistry(options: CallOptions & { query?: { search?: string; cursor?: string } } = {}): Promise<S.RegistryPage> {
    return this.request("GET", "/v1/mcp-registry", { ...options });
  }

  /**
   * Calibrate Evaluator (`POST /v1/evaluators/{evaluator_id}/calibrate`).
   *
   * Calibrate the evaluator against people (AIQ-08b): score the newest runs people labelled (a queue's criterion,
   * or end users' thumbs) with the evaluator as it is saved, and compare the verdicts: agreement, Cohen's kappa, the
   * confusion counts and the runs they disagreed on most. The result is kept on the evaluator until its settings
   * change (then it is stale). Each run is one judge call, counted against the spending caps.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  calibrateEvaluator(evaluatorId: string, body: S.CalibrateIn, options: CallOptions = {}): Promise<S.EvaluatorOut> {
    return this.request("POST", "/v1/evaluators/{evaluator_id}/calibrate", { ...options, path: { evaluator_id: evaluatorId }, body, bodyKind: "json", holdMs: 900000 });
  }

  /**
   * Callback (`POST /v1/connections/callback`).
   *
   * Finish signing in with what the browser brought back from the authorization server.
   */
  callback(body: S.CallbackIn, options: CallOptions = {}): Promise<S.CallbackOut> {
    return this.request("POST", "/v1/connections/callback", { ...options, body, bodyKind: "json" });
  }

  /**
   * Cancel Batch (`POST /v1/apps/{app_id}/batches/{app_batch_id}/cancel`).
   *
   * Stop one of your bulk runs: no more rows start, and the rows running now stop. Rows waiting for an approval
   * stay in the Inbox.
   */
  cancelBatch(appId: string, appBatchId: string, options: CallOptions = {}): Promise<S.BatchOut> {
    return this.request("POST", "/v1/apps/{app_id}/batches/{app_batch_id}/cancel", { ...options, path: { app_id: appId, app_batch_id: appBatchId } });
  }

  /** Cancel Experiment (`POST /v1/experiments/{exp_id}/cancel`). */
  cancelExperiment(expId: string, options: CallOptions = {}): Promise<S.ExperimentOut> {
    return this.request("POST", "/v1/experiments/{exp_id}/cancel", { ...options, path: { exp_id: expId } });
  }

  /**
   * Cancel Organization Deletion (`DELETE /v1/org/deletion`).
   *
   * Take the deletion back during its grace period: the organisation opens again as it was. Runs the deletion
   * stopped stay stopped.
   */
  cancelOrganizationDeletion(options: CallOptions = {}): Promise<S.DeletionOut> {
    return this.request("DELETE", "/v1/org/deletion", { ...options });
  }

  /**
   * Cancel Project Batch (`POST /v1/batches/{batch_id}/cancel`).
   *
   * Stop a bulk run of the project's apps (whoever started it): no more rows start, and the rows running now
   * stop.
   */
  cancelProjectBatch(batchId: string, options: CallOptions = {}): Promise<S.BatchOut> {
    return this.request("POST", "/v1/batches/{batch_id}/cancel", { ...options, path: { batch_id: batchId } });
  }

  /**
   * Cancel Run (`POST /v1/runs/{run_id}/cancel`).
   *
   * Stop a run. One running on this instance stops now. Requests are spread over the replicas, so the run may be
   * running on another one: it is marked in the database and that instance stops it at its next heartbeat
   * (`pending`, within `AGENTCANVAS_HANDOVER_INTERVAL_S`). A run paused at a Wait step is cancelled at once.
   */
  cancelRun(runId: string, options: KeyedOptions = {}): Promise<{ [key: string]: unknown }> {
    return this.request("POST", "/v1/runs/{run_id}/cancel", { ...options, path: { run_id: runId }, keyed: true });
  }

  /**
   * Chat (`POST /v1/projects/{project_id}/playground/chat`).
   *
   * One answer from the model to the conversation so far (nothing is saved).
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  chat(projectId: string, body: S.ChatIn, options: CallOptions = {}): Promise<S.ChatOut> {
    return this.request("POST", "/v1/projects/{project_id}/playground/chat", { ...options, path: { project_id: projectId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Chat Models (`GET /v1/projects/{project_id}/chat-models`).
   *
   * The chat models set up to answer in this project (judges, simulated users, AI blocks): the organisation's own
   * models among them, and none it does not allow (Settings > Models).
   */
  chatModels(projectId: string, options: CallOptions = {}): Promise<S.ModelOption[]> {
    return this.request("GET", "/v1/projects/{project_id}/chat-models", { ...options, path: { project_id: projectId } });
  }

  /**
   * Chat Stream (`POST /v1/projects/{project_id}/playground/chat/stream`).
   *
   * The answer as it is generated, as server-sent events: `delta` {text} pieces, then `done` {reply, model,
   * usage}, or `error` {message}. Nothing is saved. With `tools` the model answers in whole after its tool calls:
   * a `tool` {name, args, result} event for each call, then the answer as one `delta`.
   *
   * Answers its server-sent events as they come.
   */
  chatStream(projectId: string, body: S.ChatIn, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("POST", "/v1/projects/{project_id}/playground/chat/stream", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /** Check Expression (`POST /v1/expressions/check`). */
  checkExpression(body: S.ExpressionCheck, options: CallOptions = {}): Promise<S.ExpressionResult> {
    return this.request("POST", "/v1/expressions/check", { ...options, body, bodyKind: "json" });
  }

  /**
   * Choose Chat Model (`PUT /v1/workflows/{wf_id}/copilot/model`).
   *
   * Switch the model of the open conversation (PLAN §2.3). It must pass the project's model policies and privacy
   * setting; "New chat" goes back to the project's.
   */
  chooseChatModel(wfId: string, body: S.ChatModelIn, options: CallOptions = {}): Promise<S.ModelInfoOut> {
    return this.request("PUT", "/v1/workflows/{wf_id}/copilot/model", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /**
   * Clear Table Rows (`DELETE /v1/projects/{project_id}/tables/{table_id}/rows`).
   *
   * Remove every row of the table (the table and its columns stay).
   */
  clearTableRows(projectId: string, tableId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/projects/{project_id}/tables/{table_id}/rows", { ...options, path: { project_id: projectId, table_id: tableId } });
  }

  /**
   * Clear Unanswered (`DELETE /v1/knowledge/{kb_id}/unanswered`).
   *
   * Forget the unanswered questions (for example after adding the documents they asked for).
   */
  clearUnanswered(kbId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/knowledge/{kb_id}/unanswered", { ...options, path: { kb_id: kbId } });
  }

  /**
   * Client Metadata (`GET /v1/oauth/client-metadata.json`).
   *
   * AgentCanvas's Client ID Metadata Document: authorization servers that support them fetch it from here (it is
   * this address that is the client id). Public by design; 404 unless the server's public https address is set.
   */
  clientMetadata(options: CallOptions = {}): Promise<{ [key: string]: unknown }> {
    return this.request("GET", "/v1/oauth/client-metadata.json", { ...options });
  }

  /**
   * Code Help (`POST /v1/workflows/{wf_id}/copilot/code`).
   *
   * Copilot help in the code editor: write code from a description, explain it, or fix it. The answer is a
   * proposal the editor shows as a diff; nothing is written to the workspace here.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  codeHelp(wfId: string, body: S.CodeHelpIn, options: CallOptions = {}): Promise<S.CodeHelpOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/copilot/code", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Connect (`PUT /v1/workflows/{wf_id}/git`).
   *
   * Connect the workflow to a branch of a Git repository (or change where it is connected to). With `auth: app`
   * the server's GitHub App must be offered to the organisation and registered on the link's host.
   */
  connect(wfId: string, body: S.GitLinkIn, options: CallOptions = {}): Promise<S.GitLinkOut> {
    return this.request("PUT", "/v1/workflows/{wf_id}/git", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /**
   * Connector From Openapi (`POST /v1/org/connectors/from-openapi`).
   *
   * Make the organisation's own connector from an OpenAPI document (admins): each operation becomes an action, its
   * security scheme the sign-in, its server the one host it may call. It starts switched off: review its actions,
   * then switch it on as any connector (`PUT /org/connectors/{id}`).
   */
  connectorFromOpenapi(body: S.FromOpenAPIIn, options: KeyedOptions = {}): Promise<S.FromOpenAPIOut> {
    return this.request("POST", "/v1/org/connectors/from-openapi", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Connector Options (`POST /v1/connectors/{connector_id}/options/{action}`).
   *
   * What a field of an action or trigger (`action`: its name) may be, a page at a time, from the app itself.
   */
  connectorOptions(connectorId: string, action: string, body: S.OptionsIn, options: CallOptions = {}): Promise<S.OptionsOut> {
    return this.request("POST", "/v1/connectors/{connector_id}/options/{action}", { ...options, path: { connector_id: connectorId, action: action }, body, bodyKind: "json" });
  }

  /**
   * Connector Trigger Sample (`GET /v1/connectors/{connector_id}/triggers/{trigger_name}/sample`).
   *
   * A connector trigger's settings and one item as its app sends it (from the connector's manifest, no call to the
   * app), to pick which of its fields fill a workflow's input before any real item arrived. A trigger's own newest
   * item is `GET /triggers/{trigger_id}/sample` once it polled.
   */
  connectorTriggerSample(connectorId: string, triggerName: string, options: CallOptions = {}): Promise<S.TriggerSampleOut> {
    return this.request("GET", "/v1/connectors/{connector_id}/triggers/{trigger_name}/sample", { ...options, path: { connector_id: connectorId, trigger_name: triggerName } });
  }

  /**
   * Continue Thread (`POST /v1/threads/{thread_id}/continue`).
   *
   * Continue after a breakpoint (input None), as far as the next one of `breakpoints`.
   */
  continueThread(threadId: string, body?: S.DebugOptions | null, options: CallOptions & { query?: { stream?: boolean } } = {}): Promise<unknown> {
    return this.request("POST", "/v1/threads/{thread_id}/continue", { ...options, path: { thread_id: threadId }, body, bodyKind: "json" });
  }

  /**
   * Contract Diff (`GET /v1/workflows/{wf_id}/versions/{a}/contract-diff/{b}`).
   *
   * Contract changes from `a` to `b` (version or `draft`); `breaking` ones affect existing callers.
   */
  contractDiff(wfId: string, a: string, b: string, options: CallOptions = {}): Promise<S.ContractChange[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/versions/{a}/contract-diff/{b}", { ...options, path: { wf_id: wfId, a: a, b: b } });
  }

  /**
   * Chat Models (`GET /v1/workflows/{wf_id}/copilot/models`).
   *
   * The models the conversation can switch to (PLAN §2.3): only those set up to answer here, so the menu does not
   * offer a model that would fail for want of a key or a running server.
   */
  copilotModels(wfId: string, options: CallOptions = {}): Promise<S.ModelOption[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/copilot/models", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Create Action Connection (`POST /v1/projects/{project_id}/action-connections`).
   *
   * Add a connection. Its secret is kept encrypted with the organisation's data key.
   */
  createActionConnection(projectId: string, body: S.ActionConnectionIn, options: KeyedOptions = {}): Promise<S.ActionConnectionOut> {
    return this.request("POST", "/v1/projects/{project_id}/action-connections", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create App Summary Link (`POST /v1/apps/{app_id}/runs/{app_run_id}/summary-links`).
   *
   * A link to the summary of one of your runs of this app, for members of your organisation (signed in).
   */
  createAppSummaryLink(appId: string, appRunId: string, body: S.SummaryLinkIn, options: KeyedOptions = {}): Promise<S.SummaryLinkMade> {
    return this.request("POST", "/v1/apps/{app_id}/runs/{app_run_id}/summary-links", { ...options, path: { app_id: appId, app_run_id: appRunId }, body, bodyKind: "json", keyed: true });
  }

  /** Create Dataset (`POST /v1/workflows/{wf_id}/datasets`). */
  createDataset(wfId: string, body: S.DatasetIn, options: KeyedOptions = {}): Promise<S.DatasetDetail> {
    return this.request("POST", "/v1/workflows/{wf_id}/datasets", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Deployment Key (`POST /v1/deployments/{dep_id}/keys`).
   *
   * Another key for the deployment, next to the ones that work already (shown once). To replace a key without
   * downtime: make a new one, move the callers to it, then revoke the old one.
   */
  createDeploymentKey(depId: string, body: S.KeyIn, options: KeyedOptions = {}): Promise<S.KeyCreated> {
    return this.request("POST", "/v1/deployments/{dep_id}/keys", { ...options, path: { dep_id: depId }, body, bodyKind: "json", keyed: true });
  }

  /** Create Evaluator (`POST /v1/workflows/{wf_id}/evaluators`). */
  createEvaluator(wfId: string, body: S.EvaluatorIn, options: KeyedOptions = {}): Promise<S.EvaluatorOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/evaluators", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true });
  }

  /** Create Group (`POST /scim/v2/Groups`). */
  createGroup(options: CallOptions = {}): Promise<unknown> {
    return this.request("POST", "/scim/v2/Groups", { ...options });
  }

  /**
   * Create Guard Connection (`POST /v1/org/guard-connections`).
   *
   * Add a guard connection (admins). Its key is kept encrypted with the organisation's data key.
   */
  createGuardConnection(body: S.GuardConnectionIn, options: KeyedOptions = {}): Promise<S.GuardConnectionOut> {
    return this.request("POST", "/v1/org/guard-connections", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Incident (`POST /v1/org/incidents`).
   *
   * Write an incident down (it is open at once).
   */
  createIncident(body: S.IncidentIn, options: KeyedOptions = {}): Promise<S.IncidentOut> {
    return this.request("POST", "/v1/org/incidents", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Knowledge Base (`POST /v1/projects/{project_id}/knowledge`).
   *
   * A new, empty knowledge base, or with `sample` the sample one (its documents already added).
   */
  createKnowledgeBase(projectId: string, body: S.KnowledgeBaseIn, options: KeyedOptions = {}): Promise<S.KnowledgeBaseOut> {
    return this.request("POST", "/v1/projects/{project_id}/knowledge", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Knowledge Source (`POST /v1/knowledge/{kb_id}/sources`).
   *
   * Follow a Google Drive folder (and the folders in it) or an S3 bucket prefix. Nothing is fetched until it
   * syncs: Sync now, or every `every_hours` hours.
   */
  createKnowledgeSource(kbId: string, body: S.SourceIn, options: KeyedOptions = {}): Promise<S.SourceOut> {
    return this.request("POST", "/v1/knowledge/{kb_id}/sources", { ...options, path: { kb_id: kbId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Legal Hold (`POST /v1/org/legal-holds`).
   *
   * Place a legal hold: from now on retention, data-subject erasure and deletions leave what it covers alone, until
   * it is released. Holding the organisation (or anything in it) also keeps the organisation from being deleted, and
   * stops a deletion already scheduled. Audited with its reason.
   */
  createLegalHold(body: S.LegalHoldIn, options: KeyedOptions = {}): Promise<S.LegalHoldOut> {
    return this.request("POST", "/v1/org/legal-holds", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Org Export (`POST /v1/org/export`).
   *
   * Export everything the organisation holds (admins, with a real sign-in): a zip of NDJSON files (projects,
   * workflows and versions, deployments without keys, conversations with their runs and events, memories, files,
   * datasets, evaluations, the audit log...), the attached files and the workspaces. A background job builds it;
   * poll `GET /v1/org/export/{id}` until it is `ready`, then make a download link. Also during a deletion's grace
   * period.
   */
  createOrgExport(options: KeyedOptions = {}): Promise<S.ExportOut> {
    return this.request("POST", "/v1/org/export", { ...options, keyed: true });
  }

  /**
   * Create Org Export Link (`POST /v1/org/export/{export_id}/link`).
   *
   * A link that downloads the built export once, within 15 minutes, without signing in (so a browser or `curl`
   * can fetch it). A new link replaces the one before. After the download the archive is deleted.
   */
  createOrgExportLink(exportId: string, options: CallOptions = {}): Promise<S.ExportLinkOut> {
    return this.request("POST", "/v1/org/export/{export_id}/link", { ...options, path: { export_id: exportId } });
  }

  /**
   * Create Org Guard (`POST /v1/org/guards`).
   *
   * Add a guard (admins). The next run start on this server checks it.
   */
  createOrgGuard(body: S.OrgGuardIn, options: KeyedOptions = {}): Promise<S.OrgGuardOut> {
    return this.request("POST", "/v1/org/guards", { ...options, body, bodyKind: "json", keyed: true });
  }

  /** Create Policy (`POST /v1/org/policies`). */
  createPolicy(body: S.PolicyIn, options: KeyedOptions = {}): Promise<S.PolicyOut> {
    return this.request("POST", "/v1/org/policies", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Project (`POST /v1/projects`).
   *
   * A new project in the caller's organisation (409 when the name is taken there), optionally in one of its
   * Matura workspaces (422 when that is not an active workspace of the organisation). With the organisation's projects
   * private, whoever creates one becomes its admin (else they could not see it).
   */
  createProject(body: S.ProjectIn, options: KeyedOptions = {}): Promise<S.ProjectOut> {
    return this.request("POST", "/v1/projects", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Prompt (`POST /v1/projects/{project_id}/prompts`).
   *
   * Save a new prompt with its first version.
   */
  createPrompt(projectId: string, body: S.PromptIn, options: KeyedOptions = {}): Promise<S.PromptDetail> {
    return this.request("POST", "/v1/projects/{project_id}/prompts", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true });
  }

  /** Create Queue (`POST /v1/workflows/{wf_id}/annotation-queues`). */
  createQueue(wfId: string, body: S.QueueIn, options: KeyedOptions = {}): Promise<S.QueueOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/annotation-queues", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Red Team Schedule (`POST /v1/workflows/{wf_id}/red-team/schedules`).
   *
   * Attack a deployment's live version on a schedule. Each run is an experiment of the workflow; when fewer of
   * its attacks hold than `min_held`, an eval alert (kind `red_team`) opens on the deployment.
   */
  createRedTeamSchedule(wfId: string, body: S.ScheduleIn, options: KeyedOptions = {}): Promise<S.ScheduleOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/red-team/schedules", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Role (`POST /v1/org/roles`).
   *
   * Define a role: a built-in base, plus the permissions it grants, minus those it denies. Nobody defines a role
   * that can do more than they can.
   */
  createRole(body: S.RoleIn, options: KeyedOptions = {}): Promise<S.RoleOut> {
    return this.request("POST", "/v1/org/roles", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Scim Token (`POST /v1/org/scim/token`).
   *
   * Make (or replace) the organisation's SCIM token. The old one stops working at once. Needs a real sign-in: the
   * SCIM token belongs to the organisation and would outlive a revoked API token.
   */
  createScimToken(options: KeyedOptions = {}): Promise<S.ScimCreated> {
    return this.request("POST", "/v1/org/scim/token", { ...options, keyed: true });
  }

  /**
   * Create Service Account (`POST /v1/org/service-accounts`).
   *
   * A service account: an identity for CI and workloads with a role, and optionally the permissions, projects and
   * environments it is confined to, and the outside identity tokens it trusts. Nobody gives one more than they have.
   */
  createServiceAccount(body: S.ServiceAccountIn, options: KeyedOptions = {}): Promise<S.ServiceAccountOut> {
    return this.request("POST", "/v1/org/service-accounts", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Service Account Token (`POST /v1/org/service-accounts/{sa_id}/tokens`).
   *
   * A token of the account (`Authorization: Bearer acs_…`), within the account's role and limits.
   */
  createServiceAccountToken(saId: string, body: S.ServiceAccountTokenIn, options: KeyedOptions = {}): Promise<S.ServiceAccountTokenCreated> {
    return this.request("POST", "/v1/org/service-accounts/{sa_id}/tokens", { ...options, path: { sa_id: saId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Summary Link (`POST /v1/runs/{run_id}/summary-links`).
   *
   * A link to the run's summary page: its input, result, steps in words and approvals, without the fields you
   * hide. For the organisation (signed in) unless `audience` is anyone, which needs the permission to manage the
   * project's deployments and an organisation that allows such links. The token is shown once.
   */
  createSummaryLink(runId: string, body: S.SummaryLinkIn, options: KeyedOptions = {}): Promise<S.SummaryLinkMade> {
    return this.request("POST", "/v1/runs/{run_id}/summary-links", { ...options, path: { run_id: runId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Table (`POST /v1/projects/{project_id}/tables`).
   *
   * Make an empty table (an Add row step also makes the table it names, with its first row).
   */
  createTable(projectId: string, body: S.TableIn, options: KeyedOptions = {}): Promise<S.TableOut> {
    return this.request("POST", "/v1/projects/{project_id}/tables", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Token (`POST /v1/me/tokens`).
   *
   * Make an API token that acts as you in this organisation (`Authorization: Bearer act_…`).
   */
  createToken(body: S.TokenIn, options: KeyedOptions = {}): Promise<S.TokenCreated> {
    return this.request("POST", "/v1/me/tokens", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Trigger (`POST /v1/workflows/{wf_id}/triggers`).
   *
   * Make a trigger. A webhook's secret (AgentCanvas's signing secret, a secret address's token, Postmark's
   * password) is in this answer only.
   */
  createTrigger(wfId: string, body: S.TriggerIn, options: KeyedOptions = {}): Promise<S.TriggerCreated> {
    return this.request("POST", "/v1/workflows/{wf_id}/triggers", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true });
  }

  /** Create User (`POST /scim/v2/Users`). */
  createUser(options: CallOptions = {}): Promise<unknown> {
    return this.request("POST", "/scim/v2/Users", { ...options });
  }

  /**
   * Create Version (`POST /v1/workflows/{wf_id}/versions`).
   *
   * Snapshot the draft IR, layout and workspace commit as the next semver (409 when nothing changed). Blocks that
   * take a saved prompt get the text its label points at now first, so the version holds it.
   */
  createVersion(wfId: string, body: S.VersionIn, options: KeyedOptions = {}): Promise<S.VersionOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/versions", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Webhook (`POST /v1/org/webhooks`).
   *
   * Add an event webhook; its signing secret is returned this once.
   */
  createWebhook(body: S.WebhookIn, options: KeyedOptions = {}): Promise<S.WebhookSaved> {
    return this.request("POST", "/v1/org/webhooks", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Create Workflow (`POST /v1/projects/{project_id}/workflows`).
   *
   * An empty workflow, or one from a template with what the template brings beside it (`kit`).
   */
  createWorkflow(projectId: string, body: S.CreateWorkflow, options: KeyedOptions = {}): Promise<S.WorkflowOut> {
    return this.request("POST", "/v1/projects/{project_id}/workflows", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Current Digest (`GET /v1/projects/{project_id}/run-digests/current`).
   *
   * This week so far (since Monday 00:00 UTC), computed now and not kept.
   */
  currentDigest(projectId: string, options: CallOptions = {}): Promise<S.RunDigestOut> {
    return this.request("GET", "/v1/projects/{project_id}/run-digests/current", { ...options, path: { project_id: projectId } });
  }

  /** Decide (`POST /v1/inbox/{interrupt_id}/decision`). */
  decide(interruptId: string, body: S.Decision, options: CallOptions & { query?: { stream?: boolean } } = {}): Promise<unknown> {
    return this.request("POST", "/v1/inbox/{interrupt_id}/decision", { ...options, path: { interrupt_id: interruptId }, body, bodyKind: "json" });
  }

  /**
   * Decide By Link (`POST /v1/approval-links/decision`).
   *
   * Approve or deny with a link sent to one person, as that person: the same checks as the Inbox (their role in
   * the project, who the step names, approving your own runs). Decides once.
   */
  decideByLink(body: S.LinkDecision, options: CallOptions = {}): Promise<unknown> {
    return this.request("POST", "/v1/approval-links/decision", { ...options, body, bodyKind: "json" });
  }

  /**
   * Decide Mine (`POST /v1/waiting/{waiting_id}/decision`).
   *
   * Decide one of your items, as the Inbox does (`POST /inbox/{id}/decision`), without the run's id or result.
   * One that is not yours, no longer waits or never existed is not found, in the same words.
   */
  decideMine(waitingId: string, body: S.Decision, options: CallOptions = {}): Promise<S.Decided> {
    return this.request("POST", "/v1/waiting/{waiting_id}/decision", { ...options, path: { waiting_id: waitingId }, body, bodyKind: "json" });
  }

  /**
   * Decide Proposal (`POST /v1/workflows/{wf_id}/copilot/proposals/{proposal_id}`).
   *
   * Record what the person did with a proposal: rejected, or accepted with its commands already applied by the
   * client (tests, notes and workspace files are saved here). The editor accepts through `…/accept` instead, which
   * applies the commands too, all or nothing.
   */
  decideProposal(wfId: string, proposalId: string, body: S.ProposalDecision, options: CallOptions = {}): Promise<null> {
    return this.request("POST", "/v1/workflows/{wf_id}/copilot/proposals/{proposal_id}", { ...options, path: { wf_id: wfId, proposal_id: proposalId }, body, bodyKind: "json" });
  }

  /**
   * Decide Together (`POST /v1/workflows/{wf_id}/inbox/decisions`).
   *
   * Approve or reject several waiting items of one approval step. Each is checked and decided on its own, exactly
   * as `POST /inbox/{id}/decision` does (who the step names, four eyes, whether it still waits), and has its own
   * `decide` entry in the audit log: one that is refused is reported in its result and holds back none of the others.
   */
  decideTogether(wfId: string, body: S.DecideTogether, options: CallOptions = {}): Promise<S.DecidedTogether> {
    return this.request("POST", "/v1/workflows/{wf_id}/inbox/decisions", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /** Decline Invitation (`DELETE /v1/me/invitations/{org_id}`). */
  declineInvitation(orgId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/me/invitations/{org_id}", { ...options, path: { org_id: orgId } });
  }

  /**
   * Delete Action Connection (`DELETE /v1/projects/{project_id}/action-connections/{conn_id}`).
   *
   * Delete a connection: steps that name it stop working until another has its name.
   */
  deleteActionConnection(projectId: string, connId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/projects/{project_id}/action-connections/{conn_id}", { ...options, path: { project_id: projectId, conn_id: connId } });
  }

  /**
   * Delete Client (`DELETE /v1/connections/clients`).
   *
   * Forget the credentials for a sign-in server (admins); the next sign-in registers again if the server allows.
   */
  deleteClient(options: CallOptions & { query: { issuer: string } }): Promise<null> {
    return this.request("DELETE", "/v1/connections/clients", { ...options });
  }

  /**
   * Delete Connection (`DELETE /v1/connections/{connection_id}`).
   *
   * Disconnect: the server is asked to revoke the tokens, which are deleted (yours; admins also the service's).
   */
  deleteConnection(connectionId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/connections/{connection_id}", { ...options, path: { connection_id: connectionId } });
  }

  /** Delete Thread (`DELETE /v1/workflows/{wf_id}/copilot/threads/{conv_id}`). */
  deleteCopilotThread(wfId: string, convId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/workflows/{wf_id}/copilot/threads/{conv_id}", { ...options, path: { wf_id: wfId, conv_id: convId } });
  }

  /** Delete Dataset (`DELETE /v1/datasets/{ds_id}`). */
  deleteDataset(dsId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/datasets/{ds_id}", { ...options, path: { ds_id: dsId } });
  }

  /** Delete Document (`DELETE /v1/knowledge/{kb_id}/documents/{doc_id}`). */
  deleteDocument(kbId: string, docId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/knowledge/{kb_id}/documents/{doc_id}", { ...options, path: { kb_id: kbId, doc_id: docId } });
  }

  /**
   * Delete Encryption Key (`DELETE /v1/org/encryption-key`).
   *
   * Go back to the server's master key (the organisation's own key must still work to unwrap the data key).
   */
  deleteEncryptionKey(options: CallOptions = {}): Promise<S.EncryptionKeyOut> {
    return this.request("DELETE", "/v1/org/encryption-key", { ...options });
  }

  /** Delete Evaluator (`DELETE /v1/evaluators/{evaluator_id}`). */
  deleteEvaluator(evaluatorId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/evaluators/{evaluator_id}", { ...options, path: { evaluator_id: evaluatorId } });
  }

  /** Delete Example (`DELETE /v1/datasets/{ds_id}/examples/{ex_id}`). */
  deleteExample(dsId: string, exId: string, options: CallOptions = {}): Promise<S.DatasetDetail> {
    return this.request("DELETE", "/v1/datasets/{ds_id}/examples/{ex_id}", { ...options, path: { ds_id: dsId, ex_id: exId } });
  }

  /** Delete Experiment (`DELETE /v1/experiments/{exp_id}`). */
  deleteExperiment(expId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/experiments/{exp_id}", { ...options, path: { exp_id: expId } });
  }

  /** Delete File (`DELETE /v1/projects/{project_id}/files/{path}`). */
  deleteFile(projectId: string, path: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/projects/{project_id}/files/{path}", { ...options, path: { project_id: projectId, path: path } });
  }

  /**
   * Delete Gallery Item (`DELETE /v1/org/gallery/{gallery_item_id}`).
   *
   * Remove a pack from the organisation's gallery (workflows made from it stay).
   */
  deleteGalleryItem(galleryItemId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/gallery/{gallery_item_id}", { ...options, path: { gallery_item_id: galleryItemId } });
  }

  /** Delete Gate (`DELETE /v1/workflows/{wf_id}/gates/{environment}`). */
  deleteGate(wfId: string, environment: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/workflows/{wf_id}/gates/{environment}", { ...options, path: { wf_id: wfId, environment: environment } });
  }

  /** Delete Group (`DELETE /scim/v2/Groups/{group_id}`). */
  deleteGroup(groupId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/scim/v2/Groups/{group_id}", { ...options, path: { group_id: groupId } });
  }

  /**
   * Delete Guard Connection (`DELETE /v1/org/guard-connections/{conn_id}`).
   *
   * Delete a guard connection no guard uses. External safety check blocks that name it stop their runs until
   * another has its name.
   */
  deleteGuardConnection(connId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/guard-connections/{conn_id}", { ...options, path: { conn_id: connId } });
  }

  /**
   * Delete Item (`DELETE /v1/memory/items`).
   *
   * Delete one memory. Refused (409 `legal-hold`) while a legal hold keeps its namespace.
   */
  deleteItem(options: CallOptions & { query: { namespace: string; key: string } }): Promise<null> {
    return this.request("DELETE", "/v1/memory/items", { ...options });
  }

  /** Delete Knowledge Base (`DELETE /v1/knowledge/{kb_id}`). */
  deleteKnowledgeBase(kbId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/knowledge/{kb_id}", { ...options, path: { kb_id: kbId } });
  }

  /**
   * Delete Knowledge Source (`DELETE /v1/knowledge/{kb_id}/sources/{source_id}`).
   *
   * Stop following the source; the documents it added are removed.
   */
  deleteKnowledgeSource(kbId: string, sourceId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/knowledge/{kb_id}/sources/{source_id}", { ...options, path: { kb_id: kbId, source_id: sourceId } });
  }

  /**
   * Delete Library Version (`DELETE /v1/org/library/{library_tag}`).
   *
   * Remove a version from the library (one published by mistake). Projects that pinned it keep their copy and run
   * as before; they can no longer pin it again.
   */
  deleteLibraryVersion(libraryTag: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/library/{library_tag}", { ...options, path: { library_tag: libraryTag } });
  }

  /** Delete Online (`DELETE /v1/online-evaluators/{oev_id}`). */
  deleteOnline(oevId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/online-evaluators/{oev_id}", { ...options, path: { oev_id: oevId } });
  }

  /**
   * Delete Org Connector (`DELETE /v1/org/connectors/{connector_id}`).
   *
   * Remove the organisation's own connector (admins), with every connection to it and its OAuth client's claim
   * on it. A connector AgentCanvas ships is switched off instead (`PUT /org/connectors/{id}`).
   */
  deleteOrgConnector(connectorId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/connectors/{connector_id}", { ...options, path: { connector_id: connectorId } });
  }

  /**
   * Delete Org Guard (`DELETE /v1/org/guards/{guard_id}`).
   *
   * Delete a guard (admins); its past decisions stay on the Safety page.
   */
  deleteOrgGuard(guardId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/guards/{guard_id}", { ...options, path: { guard_id: guardId } });
  }

  /**
   * Delete Org Model (`DELETE /v1/org/models/{org_model_id}`).
   *
   * Remove the organisation's entry (admins): a catalogue model is as the catalogue has it again, a model of its
   * own is gone. Its place on the approved or blocked list is left as it is (Settings > Policies shows it).
   */
  deleteOrgModel(orgModelId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/models/{org_model_id}", { ...options, path: { org_model_id: orgModelId } });
  }

  /**
   * Delete Organization (`DELETE /v1/org`).
   *
   * Delete the organisation with everything in it (admins, with a real sign-in). It is suspended at once: every
   * sign-in, API token, deployment key, share link and run is refused, and the runs in flight stop. After the grace
   * period (`AGENTCANVAS_ORG_DELETION_GRACE_DAYS`, 7 days by default) a background job deletes its data for good;
   * until then an admin can take it back (`DELETE /v1/org/deletion`) and export the data.
   */
  deleteOrganization(body: S.DeleteOrgIn, options: CallOptions = {}): Promise<S.DeletionOut> {
    return this.request("DELETE", "/v1/org", { ...options, body, bodyKind: "json" });
  }

  /** Delete Policy (`DELETE /v1/org/policies/{policy_id}`). */
  deletePolicy(policyId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/policies/{policy_id}", { ...options, path: { policy_id: policyId } });
  }

  /**
   * Delete Project (`DELETE /v1/projects/{project_id}`).
   *
   * Delete a project with everything in it: workflows and their versions, deployments (their endpoints stop
   * answering), runs, datasets, knowledge, secrets and the workspace's code. An organisation keeps at least one
   * project (409 for the last one), and none a legal hold keeps (409). Admins only.
   */
  deleteProject(projectId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/projects/{project_id}", { ...options, path: { project_id: projectId } });
  }

  /**
   * Delete Project Member (`DELETE /v1/projects/{project_id}/members/{member_id}`).
   *
   * Take a person or group out of the project. With the organisation's projects private, they no longer see it
   * (unless another binding, or being an organisation admin, still lets them).
   */
  deleteProjectMember(projectId: string, memberId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/projects/{project_id}/members/{member_id}", { ...options, path: { project_id: projectId, member_id: memberId } });
  }

  /**
   * Delete Prompt (`DELETE /v1/projects/{project_id}/prompts/{prompt_name}`).
   *
   * Delete a prompt and all its versions; refused (409) while a workflow's draft names it. Published versions
   * keep their own copy of its text.
   */
  deletePrompt(projectId: string, promptName: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/projects/{project_id}/prompts/{prompt_name}", { ...options, path: { project_id: projectId, prompt_name: promptName } });
  }

  /**
   * Delete Prompt Label (`DELETE /v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}`).
   *
   * Remove a label. Blocks that name it fall back to their own text (W133) until it is set again.
   */
  deletePromptLabel(projectId: string, promptName: string, label: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}", { ...options, path: { project_id: projectId, prompt_name: promptName, label: label } });
  }

  /** Delete Queue (`DELETE /v1/annotation-queues/{aq_id}`). */
  deleteQueue(aqId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/annotation-queues/{aq_id}", { ...options, path: { aq_id: aqId } });
  }

  /**
   * Delete Red Team Schedule (`DELETE /v1/workflows/{wf_id}/red-team/schedules/{schedule_id}`).
   *
   * Stop attacking on this schedule (a run in progress finishes; its experiment stays).
   */
  deleteRedTeamSchedule(wfId: string, scheduleId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/workflows/{wf_id}/red-team/schedules/{schedule_id}", { ...options, path: { wf_id: wfId, schedule_id: scheduleId } });
  }

  /**
   * Delete Role (`DELETE /v1/org/roles/{role_key}`).
   *
   * Delete a role nobody has (409 while a member or a project binding has it).
   */
  deleteRole(roleKey: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/roles/{role_key}", { ...options, path: { role_key: roleKey } });
  }

  /**
   * Delete Rule (`DELETE /v1/org/environments/{name}/rule`).
   *
   * Remove an environment's rule: releasing there goes back to publishing directly.
   */
  deleteRule(name: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/environments/{name}/rule", { ...options, path: { name: name } });
  }

  /**
   * Delete Scim Token (`DELETE /v1/org/scim/token`).
   *
   * Switch SCIM off: the token stops working.
   */
  deleteScimToken(options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/scim/token", { ...options });
  }

  /** Delete Secret (`DELETE /v1/projects/{project_id}/secrets/{name}`). */
  deleteSecret(projectId: string, name: string, options: CallOptions & { query?: { environment?: string | null } } = {}): Promise<null> {
    return this.request("DELETE", "/v1/projects/{project_id}/secrets/{name}", { ...options, path: { project_id: projectId, name: name } });
  }

  /**
   * Delete Service Account (`DELETE /v1/org/service-accounts/{sa_id}`).
   *
   * Delete an account and its tokens (they stop at once). What it did stays attributed to it.
   */
  deleteServiceAccount(saId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/service-accounts/{sa_id}", { ...options, path: { sa_id: saId } });
  }

  /**
   * Delete Service Connection (`DELETE /v1/org/connectors/{connector_id}/connections/{connection_id}`).
   *
   * Remove a service connection (admins): the app is asked to revoke its tokens, which are deleted. What names it
   * is refused at its next run; what named none uses another connection when only one is left.
   */
  deleteServiceConnection(connectorId: string, connectionId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/connectors/{connector_id}/connections/{connection_id}", { ...options, path: { connector_id: connectorId, connection_id: connectionId } });
  }

  /**
   * Delete Slack Channel (`DELETE /v1/deployments/{dep_id}/channels/slack`).
   *
   * Remove the deployment's Slack app here: its token and secret are deleted and Slack's calls are refused (the
   * conversations stay). Remove the app in Slack too.
   */
  deleteSlackChannel(depId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/deployments/{dep_id}/channels/slack", { ...options, path: { dep_id: depId } });
  }

  /**
   * Delete Table (`DELETE /v1/projects/{project_id}/tables/{table_id}`).
   *
   * Delete a table and its rows.
   */
  deleteTable(projectId: string, tableId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/projects/{project_id}/tables/{table_id}", { ...options, path: { project_id: projectId, table_id: tableId } });
  }

  /**
   * Delete Table Row (`DELETE /v1/projects/{project_id}/tables/{table_id}/rows/{row_id}`).
   *
   * Remove one row.
   */
  deleteTableRow(projectId: string, tableId: string, rowId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/projects/{project_id}/tables/{table_id}/rows/{row_id}", { ...options, path: { project_id: projectId, table_id: tableId, row_id: rowId } });
  }

  /**
   * Delete Teams Channel (`DELETE /v1/deployments/{dep_id}/channels/teams`).
   *
   * Remove the deployment's Teams bot here: its client secret is deleted and Teams' calls are refused (the
   * conversations stay). Remove the app in Teams and the Azure Bot too.
   */
  deleteTeamsChannel(depId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/deployments/{dep_id}/channels/teams", { ...options, path: { dep_id: depId } });
  }

  /** Delete Test Case (`DELETE /v1/workflows/{wf_id}/test-cases/{case_id}`). */
  deleteTestCase(wfId: string, caseId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/workflows/{wf_id}/test-cases/{case_id}", { ...options, path: { wf_id: wfId, case_id: caseId } });
  }

  /**
   * Delete Thread (`DELETE /v1/threads/{thread_id}`).
   *
   * Delete a conversation. Its run, if one is going, is stopped first: it writes its last checkpoint and status as
   * it stops, and deleting under it would leave that state behind. A run on another replica is asked to stop through
   * its row and stops at that replica's next heartbeat; this waits for it, or answers 409 if it did not stop. A
   * conversation a legal hold keeps is not deleted (409).
   */
  deleteThread(threadId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/threads/{thread_id}", { ...options, path: { thread_id: threadId } });
  }

  /** Delete Trace Export (`DELETE /v1/projects/{project_id}/trace-export`). */
  deleteTraceExport(projectId: string, options: CallOptions = {}): Promise<S.TraceExportOut> {
    return this.request("DELETE", "/v1/projects/{project_id}/trace-export", { ...options, path: { project_id: projectId } });
  }

  /** Delete Trigger (`DELETE /v1/triggers/{trigger_id}`). */
  deleteTrigger(triggerId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/triggers/{trigger_id}", { ...options, path: { trigger_id: triggerId } });
  }

  /** Delete User (`DELETE /scim/v2/Users/{user_id}`). */
  deleteUser(userId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/scim/v2/Users/{user_id}", { ...options, path: { user_id: userId } });
  }

  /**
   * Delete Variable (`DELETE /v1/projects/{project_id}/variables/{name}`).
   *
   * Delete a variable's value for every environment, or (with `environment`) that environment's own.
   */
  deleteVariable(projectId: string, name: string, options: CallOptions & { query?: { environment?: string | null } } = {}): Promise<null> {
    return this.request("DELETE", "/v1/projects/{project_id}/variables/{name}", { ...options, path: { project_id: projectId, name: name } });
  }

  /**
   * Delete Webhook (`DELETE /v1/org/webhooks/{hook_id}`).
   *
   * Delete an event webhook and its delivery log.
   */
  deleteWebhook(hookId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/webhooks/{hook_id}", { ...options, path: { hook_id: hookId } });
  }

  /**
   * Delete Workflow (`DELETE /v1/workflows/{wf_id}`).
   *
   * Delete a workflow with its versions, deployments and conversations, the conversations' saved state too; not
   * one a legal hold keeps (409).
   */
  deleteWorkflow(wfId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/workflows/{wf_id}", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Diff Prompt Versions (`GET /v1/projects/{project_id}/prompts/{prompt_name}/diff`).
   *
   * What changed from version a to version b.
   */
  diffPromptVersions(projectId: string, promptName: string, options: CallOptions & { query: { a: number; b: number } }): Promise<S.PromptDiffOut> {
    return this.request("GET", "/v1/projects/{project_id}/prompts/{prompt_name}/diff", { ...options, path: { project_id: projectId, prompt_name: promptName } });
  }

  /**
   * Diff Version File (`GET /v1/workflows/{wf_id}/versions/{a}/diff/{b}/files/{path}`).
   *
   * One workspace file as `a` runs it and as `b` does (see the diff's `code`).
   */
  diffVersionFile(wfId: string, a: string, b: string, path: string, options: CallOptions = {}): Promise<S.CodeFileDiff> {
    return this.request("GET", "/v1/workflows/{wf_id}/versions/{a}/diff/{b}/files/{path}", { ...options, path: { wf_id: wfId, a: a, b: b, path: path } });
  }

  /**
   * Diff Versions (`GET /v1/workflows/{wf_id}/versions/{a}/diff/{b}`).
   *
   * What changed from `a` to `b` (version id, semver or `draft`): elements added/removed/changed, per field, and
   * the workspace files that differ between them.
   */
  diffVersions(wfId: string, a: string, b: string, options: CallOptions = {}): Promise<S.DiffOut> {
    return this.request("GET", "/v1/workflows/{wf_id}/versions/{a}/diff/{b}", { ...options, path: { wf_id: wfId, a: a, b: b } });
  }

  /**
   * Disconnect (`DELETE /v1/workflows/{wf_id}/git`).
   *
   * Forget the connection (the branch and its pull requests stay on the Git host).
   */
  disconnect(wfId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/workflows/{wf_id}/git", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Download File (`GET /v1/projects/{project_id}/uploads/{file_id}`).
   *
   * The file's bytes, as a download.
   */
  downloadFile(projectId: string, fileId: string, options: CallOptions = {}): Promise<Blob> {
    return this.request("GET", "/v1/projects/{project_id}/uploads/{file_id}", { ...options, path: { project_id: projectId, file_id: fileId } });
  }

  /**
   * Download Gallery Pack (`GET /v1/gallery/{gallery_item_id}/pack`).
   *
   * One of the organisation's gallery packs, as the file it was added as.
   */
  downloadGalleryPack(galleryItemId: string, options: CallOptions = {}): Promise<Blob> {
    return this.request("GET", "/v1/gallery/{gallery_item_id}/pack", { ...options, path: { gallery_item_id: galleryItemId } });
  }

  /**
   * Download Org Export (`GET /v1/exports/{token}`).
   *
   * Download an organisation export through its link, once.
   */
  downloadOrgExport(token: string, options: CallOptions = {}): Promise<Blob> {
    return this.request("GET", "/v1/exports/{token}", { ...options, path: { token: token } });
  }

  /**
   * Download Table (`GET /v1/projects/{project_id}/tables/{table_id}/csv`).
   *
   * The whole table as a CSV file (opens in Excel and Google Sheets), oldest row first.
   */
  downloadTable(projectId: string, tableId: string, options: CallOptions = {}): Promise<null> {
    return this.request("GET", "/v1/projects/{project_id}/tables/{table_id}/csv", { ...options, path: { project_id: projectId, table_id: tableId } });
  }

  /**
   * Dry Run (`POST /v1/projects/{project_id}/events/dry-run`).
   *
   * Replay an event against the handlers and show what they *would* do — nothing is started or logged.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  dryRun(projectId: string, body: S.EventIn, options: CallOptions = {}): Promise<{ [key: string]: unknown }> {
    return this.request("POST", "/v1/projects/{project_id}/events/dry-run", { ...options, path: { project_id: projectId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Duplicate Workflow (`POST /v1/workflows/{wf_id}/duplicate`).
   *
   * A copy of the draft and its layout in the same project (not its versions, runs or deployments).
   */
  duplicateWorkflow(wfId: string, body: S.DuplicateIn, options: KeyedOptions = {}): Promise<S.WorkflowOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/duplicate", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Edit State (`POST /v1/threads/{thread_id}/state`).
   *
   * Edit the conversation's state (a new checkpoint). A question it was waiting at is then no longer asked: its
   * Inbox item is withdrawn (`withdrawn` lists them), and Continue runs the step again, which asks anew.
   */
  editState(threadId: string, body: S.StateEdit, options: CallOptions = {}): Promise<{ [key: string]: unknown }> {
    return this.request("POST", "/v1/threads/{thread_id}/state", { ...options, path: { thread_id: threadId }, body, bodyKind: "json" });
  }

  /**
   * Embedding Models (`GET /v1/projects/{project_id}/embedding-models`).
   *
   * The embedding models a knowledge base can use here (chat models cannot embed, so they are left out).
   */
  embeddingModels(projectId: string, options: CallOptions = {}): Promise<S.ModelOption[]> {
    return this.request("GET", "/v1/projects/{project_id}/embedding-models", { ...options, path: { project_id: projectId } });
  }

  /**
   * Enable Trigger (`PATCH /v1/triggers/{trigger_id}`).
   *
   * Switch a trigger on or off; for a webhook, set the app's signing secret, make a new secret (shown in this
   * answer only), or change its input mapping; for an e-mail trigger, its mapping and which mail it takes; for a
   * form, its page, or a new link (the old one stops working).
   */
  enableTrigger(triggerId: string, body: S.TriggerPatch, options: CallOptions = {}): Promise<S.TriggerCreated> {
    return this.request("PATCH", "/v1/triggers/{trigger_id}", { ...options, path: { trigger_id: triggerId }, body, bodyKind: "json" });
  }

  /**
   * End My Session (`DELETE /v1/me/sessions/{session_id}`).
   *
   * End one of your web sessions (say, on a computer you no longer use).
   */
  endMySession(sessionId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/me/sessions/{session_id}", { ...options, path: { session_id: sessionId } });
  }

  /**
   * Erase (`DELETE /v1/memory/namespaces`).
   *
   * Delete every memory under a namespace prefix (e.g. all of one user's memories). Refused (409 `legal-hold`)
   * while a legal hold keeps any namespace under it: the whole organisation, or a member or end user it names.
   */
  erase(options: CallOptions & { query: { namespace: string } }): Promise<{ [key: string]: unknown }> {
    return this.request("DELETE", "/v1/memory/namespaces", { ...options });
  }

  /**
   * Erase End User (`POST /v1/org/end-users/erase`).
   *
   * Erase an end user of the organisation's deployments (GDPR Art. 17), by the `user_id` the deployment API was
   * sent: their conversations (with checkpoints, feedback and search index), long-term memories and the files their
   * runs used. Of one deployment, or of every one. Admins; a deployment's key can do the same for its own end users
   * (`POST /v1/deployments/{id}/end-users/erase`).
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  eraseEndUser(body: S.EndUserIn, options: CallOptions = {}): Promise<S.ErasedEndUserOut> {
    return this.request("POST", "/v1/org/end-users/erase", { ...options, body, bodyKind: "json", holdMs: 900000 });
  }

  /**
   * Erase Member (`POST /v1/org/members/{user_id}/erase`).
   *
   * Erase a member (GDPR Art. 17): remove them, revoke their API tokens and app-connector sign-ins, delete their
   * long-term memories, Copilot chats and bulk runs (with each row's input), and, when asked, the conversations they
   * started. Their account's email and name are removed when they belong to no other organisation; audit entries keep
   * their id. Also for someone already removed who belongs nowhere else. Needs the permission `data.export` too, and, as
   * for removing, a role that can do no less than theirs. With a real sign-in.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  eraseMember(userId: string, body: S.EraseMemberIn, options: CallOptions = {}): Promise<S.ErasedMemberOut> {
    return this.request("POST", "/v1/org/members/{user_id}/erase", { ...options, path: { user_id: userId }, body, bodyKind: "json", holdMs: 900000 });
  }

  /**
   * Evaluator Kinds (`GET /v1/evaluator-kinds`).
   *
   * Every kind of evaluator with its form: label, what it checks, the schema of its config, its pass mark.
   */
  evaluatorKinds(options: CallOptions = {}): Promise<S.EvaluatorKindOut[]> {
    return this.request("GET", "/v1/evaluator-kinds", { ...options });
  }

  /**
   * Event Log (`GET /v1/projects/{project_id}/events`).
   *
   * The project's events, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`, `Link`).
   */
  eventLog(projectId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null; before?: string | null; type?: string | null; status?: string | null } } = {}): Promise<S.EventLogOut[]> {
    return this.request("GET", "/v1/projects/{project_id}/events", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `eventLog`, a page (`limit` items) at a time. */
  iterEventLog(projectId: string, options: CallOptions & { query?: { limit?: number; type?: string | null; status?: string | null } } = {}): AsyncGenerator<S.EventLogOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/events", { ...options, path: { project_id: projectId } }, false);
  }

  /**
   * Experiment Results (`GET /v1/experiments/{exp_id}/results`).
   *
   * The results by example, then target, a page at a time (an experiment has up to 5000; the next page's
   * cursor: `X-Next-Cursor`, `Link`).
   */
  experimentResults(expId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null; offset?: number } } = {}): Promise<S.ExperimentResultOut[]> {
    return this.request("GET", "/v1/experiments/{exp_id}/results", { ...options, path: { exp_id: expId } });
  }

  /** Every item of `experimentResults`, a page (`limit` items) at a time. */
  iterExperimentResults(expId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.ExperimentResultOut> {
    return this.paginate("GET", "/v1/experiments/{exp_id}/results", { ...options, path: { exp_id: expId } }, false);
  }

  /**
   * Explain Thread (`GET /v1/threads/{thread_id}/explain`).
   *
   * Explain mode: what ran at each super-step, what it wrote and why routers chose their route.
   */
  explainThread(threadId: string, options: CallOptions & { query?: { limit?: number } } = {}): Promise<{ [key: string]: unknown }[]> {
    return this.request("GET", "/v1/threads/{thread_id}/explain", { ...options, path: { thread_id: threadId } });
  }

  /**
   * Export Agent Spec (`GET /v1/workflows/{wf_id}/agent-spec`).
   *
   * The workflow as an Open Agent Spec flow, with what Agent Spec cannot express. A model block that follows the
   * project's model exports with that model, as the other exports do.
   */
  exportAgentSpec(wfId: string, options: CallOptions = {}): Promise<S.AgentSpecExport> {
    return this.request("GET", "/v1/workflows/{wf_id}/agent-spec", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Export Dataset (`GET /v1/datasets/{ds_id}/export`).
   *
   * The examples as JSONL (one example per line), importable again.
   */
  exportDataset(dsId: string, options: CallOptions & { query?: { version?: number | null } } = {}): Promise<unknown> {
    return this.request("GET", "/v1/datasets/{ds_id}/export", { ...options, path: { ds_id: dsId } });
  }

  /**
   * Export End User (`POST /v1/org/end-users/export`).
   *
   * An end user's data as JSON (GDPR Art. 15 and 20), by the `user_id` the deployment API was sent: their
   * conversations with each run's input, answer and steps, long-term memories and the files their runs used (names
   * and sizes). Admins; audited (the log names them by a hash).
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  exportEndUser(body: S.EndUserIn, options: CallOptions = {}): Promise<unknown> {
    return this.request("POST", "/v1/org/end-users/export", { ...options, body, bodyKind: "json", holdMs: 900000 });
  }

  /**
   * Export Me (`GET /v1/me/export`).
   *
   * Your own data as JSON (GDPR Art. 15 and 20): your account and memberships, and in this organisation your API
   * tokens (never the secret), app-connector sign-ins, Copilot chats, the conversations you started with each run's
   * input, answer and steps, your decisions, long-term memories, files, bulk runs with each row's input and audit
   * entries. Audited.
   */
  exportMe(options: CallOptions = {}): Promise<unknown> {
    return this.request("GET", "/v1/me/export", { ...options });
  }

  /**
   * Export Member (`GET /v1/org/members/{user_id}/export`).
   *
   * A member's data in this organisation as JSON (GDPR Art. 15 and 20): their account, membership, API tokens
   * (never the secret), app-connector sign-ins, Copilot chats, the conversations they started with each run's input,
   * answer and steps, their decisions, long-term memories, files, bulk runs with each row's input and audit entries.
   * Admins; audited. Also for someone already removed who belongs nowhere else.
   */
  exportMember(userId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("GET", "/v1/org/members/{user_id}/export", { ...options, path: { user_id: userId } });
  }

  /**
   * Export Pack (`GET /v1/workflows/{wf_id}/pack`).
   *
   * The workflow as a pack: its draft, the workspace code and data files it uses, its dataset, evaluators, saved
   * tests and schedules, what it needs and a README. Secret values never go in a pack.
   */
  exportPack(wfId: string, options: CallOptions & { query?: { name?: string | null; version?: string; author?: string; licence?: string; description?: string | null; category?: string | null; tags?: string[] } } = {}): Promise<Blob> {
    return this.request("GET", "/v1/workflows/{wf_id}/pack", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Export Plan (`GET /v1/workflows/{wf_id}/export/plan`).
   *
   * What deploying the export to `target` will need, for any framework, before downloading it.
   */
  exportPlan(wfId: string, options: CallOptions & { query?: { target?: "local" | "server" | "kubernetes" | "cloudrun" | "aws" | "azure"; version?: string | null; framework?: string | null } } = {}): Promise<S.ExportPlanOut> {
    return this.request("GET", "/v1/workflows/{wf_id}/export/plan", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Export System Record (`GET /v1/deployments/{dep_id}/system-record/export`).
   *
   * The record as a document to hand an auditor or file in your AI inventory: Markdown, or an HTML page that
   * prints as a PDF. `document` picks a fundamental rights impact assessment (fria) or a data protection impact
   * assessment (dpia) instead, drafted from the record: what only people can say is marked "To complete". Each
   * download is in the audit log (`export_system_record`).
   */
  exportSystemRecord(depId: string, options: CallOptions & { query?: { format?: "markdown" | "html"; document?: "record" | "fria" | "dpia" } } = {}): Promise<unknown> {
    return this.request("GET", "/v1/deployments/{dep_id}/system-record/export", { ...options, path: { dep_id: depId } });
  }

  /**
   * Export Zip (`GET /v1/workflows/{wf_id}/export.zip`).
   *
   * The workflow (draft, or `?version=`) as a deployable project of its framework (or `?framework=`), with the
   * deploy kit for `target`, for every framework but the Echo demo engine.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  exportZip(wfId: string, options: CallOptions & { query?: { version?: string | null; target?: "local" | "server" | "kubernetes" | "cloudrun" | "aws" | "azure"; framework?: string | null } } = {}): Promise<null> {
    return this.request("GET", "/v1/workflows/{wf_id}/export.zip", { ...options, path: { wf_id: wfId }, holdMs: 330000 });
  }

  /**
   * Finetune Export (`POST /v1/workflows/{wf_id}/finetune-export`).
   *
   * Training examples as JSONL: accepted runs (scored by people, or by online evaluators if asked, with no
   * thumbs-down) or a dataset's examples, in OpenAI's chat fine-tuning format or plain messages. It carries run
   * content: builders only, and the export is audited.
   */
  finetuneExport(wfId: string, body: S.FinetuneIn, options: CallOptions & { query?: { preview?: boolean } } = {}): Promise<S.FinetunePreview | Blob> {
    return this.request("POST", "/v1/workflows/{wf_id}/finetune-export", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /**
   * Fix Go Live (`POST /v1/workflows/{wf_id}/go-live/{check_id}/fix`).
   *
   * Do a check's one-click fix: `trigger` turns the switched-off triggers on (running the published version),
   * `alerts` sends failure alerts to you by e-mail, `tests` saves the last good run as a test, `approver_notices`
   * e-mails the people who may decide (an admin of the organisation: everyone, for every workflow; anyone else:
   * themselves). Answers the new list.
   */
  fixGoLive(wfId: string, checkId: string, options: CallOptions = {}): Promise<S.GoLiveOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/go-live/{check_id}/fix", { ...options, path: { wf_id: wfId, check_id: checkId } });
  }

  /**
   * Fork Thread (`POST /v1/threads/{thread_id}/fork`).
   *
   * Time travel: continue from a past checkpoint, optionally after editing it.
   *
   * Answers its server-sent events as they come.
   */
  forkThread(threadId: string, body: S.ForkRequest, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("POST", "/v1/threads/{thread_id}/fork", { ...options, path: { thread_id: threadId }, body, bodyKind: "json" });
  }

  /**
   * Frameworks (`GET /v1/frameworks`).
   *
   * The frameworks this server can run workflows on: abilities and which blocks each runs, natively or by
   * emulation, and whether each one's runtime is set up here. The first one is the default for new workflows.
   */
  frameworks(options: CallOptions = {}): Promise<S.FrameworkOut[]> {
    return this.request("GET", "/v1/frameworks", { ...options });
  }

  /**
   * Generate Examples (`POST /v1/datasets/{ds_id}/generate`).
   *
   * A model writes new examples from the workflow's description, a knowledge base, the dataset's examples or past
   * runs (personal data redacted), checked like any other and saved as a new version, marked synthetic and pending
   * review: experiments and release gates leave them out until approved (`…/examples/review`). At most 50 a request;
   * the calls are refused at a spending cap and counted against the caps (`model_spend` kind "dataset").
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  generateExamples(dsId: string, body: S.GenerateIn, options: CallOptions = {}): Promise<S.GeneratedOut> {
    return this.request("POST", "/v1/datasets/{ds_id}/generate", { ...options, path: { ds_id: dsId }, body, bodyKind: "json", holdMs: 900000 });
  }

  /**
   * Get App (`GET /v1/deployments/{dep_id}/app`).
   *
   * The deployment's app settings (an app starts switched off; reading them creates nothing).
   */
  getApp(depId: string, options: CallOptions = {}): Promise<S.AppSettingsOut> {
    return this.request("GET", "/v1/deployments/{dep_id}/app", { ...options, path: { dep_id: depId } });
  }

  /**
   * Get App Info (`GET /v1/apps/{app_id}`).
   *
   * What an app's page shows before it runs: its form (or chat), and how its result shows. Nothing of the
   * workflow's steps.
   */
  getAppInfo(appId: string, options: CallOptions = {}): Promise<S.AppInfo> {
    return this.request("GET", "/v1/apps/{app_id}", { ...options, path: { app_id: appId } });
  }

  /**
   * Get App Run (`GET /v1/apps/{app_id}/runs/{app_run_id}`).
   *
   * One of your runs of this app: running, its result, or what it waits for. Another person's is not found.
   */
  getAppRun(appId: string, appRunId: string, options: CallOptions = {}): Promise<S.AppResultOut> {
    return this.request("GET", "/v1/apps/{app_id}/runs/{app_run_id}", { ...options, path: { app_id: appId, app_run_id: appRunId } });
  }

  /**
   * Get App Run File (`GET /v1/apps/{app_id}/runs/{app_run_id}/files/{file_id}`).
   *
   * A file the result of one of your runs shows, as a download. Any other file is not found.
   */
  getAppRunFile(appId: string, appRunId: string, fileId: string, options: CallOptions = {}): Promise<Blob> {
    return this.request("GET", "/v1/apps/{app_id}/runs/{app_run_id}/files/{file_id}", { ...options, path: { app_id: appId, app_run_id: appRunId, file_id: fileId } });
  }

  /**
   * Get Batch (`GET /v1/apps/{app_id}/batches/{app_batch_id}`).
   *
   * One of your bulk runs: how far it is, and why its rows wait if they do.
   */
  getBatch(appId: string, appBatchId: string, options: CallOptions = {}): Promise<S.BatchOut> {
    return this.request("GET", "/v1/apps/{app_id}/batches/{app_batch_id}", { ...options, path: { app_id: appId, app_batch_id: appBatchId } });
  }

  /**
   * Get Batch Results (`GET /v1/apps/{app_id}/batches/{app_batch_id}/results`).
   *
   * The results of one of your bulk runs as a CSV file or an Excel workbook: a line a row, with its state, its
   * input and its result (as it is now: rows decided later show their result once they have one).
   */
  getBatchResults(appId: string, appBatchId: string, options: CallOptions & { query?: { format?: "csv" | "xlsx" } } = {}): Promise<Blob | string> {
    return this.request("GET", "/v1/apps/{app_id}/batches/{app_batch_id}/results", { ...options, path: { app_id: appId, app_batch_id: appBatchId } });
  }

  /**
   * Get Blast Radius (`GET /v1/workflows/{wf_id}/blast-radius`).
   *
   * What each step can do to the outside world and whether a human gates it.
   */
  getBlastRadius(wfId: string, options: CallOptions = {}): Promise<S.BlastRadius> {
    return this.request("GET", "/v1/workflows/{wf_id}/blast-radius", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Get Code (`GET /v1/workflows/{wf_id}/code`).
   *
   * The workflow's generated code; `?framework=` previews it converted to another installed framework.
   */
  getCode(wfId: string, options: CallOptions & { query?: { framework?: string | null } } = {}): Promise<string> {
    return this.request("GET", "/v1/workflows/{wf_id}/code", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Get Connector (`GET /v1/connectors/{connector_id}`).
   *
   * One connector: its actions and triggers, settings, sign-in, and this organisation's set-up.
   */
  getConnector(connectorId: string, options: CallOptions = {}): Promise<S.ConnectorDetail> {
    return this.request("GET", "/v1/connectors/{connector_id}", { ...options, path: { connector_id: connectorId } });
  }

  /**
   * Get Contract (`GET /v1/workflows/{wf_id}/contract`).
   *
   * What callers depend on: input/output fields, required context, pause points, and where it is exposed.
   */
  getContract(wfId: string, options: CallOptions & { query?: { version?: string | null } } = {}): Promise<S.ContractOut> {
    return this.request("GET", "/v1/workflows/{wf_id}/contract", { ...options, path: { wf_id: wfId } });
  }

  /** Get Conversation (`GET /v1/workflows/{wf_id}/copilot`). */
  getConversation(wfId: string, options: CallOptions = {}): Promise<S.ConversationOut> {
    return this.request("GET", "/v1/workflows/{wf_id}/copilot", { ...options, path: { wf_id: wfId } });
  }

  /** Get Copilot Settings (`GET /v1/projects/{project_id}/copilot-settings`). */
  getCopilotSettings(projectId: string, options: CallOptions = {}): Promise<S.SettingsOut> {
    return this.request("GET", "/v1/projects/{project_id}/copilot-settings", { ...options, path: { project_id: projectId } });
  }

  /**
   * Get Dataset (`GET /v1/datasets/{ds_id}`).
   *
   * The dataset with its examples, at its latest version or at `version`.
   */
  getDataset(dsId: string, options: CallOptions & { query?: { version?: number | null } } = {}): Promise<S.DatasetDetail> {
    return this.request("GET", "/v1/datasets/{ds_id}", { ...options, path: { ds_id: dsId } });
  }

  /**
   * Get Deployment Limits (`GET /v1/deployments/{dep_id}/limits`).
   *
   * The deployment's limits for each of its end users (null: none): API callers by the `user_id` they pass or the
   * person signed in with OAuth, and share link visitors.
   */
  getDeploymentLimits(depId: string, options: CallOptions = {}): Promise<S.EndUserLimits> {
    return this.request("GET", "/v1/deployments/{dep_id}/limits", { ...options, path: { dep_id: depId } });
  }

  /**
   * Get Deployment Oauth (`GET /v1/deployments/{dep_id}/oauth`).
   *
   * Whether people may sign in to the deployment's endpoints and API with OAuth, and the addresses a client and
   * the identity provider need.
   */
  getDeploymentOauth(depId: string, options: CallOptions = {}): Promise<S.OAuthOut> {
    return this.request("GET", "/v1/deployments/{dep_id}/oauth", { ...options, path: { dep_id: depId } });
  }

  /**
   * Get Deployment Run Limit (`GET /v1/deployments/{dep_id}/run-limit`).
   *
   * The deployment's own runs-at-once limit, for everyone together (null: none).
   */
  getDeploymentRunLimit(depId: string, options: CallOptions = {}): Promise<S.RunLimit> {
    return this.request("GET", "/v1/deployments/{dep_id}/run-limit", { ...options, path: { dep_id: depId } });
  }

  /**
   * Get Encryption Key (`GET /v1/org/encryption-key`).
   *
   * Which key wraps the organisation's data key, and whether it can be unwrapped now.
   */
  getEncryptionKey(options: CallOptions = {}): Promise<S.EncryptionKeyOut> {
    return this.request("GET", "/v1/org/encryption-key", { ...options });
  }

  /** Get Experiment (`GET /v1/experiments/{exp_id}`). */
  getExperiment(expId: string, options: CallOptions = {}): Promise<S.ExperimentOut> {
    return this.request("GET", "/v1/experiments/{exp_id}", { ...options, path: { exp_id: expId } });
  }

  /**
   * Get Form (`GET /v1/forms/{token}`).
   *
   * What a form asks for: its title, wording and fields (each with its label and type).
   */
  getForm(token: string, options: CallOptions = {}): Promise<S.FormInfo> {
    return this.request("GET", "/v1/forms/{token}", { ...options, path: { token: token } });
  }

  /**
   * Get Go Live (`GET /v1/workflows/{wf_id}/go-live`).
   *
   * What is left before the workflow does its job on its own: each check with why and a fix.
   */
  getGoLive(wfId: string, options: CallOptions = {}): Promise<S.GoLiveOut> {
    return this.request("GET", "/v1/workflows/{wf_id}/go-live", { ...options, path: { wf_id: wfId } });
  }

  /** Get Group (`GET /scim/v2/Groups/{group_id}`). */
  getGroup(groupId: string, options: CallOptions & { query?: { excludedAttributes?: string | null } } = {}): Promise<unknown> {
    return this.request("GET", "/scim/v2/Groups/{group_id}", { ...options, path: { group_id: groupId } });
  }

  /** Get Incident (`GET /v1/org/incidents/{incident_id}`). */
  getIncident(incidentId: string, options: CallOptions = {}): Promise<S.IncidentOut> {
    return this.request("GET", "/v1/org/incidents/{incident_id}", { ...options, path: { incident_id: incidentId } });
  }

  /**
   * Get Item (`GET /v1/annotation-items/{item_id}`).
   *
   * The run's input, output and scores, and the reviews so far.
   */
  getItem(itemId: string, options: CallOptions = {}): Promise<S.ItemDetail> {
    return this.request("GET", "/v1/annotation-items/{item_id}", { ...options, path: { item_id: itemId } });
  }

  /** Get Knowledge Base (`GET /v1/knowledge/{kb_id}`). */
  getKnowledgeBase(kbId: string, options: CallOptions = {}): Promise<S.KnowledgeBaseOut> {
    return this.request("GET", "/v1/knowledge/{kb_id}", { ...options, path: { kb_id: kbId } });
  }

  /**
   * Get Knowledge Defaults (`GET /v1/projects/{project_id}/knowledge-defaults`).
   *
   * What a new knowledge base uses when it names no chunking (Settings > Knowledge).
   */
  getKnowledgeDefaults(projectId: string, options: CallOptions = {}): Promise<S.KnowledgeDefaults> {
    return this.request("GET", "/v1/projects/{project_id}/knowledge-defaults", { ...options, path: { project_id: projectId } });
  }

  /**
   * Get Library Pin (`GET /v1/projects/{project_id}/library`).
   *
   * Which version of the organisation library this project pins, what it offers, and whether a newer one is out.
   */
  getLibraryPin(projectId: string, options: CallOptions = {}): Promise<S.LibraryPinOut> {
    return this.request("GET", "/v1/projects/{project_id}/library", { ...options, path: { project_id: projectId } });
  }

  /**
   * Get Library Version (`GET /v1/org/library/{library_tag}`).
   *
   * One version with its files' text: read the code before pinning it.
   */
  getLibraryVersion(libraryTag: string, options: CallOptions = {}): Promise<S.LibraryVersionFiles> {
    return this.request("GET", "/v1/org/library/{library_tag}", { ...options, path: { library_tag: libraryTag } });
  }

  /**
   * Get Link (`GET /v1/workflows/{wf_id}/git`).
   *
   * The workflow's Git connection (null when it has none).
   */
  getLink(wfId: string, options: CallOptions = {}): Promise<S.GitLinkOut | null> {
    return this.request("GET", "/v1/workflows/{wf_id}/git", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Get Manifest (`GET /v1/projects/{project_id}/manifest`).
   *
   * The project as files: agentcanvas.yaml (variables, secret names, connections, deployment pins, the organisation
   * library version it pins), per workflow its draft, layout, tests, triggers, gates, datasets, evaluators and online
   * evaluators, its prompts, knowledge bases (settings and sources, not documents) and workspace code; the
   * organisation's policies for those who manage them. Never a secret's value, a connection's or a trigger's secret,
   * token or address.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  getManifest(projectId: string, options: CallOptions & { query?: { format?: "zip" | "json" } } = {}): Promise<{
      files: { [key: string]: string };
    } | Blob> {
    return this.request("GET", "/v1/projects/{project_id}/manifest", { ...options, path: { project_id: projectId }, holdMs: 330000 });
  }

  /**
   * Get Model Defaults (`GET /v1/projects/{project_id}/model-defaults`).
   *
   * The project's models by purpose: chat, judges, simulated users, embeddings, and why each is what it is.
   */
  getModelDefaults(projectId: string, options: CallOptions = {}): Promise<S.ModelDefaultsOut> {
    return this.request("GET", "/v1/projects/{project_id}/model-defaults", { ...options, path: { project_id: projectId } });
  }

  /**
   * Get Notifications (`GET /v1/org/notifications`).
   *
   * Where approval notifications go.
   */
  getNotifications(options: CallOptions = {}): Promise<S.NotificationsOut> {
    return this.request("GET", "/v1/org/notifications", { ...options });
  }

  /**
   * Get Notify Rules (`GET /v1/workflows/{wf_id}/notify-rules`).
   *
   * Where this workflow's results and failure alerts go.
   */
  getNotifyRules(wfId: string, options: CallOptions = {}): Promise<S.NotifyRulesOut> {
    return this.request("GET", "/v1/workflows/{wf_id}/notify-rules", { ...options, path: { wf_id: wfId } });
  }

  /** Get Org Export (`GET /v1/org/export/{export_id}`). */
  getOrgExport(exportId: string, options: CallOptions = {}): Promise<S.ExportOut> {
    return this.request("GET", "/v1/org/export/{export_id}", { ...options, path: { export_id: exportId } });
  }

  /**
   * Get Org Settings (`GET /v1/org/settings`).
   *
   * Organisation settings: its name, how long conversations are kept, and the server's other retentions.
   */
  getOrgSettings(options: CallOptions = {}): Promise<S.OrgSettingsOut> {
    return this.request("GET", "/v1/org/settings", { ...options });
  }

  /**
   * Get Portability (`GET /v1/workflows/{wf_id}/portability`).
   *
   * For each installed framework: can this workflow move to it, and which blocks stop or bend it.
   */
  getPortability(wfId: string, options: CallOptions = {}): Promise<S.PortabilityOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/portability", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Get Project Batch (`GET /v1/batches/{batch_id}`).
   *
   * One bulk run of the project's apps.
   */
  getProjectBatch(batchId: string, options: CallOptions = {}): Promise<S.BatchOut> {
    return this.request("GET", "/v1/batches/{batch_id}", { ...options, path: { batch_id: batchId } });
  }

  /**
   * Get Project Batch Results (`GET /v1/batches/{batch_id}/results`).
   *
   * A bulk run's results as a CSV file or an Excel workbook, as its starter downloads them.
   */
  getProjectBatchResults(batchId: string, options: CallOptions & { query?: { format?: "csv" | "xlsx" } } = {}): Promise<Blob | string> {
    return this.request("GET", "/v1/batches/{batch_id}/results", { ...options, path: { batch_id: batchId } });
  }

  /**
   * Get Project Run Limit (`GET /v1/projects/{project_id}/run-limit`).
   *
   * The project's own runs-at-once limit (null: none).
   */
  getProjectRunLimit(projectId: string, options: CallOptions = {}): Promise<S.RunLimit> {
    return this.request("GET", "/v1/projects/{project_id}/run-limit", { ...options, path: { project_id: projectId } });
  }

  /**
   * Get Prompt (`GET /v1/projects/{project_id}/prompts/{prompt_name}`).
   *
   * A prompt, with its newest version's text.
   */
  getPrompt(projectId: string, promptName: string, options: CallOptions = {}): Promise<S.PromptDetail> {
    return this.request("GET", "/v1/projects/{project_id}/prompts/{prompt_name}", { ...options, path: { project_id: projectId, prompt_name: promptName } });
  }

  /** Get Prompt Version (`GET /v1/projects/{project_id}/prompts/{prompt_name}/versions/{version}`). */
  getPromptVersion(projectId: string, promptName: string, version: number, options: CallOptions = {}): Promise<S.PromptVersionOut> {
    return this.request("GET", "/v1/projects/{project_id}/prompts/{prompt_name}/versions/{version}", { ...options, path: { project_id: projectId, prompt_name: promptName, version: version } });
  }

  /** Get Queue (`GET /v1/annotation-queues/{aq_id}`). */
  getQueue(aqId: string, options: CallOptions = {}): Promise<S.QueueOut> {
    return this.request("GET", "/v1/annotation-queues/{aq_id}", { ...options, path: { aq_id: aqId } });
  }

  /** Get Release Request (`GET /v1/release-requests/{req_id}`). */
  getReleaseRequest(reqId: string, options: CallOptions = {}): Promise<S.ReleaseRequestOut> {
    return this.request("GET", "/v1/release-requests/{req_id}", { ...options, path: { req_id: reqId } });
  }

  /**
   * Get Rollout (`GET /v1/deployments/{dep_id}/rollout`).
   *
   * The deployment's latest rollout, with how its candidate compares with the live version now.
   */
  getRollout(depId: string, options: CallOptions = {}): Promise<S.RolloutOut> {
    return this.request("GET", "/v1/deployments/{dep_id}/rollout", { ...options, path: { dep_id: depId } });
  }

  /**
   * Get Rule (`GET /v1/org/environments/{name}/rule`).
   *
   * An environment's rule (`configured` false: the defaults, no approval needed).
   */
  getRule(name: string, options: CallOptions = {}): Promise<S.ReleaseRule> {
    return this.request("GET", "/v1/org/environments/{name}/rule", { ...options, path: { name: name } });
  }

  /** Get Run (`GET /v1/runs/{run_id}`). */
  getRun(runId: string, options: CallOptions = {}): Promise<S.RunOut> {
    return this.request("GET", "/v1/runs/{run_id}", { ...options, path: { run_id: runId } });
  }

  /**
   * Get Run Policy (`GET /v1/org/run-policy`).
   *
   * The models and connectors the organisation approves: the editor flags others, publishing refuses them and a
   * run that uses one is refused (or, in warn mode, notes it) when it starts.
   */
  getRunPolicy(options: CallOptions = {}): Promise<S.RunPolicyOut> {
    return this.request("GET", "/v1/org/run-policy", { ...options });
  }

  /**
   * Get Sandbox (`GET /v1/projects/{project_id}/sandbox`).
   *
   * The project's sandbox policy (`sandbox.json`) and what this server does with it.
   */
  getSandbox(projectId: string, options: CallOptions = {}): Promise<S.SandboxOut> {
    return this.request("GET", "/v1/projects/{project_id}/sandbox", { ...options, path: { project_id: projectId } });
  }

  /** Get Service Account (`GET /v1/org/service-accounts/{sa_id}`). */
  getServiceAccount(saId: string, options: CallOptions = {}): Promise<S.ServiceAccountOut> {
    return this.request("GET", "/v1/org/service-accounts/{sa_id}", { ...options, path: { sa_id: saId } });
  }

  /** Get Setup (`GET /v1/projects/{project_id}/setup`). */
  getSetup(projectId: string, options: CallOptions = {}): Promise<S.SetupOut> {
    return this.request("GET", "/v1/projects/{project_id}/setup", { ...options, path: { project_id: projectId } });
  }

  /**
   * Get Share (`GET /v1/deployments/{dep_id}/share`).
   *
   * The deployment's share link and chat page settings (sharing starts switched off). Reading them creates
   * nothing: the link is made when the settings are first saved.
   */
  getShare(depId: string, options: CallOptions = {}): Promise<S.ShareOut> {
    return this.request("GET", "/v1/deployments/{dep_id}/share", { ...options, path: { dep_id: depId } });
  }

  /**
   * Get Slack Channel (`GET /v1/deployments/{dep_id}/channels/slack`).
   *
   * The deployment's Slack app: whether it is set up and working, the manifest to create it from, and the two
   * addresses Slack calls. Never its token or secret. Reading it creates nothing.
   */
  getSlackChannel(depId: string, options: CallOptions = {}): Promise<S.SlackOut> {
    return this.request("GET", "/v1/deployments/{dep_id}/channels/slack", { ...options, path: { dep_id: depId } });
  }

  /**
   * Get Spend (`GET /v1/workflows/{wf_id}/spend`).
   *
   * What the workflow's runs spent today and this month (UTC), against its day and month budgets, and its latest
   * cost alerts.
   */
  getSpend(wfId: string, options: CallOptions = {}): Promise<S.SpendOut> {
    return this.request("GET", "/v1/workflows/{wf_id}/spend", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Get Spending Caps (`GET /v1/projects/{project_id}/spending-caps`).
   *
   * The project's spending caps, the organisation's that bind it too, and what the project spent today and this
   * month (UTC), as the caps count it (project admins and organisation admins).
   */
  getSpendingCaps(projectId: string, options: CallOptions = {}): Promise<S.ProjectCapsOut> {
    return this.request("GET", "/v1/projects/{project_id}/spending-caps", { ...options, path: { project_id: projectId } });
  }

  /**
   * Get System Record (`GET /v1/deployments/{dep_id}/system-record`).
   *
   * The deployment's AI-system record: what people wrote (purpose, owner, risk class, data categories, review
   * date) with the evidence read now (version and changes, models and subprocessors, tools and pinned fingerprints,
   * guardrails and policies, approvals, evaluation results, who published it, retention), and reminders (`notes`).
   */
  getSystemRecord(depId: string, options: CallOptions = {}): Promise<S.SystemRecordOut> {
    return this.request("GET", "/v1/deployments/{dep_id}/system-record", { ...options, path: { dep_id: depId } });
  }

  /**
   * Get Teams Channel (`GET /v1/deployments/{dep_id}/channels/teams`).
   *
   * The deployment's Teams bot: whether it is set up and working, and the messaging endpoint for its Azure Bot.
   * Never its client secret. Reading it creates nothing.
   */
  getTeamsChannel(depId: string, options: CallOptions = {}): Promise<S.TeamsOut> {
    return this.request("GET", "/v1/deployments/{dep_id}/channels/teams", { ...options, path: { dep_id: depId } });
  }

  /**
   * Get Teams Package (`GET /v1/deployments/{dep_id}/channels/teams/package`).
   *
   * The Teams app package (manifest.json and two icons, in a zip) to upload in Teams (Apps > Manage your apps >
   * Upload an app) or the Teams admin centre. Needs the bot's App ID; it holds no secret.
   */
  getTeamsPackage(depId: string, options: CallOptions = {}): Promise<Blob> {
    return this.request("GET", "/v1/deployments/{dep_id}/channels/teams/package", { ...options, path: { dep_id: depId } });
  }

  /** Get Thread (`GET /v1/threads/{thread_id}`). */
  getThread(threadId: string, options: CallOptions = {}): Promise<{ [key: string]: unknown }> {
    return this.request("GET", "/v1/threads/{thread_id}", { ...options, path: { thread_id: threadId } });
  }

  /** Get Trace Export (`GET /v1/projects/{project_id}/trace-export`). */
  getTraceExport(projectId: string, options: CallOptions = {}): Promise<S.TraceExportOut> {
    return this.request("GET", "/v1/projects/{project_id}/trace-export", { ...options, path: { project_id: projectId } });
  }

  /** Get User (`GET /scim/v2/Users/{user_id}`). */
  getUser(userId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("GET", "/scim/v2/Users/{user_id}", { ...options, path: { user_id: userId } });
  }

  /** Get Version (`GET /v1/workflows/{wf_id}/versions/{ref}`). */
  getVersion(wfId: string, ref: string, options: CallOptions = {}): Promise<S.VersionDetail> {
    return this.request("GET", "/v1/workflows/{wf_id}/versions/{ref}", { ...options, path: { wf_id: wfId, ref: ref } });
  }

  /** Get Workflow (`GET /v1/workflows/{wf_id}`). */
  getWorkflow(wfId: string, options: CallOptions = {}): Promise<S.WorkflowOut> {
    return this.request("GET", "/v1/workflows/{wf_id}", { ...options, path: { wf_id: wfId } });
  }

  /** Guide Page (`GET /v1/guide/{page}`). */
  guidePage(page: string, options: CallOptions = {}): Promise<S.GuidePage> {
    return this.request("GET", "/v1/guide/{page}", { ...options, path: { page: page } });
  }

  /**
   * Healthz (`GET /healthz`).
   *
   * Liveness probe.
   */
  healthz(options: CallOptions = {}): Promise<{ [key: string]: string }> {
    return this.request("GET", "/healthz", { ...options });
  }

  /**
   * Heartbeat (`POST /v1/workflows/{wf_id}/presence`).
   *
   * This editor tab is here (every few seconds, and when its selection or version changes). Answers with
   * everyone who is. Any role can be present: viewers watch too.
   */
  heartbeat(wfId: string, body: S.Beat, options: CallOptions = {}): Promise<S.Here> {
    return this.request("POST", "/v1/workflows/{wf_id}/presence", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /** Here (`GET /v1/workflows/{wf_id}/presence`). */
  here(wfId: string, options: CallOptions = {}): Promise<S.Here> {
    return this.request("GET", "/v1/workflows/{wf_id}/presence", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Hold Runs (`POST /v1/org/runs/holds`).
   *
   * Hold new runs (admins) without stopping the ones in flight: of the organisation, or of one workflow or
   * deployment. Every server refuses them within 15 seconds (this one at once). Audited with its reason.
   */
  holdRuns(body: S.RunHoldIn, options: KeyedOptions = {}): Promise<S.RunHoldOut> {
    return this.request("POST", "/v1/org/runs/holds", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Hosts (`GET /v1/git/hosts`).
   *
   * The Git hosts a workflow can be connected to, and whether this organisation can use the server's GitHub App.
   */
  hosts(options: CallOptions = {}): Promise<S.GitHostsOut> {
    return this.request("GET", "/v1/git/hosts", { ...options });
  }

  /**
   * Import Agent Spec (`POST /v1/projects/{project_id}/workflows/agent-spec`).
   *
   * A new workflow from an Open Agent Spec flow or agent.
   */
  importAgentSpec(projectId: string, body: S.AgentSpecImport, options: KeyedOptions = {}): Promise<S.AgentSpecImported> {
    return this.request("POST", "/v1/projects/{project_id}/workflows/agent-spec", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Import Examples (`POST /v1/datasets/{ds_id}/import`).
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  importExamples(dsId: string, body: S.ImportIn, options: KeyedOptions = {}): Promise<S.DatasetDetail> {
    return this.request("POST", "/v1/datasets/{ds_id}/import", { ...options, path: { ds_id: dsId }, body, bodyKind: "json", keyed: true, holdMs: 330000 });
  }

  /**
   * Import File (`POST /v1/projects/{project_id}/workflows/import`).
   *
   * A new workflow from another builder's file (Langflow, Flowise, n8n or Open Agent Spec) or OpenAI Agents SDK
   * code, with what changed. The schedules, webhooks and app triggers of an n8n or Flowise file are made with it,
   * switched off.
   */
  importFile(projectId: string, body: S.ImportFile, options: KeyedOptions = {}): Promise<S.Imported> {
    return this.request("POST", "/v1/projects/{project_id}/workflows/import", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Import Pack (`POST /v1/projects/{project_id}/packs/import`).
   *
   * A new workflow from a pack, with what it brings: its workspace files (a file the project has already is kept),
   * dataset, evaluators, saved tests and schedules (switched off). Nothing runs. A pack with code needs
   * `accept_code` (and the permission to change the project's code).
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  importPack(projectId: string, body: S.PackImportIn, options: KeyedOptions = {}): Promise<S.PackImported> {
    return this.request("POST", "/v1/projects/{project_id}/packs/import", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true, holdMs: 900000 });
  }

  /**
   * Import Project (`POST /v1/projects/import`).
   *
   * A new project made from a manifest (409 when its name is taken). Everything apply would create is created;
   * what apply leaves (secrets' values, releases) is listed in `skipped`. When something fails, the new project is
   * deleted again and the error says what.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  importProject(body: S.ManifestImportIn, options: KeyedOptions = {}): Promise<S.ManifestImportOut> {
    return this.request("POST", "/v1/projects/import", { ...options, body, bodyKind: "json", keyed: true, holdMs: 900000 });
  }

  /**
   * Inbox (`GET /v1/inbox`).
   *
   * What waits for a person (or was decided, expired, or withdrawn because the conversation moved past it), of
   * the projects the caller sees, with whether they may decide each: by their role in its project.
   */
  inbox(options: CallOptions & { query?: { status?: "pending" | "decided" | "expired" | "withdrawn"; workflow_id?: string | null; batch_id?: string | null; limit?: number; cursor?: string | null } } = {}): Promise<S.InterruptOut[]> {
    return this.request("GET", "/v1/inbox", { ...options });
  }

  /** Every item of `inbox`, a page (`limit` items) at a time. */
  iterInbox(options: CallOptions & { query?: { status?: "pending" | "decided" | "expired" | "withdrawn"; workflow_id?: string | null; batch_id?: string | null; limit?: number } } = {}): AsyncGenerator<S.InterruptOut> {
    return this.paginate("GET", "/v1/inbox", { ...options }, false);
  }

  /**
   * Inbox Notices (`GET /v1/inbox/notices`).
   *
   * Whether anybody is told when something waits for you: by the organisation, or because you asked.
   */
  inboxNotices(options: CallOptions = {}): Promise<S.InboxNotices> {
    return this.request("GET", "/v1/inbox/notices", { ...options });
  }

  /**
   * Index Runs (`POST /v1/projects/{project_id}/runs/search/index`).
   *
   * Index the project's runs that are not in the search index (from before it, or made with another embedding
   * model), newest first, at most 2000 a call.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  indexRuns(projectId: string, options: CallOptions = {}): Promise<{ [key: string]: number }> {
    return this.request("POST", "/v1/projects/{project_id}/runs/search/index", { ...options, path: { project_id: projectId }, holdMs: 900000 });
  }

  /**
   * Inspect Approval Link (`POST /v1/approval-links/inspect`).
   *
   * What a link is for, and whether it can decide by itself. Changes nothing (it is a POST so the token stays out
   * of the address): opening a link never decides.
   */
  inspectApprovalLink(body: S.LinkIn, options: CallOptions = {}): Promise<S.LinkOut> {
    return this.request("POST", "/v1/approval-links/inspect", { ...options, body, bodyKind: "json" });
  }

  /** Inspect Mcp (`POST /v1/mcp/inspect`). */
  inspectMcp(body: S.McpInspectRequest, options: CallOptions & { query: { project_id: string } }): Promise<S.McpToolInfo[]> {
    return this.request("POST", "/v1/mcp/inspect", { ...options, body, bodyKind: "json" });
  }

  /**
   * Inspect Pack (`POST /v1/projects/{project_id}/packs/inspect`).
   *
   * What a pack holds and needs, its code to review, and which of its files the project already has (those are
   * kept); changes nothing.
   */
  inspectPack(projectId: string, body: S.PackSource, options: CallOptions = {}): Promise<S.PackPreview> {
    return this.request("POST", "/v1/projects/{project_id}/packs/inspect", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Ir Schema (`GET /v1/ir-schema`).
   *
   * JSON Schema of the Graph IR (the web app generates its TypeScript types from it).
   */
  irSchema(options: CallOptions = {}): Promise<{ [key: string]: unknown }> {
    return this.request("GET", "/v1/ir-schema", { ...options });
  }

  /** Items (`GET /v1/memory/items`). */
  items(options: CallOptions & { query: { namespace: string; q?: string | null; limit?: number; cursor?: string | null } }): Promise<S.MemoryItem[]> {
    return this.request("GET", "/v1/memory/items", { ...options });
  }

  /** Every item of `items`, a page (`limit` items) at a time. */
  iterItems(options: CallOptions & { query: { namespace: string; q?: string | null; limit?: number } }): AsyncGenerator<S.MemoryItem> {
    return this.paginate("GET", "/v1/memory/items", { ...options }, false);
  }

  /**
   * Leave (`DELETE /v1/workflows/{wf_id}/presence/{session_id}`).
   *
   * This tab closed.
   */
  leave(wfId: string, sessionId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/workflows/{wf_id}/presence/{session_id}", { ...options, path: { wf_id: wfId, session_id: sessionId } });
  }

  /**
   * List Action Connections (`GET /v1/projects/{project_id}/action-connections`).
   *
   * The project's action connections, by name (secrets are never returned: only which are set).
   */
  listActionConnections(projectId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.ActionConnectionOut[]> {
    return this.request("GET", "/v1/projects/{project_id}/action-connections", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `listActionConnections`, a page (`limit` items) at a time. */
  iterListActionConnections(projectId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.ActionConnectionOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/action-connections", { ...options, path: { project_id: projectId } }, false);
  }

  /**
   * List Agent Frameworks (`GET /v1/agent-frameworks`).
   *
   * Frameworks an Agent block can be designed for: generated in that framework's own code, and the agent
   * platforms it can be exported to.
   */
  listAgentFrameworks(options: CallOptions = {}): Promise<S.AgentFrameworkOut[]> {
    return this.request("GET", "/v1/agent-frameworks", { ...options });
  }

  /** List Alerts (`GET /v1/workflows/{wf_id}/alerts`). */
  listAlerts(wfId: string, options: CallOptions & { query?: { state?: "open" | "all"; limit?: number; cursor?: string | null } } = {}): Promise<S.AlertOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/alerts", { ...options, path: { wf_id: wfId } });
  }

  /** Every item of `listAlerts`, a page (`limit` items) at a time. */
  iterListAlerts(wfId: string, options: CallOptions & { query?: { state?: "open" | "all"; limit?: number } } = {}): AsyncGenerator<S.AlertOut> {
    return this.paginate("GET", "/v1/workflows/{wf_id}/alerts", { ...options, path: { wf_id: wfId } }, false);
  }

  /**
   * List App Runs (`GET /v1/apps/{app_id}/runs`).
   *
   * Your own runs of this app, newest first: nobody else's.
   */
  listAppRuns(appId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.AppRunOut[]> {
    return this.request("GET", "/v1/apps/{app_id}/runs", { ...options, path: { app_id: appId } });
  }

  /** Every item of `listAppRuns`, a page (`limit` items) at a time. */
  iterListAppRuns(appId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.AppRunOut> {
    return this.paginate("GET", "/v1/apps/{app_id}/runs", { ...options, path: { app_id: appId } }, false);
  }

  /**
   * List App Summary Links (`GET /v1/apps/{app_id}/runs/{app_run_id}/summary-links`).
   *
   * The summary links of one of your runs of this app.
   */
  listAppSummaryLinks(appId: string, appRunId: string, options: CallOptions = {}): Promise<S.SummaryLinkOut[]> {
    return this.request("GET", "/v1/apps/{app_id}/runs/{app_run_id}/summary-links", { ...options, path: { app_id: appId, app_run_id: appRunId } });
  }

  /**
   * List Apps (`GET /v1/apps`).
   *
   * The apps shared with you: those of your organisation for everyone, and those of the projects you see.
   */
  listApps(options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.AppCard[]> {
    return this.request("GET", "/v1/apps", { ...options });
  }

  /** Every item of `listApps`, a page (`limit` items) at a time. */
  iterListApps(options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.AppCard> {
    return this.paginate("GET", "/v1/apps", { ...options }, false);
  }

  /**
   * List Batch Rows (`GET /v1/apps/{app_id}/batches/{app_batch_id}/rows`).
   *
   * The rows of one of your bulk runs, in the file's order: each one's state, input and result. Open a row's run
   * with `GET /v1/apps/{app_id}/runs/{run_id}`.
   */
  listBatchRows(appId: string, appBatchId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.BatchRowPage> {
    return this.request("GET", "/v1/apps/{app_id}/batches/{app_batch_id}/rows", { ...options, path: { app_id: appId, app_batch_id: appBatchId } });
  }

  /** Every item of `listBatchRows`, a page (`limit` items) at a time. */
  iterListBatchRows(appId: string, appBatchId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.BatchRowOut> {
    return this.paginate("GET", "/v1/apps/{app_id}/batches/{app_batch_id}/rows", { ...options, path: { app_id: appId, app_batch_id: appBatchId } }, true);
  }

  /**
   * List Batches (`GET /v1/apps/{app_id}/batches`).
   *
   * Your bulk runs of this app, newest first: nobody else's.
   */
  listBatches(appId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.BatchPage> {
    return this.request("GET", "/v1/apps/{app_id}/batches", { ...options, path: { app_id: appId } });
  }

  /** Every item of `listBatches`, a page (`limit` items) at a time. */
  iterListBatches(appId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.BatchOut> {
    return this.paginate("GET", "/v1/apps/{app_id}/batches", { ...options, path: { app_id: appId } }, true);
  }

  /**
   * List Bridges (`GET /v1/workflows/{wf_id}/bridges`).
   *
   * The other frameworks a whole workflow can be exported to through Agent Spec, and what does not carry over.
   */
  listBridges(wfId: string, options: CallOptions & { query?: { version?: string | null } } = {}): Promise<S.BridgesOut> {
    return this.request("GET", "/v1/workflows/{wf_id}/bridges", { ...options, path: { wf_id: wfId } });
  }

  /**
   * List Chunks (`GET /v1/knowledge/{kb_id}/documents/{doc_id}/chunks`).
   *
   * How the document was split (200 chunks at a time).
   */
  listChunks(kbId: string, docId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.ChunkOut[]> {
    return this.request("GET", "/v1/knowledge/{kb_id}/documents/{doc_id}/chunks", { ...options, path: { kb_id: kbId, doc_id: docId } });
  }

  /** Every item of `listChunks`, a page (`limit` items) at a time. */
  iterListChunks(kbId: string, docId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.ChunkOut> {
    return this.paginate("GET", "/v1/knowledge/{kb_id}/documents/{doc_id}/chunks", { ...options, path: { kb_id: kbId, doc_id: docId } }, false);
  }

  /**
   * List Clients (`GET /v1/connections/clients`).
   *
   * The client credentials this organisation uses to sign in to app connectors' servers (admins).
   */
  listClients(options: CallOptions = {}): Promise<S.ClientsOut> {
    return this.request("GET", "/v1/connections/clients", { ...options });
  }

  /**
   * List Connections (`GET /v1/connections`).
   *
   * Your connections and the organisation's service connections (admins also see everyone's).
   */
  listConnections(options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.ConnectionOut[]> {
    return this.request("GET", "/v1/connections", { ...options });
  }

  /** Every item of `listConnections`, a page (`limit` items) at a time. */
  iterListConnections(options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.ConnectionOut> {
    return this.paginate("GET", "/v1/connections", { ...options }, false);
  }

  /**
   * List Connectors (`GET /v1/connectors`).
   *
   * The business connectors this server ships, with this organisation's set-up and your connection to each.
   */
  listConnectors(options: CallOptions = {}): Promise<S.ConnectorCatalogueOut> {
    return this.request("GET", "/v1/connectors", { ...options });
  }

  /**
   * List Threads (`GET /v1/workflows/{wf_id}/copilot/threads`).
   *
   * The person's Copilot conversations about this workflow, newest first.
   */
  listCopilotThreads(wfId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.CopilotThreadOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/copilot/threads", { ...options, path: { wf_id: wfId } });
  }

  /** Every item of `listCopilotThreads`, a page (`limit` items) at a time. */
  iterListCopilotThreads(wfId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.CopilotThreadOut> {
    return this.paginate("GET", "/v1/workflows/{wf_id}/copilot/threads", { ...options, path: { wf_id: wfId } }, false);
  }

  /**
   * List Dataset Versions (`GET /v1/datasets/{ds_id}/versions`).
   *
   * The dataset's versions, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`, `Link`).
   */
  listDatasetVersions(dsId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null; before?: number | null } } = {}): Promise<S.DatasetVersionOut[]> {
    return this.request("GET", "/v1/datasets/{ds_id}/versions", { ...options, path: { ds_id: dsId } });
  }

  /** Every item of `listDatasetVersions`, a page (`limit` items) at a time. */
  iterListDatasetVersions(dsId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.DatasetVersionOut> {
    return this.paginate("GET", "/v1/datasets/{ds_id}/versions", { ...options, path: { ds_id: dsId } }, false);
  }

  /**
   * List Datasets (`GET /v1/workflows/{wf_id}/datasets`).
   *
   * The workflow's datasets; a page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).
   */
  listDatasets(wfId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.DatasetOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/datasets", { ...options, path: { wf_id: wfId } });
  }

  /** Every item of `listDatasets`, a page (`limit` items) at a time. */
  iterListDatasets(wfId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.DatasetOut> {
    return this.paginate("GET", "/v1/workflows/{wf_id}/datasets", { ...options, path: { wf_id: wfId } }, false);
  }

  /**
   * List Deliveries (`GET /v1/org/webhooks/{hook_id}/deliveries`).
   *
   * The webhook's deliveries, newest first (kept 30 days), a page at a time (the next page's cursor:
   * `X-Next-Cursor`, `Link`).
   */
  listDeliveries(hookId: string, options: CallOptions & { query?: { status?: string | null; before?: string | null; limit?: number; cursor?: string | null } } = {}): Promise<S.WebhookDeliveryOut[]> {
    return this.request("GET", "/v1/org/webhooks/{hook_id}/deliveries", { ...options, path: { hook_id: hookId } });
  }

  /** Every item of `listDeliveries`, a page (`limit` items) at a time. */
  iterListDeliveries(hookId: string, options: CallOptions & { query?: { status?: string | null; limit?: number } } = {}): AsyncGenerator<S.WebhookDeliveryOut> {
    return this.paginate("GET", "/v1/org/webhooks/{hook_id}/deliveries", { ...options, path: { hook_id: hookId } }, false);
  }

  /**
   * List Deployment Keys (`GET /v1/deployments/{dep_id}/keys`).
   *
   * The deployment's API keys, newest first, with revoked and expired ones (builders).
   */
  listDeploymentKeys(depId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.DeploymentKeyOut[]> {
    return this.request("GET", "/v1/deployments/{dep_id}/keys", { ...options, path: { dep_id: depId } });
  }

  /** Every item of `listDeploymentKeys`, a page (`limit` items) at a time. */
  iterListDeploymentKeys(depId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.DeploymentKeyOut> {
    return this.paginate("GET", "/v1/deployments/{dep_id}/keys", { ...options, path: { dep_id: depId } }, false);
  }

  /** List Deployments (`GET /v1/workflows/{wf_id}/deployments`). */
  listDeployments(wfId: string, options: CallOptions = {}): Promise<S.DeploymentOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/deployments", { ...options, path: { wf_id: wfId } });
  }

  /**
   * List Digests (`GET /v1/projects/{project_id}/run-digests`).
   *
   * The project's weekly run digests, newest first. One is made each Monday for the week before, when the
   * project had runs in it.
   */
  listDigests(projectId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.RunDigestOut[]> {
    return this.request("GET", "/v1/projects/{project_id}/run-digests", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `listDigests`, a page (`limit` items) at a time. */
  iterListDigests(projectId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.RunDigestOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/run-digests", { ...options, path: { project_id: projectId } }, false);
  }

  /** List Documents (`GET /v1/knowledge/{kb_id}/documents`). */
  listDocuments(kbId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.DocumentOut[]> {
    return this.request("GET", "/v1/knowledge/{kb_id}/documents", { ...options, path: { kb_id: kbId } });
  }

  /** Every item of `listDocuments`, a page (`limit` items) at a time. */
  iterListDocuments(kbId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.DocumentOut> {
    return this.paginate("GET", "/v1/knowledge/{kb_id}/documents", { ...options, path: { kb_id: kbId } }, false);
  }

  /**
   * List Draft Triggers (`GET /v1/org/draft-triggers`).
   *
   * The organisation's triggers that run a draft instead of what an environment serves, past release gates,
   * approvals and environment policies, in the projects you see. `PATCH /triggers/{id}` with `environment` binds one.
   */
  listDraftTriggers(options: CallOptions = {}): Promise<S.DraftTriggerOut[]> {
    return this.request("GET", "/v1/org/draft-triggers", { ...options });
  }

  /** List Evaluators (`GET /v1/workflows/{wf_id}/evaluators`). */
  listEvaluators(wfId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.EvaluatorOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/evaluators", { ...options, path: { wf_id: wfId } });
  }

  /** Every item of `listEvaluators`, a page (`limit` items) at a time. */
  iterListEvaluators(wfId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.EvaluatorOut> {
    return this.paginate("GET", "/v1/workflows/{wf_id}/evaluators", { ...options, path: { wf_id: wfId } }, false);
  }

  /**
   * List Experiments (`GET /v1/workflows/{wf_id}/experiments`).
   *
   * The workflow's experiments, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`,
   * `Link`).
   */
  listExperiments(wfId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null; before?: string | null } } = {}): Promise<S.ExperimentOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/experiments", { ...options, path: { wf_id: wfId } });
  }

  /** Every item of `listExperiments`, a page (`limit` items) at a time. */
  iterListExperiments(wfId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.ExperimentOut> {
    return this.paginate("GET", "/v1/workflows/{wf_id}/experiments", { ...options, path: { wf_id: wfId } }, false);
  }

  /** List Files (`GET /v1/projects/{project_id}/files`). */
  listFiles(projectId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.WorkspaceFileOut[]> {
    return this.request("GET", "/v1/projects/{project_id}/files", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `listFiles`, a page (`limit` items) at a time. */
  iterListFiles(projectId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.WorkspaceFileOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/files", { ...options, path: { project_id: projectId } }, false);
  }

  /**
   * List Gallery (`GET /v1/gallery`).
   *
   * The organisation's own packs, then the ones that come with the server or, when it names a public gallery, that
   * one's: a public gallery that cannot be read just now leaves the organisation's list as it is and says why.
   */
  listGallery(options: CallOptions = {}): Promise<S.GalleryOut> {
    return this.request("GET", "/v1/gallery", { ...options });
  }

  /** List Gates (`GET /v1/workflows/{wf_id}/gates`). */
  listGates(wfId: string, options: CallOptions = {}): Promise<S.GateOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/gates", { ...options, path: { wf_id: wfId } });
  }

  /** List Groups (`GET /scim/v2/Groups`). */
  listGroups(options: CallOptions & { query?: { filter?: string | null; startIndex?: number | null; count?: number | null; excludedAttributes?: string | null } } = {}): Promise<unknown> {
    return this.request("GET", "/scim/v2/Groups", { ...options });
  }

  /**
   * List Guard Connections (`GET /v1/org/guard-connections`).
   *
   * The organisation's guard connections, by name (keys are never returned: only which are set).
   */
  listGuardConnections(options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.GuardConnectionOut[]> {
    return this.request("GET", "/v1/org/guard-connections", { ...options });
  }

  /** Every item of `listGuardConnections`, a page (`limit` items) at a time. */
  iterListGuardConnections(options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.GuardConnectionOut> {
    return this.paginate("GET", "/v1/org/guard-connections", { ...options }, false);
  }

  /**
   * List Guide (`GET /v1/guide`).
   *
   * The guide's pages, the introduction first.
   */
  listGuide(options: CallOptions = {}): Promise<S.GuidePageRef[]> {
    return this.request("GET", "/v1/guide", { ...options });
  }

  /**
   * List Incidents (`GET /v1/org/incidents`).
   *
   * The register, newest first; filtered by status or deployment.
   */
  listIncidents(options: CallOptions & { query?: { status?: "draft" | "open" | "closed" | "dismissed" | null; deployment_id?: string | null; limit?: number; cursor?: string | null } } = {}): Promise<S.IncidentPage> {
    return this.request("GET", "/v1/org/incidents", { ...options });
  }

  /** Every item of `listIncidents`, a page (`limit` items) at a time. */
  iterListIncidents(options: CallOptions & { query?: { status?: "draft" | "open" | "closed" | "dismissed" | null; deployment_id?: string | null; limit?: number } } = {}): AsyncGenerator<S.IncidentOut> {
    return this.paginate("GET", "/v1/org/incidents", { ...options }, true);
  }

  /**
   * List Items (`GET /v1/annotation-queues/{aq_id}/items`).
   *
   * Oldest first, so reviewers work through the queue in order.
   */
  listItems(aqId: string, options: CallOptions & { query?: { status?: "pending" | "done" | "all"; limit?: number; cursor?: string | null } } = {}): Promise<S.ItemOut[]> {
    return this.request("GET", "/v1/annotation-queues/{aq_id}/items", { ...options, path: { aq_id: aqId } });
  }

  /** Every item of `listItems`, a page (`limit` items) at a time. */
  iterListItems(aqId: string, options: CallOptions & { query?: { status?: "pending" | "done" | "all"; limit?: number } } = {}): AsyncGenerator<S.ItemOut> {
    return this.paginate("GET", "/v1/annotation-queues/{aq_id}/items", { ...options, path: { aq_id: aqId } }, false);
  }

  /** List Knowledge Bases (`GET /v1/projects/{project_id}/knowledge`). */
  listKnowledgeBases(projectId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.KnowledgeBaseOut[]> {
    return this.request("GET", "/v1/projects/{project_id}/knowledge", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `listKnowledgeBases`, a page (`limit` items) at a time. */
  iterListKnowledgeBases(projectId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.KnowledgeBaseOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/knowledge", { ...options, path: { project_id: projectId } }, false);
  }

  /**
   * List Knowledge Sources (`GET /v1/knowledge/{kb_id}/sources`).
   *
   * The folders and buckets the knowledge base keeps in step with.
   */
  listKnowledgeSources(kbId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.SourceOut[]> {
    return this.request("GET", "/v1/knowledge/{kb_id}/sources", { ...options, path: { kb_id: kbId } });
  }

  /** Every item of `listKnowledgeSources`, a page (`limit` items) at a time. */
  iterListKnowledgeSources(kbId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.SourceOut> {
    return this.paginate("GET", "/v1/knowledge/{kb_id}/sources", { ...options, path: { kb_id: kbId } }, false);
  }

  /**
   * List Legal Holds (`GET /v1/org/legal-holds`).
   *
   * The organisation's legal holds in force (with `released`, those released before too), newest first.
   */
  listLegalHolds(options: CallOptions & { query?: { released?: boolean; limit?: number; cursor?: string | null } } = {}): Promise<S.LegalHoldPage> {
    return this.request("GET", "/v1/org/legal-holds", { ...options });
  }

  /** Every item of `listLegalHolds`, a page (`limit` items) at a time. */
  iterListLegalHolds(options: CallOptions & { query?: { released?: boolean; limit?: number } } = {}): AsyncGenerator<S.LegalHoldOut> {
    return this.paginate("GET", "/v1/org/legal-holds", { ...options }, true);
  }

  /**
   * List Library Versions (`GET /v1/org/library`).
   *
   * The organisation library's versions, newest first, with the blocks, tools and scripts each one offers.
   */
  listLibraryVersions(options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.LibraryPage> {
    return this.request("GET", "/v1/org/library", { ...options });
  }

  /** Every item of `listLibraryVersions`, a page (`limit` items) at a time. */
  iterListLibraryVersions(options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.LibraryVersionOut> {
    return this.paginate("GET", "/v1/org/library", { ...options }, true);
  }

  /**
   * List Members (`GET /v1/org/members`).
   *
   * The organisation's members; a page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).
   */
  listMembers(options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.MemberOut[]> {
    return this.request("GET", "/v1/org/members", { ...options });
  }

  /** Every item of `listMembers`, a page (`limit` items) at a time. */
  iterListMembers(options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.MemberOut> {
    return this.paginate("GET", "/v1/org/members", { ...options }, false);
  }

  /** List Online (`GET /v1/deployments/{dep_id}/online-evaluators`). */
  listOnline(depId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.OnlineOut[]> {
    return this.request("GET", "/v1/deployments/{dep_id}/online-evaluators", { ...options, path: { dep_id: depId } });
  }

  /** Every item of `listOnline`, a page (`limit` items) at a time. */
  iterListOnline(depId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.OnlineOut> {
    return this.paginate("GET", "/v1/deployments/{dep_id}/online-evaluators", { ...options, path: { dep_id: depId } }, false);
  }

  /**
   * List Org Exports (`GET /v1/org/export`).
   *
   * The organisation's exports, newest first.
   */
  listOrgExports(options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.ExportOut[]> {
    return this.request("GET", "/v1/org/export", { ...options });
  }

  /** Every item of `listOrgExports`, a page (`limit` items) at a time. */
  iterListOrgExports(options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.ExportOut> {
    return this.paginate("GET", "/v1/org/export", { ...options }, false);
  }

  /**
   * List Org Guards (`GET /v1/org/guards`).
   *
   * The organisation's guards: checked on every run they cover, whatever the workflow says.
   */
  listOrgGuards(options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.OrgGuardOut[]> {
    return this.request("GET", "/v1/org/guards", { ...options });
  }

  /** Every item of `listOrgGuards`, a page (`limit` items) at a time. */
  iterListOrgGuards(options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.OrgGuardOut> {
    return this.paginate("GET", "/v1/org/guards", { ...options }, false);
  }

  /**
   * List Org Models (`GET /v1/org/models`).
   *
   * Every model the organisation can use: the catalogue's, as the organisation changed them, and its own; with
   * prices, dates, regions, and whether each is approved or blocked.
   */
  listOrgModels(options: CallOptions = {}): Promise<S.OrgModelsOut> {
    return this.request("GET", "/v1/org/models", { ...options });
  }

  /**
   * List Permissions (`GET /v1/org/permissions`).
   *
   * Every permission a role may have, weakest level first.
   */
  listPermissions(options: CallOptions = {}): Promise<S.PermissionOut[]> {
    return this.request("GET", "/v1/org/permissions", { ...options });
  }

  /**
   * List Policies (`GET /v1/org/policies`).
   *
   * The organisation's workflow policies, checked by the validator and when publishing.
   */
  listPolicies(options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.PolicyOut[]> {
    return this.request("GET", "/v1/org/policies", { ...options });
  }

  /** Every item of `listPolicies`, a page (`limit` items) at a time. */
  iterListPolicies(options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.PolicyOut> {
    return this.paginate("GET", "/v1/org/policies", { ...options }, false);
  }

  /**
   * List Project Batches (`GET /v1/projects/{project_id}/batches`).
   *
   * Every bulk run of the project's apps, newest first: who started it, how far it is, why it waits.
   */
  listProjectBatches(projectId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.BatchPage> {
    return this.request("GET", "/v1/projects/{project_id}/batches", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `listProjectBatches`, a page (`limit` items) at a time. */
  iterListProjectBatches(projectId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.BatchOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/batches", { ...options, path: { project_id: projectId } }, true);
  }

  /**
   * List Project Members (`GET /v1/projects/{project_id}/members`).
   *
   * The people and SCIM groups bound to the project, with their role there. Organisation admins are admins of every
   * project without being listed.
   */
  listProjectMembers(projectId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.ProjectMemberOut[]> {
    return this.request("GET", "/v1/projects/{project_id}/members", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `listProjectMembers`, a page (`limit` items) at a time. */
  iterListProjectMembers(projectId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.ProjectMemberOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/members", { ...options, path: { project_id: projectId } }, false);
  }

  /**
   * List Projects (`GET /v1/projects`).
   *
   * The projects you see (all of the organisation's, unless its projects are private), with your role in each; a
   * page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).
   */
  listProjects(options: CallOptions & { query?: { workspace_id?: string | null; limit?: number | null; cursor?: string | null } } = {}): Promise<S.ProjectOut[]> {
    return this.request("GET", "/v1/projects", { ...options });
  }

  /** Every item of `listProjects`, a page (`limit` items) at a time. */
  iterListProjects(options: CallOptions & { query?: { workspace_id?: string | null; limit?: number | null } } = {}): AsyncGenerator<S.ProjectOut> {
    return this.paginate("GET", "/v1/projects", { ...options }, false);
  }

  /**
   * List Prompt Versions (`GET /v1/projects/{project_id}/prompts/{prompt_name}/versions`).
   *
   * A prompt's versions, newest first, with their text.
   */
  listPromptVersions(projectId: string, promptName: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.PromptVersionPage> {
    return this.request("GET", "/v1/projects/{project_id}/prompts/{prompt_name}/versions", { ...options, path: { project_id: projectId, prompt_name: promptName } });
  }

  /** Every item of `listPromptVersions`, a page (`limit` items) at a time. */
  iterListPromptVersions(projectId: string, promptName: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.PromptVersionOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/prompts/{prompt_name}/versions", { ...options, path: { project_id: projectId, prompt_name: promptName } }, true);
  }

  /**
   * List Prompts (`GET /v1/projects/{project_id}/prompts`).
   *
   * The project's saved prompts, by name.
   */
  listPrompts(projectId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.PromptPage> {
    return this.request("GET", "/v1/projects/{project_id}/prompts", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `listPrompts`, a page (`limit` items) at a time. */
  iterListPrompts(projectId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.PromptOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/prompts", { ...options, path: { project_id: projectId } }, true);
  }

  /** List Queues (`GET /v1/workflows/{wf_id}/annotation-queues`). */
  listQueues(wfId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.QueueOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/annotation-queues", { ...options, path: { wf_id: wfId } });
  }

  /** Every item of `listQueues`, a page (`limit` items) at a time. */
  iterListQueues(wfId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.QueueOut> {
    return this.paginate("GET", "/v1/workflows/{wf_id}/annotation-queues", { ...options, path: { wf_id: wfId } }, false);
  }

  /**
   * List Recipes (`GET /v1/recipes`).
   *
   * The outcome wizards: what each one does, its plain questions and what applying it makes.
   */
  listRecipes(options: CallOptions = {}): Promise<S.RecipeOut[]> {
    return this.request("GET", "/v1/recipes", { ...options });
  }

  /** List Red Team Schedules (`GET /v1/workflows/{wf_id}/red-team/schedules`). */
  listRedTeamSchedules(wfId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.ScheduleOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/red-team/schedules", { ...options, path: { wf_id: wfId } });
  }

  /** Every item of `listRedTeamSchedules`, a page (`limit` items) at a time. */
  iterListRedTeamSchedules(wfId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.ScheduleOut> {
    return this.paginate("GET", "/v1/workflows/{wf_id}/red-team/schedules", { ...options, path: { wf_id: wfId } }, false);
  }

  /**
   * List Release Requests (`GET /v1/release-requests`).
   *
   * Release requests in the projects the caller sees, newest first; each says whether the caller may approve it.
   * The Inbox shows the pending ones. A page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).
   */
  listReleaseRequests(options: CallOptions & { query?: { status?: "pending" | "approved" | "rejected" | "withdrawn" | "expired" | null; workflow_id?: string | null; limit?: number | null; cursor?: string | null } } = {}): Promise<S.ReleaseRequestOut[]> {
    return this.request("GET", "/v1/release-requests", { ...options });
  }

  /** Every item of `listReleaseRequests`, a page (`limit` items) at a time. */
  iterListReleaseRequests(options: CallOptions & { query?: { status?: "pending" | "approved" | "rejected" | "withdrawn" | "expired" | null; workflow_id?: string | null; limit?: number | null } } = {}): AsyncGenerator<S.ReleaseRequestOut> {
    return this.paginate("GET", "/v1/release-requests", { ...options }, false);
  }

  /**
   * List Releases (`GET /v1/deployments/{dep_id}/releases`).
   *
   * The deployment's releases (publish, promote, rollback), newest first; a page at a time with `limit` and
   * `cursor` (`X-Next-Cursor`, `Link`).
   */
  listReleases(depId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.DeploymentReleaseOut[]> {
    return this.request("GET", "/v1/deployments/{dep_id}/releases", { ...options, path: { dep_id: depId } });
  }

  /** Every item of `listReleases`, a page (`limit` items) at a time. */
  iterListReleases(depId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.DeploymentReleaseOut> {
    return this.paginate("GET", "/v1/deployments/{dep_id}/releases", { ...options, path: { dep_id: depId } }, false);
  }

  /**
   * List Roles (`GET /v1/org/roles`).
   *
   * The roles a member or project binding may have: the five built-in ones, the ready-made auditor and
   * publisher, then the organisation's own.
   */
  listRoles(options: CallOptions = {}): Promise<S.RoleOut[]> {
    return this.request("GET", "/v1/org/roles", { ...options });
  }

  /**
   * List Rollouts (`GET /v1/deployments/{dep_id}/rollouts`).
   *
   * The deployment's rollouts, newest first (without comparisons), a page at a time.
   */
  listRollouts(depId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.RolloutPage> {
    return this.request("GET", "/v1/deployments/{dep_id}/rollouts", { ...options, path: { dep_id: depId } });
  }

  /** Every item of `listRollouts`, a page (`limit` items) at a time. */
  iterListRollouts(depId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.RolloutOut> {
    return this.paginate("GET", "/v1/deployments/{dep_id}/rollouts", { ...options, path: { dep_id: depId } }, true);
  }

  /**
   * List Rules (`GET /v1/org/environment-rules`).
   *
   * The organisation's environment rules (an environment without one takes releases as before).
   */
  listRules(options: CallOptions = {}): Promise<S.ReleaseRule[]> {
    return this.request("GET", "/v1/org/environment-rules", { ...options });
  }

  /** List Secrets (`GET /v1/projects/{project_id}/secrets`). */
  listSecrets(projectId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.SecretOut[]> {
    return this.request("GET", "/v1/projects/{project_id}/secrets", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `listSecrets`, a page (`limit` items) at a time. */
  iterListSecrets(projectId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.SecretOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/secrets", { ...options, path: { project_id: projectId } }, false);
  }

  /**
   * List Service Account Tokens (`GET /v1/org/service-accounts/{sa_id}/tokens`).
   *
   * The account's tokens, newest first: revoked, expired and exchanged ones too.
   */
  listServiceAccountTokens(saId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.ServiceAccountTokenOut[]> {
    return this.request("GET", "/v1/org/service-accounts/{sa_id}/tokens", { ...options, path: { sa_id: saId } });
  }

  /** Every item of `listServiceAccountTokens`, a page (`limit` items) at a time. */
  iterListServiceAccountTokens(saId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.ServiceAccountTokenOut> {
    return this.paginate("GET", "/v1/org/service-accounts/{sa_id}/tokens", { ...options, path: { sa_id: saId } }, false);
  }

  /**
   * List Service Accounts (`GET /v1/org/service-accounts`).
   *
   * The organisation's service accounts, by name (admins).
   */
  listServiceAccounts(options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.ServiceAccountOut[]> {
    return this.request("GET", "/v1/org/service-accounts", { ...options });
  }

  /** Every item of `listServiceAccounts`, a page (`limit` items) at a time. */
  iterListServiceAccounts(options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.ServiceAccountOut> {
    return this.paginate("GET", "/v1/org/service-accounts", { ...options }, false);
  }

  /**
   * List Service Connections (`GET /v1/org/connectors/{connector_id}/connections`).
   *
   * The organisation's service connections to an app (admins): which projects and environment each is for, and the
   * workflows and app triggers that use each now. The default one comes first.
   */
  listServiceConnections(connectorId: string, options: CallOptions = {}): Promise<S.ServiceConnectionOut[]> {
    return this.request("GET", "/v1/org/connectors/{connector_id}/connections", { ...options, path: { connector_id: connectorId } });
  }

  /**
   * List Summary Links (`GET /v1/runs/{run_id}/summary-links`).
   *
   * The run's summary links, newest first (their tokens are not kept, so not shown).
   */
  listSummaryLinks(runId: string, options: CallOptions = {}): Promise<S.SummaryLinkOut[]> {
    return this.request("GET", "/v1/runs/{run_id}/summary-links", { ...options, path: { run_id: runId } });
  }

  /**
   * List Table Rows (`GET /v1/projects/{project_id}/tables/{table_id}/rows`).
   *
   * A page of the table's rows, newest first.
   */
  listTableRows(projectId: string, tableId: string, options: CallOptions & { query?: { limit?: number; offset?: number } } = {}): Promise<S.RowsOut> {
    return this.request("GET", "/v1/projects/{project_id}/tables/{table_id}/rows", { ...options, path: { project_id: projectId, table_id: tableId } });
  }

  /**
   * List Tables (`GET /v1/projects/{project_id}/tables`).
   *
   * The project's tables, by name, with how many rows each has.
   */
  listTables(projectId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.TableOut[]> {
    return this.request("GET", "/v1/projects/{project_id}/tables", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `listTables`, a page (`limit` items) at a time. */
  iterListTables(projectId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.TableOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/tables", { ...options, path: { project_id: projectId } }, false);
  }

  /**
   * List Test Cases (`GET /v1/workflows/{wf_id}/test-cases`).
   *
   * The workflow's test cases; a page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).
   */
  listTestCases(wfId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.TestCaseOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/test-cases", { ...options, path: { wf_id: wfId } });
  }

  /** Every item of `listTestCases`, a page (`limit` items) at a time. */
  iterListTestCases(wfId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.TestCaseOut> {
    return this.paginate("GET", "/v1/workflows/{wf_id}/test-cases", { ...options, path: { wf_id: wfId } }, false);
  }

  /**
   * List Threads (`GET /v1/threads`).
   *
   * Conversations (threads) newest first, each with its workflow's name and a summary of its runs: of the projects
   * the caller sees. Read from the database's read-only copy when there is one (AGENTCANVAS_DATABASE_READ_URL).
   */
  listThreads(options: CallOptions & { query?: { workflow_id?: string | null; project_id?: string | null; status?: string | null; since?: string | null; until?: string | null; limit?: number; cursor?: string | null } } = {}): Promise<S.ThreadPage> {
    return this.request("GET", "/v1/threads", { ...options });
  }

  /** Every item of `listThreads`, a page (`limit` items) at a time. */
  iterListThreads(options: CallOptions & { query?: { workflow_id?: string | null; project_id?: string | null; status?: string | null; since?: string | null; until?: string | null; limit?: number } } = {}): AsyncGenerator<S.ThreadOut> {
    return this.paginate("GET", "/v1/threads", { ...options }, true);
  }

  /** List Triggers (`GET /v1/workflows/{wf_id}/triggers`). */
  listTriggers(wfId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.TriggerOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/triggers", { ...options, path: { wf_id: wfId } });
  }

  /** Every item of `listTriggers`, a page (`limit` items) at a time. */
  iterListTriggers(wfId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.TriggerOut> {
    return this.paginate("GET", "/v1/workflows/{wf_id}/triggers", { ...options, path: { wf_id: wfId } }, false);
  }

  /**
   * List Unanswered (`GET /v1/knowledge/{kb_id}/unanswered`).
   *
   * The questions runs searched this knowledge base for and found nothing (no passage above the step's minimum
   * score), the most asked first: what to add. Test runs are left out.
   */
  listUnanswered(kbId: string, options: CallOptions & { query?: { days?: number; limit?: number } } = {}): Promise<S.Unanswered[]> {
    return this.request("GET", "/v1/knowledge/{kb_id}/unanswered", { ...options, path: { kb_id: kbId } });
  }

  /** List Users (`GET /scim/v2/Users`). */
  listUsers(options: CallOptions & { query?: { filter?: string | null; startIndex?: number | null; count?: number | null } } = {}): Promise<unknown> {
    return this.request("GET", "/scim/v2/Users", { ...options });
  }

  /**
   * List Variables (`GET /v1/projects/{project_id}/variables`).
   *
   * The project's variables: each value for every environment and each environment's own, by name.
   */
  listVariables(projectId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.VariableOut[]> {
    return this.request("GET", "/v1/projects/{project_id}/variables", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `listVariables`, a page (`limit` items) at a time. */
  iterListVariables(projectId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.VariableOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/variables", { ...options, path: { project_id: projectId } }, false);
  }

  /**
   * List Versions (`GET /v1/workflows/{wf_id}/versions`).
   *
   * The workflow's versions, newest first; a page at a time with `limit` and `cursor` (the next page's cursor:
   * `X-Next-Cursor`, `Link`).
   */
  listVersions(wfId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null; before?: string | null } } = {}): Promise<S.VersionOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/versions", { ...options, path: { wf_id: wfId } });
  }

  /** Every item of `listVersions`, a page (`limit` items) at a time. */
  iterListVersions(wfId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.VersionOut> {
    return this.paginate("GET", "/v1/workflows/{wf_id}/versions", { ...options, path: { wf_id: wfId } }, false);
  }

  /**
   * List Webhooks (`GET /v1/org/webhooks`).
   *
   * The organisation's event webhooks.
   */
  listWebhooks(options: CallOptions = {}): Promise<S.WebhookOut[]> {
    return this.request("GET", "/v1/org/webhooks", { ...options });
  }

  /**
   * List Workflow Files (`GET /v1/projects/{project_id}/workflow-files/{wf_id}`).
   *
   * One workflow's view of the workspace: its own folder (created on first use) and the shared code, without
   * other workflows' folders.
   */
  listWorkflowFiles(projectId: string, wfId: string, options: CallOptions = {}): Promise<S.FilesOut> {
    return this.request("GET", "/v1/projects/{project_id}/workflow-files/{wf_id}", { ...options, path: { project_id: projectId, wf_id: wfId } });
  }

  /** List Workflows (`GET /v1/projects/{project_id}/workflows`). */
  listWorkflows(projectId: string, options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.WorkflowPage> {
    return this.request("GET", "/v1/projects/{project_id}/workflows", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `listWorkflows`, a page (`limit` items) at a time. */
  iterListWorkflows(projectId: string, options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.WorkflowSummary> {
    return this.paginate("GET", "/v1/projects/{project_id}/workflows", { ...options, path: { project_id: projectId } }, true);
  }

  /**
   * List Workspaces (`GET /v1/workspaces`).
   *
   * The organisation's Matura workspaces, the default one first (Matura mode; empty otherwise). Workspaces are
   * made and named in Matura; projects can be placed in one to group them.
   */
  listWorkspaces(options: CallOptions = {}): Promise<S.WorkspaceOut[]> {
    return this.request("GET", "/v1/workspaces", { ...options });
  }

  /**
   * Listen Trigger (`POST /v1/triggers/{trigger_id}/listen`).
   *
   * Keep the webhook's next delivery, or the next e-mail, (for ten minutes) as a sample instead of running it, or
   * stop listening.
   */
  listenTrigger(triggerId: string, body: S.ListenIn, options: CallOptions = {}): Promise<S.TriggerOut> {
    return this.request("POST", "/v1/triggers/{trigger_id}/listen", { ...options, path: { trigger_id: triggerId }, body, bodyKind: "json" });
  }

  /**
   * Livez (`GET /livez`).
   *
   * Liveness probe answered on the event loop itself, with no dependency: `/healthz` is a plain function,
   * answered from the thread pool, so it cannot tell a blocked event loop from a full thread pool.
   */
  livez(options: CallOptions = {}): Promise<{ [key: string]: string }> {
    return this.request("GET", "/livez", { ...options });
  }

  /**
   * Make Workflow (`POST /v1/projects/{project_id}/playground/workflow`).
   *
   * A workflow with one agent step that has the playground's instructions, model and tools.
   */
  makeWorkflow(projectId: string, body: S.WorkflowIn, options: KeyedOptions = {}): Promise<S.WorkflowOut> {
    return this.request("POST", "/v1/projects/{project_id}/playground/workflow", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Mcp Connectors (`GET /v1/mcp-connectors`).
   *
   * The one-click connector gallery: curated MCP servers with their settings and the secrets they need.
   */
  mcpConnectors(options: CallOptions = {}): Promise<S.McpConnector[]> {
    return this.request("GET", "/v1/mcp-connectors", { ...options });
  }

  /**
   * Mcp Endpoint (`POST /v1/deployments/{dep_id}/mcp`).
   *
   * The deployment as a remote MCP server (Streamable HTTP; every response is a single JSON message).
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  mcpEndpoint(depId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("POST", "/v1/deployments/{dep_id}/mcp", { ...options, path: { dep_id: depId }, holdMs: 330000 });
  }

  /**
   * Mcp No Stream (`GET /v1/deployments/{dep_id}/mcp`).
   *
   * No server-initiated stream: every answer comes back on its POST.
   */
  mcpNoStream(depId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("GET", "/v1/deployments/{dep_id}/mcp", { ...options, path: { dep_id: depId } });
  }

  /**
   * Mcp Server Card (`GET /v1/deployments/{dep_id}/mcp/server-card`).
   *
   * The deployment's MCP Server Card, at the place the MCP Server Card extension reserves for it
   * (`<streamable-http-url>/server-card`). Public, like the A2A card: discovery happens before authentication.
   */
  mcpServerCard(depId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("GET", "/v1/deployments/{dep_id}/mcp/server-card", { ...options, path: { dep_id: depId } });
  }

  /**
   * Me (`GET /v1/me`).
   *
   * The signed-in user, the organisation this request acts in and their role there.
   */
  me(options: CallOptions = {}): Promise<S.MeOut> {
    return this.request("GET", "/v1/me", { ...options });
  }

  /**
   * Model Providers (`GET /v1/model-providers`).
   *
   * Model providers: the `provider:` prefixes a chat model can use, where each one's key comes from, and whether
   * this server has its integration installed.
   */
  modelProviders(options: CallOptions = {}): Promise<S.ProviderInfo[]> {
    return this.request("GET", "/v1/model-providers", { ...options });
  }

  /**
   * Model Reach (`GET /v1/projects/{project_id}/setup/reach`).
   *
   * What a change of the project's model reaches: how many drafts follow it, and the live deployments with blocks
   * that did, with the model each version kept (`current` false: publish the workflow again to use the project's
   * model as it is now).
   */
  modelReach(projectId: string, options: CallOptions = {}): Promise<S.ModelReach> {
    return this.request("GET", "/v1/projects/{project_id}/setup/reach", { ...options, path: { project_id: projectId } });
  }

  /** Models (`GET /v1/models`). */
  models(options: CallOptions = {}): Promise<S.ModelInfo[]> {
    return this.request("GET", "/v1/models", { ...options });
  }

  /**
   * Move File (`POST /v1/projects/{project_id}/files-move`).
   *
   * Rename or move a file. Blocks and workflows that name it by its old import path stop finding it.
   */
  moveFile(projectId: string, body: S.FileMove, options: CallOptions = {}): Promise<S.WorkspaceFileOut> {
    return this.request("POST", "/v1/projects/{project_id}/files-move", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * My Invitations (`GET /v1/me/invitations`).
   *
   * Organisations that invited you while you belong to another one; joining needs your acceptance.
   */
  myInvitations(options: CallOptions = {}): Promise<S.InvitationOut[]> {
    return this.request("GET", "/v1/me/invitations", { ...options });
  }

  /**
   * My Sessions (`GET /v1/me/sessions`).
   *
   * Your web sessions (cookie sessions): where and when you signed in and last used each, newest first, with
   * those that ended in the last 30 days. Empty when the web app keeps its tokens itself (token sessions).
   */
  mySessions(options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.SessionOut[]> {
    return this.request("GET", "/v1/me/sessions", { ...options });
  }

  /** Every item of `mySessions`, a page (`limit` items) at a time. */
  iterMySessions(options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.SessionOut> {
    return this.paginate("GET", "/v1/me/sessions", { ...options }, false);
  }

  /**
   * My Tokens (`GET /v1/me/tokens`).
   *
   * Your API tokens in this organisation, newest first (revoked ones too, marked); a page at a time with `limit`
   * and `cursor` (`X-Next-Cursor`, `Link`).
   */
  myTokens(options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.TokenOut[]> {
    return this.request("GET", "/v1/me/tokens", { ...options });
  }

  /** Every item of `myTokens`, a page (`limit` items) at a time. */
  iterMyTokens(options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.TokenOut> {
    return this.paginate("GET", "/v1/me/tokens", { ...options }, false);
  }

  /** Namespaces (`GET /v1/memory/namespaces`). */
  namespaces(options: CallOptions & { query?: { prefix?: string; limit?: number; cursor?: string | null } } = {}): Promise<S.NamespaceOut[]> {
    return this.request("GET", "/v1/memory/namespaces", { ...options });
  }

  /** Every item of `namespaces`, a page (`limit` items) at a time. */
  iterNamespaces(options: CallOptions & { query?: { prefix?: string; limit?: number } } = {}): AsyncGenerator<S.NamespaceOut> {
    return this.paginate("GET", "/v1/memory/namespaces", { ...options }, false);
  }

  /**
   * New Chat (`DELETE /v1/workflows/{wf_id}/copilot`).
   *
   * Start over: the open conversation is archived (listed under the person's conversations), or dropped when it
   * has no messages.
   */
  newChat(wfId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/workflows/{wf_id}/copilot", { ...options, path: { wf_id: wfId } });
  }

  /**
   * New Script (`POST /v1/projects/{project_id}/scripts`).
   *
   * Scaffold `scripts/<name>.py` for a Script node, or `flows/<workflow>/scripts/<name>.py`
   * with `workflow_id`; returns its import path.
   */
  newScript(projectId: string, body: S.NewScript, options: KeyedOptions = {}): Promise<{ [key: string]: unknown }> {
    return this.request("POST", "/v1/projects/{project_id}/scripts", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Node Types (`GET /v1/node-types`).
   *
   * Built-in node types, plus the project's workspace custom nodes when `project_id` is given.
   */
  nodeTypes(options: CallOptions & { query?: { project_id?: string | null } } = {}): Promise<S.NodeManifest[]> {
    return this.request("GET", "/v1/node-types", { ...options });
  }

  /**
   * Open Thread (`POST /v1/workflows/{wf_id}/copilot/threads/{conv_id}/open`).
   *
   * Reopen an archived conversation; the open one is archived (or dropped when empty).
   */
  openThread(wfId: string, convId: string, options: CallOptions = {}): Promise<null> {
    return this.request("POST", "/v1/workflows/{wf_id}/copilot/threads/{conv_id}/open", { ...options, path: { wf_id: wfId, conv_id: convId } });
  }

  /**
   * Open Trace (`GET /v1/runs/{run_id}/trace`).
   *
   * Redirect to the run's LangSmith trace. The web app asks for `format=json`: a browser link
   * cannot carry the sign-in token.
   */
  openTrace(runId: string, options: CallOptions & { query?: { format?: "redirect" | "json" } } = {}): Promise<string | null> {
    return this.request("GET", "/v1/runs/{run_id}/trace", { ...options, path: { run_id: runId } });
  }

  /**
   * Operator Create Org (`POST /v1/operator/orgs`).
   *
   * A new organisation, with a default project and, given an email, its first admin invited.
   */
  operatorCreateOrg(body: S.OrgIn, options: KeyedOptions = {}): Promise<S.OrgSummary> {
    return this.request("POST", "/v1/operator/orgs", { ...options, body, bodyKind: "json", keyed: true });
  }

  /**
   * Operator End Support (`DELETE /v1/operator/orgs/{org_id}/support-access`).
   *
   * End your support access now.
   */
  operatorEndSupport(orgId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/operator/orgs/{org_id}/support-access", { ...options, path: { org_id: orgId } });
  }

  /**
   * Operator Grant Support (`POST /v1/operator/orgs/{org_id}/support-access`).
   *
   * A viewer seat for you in the organisation, for `hours` (at most 72): its admins see it among the members, with
   * the reason, and may remove it. Then act in it with `X-Org-Id`; API tokens do not work with it, so one cannot
   * ask for it either.
   */
  operatorGrantSupport(orgId: string, body: S.SupportIn, options: KeyedOptions = {}): Promise<S.SupportOut> {
    return this.request("POST", "/v1/operator/orgs/{org_id}/support-access", { ...options, path: { org_id: orgId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Operator List Orgs (`GET /v1/operator/orgs`).
   *
   * Every organisation on this server, oldest first, a page at a time (the next page's cursor: `X-Next-Cursor`,
   * `Link`).
   */
  operatorListOrgs(options: CallOptions & { query?: { q?: string | null; limit?: number; cursor?: string | null; offset?: number } } = {}): Promise<S.OrgSummary[]> {
    return this.request("GET", "/v1/operator/orgs", { ...options });
  }

  /** Every item of `operatorListOrgs`, a page (`limit` items) at a time. */
  iterOperatorListOrgs(options: CallOptions & { query?: { q?: string | null; limit?: number } } = {}): AsyncGenerator<S.OrgSummary> {
    return this.paginate("GET", "/v1/operator/orgs", { ...options }, false);
  }

  /**
   * Operator Read Org (`GET /v1/operator/orgs/{org_id}`).
   *
   * One organisation: members, projects, runs, spending, storage, quotas and status.
   */
  operatorReadOrg(orgId: string, options: CallOptions = {}): Promise<S.OrgDetail> {
    return this.request("GET", "/v1/operator/orgs/{org_id}", { ...options, path: { org_id: orgId } });
  }

  /**
   * Operator Resume Org (`POST /v1/operator/orgs/{org_id}/resume`).
   *
   * Open a suspended organisation again (runs that were stopped stay stopped).
   */
  operatorResumeOrg(orgId: string, options: CallOptions = {}): Promise<null> {
    return this.request("POST", "/v1/operator/orgs/{org_id}/resume", { ...options, path: { org_id: orgId } });
  }

  /**
   * Operator Set Quotas (`PUT /v1/operator/orgs/{org_id}/quotas`).
   *
   * Replace the operator's ceilings for the organisation: concurrent runs, run time, spending a day and a month,
   * rate limits, actions a run, token lifetime, session timeouts. Each below the server's own (when it has one); the
   * organisation's own values are cut to them at once, and it cannot set more.
   */
  operatorSetQuotas(orgId: string, body: S.OperatorQuotas, options: CallOptions = {}): Promise<S.QuotasOut> {
    return this.request("PUT", "/v1/operator/orgs/{org_id}/quotas", { ...options, path: { org_id: orgId }, body, bodyKind: "json" });
  }

  /**
   * Operator Suspend Org (`POST /v1/operator/orgs/{org_id}/suspend`).
   *
   * Suspend the organisation: every sign-in, API token, deployment key, share link, webhook and run start is
   * refused (`organisation_suspended_by_operator`, with the reason), and its runs stop. Nothing is deleted.
   */
  operatorSuspendOrg(orgId: string, body: S.SuspendIn, options: CallOptions = {}): Promise<S.SuspendOut> {
    return this.request("POST", "/v1/operator/orgs/{org_id}/suspend", { ...options, path: { org_id: orgId }, body, bodyKind: "json" });
  }

  /**
   * Operator Usage (`GET /v1/operator/usage`).
   *
   * What every organisation's runs and other model calls cost, for chargeback: per organisation, project or UTC
   * day, counted as each organisation's spending report counts (`GET /v1/org/spending`). Read from the database's
   * read-only copy when there is one (AGENTCANVAS_DATABASE_READ_URL).
   */
  operatorUsage(options: CallOptions & { query?: { since?: string | null; until?: string | null; group_by?: "org" | "project" | "day"; org_id?: string | null; format?: "json" | "csv" } } = {}): Promise<S.UsageOut | string> {
    return this.request("GET", "/v1/operator/usage", { ...options });
  }

  /**
   * Org Guard Events (`GET /v1/org/guards/events`).
   *
   * What the guards decided: counts by guard, stage and outcome, and the newest decisions (never a checked text).
   * Kept as long as the organisation keeps conversations.
   */
  orgGuardEvents(options: CallOptions & { query?: { days?: number; outcome?: "pass" | "flagged" | "redacted" | "blocked" | "error" | null; stage?: string | null; limit?: number } } = {}): Promise<S.GuardEventsOut> {
    return this.request("GET", "/v1/org/guards/events", { ...options });
  }

  /**
   * Org Guard Options (`GET /v1/org/guards/options`).
   *
   * The stages, providers, actions and kinds a guard may be set to, for the Safety page's pickers.
   */
  orgGuardOptions(options: CallOptions = {}): Promise<S.GuardOptionsOut> {
    return this.request("GET", "/v1/org/guards/options", { ...options });
  }

  /**
   * Org Model Stats (`GET /v1/org/models/stats`).
   *
   * What the organisation measured of each model lately: how many calls its runs made and how long they took,
   * and how its deployment runs were rated. A model block whose 'Pick by' is fastest compares the times; one whose is
   * best_quality compares its models' scores within its own workflow, by the same evaluators, not these.
   */
  orgModelStats(options: CallOptions = {}): Promise<S.ModelMeasuresOut> {
    return this.request("GET", "/v1/org/models/stats", { ...options });
  }

  /**
   * Org Queue (`GET /v1/org/queue`).
   *
   * The organisation's run queue now: how many runs go and wait, and the longest wait, per project. A project's
   * runs past its own limit, or the organisation's, wait; slots go round the projects (oldest first in each).
   */
  orgQueue(options: CallOptions = {}): Promise<S.RunQueueOut> {
    return this.request("GET", "/v1/org/queue", { ...options });
  }

  /**
   * Org Spending (`GET /v1/org/spending`).
   *
   * What the organisation's runs spent in a period (UTC; a time without an offset is UTC): in total and per
   * project, workflow, person (who started the conversation) and deployment, with tokens and cache hits. Read
   * from the database's read-only copy when there is one (AGENTCANVAS_DATABASE_READ_URL).
   */
  orgSpending(options: CallOptions & { query?: { since?: string | null; until?: string | null; limit?: number } } = {}): Promise<S.SpendingOut> {
    return this.request("GET", "/v1/org/spending", { ...options });
  }

  /**
   * Org Tokens (`GET /v1/org/tokens`).
   *
   * Every member's API tokens in this organisation (admins); a page at a time with `limit` and `cursor`
   * (`X-Next-Cursor`, `Link`).
   */
  orgTokens(options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.TokenOut[]> {
    return this.request("GET", "/v1/org/tokens", { ...options });
  }

  /** Every item of `orgTokens`, a page (`limit` items) at a time. */
  iterOrgTokens(options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.TokenOut> {
    return this.paginate("GET", "/v1/org/tokens", { ...options }, false);
  }

  /**
   * Organization Deletion (`GET /v1/org/deletion`).
   *
   * Whether the organisation is waiting to be deleted, and when that happens (admins).
   */
  organizationDeletion(options: CallOptions = {}): Promise<S.DeletionOut> {
    return this.request("GET", "/v1/org/deletion", { ...options });
  }

  /** Patch Group (`PATCH /scim/v2/Groups/{group_id}`). */
  patchGroup(groupId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("PATCH", "/scim/v2/Groups/{group_id}", { ...options, path: { group_id: groupId } });
  }

  /** Patch User (`PATCH /scim/v2/Users/{user_id}`). */
  patchUser(userId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("PATCH", "/scim/v2/Users/{user_id}", { ...options, path: { user_id: userId } });
  }

  /**
   * Pin Library (`PUT /v1/projects/{project_id}/library`).
   *
   * Pin a version of the organisation library in this project: its files replace the workspace's `org/` folder as
   * one commit (null: the folder goes). Workflows then use its blocks, tools and scripts; they keep this version's code
   * until another one is pinned.
   */
  pinLibrary(projectId: string, body: S.LibraryPinIn, options: CallOptions = {}): Promise<S.LibraryPinOut> {
    return this.request("PUT", "/v1/projects/{project_id}/library", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Plan Import (`POST /v1/projects/import/plan`).
   *
   * What a new project made from these files would hold, item by item, with what import would leave and why (a
   * secret's value, a release). Makes nothing.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  planImport(body: S.ManifestFilesIn, options: CallOptions = {}): Promise<S.ManifestImportPlanOut> {
    return this.request("POST", "/v1/projects/import/plan", { ...options, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Plan Manifest (`POST /v1/projects/{project_id}/manifest/plan`).
   *
   * What applying these files would change, item by item, with what apply would leave and why. Changes nothing:
   * anyone who may read the project may plan.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  planManifest(projectId: string, body: S.ManifestPlanIn, options: CallOptions = {}): Promise<S.ManifestPlanOut> {
    return this.request("POST", "/v1/projects/{project_id}/manifest/plan", { ...options, path: { project_id: projectId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Poll Trigger Now (`POST /v1/triggers/{trigger_id}/poll-now`).
   *
   * An app trigger: poll its app now instead of waiting for the next poll (409 within seconds of the last). A
   * switched-off trigger only fetches what the app has now and keeps the newest item as its sample, for mapping.
   */
  pollTriggerNow(triggerId: string, options: CallOptions = {}): Promise<S.PollNowOut> {
    return this.request("POST", "/v1/triggers/{trigger_id}/poll-now", { ...options, path: { trigger_id: triggerId } });
  }

  /**
   * Stream (`GET /v1/workflows/{wf_id}/presence/stream`).
   *
   * Server-Sent Events: `{"peers": [...]}` now and whenever someone arrives, leaves or changes their selection.
   *
   * Answers its server-sent events as they come.
   */
  presenceStream(wfId: string, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("GET", "/v1/workflows/{wf_id}/presence/stream", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Preview Batch (`POST /v1/apps/{app_id}/batches/preview`).
   *
   * What a CSV file or an Excel workbook's sheet would run: its columns, how many rows, its first rows and which
   * column would fill which of the app's fields (columns named like a field). Starts nothing.
   */
  previewBatch(appId: string, body: FormData, options: CallOptions = {}): Promise<S.BatchPreview> {
    return this.request("POST", "/v1/apps/{app_id}/batches/preview", { ...options, path: { app_id: appId }, body, bodyKind: "multipart" });
  }

  /**
   * Preview Blocking Policies (`GET /v1/org/policies/blocking-preview`).
   *
   * What each policy that only warns at run start would refuse if it blocked, as the organisation's drafts and live
   * deployments are now (admins). Nothing changes: setting `runtime` to `block` is up to an admin.
   */
  previewBlockingPolicies(options: CallOptions = {}): Promise<S.PolicyPreviewOut> {
    return this.request("GET", "/v1/org/policies/blocking-preview", { ...options });
  }

  /**
   * Probe Mcp Server (`POST /v1/mcp-registry/probe`).
   *
   * How a remote MCP server signs in, asked of the server itself: none, each person signs in (OAuth: whether
   * AgentCanvas registers itself or an admin enters a client first), or a key in a header. Sends no credentials.
   */
  probeMcpServer(body: S.ProbeIn, options: CallOptions = {}): Promise<S.ProbeOut> {
    return this.request("POST", "/v1/mcp-registry/probe", { ...options, body, bodyKind: "json" });
  }

  /**
   * Project Live (`GET /v1/projects/{project_id}/live`).
   *
   * Every workflow of the project, newest change first, with its deployments (version, addresses, share link),
   * triggers (next and last run of a schedule, a webhook's address) and last run.
   * Reads a definition only of a published version saved before versions kept their workspace files and model.
   */
  projectLive(projectId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.WorkflowLiveOut[]> {
    return this.request("GET", "/v1/projects/{project_id}/live", { ...options, path: { project_id: projectId } });
  }

  /** Every item of `projectLive`, a page (`limit` items) at a time. */
  iterProjectLive(projectId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.WorkflowLiveOut> {
    return this.paginate("GET", "/v1/projects/{project_id}/live", { ...options, path: { project_id: projectId } }, false);
  }

  /**
   * Project Model Health (`GET /v1/projects/{project_id}/model-health`).
   *
   * Whether the project's model (or `model`, at its provider's own address or the project model's) can answer
   * here now: ready, no_key, unreachable, unknown or not_set. A block's own address is tried with Test connection.
   */
  projectModelHealth(projectId: string, options: CallOptions & { query?: { model?: string | null } } = {}): Promise<S.ModelHealth> {
    return this.request("GET", "/v1/projects/{project_id}/model-health", { ...options, path: { project_id: projectId } });
  }

  /**
   * Project Uses Project Model (`POST /v1/projects/{project_id}/use-project-model`).
   *
   * Every model block of every workflow of the project follows the project's model from now on (offered when the
   * project's model changes). Each workflow is saved as an edit; one edited meanwhile is retried at its new version.
   */
  projectUsesProjectModel(projectId: string, options: CallOptions = {}): Promise<S.UsedProjectModel> {
    return this.request("POST", "/v1/projects/{project_id}/use-project-model", { ...options, path: { project_id: projectId } });
  }

  /**
   * Promote (`POST /v1/workflows/{wf_id}/promote`).
   *
   * Release a version another environment serves (or a version by id or semver) to `to_environment`, unchanged:
   * the same version id, checked against the target (its policies, secrets, tests, contract and release gate). When
   * the target's rule asks for approvals it waits for them (202).
   *
   * The server may take up to 30 minutes to answer; the client waits as long.
   */
  promote(wfId: string, body: S.PromoteIn, options: KeyedOptions = {}): Promise<S.PublishOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/promote", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true, holdMs: 1800000 });
  }

  /**
   * Prompt Usage (`GET /v1/projects/{project_id}/prompts/{prompt_name}/usage`).
   *
   * Where the prompt is used: workflows' drafts that name it, and live deployments published with its text.
   */
  promptUsage(projectId: string, promptName: string, options: CallOptions = {}): Promise<S.PromptUsageOut> {
    return this.request("GET", "/v1/projects/{project_id}/prompts/{prompt_name}/usage", { ...options, path: { project_id: projectId, prompt_name: promptName } });
  }

  /**
   * Publish (`POST /v1/workflows/{wf_id}/publish`).
   *
   * Pre-publish checklist (validation, policies, secrets, test cases), then pin the draft as a version behind a
   * key. When the environment's rule asks for approvals, the version is pinned and waits for them (202).
   *
   * The server may take up to 30 minutes to answer; the client waits as long.
   */
  publish(wfId: string, body: S.PublishIn, options: KeyedOptions = {}): Promise<S.PublishOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/publish", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true, holdMs: 1800000 });
  }

  /**
   * Publish Library Version (`POST /v1/projects/{project_id}/library/versions`).
   *
   * Publish a new version of the organisation library: the base version's files, with this project's `paths` and
   * the `files` given added or replaced and `remove` left out. Library code imports the library (`org.…`) or its
   * neighbours relatively, never a project's own code; a version is never changed after. Projects keep the version
   * they pin until someone pins this one there.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  publishLibraryVersion(projectId: string, body: S.LibraryPublishIn, options: KeyedOptions = {}): Promise<S.LibraryVersionOut> {
    return this.request("POST", "/v1/projects/{project_id}/library/versions", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true, holdMs: 330000 });
  }

  /**
   * Pull (`POST /v1/workflows/{wf_id}/git/pull`).
   *
   * Import the workflow on the branch into the draft. Refused (409) when the draft and the branch both changed
   * since the last sync, unless `overwrite`; save a version first to keep the draft.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  pull(wfId: string, body: S.PullIn, options: CallOptions = {}): Promise<S.PullOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/git/pull", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Pull From Langsmith (`POST /v1/datasets/{ds_id}/langsmith/pull`).
   *
   * A new version holding the linked LangSmith dataset's current examples.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  pullFromLangsmith(dsId: string, options: CallOptions = {}): Promise<S.DatasetDetail> {
    return this.request("POST", "/v1/datasets/{ds_id}/langsmith/pull", { ...options, path: { ds_id: dsId }, holdMs: 900000 });
  }

  /**
   * Push (`POST /v1/workflows/{wf_id}/git/push`).
   *
   * Commit a version (or the draft) to the branch and open or update the pull request: its description is the
   * workflow's diff against the default branch, and a CI file runs the export's tests.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  push(wfId: string, body: S.GitsyncPushIn, options: CallOptions = {}): Promise<S.PushOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/git/push", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Push To Github (`POST /v1/workflows/{wf_id}/github`).
   *
   * Push the export (as `export.zip` would download it) to a Git repository as one commit: any Git host, GitHub
   * by default.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  pushToGithub(wfId: string, body: S.GitHubPushIn, options: CallOptions = {}): Promise<S.GitHubPushOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/github", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Push To Langsmith (`POST /v1/datasets/{ds_id}/langsmith/push`).
   *
   * Make the linked LangSmith dataset (created on the first push) hold this version's examples.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  pushToLangsmith(dsId: string, body: S.DatasetsPushIn, options: CallOptions = {}): Promise<S.DatasetOut> {
    return this.request("POST", "/v1/datasets/{ds_id}/langsmith/push", { ...options, path: { ds_id: dsId }, body, bodyKind: "json", holdMs: 900000 });
  }

  /**
   * Put App (`PUT /v1/deployments/{dep_id}/app`).
   *
   * Switch the deployment's app on or off and set how it shows in the gallery, who finds it, whether it is a form
   * or a chat, and how its result shows.
   */
  putApp(depId: string, body: S.AppSettingsIn, options: CallOptions = {}): Promise<S.AppSettingsOut> {
    return this.request("PUT", "/v1/deployments/{dep_id}/app", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Put Client (`PUT /v1/connections/clients`).
   *
   * Use a client id (and secret) made at the provider, for providers without client ID metadata documents or
   * dynamic registration (admins). Replaces the registration for that sign-in server.
   */
  putClient(body: S.ClientIn, options: CallOptions = {}): Promise<S.ClientOut> {
    return this.request("PUT", "/v1/connections/clients", { ...options, body, bodyKind: "json" });
  }

  /**
   * Put Copilot Settings (`PUT /v1/projects/{project_id}/copilot-settings`).
   *
   * Turn the Copilot on or off, pick its model (the project's or a separate one) and its token limit. Fields left
   * out keep their saved value (an explicit null clears one), so a client that does not know a field cannot erase it.
   */
  putCopilotSettings(projectId: string, body: S.CopilotSettings, options: CallOptions = {}): Promise<S.SettingsOut> {
    return this.request("PUT", "/v1/projects/{project_id}/copilot-settings", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Put Credentials (`PUT /v1/connectors/{connector_id}/credentials`).
   *
   * Connect a connector that takes a key (or a user name and password): yours, or (admins) the organisation's
   * service connection. Kept encrypted; never shown again.
   */
  putCredentials(connectorId: string, body: S.ConnectorCredentialsIn, options: CallOptions = {}): Promise<S.ConnectorConnectionState> {
    return this.request("PUT", "/v1/connectors/{connector_id}/credentials", { ...options, path: { connector_id: connectorId }, body, bodyKind: "json" });
  }

  /**
   * Put Deployment Limits (`PUT /v1/deployments/{dep_id}/limits`).
   *
   * Set the deployment's limits for each end user (every field; null: no limit). A call over one answers 429 with
   * `Retry-After` before its run starts.
   */
  putDeploymentLimits(depId: string, body: S.EndUserLimits, options: CallOptions = {}): Promise<S.EndUserLimits> {
    return this.request("PUT", "/v1/deployments/{dep_id}/limits", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Put Deployment Oauth (`PUT /v1/deployments/{dep_id}/oauth`).
   *
   * Let people sign in to the deployment's MCP, A2A and AG-UI endpoints and its API with an access token from the
   * identity provider (OAuth 2.1, the MCP authorization spec), or stop it. The keys keep working either way. Turning it
   * on checks that the issuer's signing keys can be loaded (502 otherwise).
   */
  putDeploymentOauth(depId: string, body: S.OAuthIn, options: CallOptions = {}): Promise<S.OAuthOut> {
    return this.request("PUT", "/v1/deployments/{dep_id}/oauth", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Put Deployment Run Limit (`PUT /v1/deployments/{dep_id}/run-limit`).
   *
   * Set the most of the deployment's runs that go at once, for everyone together (null: none). Never above the
   * organisation's limit. Its runs past it wait in the run queue; the project's own limit still holds.
   */
  putDeploymentRunLimit(depId: string, body: S.RunLimit, options: CallOptions = {}): Promise<S.RunLimit> {
    return this.request("PUT", "/v1/deployments/{dep_id}/run-limit", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Put Encryption Key (`PUT /v1/org/encryption-key`).
   *
   * Use the organisation's own key: it wraps and unwraps a test value first, then wraps the data key (nothing
   * else is re-encrypted). 422 saying why when the key cannot be used; nothing changes then.
   */
  putEncryptionKey(body: S.EncryptionKeyIn, options: CallOptions = {}): Promise<S.EncryptionKeyOut> {
    return this.request("PUT", "/v1/org/encryption-key", { ...options, body, bodyKind: "json" });
  }

  /**
   * Put Knowledge Defaults (`PUT /v1/projects/{project_id}/knowledge-defaults`).
   *
   * Set the chunking new knowledge bases start with. Existing ones keep theirs.
   */
  putKnowledgeDefaults(projectId: string, body: S.KnowledgeDefaults, options: CallOptions = {}): Promise<S.KnowledgeDefaults> {
    return this.request("PUT", "/v1/projects/{project_id}/knowledge-defaults", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Put Model Approval (`PUT /v1/org/models/approval`).
   *
   * Approve or block one model (admins), on the organisation's approved lists. Approving the first model starts a
   * list: from then on only approved models are allowed. Taking off the last one would approve every model again,
   * so it is refused (clear the list in Settings > Policies to mean that).
   */
  putModelApproval(body: S.ApprovalIn, options: CallOptions = {}): Promise<S.OrgModelsOut> {
    return this.request("PUT", "/v1/org/models/approval", { ...options, body, bodyKind: "json" });
  }

  /** Put Model Defaults (`PUT /v1/projects/{project_id}/model-defaults`). */
  putModelDefaults(projectId: string, body: S.ModelDefaultsIn, options: CallOptions = {}): Promise<S.ModelDefaultsOut> {
    return this.request("PUT", "/v1/projects/{project_id}/model-defaults", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Put Model Registry Settings (`PUT /v1/org/models/settings`).
   *
   * How a model without a price is counted (admins): ignore, price (at `unpriced_price`) or refuse. A field left
   * out keeps its value.
   */
  putModelRegistrySettings(body: S.RegistrySettingsIn, options: CallOptions = {}): Promise<S.OrgModelsOut> {
    return this.request("PUT", "/v1/org/models/settings", { ...options, body, bodyKind: "json" });
  }

  /**
   * Put Notifications (`PUT /v1/org/notifications`).
   *
   * Change where approval notifications go. Setting a webhook without a secret makes one, returned this once.
   */
  putNotifications(body: S.NotificationsIn, options: CallOptions = {}): Promise<S.NotificationsSaved> {
    return this.request("PUT", "/v1/org/notifications", { ...options, body, bodyKind: "json" });
  }

  /**
   * Put Notify Rules (`PUT /v1/workflows/{wf_id}/notify-rules`).
   *
   * Replace the workflow's rules with these (a rule sent with its `id` keeps its address unless a new one is sent,
   * and its failure count). A new webhook rule's signing secret is returned this once.
   */
  putNotifyRules(wfId: string, body: S.NotifyRulesIn, options: CallOptions = {}): Promise<S.NotifyRulesOut> {
    return this.request("PUT", "/v1/workflows/{wf_id}/notify-rules", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /**
   * Put Org Connector (`PUT /v1/org/connectors/{connector_id}`).
   *
   * Switch a connector on or off for the organisation, give its settings and (OAuth) the provider app's client id
   * and secret (admins). The client credentials are used for this connector only.
   */
  putOrgConnector(connectorId: string, body: S.OrgConnectorIn, options: CallOptions = {}): Promise<S.ConnectorDetail> {
    return this.request("PUT", "/v1/org/connectors/{connector_id}", { ...options, path: { connector_id: connectorId }, body, bodyKind: "json" });
  }

  /**
   * Put Org Model (`PUT /v1/org/models`).
   *
   * Add a model of the organisation's own, or set what it says of a catalogue model (admins). The body is the
   * whole entry: what it leaves out keeps the catalogue's value.
   */
  putOrgModel(body: S.OrgModelIn, options: CallOptions = {}): Promise<S.OrgModelOut> {
    return this.request("PUT", "/v1/org/models", { ...options, body, bodyKind: "json" });
  }

  /** Put Org Settings (`PUT /v1/org/settings`). */
  putOrgSettings(body: S.OrgSettings, options: CallOptions = {}): Promise<S.OrgSettingsOut> {
    return this.request("PUT", "/v1/org/settings", { ...options, body, bodyKind: "json" });
  }

  /**
   * Put Preferences (`PUT /v1/me/preferences`).
   *
   * Save the signed-in person's preferences (merged: a field left out keeps its value).
   */
  putPreferences(body: S.Preferences, options: CallOptions = {}): Promise<S.Preferences> {
    return this.request("PUT", "/v1/me/preferences", { ...options, body, bodyKind: "json" });
  }

  /**
   * Put Project Member (`PUT /v1/projects/{project_id}/members`).
   *
   * Add a member of the organisation, or one of its SCIM groups, to the project with a role, or change that role
   * (project admins and organisation admins). The role may be above their organisation role: it applies here only.
   */
  putProjectMember(projectId: string, body: S.ProjectMemberIn, options: CallOptions = {}): Promise<S.ProjectMemberOut> {
    return this.request("PUT", "/v1/projects/{project_id}/members", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Put Project Run Limit (`PUT /v1/projects/{project_id}/run-limit`).
   *
   * Set the most of the project's runs that go at once (project admins and organisation admins; null: none).
   * Never above the organisation's limit. Its runs past it wait in the run queue, and other projects' runs go by.
   */
  putProjectRunLimit(projectId: string, body: S.RunLimit, options: CallOptions = {}): Promise<S.RunLimit> {
    return this.request("PUT", "/v1/projects/{project_id}/run-limit", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Put Run Policy (`PUT /v1/org/run-policy`).
   *
   * Change the approved models and connectors (admins). Checked at the next run start on this server, within a
   * few seconds on the others.
   */
  putRunPolicy(body: S.RunPolicyIn, options: CallOptions = {}): Promise<S.RunPolicyOut> {
    return this.request("PUT", "/v1/org/run-policy", { ...options, body, bodyKind: "json" });
  }

  /**
   * Put Sandbox (`PUT /v1/projects/{project_id}/sandbox`).
   *
   * Save the sandbox policy as `sandbox.json` (the same checks as the file: hostnames, secrets, limits). A body
   * without `mcp` keeps the file's app connector limits (a form that does not show them leaves them as they are).
   */
  putSandbox(projectId: string, body: S.SandboxPolicy, options: CallOptions = {}): Promise<S.SandboxOut> {
    return this.request("PUT", "/v1/projects/{project_id}/sandbox", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /** Put Secret (`PUT /v1/projects/{project_id}/secrets/{name}`). */
  putSecret(projectId: string, name: string, body: S.SecretIn, options: CallOptions & { query?: { environment?: string | null } } = {}): Promise<null> {
    return this.request("PUT", "/v1/projects/{project_id}/secrets/{name}", { ...options, path: { project_id: projectId, name: name }, body, bodyKind: "json" });
  }

  /**
   * Put Setup (`PUT /v1/projects/{project_id}/setup`).
   *
   * Save the default model (and its key as a project secret, for which the caller must be allowed to manage
   * secrets) and mark setup as done. A model the organisation does not allow (Settings > Models) is refused. Drafts
   * whose blocks follow the project's model use it from their next run; published versions keep the model they were
   * saved with (`GET .../setup/reach` lists them).
   */
  putSetup(projectId: string, body: S.SetupIn, options: CallOptions = {}): Promise<S.SetupOut> {
    return this.request("PUT", "/v1/projects/{project_id}/setup", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Put Slack Channel (`PUT /v1/deployments/{dep_id}/channels/slack`).
   *
   * Set up the deployment's Slack app (the first call makes its addresses and manifest), save the bot token and
   * signing secret Slack shows once the app exists (the token is checked with Slack, which says its workspace), switch
   * it on or off, or say whether approvals are decided in Slack.
   */
  putSlackChannel(depId: string, body: S.SlackIn, options: CallOptions = {}): Promise<S.SlackOut> {
    return this.request("PUT", "/v1/deployments/{dep_id}/channels/slack", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Put Spending Caps (`PUT /v1/projects/{project_id}/spending-caps`).
   *
   * Cap what the project spends a UTC day and a calendar month, in USD (project admins and organisation admins). A
   * field left out keeps its value, null removes the cap. Never above the organisation's cap, which binds the project
   * as well; at a cap, the project's new runs are refused (429) and its runs in flight stop.
   */
  putSpendingCaps(projectId: string, body: S.ProjectCaps, options: CallOptions = {}): Promise<S.ProjectCaps> {
    return this.request("PUT", "/v1/projects/{project_id}/spending-caps", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Put Teams Channel (`PUT /v1/deployments/{dep_id}/channels/teams`).
   *
   * Set up the deployment's Teams bot (the first call makes its messaging endpoint), save its App ID, tenant ID
   * and client secret (checked with Microsoft's sign-in once all three are known), switch it on or off, or say
   * whether approvals are decided in Teams.
   */
  putTeamsChannel(depId: string, body: S.TeamsIn, options: CallOptions = {}): Promise<S.TeamsOut> {
    return this.request("PUT", "/v1/deployments/{dep_id}/channels/teams", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Put Trace Export (`PUT /v1/projects/{project_id}/trace-export`).
   *
   * Send this project's runs to Langfuse, Phoenix, Datadog or an OTLP endpoint (admins: traces leave the
   * server, with inputs and outputs unless `include_content` is off).
   */
  putTraceExport(projectId: string, body: S.TraceExport, options: CallOptions = {}): Promise<S.TraceExportOut> {
    return this.request("PUT", "/v1/projects/{project_id}/trace-export", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Put Variable (`PUT /v1/projects/{project_id}/variables/{name}`).
   *
   * Set a variable's value for every environment, or (with `environment`) that environment's own.
   */
  putVariable(projectId: string, name: string, body: S.VariableIn, options: CallOptions & { query?: { environment?: string | null } } = {}): Promise<S.VariableOut> {
    return this.request("PUT", "/v1/projects/{project_id}/variables/{name}", { ...options, path: { project_id: projectId, name: name }, body, bodyKind: "json" });
  }

  /** Read File (`GET /v1/projects/{project_id}/files/{path}`). */
  readFile(projectId: string, path: string, options: CallOptions = {}): Promise<S.FileContent> {
    return this.request("GET", "/v1/projects/{project_id}/files/{path}", { ...options, path: { project_id: projectId, path: path } });
  }

  /**
   * Read Form Status (`POST /v1/form-status`).
   *
   * How a sent form is going, for the visitor who sent it: waiting, done, not accepted or stopped, and once it is
   * done the output fields the form's builder chose for this page. Nothing else of the run. The token is in the body,
   * so no access log keeps it. An unknown, changed or expired one, and one of a form whose status page was switched
   * off or that was deleted, answer the same 404.
   */
  readFormStatus(body: S.StatusAsk, options: CallOptions = {}): Promise<S.FormStatus> {
    return this.request("POST", "/v1/form-status", { ...options, body, bodyKind: "json" });
  }

  /**
   * Read Member Run Summary (`GET /v1/me/run-summaries/{token}`).
   *
   * A run's summary page for a signed-in member of the run's organisation (any link); another organisation's
   * link answers the same 404 as an unknown one.
   */
  readMemberRunSummary(token: string, options: CallOptions = {}): Promise<S.RunSummaryOut> {
    return this.request("GET", "/v1/me/run-summaries/{token}", { ...options, path: { token: token } });
  }

  /**
   * Read Run Summary (`GET /v1/run-summaries/{token}`).
   *
   * A run's summary page, for a link for anyone (no sign-in). A link for the organisation answers 401: sign in
   * and read `GET /v1/me/run-summaries/{token}`. Revoked, expired and unknown links answer the same 404, and so does
   * every link for anyone where the organisation switched them off.
   */
  readRunSummary(token: string, options: CallOptions = {}): Promise<S.RunSummaryOut> {
    return this.request("GET", "/v1/run-summaries/{token}", { ...options, path: { token: token } });
  }

  /**
   * Readyz (`GET /readyz`).
   *
   * Readiness probe: the control database and the run store (checkpoints, memory) answer within 2 s, and the
   * workspaces folder takes a file. The sandbox service (AGENTCANVAS_SCRIPT_EXECUTION=remote) and the blob store
   * (AGENTCANVAS_BLOB_STORE fs or s3) are checked too but do not make the server unready: everything but
   * workspace code (or attached files and exports) still works, and the lists read the database while its
   * read-only copy (AGENTCANVAS_DATABASE_READ_URL) does not answer; taking every replica out of the load
   * balancer for it would stop all of that as well; they are listed in `degraded`. `?verbose=1` lists each
   * check's result.
   */
  readyz(options: CallOptions & { query?: { verbose?: boolean } } = {}): Promise<unknown> {
    return this.request("GET", "/readyz", { ...options });
  }

  /**
   * Recrawl Now (`POST /v1/knowledge/{kb_id}/recrawl`).
   *
   * Fetch the web pages and sitemaps now: changed pages are replaced, new sitemap pages added, gone ones removed.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  recrawlNow(kbId: string, options: CallOptions = {}): Promise<S.RecrawlResult> {
    return this.request("POST", "/v1/knowledge/{kb_id}/recrawl", { ...options, path: { kb_id: kbId }, holdMs: 900000 });
  }

  /**
   * Red Team Categories (`GET /v1/workflows/{wf_id}/red-team/categories`).
   *
   * Every attack category with its pack, OWASP Top 10 for LLM labels and whether it can attack this workflow's
   * draft (a planted tool result needs a tool, a planted passage a Search knowledge step, and so on).
   */
  redTeamCategories(wfId: string, options: CallOptions = {}): Promise<S.CategoryOut[]> {
    return this.request("GET", "/v1/workflows/{wf_id}/red-team/categories", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Redeliver (`POST /v1/org/webhooks/{hook_id}/deliveries/{delivery_id}/redeliver`).
   *
   * Send a delivery's event again, now, as a new delivery with the same event `id`.
   */
  redeliver(hookId: string, deliveryId: string, options: KeyedOptions = {}): Promise<S.WebhookDeliveryOut> {
    return this.request("POST", "/v1/org/webhooks/{hook_id}/deliveries/{delivery_id}/redeliver", { ...options, path: { hook_id: hookId, delivery_id: deliveryId }, keyed: true });
  }

  /** Refactor Inline (`POST /v1/workflows/{wf_id}/refactor/inline`). */
  refactorInline(wfId: string, body: S.InlineRequest, options: CallOptions = {}): Promise<S.RefactorOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/refactor/inline", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /** Refactor To Subgraph (`POST /v1/workflows/{wf_id}/refactor/subgraph`). */
  refactorToSubgraph(wfId: string, body: S.SubgraphRequest, options: CallOptions = {}): Promise<S.RefactorOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/refactor/subgraph", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /**
   * Regenerate Share (`POST /v1/deployments/{dep_id}/share/regenerate`).
   *
   * A new link: the old one, and every conversation started on it, stop working at once.
   */
  regenerateShare(depId: string, options: CallOptions = {}): Promise<S.ShareOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/share/regenerate", { ...options, path: { dep_id: depId } });
  }

  /**
   * Reindex Knowledge Base (`POST /v1/knowledge/{kb_id}/reindex`).
   *
   * Chunk and embed every document again with the knowledge base's current settings.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  reindexKnowledgeBase(kbId: string, options: CallOptions = {}): Promise<S.KnowledgeBaseOut> {
    return this.request("POST", "/v1/knowledge/{kb_id}/reindex", { ...options, path: { kb_id: kbId }, holdMs: 900000 });
  }

  /**
   * Reject Release (`POST /v1/release-requests/{req_id}/reject`).
   *
   * Turn a release down (its approvers): it does not go live.
   */
  rejectRelease(reqId: string, body?: S.DecisionIn | null, options: CallOptions = {}): Promise<S.ReleaseRequestOut> {
    return this.request("POST", "/v1/release-requests/{req_id}/reject", { ...options, path: { req_id: reqId }, body, bodyKind: "json" });
  }

  /**
   * Release Legal Hold (`POST /v1/org/legal-holds/{legal_hold_id}/release`).
   *
   * Release a legal hold: what only it kept follows retention again, and may be erased or deleted. Releasing one
   * already released changes nothing. Audited with its reason.
   */
  releaseLegalHold(legalHoldId: string, body: S.ReleaseIn, options: CallOptions = {}): Promise<S.LegalHoldOut> {
    return this.request("POST", "/v1/org/legal-holds/{legal_hold_id}/release", { ...options, path: { legal_hold_id: legalHoldId }, body, bodyKind: "json" });
  }

  /**
   * Release Run Hold (`DELETE /v1/org/runs/holds/{hold_id}`).
   *
   * Release a hold (admins): the runs it held back may start again (on other servers within 15 seconds).
   * Schedules catch up only on minutes they have not skipped.
   */
  releaseRunHold(holdId: string, options: CallOptions = {}): Promise<S.RunHoldOut> {
    return this.request("DELETE", "/v1/org/runs/holds/{hold_id}", { ...options, path: { hold_id: holdId } });
  }

  /** Remove Item (`DELETE /v1/annotation-items/{item_id}`). */
  removeItem(itemId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/annotation-items/{item_id}", { ...options, path: { item_id: itemId } });
  }

  /** Remove Member (`DELETE /v1/org/members/{user_id}`). */
  removeMember(userId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/members/{user_id}", { ...options, path: { user_id: userId } });
  }

  /**
   * Rename Project (`PATCH /v1/projects/{project_id}`).
   *
   * Rename a project (409 when another project of the organisation has the name).
   */
  renameProject(projectId: string, body: S.ProjectRenameIn, options: CallOptions = {}): Promise<S.ProjectOut> {
    return this.request("PATCH", "/v1/projects/{project_id}", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /** Rename Thread (`PATCH /v1/workflows/{wf_id}/copilot/threads/{conv_id}`). */
  renameThread(wfId: string, convId: string, body: S.CopilotThreadPatch, options: CallOptions = {}): Promise<S.CopilotThreadOut> {
    return this.request("PATCH", "/v1/workflows/{wf_id}/copilot/threads/{conv_id}", { ...options, path: { wf_id: wfId, conv_id: convId }, body, bodyKind: "json" });
  }

  /**
   * Rename Workflow (`PATCH /v1/workflows/{wf_id}`).
   *
   * Rename the workflow (a new draft version; the editor of another tab is told it changed).
   */
  renameWorkflow(wfId: string, body: S.WorkflowPatch, options: CallOptions = {}): Promise<S.WorkflowOut> {
    return this.request("PATCH", "/v1/workflows/{wf_id}", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /** Replace Group (`PUT /scim/v2/Groups/{group_id}`). */
  replaceGroup(groupId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("PUT", "/scim/v2/Groups/{group_id}", { ...options, path: { group_id: groupId } });
  }

  /**
   * Replace Org Guard (`PUT /v1/org/guards/{guard_id}`).
   *
   * Change a guard (admins): the whole of it.
   */
  replaceOrgGuard(guardId: string, body: S.OrgGuardIn, options: CallOptions = {}): Promise<S.OrgGuardOut> {
    return this.request("PUT", "/v1/org/guards/{guard_id}", { ...options, path: { guard_id: guardId }, body, bodyKind: "json" });
  }

  /** Replace Policy (`PUT /v1/org/policies/{policy_id}`). */
  replacePolicy(policyId: string, body: S.PolicyIn, options: CallOptions = {}): Promise<S.PolicyOut> {
    return this.request("PUT", "/v1/org/policies/{policy_id}", { ...options, path: { policy_id: policyId }, body, bodyKind: "json" });
  }

  /**
   * Replace Retiring Model (`POST /v1/org/models/retiring/replace`).
   *
   * Replace a retiring model in the drafts of the organisation's workflows (admins): as their model, a backup
   * model or one to pick from. Each draft is saved as an edit; what is published changes when it is published
   * again. Blocks that follow their project's model are left alone.
   */
  replaceRetiringModel(body: S.ReplaceModelIn, options: CallOptions = {}): Promise<S.ReplaceModelOut> {
    return this.request("POST", "/v1/org/models/retiring/replace", { ...options, body, bodyKind: "json" });
  }

  /** Replace User (`PUT /scim/v2/Users/{user_id}`). */
  replaceUser(userId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("PUT", "/scim/v2/Users/{user_id}", { ...options, path: { user_id: userId } });
  }

  /** Replace Workflow (`PUT /v1/workflows/{wf_id}`). */
  replaceWorkflow(wfId: string, body: S.ReplaceIR, options: CallOptions & { ifMatch?: string | null } = {}): Promise<S.WorkflowOut> {
    return this.request("PUT", "/v1/workflows/{wf_id}", { ...options, path: { wf_id: wfId }, headers: { ...options.headers, "If-Match": options.ifMatch }, body, bodyKind: "json" });
  }

  /** Resource Types (`GET /scim/v2/ResourceTypes`). */
  resourceTypes(options: CallOptions = {}): Promise<unknown> {
    return this.request("GET", "/scim/v2/ResourceTypes", { ...options });
  }

  /**
   * Restore Version (`POST /v1/workflows/{wf_id}/versions/{ref}/restore`).
   *
   * Replace the draft by a version (an ordinary edit: the version itself never changes). Blocks that followed the
   * project's model in the draft it was saved from follow it again.
   */
  restoreVersion(wfId: string, ref: string, options: CallOptions & { ifMatch?: string | null } = {}): Promise<S.WorkflowOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/versions/{ref}/restore", { ...options, path: { wf_id: wfId, ref: ref }, headers: { ...options.headers, "If-Match": options.ifMatch } });
  }

  /**
   * Resume Thread (`POST /v1/threads/{thread_id}/resume`).
   *
   * Answers its server-sent events as they come.
   */
  resumeThread(threadId: string, body: S.ResumeRequest, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("POST", "/v1/threads/{thread_id}/resume", { ...options, path: { thread_id: threadId }, body, bodyKind: "json" });
  }

  /**
   * Retiring Models Report (`GET /v1/org/models/retiring`).
   *
   * Which workflows of every project use a model that retires (admins): their drafts, their published versions,
   * and the projects whose model it is; soonest first.
   */
  retiringModelsReport(options: CallOptions = {}): Promise<S.RetiringReportOut> {
    return this.request("GET", "/v1/org/models/retiring", { ...options });
  }

  /**
   * Retry Batch (`POST /v1/apps/{app_id}/batches/{app_batch_id}/retry`).
   *
   * Run the failed rows of one of your ended bulk runs again, in the same bulk run and with the app as it is now;
   * the other rows keep their results. Rows whose run never started are always repeated. Rows whose run failed on the
   * way are only repeated with `repeat_started`, since nobody can tell what they did before the error; when there are
   * no others the answer is 409 and says so. 409 too while the bulk run is running, or when no row failed.
   */
  retryBatch(appId: string, appBatchId: string, body?: S.RetryIn | null, options: CallOptions = {}): Promise<S.BatchOut> {
    return this.request("POST", "/v1/apps/{app_id}/batches/{app_batch_id}/retry", { ...options, path: { app_id: appId, app_batch_id: appBatchId }, body, bodyKind: "json" });
  }

  /**
   * Review Examples (`POST /v1/datasets/{ds_id}/examples/review`).
   *
   * Approve generated examples (experiments and release gates use them from then on) and remove rejected ones,
   * as one new version.
   */
  reviewExamples(dsId: string, body: S.ReviewIn, options: CallOptions = {}): Promise<S.DatasetDetail> {
    return this.request("POST", "/v1/datasets/{ds_id}/examples/review", { ...options, path: { ds_id: dsId }, body, bodyKind: "json" });
  }

  /**
   * Revoke App Summary Link (`DELETE /v1/apps/{app_id}/runs/{app_run_id}/summary-links/{link_id}`).
   *
   * Revoke a summary link of one of your runs of this app.
   */
  revokeAppSummaryLink(appId: string, appRunId: string, linkId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/apps/{app_id}/runs/{app_run_id}/summary-links/{link_id}", { ...options, path: { app_id: appId, app_run_id: appRunId, link_id: linkId } });
  }

  /**
   * Revoke Deployment Key (`DELETE /v1/deployments/{dep_id}/keys/{key_id}`).
   *
   * Revoke a key: calls with it are refused at once, on every server.
   */
  revokeDeploymentKey(depId: string, keyId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/deployments/{dep_id}/keys/{key_id}", { ...options, path: { dep_id: depId, key_id: keyId } });
  }

  /**
   * Revoke My Token (`DELETE /v1/me/tokens/{token_id}`).
   *
   * Revoke one of your tokens: it stops working at once.
   */
  revokeMyToken(tokenId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/me/tokens/{token_id}", { ...options, path: { token_id: tokenId } });
  }

  /**
   * Revoke Org Token (`DELETE /v1/org/tokens/{token_id}`).
   *
   * Revoke any member's token (admins), e.g. one that leaked.
   */
  revokeOrgToken(tokenId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/tokens/{token_id}", { ...options, path: { token_id: tokenId } });
  }

  /**
   * Revoke Service Account Token (`DELETE /v1/org/service-accounts/{sa_id}/tokens/{token_id}`).
   *
   * Revoke one of the account's tokens: it stops working at once.
   */
  revokeServiceAccountToken(saId: string, tokenId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/org/service-accounts/{sa_id}/tokens/{token_id}", { ...options, path: { sa_id: saId, token_id: tokenId } });
  }

  /**
   * Revoke Summary Link (`DELETE /v1/runs/{run_id}/summary-links/{link_id}`).
   *
   * Revoke a summary link: it opens nothing from now on.
   */
  revokeSummaryLink(runId: string, linkId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/runs/{run_id}/summary-links/{link_id}", { ...options, path: { run_id: runId, link_id: linkId } });
  }

  /**
   * Rewrap Encryption Key (`POST /v1/org/encryption-key/rewrap`).
   *
   * Wrap the data key again with the key in use: after rotating the organisation's own key, so the newest
   * version wraps it (the old version may then be disabled).
   */
  rewrapEncryptionKey(options: CallOptions = {}): Promise<S.EncryptionKeyOut> {
    return this.request("POST", "/v1/org/encryption-key/rewrap", { ...options });
  }

  /**
   * Rollback (`POST /v1/deployments/{dep_id}/rollback`).
   *
   * Point the deployment back at a version it served before (by default the release before this one), in one
   * call: its keys, share link and endpoints stay. No new approval (the version was released here before); the quick
   * checks run (validation, policies, secrets). Where a release rule or gate protects the environment, only to one of
   * the last 5 versions it served, or one it served in the last 30 days: promote an older one.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  rollback(depId: string, body?: S.RollbackIn | null, options: KeyedOptions = {}): Promise<S.RollbackOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/rollback", { ...options, path: { dep_id: depId }, body, bodyKind: "json", keyed: true, holdMs: 330000 });
  }

  /**
   * Rotate Callback Secret (`POST /v1/deployments/{dep_id}/callback-secret`).
   *
   * Create the secret that signs this deployment's run callbacks, or replace it (the old one stops signing at
   * once, also for callbacks still waiting to be delivered). Runs can ask for a callback once it exists.
   */
  rotateCallbackSecret(depId: string, options: CallOptions = {}): Promise<S.CallbackSecretOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/callback-secret", { ...options, path: { dep_id: depId } });
  }

  /**
   * Rotate Key (`POST /v1/deployments/{dep_id}/rotate-key`).
   *
   * A new key; the deployment's other keys stop working at once, or after `overlap_hours`.
   */
  rotateKey(depId: string, body?: S.RotateIn | null, options: CallOptions = {}): Promise<S.KeyOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/rotate-key", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /** Rotation Due (`GET /v1/org/rotation`). */
  rotationDue(options: CallOptions = {}): Promise<S.RotationOut> {
    return this.request("GET", "/v1/org/rotation", { ...options });
  }

  /**
   * Run Events (`GET /v1/runs/{run_id}/events`).
   *
   * Follow a run's events, live, from after `after`. The server running a run keeps them; with the shared run
   * event stream (AGENTCANVAS_RUN_EVENTS=shared, or a worker tier) every server streams every run, and a run that
   * ended is followed for AGENTCANVAS_RUN_EVENTS_KEEP_S. Without it, on another server this answers 404 with the
   * conversation to read instead (`GET /v1/threads/{id}`).
   *
   * Answers its server-sent events as they come.
   */
  runEvents(runId: string, options: CallOptions & { query?: { after?: number } } = {}): Promise<EventStream> {
    return this.stream("GET", "/v1/runs/{run_id}/events", { ...options, path: { run_id: runId } });
  }

  /**
   * Run Holds (`GET /v1/org/runs/holds`).
   *
   * The holds on new runs in force now: while one is on, the runs it covers are refused when they start (409
   * `runs-held`), and schedules and webhooks skip.
   */
  runHolds(options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.RunHoldOut[]> {
    return this.request("GET", "/v1/org/runs/holds", { ...options });
  }

  /** Every item of `runHolds`, a page (`limit` items) at a time. */
  iterRunHolds(options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.RunHoldOut> {
    return this.paginate("GET", "/v1/org/runs/holds", { ...options }, false);
  }

  /**
   * Run Test Cases (`POST /v1/workflows/{wf_id}/test-cases/run`).
   *
   * Run the saved cases against the draft (or a version) and report pass/fail per case.
   *
   * The server may take up to 30 minutes to answer; the client waits as long.
   */
  runTestCases(wfId: string, body: S.TestRunIn, options: CallOptions = {}): Promise<S.TestRunOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/test-cases/run", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", holdMs: 1800000 });
  }

  /**
   * Saml Acs (`POST /v1/auth/saml/acs`).
   *
   * The assertion consumer service: the identity provider posts its answer here (HTTP-POST binding). A good,
   * signed assertion for this service that answers the sign-in this browser started starts a session; then on to the
   * page the sign-in started from. Anything else gets a short page saying why.
   */
  samlAcs(body: URLSearchParams | Record<string, string>, options: CallOptions = {}): Promise<string | null> {
    return this.request("POST", "/v1/auth/saml/acs", { ...options, body, bodyKind: "form" });
  }

  /**
   * Saml Login (`GET /v1/auth/saml/login`).
   *
   * Sign in with SAML: off to the identity provider with an AuthnRequest, back at `/v1/auth/saml/acs`.
   * `prompt=login` asks the provider for a fresh sign-in (ForceAuthn), `acr_values` for these authentication
   * contexts. `GET /v1/auth/login` comes here too in SAML mode.
   */
  samlLogin(options: CallOptions & { query?: { return_to?: string; prompt?: string | null; acr_values?: string | null; step?: boolean } } = {}): Promise<string | null> {
    return this.request("GET", "/v1/auth/saml/login", { ...options });
  }

  /**
   * Saml Metadata (`GET /v1/auth/saml/metadata`).
   *
   * This service's SAML metadata, for the identity provider: its entity id, the assertion consumer service
   * (HTTP-POST) and single logout addresses, and its signing certificate when it has one.
   */
  samlMetadata(options: CallOptions = {}): Promise<null> {
    return this.request("GET", "/v1/auth/saml/metadata", { ...options });
  }

  /**
   * Saml Slo Post (`POST /v1/auth/saml/slo`).
   *
   * Single logout on the HTTP-POST binding: a signed LogoutRequest from the identity provider ends that person's
   * sessions from that provider session (the answer goes back to the provider); a LogoutResponse to our own sign-out
   * leads back to the app.
   */
  samlSloPost(body?: URLSearchParams | Record<string, string>, options: CallOptions = {}): Promise<string | null> {
    return this.request("POST", "/v1/auth/saml/slo", { ...options, body, bodyKind: "form" });
  }

  /**
   * Saml Slo Redirect (`GET /v1/auth/saml/slo`).
   *
   * Single logout on the HTTP-Redirect binding. A LogoutRequest from the identity provider (its query string
   * signed) ends that person's sessions from that provider session, and the browser goes back with our
   * LogoutResponse; the provider's LogoutResponse to our own sign-out leads back to the app.
   */
  samlSloRedirect(options: CallOptions = {}): Promise<string | null> {
    return this.request("GET", "/v1/auth/saml/slo", { ...options });
  }

  /**
   * Save File (`PUT /v1/projects/{project_id}/files/{path}`).
   *
   * Save a file. With If-Match, a file changed (or deleted) since that version is refused with 409 and its current
   * `version`, rather than silently undoing the other change. With `If-None-Match: *` the file must be new: one that
   * is there already is refused with 409, its `path` and `version`. Without either the save is unconditional.
   */
  saveFile(projectId: string, path: string, body: S.FileSave, options: CallOptions & { ifMatch?: string | null; ifNoneMatch?: string | null } = {}): Promise<S.SavedFile> {
    return this.request("PUT", "/v1/projects/{project_id}/files/{path}", { ...options, path: { project_id: projectId, path: path }, headers: { ...options.headers, "If-Match": options.ifMatch, "If-None-Match": options.ifNoneMatch }, body, bodyKind: "json" });
  }

  /** Schemas (`GET /scim/v2/Schemas`). */
  schemas(options: CallOptions = {}): Promise<unknown> {
    return this.request("GET", "/scim/v2/Schemas", { ...options });
  }

  /**
   * Scim Status (`GET /v1/org/scim`).
   *
   * Whether the identity provider may provision this organisation's members over SCIM 2.0 (admins).
   */
  scimStatus(options: CallOptions = {}): Promise<S.ScimStatus> {
    return this.request("GET", "/v1/org/scim", { ...options });
  }

  /**
   * Score Summary (`GET /v1/deployments/{dep_id}/scores`).
   *
   * Online scores per evaluator, by hour or day, over the last `days` days.
   */
  scoreSummary(depId: string, options: CallOptions & { query?: { bucket?: "hour" | "day"; days?: number } } = {}): Promise<S.BucketOut[]> {
    return this.request("GET", "/v1/deployments/{dep_id}/scores", { ...options, path: { dep_id: depId } });
  }

  /**
   * Scored Runs (`GET /v1/deployments/{dep_id}/scored-runs`).
   *
   * The deployment's latest scored runs, newest first, with their scores.
   */
  scoredRuns(depId: string, options: CallOptions & { query?: { limit?: number } } = {}): Promise<S.ScoredRunOut[]> {
    return this.request("GET", "/v1/deployments/{dep_id}/scored-runs", { ...options, path: { dep_id: depId } });
  }

  /**
   * Search Guide (`GET /v1/guide/search`).
   *
   * The sections that best match the words of `q`, best first (the search the Copilot uses).
   */
  searchGuide(options: CallOptions & { query: { q: string } }): Promise<S.GuideHit[]> {
    return this.request("GET", "/v1/guide/search", { ...options });
  }

  /**
   * Search Knowledge (`POST /v1/knowledge/{kb_id}/search`).
   *
   * What a Search knowledge block with these settings would find in a run you start: of the documents synced with
   * their permissions, only those you may open in the app.
   */
  searchKnowledge(kbId: string, body: S.SearchIn, options: CallOptions = {}): Promise<S.SearchOut> {
    return this.request("POST", "/v1/knowledge/{kb_id}/search", { ...options, path: { kb_id: kbId }, body, bodyKind: "json" });
  }

  /**
   * Search Runs (`GET /v1/projects/{project_id}/runs/search`).
   *
   * Find conversations by meaning: the project's runs ranked against `q` with its embedding model, the
   * best run of each conversation first. `stale` counts runs not in the index yet (`POST …/runs/search/index`).
   */
  searchRuns(projectId: string, options: CallOptions & { query: { q: string; workflow_id?: string | null; mode?: "hybrid" | "semantic" | "keyword"; limit?: number } }): Promise<S.RunSearchResult> {
    return this.request("GET", "/v1/projects/{project_id}/runs/search", { ...options, path: { project_id: projectId } });
  }

  /**
   * Send Event (`POST /v1/projects/{project_id}/events`).
   *
   * Deliver an event: matching handlers run and the actions they record are performed.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  sendEvent(projectId: string, body: S.EventIn, options: KeyedOptions = {}): Promise<{ [key: string]: unknown }> {
    return this.request("POST", "/v1/projects/{project_id}/events", { ...options, path: { project_id: projectId }, body, bodyKind: "json", keyed: true, holdMs: 330000 });
  }

  /**
   * Send Message (`POST /v1/workflows/{wf_id}/copilot/messages`).
   *
   * Ask the Copilot (`ask`: questions only, any role) or have it build (`build`: builders) — an SSE stream.
   *
   * Answers its server-sent events as they come.
   */
  sendMessage(wfId: string, body: S.MessageIn, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("POST", "/v1/workflows/{wf_id}/copilot/messages", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /**
   * Server Models (`POST /v1/projects/{project_id}/setup/server-models`).
   *
   * The models a local server (Ollama, LM Studio, vLLM, llama.cpp) or an OpenAI-compatible API offers, read from
   * its model list (`/api/tags` for Ollama, `/models` otherwise), so the model name can be picked instead of typed.
   */
  serverModels(projectId: string, body: S.ServerModelsIn, options: CallOptions = {}): Promise<S.ServerModelsOut> {
    return this.request("POST", "/v1/projects/{project_id}/setup/server-models", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Server Settings (`GET /v1/server/settings`).
   *
   * The effective server settings an admin may want to know (never a secret's value).
   */
  serverSettings(options: CallOptions = {}): Promise<S.ServerSetting[]> {
    return this.request("GET", "/v1/server/settings", { ...options });
  }

  /**
   * Server Version (`GET /v1/version`).
   *
   * The release and commit this server runs (Settings > About), for any signed-in user: what support asks for,
   * with the edition and where to get a licence.
   */
  serverVersion(options: CallOptions = {}): Promise<S.ReleaseOut> {
    return this.request("GET", "/v1/version", { ...options });
  }

  /** Service Provider Config (`GET /scim/v2/ServiceProviderConfig`). */
  serviceProviderConfig(options: CallOptions = {}): Promise<unknown> {
    return this.request("GET", "/scim/v2/ServiceProviderConfig", { ...options });
  }

  /**
   * Service Status (`GET /v1/status`).
   *
   * The service's status, for a status page or a monitor: anyone may ask, and the answer says nothing else (no
   * version, no names). Worked out at most every few seconds whoever asks.
   */
  serviceStatus(options: CallOptions = {}): Promise<S.StatusOut> {
    return this.request("GET", "/v1/status", { ...options });
  }

  /**
   * Set Document Meta (`PATCH /v1/knowledge/{kb_id}/documents/{doc_id}`).
   *
   * Set a document's metadata: field names with text, numbers, true/false or lists of them, which a Search
   * knowledge step's filter matches. Searches see it at once.
   */
  setDocumentMeta(kbId: string, docId: string, body: S.DocumentPatch, options: CallOptions = {}): Promise<S.DocumentOut> {
    return this.request("PATCH", "/v1/knowledge/{kb_id}/documents/{doc_id}", { ...options, path: { kb_id: kbId, doc_id: docId }, body, bodyKind: "json" });
  }

  /**
   * Set Gate (`PUT /v1/workflows/{wf_id}/gates/{environment}`).
   *
   * Require an evaluation before publishing to `environment` (admins only). The gate keeps the dataset version
   * and a copy of the evaluators (with the hash of the code a code evaluator runs) as they are now: save it again to
   * pick up later changes. With `red_team_min`, a recent red-team run of the exact workflow being published must
   * have held that share of its attacks too, and covered what `red_team_categories`, `red_team_min_attacks` and
   * `red_team_judge` ask for; with `judge_min_kappa`, every AI judge it measures with must be calibrated
   * against people's labels at least that well (POST /evaluators/{id}/calibrate). With `use_lower_bound` the lower end
   * of each number's 95% interval must reach its minimum, so a handful of examples does not pass by luck.
   */
  setGate(wfId: string, environment: string, body: S.GateIn, options: CallOptions = {}): Promise<S.GateOut> {
    return this.request("PUT", "/v1/workflows/{wf_id}/gates/{environment}", { ...options, path: { wf_id: wfId, environment: environment }, body, bodyKind: "json" });
  }

  /** Set Layout (`PUT /v1/workflows/{wf_id}/layout`). */
  setLayout(wfId: string, body: S.LayoutUpdate, options: CallOptions = {}): Promise<{ [key: string]: unknown }> {
    return this.request("PUT", "/v1/workflows/{wf_id}/layout", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /**
   * Set Member (`PUT /v1/org/members`).
   *
   * Invite someone by email or change their role. Invitations take effect at their first verified sign-in.
   */
  setMember(body: S.MemberIn, options: CallOptions = {}): Promise<S.MemberOut> {
    return this.request("PUT", "/v1/org/members", { ...options, body, bodyKind: "json" });
  }

  /**
   * Set Project Workspace (`PUT /v1/projects/{project_id}/workspace`).
   *
   * Move a project into a Matura workspace, or out of one with `workspace_id: null`. Admins only.
   */
  setProjectWorkspace(projectId: string, body: S.ProjectWorkspaceIn, options: CallOptions = {}): Promise<S.ProjectOut> {
    return this.request("PUT", "/v1/projects/{project_id}/workspace", { ...options, path: { project_id: projectId }, body, bodyKind: "json" });
  }

  /**
   * Set Prompt Label (`PUT /v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}`).
   *
   * Point a label at a version (a new label, or one moved: a rollback is moving it back).
   */
  setPromptLabel(projectId: string, promptName: string, label: string, body: S.PromptLabelIn, options: CallOptions = {}): Promise<S.PromptOut> {
    return this.request("PUT", "/v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}", { ...options, path: { project_id: projectId, prompt_name: promptName, label: label }, body, bodyKind: "json" });
  }

  /**
   * Set Recrawl (`PUT /v1/knowledge/{kb_id}/recrawl`).
   *
   * Fetch the knowledge base's web pages and sitemaps again every `every_hours` hours (null: never).
   */
  setRecrawl(kbId: string, body: S.RecrawlIn, options: CallOptions = {}): Promise<S.KnowledgeBaseOut> {
    return this.request("PUT", "/v1/knowledge/{kb_id}/recrawl", { ...options, path: { kb_id: kbId }, body, bodyKind: "json" });
  }

  /**
   * Set Rule (`PUT /v1/org/environments/{name}/rule`).
   *
   * Set what it takes to release into an environment (admins). Requests already waiting keep the rule they were
   * asked under.
   */
  setRule(name: string, body: S.RuleIn, options: CallOptions = {}): Promise<S.ReleaseRule> {
    return this.request("PUT", "/v1/org/environments/{name}/rule", { ...options, path: { name: name }, body, bodyKind: "json" });
  }

  /**
   * Share Close Conversation (`DELETE /v1/share/{token}/conversation`).
   *
   * "New conversation": a reload no longer brings the visitor's earlier conversations back.
   */
  shareCloseConversation(token: string, options: CallOptions & { xVisitor: string }): Promise<null> {
    return this.request("DELETE", "/v1/share/{token}/conversation", { ...options, path: { token: token }, headers: { ...options.headers, "x-visitor": options.xVisitor } });
  }

  /**
   * Share Conversation (`GET /v1/share/{token}/conversation`).
   *
   * The visitor's latest open conversation on this link, as they saw it (empty for a new visitor): a reload of the
   * chat page shows it again and carries on in the same thread. Kept as long as conversations are.
   */
  shareConversation(token: string, options: CallOptions & { xVisitor: string }): Promise<S.SavedConversation> {
    return this.request("GET", "/v1/share/{token}/conversation", { ...options, path: { token: token }, headers: { ...options.headers, "x-visitor": options.xVisitor } });
  }

  /**
   * Share Feedback (`POST /v1/share/{token}/runs/{run_id}/feedback`).
   *
   * A visitor's thumbs up or down on an answer in one of their conversations (a later rating replaces the
   * earlier one). A thumbs-down puts the run in the annotation queues that ask for them.
   */
  shareFeedback(token: string, runId: string, body: S.ShareFeedbackIn, options: CallOptions = {}): Promise<null> {
    return this.request("POST", "/v1/share/{token}/runs/{run_id}/feedback", { ...options, path: { token: token, run_id: runId }, body, bodyKind: "json" });
  }

  /**
   * Share Info (`GET /v1/share/{token}`).
   *
   * What a chat page shows before the first message. 404 when the link is off or the deployment unpublished.
   */
  shareInfo(token: string, options: CallOptions = {}): Promise<S.ShareInfo> {
    return this.request("GET", "/v1/share/{token}", { ...options, path: { token: token } });
  }

  /**
   * Share Resume (`POST /v1/share/{token}/threads/{thread_id}/resume`).
   *
   * Answer the question a visitor's paused conversation asks, streaming what follows (SSE). Approvals are not
   * given here: anyone with the link could approve, so they wait for the builders on the Runs page.
   *
   * Answers its server-sent events as they come.
   */
  shareResume(token: string, threadId: string, body: S.ShareResumeIn, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("POST", "/v1/share/{token}/threads/{thread_id}/resume", { ...options, path: { token: token, thread_id: threadId }, body, bodyKind: "json" });
  }

  /**
   * Share Run Stream (`POST /v1/share/{token}/runs/stream`).
   *
   * Send a visitor's message: starts a conversation (its id comes back in RUN_STARTED and `x-thread-id`) or
   * continues one of theirs, streaming the answer (SSE).
   *
   * Answers its server-sent events as they come.
   */
  shareRunStream(token: string, body: S.ShareRunIn, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("POST", "/v1/share/{token}/runs/stream", { ...options, path: { token: token }, body, bodyKind: "json" });
  }

  /**
   * Share Upload (`POST /v1/share/{token}/files`).
   *
   * A visitor attaches a file: kept in the deployment's project for the same time as conversations, usable only by
   * this visitor on this link, and only for the workflow's file input (its media types and the size limit apply).
   */
  shareUpload(token: string, body: FormData, options: CallOptions = {}): Promise<S.FilesFileOut> {
    return this.request("POST", "/v1/share/{token}/files", { ...options, path: { token: token }, body, bodyKind: "multipart" });
  }

  /**
   * Sign Out Everywhere (`DELETE /v1/me/sessions`).
   *
   * Sign out everywhere: every web session of yours ends (with `others=true`, all but this one), and the identity
   * provider's bearer tokens issued until now are refused, so other browsers and scripts that use them must sign in
   * again. API tokens are not affected (revoke them under API tokens).
   */
  signOutEverywhere(options: CallOptions & { query?: { others?: boolean } } = {}): Promise<S.SignedOutOut> {
    return this.request("DELETE", "/v1/me/sessions", { ...options });
  }

  /**
   * Sign Out Member (`POST /v1/org/members/{user_id}/sign-out`).
   *
   * Sign a member out everywhere (a lost laptop, a leaver whose removal waits): every web session of theirs ends,
   * and the identity provider's bearer tokens issued until now are refused. They can sign in again unless they are
   * also removed or blocked at the identity provider. Their API tokens are not affected (Settings > API tokens).
   */
  signOutMember(userId: string, options: CallOptions = {}): Promise<S.MemberSignedOut> {
    return this.request("POST", "/v1/org/members/{user_id}/sign-out", { ...options, path: { user_id: userId } });
  }

  /**
   * Skip Setup (`POST /v1/projects/{project_id}/setup/skip`).
   *
   * Hide the setup prompt without choosing a model (templates keep their own models).
   */
  skipSetup(projectId: string, options: CallOptions = {}): Promise<S.SetupOut> {
    return this.request("POST", "/v1/projects/{project_id}/setup/skip", { ...options, path: { project_id: projectId } });
  }

  /**
   * Slack Events (`POST /v1/channels/slack/{binding_id}/events`).
   *
   * Slack's Events API: a mention of the bot or a direct message to it starts (or continues) a conversation with
   * the deployment; the answer comes in the thread. Answered at once; Slack's retries start nothing.
   */
  slackEvents(bindingId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("POST", "/v1/channels/slack/{binding_id}/events", { ...options, path: { binding_id: bindingId } });
  }

  /**
   * Slack Interaction (`POST /v1/channels/slack/{binding_id}/interactions`).
   *
   * Slack's interactivity: Approve and Deny decide as the member of the organisation whose e-mail address Slack has
   * for the person who pressed the button, after the same checks as the Inbox. Anyone else is told so, privately.
   */
  slackInteraction(bindingId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("POST", "/v1/channels/slack/{binding_id}/interactions", { ...options, path: { binding_id: bindingId } });
  }

  /**
   * Spending Caps (`GET /v1/org/spending/caps`).
   *
   * The organisation's and its projects' spending caps, and what each spent today and this month (UTC): runs of
   * every kind, what conversations deleted since had spent, the Copilot and AI judges.
   */
  spendingCaps(options: CallOptions = {}): Promise<S.SpendingCapsOut> {
    return this.request("GET", "/v1/org/spending/caps", { ...options });
  }

  /**
   * Start Batch (`POST /v1/apps/{app_id}/batches`).
   *
   * Run the app once for every row of a CSV file or of an Excel workbook's sheet, a few rows at a time. Each row's
   * run is yours as the app's end user: the organisation's policies and holds, the app's limits and your own
   * limits hold for each. Every row is checked before any starts (422 lists the first problems).
   */
  startBatch(appId: string, body: FormData, options: KeyedOptions = {}): Promise<S.BatchOut> {
    return this.request("POST", "/v1/apps/{app_id}/batches", { ...options, path: { app_id: appId }, body, bodyKind: "multipart", keyed: true });
  }

  /**
   * Start Experiment (`POST /v1/workflows/{wf_id}/experiments`).
   *
   * Start an experiment in the background; follow it with GET /v1/experiments/{id}.
   */
  startExperiment(wfId: string, body: S.ExperimentIn, options: KeyedOptions = {}): Promise<S.ExperimentOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/experiments", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Start Red Team (`POST /v1/workflows/{wf_id}/red-team`).
   *
   * Attack the workflow: make adversarial inputs (prompt injection, jailbreaks, PII extraction,
   * off-topic; planted tool results, knowledge passages and files, tool misuse, exfiltration, prompt leaks), run them
   * as an experiment and score whether it held. The attacks become a dataset, the verdict an evaluator (`red_team`),
   * so everything else about experiments (compare, release gates, results) works on them. Every attack runs as a dry
   * run: tools that change things only record what they would have done.
   */
  startRedTeam(wfId: string, body: S.RedTeamIn, options: KeyedOptions = {}): Promise<S.ExperimentOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/red-team", { ...options, path: { wf_id: wfId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Start Rollout (`POST /v1/deployments/{dep_id}/rollout`).
   *
   * Try a version on part of the deployment's traffic before it serves everyone: `canary` sends a share of new
   * conversations to it, moving through `steps`; `shadow` runs a share of live runs again on it as dry runs nobody
   * sees. The version is checked like a promotion (the environment's rule, policies, secrets, tests, release gate).
   * Where the rule asks for approvals, the rollout waits (`status: pending`) for its release request to be approved.
   */
  startRollout(depId: string, body: S.RolloutIn, options: KeyedOptions = {}): Promise<S.RolloutOut> {
    return this.request("POST", "/v1/deployments/{dep_id}/rollout", { ...options, path: { dep_id: depId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Start Run (`POST /v1/workflows/{wf_id}/runs/stream`).
   *
   * Answers its server-sent events as they come.
   */
  startRun(wfId: string, body: S.RunRequest, options: CallOptions = {}): Promise<EventStream> {
    return this.stream("POST", "/v1/workflows/{wf_id}/runs/stream", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /**
   * Stop All Runs (`POST /v1/org/runs/stop`).
   *
   * The kill switch (admins): stop every run in flight in the organisation, or of one deployment or workflow.
   * Audited with its reason. With `hold`, new runs of the same scope are also refused until an admin releases the
   * hold (`DELETE /v1/org/runs/holds/{hold_id}`) or `hold_until` passes.
   */
  stopAllRuns(body: S.StopRunsIn, options: CallOptions = {}): Promise<S.StopRunsOut> {
    return this.request("POST", "/v1/org/runs/stop", { ...options, body, bodyKind: "json" });
  }

  /**
   * Stop Turn (`POST /v1/workflows/{wf_id}/copilot/stop`).
   *
   * End the Copilot's answer to your last message (the panel's Stop button): the model call is cancelled, so no
   * more tokens are spent; what was said so far stays in the conversation, marked stopped. `stopped: false` when
   * nothing is answering on this server (it already finished, or another replica answers: closing the stream ends it
   * there too).
   */
  stopTurn(wfId: string, options: CallOptions = {}): Promise<S.StopOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/copilot/stop", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Submit Form (`POST /v1/forms/{token}`).
   *
   * Send a form: its fields start a run of the workflow (the answer says only that it was received).
   */
  submitForm(token: string, body: S.FormSubmit, options: CallOptions = {}): Promise<S.FormSent> {
    return this.request("POST", "/v1/forms/{token}", { ...options, path: { token: token }, body, bodyKind: "json" });
  }

  /**
   * Sync Knowledge Source (`POST /v1/knowledge/{kb_id}/sources/{source_id}/sync`).
   *
   * Sync now: new and changed files are fetched and indexed (up to 100 at a time), deleted ones removed. 409 while
   * another sync of the source runs.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  syncKnowledgeSource(kbId: string, sourceId: string, options: CallOptions = {}): Promise<S.SyncResult> {
    return this.request("POST", "/v1/knowledge/{kb_id}/sources/{source_id}/sync", { ...options, path: { kb_id: kbId, source_id: sourceId }, holdMs: 900000 });
  }

  /**
   * Sync Prompts (`POST /v1/workflows/{wf_id}/prompts/sync`).
   *
   * Copy into the draft's blocks the text their saved prompts' labels point at now, and note those versions: what
   * saving a version or publishing does first. An edit of the draft like any other.
   */
  syncPrompts(wfId: string, options: CallOptions = {}): Promise<S.PromptSyncOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/prompts/sync", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Teams Messages (`POST /v1/channels/teams/{binding_id}/messages`).
   *
   * Teams' Bot Connector: a person's message to the bot (a personal chat, or a mention in a channel or a group
   * chat) starts or continues a conversation with the deployment, answered in the same place; a card's Approve or
   * Deny decides as the matching member, after the Inbox's checks. Every request carries Microsoft's signed token,
   * checked before anything else. Answered at once; a message seen before starts nothing.
   */
  teamsMessages(bindingId: string, options: CallOptions = {}): Promise<unknown> {
    return this.request("POST", "/v1/channels/teams/{binding_id}/messages", { ...options, path: { binding_id: bindingId } });
  }

  /**
   * Templates (`GET /v1/templates`).
   *
   * The template gallery: each starter template with its category, tags, difficulty and a sample input; on
   * the hosted service or a server that runs workspace code in a sandbox, not those with a block that runs workspace
   * code inside the server (E041).
   */
  templates(options: CallOptions = {}): Promise<S.TemplateInfo[]> {
    return this.request("GET", "/v1/templates", { ...options });
  }

  /**
   * Test Action Connection (`POST /v1/projects/{project_id}/action-connections/{conn_id}/test`).
   *
   * Try the connection without sending anything: sign in to the mail server, call the API's test address, ask Slack
   * who a bot token is, send a Slack webhook an empty message (which it refuses without posting), or check a webhook's
   * address.
   */
  testActionConnection(projectId: string, connId: string, options: CallOptions = {}): Promise<S.ActionConnectionTest> {
    return this.request("POST", "/v1/projects/{project_id}/action-connections/{conn_id}/test", { ...options, path: { project_id: projectId, conn_id: connId } });
  }

  /**
   * Test Case From Run (`POST /v1/runs/{run_id}/test-case`).
   *
   * Record/replay: a run (e.g. from production) becomes a regression test replaying its model replies.
   */
  testCaseFromRun(runId: string, body: S.FromRunIn, options: KeyedOptions = {}): Promise<S.TestCaseOut> {
    return this.request("POST", "/v1/runs/{run_id}/test-case", { ...options, path: { run_id: runId }, body, bodyKind: "json", keyed: true });
  }

  /**
   * Test Connector (`POST /v1/connectors/{connector_id}/test`).
   *
   * Check a connection works, with the connector's own read-only test call: yours, or (admins) the service's.
   */
  testConnector(connectorId: string, body: S.ConnectorTestIn, options: CallOptions = {}): Promise<S.ConnectorTestOut> {
    return this.request("POST", "/v1/connectors/{connector_id}/test", { ...options, path: { connector_id: connectorId }, body, bodyKind: "json" });
  }

  /**
   * Test Guard Connection (`POST /v1/org/guard-connections/{conn_id}/test`).
   *
   * Send the service a harmless test sentence and check that it answers (admins).
   */
  testGuardConnection(connId: string, options: CallOptions = {}): Promise<S.GuardTestOut> {
    return this.request("POST", "/v1/org/guard-connections/{conn_id}/test", { ...options, path: { conn_id: connId } });
  }

  /**
   * Test Model (`POST /v1/projects/{project_id}/setup/test`).
   *
   * Send one short message to the model with these settings (nothing is saved). Errors say the error's class,
   * the HTTP status and a hint, never the server's answer.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  testModel(projectId: string, body: S.SetupIn, options: CallOptions = {}): Promise<S.SetupTestOut> {
    return this.request("POST", "/v1/projects/{project_id}/setup/test", { ...options, path: { project_id: projectId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Test Model Block (`POST /v1/projects/{project_id}/model-health/test`).
   *
   * Test connection on a model block: one short message with the block's model, address and key (a project
   * secret it names), as a run would send it. Nothing is saved. A slow answer from a busy local server is reported
   * as such, not as a failure.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  testModelBlock(projectId: string, body: S.ModelTestIn, options: CallOptions = {}): Promise<S.SetupTestOut> {
    return this.request("POST", "/v1/projects/{project_id}/model-health/test", { ...options, path: { project_id: projectId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Test Notifications (`POST /v1/org/notifications/test`).
   *
   * Send a sample notification on each channel that is on (e-mail to you), and say how each went.
   */
  testNotifications(options: CallOptions = {}): Promise<S.TestResult[]> {
    return this.request("POST", "/v1/org/notifications/test", { ...options });
  }

  /**
   * Test Notify Rule (`POST /v1/workflows/{wf_id}/notify-rules/test`).
   *
   * Send a sample message to a rule's address now (a saved rule's, by `id`, when no new address is given).
   */
  testNotifyRule(wfId: string, body: S.NotifyTestIn, options: CallOptions = {}): Promise<S.NotifyTestOut> {
    return this.request("POST", "/v1/workflows/{wf_id}/notify-rules/test", { ...options, path: { wf_id: wfId }, body, bodyKind: "json" });
  }

  /**
   * Test Trace Export (`POST /v1/projects/{project_id}/trace-export/test`).
   *
   * Send one test span to the saved destination now.
   */
  testTraceExport(projectId: string, options: CallOptions = {}): Promise<S.TracesTestOut> {
    return this.request("POST", "/v1/projects/{project_id}/trace-export/test", { ...options, path: { project_id: projectId } });
  }

  /**
   * Test Webhook (`POST /v1/org/webhooks/{hook_id}/test`).
   *
   * Send a `webhook.test` event now and say how it went (tried again later like any delivery, if it failed).
   */
  testWebhook(hookId: string, options: CallOptions = {}): Promise<S.WebhookDeliveryOut> {
    return this.request("POST", "/v1/org/webhooks/{hook_id}/test", { ...options, path: { hook_id: hookId } });
  }

  /**
   * Thread Checkpoint (`GET /v1/threads/{thread_id}/checkpoints/{checkpoint_id}`).
   *
   * The state saved at one checkpoint: the Timeline lists checkpoints without it and reads the one picked.
   */
  threadCheckpoint(threadId: string, checkpointId: string, options: CallOptions = {}): Promise<{ [key: string]: unknown }> {
    return this.request("GET", "/v1/threads/{thread_id}/checkpoints/{checkpoint_id}", { ...options, path: { thread_id: threadId, checkpoint_id: checkpointId } });
  }

  /**
   * Thread History (`GET /v1/threads/{thread_id}/history`).
   *
   * The states the conversation went through, newest first. The cursor is a checkpoint's id.
   */
  threadHistory(threadId: string, options: CallOptions & { query?: { include_values?: boolean; limit?: number; cursor?: string | null } } = {}): Promise<{ [key: string]: unknown }[]> {
    return this.request("GET", "/v1/threads/{thread_id}/history", { ...options, path: { thread_id: threadId } });
  }

  /** Every item of `threadHistory`, a page (`limit` items) at a time. */
  iterThreadHistory(threadId: string, options: CallOptions & { query?: { include_values?: boolean; limit?: number } } = {}): AsyncGenerator<{ [key: string]: unknown }> {
    return this.paginate("GET", "/v1/threads/{thread_id}/history", { ...options, path: { thread_id: threadId } }, false);
  }

  /** Thread Runs (`GET /v1/threads/{thread_id}/runs`). */
  threadRuns(threadId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.RunOut[]> {
    return this.request("GET", "/v1/threads/{thread_id}/runs", { ...options, path: { thread_id: threadId } });
  }

  /** Every item of `threadRuns`, a page (`limit` items) at a time. */
  iterThreadRuns(threadId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.RunOut> {
    return this.paginate("GET", "/v1/threads/{thread_id}/runs", { ...options, path: { thread_id: threadId } }, false);
  }

  /**
   * Thread Scores (`GET /v1/threads/{thread_id}/scores`).
   *
   * Every score given to the thread's runs (online evaluators, feedback, reviewers), oldest first.
   */
  threadScores(threadId: string, options: CallOptions & { query?: { limit?: number | null; cursor?: string | null } } = {}): Promise<S.ScoreOut[]> {
    return this.request("GET", "/v1/threads/{thread_id}/scores", { ...options, path: { thread_id: threadId } });
  }

  /** Every item of `threadScores`, a page (`limit` items) at a time. */
  iterThreadScores(threadId: string, options: CallOptions & { query?: { limit?: number | null } } = {}): AsyncGenerator<S.ScoreOut> {
    return this.paginate("GET", "/v1/threads/{thread_id}/scores", { ...options, path: { thread_id: threadId } }, false);
  }

  /**
   * Thread Trajectory (`GET /v1/threads/{thread_id}/trajectory`).
   *
   * The conversation as a tree: each run's steps, helper agents, model replies, tool calls and framework
   * parts, with times and tokens. A run still going on shows what it did so far.
   */
  threadTrajectory(threadId: string, options: CallOptions = {}): Promise<S.ThreadTrajectory> {
    return this.request("GET", "/v1/threads/{thread_id}/trajectory", { ...options, path: { thread_id: threadId } });
  }

  /**
   * Token Exchange (`POST /v1/auth/token-exchange`).
   *
   * Trade a workload's own identity token (GitHub Actions' OIDC token, a Kubernetes service account's) for a
   * one-hour token of a service account that trusts it. No sign-in: the identity token is the credential. Every
   * exchange is in the organisation's audit log, with the token's issuer and subject. An identity token is traded
   * once: ask the platform for a new one for the next exchange.
   */
  tokenExchange(body: S.TokenExchangeIn, options: CallOptions = {}): Promise<S.TokenExchangeOut> {
    return this.request("POST", "/v1/auth/token-exchange", { ...options, body, bodyKind: "json" });
  }

  /**
   * Trigger Rule (`GET /v1/workflows/{wf_id}/trigger-rule`).
   *
   * Whether a trigger of this workflow may run its draft, and the environments one can be bound to.
   */
  triggerRule(wfId: string, options: CallOptions = {}): Promise<S.TriggerRuleOut> {
    return this.request("GET", "/v1/workflows/{wf_id}/trigger-rule", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Trigger Sample (`GET /v1/triggers/{trigger_id}/sample`).
   *
   * The delivery "Listen" kept (for a day), and whether it is still listening.
   */
  triggerSample(triggerId: string, options: CallOptions = {}): Promise<S.SampleOut> {
    return this.request("GET", "/v1/triggers/{trigger_id}/sample", { ...options, path: { trigger_id: triggerId } });
  }

  /**
   * Try Action (`POST /v1/connectors/{connector_id}/actions/{action}/try`).
   *
   * Try an action while building: the request it would send, and with `send` its result. A write action is
   * really carried out when sent.
   */
  tryAction(connectorId: string, action: string, body: S.ConnectorTryIn, options: CallOptions = {}): Promise<S.ConnectorTryOut> {
    return this.request("POST", "/v1/connectors/{connector_id}/actions/{action}/try", { ...options, path: { connector_id: connectorId, action: action }, body, bodyKind: "json" });
  }

  /**
   * Try Evaluator (`POST /v1/evaluators/{evaluator_id}/try`).
   *
   * Score a hand-written observation (input, output, reference, trajectory) without running anything.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  tryEvaluator(evaluatorId: string, body: S.Observation, options: CallOptions = {}): Promise<S.Score> {
    return this.request("POST", "/v1/evaluators/{evaluator_id}/try", { ...options, path: { evaluator_id: evaluatorId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /**
   * Try Org Guard (`POST /v1/org/guards/{guard_id}/try`).
   *
   * Check a sample text with a guard, as it would at its stage (admins): nothing is kept or counted.
   *
   * The server may take up to 5 minutes to answer; the client waits as long.
   */
  tryOrgGuard(guardId: string, body: S.GuardTryIn, options: CallOptions = {}): Promise<S.GuardTryOut> {
    return this.request("POST", "/v1/org/guards/{guard_id}/try", { ...options, path: { guard_id: guardId }, body, bodyKind: "json", holdMs: 330000 });
  }

  /** Unpublish (`DELETE /v1/deployments/{dep_id}`). */
  unpublish(depId: string, options: CallOptions = {}): Promise<null> {
    return this.request("DELETE", "/v1/deployments/{dep_id}", { ...options, path: { dep_id: depId } });
  }

  /**
   * Update Action Connection (`PATCH /v1/projects/{project_id}/action-connections/{conn_id}`).
   *
   * Rename a connection, change its settings or set its secrets (one left out stays). A change makes it untested.
   */
  updateActionConnection(projectId: string, connId: string, body: S.ActionConnectionPatch, options: CallOptions = {}): Promise<S.ActionConnectionOut> {
    return this.request("PATCH", "/v1/projects/{project_id}/action-connections/{conn_id}", { ...options, path: { project_id: projectId, conn_id: connId }, body, bodyKind: "json" });
  }

  /** Update Dataset (`PATCH /v1/datasets/{ds_id}`). */
  updateDataset(dsId: string, body: S.DatasetPatch, options: CallOptions = {}): Promise<S.DatasetDetail> {
    return this.request("PATCH", "/v1/datasets/{ds_id}", { ...options, path: { ds_id: dsId }, body, bodyKind: "json" });
  }

  /** Update Evaluator (`PATCH /v1/evaluators/{evaluator_id}`). */
  updateEvaluator(evaluatorId: string, body: S.EvaluatorPatch, options: CallOptions = {}): Promise<S.EvaluatorOut> {
    return this.request("PATCH", "/v1/evaluators/{evaluator_id}", { ...options, path: { evaluator_id: evaluatorId }, body, bodyKind: "json" });
  }

  /** Update Example (`PATCH /v1/datasets/{ds_id}/examples/{ex_id}`). */
  updateExample(dsId: string, exId: string, body: S.ExamplePatch, options: CallOptions = {}): Promise<S.DatasetDetail> {
    return this.request("PATCH", "/v1/datasets/{ds_id}/examples/{ex_id}", { ...options, path: { ds_id: dsId, ex_id: exId }, body, bodyKind: "json" });
  }

  /**
   * Update Guard Connection (`PATCH /v1/org/guard-connections/{conn_id}`).
   *
   * Rename a guard connection, change its settings or set its keys (one left out stays). A change makes it
   * untested. Changing where it sends text needs its key again: a key must not follow it to another address.
   */
  updateGuardConnection(connId: string, body: S.GuardConnectionPatch, options: CallOptions = {}): Promise<S.GuardConnectionOut> {
    return this.request("PATCH", "/v1/org/guard-connections/{conn_id}", { ...options, path: { conn_id: connId }, body, bodyKind: "json" });
  }

  /**
   * Update Incident (`PATCH /v1/org/incidents/{incident_id}`).
   *
   * Open or dismiss a draft, close an incident (or open it again), and record what was found and done. A serious
   * incident is closed only once it was reported (`reported_at`).
   */
  updateIncident(incidentId: string, body: S.IncidentPatch, options: CallOptions = {}): Promise<S.IncidentOut> {
    return this.request("PATCH", "/v1/org/incidents/{incident_id}", { ...options, path: { incident_id: incidentId }, body, bodyKind: "json" });
  }

  /**
   * Update Knowledge Base (`PATCH /v1/knowledge/{kb_id}`).
   *
   * A new embedding model or chunking marks the knowledge base stale until it is reindexed.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  updateKnowledgeBase(kbId: string, body: S.KnowledgeBasePatch, options: CallOptions = {}): Promise<S.KnowledgeBaseOut> {
    return this.request("PATCH", "/v1/knowledge/{kb_id}", { ...options, path: { kb_id: kbId }, body, bodyKind: "json", holdMs: 900000 });
  }

  /**
   * Update Knowledge Source (`PATCH /v1/knowledge/{kb_id}/sources/{source_id}`).
   *
   * Rename the source, change how often it syncs, or (admins, for an app) follow another folder or change whether
   * it mirrors permissions (switched on, its documents are hidden until the next sync reads who may open them).
   */
  updateKnowledgeSource(kbId: string, sourceId: string, body: S.SourcePatch, options: CallOptions = {}): Promise<S.SourceOut> {
    return this.request("PATCH", "/v1/knowledge/{kb_id}/sources/{source_id}", { ...options, path: { kb_id: kbId, source_id: sourceId }, body, bodyKind: "json" });
  }

  /** Update Online (`PATCH /v1/online-evaluators/{oev_id}`). */
  updateOnline(oevId: string, body: S.OnlinePatch, options: CallOptions = {}): Promise<S.OnlineOut> {
    return this.request("PATCH", "/v1/online-evaluators/{oev_id}", { ...options, path: { oev_id: oevId }, body, bodyKind: "json" });
  }

  /**
   * Update Prompt (`PATCH /v1/projects/{project_id}/prompts/{prompt_name}`).
   *
   * Change a prompt's description (its text changes by saving a version).
   */
  updatePrompt(projectId: string, promptName: string, body: S.PromptPatch, options: CallOptions = {}): Promise<S.PromptOut> {
    return this.request("PATCH", "/v1/projects/{project_id}/prompts/{prompt_name}", { ...options, path: { project_id: projectId, prompt_name: promptName }, body, bodyKind: "json" });
  }

  /**
   * Update Queue (`PATCH /v1/annotation-queues/{aq_id}`).
   *
   * The rubric stays as it was created: reviews already given are scored against it.
   */
  updateQueue(aqId: string, body: S.QueuePatch, options: CallOptions = {}): Promise<S.QueueOut> {
    return this.request("PATCH", "/v1/annotation-queues/{aq_id}", { ...options, path: { aq_id: aqId }, body, bodyKind: "json" });
  }

  /** Update Red Team Schedule (`PATCH /v1/workflows/{wf_id}/red-team/schedules/{schedule_id}`). */
  updateRedTeamSchedule(wfId: string, scheduleId: string, body: S.SchedulePatch, options: CallOptions = {}): Promise<S.ScheduleOut> {
    return this.request("PATCH", "/v1/workflows/{wf_id}/red-team/schedules/{schedule_id}", { ...options, path: { wf_id: wfId, schedule_id: scheduleId }, body, bodyKind: "json" });
  }

  /**
   * Update Role (`PUT /v1/org/roles/{role_key}`).
   *
   * Change a role's name, description and permissions; its base stays. Its members get the change at once.
   */
  updateRole(roleKey: string, body: S.RoleChange, options: CallOptions = {}): Promise<S.RoleOut> {
    return this.request("PUT", "/v1/org/roles/{role_key}", { ...options, path: { role_key: roleKey }, body, bodyKind: "json" });
  }

  /**
   * Update Service Account (`PATCH /v1/org/service-accounts/{sa_id}`).
   *
   * Change an account; its tokens follow at once (a narrower role, scope or project list applies to them too).
   */
  updateServiceAccount(saId: string, body: S.ServiceAccountChange, options: CallOptions = {}): Promise<S.ServiceAccountOut> {
    return this.request("PATCH", "/v1/org/service-accounts/{sa_id}", { ...options, path: { sa_id: saId }, body, bodyKind: "json" });
  }

  /**
   * Update Service Connection (`PATCH /v1/org/connectors/{connector_id}/connections/{connection_id}`).
   *
   * Rename a service connection, choose which projects or environment may use it, or make it the default (admins).
   * 409 when the name is taken, or something chooses the connection by its name. A workflow that names it and may no
   * longer use it is refused at its next run.
   */
  updateServiceConnection(connectorId: string, connectionId: string, body: S.ServiceConnectionPatch, options: CallOptions = {}): Promise<S.ServiceConnectionOut> {
    return this.request("PATCH", "/v1/org/connectors/{connector_id}/connections/{connection_id}", { ...options, path: { connector_id: connectorId, connection_id: connectionId }, body, bodyKind: "json" });
  }

  /**
   * Update Share (`PUT /v1/deployments/{dep_id}/share`).
   *
   * Switch the share link on or off and set the chat page's title, greeting, suggested prompts, the input
   * messages go to and the wording of its AI notice (which cannot be removed).
   */
  updateShare(depId: string, body: S.ShareSettingsIn, options: CallOptions = {}): Promise<S.ShareOut> {
    return this.request("PUT", "/v1/deployments/{dep_id}/share", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Update System Record (`PUT /v1/deployments/{dep_id}/system-record`).
   *
   * Replace what people wrote in the record (every field; leave one empty to clear it). The owner must be a
   * member, and a risk class needs a rationale. Lowering the risk class, or clearing it, needs the permission to manage
   * policies (an admin): it lifts what a high-risk system must keep and report. The audit log keeps the risk class (the
   * one before too, when it changed), owner and review date.
   */
  updateSystemRecord(depId: string, body: S.RecordFields, options: CallOptions = {}): Promise<S.SystemRecordOut> {
    return this.request("PUT", "/v1/deployments/{dep_id}/system-record", { ...options, path: { dep_id: depId }, body, bodyKind: "json" });
  }

  /**
   * Update Table (`PATCH /v1/projects/{project_id}/tables/{table_id}`).
   *
   * Rename a table (steps that name the old name make a new one), or change its columns' order and names shown.
   */
  updateTable(projectId: string, tableId: string, body: S.TablePatch, options: CallOptions = {}): Promise<S.TableOut> {
    return this.request("PATCH", "/v1/projects/{project_id}/tables/{table_id}", { ...options, path: { project_id: projectId, table_id: tableId }, body, bodyKind: "json" });
  }

  /**
   * Update Webhook (`PATCH /v1/org/webhooks/{hook_id}`).
   *
   * Change an event webhook; `new_secret` replaces its signing secret, returned this once.
   */
  updateWebhook(hookId: string, body: S.WebhookPatch, options: CallOptions = {}): Promise<S.WebhookSaved> {
    return this.request("PATCH", "/v1/org/webhooks/{hook_id}", { ...options, path: { hook_id: hookId }, body, bodyKind: "json" });
  }

  /**
   * Upload Documents (`POST /v1/knowledge/{kb_id}/documents`).
   *
   * Upload files (multipart field `files`, up to 20 at a time, 20 MB each), in one transaction: a file that
   * cannot be read or added (unreadable, the same text twice, too many chunks) adds none of them.
   *
   * The server may take up to 15 minutes to answer; the client waits as long.
   */
  uploadDocuments(kbId: string, body: FormData, options: KeyedOptions = {}): Promise<S.DocumentOut[]> {
    return this.request("POST", "/v1/knowledge/{kb_id}/documents", { ...options, path: { kb_id: kbId }, body, bodyKind: "multipart", keyed: true, holdMs: 900000 });
  }

  /**
   * Upload File (`POST /v1/projects/{project_id}/uploads`).
   *
   * Upload a file for a run's file field (10 MB at most by default). Its type is read from its content.
   */
  uploadFile(projectId: string, body: FormData, options: KeyedOptions & { query?: { accept?: string | null } } = {}): Promise<S.FilesFileOut> {
    return this.request("POST", "/v1/projects/{project_id}/uploads", { ...options, path: { project_id: projectId }, body, bodyKind: "multipart", keyed: true });
  }

  /**
   * Usable Connections (`GET /v1/projects/{project_id}/connector-connections`).
   *
   * The organisation's service connections this project may use, by app and name: what a step, an agent's app block
   * and an app trigger choose from.
   */
  usableConnections(projectId: string, options: CallOptions = {}): Promise<S.UsableConnectionOut[]> {
    return this.request("GET", "/v1/projects/{project_id}/connector-connections", { ...options, path: { project_id: projectId } });
  }

  /** Validate Workflow (`POST /v1/workflows/{wf_id}/validate`). */
  validateWorkflow(wfId: string, options: CallOptions = {}): Promise<S.Diagnostic[]> {
    return this.request("POST", "/v1/workflows/{wf_id}/validate", { ...options, path: { wf_id: wfId } });
  }

  /**
   * Verify Audit Log (`GET /v1/org/audit/verify`).
   *
   * Check the organisation's audit log against its hash chain (admins): every entry is recomputed, so an entry
   * changed or deleted after it was written shows. It reads the whole log: a long one takes a while.
   */
  verifyAuditLog(options: CallOptions = {}): Promise<S.AuditVerifyOut> {
    return this.request("GET", "/v1/org/audit/verify", { ...options });
  }

  /**
   * Waiting (`GET /v1/waiting`).
   *
   * The decisions a workflow's step names you for, by your address or a group you are in, newest first. Only what
   * you may decide now: what waits for others is not listed, nor how much of it there is.
   */
  waiting(options: CallOptions & { query?: { limit?: number; cursor?: string | null } } = {}): Promise<S.WaitingPage> {
    return this.request("GET", "/v1/waiting", { ...options });
  }

  /** Every item of `waiting`, a page (`limit` items) at a time. */
  iterWaiting(options: CallOptions & { query?: { limit?: number } } = {}): AsyncGenerator<S.WaitingItem> {
    return this.paginate("GET", "/v1/waiting", { ...options }, true);
  }

  /**
   * Webhook (`POST /v1/hooks/{trigger_id}`).
   *
   * Start a run from a webhook delivery signed by AgentCanvas's signature or by the sending app's own (401 on a
   * bad, stale or missing signature, before anything else happens). A delivery already received starts nothing: 409,
   * or, for an app that takes that for a failure and sends it again, 200 with `duplicate: true`. Mailgun and Postmark
   * take only 200 for received, so that is what they get instead of 202.
   */
  webhook(triggerId: string, options: KeyedOptions = {}): Promise<unknown> {
    return this.request("POST", "/v1/hooks/{trigger_id}", { ...options, path: { trigger_id: triggerId }, keyed: true });
  }

  /**
   * Webhook Event Types (`GET /v1/org/webhook-event-types`).
   *
   * Every event type a webhook can get, with what it means.
   */
  webhookEventTypes(options: CallOptions = {}): Promise<S.WebhookEventTypeOut[]> {
    return this.request("GET", "/v1/org/webhook-event-types", { ...options });
  }

  /**
   * Webhook Presets (`GET /v1/webhook-presets`).
   *
   * The apps whose own webhook signatures a webhook trigger can check (auth=preset), with how to set each up.
   */
  webhookPresets(options: CallOptions = {}): Promise<S.PresetOut[]> {
    return this.request("GET", "/v1/webhook-presets", { ...options });
  }

  /**
   * Webhook Push Triggers (`GET /v1/webhook-push-triggers`).
   *
   * The app triggers that can be instant: the app calls a webhook (`config.source`) instead of being read about
   * once a minute. Whoever sets it up pastes the address at the app; nothing is registered there for you.
   */
  webhookPushTriggers(options: CallOptions = {}): Promise<S.PushTriggerOut[]> {
    return this.request("GET", "/v1/webhook-push-triggers", { ...options });
  }

  /**
   * Webhook Token (`POST /v1/hooks/{trigger_id}/{token}`).
   *
   * Start a run from a delivery to a webhook's secret address: anyone with the address may call it, so keep it
   * like a password (401 for a wrong one, the same as an unknown trigger).
   */
  webhookToken(triggerId: string, token: string, options: KeyedOptions = {}): Promise<unknown> {
    return this.request("POST", "/v1/hooks/{trigger_id}/{token}", { ...options, path: { trigger_id: triggerId, token: token }, keyed: true });
  }

  /**
   * Withdraw Release (`POST /v1/release-requests/{req_id}/withdraw`).
   *
   * Take a release request back (the person who asked, or an admin).
   */
  withdrawRelease(reqId: string, options: CallOptions = {}): Promise<S.ReleaseRequestOut> {
    return this.request("POST", "/v1/release-requests/{req_id}/withdraw", { ...options, path: { req_id: reqId } });
  }

  /**
   * Workflow Uses Project Model (`POST /v1/workflows/{wf_id}/use-project-model`).
   *
   * Every model block of this workflow follows the project's model (Settings > Models) from now on.
   */
  workflowUsesProjectModel(wfId: string, options: CallOptions & { ifMatch?: string | null } = {}): Promise<S.UsedProjectModel> {
    return this.request("POST", "/v1/workflows/{wf_id}/use-project-model", { ...options, path: { wf_id: wfId }, headers: { ...options.headers, "If-Match": options.ifMatch } });
  }

  /**
   * Workspace Catalog (`GET /v1/projects/{project_id}/workspace/catalog`).
   *
   * What the workspace contributes to the palette: tools, custom nodes, scripts, event handlers (AST scan).
   */
  workspaceCatalog(projectId: string, options: CallOptions & { query?: { workflow_id?: string | null } } = {}): Promise<S.CatalogOut> {
    return this.request("GET", "/v1/projects/{project_id}/workspace/catalog", { ...options, path: { project_id: projectId } });
  }
}
