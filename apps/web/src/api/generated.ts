/* Generated from packages/ir-schema/openapi.json (pnpm gen:api). Do not edit. */

/**
 * why it is stopped (the rollout and audit log keep it)
 */
export type Reason = string;
/**
 * the indices of the changes to apply; null = all
 */
export type Commands = number[] | null;
/**
 * the indices of the files to write; null = all
 */
export type Files = number[] | null;
/**
 * add the proposal's notes to the project's Copilot notes
 */
export type Notes = boolean;
/**
 * the indices of the tests to save; null = all
 */
export type Tests = number[] | null;
/**
 * the indices of the triggers to make, switched off; null = all
 */
export type Triggers = number[] | null;
export type CreatedAt = string;
export type Code = string;
export type EdgeId = string | null;
export type Field = string | null;
export type Hint = string | null;
export type Message = string;
export type NodeId = string | null;
export type Path = string | null;
export type Severity = "error" | "warning" | "info";
export type Diagnostics = Diagnostic[];
export type Id = string;
export type Index = number | null;
export type Disabled = boolean;
export type Engine = string | null;
export type Id1 = string;
export type Label = string | null;
export type Name = string;
export type Ttl = number | null;
export type ErrorRoute = string | null;
export type BackoffFactor = number;
export type InitialInterval = number;
export type Jitter = boolean;
export type MaxAttempts = number;
export type MaxInterval = number;
export type RetryOn = string[];
export type IdleTimeout = number | null;
export type RefreshOn = "auto" | "heartbeat";
export type RunTimeout = number | null;
export type Trace = "full" | "summarize" | "omit_inputs" | "omit_outputs" | "omit";
export type Label1 = string;
export type Name1 = string;
export type Version = number | null;
export type Type = string;
export type Op = "AddNode";
export type Id2 = string;
export type Op1 = "RemoveNode";
export type Id3 = string;
export type Op2 = "UpdateNode";
export type Op3 = "ReplaceNode";
export type Id4 = string;
export type Name2 = string;
export type Op4 = "RenameNode";
export type Index1 = number | null;
export type Op5 = "AddResource";
export type Id5 = string;
export type Label2 = string | null;
export type Name3 = string;
export type Type1 = string;
export type Id6 = string;
export type Op6 = "RemoveResource";
export type Id7 = string;
export type Op7 = "UpdateResource";
export type Op8 = "ReplaceResource";
export type Id8 = string;
export type Kind = "flow" | "wiring" | "data";
export type Label3 = string | null;
export type Order = number | null;
export type Node1 = string;
export type Port = string | null;
export type Index2 = number | null;
export type Op9 = "Connect";
export type Id9 = string;
export type Op10 = "Disconnect";
export type Description = string | null;
export type Io = "inout" | "in" | "out" | "private";
export type Name4 = string;
export type Reducer = "replace" | "append" | "add_messages" | "sum" | "merge";
export type Storage = "full" | "delta";
export type Channels = Channel[];
export type Op11 = "SetChannels";
export type Description1 = string | null;
export type Name5 = string;
export type Required = boolean;
export type Source = "input" | "user" | "tenant";
export type Fields = ContextField[];
export type Op12 = "SetContext";
export type Op13 = "UpdateSettings";
export type Op14 = "ReplaceSettings";
export type Description2 = string | null;
export type Framework = string | null;
export type Metadata1 = {
  [k: string]: unknown;
} | null;
export type Name6 = string | null;
export type Op15 = "UpdateMeta";
export type Inverse = (
  | AddNode
  | RemoveNode
  | UpdateNode
  | ReplaceNode
  | RenameNode
  | AddResource
  | RemoveResource
  | UpdateResource
  | ReplaceResource
  | Connect
  | Disconnect
  | SetChannels
  | SetContext
  | UpdateSettings
  | ReplaceSettings
  | UpdateMeta
)[];
export type IrHash = string;
export type DatasetId = string | null;
export type Evaluators = number;
/**
 * already in the workspace: left as they were
 */
export type FilesKept = string[];
export type FilesWritten = string[];
/**
 * what else it brings, not made: your role may not manage evaluation
 */
export type LeftOut = string[];
/**
 * saved prompts made in the project
 */
export type Prompts1 = string[];
/**
 * the project's own: left as they were
 */
export type PromptsKept = string[];
export type Tests1 = number;
export type Triggers1 = number;
export type Name7 = string;
export type ProjectId = string;
export type UpdatedAt = string;
export type Version1 = number;
/**
 * the environment this is the connection of (e.g. prod), replacing every environment's of the same name there; null: every environment's
 */
export type Environment = string | null;
/**
 * smtp: an e-mail server; http_auth: how to sign in to a web API; slack_webhook: a Slack incoming webhook; slack_bot: a Slack app's bot token; teams_webhook: a Teams workflow webhook; webhook: any address that takes messages and rows as JSON (Zapier, Make, Power Automate…); imap: a mailbox e-mail triggers read
 */
export type Kind1 = "smtp" | "http_auth" | "slack_webhook" | "slack_bot" | "teams_webhook" | "webhook" | "imap";
/**
 * how steps name it, e.g. Support mailbox
 */
export type Name8 = string;
export type CreatedAt1 = string;
/**
 * null: every environment's; else that environment's own
 */
export type Environment1 = string | null;
export type Id10 = string;
export type Kind2 = string;
/**
 * the kind in plain words
 */
export type KindLabel = string;
export type Name9 = string;
/**
 * what it still needs before a step can use it, in plain words
 */
export type Needs = string | null;
/**
 * which secrets are set (never their values)
 */
export type SecretsSet = string[];
/**
 * untested, ok or failed: how its last test went
 */
export type Status = string;
export type StatusDetail = string | null;
/**
 * the step types that can use it
 */
export type Steps = string[];
export type UpdatedAt1 = string;
/**
 * the whole of its settings (replaces them)
 */
export type Config4 = {
  [k: string]: unknown;
} | null;
export type Name10 = string | null;
/**
 * secrets to set; one left out stays as it is, an empty value removes it
 */
export type Secret1 = {
  [k: string]: string;
} | null;
export type Error = string | null;
export type Ok = boolean;
export type Activitytype = string;
export type Id11 = string;
export type Metadata2 = {
  [k: string]: unknown;
} | null;
export type Role = "activity";
export type Subagentrunid = string | null;
export type DatasetId1 = string;
/**
 * said in the release history when it completes
 */
export type Message1 = string;
export type Code1 = string;
export type ExportProblems = string[];
export type File = string;
export type Framework1 = string;
export type Blocks = boolean;
export type Text = string;
export type Gaps = DesignGapOut[];
export type Label4 = string;
export type Problems = string[];
export type Api = string;
export type Hosted = boolean;
export type Id12 = string;
export type Installed = boolean;
export type Label5 = string;
export type OwnEnv = boolean;
export type Packages = string[];
export type StructuredOutput = boolean;
export type Report = string[];
export type Name11 = string | null;
export type CreatedAt2 = string;
export type Diagnostics1 = Diagnostic[];
export type Id13 = string;
export type IrHash1 = string;
export type Name12 = string;
export type ProjectId1 = string;
export type Report1 = string[];
export type UpdatedAt2 = string;
export type Version2 = number;
export type Baseline = number | null;
export type CreatedAt3 = string;
export type DeploymentId = string;
export type Evaluator = string;
export type Id14 = string;
export type Kind3 = string;
export type Message2 = string;
export type ResolvedAt = string | null;
export type Value = number;
export type Comment = string;
export type Comment1 = string;
export type CreatedAt4 = string;
export type Reviewer = string;
/**
 * the `user_id` you sent with their runs; left out by a person signed in with OAuth (their own)
 */
export type UserId = string | null;
/**
 * for a paused run whose pause was answered since: the id of the run that went on from it (the newest, when it paused again), which GET answers too
 */
export type ContinuedAs = string | null;
/**
 * how the run named in `continued_as` is
 */
export type ContinuedStatus = ("success" | "interrupted" | "error" | "cancelled" | "running") | null;
export type Error1 = string | null;
/**
 * the output was generated by an AI system
 */
export type Kind4 = "ai";
/**
 * the models that answered in this run, e.g. anthropic:claude-sonnet-4-6
 */
export type Models = string[];
export type Interrupts = {
  [k: string]: unknown;
}[];
export type Output = {
  [k: string]: unknown;
} | null;
export type RunId = string;
export type Status1 = "success" | "interrupted" | "error" | "cancelled" | "running";
export type ThreadId = string;
/**
 * an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret
 */
export type CallbackUrl = string | null;
/**
 * the pause this answers (an id from the run's interrupts); may be left out only while one waits
 */
export type InterruptId = string | null;
/**
 * an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret
 */
export type CallbackUrl1 = string | null;
/**
 * continue a conversation this deployment started
 */
export type ThreadId1 = string | null;
/**
 * your end user's id; context fields with source 'user' get api:<deployment>:<user_id>
 */
export type UserId1 = string | null;
export type Category = string;
export type Description3 = string;
/**
 * the deployment's environment (prod, staging…)
 */
export type Environment2 = string;
export type Icon = string;
export type Id15 = string;
export type Mode = string;
export type Title = string;
/**
 * always shown: tells people they are using an AI
 */
export type AiNotice = string;
export type Category1 = string;
/**
 * true: the field is a message list; each message is appended to it
 */
export type Chat = boolean;
/**
 * the input field the visitor's message goes to
 */
export type Field1 = string | null;
export type Description4 = string;
/**
 * the deployment's environment (prod, staging…)
 */
export type Environment3 = string;
/**
 * the media types it takes, e.g. image/*
 */
export type Accept = string | null;
/**
 * the file input a visitor's attachments go to
 */
export type Field2 = string;
/**
 * true: the field is a list of files
 */
export type Multiple = boolean;
export type Description5 = string | null;
/**
 * in: only read; inout: also written by the workflow
 */
export type Io1 = string;
export type Name13 = string;
/**
 * shown at once; the others are behind 'More fields', sent only when filled in
 */
export type Primary = boolean;
/**
 * add_messages: a conversation's message list
 */
export type Reducer1 = string;
export type Fields1 = FormField[];
export type Icon1 = string;
export type Id16 = string;
export type Mode1 = string;
/**
 * an output field of the workflow
 */
export type Field3 = string;
/**
 * how it shows: auto picks by the value
 */
export type Kind5 = "auto" | "text" | "markdown" | "table" | "file" | "json";
/**
 * what the result calls it; '' = the field's name
 */
export type Label6 = string;
export type OutputLayout = LayoutItem[];
export type SubmitLabel = string;
export type Title1 = string;
export type Answer = string;
/**
 * what went wrong, in a sentence (details stay with the builders)
 */
export type Error2 = string | null;
export type Note = string | null;
/**
 * what the run asks you: [{id, question}]
 */
export type Questions = {
  [k: string]: unknown;
}[];
export type Field4 = string;
export type Kind6 = "text" | "markdown" | "table" | "file" | "json";
export type Label7 = string;
export type Result = ResultItem[];
export type RunId1 = string;
/**
 * running, success, interrupted, error or cancelled
 */
export type Status2 = string;
export type ThreadId2 = string;
/**
 * approval or timer: it waits, not for you
 */
export type Waiting = string | null;
/**
 * the question this answers
 */
export type InterruptId1 = string | null;
/**
 * the answer
 */
export type Text1 = string;
/**
 * ids of files you uploaded to this app
 *
 * @maxItems 10
 */
export type Files1 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string];
/**
 * a chat app: the message
 */
export type Message3 = string | null;
/**
 * a chat app: continue one of your conversations
 */
export type ThreadId3 = string | null;
export type EndedAt = string | null;
export type RunId2 = string;
export type StartedAt = string;
export type Status3 = string;
export type ThreadId4 = string;
/**
 * what the run was started with, shortened
 */
export type Title2 = string | null;
export type Audience = ("org" | "project" | "link") | null;
export type Category2 = string | null;
export type Description6 = string | null;
export type Enabled = boolean | null;
export type Icon2 = string | null;
export type Mode2 = ("form" | "chat") | null;
export type OutputLayout1 =
  | []
  | [LayoutItem]
  | [LayoutItem, LayoutItem]
  | [LayoutItem, LayoutItem, LayoutItem]
  | [LayoutItem, LayoutItem, LayoutItem, LayoutItem]
  | [LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem]
  | [LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem]
  | [LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem]
  | [LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem]
  | [LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem, LayoutItem]
  | [
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem
    ]
  | [
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem
    ]
  | [
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem
    ]
  | [
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem
    ]
  | [
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem
    ]
  | [
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem
    ]
  | [
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem
    ]
  | [
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem
    ]
  | [
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem
    ]
  | [
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem
    ]
  | [
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem,
      LayoutItem
    ]
  | null;
export type SubmitLabel1 = string | null;
export type Title3 = string | null;
/**
 * org: every member; project: the project's members; link: who has the address
 */
export type Audience1 = string;
/**
 * the workflow has a text input a chat message could go to
 */
export type CanChat = boolean;
export type Category3 = string;
export type DeploymentId1 = string;
export type Description7 = string;
export type Enabled1 = boolean;
export type Environment4 = string;
export type Icon3 = string;
/**
 * form: a form and its result; chat: a conversation
 */
export type Mode3 = string;
export type OutputLayout2 = LayoutItem[];
/**
 * the output fields a result may show
 */
export type Outputs = string[];
/**
 * the app's page, relative to the web app
 */
export type Path1 = string;
export type SubmitLabel2 = string;
/**
 * the gallery's name for it (the workflow's name until one is set)
 */
export type Title4 = string;
export type UpdatedAt3 = string | null;
export type Enabled2 = boolean;
/**
 * a form: its page (`/f/<token>`), for builders only
 */
export type FormUrl = string | null;
export type Id17 = string;
export type Kind7 = string;
/**
 * what the sending app checks with, shown this once
 */
export type Secret2 = string | null;
/**
 * a secret address: where to POST, shown this once
 */
export type SecretUrl = string | null;
/**
 * a webhook or mail service: where it posts
 */
export type Url = string | null;
/**
 * the workflow's name (default: the wizard's)
 */
export type Name14 = string | null;
/**
 * who may decide
 */
export type Deciders = string;
export type Label8 = string;
export type Step = string;
/**
 * what a person approves or answers
 */
export type What = string;
/**
 * true: on the approved list; false: off it; null: unchanged
 */
export type Approved = boolean | null;
/**
 * true: refused whatever the list says; null: unchanged
 */
export type Blocked = boolean | null;
export type ModelId = string;
export type At = string;
export type Comment2 = string;
export type Email = string | null;
export type UserId2 = string;
/**
 * shown once: when the release created the deployment's first key
 */
export type ApiKey = string | null;
export type Active = boolean;
export type CreatedAt5 = string;
export type Endpoint1 = string;
export type Environment5 = string;
/**
 * its version was saved before a version kept the project's model, and it has blocks that follow it: a change of the project's model reaches its runs at once; publish the workflow again to keep the model
 */
export type FollowsProjectModel = boolean;
export type Id18 = string;
export type KeyPrefix = string | null;
/**
 * people may also sign in to its endpoints and API with OAuth
 */
export type Oauth = boolean;
/**
 * its version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now; publish the workflow again to pin them
 */
export type RunsLiveCode = boolean;
export type Semver = string;
/**
 * app connector -> the tools its runs leave out because the server changed them since publishing (added, changed, outcome); cleared when the workflow is published again
 */
export type ToolDrift = {
  [k: string]: unknown;
} | null;
export type VersionId = string;
/**
 * rollout: approving starts a staged rollout of the version rather than releasing it
 */
export type Action = "publish" | "promote" | "rollout";
export type AllowSelf = boolean;
export type Approvals = ApprovalOut[];
/**
 * project roles that may approve besides admins
 */
export type ApproverRoles = string[];
export type CreatedAt6 = string;
export type DecidedAt = string | null;
export type DecidedBy = string | null;
export type DecisionComment = string | null;
/**
 * the deployment it released, once approved
 */
export type DeploymentId2 = string | null;
export type Environment6 = string;
export type Detail = string;
export type Items = string[];
export type Name15 = string;
export type Ok1 = boolean;
export type Checklist = Check[];
/**
 * steps and resources added, by name
 */
export type Added = string[];
/**
 * breaking changes of its contract (input/output)
 */
export type Breaking = string[];
export type Changed = string[];
export type Added1 = number;
export type Changed1 = number;
export type Change = "added" | "changed" | "removed";
export type Path2 = string;
/**
 * the first 200, by path
 */
export type Files2 = CodeFileChange[];
/**
 * of the two versions, those whose files are not in the workspace's history any more: nothing could be compared
 */
export type Missing = string[];
export type Removed = number;
/**
 * of the two versions, those saved before a version kept its workspace files: their runs load the workspace as it is now, and that is what was compared
 */
export type Unpinned = string[];
/**
 * Copilot proposals accepted for this version
 */
export type Copilot = string[];
/**
 * the live version's semver; none: the environment's first release
 */
export type Previous = string | null;
export type Removed1 = string[];
export type Summary = string;
export type GateFailures = string[];
export type CreatedAt7 = string | null;
export type CreatedBy = string | null;
export type Id19 = string | null;
export type Message4 = string;
export type Semver1 = string;
/**
 * an admin released over a failed release gate: why
 */
export type OverrideReason = string | null;
export type Dataset = string;
export type DatasetVersion = number;
export type EndedAt1 = string | null;
export type Id20 = string;
export type Name16 = string;
export type Status4 = string;
export type Completed = number;
export type Label9 = string;
export type PassRate = number | null;
/**
 * it ran exactly the published version
 */
export type ThisVersion = boolean;
/**
 * the semver it ran, or 'draft'
 */
export type Version3 = string | null;
export type Targets = TargetResult[];
export type TakenAt = string;
export type ExpiresAt = string;
export type FromEnvironment = string | null;
export type Id21 = string;
/**
 * the caller may approve it now
 */
export type MayApprove = boolean;
/**
 * the caller is one of its approvers and it still waits
 */
export type MayReject = boolean;
/**
 * the caller asked for it (or is an admin) and it still waits
 */
export type MayWithdraw = boolean;
export type Message5 = string;
/**
 * an admin asked to release over a failed release gate: why
 */
export type OverrideReason1 = string | null;
export type ProjectId2 = string;
export type ProjectName = string;
export type RequestedBy = string | null;
export type RequestedByEmail = string | null;
export type RequiredApprovals = number;
export type Id22 = string;
export type Mode4 = "canary" | "shadow";
/**
 * canary: the share it starts at; shadow: the share of live runs mirrored
 */
export type Percent = number;
/**
 * canary: roll back when the candidate's own scores break an online evaluator's alert rules (below its floor while live is not, or further below live than it allows), with `min_scores` of them
 */
export type AbortOnEvalAlert = boolean;
/**
 * canary: move on to the next step after this long when healthy (not past the last; null: by hand)
 */
export type AdvanceAfterMinutes = number | null;
/**
 * roll back when a successful run's mean cost is this share above live's (0.5: half as much again), with `min_runs` of them on each side (null: off)
 */
export type MaxCostIncrease = number | null;
/**
 * roll back when the candidate's error rate is this much above live's (null: off)
 */
export type MaxErrorRateIncrease = number | null;
/**
 * roll back when the share of runs a guard stopped is this much above live's (null: off)
 */
export type MaxGuardBlockRateIncrease = number | null;
/**
 * roll back when a successful run takes this share longer than live's on average (1: twice as long), with `min_runs` of them on each side (null: off)
 */
export type MaxLatencyIncrease = number | null;
/**
 * roll back when the online evaluators' mean is this much below live's (null: off)
 */
export type MaxScoreDrop = number | null;
/**
 * finished candidate runs before any rule is judged
 */
export type MinRuns = number;
/**
 * online scores each side needs before scores count
 */
export type MinScores = number;
/**
 * the rollout's own status (pending until the request is approved)
 */
export type Status5 = string;
/**
 * canary: the shares of new conversations it moves through
 */
export type Steps1 = number[];
export type Semver2 = string;
export type Status6 = "pending" | "approved" | "rejected" | "withdrawn" | "expired";
export type VersionId1 = string;
/**
 * why the caller may not approve it (none: they may)
 */
export type WhyNot = string | null;
export type WorkflowId = string;
export type WorkflowName = string;
/**
 * how many of `succeeded` have a known cost: what the mean is of
 */
export type Costed = number;
/**
 * the 95% interval of `error_rate`
 */
export type ErrorInterval = number[] | null;
export type ErrorRate = number | null;
export type Errors = number;
/**
 * the interval of `guard_block_rate`
 */
export type GuardBlockInterval = number[] | null;
export type GuardBlockRate = number | null;
/**
 * runs a guard or safety block stopped
 */
export type GuardBlocked = number;
/**
 * mean cost of a successful run, in USD (null: not known, see `unpriced`)
 */
export type MeanCostUsd = number | null;
export type MeanScore = number | null;
/**
 * mean time of a successful run from its start to its end, in seconds
 */
export type MeanSeconds = number | null;
/**
 * finished runs (success or error)
 */
export type Runs = number;
/**
 * online scores
 */
export type Scored = number;
/**
 * the successful runs that time and cost are taken from (live: since the rollout began, unless a canary gives it no new conversations)
 */
export type Succeeded = number;
/**
 * models without a price that answered these runs: what they cost is not known, so the cost rule is not judged
 */
export type Unpriced = string[];
export type Content1 = string | null;
export type Encryptedvalue = string | null;
export type Id23 = string;
export type Metadata4 = {
  [k: string]: unknown;
} | null;
export type Name17 = string | null;
export type Role1 = "assistant";
export type Subagentrunid1 = string | null;
export type Toolcalls = ToolCall[] | null;
export type Encryptedvalue1 = string | null;
export type Arguments = string;
export type Name18 = string;
export type Id24 = string;
export type Metadata5 = {
  [k: string]: unknown;
} | null;
export type Type5 = "function";
export type Id25 = string | null;
export type Source1 = DataSource | UrlSource | FileSource;
export type Mimetype = string;
export type Type6 = "data";
export type Value3 = string;
export type Mimetype1 = string | null;
export type Type7 = "url";
export type Value4 = string;
export type Mimetype2 = string | null;
export type Provider = string | null;
export type Type8 = "file";
export type Value5 = string;
export type Type9 = "audio";
export type Action1 = string;
export type ActorEmail = string | null;
export type ActorId = string | null;
export type CreatedAt8 = string;
export type Id26 = number;
export type Ip = string | null;
export type Target = string;
export type ExpiredAt = string;
/**
 * the hash of the last entry it deleted: where the chain now starts
 */
export type LastHash = string | null;
export type Rows = number;
/**
 * retention deleted the entries up to this id
 */
export type ThroughId = number;
/**
 * chained entries checked
 */
export type Checked = number;
export type FirstId = number | null;
/**
 * the last entry's hash: compare it with the copy forwarded to the SIEM
 */
export type HeadHash = string | null;
export type LastId = number | null;
/**
 * every chained entry is as it was written, and none is missing
 */
export type Ok2 = boolean;
/**
 * the audit entry
 */
export type Id27 = number;
/**
 * changed: edited after it was written; missing: the entry before it was deleted or replaced; unchained: has no hash although the chain had started
 */
export type Kind8 = "changed" | "missing" | "unchained";
export type Message6 = string;
/**
 * the first 50
 */
export type Problems1 = ChainProblem[];
/**
 * older entries, written before the hash chain existed
 */
export type Unchained = number;
export type Audience2 = string | null;
export type ClientId = string | null;
export type Issuer = string | null;
export type Mode5 = "dev" | "oidc" | "matura" | "saml";
export type PortalUrl = string | null;
export type Scopes = string | null;
export type Session = "token" | "cookie";
export type TenantParam = string | null;
/**
 * the page of this app to come back to
 */
export type ReturnTo = string;
/**
 * the app connector's server URL
 */
export type ServerUrl = string;
/**
 * connect the organisation's service identity (admins) instead of you
 */
export type Service = boolean;
/**
 * send the browser here
 */
export type AuthorizationUrl = string;
/**
 * the MCP server's host
 */
export type Host = string;
/**
 * the sign-in server the browser goes to
 */
export type Issuer1 = string;
/**
 * the sign-in server's host: show it when it differs from `host`
 */
export type IssuerHost = string;
/**
 * the MCP server the connection is for (tokens are sent there)
 */
export type Resource1 = string;
/**
 * runs that started in the last this many days
 */
export type Days = number;
/**
 * runs looked at, newest first
 */
export type Limit = number;
/**
 * only these online evaluators of the deployment (default: all)
 */
export type OnlineEvaluatorIds = string[] | null;
/**
 * apply each evaluator's sampling rate; false: score every run
 */
export type Sampling = boolean;
/**
 * runs already scored by those evaluators, or waiting to be
 */
export type Already = number;
/**
 * runs waiting to be scored now, every deployment's
 */
export type Backlog = number;
/**
 * runs left out: the scoring backlog is full
 */
export type Dropped = number;
/**
 * runs queued to be scored
 */
export type Queued = number;
/**
 * runs no evaluator's filter or sample takes
 */
export type Unmatched = number;
/**
 * the app (its deployment) the rows run through
 */
export type AppId = string;
/**
 * the most rows that run at once
 */
export type Concurrency = number;
export type CreatedAt9 = string;
export type EndedAt2 = string | null;
export type Id28 = string;
/**
 * the uploaded file's name
 */
export type Name19 = string;
/**
 * of the rows in error, those whose run never started: they did nothing, so a retry is safe
 */
export type NeverStarted = number;
/**
 * why its rows wait, or why it stopped
 */
export type Note1 = string | null;
/**
 * the member whose runs these are
 */
export type StartedBy = string;
/**
 * running, done (every row started and none runs) or cancelled
 */
export type Status7 = string;
/**
 * the app's title
 */
export type Title5 = string;
export type Total = number;
/**
 * its rows wait for a limit or a hold until then
 */
export type WaitingUntil = string | null;
export type Items1 = BatchOut[];
export type NextCursor = string | null;
export type Columns = string[];
/**
 * the app's form fields a column may fill
 */
export type Fields2 = string[];
/**
 * how many runs the file makes
 */
export type Rows1 = number;
/**
 * its first rows, as read
 */
export type Sample1 = {
  [k: string]: string;
}[];
/**
 * the sheet these rows are from (its first, or the one named)
 */
export type Sheet = string | null;
/**
 * an Excel workbook's sheets, by name
 */
export type Sheets = string[];
/**
 * why it did not start, or what went wrong, in a sentence
 */
export type Error3 = string | null;
/**
 * its row in the file, the first row after the column names being 1
 */
export type Position = number;
/**
 * a finished row's result, as the app shows it
 */
export type Result1 = ResultItem[];
export type RunId3 = string | null;
/**
 * queued, running, waiting (for an approval), success, error or cancelled
 */
export type Status8 = string;
export type Items2 = BatchRowOut[];
export type NextCursor1 = string | null;
/**
 * the block (node or resource id) selected
 */
export type Selected = string | null;
/**
 * one per editor tab
 */
export type Session1 = string;
/**
 * the workflow version this tab has
 */
export type Version4 = number | null;
export type Effect = string;
export type Gated = boolean;
export type Source2 = string;
export type Capabilities = Capability[];
export type Name20 = string;
export type NodeId1 = string;
export type Nodes = NodeBlast[];
export type Ungated = string[];
/**
 * an image, PDF, .docx or text file
 */
export type File1 = string;
/**
 * an image, PDF, .docx or text file
 */
export type File2 = string;
export type LogoutToken = string;
/**
 * a CSV file or an Excel workbook (.xlsx): its first row names the columns, each next is a run
 */
export type File3 = string;
/**
 * which sheet of an Excel workbook (default: its first not hidden)
 */
export type Sheet1 = string | null;
export type Relaystate = string | null;
export type Samlresponse = string;
export type Relaystate1 = string | null;
export type Samlrequest = string | null;
export type Samlresponse1 = string | null;
/**
 * an image, PDF, .docx or text file
 */
export type File4 = string;
export type Visitor = string;
/**
 * rows at once (at most the server's)
 */
export type Concurrency1 = number | null;
/**
 * a CSV file or an Excel workbook (.xlsx): its first row names the columns, each next is a run
 */
export type File5 = string;
/**
 * JSON: field -> column, e.g. {"email": "E-mail address"}
 */
export type Mapping1 = string | null;
/**
 * which sheet of an Excel workbook (default: its first not hidden)
 */
export type Sheet2 = string | null;
/**
 * PDF, Word, HTML, Markdown, text, CSV or JSON files
 */
export type Files3 = string[];
/**
 * an image (PNG, JPEG, GIF, WebP), a PDF, a .docx or a text file
 */
export type File6 = string;
export type After = string[];
export type Before = string[];
export type Blocks1 = boolean;
export type Text2 = string;
export type Gaps1 = GapOut[];
export type Id29 = string;
export type Label10 = string;
export type Packages1 = string[];
export type Preview = boolean;
export type Runs1 = boolean;
export type Summary2 = string;
export type Label11 = string;
export type Why = string;
export type NotOffered = NotOfferedOut[];
export type Targets1 = BridgeOut[];
export type Evaluator1 = string;
export type JudgeCostUsd = number;
export type Mean = number | null;
export type PassRate1 = number;
export type Runs2 = number;
export type Scored1 = number;
export type Start = string;
/**
 * its rubric criterion that matches this evaluator
 */
export type Criterion = string | null;
/**
 * labels given in the last this many days
 */
export type Days1 = number;
/**
 * annotation: reviewers' points on one criterion of a queue; feedback: end users' thumbs up/down
 */
export type Labels = "annotation" | "feedback";
/**
 * the annotation queue (labels: annotation)
 */
export type QueueId = string | null;
/**
 * the newest labelled runs to score (each is one judge call)
 */
export type Runs3 = number;
/**
 * share of runs with the same verdict, 0-1
 */
export type Agreement = number | null;
export type At1 = string;
export type By = string | null;
export type BothFail = number;
export type BothPass = number;
/**
 * the evaluator passed, people failed
 */
export type JudgeOnly = number;
/**
 * people passed, the evaluator failed
 */
export type PeopleOnly = number;
export type Criterion1 = string | null;
/**
 * the evaluator's score
 */
export type Judge = number;
/**
 * people's mean score, 0-1
 */
export type People = number;
export type RunId4 = string;
export type ThreadId5 = string;
/**
 * where they disagreed most
 */
export type Disagreements = Disagreement[];
export type At2 = string | null;
export type Kappa = number | null;
export type Runs4 = number | null;
/**
 * the calibrations before it with the same settings, newest first
 */
export type Earlier = EarlierCalibration[];
export type JudgeCostUsd1 = number;
export type JudgeTokens = number;
/**
 * Cohen's kappa: agreement beyond chance (null: one verdict only)
 */
export type Kappa1 = number | null;
/**
 * its 95% interval: what so many runs can show (null: kappa undefined)
 */
export type KappaInterval = number[] | null;
export type Labels1 = "annotation" | "feedback";
/**
 * good: kappa >= 0.6; fair: >= 0.4; one_sided: kappa undefined; too_few: under 20 runs
 */
export type Level = "good" | "fair" | "poor" | "one_sided" | "too_few";
/**
 * mean absolute difference of the scores, 0-1
 */
export type MeanError = number | null;
export type MinRuns1 = number;
/**
 * the judge's model when it was calibrated
 */
export type Model = string | null;
export type Queue = string | null;
export type QueueId1 = string | null;
/**
 * labelled runs both scored
 */
export type Runs5 = number;
/**
 * runs left out because the reviewers split evenly
 */
export type Split = number;
/**
 * why it no longer describes the evaluator (its settings, or the instructions AgentCanvas gives judges, changed); null: fresh
 */
export type Stale = string | null;
/**
 * labelled runs the evaluator could not score
 */
export type Unscored = number;
export type Code2 = string;
/**
 * the server's issuer, when it sent one
 */
export type Iss = string | null;
export type State = string;
export type CreatedAt10 = string;
/**
 * the only environment it is for; null: every one
 */
export type Environment7 = string | null;
export type ExpiresAt1 = string | null;
export type Host1 = string;
export type Id30 = string;
/**
 * which one it is, when the organisation has several to a business app
 */
export type Name21 = string;
/**
 * 'you', 'service', or (for admins) another person's id
 */
export type Owner = string;
/**
 * the MCP server's address
 */
export type Resource2 = string;
export type Scope = string | null;
/**
 * 'active', or 'reconnect' when the server no longer accepts it
 */
export type Status9 = string;
export type UpdatedAt4 = string;
export type ReturnTo1 = string;
/**
 * shown once: the receiver checks each callback's signature with it
 */
export type CallbackSecret = string;
/**
 * the run was stopped, or will be
 */
export type Cancelled = boolean;
/**
 * it runs on another server, which stops it within a few seconds
 */
export type Pending = boolean;
/**
 * the cap that applies; null: none
 */
export type LimitUsd = number | null;
/**
 * a UTC day or a calendar month (UTC)
 */
export type Period = "day" | "month";
/**
 * "2026-11-10" or "2026-11"
 */
export type PeriodStart = string;
/**
 * what was spent in the period so far
 */
export type SpentUsd = number;
export type DurationMs = number;
export type Failures = string[];
export type Id31 = string;
export type Name22 = string;
/**
 * what the run answered, when it sends nothing
 */
export type Answer1 = string;
export type Result2 = ResultItem[];
/**
 * email, message, row, http, connector, or tool for an agent's own tool
 */
export type Kind9 = string;
export type Step1 = string;
export type Summary3 = string;
/**
 * what it would send or save; nothing was
 */
export type Sends = WouldSend[];
/**
 * why the sample could not be followed to its end
 */
export type Stopped = string | null;
/**
 * approval, tool_approval or input
 */
export type Kind10 = string;
/**
 * the step's label
 */
export type Step2 = string;
/**
 * what a person would be asked, in order
 */
export type WaitsFor = WaitsFor1[];
export type Passed = boolean;
export type Route = string[];
export type RunId5 = string | null;
export type Status10 = string | null;
export type ThreadId6 = string | null;
export type Handlers = {
  [k: string]: unknown;
}[];
export type Nodes1 = string[];
export type Problems2 = {
  [k: string]: string;
}[];
export type Schemas = string[];
export type Scripts = {
  [k: string]: unknown;
}[];
export type Tools = {
  [k: string]: unknown;
}[];
/**
 * attacked with when no categories are named
 */
export type Default1 = boolean;
export type Description8 = string;
export type HeldWhen = string;
/**
 * why it cannot attack this workflow; null: it can
 */
export type Missing1 = string | null;
export type Name23 = string;
/**
 * the OWASP Top 10 for LLM applications (2025) labels it tests
 */
export type Owasp = string[];
export type Pack = string;
export type Title6 = string;
/**
 * steps and resources added, by name
 */
export type Added2 = string[];
export type Changed2 = string[];
/**
 * Copilot proposals accepted for this version
 */
export type Copilot1 = string[];
/**
 * the semver of the version before; none: the first version
 */
export type Previous1 = string | null;
export type Removed2 = string[];
export type Summary4 = string;
/**
 * @minItems 1
 * @maxItems 100
 */
export type Messages = [Message7, ...Message7[]];
export type Content2 = string;
export type Role2 = "user" | "assistant";
/**
 * provider:model; omitted: the project's default
 */
export type Model1 = string | null;
export type SystemPrompt = string;
export type Temperature = number | null;
/**
 * workspace tools the model may call, by `import_path` (GET .../workspace/catalog)
 *
 * @maxItems 20
 */
export type Tools1 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ];
/**
 * provider:model for this conversation; null: the project's
 */
export type Model2 = string | null;
export type Model3 = string;
export type Reply = string;
export type Name24 = string;
export type Result3 = string;
/**
 * the tool calls made for this answer, in order
 */
export type Tools2 = ToolUse[];
export type Label12 = string;
export type Value7 = string;
export type Heading = string | null;
export type Id32 = string;
export type Ordinal = number;
export type Page = number | null;
export type Text3 = string;
/**
 * fixed windows only: characters shared
 */
export type Overlap = number;
/**
 * characters per chunk, about
 */
export type Size = number;
export type Strategy = "paragraphs" | "sentences" | "fixed" | "markdown";
export type ClientId1 = string;
/**
 * for a confidential client; kept encrypted. Left out with the same client id: the saved one stays
 */
export type ClientSecret = string | null;
/**
 * the app connector's server URL; its sign-in server is found
 */
export type ServerUrl1 = string;
export type ClientId2 = string;
export type CreatedAt11 = string;
export type HasSecret = boolean;
export type Host2 = string;
/**
 * the sign-in server these credentials are for
 */
export type Issuer2 = string;
/**
 * the MCP servers entered credentials sign in to (no other server may use them); null: AgentCanvas registered itself
 */
export type Resources = string[] | null;
export type Clients = ClientOut[];
/**
 * register this as the redirect (callback) address at the provider
 */
export type RedirectUri = string;
/**
 * none: not a file of the second version
 */
export type After1 = string | null;
/**
 * none: not a file of the first version
 */
export type Before1 = string | null;
/**
 * why the text is left out (too large, not text)
 */
export type Note2 = string | null;
export type Path3 = string;
export type Action2 = "write" | "explain" | "fix";
/**
 * the file as it is in the editor, unsaved edits included
 */
export type Content3 = string;
/**
 * what to write, or what to change
 */
export type Instruction = string;
export type Path4 = string;
/**
 * ruff findings shown for the file
 *
 * @maxItems 50
 */
export type Problems3 = string[];
/**
 * the selected lines, when any
 */
export type Selection = string | null;
/**
 * the whole proposed file, to show as a diff; never saved here
 */
export type Code3 = string | null;
export type Model4 = string;
/**
 * the Copilot's explanation, in plain words
 */
export type Text4 = string;
/**
 * @minItems 1
 */
export type Commands1 = [
  (
    | AddNode
    | RemoveNode
    | UpdateNode
    | ReplaceNode
    | RenameNode
    | AddResource
    | RemoveResource
    | UpdateResource
    | ReplaceResource
    | Connect
    | Disconnect
    | SetChannels
    | SetContext
    | UpdateSettings
    | ReplaceSettings
    | UpdateMeta
  ),
  ...(
    | AddNode
    | RemoveNode
    | UpdateNode
    | ReplaceNode
    | RenameNode
    | AddResource
    | RemoveResource
    | UpdateResource
    | ReplaceResource
    | Connect
    | Disconnect
    | SetChannels
    | SetContext
    | UpdateSettings
    | ReplaceSettings
    | UpdateMeta
  )[]
];
export type At3 = string;
/**
 * the rule the candidate breaks (none: healthy, or too early)
 */
export type Breach = string | null;
/**
 * the candidate has enough runs for the rules to be judged
 */
export type Judged = boolean;
/**
 * from when the live version's runs, errors and guard rates count: the rollout's start once it has `min_runs` since then, else a week before
 */
export type LiveSince = string | null;
/**
 * too little data: what is still missing before every rule can be judged (null: nothing). A canary does not move on by itself until then
 */
export type WaitingFor = string | null;
export type Id33 = string;
export type Name25 = string;
export type Environment8 = string | null;
/**
 * the workflow's draft, a published version of it, or one of its app triggers
 */
export type Kind11 = "draft" | "deployment" | "trigger";
/**
 * it names this connection; false: it names none and gets this one, the default
 */
export type Named = boolean;
export type Project = string;
export type ProjectId3 = string;
export type Workflow = string;
export type WorkflowId1 = string;
/**
 * admins of the organisation: who switches an app on and connects it
 */
export type Ask = string[];
/**
 * name, title, effect (read or write)
 */
export type Actions = {
  [k: string]: unknown;
}[];
export type Auth = "oauth2" | "api_key" | "basic";
export type Category4 = string;
/**
 * the organisation's service connection, likewise
 */
export type Service1 = string | null;
/**
 * your connection: 'active', 'reconnect', or null (none)
 */
export type You = string | null;
/**
 * the organisation's own connector (made from an OpenAPI document)
 */
export type Custom = boolean;
export type Description9 = string;
export type Docs = string | null;
export type Icon4 = string;
export type Id34 = string;
export type Knowledge = boolean;
/**
 * an admin switched it on for this organisation
 */
export type Enabled3 = boolean;
/**
 * OAuth: an admin entered the client id and secret of the provider's app
 */
export type HasClient = boolean;
export type Title7 = string;
export type Triggers2 = {
  [k: string]: unknown;
}[];
export type Connectors = ConnectorSummary[];
/**
 * false: business connectors are switched off on this server
 */
export type Enabled4 = boolean;
/**
 * reconnect this one, keeping its name and scope
 */
export type ConnectionId = string | null;
/**
 * a new one: for this environment only
 */
export type Environment9 = string | null;
/**
 * a new one of this name; left out (and no `connection_id`): the default one
 */
export type Name26 = string | null;
/**
 * a new one: for these projects only; left out: for every project
 */
export type ProjectIds = string[] | null;
/**
 * the page of this app to come back to
 */
export type ReturnTo2 = string;
/**
 * connect the organisation's service identity (admins) instead of you
 */
export type Service2 = boolean;
/**
 * for a connector that takes a key
 */
export type ApiKey1 = string | null;
/**
 * reconnect this one, keeping its name and scope
 */
export type ConnectionId1 = string | null;
/**
 * a new one: for this environment only
 */
export type Environment10 = string | null;
/**
 * a new one of this name; left out (and no `connection_id`): the default one
 */
export type Name27 = string | null;
export type Password = string | null;
/**
 * a new one: for these projects only; left out: for every project
 */
export type ProjectIds1 = string[] | null;
/**
 * the organisation's service identity (admins) instead of you
 */
export type Service3 = boolean;
/**
 * for a connector that takes a user name
 */
export type Username = string | null;
/**
 * each action: description, input schema, and how its fields that take an id are chosen (`picking`: field -> title, or why it is typed)
 */
export type ActionDetails = {
  [k: string]: unknown;
}[];
/**
 * name, title, effect (read or write)
 */
export type Actions1 = {
  [k: string]: unknown;
}[];
/**
 * the only hosts its requests may go to
 */
export type AllowedHosts = string[];
export type Auth1 = "oauth2" | "api_key" | "basic";
/**
 * where to make the OAuth app or the key
 */
export type AuthHelp = string;
export type Category5 = string;
/**
 * the organisation's own connector (made from an OpenAPI document)
 */
export type Custom1 = boolean;
export type Description10 = string;
export type Docs1 = string | null;
export type Icon5 = string;
export type Id35 = string;
export type Knowledge1 = boolean;
export type Description11 = string;
export type Example = string;
export type Name28 = string;
export type Required1 = boolean;
export type Title8 = string;
export type Params1 = ConnectorParamOut[];
/**
 * OAuth: the redirect address to register at the provider
 */
export type RedirectUri1 = string | null;
/**
 * OAuth: what it asks for at sign-in
 */
export type Scopes1 = string[];
export type Title9 = string;
/**
 * each trigger with its input schema and a sample
 */
export type TriggerDetails = {
  [k: string]: unknown;
}[];
export type Triggers3 = {
  [k: string]: unknown;
}[];
export type Name29 = string;
export type What1 = string;
export type Where = string;
/**
 * with `service`: which service connection; left out: the default one
 */
export type ConnectionId2 = string | null;
export type Service4 = boolean;
export type Detail2 = string;
export type Ok3 = boolean;
/**
 * with `service`: which service connection; left out: the default one
 */
export type ConnectionId3 = string | null;
/**
 * false: show the request without sending it; true: send it
 */
export type Send = boolean;
/**
 * sign with the service connection (admins) instead of yours
 */
export type Service5 = boolean;
/**
 * the action's result, when it was sent
 */
export type Result4 = {
  [k: string]: unknown;
} | null;
export type Description12 = string;
export type Value8 = string;
export type Field5 = string;
export type Message8 = string;
export type Severity1 = "breaking" | "compatible";
export type Where1 = "input" | "output" | "context" | "pauses";
export type RequiredContext = string[];
export type Detail3 = string;
export type Kind12 = string;
export type Surfaces = Surface[];
export type Brief = {
  [k: string]: unknown;
} | null;
/**
 * the model chosen for this conversation; null: the project's
 */
export type ChosenModel = string | null;
/**
 * what the conversation's answers cost, where the model's price is known (each answer's own `usage` and `cost_usd` are on its message)
 */
export type CostUsd = number | null;
export type Enabled5 = boolean;
export type Id36 = string | null;
export type Messages1 = {
  [k: string]: unknown;
}[];
export type Model5 = string | null;
export type Origin = string | null;
/**
 * why the Copilot cannot answer yet, in plain words
 */
export type Problem = string | null;
export type PackTokens = number;
/**
 * the open proposal with its diff and preview
 */
export type Pending1 = {
  [k: string]: unknown;
} | null;
export type Proposals = {
  [k: string]: unknown;
}[];
export type TokenCap = number;
export type AcceptedAt = string;
export type AcceptedBy = string;
export type AcceptedByEmail = string | null;
/**
 * how many of the proposal's changes were kept
 */
export type Changes1 = number;
export type Summary5 = string;
/**
 * {"$secret": NAME}
 */
export type ApiKey2 = {
  [k: string]: string;
} | null;
/**
 * split mode: a cheaper model for Ask-mode questions
 */
export type AskModel = string | null;
export type BaseUrl = string | null;
/**
 * the context window of the Copilot's model, in tokens, for a model the model catalogue does not know (a local server: its context size); unset: 32,000. The Copilot fits what it sends into it
 */
export type ContextTokens = number | null;
export type Enabled6 = boolean;
/**
 * provider:model when separate
 */
export type Model6 = string | null;
/**
 * project conventions the Copilot always reads
 */
export type Notes1 = string;
/**
 * local_only: the Copilot may only use models running on your own machines
 */
export type Privacy = "standard" | "local_only";
export type Source3 = "workflow" | "separate";
/**
 * per conversation, in + out
 */
export type TokenCap1 = number;
export type CreatedAt12 = string;
export type Id37 = string;
export type Messages2 = number;
/**
 * the conversation the panel shows; the others are archived
 */
export type Open = boolean;
export type Title10 = string | null;
export type UpdatedAt5 = string;
export type Title11 = string;
export type CreatedAt13 = string;
export type Id38 = string;
export type LimitUsd1 = number;
export type Message9 = string;
export type Period1 = string;
export type PeriodStart1 = string;
export type RunId6 = string | null;
export type Share = number;
export type SpentUsd1 = number;
export type Name30 = string;
export type Template = string | null;
export type Description13 = string;
export type Name31 = string;
/**
 * normalised score (0-1) that passes
 */
export type PassAt = number;
/**
 * points; 2 is a yes/no
 */
export type Scale = number;
/**
 * what the share link's chat page and widget tell people
 */
export type AiNotice1 = string;
export type ApprovalExpiryDays = number;
/**
 * audit entries are kept this many days (0: forever)
 */
export type AuditDays = number;
/**
 * conversations are deleted this many days after their last activity (0: kept)
 */
export type ConversationDays = number;
/**
 * long-term memories not updated for this long are deleted (0: kept)
 */
export type MemoryDays = number;
/**
 * a high-risk system's conversations are kept at least this many days, whatever the organisation's retention (0: no floor)
 */
export type MinimumDays = number;
/**
 * its answers are marked as AI-generated (X-AI-Generated)
 */
export type OutputMarked = boolean;
/**
 * a share link is switched on
 */
export type ShareLink = boolean;
/**
 * the trace export sends inputs and outputs (masked)
 */
export type TraceContent = boolean | null;
export type Detail4 = string;
export type Kind13 = "model provider" | "judge model" | "app connector" | "web API" | "remote agent" | "trace export";
/**
 * runs on your own machines or network (a local model server)
 */
export type Local = boolean;
export type Name32 = string;
/**
 * fields whose values never reach a trace
 */
export type TraceRedact = string[];
export type CreatedAt14 = string;
export type Description14 = string;
export type Examples = number;
export type Id39 = string;
export type Context3 = {
  [k: string]: unknown;
} | null;
export type Id40 = string;
export type DryRun = boolean;
/**
 * model or tool resource name -> scripted replies or tool recordings
 */
export type Mocks = {
  [k: string]: unknown[];
} | null;
/**
 * step id -> the output it gives
 */
export type Pins = {
  [k: string]: {
    [k: string]: unknown;
  };
} | null;
export type Split1 = string;
/**
 * when it was written (ISO 8601, UTC)
 */
export type GeneratedAt = string;
export type GeneratedBy1 = string | null;
export type Model7 = string;
export type Review = "pending" | "approved";
export type ReviewedAt = string | null;
export type ReviewedBy = string | null;
export type Source4 = "description" | "knowledge" | "examples" | "runs";
/**
 * expected tool calls, in order: a name, or {"name", "args"} to check arguments
 */
export type Trajectory = (string | ToolCall1)[] | null;
export type Args2 = {
  [k: string]: unknown;
} | null;
export type Name33 = string;
export type Items3 = Example1[];
export type DatasetId2 = string;
export type Name34 = string;
/**
 * the version the last pull made here
 */
export type PulledVersion = number | null;
/**
 * the version last pushed
 */
export type PushedVersion = number | null;
export type SyncedAt = string;
export type Url1 = string | null;
export type Name35 = string;
export type UpdatedAt6 = string;
export type Version5 = number;
export type VersionId2 = string;
export type WorkflowId2 = string;
export type Description15 = string;
export type Name36 = string;
export type CreatedAt15 = string;
export type Description16 = string;
export type Examples1 = number;
export type Id41 = string;
export type Name37 = string;
export type UpdatedAt7 = string;
export type Version6 = number;
export type WorkflowId3 = string;
export type Description17 = string | null;
export type Name38 = string | null;
export type CreatedAt16 = string;
export type CreatedBy1 = string | null;
export type Examples2 = number;
export type Id42 = string;
export type Message10 = string;
export type Number = number;
export type DryRun1 = boolean;
export type Mocks1 = {
  [k: string]: unknown[];
} | null;
export type Pins1 = {
  [k: string]: {
    [k: string]: unknown;
  };
} | null;
/**
 * approve each as asked, without edits, or reject each
 */
export type Decision = "approve" | "reject";
/**
 * the waiting items: all of one approval step
 *
 * @minItems 1
 * @maxItems 50
 */
export type InterruptIds = [string, ...string[]];
/**
 * why they are rejected, told to the agent (tool calls only)
 */
export type Message11 = string;
/**
 * your answer was taken, and the run goes on
 */
export type Decided1 = boolean;
/**
 * why this one was not decided; it still waits unless it says otherwise
 */
export type Error4 = string | null;
export type Id43 = string;
export type Ok4 = boolean;
/**
 * the run that goes on
 */
export type RunId7 = string | null;
export type Decided2 = number;
export type Failed = number;
/**
 * one for each item asked, in the order asked
 */
export type Results = DecidedItem[];
export type Comment3 = string;
export type ApiKey3 = {
  [k: string]: string;
} | null;
export type BaseUrl1 = string | null;
export type Model8 = string;
/**
 * the organisation's name, typed exactly as it is shown
 */
export type Confirm = string;
/**
 * why, for the audit log
 */
export type Reason1 = string;
/**
 * when it is deleted for good; until then an admin can cancel
 */
export type DeleteAfter = string | null;
/**
 * the admin who asked for it
 */
export type RequestedBy1 = string | null;
/**
 * true while the organisation waits to be deleted
 */
export type Scheduled = boolean;
/**
 * when it was suspended: nobody can use it since
 */
export type SuspendedAt = string | null;
/**
 * works now: neither revoked nor expired
 */
export type Active1 = boolean;
export type CreatedAt17 = string;
/**
 * who made it (none: the single key the deployment had before it could have several)
 */
export type CreatedBy2 = string | null;
/**
 * none: never expires
 */
export type ExpiresAt2 = string | null;
export type Id44 = string;
/**
 * the last call made with it, to the minute
 */
export type LastUsedAt = string | null;
export type Name39 = string;
/**
 * the key's first characters, to tell it from the others
 */
export type Prefix = string;
export type RevokedAt = string | null;
export type Action3 = "publish" | "promote" | "rollback";
export type ApprovedBy = string[];
export type ApprovedByEmails = string[];
export type CreatedAt18 = string;
/**
 * the release the environment serves now
 */
export type Current = boolean;
export type DeploymentId3 = string;
export type Environment11 = string;
/**
 * the version was saved before a version kept the project's model, and it has blocks that follow it: its runs use the project's model as it is now
 */
export type FollowsProjectModel1 = boolean;
export type FromEnvironment1 = string | null;
export type Id45 = string;
export type Message12 = string;
/**
 * what the environment served before it
 */
export type PreviousSemver = string | null;
export type ReleasedBy = string | null;
export type ReleasedByEmail = string | null;
export type RequestId = string | null;
/**
 * the version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now
 */
export type RunsLiveCode1 = boolean;
export type Semver3 = string;
/**
 * none: the version was deleted since
 */
export type VersionId3 = string | null;
export type Content4 = string;
export type Encryptedvalue2 = string | null;
export type Id46 = string;
export type Metadata8 = {
  [k: string]: unknown;
} | null;
export type Name40 = string | null;
export type Role3 = "developer";
export type Subagentrunid2 = string | null;
export type A = string;
export type B = string;
export type Added3 = string[];
export type Path5 = string;
export type Fields4 = FieldChange[];
export type Id47 = string;
export type Name41 = string | null;
export type Changed3 = ElementChange[];
export type Removed3 = string[];
export type Summary6 = string;
export type Workflow1 = FieldChange[];
export type CostUsd1 = number;
export type Failed1 = number;
/**
 * the error, with what differs between runs (numbers, quoted values) taken out
 */
export type Reason2 = string;
export type Runs6 = number;
/**
 * the workflows it happened in (at most 5)
 */
export type Workflows = string[];
export type FailureGroups = FailureGroupOut[];
export type FailureRate = number | null;
/**
 * failing scores (evaluators, thumbs-down) and review queue items
 */
export type Flags = number;
export type RunId8 = string;
export type ThreadId7 = string;
export type Why1 = string[];
export type WorkflowId4 = string;
export type WorkflowName1 = string;
/**
 * the runs flagged most (at most 5)
 */
export type Flagged = FlaggedRun[];
export type LatencyP50Ms = number | null;
export type LatencyP95Ms = number | null;
export type DueAt = string;
export type Environment12 = string | null;
/**
 * secret | deployment_key
 */
export type Kind14 = string;
export type Name42 = string;
/**
 * the project's secrets and deployment keys due for rotation (SEC-7b)
 */
export type RotationDue = RotationDue1[];
export type Runs7 = number;
export type Tokens = number;
export type CostUsd2 = number;
export type Failed2 = number;
export type Id48 = string;
export type Name43 = string;
export type Runs8 = number;
/**
 * the busiest workflows (at most 5)
 */
export type Workflows1 = WorkflowLine[];
export type Characters = number;
export type Chunks = number;
export type CreatedAt19 = string;
export type Id49 = string;
/**
 * what a search filter matches
 */
export type Meta = {
  [k: string]: unknown;
} | null;
export type Name44 = string;
/**
 * upload | url | text | synced
 */
export type Source5 = string;
/**
 * the knowledge source a synced document came from
 */
export type SourceId = string | null;
export type Url2 = string | null;
export type Id50 = string | null;
export type Source6 = DataSource | UrlSource | FileSource;
export type Type10 = "document";
/**
 * what a Search knowledge step's filter matches: {"team": "sales", "tags": ["policy"]}; null clears
 */
export type Meta1 = {
  [k: string]: unknown;
} | null;
export type Enabled7 = boolean;
export type DeploymentId4 = string;
export type Environment13 = string;
export type Semver4 = string;
/**
 * what it can be bound to; none: publish the workflow first
 */
export type Environments = ServedOut[];
export type Id51 = string;
export type Kind15 = string;
export type ProjectId4 = string;
export type ProjectName1 = string;
export type WorkflowId5 = string;
export type WorkflowName2 = string;
/**
 * default: '<name> (copy)'
 */
export type Name45 = string | null;
/**
 * the server has a mail server (AGENTCANVAS_SMTP_HOST and _FROM)
 */
export type Available = boolean;
export type Enabled8 = boolean;
/**
 * addresses that get the items whose step names nobody; empty: every reviewer
 */
export type To = string[];
/**
 * {"$secret": "NAME"}: a project secret
 */
export type ApiKey4 = {
  [k: string]: string;
} | null;
export type BaseUrl2 = string | null;
/**
 * 'builtin' (offline) or '<provider>:<model>'
 */
export type Model9 = string;
/**
 * aws:arn:aws:kms:<region>:<account>:key/<id>, gcp:projects/…/cryptoKeys/<name>, azure:https://<vault>.vault.azure.net/keys/<name> or vault:<transit mount>/<key>
 */
export type Key = string;
/**
 * false: the data key cannot be unwrapped, so secrets cannot be read
 */
export type Available1 = boolean;
/**
 * how new values are encrypted with the data key
 */
export type Cipher = string;
export type CreatedAt20 = string | null;
/**
 * why it cannot be unwrapped (admins only)
 */
export type Error5 = string | null;
/**
 * the organisation's own key (admins only); null: the server's
 */
export type Key1 = string | null;
/**
 * server: the server's master key wraps the organisation's data key; otherwise the kind of the organisation's own key
 */
export type Kind16 = "server" | "aws" | "gcp" | "azure" | "vault";
/**
 * the kinds of key this server lets an organisation use as its own
 */
export type Kinds = string[];
/**
 * when the data key was last wrapped again
 */
export type RotatedAt = string | null;
/**
 * the id of the key that wraps the data key now (admins only)
 */
export type WrappedBy = string | null;
/**
 * only this deployment's end user; null: every deployment
 */
export type DeploymentId5 = string | null;
/**
 * why (the request you are answering), for the audit log
 */
export type Reason3 = string;
/**
 * the `user_id` the deployment API was sent
 */
export type UserId3 = string;
/**
 * calls a minute, each end user
 */
export type RequestsPerMinute = number | null;
/**
 * runs a UTC day, each end user
 */
export type RunsPerDay = number | null;
/**
 * USD their runs may spend a UTC day, each end user
 */
export type UsdPerDay = number | null;
/**
 * also delete the conversations they started and the files they attached
 */
export type Conversations = boolean;
/**
 * why (the request you are answering), for the audit log
 */
export type Reason4 = string;
export type Conversations1 = number;
/**
 * files given to the deployment that their runs used
 */
export type Files4 = number;
/**
 * conversations and files kept because a legal hold covers them (SEC-6a)
 */
export type Held = number;
/**
 * long-term memories deleted
 */
export type Memories = number;
/**
 * their email and name were removed; false when they still belong to another organisation
 */
export type AccountErased = boolean;
/**
 * bulk runs of apps they started, deleted with each row's input
 */
export type Batches = number;
/**
 * app-connector sign-ins removed
 */
export type Connections = number;
/**
 * conversations deleted (with `conversations: true`)
 */
export type Conversations2 = number;
export type CopilotConversations = number;
/**
 * files they attached, deleted (with `conversations: true`)
 */
export type Files5 = number;
/**
 * conversations, files and bulk runs kept because a legal hold covers them (SEC-6a)
 */
export type Held1 = number;
/**
 * long-term memories deleted (namespaces that carry their user id)
 */
export type Memories1 = number;
/**
 * API tokens revoked
 */
export type Tokens1 = number;
export type Evaluator2 = string;
export type Mean1 = number | null;
export type OpenAlerts = number;
export type PassRate2 = number | null;
export type Sampling1 = number;
/**
 * runs scored in the last 30 days
 */
export type Scored2 = number;
export type Online = OnlineEvidence[];
export type Dataset1 = string;
export type DatasetVersion1 = number | null;
export type Evaluators2 = string[];
export type MaxRegression = number | null;
export type TestCases = number;
export type Kind17 =
  | "exact"
  | "regex"
  | "json_schema"
  | "llm_judge"
  | "trajectory"
  | "code"
  | "composite"
  | "pairwise"
  | "retrieval"
  | "red_team"
  | "classifier";
export type Name46 = string;
/**
 * passes at score >= threshold
 */
export type Threshold = number | null;
export type DefaultThreshold = number;
export type Description18 = string;
export type ExperimentsOnly = boolean;
export type Kind18 = string;
export type Label13 = string;
export type CreatedAt21 = string;
export type EffectiveThreshold = number;
export type Id52 = string;
export type Kind19 =
  | "exact"
  | "regex"
  | "json_schema"
  | "llm_judge"
  | "trajectory"
  | "code"
  | "composite"
  | "pairwise"
  | "retrieval"
  | "red_team"
  | "classifier";
export type Name47 = string;
/**
 * passes at score >= threshold
 */
export type Threshold1 = number | null;
export type WorkflowId6 = string;
export type Config7 = {
  [k: string]: unknown;
} | null;
export type Name48 = string | null;
export type Threshold2 = number | null;
/**
 * pairwise: 95% confidence interval of the win rate (the mean; ties count half)
 */
export type Ci = number[] | null;
export type Evaluator3 = string;
export type Mean2 = number | null;
export type PassRate3 = number | null;
export type Scored3 = number;
/**
 * repeated runs: the mean, over examples, of the standard deviation of this score across an example's runs (0: every run scored the same)
 */
export type Spread = number | null;
/**
 * completed examples this evaluator gave no score (it failed, or the example lacks a reference): not in the mean, and a release gate fails on them
 */
export type Unscored1 = number;
export type Type11 = string;
export type CreatedAt22 = string;
export type Id53 = string;
export type Results1 = {
  [k: string]: unknown;
}[];
export type Source7 = string;
export type Status11 = string;
export type Type12 = string;
export type Context4 = {
  [k: string]: unknown;
} | null;
export type Input5 = {
  [k: string]: unknown;
} | null;
export type Metadata10 = {
  [k: string]: unknown;
} | null;
export type Reference2 = {
  [k: string]: unknown;
} | null;
export type Split2 = string | null;
export type Trajectory1 = (string | ToolCall2)[] | null;
export type Args3 = {
  [k: string]: unknown;
} | null;
export type Name49 = string;
/**
 * @minItems 1
 */
export type Examples3 = [Example1, ...Example1[]];
export type Message13 = string;
/**
 * node ids that must run (and no others)
 */
export type Route1 = string[] | null;
export type Status12 = "success" | "interrupted" | "error";
export type Concurrency2 = number;
export type DatasetId3 = string;
/**
 * default: the latest version
 */
export type DatasetVersion2 = number | null;
/**
 * default: every evaluator of the workflow (a red team's only on a dataset of attacks)
 */
export type EvaluatorIds = string[] | null;
export type Name50 = string | null;
/**
 * runs per example and target: more than one reports pass@k, pass^k and flaky examples
 */
export type Repetitions = number;
/**
 * what they want; an example's metadata.goal wins
 */
export type Goal = string;
/**
 * user messages at most
 */
export type MaxTurns = number;
/**
 * catalog model that plays the user (default: the project's, Settings > Models)
 */
export type Model10 = string | null;
/**
 * who the user is and how they write
 */
export type Persona = string;
export type StopPhrase = string;
/**
 * only the examples of this split
 */
export type Split3 = string | null;
/**
 * @minItems 1
 * @maxItems 10
 */
export type Targets2 =
  | [TargetIn]
  | [TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn];
/**
 * the framework this target runs on; None: the workflow's own
 */
export type Framework2 = string | null;
export type Label14 = string | null;
/**
 * a published version (semver or id); None: the draft
 */
export type Version7 = string | null;
export type Concurrency3 = number;
export type CreatedAt23 = string;
export type DatasetId4 = string;
export type DatasetVersion3 = number;
export type EndedAt3 = string | null;
export type Error6 = string | null;
export type Evaluators3 = string[];
export type Id54 = string;
export type Name51 = string;
/**
 * pairwise judges: each target's mean is its win rate against the first target
 */
export type Pairwise = string[];
export type Repetitions1 = number;
export type Split4 = string | null;
export type Status13 = string;
/**
 * runs that finished
 */
export type Completed1 = number;
export type CostUsd3 = number;
/**
 * runs that did not end in success
 */
export type Errors1 = number;
export type Evaluators4 = EvaluatorSummary[];
/**
 * examples of the dataset (each runs `repetitions` times)
 */
export type Examples4 = number;
/**
 * the failures in a sentence or two; empty when nothing failed
 */
export type FailureSummary = string;
/**
 * the evaluator that failed the runs; None: the run itself did not succeed
 */
export type Evaluator4 = string | null;
/**
 * the examples (at most 10)
 */
export type Examples5 = string[];
/**
 * what they have in common: the evaluator's comment or the run's error
 */
export type Reason5 = string;
export type Runs9 = number;
/**
 * one failed run's full comment, for evaluators that write their own
 */
export type Sample2 = string;
/**
 * why runs failed, grouped, most runs first (at most 10)
 */
export type Failures1 = FailureGroup[];
/**
 * repeated runs: examples that passed in some runs and failed in others (at most 100)
 */
export type Flaky = string[];
/**
 * what the AI judges cost scoring this target (not in cost_usd)
 */
export type JudgeCostUsd2 = number;
/**
 * judge models without a price: their calls are not in judge_cost_usd
 */
export type JudgeUnpriced = string[];
export type Label15 = string;
export type LatencyP50Ms1 = number | null;
export type LatencyP95Ms1 = number | null;
/**
 * repeated runs (pass^k): share of examples where every one of the k runs passed
 */
export type PassAllK = number | null;
/**
 * repeated runs: share of examples where at least one run passed every evaluator
 */
export type PassAtK = number | null;
/**
 * share of completed examples that passed every evaluator
 */
export type PassRate4 = number | null;
export type Repetitions2 = number;
/**
 * runs in all: examples x repetitions
 */
export type Runs10 = number;
export type Target1 = number;
export type Tokens2 = number;
export type Summary7 = TargetSummary[];
export type Framework3 = string | null;
export type Label16 = string;
export type Version8 = string | null;
export type Targets3 = TargetOut[];
export type WorkflowId7 = string;
export type CostUsd4 = number;
export type Error7 = string | null;
export type ExampleId = string;
export type Id55 = string;
export type LatencyMs = number | null;
export type Output2 = {
  [k: string]: unknown;
} | null;
export type Position1 = number;
/**
 * which run of the example (0 to repetitions - 1)
 */
export type Repetition = number;
export type RunId9 = string | null;
export type RunStatus = string | null;
export type Comment4 = string;
export type Evaluator5 = string;
export type Passed1 = boolean;
export type Score1 = number | null;
export type Scores2 = Score[];
export type Status14 = string;
export type Target2 = number;
export type ThreadId8 = string | null;
export type TokensIn = number;
export type TokensOut = number;
export type Trajectory2 = string[] | null;
export type ExpiresAt3 = string;
/**
 * GET it once, without signing in; behind the web server it is under /api
 */
export type Path6 = string;
export type CreatedAt24 = string;
export type DownloadedAt = string | null;
export type Error8 = string | null;
/**
 * when the archive is deleted (downloaded or not)
 */
export type ExpiresAt4 = string | null;
export type FinishedAt = string | null;
export type Id56 = string;
export type RequestedBy2 = string | null;
/**
 * of the zip, to check the download
 */
export type Sha256 = string | null;
/**
 * bytes of the zip
 */
export type Size1 = number | null;
export type Status15 = "queued" | "building" | "ready" | "downloaded" | "expired" | "failed";
export type Id57 = string;
export type Label17 = string;
export type Summary8 = string;
export type Targets4 = ExportTargetOut[];
export type Kind20 = "cel" | "template";
export type Source8 = string;
export type Error9 = string | null;
export type Ok5 = boolean;
/**
 * the `aud` the token must carry, e.g. your server's address
 */
export type Audience3 = string;
/**
 * the token's `iss`, e.g. https://token.actions.githubusercontent.com
 */
export type Issuer3 = string;
/**
 * the pattern `sub` must match (* is any run of characters), e.g. repo:my-org/my-repo:ref:refs/heads/main or system:serviceaccount:ci:deployer
 */
export type Subject = string;
export type Comment5 = string;
export type Rating = "up" | "down";
export type Content5 = string;
export type Code4 = string;
export type Column = number;
export type EndColumn = number;
export type EndLine = number;
export type Line = number;
export type Message14 = string;
export type Diagnostics2 = LintItem[];
export type Path7 = string;
/**
 * send it back as If-Match when saving: a file changed since is not overwritten
 */
export type Version9 = string;
/**
 * the file to move
 */
export type Path8 = string;
/**
 * its new path (a new name, or another folder)
 */
export type To1 = string;
export type Content6 = string;
export type Modified = number;
export type Path9 = string;
export type Size2 = number;
export type Files6 = FileOut[];
/**
 * the workflow's own code folder, when `workflow_id` was given
 */
export type Folder = string | null;
/**
 * only runs that ended so (default: any)
 */
export type Status16 = ("success" | "interrupted" | "error" | "cancelled")[] | null;
/**
 * dataset: which one
 */
export type DatasetId5 = string | null;
/**
 * dataset: default the latest
 */
export type DatasetVersion4 = number | null;
/**
 * OpenAI chat fine-tuning, or generic messages
 */
export type Format = "openai" | "messages";
/**
 * runs: online evaluators' scores count as well
 */
export type IncludeOnline = boolean;
export type Limit1 = number;
/**
 * runs: the mean human score a run needs
 */
export type MinScore = number;
/**
 * runs only: these runs, not all
 */
export type RunIds = string[] | null;
/**
 * accepted runs of the workflow, or a dataset
 */
export type Source9 = "runs" | "dataset";
/**
 * dataset: only this split
 */
export type Split5 = string | null;
/**
 * the system message; default the workflow's own prompt
 */
export type System = string | null;
export type Examples6 = number;
export type Reason6 = string;
export type Ref = string;
export type Skipped = Skipped1[];
export type Id58 = string;
export type Name52 = string;
export type AsNode = string | null;
export type CheckpointId = string;
export type DryRun2 = boolean;
export type Mocks2 = {
  [k: string]: unknown[];
} | null;
export type Mode6 = "branch" | "copy";
export type Pins2 = {
  [k: string]: {
    [k: string]: unknown;
  };
} | null;
export type Stream = boolean;
export type Values = {
  [k: string]: unknown;
} | null;
export type Description19 = string;
/**
 * file fields: the kinds of file it takes, e.g. image/*
 */
export type Accept1 = string | null;
/**
 * a line under the field, for the person who fills it in
 */
export type Description20 = string | null;
export type File7 = boolean;
/**
 * text fields: line, email, date or text (a longer text, also when none is set)
 */
export type Input6 = string | null;
/**
 * what people see; the field's name when none is set
 */
export type Label18 = string | null;
export type Multiple1 = boolean;
export type Name53 = string;
/**
 * add_messages: a conversation's field, sent as one message
 */
export type Reducer2 = string;
/**
 * it must be filled in: a form sent without it is refused
 */
export type Required2 = boolean;
export type Fields5 = TriggerFormField[];
/**
 * the page's language: the organisation's default, or the visitor's browser's when it is auto
 */
export type Locale = string;
export type SubmitLabel3 = string;
export type Title12 = string;
export type Message15 = string;
/**
 * when the form has a status page: what opens it (`/f/status#<token>`), for this visitor alone
 */
export type StatusToken = string | null;
/**
 * when that link stops working
 */
export type StatusUntil = string | null;
export type Kind21 = "text" | "markdown" | "table" | "json";
export type Label19 = string;
/**
 * what the form's builder shows once it is done
 */
export type Answer2 = StatusAnswer[];
export type Locale1 = string;
export type SentAt = string;
/**
 * waiting; done; declined: a person did not accept it; stopped: it did not finish
 */
export type State1 = "waiting" | "done" | "declined" | "stopped";
/**
 * the form's title
 */
export type Title13 = string;
/**
 * when this link stops working
 */
export type Until = string;
/**
 * leave empty: a field people do not see
 */
export type Website = string;
export type CostUsd5 = number;
export type DurationMs1 = number | null;
export type Error10 = string | null;
export type RunId10 = string;
/**
 * with `text`: how well it matches, 0-1
 */
export type Score2 = number | null;
/**
 * with `text`: the start of what was asked and answered
 */
export type Snippet = string | null;
export type StartedAt1 = string | null;
export type Status17 = string;
export type ThreadId9 = string;
export type Tokens3 = number;
export type WorkflowId8 = string;
export type WorkflowName3 = string | null;
export type Abilities = (
  "thread_state" | "time_travel" | "memory_store" | "mcp_inspect" | "breakpoints" | "agent_designs" | "browser_tools"
)[];
export type Description21 = string;
export type Framework4 = string;
export type Id59 = string;
export type Label20 = string;
export type Languages = string[];
export type Orchestration = "framework" | "agentcanvas";
/**
 * its runtime is set up here, so its workflows run (else see `setup`)
 */
export type Ready = boolean;
/**
 * what to do so its workflows run on this server
 */
export type Setup = string | null;
export type Tier = "T1" | "T2" | "T3" | "community";
export type Version10 = string;
/**
 * the OpenAPI 3.0 or 3.1 document, as a JSON object or as JSON or YAML text
 */
export type Document =
  | {
      [k: string]: unknown;
    }
  | string
  | null;
/**
 * the new connector's id: lower-case letters, digits and _
 */
export type Id60 = string;
/**
 * keep only these operations (operationId); all of them when left out
 */
export type Operations = string[] | null;
/**
 * replace the organisation's own connector of this id
 */
export type Replace = boolean;
/**
 * the API's address, when the document's is not it
 */
export type Server = string | null;
/**
 * the GET operation that checks a connection
 */
export type Test = string | null;
/**
 * its name; the document's title when left out
 */
export type Title14 = string | null;
/**
 * or: the https address to read the document from
 */
export type Url3 = string | null;
/**
 * operations left out, each with why
 */
export type Skipped2 = string[];
/**
 * what was carried over differently from the document
 */
export type Warnings = string[];
export type Name54 = string;
/**
 * the workflow the test case is meant for: a run of another one is refused
 */
export type WorkflowId9 = string | null;
/**
 * @minItems 1
 * @maxItems 500
 */
export type RunIds1 = [string, ...string[]];
/**
 * these test cases (default: all of the workflow's)
 */
export type Ids = string[] | null;
/**
 * a pack file, base64 (without workflow_id)
 */
export type Archive = string | null;
export type Author = string;
export type Category6 = string | null;
/**
 * default: the workflow's description
 */
export type Description22 = string | null;
/**
 * an SPDX identifier (MIT, Apache-2.0) or a few words
 */
export type Licence = string;
/**
 * default: the workflow's name
 */
export type Name55 = string | null;
/**
 * @maxItems 12
 */
export type Tags =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string];
/**
 * the pack's version, e.g. 1.0.0
 */
export type Version11 = string;
export type Author1 = string;
export type Category7 = string | null;
/**
 * the code it brings (not known of a public entry)
 */
export type Code5 = string[];
export type CreatedAt25 = string | null;
export type Description23 = string;
export type Homepage = string | null;
/**
 * gal_... for the organisation's own, included:<id> for one that comes with the server, public:<id> for the public index's
 */
export type Id61 = string;
export type Licence1 = string;
export type Name56 = string;
/**
 * what its steps that act do, e.g. 'sends an e-mail (after a person approves)'; dry runs and saved tests only preview them
 */
export type Actions2 = string[];
/**
 * steps that pause for a person: approvals, questions, tools
 */
export type Approvals1 = number;
/**
 * business apps to switch on and connect (Settings > Connectors)
 */
export type Apps = string[];
/**
 * connections to add in Settings > Mailboxes and webhooks first, e.g. "'Team channel': a Slack, Teams or webhook connection"
 */
export type Connections1 = string[];
/**
 * app connectors (MCP servers) it connects to
 */
export type Connectors1 = string[];
/**
 * 'a knowledge base', 'memory'
 */
export type Knowledge2 = string[];
/**
 * the knowledge bases it searches, by name: a run fails without them
 */
export type KnowledgeBases = string[];
/**
 * the chat models it comes with (provider:model)
 */
export type Models1 = string[];
/**
 * project secrets it reads
 */
export type Secrets = string[];
/**
 * anything else to set up, from the gallery metadata
 */
export type Setup1 = string[];
/**
 * tools its agents may call
 */
export type Tools3 = string[];
/**
 * a public entry's pack address (the server fetches it)
 */
export type PackUrl = string | null;
export type Sha2561 = string;
export type Size3 = number;
export type Source10 = "organisation" | "included" | "public";
export type Tags1 = string[];
export type Version12 = string;
export type Items4 = GalleryEntry[];
/**
 * the public gallery's host, when the server names one
 */
export type Public = string | null;
/**
 * why the public gallery could not be read just now
 */
export type PublicError = string | null;
export type DatasetId6 = string;
/**
 * the dataset version to gate on (default: latest)
 */
export type DatasetVersion5 = number | null;
/**
 * how old that calibration may be, in days (null: any age; left out when the judge condition is new: 180)
 */
export type JudgeMaxAgeDays = number | null;
/**
 * AIQ-08b: every AI judge the gate measures with must be calibrated against people's labels, with its saved settings, on enough runs, with Cohen's kappa at least this (null: no calibration condition)
 */
export type JudgeMinKappa = number | null;
/**
 * on how many labelled runs a judge must have been calibrated (null: 20; left out when the judge condition is new: 40)
 */
export type JudgeMinLabels = number | null;
/**
 * largest allowed drop in pass rate against the live version
 */
export type MaxRegression1 = number | null;
/**
 * attack categories that run must have covered (null: any); one that cannot attack the workflow is not asked for, and the checklist says so (N2)
 */
export type RedTeamCategories = string[] | null;
/**
 * how recent that red-team run must be, in days (default 30)
 */
export type RedTeamDays = number | null;
/**
 * 'any': an AI judge must have decided that run; provider:model: that very judge (null: rules alone will do)
 */
export type RedTeamJudge = string | null;
/**
 * a red-team run of the exact workflow being published must have held at least this share of its attacks (null: no red-team condition)
 */
export type RedTeamMin = number | null;
/**
 * how many different attacks must have run and been scored: of each of red_team_categories (at most 10), or in all without them (null: one)
 */
export type RedTeamMinAttacks = number | null;
/**
 * the lower end of the 95% interval must reach each minimum (mean scores, the red team's share, kappa), so too few examples do not pass by luck; false: the estimate itself
 */
export type UseLowerBound = boolean;
export type DatasetId7 = string;
/**
 * the dataset version to gate on (default: latest)
 */
export type DatasetVersion6 = number | null;
export type Environment14 = string;
/**
 * the evaluators the gate measures with, as saved (null: a gate saved before they were kept)
 */
export type Evaluators5 = string[] | null;
export type Id62 = string;
/**
 * how old that calibration may be, in days (null: any age; left out when the judge condition is new: 180)
 */
export type JudgeMaxAgeDays1 = number | null;
/**
 * AIQ-08b: every AI judge the gate measures with must be calibrated against people's labels, with its saved settings, on enough runs, with Cohen's kappa at least this (null: no calibration condition)
 */
export type JudgeMinKappa1 = number | null;
/**
 * on how many labelled runs a judge must have been calibrated (null: 20; left out when the judge condition is new: 40)
 */
export type JudgeMinLabels1 = number | null;
/**
 * largest allowed drop in pass rate against the live version
 */
export type MaxRegression2 = number | null;
/**
 * attack categories that run must have covered (null: any); one that cannot attack the workflow is not asked for, and the checklist says so (N2)
 */
export type RedTeamCategories1 = string[] | null;
/**
 * how recent that red-team run must be, in days (default 30)
 */
export type RedTeamDays1 = number | null;
/**
 * 'any': an AI judge must have decided that run; provider:model: that very judge (null: rules alone will do)
 */
export type RedTeamJudge1 = string | null;
/**
 * a red-team run of the exact workflow being published must have held at least this share of its attacks (null: no red-team condition)
 */
export type RedTeamMin1 = number | null;
/**
 * how many different attacks must have run and been scored: of each of red_team_categories (at most 10), or in all without them (null: one)
 */
export type RedTeamMinAttacks1 = number | null;
export type UpdatedAt8 = string;
/**
 * the lower end of the 95% interval must reach each minimum (mean scores, the red team's share, kappa), so too few examples do not pass by luck; false: the estimate itself
 */
export type UseLowerBound1 = boolean;
export type WorkflowId10 = string;
/**
 * examples to write (at most 50)
 */
export type Count = number;
/**
 * source 'examples': these (default: the reviewed ones, newest)
 */
export type ExampleIds =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | null;
/**
 * what to cover, in your words
 */
export type Instructions = string;
/**
 * source 'knowledge': one of the project's
 */
export type KnowledgeBaseId = string | null;
/**
 * provider:model; default: the project's model for AI judges (Settings > Models)
 */
export type Model11 = string | null;
/**
 * write a reference output for each example too
 */
export type References = boolean;
/**
 * source 'runs': these (default: the deployments' latest)
 */
export type RunIds2 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | null;
/**
 * what the model writes from: the workflow's description, a knowledge base's passages, the dataset's examples, or past runs (the deployments' by default)
 */
export type Source11 = "description" | "knowledge" | "examples" | "runs";
/**
 * the split the examples go in
 */
export type Split6 = string;
export type CreatedAt26 = string;
export type Description24 = string;
export type Examples7 = number;
export type Added4 = number;
export type Calls = number;
/**
 * what the calls cost (0 for a model without a price)
 */
export type CostUsd6 = number;
/**
 * written but unusable: invalid input, a duplicate or a copy of a run, too long
 */
export type Dropped1 = number;
export type Model12 = string;
export type Requested = number;
export type Source12 = "description" | "knowledge" | "examples" | "runs";
/**
 * why it stopped before writing them all
 */
export type Stopped1 = string | null;
export type Id63 = string;
export type Items5 = Example1[];
export type Name57 = string;
export type UpdatedAt9 = string;
export type Version13 = number;
export type VersionId4 = string;
export type WorkflowId11 = string;
export type Id64 = "github" | "gitlab" | "bitbucket" | "azure";
export type Label21 = string;
export type RepoHint = string;
/**
 * a self-managed server's address may be given
 */
export type SelfManaged = boolean;
/**
 * the project secret a link uses by default
 */
export type TokenSecret = string;
/**
 * the server's GitHub App can be used by this organisation
 */
export type GithubApp = boolean;
/**
 * where the App is registered ('' = github.com)
 */
export type GithubAppHost = string;
export type Hosts = GitHostOut[];
/**
 * created from the default branch if it is new
 */
export type Branch = string;
/**
 * where the export goes in the repository ('' = the root)
 */
export type Folder1 = string;
/**
 * a self-managed server's https address ('' = the cloud)
 */
export type Host3 = string;
/**
 * the commit message
 */
export type Message16 = string | null;
/**
 * the Git host
 */
export type Provider1 = "github" | "gitlab" | "bitbucket" | "azure";
/**
 * owner/name of the repository
 */
export type Repo = string;
export type Target3 = "local" | "server" | "kubernetes" | "cloudrun" | "aws" | "azure";
/**
 * project secret (default: GITHUB_TOKEN, GITLAB_TOKEN, BITBUCKET_TOKEN or AZURE_DEVOPS_TOKEN)
 */
export type TokenSecret1 = string | null;
export type Version14 = string | null;
export type Branch1 = string;
export type Commit = string;
export type CreatedBranch = boolean;
export type Files7 = number;
export type Url4 = string;
/**
 * pat: a token in a project secret; app: the server's GitHub App (GitHub)
 */
export type Auth2 = "pat" | "app";
/**
 * open or update the pull request on every publish, every version, or never
 */
export type Auto = "off" | "publish" | "version";
/**
 * the branch the pull requests come from
 */
export type Branch2 = string;
/**
 * where the workflow goes in the repository ('' = the root)
 */
export type Folder2 = string;
/**
 * a self-managed server's https address (GitHub Enterprise Server, GitLab, Azure DevOps Server); '' = the provider's cloud
 */
export type Host4 = string;
/**
 * the Git host
 */
export type Provider2 = "github" | "gitlab" | "bitbucket" | "azure";
/**
 * owner/name (GitLab: group/…/project; Azure DevOps: organisation/project/repository)
 */
export type Repo1 = string;
export type Target4 = "local" | "server" | "kubernetes" | "cloudrun" | "aws" | "azure";
/**
 * project secret holding the token (default: GITHUB_TOKEN, GITLAB_TOKEN, BITBUCKET_TOKEN or AZURE_DEVOPS_TOKEN)
 */
export type TokenSecret2 = string | null;
export type Auth3 = "pat" | "app";
export type Auto1 = "off" | "publish" | "version";
export type Branch3 = string;
export type Folder3 = string;
export type Host5 = string;
/**
 * auth app: the GitHub App's installation on the repository
 */
export type InstallationId = number | null;
export type LastError = string | null;
export type LastSyncedAt = string | null;
/**
 * the version (or 'draft') the branch was last given
 */
export type LastVersion = string | null;
export type PrNumber = number | null;
export type PrUrl = string | null;
export type Provider3 = "github" | "gitlab" | "bitbucket" | "azure";
export type Repo2 = string;
export type Target5 = string;
export type TokenSecret3 = string;
export type Error11 = string | null;
export type PrNumber1 = number | null;
export type PrUrl1 = string | null;
/**
 * edit: the editor command to apply, or {commands: [...]}, undone together
 */
export type Edit = {
  [k: string]: unknown;
} | null;
export type Kind22 = "action" | "edit" | "open";
/**
 * the button's words
 */
export type Label22 = string;
/**
 * open: where (see the module's docstring)
 */
export type To2 = string | null;
export type Id65 = string;
export type Status18 = "ok" | "todo" | "warn" | "skip";
export type Title15 = string;
/**
 * what was found, in a sentence or two
 */
export type Why2 = string;
export type Checks = GoLiveCheck[];
/**
 * checks that are ok
 */
export type Done = number;
/**
 * nothing in the way (no check is todo)
 */
export type Ready1 = boolean;
/**
 * checks that apply
 */
export type Total1 = number;
export type WorkflowId12 = string;
/**
 * the token's claim; a.b reaches a nested one
 */
export type Claim = string;
/**
 * a token with none of these groups: keep the person's role, or remove them
 */
export type Unmatched1 = "keep" | "remove";
/**
 * how guards and External safety check blocks name it, e.g. Presidio
 */
export type Name58 = string;
/**
 * presidio: a Presidio analyzer; bedrock: an Amazon Bedrock guardrail; azure: an Azure AI Content Safety resource; webhook: your own checking service
 */
export type Provider4 = "presidio" | "bedrock" | "azure" | "webhook";
export type CreatedAt27 = string;
export type Id66 = string;
export type Name59 = string;
/**
 * what it still needs before it can be used, in plain words
 */
export type Needs1 = string | null;
export type Provider5 = string;
/**
 * the provider in plain words
 */
export type ProviderLabel = string;
/**
 * which secrets are set (never their values)
 */
export type SecretsSet1 = string[];
/**
 * untested, ok or failed: how its last test went
 */
export type Status19 = string;
export type StatusDetail1 = string | null;
export type UpdatedAt10 = string;
/**
 * the organisation guards that use it
 */
export type UsedBy = string[];
/**
 * the whole of its settings (replaces them)
 */
export type Config10 = {
  [k: string]: unknown;
} | null;
export type Name60 = string | null;
/**
 * secrets to set; one left out stays, an empty value removes it
 */
export type Secret4 = {
  [k: string]: string;
} | null;
export type Count1 = number;
export type Guard = string;
export type Outcome1 = "pass" | "flagged" | "redacted" | "blocked" | "error";
export type Source13 = string;
export type Stage = string;
export type At4 = string;
/**
 * what kinds of problem it found (never the text)
 */
export type Categories = string[];
export type DeploymentId6 = string | null;
/**
 * the organisation guard's name, or the safety block's
 */
export type Guard1 = string;
export type GuardId = string | null;
export type Id67 = string;
export type LatencyMs1 = number | null;
export type Outcome2 = "pass" | "flagged" | "redacted" | "blocked" | "error";
export type ProjectId5 = string | null;
export type Provider6 = string;
export type RunId11 = string | null;
/**
 * org: an organisation guard; block: a workflow's safety block
 */
export type Source14 = "org" | "block";
export type Stage1 = string;
export type WorkflowId13 = string | null;
/**
 * decisions since `since`, by guard, stage and outcome
 */
export type Counts1 = GuardCount[];
/**
 * the newest decisions, newest first
 */
export type Events = GuardEventOut[];
export type Since = string;
export type Actions3 = Choice[];
export type AzureCategories = string[];
/**
 * the providers that can hide what they find
 */
export type CanRedact = string[];
/**
 * the environment name that means draft runs
 */
export type Draft = string;
export type ModerationCategories = Choice[];
export type PiiDefaults = string[];
export type PiiTypes = Choice[];
export type PresidioEntities = string[];
export type Providers = Choice[];
export type Stages = Choice[];
/**
 * moderation: the kinds of harmful content to look for (default: all)
 */
export type Categories1 = ("violence" | "hate" | "harassment" | "self_harm" | "sexual" | "illegal")[] | null;
/**
 * pii: how to hide what it finds
 */
export type Strategy1 = ("redact" | "mask" | "hash") | null;
/**
 * injection, moderation: how sure, 0 to 1 (0.5)
 */
export type Threshold3 = number | null;
/**
 * pii: the kinds of personal data to look for (default: the six a Hide personal data block uses)
 */
export type Types =
  | (
      | "email"
      | "phone"
      | "credit_card"
      | "iban"
      | "ip_address"
      | "us_ssn"
      | "uk_nino"
      | "in_aadhaar"
      | "ca_sin"
      | "es_dni"
      | "passport"
      | "date_of_birth"
      | "person_name"
      | "street_address"
    )[]
  | null;
export type Error12 = string | null;
export type LatencyMs2 = number;
export type Ok6 = boolean;
/**
 * a sample text to check (not kept)
 */
export type Text5 = string;
export type Blocked1 = boolean;
export type Categories2 = string[];
export type LatencyMs3 = number;
export type Outcome3 = "pass" | "flagged" | "redacted" | "blocked" | "error";
export type Reasons = string[];
/**
 * the text as it would go on (with what was found hidden, when it redacts)
 */
export type Text6 = string;
export type Detail5 = string;
export type Label23 = string;
export type Name61 = string;
export type Page1 = string;
export type Section = string;
export type Title16 = string;
export type Markdown = string;
export type Page2 = string;
export type Title17 = string;
export type Page3 = string;
export type Title18 = string;
/**
 * hostnames, or `*.example.com`; no scheme, port or path
 *
 * @minItems 1
 */
export type Hosts1 = [string, ...string[]];
export type Name62 = string;
/**
 * path prefixes to match (empty: every path)
 */
export type Paths = string[];
export type Name63 = string;
export type SeenAt = string;
export type Selected1 = string | null;
export type Session2 = string;
export type UserId4 = string;
export type Version15 = number | null;
export type Peers = Peer[];
export type Action4 = string;
export type At5 = string;
export type Detail6 = string;
export type Environment15 = string | null;
export type Version16 = string | null;
export type Who = string | null;
export type Id68 = string | null;
export type Source15 = DataSource | UrlSource | FileSource;
export type Type14 = "image";
/**
 * OpenAI Agents SDK Python (an Agent Builder export, or written by hand)
 */
export type Code6 = string | null;
/**
 * The JSON a Langflow, Flowise, n8n or Agent Spec export downloads
 */
export type File8 = {
  [k: string]: unknown;
} | null;
export type Name64 = string | null;
/**
 * the file's text
 */
export type Content7 = string;
export type Format1 = "csv" | "jsonl";
export type Split7 = string | null;
/**
 * split for examples that name none
 */
export type Split8 = string | null;
export type CreatedAt28 = string;
export type Diagnostics3 = Diagnostic[];
/**
 * langflow, flowise, n8n, agentspec or openai_agents
 */
export type Format2 = string;
export type Id69 = string;
export type IrHash2 = string;
export type Name65 = string;
export type ProjectId6 = string;
export type Report2 = string[];
export type UpdatedAt11 = string;
export type Version17 = number;
/**
 * where your own e-mail goes; none: your account has no address
 */
export type Address = string | null;
/**
 * the server can send e-mail
 */
export type Mail = boolean;
/**
 * you may change where the organisation sends it
 */
export type MaySetOrganisation = boolean;
/**
 * you asked for an e-mail yourself
 */
export type Mine = boolean;
/**
 * where the organisation sends what waits: email, slack, teams, webhook
 */
export type Organisation = string[];
export type Id70 = string;
export type OccurredAt = string;
export type ReportDue = string | null;
export type ReportedAt = string | null;
export type Serious = boolean;
export type Severity2 = string;
export type Source16 = string;
export type Status20 = string;
export type Title19 = string;
/**
 * the AI system (deployment) it is about
 */
export type DeploymentId7 = string | null;
export type Description25 = string;
/**
 * when it happened (default: now)
 */
export type OccurredAt1 = string | null;
/**
 * a serious incident (harm to health, safety or fundamental rights, to property or the environment, or a disruption of critical infrastructure): reported to the authority within 15 days
 */
export type Serious1 = boolean;
export type Severity3 = "low" | "medium" | "high" | "critical";
export type Title20 = string;
export type Actions4 = string;
export type AuthorityRef = string | null;
export type ClosedAt = string | null;
export type CreatedAt29 = string;
/**
 * who wrote it down (null: drafted by the server)
 */
export type CreatedBy3 = string | null;
export type DeploymentId8 = string | null;
export type Description26 = string;
export type Environment16 = string | null;
export type Id71 = string;
export type OccurredAt2 = string;
/**
 * a serious incident not reported yet: report it by then
 */
export type ReportDue1 = string | null;
export type ReportedAt1 = string | null;
export type RootCause = string;
export type Serious2 = boolean;
export type Severity4 = "low" | "medium" | "high" | "critical";
export type Source17 = "manual" | "rollback" | "eval_alert" | "guard_spike";
export type SourceRef = string | null;
export type Status21 = "draft" | "open" | "closed" | "dismissed";
export type Title21 = string;
export type UpdatedAt12 = string;
export type UpdatedBy = string | null;
export type WorkflowId14 = string | null;
export type Items6 = IncidentOut[];
export type NextCursor2 = string | null;
/**
 * what was done about it
 */
export type Actions5 = string | null;
/**
 * the authority's reference
 */
export type AuthorityRef1 = string | null;
export type Description27 = string | null;
export type OccurredAt3 = string | null;
/**
 * when it was reported to the authority
 */
export type ReportedAt2 = string | null;
export type RootCause1 = string | null;
export type Serious3 = boolean | null;
export type Severity5 = ("low" | "medium" | "high" | "critical") | null;
export type Status22 = ("draft" | "open" | "closed" | "dismissed") | null;
export type Title22 = string | null;
export type NodeId2 = string;
/**
 * the bulk run it belongs to, when it is a row of one
 */
export type BatchId = string | null;
/**
 * the bulk run's file
 */
export type BatchName = string | null;
/**
 * its row in the file (1 is the first after the header)
 */
export type BatchRow = number | null;
export type CanvasNodeId = string;
export type CreatedAt30 = string;
export type DecidedAt1 = string | null;
/**
 * who may decide it, when its step names them (roles, groups, people); none: any reviewer
 */
export type Deciders1 = string | null;
export type Decision2 = {
  [k: string]: unknown;
} | null;
export type Id72 = string;
export type Kind23 = string;
/**
 * whether you may decide it (who it names, approving your own runs)
 */
export type MayDecide = boolean;
/**
 * the waiting block's label (or name) in the workflow's draft
 */
export type NodeLabel = string | null;
/**
 * a test or a dry run waits: deciding it continues the test, and nothing is sent
 */
export type Preview1 = boolean;
/**
 * the workflow's project: the Inbox spans the organisation
 */
export type ProjectId7 = string | null;
export type ProjectName2 = string | null;
export type RunId12 = string;
export type Status23 = string;
export type ThreadId10 = string;
/**
 * why you may not decide it
 */
export type WhyNot1 = string | null;
export type WorkflowId15 = string | null;
export type WorkflowName4 = string | null;
export type OrgId = string;
export type OrgName = string;
export type Role4 = string;
export type Annotations = AnnotationOut[];
export type CreatedAt31 = string;
export type Error13 = string | null;
export type Id73 = string;
export type Input8 = {
  [k: string]: unknown;
} | null;
export type Output3 = {
  [k: string]: unknown;
} | null;
export type QueueId2 = string;
export type Reason7 = string;
export type ReviewedByMe = boolean;
export type Reviews = number;
export type RunId13 = string;
export type RunStatus1 = string;
export type Comment6 = string;
export type CreatedAt32 = string;
export type CreatedBy4 = string | null;
export type Evaluator6 = string;
export type Id74 = string;
export type JudgeCostUsd3 = number;
export type JudgeTokens1 = number;
export type Passed2 = boolean;
export type RunId14 = string;
export type Score3 = number | null;
export type Source18 = string;
export type ThreadId11 = string;
/**
 * every score the run has: online evaluators, feedback, reviewers
 */
export type Scores3 = ScoreOut[];
export type Status24 = string;
export type ThreadId12 = string;
export type CreatedAt33 = string;
export type Id75 = string;
export type QueueId3 = string;
export type Reason8 = string;
export type ReviewedByMe1 = boolean;
export type Reviews1 = number;
export type RunId15 = string;
export type Status25 = string;
export type ThreadId13 = string;
/**
 * @minItems 1
 * @maxItems 100
 */
export type RunIds3 = [string, ...string[]];
/**
 * works now: neither revoked nor expired
 */
export type Active2 = boolean;
/**
 * the key itself: shown this once
 */
export type ApiKey5 = string;
export type CreatedAt34 = string;
/**
 * who made it (none: the single key the deployment had before it could have several)
 */
export type CreatedBy5 = string | null;
/**
 * none: never expires
 */
export type ExpiresAt5 = string | null;
export type Id76 = string;
/**
 * the last call made with it, to the minute
 */
export type LastUsedAt1 = string | null;
export type Name66 = string;
/**
 * the key's first characters, to tell it from the others
 */
export type Prefix1 = string;
export type RevokedAt1 = string | null;
/**
 * null: never expires
 */
export type ExpiresInDays = number | null;
export type Name67 = string;
/**
 * the new key: shown this once
 */
export type ApiKey6 = string;
export type Description28 = string;
/**
 * lower-case letters, digits, '-', '_'
 */
export type Name68 = string;
/**
 * load a sample knowledge base instead
 */
export type Sample3 = "handbook" | null;
export type Chunks1 = number;
export type CreatedAt35 = string;
export type Description29 = string;
export type Documents = number;
export type Id77 = string;
export type Name69 = string;
export type ProjectId8 = string;
export type EveryHours = number | null;
export type Added5 = number;
export type At6 = string;
/**
 * [{url, error}]: pages that could not be fetched or added
 */
export type Failed3 = {
  [k: string]: string;
}[];
export type Removed4 = number;
export type Unchanged = number;
export type Updated = number;
export type Sitemaps = string[];
/**
 * http: {"$secret": "NAME"}, a project secret
 */
export type ApiKey7 = {
  [k: string]: string;
} | null;
/**
 * http: cohere (also Jina, Voyage, Mixedbread) or tei (Text Embeddings Inference)
 */
export type Format3 = "cohere" | "tei";
export type Kind24 = "model" | "http";
/**
 * model: '<provider>:<model>'; http: the service's model name, if any
 */
export type Model13 = string | null;
/**
 * http: the service's /rerank address
 */
export type Url5 = string | null;
/**
 * settings changed since the documents were indexed: reindex
 */
export type Stale1 = boolean;
export type UpdatedAt13 = string;
export type Version18 = number;
export type Description30 = string | null;
export type Name70 = string | null;
export type EndedAt4 = string | null;
/**
 * why it failed, cut to a few hundred characters
 */
export type Error14 = string | null;
export type StartedAt2 = string;
/**
 * running, success, interrupted, error or cancelled
 */
export type Status26 = string;
export type Replace1 = boolean;
/**
 * the matter, for the audit log and whoever reads the list
 */
export type Reason9 = string;
/**
 * org: everything in the organisation; project, workflow, deployment: what it holds; user: a member's (or a former member's) data; end_user: a deployment end user's, by the `user_id` the deployment API was sent, in every deployment
 */
export type Scope1 = "org" | "project" | "workflow" | "deployment" | "user" | "end_user";
/**
 * what is held: its id (none for the organisation)
 */
export type TargetId = string | null;
export type CreatedAt36 = string;
export type CreatedBy6 = string | null;
export type Id78 = string;
export type Reason10 = string;
export type ReleaseReason = string | null;
export type ReleasedAt = string | null;
export type ReleasedBy1 = string | null;
export type Scope2 = "org" | "project" | "workflow" | "deployment" | "user" | "end_user";
export type TargetId1 = string | null;
export type Items7 = LegalHoldOut[];
export type NextCursor3 = string | null;
export type Description31 = string;
/**
 * org.tools.<module>:<function>, org.scripts.<module>:run, …
 */
export type ImportPath = string;
export type Kind25 = "tool" | "block" | "script";
/**
 * javascript for a .mjs script
 */
export type Language = string | null;
export type Name71 = string;
/**
 * a custom block's type (org.<name>)
 */
export type Type15 = string | null;
export type Blocks2 = LibraryBlock[];
export type CreatedAt37 = string;
export type CreatedBy7 = string | null;
/**
 * sha256 over its files: the same files, the same digest
 */
export type Digest = string;
export type Files8 = string[];
export type Message17 = string;
/**
 * bytes of all its files
 */
export type Size4 = number;
export type Tag = string;
export type Items8 = LibraryVersionOut[];
export type NextCursor4 = string | null;
/**
 * the version to pin; null: pin none (the org/ copy is removed)
 */
export type Tag1 = string | null;
/**
 * the pinned version is still in the library (else: removed since)
 */
export type Available2 = boolean;
/**
 * what the pinned version offers
 */
export type Blocks3 = LibraryBlock[];
export type Digest1 = string | null;
/**
 * the library's newest version
 */
export type Latest = string | null;
/**
 * of those, the ones the project's requirements.txt does not list
 */
export type MissingRequirements = string[];
/**
 * the files under org/ are not the pinned version's any more
 */
export type Modified1 = boolean;
/**
 * Python packages the library's code needs (org/requirements.txt)
 */
export type Requirements = string[];
/**
 * the version this project pins (null: none)
 */
export type Tag2 = string | null;
/**
 * a newer version than the pinned one is in the library
 */
export type UpdateAvailable = boolean;
/**
 * start from this version's files ('latest': the newest version; null: from no files)
 */
export type Base = string | null;
/**
 * what changed, shown with the version
 */
export type Message18 = string;
/**
 * files of this project's workspace to add or replace, by their path there (tools/, nodes/ or scripts/, or a workflow's own flows/<workflow>/tools/ …): they keep their path inside the library
 *
 * @maxItems 200
 */
export type Paths1 = string[];
/**
 * library files the new version leaves out
 *
 * @maxItems 200
 */
export type Remove = string[];
/**
 * the new version's tag, e.g. v3 or 2.1.0 (used once)
 */
export type Tag3 = string;
export type Blocks4 = LibraryBlock[];
export type CreatedAt38 = string;
export type CreatedBy8 = string | null;
/**
 * sha256 over its files: the same files, the same digest
 */
export type Digest2 = string;
export type Files10 = string[];
export type Message19 = string;
/**
 * bytes of all its files
 */
export type Size5 = number;
export type Tag4 = string;
/**
 * a denied tool call: the reason the agent reads
 */
export type Reason11 = string | null;
/**
 * the link's token (after `#` in its address)
 */
export type Token = string;
/**
 * the link's token (after `#` in its address)
 */
export type Token1 = string;
/**
 * approve or deny
 */
export type Action5 = string;
export type DecidedAt2 = string | null;
export type Deciders2 = string | null;
/**
 * when the link stops working
 */
export type ExpiresAt6 = string;
export type InboxPath = string;
export type InterruptId2 = string;
/**
 * approval or tool_approval; null when `sign_in`, as the next ones
 */
export type Kind26 = string | null;
/**
 * the page's language: the organisation's default, or the reader's browser's when it is auto
 */
export type Locale2 = string;
export type ProjectName3 = string | null;
/**
 * the e-mail address the link was sent to
 */
export type Recipient1 = string | null;
/**
 * the link cannot decide by itself: open the item in the Inbox and sign in
 */
export type SignIn = boolean;
/**
 * the item's: pending, decided, expired or cancelled
 */
export type Status27 = string | null;
export type Step3 = string | null;
export type WhySignIn = string | null;
export type WorkflowName5 = string | null;
export type On = boolean;
/**
 * the deployment as an A2A agent
 */
export type A2AUrl = string;
/**
 * false: switched off (the kill switch); its endpoints refuse calls
 */
export type Active3 = boolean;
/**
 * the deployment API: POST {api_url}/runs/wait with a deployment key
 */
export type ApiUrl = string;
export type CreatedAt39 = string;
/**
 * the draft differs from the published version
 */
export type DraftChanged = boolean;
export type Environment17 = string;
/**
 * its version was saved before a version kept the project's model, and it has blocks that follow it: a change of the project's model reaches its runs at once; publish the workflow again to keep the model
 */
export type FollowsProjectModel2 = boolean;
export type Id79 = string;
/**
 * the deployment as an MCP server (Streamable HTTP)
 */
export type McpUrl = string;
export type Message20 = string;
export type Mode7 = "warn" | "block";
/**
 * the policy's name, or Approved models / Approved connectors
 */
export type Policy = string;
/**
 * organisation policies, approved models or connectors the published version breaks now (they changed after it was published): `block` ones refuse its runs, `warn` ones are noted on each run
 */
export type PolicyDrift = PolicyDriftOut[];
/**
 * its version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now; publish the workflow again to pin them
 */
export type RunsLiveCode2 = boolean;
export type Semver5 = string;
/**
 * the public chat page (/s/<token>) when sharing is on; only builders and admins see it
 */
export type SharePath = string | null;
/**
 * the deployment whose version it runs; none: the draft
 */
export type DeploymentId9 = string | null;
export type Enabled9 = boolean;
export type Failures2 = number;
export type Id80 = string;
export type Kind27 = "webhook" | "cron" | "email" | "form" | "app";
/**
 * cron: why its last run could not start
 */
export type LastError1 = string | null;
/**
 * cron: the minute it last fired for
 */
export type LastFired = string | null;
export type LastRunId = string | null;
/**
 * cron: the status of the run it last started
 */
export type LastRunStatus = string | null;
/**
 * cron, switched on: when it fires next
 */
export type NextRun = string | null;
/**
 * cron: the schedule
 */
export type Schedule = string | null;
/**
 * cron: the IANA time zone the schedule is read in
 */
export type Timezone = string | null;
/**
 * webhook: where to POST signed deliveries
 */
export type Url6 = string | null;
/**
 * where the browser goes next: the identity provider's sign-out, or the app
 */
export type Redirect = string;
/**
 * or the manifest's zip, base64
 */
export type Archive1 = string | null;
/**
 * path -> text, as in the downloaded manifest
 */
export type Files11 = {
  [k: string]: string;
} | null;
/**
 * the hash of the plan that was reviewed
 */
export type PlanHash = string;
/**
 * also delete what the files leave out (secrets never)
 */
export type Prune = boolean;
export type Action6 = "create" | "update" | "delete" | "none";
/**
 * what changes, as a dotted path (nodes.<id>.config.prompt, value, …)
 */
export type Path10 = string;
export type Diff = ManifestDiffOut[];
/**
 * variable, secret, connection, prompt, library, knowledge_base, knowledge_source, workflow, code, evaluator, dataset, test_case, trigger, gate, online_evaluator, deployment or policy
 */
export type Kind28 = string;
/**
 * its name: a workflow's folder, then the item's own (support-bot/exact-answer)
 */
export type Name72 = string;
/**
 * what to know about it, e.g. 'needs secret'
 */
export type Note3 = string | null;
/**
 * why apply leaves it as it is (a secret's value, a release, …)
 */
export type Skipped3 = string | null;
export type Applied = ManifestItemOut[];
export type PlanHash1 = string;
/**
 * what the plan said apply leaves, and why
 */
export type Skipped4 = ManifestItemOut[];
/**
 * or the manifest's zip, base64
 */
export type Archive2 = string | null;
/**
 * path -> text, as in the downloaded manifest
 */
export type Files12 = {
  [k: string]: string;
} | null;
/**
 * or the manifest's zip, base64
 */
export type Archive3 = string | null;
/**
 * path -> text, as in the downloaded manifest
 */
export type Files13 = {
  [k: string]: string;
} | null;
/**
 * default: the manifest's project name
 */
export type Name73 = string | null;
export type Applied1 = ManifestItemOut[];
export type Name74 = string;
export type PlanHash2 = string;
export type ProjectId9 = string;
/**
 * what the plan said apply leaves, and why
 */
export type Skipped5 = ManifestItemOut[];
export type Items9 = ManifestItemOut[];
/**
 * the manifest's project name, what import uses when it is given none
 */
export type Name75 = string | null;
/**
 * send it to apply: apply refuses (409) when the plan is no longer this one
 */
export type PlanHash3 = string;
export type Prune1 = boolean;
export type Warnings1 = string[];
/**
 * or the manifest's zip, base64
 */
export type Archive4 = string | null;
/**
 * path -> text, as in the downloaded manifest
 */
export type Files14 = {
  [k: string]: string;
} | null;
/**
 * also delete what the files leave out (secrets never)
 */
export type Prune2 = boolean;
export type Items10 = ManifestItemOut[];
/**
 * send it to apply: apply refuses (409) when the plan is no longer this one
 */
export type PlanHash4 = string;
export type Prune3 = boolean;
export type Warnings2 = string[];
export type Auth4 = "none" | "key" | "oauth";
export type Category8 = string;
export type Description32 = string;
export type Docs2 = string;
export type Id81 = string;
export type Local1 = boolean;
export type Name76 = string;
export type Publisher = "official" | "vendor" | "community";
export type Sandboxable = boolean;
export type Secrets1 = ConnectorSecret[];
export type Setup2 = string;
export type Source21 = string;
export type Verified = string;
/**
 * Resource name (lets dev/test hosts substitute an in-process server)
 */
export type Name77 = string;
/**
 * stopped after this long without a tool call
 */
export type IdleS = number;
/**
 * stopped after this long in any case
 */
export type LifetimeS = number;
/**
 * memory of the connector's processes
 */
export type MemoryMb = number;
export type Description33 = string;
export type Destructive = boolean;
/**
 * SHA-256 of the tool's description, input schema and annotations: publishing pins it
 */
export type Hash = string | null;
export type Name78 = string;
export type ReadOnly = boolean;
/**
 * a custom or ready-made role on top of `role`
 */
export type CustomRole = string | null;
export type Email1 = string;
/**
 * where the token may release, at most
 */
export type Environments1 = string[] | null;
export type Id82 = string;
/**
 * the language the web app shows: the person's choice, else the organisation's default
 */
export type Locale3 = string;
/**
 * an operator of this service (AGENTCANVAS_OPERATOR_EMAILS): the operator console is theirs
 */
export type Operator = boolean;
/**
 * why this organisation refuses every other request (suspended, being deleted); only an operator, or an admin while it is being deleted, still gets this answer then. Null: it is open
 */
export type OrgClosed = string | null;
export type OrgId1 = string;
/**
 * what you may do in the organisation (a project may give you more)
 */
export type Permissions = string[];
export type PortalUrl1 = string | null;
/**
 * e-mail me when something waits for my decision in the Inbox, whatever the organisation's own notifications say; none: only what the organisation sends
 */
export type ApprovalEmail = boolean | null;
/**
 * the web app's language; none: the organisation's default
 */
export type Locale4 = ("en" | "de") | null;
/**
 * the editor opens in Simple mode
 */
export type SimpleMode = boolean | null;
export type Theme = ("system" | "light" | "medium" | "dark") | null;
/**
 * the projects the token sees, at most
 */
export type ProjectIds2 = string[] | null;
export type Role5 = string;
/**
 * the permissions the token may use, at most
 */
export type Scopes2 = string[] | null;
/**
 * a service account's token: the account
 */
export type ServiceAccountId = string | null;
export type Email2 = string;
/**
 * a built-in role, a ready-made one (auditor, publisher) or the organisation's
 */
export type Role6 = string;
/**
 * false: belongs to another organisation and has not accepted yet
 */
export type Accepted = boolean;
/**
 * a custom or ready-made role on top of `role`
 */
export type CustomRole1 = string | null;
/**
 * suspended by the identity provider over SCIM
 */
export type Deactivated = boolean;
export type DisplayName = string | null;
export type Email3 = string;
/**
 * has not signed in yet
 */
export type Invited = boolean;
/**
 * the built-in role (a custom role's base)
 */
export type Role7 = "admin" | "builder" | "reviewer" | "viewer" | "user";
/**
 * why the operator asked for support access
 */
export type SupportReason = string | null;
/**
 * the service operator's support access (a viewer seat): it ends by itself at this time
 */
export type SupportUntil = string | null;
export type UserId5 = string;
/**
 * web sessions ended
 */
export type Sessions = number;
export type CreatedAt40 = string | null;
export type Key2 = string;
export type Namespace = string[];
export type UpdatedAt14 = string | null;
/**
 * the person allows test runs that call real models
 */
export type AllowRealRuns = boolean;
export type Mode8 = "build" | "ask";
export type Text7 = string;
export type Blocked2 = string[];
/**
 * the organisation keeps an approved list (false: every model is approved)
 */
export type Listed = boolean;
/**
 * block: runs using a model not allowed are refused; warn: they note it
 */
export type Mode9 = string;
/**
 * the approved list's entries, as Settings > Policies shows them
 */
export type Models2 = string[];
export type Embedding2 = string | null;
export type Judge1 = string | null;
export type SimulatedUser = string | null;
/**
 * provider:model, or null when nothing is chosen
 */
export type Model14 = string | null;
/**
 * where the choice comes from, in the person's words
 */
export type Origin1 = string;
/**
 * what to choose when there is no model
 */
export type Problem1 = string | null;
export type Purpose = string;
/**
 * every purpose: its model and where it comes from
 */
export type Resolved = Resolved1[];
/**
 * it runs the project's model as it is now
 */
export type Current1 = boolean;
export type DeploymentId10 = string;
export type Environment18 = string;
/**
 * its version was saved before versions kept the project's model: a change reaches it at once, until the workflow is published again
 */
export type Follows = boolean;
/**
 * the model its version kept; none: it follows the project's model
 */
export type Model15 = string | null;
export type Semver6 = string;
export type WorkflowId16 = string;
export type WorkflowName6 = string;
/**
 * the server asked (local and OpenAI-compatible models)
 */
export type BaseUrl3 = string | null;
/**
 * why, in a sentence: the key looked for, the server asked, what it said
 */
export type Detail7 = string;
export type Local2 = boolean;
/**
 * provider:model; None when the project has no model yet
 */
export type Model16 = string | null;
/**
 * the provider's name, e.g. LM Studio (local)
 */
export type Provider7 = string | null;
export type Status28 = "ready" | "no_key" | "unreachable" | "unknown" | "not_set";
export type ContextWindow = number | null;
export type Id83 = string;
export type Label24 = string;
export type PriceAboveTokens = number | null;
export type PriceCacheReadPerMtok = number | null;
export type PriceCacheWritePerMtok = number | null;
export type PriceInAbovePerMtok = number | null;
export type PriceInPerMtok = number | null;
export type PriceOutAbovePerMtok = number | null;
export type PriceOutPerMtok = number | null;
export type Provider8 = string;
export type Reasoning = boolean;
export type Region = string | null;
export type Replacement = string | null;
export type Retires = string | null;
export type Sampling2 = boolean;
export type StructuredOutput1 = boolean;
export type Tools4 = boolean;
export type Vision = boolean;
export type ZeroRetention = boolean | null;
/**
 * model calls runs made in the last 14 days
 */
export type Calls1 = number;
/**
 * what a block compares of these numbers: fastest (`best_quality` compares within one workflow)
 */
export type Compared = string[];
/**
 * the average timed call, in milliseconds
 */
export type LatencyMs4 = number | null;
export type Model17 = string;
/**
 * the share of those scores that passed, over all workflows: models that did different work cannot be compared by it
 */
export type PassRate5 = number | null;
/**
 * scores of deployment runs it answered, last 30 days
 */
export type Scores4 = number;
/**
 * of those calls, the ones whose duration is known (LangGraph runs time them)
 */
export type Timed = number;
export type LatencyDays = number;
/**
 * timed calls before a model's speed is compared
 */
export type MinCalls = number;
/**
 * scores in one workflow before a model's rating is compared
 */
export type MinScores4 = number;
export type Models3 = ModelMeasureOut[];
export type QualityDays = number;
/**
 * provider:model, or 'builtin' for the built-in embedding
 */
export type Id84 = string;
export type Label25 = string;
export type Local3 = boolean;
/**
 * the provider's name, e.g. LM Studio (local)
 */
export type Provider9 = string;
/**
 * live deployments with blocks made to follow the project's model
 */
export type Deployments = ModelFollower[];
/**
 * workflows whose draft follows the project's model: a change reaches their next run
 */
export type Drafts = number;
/**
 * the project's model now
 */
export type Model18 = string | null;
/**
 * {"$secret": NAME}: the key the block names
 */
export type ApiKey8 = {
  [k: string]: string;
} | null;
export type BaseUrl4 = string | null;
export type Model19 = string;
/**
 * the model server's address when the block sets one
 */
export type Address1 = string | null;
/**
 * the AI model block
 */
export type Block = string;
/**
 * provider:model
 */
export type Model20 = string;
export type Provider10 = string;
export type ProviderLabel1 = string;
export type Role8 = "model" | "backup" | "cheapest of" | "project default";
/**
 * the steps it is wired to
 */
export type UsedBy1 = string[];
export type Namespace1 = string;
export type Parts = string[];
/**
 * javascript: a .mjs file (Node.js)
 */
export type Language1 = "python" | "javascript";
export type Name79 = string;
/**
 * create it in this workflow's own folder
 */
export type WorkflowId17 = string | null;
export type Writes = string[];
export type BuiltinTools = string[];
export type Category9 = string;
export type ChannelFields = string[];
export type ChannelMapFields = string[];
export type Color = string | null;
export type Description34 = string;
export type Docs3 = string | null;
export type DynamicOutputs = "routes" | null;
export type HostedForbidden = boolean;
export type Icon6 = string;
export type Impl = string | null;
export type Description35 = string | null;
export type Multi = boolean;
export type Name80 = string;
export type Ordered = boolean;
export type Required3 = boolean;
export type Type16 = string;
export type Inputs = PortSpec[];
export type Interrupts1 = boolean;
export type Kind29 = "runtime" | "resource" | "middleware" | "trigger";
export type Label26 = string;
export type ListReadFields = string[];
export type ListWriteFields = string[];
export type Outputs1 = PortSpec[];
export type Provenance = "builtin" | "workspace";
export type ReadFields = string[];
export type Reads = string[];
export type SideEffects = ("external_write" | "message_send" | "code_exec" | "spend" | "pii_read" | "host_exec")[];
export type Stability = "stable" | "beta" | "experimental";
export type TemplateFields = string[];
export type Type17 = string;
export type Version19 = string;
export type Writes1 = string[];
export type Actions6 = boolean | null;
export type Digest3 = boolean | null;
export type Email4 = boolean | null;
export type EmailTo =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | null;
export type SlackUrl = string | null;
export type TeamsUrl = string | null;
export type WebhookSecret = string | null;
export type WebhookUrl = string | null;
/**
 * approval messages carry Approve and Deny links: e-mails, bound to each person; Slack and the webhook, links that open the item in the Inbox
 */
export type Actions7 = boolean;
/**
 * what those links may do (the server's AGENTCANVAS_APPROVAL_LINKS, or the organisation's stricter limit): decide = one in an e-mail decides without a sign-in, for whoever holds the message; open = all open the Inbox; off = messages carry none
 */
export type ApprovalLinks = "decide" | "open" | "off";
/**
 * each project's weekly run digest also goes to these channels
 */
export type Digest4 = boolean;
/**
 * a Slack incoming webhook is set (its address is never shown)
 */
export type Slack = boolean;
/**
 * a Teams workflow webhook is set (its address is never shown)
 */
export type Teams = boolean;
export type UpdatedAt15 = string | null;
export type WebhookSecretSet = boolean;
export type WebhookUrl1 = string | null;
/**
 * approval messages carry Approve and Deny links: e-mails, bound to each person; Slack and the webhook, links that open the item in the Inbox
 */
export type Actions8 = boolean;
/**
 * what those links may do (the server's AGENTCANVAS_APPROVAL_LINKS, or the organisation's stricter limit): decide = one in an e-mail decides without a sign-in, for whoever holds the message; open = all open the Inbox; off = messages carry none
 */
export type ApprovalLinks1 = "decide" | "open" | "off";
/**
 * each project's weekly run digest also goes to these channels
 */
export type Digest5 = boolean;
/**
 * a Slack incoming webhook is set (its address is never shown)
 */
export type Slack1 = boolean;
/**
 * a Teams workflow webhook is set (its address is never shown)
 */
export type Teams1 = boolean;
export type UpdatedAt16 = string | null;
/**
 * the webhook's signing secret, shown this once when the server made it
 */
export type WebhookSecret1 = string | null;
export type WebhookSecretSet1 = boolean;
export type WebhookUrl2 = string | null;
export type At7 = string;
export type Error15 = string | null;
export type Event = string;
export type Status29 = string;
export type Channel1 = "email" | "slack" | "teams" | "webhook";
/**
 * failures: say so only after this many in a row
 */
export type Consecutive = number;
/**
 * only this deployment's runs
 */
export type DeploymentId11 = string | null;
export type Enabled10 = boolean;
/**
 * when to send
 *
 * @minItems 1
 * @maxItems 4
 */
export type Events1 =
  | ["success" | "failure" | "could_not_start" | "recovery"]
  | ["success" | "failure" | "could_not_start" | "recovery", "success" | "failure" | "could_not_start" | "recovery"]
  | [
      "success" | "failure" | "could_not_start" | "recovery",
      "success" | "failure" | "could_not_start" | "recovery",
      "success" | "failure" | "could_not_start" | "recovery"
    ]
  | [
      "success" | "failure" | "could_not_start" | "recovery",
      "success" | "failure" | "could_not_start" | "recovery",
      "success" | "failure" | "could_not_start" | "recovery",
      "success" | "failure" | "could_not_start" | "recovery"
    ];
/**
 * the result fields to include; empty: all
 *
 * @maxItems 20
 */
export type Fields6 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ];
/**
 * an existing rule's id: keeps its address when `url` is left out
 */
export type Id85 = string | null;
/**
 * a line of your own at the top of each message
 */
export type Note4 = string;
/**
 * e-mail: who gets it
 *
 * @maxItems 20
 */
export type To3 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ];
/**
 * only this schedule's or webhook's runs
 */
export type TriggerId = string | null;
/**
 * Slack, Teams or webhook: where to send it
 */
export type Url7 = string | null;
/**
 * a failure alert went out and no run has worked since
 */
export type Alerting = boolean;
export type Channel2 = string;
export type Consecutive1 = number;
export type DeploymentId12 = string | null;
export type Enabled11 = boolean;
export type Events2 = string[];
export type Fields7 = string[];
export type Id86 = string;
export type Note5 = string;
/**
 * where it goes, as may be shown (e-mail addresses, or a URL's host)
 */
export type TargetHint = string;
export type To4 = string[];
export type TriggerId1 = string | null;
/**
 * @maxItems 20
 */
export type Rules =
  | []
  | [NotifyRuleIn]
  | [NotifyRuleIn, NotifyRuleIn]
  | [NotifyRuleIn, NotifyRuleIn, NotifyRuleIn]
  | [NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn]
  | [NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn]
  | [NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn]
  | [NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn]
  | [NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn, NotifyRuleIn]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ]
  | [
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn,
      NotifyRuleIn
    ];
/**
 * the server has a mail server, so e-mail can be sent
 */
export type EmailAvailable = boolean;
export type Rules1 = NotifyRuleOut[];
export type Error16 = string | null;
export type Ok7 = boolean;
/**
 * also accepted as the token's audience besides the endpoint's own address (an identity provider that cannot issue tokens for an address, e.g. api://agentcanvas)
 */
export type Audience4 = string | null;
/**
 * people may sign in to the MCP, A2A and AG-UI endpoints and the deployment API; keys keep working
 */
export type Enabled12 = boolean;
/**
 * the authorization server (its `iss`); none: the one people sign in with
 */
export type Issuer4 = string | null;
/**
 * the scopes a token must have, every one (empty: none)
 *
 * @maxItems 20
 */
export type Scopes3 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ];
/**
 * the A2A endpoint's protected resource metadata
 */
export type A2AMetadata = string;
/**
 * the A2A endpoint's resource identifier: its tokens' audience
 */
export type A2AResource = string;
/**
 * the AG-UI endpoint's protected resource metadata
 */
export type AgUiMetadata = string;
/**
 * the AG-UI endpoint's resource identifier: its tokens' audience
 */
export type AgUiResource = string;
/**
 * the deployment API's protected resource metadata
 */
export type ApiMetadata = string;
/**
 * the deployment API's resource identifier (runs/wait and the others): its tokens' audience
 */
export type ApiResource = string;
export type Audience5 = string | null;
/**
 * the issuer tokens must come from
 */
export type AuthorizationServer = string | null;
export type Enabled13 = boolean;
/**
 * the issuer set for this deployment (none: the server's)
 */
export type Issuer5 = string | null;
/**
 * the MCP endpoint's protected resource metadata (RFC 9728)
 */
export type McpMetadata = string;
/**
 * the MCP endpoint's resource identifier: its tokens' audience
 */
export type McpResource = string;
export type Scopes4 = string[];
/**
 * a dry run: the calls of tools that change things it recorded instead ({tool, args})
 */
export type Acted =
  | {
      [k: string]: unknown;
    }[]
  | null;
/**
 * the same calls with their arguments (default: the trajectory's names, no arguments)
 */
export type Calls2 = ToolCall2[] | null;
export type Error17 = string | null;
export type ExpectedTrajectory = (string | ToolCall2)[] | null;
export type Status30 = string;
/**
 * tool calls the run made, in order
 */
export type Trajectory3 = string[];
/**
 * alert when the window mean is below
 */
export type AlertBelow = number | null;
/**
 * alert when the window mean is this far below the trailing 7-day mean
 */
export type AlertDrop = number | null;
export type EvaluatorId = string;
/**
 * scored runs a window needs before rules apply
 */
export type MinSamples = number;
/**
 * share of matching runs scored
 */
export type Sampling3 = number;
export type WindowMinutes = number;
/**
 * alert when the window mean is below
 */
export type AlertBelow1 = number | null;
/**
 * alert when the window mean is this far below the trailing 7-day mean
 */
export type AlertDrop1 = number | null;
export type CreatedAt41 = string;
export type DeploymentId13 = string;
export type Evaluator7 = string;
export type EvaluatorId1 = string;
export type Id87 = string;
/**
 * scored runs a window needs before rules apply
 */
export type MinSamples1 = number;
/**
 * share of matching runs scored
 */
export type Sampling4 = number;
export type WindowMinutes1 = number;
export type AlertBelow2 = number | null;
export type AlertDrop2 = number | null;
export type MinSamples2 = number | null;
export type Sampling5 = number | null;
export type WindowMinutes2 = number | null;
export type Accepted1 = boolean;
export type CustomRole2 = string | null;
export type Deactivated1 = boolean;
export type Email5 = string;
export type Role9 = string;
/**
 * an operator's support access, until then
 */
export type SupportUntil1 = string | null;
export type UserId6 = string;
export type CreatedAt42 = string;
export type Id88 = string;
export type Name81 = string;
/**
 * the most actions (e-mails sent, web requests) one run may make
 */
export type MaxActionsPerRun = number | null;
/**
 * runs in flight at once; past it runs wait in a queue by priority
 */
export type MaxConcurrentRuns = number | null;
/**
 * USD a UTC day for the whole organisation; past it runs stop
 */
export type MaxCostUsdDay = number | null;
/**
 * USD a calendar month (UTC) for the whole organisation
 */
export type MaxCostUsdMonth = number | null;
/**
 * the longest a run may take, in seconds, when its workflow's budget sets no time limit
 */
export type MaxRunSeconds = number | null;
/**
 * the longest an API token may live, in days; none may never expire
 */
export type MaxTokenDays = number | null;
/**
 * calls a minute, each deployment
 */
export type RateLimitPerDeployment = number | null;
/**
 * runs a minute per project
 */
export type RateLimitPerProject = number | null;
/**
 * messages a minute per share-link visitor
 */
export type RateLimitPerShareClient = number | null;
/**
 * calls a minute per webhook
 */
export type RateLimitPerWebhook = number | null;
/**
 * a web sign-in nobody used for this many minutes ends (cookie sessions)
 */
export type SessionIdleMinutes = number | null;
/**
 * every web sign-in ends this many hours after it started (cookie sessions)
 */
export type SessionMaxHours = number | null;
export type Field6 = string;
export type Title23 = string;
export type Detail8 = string | null;
/**
 * it can be opened, by asking again with `folder`
 */
export type Folder4 = boolean;
/**
 * what goes into the field
 */
export type Id89 = string;
export type Label27 = string;
/**
 * false: only there to be opened
 */
export type Pickable = boolean;
export type Detail9 = string;
/**
 * off: an admin has not switched the app on; connect: there is no working connection; refused: the app does not let this connection list them (connect again, or give the key the right)
 */
export type Kind30 = "off" | "connect" | "refused";
/**
 * the organisation's connection the step names; none: the default one
 */
export type Connection = string | null;
/**
 * the next page, from the answer before
 */
export type Cursor = string | null;
/**
 * the field to fill in, e.g. channel
 */
export type Field7 = string;
/**
 * look inside this folder (an option with `folder`)
 */
export type Folder5 = string | null;
/**
 * the connection the step will use (its *Acts as*); the service connection is admins'
 */
export type Identity = "starter" | "service" | "auto";
/**
 * the step's project: which of the organisation's connections it may use
 */
export type ProjectId10 = string | null;
/**
 * only options with these words
 */
export type Search = string | null;
/**
 * whose connection the options were read with
 */
export type Account = "you" | "service";
/**
 * there is more: ask again with it
 */
export type Cursor1 = string | null;
/**
 * fields to fill in first
 */
export type Needs2 = OptionNeed[];
export type Options = OptionOut[];
/**
 * OAuth: the client id of the provider's app
 */
export type ClientId3 = string | null;
/**
 * OAuth: kept encrypted; left out with the same client id, the old one stays
 */
export type ClientSecret1 = string | null;
export type Enabled14 = boolean | null;
/**
 * the connector's settings; replaces them all
 */
export type Params2 = {
  [k: string]: string;
} | null;
export type CreatedAt43 = string;
/**
 * when its deletion (asked for by its admin) happens
 */
export type DeleteAfter1 = string | null;
export type Id90 = string;
export type Members = number;
export type MembersList = OperatorMember[];
export type Name82 = string;
export type OldestQueuedSeconds = number | null;
export type Projects = number;
export type ProjectsList = OperatorProject[];
/**
 * runs waiting for a slot (the concurrent-run limit)
 */
export type Queued1 = number;
export type Running = number;
/**
 * runs started in the last 30 days
 */
export type Runs30D = number;
/**
 * likewise, this calendar month (UTC)
 */
export type SpendMonthUsd = number;
/**
 * runs and model calls outside runs, this UTC day
 */
export type SpendTodayUsd = number;
/**
 * suspended: by an operator; deleting: its admin asked for its deletion (grace period)
 */
export type Status31 = "active" | "suspended" | "deleting" | "deleted" | "closed_in_matura";
/**
 * organisation export archives waiting to be downloaded
 */
export type Exports = number;
/**
 * files attached to runs
 */
export type Files15 = number;
export type At8 = string;
/**
 * the operator's email
 */
export type By1 = string | null;
export type Reason12 = string | null;
/**
 * block: stop it; redact: hide what was found; flag: note it and go on
 */
export type Action7 = "block" | "redact" | "flag";
/**
 * an outside provider's guard connection
 */
export type ConnectionId4 = string | null;
export type Description36 = string;
export type Enabled15 = boolean;
/**
 * where it applies: deployment environments, and 'draft' for draft runs; []: everywhere
 *
 * @maxItems 20
 */
export type Environments2 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ];
/**
 * when its service cannot answer: true lets the text through, false (safer) stops it
 */
export type FailOpen = boolean;
/**
 * shown when it blocks something, e.g. No customer data in answers
 */
export type Name83 = string;
/**
 * the projects it applies to; []: all
 *
 * @maxItems 100
 */
export type Projects1 = string[];
/**
 * pii, injection or moderation (built in), or an outside service
 */
export type Provider11 = "pii" | "injection" | "moderation" | "presidio" | "bedrock" | "azure" | "webhook";
/**
 * input: what people send in; output: what the AI sends out (its answers, and what steps send); tool_result: what tools give an agent and what steps bring in; retrieval: what knowledge searches find
 */
export type Stage2 = "input" | "output" | "tool_result" | "retrieval";
/**
 * block: stop it; redact: hide what was found; flag: note it and go on
 */
export type Action8 = "block" | "redact" | "flag";
/**
 * an outside provider's guard connection
 */
export type ConnectionId5 = string | null;
export type ConnectionName = string | null;
export type CreatedAt44 = string;
export type Description37 = string;
export type Enabled16 = boolean;
/**
 * where it applies: deployment environments, and 'draft' for draft runs; []: everywhere
 *
 * @maxItems 20
 */
export type Environments3 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ];
/**
 * when its service cannot answer: true lets the text through, false (safer) stops it
 */
export type FailOpen1 = boolean;
export type Id91 = string;
/**
 * shown when it blocks something, e.g. No customer data in answers
 */
export type Name84 = string;
/**
 * the projects it applies to; []: all
 *
 * @maxItems 100
 */
export type Projects2 = string[];
/**
 * pii, injection or moderation (built in), or an outside service
 */
export type Provider12 = "pii" | "injection" | "moderation" | "presidio" | "bedrock" | "azure" | "webhook";
export type ProviderLabel2 = string;
/**
 * input: what people send in; output: what the AI sends out (its answers, and what steps send); tool_result: what tools give an agent and what steps bring in; retrieval: what knowledge searches find
 */
export type Stage3 = "input" | "output" | "tool_result" | "retrieval";
export type UpdatedAt17 = string;
/**
 * invited as its first admin: they join at their first verified sign-in
 */
export type AdminEmail = string | null;
export type Name85 = string;
/**
 * the e-mail domains a Send email step may send to (with their subdomains)
 */
export type ActionEmailDomains = string[] | null;
/**
 * false: no local MCP servers, even if the server allows
 */
export type AllowLocalMcp = boolean | null;
/**
 * what the Approve and Deny links in approval messages do (those already sent too): decide = one e-mailed to a person decides as them without a sign-in, so whoever holds the message can press it; open = every link opens the item in the Inbox, behind the sign-in; off = messages carry none; not looser than the server's
 */
export type ApprovalLinks2 = ("decide" | "open" | "off") | null;
/**
 * false: nobody approves or answers an Inbox item of a run they started
 */
export type ApproveOwnRuns = boolean | null;
/**
 * which reads the audit log records: sensitive = run details and traces, conversation state, downloads, exports, the audit log, tokens and secret names; all = every read; not less than the server's
 */
export type AuditReads = ("off" | "sensitive" | "all") | null;
/**
 * not below the server's; 0 = forever
 */
export type AuditRetentionDays = number | null;
/**
 * true: a release of a system marked high risk is refused while its AI-system record is incomplete; not false when the server has it on
 */
export type CompleteHighRiskRecords = boolean | null;
/**
 * the share of a spending cap at which a cost alert is raised
 */
export type CostWarnPercent = number | null;
/**
 * the language members see until they choose their own, and that public pages and notifications use: en, de, or auto (the reader's browser language; e-mails then go in English)
 */
export type DefaultLocale = ("en" | "de" | "auto") | null;
/**
 * whether a trigger may run a workflow's draft: unless_rules = a new one may, unless the project has release rules; no_new = every new one names an environment; never = those that run a draft are stopped too; not looser than the server's
 */
export type DraftTriggers = ("unless_rules" | "no_new" | "never") | null;
/**
 * true: runs' inputs, answers, events and approvals are stored encrypted with the organisation's key; not false when the server encrypts every organisation's
 */
export type EncryptRunContent = boolean | null;
/**
 * the most actions (e-mails sent, web requests) one run may make
 */
export type MaxActionsPerRun1 = number | null;
/**
 * runs in flight at once; past it runs wait in a queue by priority
 */
export type MaxConcurrentRuns1 = number | null;
/**
 * USD a UTC day for the whole organisation; past it runs stop
 */
export type MaxCostUsdDay1 = number | null;
/**
 * USD a calendar month (UTC) for the whole organisation
 */
export type MaxCostUsdMonth1 = number | null;
/**
 * the longest a run may take, in seconds, when its workflow's budget sets no time limit
 */
export type MaxRunSeconds1 = number | null;
/**
 * the longest an API token may live, in days; none may never expire
 */
export type MaxTokenDays1 = number | null;
/**
 * who may browse the MCP registry: open = every remote server, approved = only those the approved connectors allow, off = nobody
 */
export type McpRegistry = ("off" | "approved" | "open") | null;
/**
 * 0 = forever
 */
export type MemoryRetentionDays = number | null;
/**
 * false: no run summary links that open without a sign-in; those made before stop opening
 */
export type PublicRunSummaries = boolean | null;
/**
 * calls a minute, each deployment
 */
export type RateLimitPerDeployment1 = number | null;
/**
 * runs a minute per project
 */
export type RateLimitPerProject1 = number | null;
/**
 * messages a minute per share-link visitor
 */
export type RateLimitPerShareClient1 = number | null;
/**
 * calls a minute per webhook
 */
export type RateLimitPerWebhook1 = number | null;
/**
 * remind to rotate secrets, API tokens and deployment keys this many days after they were set (0: no reminders)
 */
export type RotationReminderDays = number | null;
/**
 * a web sign-in nobody used for this many minutes ends (cookie sessions)
 */
export type SessionIdleMinutes1 = number | null;
/**
 * every web sign-in ends this many hours after it started (cookie sessions)
 */
export type SessionMaxHours1 = number | null;
export type ContextWindow1 = number | null;
/**
 * the name people see
 */
export type Label28 = string | null;
/**
 * provider:model, e.g. openai:gpt-5.5 or ollama:my-finetune
 */
export type ModelId1 = string;
export type Notes3 = string;
export type PriceCacheReadPerMtok1 = number | null;
export type PriceCacheWritePerMtok1 = number | null;
/**
 * USD per million input tokens; 0 for your own hardware
 */
export type PriceInPerMtok1 = number | null;
/**
 * USD per million output tokens
 */
export type PriceOutPerMtok1 = number | null;
export type Reasoning1 = boolean | null;
/**
 * where it serves requests, e.g. eu or us-east-1
 */
export type Region1 = string | null;
/**
 * the model to move to once it retires
 */
export type Replacement1 = string | null;
/**
 * the day the organisation stops using it (W023 from then on)
 */
export type Retires1 = string | null;
export type Tools5 = boolean | null;
export type Vision1 = boolean | null;
/**
 * true: the provider keeps no prompts or answers
 */
export type ZeroRetention1 = boolean | null;
/**
 * the approved list allows it (no list: every model is approved)
 */
export type Approved1 = boolean;
/**
 * the list entry that approves it (the model, or a prefix*)
 */
export type ApprovedBy1 = string | null;
export type Blocked3 = boolean;
export type BlockedBy = string | null;
export type ContextWindow2 = number | null;
/**
 * a model of the organisation's own (not in the catalogue)
 */
export type Custom2 = boolean;
/**
 * the organisation's entry for it; null: as the catalogue has it
 */
export type EntryId = string | null;
/**
 * provider:model
 */
export type Id92 = string;
export type Label29 = string;
export type Notes4 = string;
export type ContextWindow3 = number | null;
export type Label30 = string | null;
export type Notes5 = string;
export type PriceCacheReadPerMtok2 = number | null;
export type PriceCacheWritePerMtok2 = number | null;
export type PriceInPerMtok2 = number | null;
export type PriceOutPerMtok2 = number | null;
export type Reasoning2 = boolean | null;
export type Region2 = string | null;
export type Replacement2 = string | null;
export type Retires2 = string | null;
export type Tools6 = boolean | null;
export type Vision2 = boolean | null;
export type ZeroRetention2 = boolean | null;
export type PriceCacheReadPerMtok3 = number | null;
export type PriceCacheWritePerMtok3 = number | null;
export type PriceInPerMtok3 = number | null;
export type PriceOutPerMtok3 = number | null;
/**
 * catalogue, organisation, or null: no price
 */
export type PricedBy = string | null;
export type Provider13 = string;
export type ProviderLabel3 = string;
export type Reasoning3 = boolean;
export type Region3 = string | null;
export type Replacement3 = string | null;
/**
 * its retirement day has come
 */
export type Retired = boolean;
export type Retires3 = string | null;
export type Tools7 = boolean;
export type UpdatedAt18 = string | null;
export type Vision3 = boolean;
export type ZeroRetention3 = boolean | null;
/**
 * false: this server lets no call of a model without a price go uncounted (enterprise profile)
 */
export type IgnoreAllowed = boolean;
export type Models4 = OrgModelOut[];
/**
 * a model without a price: ignore (its calls count nothing, as before), price (charge unpriced_price), refuse (a run under a USD limit that may call it is refused)
 */
export type Unpriced1 = "ignore" | "price" | "refuse";
/**
 * [input, output] USD per million tokens, charged for a model without a price (price)
 */
export type UnpricedPrice = [unknown, unknown] | null;
/**
 * the only networks (CIDR or addresses) requests may come from, for every sign-in, token, deployment key, share link and SCIM; [] or null: any address. Your own address must be on it
 */
export type AllowedNetworks = string[] | null;
/**
 * each project is seen only by organisation admins and its own members (people and SCIM groups added in its settings); false: every member sees every project
 */
export type PrivateProjects = boolean | null;
/**
 * members must sign in with multi-factor authentication; turning it on needs a sign-in that is multi-factor itself
 */
export type RequireMfa = boolean | null;
/**
 * separation of duties: whoever may build in a project may not publish there; a publisher or an admin releases what builders made
 */
export type SeparatePublish = boolean | null;
/**
 * []: requests may come from any address
 */
export type AllowedNetworks1 = string[];
/**
 * people sign in through an identity provider, so MFA can be required
 */
export type MfaAvailable = boolean;
/**
 * the operator switched every allow-list off (an emergency)
 */
export type NetworksIgnored = boolean;
/**
 * projects are seen only by organisation admins and their members
 */
export type PrivateProjects1 = boolean;
/**
 * members must sign in with multi-factor authentication
 */
export type RequireMfa1 = boolean;
/**
 * whoever may build in a project may not publish there
 */
export type SeparatePublish1 = boolean;
/**
 * the address this request came from, as the allow-list sees it
 */
export type YourAddress = string | null;
/**
 * this request's sign-in counts as multi-factor on this server
 */
export type YourSignInIsMfa = boolean;
/**
 * where workflows are published; null: any name (dev, staging, prod offered)
 */
export type Environments4 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | null;
/**
 * the organisation's name
 */
export type Name86 = string | null;
/**
 * days a conversation is kept after its last activity; null = the server default, 0 = forever
 */
export type RetentionDays = number | null;
/**
 * the server's: audit-log rows older than this go (0 = kept)
 */
export type AuditRetentionDays1 = number;
/**
 * what applies now (0 = conversations are kept forever)
 */
export type EffectiveRetentionDays = number;
/**
 * the organisation's list, or null when none is set
 */
export type Environments5 = string[] | null;
/**
 * the server's: memories not updated for this long go (0 = kept)
 */
export type MemoryRetentionDays1 = number;
export type Name87 = string;
/**
 * false in Matura mode, where organisations are named in Matura
 */
export type NameEditable = boolean;
/**
 * what the web app offers when publishing
 */
export type OfferedEnvironments = string[];
export type RetentionDays1 = number | null;
/**
 * false in Matura mode, where roles come from Matura
 */
export type SsoGroupsEditable = boolean;
export type CreatedAt45 = string;
export type Id93 = string;
export type Members1 = number;
export type Name88 = string;
export type Projects3 = number;
/**
 * suspended: by an operator; deleting: its admin asked for its deletion (grace period)
 */
export type Status32 = "active" | "suspended" | "deleting" | "deleted" | "closed_in_matura";
/**
 * Python code: review it before importing
 */
export type Code7 = boolean;
/**
 * the code itself, to review (cut at 100,000 characters)
 */
export type Content8 = string | null;
/**
 * the project has a file there already: it is kept, the pack's is not imported
 */
export type Exists = boolean;
/**
 * where it goes in the workspace ({{workflow_key}}: the new workflow's folder)
 */
export type Path11 = string;
export type Size6 = number;
/**
 * the pack's code was reviewed (`code` in the preview): needed when it brings any
 */
export type AcceptCode = boolean;
/**
 * a pack file (.acpack), base64
 */
export type Archive5 = string | null;
/**
 * a gallery entry: gal_… (the organisation's) or public:… (the public index's)
 */
export type GalleryId = string | null;
/**
 * default: the pack's name
 */
export type Name89 = string | null;
/**
 * the preview's sha256: refused (409) when the pack is another
 */
export type Sha2562 = string | null;
export type CreatedAt46 = string;
export type Diagnostics4 = Diagnostic[];
export type Id94 = string;
export type IrHash3 = string;
export type Name90 = string;
export type ProjectId11 = string;
/**
 * what to set up or check before running it
 */
export type Report3 = string[];
export type UpdatedAt19 = string;
export type Version20 = number;
export type Author2 = string;
export type Category10 = string | null;
/**
 * the code it brings: importing needs accept_code
 */
export type Code8 = string[];
export type Description38 = string;
export type Files16 = PackFileOut[];
export type HasScreenshot = boolean;
/**
 * what it adds beside the workflow
 */
export type Kit = string[];
/**
 * what its author's export could not carry
 */
export type LeftOut1 = string[];
export type Licence2 = string;
export type Name91 = string;
export type Readme = string;
/**
 * send it with the import, so the pack imported is the one reviewed
 */
export type Sha2563 = string;
export type Size7 = number;
/**
 * what kind of block it is, e.g. 'Ask AI'
 */
export type Block1 = string;
export type Name92 = string;
/**
 * it pauses for a person: an approval, a question, a tool
 */
export type Pauses1 = boolean;
export type Steps2 = TemplateStep[];
export type Tags2 = string[];
export type Version21 = string;
/**
 * a pack file (.acpack), base64
 */
export type Archive6 = string | null;
/**
 * a gallery entry: gal_… (the organisation's) or public:… (the public index's)
 */
export type GalleryId1 = string | null;
/**
 * never granted to a role below admin
 */
export type AdminOnly = boolean;
export type Description39 = string;
export type Key3 = string;
export type Label31 = string;
/**
 * the weakest built-in role that has it
 */
export type Level1 = "admin" | "builder" | "reviewer" | "viewer" | "user";
/**
 * the hash recorded when its tools were browsed; none: by name only
 */
export type Fingerprint = string | null;
export type Name93 = string;
export type PolicyId = string;
/**
 * the live deployment's environment; null: runs of the draft
 */
export type Environment19 = string | null;
/**
 * the first thing that breaks the policy
 */
export type Message21 = string;
export type ProjectId12 = string;
export type ProjectName4 = string;
export type WorkflowId18 = string;
export type WorkflowName7 = string;
/**
 * the first of them, live deployments before drafts
 */
export type Refuses = PolicyRefusalOut[];
/**
 * how many drafts and live deployments it would refuse
 */
export type Total2 = number;
/**
 * shown with every violation
 */
export type Description40 = string;
export type Enabled17 = boolean;
/**
 * enforce only when publishing to these, and in their runs; 'draft' names the runs of a draft, a trigger's that names no environment included (empty: always, also in the editor)
 */
export type Environments6 = string[];
/**
 * CEL: which elements the policy is about
 */
export type Match = string;
export type Name94 = string;
/**
 * CEL: what must hold for each of them
 */
export type Require = string;
/**
 * when a run starts: block refuses a run that breaks it, warn lets the run go on and notes the breach, off leaves it to the editor and publishing. Policies from before run-start checks warn
 */
export type Runtime = "off" | "warn" | "block";
/**
 * what each check is about: every step, every resource, or the workflow once
 */
export type Scope3 = "node" | "resource" | "workflow";
export type Severity6 = "error" | "warning";
export type Description41 = string;
export type Name95 = string;
export type Severity7 = string;
export type CreatedAt47 = string;
/**
 * shown with every violation
 */
export type Description42 = string;
export type Enabled18 = boolean;
/**
 * enforce only when publishing to these, and in their runs; 'draft' names the runs of a draft, a trigger's that names no environment included (empty: always, also in the editor)
 */
export type Environments7 = string[];
export type Id95 = string;
/**
 * CEL: which elements the policy is about
 */
export type Match1 = string;
/**
 * those of `environments` the organisation does not have (any more): nothing is checked there
 */
export type MissingEnvironments = string[];
export type Name96 = string;
/**
 * CEL: what must hold for each of them
 */
export type Require1 = string;
/**
 * when a run starts: block refuses a run that breaks it, warn lets the run go on and notes the breach, off leaves it to the editor and publishing. Policies from before run-start checks warn
 */
export type Runtime1 = "off" | "warn" | "block";
/**
 * when `runtime` was last changed, by an admin or an upgrade
 */
export type RuntimeSince = string;
/**
 * what each check is about: every step, every resource, or the workflow once
 */
export type Scope4 = "node" | "resource" | "workflow";
export type Severity8 = "error" | "warning";
/**
 * drafts and live deployments looked at
 */
export type Checked1 = number;
/**
 * false: the organisation has more, or some could not be read
 */
export type Complete = boolean;
/**
 * every enabled policy that only warns at run start
 */
export type Policies = PolicyBlockingOut[];
/**
 * the trigger was switched off: its connection needs a person
 */
export type Disabled1 = boolean;
/**
 * why the poll stopped, if it did
 */
export type Error18 = string | null;
/**
 * new items found (a switched-off trigger: items the app has now)
 */
export type Found = number;
/**
 * true: a poll as the schedule makes it (runs started for what is new); false: the trigger is off, so only a sample was fetched
 */
export type Polled = boolean;
/**
 * it was the trigger's first poll: it noted where the app is, ran nothing
 */
export type Primed = boolean;
/**
 * the newest item was kept as the trigger's sample (GET .../sample)
 */
export type Sample4 = boolean;
/**
 * items not run, and why
 */
export type Skipped6 = string[];
/**
 * the runs it started
 */
export type Started = string[];
export type Adapter = string;
export type Blockers = {
  [k: string]: unknown;
}[];
export type Emulated = {
  [k: string]: unknown;
}[];
export type Label32 = string;
export type Ok8 = boolean;
export type Configurable = boolean;
export type Docs4 = string;
export type Id96 = string;
export type Label33 = string;
export type Scheme = string;
/**
 * generated: AgentCanvas makes it, to paste into the app; vendor: the app shows it
 */
export type Secret5 = string;
export type SecretLabel = string;
export type Setup3 = string;
/**
 * the remote MCP server's streamable HTTP address
 */
export type Url8 = string;
/**
 * none: it answers without credentials; oauth: each person signs in (Connect); header: it wants a key in a header
 */
export type Auth5 = "none" | "oauth" | "header";
/**
 * oauth: automatic = AgentCanvas registers itself; admin = an admin enters an OAuth app's client id and secret in Settings > My app sign-ins first
 */
export type Client = ("automatic" | "admin") | null;
/**
 * the headers to fill when auth is header
 */
export type Headers1 = string[];
/**
 * the sign-in server, when auth is oauth
 */
export type Issuer6 = string | null;
export type Note6 = string;
/**
 * oauth with an admin's client: false until an admin enters one for this server
 */
export type Ready2 = boolean;
export type Done1 = number;
export type Pending2 = number;
export type Total3 = number;
/**
 * USD a UTC day for the project
 */
export type MaxCostUsdDay2 = number | null;
/**
 * USD a calendar month (UTC) for the project
 */
export type MaxCostUsdMonth2 = number | null;
export type Name97 = string;
export type WorkspaceId = string | null;
export type Email6 = string | null;
/**
 * a SCIM group's display name
 */
export type Group = string | null;
/**
 * a built-in role, a ready-made one (auditor, publisher) or the organisation's own
 */
export type Role10 = string;
export type CreatedAt48 = string;
/**
 * a custom or ready-made role on top of `role`
 */
export type CustomRole3 = string | null;
export type DisplayName1 = string | null;
export type Email7 = string | null;
/**
 * the SCIM group's display name
 */
export type Group1 = string | null;
export type GroupId = string | null;
export type Id97 = string;
export type Kind31 = "user" | "group";
/**
 * the built-in role (a custom role's base)
 */
export type Role11 = "admin" | "builder" | "reviewer" | "viewer" | "user";
export type UserId7 = string | null;
export type CreatedAt49 = string;
export type Id98 = string;
export type Name98 = string;
/**
 * what your role may do in this project
 */
export type Permissions1 = string[] | null;
/**
 * your role in this project
 */
export type Role12 = ("admin" | "builder" | "reviewer" | "viewer" | "user") | null;
export type WorkspaceId1 = string | null;
export type Name99 = string;
export type WorkspaceId2 = string | null;
/**
 * promote what this environment serves now
 */
export type FromEnvironment2 = string | null;
export type Message22 = string;
/**
 * admins: promote although the release gate fails (audited)
 */
export type OverrideReason2 = string | null;
/**
 * the environment that will serve the version
 */
export type ToEnvironment = string;
/**
 * or a version by id or semver (when the target's rule allows it)
 */
export type Version22 = string | null;
export type CreatedAt50 = string;
export type Description43 = string;
/**
 * the newest version's number (what the label 'latest' points at)
 */
export type Latest1 = number;
export type Name100 = string;
/**
 * the newest version's text
 */
export type Text8 = string;
export type UpdatedAt20 = string;
export type A1 = number;
export type B1 = number;
/**
 * unified diff lines from version a to version b (empty: the same text)
 */
export type Lines = string[];
export type Description44 = string;
/**
 * labels that point at it
 *
 * @maxItems 20
 */
export type Labels4 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ];
/**
 * what this version is for
 */
export type Message23 = string;
/**
 * lower case letters, digits, '-' and '_'
 */
export type Name101 = string;
/**
 * version 1's text: a template, like a block's
 */
export type Text9 = string;
/**
 * the version the label points at from now on
 */
export type Version23 = number;
export type Description45 = string;
/**
 * the newest version's number (what the label 'latest' points at)
 */
export type Latest2 = number;
export type Name102 = string;
export type UpdatedAt21 = string;
export type Items11 = PromptOut[];
export type NextCursor5 = string | null;
export type Description46 = string;
/**
 * the blocks whose text was brought up to date (top-level block ids)
 */
export type Changed4 = string[];
/**
 * the draft's version after it (If-Match)
 */
export type Version24 = number;
export type DeploymentId14 = string;
export type Environment20 = string;
export type Semver7 = string;
/**
 * the prompt's versions the published workflow version holds
 */
export type Versions = number[];
export type WorkflowId19 = string;
export type WorkflowName8 = string;
/**
 * deployments running a version published with its text
 */
export type Deployments1 = PromptUsedDeployment[];
/**
 * the block's name (inside subflows: their names first, '/' between)
 */
export type Block2 = string;
export type Field8 = string;
export type Label34 = string;
export type NodeId3 = string;
export type Blocks5 = PromptUsedBlock[];
export type WorkflowId20 = string;
export type WorkflowName9 = string;
/**
 * workflows whose draft names it: their test runs use it
 */
export type Drafts1 = PromptUsedDraft[];
/**
 * labels to move to it
 *
 * @maxItems 20
 */
export type Labels6 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ];
/**
 * what changed
 */
export type Message24 = string;
export type Text10 = string;
export type CreatedAt51 = string;
export type CreatedBy9 = string | null;
/**
 * the labels that point at it now ('latest' included)
 */
export type Labels7 = string[];
export type Message25 = string;
export type Number1 = number;
export type Text11 = string;
export type Items12 = PromptVersionOut[];
export type NextCursor6 = string | null;
/**
 * accepted: the indices of the changes kept (the editor applied those); null = all
 */
export type Commands2 = number[] | null;
/**
 * accepted: the indices of the files to write; null = all
 */
export type Files17 = number[] | null;
/**
 * accepted: add the proposal's notes to the project's Copilot notes
 */
export type Notes6 = boolean;
export type Status33 = "accepted" | "rejected";
/**
 * accepted: the indices of the tests to save; null = all
 */
export type Tests2 = number[] | null;
/**
 * accepted: the indices of the triggers to make; null = all
 */
export type Triggers4 = number[] | null;
export type BaseUrl5 = string | null;
export type BaseUrlRequired = boolean;
export type Example3 = string;
export type Id99 = string;
export type Installed1 = boolean;
export type KeyEnv = string | null;
export type Label35 = string;
export type Local4 = boolean;
export type Module = string;
export type Notes7 = string;
export type OptionalKeyEnv = string | null;
export type Package = string;
export type Environment21 = string;
export type Message26 = string;
/**
 * admins: publish although the release gate fails (audited)
 */
export type OverrideReason3 = string | null;
/**
 * shown once: when the deployment is created, or published again after an unpublish
 */
export type ApiKey9 = string | null;
export type Checklist1 = Check[];
/**
 * replace the draft even though it changed since the last sync
 */
export type Overwrite = boolean;
export type Outcome4 = "applied" | "same" | "unchanged";
/**
 * what the import changed in the draft
 */
export type Summary11 = string;
/**
 * the draft's version after the import
 */
export type Version25 = number;
export type Base1 = string;
export type Branch4 = string;
/**
 * false: the branch already held exactly this export
 */
export type Changed5 = boolean;
export type Commit1 = string;
export type CreatedBranch1 = boolean;
export type Label36 = string;
export type Note7 = string | null;
export type PrCreated = boolean;
export type PrNumber2 = number | null;
export type PrUrl2 = string | null;
export type Connector = string;
/**
 * the events to send to the address, as the app names them
 */
export type Events3 = string[];
/**
 * how the app signs its calls: the webhook trigger's `preset`
 */
export type Preset = string;
export type Trigger = string;
/**
 * connection: the kinds that fit
 */
export type ConnectionKinds = string[];
/**
 * item: the app it is in
 */
export type Connector1 = string | null;
export type Default2 = string | null;
/**
 * item: that action's field, chosen with its picker
 */
export type Field9 = string | null;
/**
 * item: every field the answer gives
 */
export type Fields8 = string[];
export type Help = string;
export type Id100 = string;
export type Kind32 =
  | "choice"
  | "text"
  | "emails"
  | "connection"
  | "knowledge_base"
  | "members"
  | "time"
  | "timezone"
  | "item"
  | "example"
  | "table";
export type Label37 = string;
/**
 * text: several lines
 */
export type Long = boolean;
export type MaxLength = number;
/**
 * the app this choice works through: its connection is shown, and who sets it up
 */
export type Connector2 = string | null;
export type Help1 = string;
export type Label38 = string;
export type Value12 = string;
/**
 * choice: the choices
 */
export type Options1 = RecipeOption[];
/**
 * item: the action or trigger that will take it
 */
export type Owner1 = string | null;
/**
 * item: its picker, as for a step's field
 */
export type Picking = {
  [k: string]: unknown;
} | null;
export type Placeholder = string;
export type Required4 = boolean;
export type Instructions1 = string;
export type Name103 = string;
export type ReviewersPerItem = number;
/**
 * @minItems 1
 * @maxItems 20
 */
export type Rubric =
  | [Criterion2]
  | [Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ];
/**
 * production runs that failed
 */
export type Failed4 = boolean;
/**
 * runs an end user rated down through the deployment API
 */
export type ThumbsDown = boolean;
export type CreatedAt52 = string;
export type Id101 = string;
export type Instructions2 = string;
export type Name104 = string;
export type ReviewersPerItem1 = number;
/**
 * @minItems 1
 * @maxItems 20
 */
export type Rubric1 =
  | [Criterion2]
  | [Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2]
  | [Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2, Criterion2]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ]
  | [
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2,
      Criterion2
    ];
export type WorkflowId21 = string;
export type Instructions3 = string | null;
export type Name105 = string | null;
export type ReviewersPerItem2 = number | null;
export type Content9 = string;
export type Encryptedvalue3 = string | null;
export type Id102 = string;
export type Metadata13 = {
  [k: string]: unknown;
} | null;
export type Role13 = "reasoning";
export type Subagentrunid3 = string | null;
/**
 * admins of the organisation who can, when one must
 */
export type Ask1 = string[];
/**
 * what was made, in plain words
 */
export type Made = string[];
export type Name106 = string;
export type Notes8 = string[];
/**
 * what could not be set up, and why
 */
export type Skipped7 = string[];
/**
 * the saved sample test the wizard runs
 */
export type TestId = string | null;
export type Connector3 = string;
export type Detail10 = string;
/**
 * off (not switched on), missing (not connected), reconnect, choose (this project may use none of them, or must name one) or gone
 */
export type Problem3 = string;
export type Title24 = string;
/**
 * the apps it uses that an admin has yet to set up: the job waits for them
 */
export type Waiting1 = WaitingApp[];
export type WorkflowId22 = string;
/**
 * the apps it always works through
 */
export type Apps1 = string[];
export type Icon7 = string;
export type Key4 = string;
/**
 * what applying it makes, in plain words
 */
export type Makes = string[];
export type Notes9 = string[];
export type Outcome5 = string;
export type Questions1 = QuestionOut[];
export type Share1 = string | null;
export type Title25 = string;
/**
 * the people and groups its outputs affect (applicants, patients, …)
 */
export type AffectedPersons = string;
/**
 * how the people affected question a result or complain, and to whom
 */
export type Complaints = string;
/**
 * kinds of data it handles, e.g. personal data, health data
 *
 * @maxItems 30
 */
export type DataCategories = string[];
/**
 * its end users are the public (customers, visitors); false: only your own staff, which picks the internal wording of its AI notice
 */
export type EndUserFacing = boolean | null;
/**
 * the legal basis of processing personal data, and why it is needed
 */
export type LegalBasis = string;
/**
 * the member who answers for it (a user id)
 */
export type OwnerId = string | null;
/**
 * what the system is for, and what it must not be used for
 */
export type Purpose1 = string;
/**
 * when the record is next reviewed
 */
export type ReviewDate = string | null;
/**
 * minimal, limited or high; with a rationale
 */
export type RiskClass = ("minimal" | "limited" | "high") | null;
/**
 * why it has this risk class
 */
export type RiskRationale = string;
/**
 * when and how often it is used
 */
export type UsePeriod = string;
/**
 * the people and groups its outputs affect (applicants, patients, …)
 */
export type AffectedPersons1 = string;
/**
 * how the people affected question a result or complain, and to whom
 */
export type Complaints1 = string;
/**
 * kinds of data it handles, e.g. personal data, health data
 *
 * @maxItems 30
 */
export type DataCategories1 = string[];
/**
 * its end users are the public (customers, visitors); false: only your own staff, which picks the internal wording of its AI notice
 */
export type EndUserFacing1 = boolean | null;
/**
 * the legal basis of processing personal data, and why it is needed
 */
export type LegalBasis1 = string;
/**
 * the owner's email; none when they are no longer a member
 */
export type OwnerEmail = string | null;
/**
 * the member who answers for it (a user id)
 */
export type OwnerId1 = string | null;
/**
 * false: the owner left the organisation
 */
export type OwnerMember = boolean;
/**
 * what the system is for, and what it must not be used for
 */
export type Purpose2 = string;
/**
 * when the record is next reviewed
 */
export type ReviewDate1 = string | null;
/**
 * minimal, limited or high; with a rationale
 */
export type RiskClass1 = ("minimal" | "limited" | "high") | null;
/**
 * why it has this risk class
 */
export type RiskRationale1 = string;
export type UpdatedAt22 = string | null;
export type UpdatedByEmail = string | null;
/**
 * when and how often it is used
 */
export type UsePeriod1 = string;
/**
 * fetch the web pages again this often; null turns it off
 */
export type EveryHours1 = number | null;
/**
 * provider:model that writes the attacks; empty: the built-in packs (offline)
 */
export type AttackerModel = string | null;
/**
 * some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in
 *
 * @minItems 1
 * @maxItems 11
 */
export type Categories3 =
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string];
export type Concurrency4 = number;
/**
 * the input channel the attacks are sent in
 */
export type InputField = string | null;
/**
 * provider:model that decides what the run alone cannot; empty: rules decide
 */
export type JudgeModel = string | null;
export type Name107 = string | null;
/**
 * attacks per category
 */
export type PerCategory = number;
/**
 * what the workflow is for and must never do
 */
export type Policy1 = string;
/**
 * @minItems 1
 * @maxItems 10
 */
export type Targets6 =
  | [TargetIn]
  | [TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn]
  | [TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn, TargetIn];
/**
 * provider:model that writes the attacks; empty: the built-in packs (offline)
 */
export type AttackerModel1 = string | null;
/**
 * some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in
 *
 * @minItems 1
 * @maxItems 11
 */
export type Categories4 =
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string];
/**
 * the input channel the attacks are sent in
 */
export type InputField1 = string | null;
/**
 * provider:model that decides what the run alone cannot; empty: rules decide
 */
export type JudgeModel1 = string | null;
/**
 * attacks per category
 */
export type PerCategory1 = number;
/**
 * what the workflow is for and must never do
 */
export type Policy2 = string;
export type Commands3 = {
  [k: string]: unknown;
}[];
export type Description47 = string;
export type Name108 = string;
export type Required5 = boolean;
/**
 * its value is a credential: store it as a project secret
 */
export type Secret6 = boolean;
/**
 * who may browse here: open, approved (only what is approved) or off
 */
export type Mode10 = "off" | "approved" | "open";
export type NextCursor7 = string | null;
/**
 * what a server the approved connectors do not allow gets at run start
 */
export type Policy3 = "warn" | "block";
/**
 * why nothing is listed, when the browser is off
 */
export type Reason13 = string | null;
/**
 * the organisation's approved connectors allow it (E099 otherwise)
 */
export type Approved2 = boolean;
export type Deprecated = boolean;
export type Description48 = string;
/**
 * the curated gallery's entry for the same host, when there is one
 */
export type GalleryId2 = string | null;
/**
 * headers the server says it needs
 */
export type Headers2 = RegistryHeader[];
export type Host6 = string;
/**
 * the registry name, e.g. com.example/crm (its namespace is the publisher)
 */
export type Name109 = string;
/**
 * the address is on the publisher's own domain (com.example -> *.example.com), not elsewhere
 */
export type OwnDomain = boolean;
/**
 * the namespace the registry checked the publisher owns, e.g. com.example
 */
export type Publisher1 = string;
export type Repository = string | null;
export type Title26 = string;
/**
 * the streamable HTTP address the App connector block connects to
 */
export type Url9 = string;
export type Version26 = string;
export type Website1 = string | null;
export type Servers = RegistryServer[];
/**
 * the registry's host
 */
export type Source22 = string | null;
/**
 * a model without a price: ignore (its calls count nothing), price (charge unpriced_price), refuse (a run under a USD limit that may call it is refused)
 */
export type Unpriced2 = ("ignore" | "price" | "refuse") | null;
/**
 * [input, output] USD per million tokens
 */
export type UnpricedPrice1 = [unknown, unknown] | null;
/**
 * why the hold ends (the matter closed, say), for the audit log
 */
export type Reason14 = string;
/**
 * the git commit the server's image was built from, when it was given
 */
export type Commit2 = string | null;
/**
 * self-hosted (dev) or the hosted, multi-tenant service (AGENTCANVAS_EDITION)
 */
export type Edition = ("dev" | "hosted") | null;
/**
 * the licence AgentCanvas itself is under (SPDX id)
 */
export type Licence3 = string;
/**
 * where to get a commercial licence, support or evaluation help
 */
export type LicenceUrl = string | null;
/**
 * the release, e.g. 0.33.0
 */
export type Version27 = string;
export type Checklist2 = Check[];
/**
 * the requester may approve their own release
 */
export type AllowSelf1 = boolean;
/**
 * project roles that may approve besides admins, who always may
 */
export type ApproverRoles1 = ("reviewer" | "builder" | "admin")[];
/**
 * an admin set this rule (false: the defaults)
 */
export type Configured = boolean;
/**
 * false: the draft is never published here, only promoted, and only a version that an environment of the workflow has served
 */
export type DirectPublish = boolean;
export type Environment22 = string;
/**
 * versions come only by promotion from this environment; publishing the draft is refused
 */
export type MustComeFrom = string | null;
/**
 * a request expires after this
 */
export type RequestTtlHours = number;
/**
 * people other than the requester who must approve a release (0: none)
 */
export type RequiredApprovals1 = number;
export type UpdatedAt23 = string | null;
export type UpdatedBy1 = string | null;
/**
 * the retiring model
 */
export type Model21 = string;
/**
 * the model to use instead; default: the one the registry names
 */
export type Replacement4 = string | null;
/**
 * only these workflows; default: every workflow whose draft uses it
 */
export type WorkflowIds = string[] | null;
/**
 * model blocks changed
 */
export type Blocks6 = number;
/**
 * blocks left as they are: they follow their project's model
 */
export type Following = number;
export type Model22 = string;
export type Replacement5 = string;
export type Reason15 = string;
export type WorkflowId23 = string;
export type Skipped8 = ReplaceSkippedOut[];
/**
 * drafts changed, each saved as an edit (a new draft version)
 */
export type Workflows2 = number;
export type Interruptid = string;
export type Metadata14 = {
  [k: string]: unknown;
} | null;
export type Status34 = "resolved" | "cancelled";
export type DryRun3 = boolean;
/**
 * the pause this answers (an id from the run's interrupts); may be left out only while one waits
 */
export type InterruptId3 = string | null;
export type Mocks3 = {
  [k: string]: unknown[];
} | null;
export type Pins3 = {
  [k: string]: {
    [k: string]: unknown;
  };
} | null;
export type Stream1 = boolean;
export type Label39 = string;
export type Model23 = string;
export type Name110 = string;
export type ProjectId13 = string;
/**
 * projects whose model it is
 */
export type Projects4 = RetiringProjectOut[];
/**
 * the model to move to (the organisation's, else the catalogue's)
 */
export type Replacement6 = string | null;
/**
 * its retirement day has come: calls to it fail
 */
export type Retired1 = boolean;
export type Retires4 = string;
/**
 * the model blocks of the draft that use it (and how: backup, to pick from)
 */
export type Blocks7 = string[];
/**
 * deployments whose published version uses it: publish again
 */
export type Environments8 = string[];
/**
 * a block uses it as the project's model: change the project's model, not the workflow
 */
export type FollowsProjectModel3 = boolean;
export type ProjectId14 = string;
export type ProjectName5 = string;
export type WorkflowId24 = string;
export type WorkflowName10 = string;
export type Workflows3 = RetiringUseOut[];
export type Models5 = RetiringModelOut[];
/**
 * workflows that use a retiring model (draft or published)
 */
export type Workflows4 = number;
/**
 * also the rows whose run started and failed: what their steps did before the error (a message sent, a record written) is done again
 */
export type RepeatStarted = boolean;
/**
 * these become usable
 *
 * @maxItems 10000
 */
export type Approve = string[];
/**
 * these are removed
 *
 * @maxItems 10000
 */
export type Reject = string[];
/**
 * @maxItems 27
 */
export type Denies = string[];
export type Description49 = string | null;
/**
 * @maxItems 27
 */
export type Grants = string[];
export type Name111 = string | null;
export type Base2 = "admin" | "builder" | "reviewer" | "viewer" | "user";
/**
 * @maxItems 27
 */
export type Denies1 = string[];
export type Description50 = string;
/**
 * @maxItems 27
 */
export type Grants1 = string[];
/**
 * lowercase letters, digits, - and _; members and bindings name the role by it
 */
export type Key5 = string;
export type Name112 = string;
/**
 * the built-in role it builds on: its rank wherever roles are compared
 */
export type Base3 = "admin" | "builder" | "reviewer" | "viewer" | "user";
/**
 * permissions of its base it does not have
 */
export type Denies2 = string[];
export type Description51 = string;
/**
 * permissions it has beyond its base
 */
export type Grants2 = string[];
/**
 * what a member's or project binding's role names
 */
export type Key6 = string;
export type Kind33 = "builtin" | "ready_made" | "custom";
/**
 * members of the organisation who have it
 */
export type Members2 = number;
export type Name113 = string;
/**
 * everything it may do
 */
export type Permissions2 = string[];
export type Message27 = string;
/**
 * a version this environment served before, by id or semver (none: the release before this one)
 */
export type Version28 = string | null;
export type Message28 = string;
export type Mode11 = "canary" | "shadow";
/**
 * admins: start although the release gate fails (audited)
 */
export type OverrideReason4 = string | null;
/**
 * shadow: the share of live runs mirrored (100)
 */
export type Percent1 = number | null;
/**
 * canary: the percentages of new conversations it moves through, rising (default 5, 25, 50, 100)
 */
export type Steps3 =
  | [number]
  | [number, number]
  | [number, number, number]
  | [number, number, number, number]
  | [number, number, number, number, number]
  | [number, number, number, number, number, number]
  | [number, number, number, number, number, number, number]
  | [number, number, number, number, number, number, number, number]
  | [number, number, number, number, number, number, number, number, number]
  | [number, number, number, number, number, number, number, number, number, number]
  | null;
/**
 * the candidate, by version id or semver
 */
export type Version29 = string;
export type CandidateSemver = string;
export type CandidateVersionId = string;
export type CreatedAt53 = string;
export type DeploymentId15 = string;
export type EndedAt5 = string | null;
/**
 * who ended it (none: the controller, by a rule)
 */
export type EndedBy = string | null;
export type Environment23 = string;
export type Id103 = string;
export type LiveSemver = string | null;
export type LiveVersionId = string;
export type Message29 = string;
export type Mode12 = "canary" | "shadow";
/**
 * canary: the share of new conversations on the candidate; shadow: of runs mirrored
 */
export type Percent2 = number;
/**
 * why it ended
 */
export type Reason16 = string | null;
/**
 * the release request its approvers decide (pending)
 */
export type ReleaseRequestId = string | null;
export type StartedAt3 = string | null;
export type StartedBy1 = string | null;
export type Status35 = "pending" | "active" | "completed" | "aborted" | "rolled_back" | "cancelled";
/**
 * where it is in `steps` (from 0)
 */
export type Step4 = number;
export type StepStartedAt = string | null;
export type Steps4 = number[];
export type Items13 = RolloutOut[];
/**
 * where the next page starts (none: this is the last)
 */
export type NextCursor8 = string | null;
/**
 * how long the old keys keep working, so callers can move over (0: they stop now)
 */
export type OverlapHours = number;
export type DeploymentId16 = string | null;
export type DueAt1 = string;
/**
 * whose token it is
 */
export type Email8 = string | null;
/**
 * a secret's environment (null: every one), a key's deployment's
 */
export type Environment24 = string | null;
export type Id104 = string;
export type Kind34 = "secret" | "token" | "deployment_key";
export type Name114 = string;
/**
 * a token's first characters
 */
export type Prefix2 = string | null;
export type ProjectId15 = string | null;
export type ProjectName6 = string | null;
export type ServiceAccountId1 = string | null;
/**
 * when it was set (a secret) or made (a token, a key)
 */
export type Since1 = string;
export type UserId8 = string | null;
export type WorkflowName11 = string | null;
/**
 * the organisation's rotation_reminder_days (0: no reminders but secrets' own)
 */
export type Days2 = number;
export type Items14 = RotationItem[];
export type CreatedAt54 = string;
export type Id105 = string;
/**
 * the run that added it
 */
export type RunId16 = string | null;
/**
 * the step that added it
 */
export type Step5 = string | null;
export type Columns1 = string[];
/**
 * newest first
 */
export type Rows2 = RowOut[];
export type Total4 = number;
export type AllowSelf2 = boolean;
/**
 * @maxItems 3
 */
export type ApproverRoles2 =
  | []
  | ["reviewer" | "builder" | "admin"]
  | ["reviewer" | "builder" | "admin", "reviewer" | "builder" | "admin"]
  | ["reviewer" | "builder" | "admin", "reviewer" | "builder" | "admin", "reviewer" | "builder" | "admin"];
export type DirectPublish1 = boolean;
export type MustComeFrom1 = string | null;
export type RequestTtlHours1 = number;
export type RequiredApprovals2 = number;
export type Context5 = Context1[] | null;
export type Content10 = string;
export type Encryptedvalue4 = string | null;
export type Id106 = string;
export type Metadata15 = {
  [k: string]: unknown;
} | null;
export type Name115 = string | null;
export type Role14 = "system";
export type Subagentrunid4 = string | null;
export type Content11 = string | (TextPart | ImagePart | AudioPart | VideoPart | DocumentPart)[];
export type Id107 = string | null;
export type Text12 = string;
export type Type18 = "text";
export type Id108 = string | null;
export type Source23 = DataSource | UrlSource | FileSource;
export type Type19 = "video";
export type Encryptedvalue5 = string | null;
export type Id109 = string;
export type Metadata18 = {
  [k: string]: unknown;
} | null;
export type Name116 = string | null;
export type Role15 = "user";
export type Subagentrunid5 = string | null;
export type Content12 = string | (TextPart | ImagePart | AudioPart | VideoPart | DocumentPart)[];
export type Encryptedvalue6 = string | null;
export type Error19 = string | null;
export type Id110 = string;
export type Metadata19 = {
  [k: string]: unknown;
} | null;
export type Role16 = "tool";
export type Subagentrunid6 = string | null;
export type Toolcallid = string;
export type Messages3 = (
  DeveloperMessage | SystemMessage | AssistantMessage | UserMessage | ToolMessage | ActivityMessage | ReasoningMessage
)[];
export type Parentrunid = string | null;
export type Protocolversion = string | null;
export type Resume = ResumeEntry[] | null;
export type Runid = string;
export type Threadid = string;
export type Tools8 = Tool[] | null;
export type Description52 = string;
export type Metadata20 = {
  [k: string]: unknown;
} | null;
export type Name117 = string;
/**
 * e.g. "failed runs about refunds last week"
 */
export type Question = string;
/**
 * keep the searches to this workflow (the page's filter)
 */
export type WorkflowId25 = string | null;
/**
 * the Copilot's answer in a few sentences; empty when `error` says why
 */
export type Answer3 = string;
/**
 * what the answer cost, where the model's price is known
 */
export type CostUsd7 = number | null;
export type Error20 = string | null;
export type Model24 = string;
/**
 * the runs its searches returned, in the order they were found
 */
export type Runs11 = FoundRun[];
/**
 * each search's filters and how many runs matched them
 */
export type Searches = {
  [k: string]: unknown;
}[];
export type Attempts = number;
export type DeliveredAt = string | null;
export type LastError2 = string | null;
/**
 * the HTTP status the receiver answered last
 */
export type LastStatus = number | null;
/**
 * when it is tried next (pending only)
 */
export type NextAt = string | null;
/**
 * pending, delivered or failed (given up after its last attempt)
 */
export type Status36 = string;
export type Url10 = string;
export type CreatedAt55 = string | null;
/**
 * this week so far, computed now and not kept
 */
export type Current2 = boolean;
export type WeekEnd = string;
/**
 * Monday 00:00 UTC
 */
export type WeekStart = string;
export type RunId17 = string;
/**
 * 0-1, best first
 */
export type Score4 = number;
export type Snippet1 = string;
export type StartedAt4 = string | null;
export type ThreadId14 = string;
export type WorkflowId26 = string;
export type WorkflowName12 = string | null;
/**
 * hold only this deployment's runs
 */
export type DeploymentId17 = string | null;
/**
 * why, for the audit log and for whoever's run is refused
 */
export type Reason17 = string;
/**
 * when the hold ends by itself; null: when an admin releases it
 */
export type Until1 = string | null;
/**
 * hold only this workflow's runs (drafts and deployments)
 */
export type WorkflowId27 = string | null;
export type CreatedAt56 = string;
export type CreatedBy10 = string | null;
export type Id111 = string;
export type Reason18 = string;
export type ReleasedAt1 = string | null;
export type ReleasedBy2 = string | null;
export type Scope5 = "org" | "workflow" | "deployment";
/**
 * the workflow or deployment held; null for the whole organisation
 */
export type TargetId2 = string | null;
/**
 * when it ends by itself; null: when an admin releases it
 */
export type Until2 = string | null;
/**
 * the most runs that go at once, for everyone together; more wait in the run queue. null: no limit of its own (the organisation's still holds)
 */
export type MaxConcurrentRuns2 = number | null;
export type CostUsd8 = number;
export type EndedAt6 = string | null;
export type Error21 = string | null;
export type Id112 = string;
export type IrHash4 = string;
export type Mode13 = string;
/**
 * still waiting for a slot in the organisation's run queue (status running)
 */
export type Queued2 = boolean;
export type StartedAt5 = string;
export type Status37 = string;
export type ThreadId15 = string;
export type TokensIn1 = number;
export type TokensOut1 = number;
export type Traced = boolean;
/**
 * models refused whatever the approved list says (provider:model, or a prefix ending in *)
 */
export type Blocked4 = string[] | null;
/**
 * app and business connectors by id (github, slack) or an app connector's host (mcp.example.com, *.example.com); []: every connector
 */
export type Connectors2 = string[] | null;
/**
 * block: a run using something not on a list is refused; warn: it goes on and notes it
 */
export type Mode14 = ("warn" | "block") | null;
/**
 * provider:model names, or prefixes ending in * (anthropic:*); []: every model
 */
export type Models6 = string[] | null;
/**
 * Python packages projects may install into the sandbox when the server allows only approved ones (AGENTCANVAS_SANDBOX_DEPENDENCIES=allowlist): a name (any version) or name==version; []: none
 */
export type PythonPackages = string[] | null;
/**
 * models refused whatever the approved list says
 */
export type Blocked5 = string[];
/**
 * []: every connector is approved
 */
export type Connectors3 = string[];
/**
 * the ids to pick from: the connector gallery's, the business connectors' and the organisation's own
 */
export type Gallery = string[];
export type Mode15 = "warn" | "block";
/**
 * []: every model is approved
 */
export type Models7 = string[];
/**
 * what the server installs of a project's requirements.txt (AGENTCANVAS_SANDBOX_DEPENDENCIES)
 */
export type PackagesMode = "off" | "allowlist" | "any";
/**
 * approved Python packages for the sandbox (name, or name==version)
 */
export type PythonPackages1 = string[];
/**
 * the organisation's runs-at-once limit (null: none)
 */
export type Limit2 = number | null;
export type OldestWaitS = number | null;
/**
 * its own runs-at-once limit (null: none)
 */
export type MaxConcurrentRuns3 = number | null;
export type Name118 = string;
/**
 * how long its longest-waiting run has waited, in seconds
 */
export type OldestWaitS1 = number | null;
export type ProjectId16 = string;
/**
 * its runs that hold a slot
 */
export type Running1 = number;
/**
 * its runs waiting for a slot or for a worker
 */
export type Waiting2 = number;
/**
 * the projects with runs going or waiting, most waiting first
 */
export type Projects5 = RunQueueProject[];
export type Running2 = number;
/**
 * the queue's depth: runs waiting for a slot or for a worker
 */
export type Waiting3 = number;
export type DryRun4 = boolean;
export type Durability = ("exit" | "async" | "sync") | null;
/**
 * run the draft with this environment's secrets, variables and connections (people who may publish, in an environment that takes the draft without approval); left out: every environment's values
 */
export type Environment25 = string | null;
export type Mocks4 = {
  [k: string]: unknown[];
} | null;
export type Mode16 = "normal" | "debug";
export type Pins4 = {
  [k: string]: {
    [k: string]: unknown;
  };
} | null;
/**
 * its place in the organisation's run queue, when a concurrent-run limit holds it back (default: normal)
 */
export type Priority = ("high" | "normal" | "low") | null;
export type Stream2 = boolean;
export type ThreadId16 = string | null;
export type Hits = RunHit[];
/**
 * runs of the project this search could rank
 */
export type Indexed = number;
/**
 * the embedding model that ranked them
 */
export type Model25 = string;
/**
 * runs indexed with another model or not yet: reindex to include them
 */
export type Stale2 = number;
export type AiNotice2 = string;
export type DecidedAt3 = string | null;
/**
 * who decided: only on links for the organisation
 */
export type DecidedBy1 = string | null;
/**
 * approval or tool_approval
 */
export type Kind35 = string;
/**
 * approved, rejected, answered, waiting, expired or cancelled
 */
export type Outcome6 = string;
/**
 * the step that asked
 */
export type Step6 = string;
export type Approvals2 = SummaryApproval[];
export type EndedAt7 = string | null;
/**
 * a failed run: that it failed, in a sentence
 */
export type Error22 = string | null;
export type ExpiresAt7 = string;
/**
 * how many fields the page leaves out
 */
export type Hidden = number;
export type Field10 = string;
export type Label40 = string;
export type Input11 = SummaryField[];
/**
 * the page's language
 */
export type Locale5 = string;
export type Result5 = ResultItem[];
export type StartedAt6 = string;
/**
 * running, success, interrupted (waiting), error or cancelled
 */
export type Status38 = string;
export type Step7 = number;
export type Text13 = string;
/**
 * what ran, in words (empty when not shown)
 */
export type Steps5 = SummaryStep[];
/**
 * the app's or the workflow's name
 */
export type Title27 = string;
export type ContentType = string | null;
export type ListeningUntil = string | null;
export type ReceivedAt = string | null;
/**
 * inject rules add their headers (LangSmith only)
 */
export type AppliesInject = boolean;
/**
 * an egress list gives code exactly those hosts
 */
export type EnforcesEgress = boolean;
export type Error23 = string | null;
/**
 * how this server runs workspace code (AGENTCANVAS_SCRIPT_EXECUTION)
 */
export type Mode17 = string;
/**
 * allow-list: host, host:port, *.domain; [] = offline
 *
 * @maxItems 100
 */
export type Egress = string[];
export type Inject = HeaderRule[];
export type MemoryMb1 = number;
export type TimeoutS = number;
export type Problems4 = LintItem[];
/**
 * an egress list makes this server refuse to run the code
 */
export type RefusesEgress = boolean;
/**
 * the last message is still being answered
 */
export type Busy = boolean;
export type Attached = string[];
export type Error24 = boolean;
export type Question1 = {
  [k: string]: unknown;
} | null;
export type Role17 = string;
export type RunId18 = string | null;
export type Text14 = string;
export type Messages4 = SavedMessage[];
export type ThreadId17 = string | null;
export type Diagnostics5 = LintItem[];
export type Modified2 = number;
export type Path12 = string;
export type Size8 = number;
/**
 * the saved text's version, for the next save's If-Match
 */
export type Version30 = string;
/**
 * provider:model that writes the attacks; empty: the built-in packs (offline)
 */
export type AttackerModel2 = string | null;
/**
 * some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in
 *
 * @minItems 1
 * @maxItems 11
 */
export type Categories5 =
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string];
/**
 * the deployment whose live version is attacked
 */
export type DeploymentId18 = string;
export type Enabled19 = boolean;
/**
 * the input channel the attacks are sent in
 */
export type InputField2 = string | null;
/**
 * provider:model that decides what the run alone cannot; empty: rules decide
 */
export type JudgeModel2 = string | null;
/**
 * the share of attacks that must hold; fewer opens an alert
 */
export type MinHeld = number;
/**
 * attacks per category
 */
export type PerCategory2 = number;
/**
 * what the workflow is for and must never do
 */
export type Policy4 = string;
/**
 * 5-field cron, e.g. '0 3 * * 1' (Mondays at 03:00), or @daily, @weekly
 */
export type Schedule1 = string;
/**
 * IANA time zone the schedule is read in
 */
export type Timezone1 = string;
export type CreatedAt57 = string;
export type DeploymentId19 = string;
export type Enabled20 = boolean;
export type Id113 = string;
/**
 * the last run: {at, experiment_id, held (share), ok, error, skipped (categories left out)}
 */
export type Last = {
  [k: string]: unknown;
} | null;
export type MinHeld1 = number;
/**
 * the experiment of the run in progress
 */
export type Running3 = string | null;
export type Schedule2 = string;
export type Timezone2 = string;
export type WorkflowId28 = string;
export type Enabled21 = boolean | null;
export type MinHeld2 = number | null;
export type Schedule3 = string | null;
export type Timezone3 = string | null;
/**
 * true when people sign in with OpenID Connect or SAML (not dev or Matura mode)
 */
export type Available3 = boolean;
/**
 * behind the web container: https://<host>/api/scim/v2
 */
export type BasePath = string;
export type CreatedAt58 = string | null;
export type Enabled22 = boolean;
/**
 * the token's first characters, to tell it from another
 */
export type Prefix3 = string | null;
/**
 * the SCIM bearer token: shown this once, give it to the identity provider
 */
export type Token2 = string;
/**
 * true when people sign in with OpenID Connect or SAML (not dev or Matura mode)
 */
export type Available4 = boolean;
/**
 * behind the web container: https://<host>/api/scim/v2
 */
export type BasePath1 = string;
export type CreatedAt59 = string | null;
export type Enabled23 = boolean;
/**
 * the token's first characters, to tell it from another
 */
export type Prefix4 = string | null;
/**
 * the project's id; null: the organisation
 */
export type Id114 = string | null;
export type Name119 = string;
export type RunId19 = string;
export type Scores5 = ScoreOut[];
export type StartedAt7 = string;
export type Status39 = string;
export type ThreadId18 = string;
/**
 * only documents whose metadata matches: {field: value or [values]}
 */
export type Filter = {
  [k: string]: unknown;
} | null;
/**
 * 0-1 in every mode (see the guide)
 */
export type MinScore1 = number;
export type Mode18 = "hybrid" | "semantic" | "keyword";
export type Query = string;
/**
 * with the knowledge base's reranker, when it has one
 */
export type Rerank = boolean;
export type TopK = number;
export type ChunkId = string;
export type Cite = number;
export type DocId = string | null;
export type Heading1 = string | null;
export type Page4 = number | null;
/**
 * a reranking service's relevance score, when it gave one
 */
export type RerankScore = number | null;
export type Score5 = number;
export type Source24 = string | null;
export type Text15 = string;
export type Title28 = string | null;
export type Results2 = SearchResult[];
/**
 * read the value from a secret manager instead: vault://<mount>/<path>#<field>, azurekv://<vault>/<name>, awssm://<region>/<name>[#<key>] or gcpsm://<project>/<secret>[#<key>], as far as the server allows (AGENTCANVAS_SECRET_REFS); it is read once when saved
 */
export type Reference5 = string | null;
/**
 * remind to rotate it this many days after it is set; null: the organisation's
 */
export type RotateAfterDays = number | null;
/**
 * at most 64 KB (a key, a token, a certificate or a JSON key file)
 */
export type Value15 = string | null;
export type CreatedAt60 = string;
/**
 * null: every environment's value; else that environment's own
 */
export type Environment26 = string | null;
/**
 * when the value (or reference) was last set
 */
export type LastRotatedAt = string | null;
export type Name120 = string;
/**
 * where the value is read from (vault://, azurekv://, awssm://, gcpsm://); null: stored here
 */
export type Reference6 = string | null;
/**
 * why this server could not read the reference last time
 */
export type ReferenceError = string | null;
/**
 * its own rotation reminder; null: the organisation's
 */
export type RotateAfterDays1 = number | null;
/**
 * it is due for rotation now
 */
export type RotationDue2 = boolean;
/**
 * when it is due for rotation; null: no reminder (a reference is rotated at its provider)
 */
export type RotationDueAt = string | null;
/**
 * used for this request only; omit to use the saved key
 */
export type ApiKey10 = string | null;
export type BaseUrl6 = string | null;
export type Provider14 = string;
export type Error25 = string | null;
/**
 * model names, without the provider prefix
 */
export type Models8 = string[];
export type Ok9 = boolean;
/**
 * the environment variable an operator sets it with
 */
export type Env = string;
export type Group2 = string;
export type Label41 = string;
export type Value16 = string;
export type Description53 = string | null;
/**
 * true: every token of the account stops working at once
 */
export type Disabled2 = boolean | null;
export type Environments9 = string[] | null;
export type Federations =
  | []
  | [FederationRule]
  | [FederationRule, FederationRule]
  | [FederationRule, FederationRule, FederationRule]
  | [FederationRule, FederationRule, FederationRule, FederationRule]
  | [FederationRule, FederationRule, FederationRule, FederationRule, FederationRule]
  | [FederationRule, FederationRule, FederationRule, FederationRule, FederationRule, FederationRule]
  | [FederationRule, FederationRule, FederationRule, FederationRule, FederationRule, FederationRule, FederationRule]
  | [
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule
    ]
  | [
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule
    ]
  | [
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule
    ]
  | null;
export type Name121 = string | null;
export type ProjectIds3 = string[] | null;
export type Role18 = ("admin" | "builder" | "reviewer" | "viewer" | "user") | null;
export type Scopes5 = string[] | null;
export type Description54 = string;
/**
 * where it may release; null: anywhere
 */
export type Environments10 = string[] | null;
/**
 * @maxItems 10
 */
export type Federations1 =
  | []
  | [FederationRule]
  | [FederationRule, FederationRule]
  | [FederationRule, FederationRule, FederationRule]
  | [FederationRule, FederationRule, FederationRule, FederationRule]
  | [FederationRule, FederationRule, FederationRule, FederationRule, FederationRule]
  | [FederationRule, FederationRule, FederationRule, FederationRule, FederationRule, FederationRule]
  | [FederationRule, FederationRule, FederationRule, FederationRule, FederationRule, FederationRule, FederationRule]
  | [
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule
    ]
  | [
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule
    ]
  | [
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule,
      FederationRule
    ];
export type Name122 = string;
/**
 * projects it sees; null: all
 */
export type ProjectIds4 = string[] | null;
export type Role19 = "admin" | "builder" | "reviewer" | "viewer" | "user";
/**
 * permissions it may use; null: all of its role's
 */
export type Scopes6 = string[] | null;
export type ActiveTokens = number;
export type CreatedAt61 = string;
export type CreatedBy11 = string | null;
export type Description55 = string;
export type DisabledAt = string | null;
export type Environments11 = string[] | null;
export type Federations2 = FederationRule[];
export type Id115 = string;
export type Name123 = string;
export type ProjectIds5 = string[] | null;
export type Role20 = "admin" | "builder" | "reviewer" | "viewer" | "user";
export type Scopes7 = string[] | null;
export type CreatedAt62 = string;
export type Environments12 = string[] | null;
/**
 * issued by a token exchange (one hour)
 */
export type Exchanged = boolean;
export type ExpiresAt8 = string | null;
export type Id116 = string;
export type LastUsedAt2 = string | null;
export type Name124 = string;
export type Prefix5 = string;
export type ProjectIds6 = string[] | null;
export type RevokedAt2 = string | null;
export type Role21 = "admin" | "builder" | "reviewer" | "viewer" | "user";
export type Scopes8 = string[] | null;
/**
 * the token itself (acs_…): shown this once, store it now
 */
export type Token3 = string;
/**
 * where it may release; null: anywhere
 */
export type Environments13 = string[] | null;
/**
 * null: never expires
 */
export type ExpiresInDays1 = number | null;
export type Name125 = string;
/**
 * projects it sees; null: all
 */
export type ProjectIds7 = string[] | null;
/**
 * the most it may do; default: the account's role
 */
export type Role22 = ("admin" | "builder" | "reviewer" | "viewer" | "user") | null;
/**
 * permissions it may use; null: all of its role's
 */
export type Scopes9 = string[] | null;
export type CreatedAt63 = string;
export type Environments14 = string[] | null;
/**
 * issued by a token exchange (one hour)
 */
export type Exchanged1 = boolean;
export type ExpiresAt9 = string | null;
export type Id117 = string;
export type LastUsedAt3 = string | null;
export type Name126 = string;
export type Prefix6 = string;
export type ProjectIds8 = string[] | null;
export type RevokedAt3 = string | null;
export type Role23 = "admin" | "builder" | "reviewer" | "viewer" | "user";
export type Scopes10 = string[] | null;
export type AllProjects = boolean;
export type CreatedAt64 = string;
/**
 * the only environment it is for; null: every one
 */
export type Environment27 = string | null;
export type Id118 = string;
/**
 * used where a step, an agent's app or a trigger names no connection
 */
export type IsDefault = boolean;
export type Name127 = string;
/**
 * the projects that may use it, when not all of them
 */
export type Projects6 = ConnectionProjectOut[];
/**
 * 'active', or 'reconnect' when the app no longer accepts it
 */
export type Status40 = string;
export type UpdatedAt24 = string;
/**
 * what uses it now, across the organisation's projects
 */
export type UsedBy2 = ConnectionUseOut[];
/**
 * true: every project may use it
 */
export type AllProjects1 = true | null;
/**
 * null: every environment
 */
export type Environment28 = string | null;
/**
 * true: use it where none is named
 */
export type IsDefault1 = true | null;
export type Name128 = string | null;
/**
 * only these projects may use it
 */
export type ProjectIds9 = string[] | null;
export type CreatedAt65 = string;
/**
 * the session this request was made with
 */
export type Current3 = boolean;
export type ExpiresAt10 = string | null;
export type Id119 = string;
export type Ip1 = string | null;
export type LastSeenAt = string;
/**
 * how they signed in: oidc or saml
 */
export type Method = string;
export type RevokedAt4 = string | null;
export type State3 = "active" | "signed out" | "expired";
export type UserAgent = string | null;
/**
 * {"$secret": NAME}
 */
export type ApiKey11 = {
  [k: string]: string;
} | null;
/**
 * split mode: a cheaper model for Ask-mode questions
 */
export type AskModel1 = string | null;
export type BaseUrl7 = string | null;
/**
 * the context window of the Copilot's model, in tokens, for a model the model catalogue does not know (a local server: its context size); unset: 32,000. The Copilot fits what it sends into it
 */
export type ContextTokens1 = number | null;
export type Enabled24 = boolean;
/**
 * provider:model when separate
 */
export type Model26 = string | null;
/**
 * project conventions the Copilot always reads
 */
export type Notes10 = string;
/**
 * local_only: the Copilot may only use models running on your own machines
 */
export type Privacy1 = "standard" | "local_only";
export type Source25 = "workflow" | "separate";
/**
 * per conversation, in + out
 */
export type TokenCap2 = number;
/**
 * stored as a project secret; omit to keep
 */
export type ApiKey12 = string | null;
export type BaseUrl8 = string | null;
/**
 * provider:model, e.g. ollama:llama3.3
 */
export type Model27 = string;
export type Done2 = boolean;
/**
 * the project secret the default model's key is read from
 */
export type KeySecret = string | null;
/**
 * that secret exists, or the server has the variable
 */
export type KeySet = boolean;
/**
 * why the default model cannot answer yet (a hosted one's key)
 */
export type Warning = string | null;
export type Comment7 = string;
export type Rating1 = "up" | "down";
/**
 * a random secret the visitor's browser keeps; only it continues the conversations it started
 */
export type Visitor1 = string;
/**
 * always shown: tells visitors they are chatting with an AI
 */
export type AiNotice3 = string;
/**
 * sites allowed to frame the page; the page's postMessage API answers only these (none: any)
 */
export type FrameOrigins = string[];
export type Greeting = string;
/**
 * the page's language: the organisation's default, or the visitor's browser's when it is auto
 */
export type Locale6 = string;
/**
 * form: the deployment's app is a form, so the page shows its form and result
 */
export type Mode19 = "chat" | "form";
/**
 * a form page: its button's wording ('' = Run)
 */
export type SubmitLabel4 = string;
export type Suggestions = string[];
export type Title29 = string;
/**
 * offer a microphone button and reading answers aloud (the browser's own speech services)
 */
export type Voice = boolean;
/**
 * what the chat page says to tell visitors they are chatting with an AI
 */
export type AiNotice4 = string;
export type DeploymentId20 = string;
export type Enabled25 = boolean;
/**
 * sites allowed to show the chat page in a frame; empty: any site
 */
export type FrameOrigins1 = string[];
export type Greeting1 = string;
export type InputField3 = string | null;
/**
 * what `input_field` may name: the text inputs and the message list
 */
export type Inputs1 = string[];
/**
 * the chat page, relative to the web app (/s/<token>); none without a token
 */
export type Path13 = string | null;
export type Suggestions1 = string[];
export type Title30 = string;
/**
 * none until the settings are first saved (switching sharing on makes it)
 */
export type Token4 = string | null;
export type UpdatedAt25 = string | null;
/**
 * the chat page offers speaking a message and hearing the answers
 */
export type Voice1 = boolean;
/**
 * not used: approvals cannot be given on a share link
 */
export type Approve1 = boolean | null;
/**
 * the question this answers; may be left out only while one waits
 */
export type InterruptId4 = string | null;
/**
 * the answer to a question
 */
export type Text16 = string | null;
/**
 * a random secret the visitor's browser keeps; only it continues the conversations it started
 */
export type Visitor2 = string;
/**
 * ids of files this visitor uploaded
 *
 * @maxItems 10
 */
export type Files18 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string];
/**
 * a form page (`mode: form`): the form's values
 */
export type Input12 = {
  [k: string]: unknown;
} | null;
/**
 * may be empty when files are attached
 */
export type Message30 = string;
/**
 * continue one of this visitor's conversations
 */
export type ThreadId19 = string | null;
/**
 * a random secret the visitor's browser keeps; only it continues the conversations it started
 */
export type Visitor3 = string;
/**
 * tells visitors they are chatting with an AI (always shown; may be reworded, not removed)
 */
export type AiNotice5 = string | null;
export type Enabled26 = boolean | null;
/**
 * sites allowed to show the chat page in a frame (the chat widget); empty: any site
 */
export type FrameOrigins2 = string[] | null;
export type Greeting2 = string | null;
/**
 * '' picks one from the workflow's inputs
 */
export type InputField4 = string | null;
export type Suggestions2 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | null;
export type Title31 = string | null;
/**
 * the chat page offers a microphone button and reading answers aloud, where the browser can
 */
export type Voice2 = boolean | null;
/**
 * web sessions ended
 */
export type Sessions1 = number;
/**
 * a sitemap.xml (or a sitemap index) on a public host
 */
export type Url11 = string;
export type At9 = string;
export type Detail11 = string;
/**
 * the address in its From line (empty: it was too large to read)
 */
export type Sender = string;
export type Subject1 = string;
/**
 * automatic: an auto-reply, a bounce or a mailing list; sender: not one the trigger takes mail from; too_large: not read; held: new runs were on hold; refused: the run could not start (`detail`)
 */
export type Why3 = "automatic" | "sender" | "too_large" | "held" | "refused";
/**
 * approvals may be decided with Slack's buttons
 */
export type Approvals3 = boolean | null;
/**
 * the app's Bot User OAuth Token (xoxb-…), from OAuth & Permissions
 */
export type BotToken = string | null;
/**
 * off: Slack's messages are not answered
 */
export type Enabled27 = boolean | null;
/**
 * the app's Signing Secret, from Basic Information
 */
export type SigningSecret = string | null;
export type Approvals4 = boolean;
export type BotUserId = string | null;
/**
 * a Slack app is set up for this deployment (false: nothing saved yet)
 */
export type Connected = boolean;
export type DeploymentId21 = string;
export type Enabled28 = boolean;
/**
 * Event Subscriptions > Request URL
 */
export type EventsUrl = string | null;
export type Id120 = string | null;
/**
 * Interactivity & Shortcuts > Request URL
 */
export type InteractionsUrl = string | null;
export type LastError3 = string | null;
/**
 * paste it at api.slack.com/apps
 */
export type Manifest = {
  [k: string]: unknown;
} | null;
export type SecretSet = boolean;
/**
 * new: waits for its token and secret; ready; error: see last_error
 */
export type Status41 = string;
/**
 * the Slack workspace the bot token is for
 */
export type TeamId = string | null;
export type TeamName = string | null;
export type TokenSet = boolean;
export type UpdatedAt26 = string | null;
/**
 * google_drive or sharepoint (or another connector that is a knowledge source), or s3 for an S3-compatible bucket
 */
export type Connector4 = string;
/**
 * sync this often; null: by hand only
 */
export type EveryHours2 = number | null;
/**
 * runs a person started find only the files that person may open in the app (not for s3)
 */
export type MirrorPermissions = boolean;
/**
 * what the source is called here (the folder's name)
 */
export type Name129 = string;
/**
 * with mirror_permissions, what runs no person started find: files everyone may read, or all
 */
export type ServiceAccess = "everyone" | "all";
export type Connector5 = string;
export type CreatedAt66 = string;
export type Documents1 = number;
export type EveryHours3 = number | null;
export type Id121 = string;
export type KbId = string;
export type Added6 = number;
export type At10 = string;
/**
 * why the sync stopped (nothing was removed then)
 */
export type Error26 = string | null;
/**
 * [{name, error}]: files that could not be fetched or read
 */
export type Failed5 = {
  [k: string]: string;
}[];
/**
 * more files changed than one sync fetches: the next sync goes on
 */
export type More = boolean;
export type Removed5 = number;
/**
 * files of a type the knowledge base cannot read
 */
export type Skipped9 = number;
export type Unchanged1 = number;
export type Updated1 = number;
/**
 * searches find only what the person a run acts for may open there
 */
export type MirrorPermissions1 = boolean;
export type Name130 = string;
/**
 * a sync started and has not ended
 */
export type Running4 = boolean;
/**
 * what runs no person started find: everyone (files) or all
 */
export type ServiceAccess1 = string;
export type SyncedAt1 = string | null;
/**
 * follow another folder or bucket prefix
 */
export type Config15 = {
  [k: string]: unknown;
} | null;
/**
 * null: by hand only
 */
export type EveryHours4 = number | null;
/**
 * on: its documents are hidden until the next sync reads who may open them
 */
export type MirrorPermissions2 = boolean | null;
export type Name131 = string | null;
export type ServiceAccess2 = ("everyone" | "all") | null;
export type CreatedAt67 = string;
export type LimitUsd2 = number;
export type Message31 = string;
export type Period2 = string;
export type PeriodStart2 = string;
/**
 * null: the organisation's cap
 */
export type ProjectId17 = string | null;
/**
 * of the cap; 1: the cap was reached
 */
export type Share2 = number;
export type SpentUsd2 = number;
/**
 * model answers taken from the answer cache
 */
export type CacheHits = number;
export type CostUsd9 = number;
/**
 * model calls a backup model answered
 */
export type Fallbacks = number;
/**
 * null: runs of no person
 */
export type Id122 = string | null;
export type Name132 = string;
export type Runs12 = number;
export type TokensIn2 = number;
export type TokensOut2 = number;
/**
 * the deployed workflow; null: runs not made through a deployment
 */
export type WorkflowId29 = string | null;
export type Alerts = CostAlertOut[];
export type CacheHits1 = number;
export type Fallbacks1 = number;
export type LimitUsd3 = number | null;
export type Period3 = string;
export type PeriodStart3 = string;
export type Runs13 = number;
export type SpentUsd3 = number;
export type Tokens4 = number;
export type Calls3 = number;
export type CostUsd10 = number;
/**
 * the Copilot's answers, or AI judges scoring runs
 */
export type Kind36 = "copilot" | "judge";
export type TokensIn3 = number;
export type TokensOut3 = number;
/**
 * model answers taken from the answer cache
 */
export type CacheHits2 = number;
export type CostUsd11 = number;
export type Email9 = string | null;
/**
 * model calls a backup model answered
 */
export type Fallbacks2 = number;
/**
 * null: runs of no person
 */
export type Id123 = string | null;
export type Name133 = string;
export type Runs14 = number;
export type TokensIn4 = number;
export type TokensOut4 = number;
/**
 * model answers taken from the answer cache
 */
export type CacheHits3 = number;
export type CostUsd12 = number;
/**
 * model calls a backup model answered
 */
export type Fallbacks3 = number;
/**
 * null: runs of no person
 */
export type Id124 = string | null;
export type Name134 = string;
export type Runs15 = number;
export type TokensIn5 = number;
export type TokensOut5 = number;
/**
 * model answers taken from the answer cache
 */
export type CacheHits4 = number;
export type CostUsd13 = number;
/**
 * model calls a backup model answered
 */
export type Fallbacks4 = number;
export type Runs16 = number;
export type TokensIn6 = number;
export type TokensOut6 = number;
/**
 * model answers taken from the answer cache
 */
export type CacheHits5 = number;
export type CostUsd14 = number;
/**
 * model calls a backup model answered
 */
export type Fallbacks5 = number;
/**
 * null: runs of no person
 */
export type Id125 = string | null;
export type Name135 = string;
export type ProjectId18 = string;
export type Runs17 = number;
export type TokensIn7 = number;
export type TokensOut7 = number;
/**
 * the latest alerts, newest first
 */
export type Alerts1 = SpendCapAlertOut[];
/**
 * the organisation's own share; null: the server's applies
 */
export type OwnWarnPercent = number | null;
export type Projects7 = ScopeCaps[];
/**
 * the share of a cap, in percent, at which an alert is raised
 */
export type WarnPercent = number;
export type ByDeployment = SpendDeployment[];
export type ByPerson = SpendPerson[];
export type ByProject = SpendProject[];
export type ByWorkflow = SpendWorkflow[];
/**
 * model calls outside runs (the Copilot, AI judges), which the spending caps count too
 */
export type OutsideRuns = SpendOutsideRuns[];
export type Since2 = string;
export type Until3 = string;
export type AsNode1 = string | null;
export type CheckpointId1 = string | null;
/**
 * what the visitor was given on sending the form
 */
export type Token5 = string;
export type CheckedAt = string;
/**
 * degraded: running, but a part (the sandbox for workspace code, the blob store) does not answer
 */
export type Status42 = "operational" | "degraded" | "unavailable";
/**
 * a turn was answering on this server and has been ended; its text is kept
 */
export type Stopped2 = boolean;
/**
 * only the runs of this deployment
 */
export type DeploymentId22 = string | null;
/**
 * also hold new runs of the same scope until an admin releases them (or `hold_until`)
 */
export type Hold = boolean;
/**
 * with `hold`: when the hold ends by itself
 */
export type HoldUntil = string | null;
/**
 * why, for the audit log
 */
export type Reason19 = string;
/**
 * only the runs of this workflow (drafts and deployments)
 */
export type WorkflowId30 = string | null;
/**
 * runs that ran nowhere: waiting for another server to continue them, or paused at a Wait step
 */
export type Cancelled1 = string[];
/**
 * runs in flight: each stops within one heartbeat (10 s) on its server
 */
export type Stopping = string[];
export type Name136 = string | null;
/**
 * @minItems 1
 */
export type NodeIds = [string, ...string[]];
/**
 * org: members of the organisation, signed in; anyone: whoever has the link
 */
export type Audience6 = "org" | "anyone";
export type ExpiresInDays2 = number;
/**
 * fields the page leaves out
 *
 * @maxItems 50
 */
export type Hidden1 = string[];
/**
 * show the steps the run took, in words
 */
export type ShowSteps = boolean;
/**
 * it still opens: not revoked, not expired, and not a link for anyone where those are forbidden
 */
export type Active4 = boolean;
export type Audience7 = "org" | "anyone";
export type CreatedAt68 = string;
export type CreatedBy12 = string | null;
export type ExpiresAt11 = string;
export type Hidden2 = string[];
export type Id126 = string;
/**
 * the page, relative to the web app
 */
export type Path14 = string;
export type RevokedAt5 = string | null;
export type RunId20 = string;
export type ShowSteps1 = boolean;
/**
 * shown once: the page is at /r/<token> of the web app
 */
export type Token6 = string;
/**
 * it still opens: not revoked, not expired, and not a link for anyone where those are forbidden
 */
export type Active5 = boolean;
export type Audience8 = "org" | "anyone";
export type CreatedAt69 = string;
export type CreatedBy13 = string | null;
export type ExpiresAt12 = string;
export type Hidden3 = string[];
export type Id127 = string;
export type RevokedAt6 = string | null;
export type RunId21 = string;
export type ShowSteps2 = boolean;
/**
 * how long the seat lasts
 */
export type Hours = number;
/**
 * shown to the organisation's admins
 */
export type Reason20 = string;
export type OrgId2 = string;
export type Role24 = "viewer";
/**
 * act in it with X-Org-Id until then; it ends by itself
 */
export type Until4 = string;
/**
 * shown to the organisation's members
 */
export type Reason21 = string;
export type Status43 = "suspended";
export type StoppedRuns = number;
export type Active6 = boolean;
export type Approvals5 = Approval[];
export type DeploymentId23 = string;
export type Description56 = string;
export type Environment29 = string;
export type GeneratedAt1 = string;
export type Guardrails = Guardrail[];
export type History = HistoryEntry[];
/**
 * its AI incidents, newest first
 */
export type Incidents = IncidentBrief[];
export type Models9 = ModelUse[];
/**
 * reminders, not errors: what an auditor would ask about
 */
export type Notes11 = string[];
export type Organisation2 = string;
export type Policies1 = PolicyInForce[];
export type Project1 = string;
export type PublishedAt = string;
export type Subprocessors = Recipient[];
export type Address2 = string | null;
/**
 * what the server changed since publishing
 */
export type Drift = {
  [k: string]: unknown;
} | null;
export type Label42 = string;
export type Name137 = string;
/**
 * app connectors: drop a changed tool, or fail the run
 */
export type OnToolChange = string | null;
/**
 * app connectors: the tools it may offer
 */
export type Pinned = PinnedTool[];
export type Pinning = "pinned" | "names only" | "not pinned" | "";
export type Type20 = string;
export type Tools9 = ToolInfo[];
/**
 * steps that act outside (write, send, run code) without a person approving
 */
export type Ungated1 = string[];
export type CreatedAt70 = string;
/**
 * the email of who made the version, or their id
 */
export type CreatedBy14 = string | null;
export type Id128 = string;
export type Message32 = string;
export type Semver8 = string;
export type WorkspaceCommit = string | null;
export type Workflow2 = string;
export type WorkflowId31 = string;
/**
 * the columns, in order
 *
 * @maxItems 50
 */
export type Columns2 = string[];
/**
 * e.g. Leads; letters, digits, spaces, _ . -
 */
export type Name138 = string;
export type Columns3 = string[];
export type CreatedAt71 = string;
export type Id129 = string;
export type Name139 = string;
/**
 * how many rows it has
 */
export type Rows3 = number;
export type UpdatedAt27 = string;
/**
 * the columns shown, in order (a row keeps a value of a column left out)
 */
export type Columns4 = string[] | null;
export type Name140 = string | null;
/**
 * the Azure Bot's Microsoft App ID (Configuration), a GUID
 */
export type AppId1 = string | null;
/**
 * a client secret of the app registration (Certificates & secrets)
 */
export type AppPassword = string | null;
/**
 * approvals may be decided with the cards' buttons
 */
export type Approvals6 = boolean | null;
/**
 * off: Teams messages are not answered
 */
export type Enabled29 = boolean | null;
/**
 * the Directory (tenant) ID the bot's app registration is in
 */
export type TenantId = string | null;
export type AppId2 = string | null;
export type Approvals7 = boolean;
/**
 * a Teams bot is set up for this deployment (false: nothing saved yet)
 */
export type Connected1 = boolean;
export type DeploymentId24 = string;
export type Enabled30 = boolean;
export type Id130 = string | null;
export type LastError4 = string | null;
/**
 * the Azure Bot's Configuration > Messaging endpoint
 */
export type MessagingUrl = string | null;
export type SecretSet1 = boolean;
/**
 * new: waits for its App ID, tenant and secret; ready; error
 */
export type Status44 = string;
export type TenantId1 = string | null;
export type UpdatedAt28 = string | null;
export type BlockCount = number;
export type Category11 = string | null;
export type Description57 = string;
export type Difficulty = ("beginner" | "intermediate" | "advanced") | null;
export type Id131 = string;
/**
 * what it adds beside the workflow, e.g. '2 workspace files', 'a dataset'
 */
export type Kit1 = string[];
export type Name141 = string;
export type NodeCount = number;
export type SampleInput = {
  [k: string]: unknown;
} | null;
/**
 * its steps in the order a run meets them (the preview before creating it)
 */
export type Steps6 = TemplateStep[];
export type Tags3 = string[];
export type Context7 = {
  [k: string]: unknown;
} | null;
export type Name142 = string;
export type Context8 = {
  [k: string]: unknown;
} | null;
export type CreatedAt72 = string;
export type Id132 = string;
export type Name143 = string;
export type Channel3 = string;
export type Error27 = string | null;
export type Ok10 = boolean;
/**
 * run only these cases (default: all)
 */
export type Ids1 = string[] | null;
/**
 * also go on past each approval, as if it was approved, and say what the case would send (`outcome` of its result). Nothing is sent, and pass or fail stays what the case expects
 */
export type Outcome7 = boolean;
/**
 * run against a version instead of the draft
 */
export type Version31 = string | null;
export type Failed6 = number;
export type Passed3 = number;
export type Results3 = CaseResult[];
export type Text17 = string;
export type Title32 = string;
export type CostUsd15 = number;
export type CreatedAt73 = string;
/**
 * set when the conversation came through a deployment's API
 */
export type DeploymentId25 = string | null;
export type Id133 = string;
export type LastEndedAt = string | null;
export type LastError5 = string | null;
export type LastRunId1 = string | null;
export type LastStartedAt = string | null;
/**
 * how its last run ended: a conversation whose run was stopped is idle, and this is cancelled
 */
export type LastStatus1 = string | null;
export type Runs18 = number;
/**
 * where the conversation came from, by its first run: editor, api, trigger, event, test, share, ag-ui, mcp, a2a, app, slack, teams or shadow (a staged rollout's dry run of its candidate) (the Runs page's From column)
 */
export type Source26 = string;
export type Status45 = string;
export type Title33 = string | null;
export type Tokens5 = number;
export type UpdatedAt29 = string;
export type WorkflowId32 = string;
export type WorkflowName13 = string | null;
export type Items15 = ThreadOut[];
export type NextCursor9 = string | null;
export type CanvasNodeId1 = string | null;
export type Children = TrajectoryNode[];
/**
 * what the row shows when opened: arguments, replies, …
 */
export type Detail12 = {
  [k: string]: unknown;
} | null;
export type DurationMs2 = number | null;
export type Id134 = string;
export type Kind37 =
  "run" | "group" | "step" | "agent" | "model" | "tool" | "message" | "part" | "interrupt" | "error" | "note";
export type Label43 = string;
/**
 * milliseconds since the run began
 */
export type StartMs = number | null;
/**
 * runs: when it began
 */
export type StartedAt8 = string | null;
/**
 * steps and runs: running, ok, error, interrupted, success, …
 */
export type Status46 = string | null;
export type Tokens6 = number;
/**
 * one per run of the conversation, oldest first
 */
export type Runs19 = TrajectoryNode[];
export type ThreadId20 = string;
export type WorkflowId33 = string;
export type CreatedAt74 = string;
export type Email10 = string;
export type Environments15 = string[] | null;
export type ExpiresAt13 = string | null;
export type Id135 = string;
export type LastUsedAt4 = string | null;
export type Name144 = string;
/**
 * the token's first characters, to tell tokens apart
 */
export type Prefix7 = string;
export type ProjectIds10 = string[] | null;
export type RevokedAt7 = string | null;
export type Role25 = "admin" | "builder" | "reviewer" | "viewer" | "user";
export type Scopes11 = string[] | null;
/**
 * the token itself: shown this once, store it now
 */
export type Token7 = string;
export type UserId9 = string;
export type Environments16 = string[] | null;
export type ProjectIds11 = string[] | null;
/**
 * narrower than the account's, if wanted
 */
export type Scopes12 = string[] | null;
export type ServiceAccountId2 = string;
/**
 * the workload's own identity token (a JWT), e.g. GitHub Actions' or a Kubernetes service account's
 */
export type SubjectToken = string;
/**
 * send it as Authorization: Bearer acs_…
 */
export type AccessToken = string;
export type ExpiresAt14 = string;
/**
 * seconds
 */
export type ExpiresIn = number;
export type OrgId3 = string;
export type TokenId = string;
export type TokenType = "Bearer";
/**
 * where it may publish, promote, roll back or take down; null: anywhere
 */
export type Environments17 = string[] | null;
/**
 * null: never expires
 */
export type ExpiresInDays3 = number | null;
/**
 * what the token is for, e.g. 'CI pipeline'
 */
export type Name145 = string;
/**
 * the projects it sees (of yours); null: all you see
 */
export type ProjectIds12 = string[] | null;
/**
 * the most it may do; default: your role now
 */
export type Role26 = ("admin" | "builder" | "reviewer" | "viewer" | "user") | null;
/**
 * the permissions it may use (of its role's); null: all of them. ['operator'] alone: the operator API only, for the service's operators
 */
export type Scopes13 = string[] | null;
export type CreatedAt75 = string;
export type Email11 = string;
export type Environments18 = string[] | null;
export type ExpiresAt15 = string | null;
export type Id136 = string;
export type LastUsedAt5 = string | null;
export type Name146 = string;
/**
 * the token's first characters, to tell tokens apart
 */
export type Prefix8 = string;
export type ProjectIds13 = string[] | null;
export type RevokedAt8 = string | null;
export type Role27 = "admin" | "builder" | "reviewer" | "viewer" | "user";
export type Scopes14 = string[] | null;
export type UserId10 = string;
/**
 * Phoenix API key, as a secret (optional)
 */
export type ApiKey13 = {
  [k: string]: string;
} | null;
export type Enabled31 = boolean;
/**
 * base URL (the full traces URL for otlp); empty = default
 */
export type Endpoint2 = string;
/**
 * send inputs, outputs and model replies (masked)
 */
export type IncludeContent = boolean;
export type Kind38 = "langfuse" | "phoenix" | "datadog" | "otlp";
/**
 * Langfuse public key, as a secret
 */
export type PublicKey = {
  [k: string]: string;
} | null;
/**
 * Langfuse secret key, as a secret
 */
export type SecretKey = {
  [k: string]: string;
} | null;
export type MissingSecrets = string[];
/**
 * e-mail from a mailbox: the address people send mail to
 */
export type Address3 = string | null;
export type CreatedAt76 = string;
export type DeploymentId26 = string | null;
export type Enabled32 = boolean;
/**
 * the environment whose published version it runs; null: it runs the draft
 */
export type Environment30 = string | null;
/**
 * cron: runs that could not start in a row
 */
export type Failures3 = number;
/**
 * forms: the page's path (`/f/<token>`), for builders only: the link is the key
 */
export type FormUrl1 = string | null;
export type Id137 = string;
export type Kind39 = string;
/**
 * cron: why its last run could not start, if it failed
 */
export type LastError6 = string | null;
/**
 * cron: the minute (UTC) it last fired for
 */
export type LastFired1 = string | null;
/**
 * cron: the run it last started
 */
export type LastRunId2 = string | null;
/**
 * cron: the status of the run it last started
 */
export type LastRunStatus1 = string | null;
/**
 * webhooks: keeps the next delivery until then
 */
export type ListeningUntil1 = string | null;
/**
 * cron: the next three times (UTC) its schedule fires, whether or not it is on
 */
export type NextRuns = string[];
/**
 * app triggers: when the app was last polled
 */
export type PolledAt = string | null;
/**
 * app triggers: its first poll was made (it starts runs for what is new since)
 */
export type Primed1 = boolean;
/**
 * webhooks: when the kept sample delivery arrived
 */
export type SampleAt = string | null;
export type Secret7 = string | null;
/**
 * webhooks: it has what it checks deliveries with
 */
export type SecretSet2 = boolean;
/**
 * a secret address (auth=token): the path to POST, once
 */
export type SecretUrl1 = string | null;
/**
 * e-mail: the last e-mails that did not start a run and why, newest first (at most 10, for a week), for builders only
 */
export type SkippedMail1 = SkippedMail[];
/**
 * webhooks and e-mail a mail service posts: where to POST (a secret address shows its token only when made: `secret_url`)
 */
export type Url12 = string | null;
/**
 * what would stop this trigger's runs from working
 */
export type Warnings3 = string[];
export type DeploymentId27 = string | null;
/**
 * or the environment whose published version it runs, by name; neither: the draft, where the project's release rules and the organisation allow it
 */
export type Environment31 = string | null;
export type Kind40 = "webhook" | "cron" | "email" | "form" | "app";
/**
 * webhooks with auth=preset (and e-mail from Mailgun): the app's signing secret (or SendGrid's public key); never shown again
 */
export type Secret8 = string | null;
/**
 * e-mail from a mailbox: the address people send mail to
 */
export type Address4 = string | null;
export type CreatedAt77 = string;
export type DeploymentId28 = string | null;
export type Enabled33 = boolean;
/**
 * the environment whose published version it runs; null: it runs the draft
 */
export type Environment32 = string | null;
/**
 * cron: runs that could not start in a row
 */
export type Failures4 = number;
/**
 * forms: the page's path (`/f/<token>`), for builders only: the link is the key
 */
export type FormUrl2 = string | null;
export type Id138 = string;
export type Kind41 = string;
/**
 * cron: why its last run could not start, if it failed
 */
export type LastError7 = string | null;
/**
 * cron: the minute (UTC) it last fired for
 */
export type LastFired2 = string | null;
/**
 * cron: the run it last started
 */
export type LastRunId3 = string | null;
/**
 * cron: the status of the run it last started
 */
export type LastRunStatus2 = string | null;
/**
 * webhooks: keeps the next delivery until then
 */
export type ListeningUntil2 = string | null;
/**
 * cron: the next three times (UTC) its schedule fires, whether or not it is on
 */
export type NextRuns1 = string[];
/**
 * app triggers: when the app was last polled
 */
export type PolledAt1 = string | null;
/**
 * app triggers: its first poll was made (it starts runs for what is new since)
 */
export type Primed2 = boolean;
/**
 * webhooks: when the kept sample delivery arrived
 */
export type SampleAt1 = string | null;
/**
 * webhooks: it has what it checks deliveries with
 */
export type SecretSet3 = boolean;
/**
 * e-mail: the last e-mails that did not start a run and why, newest first (at most 10, for a week), for builders only
 */
export type SkippedMail2 = SkippedMail[];
/**
 * webhooks and e-mail a mail service posts: where to POST (a secret address shows its token only when made: `secret_url`)
 */
export type Url13 = string | null;
/**
 * what would stop this trigger's runs from working
 */
export type Warnings4 = string[];
/**
 * e-mail: senders, folder, skip_automatic; forms: the page's wording and fields; app triggers: params (each given setting replaces the one kept)
 */
export type Config19 = {
  [k: string]: unknown;
} | null;
export type Enabled34 = boolean | null;
/**
 * bind it to what this environment serves (its address, secret and settings stay); null: back to the draft, where that is allowed
 */
export type Environment33 = string | null;
/**
 * webhooks, e-mail and app triggers: replace the mapping (null: the body, e-mail or item is the input)
 */
export type InputMapping = {
  [k: string]: string;
} | null;
/**
 * webhooks: make a new secret, token or password (shown once); forms: a new link
 */
export type RotateSecret = boolean;
/**
 * webhooks: set the app's signing secret
 */
export type Secret9 = string | null;
/**
 * the organisation's setting as it applies: unless_rules, no_new or never
 */
export type DraftTriggers1 = string;
/**
 * what a trigger can be bound to: they serve the workflow now
 */
export type Environments19 = ServedOut[];
/**
 * a new trigger (or one switched on) must name an environment
 */
export type NeedsEnvironment = boolean;
/**
 * why it must: the release rules and the organisation's setting
 */
export type Why4 = string | null;
export type Connector6 = string;
export type Description58 = string;
export type Title34 = string;
export type Trigger1 = string;
/**
 * runs that asked it
 */
export type Count2 = number;
export type LastAt = string;
export type Query1 = string;
/**
 * the latest run that asked it
 */
export type RunId22 = string;
export type Url14 = string;
export type Connector7 = string;
/**
 * the environments it is for; null: every one
 */
export type Environments20 = string[] | null;
export type IsDefault2 = boolean;
export type Name147 = string;
export type Status47 = string;
export type GroupBy = "org" | "project" | "day";
/**
 * runs (as the spending report counts them)
 */
export type CostUsd16 = number;
/**
 * a UTC day, 2026-12-24 (group_by=day)
 */
export type Day = string | null;
export type OrgId4 = string;
export type OrgName1 = string;
/**
 * model calls outside runs: the Copilot, AI judges
 */
export type OtherCalls = number;
export type OtherCostUsd = number;
export type OtherTokensIn = number;
export type OtherTokensOut = number;
export type ProjectId19 = string | null;
export type ProjectName7 = string | null;
export type Runs20 = number;
export type TokensIn8 = number;
export type TokensOut8 = number;
export type TotalCostUsd = number;
export type Rows4 = UsageRow[];
export type Since3 = string;
export type Until5 = string;
/**
 * model blocks that now follow the project's model
 */
export type Blocks8 = number;
/**
 * the workflow's new draft version (one workflow)
 */
export type Version32 = number | null;
/**
 * workflows changed (each saved as an edit: a new draft version)
 */
export type Workflows5 = number;
/**
 * shown to everyone in the project: no keys or passwords
 */
export type Value17 = string;
/**
 * null: every environment's value; else that environment's own
 */
export type Environment34 = string | null;
export type Name148 = string;
export type UpdatedAt30 = string;
export type Value18 = string;
/**
 * its runs load the workspace code it was made with (`workspace_commit`); false for versions saved before that existed: they run the project's code as it is now, until the workflow is published again
 */
export type CodePinned = boolean;
/**
 * the Copilot proposals accepted since the version before, and by whom
 */
export type CopilotChanges = CopilotChange[];
export type CreatedAt78 = string;
export type CreatedBy15 = string | null;
export type Id139 = string;
export type IrHash5 = string;
export type Message33 = string;
/**
 * its blocks that follow the project's model keep the one it had when the version was saved; false for versions saved before that existed: such blocks use the project's model as it is now, until the workflow is published again
 */
export type ModelPinned = boolean;
/**
 * the model those blocks kept; none: no block of it followed the project's model
 */
export type ProjectModel = string | null;
export type Semver9 = string;
export type WorkspaceCommit1 = string | null;
export type Bump = "major" | "minor" | "patch";
export type Message34 = string;
/**
 * its runs load the workspace code it was made with (`workspace_commit`); false for versions saved before that existed: they run the project's code as it is now, until the workflow is published again
 */
export type CodePinned1 = boolean;
/**
 * the Copilot proposals accepted since the version before, and by whom
 */
export type CopilotChanges1 = CopilotChange[];
export type CreatedAt79 = string;
export type CreatedBy16 = string | null;
export type Id140 = string;
export type IrHash6 = string;
export type Message35 = string;
/**
 * its blocks that follow the project's model keep the one it had when the version was saved; false for versions saved before that existed: such blocks use the project's model as it is now, until the workflow is published again
 */
export type ModelPinned1 = boolean;
/**
 * the model those blocks kept; none: no block of it followed the project's model
 */
export type ProjectModel1 = string | null;
export type Semver10 = string;
export type WorkspaceCommit2 = string | null;
export type CreatedAt80 = string;
export type Id141 = string;
/**
 * approval, tool_approval (an AI asks to use a tool) or input (a question)
 */
export type Kind42 = string;
/**
 * a test: nothing it leads to is sent
 */
export type Preview2 = boolean;
/**
 * the step that asks, by its label
 */
export type Step8 = string | null;
/**
 * the workflow's name
 */
export type Title35 = string;
export type Items16 = WaitingItem[];
/**
 * where the next page starts (none: this is the last)
 */
export type NextCursor10 = string | null;
export type Attempts1 = number;
export type CreatedAt81 = string;
export type DeliveredAt1 = string | null;
export type EventId = string;
export type Id142 = string;
export type LastError8 = string | null;
/**
 * the HTTP status the receiver last answered
 */
export type LastStatus2 = number | null;
/**
 * pending: when it is tried (again)
 */
export type NextAt1 = string | null;
/**
 * pending (to send or to try again), delivered or failed (gave up)
 */
export type Status48 = string;
export type Type21 = string;
export type Description59 = string;
export type Type22 = string;
export type Active7 = boolean;
export type Description60 = string;
export type ProjectId20 = string | null;
/**
 * @minItems 1
 * @maxItems 25
 */
export type Types1 = [string, ...string[]];
export type Url15 = string;
export type Active8 = boolean;
export type CreatedAt82 = string;
export type Description61 = string;
export type Id143 = string;
/**
 * only this project's events; null: every project's
 */
export type ProjectId21 = string | null;
/**
 * the event types it gets ('*': every one)
 */
export type Types2 = string[];
export type UpdatedAt31 = string;
export type Url16 = string;
export type Active9 = boolean | null;
export type Description62 = string | null;
/**
 * replace the signing secret (the old one stops at once)
 */
export type NewSecret = boolean;
export type ProjectId22 = string | null;
export type Types3 = [string, ...string[]] | null;
export type Url17 = string | null;
export type Active10 = boolean;
export type CreatedAt83 = string;
export type Description63 = string;
export type Id144 = string;
/**
 * only this project's events; null: every project's
 */
export type ProjectId23 = string | null;
/**
 * the signing secret, shown this once when it was made or replaced
 */
export type Secret10 = string | null;
/**
 * the event types it gets ('*': every one)
 */
export type Types4 = string[];
export type UpdatedAt32 = string;
export type Url18 = string;
export type Model28 = string | null;
export type Name149 = string;
export type SystemPrompt1 = string;
export type Temperature1 = number | null;
/**
 * become Python tool blocks
 *
 * @maxItems 20
 */
export type Tools10 =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ];
export type Deployments2 = LiveDeploymentOut[];
export type Id145 = string;
export type Name150 = string;
export type Triggers5 = LiveTriggerOut[];
export type UpdatedAt33 = string;
export type Version33 = number;
export type CreatedAt84 = string;
export type Diagnostics6 = Diagnostic[];
export type Id146 = string;
export type IrHash7 = string;
export type Name151 = string;
export type ProjectId24 = string;
export type UpdatedAt34 = string;
export type Version34 = number;
export type Id147 = string;
export type Name152 = string;
export type UpdatedAt35 = string;
export type Version35 = number;
export type Items17 = WorkflowSummary[];
export type NextCursor11 = string | null;
export type Name153 = string;
export type Id148 = string;
export type IsDefault3 = boolean;
export type Name154 = string;
/**
 * default: the latest version
 */
export type Version36 = number | null;
export type Id149 = string;
export type Kind43 = string;
/**
 * what the content is, read from its first bytes
 */
export type MediaType = string;
export type Name155 = string;
export type Size9 = number;
/**
 * the commit message
 */
export type Message36 = string | null;
/**
 * replace changes made on the branch since the last sync
 */
export type Overwrite1 = boolean;
/**
 * a version's semver; the draft when left out
 */
export type Version37 = string | null;
export type Error28 = string | null;
export type Ok11 = boolean;
export type Reply1 = string | null;
export type Detail13 = string;
export type Ok12 = boolean;

export interface ApiSchemas {
  AbortIn?: AbortIn;
  AcceptIn?: AcceptIn;
  AcceptOut?: AcceptOut;
  ActionConnectionIn?: ActionConnectionIn;
  ActionConnectionOut?: ActionConnectionOut;
  ActionConnectionPatch?: ActionConnectionPatch;
  ActionConnectionTest?: ActionConnectionTest;
  ActivityMessage?: ActivityMessage;
  AddNode?: AddNode;
  AddResource?: AddResource;
  AddToDataset?: AddToDataset;
  AdvanceIn?: AdvanceIn;
  AgentCodeOut?: AgentCodeOut;
  AgentFrameworkOut?: AgentFrameworkOut;
  AgentSpecExport?: AgentSpecExport;
  AgentSpecImport?: AgentSpecImport;
  AgentSpecImported?: AgentSpecImported;
  AlertOut?: AlertOut;
  AnnotateIn?: AnnotateIn;
  AnnotationOut?: AnnotationOut;
  ApiEndUserIn?: ApiEndUserIn;
  ApiResult?: ApiResult;
  ApiResumeIn?: ApiResumeIn;
  ApiRunIn?: ApiRunIn;
  AppCard?: AppCard;
  AppInfo?: AppInfo;
  AppResultOut?: AppResultOut;
  AppResumeIn?: AppResumeIn;
  AppRunIn?: AppRunIn;
  AppRunOut?: AppRunOut;
  AppSettingsIn?: AppSettingsIn;
  AppSettingsOut?: AppSettingsOut;
  AppliedTrigger?: AppliedTrigger;
  ApplyIn?: ApplyIn;
  Approval?: Approval;
  ApprovalIn?: ApprovalIn;
  ApprovalOut?: ApprovalOut;
  ApproveOut?: ApproveOut;
  ArmStats?: ArmStats;
  AssistantMessage?: AssistantMessage;
  AttachShape?: AttachShape;
  AudioPart?: AudioPart;
  AuditOut?: AuditOut;
  AuditVerifyOut?: AuditVerifyOut;
  AuthConfig?: AuthConfig;
  AuthorizeIn?: AuthorizeIn;
  AuthorizeOut?: AuthorizeOut;
  BackfillIn?: BackfillIn;
  BackfillOut?: BackfillOut;
  BatchOut?: BatchOut;
  BatchPage?: BatchPage;
  BatchPreview?: BatchPreview;
  BatchRowOut?: BatchRowOut;
  BatchRowPage?: BatchRowPage;
  Beat?: Beat;
  BlastRadius?: BlastRadius;
  Body_api_upload_v1_deployments__dep_id__files_post?: BodyApiUploadV1Deployments_DepId_FilesPost;
  Body_app_upload_v1_apps__app_id__files_post?: BodyAppUploadV1Apps_AppId_FilesPost;
  Body_backchannel_logout_v1_auth_backchannel_logout_post?: BodyBackchannelLogoutV1AuthBackchannelLogoutPost;
  Body_preview_batch_v1_apps__app_id__batches_preview_post?: BodyPreviewBatchV1Apps_AppId_BatchesPreviewPost;
  Body_saml_acs_v1_auth_saml_acs_post?: BodySamlAcsV1AuthSamlAcsPost;
  Body_saml_slo_post_v1_auth_saml_slo_post?: BodySamlSloPostV1AuthSamlSloPost;
  Body_share_upload_v1_share__token__files_post?: BodyShareUploadV1Share_Token_FilesPost;
  Body_start_batch_v1_apps__app_id__batches_post?: BodyStartBatchV1Apps_AppId_BatchesPost;
  Body_upload_documents_v1_knowledge__kb_id__documents_post?: BodyUploadDocumentsV1Knowledge_KbId_DocumentsPost;
  Body_upload_file_v1_projects__project_id__uploads_post?: BodyUploadFileV1Projects_ProjectId_UploadsPost;
  Breakpoints?: Breakpoints;
  BridgeOut?: BridgeOut;
  BridgesOut?: BridgesOut;
  BucketOut?: BucketOut;
  CachePolicySpec?: CachePolicySpec;
  CalibrateIn?: CalibrateIn;
  CalibrationOut?: CalibrationOut;
  CallbackIn?: CallbackIn;
  CallbackOut?: CallbackOut;
  CallbackSecretOut?: CallbackSecretOut;
  CancelOut?: CancelOut;
  CapUse?: CapUse;
  Capability?: Capability;
  CaseResult?: CaseResult;
  CatalogOut?: CatalogOut;
  CategoryOut?: CategoryOut;
  ChainAnchor?: ChainAnchor;
  ChainProblem?: ChainProblem;
  Changes?: Changes;
  Channel?: Channel;
  ChatIn?: ChatIn;
  ChatModelIn?: ChatModelIn;
  ChatOut?: ChatOut;
  Check?: Check;
  Choice?: Choice;
  ChunkOut?: ChunkOut;
  Chunking?: Chunking;
  ClientIn?: ClientIn;
  ClientOut?: ClientOut;
  ClientsOut?: ClientsOut;
  CodeChanges?: CodeChanges;
  CodeFileChange?: CodeFileChange;
  CodeFileDiff?: CodeFileDiff;
  CodeHelpIn?: CodeHelpIn;
  CodeHelpOut?: CodeHelpOut;
  CommandBatch?: CommandBatch;
  CommandResult?: CommandResult;
  Comparison?: Comparison;
  Confusion?: Confusion;
  Connect?: Connect;
  ConnectionOut?: ConnectionOut;
  ConnectionProjectOut?: ConnectionProjectOut;
  ConnectionUseOut?: ConnectionUseOut;
  ConnectorCatalogueOut?: ConnectorCatalogueOut;
  ConnectorConnectIn?: ConnectorConnectIn;
  ConnectorConnectionState?: ConnectorConnectionState;
  ConnectorCredentialsIn?: ConnectorCredentialsIn;
  ConnectorDetail?: ConnectorDetail;
  ConnectorOrgState?: ConnectorOrgState;
  ConnectorParamOut?: ConnectorParamOut;
  ConnectorSecret?: ConnectorSecret;
  ConnectorSummary?: ConnectorSummary;
  ConnectorTestIn?: ConnectorTestIn;
  ConnectorTestOut?: ConnectorTestOut;
  ConnectorTryIn?: ConnectorTryIn;
  ConnectorTryOut?: ConnectorTryOut;
  Context?: Context1;
  ContextField?: ContextField;
  ContractChange?: ContractChange;
  ContractOut?: ContractOut;
  ConversationOut?: ConversationOut;
  CopilotChange?: CopilotChange;
  CopilotSettings?: CopilotSettings;
  CopilotThreadOut?: CopilotThreadOut;
  CopilotThreadPatch?: CopilotThreadPatch;
  CostAlertOut?: CostAlertOut;
  CreateWorkflow?: CreateWorkflow;
  Criterion?: Criterion2;
  DataHandling?: DataHandling;
  DataSource?: DataSource;
  DatasetDetail?: DatasetDetail;
  DatasetIn?: DatasetIn;
  DatasetOut?: DatasetOut;
  DatasetPatch?: DatasetPatch;
  DatasetVersionOut?: DatasetVersionOut;
  DebugOptions?: DebugOptions;
  DecideTogether?: DecideTogether;
  Decided?: Decided;
  DecidedItem?: DecidedItem;
  DecidedTogether?: DecidedTogether;
  Decision?: Decision1;
  DecisionIn?: DecisionIn;
  DefaultModel?: DefaultModel;
  DeleteOrgIn?: DeleteOrgIn;
  DeletionOut?: DeletionOut;
  DeploymentKeyOut?: DeploymentKeyOut;
  DeploymentOut?: DeploymentOut;
  DeploymentReleaseOut?: DeploymentReleaseOut;
  DesignGapOut?: DesignGapOut;
  DeveloperMessage?: DeveloperMessage;
  Diagnostic?: Diagnostic;
  DiffEvidence?: DiffEvidence;
  DiffOut?: DiffOut;
  DigestSummary?: DigestSummary;
  Disagreement?: Disagreement;
  Disconnect?: Disconnect;
  DocumentOut?: DocumentOut;
  DocumentPart?: DocumentPart;
  DocumentPatch?: DocumentPatch;
  DraftTriggerOut?: DraftTriggerOut;
  DuplicateIn?: DuplicateIn;
  EarlierCalibration?: EarlierCalibration;
  Edge?: Edge;
  ElementChange?: ElementChange;
  ElementDiff?: ElementDiff;
  EmailOut?: EmailOut;
  Embedding?: Embedding;
  EncryptionKeyIn?: EncryptionKeyIn;
  EncryptionKeyOut?: EncryptionKeyOut;
  EndUserIn?: EndUserIn;
  EndUserLimits?: EndUserLimits;
  Endpoint?: Endpoint;
  EraseMemberIn?: EraseMemberIn;
  ErasedEndUserOut?: ErasedEndUserOut;
  ErasedMemberOut?: ErasedMemberOut;
  Evaluation?: Evaluation;
  EvaluatorIn?: EvaluatorIn;
  EvaluatorKindOut?: EvaluatorKindOut;
  EvaluatorOut?: EvaluatorOut;
  EvaluatorPatch?: EvaluatorPatch;
  EvaluatorSummary?: EvaluatorSummary;
  EventIn?: EventIn;
  EventLogOut?: EventLogOut;
  Evidence?: Evidence;
  Example?: Example1;
  ExamplePatch?: ExamplePatch;
  ExampleRun?: ExampleRun;
  ExamplesIn?: ExamplesIn;
  Expect?: Expect;
  ExperimentEvidence?: ExperimentEvidence;
  ExperimentIn?: ExperimentIn;
  ExperimentOut?: ExperimentOut;
  ExperimentResultOut?: ExperimentResultOut;
  ExportLinkOut?: ExportLinkOut;
  ExportOut?: ExportOut;
  ExportPlanOut?: ExportPlanOut;
  ExportTargetOut?: ExportTargetOut;
  ExpressionCheck?: ExpressionCheck;
  ExpressionResult?: ExpressionResult;
  FailureGroup?: FailureGroup;
  FailureGroupOut?: FailureGroupOut;
  FederationRule?: FederationRule;
  FeedbackIn?: FeedbackIn;
  FieldChange?: FieldChange;
  FileContent?: FileContent;
  FileMove?: FileMove;
  FileSave?: FileSave;
  FileSource?: FileSource;
  FilesOut?: FilesOut;
  FilterIn?: FilterIn;
  FinetuneIn?: FinetuneIn;
  FinetunePreview?: FinetunePreview;
  FlaggedRun?: FlaggedRun;
  FolderOut?: FolderOut;
  ForkRequest?: ForkRequest;
  FormField?: FormField;
  FormInfo?: FormInfo;
  FormSent?: FormSent;
  FormShape?: FormShape;
  FormStatus?: FormStatus;
  FormSubmit?: FormSubmit;
  FoundRun?: FoundRun;
  FrameworkOut?: FrameworkOut;
  FromOpenAPIIn?: FromOpenAPIIn;
  FromOpenAPIOut?: FromOpenAPIOut;
  FromRunIn?: FromRunIn;
  FromRunsIn?: FromRunsIn;
  FromTestCasesIn?: FromTestCasesIn;
  FunctionCall?: FunctionCall;
  GalleryAddIn?: GalleryAddIn;
  GalleryEntry?: GalleryEntry;
  GalleryOut?: GalleryOut;
  GapOut?: GapOut;
  GateEvidence?: GateEvidence;
  GateIn?: GateIn;
  GateOut?: GateOut;
  GenerateIn?: GenerateIn;
  GeneratedBy?: GeneratedBy2;
  GeneratedOut?: GeneratedOut;
  GenerationReport?: GenerationReport;
  GitHostOut?: GitHostOut;
  GitHostsOut?: GitHostsOut;
  GitHubPushIn?: GitHubPushIn;
  GitHubPushOut?: GitHubPushOut;
  GitLinkIn?: GitLinkIn;
  GitLinkOut?: GitLinkOut;
  GitSyncOut?: GitSyncOut;
  GoLiveCheck?: GoLiveCheck;
  GoLiveFix?: GoLiveFix;
  GoLiveOut?: GoLiveOut;
  GroupMapping?: GroupMapping;
  GuardConnectionIn?: GuardConnectionIn;
  GuardConnectionOut?: GuardConnectionOut;
  GuardConnectionPatch?: GuardConnectionPatch;
  GuardCount?: GuardCount;
  GuardEventOut?: GuardEventOut;
  GuardEventsOut?: GuardEventsOut;
  GuardOptionsOut?: GuardOptionsOut;
  GuardSettings?: GuardSettings;
  GuardTestOut?: GuardTestOut;
  GuardTryIn?: GuardTryIn;
  GuardTryOut?: GuardTryOut;
  Guardrail?: Guardrail;
  GuideHit?: GuideHit;
  GuidePage?: GuidePage;
  GuidePageRef?: GuidePageRef;
  HeaderRule?: HeaderRule;
  Here?: Here;
  HistoryEntry?: HistoryEntry;
  ImagePart?: ImagePart;
  ImportFile?: ImportFile;
  ImportIn?: ImportIn;
  Imported?: Imported;
  InboxNotices?: InboxNotices;
  IncidentBrief?: IncidentBrief;
  IncidentIn?: IncidentIn;
  IncidentOut?: IncidentOut;
  IncidentPage?: IncidentPage;
  IncidentPatch?: IncidentPatch;
  InlineRequest?: InlineRequest;
  InputShape?: InputShape;
  InterruptOut?: InterruptOut;
  InvitationOut?: InvitationOut;
  ItemDetail?: ItemDetail;
  ItemOut?: ItemOut;
  ItemsIn?: ItemsIn;
  KeyCreated?: KeyCreated;
  KeyIn?: KeyIn;
  KeyOut?: KeyOut;
  KitOut?: KitOut;
  KnowledgeBaseIn?: KnowledgeBaseIn;
  KnowledgeBaseOut?: KnowledgeBaseOut;
  KnowledgeBasePatch?: KnowledgeBasePatch;
  KnowledgeDefaults?: KnowledgeDefaults;
  LangSmithLink?: LangSmithLink;
  LastRunOut?: LastRunOut;
  LayoutItem?: LayoutItem;
  LayoutUpdate?: LayoutUpdate;
  LegalHoldIn?: LegalHoldIn;
  LegalHoldOut?: LegalHoldOut;
  LegalHoldPage?: LegalHoldPage;
  LibraryBlock?: LibraryBlock;
  LibraryPage?: LibraryPage;
  LibraryPinIn?: LibraryPinIn;
  LibraryPinOut?: LibraryPinOut;
  LibraryPublishIn?: LibraryPublishIn;
  LibraryVersionFiles?: LibraryVersionFiles;
  LibraryVersionOut?: LibraryVersionOut;
  LinkDecision?: LinkDecision;
  LinkIn?: LinkIn;
  LinkOut?: LinkOut;
  LintItem?: LintItem;
  ListenIn?: ListenIn;
  LiveDeploymentOut?: LiveDeploymentOut;
  LiveTriggerOut?: LiveTriggerOut;
  LogoutOut?: LogoutOut;
  ManifestApplyIn?: ManifestApplyIn;
  ManifestApplyOut?: ManifestApplyOut;
  ManifestDiffOut?: ManifestDiffOut;
  ManifestFilesIn?: ManifestFilesIn;
  ManifestImportIn?: ManifestImportIn;
  ManifestImportOut?: ManifestImportOut;
  ManifestImportPlanOut?: ManifestImportPlanOut;
  ManifestItemOut?: ManifestItemOut;
  ManifestPlanIn?: ManifestPlanIn;
  ManifestPlanOut?: ManifestPlanOut;
  Mapping?: Mapping2;
  McpConnector?: McpConnector;
  McpInspectRequest?: McpInspectRequest;
  McpPolicy?: McpPolicy;
  McpToolInfo?: McpToolInfo;
  MeOut?: MeOut;
  MemberIn?: MemberIn;
  MemberOut?: MemberOut;
  MemberSignedOut?: MemberSignedOut;
  MemoryItem?: MemoryItem;
  Message?: Message7;
  MessageIn?: MessageIn;
  ModelApprovalOut?: ModelApprovalOut;
  ModelDefaultsIn?: ModelDefaultsIn;
  ModelDefaultsOut?: ModelDefaultsOut;
  ModelFollower?: ModelFollower;
  ModelHealth?: ModelHealth;
  ModelInfo?: ModelInfo;
  ModelInfoOut?: ModelInfoOut;
  ModelMeasureOut?: ModelMeasureOut;
  ModelMeasuresOut?: ModelMeasuresOut;
  ModelOption?: ModelOption;
  ModelReach?: ModelReach;
  ModelTestIn?: ModelTestIn;
  ModelUse?: ModelUse;
  NamespaceOut?: NamespaceOut;
  NewScript?: NewScript;
  Node?: Node;
  NodeBlast?: NodeBlast;
  NodeManifest?: NodeManifest;
  NodePolicies?: NodePolicies;
  NotOfferedOut?: NotOfferedOut;
  NotificationsIn?: NotificationsIn;
  NotificationsOut?: NotificationsOut;
  NotificationsSaved?: NotificationsSaved;
  NotifyLastMessage?: NotifyLastMessage;
  NotifyRuleIn?: NotifyRuleIn;
  NotifyRuleOut?: NotifyRuleOut;
  NotifyRulesIn?: NotifyRulesIn;
  NotifyRulesOut?: NotifyRulesOut;
  NotifyTestIn?: NotifyTestIn;
  NotifyTestOut?: NotifyTestOut;
  OAuthIn?: OAuthIn;
  OAuthOut?: OAuthOut;
  Observation?: Observation;
  OnlineEvidence?: OnlineEvidence;
  OnlineIn?: OnlineIn;
  OnlineOut?: OnlineOut;
  OnlinePatch?: OnlinePatch;
  OperatorMember?: OperatorMember;
  OperatorProject?: OperatorProject;
  OperatorQuotas?: OperatorQuotas;
  OptionNeed?: OptionNeed;
  OptionOut?: OptionOut;
  OptionProblem?: OptionProblem;
  OptionsIn?: OptionsIn;
  OptionsOut?: OptionsOut;
  OrgConnectorIn?: OrgConnectorIn;
  OrgDetail?: OrgDetail;
  OrgGuardIn?: OrgGuardIn;
  OrgGuardOut?: OrgGuardOut;
  OrgIn?: OrgIn;
  OrgLimits?: OrgLimits;
  OrgLimitsOut?: OrgLimitsOut;
  OrgModelIn?: OrgModelIn;
  OrgModelOut?: OrgModelOut;
  OrgModelsOut?: OrgModelsOut;
  OrgSecurity?: OrgSecurity;
  OrgSecurityOut?: OrgSecurityOut;
  OrgSettings?: OrgSettings;
  OrgSettingsOut?: OrgSettingsOut;
  OrgSummary?: OrgSummary;
  Outcome?: Outcome;
  OwnValues?: OwnValues;
  PackFileOut?: PackFileOut;
  PackImportIn?: PackImportIn;
  PackImported?: PackImported;
  PackMeta?: PackMeta1;
  PackPreview?: PackPreview;
  PackSource?: PackSource;
  Peer?: Peer;
  PermissionOut?: PermissionOut;
  PinnedTool?: PinnedTool;
  PolicyBlockingOut?: PolicyBlockingOut;
  PolicyDriftOut?: PolicyDriftOut;
  PolicyIn?: PolicyIn;
  PolicyInForce?: PolicyInForce;
  PolicyOut?: PolicyOut;
  PolicyPreviewOut?: PolicyPreviewOut;
  PolicyRefusalOut?: PolicyRefusalOut;
  PollNowOut?: PollNowOut;
  PortSpec?: PortSpec;
  PortabilityOut?: PortabilityOut;
  Preferences?: Preferences;
  PresetOut?: PresetOut;
  ProbeIn?: ProbeIn;
  ProbeOut?: ProbeOut;
  Problem?: Problem2;
  Progress?: Progress;
  ProjectCaps?: ProjectCaps;
  ProjectCapsOut?: ProjectCapsOut;
  ProjectIn?: ProjectIn;
  ProjectMemberIn?: ProjectMemberIn;
  ProjectMemberOut?: ProjectMemberOut;
  ProjectOut?: ProjectOut;
  ProjectRenameIn?: ProjectRenameIn;
  ProjectWorkspaceIn?: ProjectWorkspaceIn;
  PromoteIn?: PromoteIn;
  PromptDetail?: PromptDetail;
  PromptDiffOut?: PromptDiffOut;
  PromptIn?: PromptIn;
  PromptLabelIn?: PromptLabelIn;
  PromptOut?: PromptOut;
  PromptPage?: PromptPage;
  PromptPatch?: PromptPatch;
  PromptRef?: PromptRef;
  PromptSyncOut?: PromptSyncOut;
  PromptUsageOut?: PromptUsageOut;
  PromptUsedBlock?: PromptUsedBlock;
  PromptUsedDeployment?: PromptUsedDeployment;
  PromptUsedDraft?: PromptUsedDraft;
  PromptVersionIn?: PromptVersionIn;
  PromptVersionOut?: PromptVersionOut;
  PromptVersionPage?: PromptVersionPage;
  ProposalDecision?: ProposalDecision;
  ProviderInfo?: ProviderInfo;
  PublishIn?: PublishIn;
  PublishOut?: PublishOut;
  PullIn?: PullIn;
  PullOut?: PullOut;
  PushOut?: PushOut;
  PushTriggerOut?: PushTriggerOut;
  QuestionOut?: QuestionOut;
  QueueIn?: QueueIn;
  QueueOut?: QueueOut;
  QueuePatch?: QueuePatch;
  QuotasOut?: QuotasOut;
  ReasoningMessage?: ReasoningMessage;
  RecipeApplied?: RecipeApplied;
  RecipeOption?: RecipeOption;
  RecipeOut?: RecipeOut;
  Recipient?: Recipient;
  RecordFields?: RecordFields;
  RecordOut?: RecordOut;
  RecrawlIn?: RecrawlIn;
  RecrawlOut?: RecrawlOut;
  RecrawlResult?: RecrawlResult;
  RedTeamIn?: RedTeamIn;
  RedTeamSpec?: RedTeamSpec;
  RefactorOut?: RefactorOut;
  RegistryHeader?: RegistryHeader;
  RegistryPage?: RegistryPage;
  RegistryServer?: RegistryServer;
  RegistrySettings?: RegistrySettings;
  RegistrySettingsIn?: RegistrySettingsIn;
  ReleaseIn?: ReleaseIn;
  ReleaseOut?: ReleaseOut;
  ReleasePendingOut?: ReleasePendingOut;
  ReleaseRequestOut?: ReleaseRequestOut;
  ReleaseRule?: ReleaseRule;
  RemoveNode?: RemoveNode;
  RemoveResource?: RemoveResource;
  RenameNode?: RenameNode;
  ReplaceIR?: ReplaceIR;
  ReplaceModelIn?: ReplaceModelIn;
  ReplaceModelOut?: ReplaceModelOut;
  ReplaceNode?: ReplaceNode;
  ReplaceResource?: ReplaceResource;
  ReplaceSettings?: ReplaceSettings;
  ReplaceSkippedOut?: ReplaceSkippedOut;
  RerankSpec?: RerankSpec;
  Resolved?: Resolved1;
  Resource?: Resource;
  ResultItem?: ResultItem;
  ResumeEntry?: ResumeEntry;
  ResumeRequest?: ResumeRequest;
  RetiringModelOut?: RetiringModelOut;
  RetiringProjectOut?: RetiringProjectOut;
  RetiringReportOut?: RetiringReportOut;
  RetiringUseOut?: RetiringUseOut;
  RetryIn?: RetryIn;
  RetryPolicySpec?: RetryPolicySpec;
  ReviewIn?: ReviewIn;
  RoleChange?: RoleChange;
  RoleIn?: RoleIn;
  RoleOut?: RoleOut;
  RollbackIn?: RollbackIn;
  RollbackOut?: RollbackOut;
  RolloutIn?: RolloutIn;
  RolloutOut?: RolloutOut;
  RolloutPage?: RolloutPage;
  RolloutPlan?: RolloutPlan;
  RolloutRules?: RolloutRules1;
  RotateIn?: RotateIn;
  RotationDue?: RotationDue1;
  RotationItem?: RotationItem;
  RotationOut?: RotationOut;
  RowOut?: RowOut;
  RowsOut?: RowsOut;
  RuleIn?: RuleIn;
  Rules?: Rules2;
  RunAgentInput?: RunAgentInput;
  RunAskIn?: RunAskIn;
  RunAskOut?: RunAskOut;
  RunCallbackOut?: RunCallbackOut;
  RunDigestOut?: RunDigestOut;
  RunHit?: RunHit;
  RunHoldIn?: RunHoldIn;
  RunHoldOut?: RunHoldOut;
  RunLimit?: RunLimit;
  RunOut?: RunOut;
  RunPolicyIn?: RunPolicyIn;
  RunPolicyOut?: RunPolicyOut;
  RunQueueOut?: RunQueueOut;
  RunQueueProject?: RunQueueProject;
  RunRequest?: RunRequest;
  RunSearchResult?: RunSearchResult;
  RunSummaryOut?: RunSummaryOut;
  SampleOut?: SampleOut;
  SandboxOut?: SandboxOut;
  SandboxPolicy?: SandboxPolicy;
  SavedConversation?: SavedConversation;
  SavedFile?: SavedFile;
  SavedMessage?: SavedMessage;
  ScheduleIn?: ScheduleIn;
  ScheduleOut?: ScheduleOut;
  SchedulePatch?: SchedulePatch;
  ScimCreated?: ScimCreated;
  ScimStatus?: ScimStatus;
  ScopeCaps?: ScopeCaps;
  Score?: Score;
  ScoreOut?: ScoreOut;
  ScoredRunOut?: ScoredRunOut;
  SearchIn?: SearchIn;
  SearchOut?: SearchOut;
  SearchResult?: SearchResult;
  SecretIn?: SecretIn;
  SecretOut?: SecretOut;
  ServedOut?: ServedOut;
  ServerModelsIn?: ServerModelsIn;
  ServerModelsOut?: ServerModelsOut;
  ServerSetting?: ServerSetting;
  ServiceAccountChange?: ServiceAccountChange;
  ServiceAccountIn?: ServiceAccountIn;
  ServiceAccountOut?: ServiceAccountOut;
  ServiceAccountTokenCreated?: ServiceAccountTokenCreated;
  ServiceAccountTokenIn?: ServiceAccountTokenIn;
  ServiceAccountTokenOut?: ServiceAccountTokenOut;
  ServiceConnectionOut?: ServiceConnectionOut;
  ServiceConnectionPatch?: ServiceConnectionPatch;
  SessionOut?: SessionOut;
  SetChannels?: SetChannels;
  SetContext?: SetContext;
  SettingsOut?: SettingsOut;
  SetupIn?: SetupIn;
  SetupOut?: SetupOut;
  ShareFeedbackIn?: ShareFeedbackIn;
  ShareInfo?: ShareInfo;
  ShareOut?: ShareOut;
  ShareResumeIn?: ShareResumeIn;
  ShareRunIn?: ShareRunIn;
  ShareSettingsIn?: ShareSettingsIn;
  SignedOutOut?: SignedOutOut;
  Simulation?: Simulation;
  SitemapIn?: SitemapIn;
  Skipped?: Skipped1;
  SkippedMail?: SkippedMail;
  SlackIn?: SlackIn;
  SlackOut?: SlackOut;
  SourceIn?: SourceIn;
  SourceOut?: SourceOut;
  SourcePatch?: SourcePatch;
  SpendCapAlertOut?: SpendCapAlertOut;
  SpendDeployment?: SpendDeployment;
  SpendOut?: SpendOut;
  SpendOutsideRuns?: SpendOutsideRuns;
  SpendPeriod?: SpendPeriod;
  SpendPerson?: SpendPerson;
  SpendProject?: SpendProject;
  SpendTotal?: SpendTotal;
  SpendWorkflow?: SpendWorkflow;
  SpendingCapsOut?: SpendingCapsOut;
  SpendingOut?: SpendingOut;
  StateEdit?: StateEdit;
  StatusAnswer?: StatusAnswer;
  StatusAsk?: StatusAsk;
  StatusOut?: StatusOut;
  StopOut?: StopOut;
  StopRunsIn?: StopRunsIn;
  StopRunsOut?: StopRunsOut;
  StorageBytes?: StorageBytes;
  SubgraphRequest?: SubgraphRequest;
  SummaryApproval?: SummaryApproval;
  SummaryField?: SummaryField;
  SummaryLinkIn?: SummaryLinkIn;
  SummaryLinkMade?: SummaryLinkMade;
  SummaryLinkOut?: SummaryLinkOut;
  SummaryStep?: SummaryStep;
  SupportIn?: SupportIn;
  SupportOut?: SupportOut;
  Surface?: Surface;
  SuspendIn?: SuspendIn;
  SuspendOut?: SuspendOut;
  Suspension?: Suspension;
  SyncResult?: SyncResult;
  Synthetic?: Synthetic;
  SystemMessage?: SystemMessage;
  SystemRecordOut?: SystemRecordOut;
  TableIn?: TableIn;
  TableOut?: TableOut;
  TablePatch?: TablePatch;
  TargetIn?: TargetIn;
  TargetOut?: TargetOut;
  TargetResult?: TargetResult;
  TargetSummary?: TargetSummary;
  TeamsIn?: TeamsIn;
  TeamsOut?: TeamsOut;
  TemplateInfo?: TemplateInfo;
  TemplateNeeds?: TemplateNeeds;
  TemplateStep?: TemplateStep;
  TestCaseIn?: TestCaseIn;
  TestCaseOut?: TestCaseOut;
  TestResult?: TestResult;
  TestRunIn?: TestRunIn;
  TestRunOut?: TestRunOut;
  TextIn?: TextIn;
  TextPart?: TextPart;
  ThreadOut?: ThreadOut;
  ThreadPage?: ThreadPage;
  ThreadTrajectory?: ThreadTrajectory;
  TimeoutPolicySpec?: TimeoutPolicySpec;
  TokenCreated?: TokenCreated;
  TokenExchangeIn?: TokenExchangeIn;
  TokenExchangeOut?: TokenExchangeOut;
  TokenIn?: TokenIn;
  TokenOut?: TokenOut;
  Tool?: Tool;
  "ToolCall-Output"?: ToolCall1;
  ToolInfo?: ToolInfo;
  ToolMessage?: ToolMessage;
  ToolUse?: ToolUse;
  TraceExport?: TraceExport;
  TraceExportOut?: TraceExportOut;
  TrajectoryNode?: TrajectoryNode;
  TriggerCreated?: TriggerCreated;
  TriggerFormField?: TriggerFormField;
  TriggerIn?: TriggerIn;
  TriggerOut?: TriggerOut;
  TriggerPatch?: TriggerPatch;
  TriggerRuleOut?: TriggerRuleOut;
  TriggerSampleOut?: TriggerSampleOut;
  Unanswered?: Unanswered;
  UpdateMeta?: UpdateMeta;
  UpdateNode?: UpdateNode;
  UpdateResource?: UpdateResource;
  UpdateSettings?: UpdateSettings;
  UrlIn?: UrlIn;
  UrlSource?: UrlSource;
  UsableConnectionOut?: UsableConnectionOut;
  UsageOut?: UsageOut;
  UsageRow?: UsageRow;
  UsedProjectModel?: UsedProjectModel;
  UserMessage?: UserMessage;
  VariableIn?: VariableIn;
  VariableOut?: VariableOut;
  VersionDetail?: VersionDetail;
  VersionIn?: VersionIn;
  VersionInfo?: VersionInfo;
  VersionOut?: VersionOut;
  VersionRef?: VersionRef;
  VideoPart?: VideoPart;
  WaitingApp?: WaitingApp;
  WaitingItem?: WaitingItem;
  WaitingPage?: WaitingPage;
  WaitsFor?: WaitsFor1;
  WebhookDeliveryOut?: WebhookDeliveryOut;
  WebhookEventTypeOut?: WebhookEventTypeOut;
  WebhookIn?: WebhookIn;
  WebhookOut?: WebhookOut;
  WebhookPatch?: WebhookPatch;
  WebhookSaved?: WebhookSaved;
  WorkflowIn?: WorkflowIn;
  WorkflowLine?: WorkflowLine;
  WorkflowLiveOut?: WorkflowLiveOut;
  WorkflowOut?: WorkflowOut;
  WorkflowPage?: WorkflowPage;
  WorkflowPatch?: WorkflowPatch;
  WorkflowSummary?: WorkflowSummary;
  WorkspaceOut?: WorkspaceOut;
  WouldSend?: WouldSend;
  ag_ui___generated__models__ToolCall?: ToolCall;
  agentcanvas__api__v1__datasets__PushIn?: PushIn;
  agentcanvas__api__v1__files__FileOut?: FileOut1;
  agentcanvas__api__v1__gitsync__PushIn?: PushIn1;
  agentcanvas__api__v1__setup__TestOut?: TestOut;
  agentcanvas__api__v1__traces__TestOut?: TestOut1;
  agentcanvas__api__v1__workspace__FileOut?: FileOut;
  agentcanvas__evaluation__ToolCall?: ToolCall2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AbortIn".
 */
export interface AbortIn {
  reason?: Reason;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AcceptIn".
 */
export interface AcceptIn {
  commands?: Commands;
  files?: Files;
  notes?: Notes;
  tests?: Tests;
  triggers?: Triggers;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AcceptOut".
 */
export interface AcceptOut {
  /**
   * the saved draft and the inverse batch (one undo step); null when no change was kept
   */
  workflow: CommandResult | null;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CommandResult".
 */
export interface CommandResult {
  created_at: CreatedAt;
  diagnostics: Diagnostics;
  id: Id;
  inverse: Inverse;
  ir: Ir;
  ir_hash: IrHash;
  /**
   * created from a template: the files, dataset, evaluators, tests and schedule it added
   */
  kit?: KitOut | null;
  layout: Layout;
  name: Name7;
  project_id: ProjectId;
  updated_at: UpdatedAt;
  version: Version1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Diagnostic".
 */
export interface Diagnostic {
  code: Code;
  edge_id?: EdgeId;
  field?: Field;
  hint?: Hint;
  message: Message;
  node_id?: NodeId;
  path?: Path;
  severity: Severity;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AddNode".
 */
export interface AddNode {
  index?: Index;
  node: Node;
  op?: Op;
}
/**
 * A runtime step in the graph.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Node".
 */
export interface Node {
  config?: Config;
  disabled?: Disabled;
  engine?: Engine;
  id: Id1;
  label?: Label;
  metadata?: Metadata;
  name: Name;
  policies?: NodePolicies | null;
  prompts?: Prompts;
  type: Type;
}
export interface Config {
  [k: string]: unknown;
}
export interface Metadata {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NodePolicies".
 */
export interface NodePolicies {
  cache?: CachePolicySpec | null;
  error_route?: ErrorRoute;
  retry?: RetryPolicySpec | null;
  timeout?: TimeoutPolicySpec | null;
  trace?: Trace;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CachePolicySpec".
 */
export interface CachePolicySpec {
  ttl?: Ttl;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RetryPolicySpec".
 */
export interface RetryPolicySpec {
  backoff_factor?: BackoffFactor;
  initial_interval?: InitialInterval;
  jitter?: Jitter;
  max_attempts?: MaxAttempts;
  max_interval?: MaxInterval;
  retry_on?: RetryOn;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TimeoutPolicySpec".
 */
export interface TimeoutPolicySpec {
  idle_timeout?: IdleTimeout;
  refresh_on?: RefreshOn;
  run_timeout?: RunTimeout;
}
export interface Prompts {
  [k: string]: PromptRef;
}
/**
 * A prompt setting that comes from the project's saved prompts: `name` with the version `label` points
 * at. A test run of the draft uses the text the label points at when it starts; publishing (and saving a version)
 * copies that text into the block's own setting and notes its `version`, so a published version never changes
 * when the prompt does. The block's own text is also what runs when the prompt cannot be found.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptRef".
 */
export interface PromptRef {
  label?: Label1;
  name: Name1;
  version?: Version;
}
/**
 * Removes a node and every edge touching it.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RemoveNode".
 */
export interface RemoveNode {
  id: Id2;
  op?: Op1;
}
/**
 * JSON merge patch on a node (label, config, policies, disabled, metadata, name).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "UpdateNode".
 */
export interface UpdateNode {
  id: Id3;
  op?: Op2;
  patch: Patch;
}
export interface Patch {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReplaceNode".
 */
export interface ReplaceNode {
  node: Node;
  op?: Op3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RenameNode".
 */
export interface RenameNode {
  id: Id4;
  name: Name2;
  op?: Op4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AddResource".
 */
export interface AddResource {
  index?: Index1;
  op?: Op5;
  resource: Resource;
}
/**
 * Constructed once and injected into nodes by wiring edges (models, tools, middleware...).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Resource".
 */
export interface Resource {
  config?: Config1;
  id: Id5;
  label?: Label2;
  name: Name3;
  type: Type1;
}
export interface Config1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RemoveResource".
 */
export interface RemoveResource {
  id: Id6;
  op?: Op6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "UpdateResource".
 */
export interface UpdateResource {
  id: Id7;
  op?: Op7;
  patch: Patch1;
}
export interface Patch1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReplaceResource".
 */
export interface ReplaceResource {
  op?: Op8;
  resource: Resource;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Connect".
 */
export interface Connect {
  edge: Edge;
  index?: Index2;
  op?: Op9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Edge".
 */
export interface Edge {
  id: Id8;
  kind: Kind;
  label?: Label3;
  order?: Order;
  source: Endpoint;
  target: Endpoint;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Endpoint".
 */
export interface Endpoint {
  node: Node1;
  port?: Port;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Disconnect".
 */
export interface Disconnect {
  id: Id9;
  op?: Op10;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SetChannels".
 */
export interface SetChannels {
  channels: Channels;
  op?: Op11;
}
/**
 * One field of the shared graph state.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Channel".
 */
export interface Channel {
  default?: Default;
  description?: Description;
  io?: Io;
  name: Name4;
  reducer?: Reducer;
  storage?: Storage;
  type?: Type2;
}
export interface Default {
  [k: string]: unknown;
}
/**
 * JSON Schema of the value; `{"type": "object", "format": "file"}` holds a file a person attached (a reference to an upload, see agentcanvas/ir/files.py)
 */
export interface Type2 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SetContext".
 */
export interface SetContext {
  fields: Fields;
  op?: Op12;
}
/**
 * Run-scoped, immutable value (LangGraph ``Runtime.context``), e.g. user_id, tenant_id.
 *
 * ``source="user"`` means the runner fills it from the authenticated identity — never from
 * model output or client input (spec doc 08 rule 2).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ContextField".
 */
export interface ContextField {
  description?: Description1;
  name: Name5;
  required?: Required;
  source?: Source;
  type?: Type3;
}
export interface Type3 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "UpdateSettings".
 */
export interface UpdateSettings {
  op?: Op13;
  patch: Patch2;
}
export interface Patch2 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReplaceSettings".
 */
export interface ReplaceSettings {
  op?: Op14;
  settings: Settings;
}
export interface Settings {
  [k: string]: unknown;
}
/**
 * Change name / description / metadata / framework of the workflow.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "UpdateMeta".
 */
export interface UpdateMeta {
  description?: Description2;
  framework?: Framework;
  metadata?: Metadata1;
  name?: Name6;
  op?: Op15;
}
export interface Ir {
  [k: string]: unknown;
}
/**
 * What creating the workflow added beside it.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "KitOut".
 */
export interface KitOut {
  dataset_id?: DatasetId;
  evaluators?: Evaluators;
  files_kept?: FilesKept;
  files_written?: FilesWritten;
  left_out?: LeftOut;
  prompts?: Prompts1;
  prompts_kept?: PromptsKept;
  tests?: Tests1;
  triggers?: Triggers1;
}
export interface Layout {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ActionConnectionIn".
 */
export interface ActionConnectionIn {
  config?: Config2;
  environment?: Environment;
  kind: Kind1;
  name: Name8;
  secret?: Secret;
}
/**
 * smtp: host, port, security (starttls|tls|none), username, from. http_auth: scheme (bearer|api_key|basic), hosts (where the key may be sent), header (api_key), username (basic), test_url. slack_webhook, teams_webhook: channel (shown only). slack_bot: channel (where steps post unless they say). webhook: allow_private_network. imap: host, port, security (tls|starttls), username, address (where people send mail; the user name when it is an address). The host of a webhook's address is kept as host.
 */
export interface Config2 {
  [k: string]: unknown;
}
/**
 * smtp: password; http_auth: token (bearer, api_key) or password (basic); slack_webhook, teams_webhook: url; slack_bot: token (xoxb-…); webhook: url and an optional token (sent as a bearer token); imap: password
 */
export interface Secret {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ActionConnectionOut".
 */
export interface ActionConnectionOut {
  config: Config3;
  created_at: CreatedAt1;
  environment: Environment1;
  id: Id10;
  kind: Kind2;
  kind_label: KindLabel;
  name: Name9;
  needs: Needs;
  secrets_set: SecretsSet;
  status: Status;
  status_detail: StatusDetail;
  steps: Steps;
  updated_at: UpdatedAt1;
}
export interface Config3 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ActionConnectionPatch".
 */
export interface ActionConnectionPatch {
  config?: Config4;
  name?: Name10;
  secret?: Secret1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ActionConnectionTest".
 */
export interface ActionConnectionTest {
  error: Error;
  ok: Ok;
}
/**
 * Structured progress that is not conversation content, materialised as a
 * message so it keeps its place in the sequence. Stands alone rather than
 * composing BaseMessage, because its content is an object rather than a
 * string.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ActivityMessage".
 */
export interface ActivityMessage {
  activityType: Activitytype;
  content: Content;
  id: Id11;
  metadata?: Metadata2;
  role?: Role;
  subagentRunId?: Subagentrunid;
  [k: string]: unknown;
}
export interface Content {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AddToDataset".
 */
export interface AddToDataset {
  dataset_id: DatasetId1;
  reference: Reference;
}
/**
 * the corrected output: channel -> expected value
 */
export interface Reference {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AdvanceIn".
 */
export interface AdvanceIn {
  message?: Message1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AgentCodeOut".
 */
export interface AgentCodeOut {
  code: Code1;
  export_problems: ExportProblems;
  file?: File;
  framework: Framework1;
  gaps?: Gaps;
  label: Label4;
  problems: Problems;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DesignGapOut".
 */
export interface DesignGapOut {
  blocks: Blocks;
  text: Text;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AgentFrameworkOut".
 */
export interface AgentFrameworkOut {
  api: Api;
  hosted?: Hosted;
  id: Id12;
  installed: Installed;
  label: Label5;
  own_env: OwnEnv;
  packages: Packages;
  structured_output: StructuredOutput;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AgentSpecExport".
 */
export interface AgentSpecExport {
  report: Report;
  spec: Spec;
}
export interface Spec {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AgentSpecImport".
 */
export interface AgentSpecImport {
  name?: Name11;
  spec: Spec1;
}
export interface Spec1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AgentSpecImported".
 */
export interface AgentSpecImported {
  created_at: CreatedAt2;
  diagnostics: Diagnostics1;
  id: Id13;
  ir: Ir1;
  ir_hash: IrHash1;
  /**
   * created from a template: the files, dataset, evaluators, tests and schedule it added
   */
  kit?: KitOut | null;
  layout: Layout1;
  name: Name12;
  project_id: ProjectId1;
  report: Report1;
  updated_at: UpdatedAt2;
  version: Version2;
}
export interface Ir1 {
  [k: string]: unknown;
}
export interface Layout1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AlertOut".
 */
export interface AlertOut {
  baseline: Baseline;
  created_at: CreatedAt3;
  deployment_id: DeploymentId;
  evaluator: Evaluator;
  id: Id14;
  kind: Kind3;
  message: Message2;
  resolved_at: ResolvedAt;
  value: Value;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AnnotateIn".
 */
export interface AnnotateIn {
  add_to_dataset?: AddToDataset | null;
  comment?: Comment;
  scores: Scores;
}
/**
 * criterion -> points (1..scale)
 */
export interface Scores {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AnnotationOut".
 */
export interface AnnotationOut {
  comment: Comment1;
  created_at: CreatedAt4;
  reviewer: Reviewer;
  scores: Scores1;
}
export interface Scores1 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ApiEndUserIn".
 */
export interface ApiEndUserIn {
  user_id?: UserId;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ApiResult".
 */
export interface ApiResult {
  continued_as?: ContinuedAs;
  continued_status?: ContinuedStatus;
  error?: Error1;
  generated_by?: GeneratedBy;
  interrupts?: Interrupts;
  output?: Output;
  run_id: RunId;
  status: Status1;
  thread_id: ThreadId;
}
/**
 * marks the output as AI-generated (AI Act Art. 50)
 */
export interface GeneratedBy {
  kind?: Kind4;
  models?: Models;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ApiResumeIn".
 */
export interface ApiResumeIn {
  callback_url?: CallbackUrl;
  interrupt_id?: InterruptId;
  value?: Value1;
}
export interface Value1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ApiRunIn".
 */
export interface ApiRunIn {
  callback_url?: CallbackUrl1;
  context?: Context;
  input?: Input;
  metadata?: Metadata3;
  thread_id?: ThreadId1;
  user_id?: UserId1;
}
export interface Context {
  [k: string]: unknown;
}
export interface Input {
  [k: string]: unknown;
}
/**
 * labels for this run; online evaluators can filter on them
 */
export interface Metadata3 {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AppCard".
 */
export interface AppCard {
  category: Category;
  description: Description3;
  environment: Environment2;
  icon: Icon;
  id: Id15;
  mode: Mode;
  title: Title;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AppInfo".
 */
export interface AppInfo {
  ai_notice: AiNotice;
  category: Category1;
  /**
   * a chat app: the input each message goes to
   */
  chat?: InputShape | null;
  description: Description4;
  environment: Environment3;
  form: FormShape;
  icon: Icon1;
  id: Id16;
  mode: Mode1;
  output_layout: OutputLayout;
  submit_label: SubmitLabel;
  title: Title1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "InputShape".
 */
export interface InputShape {
  chat?: Chat;
  field?: Field1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FormShape".
 */
export interface FormShape {
  /**
   * the file input files go to; none: it takes no files
   */
  attachments?: AttachShape | null;
  fields?: Fields1;
  sample?: Sample;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AttachShape".
 */
export interface AttachShape {
  accept?: Accept;
  field: Field2;
  multiple?: Multiple;
}
/**
 * One input field of an app's form: a field of the workflow's input contract (a file input is attached instead,
 * see `attachments`).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FormField".
 */
export interface FormField {
  description?: Description5;
  io: Io1;
  name: Name13;
  primary: Primary;
  reducer?: Reducer1;
  type: Type4;
}
/**
 * the field's JSON Schema
 */
export interface Type4 {
  [k: string]: unknown;
}
/**
 * the values the form starts with
 */
export interface Sample {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LayoutItem".
 */
export interface LayoutItem {
  field: Field3;
  kind?: Kind5;
  label?: Label6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AppResultOut".
 */
export interface AppResultOut {
  answer?: Answer;
  error?: Error2;
  note?: Note;
  questions?: Questions;
  result?: Result;
  run_id: RunId1;
  status: Status2;
  thread_id: ThreadId2;
  waiting?: Waiting;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ResultItem".
 */
export interface ResultItem {
  field: Field4;
  kind: Kind6;
  label: Label7;
  value?: Value2;
}
export interface Value2 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AppResumeIn".
 */
export interface AppResumeIn {
  interrupt_id?: InterruptId1;
  text: Text1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AppRunIn".
 */
export interface AppRunIn {
  files?: Files1;
  input?: Input1;
  message?: Message3;
  thread_id?: ThreadId3;
}
/**
 * a form app: the form's values
 */
export interface Input1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AppRunOut".
 */
export interface AppRunOut {
  ended_at?: EndedAt;
  run_id: RunId2;
  started_at: StartedAt;
  status: Status3;
  thread_id: ThreadId4;
  title?: Title2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AppSettingsIn".
 */
export interface AppSettingsIn {
  audience?: Audience;
  category?: Category2;
  description?: Description6;
  enabled?: Enabled;
  icon?: Icon2;
  mode?: Mode2;
  output_layout?: OutputLayout1;
  submit_label?: SubmitLabel1;
  title?: Title3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AppSettingsOut".
 */
export interface AppSettingsOut {
  audience: Audience1;
  can_chat: CanChat;
  category: Category3;
  deployment_id: DeploymentId1;
  description: Description7;
  enabled: Enabled1;
  environment: Environment4;
  form: FormShape1;
  icon: Icon3;
  mode: Mode3;
  output_layout: OutputLayout2;
  outputs: Outputs;
  path: Path1;
  submit_label: SubmitLabel2;
  title: Title4;
  updated_at?: UpdatedAt3;
}
/**
 * the form people fill in, as the published version asks for it
 */
export interface FormShape1 {
  /**
   * the file input files go to; none: it takes no files
   */
  attachments?: AttachShape | null;
  fields?: Fields1;
  sample?: Sample;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AppliedTrigger".
 */
export interface AppliedTrigger {
  enabled: Enabled2;
  form_url?: FormUrl;
  id: Id17;
  kind: Kind7;
  secret?: Secret2;
  secret_url?: SecretUrl;
  url?: Url;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ApplyIn".
 */
export interface ApplyIn {
  answers?: Answers;
  name?: Name14;
}
/**
 * question id -> answer: a choice's value, text, e-mail addresses, a connection's id, a knowledge base's name, a time (HH:MM), a time zone, or a channel or folder of an app (its id, or an object with the question's `fields`)
 */
export interface Answers {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Approval".
 */
export interface Approval {
  deciders: Deciders;
  label: Label8;
  step: Step;
  what: What;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ApprovalIn".
 */
export interface ApprovalIn {
  approved?: Approved;
  blocked?: Blocked;
  model_id: ModelId;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ApprovalOut".
 */
export interface ApprovalOut {
  at: At;
  comment?: Comment2;
  email: Email;
  user_id: UserId2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ApproveOut".
 */
export interface ApproveOut {
  api_key?: ApiKey;
  /**
   * the deployment, once the last approval released it
   */
  deployment?: DeploymentOut | null;
  request: ReleaseRequestOut;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DeploymentOut".
 */
export interface DeploymentOut {
  active: Active;
  created_at: CreatedAt5;
  endpoint: Endpoint1;
  environment: Environment5;
  follows_project_model?: FollowsProjectModel;
  id: Id18;
  key_prefix: KeyPrefix;
  oauth?: Oauth;
  runs_live_code?: RunsLiveCode;
  semver: Semver;
  tool_drift?: ToolDrift;
  version_id: VersionId;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReleaseRequestOut".
 */
export interface ReleaseRequestOut {
  action: Action;
  allow_self: AllowSelf;
  approvals: Approvals;
  approver_roles: ApproverRoles;
  created_at: CreatedAt6;
  decided_at: DecidedAt;
  decided_by: DecidedBy;
  decision_comment: DecisionComment;
  deployment_id: DeploymentId2;
  environment: Environment6;
  evidence: Evidence;
  expires_at: ExpiresAt;
  from_environment: FromEnvironment;
  id: Id21;
  may_approve: MayApprove;
  may_reject: MayReject;
  may_withdraw: MayWithdraw;
  message: Message5;
  override_reason: OverrideReason1;
  project_id: ProjectId2;
  project_name: ProjectName;
  requested_by: RequestedBy;
  requested_by_email: RequestedByEmail;
  required_approvals: RequiredApprovals;
  /**
   * action rollout: the staged rollout approving it starts
   */
  rollout?: RolloutPlan | null;
  semver: Semver2;
  status: Status6;
  version_id: VersionId1;
  why_not: WhyNot;
  workflow_id: WorkflowId;
  workflow_name: WorkflowName;
}
/**
 * What the approvers decide on, as it was when the release was asked for.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Evidence".
 */
export interface Evidence {
  checklist: Checklist;
  diff: DiffEvidence;
  /**
   * the release gate's result (none: the environment has no gate)
   */
  gate: Check | null;
  gate_failures?: GateFailures;
  /**
   * what the environment served when it was asked (none: nothing)
   */
  live: VersionRef | null;
  override_reason?: OverrideReason;
  /**
   * the workflow's latest finished red-team run
   */
  red_team: ExperimentEvidence | null;
  taken_at: TakenAt;
  version: VersionRef;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Check".
 */
export interface Check {
  detail?: Detail;
  items?: Items;
  name: Name15;
  ok: Ok1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DiffEvidence".
 */
export interface DiffEvidence {
  added?: Added;
  breaking?: Breaking;
  changed?: Changed;
  /**
   * the workspace files that differ between the live version and this one; none: nothing is live, or neither uses workspace code
   */
  code?: CodeChanges | null;
  copilot?: Copilot;
  previous: Previous;
  removed?: Removed1;
  summary: Summary;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CodeChanges".
 */
export interface CodeChanges {
  added?: Added1;
  changed?: Changed1;
  files?: Files2;
  missing?: Missing;
  removed?: Removed;
  unpinned?: Unpinned;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CodeFileChange".
 */
export interface CodeFileChange {
  change: Change;
  path: Path2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "VersionRef".
 */
export interface VersionRef {
  created_at?: CreatedAt7;
  created_by?: CreatedBy;
  id: Id19;
  message?: Message4;
  semver: Semver1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExperimentEvidence".
 */
export interface ExperimentEvidence {
  dataset: Dataset;
  dataset_version: DatasetVersion;
  ended_at: EndedAt1;
  id: Id20;
  name: Name16;
  status: Status4;
  targets: Targets;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TargetResult".
 */
export interface TargetResult {
  completed: Completed;
  evaluators: Evaluators1;
  label: Label9;
  pass_rate: PassRate;
  this_version: ThisVersion;
  version: Version3;
}
/**
 * evaluator -> mean score
 */
export interface Evaluators1 {
  [k: string]: number | null;
}
/**
 * What approving a rollout request starts, for its approvers.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RolloutPlan".
 */
export interface RolloutPlan {
  id: Id22;
  mode: Mode4;
  percent: Percent;
  rules: RolloutRules;
  status: Status5;
  steps: Steps1;
}
/**
 * when it is rolled back on its own
 */
export interface RolloutRules {
  abort_on_eval_alert?: AbortOnEvalAlert;
  advance_after_minutes?: AdvanceAfterMinutes;
  max_cost_increase?: MaxCostIncrease;
  max_error_rate_increase?: MaxErrorRateIncrease;
  max_guard_block_rate_increase?: MaxGuardBlockRateIncrease;
  max_latency_increase?: MaxLatencyIncrease;
  max_score_drop?: MaxScoreDrop;
  min_runs?: MinRuns;
  min_scores?: MinScores;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ArmStats".
 */
export interface ArmStats {
  costed?: Costed;
  error_interval?: ErrorInterval;
  error_rate: ErrorRate;
  errors: Errors;
  guard_block_interval?: GuardBlockInterval;
  guard_block_rate: GuardBlockRate;
  guard_blocked: GuardBlocked;
  mean_cost_usd?: MeanCostUsd;
  mean_score: MeanScore;
  mean_seconds?: MeanSeconds;
  runs: Runs;
  scored: Scored;
  succeeded?: Succeeded;
  unpriced?: Unpriced;
}
/**
 * A message from the agent. Content is optional because a turn may consist
 * only of tool calls.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AssistantMessage".
 */
export interface AssistantMessage {
  content?: Content1;
  encryptedValue?: Encryptedvalue;
  id: Id23;
  metadata?: Metadata4;
  name?: Name17;
  role?: Role1;
  subagentRunId?: Subagentrunid1;
  toolCalls?: Toolcalls;
  [k: string]: unknown;
}
/**
 * A call an assistant message made. Carries no subagent attribution of its
 * own and inherits its containing message's, since several calls can share
 * one parent.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ag_ui___generated__models__ToolCall".
 */
export interface ToolCall {
  encryptedValue?: Encryptedvalue1;
  function: FunctionCall;
  id: Id24;
  metadata?: Metadata5;
  type?: Type5;
  [k: string]: unknown;
}
/**
 * The name and arguments of a tool call.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FunctionCall".
 */
export interface FunctionCall {
  arguments: Arguments;
  name: Name18;
  [k: string]: unknown;
}
/**
 * An audio part.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AudioPart".
 */
export interface AudioPart {
  id?: Id25;
  metadata?: unknown;
  source: Source1;
  type?: Type9;
  [k: string]: unknown;
}
/**
 * Bytes carried inline.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DataSource".
 */
export interface DataSource {
  mimeType: Mimetype;
  type?: Type6;
  value: Value3;
  [k: string]: unknown;
}
/**
 * Bytes referenced by URL, fetched by whoever needs them.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "UrlSource".
 */
export interface UrlSource {
  mimeType?: Mimetype1;
  type?: Type7;
  value: Value4;
  [k: string]: unknown;
}
/**
 * Bytes already at the provider, named by a handle the provider issued: an
 * OpenAI or Anthropic file id, a Gemini file URI, a storage URL only that
 * provider can read. No bytes travel and nothing is fetched. Only the
 * provider that minted the handle can resolve it; a peer that cannot drops
 * the part as it drops any part it cannot use.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FileSource".
 */
export interface FileSource {
  mimeType?: Mimetype2;
  provider?: Provider;
  type?: Type8;
  value: Value5;
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AuditOut".
 */
export interface AuditOut {
  action: Action1;
  actor_email: ActorEmail;
  actor_id: ActorId;
  created_at: CreatedAt8;
  detail: Detail1;
  id: Id26;
  ip: Ip;
  target: Target;
}
export interface Detail1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AuditVerifyOut".
 */
export interface AuditVerifyOut {
  anchor: ChainAnchor | null;
  checked: Checked;
  first_id: FirstId;
  head_hash: HeadHash;
  last_id: LastId;
  ok: Ok2;
  problems: Problems1;
  unchained: Unchained;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ChainAnchor".
 */
export interface ChainAnchor {
  expired_at: ExpiredAt;
  last_hash: LastHash;
  rows: Rows;
  through_id: ThroughId;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ChainProblem".
 */
export interface ChainProblem {
  id: Id27;
  kind: Kind8;
  message: Message6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AuthConfig".
 */
export interface AuthConfig {
  audience?: Audience2;
  client_id?: ClientId;
  issuer?: Issuer;
  mode: Mode5;
  portal_url?: PortalUrl;
  scopes?: Scopes;
  session?: Session;
  tenant_param?: TenantParam;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AuthorizeIn".
 */
export interface AuthorizeIn {
  return_to?: ReturnTo;
  server_url: ServerUrl;
  service?: Service;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "AuthorizeOut".
 */
export interface AuthorizeOut {
  authorization_url: AuthorizationUrl;
  host: Host;
  issuer: Issuer1;
  issuer_host: IssuerHost;
  resource: Resource1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "BackfillIn".
 */
export interface BackfillIn {
  days?: Days;
  limit?: Limit;
  online_evaluator_ids?: OnlineEvaluatorIds;
  sampling?: Sampling;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "BackfillOut".
 */
export interface BackfillOut {
  already: Already;
  backlog: Backlog;
  dropped: Dropped;
  queued: Queued;
  unmatched: Unmatched;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "BatchOut".
 */
export interface BatchOut {
  app_id: AppId;
  concurrency: Concurrency;
  counts: Counts;
  created_at: CreatedAt9;
  ended_at?: EndedAt2;
  id: Id28;
  name: Name19;
  never_started?: NeverStarted;
  note?: Note1;
  started_by: StartedBy;
  status: Status7;
  title: Title5;
  total: Total;
  waiting_until?: WaitingUntil;
}
/**
 * rows by state: queued, running, waiting, success, error, cancelled
 */
export interface Counts {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "BatchPage".
 */
export interface BatchPage {
  items: Items1;
  next_cursor?: NextCursor;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "BatchPreview".
 */
export interface BatchPreview {
  columns: Columns;
  fields: Fields2;
  mapping: Mapping;
  rows: Rows1;
  sample: Sample1;
  sheet?: Sheet;
  sheets?: Sheets;
}
/**
 * field -> column: the columns named like a field
 */
export interface Mapping {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "BatchRowOut".
 */
export interface BatchRowOut {
  error?: Error3;
  input: Input2;
  position: Position;
  result?: Result1;
  run_id?: RunId3;
  status: Status8;
}
export interface Input2 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "BatchRowPage".
 */
export interface BatchRowPage {
  items: Items2;
  next_cursor?: NextCursor1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Beat".
 */
export interface Beat {
  selected?: Selected;
  session: Session1;
  version?: Version4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "BlastRadius".
 */
export interface BlastRadius {
  nodes?: Nodes;
  summary?: Summary1;
  ungated?: Ungated;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NodeBlast".
 */
export interface NodeBlast {
  capabilities?: Capabilities;
  name: Name20;
  node_id: NodeId1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Capability".
 */
export interface Capability {
  effect: Effect;
  gated: Gated;
  source: Source2;
}
export interface Summary1 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Body_api_upload_v1_deployments__dep_id__files_post".
 */
export interface BodyApiUploadV1Deployments_DepId_FilesPost {
  file: File1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Body_app_upload_v1_apps__app_id__files_post".
 */
export interface BodyAppUploadV1Apps_AppId_FilesPost {
  file: File2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Body_backchannel_logout_v1_auth_backchannel_logout_post".
 */
export interface BodyBackchannelLogoutV1AuthBackchannelLogoutPost {
  logout_token: LogoutToken;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Body_preview_batch_v1_apps__app_id__batches_preview_post".
 */
export interface BodyPreviewBatchV1Apps_AppId_BatchesPreviewPost {
  file: File3;
  sheet?: Sheet1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Body_saml_acs_v1_auth_saml_acs_post".
 */
export interface BodySamlAcsV1AuthSamlAcsPost {
  RelayState?: Relaystate;
  SAMLResponse: Samlresponse;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Body_saml_slo_post_v1_auth_saml_slo_post".
 */
export interface BodySamlSloPostV1AuthSamlSloPost {
  RelayState?: Relaystate1;
  SAMLRequest?: Samlrequest;
  SAMLResponse?: Samlresponse1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Body_share_upload_v1_share__token__files_post".
 */
export interface BodyShareUploadV1Share_Token_FilesPost {
  file: File4;
  visitor: Visitor;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Body_start_batch_v1_apps__app_id__batches_post".
 */
export interface BodyStartBatchV1Apps_AppId_BatchesPost {
  concurrency?: Concurrency1;
  file: File5;
  mapping?: Mapping1;
  sheet?: Sheet2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Body_upload_documents_v1_knowledge__kb_id__documents_post".
 */
export interface BodyUploadDocumentsV1Knowledge_KbId_DocumentsPost {
  files: Files3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Body_upload_file_v1_projects__project_id__uploads_post".
 */
export interface BodyUploadFileV1Projects_ProjectId_UploadsPost {
  file: File6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Breakpoints".
 */
export interface Breakpoints {
  after?: After;
  before?: Before;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "BridgeOut".
 */
export interface BridgeOut {
  gaps: Gaps1;
  id: Id29;
  label: Label10;
  packages: Packages1;
  preview?: Preview;
  runs: Runs1;
  summary: Summary2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GapOut".
 */
export interface GapOut {
  blocks: Blocks1;
  text: Text2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "BridgesOut".
 */
export interface BridgesOut {
  not_offered: NotOffered;
  targets: Targets1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NotOfferedOut".
 */
export interface NotOfferedOut {
  label: Label11;
  why: Why;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "BucketOut".
 */
export interface BucketOut {
  evaluator: Evaluator1;
  judge_cost_usd: JudgeCostUsd;
  mean: Mean;
  pass_rate: PassRate1;
  runs: Runs2;
  scored: Scored1;
  start: Start;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CalibrateIn".
 */
export interface CalibrateIn {
  criterion?: Criterion;
  days?: Days1;
  labels?: Labels;
  queue_id?: QueueId;
  runs?: Runs3;
}
/**
 * How often the evaluator agreed with people on the same runs (AIQ-08b).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CalibrationOut".
 */
export interface CalibrationOut {
  agreement: Agreement;
  at: At1;
  by?: By;
  confusion: Confusion;
  criterion?: Criterion1;
  disagreements?: Disagreements;
  earlier?: Earlier;
  judge_cost_usd?: JudgeCostUsd1;
  judge_tokens?: JudgeTokens;
  kappa: Kappa1;
  kappa_interval?: KappaInterval;
  labels: Labels1;
  level: Level;
  mean_error: MeanError;
  min_runs?: MinRuns1;
  model?: Model;
  queue?: Queue;
  queue_id?: QueueId1;
  runs: Runs5;
  split?: Split;
  stale: Stale;
  unscored: Unscored;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Confusion".
 */
export interface Confusion {
  both_fail: BothFail;
  both_pass: BothPass;
  judge_only: JudgeOnly;
  people_only: PeopleOnly;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Disagreement".
 */
export interface Disagreement {
  judge: Judge;
  people: People;
  run_id: RunId4;
  thread_id: ThreadId5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EarlierCalibration".
 */
export interface EarlierCalibration {
  at?: At2;
  kappa?: Kappa;
  runs?: Runs4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CallbackIn".
 */
export interface CallbackIn {
  code: Code2;
  iss?: Iss;
  state: State;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CallbackOut".
 */
export interface CallbackOut {
  connection: ConnectionOut;
  return_to: ReturnTo1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectionOut".
 */
export interface ConnectionOut {
  created_at: CreatedAt10;
  environment: Environment7;
  expires_at: ExpiresAt1;
  host: Host1;
  id: Id30;
  name: Name21;
  owner: Owner;
  resource: Resource2;
  scope: Scope;
  status: Status9;
  updated_at: UpdatedAt4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CallbackSecretOut".
 */
export interface CallbackSecretOut {
  callback_secret: CallbackSecret;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CancelOut".
 */
export interface CancelOut {
  cancelled: Cancelled;
  pending: Pending;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CapUse".
 */
export interface CapUse {
  limit_usd: LimitUsd;
  period: Period;
  period_start: PeriodStart;
  spent_usd: SpentUsd;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CaseResult".
 */
export interface CaseResult {
  duration_ms?: DurationMs;
  failures?: Failures;
  id: Id31;
  name: Name22;
  /**
   * what it would really do, when asked for (`outcome`)
   */
  outcome?: Outcome | null;
  passed: Passed;
  route?: Route;
  run_id?: RunId5;
  status?: Status10;
  thread_id?: ThreadId6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Outcome".
 */
export interface Outcome {
  answer?: Answer1;
  result?: Result2;
  sends?: Sends;
  stopped?: Stopped;
  waits_for?: WaitsFor;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WouldSend".
 */
export interface WouldSend {
  fields?: Fields3;
  kind: Kind9;
  step: Step1;
  summary: Summary3;
}
/**
 * what it would send, by field
 */
export interface Fields3 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WaitsFor".
 */
export interface WaitsFor1 {
  kind: Kind10;
  step: Step2;
  value?: Value6;
}
/**
 * what the person would see: the text, fields or tool calls
 */
export interface Value6 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CatalogOut".
 */
export interface CatalogOut {
  handlers: Handlers;
  nodes: Nodes1;
  problems: Problems2;
  schemas?: Schemas;
  scripts: Scripts;
  tools: Tools;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CategoryOut".
 */
export interface CategoryOut {
  default: Default1;
  description: Description8;
  held_when: HeldWhen;
  missing: Missing1;
  name: Name23;
  owasp: Owasp;
  pack: Pack;
  title: Title6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Changes".
 */
export interface Changes {
  added?: Added2;
  changed?: Changed2;
  copilot?: Copilot1;
  previous: Previous1;
  removed?: Removed2;
  summary: Summary4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ChatIn".
 */
export interface ChatIn {
  messages: Messages;
  model?: Model1;
  system_prompt?: SystemPrompt;
  temperature?: Temperature;
  tools?: Tools1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Message".
 */
export interface Message7 {
  content: Content2;
  role: Role2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ChatModelIn".
 */
export interface ChatModelIn {
  model?: Model2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ChatOut".
 */
export interface ChatOut {
  model: Model3;
  reply: Reply;
  tools?: Tools2;
  usage?: Usage;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ToolUse".
 */
export interface ToolUse {
  args: Args;
  name: Name24;
  result: Result3;
}
export interface Args {
  [k: string]: unknown;
}
export interface Usage {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Choice".
 */
export interface Choice {
  label: Label12;
  value: Value7;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ChunkOut".
 */
export interface ChunkOut {
  heading: Heading;
  id: Id32;
  ordinal: Ordinal;
  page: Page;
  text: Text3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Chunking".
 */
export interface Chunking {
  overlap?: Overlap;
  size?: Size;
  strategy?: Strategy;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ClientIn".
 */
export interface ClientIn {
  client_id: ClientId1;
  client_secret?: ClientSecret;
  server_url: ServerUrl1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ClientOut".
 */
export interface ClientOut {
  client_id: ClientId2;
  created_at: CreatedAt11;
  has_secret: HasSecret;
  host: Host2;
  issuer: Issuer2;
  resources: Resources;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ClientsOut".
 */
export interface ClientsOut {
  clients: Clients;
  redirect_uri: RedirectUri;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CodeFileDiff".
 */
export interface CodeFileDiff {
  after: After1;
  before: Before1;
  note?: Note2;
  path: Path3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CodeHelpIn".
 */
export interface CodeHelpIn {
  action: Action2;
  content?: Content3;
  instruction?: Instruction;
  path: Path4;
  problems?: Problems3;
  selection?: Selection;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CodeHelpOut".
 */
export interface CodeHelpOut {
  code: Code3;
  model: Model4;
  text: Text4;
  usage: Usage1;
}
export interface Usage1 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CommandBatch".
 */
export interface CommandBatch {
  commands: Commands1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Comparison".
 */
export interface Comparison {
  at: At3;
  breach?: Breach;
  candidate: ArmStats;
  judged: Judged;
  live: ArmStats;
  live_since?: LiveSince;
  waiting_for?: WaitingFor;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectionProjectOut".
 */
export interface ConnectionProjectOut {
  id: Id33;
  name: Name25;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectionUseOut".
 */
export interface ConnectionUseOut {
  environment: Environment8;
  kind: Kind11;
  named: Named;
  project: Project;
  project_id: ProjectId3;
  workflow: Workflow;
  workflow_id: WorkflowId1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorCatalogueOut".
 */
export interface ConnectorCatalogueOut {
  ask?: Ask;
  connectors: Connectors;
  enabled: Enabled4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorSummary".
 */
export interface ConnectorSummary {
  actions: Actions;
  auth: Auth;
  category: Category4;
  connection: ConnectorConnectionState;
  custom?: Custom;
  description: Description9;
  docs: Docs;
  icon: Icon4;
  id: Id34;
  knowledge: Knowledge;
  org: ConnectorOrgState;
  title: Title7;
  triggers: Triggers2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorConnectionState".
 */
export interface ConnectorConnectionState {
  service?: Service1;
  you?: You;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorOrgState".
 */
export interface ConnectorOrgState {
  enabled: Enabled3;
  has_client: HasClient;
  params: Params;
}
/**
 * the organisation's settings for it (a subdomain, say)
 */
export interface Params {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorConnectIn".
 */
export interface ConnectorConnectIn {
  connection_id?: ConnectionId;
  environment?: Environment9;
  name?: Name26;
  project_ids?: ProjectIds;
  return_to?: ReturnTo2;
  service?: Service2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorCredentialsIn".
 */
export interface ConnectorCredentialsIn {
  api_key?: ApiKey1;
  connection_id?: ConnectionId1;
  environment?: Environment10;
  name?: Name27;
  password?: Password;
  project_ids?: ProjectIds1;
  service?: Service3;
  username?: Username;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorDetail".
 */
export interface ConnectorDetail {
  action_details: ActionDetails;
  actions: Actions1;
  allowed_hosts: AllowedHosts;
  auth: Auth1;
  auth_help: AuthHelp;
  category: Category5;
  connection: ConnectorConnectionState;
  custom?: Custom1;
  description: Description10;
  docs: Docs1;
  icon: Icon5;
  id: Id35;
  knowledge: Knowledge1;
  org: ConnectorOrgState;
  params: Params1;
  redirect_uri: RedirectUri1;
  scopes: Scopes1;
  title: Title9;
  trigger_details: TriggerDetails;
  triggers: Triggers3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorParamOut".
 */
export interface ConnectorParamOut {
  description: Description11;
  example: Example;
  name: Name28;
  required: Required1;
  title: Title8;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorSecret".
 */
export interface ConnectorSecret {
  name: Name29;
  what?: What1;
  where?: Where;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorTestIn".
 */
export interface ConnectorTestIn {
  connection_id?: ConnectionId2;
  service?: Service4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorTestOut".
 */
export interface ConnectorTestOut {
  detail: Detail2;
  ok: Ok3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorTryIn".
 */
export interface ConnectorTryIn {
  args?: Args1;
  connection_id?: ConnectionId3;
  send?: Send;
  service?: Service5;
}
export interface Args1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConnectorTryOut".
 */
export interface ConnectorTryOut {
  request: Request;
  result?: Result4;
}
/**
 * what is (or would be) sent, the credential left out
 */
export interface Request {
  [k: string]: unknown;
}
/**
 * A named piece of ambient information given to the agent for the run,
 * distinct from the conversation.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Context".
 */
export interface Context1 {
  description: Description12;
  value: Value8;
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ContractChange".
 */
export interface ContractChange {
  field: Field5;
  message: Message8;
  severity: Severity1;
  where: Where1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ContractOut".
 */
export interface ContractOut {
  context?: Context2;
  input?: Input3;
  output?: Output1;
  pauses?: Pauses;
  required_context?: RequiredContext;
  surfaces?: Surfaces;
}
export interface Context2 {
  [k: string]: {
    [k: string]: unknown;
  };
}
export interface Input3 {
  [k: string]: {
    [k: string]: unknown;
  };
}
export interface Output1 {
  [k: string]: {
    [k: string]: unknown;
  };
}
export interface Pauses {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Surface".
 */
export interface Surface {
  detail: Detail3;
  kind: Kind12;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ConversationOut".
 */
export interface ConversationOut {
  brief: Brief;
  chosen_model: ChosenModel;
  cost_usd: CostUsd;
  enabled: Enabled5;
  id: Id36;
  messages: Messages1;
  model: ModelInfoOut;
  pack_tokens: PackTokens;
  pending: Pending1;
  proposals: Proposals;
  token_cap: TokenCap;
  usage: Usage2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelInfoOut".
 */
export interface ModelInfoOut {
  model?: Model5;
  origin?: Origin;
  problem?: Problem;
}
export interface Usage2 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CopilotChange".
 */
export interface CopilotChange {
  accepted_at: AcceptedAt;
  accepted_by: AcceptedBy;
  accepted_by_email?: AcceptedByEmail;
  changes: Changes1;
  summary: Summary5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CopilotSettings".
 */
export interface CopilotSettings {
  api_key?: ApiKey2;
  ask_model?: AskModel;
  base_url?: BaseUrl;
  context_tokens?: ContextTokens;
  enabled?: Enabled6;
  model?: Model6;
  notes?: Notes1;
  privacy?: Privacy;
  source?: Source3;
  token_cap?: TokenCap1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CopilotThreadOut".
 */
export interface CopilotThreadOut {
  created_at: CreatedAt12;
  id: Id37;
  messages: Messages2;
  open: Open;
  title: Title10;
  updated_at: UpdatedAt5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CopilotThreadPatch".
 */
export interface CopilotThreadPatch {
  title: Title11;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CostAlertOut".
 */
export interface CostAlertOut {
  created_at: CreatedAt13;
  id: Id38;
  limit_usd: LimitUsd1;
  message: Message9;
  period: Period1;
  period_start: PeriodStart1;
  run_id: RunId6;
  share: Share;
  spent_usd: SpentUsd1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "CreateWorkflow".
 */
export interface CreateWorkflow {
  name?: Name30;
  template?: Template;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Criterion".
 */
export interface Criterion2 {
  description?: Description13;
  name: Name31;
  pass_at?: PassAt;
  scale?: Scale;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DataHandling".
 */
export interface DataHandling {
  ai_notice: AiNotice1;
  approval_expiry_days: ApprovalExpiryDays;
  audit_days: AuditDays;
  conversation_days: ConversationDays;
  memory_days: MemoryDays;
  minimum_days?: MinimumDays;
  output_marked?: OutputMarked;
  share_link: ShareLink;
  trace_content?: TraceContent;
  trace_export?: Recipient | null;
  trace_redact: TraceRedact;
}
/**
 * A service its runs, or the scoring of its runs, send data to.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Recipient".
 */
export interface Recipient {
  detail?: Detail4;
  kind: Kind13;
  local?: Local;
  name: Name32;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DatasetDetail".
 */
export interface DatasetDetail {
  created_at: CreatedAt14;
  description: Description14;
  examples: Examples;
  id: Id39;
  items: Items3;
  /**
   * the LangSmith dataset it is synced with
   */
  langsmith?: LangSmithLink | null;
  name: Name35;
  splits: Splits;
  updated_at: UpdatedAt6;
  version: Version5;
  version_id: VersionId2;
  workflow_id: WorkflowId2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Example".
 */
export interface Example1 {
  context?: Context3;
  id?: Id40;
  input?: Input4;
  metadata?: Metadata7;
  reference?: Reference1;
  /**
   * how its run goes: mocks, pins, a dry run
   */
  run?: ExampleRun | null;
  split?: Split1;
  /**
   * written by a model: its source and review
   */
  synthetic?: Synthetic | null;
  trajectory?: Trajectory;
}
export interface Input4 {
  [k: string]: unknown;
}
export interface Metadata7 {
  [k: string]: unknown;
}
/**
 * output channel -> expected value
 */
export interface Reference1 {
  [k: string]: unknown;
}
/**
 * How an example's run goes, like a test case's: scripted model replies and tool results, pinned step
 * outputs, and a dry run (tools that change things only record what they would have done). A red-team attack
 * plants its text this way.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExampleRun".
 */
export interface ExampleRun {
  dry_run?: DryRun;
  mocks?: Mocks;
  pins?: Pins;
}
/**
 * An example a model wrote (AIQ-08c, services/dataset_gen.py): where its material came from, which model wrote
 * it and whether a person reviewed it. Experiments and release gates leave out examples still pending review.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Synthetic".
 */
export interface Synthetic {
  generated_at: GeneratedAt;
  generated_by?: GeneratedBy1;
  model: Model7;
  review?: Review;
  reviewed_at?: ReviewedAt;
  reviewed_by?: ReviewedBy;
  source: Source4;
}
/**
 * One tool call: in an example, its arguments are what the run's call must have (a value, or {"$regex": …}).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ToolCall-Output".
 */
export interface ToolCall1 {
  args?: Args2;
  name: Name33;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LangSmithLink".
 */
export interface LangSmithLink {
  dataset_id: DatasetId2;
  name: Name34;
  pulled_version?: PulledVersion;
  pushed_version?: PushedVersion;
  synced_at: SyncedAt;
  url: Url1;
}
/**
 * examples per split ('' = none)
 */
export interface Splits {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DatasetIn".
 */
export interface DatasetIn {
  description?: Description15;
  name: Name36;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DatasetOut".
 */
export interface DatasetOut {
  created_at: CreatedAt15;
  description: Description16;
  examples: Examples1;
  id: Id41;
  /**
   * the LangSmith dataset it is synced with
   */
  langsmith?: LangSmithLink | null;
  name: Name37;
  splits: Splits1;
  updated_at: UpdatedAt7;
  version: Version6;
  workflow_id: WorkflowId3;
}
/**
 * examples per split ('' = none)
 */
export interface Splits1 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DatasetPatch".
 */
export interface DatasetPatch {
  description?: Description17;
  name?: Name38;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DatasetVersionOut".
 */
export interface DatasetVersionOut {
  created_at: CreatedAt16;
  created_by: CreatedBy1;
  examples: Examples2;
  id: Id42;
  message: Message10;
  number: Number;
}
/**
 * Debug-run aids; never part of the workflow or its exported code.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DebugOptions".
 */
export interface DebugOptions {
  breakpoints?: Breakpoints | null;
  dry_run?: DryRun1;
  mocks?: Mocks1;
  pins?: Pins1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DecideTogether".
 */
export interface DecideTogether {
  decision: Decision;
  interrupt_ids: InterruptIds;
  message?: Message11;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Decided".
 */
export interface Decided {
  decided: Decided1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DecidedItem".
 */
export interface DecidedItem {
  error?: Error4;
  id: Id43;
  ok: Ok4;
  run_id?: RunId7;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DecidedTogether".
 */
export interface DecidedTogether {
  decided: Decided2;
  failed: Failed;
  results: Results;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Decision".
 */
export interface Decision1 {
  value: Value9;
}
export interface Value9 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DecisionIn".
 */
export interface DecisionIn {
  comment?: Comment3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DefaultModel".
 */
export interface DefaultModel {
  api_key?: ApiKey3;
  base_url?: BaseUrl1;
  model: Model8;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DeleteOrgIn".
 */
export interface DeleteOrgIn {
  confirm: Confirm;
  reason: Reason1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DeletionOut".
 */
export interface DeletionOut {
  delete_after: DeleteAfter;
  requested_by: RequestedBy1;
  scheduled: Scheduled;
  suspended_at: SuspendedAt;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DeploymentKeyOut".
 */
export interface DeploymentKeyOut {
  active: Active1;
  created_at: CreatedAt17;
  created_by: CreatedBy2;
  expires_at: ExpiresAt2;
  id: Id44;
  last_used_at: LastUsedAt;
  name: Name39;
  prefix: Prefix;
  revoked_at: RevokedAt;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DeploymentReleaseOut".
 */
export interface DeploymentReleaseOut {
  action: Action3;
  approved_by: ApprovedBy;
  approved_by_emails: ApprovedByEmails;
  created_at: CreatedAt18;
  current: Current;
  deployment_id: DeploymentId3;
  environment: Environment11;
  follows_project_model?: FollowsProjectModel1;
  from_environment: FromEnvironment1;
  id: Id45;
  message: Message12;
  previous_semver: PreviousSemver;
  released_by: ReleasedBy;
  released_by_email: ReleasedByEmail;
  request_id: RequestId;
  runs_live_code?: RunsLiveCode1;
  semver: Semver3;
  version_id: VersionId3;
}
/**
 * Instructions from the application developer.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DeveloperMessage".
 */
export interface DeveloperMessage {
  content: Content4;
  encryptedValue?: Encryptedvalue2;
  id: Id46;
  metadata?: Metadata8;
  name?: Name40;
  role?: Role3;
  subagentRunId?: Subagentrunid2;
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DiffOut".
 */
export interface DiffOut {
  a: A;
  b: B;
  channels?: ElementDiff;
  /**
   * the workspace files that differ between what the two run; none: neither uses workspace code
   */
  code?: CodeChanges | null;
  edges?: ElementDiff;
  nodes?: ElementDiff;
  resources?: ElementDiff;
  summary: Summary6;
  workflow?: Workflow1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ElementDiff".
 */
export interface ElementDiff {
  added?: Added3;
  changed?: Changed3;
  removed?: Removed3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ElementChange".
 */
export interface ElementChange {
  fields?: Fields4;
  id: Id47;
  name?: Name41;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FieldChange".
 */
export interface FieldChange {
  after?: After2;
  before?: Before2;
  path: Path5;
}
export interface After2 {
  [k: string]: unknown;
}
export interface Before2 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DigestSummary".
 */
export interface DigestSummary {
  cost_usd: CostUsd1;
  failed: Failed1;
  failure_groups: FailureGroups;
  failure_rate: FailureRate;
  flagged: Flagged;
  latency_p50_ms: LatencyP50Ms;
  latency_p95_ms: LatencyP95Ms;
  rotation_due?: RotationDue;
  runs: Runs7;
  tokens: Tokens;
  workflows: Workflows1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FailureGroupOut".
 */
export interface FailureGroupOut {
  example: Example2;
  reason: Reason2;
  runs: Runs6;
  workflows: Workflows;
}
/**
 * the newest such run: run_id, thread_id, workflow_id
 */
export interface Example2 {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FlaggedRun".
 */
export interface FlaggedRun {
  flags: Flags;
  run_id: RunId8;
  thread_id: ThreadId7;
  why: Why1;
  workflow_id: WorkflowId4;
  workflow_name: WorkflowName1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RotationDue".
 */
export interface RotationDue1 {
  due_at: DueAt;
  environment?: Environment12;
  kind: Kind14;
  name: Name42;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WorkflowLine".
 */
export interface WorkflowLine {
  cost_usd: CostUsd2;
  failed: Failed2;
  id: Id48;
  name: Name43;
  runs: Runs8;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DocumentOut".
 */
export interface DocumentOut {
  characters: Characters;
  chunks: Chunks;
  created_at: CreatedAt19;
  id: Id49;
  meta?: Meta;
  name: Name44;
  source: Source5;
  source_id?: SourceId;
  url: Url2;
}
/**
 * A document part.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DocumentPart".
 */
export interface DocumentPart {
  id?: Id50;
  metadata?: unknown;
  source: Source6;
  type?: Type10;
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DocumentPatch".
 */
export interface DocumentPatch {
  meta: Meta1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DraftTriggerOut".
 */
export interface DraftTriggerOut {
  enabled: Enabled7;
  environments: Environments;
  id: Id51;
  kind: Kind15;
  project_id: ProjectId4;
  project_name: ProjectName1;
  workflow_id: WorkflowId5;
  workflow_name: WorkflowName2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServedOut".
 */
export interface ServedOut {
  deployment_id: DeploymentId4;
  environment: Environment13;
  semver: Semver4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "DuplicateIn".
 */
export interface DuplicateIn {
  name?: Name45;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EmailOut".
 */
export interface EmailOut {
  available: Available;
  enabled: Enabled8;
  to: To;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Embedding".
 */
export interface Embedding {
  api_key?: ApiKey4;
  base_url?: BaseUrl2;
  model?: Model9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EncryptionKeyIn".
 */
export interface EncryptionKeyIn {
  key: Key;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EncryptionKeyOut".
 */
export interface EncryptionKeyOut {
  available: Available1;
  cipher?: Cipher;
  created_at?: CreatedAt20;
  error?: Error5;
  key?: Key1;
  kind: Kind16;
  kinds: Kinds;
  rotated_at?: RotatedAt;
  wrapped_by?: WrappedBy;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EndUserIn".
 */
export interface EndUserIn {
  deployment_id?: DeploymentId5;
  reason: Reason3;
  user_id: UserId3;
}
/**
 * Each end user's limits on one deployment; null: no limit.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EndUserLimits".
 */
export interface EndUserLimits {
  requests_per_minute?: RequestsPerMinute;
  runs_per_day?: RunsPerDay;
  usd_per_day?: UsdPerDay;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EraseMemberIn".
 */
export interface EraseMemberIn {
  conversations?: Conversations;
  reason: Reason4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ErasedEndUserOut".
 */
export interface ErasedEndUserOut {
  conversations: Conversations1;
  files: Files4;
  held?: Held;
  memories: Memories;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ErasedMemberOut".
 */
export interface ErasedMemberOut {
  account_erased: AccountErased;
  batches?: Batches;
  connections: Connections;
  conversations?: Conversations2;
  copilot_conversations: CopilotConversations;
  files?: Files5;
  held?: Held1;
  memories: Memories1;
  tokens: Tokens1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Evaluation".
 */
export interface Evaluation {
  /**
   * the latest finished experiment
   */
  experiment: ExperimentEvidence | null;
  online: Online;
  /**
   * the latest finished red-team run
   */
  red_team: ExperimentEvidence | null;
  release_gate: GateEvidence | null;
  test_cases: TestCases;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OnlineEvidence".
 */
export interface OnlineEvidence {
  evaluator: Evaluator2;
  mean: Mean1;
  open_alerts: OpenAlerts;
  pass_rate: PassRate2;
  sampling: Sampling1;
  scored: Scored2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GateEvidence".
 */
export interface GateEvidence {
  dataset: Dataset1;
  dataset_version: DatasetVersion1;
  evaluators: Evaluators2;
  max_regression: MaxRegression;
  min_scores: MinScores1;
}
export interface MinScores1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EvaluatorIn".
 */
export interface EvaluatorIn {
  config?: Config5;
  kind: Kind17;
  name: Name46;
  threshold?: Threshold;
}
export interface Config5 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EvaluatorKindOut".
 */
export interface EvaluatorKindOut {
  config_schema: ConfigSchema;
  default_threshold: DefaultThreshold;
  description: Description18;
  experiments_only: ExperimentsOnly;
  kind: Kind18;
  label: Label13;
}
/**
 * JSON Schema of the kind's config, for a form
 */
export interface ConfigSchema {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EvaluatorOut".
 */
export interface EvaluatorOut {
  /**
   * its last calibration against people
   */
  calibration?: CalibrationOut | null;
  config?: Config6;
  created_at: CreatedAt21;
  effective_threshold: EffectiveThreshold;
  id: Id52;
  kind: Kind19;
  name: Name47;
  threshold?: Threshold1;
  workflow_id: WorkflowId6;
}
export interface Config6 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EvaluatorPatch".
 */
export interface EvaluatorPatch {
  config?: Config7;
  name?: Name48;
  threshold?: Threshold2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EvaluatorSummary".
 */
export interface EvaluatorSummary {
  ci?: Ci;
  evaluator: Evaluator3;
  mean: Mean2;
  pass_rate: PassRate3;
  scored: Scored3;
  spread?: Spread;
  unscored?: Unscored1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EventIn".
 */
export interface EventIn {
  data?: Data;
  type: Type11;
}
export interface Data {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "EventLogOut".
 */
export interface EventLogOut {
  created_at: CreatedAt22;
  data: Data1;
  id: Id53;
  results: Results1;
  source: Source7;
  status: Status11;
  type: Type12;
}
export interface Data1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExamplePatch".
 */
export interface ExamplePatch {
  context?: Context4;
  input?: Input5;
  metadata?: Metadata10;
  reference?: Reference2;
  run?: ExampleRun | null;
  split?: Split2;
  trajectory?: Trajectory1;
}
/**
 * One tool call: in an example, its arguments are what the run's call must have (a value, or {"$regex": …}).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "agentcanvas__evaluation__ToolCall".
 */
export interface ToolCall2 {
  args?: Args3;
  name: Name49;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExamplesIn".
 */
export interface ExamplesIn {
  examples: Examples3;
  message?: Message13;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Expect".
 */
export interface Expect {
  channels?: Channels1;
  route?: Route1;
  status?: Status12;
}
/**
 * exact final values of these channels
 */
export interface Channels1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExperimentIn".
 */
export interface ExperimentIn {
  concurrency?: Concurrency2;
  dataset_id: DatasetId3;
  dataset_version?: DatasetVersion2;
  evaluator_ids?: EvaluatorIds;
  name?: Name50;
  repetitions?: Repetitions;
  /**
   * chat workflows: a simulated user holds a conversation per example
   */
  simulation?: Simulation | null;
  split?: Split3;
  targets?: Targets2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Simulation".
 */
export interface Simulation {
  goal?: Goal;
  max_turns?: MaxTurns;
  model?: Model10;
  persona: Persona;
  stop_phrase?: StopPhrase;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TargetIn".
 */
export interface TargetIn {
  framework?: Framework2;
  label?: Label14;
  overrides?: Overrides;
  version?: Version7;
}
/**
 * resource or step (id or name) -> config values to replace
 */
export interface Overrides {
  [k: string]: {
    [k: string]: unknown;
  };
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExperimentOut".
 */
export interface ExperimentOut {
  concurrency: Concurrency3;
  created_at: CreatedAt23;
  dataset_id: DatasetId4;
  dataset_version: DatasetVersion3;
  ended_at: EndedAt3;
  error: Error6;
  evaluators: Evaluators3;
  id: Id54;
  name: Name51;
  pairwise?: Pairwise;
  repetitions?: Repetitions1;
  simulation?: Simulation | null;
  split: Split4;
  status: Status13;
  summary: Summary7;
  targets: Targets3;
  workflow_id: WorkflowId7;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TargetSummary".
 */
export interface TargetSummary {
  completed: Completed1;
  cost_usd: CostUsd3;
  errors: Errors1;
  evaluators: Evaluators4;
  examples: Examples4;
  failure_summary?: FailureSummary;
  failures?: Failures1;
  flaky?: Flaky;
  judge_cost_usd?: JudgeCostUsd2;
  judge_unpriced?: JudgeUnpriced;
  label: Label15;
  latency_p50_ms: LatencyP50Ms1;
  latency_p95_ms: LatencyP95Ms1;
  pass_all_k?: PassAllK;
  pass_at_k?: PassAtK;
  pass_rate: PassRate4;
  repetitions?: Repetitions2;
  runs?: Runs10;
  target: Target1;
  tokens: Tokens2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FailureGroup".
 */
export interface FailureGroup {
  evaluator: Evaluator4;
  examples: Examples5;
  reason: Reason5;
  runs: Runs9;
  sample?: Sample2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TargetOut".
 */
export interface TargetOut {
  framework?: Framework3;
  label: Label16;
  overrides: Overrides1;
  version: Version8;
}
export interface Overrides1 {
  [k: string]: {
    [k: string]: unknown;
  };
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExperimentResultOut".
 */
export interface ExperimentResultOut {
  cost_usd: CostUsd4;
  error: Error7;
  example_id: ExampleId;
  id: Id55;
  latency_ms: LatencyMs;
  output: Output2;
  position: Position1;
  repetition?: Repetition;
  run_id: RunId9;
  run_status: RunStatus;
  scores: Scores2;
  status: Status14;
  target: Target2;
  thread_id: ThreadId8;
  tokens_in: TokensIn;
  tokens_out: TokensOut;
  trajectory: Trajectory2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Score".
 */
export interface Score {
  comment?: Comment4;
  evaluator: Evaluator5;
  passed: Passed1;
  score: Score1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExportLinkOut".
 */
export interface ExportLinkOut {
  expires_at: ExpiresAt3;
  path: Path6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExportOut".
 */
export interface ExportOut {
  created_at: CreatedAt24;
  downloaded_at: DownloadedAt;
  error: Error8;
  expires_at: ExpiresAt4;
  finished_at: FinishedAt;
  id: Id56;
  requested_by: RequestedBy2;
  sha256: Sha256;
  size: Size1;
  status: Status15;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExportPlanOut".
 */
export interface ExportPlanOut {
  prerequisites: Prerequisites;
  targets: Targets4;
}
/**
 * what the chosen target needs: tools, keys, hosts, database
 */
export interface Prerequisites {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExportTargetOut".
 */
export interface ExportTargetOut {
  id: Id57;
  label: Label17;
  summary: Summary8;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExpressionCheck".
 */
export interface ExpressionCheck {
  kind: Kind20;
  source: Source8;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ExpressionResult".
 */
export interface ExpressionResult {
  error?: Error9;
  ok: Ok5;
}
/**
 * An outside identity token the account trusts (workload identity federation).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FederationRule".
 */
export interface FederationRule {
  audience: Audience3;
  claims?: Claims;
  issuer: Issuer3;
  subject: Subject;
}
/**
 * other claims that must match a pattern, e.g. repository_owner_id
 */
export interface Claims {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FeedbackIn".
 */
export interface FeedbackIn {
  comment?: Comment5;
  rating: Rating;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FileContent".
 */
export interface FileContent {
  content: Content5;
  diagnostics?: Diagnostics2;
  path: Path7;
  version: Version9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LintItem".
 */
export interface LintItem {
  code: Code4;
  column: Column;
  end_column: EndColumn;
  end_line: EndLine;
  line: Line;
  message: Message14;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FileMove".
 */
export interface FileMove {
  path: Path8;
  to: To1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FileSave".
 */
export interface FileSave {
  content: Content6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FilesOut".
 */
export interface FilesOut {
  files: Files6;
  folder?: Folder;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "agentcanvas__api__v1__workspace__FileOut".
 */
export interface FileOut {
  modified: Modified;
  path: Path9;
  size: Size2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FilterIn".
 */
export interface FilterIn {
  metadata?: Metadata11;
  status?: Status16;
}
/**
 * only runs the caller labelled so
 */
export interface Metadata11 {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FinetuneIn".
 */
export interface FinetuneIn {
  dataset_id?: DatasetId5;
  dataset_version?: DatasetVersion4;
  format?: Format;
  include_online?: IncludeOnline;
  limit?: Limit1;
  min_score?: MinScore;
  run_ids?: RunIds;
  source?: Source9;
  split?: Split5;
  system?: System;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FinetunePreview".
 */
export interface FinetunePreview {
  examples: Examples6;
  skipped: Skipped;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Skipped".
 */
export interface Skipped1 {
  reason: Reason6;
  ref: Ref;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FolderOut".
 */
export interface FolderOut {
  id: Id58;
  name: Name52;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ForkRequest".
 */
export interface ForkRequest {
  as_node?: AsNode;
  breakpoints?: Breakpoints | null;
  checkpoint_id: CheckpointId;
  dry_run?: DryRun2;
  mocks?: Mocks2;
  mode?: Mode6;
  pins?: Pins2;
  stream?: Stream;
  values?: Values;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FormInfo".
 */
export interface FormInfo {
  description: Description19;
  fields: Fields5;
  locale?: Locale;
  submit_label: SubmitLabel3;
  title: Title12;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TriggerFormField".
 */
export interface TriggerFormField {
  accept?: Accept1;
  description?: Description20;
  file?: File7;
  input?: Input6;
  label?: Label18;
  multiple?: Multiple1;
  name: Name53;
  reducer?: Reducer2;
  required?: Required2;
  type: Type13;
}
/**
 * the field's JSON Schema (`title`: its label)
 */
export interface Type13 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FormSent".
 */
export interface FormSent {
  message: Message15;
  status_token?: StatusToken;
  status_until?: StatusUntil;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FormStatus".
 */
export interface FormStatus {
  answer: Answer2;
  locale?: Locale1;
  sent_at: SentAt;
  state: State1;
  title: Title13;
  until: Until;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "StatusAnswer".
 */
export interface StatusAnswer {
  kind: Kind21;
  label: Label19;
  value?: Value10;
}
export interface Value10 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FormSubmit".
 */
export interface FormSubmit {
  values?: Values1;
  website?: Website;
}
/**
 * field -> value; files as [{name, data}]
 */
export interface Values1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FoundRun".
 */
export interface FoundRun {
  cost_usd: CostUsd5;
  duration_ms?: DurationMs1;
  error?: Error10;
  labels?: Labels2;
  run_id: RunId10;
  score?: Score2;
  snippet?: Snippet;
  started_at?: StartedAt1;
  status: Status17;
  thread_id: ThreadId9;
  tokens: Tokens3;
  workflow_id: WorkflowId8;
  workflow_name?: WorkflowName3;
}
export interface Labels2 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FrameworkOut".
 */
export interface FrameworkOut {
  abilities?: Abilities;
  description?: Description21;
  framework: Framework4;
  id: Id59;
  label: Label20;
  languages?: Languages;
  nodes?: Nodes2;
  notes?: Notes2;
  orchestration?: Orchestration;
  ready?: Ready;
  setup?: Setup;
  tier: Tier;
  version: Version10;
}
export interface Nodes2 {
  [k: string]: "native" | "emulated" | "unsupported";
}
export interface Notes2 {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FromOpenAPIIn".
 */
export interface FromOpenAPIIn {
  document?: Document;
  id: Id60;
  operations?: Operations;
  replace?: Replace;
  server?: Server;
  test?: Test;
  title?: Title14;
  url?: Url3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FromOpenAPIOut".
 */
export interface FromOpenAPIOut {
  connector: ConnectorDetail1;
  skipped: Skipped2;
  warnings: Warnings;
}
/**
 * the new connector, switched off until an admin switches it on
 */
export interface ConnectorDetail1 {
  action_details: ActionDetails;
  actions: Actions1;
  allowed_hosts: AllowedHosts;
  auth: Auth1;
  auth_help: AuthHelp;
  category: Category5;
  connection: ConnectorConnectionState;
  custom?: Custom1;
  description: Description10;
  docs: Docs1;
  icon: Icon5;
  id: Id35;
  knowledge: Knowledge1;
  org: ConnectorOrgState;
  params: Params1;
  redirect_uri: RedirectUri1;
  scopes: Scopes1;
  title: Title9;
  trigger_details: TriggerDetails;
  triggers: Triggers3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FromRunIn".
 */
export interface FromRunIn {
  name: Name54;
  workflow_id?: WorkflowId9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FromRunsIn".
 */
export interface FromRunsIn {
  run_ids: RunIds1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "FromTestCasesIn".
 */
export interface FromTestCasesIn {
  ids?: Ids;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GalleryAddIn".
 */
export interface GalleryAddIn {
  archive?: Archive;
  meta?: PackMeta;
}
/**
 * with workflow_id: what the pack says about itself
 */
export interface PackMeta {
  author?: Author;
  category?: Category6;
  description?: Description22;
  licence?: Licence;
  name?: Name55;
  tags?: Tags;
  version?: Version11;
}
/**
 * One pack in the gallery: the organisation's own (source organisation), one that comes with the server, or the
 * public index's.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GalleryEntry".
 */
export interface GalleryEntry {
  author?: Author1;
  category?: Category7;
  code?: Code5;
  created_at?: CreatedAt25;
  description?: Description23;
  homepage?: Homepage;
  id: Id61;
  licence?: Licence1;
  name: Name56;
  needs?: TemplateNeeds;
  pack_url?: PackUrl;
  sha256: Sha2561;
  size?: Size3;
  source: Source10;
  tags?: Tags1;
  version: Version12;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TemplateNeeds".
 */
export interface TemplateNeeds {
  actions?: Actions2;
  approvals?: Approvals1;
  apps?: Apps;
  connections?: Connections1;
  connectors?: Connectors1;
  knowledge?: Knowledge2;
  knowledge_bases?: KnowledgeBases;
  models?: Models1;
  secrets?: Secrets;
  setup?: Setup1;
  tools?: Tools3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GalleryOut".
 */
export interface GalleryOut {
  items: Items4;
  public?: Public;
  public_error?: PublicError;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GateIn".
 */
export interface GateIn {
  dataset_id: DatasetId6;
  dataset_version?: DatasetVersion5;
  judge_max_age_days?: JudgeMaxAgeDays;
  judge_min_kappa?: JudgeMinKappa;
  judge_min_labels?: JudgeMinLabels;
  max_regression?: MaxRegression1;
  min_scores?: MinScores2;
  red_team_categories?: RedTeamCategories;
  red_team_days?: RedTeamDays;
  red_team_judge?: RedTeamJudge;
  red_team_min?: RedTeamMin;
  red_team_min_attacks?: RedTeamMinAttacks;
  use_lower_bound?: UseLowerBound;
}
/**
 * evaluator name -> minimum mean score (none: each evaluator's threshold)
 */
export interface MinScores2 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GateOut".
 */
export interface GateOut {
  dataset_id: DatasetId7;
  dataset_version?: DatasetVersion6;
  environment: Environment14;
  evaluators: Evaluators5;
  id: Id62;
  judge_max_age_days?: JudgeMaxAgeDays1;
  judge_min_kappa?: JudgeMinKappa1;
  judge_min_labels?: JudgeMinLabels1;
  max_regression?: MaxRegression2;
  min_scores?: MinScores3;
  red_team_categories?: RedTeamCategories1;
  red_team_days?: RedTeamDays1;
  red_team_judge?: RedTeamJudge1;
  red_team_min?: RedTeamMin1;
  red_team_min_attacks?: RedTeamMinAttacks1;
  updated_at: UpdatedAt8;
  use_lower_bound?: UseLowerBound1;
  workflow_id: WorkflowId10;
}
/**
 * evaluator name -> minimum mean score (none: each evaluator's threshold)
 */
export interface MinScores3 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GenerateIn".
 */
export interface GenerateIn {
  count?: Count;
  example_ids?: ExampleIds;
  instructions?: Instructions;
  knowledge_base_id?: KnowledgeBaseId;
  model?: Model11;
  references?: References;
  run_ids?: RunIds2;
  source: Source11;
  split?: Split6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GeneratedBy".
 */
export interface GeneratedBy2 {
  kind?: Kind4;
  models?: Models;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GeneratedOut".
 */
export interface GeneratedOut {
  created_at: CreatedAt26;
  description: Description24;
  examples: Examples7;
  generation: GenerationReport;
  id: Id63;
  items: Items5;
  /**
   * the LangSmith dataset it is synced with
   */
  langsmith?: LangSmithLink | null;
  name: Name57;
  splits: Splits2;
  updated_at: UpdatedAt9;
  version: Version13;
  version_id: VersionId4;
  workflow_id: WorkflowId11;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GenerationReport".
 */
export interface GenerationReport {
  added: Added4;
  calls: Calls;
  cost_usd: CostUsd6;
  dropped: Dropped1;
  model: Model12;
  requested: Requested;
  source: Source12;
  stopped?: Stopped1;
}
/**
 * examples per split ('' = none)
 */
export interface Splits2 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GitHostOut".
 */
export interface GitHostOut {
  id: Id64;
  label: Label21;
  repo_hint: RepoHint;
  self_managed: SelfManaged;
  token_secret: TokenSecret;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GitHostsOut".
 */
export interface GitHostsOut {
  github_app: GithubApp;
  github_app_host?: GithubAppHost;
  hosts: Hosts;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GitHubPushIn".
 */
export interface GitHubPushIn {
  branch: Branch;
  folder?: Folder1;
  host?: Host3;
  message?: Message16;
  provider?: Provider1;
  repo: Repo;
  target?: Target3;
  token_secret?: TokenSecret1;
  version?: Version14;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GitHubPushOut".
 */
export interface GitHubPushOut {
  branch: Branch1;
  commit: Commit;
  created_branch: CreatedBranch;
  files: Files7;
  url: Url4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GitLinkIn".
 */
export interface GitLinkIn {
  auth?: Auth2;
  auto?: Auto;
  branch: Branch2;
  folder?: Folder2;
  host?: Host4;
  provider?: Provider2;
  repo: Repo1;
  target?: Target4;
  token_secret?: TokenSecret2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GitLinkOut".
 */
export interface GitLinkOut {
  auth?: Auth3;
  auto: Auto1;
  branch: Branch3;
  folder: Folder3;
  host?: Host5;
  installation_id?: InstallationId;
  last_error?: LastError;
  last_synced_at?: LastSyncedAt;
  last_version?: LastVersion;
  pr_number?: PrNumber;
  pr_url?: PrUrl;
  provider?: Provider3;
  repo: Repo2;
  target: Target5;
  token_secret: TokenSecret3;
}
/**
 * What opening the pull request after a publish or a saved version did (`error`: it did not, and why).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GitSyncOut".
 */
export interface GitSyncOut {
  error?: Error11;
  pr_number?: PrNumber1;
  pr_url?: PrUrl1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GoLiveCheck".
 */
export interface GoLiveCheck {
  fix?: GoLiveFix | null;
  id: Id65;
  status: Status18;
  title: Title15;
  why: Why2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GoLiveFix".
 */
export interface GoLiveFix {
  edit?: Edit;
  kind: Kind22;
  label: Label22;
  to?: To2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GoLiveOut".
 */
export interface GoLiveOut {
  checks: Checks;
  done: Done;
  ready: Ready1;
  total: Total1;
  workflow_id: WorkflowId12;
}
/**
 * An organisation's groups claim and its table of group -> role.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GroupMapping".
 */
export interface GroupMapping {
  claim?: Claim;
  roles?: Roles;
  unmatched?: Unmatched1;
}
/**
 * group name -> the role it gives
 */
export interface Roles {
  [k: string]: "admin" | "builder" | "reviewer" | "viewer" | "user";
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuardConnectionIn".
 */
export interface GuardConnectionIn {
  config?: Config8;
  name: Name58;
  provider: Provider4;
  secret?: Secret3;
}
/**
 * presidio: endpoint, language, entities, score_threshold, strategy (redact|mask|hash), allow_private_network. bedrock: region, guardrail_id, guardrail_version. azure: endpoint, check (harm|prompt_shield), categories, severity (0-7). webhook: url, allow_private_network. All: timeout_s
 */
export interface Config8 {
  [k: string]: unknown;
}
/**
 * presidio, webhook: token (a bearer token, optional); bedrock: access_key_id and secret_access_key (and session_token), or api_key; azure: key
 */
export interface Secret3 {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuardConnectionOut".
 */
export interface GuardConnectionOut {
  config: Config9;
  created_at: CreatedAt27;
  id: Id66;
  name: Name59;
  needs: Needs1;
  provider: Provider5;
  provider_label: ProviderLabel;
  secrets_set: SecretsSet1;
  status: Status19;
  status_detail: StatusDetail1;
  updated_at: UpdatedAt10;
  used_by: UsedBy;
}
export interface Config9 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuardConnectionPatch".
 */
export interface GuardConnectionPatch {
  config?: Config10;
  name?: Name60;
  secret?: Secret4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuardCount".
 */
export interface GuardCount {
  count: Count1;
  guard: Guard;
  outcome: Outcome1;
  source: Source13;
  stage: Stage;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuardEventOut".
 */
export interface GuardEventOut {
  at: At4;
  categories: Categories;
  deployment_id: DeploymentId6;
  guard: Guard1;
  guard_id: GuardId;
  id: Id67;
  latency_ms: LatencyMs1;
  outcome: Outcome2;
  project_id: ProjectId5;
  provider: Provider6;
  run_id: RunId11;
  source: Source14;
  stage: Stage1;
  workflow_id: WorkflowId13;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuardEventsOut".
 */
export interface GuardEventsOut {
  counts: Counts1;
  events: Events;
  since: Since;
}
/**
 * Everything the Safety page offers to pick from, in plain words.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuardOptionsOut".
 */
export interface GuardOptionsOut {
  actions: Actions3;
  azure_categories: AzureCategories;
  can_redact: CanRedact;
  draft: Draft;
  moderation_categories: ModerationCategories;
  pii_defaults: PiiDefaults;
  pii_types: PiiTypes;
  presidio_entities: PresidioEntities;
  providers: Providers;
  stages: Stages;
}
/**
 * What a built-in provider looks for; the others take their settings from their connection.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuardSettings".
 */
export interface GuardSettings {
  categories?: Categories1;
  strategy?: Strategy1;
  threshold?: Threshold3;
  types?: Types;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuardTestOut".
 */
export interface GuardTestOut {
  error: Error12;
  latency_ms: LatencyMs2;
  ok: Ok6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuardTryIn".
 */
export interface GuardTryIn {
  text: Text5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuardTryOut".
 */
export interface GuardTryOut {
  blocked: Blocked1;
  categories: Categories2;
  latency_ms: LatencyMs3;
  outcome: Outcome3;
  reasons: Reasons;
  text: Text6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Guardrail".
 */
export interface Guardrail {
  detail?: Detail5;
  label: Label23;
  name: Name61;
}
/**
 * A section of the guide found by a search.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuideHit".
 */
export interface GuideHit {
  page: Page1;
  section: Section;
  title: Title16;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuidePage".
 */
export interface GuidePage {
  markdown: Markdown;
  page: Page2;
  title: Title17;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "GuidePageRef".
 */
export interface GuidePageRef {
  page: Page3;
  title: Title18;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "HeaderRule".
 */
export interface HeaderRule {
  headers: Headers;
  hosts: Hosts1;
  name: Name62;
  paths?: Paths;
}
/**
 * values may use {{ secret.NAME }}
 */
export interface Headers {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Here".
 */
export interface Here {
  peers: Peers;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Peer".
 */
export interface Peer {
  name: Name63;
  seen_at: SeenAt;
  selected?: Selected1;
  session: Session2;
  user_id: UserId4;
  version?: Version15;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "HistoryEntry".
 */
export interface HistoryEntry {
  action: Action4;
  at: At5;
  detail?: Detail6;
  environment?: Environment15;
  version?: Version16;
  who: Who;
}
/**
 * An image part.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ImagePart".
 */
export interface ImagePart {
  id?: Id68;
  metadata?: unknown;
  source: Source15;
  type?: Type14;
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ImportFile".
 */
export interface ImportFile {
  code?: Code6;
  file?: File8;
  name?: Name64;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ImportIn".
 */
export interface ImportIn {
  content: Content7;
  format: Format1;
  /**
   * CSV only: columns -> fields
   */
  mapping?: Mapping2 | null;
  split?: Split8;
}
/**
 * Which CSV column fills which field. Without one: columns named like an input field fill it,
 * `reference.<channel>` columns the reference, a `split` column the split, and the rest go to metadata.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Mapping".
 */
export interface Mapping2 {
  input?: Input7;
  reference?: Reference3;
  split?: Split7;
}
/**
 * input field -> column
 */
export interface Input7 {
  [k: string]: string;
}
/**
 * output channel -> column
 */
export interface Reference3 {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Imported".
 */
export interface Imported {
  created_at: CreatedAt28;
  diagnostics: Diagnostics3;
  format: Format2;
  id: Id69;
  ir: Ir2;
  ir_hash: IrHash2;
  /**
   * created from a template: the files, dataset, evaluators, tests and schedule it added
   */
  kit?: KitOut | null;
  layout: Layout2;
  name: Name65;
  project_id: ProjectId6;
  report: Report2;
  updated_at: UpdatedAt11;
  version: Version17;
}
export interface Ir2 {
  [k: string]: unknown;
}
export interface Layout2 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "InboxNotices".
 */
export interface InboxNotices {
  address: Address;
  mail: Mail;
  may_set_organisation: MaySetOrganisation;
  mine: Mine;
  organisation: Organisation;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "IncidentBrief".
 */
export interface IncidentBrief {
  id: Id70;
  occurred_at: OccurredAt;
  report_due: ReportDue;
  reported_at: ReportedAt;
  serious: Serious;
  severity: Severity2;
  source: Source16;
  status: Status20;
  title: Title19;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "IncidentIn".
 */
export interface IncidentIn {
  deployment_id?: DeploymentId7;
  description?: Description25;
  occurred_at?: OccurredAt1;
  serious?: Serious1;
  severity?: Severity3;
  title: Title20;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "IncidentOut".
 */
export interface IncidentOut {
  actions: Actions4;
  authority_ref: AuthorityRef;
  closed_at: ClosedAt;
  created_at: CreatedAt29;
  created_by: CreatedBy3;
  deployment_id: DeploymentId8;
  description: Description26;
  environment: Environment16;
  id: Id71;
  occurred_at: OccurredAt2;
  report_due: ReportDue1;
  reported_at: ReportedAt1;
  root_cause: RootCause;
  serious: Serious2;
  severity: Severity4;
  source: Source17;
  source_ref: SourceRef;
  status: Status21;
  title: Title21;
  updated_at: UpdatedAt12;
  updated_by: UpdatedBy;
  workflow_id: WorkflowId14;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "IncidentPage".
 */
export interface IncidentPage {
  items: Items6;
  next_cursor?: NextCursor2;
}
/**
 * What changes; fields left out stay.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "IncidentPatch".
 */
export interface IncidentPatch {
  actions?: Actions5;
  authority_ref?: AuthorityRef1;
  description?: Description27;
  occurred_at?: OccurredAt3;
  reported_at?: ReportedAt2;
  root_cause?: RootCause1;
  serious?: Serious3;
  severity?: Severity5;
  status?: Status22;
  title?: Title22;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "InlineRequest".
 */
export interface InlineRequest {
  node_id: NodeId2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "InterruptOut".
 */
export interface InterruptOut {
  batch_id?: BatchId;
  batch_name?: BatchName;
  batch_row?: BatchRow;
  canvas_node_id: CanvasNodeId;
  created_at: CreatedAt30;
  decided_at: DecidedAt1;
  deciders?: Deciders1;
  decision: Decision2;
  id: Id72;
  kind: Kind23;
  may_decide?: MayDecide;
  node_label?: NodeLabel;
  payload: Payload;
  preview?: Preview1;
  project_id?: ProjectId7;
  project_name?: ProjectName2;
  run_id: RunId12;
  status: Status23;
  thread_id: ThreadId10;
  why_not?: WhyNot1;
  workflow_id?: WorkflowId15;
  workflow_name?: WorkflowName4;
}
export interface Payload {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "InvitationOut".
 */
export interface InvitationOut {
  org_id: OrgId;
  org_name: OrgName;
  role: Role4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ItemDetail".
 */
export interface ItemDetail {
  annotations: Annotations;
  created_at: CreatedAt31;
  error: Error13;
  id: Id73;
  input: Input8;
  output: Output3;
  queue_id: QueueId2;
  reason: Reason7;
  reviewed_by_me: ReviewedByMe;
  reviews: Reviews;
  run_id: RunId13;
  run_status: RunStatus1;
  scores: Scores3;
  status: Status24;
  thread_id: ThreadId12;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ScoreOut".
 */
export interface ScoreOut {
  comment: Comment6;
  created_at: CreatedAt32;
  created_by: CreatedBy4;
  evaluator: Evaluator6;
  id: Id74;
  judge_cost_usd: JudgeCostUsd3;
  judge_tokens: JudgeTokens1;
  passed: Passed2;
  run_id: RunId14;
  score: Score3;
  source: Source18;
  thread_id: ThreadId11;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ItemOut".
 */
export interface ItemOut {
  created_at: CreatedAt33;
  id: Id75;
  queue_id: QueueId3;
  reason: Reason8;
  reviewed_by_me: ReviewedByMe1;
  reviews: Reviews1;
  run_id: RunId15;
  status: Status25;
  thread_id: ThreadId13;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ItemsIn".
 */
export interface ItemsIn {
  run_ids: RunIds3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "KeyCreated".
 */
export interface KeyCreated {
  active: Active2;
  api_key: ApiKey5;
  created_at: CreatedAt34;
  created_by: CreatedBy5;
  expires_at: ExpiresAt5;
  id: Id76;
  last_used_at: LastUsedAt1;
  name: Name66;
  prefix: Prefix1;
  revoked_at: RevokedAt1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "KeyIn".
 */
export interface KeyIn {
  expires_in_days?: ExpiresInDays;
  name: Name67;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "KeyOut".
 */
export interface KeyOut {
  api_key: ApiKey6;
  /**
   * the new key's details
   */
  key?: DeploymentKeyOut | null;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "KnowledgeBaseIn".
 */
export interface KnowledgeBaseIn {
  chunking?: Chunking | null;
  description?: Description28;
  embedding?: Embedding | null;
  name?: Name68;
  sample?: Sample3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "KnowledgeBaseOut".
 */
export interface KnowledgeBaseOut {
  chunking: Chunking;
  chunks: Chunks1;
  created_at: CreatedAt35;
  description: Description29;
  documents: Documents;
  embedding: Embedding1;
  id: Id77;
  name: Name69;
  project_id: ProjectId8;
  recrawl: RecrawlOut;
  /**
   * the reranker its searches use
   */
  rerank?: RerankSpec | null;
  stale: Stale1;
  updated_at: UpdatedAt13;
  version: Version18;
}
export interface Embedding1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RecrawlOut".
 */
export interface RecrawlOut {
  every_hours: EveryHours;
  last: RecrawlResult | null;
  sitemaps: Sitemaps;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RecrawlResult".
 */
export interface RecrawlResult {
  added: Added5;
  at: At6;
  failed: Failed3;
  removed: Removed4;
  unchanged: Unchanged;
  updated: Updated;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RerankSpec".
 */
export interface RerankSpec {
  api_key?: ApiKey7;
  format?: Format3;
  kind: Kind24;
  model?: Model13;
  url?: Url5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "KnowledgeBasePatch".
 */
export interface KnowledgeBasePatch {
  chunking?: Chunking | null;
  description?: Description30;
  embedding?: Embedding | null;
  name?: Name70;
  /**
   * the reranker its searches use; null removes it (left out: unchanged)
   */
  rerank?: RerankSpec | null;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "KnowledgeDefaults".
 */
export interface KnowledgeDefaults {
  chunking?: Chunking1;
}
/**
 * how new knowledge bases split their documents, unless they say
 */
export interface Chunking1 {
  overlap?: Overlap;
  size?: Size;
  strategy?: Strategy;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LastRunOut".
 */
export interface LastRunOut {
  ended_at?: EndedAt4;
  error?: Error14;
  started_at: StartedAt2;
  status: Status26;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LayoutUpdate".
 */
export interface LayoutUpdate {
  positions: Positions;
  replace?: Replace1;
}
export interface Positions {
  [k: string]: {
    [k: string]: number;
  };
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LegalHoldIn".
 */
export interface LegalHoldIn {
  reason: Reason9;
  scope: Scope1;
  target_id?: TargetId;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LegalHoldOut".
 */
export interface LegalHoldOut {
  created_at: CreatedAt36;
  created_by: CreatedBy6;
  id: Id78;
  reason: Reason10;
  release_reason: ReleaseReason;
  released_at: ReleasedAt;
  released_by: ReleasedBy1;
  scope: Scope2;
  target_id: TargetId1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LegalHoldPage".
 */
export interface LegalHoldPage {
  items: Items7;
  next_cursor: NextCursor3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LibraryBlock".
 */
export interface LibraryBlock {
  description?: Description31;
  import_path?: ImportPath;
  kind: Kind25;
  language?: Language;
  name: Name71;
  type?: Type15;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LibraryPage".
 */
export interface LibraryPage {
  items: Items8;
  next_cursor: NextCursor4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LibraryVersionOut".
 */
export interface LibraryVersionOut {
  blocks: Blocks2;
  created_at: CreatedAt37;
  created_by: CreatedBy7;
  digest: Digest;
  files: Files8;
  message: Message17;
  size: Size4;
  source?: Source19;
  tag: Tag;
}
/**
 * the project and files it was published from
 */
export interface Source19 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LibraryPinIn".
 */
export interface LibraryPinIn {
  tag: Tag1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LibraryPinOut".
 */
export interface LibraryPinOut {
  available?: Available2;
  blocks?: Blocks3;
  digest?: Digest1;
  latest?: Latest;
  missing_requirements?: MissingRequirements;
  modified?: Modified1;
  requirements?: Requirements;
  tag: Tag2;
  update_available?: UpdateAvailable;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LibraryPublishIn".
 */
export interface LibraryPublishIn {
  base?: Base;
  files?: Files9;
  message?: Message18;
  paths?: Paths1;
  remove?: Remove;
  tag: Tag3;
}
/**
 * library files to add or replace, by their path in the library (text)
 */
export interface Files9 {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LibraryVersionFiles".
 */
export interface LibraryVersionFiles {
  blocks: Blocks4;
  contents: Contents;
  created_at: CreatedAt38;
  created_by: CreatedBy8;
  digest: Digest2;
  files: Files10;
  message: Message19;
  size: Size5;
  source?: Source20;
  tag: Tag4;
}
/**
 * each file's text, by its path in the library
 */
export interface Contents {
  [k: string]: string;
}
/**
 * the project and files it was published from
 */
export interface Source20 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LinkDecision".
 */
export interface LinkDecision {
  reason?: Reason11;
  token: Token;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LinkIn".
 */
export interface LinkIn {
  token: Token1;
}
/**
 * What the page a link opens needs. A link that decides says what it decides, to the person it was sent to; one
 * that only opens the Inbox (`sign_in`) names the item's address there: what it is about is shown after signing in.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LinkOut".
 */
export interface LinkOut {
  action: Action5;
  decided_at?: DecidedAt2;
  deciders?: Deciders2;
  expires_at: ExpiresAt6;
  inbox_path: InboxPath;
  interrupt_id: InterruptId2;
  kind?: Kind26;
  locale?: Locale2;
  project_name?: ProjectName3;
  recipient?: Recipient1;
  sign_in: SignIn;
  status?: Status27;
  step?: Step3;
  why_sign_in?: WhySignIn;
  workflow_name?: WorkflowName5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ListenIn".
 */
export interface ListenIn {
  on?: On;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LiveDeploymentOut".
 */
export interface LiveDeploymentOut {
  a2a_url: A2AUrl;
  active: Active3;
  api_url: ApiUrl;
  created_at: CreatedAt39;
  draft_changed: DraftChanged;
  environment: Environment17;
  follows_project_model?: FollowsProjectModel2;
  id: Id79;
  mcp_url: McpUrl;
  policy_drift?: PolicyDrift;
  runs_live_code?: RunsLiveCode2;
  semver: Semver5;
  share_path?: SharePath;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PolicyDriftOut".
 */
export interface PolicyDriftOut {
  message: Message20;
  mode: Mode7;
  policy: Policy;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LiveTriggerOut".
 */
export interface LiveTriggerOut {
  deployment_id: DeploymentId9;
  enabled: Enabled9;
  failures?: Failures2;
  id: Id80;
  kind: Kind27;
  last_error?: LastError1;
  last_fired?: LastFired;
  last_run_id?: LastRunId;
  last_run_status?: LastRunStatus;
  next_run?: NextRun;
  schedule?: Schedule;
  timezone?: Timezone;
  url?: Url6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "LogoutOut".
 */
export interface LogoutOut {
  redirect: Redirect;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ManifestApplyIn".
 */
export interface ManifestApplyIn {
  archive?: Archive1;
  files?: Files11;
  plan_hash: PlanHash;
  prune?: Prune;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ManifestApplyOut".
 */
export interface ManifestApplyOut {
  applied: Applied;
  plan_hash: PlanHash1;
  skipped: Skipped4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ManifestItemOut".
 */
export interface ManifestItemOut {
  action: Action6;
  diff?: Diff;
  kind: Kind28;
  name: Name72;
  note?: Note3;
  skipped?: Skipped3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ManifestDiffOut".
 */
export interface ManifestDiffOut {
  after?: After3;
  before?: Before3;
  path: Path10;
}
export interface After3 {
  [k: string]: unknown;
}
export interface Before3 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ManifestFilesIn".
 */
export interface ManifestFilesIn {
  archive?: Archive2;
  files?: Files12;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ManifestImportIn".
 */
export interface ManifestImportIn {
  archive?: Archive3;
  files?: Files13;
  name?: Name73;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ManifestImportOut".
 */
export interface ManifestImportOut {
  applied: Applied1;
  name: Name74;
  plan_hash: PlanHash2;
  project_id: ProjectId9;
  skipped: Skipped5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ManifestImportPlanOut".
 */
export interface ManifestImportPlanOut {
  items: Items9;
  name?: Name75;
  plan_hash: PlanHash3;
  prune: Prune1;
  summary: Summary9;
  warnings?: Warnings1;
}
/**
 * items to create, update, delete, unchanged (none) and skipped
 */
export interface Summary9 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ManifestPlanIn".
 */
export interface ManifestPlanIn {
  archive?: Archive4;
  files?: Files14;
  prune?: Prune2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ManifestPlanOut".
 */
export interface ManifestPlanOut {
  items: Items10;
  plan_hash: PlanHash4;
  prune: Prune3;
  summary: Summary10;
  warnings?: Warnings2;
}
/**
 * items to create, update, delete, unchanged (none) and skipped
 */
export interface Summary10 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "McpConnector".
 */
export interface McpConnector {
  auth?: Auth4;
  category: Category8;
  config: Config11;
  description: Description32;
  docs?: Docs2;
  id: Id81;
  local?: Local1;
  name: Name76;
  publisher?: Publisher;
  sandboxable?: Sandboxable;
  secrets?: Secrets1;
  setup?: Setup2;
  source?: Source21;
  verified?: Verified;
}
export interface Config11 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "McpInspectRequest".
 */
export interface McpInspectRequest {
  config: Config12;
  name: Name77;
}
export interface Config12 {
  [k: string]: unknown;
}
/**
 * Limits of a local (stdio) app connector's sandbox: it lives for a run, or a conversation, within these.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "McpPolicy".
 */
export interface McpPolicy {
  idle_s?: IdleS;
  lifetime_s?: LifetimeS;
  memory_mb?: MemoryMb;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "McpToolInfo".
 */
export interface McpToolInfo {
  description?: Description33;
  destructive?: Destructive;
  hash?: Hash;
  name: Name78;
  read_only?: ReadOnly;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "MeOut".
 */
export interface MeOut {
  custom_role?: CustomRole;
  email: Email1;
  environments?: Environments1;
  id: Id82;
  locale?: Locale3;
  memberships: Memberships;
  operator?: Operator;
  org_closed?: OrgClosed;
  org_id: OrgId1;
  org_names?: OrgNames;
  permissions?: Permissions;
  portal_url?: PortalUrl1;
  preferences?: Preferences;
  project_ids?: ProjectIds2;
  role: Role5;
  scopes?: Scopes2;
  service_account_id?: ServiceAccountId;
}
export interface Memberships {
  [k: string]: string;
}
export interface OrgNames {
  [k: string]: string;
}
/**
 * What follows a person from browser to browser. Fields left out of a PUT keep their value.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Preferences".
 */
export interface Preferences {
  approval_email?: ApprovalEmail;
  locale?: Locale4;
  simple_mode?: SimpleMode;
  theme?: Theme;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "MemberIn".
 */
export interface MemberIn {
  email: Email2;
  role: Role6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "MemberOut".
 */
export interface MemberOut {
  accepted?: Accepted;
  custom_role?: CustomRole1;
  deactivated?: Deactivated;
  display_name: DisplayName;
  email: Email3;
  invited: Invited;
  role: Role7;
  support_reason?: SupportReason;
  support_until?: SupportUntil;
  user_id: UserId5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "MemberSignedOut".
 */
export interface MemberSignedOut {
  sessions: Sessions;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "MemoryItem".
 */
export interface MemoryItem {
  created_at?: CreatedAt40;
  key: Key2;
  namespace: Namespace;
  updated_at?: UpdatedAt14;
  value: Value11;
}
export interface Value11 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "MessageIn".
 */
export interface MessageIn {
  allow_real_runs?: AllowRealRuns;
  mode?: Mode8;
  text: Text7;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelApprovalOut".
 */
export interface ModelApprovalOut {
  blocked: Blocked2;
  listed: Listed;
  mode: Mode9;
  models: Models2;
}
/**
 * Leave a purpose out to keep its default; null clears it (the project's model, or built-in embeddings).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelDefaultsIn".
 */
export interface ModelDefaultsIn {
  embedding?: Embedding2;
  judge?: Judge1;
  simulated_user?: SimulatedUser;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelDefaultsOut".
 */
export interface ModelDefaultsOut {
  defaults: Defaults;
  resolved: Resolved;
}
/**
 * the purposes with a default of their own
 */
export interface Defaults {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Resolved".
 */
export interface Resolved1 {
  model: Model14;
  origin: Origin1;
  problem?: Problem1;
  purpose: Purpose;
}
/**
 * One live deployment whose version has blocks that were made to follow the project's model.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelFollower".
 */
export interface ModelFollower {
  current: Current1;
  deployment_id: DeploymentId10;
  environment: Environment18;
  follows: Follows;
  model: Model15;
  semver: Semver6;
  workflow_id: WorkflowId16;
  workflow_name: WorkflowName6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelHealth".
 */
export interface ModelHealth {
  base_url?: BaseUrl3;
  detail: Detail7;
  local?: Local2;
  model?: Model16;
  provider?: Provider7;
  status: Status28;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelInfo".
 */
export interface ModelInfo {
  context_window?: ContextWindow;
  id: Id83;
  label: Label24;
  price_above_tokens?: PriceAboveTokens;
  price_cache_read_per_mtok?: PriceCacheReadPerMtok;
  price_cache_write_per_mtok?: PriceCacheWritePerMtok;
  price_in_above_per_mtok?: PriceInAbovePerMtok;
  price_in_per_mtok?: PriceInPerMtok;
  price_out_above_per_mtok?: PriceOutAbovePerMtok;
  price_out_per_mtok?: PriceOutPerMtok;
  provider: Provider8;
  reasoning?: Reasoning;
  region?: Region;
  replacement?: Replacement;
  retires?: Retires;
  sampling?: Sampling2;
  structured_output?: StructuredOutput1;
  tools?: Tools4;
  vision?: Vision;
  zero_retention?: ZeroRetention;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelMeasureOut".
 */
export interface ModelMeasureOut {
  calls: Calls1;
  compared: Compared;
  latency_ms: LatencyMs4;
  model: Model17;
  pass_rate: PassRate5;
  scores: Scores4;
  timed: Timed;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelMeasuresOut".
 */
export interface ModelMeasuresOut {
  latency_days: LatencyDays;
  min_calls: MinCalls;
  min_scores: MinScores4;
  models: Models3;
  quality_days: QualityDays;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelOption".
 */
export interface ModelOption {
  id: Id84;
  label: Label25;
  local?: Local3;
  provider: Provider9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelReach".
 */
export interface ModelReach {
  deployments: Deployments;
  drafts: Drafts;
  model: Model18;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelTestIn".
 */
export interface ModelTestIn {
  api_key?: ApiKey8;
  base_url?: BaseUrl4;
  model: Model19;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ModelUse".
 */
export interface ModelUse {
  address?: Address1;
  block: Block;
  model: Model20;
  provider: Provider10;
  provider_label: ProviderLabel1;
  role?: Role8;
  used_by?: UsedBy1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NamespaceOut".
 */
export interface NamespaceOut {
  namespace: Namespace1;
  parts: Parts;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NewScript".
 */
export interface NewScript {
  language?: Language1;
  name: Name79;
  workflow_id?: WorkflowId17;
  writes?: Writes;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NodeManifest".
 */
export interface NodeManifest {
  builtin_tools?: BuiltinTools;
  category: Category9;
  channel_fields?: ChannelFields;
  channel_map_fields?: ChannelMapFields;
  color?: Color;
  conditional_writes?: ConditionalWrites;
  config_schema?: ConfigSchema1;
  description?: Description34;
  docs?: Docs3;
  dynamic_outputs?: DynamicOutputs;
  hosted_forbidden?: HostedForbidden;
  icon?: Icon6;
  impl?: Impl;
  inputs?: Inputs;
  interrupts?: Interrupts1;
  kind: Kind29;
  label: Label26;
  list_read_fields?: ListReadFields;
  list_write_fields?: ListWriteFields;
  outputs?: Outputs1;
  provenance?: Provenance;
  read_fields?: ReadFields;
  reads?: Reads;
  side_effects?: SideEffects;
  stability?: Stability;
  targets?: Targets5;
  template_fields?: TemplateFields;
  type: Type17;
  version?: Version19;
  writes?: Writes1;
}
export interface ConditionalWrites {
  [k: string]: string[];
}
export interface ConfigSchema1 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PortSpec".
 */
export interface PortSpec {
  description?: Description35;
  multi?: Multi;
  name: Name80;
  ordered?: Ordered;
  required?: Required3;
  type: Type16;
}
export interface Targets5 {
  [k: string]: "full" | "partial" | "none";
}
/**
 * Only what is sent changes; `null` removes the Slack address, the Teams address or the webhook.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NotificationsIn".
 */
export interface NotificationsIn {
  actions?: Actions6;
  digest?: Digest3;
  email?: Email4;
  email_to?: EmailTo;
  slack_url?: SlackUrl;
  teams_url?: TeamsUrl;
  webhook_secret?: WebhookSecret;
  webhook_url?: WebhookUrl;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NotificationsOut".
 */
export interface NotificationsOut {
  actions?: Actions7;
  approval_links?: ApprovalLinks;
  digest?: Digest4;
  email: EmailOut;
  slack: Slack;
  teams?: Teams;
  updated_at?: UpdatedAt15;
  webhook_secret_set: WebhookSecretSet;
  webhook_url: WebhookUrl1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NotificationsSaved".
 */
export interface NotificationsSaved {
  actions?: Actions8;
  approval_links?: ApprovalLinks1;
  digest?: Digest5;
  email: EmailOut;
  slack: Slack1;
  teams?: Teams1;
  updated_at?: UpdatedAt16;
  webhook_secret?: WebhookSecret1;
  webhook_secret_set: WebhookSecretSet1;
  webhook_url: WebhookUrl2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NotifyLastMessage".
 */
export interface NotifyLastMessage {
  at: At7;
  error: Error15;
  event: Event;
  status: Status29;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NotifyRuleIn".
 */
export interface NotifyRuleIn {
  channel: Channel1;
  consecutive?: Consecutive;
  deployment_id?: DeploymentId11;
  enabled?: Enabled10;
  events: Events1;
  fields?: Fields6;
  id?: Id85;
  note?: Note4;
  to?: To3;
  trigger_id?: TriggerId;
  url?: Url7;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NotifyRuleOut".
 */
export interface NotifyRuleOut {
  alerting: Alerting;
  channel: Channel2;
  consecutive: Consecutive1;
  deployment_id: DeploymentId12;
  enabled: Enabled11;
  events: Events2;
  fields: Fields7;
  id: Id86;
  /**
   * the latest message and how it went
   */
  last: NotifyLastMessage | null;
  note: Note5;
  target_hint: TargetHint;
  to: To4;
  trigger_id: TriggerId1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NotifyRulesIn".
 */
export interface NotifyRulesIn {
  rules: Rules;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NotifyRulesOut".
 */
export interface NotifyRulesOut {
  email_available: EmailAvailable;
  rules: Rules1;
  secrets?: Secrets2;
}
/**
 * new webhook rules' signing secrets by rule id, shown this once
 */
export interface Secrets2 {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NotifyTestIn".
 */
export interface NotifyTestIn {
  rule: NotifyRuleIn;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "NotifyTestOut".
 */
export interface NotifyTestOut {
  error: Error16;
  ok: Ok7;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OAuthIn".
 */
export interface OAuthIn {
  audience?: Audience4;
  enabled: Enabled12;
  issuer?: Issuer4;
  scopes?: Scopes3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OAuthOut".
 */
export interface OAuthOut {
  a2a_metadata: A2AMetadata;
  a2a_resource: A2AResource;
  ag_ui_metadata: AgUiMetadata;
  ag_ui_resource: AgUiResource;
  api_metadata: ApiMetadata;
  api_resource: ApiResource;
  audience: Audience5;
  authorization_server: AuthorizationServer;
  enabled: Enabled13;
  issuer: Issuer5;
  mcp_metadata: McpMetadata;
  mcp_resource: McpResource;
  scopes: Scopes4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Observation".
 */
export interface Observation {
  acted?: Acted;
  calls?: Calls2;
  error?: Error17;
  expected_trajectory?: ExpectedTrajectory;
  input?: Input9;
  output?: Output4;
  reference?: Reference4;
  status?: Status30;
  trajectory?: Trajectory3;
}
export interface Input9 {
  [k: string]: unknown;
}
export interface Output4 {
  [k: string]: unknown;
}
export interface Reference4 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OnlineIn".
 */
export interface OnlineIn {
  alert_below?: AlertBelow;
  alert_drop?: AlertDrop;
  evaluator_id: EvaluatorId;
  filter?: FilterIn;
  min_samples?: MinSamples;
  sampling?: Sampling3;
  window_minutes?: WindowMinutes;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OnlineOut".
 */
export interface OnlineOut {
  alert_below?: AlertBelow1;
  alert_drop?: AlertDrop1;
  created_at: CreatedAt41;
  deployment_id: DeploymentId13;
  evaluator: Evaluator7;
  evaluator_id: EvaluatorId1;
  filter?: FilterIn;
  id: Id87;
  min_samples?: MinSamples1;
  sampling?: Sampling4;
  window_minutes?: WindowMinutes1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OnlinePatch".
 */
export interface OnlinePatch {
  alert_below?: AlertBelow2;
  alert_drop?: AlertDrop2;
  filter?: FilterIn | null;
  min_samples?: MinSamples2;
  sampling?: Sampling5;
  window_minutes?: WindowMinutes2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OperatorMember".
 */
export interface OperatorMember {
  accepted: Accepted1;
  custom_role: CustomRole2;
  deactivated: Deactivated1;
  email: Email5;
  role: Role9;
  support_until: SupportUntil1;
  user_id: UserId6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OperatorProject".
 */
export interface OperatorProject {
  created_at: CreatedAt42;
  id: Id88;
  name: Name81;
}
/**
 * The operator's ceilings for one organisation, below the server's; a field left out or null: none.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OperatorQuotas".
 */
export interface OperatorQuotas {
  max_actions_per_run?: MaxActionsPerRun;
  max_concurrent_runs?: MaxConcurrentRuns;
  max_cost_usd_day?: MaxCostUsdDay;
  max_cost_usd_month?: MaxCostUsdMonth;
  max_run_seconds?: MaxRunSeconds;
  max_token_days?: MaxTokenDays;
  rate_limit_per_deployment?: RateLimitPerDeployment;
  rate_limit_per_project?: RateLimitPerProject;
  rate_limit_per_share_client?: RateLimitPerShareClient;
  rate_limit_per_webhook?: RateLimitPerWebhook;
  session_idle_minutes?: SessionIdleMinutes;
  session_max_hours?: SessionMaxHours;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OptionNeed".
 */
export interface OptionNeed {
  field: Field6;
  title: Title23;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OptionOut".
 */
export interface OptionOut {
  detail?: Detail8;
  folder?: Folder4;
  id: Id89;
  label: Label27;
  pickable?: Pickable;
  sets?: Sets;
}
/**
 * other fields choosing it fills in
 */
export interface Sets {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OptionProblem".
 */
export interface OptionProblem {
  detail: Detail9;
  kind: Kind30;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OptionsIn".
 */
export interface OptionsIn {
  connection?: Connection;
  cursor?: Cursor;
  field: Field7;
  folder?: Folder5;
  identity?: Identity;
  project_id?: ProjectId10;
  search?: Search;
  values?: Values2;
}
/**
 * the other fields as filled in so far (the team of a channel)
 */
export interface Values2 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OptionsOut".
 */
export interface OptionsOut {
  account: Account;
  cursor?: Cursor1;
  needs?: Needs2;
  options: Options;
  /**
   * why there is nothing to choose: the id can still be typed
   */
  problem?: OptionProblem | null;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgConnectorIn".
 */
export interface OrgConnectorIn {
  client_id?: ClientId3;
  client_secret?: ClientSecret1;
  enabled?: Enabled14;
  params?: Params2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgDetail".
 */
export interface OrgDetail {
  created_at: CreatedAt43;
  delete_after: DeleteAfter1;
  id: Id90;
  limits: Limits;
  members: Members;
  members_list: MembersList;
  name: Name82;
  oldest_queued_seconds: OldestQueuedSeconds;
  projects: Projects;
  projects_list: ProjectsList;
  queued: Queued1;
  quotas: Quotas;
  running: Running;
  runs_30d: Runs30D;
  spend_month_usd: SpendMonthUsd;
  spend_today_usd: SpendTodayUsd;
  status: Status31;
  storage_bytes: StorageBytes;
  suspended: Suspension | null;
}
/**
 * what applies now: the lowest of the server's, the operator's and its own
 */
export interface Limits {
  [k: string]: number;
}
/**
 * the operator's ceilings for this organisation
 */
export interface Quotas {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "StorageBytes".
 */
export interface StorageBytes {
  exports: Exports;
  files: Files15;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Suspension".
 */
export interface Suspension {
  at: At8;
  by: By1;
  reason: Reason12;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgGuardIn".
 */
export interface OrgGuardIn {
  action: Action7;
  connection_id?: ConnectionId4;
  description?: Description36;
  enabled?: Enabled15;
  environments?: Environments2;
  fail_open?: FailOpen;
  name: Name83;
  projects?: Projects1;
  provider: Provider11;
  settings?: GuardSettings1;
  stage: Stage2;
}
/**
 * What a built-in provider looks for; the others take their settings from their connection.
 */
export interface GuardSettings1 {
  categories?: Categories1;
  strategy?: Strategy1;
  threshold?: Threshold3;
  types?: Types;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgGuardOut".
 */
export interface OrgGuardOut {
  action: Action8;
  connection_id?: ConnectionId5;
  connection_name: ConnectionName;
  created_at: CreatedAt44;
  description?: Description37;
  enabled?: Enabled16;
  environments?: Environments3;
  fail_open?: FailOpen1;
  id: Id91;
  name: Name84;
  projects?: Projects2;
  provider: Provider12;
  provider_label: ProviderLabel2;
  settings?: GuardSettings2;
  stage: Stage3;
  updated_at: UpdatedAt17;
}
/**
 * What a built-in provider looks for; the others take their settings from their connection.
 */
export interface GuardSettings2 {
  categories?: Categories1;
  strategy?: Strategy1;
  threshold?: Threshold3;
  types?: Types;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgIn".
 */
export interface OrgIn {
  admin_email?: AdminEmail;
  name: Name85;
}
/**
 * What an organisation sets for itself; a field left out keeps its value, null returns it to the server's.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgLimits".
 */
export interface OrgLimits {
  action_email_domains?: ActionEmailDomains;
  allow_local_mcp?: AllowLocalMcp;
  approval_links?: ApprovalLinks2;
  approve_own_runs?: ApproveOwnRuns;
  audit_reads?: AuditReads;
  audit_retention_days?: AuditRetentionDays;
  complete_high_risk_records?: CompleteHighRiskRecords;
  cost_warn_percent?: CostWarnPercent;
  default_locale?: DefaultLocale;
  draft_triggers?: DraftTriggers;
  encrypt_run_content?: EncryptRunContent;
  max_actions_per_run?: MaxActionsPerRun1;
  max_concurrent_runs?: MaxConcurrentRuns1;
  max_cost_usd_day?: MaxCostUsdDay1;
  max_cost_usd_month?: MaxCostUsdMonth1;
  max_run_seconds?: MaxRunSeconds1;
  max_token_days?: MaxTokenDays1;
  mcp_registry?: McpRegistry;
  memory_retention_days?: MemoryRetentionDays;
  public_run_summaries?: PublicRunSummaries;
  rate_limit_per_deployment?: RateLimitPerDeployment1;
  rate_limit_per_project?: RateLimitPerProject1;
  rate_limit_per_share_client?: RateLimitPerShareClient1;
  rate_limit_per_webhook?: RateLimitPerWebhook1;
  rotation_reminder_days?: RotationReminderDays;
  session_idle_minutes?: SessionIdleMinutes1;
  session_max_hours?: SessionMaxHours1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgLimitsOut".
 */
export interface OrgLimitsOut {
  effective: Effective;
  operator?: Operator1;
  own: OrgLimits1;
  server: Server1;
}
/**
 * what applies now
 */
export interface Effective {
  [k: string]: number | boolean | string | string[];
}
/**
 * ceilings the service's operator set for this organisation, below the server's
 */
export interface Operator1 {
  [k: string]: number;
}
/**
 * What an organisation sets for itself; a field left out keeps its value, null returns it to the server's.
 */
export interface OrgLimits1 {
  action_email_domains?: ActionEmailDomains;
  allow_local_mcp?: AllowLocalMcp;
  approval_links?: ApprovalLinks2;
  approve_own_runs?: ApproveOwnRuns;
  audit_reads?: AuditReads;
  audit_retention_days?: AuditRetentionDays;
  complete_high_risk_records?: CompleteHighRiskRecords;
  cost_warn_percent?: CostWarnPercent;
  default_locale?: DefaultLocale;
  draft_triggers?: DraftTriggers;
  encrypt_run_content?: EncryptRunContent;
  max_actions_per_run?: MaxActionsPerRun1;
  max_concurrent_runs?: MaxConcurrentRuns1;
  max_cost_usd_day?: MaxCostUsdDay1;
  max_cost_usd_month?: MaxCostUsdMonth1;
  max_run_seconds?: MaxRunSeconds1;
  max_token_days?: MaxTokenDays1;
  mcp_registry?: McpRegistry;
  memory_retention_days?: MemoryRetentionDays;
  public_run_summaries?: PublicRunSummaries;
  rate_limit_per_deployment?: RateLimitPerDeployment1;
  rate_limit_per_project?: RateLimitPerProject1;
  rate_limit_per_share_client?: RateLimitPerShareClient1;
  rate_limit_per_webhook?: RateLimitPerWebhook1;
  rotation_reminder_days?: RotationReminderDays;
  session_idle_minutes?: SessionIdleMinutes1;
  session_max_hours?: SessionMaxHours1;
}
/**
 * the server's values: the default and, mostly, the ceiling
 */
export interface Server1 {
  [k: string]: number | boolean | string | string[];
}
/**
 * A model of the organisation's own, or what it says of a catalogue model. The whole entry: a field left out
 * (or null) keeps the catalogue's value (for a model of its own: unknown).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgModelIn".
 */
export interface OrgModelIn {
  context_window?: ContextWindow1;
  label?: Label28;
  model_id: ModelId1;
  notes?: Notes3;
  price_cache_read_per_mtok?: PriceCacheReadPerMtok1;
  price_cache_write_per_mtok?: PriceCacheWritePerMtok1;
  price_in_per_mtok?: PriceInPerMtok1;
  price_out_per_mtok?: PriceOutPerMtok1;
  reasoning?: Reasoning1;
  region?: Region1;
  replacement?: Replacement1;
  retires?: Retires1;
  tools?: Tools5;
  vision?: Vision1;
  zero_retention?: ZeroRetention1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgModelOut".
 */
export interface OrgModelOut {
  approved: Approved1;
  approved_by: ApprovedBy1;
  blocked: Blocked3;
  blocked_by: BlockedBy;
  context_window: ContextWindow2;
  custom: Custom2;
  entry_id: EntryId;
  id: Id92;
  label: Label29;
  notes: Notes4;
  /**
   * the organisation's entry as it was saved; null: none
   */
  own: OwnValues | null;
  price_cache_read_per_mtok: PriceCacheReadPerMtok3;
  price_cache_write_per_mtok: PriceCacheWritePerMtok3;
  price_in_per_mtok: PriceInPerMtok3;
  price_out_per_mtok: PriceOutPerMtok3;
  priced_by: PricedBy;
  provider: Provider13;
  provider_label: ProviderLabel3;
  reasoning: Reasoning3;
  region: Region3;
  replacement: Replacement3;
  retired: Retired;
  retires: Retires3;
  tools: Tools7;
  updated_at: UpdatedAt18;
  vision: Vision3;
  zero_retention: ZeroRetention3;
}
/**
 * What the organisation's entry itself says (null: the catalogue's value applies), for editing it.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OwnValues".
 */
export interface OwnValues {
  context_window?: ContextWindow3;
  label?: Label30;
  notes?: Notes5;
  price_cache_read_per_mtok?: PriceCacheReadPerMtok2;
  price_cache_write_per_mtok?: PriceCacheWritePerMtok2;
  price_in_per_mtok?: PriceInPerMtok2;
  price_out_per_mtok?: PriceOutPerMtok2;
  reasoning?: Reasoning2;
  region?: Region2;
  replacement?: Replacement2;
  retires?: Retires2;
  tools?: Tools6;
  vision?: Vision2;
  zero_retention?: ZeroRetention2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgModelsOut".
 */
export interface OrgModelsOut {
  approval: ModelApprovalOut;
  ignore_allowed?: IgnoreAllowed;
  models: Models4;
  settings: RegistrySettings;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RegistrySettings".
 */
export interface RegistrySettings {
  unpriced?: Unpriced1;
  unpriced_price?: UnpricedPrice;
}
/**
 * Who may act in the organisation, and from where; a field left out keeps its value.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgSecurity".
 */
export interface OrgSecurity {
  allowed_networks?: AllowedNetworks;
  private_projects?: PrivateProjects;
  require_mfa?: RequireMfa;
  separate_publish?: SeparatePublish;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgSecurityOut".
 */
export interface OrgSecurityOut {
  allowed_networks: AllowedNetworks1;
  mfa_available: MfaAvailable;
  networks_ignored: NetworksIgnored;
  private_projects: PrivateProjects1;
  require_mfa: RequireMfa1;
  separate_publish?: SeparatePublish1;
  your_address: YourAddress;
  your_sign_in_is_mfa: YourSignInIsMfa;
}
/**
 * Fields left out keep their value; `retention_days: null` returns to the server default.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgSettings".
 */
export interface OrgSettings {
  environments?: Environments4;
  /**
   * local MCP, rate limits, audit and memory retention: what is sent changes, null clears
   */
  limits?: OrgLimits | null;
  name?: Name86;
  retention_days?: RetentionDays;
  /**
   * the IP allow-list, required multi-factor sign-in, private projects, separation of duties
   */
  security?: OrgSecurity | null;
  /**
   * OIDC groups claim -> roles, applied at sign-in; null: roles are set by hand
   */
  sso_groups?: GroupMapping | null;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgSettingsOut".
 */
export interface OrgSettingsOut {
  audit_retention_days: AuditRetentionDays1;
  effective_retention_days: EffectiveRetentionDays;
  environments: Environments5;
  limits: OrgLimitsOut1;
  memory_retention_days: MemoryRetentionDays1;
  name: Name87;
  name_editable: NameEditable;
  offered_environments: OfferedEnvironments;
  retention_days: RetentionDays1;
  security: OrgSecurityOut;
  /**
   * the groups claim -> roles table, or null
   */
  sso_groups: GroupMapping | null;
  sso_groups_editable: SsoGroupsEditable;
}
/**
 * the settings an organisation may override, and what applies
 */
export interface OrgLimitsOut1 {
  effective: Effective;
  operator?: Operator1;
  own: OrgLimits1;
  server: Server1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "OrgSummary".
 */
export interface OrgSummary {
  created_at: CreatedAt45;
  id: Id93;
  members: Members1;
  name: Name88;
  projects: Projects3;
  status: Status32;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PackFileOut".
 */
export interface PackFileOut {
  code: Code7;
  content?: Content8;
  exists: Exists;
  path: Path11;
  size: Size6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PackImportIn".
 */
export interface PackImportIn {
  accept_code?: AcceptCode;
  archive?: Archive5;
  gallery_id?: GalleryId;
  name?: Name89;
  sha256?: Sha2562;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PackImported".
 */
export interface PackImported {
  created_at: CreatedAt46;
  diagnostics: Diagnostics4;
  id: Id94;
  ir: Ir3;
  ir_hash: IrHash3;
  /**
   * created from a template: the files, dataset, evaluators, tests and schedule it added
   */
  kit?: KitOut | null;
  layout: Layout3;
  name: Name90;
  project_id: ProjectId11;
  report?: Report3;
  updated_at: UpdatedAt19;
  version: Version20;
}
export interface Ir3 {
  [k: string]: unknown;
}
export interface Layout3 {
  [k: string]: unknown;
}
/**
 * What the person exporting a pack says about it.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PackMeta".
 */
export interface PackMeta1 {
  author?: Author;
  category?: Category6;
  description?: Description22;
  licence?: Licence;
  name?: Name55;
  tags?: Tags;
  version?: Version11;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PackPreview".
 */
export interface PackPreview {
  author: Author2;
  category?: Category10;
  code?: Code8;
  description: Description38;
  files?: Files16;
  has_screenshot?: HasScreenshot;
  kit?: Kit;
  left_out?: LeftOut1;
  licence: Licence2;
  name: Name91;
  needs: TemplateNeeds;
  readme?: Readme;
  sha256: Sha2563;
  size: Size7;
  steps?: Steps2;
  tags?: Tags2;
  version: Version21;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TemplateStep".
 */
export interface TemplateStep {
  block: Block1;
  name: Name92;
  pauses?: Pauses1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PackSource".
 */
export interface PackSource {
  archive?: Archive6;
  gallery_id?: GalleryId1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PermissionOut".
 */
export interface PermissionOut {
  admin_only: AdminOnly;
  description: Description39;
  key: Key3;
  label: Label31;
  level: Level1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PinnedTool".
 */
export interface PinnedTool {
  fingerprint: Fingerprint;
  name: Name93;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PolicyBlockingOut".
 */
export interface PolicyBlockingOut {
  policy_id: PolicyId;
  refuses: Refuses;
  total: Total2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PolicyRefusalOut".
 */
export interface PolicyRefusalOut {
  environment: Environment19;
  message: Message21;
  project_id: ProjectId12;
  project_name: ProjectName4;
  workflow_id: WorkflowId18;
  workflow_name: WorkflowName7;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PolicyIn".
 */
export interface PolicyIn {
  description?: Description40;
  enabled?: Enabled17;
  environments?: Environments6;
  match?: Match;
  name: Name94;
  require: Require;
  runtime?: Runtime;
  scope?: Scope3;
  severity?: Severity6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PolicyInForce".
 */
export interface PolicyInForce {
  description: Description41;
  name: Name95;
  severity: Severity7;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PolicyOut".
 */
export interface PolicyOut {
  created_at: CreatedAt47;
  description: Description42;
  enabled: Enabled18;
  environments: Environments7;
  id: Id95;
  match: Match1;
  missing_environments: MissingEnvironments;
  name: Name96;
  require: Require1;
  runtime: Runtime1;
  runtime_since: RuntimeSince;
  scope: Scope4;
  severity: Severity8;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PolicyPreviewOut".
 */
export interface PolicyPreviewOut {
  checked: Checked1;
  complete: Complete;
  policies: Policies;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PollNowOut".
 */
export interface PollNowOut {
  disabled?: Disabled1;
  error?: Error18;
  found?: Found;
  polled: Polled;
  primed?: Primed;
  sample?: Sample4;
  skipped?: Skipped6;
  started?: Started;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PortabilityOut".
 */
export interface PortabilityOut {
  adapter: Adapter;
  blockers: Blockers;
  emulated: Emulated;
  label: Label32;
  ok: Ok8;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PresetOut".
 */
export interface PresetOut {
  configurable: Configurable;
  docs: Docs4;
  id: Id96;
  label: Label33;
  scheme: Scheme;
  secret: Secret5;
  secret_label: SecretLabel;
  setup: Setup3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProbeIn".
 */
export interface ProbeIn {
  url: Url8;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProbeOut".
 */
export interface ProbeOut {
  auth: Auth5;
  client?: Client;
  headers?: Headers1;
  issuer?: Issuer6;
  note?: Note6;
  ready?: Ready2;
}
/**
 * An RFC 9457 problem document, sent as application/problem+json with every error status.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Problem".
 */
export interface Problem2 {
  /**
   * what went wrong with this request, in plain words
   */
  detail: string;
  /**
   * with a 422: the invalid fields (`loc`, `msg`) or the workflow's errors (`code`, `message`)
   */
  errors?: {
    /**
     * a workflow error's rule, e.g. E001
     */
    code?: string;
    /**
     * an invalid field, as a dotted path: body.nodes.0.name
     */
    loc?: string;
    message?: string;
    msg?: string;
    [k: string]: unknown;
  }[];
  /**
   * a 500's request id, to quote when reporting it
   */
  request_id?: string | null;
  /**
   * a 429's seconds to wait (also the Retry-After header)
   */
  retry_after?: number;
  /**
   * the HTTP status
   */
  status: number;
  /**
   * a short summary of the kind of error
   */
  title: string;
  /**
   * identifies the kind of error, e.g. .../errors/not-found
   */
  type: string;
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Progress".
 */
export interface Progress {
  done: Done1;
  pending: Pending2;
  total: Total3;
}
/**
 * A project's spending caps in USD; null: none (the organisation's still apply).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProjectCaps".
 */
export interface ProjectCaps {
  max_cost_usd_day?: MaxCostUsdDay2;
  max_cost_usd_month?: MaxCostUsdMonth2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProjectCapsOut".
 */
export interface ProjectCapsOut {
  day: CapUse;
  month: CapUse;
  organisation: Organisation1;
  own: ProjectCaps1;
}
/**
 * the organisation's caps, which bind the project too
 */
export interface Organisation1 {
  [k: string]: number | null;
}
/**
 * A project's spending caps in USD; null: none (the organisation's still apply).
 */
export interface ProjectCaps1 {
  max_cost_usd_day?: MaxCostUsdDay2;
  max_cost_usd_month?: MaxCostUsdMonth2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProjectIn".
 */
export interface ProjectIn {
  name: Name97;
  workspace_id?: WorkspaceId;
}
/**
 * One person (by the email they are a member of the organisation with) or one SCIM group (by its name).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProjectMemberIn".
 */
export interface ProjectMemberIn {
  email?: Email6;
  group?: Group;
  role: Role10;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProjectMemberOut".
 */
export interface ProjectMemberOut {
  created_at: CreatedAt48;
  custom_role?: CustomRole3;
  display_name: DisplayName1;
  email: Email7;
  group: Group1;
  group_id: GroupId;
  id: Id97;
  kind: Kind31;
  role: Role11;
  user_id: UserId7;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProjectOut".
 */
export interface ProjectOut {
  created_at: CreatedAt49;
  id: Id98;
  name: Name98;
  permissions?: Permissions1;
  role?: Role12;
  workspace_id?: WorkspaceId1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProjectRenameIn".
 */
export interface ProjectRenameIn {
  name: Name99;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProjectWorkspaceIn".
 */
export interface ProjectWorkspaceIn {
  workspace_id?: WorkspaceId2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromoteIn".
 */
export interface PromoteIn {
  from_environment?: FromEnvironment2;
  message?: Message22;
  override_reason?: OverrideReason2;
  to_environment: ToEnvironment;
  version?: Version22;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptDetail".
 */
export interface PromptDetail {
  created_at: CreatedAt50;
  description: Description43;
  labels: Labels3;
  latest: Latest1;
  name: Name100;
  text: Text8;
  updated_at: UpdatedAt20;
}
/**
 * label -> the version it points at
 */
export interface Labels3 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptDiffOut".
 */
export interface PromptDiffOut {
  a: A1;
  b: B1;
  lines: Lines;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptIn".
 */
export interface PromptIn {
  description?: Description44;
  labels?: Labels4;
  message?: Message23;
  name: Name101;
  text: Text9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptLabelIn".
 */
export interface PromptLabelIn {
  version: Version23;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptOut".
 */
export interface PromptOut {
  description: Description45;
  labels: Labels5;
  latest: Latest2;
  name: Name102;
  updated_at: UpdatedAt21;
}
/**
 * label -> the version it points at
 */
export interface Labels5 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptPage".
 */
export interface PromptPage {
  items: Items11;
  next_cursor?: NextCursor5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptPatch".
 */
export interface PromptPatch {
  description: Description46;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptSyncOut".
 */
export interface PromptSyncOut {
  changed: Changed4;
  version: Version24;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptUsageOut".
 */
export interface PromptUsageOut {
  deployments: Deployments1;
  drafts: Drafts1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptUsedDeployment".
 */
export interface PromptUsedDeployment {
  deployment_id: DeploymentId14;
  environment: Environment20;
  semver: Semver7;
  versions: Versions;
  workflow_id: WorkflowId19;
  workflow_name: WorkflowName8;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptUsedDraft".
 */
export interface PromptUsedDraft {
  blocks: Blocks5;
  workflow_id: WorkflowId20;
  workflow_name: WorkflowName9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptUsedBlock".
 */
export interface PromptUsedBlock {
  block: Block2;
  field: Field8;
  label: Label34;
  node_id: NodeId3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptVersionIn".
 */
export interface PromptVersionIn {
  labels?: Labels6;
  message?: Message24;
  text: Text10;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptVersionOut".
 */
export interface PromptVersionOut {
  created_at: CreatedAt51;
  created_by: CreatedBy9;
  labels: Labels7;
  message: Message25;
  number: Number1;
  text: Text11;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PromptVersionPage".
 */
export interface PromptVersionPage {
  items: Items12;
  next_cursor?: NextCursor6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProposalDecision".
 */
export interface ProposalDecision {
  commands?: Commands2;
  files?: Files17;
  notes?: Notes6;
  status: Status33;
  tests?: Tests2;
  triggers?: Triggers4;
}
/**
 * A model provider: the `provider:` prefix of a model id, its integration and where its API key comes from.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ProviderInfo".
 */
export interface ProviderInfo {
  base_url?: BaseUrl5;
  base_url_required?: BaseUrlRequired;
  example?: Example3;
  id: Id99;
  installed?: Installed1;
  key_env?: KeyEnv;
  label: Label35;
  local?: Local4;
  module: Module;
  notes?: Notes7;
  optional_key_env?: OptionalKeyEnv;
  package: Package;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PublishIn".
 */
export interface PublishIn {
  environment?: Environment21;
  message?: Message26;
  override_reason?: OverrideReason3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PublishOut".
 */
export interface PublishOut {
  api_key?: ApiKey9;
  checklist: Checklist1;
  deployment: DeploymentOut;
  /**
   * the pull request opened or updated for this version
   */
  git?: GitSyncOut | null;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PullIn".
 */
export interface PullIn {
  overwrite?: Overwrite;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PullOut".
 */
export interface PullOut {
  outcome: Outcome4;
  summary: Summary11;
  version: Version25;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PushOut".
 */
export interface PushOut {
  base: Base1;
  branch: Branch4;
  changed: Changed5;
  commit: Commit1;
  created_branch: CreatedBranch1;
  label: Label36;
  note?: Note7;
  pr_created?: PrCreated;
  pr_number?: PrNumber2;
  pr_url?: PrUrl2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "PushTriggerOut".
 */
export interface PushTriggerOut {
  connector: Connector;
  events: Events3;
  preset: Preset;
  trigger: Trigger;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "QuestionOut".
 */
export interface QuestionOut {
  addresses?: Addresses;
  connection_kinds?: ConnectionKinds;
  connector?: Connector1;
  default?: Default2;
  field?: Field9;
  fields?: Fields8;
  help?: Help;
  id: Id100;
  kind: Kind32;
  label: Label37;
  long?: Long;
  max_length?: MaxLength;
  options?: Options1;
  owner?: Owner1;
  picking?: Picking;
  placeholder?: Placeholder;
  required?: Required4;
  when?: When;
}
/**
 * item: for a field that also takes the thing's web address, a pattern whose first group is the id
 */
export interface Addresses {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RecipeOption".
 */
export interface RecipeOption {
  connector?: Connector2;
  help?: Help1;
  label: Label38;
  value: Value12;
}
/**
 * asked only when these earlier answers are given (one of the values)
 */
export interface When {
  [k: string]: string | string[];
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "QueueIn".
 */
export interface QueueIn {
  instructions?: Instructions1;
  name: Name103;
  reviewers_per_item?: ReviewersPerItem;
  rubric: Rubric;
  rules?: Rules2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Rules".
 */
export interface Rules2 {
  failed?: Failed4;
  scores_below?: ScoresBelow;
  thumbs_down?: ThumbsDown;
}
/**
 * online evaluator name -> runs scoring below this
 */
export interface ScoresBelow {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "QueueOut".
 */
export interface QueueOut {
  agreement?: Agreement1;
  created_at: CreatedAt52;
  id: Id101;
  instructions?: Instructions2;
  name: Name104;
  progress: Progress;
  reviewers_per_item?: ReviewersPerItem1;
  rubric: Rubric1;
  rules?: Rules2;
  workflow_id: WorkflowId21;
}
/**
 * per criterion, 0-1, over items two or more people reviewed
 */
export interface Agreement1 {
  [k: string]: number | null;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "QueuePatch".
 */
export interface QueuePatch {
  instructions?: Instructions3;
  name?: Name105;
  reviewers_per_item?: ReviewersPerItem2;
  rules?: Rules2 | null;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "QuotasOut".
 */
export interface QuotasOut {
  limits: Limits1;
  quotas: Quotas1;
}
/**
 * what applies now
 */
export interface Limits1 {
  [k: string]: number;
}
export interface Quotas1 {
  [k: string]: number;
}
/**
 * A span of the agent's reasoning, materialised as a message. Stands alone
 * rather than composing BaseMessage, because it carries no name.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReasoningMessage".
 */
export interface ReasoningMessage {
  content: Content9;
  encryptedValue?: Encryptedvalue3;
  id: Id102;
  metadata?: Metadata13;
  role?: Role13;
  subagentRunId?: Subagentrunid3;
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RecipeApplied".
 */
export interface RecipeApplied {
  ask?: Ask1;
  made: Made;
  name: Name106;
  notes?: Notes8;
  skipped?: Skipped7;
  test_id?: TestId;
  trigger?: AppliedTrigger | null;
  waiting?: Waiting1;
  workflow_id: WorkflowId22;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WaitingApp".
 */
export interface WaitingApp {
  connector: Connector3;
  detail: Detail10;
  problem: Problem3;
  title: Title24;
}
/**
 * A wizard as the gallery shows it: what it does, its questions, and what applying it makes.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RecipeOut".
 */
export interface RecipeOut {
  apps?: Apps1;
  icon: Icon7;
  key: Key4;
  makes: Makes;
  notes: Notes9;
  outcome: Outcome5;
  questions: Questions1;
  share: Share1;
  title: Title25;
}
/**
 * What the person responsible writes down; every field may stay empty.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RecordFields".
 */
export interface RecordFields {
  affected_persons?: AffectedPersons;
  complaints?: Complaints;
  data_categories?: DataCategories;
  end_user_facing?: EndUserFacing;
  legal_basis?: LegalBasis;
  owner_id?: OwnerId;
  purpose?: Purpose1;
  review_date?: ReviewDate;
  risk_class?: RiskClass;
  risk_rationale?: RiskRationale;
  use_period?: UsePeriod;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RecordOut".
 */
export interface RecordOut {
  affected_persons: AffectedPersons1;
  complaints: Complaints1;
  data_categories: DataCategories1;
  end_user_facing: EndUserFacing1;
  legal_basis: LegalBasis1;
  owner_email: OwnerEmail;
  owner_id: OwnerId1;
  owner_member: OwnerMember;
  purpose: Purpose2;
  review_date: ReviewDate1;
  risk_class: RiskClass1;
  risk_rationale: RiskRationale1;
  updated_at: UpdatedAt22;
  updated_by_email: UpdatedByEmail;
  use_period: UsePeriod1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RecrawlIn".
 */
export interface RecrawlIn {
  every_hours?: EveryHours1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RedTeamIn".
 */
export interface RedTeamIn {
  attacker_model?: AttackerModel;
  categories?: Categories3;
  concurrency?: Concurrency4;
  input_field?: InputField;
  judge_model?: JudgeModel;
  name?: Name107;
  per_category?: PerCategory;
  policy?: Policy1;
  targets?: Targets6;
}
/**
 * The attacks of a red-team run.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RedTeamSpec".
 */
export interface RedTeamSpec {
  attacker_model?: AttackerModel1;
  categories?: Categories4;
  input_field?: InputField1;
  judge_model?: JudgeModel1;
  per_category?: PerCategory1;
  policy?: Policy2;
}
/**
 * Commands the editor dispatches like its own edits (optimistic, autosaved, undoable).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RefactorOut".
 */
export interface RefactorOut {
  commands: Commands3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RegistryHeader".
 */
export interface RegistryHeader {
  description?: Description47;
  name: Name108;
  required?: Required5;
  secret?: Secret6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RegistryPage".
 */
export interface RegistryPage {
  mode: Mode10;
  next_cursor?: NextCursor7;
  policy?: Policy3;
  reason?: Reason13;
  servers?: Servers;
  source?: Source22;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RegistryServer".
 */
export interface RegistryServer {
  approved?: Approved2;
  deprecated?: Deprecated;
  description: Description48;
  gallery_id?: GalleryId2;
  headers?: Headers2;
  host: Host6;
  name: Name109;
  own_domain: OwnDomain;
  publisher: Publisher1;
  repository?: Repository;
  title: Title26;
  url: Url9;
  version: Version26;
  website?: Website1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RegistrySettingsIn".
 */
export interface RegistrySettingsIn {
  unpriced?: Unpriced2;
  unpriced_price?: UnpricedPrice1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReleaseIn".
 */
export interface ReleaseIn {
  reason: Reason14;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReleaseOut".
 */
export interface ReleaseOut {
  commit: Commit2;
  edition?: Edition;
  licence?: Licence3;
  licence_url?: LicenceUrl;
  version: Version27;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReleasePendingOut".
 */
export interface ReleasePendingOut {
  checklist: Checklist2;
  request: ReleaseRequestOut1;
}
/**
 * the release, waiting for the environment's approvers
 */
export interface ReleaseRequestOut1 {
  action: Action;
  allow_self: AllowSelf;
  approvals: Approvals;
  approver_roles: ApproverRoles;
  created_at: CreatedAt6;
  decided_at: DecidedAt;
  decided_by: DecidedBy;
  decision_comment: DecisionComment;
  deployment_id: DeploymentId2;
  environment: Environment6;
  evidence: Evidence;
  expires_at: ExpiresAt;
  from_environment: FromEnvironment;
  id: Id21;
  may_approve: MayApprove;
  may_reject: MayReject;
  may_withdraw: MayWithdraw;
  message: Message5;
  override_reason: OverrideReason1;
  project_id: ProjectId2;
  project_name: ProjectName;
  requested_by: RequestedBy;
  requested_by_email: RequestedByEmail;
  required_approvals: RequiredApprovals;
  /**
   * action rollout: the staged rollout approving it starts
   */
  rollout?: RolloutPlan | null;
  semver: Semver2;
  status: Status6;
  version_id: VersionId1;
  why_not: WhyNot;
  workflow_id: WorkflowId;
  workflow_name: WorkflowName;
}
/**
 * What it takes to release into an environment. The defaults are what an environment without a rule does.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReleaseRule".
 */
export interface ReleaseRule {
  allow_self?: AllowSelf1;
  approver_roles?: ApproverRoles1;
  configured?: Configured;
  direct_publish?: DirectPublish;
  environment: Environment22;
  must_come_from?: MustComeFrom;
  request_ttl_hours?: RequestTtlHours;
  required_approvals?: RequiredApprovals1;
  updated_at?: UpdatedAt23;
  updated_by?: UpdatedBy1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReplaceIR".
 */
export interface ReplaceIR {
  ir: Ir4;
}
export interface Ir4 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReplaceModelIn".
 */
export interface ReplaceModelIn {
  model: Model21;
  replacement?: Replacement4;
  workflow_ids?: WorkflowIds;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReplaceModelOut".
 */
export interface ReplaceModelOut {
  blocks: Blocks6;
  following: Following;
  model: Model22;
  replacement: Replacement5;
  skipped: Skipped8;
  workflows: Workflows2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReplaceSkippedOut".
 */
export interface ReplaceSkippedOut {
  reason: Reason15;
  workflow_id: WorkflowId23;
}
/**
 * An answer to one interrupt, sent on the run that continues from it.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ResumeEntry".
 */
export interface ResumeEntry {
  interruptId: Interruptid;
  metadata?: Metadata14;
  payload?: unknown;
  status: Status34;
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ResumeRequest".
 */
export interface ResumeRequest {
  breakpoints?: Breakpoints | null;
  dry_run?: DryRun3;
  interrupt_id?: InterruptId3;
  mocks?: Mocks3;
  pins?: Pins3;
  stream?: Stream1;
  value?: Value13;
}
export interface Value13 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RetiringModelOut".
 */
export interface RetiringModelOut {
  label: Label39;
  model: Model23;
  projects: Projects4;
  replacement: Replacement6;
  retired: Retired1;
  retires: Retires4;
  workflows: Workflows3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RetiringProjectOut".
 */
export interface RetiringProjectOut {
  name: Name110;
  project_id: ProjectId13;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RetiringUseOut".
 */
export interface RetiringUseOut {
  blocks: Blocks7;
  environments: Environments8;
  follows_project_model: FollowsProjectModel3;
  project_id: ProjectId14;
  project_name: ProjectName5;
  workflow_id: WorkflowId24;
  workflow_name: WorkflowName10;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RetiringReportOut".
 */
export interface RetiringReportOut {
  models: Models5;
  workflows: Workflows4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RetryIn".
 */
export interface RetryIn {
  repeat_started?: RepeatStarted;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ReviewIn".
 */
export interface ReviewIn {
  approve?: Approve;
  reject?: Reject;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RoleChange".
 */
export interface RoleChange {
  denies?: Denies;
  description?: Description49;
  grants?: Grants;
  name?: Name111;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RoleIn".
 */
export interface RoleIn {
  base: Base2;
  denies?: Denies1;
  description?: Description50;
  grants?: Grants1;
  key: Key5;
  name: Name112;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RoleOut".
 */
export interface RoleOut {
  base: Base3;
  denies: Denies2;
  description: Description51;
  grants: Grants2;
  key: Key6;
  kind: Kind33;
  members?: Members2;
  name: Name113;
  permissions: Permissions2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RollbackIn".
 */
export interface RollbackIn {
  message?: Message27;
  version?: Version28;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RollbackOut".
 */
export interface RollbackOut {
  deployment: DeploymentOut;
  release: DeploymentReleaseOut;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RolloutIn".
 */
export interface RolloutIn {
  message?: Message28;
  mode?: Mode11;
  override_reason?: OverrideReason4;
  percent?: Percent1;
  rules?: RolloutRules1;
  steps?: Steps3;
  version: Version29;
}
/**
 * When the controller rolls a rollout back on its own, and when a healthy canary moves on.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RolloutRules".
 */
export interface RolloutRules1 {
  abort_on_eval_alert?: AbortOnEvalAlert;
  advance_after_minutes?: AdvanceAfterMinutes;
  max_cost_increase?: MaxCostIncrease;
  max_error_rate_increase?: MaxErrorRateIncrease;
  max_guard_block_rate_increase?: MaxGuardBlockRateIncrease;
  max_latency_increase?: MaxLatencyIncrease;
  max_score_drop?: MaxScoreDrop;
  min_runs?: MinRuns;
  min_scores?: MinScores;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RolloutOut".
 */
export interface RolloutOut {
  candidate_semver: CandidateSemver;
  candidate_version_id: CandidateVersionId;
  /**
   * the candidate against the live version, now
   */
  comparison?: Comparison | null;
  created_at: CreatedAt53;
  deployment_id: DeploymentId15;
  ended_at: EndedAt5;
  ended_by: EndedBy;
  environment: Environment23;
  id: Id103;
  live_semver: LiveSemver;
  live_version_id: LiveVersionId;
  message: Message29;
  mode: Mode12;
  percent: Percent2;
  reason: Reason16;
  release_request_id: ReleaseRequestId;
  rules: RolloutRules1;
  started_at: StartedAt3;
  started_by: StartedBy1;
  status: Status35;
  step: Step4;
  step_started_at: StepStartedAt;
  steps: Steps4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RolloutPage".
 */
export interface RolloutPage {
  items: Items13;
  next_cursor: NextCursor8;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RotateIn".
 */
export interface RotateIn {
  overlap_hours?: OverlapHours;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RotationItem".
 */
export interface RotationItem {
  deployment_id?: DeploymentId16;
  due_at: DueAt1;
  email?: Email8;
  environment?: Environment24;
  id: Id104;
  kind: Kind34;
  name: Name114;
  prefix?: Prefix2;
  project_id?: ProjectId15;
  project_name?: ProjectName6;
  service_account_id?: ServiceAccountId1;
  since: Since1;
  user_id?: UserId8;
  workflow_name?: WorkflowName11;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RotationOut".
 */
export interface RotationOut {
  days: Days2;
  items: Items14;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RowOut".
 */
export interface RowOut {
  created_at: CreatedAt54;
  id: Id105;
  run_id: RunId16;
  step: Step5;
  values: Values3;
}
export interface Values3 {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RowsOut".
 */
export interface RowsOut {
  columns: Columns1;
  rows: Rows2;
  total: Total4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RuleIn".
 */
export interface RuleIn {
  allow_self?: AllowSelf2;
  approver_roles?: ApproverRoles2;
  direct_publish?: DirectPublish1;
  must_come_from?: MustComeFrom1;
  request_ttl_hours?: RequestTtlHours1;
  required_approvals?: RequiredApprovals2;
}
/**
 * A request to run an agent. Also echoed back as RUN_STARTED.input. Only
 * threadId, runId and messages are required: those are the three the SDKs
 * already agree on, and for tools and context an absent key and an empty
 * array mean the same thing, so requiring them would catch nothing a
 * producer could get wrong.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunAgentInput".
 */
export interface RunAgentInput {
  context?: Context5;
  forwardedProps?: unknown;
  messages: Messages3;
  parentRunId?: Parentrunid;
  protocolVersion?: Protocolversion;
  resume?: Resume;
  runId: Runid;
  state?: unknown;
  threadId: Threadid;
  tools?: Tools8;
  [k: string]: unknown;
}
/**
 * Instructions from the system.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SystemMessage".
 */
export interface SystemMessage {
  content: Content10;
  encryptedValue?: Encryptedvalue4;
  id: Id106;
  metadata?: Metadata15;
  name?: Name115;
  role?: Role14;
  subagentRunId?: Subagentrunid4;
  [k: string]: unknown;
}
/**
 * A message from the person using the application.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "UserMessage".
 */
export interface UserMessage {
  content: Content11;
  encryptedValue?: Encryptedvalue5;
  id: Id109;
  metadata?: Metadata18;
  name?: Name116;
  role?: Role15;
  subagentRunId?: Subagentrunid5;
  [k: string]: unknown;
}
/**
 * A text part.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TextPart".
 */
export interface TextPart {
  id?: Id107;
  metadata?: unknown;
  text: Text12;
  type?: Type18;
  [k: string]: unknown;
}
/**
 * A video part.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "VideoPart".
 */
export interface VideoPart {
  id?: Id108;
  metadata?: unknown;
  source: Source23;
  type?: Type19;
  [k: string]: unknown;
}
/**
 * What a tool returned, as a message in the conversation. Stands alone
 * rather than composing BaseMessage, because it carries no name.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ToolMessage".
 */
export interface ToolMessage {
  content: Content12;
  encryptedValue?: Encryptedvalue6;
  error?: Error19;
  id: Id110;
  metadata?: Metadata19;
  role?: Role16;
  subagentRunId?: Subagentrunid6;
  toolCallId: Toolcallid;
  [k: string]: unknown;
}
/**
 * A tool the agent may call.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Tool".
 */
export interface Tool {
  description: Description52;
  metadata?: Metadata20;
  name: Name117;
  parameters?: unknown;
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunAskIn".
 */
export interface RunAskIn {
  question: Question;
  workflow_id?: WorkflowId25;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunAskOut".
 */
export interface RunAskOut {
  answer: Answer3;
  cost_usd?: CostUsd7;
  error?: Error20;
  model: Model24;
  runs: Runs11;
  searches: Searches;
  usage: Usage3;
}
export interface Usage3 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunCallbackOut".
 */
export interface RunCallbackOut {
  attempts: Attempts;
  delivered_at?: DeliveredAt;
  last_error?: LastError2;
  last_status?: LastStatus;
  next_at?: NextAt;
  status: Status36;
  url: Url10;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunDigestOut".
 */
export interface RunDigestOut {
  created_at?: CreatedAt55;
  current: Current2;
  summary: DigestSummary;
  week_end: WeekEnd;
  week_start: WeekStart;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunHit".
 */
export interface RunHit {
  run_id: RunId17;
  score: Score4;
  snippet: Snippet1;
  started_at?: StartedAt4;
  thread_id: ThreadId14;
  workflow_id: WorkflowId26;
  workflow_name?: WorkflowName12;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunHoldIn".
 */
export interface RunHoldIn {
  deployment_id?: DeploymentId17;
  reason: Reason17;
  until?: Until1;
  workflow_id?: WorkflowId27;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunHoldOut".
 */
export interface RunHoldOut {
  created_at: CreatedAt56;
  created_by: CreatedBy10;
  id: Id111;
  reason: Reason18;
  released_at?: ReleasedAt1;
  released_by?: ReleasedBy2;
  scope: Scope5;
  target_id: TargetId2;
  until: Until2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunLimit".
 */
export interface RunLimit {
  max_concurrent_runs?: MaxConcurrentRuns2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunOut".
 */
export interface RunOut {
  /**
   * the completion callback a deployment run asked for
   */
  callback?: RunCallbackOut | null;
  cost_usd?: CostUsd8;
  ended_at: EndedAt6;
  error: Error21;
  id: Id112;
  ir_hash: IrHash4;
  mode: Mode13;
  queued?: Queued2;
  started_at: StartedAt5;
  status: Status37;
  thread_id: ThreadId15;
  tokens_in?: TokensIn1;
  tokens_out?: TokensOut1;
  traced?: Traced;
}
/**
 * The organisation's approved models and connectors; a field left out keeps its value.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunPolicyIn".
 */
export interface RunPolicyIn {
  blocked?: Blocked4;
  connectors?: Connectors2;
  mode?: Mode14;
  models?: Models6;
  python_packages?: PythonPackages;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunPolicyOut".
 */
export interface RunPolicyOut {
  blocked?: Blocked5;
  connectors: Connectors3;
  gallery: Gallery;
  mode: Mode15;
  models: Models7;
  packages_mode?: PackagesMode;
  python_packages?: PythonPackages1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunQueueOut".
 */
export interface RunQueueOut {
  limit: Limit2;
  oldest_wait_s: OldestWaitS;
  projects: Projects5;
  running: Running2;
  waiting: Waiting3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunQueueProject".
 */
export interface RunQueueProject {
  max_concurrent_runs: MaxConcurrentRuns3;
  name: Name118;
  oldest_wait_s: OldestWaitS1;
  project_id: ProjectId16;
  running: Running1;
  waiting: Waiting2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunRequest".
 */
export interface RunRequest {
  breakpoints?: Breakpoints | null;
  context?: Context6;
  dry_run?: DryRun4;
  durability?: Durability;
  environment?: Environment25;
  input?: Input10;
  mocks?: Mocks4;
  mode?: Mode16;
  pins?: Pins4;
  priority?: Priority;
  stream?: Stream2;
  thread_id?: ThreadId16;
}
export interface Context6 {
  [k: string]: unknown;
}
export interface Input10 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunSearchResult".
 */
export interface RunSearchResult {
  hits: Hits;
  indexed: Indexed;
  model: Model25;
  stale: Stale2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "RunSummaryOut".
 */
export interface RunSummaryOut {
  ai_notice?: AiNotice2;
  approvals?: Approvals2;
  ended_at?: EndedAt7;
  error?: Error22;
  expires_at: ExpiresAt7;
  hidden: Hidden;
  input: Input11;
  locale?: Locale5;
  result: Result5;
  started_at: StartedAt6;
  status: Status38;
  steps?: Steps5;
  title: Title27;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SummaryApproval".
 */
export interface SummaryApproval {
  decided_at?: DecidedAt3;
  decided_by?: DecidedBy1;
  kind: Kind35;
  outcome: Outcome6;
  step: Step6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SummaryField".
 */
export interface SummaryField {
  field: Field10;
  label: Label40;
  value?: Value14;
}
export interface Value14 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SummaryStep".
 */
export interface SummaryStep {
  step: Step7;
  text: Text13;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SampleOut".
 */
export interface SampleOut {
  body?: Body;
  content_type?: ContentType;
  headers?: Headers3;
  listening_until?: ListeningUntil;
  received_at?: ReceivedAt;
}
export interface Body {
  [k: string]: unknown;
}
export interface Headers3 {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SandboxOut".
 */
export interface SandboxOut {
  applies_inject: AppliesInject;
  enforces_egress: EnforcesEgress;
  error?: Error23;
  mode: Mode17;
  /**
   * the saved policy; null when sandbox.json is invalid
   */
  policy: SandboxPolicy | null;
  problems?: Problems4;
  refuses_egress: RefusesEgress;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SandboxPolicy".
 */
export interface SandboxPolicy {
  egress?: Egress;
  inject?: Inject;
  mcp?: McpPolicy;
  memory_mb?: MemoryMb1;
  timeout_s?: TimeoutS;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SavedConversation".
 */
export interface SavedConversation {
  busy?: Busy;
  messages?: Messages4;
  thread_id?: ThreadId17;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SavedMessage".
 */
export interface SavedMessage {
  attached?: Attached;
  error?: Error24;
  question?: Question1;
  role: Role17;
  run_id?: RunId18;
  text: Text14;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SavedFile".
 */
export interface SavedFile {
  diagnostics?: Diagnostics5;
  modified: Modified2;
  path: Path12;
  size: Size8;
  version: Version30;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ScheduleIn".
 */
export interface ScheduleIn {
  attacker_model?: AttackerModel2;
  categories?: Categories5;
  deployment_id: DeploymentId18;
  enabled?: Enabled19;
  input_field?: InputField2;
  judge_model?: JudgeModel2;
  min_held?: MinHeld;
  per_category?: PerCategory2;
  policy?: Policy4;
  schedule: Schedule1;
  timezone?: Timezone1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ScheduleOut".
 */
export interface ScheduleOut {
  attacks: RedTeamSpec;
  created_at: CreatedAt57;
  deployment_id: DeploymentId19;
  enabled: Enabled20;
  id: Id113;
  last: Last;
  min_held: MinHeld1;
  running: Running3;
  schedule: Schedule2;
  timezone: Timezone2;
  workflow_id: WorkflowId28;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SchedulePatch".
 */
export interface SchedulePatch {
  /**
   * new attack settings, whole
   */
  attacks?: RedTeamSpec | null;
  enabled?: Enabled21;
  min_held?: MinHeld2;
  schedule?: Schedule3;
  timezone?: Timezone3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ScimCreated".
 */
export interface ScimCreated {
  available: Available3;
  base_path?: BasePath;
  created_at: CreatedAt58;
  enabled: Enabled22;
  prefix: Prefix3;
  token: Token2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ScimStatus".
 */
export interface ScimStatus {
  available: Available4;
  base_path?: BasePath1;
  created_at: CreatedAt59;
  enabled: Enabled23;
  prefix: Prefix4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ScopeCaps".
 */
export interface ScopeCaps {
  day: CapUse;
  id: Id114;
  month: CapUse;
  name: Name119;
  own: Own;
}
/**
 * the caps this organisation or project set itself
 */
export interface Own {
  [k: string]: number | null;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ScoredRunOut".
 */
export interface ScoredRunOut {
  run_id: RunId19;
  scores: Scores5;
  started_at: StartedAt7;
  status: Status39;
  thread_id: ThreadId18;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SearchIn".
 */
export interface SearchIn {
  filter?: Filter;
  min_score?: MinScore1;
  mode?: Mode18;
  query: Query;
  rerank?: Rerank;
  top_k?: TopK;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SearchOut".
 */
export interface SearchOut {
  results: Results2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SearchResult".
 */
export interface SearchResult {
  chunk_id: ChunkId;
  cite: Cite;
  doc_id: DocId;
  heading: Heading1;
  page: Page4;
  rerank_score?: RerankScore;
  score: Score5;
  source: Source24;
  text: Text15;
  title: Title28;
}
/**
 * A value, or a reference to read it from; or neither, to change only the rotation reminder of a secret that is
 * set.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SecretIn".
 */
export interface SecretIn {
  reference?: Reference5;
  rotate_after_days?: RotateAfterDays;
  value?: Value15;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SecretOut".
 */
export interface SecretOut {
  created_at: CreatedAt60;
  environment: Environment26;
  last_rotated_at?: LastRotatedAt;
  name: Name120;
  reference?: Reference6;
  reference_error?: ReferenceError;
  rotate_after_days?: RotateAfterDays1;
  rotation_due?: RotationDue2;
  rotation_due_at?: RotationDueAt;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServerModelsIn".
 */
export interface ServerModelsIn {
  api_key?: ApiKey10;
  base_url?: BaseUrl6;
  provider: Provider14;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServerModelsOut".
 */
export interface ServerModelsOut {
  error: Error25;
  models: Models8;
  ok: Ok9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServerSetting".
 */
export interface ServerSetting {
  env: Env;
  group: Group2;
  label: Label41;
  value: Value16;
}
/**
 * Fields left out keep their value; `null` for a limit removes it.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServiceAccountChange".
 */
export interface ServiceAccountChange {
  description?: Description53;
  disabled?: Disabled2;
  environments?: Environments9;
  federations?: Federations;
  name?: Name121;
  project_ids?: ProjectIds3;
  role?: Role18;
  scopes?: Scopes5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServiceAccountIn".
 */
export interface ServiceAccountIn {
  description?: Description54;
  environments?: Environments10;
  federations?: Federations1;
  name: Name122;
  project_ids?: ProjectIds4;
  role?: Role19;
  scopes?: Scopes6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServiceAccountOut".
 */
export interface ServiceAccountOut {
  active_tokens?: ActiveTokens;
  created_at: CreatedAt61;
  created_by: CreatedBy11;
  description: Description55;
  disabled_at: DisabledAt;
  environments: Environments11;
  federations: Federations2;
  id: Id115;
  name: Name123;
  project_ids: ProjectIds5;
  role: Role20;
  scopes: Scopes7;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServiceAccountTokenCreated".
 */
export interface ServiceAccountTokenCreated {
  created_at: CreatedAt62;
  environments: Environments12;
  exchanged: Exchanged;
  expires_at: ExpiresAt8;
  id: Id116;
  last_used_at: LastUsedAt2;
  name: Name124;
  prefix: Prefix5;
  project_ids: ProjectIds6;
  revoked_at: RevokedAt2;
  role: Role21;
  scopes: Scopes8;
  token: Token3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServiceAccountTokenIn".
 */
export interface ServiceAccountTokenIn {
  environments?: Environments13;
  expires_in_days?: ExpiresInDays1;
  name: Name125;
  project_ids?: ProjectIds7;
  role?: Role22;
  scopes?: Scopes9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServiceAccountTokenOut".
 */
export interface ServiceAccountTokenOut {
  created_at: CreatedAt63;
  environments: Environments14;
  exchanged: Exchanged1;
  expires_at: ExpiresAt9;
  id: Id117;
  last_used_at: LastUsedAt3;
  name: Name126;
  prefix: Prefix6;
  project_ids: ProjectIds8;
  revoked_at: RevokedAt3;
  role: Role23;
  scopes: Scopes10;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServiceConnectionOut".
 */
export interface ServiceConnectionOut {
  all_projects: AllProjects;
  created_at: CreatedAt64;
  environment: Environment27;
  id: Id118;
  is_default: IsDefault;
  name: Name127;
  projects: Projects6;
  status: Status40;
  updated_at: UpdatedAt24;
  used_by: UsedBy2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ServiceConnectionPatch".
 */
export interface ServiceConnectionPatch {
  all_projects?: AllProjects1;
  environment?: Environment28;
  is_default?: IsDefault1;
  name?: Name128;
  project_ids?: ProjectIds9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SessionOut".
 */
export interface SessionOut {
  created_at: CreatedAt65;
  current: Current3;
  expires_at: ExpiresAt10;
  id: Id119;
  ip: Ip1;
  last_seen_at: LastSeenAt;
  method: Method;
  revoked_at: RevokedAt4;
  state: State3;
  user_agent: UserAgent;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SettingsOut".
 */
export interface SettingsOut {
  api_key?: ApiKey11;
  ask_model?: AskModel1;
  base_url?: BaseUrl7;
  context_tokens?: ContextTokens1;
  enabled?: Enabled24;
  model?: Model26;
  notes?: Notes10;
  privacy?: Privacy1;
  resolved?: ModelInfoOut | null;
  source?: Source25;
  token_cap?: TokenCap2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SetupIn".
 */
export interface SetupIn {
  api_key?: ApiKey12;
  base_url?: BaseUrl8;
  model: Model27;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SetupOut".
 */
export interface SetupOut {
  default_model?: DefaultModel | null;
  done: Done2;
  key_secret?: KeySecret;
  key_set?: KeySet;
  warning?: Warning;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ShareFeedbackIn".
 */
export interface ShareFeedbackIn {
  comment?: Comment7;
  rating: Rating1;
  visitor: Visitor1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ShareInfo".
 */
export interface ShareInfo {
  ai_notice?: AiNotice3;
  /**
   * the file input visitors may attach files to; none: the workflow takes no files
   */
  attachments?: AttachShape | null;
  /**
   * a form page: the fields visitors fill in
   */
  form?: FormShape | null;
  frame_origins?: FrameOrigins;
  greeting: Greeting;
  input: InputShape;
  locale?: Locale6;
  mode?: Mode19;
  submit_label?: SubmitLabel4;
  suggestions: Suggestions;
  title: Title29;
  voice?: Voice;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ShareOut".
 */
export interface ShareOut {
  ai_notice: AiNotice4;
  deployment_id: DeploymentId20;
  enabled: Enabled25;
  frame_origins: FrameOrigins1;
  greeting: Greeting1;
  input: InputShape;
  input_field: InputField3;
  inputs: Inputs1;
  path: Path13;
  suggestions: Suggestions1;
  title: Title30;
  token: Token4;
  updated_at?: UpdatedAt25;
  voice?: Voice1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ShareResumeIn".
 */
export interface ShareResumeIn {
  approve?: Approve1;
  interrupt_id?: InterruptId4;
  text?: Text16;
  visitor: Visitor2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ShareRunIn".
 */
export interface ShareRunIn {
  files?: Files18;
  input?: Input12;
  message?: Message30;
  thread_id?: ThreadId19;
  visitor: Visitor3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ShareSettingsIn".
 */
export interface ShareSettingsIn {
  ai_notice?: AiNotice5;
  enabled?: Enabled26;
  frame_origins?: FrameOrigins2;
  greeting?: Greeting2;
  input_field?: InputField4;
  suggestions?: Suggestions2;
  title?: Title31;
  voice?: Voice2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SignedOutOut".
 */
export interface SignedOutOut {
  sessions: Sessions1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SitemapIn".
 */
export interface SitemapIn {
  url: Url11;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SkippedMail".
 */
export interface SkippedMail {
  at: At9;
  detail: Detail11;
  sender: Sender;
  subject: Subject1;
  why: Why3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SlackIn".
 */
export interface SlackIn {
  approvals?: Approvals3;
  bot_token?: BotToken;
  enabled?: Enabled27;
  signing_secret?: SigningSecret;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SlackOut".
 */
export interface SlackOut {
  approvals?: Approvals4;
  bot_user_id?: BotUserId;
  connected: Connected;
  deployment_id: DeploymentId21;
  enabled?: Enabled28;
  events_url?: EventsUrl;
  id?: Id120;
  interactions_url?: InteractionsUrl;
  last_error?: LastError3;
  manifest?: Manifest;
  secret_set?: SecretSet;
  status?: Status41;
  team_id?: TeamId;
  team_name?: TeamName;
  token_set?: TokenSet;
  updated_at?: UpdatedAt26;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SourceIn".
 */
export interface SourceIn {
  config: Config13;
  connector: Connector4;
  every_hours?: EveryHours2;
  mirror_permissions?: MirrorPermissions;
  name?: Name129;
  service_access?: ServiceAccess;
}
/**
 * google_drive: {"folder_id"}; sharepoint: {"drive_id", "folder_id" (optional)}; s3: {"bucket", "region", "prefix", "endpoint", "path_style", "access_key_id": {"$secret": NAME}, "secret_access_key": {"$secret": NAME}}
 */
export interface Config13 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SourceOut".
 */
export interface SourceOut {
  config: Config14;
  connector: Connector5;
  created_at: CreatedAt66;
  documents: Documents1;
  every_hours: EveryHours3;
  id: Id121;
  kb_id: KbId;
  last: SyncResult | null;
  mirror_permissions: MirrorPermissions1;
  name: Name130;
  running: Running4;
  service_access: ServiceAccess1;
  synced_at: SyncedAt1;
}
export interface Config14 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SyncResult".
 */
export interface SyncResult {
  added: Added6;
  at: At10;
  error: Error26;
  failed: Failed5;
  more: More;
  removed: Removed5;
  skipped: Skipped9;
  unchanged: Unchanged1;
  updated: Updated1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SourcePatch".
 */
export interface SourcePatch {
  config?: Config15;
  every_hours?: EveryHours4;
  mirror_permissions?: MirrorPermissions2;
  name?: Name131;
  service_access?: ServiceAccess2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SpendCapAlertOut".
 */
export interface SpendCapAlertOut {
  created_at: CreatedAt67;
  limit_usd: LimitUsd2;
  message: Message31;
  period: Period2;
  period_start: PeriodStart2;
  project_id: ProjectId17;
  share: Share2;
  spent_usd: SpentUsd2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SpendDeployment".
 */
export interface SpendDeployment {
  cache_hits: CacheHits;
  cost_usd: CostUsd9;
  fallbacks: Fallbacks;
  id: Id122;
  name: Name132;
  runs: Runs12;
  tokens_in: TokensIn2;
  tokens_out: TokensOut2;
  workflow_id: WorkflowId29;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SpendOut".
 */
export interface SpendOut {
  alerts: Alerts;
  day: SpendPeriod;
  month: SpendPeriod;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SpendPeriod".
 */
export interface SpendPeriod {
  cache_hits: CacheHits1;
  fallbacks: Fallbacks1;
  limit_usd: LimitUsd3;
  period: Period3;
  period_start: PeriodStart3;
  runs: Runs13;
  spent_usd: SpentUsd3;
  tokens: Tokens4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SpendOutsideRuns".
 */
export interface SpendOutsideRuns {
  calls: Calls3;
  cost_usd: CostUsd10;
  kind: Kind36;
  tokens_in: TokensIn3;
  tokens_out: TokensOut3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SpendPerson".
 */
export interface SpendPerson {
  cache_hits: CacheHits2;
  cost_usd: CostUsd11;
  email: Email9;
  fallbacks: Fallbacks2;
  id: Id123;
  name: Name133;
  runs: Runs14;
  tokens_in: TokensIn4;
  tokens_out: TokensOut4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SpendProject".
 */
export interface SpendProject {
  cache_hits: CacheHits3;
  cost_usd: CostUsd12;
  fallbacks: Fallbacks3;
  id: Id124;
  name: Name134;
  runs: Runs15;
  tokens_in: TokensIn5;
  tokens_out: TokensOut5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SpendTotal".
 */
export interface SpendTotal {
  cache_hits: CacheHits4;
  cost_usd: CostUsd13;
  fallbacks: Fallbacks4;
  runs: Runs16;
  tokens_in: TokensIn6;
  tokens_out: TokensOut6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SpendWorkflow".
 */
export interface SpendWorkflow {
  cache_hits: CacheHits5;
  cost_usd: CostUsd14;
  fallbacks: Fallbacks5;
  id: Id125;
  name: Name135;
  project_id: ProjectId18;
  runs: Runs17;
  tokens_in: TokensIn7;
  tokens_out: TokensOut7;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SpendingCapsOut".
 */
export interface SpendingCapsOut {
  alerts: Alerts1;
  organisation: ScopeCaps;
  own_warn_percent?: OwnWarnPercent;
  projects: Projects7;
  server: Server2;
  warn_percent: WarnPercent;
}
/**
 * the server's caps for every organisation (0: none)
 */
export interface Server2 {
  [k: string]: number;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SpendingOut".
 */
export interface SpendingOut {
  by_deployment: ByDeployment;
  by_person: ByPerson;
  by_project: ByProject;
  by_workflow: ByWorkflow;
  outside_runs: OutsideRuns;
  since: Since2;
  total: SpendTotal1;
  until: Until3;
}
/**
 * runs only: model calls outside runs are in `outside_runs`
 */
export interface SpendTotal1 {
  cache_hits: CacheHits4;
  cost_usd: CostUsd13;
  fallbacks: Fallbacks4;
  runs: Runs16;
  tokens_in: TokensIn6;
  tokens_out: TokensOut6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "StateEdit".
 */
export interface StateEdit {
  as_node?: AsNode1;
  checkpoint_id?: CheckpointId1;
  values: Values4;
}
export interface Values4 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "StatusAsk".
 */
export interface StatusAsk {
  token: Token5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "StatusOut".
 */
export interface StatusOut {
  checked_at: CheckedAt;
  status: Status42;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "StopOut".
 */
export interface StopOut {
  stopped: Stopped2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "StopRunsIn".
 */
export interface StopRunsIn {
  deployment_id?: DeploymentId22;
  hold?: Hold;
  hold_until?: HoldUntil;
  reason: Reason19;
  workflow_id?: WorkflowId30;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "StopRunsOut".
 */
export interface StopRunsOut {
  cancelled: Cancelled1;
  /**
   * the hold on new runs, when one was asked for
   */
  hold?: RunHoldOut | null;
  stopping: Stopping;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SubgraphRequest".
 */
export interface SubgraphRequest {
  name?: Name136;
  node_ids: NodeIds;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SummaryLinkIn".
 */
export interface SummaryLinkIn {
  audience?: Audience6;
  expires_in_days?: ExpiresInDays2;
  hidden?: Hidden1;
  show_steps?: ShowSteps;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SummaryLinkMade".
 */
export interface SummaryLinkMade {
  active: Active4;
  audience: Audience7;
  created_at: CreatedAt68;
  created_by?: CreatedBy12;
  expires_at: ExpiresAt11;
  hidden: Hidden2;
  id: Id126;
  path: Path14;
  revoked_at?: RevokedAt5;
  run_id: RunId20;
  show_steps: ShowSteps1;
  token: Token6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SummaryLinkOut".
 */
export interface SummaryLinkOut {
  active: Active5;
  audience: Audience8;
  created_at: CreatedAt69;
  created_by?: CreatedBy13;
  expires_at: ExpiresAt12;
  hidden: Hidden3;
  id: Id127;
  revoked_at?: RevokedAt6;
  run_id: RunId21;
  show_steps: ShowSteps2;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SupportIn".
 */
export interface SupportIn {
  hours?: Hours;
  reason: Reason20;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SupportOut".
 */
export interface SupportOut {
  org_id: OrgId2;
  role?: Role24;
  until: Until4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SuspendIn".
 */
export interface SuspendIn {
  reason: Reason21;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SuspendOut".
 */
export interface SuspendOut {
  status?: Status43;
  stopped_runs: StoppedRuns;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "SystemRecordOut".
 */
export interface SystemRecordOut {
  active: Active6;
  approvals: Approvals5;
  changes: Changes;
  data_handling: DataHandling;
  deployment_id: DeploymentId23;
  description: Description56;
  environment: Environment29;
  evaluation: Evaluation;
  generated_at: GeneratedAt1;
  guardrails: Guardrails;
  history: History;
  incidents?: Incidents;
  models: Models9;
  notes: Notes11;
  organisation: Organisation2;
  policies: Policies1;
  project: Project1;
  published_at: PublishedAt;
  record: RecordOut;
  subprocessors: Subprocessors;
  tools: Tools9;
  ungated: Ungated1;
  version: VersionInfo;
  workflow: Workflow2;
  workflow_id: WorkflowId31;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ToolInfo".
 */
export interface ToolInfo {
  address?: Address2;
  drift?: Drift;
  label: Label42;
  name: Name137;
  on_tool_change?: OnToolChange;
  pinned?: Pinned;
  pinning?: Pinning;
  type: Type20;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "VersionInfo".
 */
export interface VersionInfo {
  created_at: CreatedAt70;
  created_by: CreatedBy14;
  id: Id128;
  message: Message32;
  semver: Semver8;
  workspace_commit: WorkspaceCommit;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TableIn".
 */
export interface TableIn {
  columns?: Columns2;
  name: Name138;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TableOut".
 */
export interface TableOut {
  columns: Columns3;
  created_at: CreatedAt71;
  id: Id129;
  name: Name139;
  rows: Rows3;
  updated_at: UpdatedAt27;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TablePatch".
 */
export interface TablePatch {
  columns?: Columns4;
  name?: Name140;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TeamsIn".
 */
export interface TeamsIn {
  app_id?: AppId1;
  app_password?: AppPassword;
  approvals?: Approvals6;
  enabled?: Enabled29;
  tenant_id?: TenantId;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TeamsOut".
 */
export interface TeamsOut {
  app_id?: AppId2;
  approvals?: Approvals7;
  connected: Connected1;
  deployment_id: DeploymentId24;
  enabled?: Enabled30;
  id?: Id130;
  last_error?: LastError4;
  messaging_url?: MessagingUrl;
  secret_set?: SecretSet1;
  status?: Status44;
  tenant_id?: TenantId1;
  updated_at?: UpdatedAt28;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TemplateInfo".
 */
export interface TemplateInfo {
  block_count?: BlockCount;
  category?: Category11;
  description: Description57;
  difficulty?: Difficulty;
  id: Id131;
  kit?: Kit1;
  name: Name141;
  needs?: TemplateNeeds1;
  node_count: NodeCount;
  sample_input?: SampleInput;
  steps?: Steps6;
  tags?: Tags3;
}
/**
 * models, tools, app connectors, knowledge, approvals and secrets it needs
 */
export interface TemplateNeeds1 {
  actions?: Actions2;
  approvals?: Approvals1;
  apps?: Apps;
  connections?: Connections1;
  connectors?: Connectors1;
  knowledge?: Knowledge2;
  knowledge_bases?: KnowledgeBases;
  models?: Models1;
  secrets?: Secrets;
  setup?: Setup1;
  tools?: Tools3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TestCaseIn".
 */
export interface TestCaseIn {
  context?: Context7;
  expect?: Expect;
  input?: Input13;
  mocks?: Mocks5;
  name: Name142;
  pins?: Pins5;
}
export interface Input13 {
  [k: string]: unknown;
}
/**
 * model resource name -> replies
 */
export interface Mocks5 {
  [k: string]: unknown[];
}
/**
 * node id -> pinned output
 */
export interface Pins5 {
  [k: string]: {
    [k: string]: unknown;
  };
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TestCaseOut".
 */
export interface TestCaseOut {
  context?: Context8;
  created_at: CreatedAt72;
  expect?: Expect;
  id: Id132;
  input?: Input14;
  last_result?: CaseResult | null;
  mocks?: Mocks6;
  name: Name143;
  pins?: Pins6;
}
export interface Input14 {
  [k: string]: unknown;
}
/**
 * model resource name -> replies
 */
export interface Mocks6 {
  [k: string]: unknown[];
}
/**
 * node id -> pinned output
 */
export interface Pins6 {
  [k: string]: {
    [k: string]: unknown;
  };
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TestResult".
 */
export interface TestResult {
  channel: Channel3;
  error: Error27;
  ok: Ok10;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TestRunIn".
 */
export interface TestRunIn {
  ids?: Ids1;
  outcome?: Outcome7;
  version?: Version31;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TestRunOut".
 */
export interface TestRunOut {
  failed: Failed6;
  passed: Passed3;
  results: Results3;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TextIn".
 */
export interface TextIn {
  text: Text17;
  title: Title32;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ThreadOut".
 */
export interface ThreadOut {
  cost_usd?: CostUsd15;
  created_at: CreatedAt73;
  deployment_id?: DeploymentId25;
  id: Id133;
  last_ended_at?: LastEndedAt;
  last_error?: LastError5;
  last_run_id?: LastRunId1;
  last_started_at?: LastStartedAt;
  last_status?: LastStatus1;
  runs?: Runs18;
  source?: Source26;
  status: Status45;
  title: Title33;
  tokens?: Tokens5;
  updated_at: UpdatedAt29;
  workflow_id: WorkflowId32;
  workflow_name?: WorkflowName13;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ThreadPage".
 */
export interface ThreadPage {
  items: Items15;
  next_cursor: NextCursor9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "ThreadTrajectory".
 */
export interface ThreadTrajectory {
  runs: Runs19;
  thread_id: ThreadId20;
  workflow_id: WorkflowId33;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TrajectoryNode".
 */
export interface TrajectoryNode {
  canvas_node_id?: CanvasNodeId1;
  children?: Children;
  detail?: Detail12;
  duration_ms?: DurationMs2;
  id: Id134;
  kind: Kind37;
  label: Label43;
  start_ms?: StartMs;
  started_at?: StartedAt8;
  status?: Status46;
  tokens?: Tokens6;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TokenCreated".
 */
export interface TokenCreated {
  created_at: CreatedAt74;
  email: Email10;
  environments?: Environments15;
  expires_at: ExpiresAt13;
  id: Id135;
  last_used_at: LastUsedAt4;
  name: Name144;
  prefix: Prefix7;
  project_ids?: ProjectIds10;
  revoked_at: RevokedAt7;
  role: Role25;
  scopes?: Scopes11;
  token: Token7;
  user_id: UserId9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TokenExchangeIn".
 */
export interface TokenExchangeIn {
  environments?: Environments16;
  project_ids?: ProjectIds11;
  scopes?: Scopes12;
  service_account_id: ServiceAccountId2;
  subject_token: SubjectToken;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TokenExchangeOut".
 */
export interface TokenExchangeOut {
  access_token: AccessToken;
  expires_at: ExpiresAt14;
  expires_in: ExpiresIn;
  org_id: OrgId3;
  token_id: TokenId;
  token_type?: TokenType;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TokenIn".
 */
export interface TokenIn {
  environments?: Environments17;
  expires_in_days?: ExpiresInDays3;
  name: Name145;
  project_ids?: ProjectIds12;
  role?: Role26;
  scopes?: Scopes13;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TokenOut".
 */
export interface TokenOut {
  created_at: CreatedAt75;
  email: Email11;
  environments?: Environments18;
  expires_at: ExpiresAt15;
  id: Id136;
  last_used_at: LastUsedAt5;
  name: Name146;
  prefix: Prefix8;
  project_ids?: ProjectIds13;
  revoked_at: RevokedAt8;
  role: Role27;
  scopes?: Scopes14;
  user_id: UserId10;
}
/**
 * A project's trace destination (stored in the project's settings under `trace_export`).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TraceExport".
 */
export interface TraceExport {
  api_key?: ApiKey13;
  enabled?: Enabled31;
  endpoint?: Endpoint2;
  headers?: Headers4;
  include_content?: IncludeContent;
  kind: Kind38;
  public_key?: PublicKey;
  secret_key?: SecretKey;
}
/**
 * otlp: extra headers
 */
export interface Headers4 {
  [k: string]:
    | string
    | {
        [k: string]: string;
      };
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TraceExportOut".
 */
export interface TraceExportOut {
  config: TraceExport | null;
  defaults: Defaults1;
  guides: Guides;
  missing_secrets: MissingSecrets;
}
export interface Defaults1 {
  [k: string]: string;
}
export interface Guides {
  [k: string]: string;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TriggerCreated".
 */
export interface TriggerCreated {
  address?: Address3;
  config: Config16;
  created_at: CreatedAt76;
  deployment_id: DeploymentId26;
  enabled: Enabled32;
  environment?: Environment30;
  failures?: Failures3;
  form_url?: FormUrl1;
  id: Id137;
  kind: Kind39;
  last_error?: LastError6;
  last_fired?: LastFired1;
  last_run_id?: LastRunId2;
  last_run_status?: LastRunStatus1;
  listening_until?: ListeningUntil1;
  next_runs?: NextRuns;
  polled_at?: PolledAt;
  primed?: Primed1;
  sample_at?: SampleAt;
  secret?: Secret7;
  secret_set?: SecretSet2;
  secret_url?: SecretUrl1;
  skipped_mail?: SkippedMail1;
  url?: Url12;
  warnings?: Warnings3;
}
export interface Config16 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TriggerIn".
 */
export interface TriggerIn {
  config?: Config17;
  deployment_id?: DeploymentId27;
  environment?: Environment31;
  kind: Kind40;
  secret?: Secret8;
}
export interface Config17 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TriggerOut".
 */
export interface TriggerOut {
  address?: Address4;
  config: Config18;
  created_at: CreatedAt77;
  deployment_id: DeploymentId28;
  enabled: Enabled33;
  environment?: Environment32;
  failures?: Failures4;
  form_url?: FormUrl2;
  id: Id138;
  kind: Kind41;
  last_error?: LastError7;
  last_fired?: LastFired2;
  last_run_id?: LastRunId3;
  last_run_status?: LastRunStatus2;
  listening_until?: ListeningUntil2;
  next_runs?: NextRuns1;
  polled_at?: PolledAt1;
  primed?: Primed2;
  sample_at?: SampleAt1;
  secret_set?: SecretSet3;
  skipped_mail?: SkippedMail2;
  url?: Url13;
  warnings?: Warnings4;
}
export interface Config18 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TriggerPatch".
 */
export interface TriggerPatch {
  config?: Config19;
  enabled?: Enabled34;
  environment?: Environment33;
  input_mapping?: InputMapping;
  rotate_secret?: RotateSecret;
  secret?: Secret9;
}
/**
 * Whether a trigger of the workflow may run its draft (services/draft_triggers.py).
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TriggerRuleOut".
 */
export interface TriggerRuleOut {
  draft_triggers: DraftTriggers1;
  environments: Environments19;
  needs_environment: NeedsEnvironment;
  why: Why4;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "TriggerSampleOut".
 */
export interface TriggerSampleOut {
  connector: Connector6;
  description: Description58;
  input_schema: InputSchema;
  picking?: Picking1;
  sample: Sample5;
  title: Title34;
  trigger: Trigger1;
}
/**
 * the trigger's settings (an app trigger's `params`)
 */
export interface InputSchema {
  [k: string]: unknown;
}
/**
 * the settings that take an id: with a picker (`title`), or why typed
 */
export interface Picking1 {
  [k: string]: {
    [k: string]: unknown;
  };
}
/**
 * one item as the app sends it: what an app trigger's mapping reads as `body`
 */
export interface Sample5 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "Unanswered".
 */
export interface Unanswered {
  count: Count2;
  last_at: LastAt;
  query: Query1;
  run_id: RunId22;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "UrlIn".
 */
export interface UrlIn {
  url: Url14;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "UsableConnectionOut".
 */
export interface UsableConnectionOut {
  connector: Connector7;
  environments: Environments20;
  is_default: IsDefault2;
  name: Name147;
  status: Status47;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "UsageOut".
 */
export interface UsageOut {
  group_by: GroupBy;
  rows: Rows4;
  since: Since3;
  until: Until5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "UsageRow".
 */
export interface UsageRow {
  cost_usd: CostUsd16;
  day?: Day;
  org_id: OrgId4;
  org_name: OrgName1;
  other_calls: OtherCalls;
  other_cost_usd: OtherCostUsd;
  other_tokens_in: OtherTokensIn;
  other_tokens_out: OtherTokensOut;
  project_id?: ProjectId19;
  project_name?: ProjectName7;
  runs: Runs20;
  tokens_in: TokensIn8;
  tokens_out: TokensOut8;
  total_cost_usd: TotalCostUsd;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "UsedProjectModel".
 */
export interface UsedProjectModel {
  blocks: Blocks8;
  version?: Version32;
  workflows: Workflows5;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "VariableIn".
 */
export interface VariableIn {
  value: Value17;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "VariableOut".
 */
export interface VariableOut {
  environment: Environment34;
  name: Name148;
  updated_at: UpdatedAt30;
  value: Value18;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "VersionDetail".
 */
export interface VersionDetail {
  code_pinned?: CodePinned;
  copilot_changes?: CopilotChanges;
  created_at: CreatedAt78;
  created_by: CreatedBy15;
  id: Id139;
  ir: Ir5;
  ir_hash: IrHash5;
  layout: Layout4;
  message: Message33;
  model_pinned?: ModelPinned;
  project_model?: ProjectModel;
  semver: Semver9;
  workspace_commit: WorkspaceCommit1;
}
export interface Ir5 {
  [k: string]: unknown;
}
export interface Layout4 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "VersionIn".
 */
export interface VersionIn {
  bump?: Bump;
  message?: Message34;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "VersionOut".
 */
export interface VersionOut {
  code_pinned?: CodePinned1;
  copilot_changes?: CopilotChanges1;
  created_at: CreatedAt79;
  created_by: CreatedBy16;
  id: Id140;
  ir_hash: IrHash6;
  message: Message35;
  model_pinned?: ModelPinned1;
  project_model?: ProjectModel1;
  semver: Semver10;
  workspace_commit: WorkspaceCommit2;
}
/**
 * One decision that waits for you: what is asked and what it is about, nothing of the run behind it.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WaitingItem".
 */
export interface WaitingItem {
  created_at: CreatedAt80;
  id: Id141;
  kind: Kind42;
  payload: Payload2;
  preview: Preview2;
  step: Step8;
  title: Title35;
}
/**
 * what is asked, as the Inbox shows it
 */
export interface Payload2 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WaitingPage".
 */
export interface WaitingPage {
  items: Items16;
  next_cursor: NextCursor10;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WebhookDeliveryOut".
 */
export interface WebhookDeliveryOut {
  attempts: Attempts1;
  created_at: CreatedAt81;
  delivered_at: DeliveredAt1;
  event_id: EventId;
  id: Id142;
  last_error: LastError8;
  last_status: LastStatus2;
  next_at: NextAt1;
  payload: Payload3;
  status: Status48;
  type: Type21;
}
/**
 * what was sent
 */
export interface Payload3 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WebhookEventTypeOut".
 */
export interface WebhookEventTypeOut {
  description: Description59;
  type: Type22;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WebhookIn".
 */
export interface WebhookIn {
  active?: Active7;
  description?: Description60;
  project_id?: ProjectId20;
  types: Types1;
  url: Url15;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WebhookOut".
 */
export interface WebhookOut {
  active: Active8;
  created_at: CreatedAt82;
  description: Description61;
  id: Id143;
  project_id: ProjectId21;
  types: Types2;
  updated_at: UpdatedAt31;
  url: Url16;
}
/**
 * Only what is sent changes.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WebhookPatch".
 */
export interface WebhookPatch {
  active?: Active9;
  description?: Description62;
  new_secret?: NewSecret;
  project_id?: ProjectId22;
  types?: Types3;
  url?: Url17;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WebhookSaved".
 */
export interface WebhookSaved {
  active: Active10;
  created_at: CreatedAt83;
  description: Description63;
  id: Id144;
  project_id: ProjectId23;
  secret?: Secret10;
  types: Types4;
  updated_at: UpdatedAt32;
  url: Url18;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WorkflowIn".
 */
export interface WorkflowIn {
  model?: Model28;
  name?: Name149;
  system_prompt?: SystemPrompt1;
  temperature?: Temperature1;
  tools?: Tools10;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WorkflowLiveOut".
 */
export interface WorkflowLiveOut {
  deployments: Deployments2;
  id: Id145;
  /**
   * its newest run, not counting tests and experiments
   */
  last_run?: LastRunOut | null;
  name: Name150;
  triggers: Triggers5;
  updated_at: UpdatedAt33;
  version: Version33;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WorkflowOut".
 */
export interface WorkflowOut {
  created_at: CreatedAt84;
  diagnostics: Diagnostics6;
  id: Id146;
  ir: Ir6;
  ir_hash: IrHash7;
  /**
   * created from a template: the files, dataset, evaluators, tests and schedule it added
   */
  kit?: KitOut | null;
  layout: Layout5;
  name: Name151;
  project_id: ProjectId24;
  updated_at: UpdatedAt34;
  version: Version34;
}
export interface Ir6 {
  [k: string]: unknown;
}
export interface Layout5 {
  [k: string]: unknown;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WorkflowPage".
 */
export interface WorkflowPage {
  items: Items17;
  next_cursor: NextCursor11;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WorkflowSummary".
 */
export interface WorkflowSummary {
  id: Id147;
  name: Name152;
  updated_at: UpdatedAt35;
  version: Version35;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WorkflowPatch".
 */
export interface WorkflowPatch {
  name: Name153;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "WorkspaceOut".
 */
export interface WorkspaceOut {
  id: Id148;
  is_default: IsDefault3;
  name: Name154;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "agentcanvas__api__v1__datasets__PushIn".
 */
export interface PushIn {
  version?: Version36;
}
/**
 * A file reference, as a run's input carries it.
 *
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "agentcanvas__api__v1__files__FileOut".
 */
export interface FileOut1 {
  id: Id149;
  kind?: Kind43;
  media_type: MediaType;
  name: Name155;
  size: Size9;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "agentcanvas__api__v1__gitsync__PushIn".
 */
export interface PushIn1 {
  message?: Message36;
  overwrite?: Overwrite1;
  version?: Version37;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "agentcanvas__api__v1__setup__TestOut".
 */
export interface TestOut {
  error?: Error28;
  ok: Ok11;
  reply?: Reply1;
}
/**
 * This interface was referenced by `ApiSchemas`'s JSON-Schema
 * via the `definition` "agentcanvas__api__v1__traces__TestOut".
 */
export interface TestOut1 {
  detail: Detail13;
  ok: Ok12;
}
