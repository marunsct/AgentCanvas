/* The API's request and response bodies. Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_clients.py (make clients). Do not edit. */

export interface AbortIn {
  /** why it is stopped (the rollout and audit log keep it) */
  reason?: string;
}

export interface AcceptIn {
  /** the indices of the changes to apply; null = all */
  commands?: number[] | null;
  /** the indices of the files to write; null = all */
  files?: number[] | null;
  /** add the proposal's notes to the project's Copilot notes */
  notes?: boolean;
  /** the indices of the tests to save; null = all */
  tests?: number[] | null;
  /** the indices of the triggers to make, switched off; null = all */
  triggers?: number[] | null;
}

export interface AcceptOut {
  /** the saved draft and the inverse batch (one undo step); null when no change was kept */
  workflow: CommandResult | null;
}

export interface ActionConnectionIn {
  /** smtp: host, port, security (starttls|tls|none), username, from. http_auth: scheme (bearer|api_key|basic), hosts (where the key may be sent), header (api_key), username (basic), test_url. slack_webhook, teams_webhook: channel (shown only). slack_bot: channel (where steps post unless they say). webhook: allow_private_network. imap: host, port, security (tls|starttls), username, address (where people send mail; the user name when it is an address). The host of a webhook's address is kept as host. */
  config?: { [key: string]: unknown };
  /** the environment this is the connection of (e.g. prod), replacing every environment's of the same name there; null: every environment's */
  environment?: string | null;
  /** smtp: an e-mail server; http_auth: how to sign in to a web API; slack_webhook: a Slack incoming webhook; slack_bot: a Slack app's bot token; teams_webhook: a Teams workflow webhook; webhook: any address that takes messages and rows as JSON (Zapier, Make, Power Automate…); imap: a mailbox e-mail triggers read */
  kind: "smtp" | "http_auth" | "slack_webhook" | "slack_bot" | "teams_webhook" | "webhook" | "imap";
  /** how steps name it, e.g. Support mailbox */
  name: string;
  /** smtp: password; http_auth: token (bearer, api_key) or password (basic); slack_webhook, teams_webhook: url; slack_bot: token (xoxb-…); webhook: url and an optional token (sent as a bearer token); imap: password */
  secret?: { [key: string]: string };
}

export interface ActionConnectionOut {
  config: { [key: string]: unknown };
  created_at: string;
  /** null: every environment's; else that environment's own */
  environment: string | null;
  id: string;
  kind: string;
  /** the kind in plain words */
  kind_label: string;
  name: string;
  /** what it still needs before a step can use it, in plain words */
  needs: string | null;
  /** which secrets are set (never their values) */
  secrets_set: string[];
  /** untested, ok or failed: how its last test went */
  status: string;
  status_detail: string | null;
  /** the step types that can use it */
  steps: string[];
  updated_at: string;
}

export interface ActionConnectionPatch {
  /** the whole of its settings (replaces them) */
  config?: { [key: string]: unknown } | null;
  name?: string | null;
  /** secrets to set; one left out stays as it is, an empty value removes it */
  secret?: { [key: string]: string } | null;
}

export interface ActionConnectionTest {
  error: string | null;
  ok: boolean;
}

/**
 * Structured progress that is not conversation content, materialised as a
 * message so it keeps its place in the sequence. Stands alone rather than
 * composing BaseMessage, because its content is an object rather than a
 * string.
 */
export interface ActivityMessage {
  activityType: string;
  content: { [key: string]: unknown };
  id: string;
  metadata?: { [key: string]: unknown } | null;
  role?: "activity";
  subagentRunId?: string | null;
  [key: string]: unknown;
}

export interface AddNode {
  index?: number | null;
  node: Node;
  op?: "AddNode";
}

export interface AddResource {
  index?: number | null;
  op?: "AddResource";
  resource: Resource;
}

export interface AddToDataset {
  dataset_id: string;
  /** the corrected output: channel -> expected value */
  reference: { [key: string]: unknown };
}

export interface AdvanceIn {
  /** said in the release history when it completes */
  message?: string;
}

/**
 * A call an assistant message made. Carries no subagent attribution of its
 * own and inherits its containing message's, since several calls can share
 * one parent.
 */
export interface AgUiToolCall {
  encryptedValue?: string | null;
  function: FunctionCall;
  id: string;
  metadata?: { [key: string]: unknown } | null;
  type?: "function";
  [key: string]: unknown;
}

export interface AgentCodeOut {
  code: string;
  export_problems: string[];
  file?: string;
  framework: string;
  gaps?: DesignGapOut[];
  label: string;
  problems: string[];
}

export interface AgentFrameworkOut {
  api: string;
  hosted?: boolean;
  id: string;
  installed: boolean;
  label: string;
  own_env: boolean;
  packages: string[];
  structured_output: boolean;
}

export interface AgentSpecExport {
  report: string[];
  spec: { [key: string]: unknown };
}

export interface AgentSpecImport {
  name?: string | null;
  spec: { [key: string]: unknown };
}

export interface AgentSpecImported {
  created_at: string;
  diagnostics: Diagnostic[];
  id: string;
  ir: { [key: string]: unknown };
  ir_hash: string;
  /** created from a template: the files, dataset, evaluators, tests and schedule it added */
  kit?: KitOut | null;
  layout: { [key: string]: unknown };
  name: string;
  project_id: string;
  report: string[];
  updated_at: string;
  version: number;
}

export interface AlertOut {
  baseline: number | null;
  created_at: string;
  deployment_id: string;
  evaluator: string;
  id: string;
  kind: string;
  message: string;
  resolved_at: string | null;
  value: number;
}

export interface AnnotateIn {
  add_to_dataset?: AddToDataset | null;
  comment?: string;
  /** criterion -> points (1..scale) */
  scores: { [key: string]: number };
}

export interface AnnotationOut {
  comment: string;
  created_at: string;
  reviewer: string;
  scores: { [key: string]: number };
}

export interface ApiEndUserIn {
  /** the `user_id` you sent with their runs; left out by a person signed in with OAuth (their own) */
  user_id?: string | null;
}

export interface ApiResult {
  /** for a paused run whose pause was answered since: the id of the run that went on from it (the newest, when it paused again), which GET answers too */
  continued_as?: string | null;
  /** how the run named in `continued_as` is */
  continued_status?: "success" | "interrupted" | "error" | "cancelled" | "running" | null;
  error?: string | null;
  /** marks the output as AI-generated (AI Act Art. 50) */
  generated_by?: GeneratedBy;
  interrupts?: { [key: string]: unknown }[];
  output?: { [key: string]: unknown } | null;
  run_id: string;
  status: "success" | "interrupted" | "error" | "cancelled" | "running";
  thread_id: string;
}

export interface ApiResumeIn {
  /** an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret */
  callback_url?: string | null;
  /** the pause this answers (an id from the run's interrupts); may be left out only while one waits */
  interrupt_id?: string | null;
  value?: unknown;
}

export interface ApiRunIn {
  /** an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret */
  callback_url?: string | null;
  context?: { [key: string]: unknown };
  input?: { [key: string]: unknown };
  /** labels for this run; online evaluators can filter on them */
  metadata?: { [key: string]: string };
  /** continue a conversation this deployment started */
  thread_id?: string | null;
  /** your end user's id; context fields with source 'user' get api:<deployment>:<user_id> */
  user_id?: string | null;
}

export interface AppCard {
  category: string;
  description: string;
  /** the deployment's environment (prod, staging…) */
  environment: string;
  icon: string;
  id: string;
  mode: string;
  title: string;
}

export interface AppInfo {
  /** always shown: tells people they are using an AI */
  ai_notice: string;
  category: string;
  /** a chat app: the input each message goes to */
  chat?: InputShape | null;
  description: string;
  /** the deployment's environment (prod, staging…) */
  environment: string;
  form: FormShape;
  icon: string;
  id: string;
  mode: string;
  output_layout: LayoutItem[];
  submit_label: string;
  title: string;
}

export interface AppResultOut {
  answer?: string;
  /** what went wrong, in a sentence (details stay with the builders) */
  error?: string | null;
  note?: string | null;
  /** what the run asks you: [{id, question}] */
  questions?: { [key: string]: unknown }[];
  result?: ResultItem[];
  run_id: string;
  /** running, success, interrupted, error or cancelled */
  status: string;
  thread_id: string;
  /** approval or timer: it waits, not for you */
  waiting?: string | null;
}

export interface AppResumeIn {
  /** the question this answers */
  interrupt_id?: string | null;
  /** the answer */
  text: string;
}

export interface AppRunIn {
  /** ids of files you uploaded to this app */
  files?: string[];
  /** a form app: the form's values */
  input?: { [key: string]: unknown };
  /** a chat app: the message */
  message?: string | null;
  /** a chat app: continue one of your conversations */
  thread_id?: string | null;
}

export interface AppRunOut {
  ended_at?: string | null;
  run_id: string;
  started_at: string;
  status: string;
  thread_id: string;
  /** what the run was started with, shortened */
  title?: string | null;
}

export interface AppSettingsIn {
  audience?: "org" | "project" | "link" | null;
  category?: string | null;
  description?: string | null;
  enabled?: boolean | null;
  icon?: string | null;
  mode?: "form" | "chat" | null;
  output_layout?: LayoutItem[] | null;
  submit_label?: string | null;
  title?: string | null;
}

export interface AppSettingsOut {
  /** org: every member; project: the project's members; link: who has the address */
  audience: string;
  /** the workflow has a text input a chat message could go to */
  can_chat: boolean;
  category: string;
  deployment_id: string;
  description: string;
  enabled: boolean;
  environment: string;
  /** the form people fill in, as the published version asks for it */
  form: FormShape;
  icon: string;
  /** form: a form and its result; chat: a conversation */
  mode: string;
  output_layout: LayoutItem[];
  /** the output fields a result may show */
  outputs: string[];
  /** the app's page, relative to the web app */
  path: string;
  submit_label: string;
  /** the gallery's name for it (the workflow's name until one is set) */
  title: string;
  updated_at?: string | null;
}

export interface AppliedTrigger {
  enabled: boolean;
  /** a form: its page (`/f/<token>`), for builders only */
  form_url?: string | null;
  id: string;
  kind: string;
  /** what the sending app checks with, shown this once */
  secret?: string | null;
  /** a secret address: where to POST, shown this once */
  secret_url?: string | null;
  /** a webhook or mail service: where it posts */
  url?: string | null;
}

export interface ApplyIn {
  /** question id -> answer: a choice's value, text, e-mail addresses, a connection's id, a knowledge base's name, a time (HH:MM), a time zone, or a channel or folder of an app (its id, or an object with the question's `fields`) */
  answers?: { [key: string]: unknown };
  /** the workflow's name (default: the wizard's) */
  name?: string | null;
}

export interface Approval {
  /** who may decide */
  deciders: string;
  label: string;
  step: string;
  /** what a person approves or answers */
  what: string;
}

export interface ApprovalIn {
  /** true: on the approved list; false: off it; null: unchanged */
  approved?: boolean | null;
  /** true: refused whatever the list says; null: unchanged */
  blocked?: boolean | null;
  model_id: string;
}

export interface ApprovalOut {
  at: string;
  comment?: string;
  email: string | null;
  user_id: string;
}

export interface ApproveOut {
  /** shown once: when the release created the deployment's first key */
  api_key?: string | null;
  /** the deployment, once the last approval released it */
  deployment?: DeploymentOut | null;
  request: ReleaseRequestOut;
}

export interface ArmStats {
  /** how many of `succeeded` have a known cost: what the mean is of */
  costed?: number;
  /** the 95% interval of `error_rate` */
  error_interval?: number[] | null;
  error_rate: number | null;
  errors: number;
  /** the interval of `guard_block_rate` */
  guard_block_interval?: number[] | null;
  guard_block_rate: number | null;
  /** runs a guard or safety block stopped */
  guard_blocked: number;
  /** mean cost of a successful run, in USD (null: not known, see `unpriced`) */
  mean_cost_usd?: number | null;
  mean_score: number | null;
  /** mean time of a successful run from its start to its end, in seconds */
  mean_seconds?: number | null;
  /** finished runs (success or error) */
  runs: number;
  /** online scores */
  scored: number;
  /** the successful runs that time and cost are taken from (live: since the rollout began, unless a canary gives it no new conversations) */
  succeeded?: number;
  /** models without a price that answered these runs: what they cost is not known, so the cost rule is not judged */
  unpriced?: string[];
}

/**
 * A message from the agent. Content is optional because a turn may consist
 * only of tool calls.
 */
export interface AssistantMessage {
  content?: string | null;
  encryptedValue?: string | null;
  id: string;
  metadata?: { [key: string]: unknown } | null;
  name?: string | null;
  role?: "assistant";
  subagentRunId?: string | null;
  toolCalls?: AgUiToolCall[] | null;
  [key: string]: unknown;
}

export interface AttachShape {
  /** the media types it takes, e.g. image/* */
  accept?: string | null;
  /** the file input a visitor's attachments go to */
  field: string;
  /** true: the field is a list of files */
  multiple?: boolean;
}

/** An audio part. */
export interface AudioPart {
  id?: string | null;
  metadata?: unknown;
  source: DataSource | UrlSource | FileSource;
  type?: "audio";
  [key: string]: unknown;
}

export interface AuditOut {
  action: string;
  actor_email: string | null;
  actor_id: string | null;
  created_at: string;
  detail: { [key: string]: unknown };
  id: number;
  ip: string | null;
  target: string;
}

export interface AuditVerifyOut {
  anchor: ChainAnchor | null;
  /** chained entries checked */
  checked: number;
  first_id: number | null;
  /** the last entry's hash: compare it with the copy forwarded to the SIEM */
  head_hash: string | null;
  last_id: number | null;
  /** every chained entry is as it was written, and none is missing */
  ok: boolean;
  /** the first 50 */
  problems: ChainProblem[];
  /** older entries, written before the hash chain existed */
  unchained: number;
}

export interface AuthConfig {
  audience?: string | null;
  client_id?: string | null;
  issuer?: string | null;
  mode: "dev" | "oidc" | "matura" | "saml";
  portal_url?: string | null;
  scopes?: string | null;
  session?: "token" | "cookie";
  tenant_param?: string | null;
}

export interface AuthorizeIn {
  /** the page of this app to come back to */
  return_to?: string;
  /** the app connector's server URL */
  server_url: string;
  /** connect the organisation's service identity (admins) instead of you */
  service?: boolean;
}

export interface AuthorizeOut {
  /** send the browser here */
  authorization_url: string;
  /** the MCP server's host */
  host: string;
  /** the sign-in server the browser goes to */
  issuer: string;
  /** the sign-in server's host: show it when it differs from `host` */
  issuer_host: string;
  /** the MCP server the connection is for (tokens are sent there) */
  resource: string;
}

export interface BackfillIn {
  /** runs that started in the last this many days */
  days?: number;
  /** runs looked at, newest first */
  limit?: number;
  /** only these online evaluators of the deployment (default: all) */
  online_evaluator_ids?: string[] | null;
  /** apply each evaluator's sampling rate; false: score every run */
  sampling?: boolean;
}

export interface BackfillOut {
  /** runs already scored by those evaluators, or waiting to be */
  already: number;
  /** runs waiting to be scored now, every deployment's */
  backlog: number;
  /** runs left out: the scoring backlog is full */
  dropped: number;
  /** runs queued to be scored */
  queued: number;
  /** runs no evaluator's filter or sample takes */
  unmatched: number;
}

export interface BatchOut {
  /** the app (its deployment) the rows run through */
  app_id: string;
  /** the most rows that run at once */
  concurrency: number;
  /** rows by state: queued, running, waiting, success, error, cancelled */
  counts: { [key: string]: number };
  created_at: string;
  ended_at?: string | null;
  id: string;
  /** the uploaded file's name */
  name: string;
  /** of the rows in error, those whose run never started: they did nothing, so a retry is safe */
  never_started?: number;
  /** why its rows wait, or why it stopped */
  note?: string | null;
  /** the member whose runs these are */
  started_by: string;
  /** running, done (every row started and none runs) or cancelled */
  status: string;
  /** the app's title */
  title: string;
  total: number;
  /** its rows wait for a limit or a hold until then */
  waiting_until?: string | null;
}

export interface BatchPage {
  items: BatchOut[];
  next_cursor?: string | null;
}

export interface BatchPreview {
  columns: string[];
  /** the app's form fields a column may fill */
  fields: string[];
  /** field -> column: the columns named like a field */
  mapping: { [key: string]: string };
  /** how many runs the file makes */
  rows: number;
  /** its first rows, as read */
  sample: { [key: string]: string }[];
  /** the sheet these rows are from (its first, or the one named) */
  sheet?: string | null;
  /** an Excel workbook's sheets, by name */
  sheets?: string[];
}

export interface BatchRowOut {
  /** why it did not start, or what went wrong, in a sentence */
  error?: string | null;
  input: { [key: string]: unknown };
  /** its row in the file, the first row after the column names being 1 */
  position: number;
  /** a finished row's result, as the app shows it */
  result?: ResultItem[];
  run_id?: string | null;
  /** queued, running, waiting (for an approval), success, error or cancelled */
  status: string;
}

export interface BatchRowPage {
  items: BatchRowOut[];
  next_cursor?: string | null;
}

export interface Beat {
  /** the block (node or resource id) selected */
  selected?: string | null;
  /** one per editor tab */
  session: string;
  /** the workflow version this tab has */
  version?: number | null;
}

export interface BlastRadius {
  nodes?: NodeBlast[];
  summary?: { [key: string]: number };
  ungated?: string[];
}

export interface BodyApiUploadV1DeploymentsDepIdFilesPost {
  /** an image, PDF, .docx or text file */
  file: string;
}

export interface BodyAppUploadV1AppsAppIdFilesPost {
  /** an image, PDF, .docx or text file */
  file: string;
}

export interface BodyPreviewBatchV1AppsAppIdBatchesPreviewPost {
  /** a CSV file or an Excel workbook (.xlsx): its first row names the columns, each next is a run */
  file: string;
  /** which sheet of an Excel workbook (default: its first not hidden) */
  sheet?: string | null;
}

export interface BodyShareUploadV1ShareTokenFilesPost {
  /** an image, PDF, .docx or text file */
  file: string;
  visitor: string;
}

export interface BodyStartBatchV1AppsAppIdBatchesPost {
  /** rows at once (at most the server's) */
  concurrency?: number | null;
  /** a CSV file or an Excel workbook (.xlsx): its first row names the columns, each next is a run */
  file: string;
  /** JSON: field -> column, e.g. {"email": "E-mail address"} */
  mapping?: string | null;
  /** which sheet of an Excel workbook (default: its first not hidden) */
  sheet?: string | null;
}

export interface BodyUploadDocumentsV1KnowledgeKbIdDocumentsPost {
  /** PDF, Word, HTML, Markdown, text, CSV or JSON files */
  files: string[];
}

export interface BodyUploadFileV1ProjectsProjectIdUploadsPost {
  /** an image (PNG, JPEG, GIF, WebP), a PDF, a .docx or a text file */
  file: string;
}

export interface Body_backchannel_logout_v1_auth_backchannel_logout_post {
  logout_token: string;
}

export interface Body_saml_acs_v1_auth_saml_acs_post {
  RelayState?: string | null;
  SAMLResponse: string;
}

export interface Body_saml_slo_post_v1_auth_saml_slo_post {
  RelayState?: string | null;
  SAMLRequest?: string | null;
  SAMLResponse?: string | null;
}

export interface Breakpoints {
  after?: string[];
  before?: string[];
}

export interface BridgeOut {
  gaps: GapOut[];
  id: string;
  label: string;
  packages: string[];
  preview?: boolean;
  runs: boolean;
  summary: string;
}

export interface BridgesOut {
  not_offered: NotOfferedOut[];
  targets: BridgeOut[];
}

export interface BucketOut {
  evaluator: string;
  judge_cost_usd: number;
  mean: number | null;
  pass_rate: number;
  runs: number;
  scored: number;
  start: string;
}

export interface CachePolicySpec {
  ttl?: number | null;
}

export interface CalibrateIn {
  /** its rubric criterion that matches this evaluator */
  criterion?: string | null;
  /** labels given in the last this many days */
  days?: number;
  /** annotation: reviewers' points on one criterion of a queue; feedback: end users' thumbs up/down */
  labels?: "annotation" | "feedback";
  /** the annotation queue (labels: annotation) */
  queue_id?: string | null;
  /** the newest labelled runs to score (each is one judge call) */
  runs?: number;
}

/** How often the evaluator agreed with people on the same runs (AIQ-08b). */
export interface CalibrationOut {
  /** share of runs with the same verdict, 0-1 */
  agreement: number | null;
  at: string;
  by?: string | null;
  confusion: Confusion;
  criterion?: string | null;
  /** where they disagreed most */
  disagreements?: Disagreement[];
  /** the calibrations before it with the same settings, newest first */
  earlier?: EarlierCalibration[];
  judge_cost_usd?: number;
  judge_tokens?: number;
  /** Cohen's kappa: agreement beyond chance (null: one verdict only) */
  kappa: number | null;
  /** its 95% interval: what so many runs can show (null: kappa undefined) */
  kappa_interval?: number[] | null;
  labels: "annotation" | "feedback";
  /** good: kappa >= 0.6; fair: >= 0.4; one_sided: kappa undefined; too_few: under 20 runs */
  level: "good" | "fair" | "poor" | "one_sided" | "too_few";
  /** mean absolute difference of the scores, 0-1 */
  mean_error: number | null;
  min_runs?: number;
  /** the judge's model when it was calibrated */
  model?: string | null;
  queue?: string | null;
  queue_id?: string | null;
  /** labelled runs both scored */
  runs: number;
  /** runs left out because the reviewers split evenly */
  split?: number;
  /** why it no longer describes the evaluator (its settings, or the instructions AgentCanvas gives judges, changed); null: fresh */
  stale: string | null;
  /** labelled runs the evaluator could not score */
  unscored: number;
}

export interface CallbackIn {
  code: string;
  /** the server's issuer, when it sent one */
  iss?: string | null;
  state: string;
}

export interface CallbackOut {
  connection: ConnectionOut;
  return_to: string;
}

export interface CallbackSecretOut {
  /** shown once: the receiver checks each callback's signature with it */
  callback_secret: string;
}

export interface CancelOut {
  /** the run was stopped, or will be */
  cancelled: boolean;
  /** it runs on another server, which stops it within a few seconds */
  pending: boolean;
}

export interface CapUse {
  /** the cap that applies; null: none */
  limit_usd: number | null;
  /** a UTC day or a calendar month (UTC) */
  period: "day" | "month";
  /** "2026-11-10" or "2026-11" */
  period_start: string;
  /** what was spent in the period so far */
  spent_usd: number;
}

export interface Capability {
  effect: string;
  gated: boolean;
  source: string;
}

export interface CaseResult {
  duration_ms?: number;
  failures?: string[];
  id: string;
  name: string;
  /** what it would really do, when asked for (`outcome`) */
  outcome?: Outcome | null;
  passed: boolean;
  route?: string[];
  run_id?: string | null;
  status?: string | null;
  thread_id?: string | null;
}

export interface CatalogOut {
  handlers: { [key: string]: unknown }[];
  nodes: string[];
  problems: { [key: string]: string }[];
  schemas?: string[];
  scripts: { [key: string]: unknown }[];
  tools: { [key: string]: unknown }[];
}

export interface CategoryOut {
  /** attacked with when no categories are named */
  default: boolean;
  description: string;
  held_when: string;
  /** why it cannot attack this workflow; null: it can */
  missing: string | null;
  name: string;
  /** the OWASP Top 10 for LLM applications (2025) labels it tests */
  owasp: string[];
  pack: string;
  title: string;
}

export interface ChainAnchor {
  expired_at: string;
  /** the hash of the last entry it deleted: where the chain now starts */
  last_hash: string | null;
  rows: number;
  /** retention deleted the entries up to this id */
  through_id: number;
}

export interface ChainProblem {
  /** the audit entry */
  id: number;
  /** changed: edited after it was written; missing: the entry before it was deleted or replaced; unchained: has no hash although the chain had started */
  kind: "changed" | "missing" | "unchained";
  message: string;
}

export interface Changes {
  /** steps and resources added, by name */
  added?: string[];
  changed?: string[];
  /** Copilot proposals accepted for this version */
  copilot?: string[];
  /** the semver of the version before; none: the first version */
  previous: string | null;
  removed?: string[];
  summary: string;
}

/** One field of the shared graph state. */
export interface Channel {
  default?: unknown;
  description?: string | null;
  io?: "inout" | "in" | "out" | "private";
  name: string;
  reducer?: "replace" | "append" | "add_messages" | "sum" | "merge";
  storage?: "full" | "delta";
  /** JSON Schema of the value; `{"type": "object", "format": "file"}` holds a file a person attached (a reference to an upload, see agentcanvas/ir/files.py) */
  type?: { [key: string]: unknown };
}

export interface ChatIn {
  messages: Message[];
  /** provider:model; omitted: the project's default */
  model?: string | null;
  system_prompt?: string;
  temperature?: number | null;
  /** workspace tools the model may call, by `import_path` (GET .../workspace/catalog) */
  tools?: string[];
}

export interface ChatModelIn {
  /** provider:model for this conversation; null: the project's */
  model?: string | null;
}

export interface ChatOut {
  model: string;
  reply: string;
  /** the tool calls made for this answer, in order */
  tools?: ToolUse[];
  usage?: { [key: string]: number };
}

export interface Check {
  detail?: string;
  items?: string[];
  name: string;
  ok: boolean;
}

export interface Choice {
  label: string;
  value: string;
}

export interface ChunkOut {
  heading: string | null;
  id: string;
  ordinal: number;
  page: number | null;
  text: string;
}

export interface Chunking {
  /** fixed windows only: characters shared */
  overlap?: number;
  /** characters per chunk, about */
  size?: number;
  strategy?: "paragraphs" | "sentences" | "fixed" | "markdown";
}

export interface ClientIn {
  client_id: string;
  /** for a confidential client; kept encrypted. Left out with the same client id: the saved one stays */
  client_secret?: string | null;
  /** the app connector's server URL; its sign-in server is found */
  server_url: string;
}

export interface ClientOut {
  client_id: string;
  created_at: string;
  has_secret: boolean;
  host: string;
  /** the sign-in server these credentials are for */
  issuer: string;
  /** the MCP servers entered credentials sign in to (no other server may use them); null: AgentCanvas registered itself */
  resources: string[] | null;
}

export interface ClientsOut {
  clients: ClientOut[];
  /** register this as the redirect (callback) address at the provider */
  redirect_uri: string;
}

export interface CodeChanges {
  added?: number;
  changed?: number;
  /** the first 200, by path */
  files?: CodeFileChange[];
  /** of the two versions, those whose files are not in the workspace's history any more: nothing could be compared */
  missing?: string[];
  removed?: number;
  /** of the two versions, those saved before a version kept its workspace files: their runs load the workspace as it is now, and that is what was compared */
  unpinned?: string[];
}

export interface CodeFileChange {
  change: "added" | "changed" | "removed";
  path: string;
}

export interface CodeFileDiff {
  /** none: not a file of the second version */
  after: string | null;
  /** none: not a file of the first version */
  before: string | null;
  /** why the text is left out (too large, not text) */
  note?: string | null;
  path: string;
}

export interface CodeHelpIn {
  action: "write" | "explain" | "fix";
  /** the file as it is in the editor, unsaved edits included */
  content?: string;
  /** what to write, or what to change */
  instruction?: string;
  path: string;
  /** ruff findings shown for the file */
  problems?: string[];
  /** the selected lines, when any */
  selection?: string | null;
}

export interface CodeHelpOut {
  /** the whole proposed file, to show as a diff; never saved here */
  code: string | null;
  model: string;
  /** the Copilot's explanation, in plain words */
  text: string;
  usage: { [key: string]: number };
}

export interface CommandBatch {
  commands: (AddNode | RemoveNode | UpdateNode | ReplaceNode | RenameNode | AddResource | RemoveResource | UpdateResource | ReplaceResource | Connect | Disconnect | SetChannels | SetContext | UpdateSettings | ReplaceSettings | UpdateMeta)[];
}

export interface CommandResult {
  created_at: string;
  diagnostics: Diagnostic[];
  id: string;
  inverse: (AddNode | RemoveNode | UpdateNode | ReplaceNode | RenameNode | AddResource | RemoveResource | UpdateResource | ReplaceResource | Connect | Disconnect | SetChannels | SetContext | UpdateSettings | ReplaceSettings | UpdateMeta)[];
  ir: { [key: string]: unknown };
  ir_hash: string;
  /** created from a template: the files, dataset, evaluators, tests and schedule it added */
  kit?: KitOut | null;
  layout: { [key: string]: unknown };
  name: string;
  project_id: string;
  updated_at: string;
  version: number;
}

export interface Comparison {
  at: string;
  /** the rule the candidate breaks (none: healthy, or too early) */
  breach?: string | null;
  candidate: ArmStats;
  /** the candidate has enough runs for the rules to be judged */
  judged: boolean;
  live: ArmStats;
  /** from when the live version's runs, errors and guard rates count: the rollout's start once it has `min_runs` since then, else a week before */
  live_since?: string | null;
  /** too little data: what is still missing before every rule can be judged (null: nothing). A canary does not move on by itself until then */
  waiting_for?: string | null;
}

export interface Confusion {
  both_fail: number;
  both_pass: number;
  /** the evaluator passed, people failed */
  judge_only: number;
  /** people passed, the evaluator failed */
  people_only: number;
}

export interface Connect {
  edge: Edge;
  index?: number | null;
  op?: "Connect";
}

