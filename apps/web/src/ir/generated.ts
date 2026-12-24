/* Generated from packages/ir-schema/ir.schema.json (pnpm gen:ir). Do not edit. */

export type IrVersion = "1.0" | "1.1" | "1.2" | "1.3";
export type Id = string;
export type Name = string;
export type Description = string;
export type Kind = "workflow" | "component";
export type Framework = string;
export type Name1 = string;
export type Reducer = "replace" | "append" | "add_messages" | "sum" | "merge";
export type Storage = "full" | "delta";
export type Io = "inout" | "in" | "out" | "private";
export type Description1 = string | null;
export type Channels = Channel[];
export type Name2 = string;
export type Required = boolean;
export type Source = "input" | "user" | "tenant";
export type Description2 = string | null;
export type Fields = ContextField[];
export type Id1 = string;
export type Type2 = string;
export type Name3 = string;
export type Label = string | null;
export type Resources = Resource[];
export type Id2 = string;
export type Type3 = string;
export type Name4 = string;
export type Label1 = string | null;
export type MaxAttempts = number;
export type InitialInterval = number;
export type BackoffFactor = number;
export type MaxInterval = number;
export type Jitter = boolean;
export type RetryOn = string[];
export type RunTimeout = number | null;
export type IdleTimeout = number | null;
export type RefreshOn = "auto" | "heartbeat";
export type Ttl = number | null;
export type ErrorRoute = string | null;
export type Trace = "full" | "summarize" | "omit_inputs" | "omit_outputs" | "omit";
export type Disabled = boolean;
export type Engine = string | null;
export type Name5 = string;
export type Label2 = string;
export type Version = number | null;
export type Nodes = Node[];
export type Id3 = string;
export type Kind1 = "flow" | "wiring" | "data";
export type Node1 = string;
export type Port = string | null;
export type Order = number | null;
export type Label3 = string | null;
export type Edges = Edge[];
export type RecursionLimit = number;
export type Durability = "exit" | "async" | "sync";
export type InputChannels = string[] | null;
export type OutputChannels = string[] | null;
export type MaxTokens = number | null;
export type MaxCostUsd = number | null;
export type MaxSeconds = number | null;
export type ThreadMaxTokens = number | null;
export type ThreadMaxCostUsd = number | null;
export type DailyMaxCostUsd = number | null;
export type MonthlyMaxCostUsd = number | null;
export type AlertAt =
  | []
  | [number]
  | [number, number]
  | [number, number, number]
  | [number, number, number, number]
  | [number, number, number, number, number]
  | null;
export type TraceRedact = string[];

export interface Workflow {
  ir_version?: IrVersion;
  id: Id;
  name: Name;
  description?: Description;
  kind?: Kind;
  framework?: Framework;
  state?: StateSchema;
  context?: ContextSchema;
  resources?: Resources;
  nodes?: Nodes;
  edges?: Edges;
  settings?: WorkflowSettings;
  metadata?: Metadata1;
}
export interface StateSchema {
  channels?: Channels;
}
/**
 * One field of the shared graph state.
 */
export interface Channel {
  name: Name1;
  type?: Type;
  reducer?: Reducer;
  default?: Default;
  storage?: Storage;
  io?: Io;
  description?: Description1;
}
/**
 * JSON Schema of the value; `{"type": "object", "format": "file"}` holds a file a person attached (a reference to an upload, see agentcanvas/ir/files.py)
 */
export interface Type {
  [k: string]: unknown;
}
export interface Default {
  [k: string]: unknown;
}
export interface ContextSchema {
  fields?: Fields;
}
/**
 * Run-scoped, immutable value (LangGraph ``Runtime.context``), e.g. user_id, tenant_id.
 *
 * ``source="user"`` means the runner fills it from the authenticated identity — never from
 * model output or client input (spec doc 08 rule 2).
 */
export interface ContextField {
  name: Name2;
  type?: Type1;
  required?: Required;
  source?: Source;
  description?: Description2;
}
export interface Type1 {
  [k: string]: unknown;
}
/**
 * Constructed once and injected into nodes by wiring edges (models, tools, middleware...).
 */
export interface Resource {
  id: Id1;
  type: Type2;
  name: Name3;
  label?: Label;
  config?: Config;
}
export interface Config {
  [k: string]: unknown;
}
/**
 * A runtime step in the graph.
 */
export interface Node {
  id: Id2;
  type: Type3;
  name: Name4;
  label?: Label1;
  config?: Config1;
  policies?: NodePolicies | null;
  disabled?: Disabled;
  metadata?: Metadata;
  engine?: Engine;
  prompts?: Prompts;
}
export interface Config1 {
  [k: string]: unknown;
}
export interface NodePolicies {
  retry?: RetryPolicySpec | null;
  timeout?: TimeoutPolicySpec | null;
  cache?: CachePolicySpec | null;
  error_route?: ErrorRoute;
  trace?: Trace;
}
export interface RetryPolicySpec {
  max_attempts?: MaxAttempts;
  initial_interval?: InitialInterval;
  backoff_factor?: BackoffFactor;
  max_interval?: MaxInterval;
  jitter?: Jitter;
  retry_on?: RetryOn;
}
export interface TimeoutPolicySpec {
  run_timeout?: RunTimeout;
  idle_timeout?: IdleTimeout;
  refresh_on?: RefreshOn;
}
export interface CachePolicySpec {
  ttl?: Ttl;
}
export interface Metadata {
  [k: string]: unknown;
}
export interface Prompts {
  [k: string]: PromptRef;
}
/**
 * A prompt setting that comes from the project's saved prompts (AIQ-10): `name` with the version `label` points
 * at. A test run of the draft uses the text the label points at when it starts; publishing (and saving a version)
 * copies that text into the block's own setting and notes its `version`, so a published version never changes
 * when the prompt does. The block's own text is also what runs when the prompt cannot be found.
 */
export interface PromptRef {
  name: Name5;
  label?: Label2;
  version?: Version;
}
export interface Edge {
  id: Id3;
  kind: Kind1;
  source: Endpoint;
  target: Endpoint;
  order?: Order;
  label?: Label3;
}
export interface Endpoint {
  node: Node1;
  port?: Port;
}
export interface WorkflowSettings {
  recursion_limit?: RecursionLimit;
  durability?: Durability;
  node_defaults?: NodePolicies | null;
  input_channels?: InputChannels;
  output_channels?: OutputChannels;
  budget?: Budget | null;
  trace_redact?: TraceRedact;
}
/**
 * Spending limits (FR-X-15), enforced by the runner from the models' reported usage.
 */
export interface Budget {
  max_tokens?: MaxTokens;
  max_cost_usd?: MaxCostUsd;
  max_seconds?: MaxSeconds;
  thread_max_tokens?: ThreadMaxTokens;
  thread_max_cost_usd?: ThreadMaxCostUsd;
  daily_max_cost_usd?: DailyMaxCostUsd;
  monthly_max_cost_usd?: MonthlyMaxCostUsd;
  alert_at?: AlertAt;
}
export interface Metadata1 {
  [k: string]: unknown;
}