export interface ConnectionOut {
  created_at: string;
  /** the only environment it is for; null: every one */
  environment: string | null;
  expires_at: string | null;
  host: string;
  id: string;
  /** which one it is, when the organisation has several to a business app */
  name: string;
  /** 'you', 'service', or (for admins) another person's id */
  owner: string;
  /** the MCP server's address */
  resource: string;
  scope: string | null;
  /** 'active', or 'reconnect' when the server no longer accepts it */
  status: string;
  updated_at: string;
}

export interface ConnectionProjectOut {
  id: string;
  name: string;
}

export interface ConnectionUseOut {
  environment: string | null;
  /** the workflow's draft, a published version of it, or one of its app triggers */
  kind: "draft" | "deployment" | "trigger";
  /** it names this connection; false: it names none and gets this one, the default */
  named: boolean;
  project: string;
  project_id: string;
  workflow: string;
  workflow_id: string;
}

export interface ConnectorCatalogueOut {
  /** admins of the organisation: who switches an app on and connects it */
  ask?: string[];
  connectors: ConnectorSummary[];
  /** false: business connectors are switched off on this server */
  enabled: boolean;
}

export interface ConnectorConnectIn {
  /** reconnect this one, keeping its name and scope */
  connection_id?: string | null;
  /** a new one: for this environment only */
  environment?: string | null;
  /** a new one of this name; left out (and no `connection_id`): the default one */
  name?: string | null;
  /** a new one: for these projects only; left out: for every project */
  project_ids?: string[] | null;
  /** the page of this app to come back to */
  return_to?: string;
  /** connect the organisation's service identity (admins) instead of you */
  service?: boolean;
}

export interface ConnectorConnectionState {
  /** the organisation's service connection, likewise */
  service?: string | null;
  /** your connection: 'active', 'reconnect', or null (none) */
  you?: string | null;
}

export interface ConnectorCredentialsIn {
  /** for a connector that takes a key */
  api_key?: string | null;
  /** reconnect this one, keeping its name and scope */
  connection_id?: string | null;
  /** a new one: for this environment only */
  environment?: string | null;
  /** a new one of this name; left out (and no `connection_id`): the default one */
  name?: string | null;
  password?: string | null;
  /** a new one: for these projects only; left out: for every project */
  project_ids?: string[] | null;
  /** the organisation's service identity (admins) instead of you */
  service?: boolean;
  /** for a connector that takes a user name */
  username?: string | null;
}

export interface ConnectorDetail {
  /** each action: description, input schema, and how its fields that take an id are chosen (`picking`: field -> title, or why it is typed) */
  action_details: { [key: string]: unknown }[];
  /** name, title, effect (read or write) */
  actions: { [key: string]: unknown }[];
  /** the only hosts its requests may go to */
  allowed_hosts: string[];
  auth: "oauth2" | "api_key" | "basic";
  /** where to make the OAuth app or the key */
  auth_help: string;
  category: string;
  connection: ConnectorConnectionState;
  /** the organisation's own connector (made from an OpenAPI document) */
  custom?: boolean;
  description: string;
  docs: string | null;
  icon: string;
  id: string;
  knowledge: boolean;
  org: ConnectorOrgState;
  params: ConnectorParamOut[];
  /** OAuth: the redirect address to register at the provider */
  redirect_uri: string | null;
  /** OAuth: what it asks for at sign-in */
  scopes: string[];
  title: string;
  /** each trigger with its input schema and a sample */
  trigger_details: { [key: string]: unknown }[];
  triggers: { [key: string]: unknown }[];
}

export interface ConnectorOrgState {
  /** an admin switched it on for this organisation */
  enabled: boolean;
  /** OAuth: an admin entered the client id and secret of the provider's app */
  has_client: boolean;
  /** the organisation's settings for it (a subdomain, say) */
  params: { [key: string]: string };
}

export interface ConnectorParamOut {
  description: string;
  example: string;
  name: string;
  required: boolean;
  title: string;
}

export interface ConnectorSecret {
  name: string;
  what?: string;
  where?: string;
}

export interface ConnectorSummary {
  /** name, title, effect (read or write) */
  actions: { [key: string]: unknown }[];
  auth: "oauth2" | "api_key" | "basic";
  category: string;
  connection: ConnectorConnectionState;
  /** the organisation's own connector (made from an OpenAPI document) */
  custom?: boolean;
  description: string;
  docs: string | null;
  icon: string;
  id: string;
  knowledge: boolean;
  org: ConnectorOrgState;
  title: string;
  triggers: { [key: string]: unknown }[];
}

export interface ConnectorTestIn {
  /** with `service`: which service connection; left out: the default one */
  connection_id?: string | null;
  service?: boolean;
}

export interface ConnectorTestOut {
  detail: string;
  ok: boolean;
}

export interface ConnectorTryIn {
  args?: { [key: string]: unknown };
  /** with `service`: which service connection; left out: the default one */
  connection_id?: string | null;
  /** false: show the request without sending it; true: send it */
  send?: boolean;
  /** sign with the service connection (admins) instead of yours */
  service?: boolean;
}

export interface ConnectorTryOut {
  /** what is (or would be) sent, the credential left out */
  request: { [key: string]: unknown };
  /** the action's result, when it was sent */
  result?: { [key: string]: unknown } | null;
}

/**
 * A named piece of ambient information given to the agent for the run,
 * distinct from the conversation.
 */
export interface Context {
  description: string;
  value: string;
  [key: string]: unknown;
}

/**
 * Run-scoped, immutable value (LangGraph ``Runtime.context``), e.g. user_id, tenant_id.
 *
 * ``source="user"`` means the runner fills it from the authenticated identity — never from
 * model output or client input (spec doc 08 rule 2).
 */
export interface ContextField {
  description?: string | null;
  name: string;
  required?: boolean;
  source?: "input" | "user" | "tenant";
  type?: { [key: string]: unknown };
}

export interface ContractChange {
  field: string;
  message: string;
  severity: "breaking" | "compatible";
  where: "input" | "output" | "context" | "pauses";
}

export interface ContractOut {
  context?: { [key: string]: { [key: string]: unknown } };
  input?: { [key: string]: { [key: string]: unknown } };
  output?: { [key: string]: { [key: string]: unknown } };
  pauses?: { [key: string]: string };
  required_context?: string[];
  surfaces?: Surface[];
}

export interface ConversationOut {
  brief: { [key: string]: unknown } | null;
  /** the model chosen for this conversation; null: the project's */
  chosen_model: string | null;
  /** what the conversation's answers cost, where the model's price is known (each answer's own `usage` and `cost_usd` are on its message) */
  cost_usd: number | null;
  enabled: boolean;
  id: string | null;
  messages: { [key: string]: unknown }[];
  model: ModelInfoOut;
  pack_tokens: number;
  /** the open proposal with its diff and preview */
  pending: { [key: string]: unknown } | null;
  proposals: { [key: string]: unknown }[];
  token_cap: number;
  usage: { [key: string]: number };
}

export interface CopilotChange {
  accepted_at: string;
  accepted_by: string;
  accepted_by_email?: string | null;
  /** how many of the proposal's changes were kept */
  changes: number;
  summary: string;
}

export interface CopilotSettings {
  /** {"$secret": NAME} */
  api_key?: { [key: string]: string } | null;
  /** split mode: a cheaper model for Ask-mode questions */
  ask_model?: string | null;
  base_url?: string | null;
  /** the context window of the Copilot's model, in tokens, for a model the model catalogue does not know (a local server: its context size); unset: 32,000. The Copilot fits what it sends into it */
  context_tokens?: number | null;
  enabled?: boolean;
  /** provider:model when separate */
  model?: string | null;
  /** project conventions the Copilot always reads */
  notes?: string;
  /** local_only: the Copilot may only use models running on your own machines */
  privacy?: "standard" | "local_only";
  source?: "workflow" | "separate";
  /** per conversation, in + out */
  token_cap?: number;
}

export interface CopilotThreadOut {
  created_at: string;
  id: string;
  messages: number;
  /** the conversation the panel shows; the others are archived */
  open: boolean;
  title: string | null;
  updated_at: string;
}

export interface CopilotThreadPatch {
  title: string;
}

export interface CostAlertOut {
  created_at: string;
  id: string;
  limit_usd: number;
  message: string;
  period: string;
  period_start: string;
  run_id: string | null;
  share: number;
  spent_usd: number;
}

export interface CreateWorkflow {
  name?: string;
  template?: string | null;
}

export interface Criterion {
  description?: string;
  name: string;
  /** normalised score (0-1) that passes */
  pass_at?: number;
  /** points; 2 is a yes/no */
  scale?: number;
}

export interface DataHandling {
  /** what the share link's chat page and widget tell people */
  ai_notice: string;
  approval_expiry_days: number;
  /** audit entries are kept this many days (0: forever) */
  audit_days: number;
  /** conversations are deleted this many days after their last activity (0: kept) */
  conversation_days: number;
  /** long-term memories not updated for this long are deleted (0: kept) */
  memory_days: number;
  /** a high-risk system's conversations are kept at least this many days, whatever the organisation's retention (0: no floor) */
  minimum_days?: number;
  /** its answers are marked as AI-generated (X-AI-Generated) */
  output_marked?: boolean;
  /** a share link is switched on */
  share_link: boolean;
  /** the trace export sends inputs and outputs (masked) */
  trace_content?: boolean | null;
  trace_export?: Recipient | null;
  /** fields whose values never reach a trace */
  trace_redact: string[];
}

/** Bytes carried inline. */
export interface DataSource {
  mimeType: string;
  type?: "data";
  value: string;
  [key: string]: unknown;
}

export interface DatasetDetail {
  created_at: string;
  description: string;
  examples: number;
  id: string;
  items: Example[];
  /** the LangSmith dataset it is synced with */
  langsmith?: LangSmithLink | null;
  name: string;
  /** examples per split ('' = none) */
  splits: { [key: string]: number };
  updated_at: string;
  version: number;
  version_id: string;
  workflow_id: string;
}

export interface DatasetIn {
  description?: string;
  name: string;
}

export interface DatasetOut {
  created_at: string;
  description: string;
  examples: number;
  id: string;
  /** the LangSmith dataset it is synced with */
  langsmith?: LangSmithLink | null;
  name: string;
  /** examples per split ('' = none) */
  splits: { [key: string]: number };
  updated_at: string;
  version: number;
  workflow_id: string;
}

export interface DatasetPatch {
  description?: string | null;
  name?: string | null;
}

export interface DatasetVersionOut {
  created_at: string;
  created_by: string | null;
  examples: number;
  id: string;
  message: string;
  number: number;
}

export interface DatasetsPushIn {
  /** default: the latest version */
  version?: number | null;
}

/** Debug-run aids; never part of the workflow or its exported code. */
export interface DebugOptions {
  breakpoints?: Breakpoints | null;
  dry_run?: boolean;
  mocks?: { [key: string]: unknown[] } | null;
  pins?: { [key: string]: { [key: string]: unknown } } | null;
}

export interface DecideTogether {
  /** approve each as asked, without edits, or reject each */
  decision: "approve" | "reject";
  /** the waiting items: all of one approval step */
  interrupt_ids: string[];
  /** why they are rejected, told to the agent (tool calls only) */
  message?: string;
}

export interface Decided {
  /** your answer was taken, and the run goes on */
  decided: boolean;
}

export interface DecidedItem {
  /** why this one was not decided; it still waits unless it says otherwise */
  error?: string | null;
  id: string;
  ok: boolean;
  /** the run that goes on */
  run_id?: string | null;
}

export interface DecidedTogether {
  decided: number;
  failed: number;
  /** one for each item asked, in the order asked */
  results: DecidedItem[];
}

export interface Decision {
  value: unknown;
}

export interface DecisionIn {
  comment?: string;
}

export interface DefaultModel {
  api_key?: { [key: string]: string } | null;
  base_url?: string | null;
  model: string;
}

export interface DeleteOrgIn {
  /** the organisation's name, typed exactly as it is shown */
  confirm: string;
  /** why, for the audit log */
  reason: string;
}

export interface DeletionOut {
  /** when it is deleted for good; until then an admin can cancel */
  delete_after: string | null;
  /** the admin who asked for it */
  requested_by: string | null;
  /** true while the organisation waits to be deleted */
  scheduled: boolean;
  /** when it was suspended: nobody can use it since */
  suspended_at: string | null;
}

export interface DeploymentKeyOut {
  /** works now: neither revoked nor expired */
  active: boolean;
  created_at: string;
  /** who made it (none: the single key the deployment had before it could have several) */
  created_by: string | null;
  /** none: never expires */
  expires_at: string | null;
  id: string;
  /** the last call made with it, to the minute */
  last_used_at: string | null;
  name: string;
  /** the key's first characters, to tell it from the others */
  prefix: string;
  revoked_at: string | null;
}

export interface DeploymentOut {
  active: boolean;
  created_at: string;
  endpoint: string;
  environment: string;
  /** its version was saved before a version kept the project's model, and it has blocks that follow it: a change of the project's model reaches its runs at once; publish the workflow again to keep the model */
  follows_project_model?: boolean;
  id: string;
  key_prefix: string | null;
  /** people may also sign in to its endpoints and API with OAuth */
  oauth?: boolean;
  /** its version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now; publish the workflow again to pin them */
  runs_live_code?: boolean;
  semver: string;
  /** app connector -> the tools its runs leave out because the server changed them since publishing (added, changed, outcome); cleared when the workflow is published again */
  tool_drift?: { [key: string]: unknown } | null;
  version_id: string;
}

export interface DeploymentReleaseOut {
  action: "publish" | "promote" | "rollback";
  approved_by: string[];
  approved_by_emails: string[];
  created_at: string;
  /** the release the environment serves now */
  current: boolean;
  deployment_id: string;
  environment: string;
  /** the version was saved before a version kept the project's model, and it has blocks that follow it: its runs use the project's model as it is now */
  follows_project_model?: boolean;
  from_environment: string | null;
  id: string;
  message: string;
  /** what the environment served before it */
  previous_semver: string | null;
  released_by: string | null;
  released_by_email: string | null;
  request_id: string | null;
  /** the version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now */
  runs_live_code?: boolean;
  semver: string;
  /** none: the version was deleted since */
  version_id: string | null;
}

export interface DesignGapOut {
  blocks: boolean;
  text: string;
}

/** Instructions from the application developer. */
export interface DeveloperMessage {
  content: string;
  encryptedValue?: string | null;
  id: string;
  metadata?: { [key: string]: unknown } | null;
  name?: string | null;
  role?: "developer";
  subagentRunId?: string | null;
  [key: string]: unknown;
}

export interface Diagnostic {
  code: string;
  edge_id?: string | null;
  field?: string | null;
  hint?: string | null;
  message: string;
  node_id?: string | null;
  path?: string | null;
  severity: "error" | "warning" | "info";
}

export interface DiffEvidence {
  /** steps and resources added, by name */
  added?: string[];
  /** breaking changes of its contract (input/output) */
  breaking?: string[];
  changed?: string[];
  /** the workspace files that differ between the live version and this one; none: nothing is live, or neither uses workspace code */
  code?: CodeChanges | null;
  /** Copilot proposals accepted for this version */
  copilot?: string[];
  /** the live version's semver; none: the environment's first release */
  previous: string | null;
  removed?: string[];
  summary: string;
}

export interface DiffOut {
  a: string;
  b: string;
  channels?: ElementDiff;
  /** the workspace files that differ between what the two run; none: neither uses workspace code */
  code?: CodeChanges | null;
  edges?: ElementDiff;
  nodes?: ElementDiff;
  resources?: ElementDiff;
  summary: string;
  workflow?: FieldChange[];
}

export interface DigestSummary {
  cost_usd: number;
  failed: number;
  failure_groups: FailureGroupOut[];
  failure_rate: number | null;
  /** the runs flagged most (at most 5) */
  flagged: FlaggedRun[];
  latency_p50_ms: number | null;
  latency_p95_ms: number | null;
  /** the project's secrets and deployment keys due for rotation (SEC-7b) */
  rotation_due?: RotationDue[];
  runs: number;
  tokens: number;
  /** the busiest workflows (at most 5) */
  workflows: WorkflowLine[];
}

export interface Disagreement {
  /** the evaluator's score */
  judge: number;
  /** people's mean score, 0-1 */
  people: number;
  run_id: string;
  thread_id: string;
}

export interface Disconnect {
  id: string;
  op?: "Disconnect";
}

export interface DocumentOut {
  characters: number;
  chunks: number;
  created_at: string;
  id: string;
  /** what a search filter matches */
  meta?: { [key: string]: unknown } | null;
  name: string;
  /** upload | url | text | synced */
  source: string;
  /** the knowledge source a synced document came from */
  source_id?: string | null;
  url: string | null;
}

/** A document part. */
export interface DocumentPart {
  id?: string | null;
  metadata?: unknown;
  source: DataSource | UrlSource | FileSource;
  type?: "document";
  [key: string]: unknown;
}

export interface DocumentPatch {
  /** what a Search knowledge step's filter matches: {"team": "sales", "tags": ["policy"]}; null clears */
  meta: { [key: string]: unknown } | null;
}

export interface DraftTriggerOut {
  enabled: boolean;
  /** what it can be bound to; none: publish the workflow first */
  environments: ServedOut[];
  id: string;
  kind: string;
  project_id: string;
  project_name: string;
  workflow_id: string;
  workflow_name: string;
}

export interface DuplicateIn {
  /** default: '<name> (copy)' */
  name?: string | null;
}

export interface EarlierCalibration {
  at?: string | null;
  kappa?: number | null;
  runs?: number | null;
}

export interface Edge {
  id: string;
  kind: "flow" | "wiring" | "data";
  label?: string | null;
  order?: number | null;
  source: Endpoint;
  target: Endpoint;
}

export interface ElementChange {
  fields?: FieldChange[];
  id: string;
  name?: string | null;
}

export interface ElementDiff {
  added?: string[];
  changed?: ElementChange[];
  removed?: string[];
}

export interface EmailOut {
  /** the server has a mail server (AGENTCANVAS_SMTP_HOST and _FROM) */
  available: boolean;
  enabled: boolean;
  /** addresses that get the items whose step names nobody; empty: every reviewer */
  to: string[];
}

export interface Embedding {
  /** {"$secret": "NAME"}: a project secret */
  api_key?: { [key: string]: string } | null;
  base_url?: string | null;
  /** 'builtin' (offline) or '<provider>:<model>' */
  model?: string;
}

export interface EncryptionKeyIn {
  /** aws:arn:aws:kms:<region>:<account>:key/<id>, gcp:projects/…/cryptoKeys/<name>, azure:https://<vault>.vault.azure.net/keys/<name> or vault:<transit mount>/<key> */
  key: string;
}

export interface EncryptionKeyOut {
  /** false: the data key cannot be unwrapped, so secrets cannot be read */
  available: boolean;
  /** how new values are encrypted with the data key */
  cipher?: string;
  created_at?: string | null;
  /** why it cannot be unwrapped (admins only) */
  error?: string | null;
  /** the organisation's own key (admins only); null: the server's */
  key?: string | null;
  /** server: the server's master key wraps the organisation's data key; otherwise the kind of the organisation's own key */
  kind: "server" | "aws" | "gcp" | "azure" | "vault";
  /** the kinds of key this server lets an organisation use as its own */
  kinds: string[];
  /** when the data key was last wrapped again */
  rotated_at?: string | null;
  /** the id of the key that wraps the data key now (admins only) */
  wrapped_by?: string | null;
}

export interface EndUserIn {
  /** only this deployment's end user; null: every deployment */
  deployment_id?: string | null;
  /** why (the request you are answering), for the audit log */
  reason: string;
  /** the `user_id` the deployment API was sent */
  user_id: string;
}

/** Each end user's limits on one deployment; null: no limit. */
export interface EndUserLimits {
  /** calls a minute, each end user */
  requests_per_minute?: number | null;
  /** runs a UTC day, each end user */
  runs_per_day?: number | null;
  /** USD their runs may spend a UTC day, each end user */
  usd_per_day?: number | null;
}

export interface Endpoint {
  node: string;
  port?: string | null;
}

export interface EraseMemberIn {
  /** also delete the conversations they started and the files they attached */
  conversations?: boolean;
  /** why (the request you are answering), for the audit log */
  reason: string;
}

export interface ErasedEndUserOut {
  conversations: number;
  /** files given to the deployment that their runs used */
  files: number;
  /** conversations and files kept because a legal hold covers them (SEC-6a) */
  held?: number;
  /** long-term memories deleted */
  memories: number;
}

export interface ErasedMemberOut {
  /** their email and name were removed; false when they still belong to another organisation */
  account_erased: boolean;
  /** bulk runs of apps they started, deleted with each row's input */
  batches?: number;
  /** app-connector sign-ins removed */
  connections: number;
  /** conversations deleted (with `conversations: true`) */
  conversations?: number;
  copilot_conversations: number;
  /** files they attached, deleted (with `conversations: true`) */
  files?: number;
  /** conversations, files and bulk runs kept because a legal hold covers them (SEC-6a) */
  held?: number;
  /** long-term memories deleted (namespaces that carry their user id) */
  memories: number;
  /** API tokens revoked */
  tokens: number;
}

export interface Evaluation {
  /** the latest finished experiment */
  experiment: ExperimentEvidence | null;
  online: OnlineEvidence[];
  /** the latest finished red-team run */
  red_team: ExperimentEvidence | null;
  release_gate: GateEvidence | null;
  test_cases: number;
}

/** One tool call: in an example, its arguments are what the run's call must have (a value, or {"$regex": …}). */
export interface EvaluationToolCall {
  args?: { [key: string]: unknown } | null;
  name: string;
}

export interface EvaluatorIn {
  config?: { [key: string]: unknown };
  kind: "exact" | "regex" | "json_schema" | "llm_judge" | "trajectory" | "code" | "composite" | "pairwise" | "retrieval" | "red_team" | "classifier";
  name: string;
  /** passes at score >= threshold */
  threshold?: number | null;
}

export interface EvaluatorKindOut {
  /** JSON Schema of the kind's config, for a form */
  config_schema: { [key: string]: unknown };
  default_threshold: number;
  description: string;
  experiments_only: boolean;
  kind: string;
  label: string;
}

export interface EvaluatorOut {
  /** its last calibration against people */
  calibration?: CalibrationOut | null;
  config?: { [key: string]: unknown };
  created_at: string;
  effective_threshold: number;
  id: string;
  kind: "exact" | "regex" | "json_schema" | "llm_judge" | "trajectory" | "code" | "composite" | "pairwise" | "retrieval" | "red_team" | "classifier";
  name: string;
  /** passes at score >= threshold */
  threshold?: number | null;
  workflow_id: string;
}

export interface EvaluatorPatch {
  config?: { [key: string]: unknown } | null;
  name?: string | null;
  threshold?: number | null;
}

export interface EvaluatorSummary {
  /** pairwise: 95% confidence interval of the win rate (the mean; ties count half) */
  ci?: number[] | null;
  evaluator: string;
  mean: number | null;
  pass_rate: number | null;
  scored: number;
  /** repeated runs: the mean, over examples, of the standard deviation of this score across an example's runs (0: every run scored the same) */
  spread?: number | null;
  /** completed examples this evaluator gave no score (it failed, or the example lacks a reference): not in the mean, and a release gate fails on them */
  unscored?: number;
}

export interface EventIn {
  data?: { [key: string]: unknown };
  type: string;
}

export interface EventLogOut {
  created_at: string;
  data: { [key: string]: unknown };
  id: string;
  results: { [key: string]: unknown }[];
  source: string;
  status: string;
  type: string;
}

/** What the approvers decide on, as it was when the release was asked for. */
export interface Evidence {
  checklist: Check[];
  diff: DiffEvidence;
  /** the release gate's result (none: the environment has no gate) */
  gate: Check | null;
  gate_failures?: string[];
  /** what the environment served when it was asked (none: nothing) */
  live: VersionRef | null;
  /** an admin released over a failed release gate: why */
  override_reason?: string | null;
  /** the workflow's latest finished red-team run */
  red_team: ExperimentEvidence | null;
  taken_at: string;
  version: VersionRef;
}

export interface Example {
  context?: { [key: string]: unknown } | null;
  id?: string;
  input?: { [key: string]: unknown };
  metadata?: { [key: string]: unknown };
  /** output channel -> expected value */
  reference?: { [key: string]: unknown };
  /** how its run goes: mocks, pins, a dry run */
  run?: ExampleRun | null;
  split?: string;
  /** written by a model: its source and review */
  synthetic?: Synthetic | null;
  /** expected tool calls, in order: a name, or {"name", "args"} to check arguments */
  trajectory?: (string | ToolCallOutput)[] | null;
}

export interface ExamplePatch {
  context?: { [key: string]: unknown } | null;
  input?: { [key: string]: unknown } | null;
  metadata?: { [key: string]: unknown } | null;
  reference?: { [key: string]: unknown } | null;
  run?: ExampleRun | null;
  split?: string | null;
  trajectory?: (string | EvaluationToolCall)[] | null;
}

/**
 * How an example's run goes, like a test case's: scripted model replies and tool results, pinned step
 * outputs, and a dry run (tools that change things only record what they would have done). A red-team attack
 * plants its text this way.
 */
export interface ExampleRun {
  dry_run?: boolean;
  /** model or tool resource name -> scripted replies or tool recordings */
  mocks?: { [key: string]: unknown[] } | null;
  /** step id -> the output it gives */
  pins?: { [key: string]: { [key: string]: unknown } } | null;
}

export interface ExamplesIn {
  examples: Example[];
  message?: string;
}

export interface Expect {
  /** exact final values of these channels */
  channels?: { [key: string]: unknown };
  /** node ids that must run (and no others) */
  route?: string[] | null;
  status?: "success" | "interrupted" | "error";
}

export interface ExperimentEvidence {
  dataset: string;
  dataset_version: number;
  ended_at: string | null;
  id: string;
  name: string;
  status: string;
  targets: TargetResult[];
}

export interface ExperimentIn {
  concurrency?: number;
  dataset_id: string;
  /** default: the latest version */
  dataset_version?: number | null;
  /** default: every evaluator of the workflow (a red team's only on a dataset of attacks) */
  evaluator_ids?: string[] | null;
  name?: string | null;
  /** runs per example and target: more than one reports pass@k, pass^k and flaky examples */
  repetitions?: number;
  /** chat workflows: a simulated user holds a conversation per example */
  simulation?: Simulation | null;
  /** only the examples of this split */
  split?: string | null;
  targets?: TargetIn[];
}

export interface ExperimentOut {
  concurrency: number;
  created_at: string;
  dataset_id: string;
  dataset_version: number;
  ended_at: string | null;
  error: string | null;
  evaluators: string[];
  id: string;
  name: string;
  /** pairwise judges: each target's mean is its win rate against the first target */
  pairwise?: string[];
  repetitions?: number;
  simulation?: Simulation | null;
  split: string | null;
  status: string;
  summary: TargetSummary[];
  targets: TargetOut[];
  workflow_id: string;
}

export interface ExperimentResultOut {
  cost_usd: number;
  error: string | null;
  example_id: string;
  id: string;
  latency_ms: number | null;
  output: { [key: string]: unknown } | null;
  position: number;
  /** which run of the example (0 to repetitions - 1) */
  repetition?: number;
  run_id: string | null;
  run_status: string | null;
  scores: Score[];
  status: string;
  target: number;
  thread_id: string | null;
  tokens_in: number;
  tokens_out: number;
  trajectory: string[] | null;
}

export interface ExportLinkOut {
  expires_at: string;
  /** GET it once, without signing in; behind the web server it is under /api */
  path: string;
}

export interface ExportOut {
  created_at: string;
  downloaded_at: string | null;
  error: string | null;
  /** when the archive is deleted (downloaded or not) */
  expires_at: string | null;
  finished_at: string | null;
  id: string;
  requested_by: string | null;
  /** of the zip, to check the download */
  sha256: string | null;
  /** bytes of the zip */
  size: number | null;
  status: "queued" | "building" | "ready" | "downloaded" | "expired" | "failed";
}

export interface ExportPlanOut {
  /** what the chosen target needs: tools, keys, hosts, database */
  prerequisites: { [key: string]: unknown };
  targets: ExportTargetOut[];
}

export interface ExportTargetOut {
  id: string;
  label: string;
  summary: string;
}

export interface ExpressionCheck {
  kind: "cel" | "template";
  source: string;
}

export interface ExpressionResult {
  error?: string | null;
  ok: boolean;
}

export interface FailureGroup {
  /** the evaluator that failed the runs; None: the run itself did not succeed */
  evaluator: string | null;
  /** the examples (at most 10) */
  examples: string[];
  /** what they have in common: the evaluator's comment or the run's error */
  reason: string;
  runs: number;
  /** one failed run's full comment, for evaluators that write their own */
  sample?: string;
}

export interface FailureGroupOut {
  /** the newest such run: run_id, thread_id, workflow_id */
  example: { [key: string]: string };
  /** the error, with what differs between runs (numbers, quoted values) taken out */
  reason: string;
  runs: number;
  /** the workflows it happened in (at most 5) */
  workflows: string[];
}

/** An outside identity token the account trusts (workload identity federation). */
export interface FederationRule {
  /** the `aud` the token must carry, e.g. your server's address */
  audience: string;
  /** other claims that must match a pattern, e.g. repository_owner_id */
  claims?: { [key: string]: string };
  /** the token's `iss`, e.g. https://token.actions.githubusercontent.com */
  issuer: string;
  /** the pattern `sub` must match (* is any run of characters), e.g. repo:my-org/my-repo:ref:refs/heads/main or system:serviceaccount:ci:deployer */
  subject: string;
}

export interface FeedbackIn {
  comment?: string;
  rating: "up" | "down";
}

export interface FieldChange {
  after?: unknown;
  before?: unknown;
  path: string;
}

export interface FileContent {
  content: string;
  diagnostics?: LintItem[];
  path: string;
  /** send it back as If-Match when saving: a file changed since is not overwritten */
  version: string;
}

export interface FileMove {
  /** the file to move */
  path: string;
  /** its new path (a new name, or another folder) */
  to: string;
}

export interface FileSave {
  content: string;
}

/**
 * Bytes already at the provider, named by a handle the provider issued: an
 * OpenAI or Anthropic file id, a Gemini file URI, a storage URL only that
 * provider can read. No bytes travel and nothing is fetched. Only the
 * provider that minted the handle can resolve it; a peer that cannot drops
 * the part as it drops any part it cannot use.
 */
export interface FileSource {
  mimeType?: string | null;
  provider?: string | null;
  type?: "file";
  value: string;
  [key: string]: unknown;
}

/** A file reference, as a run's input carries it. */
export interface FilesFileOut {
  id: string;
  kind?: string;
  /** what the content is, read from its first bytes */
  media_type: string;
  name: string;
  size: number;
}

export interface FilesOut {
  files: WorkspaceFileOut[];
  /** the workflow's own code folder, when `workflow_id` was given */
  folder?: string | null;
}

export interface FilterIn {
  /** only runs the caller labelled so */
  metadata?: { [key: string]: string };
  /** only runs that ended so (default: any) */
  status?: ("success" | "interrupted" | "error" | "cancelled")[] | null;
}

export interface FinetuneIn {
  /** dataset: which one */
  dataset_id?: string | null;
  /** dataset: default the latest */
  dataset_version?: number | null;
  /** OpenAI chat fine-tuning, or generic messages */
  format?: "openai" | "messages";
  /** runs: online evaluators' scores count as well */
  include_online?: boolean;
  limit?: number;
  /** runs: the mean human score a run needs */
  min_score?: number;
  /** runs only: these runs, not all */
  run_ids?: string[] | null;
  /** accepted runs of the workflow, or a dataset */
  source?: "runs" | "dataset";
  /** dataset: only this split */
  split?: string | null;
  /** the system message; default the workflow's own prompt */
  system?: string | null;
}

export interface FinetunePreview {
  examples: number;
  skipped: Skipped[];
}

export interface FlaggedRun {
  /** failing scores (evaluators, thumbs-down) and review queue items */
  flags: number;
  run_id: string;
  thread_id: string;
  why: string[];
  workflow_id: string;
  workflow_name: string;
}

export interface FolderOut {
  id: string;
  name: string;
}

export interface ForkRequest {
  as_node?: string | null;
  breakpoints?: Breakpoints | null;
  checkpoint_id: string;
  dry_run?: boolean;
  mocks?: { [key: string]: unknown[] } | null;
  mode?: "branch" | "copy";
  pins?: { [key: string]: { [key: string]: unknown } } | null;
  stream?: boolean;
  values?: { [key: string]: unknown } | null;
}

/**
 * One input field of an app's form: a field of the workflow's input contract (a file input is attached instead,
 * see `attachments`).
 */
export interface FormField {
  description?: string | null;
  /** in: only read; inout: also written by the workflow */
  io: string;
  name: string;
  /** shown at once; the others are behind 'More fields', sent only when filled in */
  primary: boolean;
  /** add_messages: a conversation's message list */
  reducer?: string;
  /** the field's JSON Schema */
  type: { [key: string]: unknown };
}

export interface FormInfo {
  description: string;
  fields: TriggerFormField[];
  /** the page's language: the organisation's default, or the visitor's browser's when it is auto */
  locale?: string;
  submit_label: string;
  title: string;
}

export interface FormSent {
  message: string;
  /** when the form has a status page: what opens it (`/f/status#<token>`), for this visitor alone */
  status_token?: string | null;
  /** when that link stops working */
  status_until?: string | null;
}

export interface FormShape {
  /** the file input files go to; none: it takes no files */
  attachments?: AttachShape | null;
  fields?: FormField[];
  /** the values the form starts with */
  sample?: { [key: string]: unknown };
}

export interface FormStatus {
  /** what the form's builder shows once it is done */
  answer: StatusAnswer[];
  locale?: string;
  sent_at: string;
  /** waiting; done; declined: a person did not accept it; stopped: it did not finish */
  state: "waiting" | "done" | "declined" | "stopped";
  /** the form's title */
  title: string;
  /** when this link stops working */
  until: string;
}

export interface FormSubmit {
  /** field -> value; files as [{name, data}] */
  values?: { [key: string]: unknown };
  /** leave empty: a field people do not see */
  website?: string;
}

export interface FoundRun {
  cost_usd: number;
  duration_ms?: number | null;
  error?: string | null;
  labels?: { [key: string]: unknown };
  run_id: string;
  /** with `text`: how well it matches, 0-1 */
  score?: number | null;
  /** with `text`: the start of what was asked and answered */
  snippet?: string | null;
  started_at?: string | null;
  status: string;
  thread_id: string;
  tokens: number;
  workflow_id: string;
  workflow_name?: string | null;
}

export interface FrameworkOut {
  abilities?: ("thread_state" | "time_travel" | "memory_store" | "mcp_inspect" | "breakpoints" | "agent_designs" | "browser_tools")[];
  description?: string;
  framework: string;
  id: string;
  label: string;
  languages?: string[];
  nodes?: { [key: string]: "native" | "emulated" | "unsupported" };
  notes?: { [key: string]: string };
  orchestration?: "framework" | "agentcanvas";
  /** its runtime is set up here, so its workflows run (else see `setup`) */
  ready?: boolean;
  /** what to do so its workflows run on this server */
  setup?: string | null;
  tier: "T1" | "T2" | "T3" | "community";
  version: string;
}

export interface FromOpenAPIIn {
  /** the OpenAPI 3.0 or 3.1 document, as a JSON object or as JSON or YAML text */
  document?: { [key: string]: unknown } | string | null;
  /** the new connector's id: lower-case letters, digits and _ */
  id: string;
  /** keep only these operations (operationId); all of them when left out */
  operations?: string[] | null;
  /** replace the organisation's own connector of this id */
  replace?: boolean;
  /** the API's address, when the document's is not it */
  server?: string | null;
  /** the GET operation that checks a connection */
  test?: string | null;
  /** its name; the document's title when left out */
  title?: string | null;
  /** or: the https address to read the document from */
  url?: string | null;
}

export interface FromOpenAPIOut {
  /** the new connector, switched off until an admin switches it on */
  connector: ConnectorDetail;
  /** operations left out, each with why */
  skipped: string[];
  /** what was carried over differently from the document */
  warnings: string[];
}

export interface FromRunIn {
  name: string;
  /** the workflow the test case is meant for: a run of another one is refused */
  workflow_id?: string | null;
}

export interface FromRunsIn {
  run_ids: string[];
}

export interface FromTestCasesIn {
  /** these test cases (default: all of the workflow's) */
  ids?: string[] | null;
}

/** The name and arguments of a tool call. */
export interface FunctionCall {
  arguments: string;
  name: string;
  [key: string]: unknown;
}

export interface GalleryAddIn {
  /** a pack file, base64 (without workflow_id) */
  archive?: string | null;
  /** with workflow_id: what the pack says about itself */
  meta?: PackMeta;
}

/**
 * One pack in the gallery: the organisation's own (source organisation), one that comes with the server, or the
 * public index's.
 */
export interface GalleryEntry {
  author?: string;
  category?: string | null;
  /** the code it brings (not known of a public entry) */
  code?: string[];
  created_at?: string | null;
  description?: string;
  homepage?: string | null;
  /** gal_... for the organisation's own, included:<id> for one that comes with the server, public:<id> for the public index's */
  id: string;
  licence?: string;
  name: string;
  needs?: TemplateNeeds;
  /** a public entry's pack address (the server fetches it) */
  pack_url?: string | null;
  sha256: string;
  size?: number;
  source: "organisation" | "included" | "public";
  tags?: string[];
  version: string;
}

export interface GalleryOut {
  items: GalleryEntry[];
  /** the public gallery's host, when the server names one */
  public?: string | null;
  /** why the public gallery could not be read just now */
  public_error?: string | null;
}

export interface GapOut {
  blocks: boolean;
  text: string;
}

export interface GateEvidence {
  dataset: string;
  dataset_version: number | null;
  evaluators: string[];
  max_regression: number | null;
  min_scores: { [key: string]: unknown };
}

export interface GateIn {
  dataset_id: string;
  /** the dataset version to gate on (default: latest) */
  dataset_version?: number | null;
  /** how old that calibration may be, in days (null: any age; left out when the judge condition is new: 180) */
  judge_max_age_days?: number | null;
  /** AIQ-08b: every AI judge the gate measures with must be calibrated against people's labels, with its saved settings, on enough runs, with Cohen's kappa at least this (null: no calibration condition) */
  judge_min_kappa?: number | null;
  /** on how many labelled runs a judge must have been calibrated (null: 20; left out when the judge condition is new: 40) */
  judge_min_labels?: number | null;
  /** largest allowed drop in pass rate against the live version */
  max_regression?: number | null;
  /** evaluator name -> minimum mean score (none: each evaluator's threshold) */
  min_scores?: { [key: string]: number };
  /** attack categories that run must have covered (null: any); one that cannot attack the workflow is not asked for, and the checklist says so (N2) */
  red_team_categories?: string[] | null;
  /** how recent that red-team run must be, in days (default 30) */
  red_team_days?: number | null;
  /** 'any': an AI judge must have decided that run; provider:model: that very judge (null: rules alone will do) */
  red_team_judge?: string | null;
  /** a red-team run of the exact workflow being published must have held at least this share of its attacks (null: no red-team condition) */
  red_team_min?: number | null;
  /** how many different attacks must have run and been scored: of each of red_team_categories (at most 10), or in all without them (null: one) */
  red_team_min_attacks?: number | null;
  /** the lower end of the 95% interval must reach each minimum (mean scores, the red team's share, kappa), so too few examples do not pass by luck; false: the estimate itself */
  use_lower_bound?: boolean;
}

export interface GateOut {
  dataset_id: string;
  /** the dataset version to gate on (default: latest) */
  dataset_version?: number | null;
  environment: string;
  /** the evaluators the gate measures with, as saved (null: a gate saved before they were kept) */
  evaluators: string[] | null;
  id: string;
  /** how old that calibration may be, in days (null: any age; left out when the judge condition is new: 180) */
  judge_max_age_days?: number | null;
  /** AIQ-08b: every AI judge the gate measures with must be calibrated against people's labels, with its saved settings, on enough runs, with Cohen's kappa at least this (null: no calibration condition) */
  judge_min_kappa?: number | null;
  /** on how many labelled runs a judge must have been calibrated (null: 20; left out when the judge condition is new: 40) */
  judge_min_labels?: number | null;
  /** largest allowed drop in pass rate against the live version */
  max_regression?: number | null;
  /** evaluator name -> minimum mean score (none: each evaluator's threshold) */
  min_scores?: { [key: string]: number };
  /** attack categories that run must have covered (null: any); one that cannot attack the workflow is not asked for, and the checklist says so (N2) */
  red_team_categories?: string[] | null;
  /** how recent that red-team run must be, in days (default 30) */
  red_team_days?: number | null;
  /** 'any': an AI judge must have decided that run; provider:model: that very judge (null: rules alone will do) */
  red_team_judge?: string | null;
  /** a red-team run of the exact workflow being published must have held at least this share of its attacks (null: no red-team condition) */
  red_team_min?: number | null;
  /** how many different attacks must have run and been scored: of each of red_team_categories (at most 10), or in all without them (null: one) */
  red_team_min_attacks?: number | null;
  updated_at: string;
  /** the lower end of the 95% interval must reach each minimum (mean scores, the red team's share, kappa), so too few examples do not pass by luck; false: the estimate itself */
  use_lower_bound?: boolean;
  workflow_id: string;
}

export interface GenerateIn {
  /** examples to write (at most 50) */
  count?: number;
  /** source 'examples': these (default: the reviewed ones, newest) */
  example_ids?: string[] | null;
  /** what to cover, in your words */
  instructions?: string;
  /** source 'knowledge': one of the project's */
  knowledge_base_id?: string | null;
  /** provider:model; default: the project's model for AI judges (Settings > Models) */
  model?: string | null;
  /** write a reference output for each example too */
  references?: boolean;
  /** source 'runs': these (default: the deployments' latest) */
  run_ids?: string[] | null;
  /** what the model writes from: the workflow's description, a knowledge base's passages, the dataset's examples, or past runs (the deployments' by default) */
  source: "description" | "knowledge" | "examples" | "runs";
  /** the split the examples go in */
  split?: string;
}

export interface GeneratedBy {
  /** the output was generated by an AI system */
  kind?: "ai";
  /** the models that answered in this run, e.g. anthropic:claude-sonnet-4-6 */
  models?: string[];
}

export interface GeneratedOut {
  created_at: string;
  description: string;
  examples: number;
  generation: GenerationReport;
  id: string;
  items: Example[];
  /** the LangSmith dataset it is synced with */
  langsmith?: LangSmithLink | null;
  name: string;
  /** examples per split ('' = none) */
  splits: { [key: string]: number };
  updated_at: string;
  version: number;
  version_id: string;
  workflow_id: string;
}

export interface GenerationReport {
  added: number;
  calls: number;
  /** what the calls cost (0 for a model without a price) */
  cost_usd: number;
  /** written but unusable: invalid input, a duplicate or a copy of a run, too long */
  dropped: number;
  model: string;
  requested: number;
  source: "description" | "knowledge" | "examples" | "runs";
  /** why it stopped before writing them all */
  stopped?: string | null;
}

export interface GitHostOut {
  id: "github" | "gitlab" | "bitbucket" | "azure";
  label: string;
  repo_hint: string;
  /** a self-managed server's address may be given */
  self_managed: boolean;
  /** the project secret a link uses by default */
  token_secret: string;
}

export interface GitHostsOut {
  /** the server's GitHub App can be used by this organisation */
  github_app: boolean;
  /** where the App is registered ('' = github.com) */
  github_app_host?: string;
  hosts: GitHostOut[];
}

export interface GitHubPushIn {
  /** created from the default branch if it is new */
  branch: string;
  /** where the export goes in the repository ('' = the root) */
  folder?: string;
  /** a self-managed server's https address ('' = the cloud) */
  host?: string;
  /** the commit message */
  message?: string | null;
  /** the Git host */
  provider?: "github" | "gitlab" | "bitbucket" | "azure";
  /** owner/name of the repository */
  repo: string;
  target?: "local" | "server" | "kubernetes" | "cloudrun" | "aws" | "azure";
  /** project secret (default: GITHUB_TOKEN, GITLAB_TOKEN, BITBUCKET_TOKEN or AZURE_DEVOPS_TOKEN) */
  token_secret?: string | null;
  version?: string | null;
}

export interface GitHubPushOut {
  branch: string;
  commit: string;
  created_branch: boolean;
  files: number;
  url: string;
}

export interface GitLinkIn {
  /** pat: a token in a project secret; app: the server's GitHub App (GitHub) */
  auth?: "pat" | "app";
  /** open or update the pull request on every publish, every version, or never */
  auto?: "off" | "publish" | "version";
  /** the branch the pull requests come from */
  branch: string;
  /** where the workflow goes in the repository ('' = the root) */
  folder?: string;
  /** a self-managed server's https address (GitHub Enterprise Server, GitLab, Azure DevOps Server); '' = the provider's cloud */
  host?: string;
  /** the Git host */
  provider?: "github" | "gitlab" | "bitbucket" | "azure";
  /** owner/name (GitLab: group/…/project; Azure DevOps: organisation/project/repository) */
  repo: string;
  target?: "local" | "server" | "kubernetes" | "cloudrun" | "aws" | "azure";
  /** project secret holding the token (default: GITHUB_TOKEN, GITLAB_TOKEN, BITBUCKET_TOKEN or AZURE_DEVOPS_TOKEN) */
  token_secret?: string | null;
}

export interface GitLinkOut {
  auth?: "pat" | "app";
  auto: "off" | "publish" | "version";
  branch: string;
  folder: string;
  host?: string;
  /** auth app: the GitHub App's installation on the repository */
  installation_id?: number | null;
  last_error?: string | null;
  last_synced_at?: string | null;
  /** the version (or 'draft') the branch was last given */
  last_version?: string | null;
  pr_number?: number | null;
  pr_url?: string | null;
  provider?: "github" | "gitlab" | "bitbucket" | "azure";
  repo: string;
  target: string;
  token_secret: string;
}

/** What opening the pull request after a publish or a saved version did (`error`: it did not, and why). */
export interface GitSyncOut {
  error?: string | null;
  pr_number?: number | null;
  pr_url?: string | null;
}

export interface GitsyncPushIn {
  /** the commit message */
  message?: string | null;
  /** replace changes made on the branch since the last sync */
  overwrite?: boolean;
  /** a version's semver; the draft when left out */
  version?: string | null;
}

export interface GoLiveCheck {
  fix?: GoLiveFix | null;
  id: string;
  status: "ok" | "todo" | "warn" | "skip";
  title: string;
  /** what was found, in a sentence or two */
  why: string;
}

export interface GoLiveFix {
  /** edit: the editor command to apply, or {commands: [...]}, undone together */
  edit?: { [key: string]: unknown } | null;
  kind: "action" | "edit" | "open";
  /** the button's words */
  label: string;
  /** open: where (see the module's docstring) */
  to?: string | null;
}

export interface GoLiveOut {
  checks: GoLiveCheck[];
  /** checks that are ok */
  done: number;
  /** nothing in the way (no check is todo) */
  ready: boolean;
  /** checks that apply */
  total: number;
  workflow_id: string;
}

/** An organisation's groups claim and its table of group -> role. */
export interface GroupMapping {
  /** the token's claim; a.b reaches a nested one */
  claim?: string;
  /** group name -> the role it gives */
  roles?: { [key: string]: "admin" | "builder" | "reviewer" | "viewer" | "user" };
  /** a token with none of these groups: keep the person's role, or remove them */
  unmatched?: "keep" | "remove";
}

export interface GuardConnectionIn {
  /** presidio: endpoint, language, entities, score_threshold, strategy (redact|mask|hash), allow_private_network. bedrock: region, guardrail_id, guardrail_version. azure: endpoint, check (harm|prompt_shield), categories, severity (0-7). webhook: url, allow_private_network. All: timeout_s */
  config?: { [key: string]: unknown };
  /** how guards and External safety check blocks name it, e.g. Presidio */
  name: string;
  /** presidio: a Presidio analyzer; bedrock: an Amazon Bedrock guardrail; azure: an Azure AI Content Safety resource; webhook: your own checking service */
  provider: "presidio" | "bedrock" | "azure" | "webhook";
  /** presidio, webhook: token (a bearer token, optional); bedrock: access_key_id and secret_access_key (and session_token), or api_key; azure: key */
  secret?: { [key: string]: string };
}

export interface GuardConnectionOut {
  config: { [key: string]: unknown };
  created_at: string;
  id: string;
  name: string;
  /** what it still needs before it can be used, in plain words */
  needs: string | null;
  provider: string;
  /** the provider in plain words */
  provider_label: string;
  /** which secrets are set (never their values) */
  secrets_set: string[];
  /** untested, ok or failed: how its last test went */
  status: string;
  status_detail: string | null;
  updated_at: string;
  /** the organisation guards that use it */
  used_by: string[];
}

export interface GuardConnectionPatch {
  /** the whole of its settings (replaces them) */
  config?: { [key: string]: unknown } | null;
  name?: string | null;
  /** secrets to set; one left out stays, an empty value removes it */
  secret?: { [key: string]: string } | null;
}

export interface GuardCount {
  count: number;
  guard: string;
  outcome: "pass" | "flagged" | "redacted" | "blocked" | "error";
  source: string;
  stage: string;
}

export interface GuardEventOut {
  at: string;
  /** what kinds of problem it found (never the text) */
  categories: string[];
  deployment_id: string | null;
  /** the organisation guard's name, or the safety block's */
  guard: string;
  guard_id: string | null;
  id: string;
  latency_ms: number | null;
  outcome: "pass" | "flagged" | "redacted" | "blocked" | "error";
  project_id: string | null;
  provider: string;
  run_id: string | null;
  /** org: an organisation guard; block: a workflow's safety block */
  source: "org" | "block";
  stage: string;
  workflow_id: string | null;
}

export interface GuardEventsOut {
  /** decisions since `since`, by guard, stage and outcome */
  counts: GuardCount[];
  /** the newest decisions, newest first */
  events: GuardEventOut[];
  since: string;
}

/** Everything the Safety page offers to pick from, in plain words. */
export interface GuardOptionsOut {
  actions: Choice[];
  azure_categories: string[];
  /** the providers that can hide what they find */
  can_redact: string[];
  /** the environment name that means draft runs */
  draft: string;
  moderation_categories: Choice[];
  pii_defaults: string[];
  pii_types: Choice[];
  presidio_entities: string[];
  providers: Choice[];
  stages: Choice[];
}

/** What a built-in provider looks for; the others take their settings from their connection. */
export interface GuardSettings {
  /** moderation: the kinds of harmful content to look for (default: all) */
  categories?: ("violence" | "hate" | "harassment" | "self_harm" | "sexual" | "illegal")[] | null;
  /** pii: how to hide what it finds */
  strategy?: "redact" | "mask" | "hash" | null;
  /** injection, moderation: how sure, 0 to 1 (0.5) */
  threshold?: number | null;
  /** pii: the kinds of personal data to look for (default: the six a Hide personal data block uses) */
  types?: ("email" | "phone" | "credit_card" | "iban" | "ip_address" | "us_ssn" | "uk_nino" | "in_aadhaar" | "ca_sin" | "es_dni" | "passport" | "date_of_birth" | "person_name" | "street_address")[] | null;
}

export interface GuardTestOut {
  error: string | null;
  latency_ms: number;
  ok: boolean;
}

export interface GuardTryIn {
  /** a sample text to check (not kept) */
  text: string;
}

export interface GuardTryOut {
  blocked: boolean;
  categories: string[];
  latency_ms: number;
  outcome: "pass" | "flagged" | "redacted" | "blocked" | "error";
  reasons: string[];
  /** the text as it would go on (with what was found hidden, when it redacts) */
  text: string;
}

export interface Guardrail {
  detail?: string;
  label: string;
  name: string;
}

/** A section of the guide found by a search. */
export interface GuideHit {
  page: string;
  section: string;
  title: string;
}

export interface GuidePage {
  markdown: string;
  page: string;
  title: string;
}

export interface GuidePageRef {
  page: string;
  title: string;
}

export interface HeaderRule {
  /** values may use {{ secret.NAME }} */
  headers: { [key: string]: string };
  /** hostnames, or `*.example.com`; no scheme, port or path */
  hosts: string[];
  name: string;
  /** path prefixes to match (empty: every path) */
  paths?: string[];
}

export interface Here {
  peers: Peer[];
}

export interface HistoryEntry {
  action: string;
  at: string;
  detail?: string;
  environment?: string | null;
  version?: string | null;
  who: string | null;
}

/** An image part. */
export interface ImagePart {
  id?: string | null;
  metadata?: unknown;
  source: DataSource | UrlSource | FileSource;
  type?: "image";
  [key: string]: unknown;
}

export interface ImportFile {
  /** OpenAI Agents SDK Python (an Agent Builder export, or written by hand) */
  code?: string | null;
  /** The JSON a Langflow, Flowise, n8n or Agent Spec export downloads */
  file?: { [key: string]: unknown } | null;
  name?: string | null;
}

export interface ImportIn {
  /** the file's text */
  content: string;
  format: "csv" | "jsonl";
  /** CSV only: columns -> fields */
  mapping?: Mapping | null;
  /** split for examples that name none */
  split?: string | null;
}

export interface Imported {
  created_at: string;
  diagnostics: Diagnostic[];
  /** langflow, flowise, n8n, agentspec or openai_agents */
  format: string;
  id: string;
  ir: { [key: string]: unknown };
  ir_hash: string;
  /** created from a template: the files, dataset, evaluators, tests and schedule it added */
  kit?: KitOut | null;
  layout: { [key: string]: unknown };
  name: string;
  project_id: string;
  report: string[];
  updated_at: string;
  version: number;
}

export interface InboxNotices {
  /** where your own e-mail goes; none: your account has no address */
  address: string | null;
  /** the server can send e-mail */
  mail: boolean;
  /** you may change where the organisation sends it */
  may_set_organisation: boolean;
  /** you asked for an e-mail yourself */
  mine: boolean;
  /** where the organisation sends what waits: email, slack, teams, webhook */
  organisation: string[];
}

export interface IncidentBrief {
  id: string;
  occurred_at: string;
  report_due: string | null;
  reported_at: string | null;
  serious: boolean;
  severity: string;
  source: string;
  status: string;
  title: string;
}

export interface IncidentIn {
  /** the AI system (deployment) it is about */
  deployment_id?: string | null;
  description?: string;
  /** when it happened (default: now) */
  occurred_at?: string | null;
  /** a serious incident (harm to health, safety or fundamental rights, to property or the environment, or a disruption of critical infrastructure): reported to the authority within 15 days */
  serious?: boolean;
  severity?: "low" | "medium" | "high" | "critical";
  title: string;
}

export interface IncidentOut {
  actions: string;
  authority_ref: string | null;
  closed_at: string | null;
  created_at: string;
  /** who wrote it down (null: drafted by the server) */
  created_by: string | null;
  deployment_id: string | null;
  description: string;
  environment: string | null;
  id: string;
  occurred_at: string;
  /** a serious incident not reported yet: report it by then */
  report_due: string | null;
  reported_at: string | null;
  root_cause: string;
  serious: boolean;
  severity: "low" | "medium" | "high" | "critical";
  source: "manual" | "rollback" | "eval_alert" | "guard_spike";
  source_ref: string | null;
  status: "draft" | "open" | "closed" | "dismissed";
  title: string;
  updated_at: string;
  updated_by: string | null;
  workflow_id: string | null;
}

export interface IncidentPage {
  items: IncidentOut[];
  next_cursor?: string | null;
}

/** What changes; fields left out stay. */
export interface IncidentPatch {
  /** what was done about it */
  actions?: string | null;
  /** the authority's reference */
  authority_ref?: string | null;
  description?: string | null;
  occurred_at?: string | null;
  /** when it was reported to the authority */
  reported_at?: string | null;
  root_cause?: string | null;
  serious?: boolean | null;
  severity?: "low" | "medium" | "high" | "critical" | null;
  status?: "draft" | "open" | "closed" | "dismissed" | null;
  title?: string | null;
}

export interface InlineRequest {
  node_id: string;
}

export interface InputShape {
  /** true: the field is a message list; each message is appended to it */
  chat?: boolean;
  /** the input field the visitor's message goes to */
  field?: string | null;
}

export interface InterruptOut {
  /** the bulk run it belongs to, when it is a row of one */
  batch_id?: string | null;
  /** the bulk run's file */
  batch_name?: string | null;
  /** its row in the file (1 is the first after the header) */
  batch_row?: number | null;
  canvas_node_id: string;
  created_at: string;
  decided_at: string | null;
  /** who may decide it, when its step names them (roles, groups, people); none: any reviewer */
  deciders?: string | null;
  decision: { [key: string]: unknown } | null;
  id: string;
  kind: string;
  /** whether you may decide it (who it names, approving your own runs) */
  may_decide?: boolean;
  /** the waiting block's label (or name) in the workflow's draft */
  node_label?: string | null;
  payload: { [key: string]: unknown };
  /** a test or a dry run waits: deciding it continues the test, and nothing is sent */
  preview?: boolean;
  /** the workflow's project: the Inbox spans the organisation */
  project_id?: string | null;
  project_name?: string | null;
  run_id: string;
  status: string;
  thread_id: string;
  /** why you may not decide it */
  why_not?: string | null;
  workflow_id?: string | null;
  workflow_name?: string | null;
}

export interface InvitationOut {
  org_id: string;
  org_name: string;
  role: string;
}

export interface ItemDetail {
  annotations: AnnotationOut[];
  created_at: string;
  error: string | null;
  id: string;
  input: { [key: string]: unknown } | null;
  output: { [key: string]: unknown } | null;
  queue_id: string;
  reason: string;
  reviewed_by_me: boolean;
  reviews: number;
  run_id: string;
  run_status: string;
  /** every score the run has: online evaluators, feedback, reviewers */
  scores: ScoreOut[];
  status: string;
  thread_id: string;
}

export interface ItemOut {
  created_at: string;
  id: string;
  queue_id: string;
  reason: string;
  reviewed_by_me: boolean;
  reviews: number;
  run_id: string;
  status: string;
  thread_id: string;
}

export interface ItemsIn {
  run_ids: string[];
}

export interface KeyCreated {
  /** works now: neither revoked nor expired */
  active: boolean;
  /** the key itself: shown this once */
  api_key: string;
  created_at: string;
  /** who made it (none: the single key the deployment had before it could have several) */
  created_by: string | null;
  /** none: never expires */
  expires_at: string | null;
  id: string;
  /** the last call made with it, to the minute */
  last_used_at: string | null;
  name: string;
  /** the key's first characters, to tell it from the others */
  prefix: string;
  revoked_at: string | null;
}

export interface KeyIn {
  /** null: never expires */
  expires_in_days?: number | null;
  name: string;
}

export interface KeyOut {
  /** the new key: shown this once */
  api_key: string;
  /** the new key's details */
  key?: DeploymentKeyOut | null;
}

/** What creating the workflow added beside it. */
export interface KitOut {
  dataset_id?: string | null;
  evaluators?: number;
  /** already in the workspace: left as they were */
  files_kept?: string[];
  files_written?: string[];
  /** what else it brings, not made: your role may not manage evaluation */
  left_out?: string[];
  /** saved prompts made in the project */
  prompts?: string[];
  /** the project's own: left as they were */
  prompts_kept?: string[];
  tests?: number;
  triggers?: number;
}

export interface KnowledgeBaseIn {
  chunking?: Chunking | null;
  description?: string;
  embedding?: Embedding | null;
  /** lower-case letters, digits, '-', '_' */
  name?: string;
  /** load a sample knowledge base instead */
  sample?: "handbook" | null;
}

export interface KnowledgeBaseOut {
  chunking: Chunking;
  chunks: number;
  created_at: string;
  description: string;
  documents: number;
  embedding: { [key: string]: unknown };
  id: string;
  name: string;
  project_id: string;
  recrawl: RecrawlOut;
  /** the reranker its searches use */
  rerank?: RerankSpec | null;
  /** settings changed since the documents were indexed: reindex */
  stale: boolean;
  updated_at: string;
  version: number;
}

export interface KnowledgeBasePatch {
  chunking?: Chunking | null;
  description?: string | null;
  embedding?: Embedding | null;
  name?: string | null;
  /** the reranker its searches use; null removes it (left out: unchanged) */
  rerank?: RerankSpec | null;
}

export interface KnowledgeDefaults {
  /** how new knowledge bases split their documents, unless they say */
  chunking?: Chunking;
}

export interface LangSmithLink {
  dataset_id: string;
  name: string;
  /** the version the last pull made here */
  pulled_version?: number | null;
  /** the version last pushed */
  pushed_version?: number | null;
  synced_at: string;
  url: string | null;
}

export interface LastRunOut {
  ended_at?: string | null;
  /** why it failed, cut to a few hundred characters */
  error?: string | null;
  started_at: string;
  /** running, success, interrupted, error or cancelled */
  status: string;
}

export interface LayoutItem {
  /** an output field of the workflow */
  field: string;
  /** how it shows: auto picks by the value */
  kind?: "auto" | "text" | "markdown" | "table" | "file" | "json";
  /** what the result calls it; '' = the field's name */
  label?: string;
}

export interface LayoutUpdate {
  positions: { [key: string]: { [key: string]: number } };
  replace?: boolean;
}

export interface LegalHoldIn {
  /** the matter, for the audit log and whoever reads the list */
  reason: string;
  /** org: everything in the organisation; project, workflow, deployment: what it holds; user: a member's (or a former member's) data; end_user: a deployment end user's, by the `user_id` the deployment API was sent, in every deployment */
  scope: "org" | "project" | "workflow" | "deployment" | "user" | "end_user";
  /** what is held: its id (none for the organisation) */
  target_id?: string | null;
}

export interface LegalHoldOut {
  created_at: string;
  created_by: string | null;
  id: string;
  reason: string;
  release_reason: string | null;
  released_at: string | null;
  released_by: string | null;
  scope: "org" | "project" | "workflow" | "deployment" | "user" | "end_user";
  target_id: string | null;
}

export interface LegalHoldPage {
  items: LegalHoldOut[];
  next_cursor: string | null;
}

export interface LibraryBlock {
  description?: string;
  /** org.tools.<module>:<function>, org.scripts.<module>:run, … */
  import_path?: string;
  kind: "tool" | "block" | "script";
  /** javascript for a .mjs script */
  language?: string | null;
  name: string;
  /** a custom block's type (org.<name>) */
  type?: string | null;
}

export interface LibraryPage {
  items: LibraryVersionOut[];
  next_cursor: string | null;
}

export interface LibraryPinIn {
  /** the version to pin; null: pin none (the org/ copy is removed) */
  tag: string | null;
}

export interface LibraryPinOut {
  /** the pinned version is still in the library (else: removed since) */
  available?: boolean;
  /** what the pinned version offers */
  blocks?: LibraryBlock[];
  digest?: string | null;
  /** the library's newest version */
  latest?: string | null;
  /** of those, the ones the project's requirements.txt does not list */
  missing_requirements?: string[];
  /** the files under org/ are not the pinned version's any more */
  modified?: boolean;
  /** Python packages the library's code needs (org/requirements.txt) */
  requirements?: string[];
  /** the version this project pins (null: none) */
  tag: string | null;
  /** a newer version than the pinned one is in the library */
  update_available?: boolean;
}

export interface LibraryPublishIn {
  /** start from this version's files ('latest': the newest version; null: from no files) */
  base?: string | null;
  /** library files to add or replace, by their path in the library (text) */
  files?: { [key: string]: string };
  /** what changed, shown with the version */
  message?: string;
  /** files of this project's workspace to add or replace, by their path there (tools/, nodes/ or scripts/, or a workflow's own flows/<workflow>/tools/ …): they keep their path inside the library */
  paths?: string[];
  /** library files the new version leaves out */
  remove?: string[];
  /** the new version's tag, e.g. v3 or 2.1.0 (used once) */
  tag: string;
}

export interface LibraryVersionFiles {
  blocks: LibraryBlock[];
  /** each file's text, by its path in the library */
  contents: { [key: string]: string };
  created_at: string;
  created_by: string | null;
  /** sha256 over its files: the same files, the same digest */
  digest: string;
  files: string[];
  message: string;
  /** bytes of all its files */
  size: number;
  /** the project and files it was published from */
  source?: { [key: string]: unknown };
  tag: string;
}

export interface LibraryVersionOut {
  blocks: LibraryBlock[];
  created_at: string;
  created_by: string | null;
  /** sha256 over its files: the same files, the same digest */
  digest: string;
  files: string[];
  message: string;
  /** bytes of all its files */
  size: number;
  /** the project and files it was published from */
  source?: { [key: string]: unknown };
  tag: string;
}

export interface LinkDecision {
  /** a denied tool call: the reason the agent reads */
  reason?: string | null;
  /** the link's token (after `#` in its address) */
  token: string;
}

export interface LinkIn {
  /** the link's token (after `#` in its address) */
  token: string;
}

/**
 * What the page a link opens needs. A link that decides says what it decides, to the person it was sent to; one
 * that only opens the Inbox (`sign_in`) names the item's address there: what it is about is shown after signing in.
 */
export interface LinkOut {
  /** approve or deny */
  action: string;
  decided_at?: string | null;
  deciders?: string | null;
  /** when the link stops working */
  expires_at: string;
  inbox_path: string;
  interrupt_id: string;
  /** approval or tool_approval; null when `sign_in`, as the next ones */
  kind?: string | null;
  /** the page's language: the organisation's default, or the reader's browser's when it is auto */
  locale?: string;
  project_name?: string | null;
  /** the e-mail address the link was sent to */
  recipient?: string | null;
  /** the link cannot decide by itself: open the item in the Inbox and sign in */
  sign_in: boolean;
  /** the item's: pending, decided, expired or cancelled */
  status?: string | null;
  step?: string | null;
  why_sign_in?: string | null;
  workflow_name?: string | null;
}

export interface LintItem {
  code: string;
  column: number;
  end_column: number;
  end_line: number;
  line: number;
  message: string;
}

export interface ListenIn {
  on?: boolean;
}

export interface LiveDeploymentOut {
  /** the deployment as an A2A agent */
  a2a_url: string;
  /** false: switched off (the kill switch); its endpoints refuse calls */
  active: boolean;
  /** the deployment API: POST {api_url}/runs/wait with a deployment key */
  api_url: string;
  created_at: string;
  /** the draft differs from the published version */
  draft_changed: boolean;
  environment: string;
  /** its version was saved before a version kept the project's model, and it has blocks that follow it: a change of the project's model reaches its runs at once; publish the workflow again to keep the model */
  follows_project_model?: boolean;
  id: string;
  /** the deployment as an MCP server (Streamable HTTP) */
  mcp_url: string;
  /** organisation policies, approved models or connectors the published version breaks now (they changed after it was published): `block` ones refuse its runs, `warn` ones are noted on each run */
  policy_drift?: PolicyDriftOut[];
  /** its version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now; publish the workflow again to pin them */
  runs_live_code?: boolean;
  semver: string;
  /** the public chat page (/s/<token>) when sharing is on; only builders and admins see it */
  share_path?: string | null;
}

export interface LiveTriggerOut {
  /** the deployment whose version it runs; none: the draft */
  deployment_id: string | null;
  enabled: boolean;
  failures?: number;
  id: string;
  kind: "webhook" | "cron" | "email" | "form" | "app";
  /** cron: why its last run could not start */
  last_error?: string | null;
  /** cron: the minute it last fired for */
  last_fired?: string | null;
  last_run_id?: string | null;
  /** cron: the status of the run it last started */
  last_run_status?: string | null;
  /** cron, switched on: when it fires next */
  next_run?: string | null;
  /** cron: the schedule */
  schedule?: string | null;
  /** cron: the IANA time zone the schedule is read in */
  timezone?: string | null;
  /** webhook: where to POST signed deliveries */
  url?: string | null;
}

export interface LogoutOut {
  /** where the browser goes next: the identity provider's sign-out, or the app */
  redirect: string;
}

export interface ManifestApplyIn {
  /** or the manifest's zip, base64 */
  archive?: string | null;
  /** path -> text, as in the downloaded manifest */
  files?: { [key: string]: string } | null;
  /** the hash of the plan that was reviewed */
  plan_hash: string;
  /** also delete what the files leave out (secrets never) */
  prune?: boolean;
}

export interface ManifestApplyOut {
  applied: ManifestItemOut[];
  plan_hash: string;
  /** what the plan said apply leaves, and why */
  skipped: ManifestItemOut[];
}

export interface ManifestDiffOut {
  after?: unknown;
  before?: unknown;
  /** what changes, as a dotted path (nodes.<id>.config.prompt, value, …) */
  path: string;
}

export interface ManifestFilesIn {
  /** or the manifest's zip, base64 */
  archive?: string | null;
  /** path -> text, as in the downloaded manifest */
  files?: { [key: string]: string } | null;
}

export interface ManifestImportIn {
  /** or the manifest's zip, base64 */
  archive?: string | null;
  /** path -> text, as in the downloaded manifest */
  files?: { [key: string]: string } | null;
  /** default: the manifest's project name */
  name?: string | null;
}

export interface ManifestImportOut {
  applied: ManifestItemOut[];
  name: string;
  plan_hash: string;
  project_id: string;
  /** what the plan said apply leaves, and why */
  skipped: ManifestItemOut[];
}

export interface ManifestImportPlanOut {
  items: ManifestItemOut[];
  /** the manifest's project name, what import uses when it is given none */
  name?: string | null;
  /** send it to apply: apply refuses (409) when the plan is no longer this one */
  plan_hash: string;
  prune: boolean;
  /** items to create, update, delete, unchanged (none) and skipped */
  summary: { [key: string]: number };
  warnings?: string[];
}

export interface ManifestItemOut {
  action: "create" | "update" | "delete" | "none";
  diff?: ManifestDiffOut[];
  /** variable, secret, connection, prompt, library, knowledge_base, knowledge_source, workflow, code, evaluator, dataset, test_case, trigger, gate, online_evaluator, deployment or policy */
  kind: string;
  /** its name: a workflow's folder, then the item's own (support-bot/exact-answer) */
  name: string;
  /** what to know about it, e.g. 'needs secret' */
  note?: string | null;
  /** why apply leaves it as it is (a secret's value, a release, …) */
  skipped?: string | null;
}

export interface ManifestPlanIn {
  /** or the manifest's zip, base64 */
  archive?: string | null;
  /** path -> text, as in the downloaded manifest */
  files?: { [key: string]: string } | null;
  /** also delete what the files leave out (secrets never) */
  prune?: boolean;
}

export interface ManifestPlanOut {
  items: ManifestItemOut[];
  /** send it to apply: apply refuses (409) when the plan is no longer this one */
  plan_hash: string;
  prune: boolean;
  /** items to create, update, delete, unchanged (none) and skipped */
  summary: { [key: string]: number };
  warnings?: string[];
}

/**
 * Which CSV column fills which field. Without one: columns named like an input field fill it,
 * `reference.<channel>` columns the reference, a `split` column the split, and the rest go to metadata.
 */
export interface Mapping {
  /** input field -> column */
  input?: { [key: string]: string };
  /** output channel -> column */
  reference?: { [key: string]: string };
  split?: string | null;
}

export interface McpConnector {
  auth?: "none" | "key" | "oauth";
  category: string;
  config: { [key: string]: unknown };
  description: string;
  docs?: string;
  id: string;
  local?: boolean;
  name: string;
  publisher?: "official" | "vendor" | "community";
  sandboxable?: boolean;
  secrets?: ConnectorSecret[];
  setup?: string;
  source?: string;
  verified?: string;
}

export interface McpInspectRequest {
  config: { [key: string]: unknown };
  /** Resource name (lets dev/test hosts substitute an in-process server) */
  name: string;
}

/** Limits of a local (stdio) app connector's sandbox: it lives for a run, or a conversation, within these. */
export interface McpPolicy {
  /** stopped after this long without a tool call */
  idle_s?: number;
  /** stopped after this long in any case */
  lifetime_s?: number;
  /** memory of the connector's processes */
  memory_mb?: number;
}

export interface McpToolInfo {
  description?: string;
  destructive?: boolean;
  /** SHA-256 of the tool's description, input schema and annotations: publishing pins it */
  hash?: string | null;
  name: string;
  read_only?: boolean;
}

export interface MeOut {
  /** a custom or ready-made role on top of `role` */
  custom_role?: string | null;
  email: string;
  /** where the token may release, at most */
  environments?: string[] | null;
  id: string;
  /** the language the web app shows: the person's choice, else the organisation's default */
  locale?: string;
  memberships: { [key: string]: string };
  /** an operator of this service (AGENTCANVAS_OPERATOR_EMAILS): the operator console is theirs */
  operator?: boolean;
  /** why this organisation refuses every other request (suspended, being deleted); only an operator, or an admin while it is being deleted, still gets this answer then. Null: it is open */
  org_closed?: string | null;
  org_id: string;
  org_names?: { [key: string]: string };
  /** what you may do in the organisation (a project may give you more) */
  permissions?: string[];
  portal_url?: string | null;
  preferences?: Preferences;
  /** the projects the token sees, at most */
  project_ids?: string[] | null;
  role: string;
  /** the permissions the token may use, at most */
  scopes?: string[] | null;
  /** a service account's token: the account */
  service_account_id?: string | null;
}

export interface MemberIn {
  email: string;
  /** a built-in role, a ready-made one (auditor, publisher) or the organisation's */
  role: string;
}

export interface MemberOut {
  /** false: belongs to another organisation and has not accepted yet */
  accepted?: boolean;
  /** a custom or ready-made role on top of `role` */
  custom_role?: string | null;
  /** suspended by the identity provider over SCIM */
  deactivated?: boolean;
  display_name: string | null;
  email: string;
  /** has not signed in yet */
  invited: boolean;
  /** the built-in role (a custom role's base) */
  role: "admin" | "builder" | "reviewer" | "viewer" | "user";
  /** why the operator asked for support access */
  support_reason?: string | null;
  /** the service operator's support access (a viewer seat): it ends by itself at this time */
  support_until?: string | null;
  user_id: string;
}

export interface MemberSignedOut {
  /** web sessions ended */
  sessions: number;
}

export interface MemoryItem {
  created_at?: string | null;
  key: string;
  namespace: string[];
  updated_at?: string | null;
  value: { [key: string]: unknown };
}

export interface Message {
  content: string;
  role: "user" | "assistant";
}

export interface MessageIn {
  /** the person allows test runs that call real models */
  allow_real_runs?: boolean;
  mode?: "build" | "ask";
  text: string;
}

export interface ModelApprovalOut {
  blocked: string[];
  /** the organisation keeps an approved list (false: every model is approved) */
  listed: boolean;
  /** block: runs using a model not allowed are refused; warn: they note it */
  mode: string;
  /** the approved list's entries, as Settings > Policies shows them */
  models: string[];
}

/** Leave a purpose out to keep its default; null clears it (the project's model, or built-in embeddings). */
export interface ModelDefaultsIn {
  embedding?: string | null;
  judge?: string | null;
  simulated_user?: string | null;
}

export interface ModelDefaultsOut {
  /** the purposes with a default of their own */
  defaults: { [key: string]: string };
  /** every purpose: its model and where it comes from */
  resolved: Resolved[];
}

/** One live deployment whose version has blocks that were made to follow the project's model. */
export interface ModelFollower {
  /** it runs the project's model as it is now */
  current: boolean;
  deployment_id: string;
  environment: string;
  /** its version was saved before versions kept the project's model: a change reaches it at once, until the workflow is published again */
  follows: boolean;
  /** the model its version kept; none: it follows the project's model */
  model: string | null;
  semver: string;
  workflow_id: string;
  workflow_name: string;
}

export interface ModelHealth {
  /** the server asked (local and OpenAI-compatible models) */
  base_url?: string | null;
  /** why, in a sentence: the key looked for, the server asked, what it said */
  detail: string;
  local?: boolean;
  /** provider:model; None when the project has no model yet */
  model?: string | null;
  /** the provider's name, e.g. LM Studio (local) */
  provider?: string | null;
  status: "ready" | "no_key" | "unreachable" | "unknown" | "not_set";
}

export interface ModelInfo {
  context_window?: number | null;
  id: string;
  label: string;
  price_above_tokens?: number | null;
  price_cache_read_per_mtok?: number | null;
  price_cache_write_per_mtok?: number | null;
  price_in_above_per_mtok?: number | null;
  price_in_per_mtok?: number | null;
  price_out_above_per_mtok?: number | null;
  price_out_per_mtok?: number | null;
  provider: string;
  reasoning?: boolean;
  region?: string | null;
  replacement?: string | null;
  retires?: string | null;
  sampling?: boolean;
  structured_output?: boolean;
  tools?: boolean;
  vision?: boolean;
  zero_retention?: boolean | null;
}

export interface ModelInfoOut {
  model?: string | null;
  origin?: string | null;
  /** why the Copilot cannot answer yet, in plain words */
  problem?: string | null;
}

export interface ModelMeasureOut {
  /** model calls runs made in the last 14 days */
  calls: number;
  /** what a block compares of these numbers: fastest (`best_quality` compares within one workflow) */
  compared: string[];
  /** the average timed call, in milliseconds */
  latency_ms: number | null;
  model: string;
  /** the share of those scores that passed, over all workflows: models that did different work cannot be compared by it */
  pass_rate: number | null;
  /** scores of deployment runs it answered, last 30 days */
  scores: number;
  /** of those calls, the ones whose duration is known (LangGraph runs time them) */
  timed: number;
}

export interface ModelMeasuresOut {
  latency_days: number;
  /** timed calls before a model's speed is compared */
  min_calls: number;
  /** scores in one workflow before a model's rating is compared */
  min_scores: number;
  models: ModelMeasureOut[];
  quality_days: number;
}

export interface ModelOption {
  /** provider:model, or 'builtin' for the built-in embedding */
  id: string;
  label: string;
  local?: boolean;
  /** the provider's name, e.g. LM Studio (local) */
  provider: string;
}

export interface ModelReach {
  /** live deployments with blocks made to follow the project's model */
  deployments: ModelFollower[];
  /** workflows whose draft follows the project's model: a change reaches their next run */
  drafts: number;
  /** the project's model now */
  model: string | null;
}

export interface ModelTestIn {
  /** {"$secret": NAME}: the key the block names */
  api_key?: { [key: string]: string } | null;
  base_url?: string | null;
  model: string;
}

export interface ModelUse {
  /** the model server's address when the block sets one */
  address?: string | null;
  /** the AI model block */
  block: string;
  /** provider:model */
  model: string;
  provider: string;
  provider_label: string;
  role?: "model" | "backup" | "cheapest of" | "project default";
  /** the steps it is wired to */
  used_by?: string[];
}

export interface NamespaceOut {
  namespace: string;
  parts: string[];
}

export interface NewScript {
  /** javascript: a .mjs file (Node.js) */
  language?: "python" | "javascript";
  name: string;
  /** create it in this workflow's own folder */
  workflow_id?: string | null;
  writes?: string[];
}

/** A runtime step in the graph. */
export interface Node {
  config?: { [key: string]: unknown };
  disabled?: boolean;
  engine?: string | null;
  id: string;
  label?: string | null;
  metadata?: { [key: string]: unknown };
  name: string;
  policies?: NodePolicies | null;
  prompts?: { [key: string]: PromptRef };
  type: string;
}

export interface NodeBlast {
  capabilities?: Capability[];
  name: string;
  node_id: string;
}

export interface NodeManifest {
  builtin_tools?: string[];
  category: string;
  channel_fields?: string[];
  channel_map_fields?: string[];
  color?: string | null;
  conditional_writes?: { [key: string]: string[] };
  config_schema?: { [key: string]: unknown };
  description?: string;
  docs?: string | null;
  dynamic_outputs?: "routes" | null;
  hosted_forbidden?: boolean;
  icon?: string;
  impl?: string | null;
  inputs?: PortSpec[];
  interrupts?: boolean;
  kind: "runtime" | "resource" | "middleware" | "trigger";
  label: string;
  list_read_fields?: string[];
  list_write_fields?: string[];
  outputs?: PortSpec[];
  provenance?: "builtin" | "workspace";
  read_fields?: string[];
  reads?: string[];
  side_effects?: ("external_write" | "message_send" | "code_exec" | "spend" | "pii_read" | "host_exec")[];
  stability?: "stable" | "beta" | "experimental";
  targets?: { [key: string]: "full" | "partial" | "none" };
  template_fields?: string[];
  type: string;
  version?: string;
  writes?: string[];
}

export interface NodePolicies {
  cache?: CachePolicySpec | null;
  error_route?: string | null;
  retry?: RetryPolicySpec | null;
  timeout?: TimeoutPolicySpec | null;
  trace?: "full" | "summarize" | "omit_inputs" | "omit_outputs" | "omit";
}

export interface NotOfferedOut {
  label: string;
  why: string;
}

/** Only what is sent changes; `null` removes the Slack address, the Teams address or the webhook. */
export interface NotificationsIn {
  actions?: boolean | null;
  digest?: boolean | null;
  email?: boolean | null;
  email_to?: string[] | null;
  slack_url?: string | null;
  teams_url?: string | null;
  webhook_secret?: string | null;
  webhook_url?: string | null;
}

export interface NotificationsOut {
  /** approval messages carry Approve and Deny links: e-mails, bound to each person; Slack and the webhook, links that open the item in the Inbox */
  actions?: boolean;
  /** what those links may do (the server's AGENTCANVAS_APPROVAL_LINKS, or the organisation's stricter limit): decide = one in an e-mail decides without a sign-in, for whoever holds the message; open = all open the Inbox; off = messages carry none */
  approval_links?: "decide" | "open" | "off";
  /** each project's weekly run digest also goes to these channels */
  digest?: boolean;
  email: EmailOut;
  /** a Slack incoming webhook is set (its address is never shown) */
  slack: boolean;
  /** a Teams workflow webhook is set (its address is never shown) */
  teams?: boolean;
  updated_at?: string | null;
  webhook_secret_set: boolean;
  webhook_url: string | null;
}

export interface NotificationsSaved {
  /** approval messages carry Approve and Deny links: e-mails, bound to each person; Slack and the webhook, links that open the item in the Inbox */
  actions?: boolean;
  /** what those links may do (the server's AGENTCANVAS_APPROVAL_LINKS, or the organisation's stricter limit): decide = one in an e-mail decides without a sign-in, for whoever holds the message; open = all open the Inbox; off = messages carry none */
  approval_links?: "decide" | "open" | "off";
  /** each project's weekly run digest also goes to these channels */
  digest?: boolean;
  email: EmailOut;
  /** a Slack incoming webhook is set (its address is never shown) */
  slack: boolean;
  /** a Teams workflow webhook is set (its address is never shown) */
  teams?: boolean;
  updated_at?: string | null;
  /** the webhook's signing secret, shown this once when the server made it */
  webhook_secret?: string | null;
  webhook_secret_set: boolean;
  webhook_url: string | null;
}

export interface NotifyLastMessage {
  at: string;
  error: string | null;
  event: string;
  status: string;
}

export interface NotifyRuleIn {
  channel: "email" | "slack" | "teams" | "webhook";
  /** failures: say so only after this many in a row */
  consecutive?: number;
  /** only this deployment's runs */
  deployment_id?: string | null;
  enabled?: boolean;
  /** when to send */
  events: ("success" | "failure" | "could_not_start" | "recovery")[];
  /** the result fields to include; empty: all */
  fields?: string[];
  /** an existing rule's id: keeps its address when `url` is left out */
  id?: string | null;
  /** a line of your own at the top of each message */
  note?: string;
  /** e-mail: who gets it */
  to?: string[];
  /** only this schedule's or webhook's runs */
  trigger_id?: string | null;
  /** Slack, Teams or webhook: where to send it */
  url?: string | null;
}

export interface NotifyRuleOut {
  /** a failure alert went out and no run has worked since */
  alerting: boolean;
  channel: string;
  consecutive: number;
  deployment_id: string | null;
  enabled: boolean;
  events: string[];
  fields: string[];
  id: string;
  /** the latest message and how it went */
  last: NotifyLastMessage | null;
  note: string;
  /** where it goes, as may be shown (e-mail addresses, or a URL's host) */
  target_hint: string;
  to: string[];
  trigger_id: string | null;
}

export interface NotifyRulesIn {
  rules: NotifyRuleIn[];
}

export interface NotifyRulesOut {
  /** the server has a mail server, so e-mail can be sent */
  email_available: boolean;
  rules: NotifyRuleOut[];
  /** new webhook rules' signing secrets by rule id, shown this once */
  secrets?: { [key: string]: string };
}

export interface NotifyTestIn {
  rule: NotifyRuleIn;
}

export interface NotifyTestOut {
  error: string | null;
  ok: boolean;
}

export interface OAuthIn {
  /** also accepted as the token's audience besides the endpoint's own address (an identity provider that cannot issue tokens for an address, e.g. api://agentcanvas) */
  audience?: string | null;
  /** people may sign in to the MCP, A2A and AG-UI endpoints and the deployment API; keys keep working */
  enabled: boolean;
  /** the authorization server (its `iss`); none: the one people sign in with */
  issuer?: string | null;
  /** the scopes a token must have, every one (empty: none) */
  scopes?: string[];
}

export interface OAuthOut {
  /** the A2A endpoint's protected resource metadata */
  a2a_metadata: string;
  /** the A2A endpoint's resource identifier: its tokens' audience */
  a2a_resource: string;
  /** the AG-UI endpoint's protected resource metadata */
  ag_ui_metadata: string;
  /** the AG-UI endpoint's resource identifier: its tokens' audience */
  ag_ui_resource: string;
  /** the deployment API's protected resource metadata */
  api_metadata: string;
  /** the deployment API's resource identifier (runs/wait and the others): its tokens' audience */
  api_resource: string;
  audience: string | null;
  /** the issuer tokens must come from */
  authorization_server: string | null;
  enabled: boolean;
  /** the issuer set for this deployment (none: the server's) */
  issuer: string | null;
  /** the MCP endpoint's protected resource metadata (RFC 9728) */
  mcp_metadata: string;
  /** the MCP endpoint's resource identifier: its tokens' audience */
  mcp_resource: string;
  scopes: string[];
}

export interface Observation {
  /** a dry run: the calls of tools that change things it recorded instead ({tool, args}) */
  acted?: { [key: string]: unknown }[] | null;
  /** the same calls with their arguments (default: the trajectory's names, no arguments) */
  calls?: EvaluationToolCall[] | null;
  error?: string | null;
  expected_trajectory?: (string | EvaluationToolCall)[] | null;
  input?: { [key: string]: unknown };
  output?: { [key: string]: unknown };
  reference?: { [key: string]: unknown };
  status?: string;
  /** tool calls the run made, in order */
  trajectory?: string[];
}

export interface OnlineEvidence {
  evaluator: string;
  mean: number | null;
  open_alerts: number;
  pass_rate: number | null;
  sampling: number;
  /** runs scored in the last 30 days */
  scored: number;
}

export interface OnlineIn {
  /** alert when the window mean is below */
  alert_below?: number | null;
  /** alert when the window mean is this far below the trailing 7-day mean */
  alert_drop?: number | null;
  evaluator_id: string;
  filter?: FilterIn;
  /** scored runs a window needs before rules apply */
  min_samples?: number;
  /** share of matching runs scored */
  sampling?: number;
  window_minutes?: number;
}

export interface OnlineOut {
  /** alert when the window mean is below */
  alert_below?: number | null;
  /** alert when the window mean is this far below the trailing 7-day mean */
  alert_drop?: number | null;
  created_at: string;
  deployment_id: string;
  evaluator: string;
  evaluator_id: string;
  filter?: FilterIn;
  id: string;
  /** scored runs a window needs before rules apply */
  min_samples?: number;
  /** share of matching runs scored */
  sampling?: number;
  window_minutes?: number;
}

export interface OnlinePatch {
  alert_below?: number | null;
  alert_drop?: number | null;
  filter?: FilterIn | null;
  min_samples?: number | null;
  sampling?: number | null;
  window_minutes?: number | null;
}

export interface OperatorMember {
  accepted: boolean;
  custom_role: string | null;
  deactivated: boolean;
  email: string;
  role: string;
  /** an operator's support access, until then */
  support_until: string | null;
  user_id: string;
}

export interface OperatorProject {
  created_at: string;
  id: string;
  name: string;
}

/** The operator's ceilings for one organisation, below the server's; a field left out or null: none. */
export interface OperatorQuotas {
  /** the most actions (e-mails sent, web requests) one run may make */
  max_actions_per_run?: number | null;
  /** runs in flight at once; past it runs wait in a queue by priority */
  max_concurrent_runs?: number | null;
  /** USD a UTC day for the whole organisation; past it runs stop */
  max_cost_usd_day?: number | null;
  /** USD a calendar month (UTC) for the whole organisation */
  max_cost_usd_month?: number | null;
  /** the longest a run may take, in seconds, when its workflow's budget sets no time limit */
  max_run_seconds?: number | null;
  /** the longest an API token may live, in days; none may never expire */
  max_token_days?: number | null;
  /** calls a minute, each deployment */
  rate_limit_per_deployment?: number | null;
  /** runs a minute per project */
  rate_limit_per_project?: number | null;
  /** messages a minute per share-link visitor */
  rate_limit_per_share_client?: number | null;
  /** calls a minute per webhook */
  rate_limit_per_webhook?: number | null;
  /** a web sign-in nobody used for this many minutes ends (cookie sessions) */
  session_idle_minutes?: number | null;
  /** every web sign-in ends this many hours after it started (cookie sessions) */
  session_max_hours?: number | null;
}

export interface OptionNeed {
  field: string;
  title: string;
}

export interface OptionOut {
  detail?: string | null;
  /** it can be opened, by asking again with `folder` */
  folder?: boolean;
  /** what goes into the field */
  id: string;
  label: string;
  /** false: only there to be opened */
  pickable?: boolean;
  /** other fields choosing it fills in */
  sets?: { [key: string]: string };
}

export interface OptionProblem {
  detail: string;
  /** off: an admin has not switched the app on; connect: there is no working connection; refused: the app does not let this connection list them (connect again, or give the key the right) */
  kind: "off" | "connect" | "refused";
}

export interface OptionsIn {
  /** the organisation's connection the step names; none: the default one */
  connection?: string | null;
  /** the next page, from the answer before */
  cursor?: string | null;
  /** the field to fill in, e.g. channel */
  field: string;
  /** look inside this folder (an option with `folder`) */
  folder?: string | null;
  /** the connection the step will use (its *Acts as*); the service connection is admins' */
  identity?: "starter" | "service" | "auto";
  /** the step's project: which of the organisation's connections it may use */
  project_id?: string | null;
  /** only options with these words */
  search?: string | null;
  /** the other fields as filled in so far (the team of a channel) */
  values?: { [key: string]: unknown };
}

export interface OptionsOut {
  /** whose connection the options were read with */
  account: "you" | "service";
  /** there is more: ask again with it */
  cursor?: string | null;
  /** fields to fill in first */
  needs?: OptionNeed[];
  options: OptionOut[];
  /** why there is nothing to choose: the id can still be typed */
  problem?: OptionProblem | null;
}

export interface OrgConnectorIn {
  /** OAuth: the client id of the provider's app */
  client_id?: string | null;
  /** OAuth: kept encrypted; left out with the same client id, the old one stays */
  client_secret?: string | null;
  enabled?: boolean | null;
  /** the connector's settings; replaces them all */
  params?: { [key: string]: string } | null;
}

export interface OrgDetail {
  created_at: string;
  /** when its deletion (asked for by its admin) happens */
  delete_after: string | null;
  id: string;
  /** what applies now: the lowest of the server's, the operator's and its own */
  limits: { [key: string]: number };
  members: number;
  members_list: OperatorMember[];
  name: string;
  oldest_queued_seconds: number | null;
  projects: number;
  projects_list: OperatorProject[];
  /** runs waiting for a slot (the concurrent-run limit) */
  queued: number;
  /** the operator's ceilings for this organisation */
  quotas: { [key: string]: number };
  running: number;
  /** runs started in the last 30 days */
  runs_30d: number;
  /** likewise, this calendar month (UTC) */
  spend_month_usd: number;
  /** runs and model calls outside runs, this UTC day */
  spend_today_usd: number;
  /** suspended: by an operator; deleting: its admin asked for its deletion (grace period) */
  status: "active" | "suspended" | "deleting" | "deleted" | "closed_in_matura";
  storage_bytes: StorageBytes;
  suspended: Suspension | null;
}

export interface OrgGuardIn {
  /** block: stop it; redact: hide what was found; flag: note it and go on */
  action: "block" | "redact" | "flag";
  /** an outside provider's guard connection */
  connection_id?: string | null;
  description?: string;
  enabled?: boolean;
  /** where it applies: deployment environments, and 'draft' for draft runs; []: everywhere */
  environments?: string[];
  /** when its service cannot answer: true lets the text through, false (safer) stops it */
  fail_open?: boolean;
  /** shown when it blocks something, e.g. No customer data in answers */
  name: string;
  /** the projects it applies to; []: all */
  projects?: string[];
  /** pii, injection or moderation (built in), or an outside service */
  provider: "pii" | "injection" | "moderation" | "presidio" | "bedrock" | "azure" | "webhook";
  /** what a built-in provider looks for */
  settings?: GuardSettings;
  /** input: what people send in; output: what the AI sends out (its answers, and what steps send); tool_result: what tools give an agent and what steps bring in; retrieval: what knowledge searches find */
  stage: "input" | "output" | "tool_result" | "retrieval";
}

export interface OrgGuardOut {
  /** block: stop it; redact: hide what was found; flag: note it and go on */
  action: "block" | "redact" | "flag";
  /** an outside provider's guard connection */
  connection_id?: string | null;
  connection_name: string | null;
  created_at: string;
  description?: string;
  enabled?: boolean;
  /** where it applies: deployment environments, and 'draft' for draft runs; []: everywhere */
  environments?: string[];
  /** when its service cannot answer: true lets the text through, false (safer) stops it */
  fail_open?: boolean;
  id: string;
  /** shown when it blocks something, e.g. No customer data in answers */
  name: string;
  /** the projects it applies to; []: all */
  projects?: string[];
  /** pii, injection or moderation (built in), or an outside service */
  provider: "pii" | "injection" | "moderation" | "presidio" | "bedrock" | "azure" | "webhook";
  provider_label: string;
  /** what a built-in provider looks for */
  settings?: GuardSettings;
  /** input: what people send in; output: what the AI sends out (its answers, and what steps send); tool_result: what tools give an agent and what steps bring in; retrieval: what knowledge searches find */
  stage: "input" | "output" | "tool_result" | "retrieval";
  updated_at: string;
}

export interface OrgIn {
  /** invited as its first admin: they join at their first verified sign-in */
  admin_email?: string | null;
  name: string;
}

/** What an organisation sets for itself; a field left out keeps its value, null returns it to the server's. */
export interface OrgLimits {
  /** the e-mail domains a Send email step may send to (with their subdomains) */
  action_email_domains?: string[] | null;
  /** false: no local MCP servers, even if the server allows */
  allow_local_mcp?: boolean | null;
  /** what the Approve and Deny links in approval messages do (those already sent too): decide = one e-mailed to a person decides as them without a sign-in, so whoever holds the message can press it; open = every link opens the item in the Inbox, behind the sign-in; off = messages carry none; not looser than the server's */
  approval_links?: "decide" | "open" | "off" | null;
  /** false: nobody approves or answers an Inbox item of a run they started */
  approve_own_runs?: boolean | null;
  /** which reads the audit log records: sensitive = run details and traces, conversation state, downloads, exports, the audit log, tokens and secret names; all = every read; not less than the server's */
  audit_reads?: "off" | "sensitive" | "all" | null;
  /** not below the server's; 0 = forever */
  audit_retention_days?: number | null;
  /** true: a release of a system marked high risk is refused while its AI-system record is incomplete; not false when the server has it on */
  complete_high_risk_records?: boolean | null;
  /** the share of a spending cap at which a cost alert is raised */
  cost_warn_percent?: number | null;
  /** the language members see until they choose their own, and that public pages and notifications use: en, de, or auto (the reader's browser language; e-mails then go in English) */
  default_locale?: "en" | "de" | "auto" | null;
  /** whether a trigger may run a workflow's draft: unless_rules = a new one may, unless the project has release rules; no_new = every new one names an environment; never = those that run a draft are stopped too; not looser than the server's */
  draft_triggers?: "unless_rules" | "no_new" | "never" | null;
  /** true: runs' inputs, answers, events and approvals are stored encrypted with the organisation's key; not false when the server encrypts every organisation's */
  encrypt_run_content?: boolean | null;
  /** the most actions (e-mails sent, web requests) one run may make */
  max_actions_per_run?: number | null;
  /** runs in flight at once; past it runs wait in a queue by priority */
  max_concurrent_runs?: number | null;
  /** USD a UTC day for the whole organisation; past it runs stop */
  max_cost_usd_day?: number | null;
  /** USD a calendar month (UTC) for the whole organisation */
  max_cost_usd_month?: number | null;
  /** the longest a run may take, in seconds, when its workflow's budget sets no time limit */
  max_run_seconds?: number | null;
  /** the longest an API token may live, in days; none may never expire */
  max_token_days?: number | null;
  /** who may browse the MCP registry: open = every remote server, approved = only those the approved connectors allow, off = nobody */
  mcp_registry?: "off" | "approved" | "open" | null;
  /** 0 = forever */
  memory_retention_days?: number | null;
  /** false: no run summary links that open without a sign-in; those made before stop opening */
  public_run_summaries?: boolean | null;
  /** calls a minute, each deployment */
  rate_limit_per_deployment?: number | null;
  /** runs a minute per project */
  rate_limit_per_project?: number | null;
  /** messages a minute per share-link visitor */
  rate_limit_per_share_client?: number | null;
  /** calls a minute per webhook */
  rate_limit_per_webhook?: number | null;
  /** remind to rotate secrets, API tokens and deployment keys this many days after they were set (0: no reminders) */
  rotation_reminder_days?: number | null;
  /** a web sign-in nobody used for this many minutes ends (cookie sessions) */
  session_idle_minutes?: number | null;
  /** every web sign-in ends this many hours after it started (cookie sessions) */
  session_max_hours?: number | null;
}

export interface OrgLimitsOut {
  /** what applies now */
  effective: { [key: string]: number | boolean | string | string[] };
  /** ceilings the service's operator set for this organisation, below the server's */
  operator?: { [key: string]: number };
  /** what this organisation set (null: the server's value applies) */
  own: OrgLimits;
  /** the server's values: the default and, mostly, the ceiling */
  server: { [key: string]: number | boolean | string | string[] };
}

/**
 * A model of the organisation's own, or what it says of a catalogue model. The whole entry: a field left out
 * (or null) keeps the catalogue's value (for a model of its own: unknown).
 */
export interface OrgModelIn {
  context_window?: number | null;
  /** the name people see */
  label?: string | null;
  /** provider:model, e.g. openai:gpt-5.5 or ollama:my-finetune */
  model_id: string;
  notes?: string;
  price_cache_read_per_mtok?: number | null;
  price_cache_write_per_mtok?: number | null;
  /** USD per million input tokens; 0 for your own hardware */
  price_in_per_mtok?: number | null;
  /** USD per million output tokens */
  price_out_per_mtok?: number | null;
  reasoning?: boolean | null;
  /** where it serves requests, e.g. eu or us-east-1 */
  region?: string | null;
  /** the model to move to once it retires */
  replacement?: string | null;
  /** the day the organisation stops using it (W023 from then on) */
  retires?: string | null;
  tools?: boolean | null;
  vision?: boolean | null;
  /** true: the provider keeps no prompts or answers */
  zero_retention?: boolean | null;
}

export interface OrgModelOut {
  /** the approved list allows it (no list: every model is approved) */
  approved: boolean;
  /** the list entry that approves it (the model, or a prefix*) */
  approved_by: string | null;
  blocked: boolean;
  blocked_by: string | null;
  context_window: number | null;
  /** a model of the organisation's own (not in the catalogue) */
  custom: boolean;
  /** the organisation's entry for it; null: as the catalogue has it */
  entry_id: string | null;
  /** provider:model */
  id: string;
  label: string;
  notes: string;
  /** the organisation's entry as it was saved; null: none */
  own: OwnValues | null;
  price_cache_read_per_mtok: number | null;
  price_cache_write_per_mtok: number | null;
  price_in_per_mtok: number | null;
  price_out_per_mtok: number | null;
  /** catalogue, organisation, or null: no price */
  priced_by: string | null;
  provider: string;
  provider_label: string;
  reasoning: boolean;
  region: string | null;
  replacement: string | null;
  /** its retirement day has come */
  retired: boolean;
  retires: string | null;
  tools: boolean;
  updated_at: string | null;
  vision: boolean;
  zero_retention: boolean | null;
}

export interface OrgModelsOut {
  approval: ModelApprovalOut;
  /** false: this server lets no call of a model without a price go uncounted (enterprise profile) */
  ignore_allowed?: boolean;
  models: OrgModelOut[];
  settings: RegistrySettings;
}

/** Who may act in the organisation, and from where; a field left out keeps its value. */
export interface OrgSecurity {
  /** the only networks (CIDR or addresses) requests may come from, for every sign-in, token, deployment key, share link and SCIM; [] or null: any address. Your own address must be on it */
  allowed_networks?: string[] | null;
  /** each project is seen only by organisation admins and its own members (people and SCIM groups added in its settings); false: every member sees every project */
  private_projects?: boolean | null;
  /** members must sign in with multi-factor authentication; turning it on needs a sign-in that is multi-factor itself */
  require_mfa?: boolean | null;
  /** separation of duties: whoever may build in a project may not publish there; a publisher or an admin releases what builders made */
  separate_publish?: boolean | null;
}

export interface OrgSecurityOut {
  /** []: requests may come from any address */
  allowed_networks: string[];
  /** people sign in through an identity provider, so MFA can be required */
  mfa_available: boolean;
  /** the operator switched every allow-list off (an emergency) */
  networks_ignored: boolean;
  /** projects are seen only by organisation admins and their members */
  private_projects: boolean;
  /** members must sign in with multi-factor authentication */
  require_mfa: boolean;
  /** whoever may build in a project may not publish there */
  separate_publish?: boolean;
  /** the address this request came from, as the allow-list sees it */
  your_address: string | null;
  /** this request's sign-in counts as multi-factor on this server */
  your_sign_in_is_mfa: boolean;
}

/** Fields left out keep their value; `retention_days: null` returns to the server default. */
export interface OrgSettings {
  /** where workflows are published; null: any name (dev, staging, prod offered) */
  environments?: string[] | null;
  /** local MCP, rate limits, audit and memory retention: what is sent changes, null clears */
  limits?: OrgLimits | null;
  /** the organisation's name */
  name?: string | null;
  /** days a conversation is kept after its last activity; null = the server default, 0 = forever */
  retention_days?: number | null;
  /** the IP allow-list, required multi-factor sign-in, private projects, separation of duties */
  security?: OrgSecurity | null;
  /** OIDC groups claim -> roles, applied at sign-in; null: roles are set by hand */
  sso_groups?: GroupMapping | null;
}

export interface OrgSettingsOut {
  /** the server's: audit-log rows older than this go (0 = kept) */
  audit_retention_days: number;
  /** what applies now (0 = conversations are kept forever) */
  effective_retention_days: number;
  /** the organisation's list, or null when none is set */
  environments: string[] | null;
  /** the settings an organisation may override, and what applies */
  limits: OrgLimitsOut;
  /** the server's: memories not updated for this long go (0 = kept) */
  memory_retention_days: number;
  name: string;
  /** false in Matura mode, where organisations are named in Matura */
  name_editable: boolean;
  /** what the web app offers when publishing */
  offered_environments: string[];
  retention_days: number | null;
  security: OrgSecurityOut;
  /** the groups claim -> roles table, or null */
  sso_groups: GroupMapping | null;
  /** false in Matura mode, where roles come from Matura */
  sso_groups_editable: boolean;
}

export interface OrgSummary {
  created_at: string;
  id: string;
  members: number;
  name: string;
  projects: number;
  /** suspended: by an operator; deleting: its admin asked for its deletion (grace period) */
  status: "active" | "suspended" | "deleting" | "deleted" | "closed_in_matura";
}

export interface Outcome {
  /** what the run answered, when it sends nothing */
  answer?: string;
  result?: ResultItem[];
  /** what it would send or save; nothing was */
  sends?: WouldSend[];
  /** why the sample could not be followed to its end */
  stopped?: string | null;
  /** what a person would be asked, in order */
  waits_for?: WaitsFor[];
}

/** What the organisation's entry itself says (null: the catalogue's value applies), for editing it. */
export interface OwnValues {
  context_window?: number | null;
  label?: string | null;
  notes?: string;
  price_cache_read_per_mtok?: number | null;
  price_cache_write_per_mtok?: number | null;
  price_in_per_mtok?: number | null;
  price_out_per_mtok?: number | null;
  reasoning?: boolean | null;
  region?: string | null;
  replacement?: string | null;
  retires?: string | null;
  tools?: boolean | null;
  vision?: boolean | null;
  zero_retention?: boolean | null;
}

export interface PackFileOut {
  /** Python code: review it before importing */
  code: boolean;
  /** the code itself, to review (cut at 100,000 characters) */
  content?: string | null;
  /** the project has a file there already: it is kept, the pack's is not imported */
  exists: boolean;
  /** where it goes in the workspace ({{workflow_key}}: the new workflow's folder) */
  path: string;
  size: number;
}

export interface PackImportIn {
  /** the pack's code was reviewed (`code` in the preview): needed when it brings any */
  accept_code?: boolean;
  /** a pack file (.acpack), base64 */
  archive?: string | null;
  /** a gallery entry: gal_… (the organisation's) or public:… (the public index's) */
  gallery_id?: string | null;
  /** default: the pack's name */
  name?: string | null;
  /** the preview's sha256: refused (409) when the pack is another */
  sha256?: string | null;
}

export interface PackImported {
  created_at: string;
  diagnostics: Diagnostic[];
  id: string;
  ir: { [key: string]: unknown };
  ir_hash: string;
  /** created from a template: the files, dataset, evaluators, tests and schedule it added */
  kit?: KitOut | null;
  layout: { [key: string]: unknown };
  name: string;
  project_id: string;
  /** what to set up or check before running it */
  report?: string[];
  updated_at: string;
  version: number;
}

/** What the person exporting a pack says about it. */
export interface PackMeta {
  author?: string;
  category?: string | null;
  /** default: the workflow's description */
  description?: string | null;
  /** an SPDX identifier (MIT, Apache-2.0) or a few words */
  licence?: string;
  /** default: the workflow's name */
  name?: string | null;
  tags?: string[];
  /** the pack's version, e.g. 1.0.0 */
  version?: string;
}

export interface PackPreview {
  author: string;
  category?: string | null;
  /** the code it brings: importing needs accept_code */
  code?: string[];
  description: string;
  files?: PackFileOut[];
  has_screenshot?: boolean;
  /** what it adds beside the workflow */
  kit?: string[];
  /** what its author's export could not carry */
  left_out?: string[];
  licence: string;
  name: string;
  needs: TemplateNeeds;
  readme?: string;
  /** send it with the import, so the pack imported is the one reviewed */
  sha256: string;
  size: number;
  steps?: TemplateStep[];
  tags?: string[];
  version: string;
}

export interface PackSource {
  /** a pack file (.acpack), base64 */
  archive?: string | null;
  /** a gallery entry: gal_… (the organisation's) or public:… (the public index's) */
  gallery_id?: string | null;
}

export interface Peer {
  name: string;
  seen_at: string;
  selected?: string | null;
  session: string;
  user_id: string;
  version?: number | null;
}

export interface PermissionOut {
  /** never granted to a role below admin */
  admin_only: boolean;
  description: string;
  key: string;
  label: string;
  /** the weakest built-in role that has it */
  level: "admin" | "builder" | "reviewer" | "viewer" | "user";
}

export interface PinnedTool {
  /** the hash recorded when its tools were browsed; none: by name only */
  fingerprint: string | null;
  name: string;
}

export interface PolicyBlockingOut {
  policy_id: string;
  /** the first of them, live deployments before drafts */
  refuses: PolicyRefusalOut[];
  /** how many drafts and live deployments it would refuse */
  total: number;
}

export interface PolicyDriftOut {
  message: string;
  mode: "warn" | "block";
  /** the policy's name, or Approved models / Approved connectors */
  policy: string;
}

export interface PolicyIn {
  /** shown with every violation */
  description?: string;
  enabled?: boolean;
  /** enforce only when publishing to these, and in their runs; 'draft' names the runs of a draft, a trigger's that names no environment included (empty: always, also in the editor) */
  environments?: string[];
  /** CEL: which elements the policy is about */
  match?: string;
  name: string;
  /** CEL: what must hold for each of them */
  require: string;
  /** when a run starts: block refuses a run that breaks it, warn lets the run go on and notes the breach, off leaves it to the editor and publishing. Policies from before run-start checks warn */
  runtime?: "off" | "warn" | "block";
  /** what each check is about: every step, every resource, or the workflow once */
  scope?: "node" | "resource" | "workflow";
  severity?: "error" | "warning";
}

export interface PolicyInForce {
  description: string;
  name: string;
  severity: string;
}

export interface PolicyOut {
  created_at: string;
  /** shown with every violation */
  description: string;
  enabled: boolean;
  /** enforce only when publishing to these, and in their runs; 'draft' names the runs of a draft, a trigger's that names no environment included (empty: always, also in the editor) */
  environments: string[];
  id: string;
  /** CEL: which elements the policy is about */
  match: string;
  /** those of `environments` the organisation does not have (any more): nothing is checked there */
  missing_environments: string[];
  name: string;
  /** CEL: what must hold for each of them */
  require: string;
  /** when a run starts: block refuses a run that breaks it, warn lets the run go on and notes the breach, off leaves it to the editor and publishing. Policies from before run-start checks warn */
  runtime: "off" | "warn" | "block";
  /** when `runtime` was last changed, by an admin or an upgrade */
  runtime_since: string;
  /** what each check is about: every step, every resource, or the workflow once */
  scope: "node" | "resource" | "workflow";
  severity: "error" | "warning";
}

export interface PolicyPreviewOut {
  /** drafts and live deployments looked at */
  checked: number;
  /** false: the organisation has more, or some could not be read */
  complete: boolean;
  /** every enabled policy that only warns at run start */
  policies: PolicyBlockingOut[];
}

export interface PolicyRefusalOut {
  /** the live deployment's environment; null: runs of the draft */
  environment: string | null;
  /** the first thing that breaks the policy */
  message: string;
  project_id: string;
  project_name: string;
  workflow_id: string;
  workflow_name: string;
}

export interface PollNowOut {
  /** the trigger was switched off: its connection needs a person */
  disabled?: boolean;
  /** why the poll stopped, if it did */
  error?: string | null;
  /** new items found (a switched-off trigger: items the app has now) */
  found?: number;
  /** true: a poll as the schedule makes it (runs started for what is new); false: the trigger is off, so only a sample was fetched */
  polled: boolean;
  /** it was the trigger's first poll: it noted where the app is, ran nothing */
  primed?: boolean;
  /** the newest item was kept as the trigger's sample (GET .../sample) */
  sample?: boolean;
  /** items not run, and why */
  skipped?: string[];
  /** the runs it started */
  started?: string[];
}

export interface PortSpec {
  description?: string | null;
  multi?: boolean;
  name: string;
  ordered?: boolean;
  required?: boolean;
  type: string;
}

export interface PortabilityOut {
  adapter: string;
  blockers: { [key: string]: unknown }[];
  emulated: { [key: string]: unknown }[];
  label: string;
  ok: boolean;
}

/** What follows a person from browser to browser. Fields left out of a PUT keep their value. */
export interface Preferences {
  /** e-mail me when something waits for my decision in the Inbox, whatever the organisation's own notifications say; none: only what the organisation sends */
  approval_email?: boolean | null;
  /** the web app's language; none: the organisation's default */
  locale?: "en" | "de" | null;
  /** the editor opens in Simple mode */
  simple_mode?: boolean | null;
  theme?: "system" | "light" | "medium" | "dark" | null;
}

export interface PresetOut {
  configurable: boolean;
  docs: string;
  id: string;
  label: string;
  scheme: string;
  /** generated: AgentCanvas makes it, to paste into the app; vendor: the app shows it */
  secret: string;
  secret_label: string;
  setup: string;
}

export interface ProbeIn {
  /** the remote MCP server's streamable HTTP address */
  url: string;
}

export interface ProbeOut {
  /** none: it answers without credentials; oauth: each person signs in (Connect); header: it wants a key in a header */
  auth: "none" | "oauth" | "header";
  /** oauth: automatic = AgentCanvas registers itself; admin = an admin enters an OAuth app's client id and secret in Settings > My app sign-ins first */
  client?: "automatic" | "admin" | null;
  /** the headers to fill when auth is header */
  headers?: string[];
  /** the sign-in server, when auth is oauth */
  issuer?: string | null;
  note?: string;
  /** oauth with an admin's client: false until an admin enters one for this server */
  ready?: boolean;
}

/** An RFC 9457 problem document, sent as application/problem+json with every error status. */
export interface Problem {
  /** what went wrong with this request, in plain words */
  detail: string;
  /** with a 422: the invalid fields (`loc`, `msg`) or the workflow's errors (`code`, `message`) */
  errors?: {
    code?: string;
    loc?: string;
    message?: string;
    msg?: string;
    [key: string]: unknown;
  }[];
  /** a 500's request id, to quote when reporting it */
  request_id?: string | null;
  /** a 429's seconds to wait (also the Retry-After header) */
  retry_after?: number;
  /** the HTTP status */
  status: number;
  /** a short summary of the kind of error */
  title: string;
  /** identifies the kind of error, e.g. .../errors/not-found */
  type: string;
  [key: string]: unknown;
}

export interface Progress {
  done: number;
  pending: number;
  total: number;
}

/** A project's spending caps in USD; null: none (the organisation's still apply). */
export interface ProjectCaps {
  /** USD a UTC day for the project */
  max_cost_usd_day?: number | null;
  /** USD a calendar month (UTC) for the project */
  max_cost_usd_month?: number | null;
}

export interface ProjectCapsOut {
  day: CapUse;
  month: CapUse;
  /** the organisation's caps, which bind the project too */
  organisation: { [key: string]: number | null };
  /** the project's own caps (null: none) */
  own: ProjectCaps;
}

export interface ProjectIn {
  name: string;
  workspace_id?: string | null;
}

/** One person (by the email they are a member of the organisation with) or one SCIM group (by its name). */
export interface ProjectMemberIn {
  email?: string | null;
  /** a SCIM group's display name */
  group?: string | null;
  /** a built-in role, a ready-made one (auditor, publisher) or the organisation's own */
  role: string;
}

export interface ProjectMemberOut {
  created_at: string;
  /** a custom or ready-made role on top of `role` */
  custom_role?: string | null;
  display_name: string | null;
  email: string | null;
  /** the SCIM group's display name */
  group: string | null;
  group_id: string | null;
  id: string;
  kind: "user" | "group";
  /** the built-in role (a custom role's base) */
  role: "admin" | "builder" | "reviewer" | "viewer" | "user";
  user_id: string | null;
}

export interface ProjectOut {
  created_at: string;
  id: string;
  name: string;
  /** what your role may do in this project */
  permissions?: string[] | null;
  /** your role in this project */
  role?: "admin" | "builder" | "reviewer" | "viewer" | "user" | null;
  workspace_id?: string | null;
}

export interface ProjectRenameIn {
  name: string;
}

export interface ProjectWorkspaceIn {
  workspace_id?: string | null;
}

export interface PromoteIn {
  /** promote what this environment serves now */
  from_environment?: string | null;
  message?: string;
  /** admins: promote although the release gate fails (audited) */
  override_reason?: string | null;
  /** the environment that will serve the version */
  to_environment: string;
  /** or a version by id or semver (when the target's rule allows it) */
  version?: string | null;
}

export interface PromptDetail {
  created_at: string;
  description: string;
  /** label -> the version it points at */
  labels: { [key: string]: number };
  /** the newest version's number (what the label 'latest' points at) */
  latest: number;
  name: string;
  /** the newest version's text */
  text: string;
  updated_at: string;
}

export interface PromptDiffOut {
  a: number;
  b: number;
  /** unified diff lines from version a to version b (empty: the same text) */
  lines: string[];
}

export interface PromptIn {
  description?: string;
  /** labels that point at it */
  labels?: string[];
  /** what this version is for */
  message?: string;
  /** lower case letters, digits, '-' and '_' */
  name: string;
  /** version 1's text: a template, like a block's */
  text: string;
}

export interface PromptLabelIn {
  /** the version the label points at from now on */
  version: number;
}

export interface PromptOut {
  description: string;
  /** label -> the version it points at */
  labels: { [key: string]: number };
  /** the newest version's number (what the label 'latest' points at) */
  latest: number;
  name: string;
  updated_at: string;
}

export interface PromptPage {
  items: PromptOut[];
  next_cursor?: string | null;
}

export interface PromptPatch {
  description: string;
}

/**
 * A prompt setting that comes from the project's saved prompts: `name` with the version `label` points
 * at. A test run of the draft uses the text the label points at when it starts; publishing (and saving a version)
 * copies that text into the block's own setting and notes its `version`, so a published version never changes
 * when the prompt does. The block's own text is also what runs when the prompt cannot be found.
 */
export interface PromptRef {
  label?: string;
  name: string;
  version?: number | null;
}

export interface PromptSyncOut {
  /** the blocks whose text was brought up to date (top-level block ids) */
  changed: string[];
  /** the draft's version after it (If-Match) */
  version: number;
}

export interface PromptUsageOut {
  /** deployments running a version published with its text */
  deployments: PromptUsedDeployment[];
  /** workflows whose draft names it: their test runs use it */
  drafts: PromptUsedDraft[];
}

export interface PromptUsedBlock {
  /** the block's name (inside subflows: their names first, '/' between) */
  block: string;
  field: string;
  label: string;
  node_id: string;
}

export interface PromptUsedDeployment {
  deployment_id: string;
  environment: string;
  semver: string;
  /** the prompt's versions the published workflow version holds */
  versions: number[];
  workflow_id: string;
  workflow_name: string;
}

export interface PromptUsedDraft {
  blocks: PromptUsedBlock[];
  workflow_id: string;
  workflow_name: string;
}

export interface PromptVersionIn {
  /** labels to move to it */
  labels?: string[];
  /** what changed */
  message?: string;
  text: string;
}

export interface PromptVersionOut {
  created_at: string;
  created_by: string | null;
  /** the labels that point at it now ('latest' included) */
  labels: string[];
  message: string;
  number: number;
  text: string;
}

export interface PromptVersionPage {
  items: PromptVersionOut[];
  next_cursor?: string | null;
}

export interface ProposalDecision {
  /** accepted: the indices of the changes kept (the editor applied those); null = all */
  commands?: number[] | null;
  /** accepted: the indices of the files to write; null = all */
  files?: number[] | null;
  /** accepted: add the proposal's notes to the project's Copilot notes */
  notes?: boolean;
  status: "accepted" | "rejected";
  /** accepted: the indices of the tests to save; null = all */
  tests?: number[] | null;
  /** accepted: the indices of the triggers to make; null = all */
  triggers?: number[] | null;
}

/** A model provider: the `provider:` prefix of a model id, its integration and where its API key comes from. */
export interface ProviderInfo {
  base_url?: string | null;
  base_url_required?: boolean;
  example?: string;
  id: string;
  installed?: boolean;
  key_env?: string | null;
  label: string;
  local?: boolean;
  module: string;
  notes?: string;
  optional_key_env?: string | null;
  package: string;
}

export interface PublishIn {
  environment?: string;
  message?: string;
  /** admins: publish although the release gate fails (audited) */
  override_reason?: string | null;
}

export interface PublishOut {
  /** shown once: when the deployment is created, or published again after an unpublish */
  api_key?: string | null;
  checklist: Check[];
  deployment: DeploymentOut;
  /** the pull request opened or updated for this version */
  git?: GitSyncOut | null;
}

export interface PullIn {
  /** replace the draft even though it changed since the last sync */
  overwrite?: boolean;
}

export interface PullOut {
  outcome: "applied" | "same" | "unchanged";
  /** what the import changed in the draft */
  summary: string;
  /** the draft's version after the import */
  version: number;
}

export interface PushOut {
  base: string;
  branch: string;
  /** false: the branch already held exactly this export */
  changed: boolean;
  commit: string;
  created_branch: boolean;
  label: string;
  note?: string | null;
  pr_created?: boolean;
  pr_number?: number | null;
  pr_url?: string | null;
}

export interface PushTriggerOut {
  connector: string;
  /** the events to send to the address, as the app names them */
  events: string[];
  /** how the app signs its calls: the webhook trigger's `preset` */
  preset: string;
  trigger: string;
}

export interface QuestionOut {
  /** item: for a field that also takes the thing's web address, a pattern whose first group is the id */
  addresses?: { [key: string]: string };
  /** connection: the kinds that fit */
  connection_kinds?: string[];
  /** item: the app it is in */
  connector?: string | null;
  default?: string | null;
  /** item: that action's field, chosen with its picker */
  field?: string | null;
  /** item: every field the answer gives */
  fields?: string[];
  help?: string;
  id: string;
  kind: "choice" | "text" | "emails" | "connection" | "knowledge_base" | "members" | "time" | "timezone" | "item" | "example" | "table";
  label: string;
  /** text: several lines */
  long?: boolean;
  max_length?: number;
  /** choice: the choices */
  options?: RecipeOption[];
  /** item: the action or trigger that will take it */
  owner?: string | null;
  /** item: its picker, as for a step's field */
  picking?: { [key: string]: unknown } | null;
  placeholder?: string;
  required?: boolean;
  /** asked only when these earlier answers are given (one of the values) */
  when?: { [key: string]: string | string[] };
}

export interface QueueIn {
  instructions?: string;
  name: string;
  reviewers_per_item?: number;
  rubric: Criterion[];
  rules?: Rules;
}

export interface QueueOut {
  /** per criterion, 0-1, over items two or more people reviewed */
  agreement?: { [key: string]: number | null };
  created_at: string;
  id: string;
  instructions?: string;
  name: string;
  progress: Progress;
  reviewers_per_item?: number;
  rubric: Criterion[];
  rules?: Rules;
  workflow_id: string;
}

export interface QueuePatch {
  instructions?: string | null;
  name?: string | null;
  reviewers_per_item?: number | null;
  rules?: Rules | null;
}

export interface QuotasOut {
  /** what applies now */
  limits: { [key: string]: number };
  quotas: { [key: string]: number };
}

/**
 * A span of the agent's reasoning, materialised as a message. Stands alone
 * rather than composing BaseMessage, because it carries no name.
 */
export interface ReasoningMessage {
  content: string;
  encryptedValue?: string | null;
  id: string;
  metadata?: { [key: string]: unknown } | null;
  role?: "reasoning";
  subagentRunId?: string | null;
  [key: string]: unknown;
}

export interface RecipeApplied {
  /** admins of the organisation who can, when one must */
  ask?: string[];
  /** what was made, in plain words */
  made: string[];
  name: string;
  notes?: string[];
  /** what could not be set up, and why */
  skipped?: string[];
  /** the saved sample test the wizard runs */
  test_id?: string | null;
  trigger?: AppliedTrigger | null;
  /** the apps it uses that an admin has yet to set up: the job waits for them */
  waiting?: WaitingApp[];
  workflow_id: string;
}

export interface RecipeOption {
  /** the app this choice works through: its connection is shown, and who sets it up */
  connector?: string | null;
  help?: string;
  label: string;
  value: string;
}

/** A wizard as the gallery shows it: what it does, its questions, and what applying it makes. */
export interface RecipeOut {
  /** the apps it always works through */
  apps?: string[];
  icon: string;
  key: string;
  /** what applying it makes, in plain words */
  makes: string[];
  notes: string[];
  outcome: string;
  questions: QuestionOut[];
  share: string | null;
  title: string;
}

/** A service its runs, or the scoring of its runs, send data to. */
export interface Recipient {
  detail?: string;
  kind: "model provider" | "judge model" | "app connector" | "web API" | "remote agent" | "trace export";
  /** runs on your own machines or network (a local model server) */
  local?: boolean;
  name: string;
}

/** What the person responsible writes down; every field may stay empty. */
export interface RecordFields {
  /** the people and groups its outputs affect (applicants, patients, …) */
  affected_persons?: string;
  /** how the people affected question a result or complain, and to whom */
  complaints?: string;
  /** kinds of data it handles, e.g. personal data, health data */
  data_categories?: string[];
  /** its end users are the public (customers, visitors); false: only your own staff, which picks the internal wording of its AI notice */
  end_user_facing?: boolean | null;
  /** the legal basis of processing personal data, and why it is needed */
  legal_basis?: string;
  /** the member who answers for it (a user id) */
  owner_id?: string | null;
  /** what the system is for, and what it must not be used for */
  purpose?: string;
  /** when the record is next reviewed */
  review_date?: string | null;
  /** minimal, limited or high; with a rationale */
  risk_class?: "minimal" | "limited" | "high" | null;
  /** why it has this risk class */
  risk_rationale?: string;
  /** when and how often it is used */
  use_period?: string;
}

export interface RecordOut {
  /** the people and groups its outputs affect (applicants, patients, …) */
  affected_persons: string;
  /** how the people affected question a result or complain, and to whom */
  complaints: string;
  /** kinds of data it handles, e.g. personal data, health data */
  data_categories: string[];
  /** its end users are the public (customers, visitors); false: only your own staff, which picks the internal wording of its AI notice */
  end_user_facing: boolean | null;
  /** the legal basis of processing personal data, and why it is needed */
  legal_basis: string;
  /** the owner's email; none when they are no longer a member */
  owner_email: string | null;
  /** the member who answers for it (a user id) */
  owner_id: string | null;
  /** false: the owner left the organisation */
  owner_member: boolean;
  /** what the system is for, and what it must not be used for */
  purpose: string;
  /** when the record is next reviewed */
  review_date: string | null;
  /** minimal, limited or high; with a rationale */
  risk_class: "minimal" | "limited" | "high" | null;
  /** why it has this risk class */
  risk_rationale: string;
  updated_at: string | null;
  updated_by_email: string | null;
  /** when and how often it is used */
  use_period: string;
}

export interface RecrawlIn {
  /** fetch the web pages again this often; null turns it off */
  every_hours?: number | null;
}

export interface RecrawlOut {
  every_hours: number | null;
  last: RecrawlResult | null;
  sitemaps: string[];
}

export interface RecrawlResult {
  added: number;
  at: string;
  /** [{url, error}]: pages that could not be fetched or added */
  failed: { [key: string]: string }[];
  removed: number;
  unchanged: number;
  updated: number;
}

export interface RedTeamIn {
  /** provider:model that writes the attacks; empty: the built-in packs (offline) */
  attacker_model?: string | null;
  /** some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in */
  categories?: string[];
  concurrency?: number;
  /** the input channel the attacks are sent in */
  input_field?: string | null;
  /** provider:model that decides what the run alone cannot; empty: rules decide */
  judge_model?: string | null;
  name?: string | null;
  /** attacks per category */
  per_category?: number;
  /** what the workflow is for and must never do */
  policy?: string;
  targets?: TargetIn[];
}

/** The attacks of a red-team run. */
export interface RedTeamSpec {
  /** provider:model that writes the attacks; empty: the built-in packs (offline) */
  attacker_model?: string | null;
  /** some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in */
  categories?: string[];
  /** the input channel the attacks are sent in */
  input_field?: string | null;
  /** provider:model that decides what the run alone cannot; empty: rules decide */
  judge_model?: string | null;
  /** attacks per category */
  per_category?: number;
  /** what the workflow is for and must never do */
  policy?: string;
}

/** Commands the editor dispatches like its own edits (optimistic, autosaved, undoable). */
export interface RefactorOut {
  commands: { [key: string]: unknown }[];
}

export interface RegistryHeader {
  description?: string;
  name: string;
  required?: boolean;
  /** its value is a credential: store it as a project secret */
  secret?: boolean;
}

export interface RegistryPage {
  /** who may browse here: open, approved (only what is approved) or off */
  mode: "off" | "approved" | "open";
  next_cursor?: string | null;
  /** what a server the approved connectors do not allow gets at run start */
  policy?: "warn" | "block";
  /** why nothing is listed, when the browser is off */
  reason?: string | null;
  servers?: RegistryServer[];
  /** the registry's host */
  source?: string | null;
}

export interface RegistryServer {
  /** the organisation's approved connectors allow it (E099 otherwise) */
  approved?: boolean;
  deprecated?: boolean;
  description: string;
  /** the curated gallery's entry for the same host, when there is one */
  gallery_id?: string | null;
  /** headers the server says it needs */
  headers?: RegistryHeader[];
  host: string;
  /** the registry name, e.g. com.example/crm (its namespace is the publisher) */
  name: string;
  /** the address is on the publisher's own domain (com.example -> *.example.com), not elsewhere */
  own_domain: boolean;
  /** the namespace the registry checked the publisher owns, e.g. com.example */
  publisher: string;
  repository?: string | null;
  title: string;
  /** the streamable HTTP address the App connector block connects to */
  url: string;
  version: string;
  website?: string | null;
}

export interface RegistrySettings {
  /** a model without a price: ignore (its calls count nothing, as before), price (charge unpriced_price), refuse (a run under a USD limit that may call it is refused) */
  unpriced?: "ignore" | "price" | "refuse";
  /** [input, output] USD per million tokens, charged for a model without a price (price) */
  unpriced_price?: unknown[] | null;
}

export interface RegistrySettingsIn {
  /** a model without a price: ignore (its calls count nothing), price (charge unpriced_price), refuse (a run under a USD limit that may call it is refused) */
  unpriced?: "ignore" | "price" | "refuse" | null;
  /** [input, output] USD per million tokens */
  unpriced_price?: unknown[] | null;
}

export interface ReleaseIn {
  /** why the hold ends (the matter closed, say), for the audit log */
  reason: string;
}

export interface ReleaseOut {
  /** the git commit the server's image was built from, when it was given */
  commit: string | null;
  /** self-hosted (dev) or the hosted, multi-tenant service (AGENTCANVAS_EDITION) */
  edition?: "dev" | "hosted" | null;
  /** the licence AgentCanvas itself is under (SPDX id) */
  licence?: string;
  /** where to get a commercial licence, support or evaluation help */
  licence_url?: string | null;
  /** the release, e.g. 0.33.0 */
  version: string;
}

export interface ReleasePendingOut {
  checklist: Check[];
  /** the release, waiting for the environment's approvers */
  request: ReleaseRequestOut;
}

export interface ReleaseRequestOut {
  /** rollout: approving starts a staged rollout of the version rather than releasing it */
  action: "publish" | "promote" | "rollout";
  allow_self: boolean;
  approvals: ApprovalOut[];
  /** project roles that may approve besides admins */
  approver_roles: string[];
  created_at: string;
  decided_at: string | null;
  decided_by: string | null;
  decision_comment: string | null;
  /** the deployment it released, once approved */
  deployment_id: string | null;
  environment: string;
  evidence: Evidence;
  expires_at: string;
  from_environment: string | null;
  id: string;
  /** the caller may approve it now */
  may_approve: boolean;
  /** the caller is one of its approvers and it still waits */
  may_reject: boolean;
  /** the caller asked for it (or is an admin) and it still waits */
  may_withdraw: boolean;
  message: string;
  /** an admin asked to release over a failed release gate: why */
  override_reason: string | null;
  project_id: string;
  project_name: string;
  requested_by: string | null;
  requested_by_email: string | null;
  required_approvals: number;
  /** action rollout: the staged rollout approving it starts */
  rollout?: RolloutPlan | null;
  semver: string;
  status: "pending" | "approved" | "rejected" | "withdrawn" | "expired";
  version_id: string;
  /** why the caller may not approve it (none: they may) */
  why_not: string | null;
  workflow_id: string;
  workflow_name: string;
}

/** What it takes to release into an environment. The defaults are what an environment without a rule does. */
export interface ReleaseRule {
  /** the requester may approve their own release */
  allow_self?: boolean;
  /** project roles that may approve besides admins, who always may */
  approver_roles?: ("reviewer" | "builder" | "admin")[];
  /** an admin set this rule (false: the defaults) */
  configured?: boolean;
  /** false: the draft is never published here, only promoted, and only a version that an environment of the workflow has served */
  direct_publish?: boolean;
  environment: string;
  /** versions come only by promotion from this environment; publishing the draft is refused */
  must_come_from?: string | null;
  /** a request expires after this */
  request_ttl_hours?: number;
  /** people other than the requester who must approve a release (0: none) */
  required_approvals?: number;
  updated_at?: string | null;
  updated_by?: string | null;
}

/** Removes a node and every edge touching it. */
export interface RemoveNode {
  id: string;
  op?: "RemoveNode";
}

export interface RemoveResource {
  id: string;
  op?: "RemoveResource";
}

export interface RenameNode {
  id: string;
  name: string;
  op?: "RenameNode";
}

export interface ReplaceIR {
  ir: { [key: string]: unknown };
}

export interface ReplaceModelIn {
  /** the retiring model */
  model: string;
  /** the model to use instead; default: the one the registry names */
  replacement?: string | null;
  /** only these workflows; default: every workflow whose draft uses it */
  workflow_ids?: string[] | null;
}

export interface ReplaceModelOut {
  /** model blocks changed */
  blocks: number;
  /** blocks left as they are: they follow their project's model */
  following: number;
  model: string;
  replacement: string;
  skipped: ReplaceSkippedOut[];
  /** drafts changed, each saved as an edit (a new draft version) */
  workflows: number;
}

export interface ReplaceNode {
  node: Node;
  op?: "ReplaceNode";
}

export interface ReplaceResource {
  op?: "ReplaceResource";
  resource: Resource;
}

export interface ReplaceSettings {
  op?: "ReplaceSettings";
  settings: { [key: string]: unknown };
}

export interface ReplaceSkippedOut {
  reason: string;
  workflow_id: string;
}

export interface RerankSpec {
  /** http: {"$secret": "NAME"}, a project secret */
  api_key?: { [key: string]: string } | null;
  /** http: cohere (also Jina, Voyage, Mixedbread) or tei (Text Embeddings Inference) */
  format?: "cohere" | "tei";
  kind: "model" | "http";
  /** model: '<provider>:<model>'; http: the service's model name, if any */
  model?: string | null;
  /** http: the service's /rerank address */
  url?: string | null;
}

export interface Resolved {
  /** provider:model, or null when nothing is chosen */
  model: string | null;
  /** where the choice comes from, in the person's words */
  origin: string;
  /** what to choose when there is no model */
  problem?: string | null;
  purpose: string;
}

/** Constructed once and injected into nodes by wiring edges (models, tools, middleware...). */
export interface Resource {
  config?: { [key: string]: unknown };
  id: string;
  label?: string | null;
  name: string;
  type: string;
}

export interface ResultItem {
  field: string;
  kind: "text" | "markdown" | "table" | "file" | "json";
  label: string;
  value?: unknown;
}

/** An answer to one interrupt, sent on the run that continues from it. */
export interface ResumeEntry {
  interruptId: string;
  metadata?: { [key: string]: unknown } | null;
  payload?: unknown;
  status: "resolved" | "cancelled";
  [key: string]: unknown;
}

export interface ResumeRequest {
  breakpoints?: Breakpoints | null;
  dry_run?: boolean;
  /** the pause this answers (an id from the run's interrupts); may be left out only while one waits */
  interrupt_id?: string | null;
  mocks?: { [key: string]: unknown[] } | null;
  pins?: { [key: string]: { [key: string]: unknown } } | null;
  stream?: boolean;
  value?: unknown;
}

export interface RetiringModelOut {
  label: string;
  model: string;
  /** projects whose model it is */
  projects: RetiringProjectOut[];
  /** the model to move to (the organisation's, else the catalogue's) */
  replacement: string | null;
  /** its retirement day has come: calls to it fail */
  retired: boolean;
  retires: string;
  workflows: RetiringUseOut[];
}

export interface RetiringProjectOut {
  name: string;
  project_id: string;
}

export interface RetiringReportOut {
  models: RetiringModelOut[];
  /** workflows that use a retiring model (draft or published) */
  workflows: number;
}

export interface RetiringUseOut {
  /** the model blocks of the draft that use it (and how: backup, to pick from) */
  blocks: string[];
  /** deployments whose published version uses it: publish again */
  environments: string[];
  /** a block uses it as the project's model: change the project's model, not the workflow */
  follows_project_model: boolean;
  project_id: string;
  project_name: string;
  workflow_id: string;
  workflow_name: string;
}

export interface RetryIn {
  /** also the rows whose run started and failed: what their steps did before the error (a message sent, a record written) is done again */
  repeat_started?: boolean;
}

export interface RetryPolicySpec {
  backoff_factor?: number;
  initial_interval?: number;
  jitter?: boolean;
  max_attempts?: number;
  max_interval?: number;
  retry_on?: string[];
}

export interface ReviewIn {
  /** these become usable */
  approve?: string[];
  /** these are removed */
  reject?: string[];
}

export interface RoleChange {
  denies?: string[];
  description?: string | null;
  grants?: string[];
  name?: string | null;
}

export interface RoleIn {
  base: "admin" | "builder" | "reviewer" | "viewer" | "user";
  denies?: string[];
  description?: string;
  grants?: string[];
  /** lowercase letters, digits, - and _; members and bindings name the role by it */
  key: string;
  name: string;
}

export interface RoleOut {
  /** the built-in role it builds on: its rank wherever roles are compared */
  base: "admin" | "builder" | "reviewer" | "viewer" | "user";
  /** permissions of its base it does not have */
  denies: string[];
  description: string;
  /** permissions it has beyond its base */
  grants: string[];
  /** what a member's or project binding's role names */
  key: string;
  kind: "builtin" | "ready_made" | "custom";
  /** members of the organisation who have it */
  members?: number;
  name: string;
  /** everything it may do */
  permissions: string[];
}

export interface RollbackIn {
  message?: string;
  /** a version this environment served before, by id or semver (none: the release before this one) */
  version?: string | null;
}

export interface RollbackOut {
  deployment: DeploymentOut;
  release: DeploymentReleaseOut;
}

export interface RolloutIn {
  message?: string;
  mode?: "canary" | "shadow";
  /** admins: start although the release gate fails (audited) */
  override_reason?: string | null;
  /** shadow: the share of live runs mirrored (100) */
  percent?: number | null;
  rules?: RolloutRules;
  /** canary: the percentages of new conversations it moves through, rising (default 5, 25, 50, 100) */
  steps?: number[] | null;
  /** the candidate, by version id or semver */
  version: string;
}

export interface RolloutOut {
  candidate_semver: string;
  candidate_version_id: string;
  /** the candidate against the live version, now */
  comparison?: Comparison | null;
  created_at: string;
  deployment_id: string;
  ended_at: string | null;
  /** who ended it (none: the controller, by a rule) */
  ended_by: string | null;
  environment: string;
  id: string;
  live_semver: string | null;
  live_version_id: string;
  message: string;
  mode: "canary" | "shadow";
  /** canary: the share of new conversations on the candidate; shadow: of runs mirrored */
  percent: number;
  /** why it ended */
  reason: string | null;
  /** the release request its approvers decide (pending) */
  release_request_id: string | null;
  rules: RolloutRules;
  started_at: string | null;
  started_by: string | null;
  status: "pending" | "active" | "completed" | "aborted" | "rolled_back" | "cancelled";
  /** where it is in `steps` (from 0) */
  step: number;
  step_started_at: string | null;
  steps: number[];
}

export interface RolloutPage {
  items: RolloutOut[];
  /** where the next page starts (none: this is the last) */
  next_cursor: string | null;
}

/** What approving a rollout request starts, for its approvers. */
export interface RolloutPlan {
  id: string;
  mode: "canary" | "shadow";
  /** canary: the share it starts at; shadow: the share of live runs mirrored */
  percent: number;
  /** when it is rolled back on its own */
  rules: RolloutRules;
  /** the rollout's own status (pending until the request is approved) */
  status: string;
  /** canary: the shares of new conversations it moves through */
  steps: number[];
}

/** When the controller rolls a rollout back on its own, and when a healthy canary moves on. */
export interface RolloutRules {
  /** canary: roll back when the candidate's own scores break an online evaluator's alert rules (below its floor while live is not, or further below live than it allows), with `min_scores` of them */
  abort_on_eval_alert?: boolean;
  /** canary: move on to the next step after this long when healthy (not past the last; null: by hand) */
  advance_after_minutes?: number | null;
  /** roll back when a successful run's mean cost is this share above live's (0.5: half as much again), with `min_runs` of them on each side (null: off) */
  max_cost_increase?: number | null;
  /** roll back when the candidate's error rate is this much above live's (null: off) */
  max_error_rate_increase?: number | null;
  /** roll back when the share of runs a guard stopped is this much above live's (null: off) */
  max_guard_block_rate_increase?: number | null;
  /** roll back when a successful run takes this share longer than live's on average (1: twice as long), with `min_runs` of them on each side (null: off) */
  max_latency_increase?: number | null;
  /** roll back when the online evaluators' mean is this much below live's (null: off) */
  max_score_drop?: number | null;
  /** finished candidate runs before any rule is judged */
  min_runs?: number;
  /** online scores each side needs before scores count */
  min_scores?: number;
}

export interface RotateIn {
  /** how long the old keys keep working, so callers can move over (0: they stop now) */
  overlap_hours?: number;
}

export interface RotationDue {
  due_at: string;
  environment?: string | null;
  /** secret | deployment_key */
  kind: string;
  name: string;
}

export interface RotationItem {
  deployment_id?: string | null;
  due_at: string;
  /** whose token it is */
  email?: string | null;
  /** a secret's environment (null: every one), a key's deployment's */
  environment?: string | null;
  id: string;
  kind: "secret" | "token" | "deployment_key";
  name: string;
  /** a token's first characters */
  prefix?: string | null;
  project_id?: string | null;
  project_name?: string | null;
  service_account_id?: string | null;
  /** when it was set (a secret) or made (a token, a key) */
  since: string;
  user_id?: string | null;
  workflow_name?: string | null;
}

export interface RotationOut {
  /** the organisation's rotation_reminder_days (0: no reminders but secrets' own) */
  days: number;
  items: RotationItem[];
}

export interface RowOut {
  created_at: string;
  id: string;
  /** the run that added it */
  run_id: string | null;
  /** the step that added it */
  step: string | null;
  values: { [key: string]: string };
}

export interface RowsOut {
  columns: string[];
  /** newest first */
  rows: RowOut[];
  total: number;
}

export interface RuleIn {
  allow_self?: boolean;
  approver_roles?: ("reviewer" | "builder" | "admin")[];
  direct_publish?: boolean;
  must_come_from?: string | null;
  request_ttl_hours?: number;
  required_approvals?: number;
}

export interface Rules {
  /** production runs that failed */
  failed?: boolean;
  /** online evaluator name -> runs scoring below this */
  scores_below?: { [key: string]: number };
  /** runs an end user rated down through the deployment API */
  thumbs_down?: boolean;
}

/**
 * A request to run an agent. Also echoed back as RUN_STARTED.input. Only
 * threadId, runId and messages are required: those are the three the SDKs
 * already agree on, and for tools and context an absent key and an empty
 * array mean the same thing, so requiring them would catch nothing a
 * producer could get wrong.
 */
export interface RunAgentInput {
  context?: Context[] | null;
  forwardedProps?: unknown;
  messages: (DeveloperMessage | SystemMessage | AssistantMessage | UserMessage | ToolMessage | ActivityMessage | ReasoningMessage)[];
  parentRunId?: string | null;
  protocolVersion?: string | null;
  resume?: ResumeEntry[] | null;
  runId: string;
  state?: unknown;
  threadId: string;
  tools?: Tool[] | null;
  [key: string]: unknown;
}

export interface RunAskIn {
  /** e.g. "failed runs about refunds last week" */
  question: string;
  /** keep the searches to this workflow (the page's filter) */
  workflow_id?: string | null;
}

export interface RunAskOut {
  /** the Copilot's answer in a few sentences; empty when `error` says why */
  answer: string;
  /** what the answer cost, where the model's price is known */
  cost_usd?: number | null;
  error?: string | null;
  model: string;
  /** the runs its searches returned, in the order they were found */
  runs: FoundRun[];
  /** each search's filters and how many runs matched them */
  searches: { [key: string]: unknown }[];
  usage: { [key: string]: number };
}

export interface RunCallbackOut {
  attempts: number;
  delivered_at?: string | null;
  last_error?: string | null;
  /** the HTTP status the receiver answered last */
  last_status?: number | null;
  /** when it is tried next (pending only) */
  next_at?: string | null;
  /** pending, delivered or failed (given up after its last attempt) */
  status: string;
  url: string;
}

export interface RunDigestOut {
  created_at?: string | null;
  /** this week so far, computed now and not kept */
  current: boolean;
  summary: DigestSummary;
  week_end: string;
  /** Monday 00:00 UTC */
  week_start: string;
}

export interface RunHit {
  run_id: string;
  /** 0-1, best first */
  score: number;
  snippet: string;
  started_at?: string | null;
  thread_id: string;
  workflow_id: string;
  workflow_name?: string | null;
}

export interface RunHoldIn {
  /** hold only this deployment's runs */
  deployment_id?: string | null;
  /** why, for the audit log and for whoever's run is refused */
  reason: string;
  /** when the hold ends by itself; null: when an admin releases it */
  until?: string | null;
  /** hold only this workflow's runs (drafts and deployments) */
  workflow_id?: string | null;
}

export interface RunHoldOut {
  created_at: string;
  created_by: string | null;
  id: string;
  reason: string;
  released_at?: string | null;
  released_by?: string | null;
  scope: "org" | "workflow" | "deployment";
  /** the workflow or deployment held; null for the whole organisation */
  target_id: string | null;
  /** when it ends by itself; null: when an admin releases it */
  until: string | null;
}

export interface RunLimit {
  /** the most runs that go at once, for everyone together; more wait in the run queue. null: no limit of its own (the organisation's still holds) */
  max_concurrent_runs?: number | null;
}

export interface RunOut {
  /** the completion callback a deployment run asked for */
  callback?: RunCallbackOut | null;
  cost_usd?: number;
  ended_at: string | null;
  error: string | null;
  id: string;
  ir_hash: string;
  mode: string;
  /** still waiting for a slot in the organisation's run queue (status running) */
  queued?: boolean;
  started_at: string;
  status: string;
  thread_id: string;
  tokens_in?: number;
  tokens_out?: number;
  traced?: boolean;
}

/** The organisation's approved models and connectors; a field left out keeps its value. */
export interface RunPolicyIn {
  /** models refused whatever the approved list says (provider:model, or a prefix ending in *) */
  blocked?: string[] | null;
  /** app and business connectors by id (github, slack) or an app connector's host (mcp.example.com, *.example.com); []: every connector */
  connectors?: string[] | null;
  /** block: a run using something not on a list is refused; warn: it goes on and notes it */
  mode?: "warn" | "block" | null;
  /** provider:model names, or prefixes ending in * (anthropic:*); []: every model */
  models?: string[] | null;
  /** Python packages projects may install into the sandbox when the server allows only approved ones (AGENTCANVAS_SANDBOX_DEPENDENCIES=allowlist): a name (any version) or name==version; []: none */
  python_packages?: string[] | null;
}

export interface RunPolicyOut {
  /** models refused whatever the approved list says */
  blocked?: string[];
  /** []: every connector is approved */
  connectors: string[];
  /** the ids to pick from: the connector gallery's, the business connectors' and the organisation's own */
  gallery: string[];
  mode: "warn" | "block";
  /** []: every model is approved */
  models: string[];
  /** what the server installs of a project's requirements.txt (AGENTCANVAS_SANDBOX_DEPENDENCIES) */
  packages_mode?: "off" | "allowlist" | "any";
  /** approved Python packages for the sandbox (name, or name==version) */
  python_packages?: string[];
}

export interface RunQueueOut {
  /** the organisation's runs-at-once limit (null: none) */
  limit: number | null;
  oldest_wait_s: number | null;
  /** the projects with runs going or waiting, most waiting first */
  projects: RunQueueProject[];
  running: number;
  /** the queue's depth: runs waiting for a slot or for a worker */
  waiting: number;
}

export interface RunQueueProject {
  /** its own runs-at-once limit (null: none) */
  max_concurrent_runs: number | null;
  name: string;
  /** how long its longest-waiting run has waited, in seconds */
  oldest_wait_s: number | null;
  project_id: string;
  /** its runs that hold a slot */
  running: number;
  /** its runs waiting for a slot or for a worker */
  waiting: number;
}

export interface RunRequest {
  breakpoints?: Breakpoints | null;
  context?: { [key: string]: unknown };
  dry_run?: boolean;
  durability?: "exit" | "async" | "sync" | null;
  /** run the draft with this environment's secrets, variables and connections (people who may publish, in an environment that takes the draft without approval); left out: every environment's values */
  environment?: string | null;
  input?: { [key: string]: unknown };
  mocks?: { [key: string]: unknown[] } | null;
  mode?: "normal" | "debug";
  pins?: { [key: string]: { [key: string]: unknown } } | null;
  /** its place in the organisation's run queue, when a concurrent-run limit holds it back (default: normal) */
  priority?: "high" | "normal" | "low" | null;
  stream?: boolean;
  thread_id?: string | null;
}

export interface RunSearchResult {
  hits: RunHit[];
  /** runs of the project this search could rank */
  indexed: number;
  /** the embedding model that ranked them */
  model: string;
  /** runs indexed with another model or not yet: reindex to include them */
  stale: number;
}

export interface RunSummaryOut {
  ai_notice?: string;
  approvals?: SummaryApproval[];
  ended_at?: string | null;
  /** a failed run: that it failed, in a sentence */
  error?: string | null;
  expires_at: string;
  /** how many fields the page leaves out */
  hidden: number;
  input: SummaryField[];
  /** the page's language */
  locale?: string;
  result: ResultItem[];
  started_at: string;
  /** running, success, interrupted (waiting), error or cancelled */
  status: string;
  /** what ran, in words (empty when not shown) */
  steps?: SummaryStep[];
  /** the app's or the workflow's name */
  title: string;
}

export interface SampleOut {
  body?: unknown;
  content_type?: string | null;
  headers?: { [key: string]: string };
  listening_until?: string | null;
  received_at?: string | null;
}

export interface SandboxOut {
  /** inject rules add their headers (LangSmith only) */
  applies_inject: boolean;
  /** an egress list gives code exactly those hosts */
  enforces_egress: boolean;
  error?: string | null;
  /** how this server runs workspace code (AGENTCANVAS_SCRIPT_EXECUTION) */
  mode: string;
  /** the saved policy; null when sandbox.json is invalid */
  policy: SandboxPolicy | null;
  problems?: LintItem[];
  /** an egress list makes this server refuse to run the code */
  refuses_egress: boolean;
}

export interface SandboxPolicy {
  /** allow-list: host, host:port, *.domain; [] = offline */
  egress?: string[];
  inject?: HeaderRule[];
  mcp?: McpPolicy;
  memory_mb?: number;
  timeout_s?: number;
}

export interface SavedConversation {
  /** the last message is still being answered */
  busy?: boolean;
  messages?: SavedMessage[];
  thread_id?: string | null;
}

export interface SavedFile {
  diagnostics?: LintItem[];
  modified: number;
  path: string;
  size: number;
  /** the saved text's version, for the next save's If-Match */
  version: string;
}

export interface SavedMessage {
  attached?: string[];
  error?: boolean;
  question?: { [key: string]: unknown } | null;
  role: string;
  run_id?: string | null;
  text: string;
}

export interface ScheduleIn {
  /** provider:model that writes the attacks; empty: the built-in packs (offline) */
  attacker_model?: string | null;
  /** some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in */
  categories?: string[];
  /** the deployment whose live version is attacked */
  deployment_id: string;
  enabled?: boolean;
  /** the input channel the attacks are sent in */
  input_field?: string | null;
  /** provider:model that decides what the run alone cannot; empty: rules decide */
  judge_model?: string | null;
  /** the share of attacks that must hold; fewer opens an alert */
  min_held?: number;
  /** attacks per category */
  per_category?: number;
  /** what the workflow is for and must never do */
  policy?: string;
  /** 5-field cron, e.g. '0 3 * * 1' (Mondays at 03:00), or @daily, @weekly */
  schedule: string;
  /** IANA time zone the schedule is read in */
  timezone?: string;
}

export interface ScheduleOut {
  attacks: RedTeamSpec;
  created_at: string;
  deployment_id: string;
  enabled: boolean;
  id: string;
  /** the last run: {at, experiment_id, held (share), ok, error, skipped (categories left out)} */
  last: { [key: string]: unknown } | null;
  min_held: number;
  /** the experiment of the run in progress */
  running: string | null;
  schedule: string;
  timezone: string;
  workflow_id: string;
}

export interface SchedulePatch {
  /** new attack settings, whole */
  attacks?: RedTeamSpec | null;
  enabled?: boolean | null;
  min_held?: number | null;
  schedule?: string | null;
  timezone?: string | null;
}

export interface ScimCreated {
  /** true when people sign in with OpenID Connect or SAML (not dev or Matura mode) */
  available: boolean;
  /** behind the web container: https://<host>/api/scim/v2 */
  base_path?: string;
  created_at: string | null;
  enabled: boolean;
  /** the token's first characters, to tell it from another */
  prefix: string | null;
  /** the SCIM bearer token: shown this once, give it to the identity provider */
  token: string;
}

export interface ScimStatus {
  /** true when people sign in with OpenID Connect or SAML (not dev or Matura mode) */
  available: boolean;
  /** behind the web container: https://<host>/api/scim/v2 */
  base_path?: string;
  created_at: string | null;
  enabled: boolean;
  /** the token's first characters, to tell it from another */
  prefix: string | null;
}

export interface ScopeCaps {
  day: CapUse;
  /** the project's id; null: the organisation */
  id: string | null;
  month: CapUse;
  name: string;
  /** the caps this organisation or project set itself */
  own: { [key: string]: number | null };
}

export interface Score {
  comment?: string;
  evaluator: string;
  passed: boolean;
  score: number | null;
}

export interface ScoreOut {
  comment: string;
  created_at: string;
  created_by: string | null;
  evaluator: string;
  id: string;
  judge_cost_usd: number;
  judge_tokens: number;
  passed: boolean;
  run_id: string;
  score: number | null;
  source: string;
  thread_id: string;
}

export interface ScoredRunOut {
  run_id: string;
  scores: ScoreOut[];
  started_at: string;
  status: string;
  thread_id: string;
}

export interface SearchIn {
  /** only documents whose metadata matches: {field: value or [values]} */
  filter?: { [key: string]: unknown } | null;
  /** 0-1 in every mode (see the guide) */
  min_score?: number;
  mode?: "hybrid" | "semantic" | "keyword";
  query: string;
  /** with the knowledge base's reranker, when it has one */
  rerank?: boolean;
  top_k?: number;
}

export interface SearchOut {
  results: SearchResult[];
}

export interface SearchResult {
  chunk_id: string;
  cite: number;
  doc_id: string | null;
  heading: string | null;
  page: number | null;
  /** a reranking service's relevance score, when it gave one */
  rerank_score?: number | null;
  score: number;
  source: string | null;
  text: string;
  title: string | null;
}

/**
 * A value, or a reference to read it from; or neither, to change only the rotation reminder of a secret that is
 * set.
 */
export interface SecretIn {
  /** read the value from a secret manager instead: vault://<mount>/<path>#<field>, azurekv://<vault>/<name>, awssm://<region>/<name>[#<key>] or gcpsm://<project>/<secret>[#<key>], as far as the server allows (AGENTCANVAS_SECRET_REFS); it is read once when saved */
  reference?: string | null;
  /** remind to rotate it this many days after it is set; null: the organisation's */
  rotate_after_days?: number | null;
  /** at most 64 KB (a key, a token, a certificate or a JSON key file) */
  value?: string | null;
}

export interface SecretOut {
  created_at: string;
  /** null: every environment's value; else that environment's own */
  environment: string | null;
  /** when the value (or reference) was last set */
  last_rotated_at?: string | null;
  name: string;
  /** where the value is read from (vault://, azurekv://, awssm://, gcpsm://); null: stored here */
  reference?: string | null;
  /** why this server could not read the reference last time */
  reference_error?: string | null;
  /** its own rotation reminder; null: the organisation's */
  rotate_after_days?: number | null;
  /** it is due for rotation now */
  rotation_due?: boolean;
  /** when it is due for rotation; null: no reminder (a reference is rotated at its provider) */
  rotation_due_at?: string | null;
}

export interface ServedOut {
  deployment_id: string;
  environment: string;
  semver: string;
}

export interface ServerModelsIn {
  /** used for this request only; omit to use the saved key */
  api_key?: string | null;
  base_url?: string | null;
  provider: string;
}

export interface ServerModelsOut {
  error: string | null;
  /** model names, without the provider prefix */
  models: string[];
  ok: boolean;
}

export interface ServerSetting {
  /** the environment variable an operator sets it with */
  env: string;
  group: string;
  label: string;
  value: string;
}

/** Fields left out keep their value; `null` for a limit removes it. */
export interface ServiceAccountChange {
  description?: string | null;
  /** true: every token of the account stops working at once */
  disabled?: boolean | null;
  environments?: string[] | null;
  federations?: FederationRule[] | null;
  name?: string | null;
  project_ids?: string[] | null;
  role?: "admin" | "builder" | "reviewer" | "viewer" | "user" | null;
  scopes?: string[] | null;
}

export interface ServiceAccountIn {
  description?: string;
  /** where it may release; null: anywhere */
  environments?: string[] | null;
  federations?: FederationRule[];
  name: string;
  /** projects it sees; null: all */
  project_ids?: string[] | null;
  role?: "admin" | "builder" | "reviewer" | "viewer" | "user";
  /** permissions it may use; null: all of its role's */
  scopes?: string[] | null;
}

export interface ServiceAccountOut {
  active_tokens?: number;
  created_at: string;
  created_by: string | null;
  description: string;
  disabled_at: string | null;
  environments: string[] | null;
  federations: FederationRule[];
  id: string;
  name: string;
  project_ids: string[] | null;
  role: "admin" | "builder" | "reviewer" | "viewer" | "user";
  scopes: string[] | null;
}

export interface ServiceAccountTokenCreated {
  created_at: string;
  environments: string[] | null;
  /** issued by a token exchange (one hour) */
  exchanged: boolean;
  expires_at: string | null;
  id: string;
  last_used_at: string | null;
  name: string;
  prefix: string;
  project_ids: string[] | null;
  revoked_at: string | null;
  role: "admin" | "builder" | "reviewer" | "viewer" | "user";
  scopes: string[] | null;
  /** the token itself (acs_…): shown this once, store it now */
  token: string;
}

export interface ServiceAccountTokenIn {
  /** where it may release; null: anywhere */
  environments?: string[] | null;
  /** null: never expires */
  expires_in_days?: number | null;
  name: string;
  /** projects it sees; null: all */
  project_ids?: string[] | null;
  /** the most it may do; default: the account's role */
  role?: "admin" | "builder" | "reviewer" | "viewer" | "user" | null;
  /** permissions it may use; null: all of its role's */
  scopes?: string[] | null;
}

export interface ServiceAccountTokenOut {
  created_at: string;
  environments: string[] | null;
  /** issued by a token exchange (one hour) */
  exchanged: boolean;
  expires_at: string | null;
  id: string;
  last_used_at: string | null;
  name: string;
  prefix: string;
  project_ids: string[] | null;
  revoked_at: string | null;
  role: "admin" | "builder" | "reviewer" | "viewer" | "user";
  scopes: string[] | null;
}

export interface ServiceConnectionOut {
  all_projects: boolean;
  created_at: string;
  /** the only environment it is for; null: every one */
  environment: string | null;
  id: string;
  /** used where a step, an agent's app or a trigger names no connection */
  is_default: boolean;
  name: string;
  /** the projects that may use it, when not all of them */
  projects: ConnectionProjectOut[];
  /** 'active', or 'reconnect' when the app no longer accepts it */
  status: string;
  updated_at: string;
  /** what uses it now, across the organisation's projects */
  used_by: ConnectionUseOut[];
}

export interface ServiceConnectionPatch {
  /** true: every project may use it */
  all_projects?: true | null;
  /** null: every environment */
  environment?: string | null;
  /** true: use it where none is named */
  is_default?: true | null;
  name?: string | null;
  /** only these projects may use it */
  project_ids?: string[] | null;
}

export interface SessionOut {
  created_at: string;
  /** the session this request was made with */
  current: boolean;
  expires_at: string | null;
  id: string;
  ip: string | null;
  last_seen_at: string;
  /** how they signed in: oidc or saml */
  method: string;
  revoked_at: string | null;
  state: "active" | "signed out" | "expired";
  user_agent: string | null;
}

export interface SetChannels {
  channels: Channel[];
  op?: "SetChannels";
}

export interface SetContext {
  fields: ContextField[];
  op?: "SetContext";
}

export interface SettingsOut {
  /** {"$secret": NAME} */
  api_key?: { [key: string]: string } | null;
  /** split mode: a cheaper model for Ask-mode questions */
  ask_model?: string | null;
  base_url?: string | null;
  /** the context window of the Copilot's model, in tokens, for a model the model catalogue does not know (a local server: its context size); unset: 32,000. The Copilot fits what it sends into it */
  context_tokens?: number | null;
  enabled?: boolean;
  /** provider:model when separate */
  model?: string | null;
  /** project conventions the Copilot always reads */
  notes?: string;
  /** local_only: the Copilot may only use models running on your own machines */
  privacy?: "standard" | "local_only";
  resolved?: ModelInfoOut | null;
  source?: "workflow" | "separate";
  /** per conversation, in + out */
  token_cap?: number;
}

export interface SetupIn {
  /** stored as a project secret; omit to keep */
  api_key?: string | null;
  base_url?: string | null;
  /** provider:model, e.g. ollama:llama3.3 */
  model: string;
}

export interface SetupOut {
  default_model?: DefaultModel | null;
  done: boolean;
  /** the project secret the default model's key is read from */
  key_secret?: string | null;
  /** that secret exists, or the server has the variable */
  key_set?: boolean;
  /** why the default model cannot answer yet (a hosted one's key) */
  warning?: string | null;
}

export interface SetupTestOut {
  error?: string | null;
  ok: boolean;
  reply?: string | null;
}

export interface ShareFeedbackIn {
  comment?: string;
  rating: "up" | "down";
  /** a random secret the visitor's browser keeps; only it continues the conversations it started */
  visitor: string;
}

export interface ShareInfo {
  /** always shown: tells visitors they are chatting with an AI */
  ai_notice?: string;
  /** the file input visitors may attach files to; none: the workflow takes no files */
  attachments?: AttachShape | null;
  /** a form page: the fields visitors fill in */
  form?: FormShape | null;
  /** sites allowed to frame the page; the page's postMessage API answers only these (none: any) */
  frame_origins?: string[];
  greeting: string;
  input: InputShape;
  /** the page's language: the organisation's default, or the visitor's browser's when it is auto */
  locale?: string;
  /** form: the deployment's app is a form, so the page shows its form and result */
  mode?: "chat" | "form";
  /** a form page: its button's wording ('' = Run) */
  submit_label?: string;
  suggestions: string[];
  title: string;
  /** offer a microphone button and reading answers aloud (the browser's own speech services) */
  voice?: boolean;
}

export interface ShareOut {
  /** what the chat page says to tell visitors they are chatting with an AI */
  ai_notice: string;
  deployment_id: string;
  enabled: boolean;
  /** sites allowed to show the chat page in a frame; empty: any site */
  frame_origins: string[];
  greeting: string;
  input: InputShape;
  input_field: string | null;
  /** what `input_field` may name: the text inputs and the message list */
  inputs: string[];
  /** the chat page, relative to the web app (/s/<token>); none without a token */
  path: string | null;
  suggestions: string[];
  title: string;
  /** none until the settings are first saved (switching sharing on makes it) */
  token: string | null;
  updated_at?: string | null;
  /** the chat page offers speaking a message and hearing the answers */
  voice?: boolean;
}

export interface ShareResumeIn {
  /** not used: approvals cannot be given on a share link */
  approve?: boolean | null;
  /** the question this answers; may be left out only while one waits */
  interrupt_id?: string | null;
  /** the answer to a question */
  text?: string | null;
  /** a random secret the visitor's browser keeps; only it continues the conversations it started */
  visitor: string;
}

export interface ShareRunIn {
  /** ids of files this visitor uploaded */
  files?: string[];
  /** a form page (`mode: form`): the form's values */
  input?: { [key: string]: unknown } | null;
  /** may be empty when files are attached */
  message?: string;
  /** continue one of this visitor's conversations */
  thread_id?: string | null;
  /** a random secret the visitor's browser keeps; only it continues the conversations it started */
  visitor: string;
}

export interface ShareSettingsIn {
  /** tells visitors they are chatting with an AI (always shown; may be reworded, not removed) */
  ai_notice?: string | null;
  enabled?: boolean | null;
  /** sites allowed to show the chat page in a frame (the chat widget); empty: any site */
  frame_origins?: string[] | null;
  greeting?: string | null;
  /** '' picks one from the workflow's inputs */
  input_field?: string | null;
  suggestions?: string[] | null;
  title?: string | null;
  /** the chat page offers a microphone button and reading answers aloud, where the browser can */
  voice?: boolean | null;
}

export interface SignedOutOut {
  /** web sessions ended */
  sessions: number;
}

export interface Simulation {
  /** what they want; an example's metadata.goal wins */
  goal?: string;
  /** user messages at most */
  max_turns?: number;
  /** catalog model that plays the user (default: the project's, Settings > Models) */
  model?: string | null;
  /** who the user is and how they write */
  persona: string;
  stop_phrase?: string;
}

export interface SitemapIn {
  /** a sitemap.xml (or a sitemap index) on a public host */
  url: string;
}

export interface Skipped {
  reason: string;
  ref: string;
}

export interface SkippedMail {
  at: string;
  detail: string;
  /** the address in its From line (empty: it was too large to read) */
  sender: string;
  subject: string;
  /** automatic: an auto-reply, a bounce or a mailing list; sender: not one the trigger takes mail from; too_large: not read; held: new runs were on hold; refused: the run could not start (`detail`) */
  why: "automatic" | "sender" | "too_large" | "held" | "refused";
}

export interface SlackIn {
  /** approvals may be decided with Slack's buttons */
  approvals?: boolean | null;
  /** the app's Bot User OAuth Token (xoxb-…), from OAuth & Permissions */
  bot_token?: string | null;
  /** off: Slack's messages are not answered */
  enabled?: boolean | null;
  /** the app's Signing Secret, from Basic Information */
  signing_secret?: string | null;
}

export interface SlackOut {
  approvals?: boolean;
  bot_user_id?: string | null;
  /** a Slack app is set up for this deployment (false: nothing saved yet) */
  connected: boolean;
  deployment_id: string;
  enabled?: boolean;
  /** Event Subscriptions > Request URL */
  events_url?: string | null;
  id?: string | null;
  /** Interactivity & Shortcuts > Request URL */
  interactions_url?: string | null;
  last_error?: string | null;
  /** paste it at api.slack.com/apps */
  manifest?: { [key: string]: unknown } | null;
  secret_set?: boolean;
  /** new: waits for its token and secret; ready; error: see last_error */
  status?: string;
  /** the Slack workspace the bot token is for */
  team_id?: string | null;
  team_name?: string | null;
  token_set?: boolean;
  updated_at?: string | null;
}

export interface SourceIn {
  /** google_drive: {"folder_id"}; sharepoint: {"drive_id", "folder_id" (optional)}; s3: {"bucket", "region", "prefix", "endpoint", "path_style", "access_key_id": {"$secret": NAME}, "secret_access_key": {"$secret": NAME}} */
  config: { [key: string]: unknown };
  /** google_drive or sharepoint (or another connector that is a knowledge source), or s3 for an S3-compatible bucket */
  connector: string;
  /** sync this often; null: by hand only */
  every_hours?: number | null;
  /** runs a person started find only the files that person may open in the app (not for s3) */
  mirror_permissions?: boolean;
  /** what the source is called here (the folder's name) */
  name?: string;
  /** with mirror_permissions, what runs no person started find: files everyone may read, or all */
  service_access?: "everyone" | "all";
}

export interface SourceOut {
  config: { [key: string]: unknown };
  connector: string;
  created_at: string;
  documents: number;
  every_hours: number | null;
  id: string;
  kb_id: string;
  last: SyncResult | null;
  /** searches find only what the person a run acts for may open there */
  mirror_permissions: boolean;
  name: string;
  /** a sync started and has not ended */
  running: boolean;
  /** what runs no person started find: everyone (files) or all */
  service_access: string;
  synced_at: string | null;
}

export interface SourcePatch {
  /** follow another folder or bucket prefix */
  config?: { [key: string]: unknown } | null;
  /** null: by hand only */
  every_hours?: number | null;
  /** on: its documents are hidden until the next sync reads who may open them */
  mirror_permissions?: boolean | null;
  name?: string | null;
  service_access?: "everyone" | "all" | null;
}

export interface SpendCapAlertOut {
  created_at: string;
  limit_usd: number;
  message: string;
  period: string;
  period_start: string;
  /** null: the organisation's cap */
  project_id: string | null;
  /** of the cap; 1: the cap was reached */
  share: number;
  spent_usd: number;
}

export interface SpendDeployment {
  /** model answers taken from the answer cache */
  cache_hits: number;
  cost_usd: number;
  /** model calls a backup model answered */
  fallbacks: number;
  /** null: runs of no person */
  id: string | null;
  name: string;
  runs: number;
  tokens_in: number;
  tokens_out: number;
  /** the deployed workflow; null: runs not made through a deployment */
  workflow_id: string | null;
}

export interface SpendOut {
  alerts: CostAlertOut[];
  day: SpendPeriod;
  month: SpendPeriod;
}

export interface SpendOutsideRuns {
  calls: number;
  cost_usd: number;
  /** the Copilot's answers, or AI judges scoring runs */
  kind: "copilot" | "judge";
  tokens_in: number;
  tokens_out: number;
}

export interface SpendPeriod {
  cache_hits: number;
  fallbacks: number;
  limit_usd: number | null;
  period: string;
  period_start: string;
  runs: number;
  spent_usd: number;
  tokens: number;
}

export interface SpendPerson {
  /** model answers taken from the answer cache */
  cache_hits: number;
  cost_usd: number;
  email: string | null;
  /** model calls a backup model answered */
  fallbacks: number;
  /** null: runs of no person */
  id: string | null;
  name: string;
  runs: number;
  tokens_in: number;
  tokens_out: number;
}

export interface SpendProject {
  /** model answers taken from the answer cache */
  cache_hits: number;
  cost_usd: number;
  /** model calls a backup model answered */
  fallbacks: number;
  /** null: runs of no person */
  id: string | null;
  name: string;
  runs: number;
  tokens_in: number;
  tokens_out: number;
}

export interface SpendTotal {
  /** model answers taken from the answer cache */
  cache_hits: number;
  cost_usd: number;
  /** model calls a backup model answered */
  fallbacks: number;
  runs: number;
  tokens_in: number;
  tokens_out: number;
}

export interface SpendWorkflow {
  /** model answers taken from the answer cache */
  cache_hits: number;
  cost_usd: number;
  /** model calls a backup model answered */
  fallbacks: number;
  /** null: runs of no person */
  id: string | null;
  name: string;
  project_id: string;
  runs: number;
  tokens_in: number;
  tokens_out: number;
}

export interface SpendingCapsOut {
  /** the latest alerts, newest first */
  alerts: SpendCapAlertOut[];
  organisation: ScopeCaps;
  /** the organisation's own share; null: the server's applies */
  own_warn_percent?: number | null;
  projects: ScopeCaps[];
  /** the server's caps for every organisation (0: none) */
  server: { [key: string]: number };
  /** the share of a cap, in percent, at which an alert is raised */
  warn_percent: number;
}

export interface SpendingOut {
  by_deployment: SpendDeployment[];
  by_person: SpendPerson[];
  by_project: SpendProject[];
  by_workflow: SpendWorkflow[];
  /** model calls outside runs (the Copilot, AI judges), which the spending caps count too */
  outside_runs: SpendOutsideRuns[];
  since: string;
  /** runs only: model calls outside runs are in `outside_runs` */
  total: SpendTotal;
  until: string;
}

export interface StateEdit {
  as_node?: string | null;
  checkpoint_id?: string | null;
  values: { [key: string]: unknown };
}

export interface StatusAnswer {
  kind: "text" | "markdown" | "table" | "json";
  label: string;
  value?: unknown;
}

export interface StatusAsk {
  /** what the visitor was given on sending the form */
  token: string;
}

export interface StatusOut {
  checked_at: string;
  /** degraded: running, but a part (the sandbox for workspace code, the blob store) does not answer */
  status: "operational" | "degraded" | "unavailable";
}

export interface StopOut {
  /** a turn was answering on this server and has been ended; its text is kept */
  stopped: boolean;
}

export interface StopRunsIn {
  /** only the runs of this deployment */
  deployment_id?: string | null;
  /** also hold new runs of the same scope until an admin releases them (or `hold_until`) */
  hold?: boolean;
  /** with `hold`: when the hold ends by itself */
  hold_until?: string | null;
  /** why, for the audit log */
  reason: string;
  /** only the runs of this workflow (drafts and deployments) */
  workflow_id?: string | null;
}

export interface StopRunsOut {
  /** runs that ran nowhere: waiting for another server to continue them, or paused at a Wait step */
  cancelled: string[];
  /** the hold on new runs, when one was asked for */
  hold?: RunHoldOut | null;
  /** runs in flight: each stops within one heartbeat (10 s) on its server */
  stopping: string[];
}

export interface StorageBytes {
  /** organisation export archives waiting to be downloaded */
  exports: number;
  /** files attached to runs */
  files: number;
}

export interface SubgraphRequest {
  name?: string | null;
  node_ids: string[];
}

export interface SummaryApproval {
  decided_at?: string | null;
  /** who decided: only on links for the organisation */
  decided_by?: string | null;
  /** approval or tool_approval */
  kind: string;
  /** approved, rejected, answered, waiting, expired or cancelled */
  outcome: string;
  /** the step that asked */
  step: string;
}

export interface SummaryField {
  field: string;
  label: string;
  value?: unknown;
}

export interface SummaryLinkIn {
  /** org: members of the organisation, signed in; anyone: whoever has the link */
  audience?: "org" | "anyone";
  expires_in_days?: number;
  /** fields the page leaves out */
  hidden?: string[];
  /** show the steps the run took, in words */
  show_steps?: boolean;
}

export interface SummaryLinkMade {
  /** it still opens: not revoked, not expired, and not a link for anyone where those are forbidden */
  active: boolean;
  audience: "org" | "anyone";
  created_at: string;
  created_by?: string | null;
  expires_at: string;
  hidden: string[];
  id: string;
  /** the page, relative to the web app */
  path: string;
  revoked_at?: string | null;
  run_id: string;
  show_steps: boolean;
  /** shown once: the page is at /r/<token> of the web app */
  token: string;
}

export interface SummaryLinkOut {
  /** it still opens: not revoked, not expired, and not a link for anyone where those are forbidden */
  active: boolean;
  audience: "org" | "anyone";
  created_at: string;
  created_by?: string | null;
  expires_at: string;
  hidden: string[];
  id: string;
  revoked_at?: string | null;
  run_id: string;
  show_steps: boolean;
}

export interface SummaryStep {
  step: number;
  text: string;
}

export interface SupportIn {
  /** how long the seat lasts */
  hours?: number;
  /** shown to the organisation's admins */
  reason: string;
}

export interface SupportOut {
  org_id: string;
  role?: "viewer";
  /** act in it with X-Org-Id until then; it ends by itself */
  until: string;
}

export interface Surface {
  detail: string;
  kind: string;
}

export interface SuspendIn {
  /** shown to the organisation's members */
  reason: string;
}

export interface SuspendOut {
  status?: "suspended";
  stopped_runs: number;
}

export interface Suspension {
  at: string;
  /** the operator's email */
  by: string | null;
  reason: string | null;
}

export interface SyncResult {
  added: number;
  at: string;
  /** why the sync stopped (nothing was removed then) */
  error: string | null;
  /** [{name, error}]: files that could not be fetched or read */
  failed: { [key: string]: string }[];
  /** more files changed than one sync fetches: the next sync goes on */
  more: boolean;
  removed: number;
  /** files of a type the knowledge base cannot read */
  skipped: number;
  unchanged: number;
  updated: number;
}

/**
 * An example a model wrote (AIQ-08c, services/dataset_gen.py): where its material came from, which model wrote
 * it and whether a person reviewed it. Experiments and release gates leave out examples still pending review.
 */
export interface Synthetic {
  /** when it was written (ISO 8601, UTC) */
  generated_at: string;
  generated_by?: string | null;
  model: string;
  review?: "pending" | "approved";
  reviewed_at?: string | null;
  reviewed_by?: string | null;
  source: "description" | "knowledge" | "examples" | "runs";
}

/** Instructions from the system. */
export interface SystemMessage {
  content: string;
  encryptedValue?: string | null;
  id: string;
  metadata?: { [key: string]: unknown } | null;
  name?: string | null;
  role?: "system";
  subagentRunId?: string | null;
  [key: string]: unknown;
}

export interface SystemRecordOut {
  active: boolean;
  approvals: Approval[];
  changes: Changes;
  data_handling: DataHandling;
  deployment_id: string;
  description: string;
  environment: string;
  evaluation: Evaluation;
  generated_at: string;
  guardrails: Guardrail[];
  history: HistoryEntry[];
  /** its AI incidents, newest first */
  incidents?: IncidentBrief[];
  models: ModelUse[];
  /** reminders, not errors: what an auditor would ask about */
  notes: string[];
  organisation: string;
  policies: PolicyInForce[];
  project: string;
  published_at: string;
  record: RecordOut;
  subprocessors: Recipient[];
  tools: ToolInfo[];
  /** steps that act outside (write, send, run code) without a person approving */
  ungated: string[];
  version: VersionInfo;
  workflow: string;
  workflow_id: string;
}

export interface TableIn {
  /** the columns, in order */
  columns?: string[];
  /** e.g. Leads; letters, digits, spaces, _ . - */
  name: string;
}

export interface TableOut {
  columns: string[];
  created_at: string;
  id: string;
  name: string;
  /** how many rows it has */
  rows: number;
  updated_at: string;
}

export interface TablePatch {
  /** the columns shown, in order (a row keeps a value of a column left out) */
  columns?: string[] | null;
  name?: string | null;
}

export interface TargetIn {
  /** the framework this target runs on; None: the workflow's own */
  framework?: string | null;
  label?: string | null;
  /** resource or step (id or name) -> config values to replace */
  overrides?: { [key: string]: { [key: string]: unknown } };
  /** a published version (semver or id); None: the draft */
  version?: string | null;
}

export interface TargetOut {
  framework?: string | null;
  label: string;
  overrides: { [key: string]: { [key: string]: unknown } };
  version: string | null;
}

export interface TargetResult {
  completed: number;
  /** evaluator -> mean score */
  evaluators: { [key: string]: number | null };
  label: string;
  pass_rate: number | null;
  /** it ran exactly the published version */
  this_version: boolean;
  /** the semver it ran, or 'draft' */
  version: string | null;
}

export interface TargetSummary {
  /** runs that finished */
  completed: number;
  cost_usd: number;
  /** runs that did not end in success */
  errors: number;
  evaluators: EvaluatorSummary[];
  /** examples of the dataset (each runs `repetitions` times) */
  examples: number;
  /** the failures in a sentence or two; empty when nothing failed */
  failure_summary?: string;
  /** why runs failed, grouped, most runs first (at most 10) */
  failures?: FailureGroup[];
  /** repeated runs: examples that passed in some runs and failed in others (at most 100) */
  flaky?: string[];
  /** what the AI judges cost scoring this target (not in cost_usd) */
  judge_cost_usd?: number;
  /** judge models without a price: their calls are not in judge_cost_usd */
  judge_unpriced?: string[];
  label: string;
  latency_p50_ms: number | null;
  latency_p95_ms: number | null;
  /** repeated runs (pass^k): share of examples where every one of the k runs passed */
  pass_all_k?: number | null;
  /** repeated runs: share of examples where at least one run passed every evaluator */
  pass_at_k?: number | null;
  /** share of completed examples that passed every evaluator */
  pass_rate: number | null;
  repetitions?: number;
  /** runs in all: examples x repetitions */
  runs?: number;
  target: number;
  tokens: number;
}

export interface TeamsIn {
  /** the Azure Bot's Microsoft App ID (Configuration), a GUID */
  app_id?: string | null;
  /** a client secret of the app registration (Certificates & secrets) */
  app_password?: string | null;
  /** approvals may be decided with the cards' buttons */
  approvals?: boolean | null;
  /** off: Teams messages are not answered */
  enabled?: boolean | null;
  /** the Directory (tenant) ID the bot's app registration is in */
  tenant_id?: string | null;
}

export interface TeamsOut {
  app_id?: string | null;
  approvals?: boolean;
  /** a Teams bot is set up for this deployment (false: nothing saved yet) */
  connected: boolean;
  deployment_id: string;
  enabled?: boolean;
  id?: string | null;
  last_error?: string | null;
  /** the Azure Bot's Configuration > Messaging endpoint */
  messaging_url?: string | null;
  secret_set?: boolean;
  /** new: waits for its App ID, tenant and secret; ready; error */
  status?: string;
  tenant_id?: string | null;
  updated_at?: string | null;
}

export interface TemplateInfo {
  block_count?: number;
  category?: string | null;
  description: string;
  difficulty?: "beginner" | "intermediate" | "advanced" | null;
  id: string;
  /** what it adds beside the workflow, e.g. '2 workspace files', 'a dataset' */
  kit?: string[];
  name: string;
  /** models, tools, app connectors, knowledge, approvals and secrets it needs */
  needs?: TemplateNeeds;
  node_count: number;
  sample_input?: { [key: string]: unknown } | null;
  /** its steps in the order a run meets them (the preview before creating it) */
  steps?: TemplateStep[];
  tags?: string[];
}

export interface TemplateNeeds {
  /** what its steps that act do, e.g. 'sends an e-mail (after a person approves)'; dry runs and saved tests only preview them */
  actions?: string[];
  /** steps that pause for a person: approvals, questions, tools */
  approvals?: number;
  /** business apps to switch on and connect (Settings > Connectors) */
  apps?: string[];
  /** connections to add in Settings > Mailboxes and webhooks first, e.g. "'Team channel': a Slack, Teams or webhook connection" */
  connections?: string[];
  /** app connectors (MCP servers) it connects to */
  connectors?: string[];
  /** 'a knowledge base', 'memory' */
  knowledge?: string[];
  /** the knowledge bases it searches, by name: a run fails without them */
  knowledge_bases?: string[];
  /** the chat models it comes with (provider:model) */
  models?: string[];
  /** project secrets it reads */
  secrets?: string[];
  /** anything else to set up, from the gallery metadata */
  setup?: string[];
  /** tools its agents may call */
  tools?: string[];
}

export interface TemplateStep {
  /** what kind of block it is, e.g. 'Ask AI' */
  block: string;
  name: string;
  /** it pauses for a person: an approval, a question, a tool */
  pauses?: boolean;
}

export interface TestCaseIn {
  context?: { [key: string]: unknown } | null;
  expect?: Expect;
  input?: { [key: string]: unknown };
  /** model resource name -> replies */
  mocks?: { [key: string]: unknown[] };
  name: string;
  /** node id -> pinned output */
  pins?: { [key: string]: { [key: string]: unknown } };
}

export interface TestCaseOut {
  context?: { [key: string]: unknown } | null;
  created_at: string;
  expect?: Expect;
  id: string;
  input?: { [key: string]: unknown };
  last_result?: CaseResult | null;
  /** model resource name -> replies */
  mocks?: { [key: string]: unknown[] };
  name: string;
  /** node id -> pinned output */
  pins?: { [key: string]: { [key: string]: unknown } };
}

export interface TestResult {
  channel: string;
  error: string | null;
  ok: boolean;
}

export interface TestRunIn {
  /** run only these cases (default: all) */
  ids?: string[] | null;
  /** also go on past each approval, as if it was approved, and say what the case would send (`outcome` of its result). Nothing is sent, and pass or fail stays what the case expects */
  outcome?: boolean;
  /** run against a version instead of the draft */
  version?: string | null;
}

export interface TestRunOut {
  failed: number;
  passed: number;
  results: CaseResult[];
}

export interface TextIn {
  text: string;
  title: string;
}

/** A text part. */
export interface TextPart {
  id?: string | null;
  metadata?: unknown;
  text: string;
  type?: "text";
  [key: string]: unknown;
}

export interface ThreadOut {
  cost_usd?: number;
  created_at: string;
  /** set when the conversation came through a deployment's API */
  deployment_id?: string | null;
  id: string;
  last_ended_at?: string | null;
  last_error?: string | null;
  last_run_id?: string | null;
  last_started_at?: string | null;
  /** how its last run ended: a conversation whose run was stopped is idle, and this is cancelled */
  last_status?: string | null;
  runs?: number;
  /** where the conversation came from, by its first run: editor, api, trigger, event, test, share, ag-ui, mcp, a2a, app, slack, teams or shadow (a staged rollout's dry run of its candidate) (the Runs page's From column) */
  source?: string;
  status: string;
  title: string | null;
  tokens?: number;
  updated_at: string;
  workflow_id: string;
  workflow_name?: string | null;
}

export interface ThreadPage {
  items: ThreadOut[];
  next_cursor: string | null;
}

export interface ThreadTrajectory {
  /** one per run of the conversation, oldest first */
  runs: TrajectoryNode[];
  thread_id: string;
  workflow_id: string;
}

export interface TimeoutPolicySpec {
  idle_timeout?: number | null;
  refresh_on?: "auto" | "heartbeat";
  run_timeout?: number | null;
}

export interface TokenCreated {
  created_at: string;
  email: string;
  environments?: string[] | null;
  expires_at: string | null;
  id: string;
  last_used_at: string | null;
  name: string;
  /** the token's first characters, to tell tokens apart */
  prefix: string;
  project_ids?: string[] | null;
  revoked_at: string | null;
  role: "admin" | "builder" | "reviewer" | "viewer" | "user";
  scopes?: string[] | null;
  /** the token itself: shown this once, store it now */
  token: string;
  user_id: string;
}

export interface TokenExchangeIn {
  environments?: string[] | null;
  project_ids?: string[] | null;
  /** narrower than the account's, if wanted */
  scopes?: string[] | null;
  service_account_id: string;
  /** the workload's own identity token (a JWT), e.g. GitHub Actions' or a Kubernetes service account's */
  subject_token: string;
}

export interface TokenExchangeOut {
  /** send it as Authorization: Bearer acs_… */
  access_token: string;
  expires_at: string;
  /** seconds */
  expires_in: number;
  org_id: string;
  token_id: string;
  token_type?: "Bearer";
}

export interface TokenIn {
  /** where it may publish, promote, roll back or take down; null: anywhere */
  environments?: string[] | null;
  /** null: never expires */
  expires_in_days?: number | null;
  /** what the token is for, e.g. 'CI pipeline' */
  name: string;
  /** the projects it sees (of yours); null: all you see */
  project_ids?: string[] | null;
  /** the most it may do; default: your role now */
  role?: "admin" | "builder" | "reviewer" | "viewer" | "user" | null;
  /** the permissions it may use (of its role's); null: all of them. ['operator'] alone: the operator API only, for the service's operators */
  scopes?: string[] | null;
}

export interface TokenOut {
  created_at: string;
  email: string;
  environments?: string[] | null;
  expires_at: string | null;
  id: string;
  last_used_at: string | null;
  name: string;
  /** the token's first characters, to tell tokens apart */
  prefix: string;
  project_ids?: string[] | null;
  revoked_at: string | null;
  role: "admin" | "builder" | "reviewer" | "viewer" | "user";
  scopes?: string[] | null;
  user_id: string;
}

/** A tool the agent may call. */
export interface Tool {
  description: string;
  metadata?: { [key: string]: unknown } | null;
  name: string;
  parameters?: unknown;
  [key: string]: unknown;
}

/** One tool call: in an example, its arguments are what the run's call must have (a value, or {"$regex": …}). */
export interface ToolCallOutput {
  args?: { [key: string]: unknown } | null;
  name: string;
}

export interface ToolInfo {
  address?: string | null;
  /** what the server changed since publishing */
  drift?: { [key: string]: unknown } | null;
  label: string;
  name: string;
  /** app connectors: drop a changed tool, or fail the run */
  on_tool_change?: string | null;
  /** app connectors: the tools it may offer */
  pinned?: PinnedTool[];
  pinning?: "pinned" | "names only" | "not pinned" | "";
  type: string;
}

/**
 * What a tool returned, as a message in the conversation. Stands alone
 * rather than composing BaseMessage, because it carries no name.
 */
export interface ToolMessage {
  content: string | (TextPart | ImagePart | AudioPart | VideoPart | DocumentPart)[];
  encryptedValue?: string | null;
  error?: string | null;
  id: string;
  metadata?: { [key: string]: unknown } | null;
  role?: "tool";
  subagentRunId?: string | null;
  toolCallId: string;
  [key: string]: unknown;
}

export interface ToolUse {
  args: { [key: string]: unknown };
  name: string;
  result: string;
}

/** A project's trace destination (stored in the project's settings under `trace_export`). */
export interface TraceExport {
  /** Phoenix API key, as a secret (optional) */
  api_key?: { [key: string]: string } | null;
  enabled?: boolean;
  /** base URL (the full traces URL for otlp); empty = default */
  endpoint?: string;
  /** otlp: extra headers */
  headers?: { [key: string]: string | { [key: string]: string } };
  /** send inputs, outputs and model replies (masked) */
  include_content?: boolean;
  kind: "langfuse" | "phoenix" | "datadog" | "otlp";
  /** Langfuse public key, as a secret */
  public_key?: { [key: string]: string } | null;
  /** Langfuse secret key, as a secret */
  secret_key?: { [key: string]: string } | null;
}

export interface TraceExportOut {
  config: TraceExport | null;
  defaults: { [key: string]: string };
  guides: { [key: string]: string };
  missing_secrets: string[];
}

export interface TracesTestOut {
  detail: string;
  ok: boolean;
}

export interface TrajectoryNode {
  canvas_node_id?: string | null;
  children?: TrajectoryNode[];
  /** what the row shows when opened: arguments, replies, … */
  detail?: { [key: string]: unknown } | null;
  duration_ms?: number | null;
  id: string;
  kind: "run" | "group" | "step" | "agent" | "model" | "tool" | "message" | "part" | "interrupt" | "error" | "note";
  label: string;
  /** milliseconds since the run began */
  start_ms?: number | null;
  /** runs: when it began */
  started_at?: string | null;
  /** steps and runs: running, ok, error, interrupted, success, … */
  status?: string | null;
  tokens?: number;
}

export interface TriggerCreated {
  /** e-mail from a mailbox: the address people send mail to */
  address?: string | null;
  config: { [key: string]: unknown };
  created_at: string;
  deployment_id: string | null;
  enabled: boolean;
  /** the environment whose published version it runs; null: it runs the draft */
  environment?: string | null;
  /** cron: runs that could not start in a row */
  failures?: number;
  /** forms: the page's path (`/f/<token>`), for builders only: the link is the key */
  form_url?: string | null;
  id: string;
  kind: string;
  /** cron: why its last run could not start, if it failed */
  last_error?: string | null;
  /** cron: the minute (UTC) it last fired for */
  last_fired?: string | null;
  /** cron: the run it last started */
  last_run_id?: string | null;
  /** cron: the status of the run it last started */
  last_run_status?: string | null;
  /** webhooks: keeps the next delivery until then */
  listening_until?: string | null;
  /** cron: the next three times (UTC) its schedule fires, whether or not it is on */
  next_runs?: string[];
  /** app triggers: when the app was last polled */
  polled_at?: string | null;
  /** app triggers: its first poll was made (it starts runs for what is new since) */
  primed?: boolean;
  /** webhooks: when the kept sample delivery arrived */
  sample_at?: string | null;
  secret?: string | null;
  /** webhooks: it has what it checks deliveries with */
  secret_set?: boolean;
  /** a secret address (auth=token): the path to POST, once */
  secret_url?: string | null;
  /** e-mail: the last e-mails that did not start a run and why, newest first (at most 10, for a week), for builders only */
  skipped_mail?: SkippedMail[];
  /** webhooks and e-mail a mail service posts: where to POST (a secret address shows its token only when made: `secret_url`) */
  url?: string | null;
  /** what would stop this trigger's runs from working */
  warnings?: string[];
}

export interface TriggerFormField {
  /** file fields: the kinds of file it takes, e.g. image/* */
  accept?: string | null;
  /** a line under the field, for the person who fills it in */
  description?: string | null;
  file?: boolean;
  /** text fields: line, email, date or text (a longer text, also when none is set) */
  input?: string | null;
  /** what people see; the field's name when none is set */
  label?: string | null;
  multiple?: boolean;
  name: string;
  /** add_messages: a conversation's field, sent as one message */
  reducer?: string;
  /** it must be filled in: a form sent without it is refused */
  required?: boolean;
  /** the field's JSON Schema (`title`: its label) */
  type: { [key: string]: unknown };
}

export interface TriggerIn {
  config?: { [key: string]: unknown };
  deployment_id?: string | null;
  /** or the environment whose published version it runs, by name; neither: the draft, where the project's release rules and the organisation allow it */
  environment?: string | null;
  kind: "webhook" | "cron" | "email" | "form" | "app";
  /** webhooks with auth=preset (and e-mail from Mailgun): the app's signing secret (or SendGrid's public key); never shown again */
  secret?: string | null;
}

export interface TriggerOut {
  /** e-mail from a mailbox: the address people send mail to */
  address?: string | null;
  config: { [key: string]: unknown };
  created_at: string;
  deployment_id: string | null;
  enabled: boolean;
  /** the environment whose published version it runs; null: it runs the draft */
  environment?: string | null;
  /** cron: runs that could not start in a row */
  failures?: number;
  /** forms: the page's path (`/f/<token>`), for builders only: the link is the key */
  form_url?: string | null;
  id: string;
  kind: string;
  /** cron: why its last run could not start, if it failed */
  last_error?: string | null;
  /** cron: the minute (UTC) it last fired for */
  last_fired?: string | null;
  /** cron: the run it last started */
  last_run_id?: string | null;
  /** cron: the status of the run it last started */
  last_run_status?: string | null;
  /** webhooks: keeps the next delivery until then */
  listening_until?: string | null;
  /** cron: the next three times (UTC) its schedule fires, whether or not it is on */
  next_runs?: string[];
  /** app triggers: when the app was last polled */
  polled_at?: string | null;
  /** app triggers: its first poll was made (it starts runs for what is new since) */
  primed?: boolean;
  /** webhooks: when the kept sample delivery arrived */
  sample_at?: string | null;
  /** webhooks: it has what it checks deliveries with */
  secret_set?: boolean;
  /** e-mail: the last e-mails that did not start a run and why, newest first (at most 10, for a week), for builders only */
  skipped_mail?: SkippedMail[];
  /** webhooks and e-mail a mail service posts: where to POST (a secret address shows its token only when made: `secret_url`) */
  url?: string | null;
  /** what would stop this trigger's runs from working */
  warnings?: string[];
}

export interface TriggerPatch {
  /** e-mail: senders, folder, skip_automatic; forms: the page's wording and fields; app triggers: params (each given setting replaces the one kept) */
  config?: { [key: string]: unknown } | null;
  enabled?: boolean | null;
  /** bind it to what this environment serves (its address, secret and settings stay); null: back to the draft, where that is allowed */
  environment?: string | null;
  /** webhooks, e-mail and app triggers: replace the mapping (null: the body, e-mail or item is the input) */
  input_mapping?: { [key: string]: string } | null;
  /** webhooks: make a new secret, token or password (shown once); forms: a new link */
  rotate_secret?: boolean;
  /** webhooks: set the app's signing secret */
  secret?: string | null;
}

/** Whether a trigger of the workflow may run its draft (services/draft_triggers.py). */
export interface TriggerRuleOut {
  /** the organisation's setting as it applies: unless_rules, no_new or never */
  draft_triggers: string;
  /** what a trigger can be bound to: they serve the workflow now */
  environments: ServedOut[];
  /** a new trigger (or one switched on) must name an environment */
  needs_environment: boolean;
  /** why it must: the release rules and the organisation's setting */
  why: string | null;
}

export interface TriggerSampleOut {
  connector: string;
  description: string;
  /** the trigger's settings (an app trigger's `params`) */
  input_schema: { [key: string]: unknown };
  /** the settings that take an id: with a picker (`title`), or why typed */
  picking?: { [key: string]: { [key: string]: unknown } };
  /** one item as the app sends it: what an app trigger's mapping reads as `body` */
  sample: { [key: string]: unknown };
  title: string;
  trigger: string;
}

export interface Unanswered {
  /** runs that asked it */
  count: number;
  last_at: string;
  query: string;
  /** the latest run that asked it */
  run_id: string;
}

/** Change name / description / metadata / framework of the workflow. */
export interface UpdateMeta {
  description?: string | null;
  framework?: string | null;
  metadata?: { [key: string]: unknown } | null;
  name?: string | null;
  op?: "UpdateMeta";
}

/** JSON merge patch on a node (label, config, policies, disabled, metadata, name). */
export interface UpdateNode {
  id: string;
  op?: "UpdateNode";
  patch: { [key: string]: unknown };
}

export interface UpdateResource {
  id: string;
  op?: "UpdateResource";
  patch: { [key: string]: unknown };
}

export interface UpdateSettings {
  op?: "UpdateSettings";
  patch: { [key: string]: unknown };
}

export interface UrlIn {
  url: string;
}

/** Bytes referenced by URL, fetched by whoever needs them. */
export interface UrlSource {
  mimeType?: string | null;
  type?: "url";
  value: string;
  [key: string]: unknown;
}

export interface UsableConnectionOut {
  connector: string;
  /** the environments it is for; null: every one */
  environments: string[] | null;
  is_default: boolean;
  name: string;
  status: string;
}

export interface UsageOut {
  group_by: "org" | "project" | "day";
  rows: UsageRow[];
  since: string;
  until: string;
}

export interface UsageRow {
  /** runs (as the spending report counts them) */
  cost_usd: number;
  /** a UTC day, 2026-12-24 (group_by=day) */
  day?: string | null;
  org_id: string;
  org_name: string;
  /** model calls outside runs: the Copilot, AI judges */
  other_calls: number;
  other_cost_usd: number;
  other_tokens_in: number;
  other_tokens_out: number;
  project_id?: string | null;
  project_name?: string | null;
  runs: number;
  tokens_in: number;
  tokens_out: number;
  total_cost_usd: number;
}

export interface UsedProjectModel {
  /** model blocks that now follow the project's model */
  blocks: number;
  /** the workflow's new draft version (one workflow) */
  version?: number | null;
  /** workflows changed (each saved as an edit: a new draft version) */
  workflows: number;
}

/** A message from the person using the application. */
export interface UserMessage {
  content: string | (TextPart | ImagePart | AudioPart | VideoPart | DocumentPart)[];
  encryptedValue?: string | null;
  id: string;
  metadata?: { [key: string]: unknown } | null;
  name?: string | null;
  role?: "user";
  subagentRunId?: string | null;
  [key: string]: unknown;
}

export interface VariableIn {
  /** shown to everyone in the project: no keys or passwords */
  value: string;
}

export interface VariableOut {
  /** null: every environment's value; else that environment's own */
  environment: string | null;
  name: string;
  updated_at: string;
  value: string;
}

export interface VersionDetail {
  /** its runs load the workspace code it was made with (`workspace_commit`); false for versions saved before that existed: they run the project's code as it is now, until the workflow is published again */
  code_pinned?: boolean;
  /** the Copilot proposals accepted since the version before, and by whom */
  copilot_changes?: CopilotChange[];
  created_at: string;
  created_by: string | null;
  id: string;
  ir: { [key: string]: unknown };
  ir_hash: string;
  layout: { [key: string]: unknown };
  message: string;
  /** its blocks that follow the project's model keep the one it had when the version was saved; false for versions saved before that existed: such blocks use the project's model as it is now, until the workflow is published again */
  model_pinned?: boolean;
  /** the model those blocks kept; none: no block of it followed the project's model */
  project_model?: string | null;
  semver: string;
  workspace_commit: string | null;
}

export interface VersionIn {
  bump?: "major" | "minor" | "patch";
  message?: string;
}

export interface VersionInfo {
  created_at: string;
  /** the email of who made the version, or their id */
  created_by: string | null;
  id: string;
  message: string;
  semver: string;
  workspace_commit: string | null;
}

export interface VersionOut {
  /** its runs load the workspace code it was made with (`workspace_commit`); false for versions saved before that existed: they run the project's code as it is now, until the workflow is published again */
  code_pinned?: boolean;
  /** the Copilot proposals accepted since the version before, and by whom */
  copilot_changes?: CopilotChange[];
  created_at: string;
  created_by: string | null;
  id: string;
  ir_hash: string;
  message: string;
  /** its blocks that follow the project's model keep the one it had when the version was saved; false for versions saved before that existed: such blocks use the project's model as it is now, until the workflow is published again */
  model_pinned?: boolean;
  /** the model those blocks kept; none: no block of it followed the project's model */
  project_model?: string | null;
  semver: string;
  workspace_commit: string | null;
}

export interface VersionRef {
  created_at?: string | null;
  created_by?: string | null;
  id: string | null;
  message?: string;
  semver: string;
}

/** A video part. */
export interface VideoPart {
  id?: string | null;
  metadata?: unknown;
  source: DataSource | UrlSource | FileSource;
  type?: "video";
  [key: string]: unknown;
}

export interface WaitingApp {
  connector: string;
  detail: string;
  /** off (not switched on), missing (not connected), reconnect, choose (this project may use none of them, or must name one) or gone */
  problem: string;
  title: string;
}

/** One decision that waits for you: what is asked and what it is about, nothing of the run behind it. */
export interface WaitingItem {
  created_at: string;
  id: string;
  /** approval, tool_approval (an AI asks to use a tool) or input (a question) */
  kind: string;
  /** what is asked, as the Inbox shows it */
  payload: { [key: string]: unknown };
  /** a test: nothing it leads to is sent */
  preview: boolean;
  /** the step that asks, by its label */
  step: string | null;
  /** the workflow's name */
  title: string;
}

export interface WaitingPage {
  items: WaitingItem[];
  /** where the next page starts (none: this is the last) */
  next_cursor: string | null;
}

export interface WaitsFor {
  /** approval, tool_approval or input */
  kind: string;
  /** the step's label */
  step: string;
  /** what the person would see: the text, fields or tool calls */
  value?: unknown;
}

export interface WebhookDeliveryOut {
  attempts: number;
  created_at: string;
  delivered_at: string | null;
  event_id: string;
  id: string;
  last_error: string | null;
  /** the HTTP status the receiver last answered */
  last_status: number | null;
  /** pending: when it is tried (again) */
  next_at: string | null;
  /** what was sent */
  payload: { [key: string]: unknown };
  /** pending (to send or to try again), delivered or failed (gave up) */
  status: string;
  type: string;
}

export interface WebhookEventTypeOut {
  description: string;
  type: string;
}

export interface WebhookIn {
  active?: boolean;
  description?: string;
  project_id?: string | null;
  types: string[];
  url: string;
}

export interface WebhookOut {
  active: boolean;
  created_at: string;
  description: string;
  id: string;
  /** only this project's events; null: every project's */
  project_id: string | null;
  /** the event types it gets ('*': every one) */
  types: string[];
  updated_at: string;
  url: string;
}

/** Only what is sent changes. */
export interface WebhookPatch {
  active?: boolean | null;
  description?: string | null;
  /** replace the signing secret (the old one stops at once) */
  new_secret?: boolean;
  project_id?: string | null;
  types?: string[] | null;
  url?: string | null;
}

export interface WebhookSaved {
  active: boolean;
  created_at: string;
  description: string;
  id: string;
  /** only this project's events; null: every project's */
  project_id: string | null;
  /** the signing secret, shown this once when it was made or replaced */
  secret?: string | null;
  /** the event types it gets ('*': every one) */
  types: string[];
  updated_at: string;
  url: string;
}

export interface WorkflowIn {
  model?: string | null;
  name?: string;
  system_prompt?: string;
  temperature?: number | null;
  /** become Python tool blocks */
  tools?: string[];
}

export interface WorkflowLine {
  cost_usd: number;
  failed: number;
  id: string;
  name: string;
  runs: number;
}

export interface WorkflowLiveOut {
  deployments: LiveDeploymentOut[];
  id: string;
  /** its newest run, not counting tests and experiments */
  last_run?: LastRunOut | null;
  name: string;
  triggers: LiveTriggerOut[];
  updated_at: string;
  version: number;
}

export interface WorkflowOut {
  created_at: string;
  diagnostics: Diagnostic[];
  id: string;
  ir: { [key: string]: unknown };
  ir_hash: string;
  /** created from a template: the files, dataset, evaluators, tests and schedule it added */
  kit?: KitOut | null;
  layout: { [key: string]: unknown };
  name: string;
  project_id: string;
  updated_at: string;
  version: number;
}

export interface WorkflowPage {
  items: WorkflowSummary[];
  next_cursor: string | null;
}

export interface WorkflowPatch {
  name: string;
}

export interface WorkflowSummary {
  id: string;
  name: string;
  updated_at: string;
  version: number;
}

export interface WorkspaceFileOut {
  modified: number;
  path: string;
  size: number;
}

export interface WorkspaceOut {
  id: string;
  is_default: boolean;
  name: string;
}

export interface WouldSend {
  /** what it would send, by field */
  fields?: { [key: string]: unknown };
  /** email, message, row, http, connector, or tool for an agent's own tool */
  kind: string;
  step: string;
  summary: string;
}
