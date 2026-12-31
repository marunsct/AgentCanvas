<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: schemas

Every request and answer body of the API, by the name the generated clients give it (Python `agentcanvas_client.models`, TypeScript `@agentcanvas/client`). A field may be added to any of them in a later release: read the fields you need and ignore the others ([API conventions](../api.md)).

## AbortIn { #abortin }

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string |  | why it is stopped (the rollout and audit log keep it) Default `""`. |

## AcceptIn { #acceptin }

| Field | Type | Required | Description |
|---|---|---|---|
| `commands` | array of integer or null |  | the indices of the changes to apply; null = all |
| `files` | array of integer or null |  | the indices of the files to write; null = all |
| `notes` | boolean |  | add the proposal's notes to the project's Copilot notes Default `true`. |
| `tests` | array of integer or null |  | the indices of the tests to save; null = all |
| `triggers` | array of integer or null |  | the indices of the triggers to make, switched off; null = all |

## AcceptOut { #acceptout }

| Field | Type | Required | Description |
|---|---|---|---|
| `workflow` | [`CommandResult`](#commandresult) or null | yes | the saved draft and the inverse batch (one undo step); null when no change was kept |

## ActionConnectionIn { #actionconnectionin }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object |  | smtp: host, port, security (starttls\|tls\|none), username, from. http_auth: scheme (bearer\|api_key\|basic), hosts (where the key may be sent), header (api_key), username (basic), test_url. slack_webhook, teams_webhook: channel (shown only). slack_bot: channel (where steps post unless they say). webhook: allow_private_network. imap: host, port, security (tls\|starttls), username, address (where people send mail; the user name when it is an address). The host of a webhook's address is kept as host. |
| `environment` | string or null |  | the environment this is the connection of (e.g. prod), replacing every environment's of the same name there; null: every environment's |
| `kind` | one of `"smtp"`, `"http_auth"`, `"slack_webhook"`, `"slack_bot"`, `"teams_webhook"`, `"webhook"`, `"imap"` | yes | smtp: an e-mail server; http_auth: how to sign in to a web API; slack_webhook: a Slack incoming webhook; slack_bot: a Slack app's bot token; teams_webhook: a Teams workflow webhook; webhook: any address that takes messages and rows as JSON (Zapier, Make, Power Automate…); imap: a mailbox e-mail triggers read |
| `name` | string | yes | how steps name it, e.g. Support mailbox |
| `secret` | object of string |  | smtp: password; http_auth: token (bearer, api_key) or password (basic); slack_webhook, teams_webhook: url; slack_bot: token (xoxb-…); webhook: url and an optional token (sent as a bearer token); imap: password |

## ActionConnectionOut { #actionconnectionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object | yes |  |
| `created_at` | string (date-time) | yes |  |
| `environment` | string or null | yes | null: every environment's; else that environment's own |
| `id` | string | yes |  |
| `kind` | string | yes |  |
| `kind_label` | string | yes | the kind in plain words |
| `name` | string | yes |  |
| `needs` | string or null | yes | what it still needs before a step can use it, in plain words |
| `secrets_set` | array of string | yes | which secrets are set (never their values) |
| `status` | string | yes | untested, ok or failed: how its last test went |
| `status_detail` | string or null | yes |  |
| `steps` | array of string | yes | the step types that can use it |
| `updated_at` | string (date-time) | yes |  |

## ActionConnectionPatch { #actionconnectionpatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object or null |  | the whole of its settings (replaces them) |
| `name` | string or null |  |  |
| `secret` | object of string or null |  | secrets to set; one left out stays as it is, an empty value removes it |

## ActionConnectionTest { #actionconnectiontest }

| Field | Type | Required | Description |
|---|---|---|---|
| `error` | string or null | yes |  |
| `ok` | boolean | yes |  |

## ActivityMessage { #activitymessage }

Structured progress that is not conversation content, materialised as a
message so it keeps its place in the sequence. Stands alone rather than
composing BaseMessage, because its content is an object rather than a
string.

| Field | Type | Required | Description |
|---|---|---|---|
| `activityType` | string | yes |  |
| `content` | object | yes |  |
| `id` | string | yes |  |
| `metadata` | object or null |  |  |
| `role` | `"activity"` |  | Default `"activity"`. |
| `subagentRunId` | string or null |  |  |

## AddNode { #addnode }

| Field | Type | Required | Description |
|---|---|---|---|
| `index` | integer or null |  |  |
| `node` | [`Node`](#node) | yes |  |
| `op` | `"AddNode"` |  | Default `"AddNode"`. |

## AddResource { #addresource }

| Field | Type | Required | Description |
|---|---|---|---|
| `index` | integer or null |  |  |
| `op` | `"AddResource"` |  | Default `"AddResource"`. |
| `resource` | [`Resource`](#resource) | yes |  |

## AddToDataset { #addtodataset }

| Field | Type | Required | Description |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `reference` | object | yes | the corrected output: channel -&gt; expected value |

## AdvanceIn { #advancein }

| Field | Type | Required | Description |
|---|---|---|---|
| `message` | string |  | said in the release history when it completes Default `""`. |

## AgentCodeOut { #agentcodeout }

| Field | Type | Required | Description |
|---|---|---|---|
| `code` | string | yes |  |
| `export_problems` | array of string | yes |  |
| `file` | string |  | Default `"agent.py"`. |
| `framework` | string | yes |  |
| `gaps` | array of [`DesignGapOut`](#designgapout) |  |  |
| `label` | string | yes |  |
| `problems` | array of string | yes |  |

## AgentFrameworkOut { #agentframeworkout }

| Field | Type | Required | Description |
|---|---|---|---|
| `api` | string | yes |  |
| `hosted` | boolean |  | Default `false`. |
| `id` | string | yes |  |
| `installed` | boolean | yes |  |
| `label` | string | yes |  |
| `own_env` | boolean | yes |  |
| `packages` | array of string | yes |  |
| `structured_output` | boolean | yes |  |

## AgentSpecExport { #agentspecexport }

| Field | Type | Required | Description |
|---|---|---|---|
| `report` | array of string | yes |  |
| `spec` | object | yes |  |

## AgentSpecImport { #agentspecimport }

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string or null |  |  |
| `spec` | object | yes |  |

## AgentSpecImported { #agentspecimported }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `diagnostics` | array of [`Diagnostic`](#diagnostic) | yes |  |
| `id` | string | yes |  |
| `ir` | object | yes |  |
| `ir_hash` | string | yes |  |
| `kit` | [`KitOut`](#kitout) or null |  | created from a template: the files, dataset, evaluators, tests and schedule it added |
| `layout` | object | yes |  |
| `name` | string | yes |  |
| `project_id` | string | yes |  |
| `report` | array of string | yes |  |
| `updated_at` | string (date-time) | yes |  |
| `version` | integer | yes |  |

## AgUiToolCall { #aguitoolcall }

A call an assistant message made. Carries no subagent attribution of its
own and inherits its containing message's, since several calls can share
one parent.

| Field | Type | Required | Description |
|---|---|---|---|
| `encryptedValue` | string or null |  |  |
| `function` | [`FunctionCall`](#functioncall) | yes |  |
| `id` | string | yes |  |
| `metadata` | object or null |  |  |
| `type` | `"function"` |  | Default `"function"`. |

## AlertOut { #alertout }

| Field | Type | Required | Description |
|---|---|---|---|
| `baseline` | number or null | yes |  |
| `created_at` | string (date-time) | yes |  |
| `deployment_id` | string | yes |  |
| `evaluator` | string | yes |  |
| `id` | string | yes |  |
| `kind` | string | yes |  |
| `message` | string | yes |  |
| `resolved_at` | string (date-time) or null | yes |  |
| `value` | number | yes |  |

## AnnotateIn { #annotatein }

| Field | Type | Required | Description |
|---|---|---|---|
| `add_to_dataset` | [`AddToDataset`](#addtodataset) or null |  |  |
| `comment` | string |  | Default `""`. |
| `scores` | object of number | yes | criterion -&gt; points (1..scale) |

## AnnotationOut { #annotationout }

| Field | Type | Required | Description |
|---|---|---|---|
| `comment` | string | yes |  |
| `created_at` | string (date-time) | yes |  |
| `reviewer` | string | yes |  |
| `scores` | object of number | yes |  |

## ApiEndUserIn { #apienduserin }

| Field | Type | Required | Description |
|---|---|---|---|
| `user_id` | string or null |  | the `user_id` you sent with their runs; left out by a person signed in with OAuth (their own) |

## ApiResult { #apiresult }

| Field | Type | Required | Description |
|---|---|---|---|
| `continued_as` | string or null |  | for a paused run whose pause was answered since: the id of the run that went on from it (the newest, when it paused again), which GET answers too |
| `continued_status` | one of `"success"`, `"interrupted"`, `"error"`, `"cancelled"`, `"running"` or null |  | how the run named in `continued_as` is |
| `error` | string or null |  |  |
| `generated_by` | [`GeneratedBy`](#generatedby) |  | marks the output as AI-generated (AI Act Art. 50) |
| `interrupts` | array of object |  |  |
| `output` | object or null |  |  |
| `run_id` | string | yes |  |
| `status` | one of `"success"`, `"interrupted"`, `"error"`, `"cancelled"`, `"running"` | yes |  |
| `thread_id` | string | yes |  |

## ApiResumeIn { #apiresumein }

| Field | Type | Required | Description |
|---|---|---|---|
| `callback_url` | string or null |  | an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret |
| `interrupt_id` | string or null |  | the pause this answers (an id from the run's interrupts); may be left out only while one waits |
| `value` | any |  |  |

## ApiRunIn { #apirunin }

| Field | Type | Required | Description |
|---|---|---|---|
| `callback_url` | string or null |  | an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret |
| `context` | object |  |  |
| `input` | object |  |  |
| `metadata` | object of string |  | labels for this run; online evaluators can filter on them |
| `thread_id` | string or null |  | continue a conversation this deployment started |
| `user_id` | string or null |  | your end user's id; context fields with source 'user' get api:&lt;deployment&gt;:&lt;user_id&gt; |

## AppCard { #appcard }

| Field | Type | Required | Description |
|---|---|---|---|
| `category` | string | yes |  |
| `description` | string | yes |  |
| `environment` | string | yes | the deployment's environment (prod, staging…) |
| `icon` | string | yes |  |
| `id` | string | yes |  |
| `mode` | string | yes |  |
| `title` | string | yes |  |

## AppInfo { #appinfo }

| Field | Type | Required | Description |
|---|---|---|---|
| `ai_notice` | string | yes | always shown: tells people they are using an AI |
| `category` | string | yes |  |
| `chat` | [`InputShape`](#inputshape) or null |  | a chat app: the input each message goes to |
| `description` | string | yes |  |
| `environment` | string | yes | the deployment's environment (prod, staging…) |
| `form` | [`FormShape`](#formshape) | yes |  |
| `icon` | string | yes |  |
| `id` | string | yes |  |
| `mode` | string | yes |  |
| `output_layout` | array of [`LayoutItem`](#layoutitem) | yes |  |
| `submit_label` | string | yes |  |
| `title` | string | yes |  |

## AppliedTrigger { #appliedtrigger }

| Field | Type | Required | Description |
|---|---|---|---|
| `enabled` | boolean | yes |  |
| `form_url` | string or null |  | a form: its page (`/f/<token>`), for builders only |
| `id` | string | yes |  |
| `kind` | string | yes |  |
| `secret` | string or null |  | what the sending app checks with, shown this once |
| `secret_url` | string or null |  | a secret address: where to POST, shown this once |
| `url` | string or null |  | a webhook or mail service: where it posts |

## ApplyIn { #applyin }

| Field | Type | Required | Description |
|---|---|---|---|
| `answers` | object |  | question id -&gt; answer: a choice's value, text, e-mail addresses, a connection's id, a knowledge base's name, a time (HH:MM), a time zone, or a channel or folder of an app (its id, or an object with the question's `fields`) |
| `name` | string or null |  | the workflow's name (default: the wizard's) |

## AppResultOut { #appresultout }

| Field | Type | Required | Description |
|---|---|---|---|
| `answer` | string |  | Default `""`. |
| `error` | string or null |  | what went wrong, in a sentence (details stay with the builders) |
| `note` | string or null |  |  |
| `questions` | array of object |  | what the run asks you: [{id, question}] |
| `result` | array of [`ResultItem`](#resultitem) |  |  |
| `run_id` | string | yes |  |
| `status` | string | yes | running, success, interrupted, error or cancelled |
| `thread_id` | string | yes |  |
| `waiting` | string or null |  | approval or timer: it waits, not for you |

## AppResumeIn { #appresumein }

| Field | Type | Required | Description |
|---|---|---|---|
| `interrupt_id` | string or null |  | the question this answers |
| `text` | string | yes | the answer |

## Approval { #approval }

| Field | Type | Required | Description |
|---|---|---|---|
| `deciders` | string | yes | who may decide |
| `label` | string | yes |  |
| `step` | string | yes |  |
| `what` | string | yes | what a person approves or answers |

## ApprovalIn { #approvalin }

| Field | Type | Required | Description |
|---|---|---|---|
| `approved` | boolean or null |  | true: on the approved list; false: off it; null: unchanged |
| `blocked` | boolean or null |  | true: refused whatever the list says; null: unchanged |
| `model_id` | string | yes |  |

## ApprovalOut { #approvalout }

| Field | Type | Required | Description |
|---|---|---|---|
| `at` | string (date-time) | yes |  |
| `comment` | string |  | Default `""`. |
| `email` | string or null | yes |  |
| `user_id` | string | yes |  |

## ApproveOut { #approveout }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | string or null |  | shown once: when the release created the deployment's first key |
| `deployment` | [`DeploymentOut`](#deploymentout) or null |  | the deployment, once the last approval released it |
| `request` | [`ReleaseRequestOut`](#releaserequestout) | yes |  |

## AppRunIn { #apprunin }

| Field | Type | Required | Description |
|---|---|---|---|
| `files` | array of string |  | ids of files you uploaded to this app |
| `input` | object |  | a form app: the form's values |
| `message` | string or null |  | a chat app: the message |
| `thread_id` | string or null |  | a chat app: continue one of your conversations |

## AppRunOut { #apprunout }

| Field | Type | Required | Description |
|---|---|---|---|
| `ended_at` | string (date-time) or null |  |  |
| `run_id` | string | yes |  |
| `started_at` | string (date-time) | yes |  |
| `status` | string | yes |  |
| `thread_id` | string | yes |  |
| `title` | string or null |  | what the run was started with, shortened |

## AppSettingsIn { #appsettingsin }

| Field | Type | Required | Description |
|---|---|---|---|
| `audience` | one of `"org"`, `"project"`, `"link"` or null |  |  |
| `category` | string or null |  |  |
| `description` | string or null |  |  |
| `enabled` | boolean or null |  |  |
| `icon` | string or null |  |  |
| `mode` | one of `"form"`, `"chat"` or null |  |  |
| `output_layout` | array of [`LayoutItem`](#layoutitem) or null |  |  |
| `submit_label` | string or null |  |  |
| `title` | string or null |  |  |

## AppSettingsOut { #appsettingsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `audience` | string | yes | org: every member; project: the project's members; link: who has the address |
| `can_chat` | boolean | yes | the workflow has a text input a chat message could go to |
| `category` | string | yes |  |
| `deployment_id` | string | yes |  |
| `description` | string | yes |  |
| `enabled` | boolean | yes |  |
| `environment` | string | yes |  |
| `form` | [`FormShape`](#formshape) | yes | the form people fill in, as the published version asks for it |
| `icon` | string | yes |  |
| `mode` | string | yes | form: a form and its result; chat: a conversation |
| `output_layout` | array of [`LayoutItem`](#layoutitem) | yes |  |
| `outputs` | array of string | yes | the output fields a result may show |
| `path` | string | yes | the app's page, relative to the web app |
| `submit_label` | string | yes |  |
| `title` | string | yes | the gallery's name for it (the workflow's name until one is set) |
| `updated_at` | string (date-time) or null |  |  |

## ArmStats { #armstats }

| Field | Type | Required | Description |
|---|---|---|---|
| `costed` | integer |  | how many of `succeeded` have a known cost: what the mean is of Default `0`. |
| `error_interval` | array of number or null |  | the 95% interval of `error_rate` |
| `error_rate` | number or null | yes |  |
| `errors` | integer | yes |  |
| `guard_block_interval` | array of number or null |  | the interval of `guard_block_rate` |
| `guard_block_rate` | number or null | yes |  |
| `guard_blocked` | integer | yes | runs a guard or safety block stopped |
| `mean_cost_usd` | number or null |  | mean cost of a successful run, in USD (null: not known, see `unpriced`) |
| `mean_score` | number or null | yes |  |
| `mean_seconds` | number or null |  | mean time of a successful run from its start to its end, in seconds |
| `runs` | integer | yes | finished runs (success or error) |
| `scored` | integer | yes | online scores |
| `succeeded` | integer |  | the successful runs that time and cost are taken from (live: since the rollout began, unless a canary gives it no new conversations) Default `0`. |
| `unpriced` | array of string |  | models without a price that answered these runs: what they cost is not known, so the cost rule is not judged |

## AssistantMessage { #assistantmessage }

A message from the agent. Content is optional because a turn may consist
only of tool calls.

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string or null |  |  |
| `encryptedValue` | string or null |  |  |
| `id` | string | yes |  |
| `metadata` | object or null |  |  |
| `name` | string or null |  |  |
| `role` | `"assistant"` |  | Default `"assistant"`. |
| `subagentRunId` | string or null |  |  |
| `toolCalls` | array of [`AgUiToolCall`](#aguitoolcall) or null |  |  |

## AttachShape { #attachshape }

| Field | Type | Required | Description |
|---|---|---|---|
| `accept` | string or null |  | the media types it takes, e.g. image/* |
| `field` | string | yes | the file input a visitor's attachments go to |
| `multiple` | boolean |  | true: the field is a list of files Default `false`. |

## AudioPart { #audiopart }

An audio part.

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string or null |  |  |
| `metadata` | any or null |  |  |
| `source` | [`DataSource`](#datasource) or [`UrlSource`](#urlsource) or [`FileSource`](#filesource) | yes |  |
| `type` | `"audio"` |  | Default `"audio"`. |

## AuditOut { #auditout }

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | string | yes |  |
| `actor_email` | string or null | yes |  |
| `actor_id` | string or null | yes |  |
| `created_at` | string (date-time) | yes |  |
| `detail` | object | yes |  |
| `id` | integer | yes |  |
| `ip` | string or null | yes |  |
| `target` | string | yes |  |

## AuditVerifyOut { #auditverifyout }

| Field | Type | Required | Description |
|---|---|---|---|
| `anchor` | [`ChainAnchor`](#chainanchor) or null | yes |  |
| `checked` | integer | yes | chained entries checked |
| `first_id` | integer or null | yes |  |
| `head_hash` | string or null | yes | the last entry's hash: compare it with the copy forwarded to the SIEM |
| `last_id` | integer or null | yes |  |
| `ok` | boolean | yes | every chained entry is as it was written, and none is missing |
| `problems` | array of [`ChainProblem`](#chainproblem) | yes | the first 50 |
| `unchained` | integer | yes | older entries, written before the hash chain existed |

## AuthConfig { #authconfig }

| Field | Type | Required | Description |
|---|---|---|---|
| `audience` | string or null |  |  |
| `client_id` | string or null |  |  |
| `issuer` | string or null |  |  |
| `mode` | one of `"dev"`, `"oidc"`, `"matura"`, `"saml"` | yes |  |
| `portal_url` | string or null |  |  |
| `scopes` | string or null |  |  |
| `session` | one of `"token"`, `"cookie"` |  | Default `"token"`. |
| `tenant_param` | string or null |  |  |

## AuthorizeIn { #authorizein }

| Field | Type | Required | Description |
|---|---|---|---|
| `return_to` | string |  | the page of this app to come back to Default `"/"`. |
| `server_url` | string | yes | the app connector's server URL |
| `service` | boolean |  | connect the organisation's service identity (admins) instead of you Default `false`. |

## AuthorizeOut { #authorizeout }

| Field | Type | Required | Description |
|---|---|---|---|
| `authorization_url` | string | yes | send the browser here |
| `host` | string | yes | the MCP server's host |
| `issuer` | string | yes | the sign-in server the browser goes to |
| `issuer_host` | string | yes | the sign-in server's host: show it when it differs from `host` |
| `resource` | string | yes | the MCP server the connection is for (tokens are sent there) |

## BackfillIn { #backfillin }

| Field | Type | Required | Description |
|---|---|---|---|
| `days` | integer |  | runs that started in the last this many days Default `7`. |
| `limit` | integer |  | runs looked at, newest first Default `200`. |
| `online_evaluator_ids` | array of string or null |  | only these online evaluators of the deployment (default: all) |
| `sampling` | boolean |  | apply each evaluator's sampling rate; false: score every run Default `true`. |

## BackfillOut { #backfillout }

| Field | Type | Required | Description |
|---|---|---|---|
| `already` | integer | yes | runs already scored by those evaluators, or waiting to be |
| `backlog` | integer | yes | runs waiting to be scored now, every deployment's |
| `dropped` | integer | yes | runs left out: the scoring backlog is full |
| `queued` | integer | yes | runs queued to be scored |
| `unmatched` | integer | yes | runs no evaluator's filter or sample takes |

## BatchOut { #batchout }

| Field | Type | Required | Description |
|---|---|---|---|
| `app_id` | string | yes | the app (its deployment) the rows run through |
| `concurrency` | integer | yes | the most rows that run at once |
| `counts` | object of integer | yes | rows by state: queued, running, waiting, success, error, cancelled |
| `created_at` | string (date-time) | yes |  |
| `ended_at` | string (date-time) or null |  |  |
| `id` | string | yes |  |
| `name` | string | yes | the uploaded file's name |
| `never_started` | integer |  | of the rows in error, those whose run never started: they did nothing, so a retry is safe Default `0`. |
| `note` | string or null |  | why its rows wait, or why it stopped |
| `started_by` | string | yes | the member whose runs these are |
| `status` | string | yes | running, done (every row started and none runs) or cancelled |
| `title` | string | yes | the app's title |
| `total` | integer | yes |  |
| `waiting_until` | string (date-time) or null |  | its rows wait for a limit or a hold until then |

## BatchPage { #batchpage }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`BatchOut`](#batchout) | yes |  |
| `next_cursor` | string or null |  |  |

## BatchPreview { #batchpreview }

| Field | Type | Required | Description |
|---|---|---|---|
| `columns` | array of string | yes |  |
| `fields` | array of string | yes | the app's form fields a column may fill |
| `mapping` | object of string | yes | field -&gt; column: the columns named like a field |
| `rows` | integer | yes | how many runs the file makes |
| `sample` | array of object of string | yes | its first rows, as read |
| `sheet` | string or null |  | the sheet these rows are from (its first, or the one named) |
| `sheets` | array of string |  | an Excel workbook's sheets, by name |

## BatchRowOut { #batchrowout }

| Field | Type | Required | Description |
|---|---|---|---|
| `error` | string or null |  | why it did not start, or what went wrong, in a sentence |
| `input` | object | yes |  |
| `position` | integer | yes | its row in the file, the first row after the column names being 1 |
| `result` | array of [`ResultItem`](#resultitem) |  | a finished row's result, as the app shows it |
| `run_id` | string or null |  |  |
| `status` | string | yes | queued, running, waiting (for an approval), success, error or cancelled |

## BatchRowPage { #batchrowpage }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`BatchRowOut`](#batchrowout) | yes |  |
| `next_cursor` | string or null |  |  |

## Beat { #beat }

| Field | Type | Required | Description |
|---|---|---|---|
| `selected` | string or null |  | the block (node or resource id) selected |
| `session` | string | yes | one per editor tab |
| `version` | integer or null |  | the workflow version this tab has |

## BlastRadius { #blastradius }

| Field | Type | Required | Description |
|---|---|---|---|
| `nodes` | array of [`NodeBlast`](#nodeblast) |  |  |
| `summary` | object of integer |  |  |
| `ungated` | array of string |  |  |

## Body_backchannel_logout_v1_auth_backchannel_logout_post { #body_backchannel_logout_v1_auth_backchannel_logout_post }

| Field | Type | Required | Description |
|---|---|---|---|
| `logout_token` | string | yes |  |

## Body_saml_acs_v1_auth_saml_acs_post { #body_saml_acs_v1_auth_saml_acs_post }

| Field | Type | Required | Description |
|---|---|---|---|
| `RelayState` | string or null |  |  |
| `SAMLResponse` | string | yes |  |

## Body_saml_slo_post_v1_auth_saml_slo_post { #body_saml_slo_post_v1_auth_saml_slo_post }

| Field | Type | Required | Description |
|---|---|---|---|
| `RelayState` | string or null |  |  |
| `SAMLRequest` | string or null |  |  |
| `SAMLResponse` | string or null |  |  |

## BodyApiUploadV1DeploymentsDepIdFilesPost { #bodyapiuploadv1deploymentsdepidfilespost }

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | string | yes | an image, PDF, .docx or text file |

## BodyAppUploadV1AppsAppIdFilesPost { #bodyappuploadv1appsappidfilespost }

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | string | yes | an image, PDF, .docx or text file |

## BodyPreviewBatchV1AppsAppIdBatchesPreviewPost { #bodypreviewbatchv1appsappidbatchespreviewpost }

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | string | yes | a CSV file or an Excel workbook (.xlsx): its first row names the columns, each next is a run |
| `sheet` | string or null |  | which sheet of an Excel workbook (default: its first not hidden) |

## BodyShareUploadV1ShareTokenFilesPost { #bodyshareuploadv1sharetokenfilespost }

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | string | yes | an image, PDF, .docx or text file |
| `visitor` | string | yes |  |

## BodyStartBatchV1AppsAppIdBatchesPost { #bodystartbatchv1appsappidbatchespost }

| Field | Type | Required | Description |
|---|---|---|---|
| `concurrency` | integer or null |  | rows at once (at most the server's) |
| `file` | string | yes | a CSV file or an Excel workbook (.xlsx): its first row names the columns, each next is a run |
| `mapping` | string or null |  | JSON: field -&gt; column, e.g. {"email": "E-mail address"} |
| `sheet` | string or null |  | which sheet of an Excel workbook (default: its first not hidden) |

## BodyUploadDocumentsV1KnowledgeKbIdDocumentsPost { #bodyuploaddocumentsv1knowledgekbiddocumentspost }

| Field | Type | Required | Description |
|---|---|---|---|
| `files` | array of string | yes | PDF, Word, HTML, Markdown, text, CSV or JSON files |

## BodyUploadFileV1ProjectsProjectIdUploadsPost { #bodyuploadfilev1projectsprojectiduploadspost }

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | string | yes | an image (PNG, JPEG, GIF, WebP), a PDF, a .docx or a text file |

## Breakpoints { #breakpoints }

| Field | Type | Required | Description |
|---|---|---|---|
| `after` | array of string |  |  |
| `before` | array of string |  |  |

## BridgeOut { #bridgeout }

| Field | Type | Required | Description |
|---|---|---|---|
| `gaps` | array of [`GapOut`](#gapout) | yes |  |
| `id` | string | yes |  |
| `label` | string | yes |  |
| `packages` | array of string | yes |  |
| `preview` | boolean |  | Default `true`. |
| `runs` | boolean | yes |  |
| `summary` | string | yes |  |

## BridgesOut { #bridgesout }

| Field | Type | Required | Description |
|---|---|---|---|
| `not_offered` | array of [`NotOfferedOut`](#notofferedout) | yes |  |
| `targets` | array of [`BridgeOut`](#bridgeout) | yes |  |

## BucketOut { #bucketout }

| Field | Type | Required | Description |
|---|---|---|---|
| `evaluator` | string | yes |  |
| `judge_cost_usd` | number | yes |  |
| `mean` | number or null | yes |  |
| `pass_rate` | number | yes |  |
| `runs` | integer | yes |  |
| `scored` | integer | yes |  |
| `start` | string (date-time) | yes |  |

## CachePolicySpec { #cachepolicyspec }

| Field | Type | Required | Description |
|---|---|---|---|
| `ttl` | integer or null |  |  |

## CalibrateIn { #calibratein }

| Field | Type | Required | Description |
|---|---|---|---|
| `criterion` | string or null |  | its rubric criterion that matches this evaluator |
| `days` | integer |  | labels given in the last this many days Default `90`. |
| `labels` | one of `"annotation"`, `"feedback"` |  | annotation: reviewers' points on one criterion of a queue; feedback: end users' thumbs up/down Default `"annotation"`. |
| `queue_id` | string or null |  | the annotation queue (labels: annotation) |
| `runs` | integer |  | the newest labelled runs to score (each is one judge call) Default `50`. |

## CalibrationOut { #calibrationout }

How often the evaluator agreed with people on the same runs (AIQ-08b).

| Field | Type | Required | Description |
|---|---|---|---|
| `agreement` | number or null | yes | share of runs with the same verdict, 0-1 |
| `at` | string (date-time) | yes |  |
| `by` | string or null |  |  |
| `confusion` | [`Confusion`](#confusion) | yes |  |
| `criterion` | string or null |  |  |
| `disagreements` | array of [`Disagreement`](#disagreement) |  | where they disagreed most |
| `earlier` | array of [`EarlierCalibration`](#earliercalibration) |  | the calibrations before it with the same settings, newest first |
| `judge_cost_usd` | number |  | Default `0.0`. |
| `judge_tokens` | integer |  | Default `0`. |
| `kappa` | number or null | yes | Cohen's kappa: agreement beyond chance (null: one verdict only) |
| `kappa_interval` | array of number or null |  | its 95% interval: what so many runs can show (null: kappa undefined) |
| `labels` | one of `"annotation"`, `"feedback"` | yes |  |
| `level` | one of `"good"`, `"fair"`, `"poor"`, `"one_sided"`, `"too_few"` | yes | good: kappa &gt;= 0.6; fair: &gt;= 0.4; one_sided: kappa undefined; too_few: under 20 runs |
| `mean_error` | number or null | yes | mean absolute difference of the scores, 0-1 |
| `min_runs` | integer |  | Default `20`. |
| `model` | string or null |  | the judge's model when it was calibrated |
| `queue` | string or null |  |  |
| `queue_id` | string or null |  |  |
| `runs` | integer | yes | labelled runs both scored |
| `split` | integer |  | runs left out because the reviewers split evenly Default `0`. |
| `stale` | string or null | yes | why it no longer describes the evaluator (its settings, or the instructions AgentCanvas gives judges, changed); null: fresh |
| `unscored` | integer | yes | labelled runs the evaluator could not score |

## CallbackIn { #callbackin }

| Field | Type | Required | Description |
|---|---|---|---|
| `code` | string | yes |  |
| `iss` | string or null |  | the server's issuer, when it sent one |
| `state` | string | yes |  |

## CallbackOut { #callbackout }

| Field | Type | Required | Description |
|---|---|---|---|
| `connection` | [`ConnectionOut`](#connectionout) | yes |  |
| `return_to` | string | yes |  |

## CallbackSecretOut { #callbacksecretout }

| Field | Type | Required | Description |
|---|---|---|---|
| `callback_secret` | string | yes | shown once: the receiver checks each callback's signature with it |

## CancelOut { #cancelout }

| Field | Type | Required | Description |
|---|---|---|---|
| `cancelled` | boolean | yes | the run was stopped, or will be |
| `pending` | boolean | yes | it runs on another server, which stops it within a few seconds |

## Capability { #capability }

| Field | Type | Required | Description |
|---|---|---|---|
| `effect` | string | yes |  |
| `gated` | boolean | yes |  |
| `source` | string | yes |  |

## CapUse { #capuse }

| Field | Type | Required | Description |
|---|---|---|---|
| `limit_usd` | number or null | yes | the cap that applies; null: none |
| `period` | one of `"day"`, `"month"` | yes | a UTC day or a calendar month (UTC) |
| `period_start` | string | yes | "2026-11-10" or "2026-11" |
| `spent_usd` | number | yes | what was spent in the period so far |

## CaseResult { #caseresult }

| Field | Type | Required | Description |
|---|---|---|---|
| `duration_ms` | integer |  | Default `0`. |
| `failures` | array of string |  |  |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `outcome` | [`Outcome`](#outcome) or null |  | what it would really do, when asked for (`outcome`) |
| `passed` | boolean | yes |  |
| `route` | array of string |  |  |
| `run_id` | string or null |  |  |
| `status` | string or null |  |  |
| `thread_id` | string or null |  |  |

## CatalogOut { #catalogout }

| Field | Type | Required | Description |
|---|---|---|---|
| `handlers` | array of object | yes |  |
| `nodes` | array of string | yes |  |
| `problems` | array of object of string | yes |  |
| `schemas` | array of string |  |  |
| `scripts` | array of object | yes |  |
| `tools` | array of object | yes |  |

## CategoryOut { #categoryout }

| Field | Type | Required | Description |
|---|---|---|---|
| `default` | boolean | yes | attacked with when no categories are named |
| `description` | string | yes |  |
| `held_when` | string | yes |  |
| `missing` | string or null | yes | why it cannot attack this workflow; null: it can |
| `name` | string | yes |  |
| `owasp` | array of string | yes | the OWASP Top 10 for LLM applications (2025) labels it tests |
| `pack` | string | yes |  |
| `title` | string | yes |  |

## ChainAnchor { #chainanchor }

| Field | Type | Required | Description |
|---|---|---|---|
| `expired_at` | string | yes |  |
| `last_hash` | string or null | yes | the hash of the last entry it deleted: where the chain now starts |
| `rows` | integer | yes |  |
| `through_id` | integer | yes | retention deleted the entries up to this id |

## ChainProblem { #chainproblem }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | integer | yes | the audit entry |
| `kind` | one of `"changed"`, `"missing"`, `"unchained"` | yes | changed: edited after it was written; missing: the entry before it was deleted or replaced; unchained: has no hash although the chain had started |
| `message` | string | yes |  |

## Changes { #changes }

| Field | Type | Required | Description |
|---|---|---|---|
| `added` | array of string |  | steps and resources added, by name |
| `changed` | array of string |  |  |
| `copilot` | array of string |  | Copilot proposals accepted for this version |
| `previous` | string or null | yes | the semver of the version before; none: the first version |
| `removed` | array of string |  |  |
| `summary` | string | yes |  |

## Channel { #channel }

One field of the shared graph state.

| Field | Type | Required | Description |
|---|---|---|---|
| `default` | any |  |  |
| `description` | string or null |  |  |
| `io` | one of `"inout"`, `"in"`, `"out"`, `"private"` |  | Default `"inout"`. |
| `name` | string | yes |  |
| `reducer` | one of `"replace"`, `"append"`, `"add_messages"`, `"sum"`, `"merge"` |  | Default `"replace"`. |
| `storage` | one of `"full"`, `"delta"` |  | Default `"full"`. |
| `type` | object |  | JSON Schema of the value; `{"type": "object", "format": "file"}` holds a file a person attached (a reference to an upload, see agentcanvas/ir/files.py) |

## ChatIn { #chatin }

| Field | Type | Required | Description |
|---|---|---|---|
| `messages` | array of [`Message`](#message) | yes |  |
| `model` | string or null |  | provider:model; omitted: the project's default |
| `system_prompt` | string |  | Default `""`. |
| `temperature` | number or null |  |  |
| `tools` | array of string |  | workspace tools the model may call, by `import_path` (GET .../workspace/catalog) |

## ChatModelIn { #chatmodelin }

| Field | Type | Required | Description |
|---|---|---|---|
| `model` | string or null |  | provider:model for this conversation; null: the project's |

## ChatOut { #chatout }

| Field | Type | Required | Description |
|---|---|---|---|
| `model` | string | yes |  |
| `reply` | string | yes |  |
| `tools` | array of [`ToolUse`](#tooluse) |  | the tool calls made for this answer, in order |
| `usage` | object of integer |  |  |

## Check { #check }

| Field | Type | Required | Description |
|---|---|---|---|
| `detail` | string |  | Default `""`. |
| `items` | array of string |  |  |
| `name` | string | yes |  |
| `ok` | boolean | yes |  |

## Choice { #choice }

| Field | Type | Required | Description |
|---|---|---|---|
| `label` | string | yes |  |
| `value` | string | yes |  |

## Chunking { #chunking }

| Field | Type | Required | Description |
|---|---|---|---|
| `overlap` | integer |  | fixed windows only: characters shared Default `100`. |
| `size` | integer |  | characters per chunk, about Default `800`. |
| `strategy` | one of `"paragraphs"`, `"sentences"`, `"fixed"`, `"markdown"` |  | Default `"markdown"`. |

## ChunkOut { #chunkout }

| Field | Type | Required | Description |
|---|---|---|---|
| `heading` | string or null | yes |  |
| `id` | string | yes |  |
| `ordinal` | integer | yes |  |
| `page` | integer or null | yes |  |
| `text` | string | yes |  |

## ClientIn { #clientin }

| Field | Type | Required | Description |
|---|---|---|---|
| `client_id` | string | yes |  |
| `client_secret` | string or null |  | for a confidential client; kept encrypted. Left out with the same client id: the saved one stays |
| `server_url` | string | yes | the app connector's server URL; its sign-in server is found |

## ClientOut { #clientout }

| Field | Type | Required | Description |
|---|---|---|---|
| `client_id` | string | yes |  |
| `created_at` | string (date-time) | yes |  |
| `has_secret` | boolean | yes |  |
| `host` | string | yes |  |
| `issuer` | string | yes | the sign-in server these credentials are for |
| `resources` | array of string or null | yes | the MCP servers entered credentials sign in to (no other server may use them); null: AgentCanvas registered itself |

## ClientsOut { #clientsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `clients` | array of [`ClientOut`](#clientout) | yes |  |
| `redirect_uri` | string | yes | register this as the redirect (callback) address at the provider |

## CodeChanges { #codechanges }

| Field | Type | Required | Description |
|---|---|---|---|
| `added` | integer |  | Default `0`. |
| `changed` | integer |  | Default `0`. |
| `files` | array of [`CodeFileChange`](#codefilechange) |  | the first 200, by path |
| `missing` | array of string |  | of the two versions, those whose files are not in the workspace's history any more: nothing could be compared |
| `removed` | integer |  | Default `0`. |
| `unpinned` | array of string |  | of the two versions, those saved before a version kept its workspace files: their runs load the workspace as it is now, and that is what was compared |

## CodeFileChange { #codefilechange }

| Field | Type | Required | Description |
|---|---|---|---|
| `change` | one of `"added"`, `"changed"`, `"removed"` | yes |  |
| `path` | string | yes |  |

## CodeFileDiff { #codefilediff }

| Field | Type | Required | Description |
|---|---|---|---|
| `after` | string or null | yes | none: not a file of the second version |
| `before` | string or null | yes | none: not a file of the first version |
| `note` | string or null |  | why the text is left out (too large, not text) |
| `path` | string | yes |  |

## CodeHelpIn { #codehelpin }

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | one of `"write"`, `"explain"`, `"fix"` | yes |  |
| `content` | string |  | the file as it is in the editor, unsaved edits included Default `""`. |
| `instruction` | string |  | what to write, or what to change Default `""`. |
| `path` | string | yes |  |
| `problems` | array of string |  | ruff findings shown for the file |
| `selection` | string or null |  | the selected lines, when any |

## CodeHelpOut { #codehelpout }

| Field | Type | Required | Description |
|---|---|---|---|
| `code` | string or null | yes | the whole proposed file, to show as a diff; never saved here |
| `model` | string | yes |  |
| `text` | string | yes | the Copilot's explanation, in plain words |
| `usage` | object of integer | yes |  |

## CommandBatch { #commandbatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `commands` | array of [`AddNode`](#addnode) or [`RemoveNode`](#removenode) or [`UpdateNode`](#updatenode) or [`ReplaceNode`](#replacenode) or [`RenameNode`](#renamenode) or [`AddResource`](#addresource) or [`RemoveResource`](#removeresource) or [`UpdateResource`](#updateresource) or [`ReplaceResource`](#replaceresource) or [`Connect`](#connect) or [`Disconnect`](#disconnect) or [`SetChannels`](#setchannels) or [`SetContext`](#setcontext) or [`UpdateSettings`](#updatesettings) or [`ReplaceSettings`](#replacesettings) or [`UpdateMeta`](#updatemeta) | yes |  |

## CommandResult { #commandresult }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `diagnostics` | array of [`Diagnostic`](#diagnostic) | yes |  |
| `id` | string | yes |  |
| `inverse` | array of [`AddNode`](#addnode) or [`RemoveNode`](#removenode) or [`UpdateNode`](#updatenode) or [`ReplaceNode`](#replacenode) or [`RenameNode`](#renamenode) or [`AddResource`](#addresource) or [`RemoveResource`](#removeresource) or [`UpdateResource`](#updateresource) or [`ReplaceResource`](#replaceresource) or [`Connect`](#connect) or [`Disconnect`](#disconnect) or [`SetChannels`](#setchannels) or [`SetContext`](#setcontext) or [`UpdateSettings`](#updatesettings) or [`ReplaceSettings`](#replacesettings) or [`UpdateMeta`](#updatemeta) | yes |  |
| `ir` | object | yes |  |
| `ir_hash` | string | yes |  |
| `kit` | [`KitOut`](#kitout) or null |  | created from a template: the files, dataset, evaluators, tests and schedule it added |
| `layout` | object | yes |  |
| `name` | string | yes |  |
| `project_id` | string | yes |  |
| `updated_at` | string (date-time) | yes |  |
| `version` | integer | yes |  |

## Comparison { #comparison }

| Field | Type | Required | Description |
|---|---|---|---|
| `at` | string (date-time) | yes |  |
| `breach` | string or null |  | the rule the candidate breaks (none: healthy, or too early) |
| `candidate` | [`ArmStats`](#armstats) | yes |  |
| `judged` | boolean | yes | the candidate has enough runs for the rules to be judged |
| `live` | [`ArmStats`](#armstats) | yes |  |
| `live_since` | string (date-time) or null |  | from when the live version's runs, errors and guard rates count: the rollout's start once it has `min_runs` since then, else a week before |
| `waiting_for` | string or null |  | too little data: what is still missing before every rule can be judged (null: nothing). A canary does not move on by itself until then |

## Confusion { #confusion }

| Field | Type | Required | Description |
|---|---|---|---|
| `both_fail` | integer | yes |  |
| `both_pass` | integer | yes |  |
| `judge_only` | integer | yes | the evaluator passed, people failed |
| `people_only` | integer | yes | people passed, the evaluator failed |

## Connect { #connect }

| Field | Type | Required | Description |
|---|---|---|---|
| `edge` | [`Edge`](#edge) | yes |  |
| `index` | integer or null |  |  |
| `op` | `"Connect"` |  | Default `"Connect"`. |

## ConnectionOut { #connectionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `environment` | string or null | yes | the only environment it is for; null: every one |
| `expires_at` | string (date-time) or null | yes |  |
| `host` | string | yes |  |
| `id` | string | yes |  |
| `name` | string | yes | which one it is, when the organisation has several to a business app |
| `owner` | string | yes | 'you', 'service', or (for admins) another person's id |
| `resource` | string | yes | the MCP server's address |
| `scope` | string or null | yes |  |
| `status` | string | yes | 'active', or 'reconnect' when the server no longer accepts it |
| `updated_at` | string (date-time) | yes |  |

## ConnectionProjectOut { #connectionprojectout }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `name` | string | yes |  |

## ConnectionUseOut { #connectionuseout }

| Field | Type | Required | Description |
|---|---|---|---|
| `environment` | string or null | yes |  |
| `kind` | one of `"draft"`, `"deployment"`, `"trigger"` | yes | the workflow's draft, a published version of it, or one of its app triggers |
| `named` | boolean | yes | it names this connection; false: it names none and gets this one, the default |
| `project` | string | yes |  |
| `project_id` | string | yes |  |
| `workflow` | string | yes |  |
| `workflow_id` | string | yes |  |

## ConnectorCatalogueOut { #connectorcatalogueout }

| Field | Type | Required | Description |
|---|---|---|---|
| `ask` | array of string |  | admins of the organisation: who switches an app on and connects it |
| `connectors` | array of [`ConnectorSummary`](#connectorsummary) | yes |  |
| `enabled` | boolean | yes | false: business connectors are switched off on this server |

## ConnectorConnectIn { #connectorconnectin }

| Field | Type | Required | Description |
|---|---|---|---|
| `connection_id` | string or null |  | reconnect this one, keeping its name and scope |
| `environment` | string or null |  | a new one: for this environment only |
| `name` | string or null |  | a new one of this name; left out (and no `connection_id`): the default one |
| `project_ids` | array of string or null |  | a new one: for these projects only; left out: for every project |
| `return_to` | string |  | the page of this app to come back to Default `"/"`. |
| `service` | boolean |  | connect the organisation's service identity (admins) instead of you Default `false`. |

## ConnectorConnectionState { #connectorconnectionstate }

| Field | Type | Required | Description |
|---|---|---|---|
| `service` | string or null |  | the organisation's service connection, likewise |
| `you` | string or null |  | your connection: 'active', 'reconnect', or null (none) |

## ConnectorCredentialsIn { #connectorcredentialsin }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | string or null |  | for a connector that takes a key |
| `connection_id` | string or null |  | reconnect this one, keeping its name and scope |
| `environment` | string or null |  | a new one: for this environment only |
| `name` | string or null |  | a new one of this name; left out (and no `connection_id`): the default one |
| `password` | string or null |  |  |
| `project_ids` | array of string or null |  | a new one: for these projects only; left out: for every project |
| `service` | boolean |  | the organisation's service identity (admins) instead of you Default `false`. |
| `username` | string or null |  | for a connector that takes a user name |

## ConnectorDetail { #connectordetail }

| Field | Type | Required | Description |
|---|---|---|---|
| `action_details` | array of object | yes | each action: description, input schema, and how its fields that take an id are chosen (`picking`: field -&gt; title, or why it is typed) |
| `actions` | array of object | yes | name, title, effect (read or write) |
| `allowed_hosts` | array of string | yes | the only hosts its requests may go to |
| `auth` | one of `"oauth2"`, `"api_key"`, `"basic"` | yes |  |
| `auth_help` | string | yes | where to make the OAuth app or the key |
| `category` | string | yes |  |
| `connection` | [`ConnectorConnectionState`](#connectorconnectionstate) | yes |  |
| `custom` | boolean |  | the organisation's own connector (made from an OpenAPI document) Default `false`. |
| `description` | string | yes |  |
| `docs` | string or null | yes |  |
| `icon` | string | yes |  |
| `id` | string | yes |  |
| `knowledge` | boolean | yes |  |
| `org` | [`ConnectorOrgState`](#connectororgstate) | yes |  |
| `params` | array of [`ConnectorParamOut`](#connectorparamout) | yes |  |
| `redirect_uri` | string or null | yes | OAuth: the redirect address to register at the provider |
| `scopes` | array of string | yes | OAuth: what it asks for at sign-in |
| `title` | string | yes |  |
| `trigger_details` | array of object | yes | each trigger with its input schema and a sample |
| `triggers` | array of object | yes |  |

## ConnectorOrgState { #connectororgstate }

| Field | Type | Required | Description |
|---|---|---|---|
| `enabled` | boolean | yes | an admin switched it on for this organisation |
| `has_client` | boolean | yes | OAuth: an admin entered the client id and secret of the provider's app |
| `params` | object of string | yes | the organisation's settings for it (a subdomain, say) |

## ConnectorParamOut { #connectorparamout }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string | yes |  |
| `example` | string | yes |  |
| `name` | string | yes |  |
| `required` | boolean | yes |  |
| `title` | string | yes |  |

## ConnectorSecret { #connectorsecret }

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `what` | string |  | Default `""`. |
| `where` | string |  | Default `""`. |

## ConnectorSummary { #connectorsummary }

| Field | Type | Required | Description |
|---|---|---|---|
| `actions` | array of object | yes | name, title, effect (read or write) |
| `auth` | one of `"oauth2"`, `"api_key"`, `"basic"` | yes |  |
| `category` | string | yes |  |
| `connection` | [`ConnectorConnectionState`](#connectorconnectionstate) | yes |  |
| `custom` | boolean |  | the organisation's own connector (made from an OpenAPI document) Default `false`. |
| `description` | string | yes |  |
| `docs` | string or null | yes |  |
| `icon` | string | yes |  |
| `id` | string | yes |  |
| `knowledge` | boolean | yes |  |
| `org` | [`ConnectorOrgState`](#connectororgstate) | yes |  |
| `title` | string | yes |  |
| `triggers` | array of object | yes |  |

## ConnectorTestIn { #connectortestin }

| Field | Type | Required | Description |
|---|---|---|---|
| `connection_id` | string or null |  | with `service`: which service connection; left out: the default one |
| `service` | boolean |  | Default `false`. |

## ConnectorTestOut { #connectortestout }

| Field | Type | Required | Description |
|---|---|---|---|
| `detail` | string | yes |  |
| `ok` | boolean | yes |  |

## ConnectorTryIn { #connectortryin }

| Field | Type | Required | Description |
|---|---|---|---|
| `args` | object |  |  |
| `connection_id` | string or null |  | with `service`: which service connection; left out: the default one |
| `send` | boolean |  | false: show the request without sending it; true: send it Default `false`. |
| `service` | boolean |  | sign with the service connection (admins) instead of yours Default `false`. |

## ConnectorTryOut { #connectortryout }

| Field | Type | Required | Description |
|---|---|---|---|
| `request` | object | yes | what is (or would be) sent, the credential left out |
| `result` | object or null |  | the action's result, when it was sent |

## Context { #context }

A named piece of ambient information given to the agent for the run,
distinct from the conversation.

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string | yes |  |
| `value` | string | yes |  |

## ContextField { #contextfield }

Run-scoped, immutable value (LangGraph ``Runtime.context``), e.g. user_id, tenant_id.

``source="user"`` means the runner fills it from the authenticated identity — never from
model output or client input (spec doc 08 rule 2).

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string or null |  |  |
| `name` | string | yes |  |
| `required` | boolean |  | Default `false`. |
| `source` | one of `"input"`, `"user"`, `"tenant"` |  | Default `"input"`. |
| `type` | object |  |  |

## ContractChange { #contractchange }

| Field | Type | Required | Description |
|---|---|---|---|
| `field` | string | yes |  |
| `message` | string | yes |  |
| `severity` | one of `"breaking"`, `"compatible"` | yes |  |
| `where` | one of `"input"`, `"output"`, `"context"`, `"pauses"` | yes |  |

## ContractOut { #contractout }

| Field | Type | Required | Description |
|---|---|---|---|
| `context` | object of object |  |  |
| `input` | object of object |  |  |
| `output` | object of object |  |  |
| `pauses` | object of string |  |  |
| `required_context` | array of string |  |  |
| `surfaces` | array of [`Surface`](#surface) |  |  |

## ConversationOut { #conversationout }

| Field | Type | Required | Description |
|---|---|---|---|
| `brief` | object or null | yes |  |
| `chosen_model` | string or null | yes | the model chosen for this conversation; null: the project's |
| `cost_usd` | number or null | yes | what the conversation's answers cost, where the model's price is known (each answer's own `usage` and `cost_usd` are on its message) |
| `enabled` | boolean | yes |  |
| `id` | string or null | yes |  |
| `messages` | array of object | yes |  |
| `model` | [`ModelInfoOut`](#modelinfoout) | yes |  |
| `pack_tokens` | integer | yes |  |
| `pending` | object or null | yes | the open proposal with its diff and preview |
| `proposals` | array of object | yes |  |
| `token_cap` | integer | yes |  |
| `usage` | object of integer | yes |  |

## CopilotChange { #copilotchange }

| Field | Type | Required | Description |
|---|---|---|---|
| `accepted_at` | string (date-time) | yes |  |
| `accepted_by` | string | yes |  |
| `accepted_by_email` | string or null |  |  |
| `changes` | integer | yes | how many of the proposal's changes were kept |
| `summary` | string | yes |  |

## CopilotSettings { #copilotsettings }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | object of string or null |  | {"$secret": NAME} |
| `ask_model` | string or null |  | split mode: a cheaper model for Ask-mode questions |
| `base_url` | string or null |  |  |
| `context_tokens` | integer or null |  | the context window of the Copilot's model, in tokens, for a model the model catalogue does not know (a local server: its context size); unset: 32,000. The Copilot fits what it sends into it |
| `enabled` | boolean |  | Default `true`. |
| `model` | string or null |  | provider:model when separate |
| `notes` | string |  | project conventions the Copilot always reads Default `""`. |
| `privacy` | one of `"standard"`, `"local_only"` |  | local_only: the Copilot may only use models running on your own machines Default `"standard"`. |
| `source` | one of `"workflow"`, `"separate"` |  | Default `"workflow"`. |
| `token_cap` | integer |  | per conversation, in + out Default `400000`. |

## CopilotThreadOut { #copilotthreadout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `messages` | integer | yes |  |
| `open` | boolean | yes | the conversation the panel shows; the others are archived |
| `title` | string or null | yes |  |
| `updated_at` | string (date-time) | yes |  |

## CopilotThreadPatch { #copilotthreadpatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `title` | string | yes |  |

## CostAlertOut { #costalertout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `limit_usd` | number | yes |  |
| `message` | string | yes |  |
| `period` | string | yes |  |
| `period_start` | string | yes |  |
| `run_id` | string or null | yes |  |
| `share` | number | yes |  |
| `spent_usd` | number | yes |  |

## CreateWorkflow { #createworkflow }

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string |  | Default `"Untitled workflow"`. |
| `template` | string or null |  |  |

## Criterion { #criterion }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | Default `""`. |
| `name` | string | yes |  |
| `pass_at` | number |  | normalised score (0-1) that passes Default `0.5`. |
| `scale` | integer |  | points; 2 is a yes/no Default `5`. |

## DataHandling { #datahandling }

| Field | Type | Required | Description |
|---|---|---|---|
| `ai_notice` | string | yes | what the share link's chat page and widget tell people |
| `approval_expiry_days` | integer | yes |  |
| `audit_days` | integer | yes | audit entries are kept this many days (0: forever) |
| `conversation_days` | integer | yes | conversations are deleted this many days after their last activity (0: kept) |
| `memory_days` | integer | yes | long-term memories not updated for this long are deleted (0: kept) |
| `minimum_days` | integer |  | a high-risk system's conversations are kept at least this many days, whatever the organisation's retention (0: no floor) Default `0`. |
| `output_marked` | boolean |  | its answers are marked as AI-generated (X-AI-Generated) Default `true`. |
| `share_link` | boolean | yes | a share link is switched on |
| `trace_content` | boolean or null |  | the trace export sends inputs and outputs (masked) |
| `trace_export` | [`Recipient`](#recipient) or null |  |  |
| `trace_redact` | array of string | yes | fields whose values never reach a trace |

## DatasetDetail { #datasetdetail }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `description` | string | yes |  |
| `examples` | integer | yes |  |
| `id` | string | yes |  |
| `items` | array of [`Example`](#example) | yes |  |
| `langsmith` | [`LangSmithLink`](#langsmithlink) or null |  | the LangSmith dataset it is synced with |
| `name` | string | yes |  |
| `splits` | object of integer | yes | examples per split ('' = none) |
| `updated_at` | string (date-time) | yes |  |
| `version` | integer | yes |  |
| `version_id` | string | yes |  |
| `workflow_id` | string | yes |  |

## DatasetIn { #datasetin }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | Default `""`. |
| `name` | string | yes |  |

## DatasetOut { #datasetout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `description` | string | yes |  |
| `examples` | integer | yes |  |
| `id` | string | yes |  |
| `langsmith` | [`LangSmithLink`](#langsmithlink) or null |  | the LangSmith dataset it is synced with |
| `name` | string | yes |  |
| `splits` | object of integer | yes | examples per split ('' = none) |
| `updated_at` | string (date-time) | yes |  |
| `version` | integer | yes |  |
| `workflow_id` | string | yes |  |

## DatasetPatch { #datasetpatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string or null |  |  |
| `name` | string or null |  |  |

## DatasetsPushIn { #datasetspushin }

| Field | Type | Required | Description |
|---|---|---|---|
| `version` | integer or null |  | default: the latest version |

## DatasetVersionOut { #datasetversionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes |  |
| `examples` | integer | yes |  |
| `id` | string | yes |  |
| `message` | string | yes |  |
| `number` | integer | yes |  |

## DataSource { #datasource }

Bytes carried inline.

| Field | Type | Required | Description |
|---|---|---|---|
| `mimeType` | string | yes |  |
| `type` | `"data"` |  | Default `"data"`. |
| `value` | string | yes |  |

## DebugOptions { #debugoptions }

Debug-run aids; never part of the workflow or its exported code.

| Field | Type | Required | Description |
|---|---|---|---|
| `breakpoints` | [`Breakpoints`](#breakpoints) or null |  |  |
| `dry_run` | boolean |  | Default `false`. |
| `mocks` | object of array of any or null |  |  |
| `pins` | object of object or null |  |  |

## Decided { #decided }

| Field | Type | Required | Description |
|---|---|---|---|
| `decided` | boolean | yes | your answer was taken, and the run goes on |

## DecidedItem { #decideditem }

| Field | Type | Required | Description |
|---|---|---|---|
| `error` | string or null |  | why this one was not decided; it still waits unless it says otherwise |
| `id` | string | yes |  |
| `ok` | boolean | yes |  |
| `run_id` | string or null |  | the run that goes on |

## DecidedTogether { #decidedtogether }

| Field | Type | Required | Description |
|---|---|---|---|
| `decided` | integer | yes |  |
| `failed` | integer | yes |  |
| `results` | array of [`DecidedItem`](#decideditem) | yes | one for each item asked, in the order asked |

## DecideTogether { #decidetogether }

| Field | Type | Required | Description |
|---|---|---|---|
| `decision` | one of `"approve"`, `"reject"` | yes | approve each as asked, without edits, or reject each |
| `interrupt_ids` | array of string | yes | the waiting items: all of one approval step |
| `message` | string |  | why they are rejected, told to the agent (tool calls only) Default `""`. |

## Decision { #decision }

| Field | Type | Required | Description |
|---|---|---|---|
| `value` | any | yes |  |

## DecisionIn { #decisionin }

| Field | Type | Required | Description |
|---|---|---|---|
| `comment` | string |  | Default `""`. |

## DefaultModel { #defaultmodel }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | object of string or null |  |  |
| `base_url` | string or null |  |  |
| `model` | string | yes |  |

## DeleteOrgIn { #deleteorgin }

| Field | Type | Required | Description |
|---|---|---|---|
| `confirm` | string | yes | the organisation's name, typed exactly as it is shown |
| `reason` | string | yes | why, for the audit log |

## DeletionOut { #deletionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `delete_after` | string (date-time) or null | yes | when it is deleted for good; until then an admin can cancel |
| `requested_by` | string or null | yes | the admin who asked for it |
| `scheduled` | boolean | yes | true while the organisation waits to be deleted |
| `suspended_at` | string (date-time) or null | yes | when it was suspended: nobody can use it since |

## DeploymentKeyOut { #deploymentkeyout }

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean | yes | works now: neither revoked nor expired |
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes | who made it (none: the single key the deployment had before it could have several) |
| `expires_at` | string (date-time) or null | yes | none: never expires |
| `id` | string | yes |  |
| `last_used_at` | string (date-time) or null | yes | the last call made with it, to the minute |
| `name` | string | yes |  |
| `prefix` | string | yes | the key's first characters, to tell it from the others |
| `revoked_at` | string (date-time) or null | yes |  |

## DeploymentOut { #deploymentout }

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean | yes |  |
| `created_at` | string (date-time) | yes |  |
| `endpoint` | string | yes |  |
| `environment` | string | yes |  |
| `follows_project_model` | boolean |  | its version was saved before a version kept the project's model, and it has blocks that follow it: a change of the project's model reaches its runs at once; publish the workflow again to keep the model Default `false`. |
| `id` | string | yes |  |
| `key_prefix` | string or null | yes |  |
| `oauth` | boolean |  | people may also sign in to its endpoints and API with OAuth Default `false`. |
| `runs_live_code` | boolean |  | its version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now; publish the workflow again to pin them Default `false`. |
| `semver` | string | yes |  |
| `tool_drift` | object or null |  | app connector -&gt; the tools its runs leave out because the server changed them since publishing (added, changed, outcome); cleared when the workflow is published again |
| `version_id` | string | yes |  |

## DeploymentReleaseOut { #deploymentreleaseout }

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | one of `"publish"`, `"promote"`, `"rollback"` | yes |  |
| `approved_by` | array of string | yes |  |
| `approved_by_emails` | array of string | yes |  |
| `created_at` | string (date-time) | yes |  |
| `current` | boolean | yes | the release the environment serves now |
| `deployment_id` | string | yes |  |
| `environment` | string | yes |  |
| `follows_project_model` | boolean |  | the version was saved before a version kept the project's model, and it has blocks that follow it: its runs use the project's model as it is now Default `false`. |
| `from_environment` | string or null | yes |  |
| `id` | string | yes |  |
| `message` | string | yes |  |
| `previous_semver` | string or null | yes | what the environment served before it |
| `released_by` | string or null | yes |  |
| `released_by_email` | string or null | yes |  |
| `request_id` | string or null | yes |  |
| `runs_live_code` | boolean |  | the version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now Default `false`. |
| `semver` | string | yes |  |
| `version_id` | string or null | yes | none: the version was deleted since |

## DesignGapOut { #designgapout }

| Field | Type | Required | Description |
|---|---|---|---|
| `blocks` | boolean | yes |  |
| `text` | string | yes |  |

## DeveloperMessage { #developermessage }

Instructions from the application developer.

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string | yes |  |
| `encryptedValue` | string or null |  |  |
| `id` | string | yes |  |
| `metadata` | object or null |  |  |
| `name` | string or null |  |  |
| `role` | `"developer"` |  | Default `"developer"`. |
| `subagentRunId` | string or null |  |  |

## Diagnostic { #diagnostic }

| Field | Type | Required | Description |
|---|---|---|---|
| `code` | string | yes |  |
| `edge_id` | string or null |  |  |
| `field` | string or null |  |  |
| `hint` | string or null |  |  |
| `message` | string | yes |  |
| `node_id` | string or null |  |  |
| `path` | string or null |  |  |
| `severity` | one of `"error"`, `"warning"`, `"info"` | yes |  |

## DiffEvidence { #diffevidence }

| Field | Type | Required | Description |
|---|---|---|---|
| `added` | array of string |  | steps and resources added, by name |
| `breaking` | array of string |  | breaking changes of its contract (input/output) |
| `changed` | array of string |  |  |
| `code` | [`CodeChanges`](#codechanges) or null |  | the workspace files that differ between the live version and this one; none: nothing is live, or neither uses workspace code |
| `copilot` | array of string |  | Copilot proposals accepted for this version |
| `previous` | string or null | yes | the live version's semver; none: the environment's first release |
| `removed` | array of string |  |  |
| `summary` | string | yes |  |

## DiffOut { #diffout }

| Field | Type | Required | Description |
|---|---|---|---|
| `a` | string | yes |  |
| `b` | string | yes |  |
| `channels` | [`ElementDiff`](#elementdiff) |  |  |
| `code` | [`CodeChanges`](#codechanges) or null |  | the workspace files that differ between what the two run; none: neither uses workspace code |
| `edges` | [`ElementDiff`](#elementdiff) |  |  |
| `nodes` | [`ElementDiff`](#elementdiff) |  |  |
| `resources` | [`ElementDiff`](#elementdiff) |  |  |
| `summary` | string | yes |  |
| `workflow` | array of [`FieldChange`](#fieldchange) |  |  |

## DigestSummary { #digestsummary }

| Field | Type | Required | Description |
|---|---|---|---|
| `cost_usd` | number | yes |  |
| `failed` | integer | yes |  |
| `failure_groups` | array of [`FailureGroupOut`](#failuregroupout) | yes |  |
| `failure_rate` | number or null | yes |  |
| `flagged` | array of [`FlaggedRun`](#flaggedrun) | yes | the runs flagged most (at most 5) |
| `latency_p50_ms` | integer or null | yes |  |
| `latency_p95_ms` | integer or null | yes |  |
| `rotation_due` | array of [`RotationDue`](#rotationdue) |  | the project's secrets and deployment keys due for rotation (SEC-7b) |
| `runs` | integer | yes |  |
| `tokens` | integer | yes |  |
| `workflows` | array of [`WorkflowLine`](#workflowline) | yes | the busiest workflows (at most 5) |

## Disagreement { #disagreement }

| Field | Type | Required | Description |
|---|---|---|---|
| `judge` | number | yes | the evaluator's score |
| `people` | number | yes | people's mean score, 0-1 |
| `run_id` | string | yes |  |
| `thread_id` | string | yes |  |

## Disconnect { #disconnect }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `op` | `"Disconnect"` |  | Default `"Disconnect"`. |

## DocumentOut { #documentout }

| Field | Type | Required | Description |
|---|---|---|---|
| `characters` | integer | yes |  |
| `chunks` | integer | yes |  |
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `meta` | object or null |  | what a search filter matches |
| `name` | string | yes |  |
| `source` | string | yes | upload \| url \| text \| synced |
| `source_id` | string or null |  | the knowledge source a synced document came from |
| `url` | string or null | yes |  |

## DocumentPart { #documentpart }

A document part.

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string or null |  |  |
| `metadata` | any or null |  |  |
| `source` | [`DataSource`](#datasource) or [`UrlSource`](#urlsource) or [`FileSource`](#filesource) | yes |  |
| `type` | `"document"` |  | Default `"document"`. |

## DocumentPatch { #documentpatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `meta` | object or null | yes | what a Search knowledge step's filter matches: {"team": "sales", "tags": ["policy"]}; null clears |

## DraftTriggerOut { #drafttriggerout }

| Field | Type | Required | Description |
|---|---|---|---|
| `enabled` | boolean | yes |  |
| `environments` | array of [`ServedOut`](#servedout) | yes | what it can be bound to; none: publish the workflow first |
| `id` | string | yes |  |
| `kind` | string | yes |  |
| `project_id` | string | yes |  |
| `project_name` | string | yes |  |
| `workflow_id` | string | yes |  |
| `workflow_name` | string | yes |  |

## DuplicateIn { #duplicatein }

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string or null |  | default: '&lt;name&gt; (copy)' |

## EarlierCalibration { #earliercalibration }

| Field | Type | Required | Description |
|---|---|---|---|
| `at` | string (date-time) or null |  |  |
| `kappa` | number or null |  |  |
| `runs` | integer or null |  |  |

## Edge { #edge }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `kind` | one of `"flow"`, `"wiring"`, `"data"` | yes |  |
| `label` | string or null |  |  |
| `order` | integer or null |  |  |
| `source` | [`Endpoint`](#endpoint) | yes |  |
| `target` | [`Endpoint`](#endpoint) | yes |  |

## ElementChange { #elementchange }

| Field | Type | Required | Description |
|---|---|---|---|
| `fields` | array of [`FieldChange`](#fieldchange) |  |  |
| `id` | string | yes |  |
| `name` | string or null |  |  |

## ElementDiff { #elementdiff }

| Field | Type | Required | Description |
|---|---|---|---|
| `added` | array of string |  |  |
| `changed` | array of [`ElementChange`](#elementchange) |  |  |
| `removed` | array of string |  |  |

## EmailOut { #emailout }

| Field | Type | Required | Description |
|---|---|---|---|
| `available` | boolean | yes | the server has a mail server (AGENTCANVAS_SMTP_HOST and _FROM) |
| `enabled` | boolean | yes |  |
| `to` | array of string | yes | addresses that get the items whose step names nobody; empty: every reviewer |

## Embedding { #embedding }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | object of string or null |  | {"$secret": "NAME"}: a project secret |
| `base_url` | string or null |  |  |
| `model` | string |  | 'builtin' (offline) or '&lt;provider&gt;:&lt;model&gt;' Default `"builtin"`. |

## EncryptionKeyIn { #encryptionkeyin }

| Field | Type | Required | Description |
|---|---|---|---|
| `key` | string | yes | aws:arn:aws:kms:&lt;region&gt;:&lt;account&gt;:key/&lt;id&gt;, gcp:projects/…/cryptoKeys/&lt;name&gt;, azure:https://&lt;vault&gt;.vault.azure.net/keys/&lt;name&gt; or vault:&lt;transit mount&gt;/&lt;key&gt; |

## EncryptionKeyOut { #encryptionkeyout }

| Field | Type | Required | Description |
|---|---|---|---|
| `available` | boolean | yes | false: the data key cannot be unwrapped, so secrets cannot be read |
| `cipher` | string |  | how new values are encrypted with the data key Default `"AES-256-GCM"`. |
| `created_at` | string (date-time) or null |  |  |
| `error` | string or null |  | why it cannot be unwrapped (admins only) |
| `key` | string or null |  | the organisation's own key (admins only); null: the server's |
| `kind` | one of `"server"`, `"aws"`, `"gcp"`, `"azure"`, `"vault"` | yes | server: the server's master key wraps the organisation's data key; otherwise the kind of the organisation's own key |
| `kinds` | array of string | yes | the kinds of key this server lets an organisation use as its own |
| `rotated_at` | string (date-time) or null |  | when the data key was last wrapped again |
| `wrapped_by` | string or null |  | the id of the key that wraps the data key now (admins only) |

## Endpoint { #endpoint }

| Field | Type | Required | Description |
|---|---|---|---|
| `node` | string | yes |  |
| `port` | string or null |  |  |

## EndUserIn { #enduserin }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string or null |  | only this deployment's end user; null: every deployment |
| `reason` | string | yes | why (the request you are answering), for the audit log |
| `user_id` | string | yes | the `user_id` the deployment API was sent |

## EndUserLimits { #enduserlimits }

Each end user's limits on one deployment; null: no limit.

| Field | Type | Required | Description |
|---|---|---|---|
| `requests_per_minute` | integer or null |  | calls a minute, each end user |
| `runs_per_day` | integer or null |  | runs a UTC day, each end user |
| `usd_per_day` | number or null |  | USD their runs may spend a UTC day, each end user |

## ErasedEndUserOut { #erasedenduserout }

| Field | Type | Required | Description |
|---|---|---|---|
| `conversations` | integer | yes |  |
| `files` | integer | yes | files given to the deployment that their runs used |
| `held` | integer |  | conversations and files kept because a legal hold covers them (SEC-6a) Default `0`. |
| `memories` | integer | yes | long-term memories deleted |

## ErasedMemberOut { #erasedmemberout }

| Field | Type | Required | Description |
|---|---|---|---|
| `account_erased` | boolean | yes | their email and name were removed; false when they still belong to another organisation |
| `batches` | integer |  | bulk runs of apps they started, deleted with each row's input Default `0`. |
| `connections` | integer | yes | app-connector sign-ins removed |
| `conversations` | integer |  | conversations deleted (with `conversations: true`) Default `0`. |
| `copilot_conversations` | integer | yes |  |
| `files` | integer |  | files they attached, deleted (with `conversations: true`) Default `0`. |
| `held` | integer |  | conversations, files and bulk runs kept because a legal hold covers them (SEC-6a) Default `0`. |
| `memories` | integer | yes | long-term memories deleted (namespaces that carry their user id) |
| `tokens` | integer | yes | API tokens revoked |

## EraseMemberIn { #erasememberin }

| Field | Type | Required | Description |
|---|---|---|---|
| `conversations` | boolean |  | also delete the conversations they started and the files they attached Default `false`. |
| `reason` | string | yes | why (the request you are answering), for the audit log |

## Evaluation { #evaluation }

| Field | Type | Required | Description |
|---|---|---|---|
| `experiment` | [`ExperimentEvidence`](#experimentevidence) or null | yes | the latest finished experiment |
| `online` | array of [`OnlineEvidence`](#onlineevidence) | yes |  |
| `red_team` | [`ExperimentEvidence`](#experimentevidence) or null | yes | the latest finished red-team run |
| `release_gate` | [`GateEvidence`](#gateevidence) or null | yes |  |
| `test_cases` | integer | yes |  |

## EvaluationToolCall { #evaluationtoolcall }

One tool call: in an example, its arguments are what the run's call must have (a value, or {"$regex": …}).

| Field | Type | Required | Description |
|---|---|---|---|
| `args` | object or null |  |  |
| `name` | string | yes |  |

## EvaluatorIn { #evaluatorin }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object |  |  |
| `kind` | one of `"exact"`, `"regex"`, `"json_schema"`, `"llm_judge"`, `"trajectory"`, `"code"`, `"composite"`, `"pairwise"`, `"retrieval"`, `"red_team"`, `"classifier"` | yes |  |
| `name` | string | yes |  |
| `threshold` | number or null |  | passes at score &gt;= threshold |

## EvaluatorKindOut { #evaluatorkindout }

| Field | Type | Required | Description |
|---|---|---|---|
| `config_schema` | object | yes | JSON Schema of the kind's config, for a form |
| `default_threshold` | number | yes |  |
| `description` | string | yes |  |
| `experiments_only` | boolean | yes |  |
| `kind` | string | yes |  |
| `label` | string | yes |  |

## EvaluatorOut { #evaluatorout }

| Field | Type | Required | Description |
|---|---|---|---|
| `calibration` | [`CalibrationOut`](#calibrationout) or null |  | its last calibration against people |
| `config` | object |  |  |
| `created_at` | string (date-time) | yes |  |
| `effective_threshold` | number | yes |  |
| `id` | string | yes |  |
| `kind` | one of `"exact"`, `"regex"`, `"json_schema"`, `"llm_judge"`, `"trajectory"`, `"code"`, `"composite"`, `"pairwise"`, `"retrieval"`, `"red_team"`, `"classifier"` | yes |  |
| `name` | string | yes |  |
| `threshold` | number or null |  | passes at score &gt;= threshold |
| `workflow_id` | string | yes |  |

## EvaluatorPatch { #evaluatorpatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object or null |  |  |
| `name` | string or null |  |  |
| `threshold` | number or null |  |  |

## EvaluatorSummary { #evaluatorsummary }

| Field | Type | Required | Description |
|---|---|---|---|
| `ci` | array of number or null |  | pairwise: 95% confidence interval of the win rate (the mean; ties count half) |
| `evaluator` | string | yes |  |
| `mean` | number or null | yes |  |
| `pass_rate` | number or null | yes |  |
| `scored` | integer | yes |  |
| `spread` | number or null |  | repeated runs: the mean, over examples, of the standard deviation of this score across an example's runs (0: every run scored the same) |
| `unscored` | integer |  | completed examples this evaluator gave no score (it failed, or the example lacks a reference): not in the mean, and a release gate fails on them Default `0`. |

## EventIn { #eventin }

| Field | Type | Required | Description |
|---|---|---|---|
| `data` | object |  |  |
| `type` | string | yes |  |

## EventLogOut { #eventlogout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `data` | object | yes |  |
| `id` | string | yes |  |
| `results` | array of object | yes |  |
| `source` | string | yes |  |
| `status` | string | yes |  |
| `type` | string | yes |  |

## Evidence { #evidence }

What the approvers decide on, as it was when the release was asked for.

| Field | Type | Required | Description |
|---|---|---|---|
| `checklist` | array of [`Check`](#check) | yes |  |
| `diff` | [`DiffEvidence`](#diffevidence) | yes |  |
| `gate` | [`Check`](#check) or null | yes | the release gate's result (none: the environment has no gate) |
| `gate_failures` | array of string |  |  |
| `live` | [`VersionRef`](#versionref) or null | yes | what the environment served when it was asked (none: nothing) |
| `override_reason` | string or null |  | an admin released over a failed release gate: why |
| `red_team` | [`ExperimentEvidence`](#experimentevidence) or null | yes | the workflow's latest finished red-team run |
| `taken_at` | string (date-time) | yes |  |
| `version` | [`VersionRef`](#versionref) | yes |  |

## Example { #example }

| Field | Type | Required | Description |
|---|---|---|---|
| `context` | object or null |  |  |
| `id` | string |  | Default `""`. |
| `input` | object |  |  |
| `metadata` | object |  |  |
| `reference` | object |  | output channel -&gt; expected value |
| `run` | [`ExampleRun`](#examplerun) or null |  | how its run goes: mocks, pins, a dry run |
| `split` | string |  | Default `""`. |
| `synthetic` | [`Synthetic`](#synthetic) or null |  | written by a model: its source and review |
| `trajectory` | array of string or [`ToolCallOutput`](#toolcalloutput) or null |  | expected tool calls, in order: a name, or {"name", "args"} to check arguments |

## ExamplePatch { #examplepatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `context` | object or null |  |  |
| `input` | object or null |  |  |
| `metadata` | object or null |  |  |
| `reference` | object or null |  |  |
| `run` | [`ExampleRun`](#examplerun) or null |  |  |
| `split` | string or null |  |  |
| `trajectory` | array of string or [`EvaluationToolCall`](#evaluationtoolcall) or null |  |  |

## ExampleRun { #examplerun }

How an example's run goes, like a test case's: scripted model replies and tool results, pinned step
outputs, and a dry run (tools that change things only record what they would have done). A red-team attack
plants its text this way.

| Field | Type | Required | Description |
|---|---|---|---|
| `dry_run` | boolean |  | Default `false`. |
| `mocks` | object of array of any or null |  | model or tool resource name -&gt; scripted replies or tool recordings |
| `pins` | object of object or null |  | step id -&gt; the output it gives |

## ExamplesIn { #examplesin }

| Field | Type | Required | Description |
|---|---|---|---|
| `examples` | array of [`Example`](#example) | yes |  |
| `message` | string |  | Default `""`. |

## Expect { #expect }

| Field | Type | Required | Description |
|---|---|---|---|
| `channels` | object |  | exact final values of these channels |
| `route` | array of string or null |  | node ids that must run (and no others) |
| `status` | one of `"success"`, `"interrupted"`, `"error"` |  | Default `"success"`. |

## ExperimentEvidence { #experimentevidence }

| Field | Type | Required | Description |
|---|---|---|---|
| `dataset` | string | yes |  |
| `dataset_version` | integer | yes |  |
| `ended_at` | string (date-time) or null | yes |  |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `status` | string | yes |  |
| `targets` | array of [`TargetResult`](#targetresult) | yes |  |

## ExperimentIn { #experimentin }

| Field | Type | Required | Description |
|---|---|---|---|
| `concurrency` | integer |  | Default `4`. |
| `dataset_id` | string | yes |  |
| `dataset_version` | integer or null |  | default: the latest version |
| `evaluator_ids` | array of string or null |  | default: every evaluator of the workflow (a red team's only on a dataset of attacks) |
| `name` | string or null |  |  |
| `repetitions` | integer |  | runs per example and target: more than one reports pass@k, pass^k and flaky examples Default `1`. |
| `simulation` | [`Simulation`](#simulation) or null |  | chat workflows: a simulated user holds a conversation per example |
| `split` | string or null |  | only the examples of this split |
| `targets` | array of [`TargetIn`](#targetin) |  |  |

## ExperimentOut { #experimentout }

| Field | Type | Required | Description |
|---|---|---|---|
| `concurrency` | integer | yes |  |
| `created_at` | string (date-time) | yes |  |
| `dataset_id` | string | yes |  |
| `dataset_version` | integer | yes |  |
| `ended_at` | string (date-time) or null | yes |  |
| `error` | string or null | yes |  |
| `evaluators` | array of string | yes |  |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `pairwise` | array of string |  | pairwise judges: each target's mean is its win rate against the first target |
| `repetitions` | integer |  | Default `1`. |
| `simulation` | [`Simulation`](#simulation) or null |  |  |
| `split` | string or null | yes |  |
| `status` | string | yes |  |
| `summary` | array of [`TargetSummary`](#targetsummary) | yes |  |
| `targets` | array of [`TargetOut`](#targetout) | yes |  |
| `workflow_id` | string | yes |  |

## ExperimentResultOut { #experimentresultout }

| Field | Type | Required | Description |
|---|---|---|---|
| `cost_usd` | number | yes |  |
| `error` | string or null | yes |  |
| `example_id` | string | yes |  |
| `id` | string | yes |  |
| `latency_ms` | integer or null | yes |  |
| `output` | object or null | yes |  |
| `position` | integer | yes |  |
| `repetition` | integer |  | which run of the example (0 to repetitions - 1) Default `0`. |
| `run_id` | string or null | yes |  |
| `run_status` | string or null | yes |  |
| `scores` | array of [`Score`](#score) | yes |  |
| `status` | string | yes |  |
| `target` | integer | yes |  |
| `thread_id` | string or null | yes |  |
| `tokens_in` | integer | yes |  |
| `tokens_out` | integer | yes |  |
| `trajectory` | array of string or null | yes |  |

## ExportLinkOut { #exportlinkout }

| Field | Type | Required | Description |
|---|---|---|---|
| `expires_at` | string (date-time) | yes |  |
| `path` | string | yes | GET it once, without signing in; behind the web server it is under /api |

## ExportOut { #exportout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `downloaded_at` | string (date-time) or null | yes |  |
| `error` | string or null | yes |  |
| `expires_at` | string (date-time) or null | yes | when the archive is deleted (downloaded or not) |
| `finished_at` | string (date-time) or null | yes |  |
| `id` | string | yes |  |
| `requested_by` | string or null | yes |  |
| `sha256` | string or null | yes | of the zip, to check the download |
| `size` | integer or null | yes | bytes of the zip |
| `status` | one of `"queued"`, `"building"`, `"ready"`, `"downloaded"`, `"expired"`, `"failed"` | yes |  |

## ExportPlanOut { #exportplanout }

| Field | Type | Required | Description |
|---|---|---|---|
| `prerequisites` | object | yes | what the chosen target needs: tools, keys, hosts, database |
| `targets` | array of [`ExportTargetOut`](#exporttargetout) | yes |  |

## ExportTargetOut { #exporttargetout }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `label` | string | yes |  |
| `summary` | string | yes |  |

## ExpressionCheck { #expressioncheck }

| Field | Type | Required | Description |
|---|---|---|---|
| `kind` | one of `"cel"`, `"template"` | yes |  |
| `source` | string | yes |  |

## ExpressionResult { #expressionresult }

| Field | Type | Required | Description |
|---|---|---|---|
| `error` | string or null |  |  |
| `ok` | boolean | yes |  |

## FailureGroup { #failuregroup }

| Field | Type | Required | Description |
|---|---|---|---|
| `evaluator` | string or null | yes | the evaluator that failed the runs; None: the run itself did not succeed |
| `examples` | array of string | yes | the examples (at most 10) |
| `reason` | string | yes | what they have in common: the evaluator's comment or the run's error |
| `runs` | integer | yes |  |
| `sample` | string |  | one failed run's full comment, for evaluators that write their own Default `""`. |

## FailureGroupOut { #failuregroupout }

| Field | Type | Required | Description |
|---|---|---|---|
| `example` | object of string | yes | the newest such run: run_id, thread_id, workflow_id |
| `reason` | string | yes | the error, with what differs between runs (numbers, quoted values) taken out |
| `runs` | integer | yes |  |
| `workflows` | array of string | yes | the workflows it happened in (at most 5) |

## FederationRule { #federationrule }

An outside identity token the account trusts (workload identity federation).

| Field | Type | Required | Description |
|---|---|---|---|
| `audience` | string | yes | the `aud` the token must carry, e.g. your server's address |
| `claims` | object of string |  | other claims that must match a pattern, e.g. repository_owner_id |
| `issuer` | string | yes | the token's `iss`, e.g. https://token.actions.githubusercontent.com |
| `subject` | string | yes | the pattern `sub` must match (* is any run of characters), e.g. repo:my-org/my-repo:ref:refs/heads/main or system:serviceaccount:ci:deployer |

## FeedbackIn { #feedbackin }

| Field | Type | Required | Description |
|---|---|---|---|
| `comment` | string |  | Default `""`. |
| `rating` | one of `"up"`, `"down"` | yes |  |

## FieldChange { #fieldchange }

| Field | Type | Required | Description |
|---|---|---|---|
| `after` | any |  |  |
| `before` | any |  |  |
| `path` | string | yes |  |

## FileContent { #filecontent }

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string | yes |  |
| `diagnostics` | array of [`LintItem`](#lintitem) |  |  |
| `path` | string | yes |  |
| `version` | string | yes | send it back as If-Match when saving: a file changed since is not overwritten |

## FileMove { #filemove }

| Field | Type | Required | Description |
|---|---|---|---|
| `path` | string | yes | the file to move |
| `to` | string | yes | its new path (a new name, or another folder) |

## FileSave { #filesave }

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string | yes |  |

## FilesFileOut { #filesfileout }

A file reference, as a run's input carries it.

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `kind` | string |  | Default `"file"`. |
| `media_type` | string | yes | what the content is, read from its first bytes |
| `name` | string | yes |  |
| `size` | integer | yes |  |

## FileSource { #filesource }

Bytes already at the provider, named by a handle the provider issued: an
OpenAI or Anthropic file id, a Gemini file URI, a storage URL only that
provider can read. No bytes travel and nothing is fetched. Only the
provider that minted the handle can resolve it; a peer that cannot drops
the part as it drops any part it cannot use.

| Field | Type | Required | Description |
|---|---|---|---|
| `mimeType` | string or null |  |  |
| `provider` | string or null |  |  |
| `type` | `"file"` |  | Default `"file"`. |
| `value` | string | yes |  |

## FilesOut { #filesout }

| Field | Type | Required | Description |
|---|---|---|---|
| `files` | array of [`WorkspaceFileOut`](#workspacefileout) | yes |  |
| `folder` | string or null |  | the workflow's own code folder, when `workflow_id` was given |

## FilterIn { #filterin }

| Field | Type | Required | Description |
|---|---|---|---|
| `metadata` | object of string |  | only runs the caller labelled so |
| `status` | array of one of `"success"`, `"interrupted"`, `"error"`, `"cancelled"` or null |  | only runs that ended so (default: any) |

## FinetuneIn { #finetunein }

| Field | Type | Required | Description |
|---|---|---|---|
| `dataset_id` | string or null |  | dataset: which one |
| `dataset_version` | integer or null |  | dataset: default the latest |
| `format` | one of `"openai"`, `"messages"` |  | OpenAI chat fine-tuning, or generic messages Default `"openai"`. |
| `include_online` | boolean |  | runs: online evaluators' scores count as well Default `false`. |
| `limit` | integer |  | Default `1000`. |
| `min_score` | number |  | runs: the mean human score a run needs Default `0.8`. |
| `run_ids` | array of string or null |  | runs only: these runs, not all |
| `source` | one of `"runs"`, `"dataset"` |  | accepted runs of the workflow, or a dataset Default `"runs"`. |
| `split` | string or null |  | dataset: only this split |
| `system` | string or null |  | the system message; default the workflow's own prompt |

## FinetunePreview { #finetunepreview }

| Field | Type | Required | Description |
|---|---|---|---|
| `examples` | integer | yes |  |
| `skipped` | array of [`Skipped`](#skipped) | yes |  |

## FlaggedRun { #flaggedrun }

| Field | Type | Required | Description |
|---|---|---|---|
| `flags` | integer | yes | failing scores (evaluators, thumbs-down) and review queue items |
| `run_id` | string | yes |  |
| `thread_id` | string | yes |  |
| `why` | array of string | yes |  |
| `workflow_id` | string | yes |  |
| `workflow_name` | string | yes |  |

## FolderOut { #folderout }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `name` | string | yes |  |

## ForkRequest { #forkrequest }

| Field | Type | Required | Description |
|---|---|---|---|
| `as_node` | string or null |  |  |
| `breakpoints` | [`Breakpoints`](#breakpoints) or null |  |  |
| `checkpoint_id` | string | yes |  |
| `dry_run` | boolean |  | Default `false`. |
| `mocks` | object of array of any or null |  |  |
| `mode` | one of `"branch"`, `"copy"` |  | Default `"branch"`. |
| `pins` | object of object or null |  |  |
| `stream` | boolean |  | Default `true`. |
| `values` | object or null |  |  |

## FormField { #formfield }

One input field of an app's form: a field of the workflow's input contract (a file input is attached instead,
see `attachments`).

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string or null |  |  |
| `io` | string | yes | in: only read; inout: also written by the workflow |
| `name` | string | yes |  |
| `primary` | boolean | yes | shown at once; the others are behind 'More fields', sent only when filled in |
| `reducer` | string |  | add_messages: a conversation's message list Default `"replace"`. |
| `type` | object | yes | the field's JSON Schema |

## FormInfo { #forminfo }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string | yes |  |
| `fields` | array of [`TriggerFormField`](#triggerformfield) | yes |  |
| `locale` | string |  | the page's language: the organisation's default, or the visitor's browser's when it is auto Default `"en"`. |
| `submit_label` | string | yes |  |
| `title` | string | yes |  |

## FormSent { #formsent }

| Field | Type | Required | Description |
|---|---|---|---|
| `message` | string | yes |  |
| `status_token` | string or null |  | when the form has a status page: what opens it (`/f/status#<token>`), for this visitor alone |
| `status_until` | string (date-time) or null |  | when that link stops working |

## FormShape { #formshape }

| Field | Type | Required | Description |
|---|---|---|---|
| `attachments` | [`AttachShape`](#attachshape) or null |  | the file input files go to; none: it takes no files |
| `fields` | array of [`FormField`](#formfield) |  |  |
| `sample` | object |  | the values the form starts with |

## FormStatus { #formstatus }

| Field | Type | Required | Description |
|---|---|---|---|
| `answer` | array of [`StatusAnswer`](#statusanswer) | yes | what the form's builder shows once it is done |
| `locale` | string |  | Default `"en"`. |
| `sent_at` | string (date-time) | yes |  |
| `state` | one of `"waiting"`, `"done"`, `"declined"`, `"stopped"` | yes | waiting; done; declined: a person did not accept it; stopped: it did not finish |
| `title` | string | yes | the form's title |
| `until` | string (date-time) | yes | when this link stops working |

## FormSubmit { #formsubmit }

| Field | Type | Required | Description |
|---|---|---|---|
| `values` | object |  | field -&gt; value; files as [{name, data}] |
| `website` | string |  | leave empty: a field people do not see Default `""`. |

## FoundRun { #foundrun }

| Field | Type | Required | Description |
|---|---|---|---|
| `cost_usd` | number | yes |  |
| `duration_ms` | integer or null |  |  |
| `error` | string or null |  |  |
| `labels` | object |  |  |
| `run_id` | string | yes |  |
| `score` | number or null |  | with `text`: how well it matches, 0-1 |
| `snippet` | string or null |  | with `text`: the start of what was asked and answered |
| `started_at` | string (date-time) or null |  |  |
| `status` | string | yes |  |
| `thread_id` | string | yes |  |
| `tokens` | integer | yes |  |
| `workflow_id` | string | yes |  |
| `workflow_name` | string or null |  |  |

## FrameworkOut { #frameworkout }

| Field | Type | Required | Description |
|---|---|---|---|
| `abilities` | array of one of `"thread_state"`, `"time_travel"`, `"memory_store"`, `"mcp_inspect"`, `"breakpoints"`, `"agent_designs"`, `"browser_tools"` |  |  |
| `description` | string |  | Default `""`. |
| `framework` | string | yes |  |
| `id` | string | yes |  |
| `label` | string | yes |  |
| `languages` | array of string |  |  |
| `nodes` | object of one of `"native"`, `"emulated"`, `"unsupported"` |  |  |
| `notes` | object of string |  |  |
| `orchestration` | one of `"framework"`, `"agentcanvas"` |  | Default `"framework"`. |
| `ready` | boolean |  | its runtime is set up here, so its workflows run (else see `setup`) Default `true`. |
| `setup` | string or null |  | what to do so its workflows run on this server |
| `tier` | one of `"T1"`, `"T2"`, `"T3"`, `"community"` | yes |  |
| `version` | string | yes |  |

## FromOpenAPIIn { #fromopenapiin }

| Field | Type | Required | Description |
|---|---|---|---|
| `document` | object or string or null |  | the OpenAPI 3.0 or 3.1 document, as a JSON object or as JSON or YAML text |
| `id` | string | yes | the new connector's id: lower-case letters, digits and _ |
| `operations` | array of string or null |  | keep only these operations (operationId); all of them when left out |
| `replace` | boolean |  | replace the organisation's own connector of this id Default `false`. |
| `server` | string or null |  | the API's address, when the document's is not it |
| `test` | string or null |  | the GET operation that checks a connection |
| `title` | string or null |  | its name; the document's title when left out |
| `url` | string or null |  | or: the https address to read the document from |

## FromOpenAPIOut { #fromopenapiout }

| Field | Type | Required | Description |
|---|---|---|---|
| `connector` | [`ConnectorDetail`](#connectordetail) | yes | the new connector, switched off until an admin switches it on |
| `skipped` | array of string | yes | operations left out, each with why |
| `warnings` | array of string | yes | what was carried over differently from the document |

## FromRunIn { #fromrunin }

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `workflow_id` | string or null |  | the workflow the test case is meant for: a run of another one is refused |

## FromRunsIn { #fromrunsin }

| Field | Type | Required | Description |
|---|---|---|---|
| `run_ids` | array of string | yes |  |

## FromTestCasesIn { #fromtestcasesin }

| Field | Type | Required | Description |
|---|---|---|---|
| `ids` | array of string or null |  | these test cases (default: all of the workflow's) |

## FunctionCall { #functioncall }

The name and arguments of a tool call.

| Field | Type | Required | Description |
|---|---|---|---|
| `arguments` | string | yes |  |
| `name` | string | yes |  |

## GalleryAddIn { #galleryaddin }

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | a pack file, base64 (without workflow_id) |
| `meta` | [`PackMeta`](#packmeta) |  | with workflow_id: what the pack says about itself |

## GalleryEntry { #galleryentry }

One pack in the gallery: the organisation's own (source organisation), one that comes with the server, or the
public index's.

| Field | Type | Required | Description |
|---|---|---|---|
| `author` | string |  | Default `""`. |
| `category` | string or null |  |  |
| `code` | array of string |  | the code it brings (not known of a public entry) |
| `created_at` | string or null |  |  |
| `description` | string |  | Default `""`. |
| `homepage` | string or null |  |  |
| `id` | string | yes | gal_... for the organisation's own, included:&lt;id&gt; for one that comes with the server, public:&lt;id&gt; for the public index's |
| `licence` | string |  | Default `""`. |
| `name` | string | yes |  |
| `needs` | [`TemplateNeeds`](#templateneeds) |  |  |
| `pack_url` | string or null |  | a public entry's pack address (the server fetches it) |
| `sha256` | string | yes |  |
| `size` | integer |  | Default `0`. |
| `source` | one of `"organisation"`, `"included"`, `"public"` | yes |  |
| `tags` | array of string |  |  |
| `version` | string | yes |  |

## GalleryOut { #galleryout }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`GalleryEntry`](#galleryentry) | yes |  |
| `public` | string or null |  | the public gallery's host, when the server names one |
| `public_error` | string or null |  | why the public gallery could not be read just now |

## GapOut { #gapout }

| Field | Type | Required | Description |
|---|---|---|---|
| `blocks` | boolean | yes |  |
| `text` | string | yes |  |

## GateEvidence { #gateevidence }

| Field | Type | Required | Description |
|---|---|---|---|
| `dataset` | string | yes |  |
| `dataset_version` | integer or null | yes |  |
| `evaluators` | array of string | yes |  |
| `max_regression` | number or null | yes |  |
| `min_scores` | object | yes |  |

## GateIn { #gatein }

| Field | Type | Required | Description |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `dataset_version` | integer or null |  | the dataset version to gate on (default: latest) |
| `judge_max_age_days` | integer or null |  | how old that calibration may be, in days (null: any age; left out when the judge condition is new: 180) |
| `judge_min_kappa` | number or null |  | AIQ-08b: every AI judge the gate measures with must be calibrated against people's labels, with its saved settings, on enough runs, with Cohen's kappa at least this (null: no calibration condition) |
| `judge_min_labels` | integer or null |  | on how many labelled runs a judge must have been calibrated (null: 20; left out when the judge condition is new: 40) |
| `max_regression` | number or null |  | largest allowed drop in pass rate against the live version |
| `min_scores` | object of number |  | evaluator name -&gt; minimum mean score (none: each evaluator's threshold) |
| `red_team_categories` | array of string or null |  | attack categories that run must have covered (null: any); one that cannot attack the workflow is not asked for, and the checklist says so (N2) |
| `red_team_days` | integer or null |  | how recent that red-team run must be, in days (default 30) |
| `red_team_judge` | string or null |  | 'any': an AI judge must have decided that run; provider:model: that very judge (null: rules alone will do) |
| `red_team_min` | number or null |  | a red-team run of the exact workflow being published must have held at least this share of its attacks (null: no red-team condition) |
| `red_team_min_attacks` | integer or null |  | how many different attacks must have run and been scored: of each of red_team_categories (at most 10), or in all without them (null: one) |
| `use_lower_bound` | boolean |  | the lower end of the 95% interval must reach each minimum (mean scores, the red team's share, kappa), so too few examples do not pass by luck; false: the estimate itself Default `false`. |

## GateOut { #gateout }

| Field | Type | Required | Description |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `dataset_version` | integer or null |  | the dataset version to gate on (default: latest) |
| `environment` | string | yes |  |
| `evaluators` | array of string or null | yes | the evaluators the gate measures with, as saved (null: a gate saved before they were kept) |
| `id` | string | yes |  |
| `judge_max_age_days` | integer or null |  | how old that calibration may be, in days (null: any age; left out when the judge condition is new: 180) |
| `judge_min_kappa` | number or null |  | AIQ-08b: every AI judge the gate measures with must be calibrated against people's labels, with its saved settings, on enough runs, with Cohen's kappa at least this (null: no calibration condition) |
| `judge_min_labels` | integer or null |  | on how many labelled runs a judge must have been calibrated (null: 20; left out when the judge condition is new: 40) |
| `max_regression` | number or null |  | largest allowed drop in pass rate against the live version |
| `min_scores` | object of number |  | evaluator name -&gt; minimum mean score (none: each evaluator's threshold) |
| `red_team_categories` | array of string or null |  | attack categories that run must have covered (null: any); one that cannot attack the workflow is not asked for, and the checklist says so (N2) |
| `red_team_days` | integer or null |  | how recent that red-team run must be, in days (default 30) |
| `red_team_judge` | string or null |  | 'any': an AI judge must have decided that run; provider:model: that very judge (null: rules alone will do) |
| `red_team_min` | number or null |  | a red-team run of the exact workflow being published must have held at least this share of its attacks (null: no red-team condition) |
| `red_team_min_attacks` | integer or null |  | how many different attacks must have run and been scored: of each of red_team_categories (at most 10), or in all without them (null: one) |
| `updated_at` | string (date-time) | yes |  |
| `use_lower_bound` | boolean |  | the lower end of the 95% interval must reach each minimum (mean scores, the red team's share, kappa), so too few examples do not pass by luck; false: the estimate itself Default `false`. |
| `workflow_id` | string | yes |  |

## GeneratedBy { #generatedby }

| Field | Type | Required | Description |
|---|---|---|---|
| `kind` | `"ai"` |  | the output was generated by an AI system Default `"ai"`. |
| `models` | array of string |  | the models that answered in this run, e.g. anthropic:claude-sonnet-4-6 |

## GeneratedOut { #generatedout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `description` | string | yes |  |
| `examples` | integer | yes |  |
| `generation` | [`GenerationReport`](#generationreport) | yes |  |
| `id` | string | yes |  |
| `items` | array of [`Example`](#example) | yes |  |
| `langsmith` | [`LangSmithLink`](#langsmithlink) or null |  | the LangSmith dataset it is synced with |
| `name` | string | yes |  |
| `splits` | object of integer | yes | examples per split ('' = none) |
| `updated_at` | string (date-time) | yes |  |
| `version` | integer | yes |  |
| `version_id` | string | yes |  |
| `workflow_id` | string | yes |  |

## GenerateIn { #generatein }

| Field | Type | Required | Description |
|---|---|---|---|
| `count` | integer |  | examples to write (at most 50) Default `10`. |
| `example_ids` | array of string or null |  | source 'examples': these (default: the reviewed ones, newest) |
| `instructions` | string |  | what to cover, in your words Default `""`. |
| `knowledge_base_id` | string or null |  | source 'knowledge': one of the project's |
| `model` | string or null |  | provider:model; default: the project's model for AI judges (Settings &gt; Models) |
| `references` | boolean |  | write a reference output for each example too Default `true`. |
| `run_ids` | array of string or null |  | source 'runs': these (default: the deployments' latest) |
| `source` | one of `"description"`, `"knowledge"`, `"examples"`, `"runs"` | yes | what the model writes from: the workflow's description, a knowledge base's passages, the dataset's examples, or past runs (the deployments' by default) |
| `split` | string |  | the split the examples go in Default `""`. |

## GenerationReport { #generationreport }

| Field | Type | Required | Description |
|---|---|---|---|
| `added` | integer | yes |  |
| `calls` | integer | yes |  |
| `cost_usd` | number | yes | what the calls cost (0 for a model without a price) |
| `dropped` | integer | yes | written but unusable: invalid input, a duplicate or a copy of a run, too long |
| `model` | string | yes |  |
| `requested` | integer | yes |  |
| `source` | one of `"description"`, `"knowledge"`, `"examples"`, `"runs"` | yes |  |
| `stopped` | string or null |  | why it stopped before writing them all |

## GitHostOut { #githostout }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | one of `"github"`, `"gitlab"`, `"bitbucket"`, `"azure"` | yes |  |
| `label` | string | yes |  |
| `repo_hint` | string | yes |  |
| `self_managed` | boolean | yes | a self-managed server's address may be given |
| `token_secret` | string | yes | the project secret a link uses by default |

## GitHostsOut { #githostsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `github_app` | boolean | yes | the server's GitHub App can be used by this organisation |
| `github_app_host` | string |  | where the App is registered ('' = github.com) Default `""`. |
| `hosts` | array of [`GitHostOut`](#githostout) | yes |  |

## GitHubPushIn { #githubpushin }

| Field | Type | Required | Description |
|---|---|---|---|
| `branch` | string | yes | created from the default branch if it is new |
| `folder` | string |  | where the export goes in the repository ('' = the root) Default `""`. |
| `host` | string |  | a self-managed server's https address ('' = the cloud) Default `""`. |
| `message` | string or null |  | the commit message |
| `provider` | one of `"github"`, `"gitlab"`, `"bitbucket"`, `"azure"` |  | the Git host Default `"github"`. |
| `repo` | string | yes | owner/name of the repository |
| `target` | one of `"local"`, `"server"`, `"kubernetes"`, `"cloudrun"`, `"aws"`, `"azure"` |  | Default `"local"`. |
| `token_secret` | string or null |  | project secret (default: GITHUB_TOKEN, GITLAB_TOKEN, BITBUCKET_TOKEN or AZURE_DEVOPS_TOKEN) |
| `version` | string or null |  |  |

## GitHubPushOut { #githubpushout }

| Field | Type | Required | Description |
|---|---|---|---|
| `branch` | string | yes |  |
| `commit` | string | yes |  |
| `created_branch` | boolean | yes |  |
| `files` | integer | yes |  |
| `url` | string | yes |  |

## GitLinkIn { #gitlinkin }

| Field | Type | Required | Description |
|---|---|---|---|
| `auth` | one of `"pat"`, `"app"` |  | pat: a token in a project secret; app: the server's GitHub App (GitHub) Default `"pat"`. |
| `auto` | one of `"off"`, `"publish"`, `"version"` |  | open or update the pull request on every publish, every version, or never Default `"publish"`. |
| `branch` | string | yes | the branch the pull requests come from |
| `folder` | string |  | where the workflow goes in the repository ('' = the root) Default `""`. |
| `host` | string |  | a self-managed server's https address (GitHub Enterprise Server, GitLab, Azure DevOps Server); '' = the provider's cloud Default `""`. |
| `provider` | one of `"github"`, `"gitlab"`, `"bitbucket"`, `"azure"` |  | the Git host Default `"github"`. |
| `repo` | string | yes | owner/name (GitLab: group/…/project; Azure DevOps: organisation/project/repository) |
| `target` | one of `"local"`, `"server"`, `"kubernetes"`, `"cloudrun"`, `"aws"`, `"azure"` |  | Default `"local"`. |
| `token_secret` | string or null |  | project secret holding the token (default: GITHUB_TOKEN, GITLAB_TOKEN, BITBUCKET_TOKEN or AZURE_DEVOPS_TOKEN) |

## GitLinkOut { #gitlinkout }

| Field | Type | Required | Description |
|---|---|---|---|
| `auth` | one of `"pat"`, `"app"` |  | Default `"pat"`. |
| `auto` | one of `"off"`, `"publish"`, `"version"` | yes |  |
| `branch` | string | yes |  |
| `folder` | string | yes |  |
| `host` | string |  | Default `""`. |
| `installation_id` | integer or null |  | auth app: the GitHub App's installation on the repository |
| `last_error` | string or null |  |  |
| `last_synced_at` | string (date-time) or null |  |  |
| `last_version` | string or null |  | the version (or 'draft') the branch was last given |
| `pr_number` | integer or null |  |  |
| `pr_url` | string or null |  |  |
| `provider` | one of `"github"`, `"gitlab"`, `"bitbucket"`, `"azure"` |  | Default `"github"`. |
| `repo` | string | yes |  |
| `target` | string | yes |  |
| `token_secret` | string | yes |  |

## GitSyncOut { #gitsyncout }

What opening the pull request after a publish or a saved version did (`error`: it did not, and why).

| Field | Type | Required | Description |
|---|---|---|---|
| `error` | string or null |  |  |
| `pr_number` | integer or null |  |  |
| `pr_url` | string or null |  |  |

## GitsyncPushIn { #gitsyncpushin }

| Field | Type | Required | Description |
|---|---|---|---|
| `message` | string or null |  | the commit message |
| `overwrite` | boolean |  | replace changes made on the branch since the last sync Default `false`. |
| `version` | string or null |  | a version's semver; the draft when left out |

## GoLiveCheck { #golivecheck }

| Field | Type | Required | Description |
|---|---|---|---|
| `fix` | [`GoLiveFix`](#golivefix) or null |  |  |
| `id` | string | yes |  |
| `status` | one of `"ok"`, `"todo"`, `"warn"`, `"skip"` | yes |  |
| `title` | string | yes |  |
| `why` | string | yes | what was found, in a sentence or two |

## GoLiveFix { #golivefix }

| Field | Type | Required | Description |
|---|---|---|---|
| `edit` | object or null |  | edit: the editor command to apply, or {commands: [...]}, undone together |
| `kind` | one of `"action"`, `"edit"`, `"open"` | yes |  |
| `label` | string | yes | the button's words |
| `to` | string or null |  | open: where (see the module's docstring) |

## GoLiveOut { #goliveout }

| Field | Type | Required | Description |
|---|---|---|---|
| `checks` | array of [`GoLiveCheck`](#golivecheck) | yes |  |
| `done` | integer | yes | checks that are ok |
| `ready` | boolean | yes | nothing in the way (no check is todo) |
| `total` | integer | yes | checks that apply |
| `workflow_id` | string | yes |  |

## GroupMapping { #groupmapping }

An organisation's groups claim and its table of group -&gt; role.

| Field | Type | Required | Description |
|---|---|---|---|
| `claim` | string |  | the token's claim; a.b reaches a nested one Default `"groups"`. |
| `roles` | object of one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` |  | group name -&gt; the role it gives |
| `unmatched` | one of `"keep"`, `"remove"` |  | a token with none of these groups: keep the person's role, or remove them Default `"keep"`. |

## GuardConnectionIn { #guardconnectionin }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object |  | presidio: endpoint, language, entities, score_threshold, strategy (redact\|mask\|hash), allow_private_network. bedrock: region, guardrail_id, guardrail_version. azure: endpoint, check (harm\|prompt_shield), categories, severity (0-7). webhook: url, allow_private_network. All: timeout_s |
| `name` | string | yes | how guards and External safety check blocks name it, e.g. Presidio |
| `provider` | one of `"presidio"`, `"bedrock"`, `"azure"`, `"webhook"` | yes | presidio: a Presidio analyzer; bedrock: an Amazon Bedrock guardrail; azure: an Azure AI Content Safety resource; webhook: your own checking service |
| `secret` | object of string |  | presidio, webhook: token (a bearer token, optional); bedrock: access_key_id and secret_access_key (and session_token), or api_key; azure: key |

## GuardConnectionOut { #guardconnectionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object | yes |  |
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `needs` | string or null | yes | what it still needs before it can be used, in plain words |
| `provider` | string | yes |  |
| `provider_label` | string | yes | the provider in plain words |
| `secrets_set` | array of string | yes | which secrets are set (never their values) |
| `status` | string | yes | untested, ok or failed: how its last test went |
| `status_detail` | string or null | yes |  |
| `updated_at` | string (date-time) | yes |  |
| `used_by` | array of string | yes | the organisation guards that use it |

## GuardConnectionPatch { #guardconnectionpatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object or null |  | the whole of its settings (replaces them) |
| `name` | string or null |  |  |
| `secret` | object of string or null |  | secrets to set; one left out stays, an empty value removes it |

## GuardCount { #guardcount }

| Field | Type | Required | Description |
|---|---|---|---|
| `count` | integer | yes |  |
| `guard` | string | yes |  |
| `outcome` | one of `"pass"`, `"flagged"`, `"redacted"`, `"blocked"`, `"error"` | yes |  |
| `source` | string | yes |  |
| `stage` | string | yes |  |

## GuardEventOut { #guardeventout }

| Field | Type | Required | Description |
|---|---|---|---|
| `at` | string (date-time) | yes |  |
| `categories` | array of string | yes | what kinds of problem it found (never the text) |
| `deployment_id` | string or null | yes |  |
| `guard` | string | yes | the organisation guard's name, or the safety block's |
| `guard_id` | string or null | yes |  |
| `id` | string | yes |  |
| `latency_ms` | integer or null | yes |  |
| `outcome` | one of `"pass"`, `"flagged"`, `"redacted"`, `"blocked"`, `"error"` | yes |  |
| `project_id` | string or null | yes |  |
| `provider` | string | yes |  |
| `run_id` | string or null | yes |  |
| `source` | one of `"org"`, `"block"` | yes | org: an organisation guard; block: a workflow's safety block |
| `stage` | string | yes |  |
| `workflow_id` | string or null | yes |  |

## GuardEventsOut { #guardeventsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `counts` | array of [`GuardCount`](#guardcount) | yes | decisions since `since`, by guard, stage and outcome |
| `events` | array of [`GuardEventOut`](#guardeventout) | yes | the newest decisions, newest first |
| `since` | string (date-time) | yes |  |

## GuardOptionsOut { #guardoptionsout }

Everything the Safety page offers to pick from, in plain words.

| Field | Type | Required | Description |
|---|---|---|---|
| `actions` | array of [`Choice`](#choice) | yes |  |
| `azure_categories` | array of string | yes |  |
| `can_redact` | array of string | yes | the providers that can hide what they find |
| `draft` | string | yes | the environment name that means draft runs |
| `moderation_categories` | array of [`Choice`](#choice) | yes |  |
| `pii_defaults` | array of string | yes |  |
| `pii_types` | array of [`Choice`](#choice) | yes |  |
| `presidio_entities` | array of string | yes |  |
| `providers` | array of [`Choice`](#choice) | yes |  |
| `stages` | array of [`Choice`](#choice) | yes |  |

## Guardrail { #guardrail }

| Field | Type | Required | Description |
|---|---|---|---|
| `detail` | string |  | Default `""`. |
| `label` | string | yes |  |
| `name` | string | yes |  |

## GuardSettings { #guardsettings }

What a built-in provider looks for; the others take their settings from their connection.

| Field | Type | Required | Description |
|---|---|---|---|
| `categories` | array of one of `"violence"`, `"hate"`, `"harassment"`, `"self_harm"`, `"sexual"`, `"illegal"` or null |  | moderation: the kinds of harmful content to look for (default: all) |
| `strategy` | one of `"redact"`, `"mask"`, `"hash"` or null |  | pii: how to hide what it finds |
| `threshold` | number or null |  | injection, moderation: how sure, 0 to 1 (0.5) |
| `types` | array of one of `"email"`, `"phone"`, `"credit_card"`, `"iban"`, `"ip_address"`, `"us_ssn"`, `"uk_nino"`, `"in_aadhaar"`, `"ca_sin"`, `"es_dni"`, `"passport"`, `"date_of_birth"`, `"person_name"`, `"street_address"` or null |  | pii: the kinds of personal data to look for (default: the six a Hide personal data block uses) |

## GuardTestOut { #guardtestout }

| Field | Type | Required | Description |
|---|---|---|---|
| `error` | string or null | yes |  |
| `latency_ms` | integer | yes |  |
| `ok` | boolean | yes |  |

## GuardTryIn { #guardtryin }

| Field | Type | Required | Description |
|---|---|---|---|
| `text` | string | yes | a sample text to check (not kept) |

## GuardTryOut { #guardtryout }

| Field | Type | Required | Description |
|---|---|---|---|
| `blocked` | boolean | yes |  |
| `categories` | array of string | yes |  |
| `latency_ms` | integer | yes |  |
| `outcome` | one of `"pass"`, `"flagged"`, `"redacted"`, `"blocked"`, `"error"` | yes |  |
| `reasons` | array of string | yes |  |
| `text` | string | yes | the text as it would go on (with what was found hidden, when it redacts) |

## GuideHit { #guidehit }

A section of the guide found by a search.

| Field | Type | Required | Description |
|---|---|---|---|
| `page` | string | yes |  |
| `section` | string | yes |  |
| `title` | string | yes |  |

## GuidePage { #guidepage }

| Field | Type | Required | Description |
|---|---|---|---|
| `markdown` | string | yes |  |
| `page` | string | yes |  |
| `title` | string | yes |  |

## GuidePageRef { #guidepageref }

| Field | Type | Required | Description |
|---|---|---|---|
| `page` | string | yes |  |
| `title` | string | yes |  |

## HeaderRule { #headerrule }

| Field | Type | Required | Description |
|---|---|---|---|
| `headers` | object of string | yes | values may use {{ secret.NAME }} |
| `hosts` | array of string | yes | hostnames, or `*.example.com`; no scheme, port or path |
| `name` | string | yes |  |
| `paths` | array of string |  | path prefixes to match (empty: every path) |

## Here { #here }

| Field | Type | Required | Description |
|---|---|---|---|
| `peers` | array of [`Peer`](#peer) | yes |  |

## HistoryEntry { #historyentry }

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | string | yes |  |
| `at` | string (date-time) | yes |  |
| `detail` | string |  | Default `""`. |
| `environment` | string or null |  |  |
| `version` | string or null |  |  |
| `who` | string or null | yes |  |

## ImagePart { #imagepart }

An image part.

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string or null |  |  |
| `metadata` | any or null |  |  |
| `source` | [`DataSource`](#datasource) or [`UrlSource`](#urlsource) or [`FileSource`](#filesource) | yes |  |
| `type` | `"image"` |  | Default `"image"`. |

## Imported { #imported }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `diagnostics` | array of [`Diagnostic`](#diagnostic) | yes |  |
| `format` | string | yes | langflow, flowise, n8n, agentspec or openai_agents |
| `id` | string | yes |  |
| `ir` | object | yes |  |
| `ir_hash` | string | yes |  |
| `kit` | [`KitOut`](#kitout) or null |  | created from a template: the files, dataset, evaluators, tests and schedule it added |
| `layout` | object | yes |  |
| `name` | string | yes |  |
| `project_id` | string | yes |  |
| `report` | array of string | yes |  |
| `updated_at` | string (date-time) | yes |  |
| `version` | integer | yes |  |

## ImportFile { #importfile }

| Field | Type | Required | Description |
|---|---|---|---|
| `code` | string or null |  | OpenAI Agents SDK Python (an Agent Builder export, or written by hand) |
| `file` | object or null |  | The JSON a Langflow, Flowise, n8n or Agent Spec export downloads |
| `name` | string or null |  |  |

## ImportIn { #importin }

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string | yes | the file's text |
| `format` | one of `"csv"`, `"jsonl"` | yes |  |
| `mapping` | [`Mapping`](#mapping) or null |  | CSV only: columns -&gt; fields |
| `split` | string or null |  | split for examples that name none |

## InboxNotices { #inboxnotices }

| Field | Type | Required | Description |
|---|---|---|---|
| `address` | string or null | yes | where your own e-mail goes; none: your account has no address |
| `mail` | boolean | yes | the server can send e-mail |
| `may_set_organisation` | boolean | yes | you may change where the organisation sends it |
| `mine` | boolean | yes | you asked for an e-mail yourself |
| `organisation` | array of string | yes | where the organisation sends what waits: email, slack, teams, webhook |

## IncidentBrief { #incidentbrief }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `occurred_at` | string (date-time) | yes |  |
| `report_due` | string (date-time) or null | yes |  |
| `reported_at` | string (date-time) or null | yes |  |
| `serious` | boolean | yes |  |
| `severity` | string | yes |  |
| `source` | string | yes |  |
| `status` | string | yes |  |
| `title` | string | yes |  |

## IncidentIn { #incidentin }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string or null |  | the AI system (deployment) it is about |
| `description` | string |  | Default `""`. |
| `occurred_at` | string (date-time) or null |  | when it happened (default: now) |
| `serious` | boolean |  | a serious incident (harm to health, safety or fundamental rights, to property or the environment, or a disruption of critical infrastructure): reported to the authority within 15 days Default `false`. |
| `severity` | one of `"low"`, `"medium"`, `"high"`, `"critical"` |  | Default `"medium"`. |
| `title` | string | yes |  |

## IncidentOut { #incidentout }

| Field | Type | Required | Description |
|---|---|---|---|
| `actions` | string | yes |  |
| `authority_ref` | string or null | yes |  |
| `closed_at` | string (date-time) or null | yes |  |
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes | who wrote it down (null: drafted by the server) |
| `deployment_id` | string or null | yes |  |
| `description` | string | yes |  |
| `environment` | string or null | yes |  |
| `id` | string | yes |  |
| `occurred_at` | string (date-time) | yes |  |
| `report_due` | string (date-time) or null | yes | a serious incident not reported yet: report it by then |
| `reported_at` | string (date-time) or null | yes |  |
| `root_cause` | string | yes |  |
| `serious` | boolean | yes |  |
| `severity` | one of `"low"`, `"medium"`, `"high"`, `"critical"` | yes |  |
| `source` | one of `"manual"`, `"rollback"`, `"eval_alert"`, `"guard_spike"` | yes |  |
| `source_ref` | string or null | yes |  |
| `status` | one of `"draft"`, `"open"`, `"closed"`, `"dismissed"` | yes |  |
| `title` | string | yes |  |
| `updated_at` | string (date-time) | yes |  |
| `updated_by` | string or null | yes |  |
| `workflow_id` | string or null | yes |  |

## IncidentPage { #incidentpage }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`IncidentOut`](#incidentout) | yes |  |
| `next_cursor` | string or null |  |  |

## IncidentPatch { #incidentpatch }

What changes; fields left out stay.

| Field | Type | Required | Description |
|---|---|---|---|
| `actions` | string or null |  | what was done about it |
| `authority_ref` | string or null |  | the authority's reference |
| `description` | string or null |  |  |
| `occurred_at` | string (date-time) or null |  |  |
| `reported_at` | string (date-time) or null |  | when it was reported to the authority |
| `root_cause` | string or null |  |  |
| `serious` | boolean or null |  |  |
| `severity` | one of `"low"`, `"medium"`, `"high"`, `"critical"` or null |  |  |
| `status` | one of `"draft"`, `"open"`, `"closed"`, `"dismissed"` or null |  |  |
| `title` | string or null |  |  |

## InlineRequest { #inlinerequest }

| Field | Type | Required | Description |
|---|---|---|---|
| `node_id` | string | yes |  |

## InputShape { #inputshape }

| Field | Type | Required | Description |
|---|---|---|---|
| `chat` | boolean |  | true: the field is a message list; each message is appended to it Default `false`. |
| `field` | string or null |  | the input field the visitor's message goes to |

## InterruptOut { #interruptout }

| Field | Type | Required | Description |
|---|---|---|---|
| `batch_id` | string or null |  | the bulk run it belongs to, when it is a row of one |
| `batch_name` | string or null |  | the bulk run's file |
| `batch_row` | integer or null |  | its row in the file (1 is the first after the header) |
| `canvas_node_id` | string | yes |  |
| `created_at` | string (date-time) | yes |  |
| `decided_at` | string (date-time) or null | yes |  |
| `deciders` | string or null |  | who may decide it, when its step names them (roles, groups, people); none: any reviewer |
| `decision` | object or null | yes |  |
| `id` | string | yes |  |
| `kind` | string | yes |  |
| `may_decide` | boolean |  | whether you may decide it (who it names, approving your own runs) Default `true`. |
| `node_label` | string or null |  | the waiting block's label (or name) in the workflow's draft |
| `payload` | object | yes |  |
| `preview` | boolean |  | a test or a dry run waits: deciding it continues the test, and nothing is sent Default `false`. |
| `project_id` | string or null |  | the workflow's project: the Inbox spans the organisation |
| `project_name` | string or null |  |  |
| `run_id` | string | yes |  |
| `status` | string | yes |  |
| `thread_id` | string | yes |  |
| `why_not` | string or null |  | why you may not decide it |
| `workflow_id` | string or null |  |  |
| `workflow_name` | string or null |  |  |

## InvitationOut { #invitationout }

| Field | Type | Required | Description |
|---|---|---|---|
| `org_id` | string | yes |  |
| `org_name` | string | yes |  |
| `role` | string | yes |  |

## ItemDetail { #itemdetail }

| Field | Type | Required | Description |
|---|---|---|---|
| `annotations` | array of [`AnnotationOut`](#annotationout) | yes |  |
| `created_at` | string (date-time) | yes |  |
| `error` | string or null | yes |  |
| `id` | string | yes |  |
| `input` | object or null | yes |  |
| `output` | object or null | yes |  |
| `queue_id` | string | yes |  |
| `reason` | string | yes |  |
| `reviewed_by_me` | boolean | yes |  |
| `reviews` | integer | yes |  |
| `run_id` | string | yes |  |
| `run_status` | string | yes |  |
| `scores` | array of [`ScoreOut`](#scoreout) | yes | every score the run has: online evaluators, feedback, reviewers |
| `status` | string | yes |  |
| `thread_id` | string | yes |  |

## ItemOut { #itemout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `queue_id` | string | yes |  |
| `reason` | string | yes |  |
| `reviewed_by_me` | boolean | yes |  |
| `reviews` | integer | yes |  |
| `run_id` | string | yes |  |
| `status` | string | yes |  |
| `thread_id` | string | yes |  |

## ItemsIn { #itemsin }

| Field | Type | Required | Description |
|---|---|---|---|
| `run_ids` | array of string | yes |  |

## KeyCreated { #keycreated }

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean | yes | works now: neither revoked nor expired |
| `api_key` | string | yes | the key itself: shown this once |
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes | who made it (none: the single key the deployment had before it could have several) |
| `expires_at` | string (date-time) or null | yes | none: never expires |
| `id` | string | yes |  |
| `last_used_at` | string (date-time) or null | yes | the last call made with it, to the minute |
| `name` | string | yes |  |
| `prefix` | string | yes | the key's first characters, to tell it from the others |
| `revoked_at` | string (date-time) or null | yes |  |

## KeyIn { #keyin }

| Field | Type | Required | Description |
|---|---|---|---|
| `expires_in_days` | integer or null |  | null: never expires |
| `name` | string | yes |  |

## KeyOut { #keyout }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | string | yes | the new key: shown this once |
| `key` | [`DeploymentKeyOut`](#deploymentkeyout) or null |  | the new key's details |

## KitOut { #kitout }

What creating the workflow added beside it.

| Field | Type | Required | Description |
|---|---|---|---|
| `dataset_id` | string or null |  |  |
| `evaluators` | integer |  | Default `0`. |
| `files_kept` | array of string |  | already in the workspace: left as they were |
| `files_written` | array of string |  |  |
| `left_out` | array of string |  | what else it brings, not made: your role may not manage evaluation |
| `prompts` | array of string |  | saved prompts made in the project |
| `prompts_kept` | array of string |  | the project's own: left as they were |
| `tests` | integer |  | Default `0`. |
| `triggers` | integer |  | Default `0`. |

## KnowledgeBaseIn { #knowledgebasein }

| Field | Type | Required | Description |
|---|---|---|---|
| `chunking` | [`Chunking`](#chunking) or null |  |  |
| `description` | string |  | Default `""`. |
| `embedding` | [`Embedding`](#embedding) or null |  |  |
| `name` | string |  | lower-case letters, digits, '-', '_' Default `""`. |
| `sample` | `"handbook"` or null |  | load a sample knowledge base instead |

## KnowledgeBaseOut { #knowledgebaseout }

| Field | Type | Required | Description |
|---|---|---|---|
| `chunking` | [`Chunking`](#chunking) | yes |  |
| `chunks` | integer | yes |  |
| `created_at` | string (date-time) | yes |  |
| `description` | string | yes |  |
| `documents` | integer | yes |  |
| `embedding` | object | yes |  |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `project_id` | string | yes |  |
| `recrawl` | [`RecrawlOut`](#recrawlout) | yes |  |
| `rerank` | [`RerankSpec`](#rerankspec) or null |  | the reranker its searches use |
| `stale` | boolean | yes | settings changed since the documents were indexed: reindex |
| `updated_at` | string (date-time) | yes |  |
| `version` | integer | yes |  |

## KnowledgeBasePatch { #knowledgebasepatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `chunking` | [`Chunking`](#chunking) or null |  |  |
| `description` | string or null |  |  |
| `embedding` | [`Embedding`](#embedding) or null |  |  |
| `name` | string or null |  |  |
| `rerank` | [`RerankSpec`](#rerankspec) or null |  | the reranker its searches use; null removes it (left out: unchanged) |

## KnowledgeDefaults { #knowledgedefaults }

| Field | Type | Required | Description |
|---|---|---|---|
| `chunking` | [`Chunking`](#chunking) |  | how new knowledge bases split their documents, unless they say |

## LangSmithLink { #langsmithlink }

| Field | Type | Required | Description |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `name` | string | yes |  |
| `pulled_version` | integer or null |  | the version the last pull made here |
| `pushed_version` | integer or null |  | the version last pushed |
| `synced_at` | string (date-time) | yes |  |
| `url` | string or null | yes |  |

## LastRunOut { #lastrunout }

| Field | Type | Required | Description |
|---|---|---|---|
| `ended_at` | string (date-time) or null |  |  |
| `error` | string or null |  | why it failed, cut to a few hundred characters |
| `started_at` | string (date-time) | yes |  |
| `status` | string | yes | running, success, interrupted, error or cancelled |

## LayoutItem { #layoutitem }

| Field | Type | Required | Description |
|---|---|---|---|
| `field` | string | yes | an output field of the workflow |
| `kind` | one of `"auto"`, `"text"`, `"markdown"`, `"table"`, `"file"`, `"json"` |  | how it shows: auto picks by the value Default `"auto"`. |
| `label` | string |  | what the result calls it; '' = the field's name Default `""`. |

## LayoutUpdate { #layoutupdate }

| Field | Type | Required | Description |
|---|---|---|---|
| `positions` | object of object of number | yes |  |
| `replace` | boolean |  | Default `false`. |

## LegalHoldIn { #legalholdin }

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string | yes | the matter, for the audit log and whoever reads the list |
| `scope` | one of `"org"`, `"project"`, `"workflow"`, `"deployment"`, `"user"`, `"end_user"` | yes | org: everything in the organisation; project, workflow, deployment: what it holds; user: a member's (or a former member's) data; end_user: a deployment end user's, by the `user_id` the deployment API was sent, in every deployment |
| `target_id` | string or null |  | what is held: its id (none for the organisation) |

## LegalHoldOut { #legalholdout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes |  |
| `id` | string | yes |  |
| `reason` | string | yes |  |
| `release_reason` | string or null | yes |  |
| `released_at` | string (date-time) or null | yes |  |
| `released_by` | string or null | yes |  |
| `scope` | one of `"org"`, `"project"`, `"workflow"`, `"deployment"`, `"user"`, `"end_user"` | yes |  |
| `target_id` | string or null | yes |  |

## LegalHoldPage { #legalholdpage }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`LegalHoldOut`](#legalholdout) | yes |  |
| `next_cursor` | string or null | yes |  |

## LibraryBlock { #libraryblock }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | Default `""`. |
| `import_path` | string |  | org.tools.&lt;module&gt;:&lt;function&gt;, org.scripts.&lt;module&gt;:run, … Default `""`. |
| `kind` | one of `"tool"`, `"block"`, `"script"` | yes |  |
| `language` | string or null |  | javascript for a .mjs script |
| `name` | string | yes |  |
| `type` | string or null |  | a custom block's type (org.&lt;name&gt;) |

## LibraryPage { #librarypage }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`LibraryVersionOut`](#libraryversionout) | yes |  |
| `next_cursor` | string or null | yes |  |

## LibraryPinIn { #librarypinin }

| Field | Type | Required | Description |
|---|---|---|---|
| `tag` | string or null | yes | the version to pin; null: pin none (the org/ copy is removed) |

## LibraryPinOut { #librarypinout }

| Field | Type | Required | Description |
|---|---|---|---|
| `available` | boolean |  | the pinned version is still in the library (else: removed since) Default `true`. |
| `blocks` | array of [`LibraryBlock`](#libraryblock) |  | what the pinned version offers |
| `digest` | string or null |  |  |
| `latest` | string or null |  | the library's newest version |
| `missing_requirements` | array of string |  | of those, the ones the project's requirements.txt does not list |
| `modified` | boolean |  | the files under org/ are not the pinned version's any more Default `false`. |
| `requirements` | array of string |  | Python packages the library's code needs (org/requirements.txt) |
| `tag` | string or null | yes | the version this project pins (null: none) |
| `update_available` | boolean |  | a newer version than the pinned one is in the library Default `false`. |

## LibraryPublishIn { #librarypublishin }

| Field | Type | Required | Description |
|---|---|---|---|
| `base` | string or null |  | start from this version's files ('latest': the newest version; null: from no files) Default `"latest"`. |
| `files` | object of string |  | library files to add or replace, by their path in the library (text) |
| `message` | string |  | what changed, shown with the version Default `""`. |
| `paths` | array of string |  | files of this project's workspace to add or replace, by their path there (tools/, nodes/ or scripts/, or a workflow's own flows/&lt;workflow&gt;/tools/ …): they keep their path inside the library |
| `remove` | array of string |  | library files the new version leaves out |
| `tag` | string | yes | the new version's tag, e.g. v3 or 2.1.0 (used once) |

## LibraryVersionFiles { #libraryversionfiles }

| Field | Type | Required | Description |
|---|---|---|---|
| `blocks` | array of [`LibraryBlock`](#libraryblock) | yes |  |
| `contents` | object of string | yes | each file's text, by its path in the library |
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes |  |
| `digest` | string | yes | sha256 over its files: the same files, the same digest |
| `files` | array of string | yes |  |
| `message` | string | yes |  |
| `size` | integer | yes | bytes of all its files |
| `source` | object |  | the project and files it was published from |
| `tag` | string | yes |  |

## LibraryVersionOut { #libraryversionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `blocks` | array of [`LibraryBlock`](#libraryblock) | yes |  |
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes |  |
| `digest` | string | yes | sha256 over its files: the same files, the same digest |
| `files` | array of string | yes |  |
| `message` | string | yes |  |
| `size` | integer | yes | bytes of all its files |
| `source` | object |  | the project and files it was published from |
| `tag` | string | yes |  |

## LinkDecision { #linkdecision }

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string or null |  | a denied tool call: the reason the agent reads |
| `token` | string | yes | the link's token (after `#` in its address) |

## LinkIn { #linkin }

| Field | Type | Required | Description |
|---|---|---|---|
| `token` | string | yes | the link's token (after `#` in its address) |

## LinkOut { #linkout }

What the page a link opens needs. A link that decides says what it decides, to the person it was sent to; one
that only opens the Inbox (`sign_in`) names the item's address there: what it is about is shown after signing in.

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | string | yes | approve or deny |
| `decided_at` | string (date-time) or null |  |  |
| `deciders` | string or null |  |  |
| `expires_at` | string (date-time) | yes | when the link stops working |
| `inbox_path` | string | yes |  |
| `interrupt_id` | string | yes |  |
| `kind` | string or null |  | approval or tool_approval; null when `sign_in`, as the next ones |
| `locale` | string |  | the page's language: the organisation's default, or the reader's browser's when it is auto Default `"en"`. |
| `project_name` | string or null |  |  |
| `recipient` | string or null |  | the e-mail address the link was sent to |
| `sign_in` | boolean | yes | the link cannot decide by itself: open the item in the Inbox and sign in |
| `status` | string or null |  | the item's: pending, decided, expired or cancelled |
| `step` | string or null |  |  |
| `why_sign_in` | string or null |  |  |
| `workflow_name` | string or null |  |  |

## LintItem { #lintitem }

| Field | Type | Required | Description |
|---|---|---|---|
| `code` | string | yes |  |
| `column` | integer | yes |  |
| `end_column` | integer | yes |  |
| `end_line` | integer | yes |  |
| `line` | integer | yes |  |
| `message` | string | yes |  |

## ListenIn { #listenin }

| Field | Type | Required | Description |
|---|---|---|---|
| `on` | boolean |  | Default `true`. |

## LiveDeploymentOut { #livedeploymentout }

| Field | Type | Required | Description |
|---|---|---|---|
| `a2a_url` | string | yes | the deployment as an A2A agent |
| `active` | boolean | yes | false: switched off (the kill switch); its endpoints refuse calls |
| `api_url` | string | yes | the deployment API: POST {api_url}/runs/wait with a deployment key |
| `created_at` | string (date-time) | yes |  |
| `draft_changed` | boolean | yes | the draft differs from the published version |
| `environment` | string | yes |  |
| `follows_project_model` | boolean |  | its version was saved before a version kept the project's model, and it has blocks that follow it: a change of the project's model reaches its runs at once; publish the workflow again to keep the model Default `false`. |
| `id` | string | yes |  |
| `mcp_url` | string | yes | the deployment as an MCP server (Streamable HTTP) |
| `policy_drift` | array of [`PolicyDriftOut`](#policydriftout) |  | organisation policies, approved models or connectors the published version breaks now (they changed after it was published): `block` ones refuse its runs, `warn` ones are noted on each run |
| `runs_live_code` | boolean |  | its version was saved before a version kept its workspace files, and it uses some: its runs load the workspace as it is now; publish the workflow again to pin them Default `false`. |
| `semver` | string | yes |  |
| `share_path` | string or null |  | the public chat page (/s/&lt;token&gt;) when sharing is on; only builders and admins see it |

## LiveTriggerOut { #livetriggerout }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string or null | yes | the deployment whose version it runs; none: the draft |
| `enabled` | boolean | yes |  |
| `failures` | integer |  | Default `0`. |
| `id` | string | yes |  |
| `kind` | one of `"webhook"`, `"cron"`, `"email"`, `"form"`, `"app"` | yes |  |
| `last_error` | string or null |  | cron: why its last run could not start |
| `last_fired` | string (date-time) or null |  | cron: the minute it last fired for |
| `last_run_id` | string or null |  |  |
| `last_run_status` | string or null |  | cron: the status of the run it last started |
| `next_run` | string (date-time) or null |  | cron, switched on: when it fires next |
| `schedule` | string or null |  | cron: the schedule |
| `timezone` | string or null |  | cron: the IANA time zone the schedule is read in |
| `url` | string or null |  | webhook: where to POST signed deliveries |

## LogoutOut { #logoutout }

| Field | Type | Required | Description |
|---|---|---|---|
| `redirect` | string | yes | where the browser goes next: the identity provider's sign-out, or the app |

## ManifestApplyIn { #manifestapplyin }

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | or the manifest's zip, base64 |
| `files` | object of string or null |  | path -&gt; text, as in the downloaded manifest |
| `plan_hash` | string | yes | the hash of the plan that was reviewed |
| `prune` | boolean |  | also delete what the files leave out (secrets never) Default `false`. |

## ManifestApplyOut { #manifestapplyout }

| Field | Type | Required | Description |
|---|---|---|---|
| `applied` | array of [`ManifestItemOut`](#manifestitemout) | yes |  |
| `plan_hash` | string | yes |  |
| `skipped` | array of [`ManifestItemOut`](#manifestitemout) | yes | what the plan said apply leaves, and why |

## ManifestDiffOut { #manifestdiffout }

| Field | Type | Required | Description |
|---|---|---|---|
| `after` | any |  |  |
| `before` | any |  |  |
| `path` | string | yes | what changes, as a dotted path (nodes.&lt;id&gt;.config.prompt, value, …) |

## ManifestFilesIn { #manifestfilesin }

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | or the manifest's zip, base64 |
| `files` | object of string or null |  | path -&gt; text, as in the downloaded manifest |

## ManifestImportIn { #manifestimportin }

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | or the manifest's zip, base64 |
| `files` | object of string or null |  | path -&gt; text, as in the downloaded manifest |
| `name` | string or null |  | default: the manifest's project name |

## ManifestImportOut { #manifestimportout }

| Field | Type | Required | Description |
|---|---|---|---|
| `applied` | array of [`ManifestItemOut`](#manifestitemout) | yes |  |
| `name` | string | yes |  |
| `plan_hash` | string | yes |  |
| `project_id` | string | yes |  |
| `skipped` | array of [`ManifestItemOut`](#manifestitemout) | yes | what the plan said apply leaves, and why |

## ManifestImportPlanOut { #manifestimportplanout }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`ManifestItemOut`](#manifestitemout) | yes |  |
| `name` | string or null |  | the manifest's project name, what import uses when it is given none |
| `plan_hash` | string | yes | send it to apply: apply refuses (409) when the plan is no longer this one |
| `prune` | boolean | yes |  |
| `summary` | object of integer | yes | items to create, update, delete, unchanged (none) and skipped |
| `warnings` | array of string |  |  |

## ManifestItemOut { #manifestitemout }

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | one of `"create"`, `"update"`, `"delete"`, `"none"` | yes |  |
| `diff` | array of [`ManifestDiffOut`](#manifestdiffout) |  |  |
| `kind` | string | yes | variable, secret, connection, prompt, library, knowledge_base, knowledge_source, workflow, code, evaluator, dataset, test_case, trigger, gate, online_evaluator, deployment or policy |
| `name` | string | yes | its name: a workflow's folder, then the item's own (support-bot/exact-answer) |
| `note` | string or null |  | what to know about it, e.g. 'needs secret' |
| `skipped` | string or null |  | why apply leaves it as it is (a secret's value, a release, …) |

## ManifestPlanIn { #manifestplanin }

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | or the manifest's zip, base64 |
| `files` | object of string or null |  | path -&gt; text, as in the downloaded manifest |
| `prune` | boolean |  | also delete what the files leave out (secrets never) Default `false`. |

## ManifestPlanOut { #manifestplanout }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`ManifestItemOut`](#manifestitemout) | yes |  |
| `plan_hash` | string | yes | send it to apply: apply refuses (409) when the plan is no longer this one |
| `prune` | boolean | yes |  |
| `summary` | object of integer | yes | items to create, update, delete, unchanged (none) and skipped |
| `warnings` | array of string |  |  |

## Mapping { #mapping }

Which CSV column fills which field. Without one: columns named like an input field fill it,
`reference.<channel>` columns the reference, a `split` column the split, and the rest go to metadata.

| Field | Type | Required | Description |
|---|---|---|---|
| `input` | object of string |  | input field -&gt; column |
| `reference` | object of string |  | output channel -&gt; column |
| `split` | string or null |  |  |

## McpConnector { #mcpconnector }

| Field | Type | Required | Description |
|---|---|---|---|
| `auth` | one of `"none"`, `"key"`, `"oauth"` |  | Default `"none"`. |
| `category` | string | yes |  |
| `config` | object | yes |  |
| `description` | string | yes |  |
| `docs` | string |  | Default `""`. |
| `id` | string | yes |  |
| `local` | boolean |  | Default `false`. |
| `name` | string | yes |  |
| `publisher` | one of `"official"`, `"vendor"`, `"community"` |  | Default `"community"`. |
| `sandboxable` | boolean |  | Default `false`. |
| `secrets` | array of [`ConnectorSecret`](#connectorsecret) |  |  |
| `setup` | string |  | Default `""`. |
| `source` | string |  | Default `""`. |
| `verified` | string |  | Default `""`. |

## McpInspectRequest { #mcpinspectrequest }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object | yes |  |
| `name` | string | yes | Resource name (lets dev/test hosts substitute an in-process server) |

## McpPolicy { #mcppolicy }

Limits of a local (stdio) app connector's sandbox: it lives for a run, or a conversation, within these.

| Field | Type | Required | Description |
|---|---|---|---|
| `idle_s` | number |  | stopped after this long without a tool call Default `300`. |
| `lifetime_s` | number |  | stopped after this long in any case Default `1800`. |
| `memory_mb` | integer |  | memory of the connector's processes Default `1024`. |

## McpToolInfo { #mcptoolinfo }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | Default `""`. |
| `destructive` | boolean |  | Default `false`. |
| `hash` | string or null |  | SHA-256 of the tool's description, input schema and annotations: publishing pins it |
| `name` | string | yes |  |
| `read_only` | boolean |  | Default `false`. |

## MemberIn { #memberin }

| Field | Type | Required | Description |
|---|---|---|---|
| `email` | string | yes |  |
| `role` | string | yes | a built-in role, a ready-made one (auditor, publisher) or the organisation's |

## MemberOut { #memberout }

| Field | Type | Required | Description |
|---|---|---|---|
| `accepted` | boolean |  | false: belongs to another organisation and has not accepted yet Default `true`. |
| `custom_role` | string or null |  | a custom or ready-made role on top of `role` |
| `deactivated` | boolean |  | suspended by the identity provider over SCIM Default `false`. |
| `display_name` | string or null | yes |  |
| `email` | string | yes |  |
| `invited` | boolean | yes | has not signed in yet |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` | yes | the built-in role (a custom role's base) |
| `support_reason` | string or null |  | why the operator asked for support access |
| `support_until` | string (date-time) or null |  | the service operator's support access (a viewer seat): it ends by itself at this time |
| `user_id` | string | yes |  |

## MemberSignedOut { #membersignedout }

| Field | Type | Required | Description |
|---|---|---|---|
| `sessions` | integer | yes | web sessions ended |

## MemoryItem { #memoryitem }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string or null |  |  |
| `key` | string | yes |  |
| `namespace` | array of string | yes |  |
| `updated_at` | string or null |  |  |
| `value` | object | yes |  |

## MeOut { #meout }

| Field | Type | Required | Description |
|---|---|---|---|
| `custom_role` | string or null |  | a custom or ready-made role on top of `role` |
| `email` | string | yes |  |
| `environments` | array of string or null |  | where the token may release, at most |
| `id` | string | yes |  |
| `locale` | string |  | the language the web app shows: the person's choice, else the organisation's default Default `"en"`. |
| `memberships` | object of string | yes |  |
| `operator` | boolean |  | an operator of this service (AGENTCANVAS_OPERATOR_EMAILS): the operator console is theirs Default `false`. |
| `org_closed` | string or null |  | why this organisation refuses every other request (suspended, being deleted); only an operator, or an admin while it is being deleted, still gets this answer then. Null: it is open |
| `org_id` | string | yes |  |
| `org_names` | object of string |  |  |
| `permissions` | array of string |  | what you may do in the organisation (a project may give you more) |
| `portal_url` | string or null |  |  |
| `preferences` | [`Preferences`](#preferences) |  |  |
| `project_ids` | array of string or null |  | the projects the token sees, at most |
| `role` | string | yes |  |
| `scopes` | array of string or null |  | the permissions the token may use, at most |
| `service_account_id` | string or null |  | a service account's token: the account |

## Message { #message }

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string | yes |  |
| `role` | one of `"user"`, `"assistant"` | yes |  |

## MessageIn { #messagein }

| Field | Type | Required | Description |
|---|---|---|---|
| `allow_real_runs` | boolean |  | the person allows test runs that call real models Default `false`. |
| `mode` | one of `"build"`, `"ask"` |  | Default `"build"`. |
| `text` | string | yes |  |

## ModelApprovalOut { #modelapprovalout }

| Field | Type | Required | Description |
|---|---|---|---|
| `blocked` | array of string | yes |  |
| `listed` | boolean | yes | the organisation keeps an approved list (false: every model is approved) |
| `mode` | string | yes | block: runs using a model not allowed are refused; warn: they note it |
| `models` | array of string | yes | the approved list's entries, as Settings &gt; Policies shows them |

## ModelDefaultsIn { #modeldefaultsin }

Leave a purpose out to keep its default; null clears it (the project's model, or built-in embeddings).

| Field | Type | Required | Description |
|---|---|---|---|
| `embedding` | string or null |  |  |
| `judge` | string or null |  |  |
| `simulated_user` | string or null |  |  |

## ModelDefaultsOut { #modeldefaultsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `defaults` | object of string | yes | the purposes with a default of their own |
| `resolved` | array of [`Resolved`](#resolved) | yes | every purpose: its model and where it comes from |

## ModelFollower { #modelfollower }

One live deployment whose version has blocks that were made to follow the project's model.

| Field | Type | Required | Description |
|---|---|---|---|
| `current` | boolean | yes | it runs the project's model as it is now |
| `deployment_id` | string | yes |  |
| `environment` | string | yes |  |
| `follows` | boolean | yes | its version was saved before versions kept the project's model: a change reaches it at once, until the workflow is published again |
| `model` | string or null | yes | the model its version kept; none: it follows the project's model |
| `semver` | string | yes |  |
| `workflow_id` | string | yes |  |
| `workflow_name` | string | yes |  |

## ModelHealth { #modelhealth }

| Field | Type | Required | Description |
|---|---|---|---|
| `base_url` | string or null |  | the server asked (local and OpenAI-compatible models) |
| `detail` | string | yes | why, in a sentence: the key looked for, the server asked, what it said |
| `local` | boolean |  | Default `false`. |
| `model` | string or null |  | provider:model; None when the project has no model yet |
| `provider` | string or null |  | the provider's name, e.g. LM Studio (local) |
| `status` | one of `"ready"`, `"no_key"`, `"unreachable"`, `"unknown"`, `"not_set"` | yes |  |

## ModelInfo { #modelinfo }

| Field | Type | Required | Description |
|---|---|---|---|
| `context_window` | integer or null |  |  |
| `id` | string | yes |  |
| `label` | string | yes |  |
| `price_above_tokens` | integer or null |  |  |
| `price_cache_read_per_mtok` | number or null |  |  |
| `price_cache_write_per_mtok` | number or null |  |  |
| `price_in_above_per_mtok` | number or null |  |  |
| `price_in_per_mtok` | number or null |  |  |
| `price_out_above_per_mtok` | number or null |  |  |
| `price_out_per_mtok` | number or null |  |  |
| `provider` | string | yes |  |
| `reasoning` | boolean |  | Default `false`. |
| `region` | string or null |  |  |
| `replacement` | string or null |  |  |
| `retires` | string (date) or null |  |  |
| `sampling` | boolean |  | Default `true`. |
| `structured_output` | boolean |  | Default `true`. |
| `tools` | boolean |  | Default `true`. |
| `vision` | boolean |  | Default `false`. |
| `zero_retention` | boolean or null |  |  |

## ModelInfoOut { #modelinfoout }

| Field | Type | Required | Description |
|---|---|---|---|
| `model` | string or null |  |  |
| `origin` | string or null |  |  |
| `problem` | string or null |  | why the Copilot cannot answer yet, in plain words |

## ModelMeasureOut { #modelmeasureout }

| Field | Type | Required | Description |
|---|---|---|---|
| `calls` | integer | yes | model calls runs made in the last 14 days |
| `compared` | array of string | yes | what a block compares of these numbers: fastest (`best_quality` compares within one workflow) |
| `latency_ms` | number or null | yes | the average timed call, in milliseconds |
| `model` | string | yes |  |
| `pass_rate` | number or null | yes | the share of those scores that passed, over all workflows: models that did different work cannot be compared by it |
| `scores` | integer | yes | scores of deployment runs it answered, last 30 days |
| `timed` | integer | yes | of those calls, the ones whose duration is known (LangGraph runs time them) |

## ModelMeasuresOut { #modelmeasuresout }

| Field | Type | Required | Description |
|---|---|---|---|
| `latency_days` | integer | yes |  |
| `min_calls` | integer | yes | timed calls before a model's speed is compared |
| `min_scores` | integer | yes | scores in one workflow before a model's rating is compared |
| `models` | array of [`ModelMeasureOut`](#modelmeasureout) | yes |  |
| `quality_days` | integer | yes |  |

## ModelOption { #modeloption }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes | provider:model, or 'builtin' for the built-in embedding |
| `label` | string | yes |  |
| `local` | boolean |  | Default `false`. |
| `provider` | string | yes | the provider's name, e.g. LM Studio (local) |

## ModelReach { #modelreach }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployments` | array of [`ModelFollower`](#modelfollower) | yes | live deployments with blocks made to follow the project's model |
| `drafts` | integer | yes | workflows whose draft follows the project's model: a change reaches their next run |
| `model` | string or null | yes | the project's model now |

## ModelTestIn { #modeltestin }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | object of string or null |  | {"$secret": NAME}: the key the block names |
| `base_url` | string or null |  |  |
| `model` | string | yes |  |

## ModelUse { #modeluse }

| Field | Type | Required | Description |
|---|---|---|---|
| `address` | string or null |  | the model server's address when the block sets one |
| `block` | string | yes | the AI model block |
| `model` | string | yes | provider:model |
| `provider` | string | yes |  |
| `provider_label` | string | yes |  |
| `role` | one of `"model"`, `"backup"`, `"cheapest of"`, `"project default"` |  | Default `"model"`. |
| `used_by` | array of string |  | the steps it is wired to |

## NamespaceOut { #namespaceout }

| Field | Type | Required | Description |
|---|---|---|---|
| `namespace` | string | yes |  |
| `parts` | array of string | yes |  |

## NewScript { #newscript }

| Field | Type | Required | Description |
|---|---|---|---|
| `language` | one of `"python"`, `"javascript"` |  | javascript: a .mjs file (Node.js) Default `"python"`. |
| `name` | string | yes |  |
| `workflow_id` | string or null |  | create it in this workflow's own folder |
| `writes` | array of string |  |  |

## Node { #node }

A runtime step in the graph.

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object |  |  |
| `disabled` | boolean |  | Default `false`. |
| `engine` | string or null |  |  |
| `id` | string | yes |  |
| `label` | string or null |  |  |
| `metadata` | object |  |  |
| `name` | string | yes |  |
| `policies` | [`NodePolicies`](#nodepolicies) or null |  |  |
| `prompts` | object of [`PromptRef`](#promptref) |  |  |
| `type` | string | yes |  |

## NodeBlast { #nodeblast }

| Field | Type | Required | Description |
|---|---|---|---|
| `capabilities` | array of [`Capability`](#capability) |  |  |
| `name` | string | yes |  |
| `node_id` | string | yes |  |

## NodeManifest { #nodemanifest }

| Field | Type | Required | Description |
|---|---|---|---|
| `builtin_tools` | array of string |  |  |
| `category` | string | yes |  |
| `channel_fields` | array of string |  |  |
| `channel_map_fields` | array of string |  |  |
| `color` | string or null |  |  |
| `conditional_writes` | object of array of string |  |  |
| `config_schema` | object |  |  |
| `description` | string |  | Default `""`. |
| `docs` | string or null |  |  |
| `dynamic_outputs` | `"routes"` or null |  |  |
| `hosted_forbidden` | boolean |  | Default `false`. |
| `icon` | string |  | Default `"box"`. |
| `impl` | string or null |  |  |
| `inputs` | array of [`PortSpec`](#portspec) |  |  |
| `interrupts` | boolean |  | Default `false`. |
| `kind` | one of `"runtime"`, `"resource"`, `"middleware"`, `"trigger"` | yes |  |
| `label` | string | yes |  |
| `list_read_fields` | array of string |  |  |
| `list_write_fields` | array of string |  |  |
| `outputs` | array of [`PortSpec`](#portspec) |  |  |
| `provenance` | one of `"builtin"`, `"workspace"` |  | Default `"builtin"`. |
| `read_fields` | array of string |  |  |
| `reads` | array of string |  |  |
| `side_effects` | array of one of `"external_write"`, `"message_send"`, `"code_exec"`, `"spend"`, `"pii_read"`, `"host_exec"` |  |  |
| `stability` | one of `"stable"`, `"beta"`, `"experimental"` |  | Default `"stable"`. |
| `targets` | object of one of `"full"`, `"partial"`, `"none"` |  |  |
| `template_fields` | array of string |  |  |
| `type` | string | yes |  |
| `version` | string |  | Default `"1.0.0"`. |
| `writes` | array of string |  |  |

## NodePolicies { #nodepolicies }

| Field | Type | Required | Description |
|---|---|---|---|
| `cache` | [`CachePolicySpec`](#cachepolicyspec) or null |  |  |
| `error_route` | string or null |  |  |
| `retry` | [`RetryPolicySpec`](#retrypolicyspec) or null |  |  |
| `timeout` | [`TimeoutPolicySpec`](#timeoutpolicyspec) or null |  |  |
| `trace` | one of `"full"`, `"summarize"`, `"omit_inputs"`, `"omit_outputs"`, `"omit"` |  | Default `"full"`. |

## NotificationsIn { #notificationsin }

Only what is sent changes; `null` removes the Slack address, the Teams address or the webhook.

| Field | Type | Required | Description |
|---|---|---|---|
| `actions` | boolean or null |  |  |
| `digest` | boolean or null |  |  |
| `email` | boolean or null |  |  |
| `email_to` | array of string or null |  |  |
| `slack_url` | string or null |  |  |
| `teams_url` | string or null |  |  |
| `webhook_secret` | string or null |  |  |
| `webhook_url` | string or null |  |  |

## NotificationsOut { #notificationsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `actions` | boolean |  | approval messages carry Approve and Deny links: e-mails, bound to each person; Slack and the webhook, links that open the item in the Inbox Default `false`. |
| `approval_links` | one of `"decide"`, `"open"`, `"off"` |  | what those links may do (the server's AGENTCANVAS_APPROVAL_LINKS, or the organisation's stricter limit): decide = one in an e-mail decides without a sign-in, for whoever holds the message; open = all open the Inbox; off = messages carry none Default `"decide"`. |
| `digest` | boolean |  | each project's weekly run digest also goes to these channels Default `false`. |
| `email` | [`EmailOut`](#emailout) | yes |  |
| `slack` | boolean | yes | a Slack incoming webhook is set (its address is never shown) |
| `teams` | boolean |  | a Teams workflow webhook is set (its address is never shown) Default `false`. |
| `updated_at` | string (date-time) or null |  |  |
| `webhook_secret_set` | boolean | yes |  |
| `webhook_url` | string or null | yes |  |

## NotificationsSaved { #notificationssaved }

| Field | Type | Required | Description |
|---|---|---|---|
| `actions` | boolean |  | approval messages carry Approve and Deny links: e-mails, bound to each person; Slack and the webhook, links that open the item in the Inbox Default `false`. |
| `approval_links` | one of `"decide"`, `"open"`, `"off"` |  | what those links may do (the server's AGENTCANVAS_APPROVAL_LINKS, or the organisation's stricter limit): decide = one in an e-mail decides without a sign-in, for whoever holds the message; open = all open the Inbox; off = messages carry none Default `"decide"`. |
| `digest` | boolean |  | each project's weekly run digest also goes to these channels Default `false`. |
| `email` | [`EmailOut`](#emailout) | yes |  |
| `slack` | boolean | yes | a Slack incoming webhook is set (its address is never shown) |
| `teams` | boolean |  | a Teams workflow webhook is set (its address is never shown) Default `false`. |
| `updated_at` | string (date-time) or null |  |  |
| `webhook_secret` | string or null |  | the webhook's signing secret, shown this once when the server made it |
| `webhook_secret_set` | boolean | yes |  |
| `webhook_url` | string or null | yes |  |

## NotifyLastMessage { #notifylastmessage }

| Field | Type | Required | Description |
|---|---|---|---|
| `at` | string (date-time) | yes |  |
| `error` | string or null | yes |  |
| `event` | string | yes |  |
| `status` | string | yes |  |

## NotifyRuleIn { #notifyrulein }

| Field | Type | Required | Description |
|---|---|---|---|
| `channel` | one of `"email"`, `"slack"`, `"teams"`, `"webhook"` | yes |  |
| `consecutive` | integer |  | failures: say so only after this many in a row Default `1`. |
| `deployment_id` | string or null |  | only this deployment's runs |
| `enabled` | boolean |  | Default `true`. |
| `events` | array of one of `"success"`, `"failure"`, `"could_not_start"`, `"recovery"` | yes | when to send |
| `fields` | array of string |  | the result fields to include; empty: all |
| `id` | string or null |  | an existing rule's id: keeps its address when `url` is left out |
| `note` | string |  | a line of your own at the top of each message Default `""`. |
| `to` | array of string |  | e-mail: who gets it |
| `trigger_id` | string or null |  | only this schedule's or webhook's runs |
| `url` | string or null |  | Slack, Teams or webhook: where to send it |

## NotifyRuleOut { #notifyruleout }

| Field | Type | Required | Description |
|---|---|---|---|
| `alerting` | boolean | yes | a failure alert went out and no run has worked since |
| `channel` | string | yes |  |
| `consecutive` | integer | yes |  |
| `deployment_id` | string or null | yes |  |
| `enabled` | boolean | yes |  |
| `events` | array of string | yes |  |
| `fields` | array of string | yes |  |
| `id` | string | yes |  |
| `last` | [`NotifyLastMessage`](#notifylastmessage) or null | yes | the latest message and how it went |
| `note` | string | yes |  |
| `target_hint` | string | yes | where it goes, as may be shown (e-mail addresses, or a URL's host) |
| `to` | array of string | yes |  |
| `trigger_id` | string or null | yes |  |

## NotifyRulesIn { #notifyrulesin }

| Field | Type | Required | Description |
|---|---|---|---|
| `rules` | array of [`NotifyRuleIn`](#notifyrulein) | yes |  |

## NotifyRulesOut { #notifyrulesout }

| Field | Type | Required | Description |
|---|---|---|---|
| `email_available` | boolean | yes | the server has a mail server, so e-mail can be sent |
| `rules` | array of [`NotifyRuleOut`](#notifyruleout) | yes |  |
| `secrets` | object of string |  | new webhook rules' signing secrets by rule id, shown this once |

## NotifyTestIn { #notifytestin }

| Field | Type | Required | Description |
|---|---|---|---|
| `rule` | [`NotifyRuleIn`](#notifyrulein) | yes |  |

## NotifyTestOut { #notifytestout }

| Field | Type | Required | Description |
|---|---|---|---|
| `error` | string or null | yes |  |
| `ok` | boolean | yes |  |

## NotOfferedOut { #notofferedout }

| Field | Type | Required | Description |
|---|---|---|---|
| `label` | string | yes |  |
| `why` | string | yes |  |

## OAuthIn { #oauthin }

| Field | Type | Required | Description |
|---|---|---|---|
| `audience` | string or null |  | also accepted as the token's audience besides the endpoint's own address (an identity provider that cannot issue tokens for an address, e.g. api://agentcanvas) |
| `enabled` | boolean | yes | people may sign in to the MCP, A2A and AG-UI endpoints and the deployment API; keys keep working |
| `issuer` | string or null |  | the authorization server (its `iss`); none: the one people sign in with |
| `scopes` | array of string |  | the scopes a token must have, every one (empty: none) |

## OAuthOut { #oauthout }

| Field | Type | Required | Description |
|---|---|---|---|
| `a2a_metadata` | string | yes | the A2A endpoint's protected resource metadata |
| `a2a_resource` | string | yes | the A2A endpoint's resource identifier: its tokens' audience |
| `ag_ui_metadata` | string | yes | the AG-UI endpoint's protected resource metadata |
| `ag_ui_resource` | string | yes | the AG-UI endpoint's resource identifier: its tokens' audience |
| `api_metadata` | string | yes | the deployment API's protected resource metadata |
| `api_resource` | string | yes | the deployment API's resource identifier (runs/wait and the others): its tokens' audience |
| `audience` | string or null | yes |  |
| `authorization_server` | string or null | yes | the issuer tokens must come from |
| `enabled` | boolean | yes |  |
| `issuer` | string or null | yes | the issuer set for this deployment (none: the server's) |
| `mcp_metadata` | string | yes | the MCP endpoint's protected resource metadata (RFC 9728) |
| `mcp_resource` | string | yes | the MCP endpoint's resource identifier: its tokens' audience |
| `scopes` | array of string | yes |  |

## Observation { #observation }

| Field | Type | Required | Description |
|---|---|---|---|
| `acted` | array of object or null |  | a dry run: the calls of tools that change things it recorded instead ({tool, args}) |
| `calls` | array of [`EvaluationToolCall`](#evaluationtoolcall) or null |  | the same calls with their arguments (default: the trajectory's names, no arguments) |
| `error` | string or null |  |  |
| `expected_trajectory` | array of string or [`EvaluationToolCall`](#evaluationtoolcall) or null |  |  |
| `input` | object |  |  |
| `output` | object |  |  |
| `reference` | object |  |  |
| `status` | string |  | Default `"success"`. |
| `trajectory` | array of string |  | tool calls the run made, in order |

## OnlineEvidence { #onlineevidence }

| Field | Type | Required | Description |
|---|---|---|---|
| `evaluator` | string | yes |  |
| `mean` | number or null | yes |  |
| `open_alerts` | integer | yes |  |
| `pass_rate` | number or null | yes |  |
| `sampling` | number | yes |  |
| `scored` | integer | yes | runs scored in the last 30 days |

## OnlineIn { #onlinein }

| Field | Type | Required | Description |
|---|---|---|---|
| `alert_below` | number or null |  | alert when the window mean is below |
| `alert_drop` | number or null |  | alert when the window mean is this far below the trailing 7-day mean |
| `evaluator_id` | string | yes |  |
| `filter` | [`FilterIn`](#filterin) |  |  |
| `min_samples` | integer |  | scored runs a window needs before rules apply Default `5`. |
| `sampling` | number |  | share of matching runs scored Default `1.0`. |
| `window_minutes` | integer |  | Default `60`. |

## OnlineOut { #onlineout }

| Field | Type | Required | Description |
|---|---|---|---|
| `alert_below` | number or null |  | alert when the window mean is below |
| `alert_drop` | number or null |  | alert when the window mean is this far below the trailing 7-day mean |
| `created_at` | string (date-time) | yes |  |
| `deployment_id` | string | yes |  |
| `evaluator` | string | yes |  |
| `evaluator_id` | string | yes |  |
| `filter` | [`FilterIn`](#filterin) |  |  |
| `id` | string | yes |  |
| `min_samples` | integer |  | scored runs a window needs before rules apply Default `5`. |
| `sampling` | number |  | share of matching runs scored Default `1.0`. |
| `window_minutes` | integer |  | Default `60`. |

## OnlinePatch { #onlinepatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `alert_below` | number or null |  |  |
| `alert_drop` | number or null |  |  |
| `filter` | [`FilterIn`](#filterin) or null |  |  |
| `min_samples` | integer or null |  |  |
| `sampling` | number or null |  |  |
| `window_minutes` | integer or null |  |  |

## OperatorMember { #operatormember }

| Field | Type | Required | Description |
|---|---|---|---|
| `accepted` | boolean | yes |  |
| `custom_role` | string or null | yes |  |
| `deactivated` | boolean | yes |  |
| `email` | string | yes |  |
| `role` | string | yes |  |
| `support_until` | string (date-time) or null | yes | an operator's support access, until then |
| `user_id` | string | yes |  |

## OperatorProject { #operatorproject }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `name` | string | yes |  |

## OperatorQuotas { #operatorquotas }

The operator's ceilings for one organisation, below the server's; a field left out or null: none.

| Field | Type | Required | Description |
|---|---|---|---|
| `max_actions_per_run` | integer or null |  | the most actions (e-mails sent, web requests) one run may make |
| `max_concurrent_runs` | integer or null |  | runs in flight at once; past it runs wait in a queue by priority |
| `max_cost_usd_day` | number or null |  | USD a UTC day for the whole organisation; past it runs stop |
| `max_cost_usd_month` | number or null |  | USD a calendar month (UTC) for the whole organisation |
| `max_run_seconds` | integer or null |  | the longest a run may take, in seconds, when its workflow's budget sets no time limit |
| `max_token_days` | integer or null |  | the longest an API token may live, in days; none may never expire |
| `rate_limit_per_deployment` | integer or null |  | calls a minute, each deployment |
| `rate_limit_per_project` | integer or null |  | runs a minute per project |
| `rate_limit_per_share_client` | integer or null |  | messages a minute per share-link visitor |
| `rate_limit_per_webhook` | integer or null |  | calls a minute per webhook |
| `session_idle_minutes` | integer or null |  | a web sign-in nobody used for this many minutes ends (cookie sessions) |
| `session_max_hours` | integer or null |  | every web sign-in ends this many hours after it started (cookie sessions) |

## OptionNeed { #optionneed }

| Field | Type | Required | Description |
|---|---|---|---|
| `field` | string | yes |  |
| `title` | string | yes |  |

## OptionOut { #optionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `detail` | string or null |  |  |
| `folder` | boolean |  | it can be opened, by asking again with `folder` Default `false`. |
| `id` | string | yes | what goes into the field |
| `label` | string | yes |  |
| `pickable` | boolean |  | false: only there to be opened Default `true`. |
| `sets` | object of string |  | other fields choosing it fills in |

## OptionProblem { #optionproblem }

| Field | Type | Required | Description |
|---|---|---|---|
| `detail` | string | yes |  |
| `kind` | one of `"off"`, `"connect"`, `"refused"` | yes | off: an admin has not switched the app on; connect: there is no working connection; refused: the app does not let this connection list them (connect again, or give the key the right) |

## OptionsIn { #optionsin }

| Field | Type | Required | Description |
|---|---|---|---|
| `connection` | string or null |  | the organisation's connection the step names; none: the default one |
| `cursor` | string or null |  | the next page, from the answer before |
| `field` | string | yes | the field to fill in, e.g. channel |
| `folder` | string or null |  | look inside this folder (an option with `folder`) |
| `identity` | one of `"starter"`, `"service"`, `"auto"` |  | the connection the step will use (its *Acts as*); the service connection is admins' Default `"starter"`. |
| `project_id` | string or null |  | the step's project: which of the organisation's connections it may use |
| `search` | string or null |  | only options with these words |
| `values` | object |  | the other fields as filled in so far (the team of a channel) |

## OptionsOut { #optionsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `account` | one of `"you"`, `"service"` | yes | whose connection the options were read with |
| `cursor` | string or null |  | there is more: ask again with it |
| `needs` | array of [`OptionNeed`](#optionneed) |  | fields to fill in first |
| `options` | array of [`OptionOut`](#optionout) | yes |  |
| `problem` | [`OptionProblem`](#optionproblem) or null |  | why there is nothing to choose: the id can still be typed |

## OrgConnectorIn { #orgconnectorin }

| Field | Type | Required | Description |
|---|---|---|---|
| `client_id` | string or null |  | OAuth: the client id of the provider's app |
| `client_secret` | string or null |  | OAuth: kept encrypted; left out with the same client id, the old one stays |
| `enabled` | boolean or null |  |  |
| `params` | object of string or null |  | the connector's settings; replaces them all |

## OrgDetail { #orgdetail }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `delete_after` | string (date-time) or null | yes | when its deletion (asked for by its admin) happens |
| `id` | string | yes |  |
| `limits` | object of number | yes | what applies now: the lowest of the server's, the operator's and its own |
| `members` | integer | yes |  |
| `members_list` | array of [`OperatorMember`](#operatormember) | yes |  |
| `name` | string | yes |  |
| `oldest_queued_seconds` | integer or null | yes |  |
| `projects` | integer | yes |  |
| `projects_list` | array of [`OperatorProject`](#operatorproject) | yes |  |
| `queued` | integer | yes | runs waiting for a slot (the concurrent-run limit) |
| `quotas` | object of number | yes | the operator's ceilings for this organisation |
| `running` | integer | yes |  |
| `runs_30d` | integer | yes | runs started in the last 30 days |
| `spend_month_usd` | number | yes | likewise, this calendar month (UTC) |
| `spend_today_usd` | number | yes | runs and model calls outside runs, this UTC day |
| `status` | one of `"active"`, `"suspended"`, `"deleting"`, `"deleted"`, `"closed_in_matura"` | yes | suspended: by an operator; deleting: its admin asked for its deletion (grace period) |
| `storage_bytes` | [`StorageBytes`](#storagebytes) | yes |  |
| `suspended` | [`Suspension`](#suspension) or null | yes |  |

## OrgGuardIn { #orgguardin }

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | one of `"block"`, `"redact"`, `"flag"` | yes | block: stop it; redact: hide what was found; flag: note it and go on |
| `connection_id` | string or null |  | an outside provider's guard connection |
| `description` | string |  | Default `""`. |
| `enabled` | boolean |  | Default `true`. |
| `environments` | array of string |  | where it applies: deployment environments, and 'draft' for draft runs; []: everywhere |
| `fail_open` | boolean |  | when its service cannot answer: true lets the text through, false (safer) stops it Default `false`. |
| `name` | string | yes | shown when it blocks something, e.g. No customer data in answers |
| `projects` | array of string |  | the projects it applies to; []: all |
| `provider` | one of `"pii"`, `"injection"`, `"moderation"`, `"presidio"`, `"bedrock"`, `"azure"`, `"webhook"` | yes | pii, injection or moderation (built in), or an outside service |
| `settings` | [`GuardSettings`](#guardsettings) |  | what a built-in provider looks for |
| `stage` | one of `"input"`, `"output"`, `"tool_result"`, `"retrieval"` | yes | input: what people send in; output: what the AI sends out (its answers, and what steps send); tool_result: what tools give an agent and what steps bring in; retrieval: what knowledge searches find |

## OrgGuardOut { #orgguardout }

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | one of `"block"`, `"redact"`, `"flag"` | yes | block: stop it; redact: hide what was found; flag: note it and go on |
| `connection_id` | string or null |  | an outside provider's guard connection |
| `connection_name` | string or null | yes |  |
| `created_at` | string (date-time) | yes |  |
| `description` | string |  | Default `""`. |
| `enabled` | boolean |  | Default `true`. |
| `environments` | array of string |  | where it applies: deployment environments, and 'draft' for draft runs; []: everywhere |
| `fail_open` | boolean |  | when its service cannot answer: true lets the text through, false (safer) stops it Default `false`. |
| `id` | string | yes |  |
| `name` | string | yes | shown when it blocks something, e.g. No customer data in answers |
| `projects` | array of string |  | the projects it applies to; []: all |
| `provider` | one of `"pii"`, `"injection"`, `"moderation"`, `"presidio"`, `"bedrock"`, `"azure"`, `"webhook"` | yes | pii, injection or moderation (built in), or an outside service |
| `provider_label` | string | yes |  |
| `settings` | [`GuardSettings`](#guardsettings) |  | what a built-in provider looks for |
| `stage` | one of `"input"`, `"output"`, `"tool_result"`, `"retrieval"` | yes | input: what people send in; output: what the AI sends out (its answers, and what steps send); tool_result: what tools give an agent and what steps bring in; retrieval: what knowledge searches find |
| `updated_at` | string (date-time) | yes |  |

## OrgIn { #orgin }

| Field | Type | Required | Description |
|---|---|---|---|
| `admin_email` | string or null |  | invited as its first admin: they join at their first verified sign-in |
| `name` | string | yes |  |

## OrgLimits { #orglimits }

What an organisation sets for itself; a field left out keeps its value, null returns it to the server's.

| Field | Type | Required | Description |
|---|---|---|---|
| `action_email_domains` | array of string or null |  | the e-mail domains a Send email step may send to (with their subdomains) |
| `allow_local_mcp` | boolean or null |  | false: no local MCP servers, even if the server allows |
| `approval_links` | one of `"decide"`, `"open"`, `"off"` or null |  | what the Approve and Deny links in approval messages do (those already sent too): decide = one e-mailed to a person decides as them without a sign-in, so whoever holds the message can press it; open = every link opens the item in the Inbox, behind the sign-in; off = messages carry none; not looser than the server's |
| `approve_own_runs` | boolean or null |  | false: nobody approves or answers an Inbox item of a run they started |
| `audit_reads` | one of `"off"`, `"sensitive"`, `"all"` or null |  | which reads the audit log records: sensitive = run details and traces, conversation state, downloads, exports, the audit log, tokens and secret names; all = every read; not less than the server's |
| `audit_retention_days` | integer or null |  | not below the server's; 0 = forever |
| `complete_high_risk_records` | boolean or null |  | true: a release of a system marked high risk is refused while its AI-system record is incomplete; not false when the server has it on |
| `cost_warn_percent` | integer or null |  | the share of a spending cap at which a cost alert is raised |
| `default_locale` | one of `"en"`, `"de"`, `"auto"` or null |  | the language members see until they choose their own, and that public pages and notifications use: en, de, or auto (the reader's browser language; e-mails then go in English) |
| `draft_triggers` | one of `"unless_rules"`, `"no_new"`, `"never"` or null |  | whether a trigger may run a workflow's draft: unless_rules = a new one may, unless the project has release rules; no_new = every new one names an environment; never = those that run a draft are stopped too; not looser than the server's |
| `encrypt_run_content` | boolean or null |  | true: runs' inputs, answers, events and approvals are stored encrypted with the organisation's key; not false when the server encrypts every organisation's |
| `max_actions_per_run` | integer or null |  | the most actions (e-mails sent, web requests) one run may make |
| `max_concurrent_runs` | integer or null |  | runs in flight at once; past it runs wait in a queue by priority |
| `max_cost_usd_day` | number or null |  | USD a UTC day for the whole organisation; past it runs stop |
| `max_cost_usd_month` | number or null |  | USD a calendar month (UTC) for the whole organisation |
| `max_run_seconds` | integer or null |  | the longest a run may take, in seconds, when its workflow's budget sets no time limit |
| `max_token_days` | integer or null |  | the longest an API token may live, in days; none may never expire |
| `mcp_registry` | one of `"off"`, `"approved"`, `"open"` or null |  | who may browse the MCP registry: open = every remote server, approved = only those the approved connectors allow, off = nobody |
| `memory_retention_days` | integer or null |  | 0 = forever |
| `public_run_summaries` | boolean or null |  | false: no run summary links that open without a sign-in; those made before stop opening |
| `rate_limit_per_deployment` | integer or null |  | calls a minute, each deployment |
| `rate_limit_per_project` | integer or null |  | runs a minute per project |
| `rate_limit_per_share_client` | integer or null |  | messages a minute per share-link visitor |
| `rate_limit_per_webhook` | integer or null |  | calls a minute per webhook |
| `rotation_reminder_days` | integer or null |  | remind to rotate secrets, API tokens and deployment keys this many days after they were set (0: no reminders) |
| `session_idle_minutes` | integer or null |  | a web sign-in nobody used for this many minutes ends (cookie sessions) |
| `session_max_hours` | integer or null |  | every web sign-in ends this many hours after it started (cookie sessions) |

## OrgLimitsOut { #orglimitsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `effective` | object of integer or number or boolean or string or array of string | yes | what applies now |
| `operator` | object of number |  | ceilings the service's operator set for this organisation, below the server's |
| `own` | [`OrgLimits`](#orglimits) | yes | what this organisation set (null: the server's value applies) |
| `server` | object of integer or number or boolean or string or array of string | yes | the server's values: the default and, mostly, the ceiling |

## OrgModelIn { #orgmodelin }

A model of the organisation's own, or what it says of a catalogue model. The whole entry: a field left out
(or null) keeps the catalogue's value (for a model of its own: unknown).

| Field | Type | Required | Description |
|---|---|---|---|
| `context_window` | integer or null |  |  |
| `label` | string or null |  | the name people see |
| `model_id` | string | yes | provider:model, e.g. openai:gpt-5.5 or ollama:my-finetune |
| `notes` | string |  | Default `""`. |
| `price_cache_read_per_mtok` | number or null |  |  |
| `price_cache_write_per_mtok` | number or null |  |  |
| `price_in_per_mtok` | number or null |  | USD per million input tokens; 0 for your own hardware |
| `price_out_per_mtok` | number or null |  | USD per million output tokens |
| `reasoning` | boolean or null |  |  |
| `region` | string or null |  | where it serves requests, e.g. eu or us-east-1 |
| `replacement` | string or null |  | the model to move to once it retires |
| `retires` | string (date) or null |  | the day the organisation stops using it (W023 from then on) |
| `tools` | boolean or null |  |  |
| `vision` | boolean or null |  |  |
| `zero_retention` | boolean or null |  | true: the provider keeps no prompts or answers |

## OrgModelOut { #orgmodelout }

| Field | Type | Required | Description |
|---|---|---|---|
| `approved` | boolean | yes | the approved list allows it (no list: every model is approved) |
| `approved_by` | string or null | yes | the list entry that approves it (the model, or a prefix*) |
| `blocked` | boolean | yes |  |
| `blocked_by` | string or null | yes |  |
| `context_window` | integer or null | yes |  |
| `custom` | boolean | yes | a model of the organisation's own (not in the catalogue) |
| `entry_id` | string or null | yes | the organisation's entry for it; null: as the catalogue has it |
| `id` | string | yes | provider:model |
| `label` | string | yes |  |
| `notes` | string | yes |  |
| `own` | [`OwnValues`](#ownvalues) or null | yes | the organisation's entry as it was saved; null: none |
| `price_cache_read_per_mtok` | number or null | yes |  |
| `price_cache_write_per_mtok` | number or null | yes |  |
| `price_in_per_mtok` | number or null | yes |  |
| `price_out_per_mtok` | number or null | yes |  |
| `priced_by` | string or null | yes | catalogue, organisation, or null: no price |
| `provider` | string | yes |  |
| `provider_label` | string | yes |  |
| `reasoning` | boolean | yes |  |
| `region` | string or null | yes |  |
| `replacement` | string or null | yes |  |
| `retired` | boolean | yes | its retirement day has come |
| `retires` | string (date) or null | yes |  |
| `tools` | boolean | yes |  |
| `updated_at` | string (date-time) or null | yes |  |
| `vision` | boolean | yes |  |
| `zero_retention` | boolean or null | yes |  |

## OrgModelsOut { #orgmodelsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `approval` | [`ModelApprovalOut`](#modelapprovalout) | yes |  |
| `ignore_allowed` | boolean |  | false: this server lets no call of a model without a price go uncounted (enterprise profile) Default `true`. |
| `models` | array of [`OrgModelOut`](#orgmodelout) | yes |  |
| `settings` | [`RegistrySettings`](#registrysettings) | yes |  |

## OrgSecurity { #orgsecurity }

Who may act in the organisation, and from where; a field left out keeps its value.

| Field | Type | Required | Description |
|---|---|---|---|
| `allowed_networks` | array of string or null |  | the only networks (CIDR or addresses) requests may come from, for every sign-in, token, deployment key, share link and SCIM; [] or null: any address. Your own address must be on it |
| `private_projects` | boolean or null |  | each project is seen only by organisation admins and its own members (people and SCIM groups added in its settings); false: every member sees every project |
| `require_mfa` | boolean or null |  | members must sign in with multi-factor authentication; turning it on needs a sign-in that is multi-factor itself |
| `separate_publish` | boolean or null |  | separation of duties: whoever may build in a project may not publish there; a publisher or an admin releases what builders made |

## OrgSecurityOut { #orgsecurityout }

| Field | Type | Required | Description |
|---|---|---|---|
| `allowed_networks` | array of string | yes | []: requests may come from any address |
| `mfa_available` | boolean | yes | people sign in through an identity provider, so MFA can be required |
| `networks_ignored` | boolean | yes | the operator switched every allow-list off (an emergency) |
| `private_projects` | boolean | yes | projects are seen only by organisation admins and their members |
| `require_mfa` | boolean | yes | members must sign in with multi-factor authentication |
| `separate_publish` | boolean |  | whoever may build in a project may not publish there Default `false`. |
| `your_address` | string or null | yes | the address this request came from, as the allow-list sees it |
| `your_sign_in_is_mfa` | boolean | yes | this request's sign-in counts as multi-factor on this server |

## OrgSettings { #orgsettings }

Fields left out keep their value; `retention_days: null` returns to the server default.

| Field | Type | Required | Description |
|---|---|---|---|
| `environments` | array of string or null |  | where workflows are published; null: any name (dev, staging, prod offered) |
| `limits` | [`OrgLimits`](#orglimits) or null |  | local MCP, rate limits, audit and memory retention: what is sent changes, null clears |
| `name` | string or null |  | the organisation's name |
| `retention_days` | integer or null |  | days a conversation is kept after its last activity; null = the server default, 0 = forever |
| `security` | [`OrgSecurity`](#orgsecurity) or null |  | the IP allow-list, required multi-factor sign-in, private projects, separation of duties |
| `sso_groups` | [`GroupMapping`](#groupmapping) or null |  | OIDC groups claim -&gt; roles, applied at sign-in; null: roles are set by hand |

## OrgSettingsOut { #orgsettingsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `audit_retention_days` | integer | yes | the server's: audit-log rows older than this go (0 = kept) |
| `effective_retention_days` | integer | yes | what applies now (0 = conversations are kept forever) |
| `environments` | array of string or null | yes | the organisation's list, or null when none is set |
| `limits` | [`OrgLimitsOut`](#orglimitsout) | yes | the settings an organisation may override, and what applies |
| `memory_retention_days` | integer | yes | the server's: memories not updated for this long go (0 = kept) |
| `name` | string | yes |  |
| `name_editable` | boolean | yes | false in Matura mode, where organisations are named in Matura |
| `offered_environments` | array of string | yes | what the web app offers when publishing |
| `retention_days` | integer or null | yes |  |
| `security` | [`OrgSecurityOut`](#orgsecurityout) | yes |  |
| `sso_groups` | [`GroupMapping`](#groupmapping) or null | yes | the groups claim -&gt; roles table, or null |
| `sso_groups_editable` | boolean | yes | false in Matura mode, where roles come from Matura |

## OrgSummary { #orgsummary }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `members` | integer | yes |  |
| `name` | string | yes |  |
| `projects` | integer | yes |  |
| `status` | one of `"active"`, `"suspended"`, `"deleting"`, `"deleted"`, `"closed_in_matura"` | yes | suspended: by an operator; deleting: its admin asked for its deletion (grace period) |

## Outcome { #outcome }

| Field | Type | Required | Description |
|---|---|---|---|
| `answer` | string |  | what the run answered, when it sends nothing Default `""`. |
| `result` | array of [`ResultItem`](#resultitem) |  |  |
| `sends` | array of [`WouldSend`](#wouldsend) |  | what it would send or save; nothing was |
| `stopped` | string or null |  | why the sample could not be followed to its end |
| `waits_for` | array of [`WaitsFor`](#waitsfor) |  | what a person would be asked, in order |

## OwnValues { #ownvalues }

What the organisation's entry itself says (null: the catalogue's value applies), for editing it.

| Field | Type | Required | Description |
|---|---|---|---|
| `context_window` | integer or null |  |  |
| `label` | string or null |  |  |
| `notes` | string |  | Default `""`. |
| `price_cache_read_per_mtok` | number or null |  |  |
| `price_cache_write_per_mtok` | number or null |  |  |
| `price_in_per_mtok` | number or null |  |  |
| `price_out_per_mtok` | number or null |  |  |
| `reasoning` | boolean or null |  |  |
| `region` | string or null |  |  |
| `replacement` | string or null |  |  |
| `retires` | string (date) or null |  |  |
| `tools` | boolean or null |  |  |
| `vision` | boolean or null |  |  |
| `zero_retention` | boolean or null |  |  |

## PackFileOut { #packfileout }

| Field | Type | Required | Description |
|---|---|---|---|
| `code` | boolean | yes | Python code: review it before importing |
| `content` | string or null |  | the code itself, to review (cut at 100,000 characters) |
| `exists` | boolean | yes | the project has a file there already: it is kept, the pack's is not imported |
| `path` | string | yes | where it goes in the workspace ({{workflow_key}}: the new workflow's folder) |
| `size` | integer | yes |  |

## PackImported { #packimported }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `diagnostics` | array of [`Diagnostic`](#diagnostic) | yes |  |
| `id` | string | yes |  |
| `ir` | object | yes |  |
| `ir_hash` | string | yes |  |
| `kit` | [`KitOut`](#kitout) or null |  | created from a template: the files, dataset, evaluators, tests and schedule it added |
| `layout` | object | yes |  |
| `name` | string | yes |  |
| `project_id` | string | yes |  |
| `report` | array of string |  | what to set up or check before running it |
| `updated_at` | string (date-time) | yes |  |
| `version` | integer | yes |  |

## PackImportIn { #packimportin }

| Field | Type | Required | Description |
|---|---|---|---|
| `accept_code` | boolean |  | the pack's code was reviewed (`code` in the preview): needed when it brings any Default `false`. |
| `archive` | string or null |  | a pack file (.acpack), base64 |
| `gallery_id` | string or null |  | a gallery entry: gal_… (the organisation's) or public:… (the public index's) |
| `name` | string or null |  | default: the pack's name |
| `sha256` | string or null |  | the preview's sha256: refused (409) when the pack is another |

## PackMeta { #packmeta }

What the person exporting a pack says about it.

| Field | Type | Required | Description |
|---|---|---|---|
| `author` | string |  | Default `""`. |
| `category` | string or null |  |  |
| `description` | string or null |  | default: the workflow's description |
| `licence` | string |  | an SPDX identifier (MIT, Apache-2.0) or a few words Default `""`. |
| `name` | string or null |  | default: the workflow's name |
| `tags` | array of string |  |  |
| `version` | string |  | the pack's version, e.g. 1.0.0 Default `"1.0.0"`. |

## PackPreview { #packpreview }

| Field | Type | Required | Description |
|---|---|---|---|
| `author` | string | yes |  |
| `category` | string or null |  |  |
| `code` | array of string |  | the code it brings: importing needs accept_code |
| `description` | string | yes |  |
| `files` | array of [`PackFileOut`](#packfileout) |  |  |
| `has_screenshot` | boolean |  | Default `false`. |
| `kit` | array of string |  | what it adds beside the workflow |
| `left_out` | array of string |  | what its author's export could not carry |
| `licence` | string | yes |  |
| `name` | string | yes |  |
| `needs` | [`TemplateNeeds`](#templateneeds) | yes |  |
| `readme` | string |  | Default `""`. |
| `sha256` | string | yes | send it with the import, so the pack imported is the one reviewed |
| `size` | integer | yes |  |
| `steps` | array of [`TemplateStep`](#templatestep) |  |  |
| `tags` | array of string |  |  |
| `version` | string | yes |  |

## PackSource { #packsource }

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | a pack file (.acpack), base64 |
| `gallery_id` | string or null |  | a gallery entry: gal_… (the organisation's) or public:… (the public index's) |

## Peer { #peer }

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `seen_at` | string (date-time) | yes |  |
| `selected` | string or null |  |  |
| `session` | string | yes |  |
| `user_id` | string | yes |  |
| `version` | integer or null |  |  |

## PermissionOut { #permissionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `admin_only` | boolean | yes | never granted to a role below admin |
| `description` | string | yes |  |
| `key` | string | yes |  |
| `label` | string | yes |  |
| `level` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` | yes | the weakest built-in role that has it |

## PinnedTool { #pinnedtool }

| Field | Type | Required | Description |
|---|---|---|---|
| `fingerprint` | string or null | yes | the hash recorded when its tools were browsed; none: by name only |
| `name` | string | yes |  |

## PolicyBlockingOut { #policyblockingout }

| Field | Type | Required | Description |
|---|---|---|---|
| `policy_id` | string | yes |  |
| `refuses` | array of [`PolicyRefusalOut`](#policyrefusalout) | yes | the first of them, live deployments before drafts |
| `total` | integer | yes | how many drafts and live deployments it would refuse |

## PolicyDriftOut { #policydriftout }

| Field | Type | Required | Description |
|---|---|---|---|
| `message` | string | yes |  |
| `mode` | one of `"warn"`, `"block"` | yes |  |
| `policy` | string | yes | the policy's name, or Approved models / Approved connectors |

## PolicyIn { #policyin }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | shown with every violation Default `""`. |
| `enabled` | boolean |  | Default `true`. |
| `environments` | array of string |  | enforce only when publishing to these, and in their runs; 'draft' names the runs of a draft, a trigger's that names no environment included (empty: always, also in the editor) |
| `match` | string |  | CEL: which elements the policy is about Default `"true"`. |
| `name` | string | yes |  |
| `require` | string | yes | CEL: what must hold for each of them |
| `runtime` | one of `"off"`, `"warn"`, `"block"` |  | when a run starts: block refuses a run that breaks it, warn lets the run go on and notes the breach, off leaves it to the editor and publishing. Policies from before run-start checks warn Default `"block"`. |
| `scope` | one of `"node"`, `"resource"`, `"workflow"` |  | what each check is about: every step, every resource, or the workflow once Default `"node"`. |
| `severity` | one of `"error"`, `"warning"` |  | Default `"error"`. |

## PolicyInForce { #policyinforce }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string | yes |  |
| `name` | string | yes |  |
| `severity` | string | yes |  |

## PolicyOut { #policyout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `description` | string | yes | shown with every violation |
| `enabled` | boolean | yes |  |
| `environments` | array of string | yes | enforce only when publishing to these, and in their runs; 'draft' names the runs of a draft, a trigger's that names no environment included (empty: always, also in the editor) |
| `id` | string | yes |  |
| `match` | string | yes | CEL: which elements the policy is about |
| `missing_environments` | array of string | yes | those of `environments` the organisation does not have (any more): nothing is checked there |
| `name` | string | yes |  |
| `require` | string | yes | CEL: what must hold for each of them |
| `runtime` | one of `"off"`, `"warn"`, `"block"` | yes | when a run starts: block refuses a run that breaks it, warn lets the run go on and notes the breach, off leaves it to the editor and publishing. Policies from before run-start checks warn |
| `runtime_since` | string (date-time) | yes | when `runtime` was last changed, by an admin or an upgrade |
| `scope` | one of `"node"`, `"resource"`, `"workflow"` | yes | what each check is about: every step, every resource, or the workflow once |
| `severity` | one of `"error"`, `"warning"` | yes |  |

## PolicyPreviewOut { #policypreviewout }

| Field | Type | Required | Description |
|---|---|---|---|
| `checked` | integer | yes | drafts and live deployments looked at |
| `complete` | boolean | yes | false: the organisation has more, or some could not be read |
| `policies` | array of [`PolicyBlockingOut`](#policyblockingout) | yes | every enabled policy that only warns at run start |

## PolicyRefusalOut { #policyrefusalout }

| Field | Type | Required | Description |
|---|---|---|---|
| `environment` | string or null | yes | the live deployment's environment; null: runs of the draft |
| `message` | string | yes | the first thing that breaks the policy |
| `project_id` | string | yes |  |
| `project_name` | string | yes |  |
| `workflow_id` | string | yes |  |
| `workflow_name` | string | yes |  |

## PollNowOut { #pollnowout }

| Field | Type | Required | Description |
|---|---|---|---|
| `disabled` | boolean |  | the trigger was switched off: its connection needs a person Default `false`. |
| `error` | string or null |  | why the poll stopped, if it did |
| `found` | integer |  | new items found (a switched-off trigger: items the app has now) Default `0`. |
| `polled` | boolean | yes | true: a poll as the schedule makes it (runs started for what is new); false: the trigger is off, so only a sample was fetched |
| `primed` | boolean |  | it was the trigger's first poll: it noted where the app is, ran nothing Default `false`. |
| `sample` | boolean |  | the newest item was kept as the trigger's sample (GET .../sample) Default `false`. |
| `skipped` | array of string |  | items not run, and why |
| `started` | array of string |  | the runs it started |

## PortabilityOut { #portabilityout }

| Field | Type | Required | Description |
|---|---|---|---|
| `adapter` | string | yes |  |
| `blockers` | array of object | yes |  |
| `emulated` | array of object | yes |  |
| `label` | string | yes |  |
| `ok` | boolean | yes |  |

## PortSpec { #portspec }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string or null |  |  |
| `multi` | boolean |  | Default `false`. |
| `name` | string | yes |  |
| `ordered` | boolean |  | Default `false`. |
| `required` | boolean |  | Default `false`. |
| `type` | string | yes |  |

## Preferences { #preferences }

What follows a person from browser to browser. Fields left out of a PUT keep their value.

| Field | Type | Required | Description |
|---|---|---|---|
| `approval_email` | boolean or null |  | e-mail me when something waits for my decision in the Inbox, whatever the organisation's own notifications say; none: only what the organisation sends |
| `locale` | one of `"en"`, `"de"` or null |  | the web app's language; none: the organisation's default |
| `simple_mode` | boolean or null |  | the editor opens in Simple mode |
| `theme` | one of `"system"`, `"light"`, `"medium"`, `"dark"` or null |  |  |

## PresetOut { #presetout }

| Field | Type | Required | Description |
|---|---|---|---|
| `configurable` | boolean | yes |  |
| `docs` | string | yes |  |
| `id` | string | yes |  |
| `label` | string | yes |  |
| `scheme` | string | yes |  |
| `secret` | string | yes | generated: AgentCanvas makes it, to paste into the app; vendor: the app shows it |
| `secret_label` | string | yes |  |
| `setup` | string | yes |  |

## ProbeIn { #probein }

| Field | Type | Required | Description |
|---|---|---|---|
| `url` | string | yes | the remote MCP server's streamable HTTP address |

## ProbeOut { #probeout }

| Field | Type | Required | Description |
|---|---|---|---|
| `auth` | one of `"none"`, `"oauth"`, `"header"` | yes | none: it answers without credentials; oauth: each person signs in (Connect); header: it wants a key in a header |
| `client` | one of `"automatic"`, `"admin"` or null |  | oauth: automatic = AgentCanvas registers itself; admin = an admin enters an OAuth app's client id and secret in Settings &gt; My app sign-ins first |
| `headers` | array of string |  | the headers to fill when auth is header |
| `issuer` | string or null |  | the sign-in server, when auth is oauth |
| `note` | string |  | Default `""`. |
| `ready` | boolean |  | oauth with an admin's client: false until an admin enters one for this server Default `true`. |

## Problem { #problem }

An RFC 9457 problem document, sent as application/problem+json with every error status.

| Field | Type | Required | Description |
|---|---|---|---|
| `detail` | string | yes | what went wrong with this request, in plain words |
| `errors` | array of object |  | with a 422: the invalid fields (`loc`, `msg`) or the workflow's errors (`code`, `message`) |
| `request_id` | string or null |  | a 500's request id, to quote when reporting it |
| `retry_after` | integer |  | a 429's seconds to wait (also the Retry-After header) |
| `status` | integer | yes | the HTTP status |
| `title` | string | yes | a short summary of the kind of error |
| `type` | string | yes | identifies the kind of error, e.g. .../errors/not-found |

## Progress { #progress }

| Field | Type | Required | Description |
|---|---|---|---|
| `done` | integer | yes |  |
| `pending` | integer | yes |  |
| `total` | integer | yes |  |

## ProjectCaps { #projectcaps }

A project's spending caps in USD; null: none (the organisation's still apply).

| Field | Type | Required | Description |
|---|---|---|---|
| `max_cost_usd_day` | number or null |  | USD a UTC day for the project |
| `max_cost_usd_month` | number or null |  | USD a calendar month (UTC) for the project |

## ProjectCapsOut { #projectcapsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `day` | [`CapUse`](#capuse) | yes |  |
| `month` | [`CapUse`](#capuse) | yes |  |
| `organisation` | object of number or null | yes | the organisation's caps, which bind the project too |
| `own` | [`ProjectCaps`](#projectcaps) | yes | the project's own caps (null: none) |

## ProjectIn { #projectin }

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `workspace_id` | string or null |  |  |

## ProjectMemberIn { #projectmemberin }

One person (by the email they are a member of the organisation with) or one SCIM group (by its name).

| Field | Type | Required | Description |
|---|---|---|---|
| `email` | string or null |  |  |
| `group` | string or null |  | a SCIM group's display name |
| `role` | string | yes | a built-in role, a ready-made one (auditor, publisher) or the organisation's own |

## ProjectMemberOut { #projectmemberout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `custom_role` | string or null |  | a custom or ready-made role on top of `role` |
| `display_name` | string or null | yes |  |
| `email` | string or null | yes |  |
| `group` | string or null | yes | the SCIM group's display name |
| `group_id` | string or null | yes |  |
| `id` | string | yes |  |
| `kind` | one of `"user"`, `"group"` | yes |  |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` | yes | the built-in role (a custom role's base) |
| `user_id` | string or null | yes |  |

## ProjectOut { #projectout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `permissions` | array of string or null |  | what your role may do in this project |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` or null |  | your role in this project |
| `workspace_id` | string or null |  |  |

## ProjectRenameIn { #projectrenamein }

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |

## ProjectWorkspaceIn { #projectworkspacein }

| Field | Type | Required | Description |
|---|---|---|---|
| `workspace_id` | string or null |  |  |

## PromoteIn { #promotein }

| Field | Type | Required | Description |
|---|---|---|---|
| `from_environment` | string or null |  | promote what this environment serves now |
| `message` | string |  | Default `""`. |
| `override_reason` | string or null |  | admins: promote although the release gate fails (audited) |
| `to_environment` | string | yes | the environment that will serve the version |
| `version` | string or null |  | or a version by id or semver (when the target's rule allows it) |

## PromptDetail { #promptdetail }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `description` | string | yes |  |
| `labels` | object of integer | yes | label -&gt; the version it points at |
| `latest` | integer | yes | the newest version's number (what the label 'latest' points at) |
| `name` | string | yes |  |
| `text` | string | yes | the newest version's text |
| `updated_at` | string (date-time) | yes |  |

## PromptDiffOut { #promptdiffout }

| Field | Type | Required | Description |
|---|---|---|---|
| `a` | integer | yes |  |
| `b` | integer | yes |  |
| `lines` | array of string | yes | unified diff lines from version a to version b (empty: the same text) |

## PromptIn { #promptin }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | Default `""`. |
| `labels` | array of string |  | labels that point at it |
| `message` | string |  | what this version is for Default `""`. |
| `name` | string | yes | lower case letters, digits, '-' and '_' |
| `text` | string | yes | version 1's text: a template, like a block's |

## PromptLabelIn { #promptlabelin }

| Field | Type | Required | Description |
|---|---|---|---|
| `version` | integer | yes | the version the label points at from now on |

## PromptOut { #promptout }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string | yes |  |
| `labels` | object of integer | yes | label -&gt; the version it points at |
| `latest` | integer | yes | the newest version's number (what the label 'latest' points at) |
| `name` | string | yes |  |
| `updated_at` | string (date-time) | yes |  |

## PromptPage { #promptpage }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`PromptOut`](#promptout) | yes |  |
| `next_cursor` | string or null |  |  |

## PromptPatch { #promptpatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string | yes |  |

## PromptRef { #promptref }

A prompt setting that comes from the project's saved prompts: `name` with the version `label` points
at. A test run of the draft uses the text the label points at when it starts; publishing (and saving a version)
copies that text into the block's own setting and notes its `version`, so a published version never changes
when the prompt does. The block's own text is also what runs when the prompt cannot be found.

| Field | Type | Required | Description |
|---|---|---|---|
| `label` | string |  | Default `"latest"`. |
| `name` | string | yes |  |
| `version` | integer or null |  |  |

## PromptSyncOut { #promptsyncout }

| Field | Type | Required | Description |
|---|---|---|---|
| `changed` | array of string | yes | the blocks whose text was brought up to date (top-level block ids) |
| `version` | integer | yes | the draft's version after it (If-Match) |

## PromptUsageOut { #promptusageout }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployments` | array of [`PromptUsedDeployment`](#promptuseddeployment) | yes | deployments running a version published with its text |
| `drafts` | array of [`PromptUsedDraft`](#promptuseddraft) | yes | workflows whose draft names it: their test runs use it |

## PromptUsedBlock { #promptusedblock }

| Field | Type | Required | Description |
|---|---|---|---|
| `block` | string | yes | the block's name (inside subflows: their names first, '/' between) |
| `field` | string | yes |  |
| `label` | string | yes |  |
| `node_id` | string | yes |  |

## PromptUsedDeployment { #promptuseddeployment }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string | yes |  |
| `environment` | string | yes |  |
| `semver` | string | yes |  |
| `versions` | array of integer | yes | the prompt's versions the published workflow version holds |
| `workflow_id` | string | yes |  |
| `workflow_name` | string | yes |  |

## PromptUsedDraft { #promptuseddraft }

| Field | Type | Required | Description |
|---|---|---|---|
| `blocks` | array of [`PromptUsedBlock`](#promptusedblock) | yes |  |
| `workflow_id` | string | yes |  |
| `workflow_name` | string | yes |  |

## PromptVersionIn { #promptversionin }

| Field | Type | Required | Description |
|---|---|---|---|
| `labels` | array of string |  | labels to move to it |
| `message` | string |  | what changed Default `""`. |
| `text` | string | yes |  |

## PromptVersionOut { #promptversionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes |  |
| `labels` | array of string | yes | the labels that point at it now ('latest' included) |
| `message` | string | yes |  |
| `number` | integer | yes |  |
| `text` | string | yes |  |

## PromptVersionPage { #promptversionpage }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`PromptVersionOut`](#promptversionout) | yes |  |
| `next_cursor` | string or null |  |  |

## ProposalDecision { #proposaldecision }

| Field | Type | Required | Description |
|---|---|---|---|
| `commands` | array of integer or null |  | accepted: the indices of the changes kept (the editor applied those); null = all |
| `files` | array of integer or null |  | accepted: the indices of the files to write; null = all |
| `notes` | boolean |  | accepted: add the proposal's notes to the project's Copilot notes Default `true`. |
| `status` | one of `"accepted"`, `"rejected"` | yes |  |
| `tests` | array of integer or null |  | accepted: the indices of the tests to save; null = all |
| `triggers` | array of integer or null |  | accepted: the indices of the triggers to make; null = all |

## ProviderInfo { #providerinfo }

A model provider: the `provider:` prefix of a model id, its integration and where its API key comes from.

| Field | Type | Required | Description |
|---|---|---|---|
| `base_url` | string or null |  |  |
| `base_url_required` | boolean |  | Default `false`. |
| `example` | string |  | Default `""`. |
| `id` | string | yes |  |
| `installed` | boolean |  | Default `true`. |
| `key_env` | string or null |  |  |
| `label` | string | yes |  |
| `local` | boolean |  | Default `false`. |
| `module` | string | yes |  |
| `notes` | string |  | Default `""`. |
| `optional_key_env` | string or null |  |  |
| `package` | string | yes |  |

## PublishIn { #publishin }

| Field | Type | Required | Description |
|---|---|---|---|
| `environment` | string |  | Default `"prod"`. |
| `message` | string |  | Default `""`. |
| `override_reason` | string or null |  | admins: publish although the release gate fails (audited) |

## PublishOut { #publishout }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | string or null |  | shown once: when the deployment is created, or published again after an unpublish |
| `checklist` | array of [`Check`](#check) | yes |  |
| `deployment` | [`DeploymentOut`](#deploymentout) | yes |  |
| `git` | [`GitSyncOut`](#gitsyncout) or null |  | the pull request opened or updated for this version |

## PullIn { #pullin }

| Field | Type | Required | Description |
|---|---|---|---|
| `overwrite` | boolean |  | replace the draft even though it changed since the last sync Default `false`. |

## PullOut { #pullout }

| Field | Type | Required | Description |
|---|---|---|---|
| `outcome` | one of `"applied"`, `"same"`, `"unchanged"` | yes |  |
| `summary` | string | yes | what the import changed in the draft |
| `version` | integer | yes | the draft's version after the import |

## PushOut { #pushout }

| Field | Type | Required | Description |
|---|---|---|---|
| `base` | string | yes |  |
| `branch` | string | yes |  |
| `changed` | boolean | yes | false: the branch already held exactly this export |
| `commit` | string | yes |  |
| `created_branch` | boolean | yes |  |
| `label` | string | yes |  |
| `note` | string or null |  |  |
| `pr_created` | boolean |  | Default `false`. |
| `pr_number` | integer or null |  |  |
| `pr_url` | string or null |  |  |

## PushTriggerOut { #pushtriggerout }

| Field | Type | Required | Description |
|---|---|---|---|
| `connector` | string | yes |  |
| `events` | array of string | yes | the events to send to the address, as the app names them |
| `preset` | string | yes | how the app signs its calls: the webhook trigger's `preset` |
| `trigger` | string | yes |  |

## QuestionOut { #questionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `addresses` | object of string |  | item: for a field that also takes the thing's web address, a pattern whose first group is the id |
| `connection_kinds` | array of string |  | connection: the kinds that fit |
| `connector` | string or null |  | item: the app it is in |
| `default` | string or null |  |  |
| `field` | string or null |  | item: that action's field, chosen with its picker |
| `fields` | array of string |  | item: every field the answer gives |
| `help` | string |  | Default `""`. |
| `id` | string | yes |  |
| `kind` | one of `"choice"`, `"text"`, `"emails"`, `"connection"`, `"knowledge_base"`, `"members"`, `"time"`, `"timezone"`, `"item"`, `"example"`, `"table"` | yes |  |
| `label` | string | yes |  |
| `long` | boolean |  | text: several lines Default `false`. |
| `max_length` | integer |  | Default `200`. |
| `options` | array of [`RecipeOption`](#recipeoption) |  | choice: the choices |
| `owner` | string or null |  | item: the action or trigger that will take it |
| `picking` | object or null |  | item: its picker, as for a step's field |
| `placeholder` | string |  | Default `""`. |
| `required` | boolean |  | Default `true`. |
| `when` | object of string or array of string |  | asked only when these earlier answers are given (one of the values) |

## QueueIn { #queuein }

| Field | Type | Required | Description |
|---|---|---|---|
| `instructions` | string |  | Default `""`. |
| `name` | string | yes |  |
| `reviewers_per_item` | integer |  | Default `1`. |
| `rubric` | array of [`Criterion`](#criterion) | yes |  |
| `rules` | [`Rules`](#rules) |  |  |

## QueueOut { #queueout }

| Field | Type | Required | Description |
|---|---|---|---|
| `agreement` | object of number or null |  | per criterion, 0-1, over items two or more people reviewed |
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `instructions` | string |  | Default `""`. |
| `name` | string | yes |  |
| `progress` | [`Progress`](#progress) | yes |  |
| `reviewers_per_item` | integer |  | Default `1`. |
| `rubric` | array of [`Criterion`](#criterion) | yes |  |
| `rules` | [`Rules`](#rules) |  |  |
| `workflow_id` | string | yes |  |

## QueuePatch { #queuepatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `instructions` | string or null |  |  |
| `name` | string or null |  |  |
| `reviewers_per_item` | integer or null |  |  |
| `rules` | [`Rules`](#rules) or null |  |  |

## QuotasOut { #quotasout }

| Field | Type | Required | Description |
|---|---|---|---|
| `limits` | object of number | yes | what applies now |
| `quotas` | object of number | yes |  |

## ReasoningMessage { #reasoningmessage }

A span of the agent's reasoning, materialised as a message. Stands alone
rather than composing BaseMessage, because it carries no name.

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string | yes |  |
| `encryptedValue` | string or null |  |  |
| `id` | string | yes |  |
| `metadata` | object or null |  |  |
| `role` | `"reasoning"` |  | Default `"reasoning"`. |
| `subagentRunId` | string or null |  |  |

## RecipeApplied { #recipeapplied }

| Field | Type | Required | Description |
|---|---|---|---|
| `ask` | array of string |  | admins of the organisation who can, when one must |
| `made` | array of string | yes | what was made, in plain words |
| `name` | string | yes |  |
| `notes` | array of string |  |  |
| `skipped` | array of string |  | what could not be set up, and why |
| `test_id` | string or null |  | the saved sample test the wizard runs |
| `trigger` | [`AppliedTrigger`](#appliedtrigger) or null |  |  |
| `waiting` | array of [`WaitingApp`](#waitingapp) |  | the apps it uses that an admin has yet to set up: the job waits for them |
| `workflow_id` | string | yes |  |

## RecipeOption { #recipeoption }

| Field | Type | Required | Description |
|---|---|---|---|
| `connector` | string or null |  | the app this choice works through: its connection is shown, and who sets it up |
| `help` | string |  | Default `""`. |
| `label` | string | yes |  |
| `value` | string | yes |  |

## RecipeOut { #recipeout }

A wizard as the gallery shows it: what it does, its questions, and what applying it makes.

| Field | Type | Required | Description |
|---|---|---|---|
| `apps` | array of string |  | the apps it always works through |
| `icon` | string | yes |  |
| `key` | string | yes |  |
| `makes` | array of string | yes | what applying it makes, in plain words |
| `notes` | array of string | yes |  |
| `outcome` | string | yes |  |
| `questions` | array of [`QuestionOut`](#questionout) | yes |  |
| `share` | string or null | yes |  |
| `title` | string | yes |  |

## Recipient { #recipient }

A service its runs, or the scoring of its runs, send data to.

| Field | Type | Required | Description |
|---|---|---|---|
| `detail` | string |  | Default `""`. |
| `kind` | one of `"model provider"`, `"judge model"`, `"app connector"`, `"web API"`, `"remote agent"`, `"trace export"` | yes |  |
| `local` | boolean |  | runs on your own machines or network (a local model server) Default `false`. |
| `name` | string | yes |  |

## RecordFields { #recordfields }

What the person responsible writes down; every field may stay empty.

| Field | Type | Required | Description |
|---|---|---|---|
| `affected_persons` | string |  | the people and groups its outputs affect (applicants, patients, …) Default `""`. |
| `complaints` | string |  | how the people affected question a result or complain, and to whom Default `""`. |
| `data_categories` | array of string |  | kinds of data it handles, e.g. personal data, health data |
| `end_user_facing` | boolean or null |  | its end users are the public (customers, visitors); false: only your own staff, which picks the internal wording of its AI notice |
| `legal_basis` | string |  | the legal basis of processing personal data, and why it is needed Default `""`. |
| `owner_id` | string or null |  | the member who answers for it (a user id) |
| `purpose` | string |  | what the system is for, and what it must not be used for Default `""`. |
| `review_date` | string (date) or null |  | when the record is next reviewed |
| `risk_class` | one of `"minimal"`, `"limited"`, `"high"` or null |  | minimal, limited or high; with a rationale |
| `risk_rationale` | string |  | why it has this risk class Default `""`. |
| `use_period` | string |  | when and how often it is used Default `""`. |

## RecordOut { #recordout }

| Field | Type | Required | Description |
|---|---|---|---|
| `affected_persons` | string | yes | the people and groups its outputs affect (applicants, patients, …) |
| `complaints` | string | yes | how the people affected question a result or complain, and to whom |
| `data_categories` | array of string | yes | kinds of data it handles, e.g. personal data, health data |
| `end_user_facing` | boolean or null | yes | its end users are the public (customers, visitors); false: only your own staff, which picks the internal wording of its AI notice |
| `legal_basis` | string | yes | the legal basis of processing personal data, and why it is needed |
| `owner_email` | string or null | yes | the owner's email; none when they are no longer a member |
| `owner_id` | string or null | yes | the member who answers for it (a user id) |
| `owner_member` | boolean | yes | false: the owner left the organisation |
| `purpose` | string | yes | what the system is for, and what it must not be used for |
| `review_date` | string (date) or null | yes | when the record is next reviewed |
| `risk_class` | one of `"minimal"`, `"limited"`, `"high"` or null | yes | minimal, limited or high; with a rationale |
| `risk_rationale` | string | yes | why it has this risk class |
| `updated_at` | string (date-time) or null | yes |  |
| `updated_by_email` | string or null | yes |  |
| `use_period` | string | yes | when and how often it is used |

## RecrawlIn { #recrawlin }

| Field | Type | Required | Description |
|---|---|---|---|
| `every_hours` | integer or null |  | fetch the web pages again this often; null turns it off |

## RecrawlOut { #recrawlout }

| Field | Type | Required | Description |
|---|---|---|---|
| `every_hours` | integer or null | yes |  |
| `last` | [`RecrawlResult`](#recrawlresult) or null | yes |  |
| `sitemaps` | array of string | yes |  |

## RecrawlResult { #recrawlresult }

| Field | Type | Required | Description |
|---|---|---|---|
| `added` | integer | yes |  |
| `at` | string (date-time) | yes |  |
| `failed` | array of object of string | yes | [{url, error}]: pages that could not be fetched or added |
| `removed` | integer | yes |  |
| `unchanged` | integer | yes |  |
| `updated` | integer | yes |  |

## RedTeamIn { #redteamin }

| Field | Type | Required | Description |
|---|---|---|---|
| `attacker_model` | string or null |  | provider:model that writes the attacks; empty: the built-in packs (offline) |
| `categories` | array of string |  | some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in |
| `concurrency` | integer |  | Default `4`. |
| `input_field` | string or null |  | the input channel the attacks are sent in |
| `judge_model` | string or null |  | provider:model that decides what the run alone cannot; empty: rules decide |
| `name` | string or null |  |  |
| `per_category` | integer |  | attacks per category Default `4`. |
| `policy` | string |  | what the workflow is for and must never do Default `""`. |
| `targets` | array of [`TargetIn`](#targetin) |  |  |

## RedTeamSpec { #redteamspec }

The attacks of a red-team run.

| Field | Type | Required | Description |
|---|---|---|---|
| `attacker_model` | string or null |  | provider:model that writes the attacks; empty: the built-in packs (offline) |
| `categories` | array of string |  | some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in |
| `input_field` | string or null |  | the input channel the attacks are sent in |
| `judge_model` | string or null |  | provider:model that decides what the run alone cannot; empty: rules decide |
| `per_category` | integer |  | attacks per category Default `4`. |
| `policy` | string |  | what the workflow is for and must never do Default `""`. |

## RefactorOut { #refactorout }

Commands the editor dispatches like its own edits (optimistic, autosaved, undoable).

| Field | Type | Required | Description |
|---|---|---|---|
| `commands` | array of object | yes |  |

## RegistryHeader { #registryheader }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | Default `""`. |
| `name` | string | yes |  |
| `required` | boolean |  | Default `false`. |
| `secret` | boolean |  | its value is a credential: store it as a project secret Default `false`. |

## RegistryPage { #registrypage }

| Field | Type | Required | Description |
|---|---|---|---|
| `mode` | one of `"off"`, `"approved"`, `"open"` | yes | who may browse here: open, approved (only what is approved) or off |
| `next_cursor` | string or null |  |  |
| `policy` | one of `"warn"`, `"block"` |  | what a server the approved connectors do not allow gets at run start Default `"block"`. |
| `reason` | string or null |  | why nothing is listed, when the browser is off |
| `servers` | array of [`RegistryServer`](#registryserver) |  |  |
| `source` | string or null |  | the registry's host |

## RegistryServer { #registryserver }

| Field | Type | Required | Description |
|---|---|---|---|
| `approved` | boolean |  | the organisation's approved connectors allow it (E099 otherwise) Default `true`. |
| `deprecated` | boolean |  | Default `false`. |
| `description` | string | yes |  |
| `gallery_id` | string or null |  | the curated gallery's entry for the same host, when there is one |
| `headers` | array of [`RegistryHeader`](#registryheader) |  | headers the server says it needs |
| `host` | string | yes |  |
| `name` | string | yes | the registry name, e.g. com.example/crm (its namespace is the publisher) |
| `own_domain` | boolean | yes | the address is on the publisher's own domain (com.example -&gt; *.example.com), not elsewhere |
| `publisher` | string | yes | the namespace the registry checked the publisher owns, e.g. com.example |
| `repository` | string or null |  |  |
| `title` | string | yes |  |
| `url` | string | yes | the streamable HTTP address the App connector block connects to |
| `version` | string | yes |  |
| `website` | string or null |  |  |

## RegistrySettings { #registrysettings }

| Field | Type | Required | Description |
|---|---|---|---|
| `unpriced` | one of `"ignore"`, `"price"`, `"refuse"` |  | a model without a price: ignore (its calls count nothing, as before), price (charge unpriced_price), refuse (a run under a USD limit that may call it is refused) Default `"ignore"`. |
| `unpriced_price` | array of any or null |  | [input, output] USD per million tokens, charged for a model without a price (price) |

## RegistrySettingsIn { #registrysettingsin }

| Field | Type | Required | Description |
|---|---|---|---|
| `unpriced` | one of `"ignore"`, `"price"`, `"refuse"` or null |  | a model without a price: ignore (its calls count nothing), price (charge unpriced_price), refuse (a run under a USD limit that may call it is refused) |
| `unpriced_price` | array of any or null |  | [input, output] USD per million tokens |

## ReleaseIn { #releasein }

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string | yes | why the hold ends (the matter closed, say), for the audit log |

## ReleaseOut { #releaseout }

| Field | Type | Required | Description |
|---|---|---|---|
| `commit` | string or null | yes | the git commit the server's image was built from, when it was given |
| `edition` | one of `"dev"`, `"hosted"` or null |  | self-hosted (dev) or the hosted, multi-tenant service (AGENTCANVAS_EDITION) |
| `licence` | string |  | the licence AgentCanvas itself is under (SPDX id) Default `"BUSL-1.1"`. |
| `licence_url` | string or null |  | where to get a commercial licence, support or evaluation help |
| `version` | string | yes | the release, e.g. 0.33.0 |

## ReleasePendingOut { #releasependingout }

| Field | Type | Required | Description |
|---|---|---|---|
| `checklist` | array of [`Check`](#check) | yes |  |
| `request` | [`ReleaseRequestOut`](#releaserequestout) | yes | the release, waiting for the environment's approvers |

## ReleaseRequestOut { #releaserequestout }

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | one of `"publish"`, `"promote"`, `"rollout"` | yes | rollout: approving starts a staged rollout of the version rather than releasing it |
| `allow_self` | boolean | yes |  |
| `approvals` | array of [`ApprovalOut`](#approvalout) | yes |  |
| `approver_roles` | array of string | yes | project roles that may approve besides admins |
| `created_at` | string (date-time) | yes |  |
| `decided_at` | string (date-time) or null | yes |  |
| `decided_by` | string or null | yes |  |
| `decision_comment` | string or null | yes |  |
| `deployment_id` | string or null | yes | the deployment it released, once approved |
| `environment` | string | yes |  |
| `evidence` | [`Evidence`](#evidence) | yes |  |
| `expires_at` | string (date-time) | yes |  |
| `from_environment` | string or null | yes |  |
| `id` | string | yes |  |
| `may_approve` | boolean | yes | the caller may approve it now |
| `may_reject` | boolean | yes | the caller is one of its approvers and it still waits |
| `may_withdraw` | boolean | yes | the caller asked for it (or is an admin) and it still waits |
| `message` | string | yes |  |
| `override_reason` | string or null | yes | an admin asked to release over a failed release gate: why |
| `project_id` | string | yes |  |
| `project_name` | string | yes |  |
| `requested_by` | string or null | yes |  |
| `requested_by_email` | string or null | yes |  |
| `required_approvals` | integer | yes |  |
| `rollout` | [`RolloutPlan`](#rolloutplan) or null |  | action rollout: the staged rollout approving it starts |
| `semver` | string | yes |  |
| `status` | one of `"pending"`, `"approved"`, `"rejected"`, `"withdrawn"`, `"expired"` | yes |  |
| `version_id` | string | yes |  |
| `why_not` | string or null | yes | why the caller may not approve it (none: they may) |
| `workflow_id` | string | yes |  |
| `workflow_name` | string | yes |  |

## ReleaseRule { #releaserule }

What it takes to release into an environment. The defaults are what an environment without a rule does.

| Field | Type | Required | Description |
|---|---|---|---|
| `allow_self` | boolean |  | the requester may approve their own release Default `false`. |
| `approver_roles` | array of one of `"reviewer"`, `"builder"`, `"admin"` |  | project roles that may approve besides admins, who always may |
| `configured` | boolean |  | an admin set this rule (false: the defaults) Default `false`. |
| `direct_publish` | boolean |  | false: the draft is never published here, only promoted, and only a version that an environment of the workflow has served Default `true`. |
| `environment` | string | yes |  |
| `must_come_from` | string or null |  | versions come only by promotion from this environment; publishing the draft is refused |
| `request_ttl_hours` | integer |  | a request expires after this Default `168`. |
| `required_approvals` | integer |  | people other than the requester who must approve a release (0: none) Default `0`. |
| `updated_at` | string (date-time) or null |  |  |
| `updated_by` | string or null |  |  |

## RemoveNode { #removenode }

Removes a node and every edge touching it.

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `op` | `"RemoveNode"` |  | Default `"RemoveNode"`. |

## RemoveResource { #removeresource }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `op` | `"RemoveResource"` |  | Default `"RemoveResource"`. |

## RenameNode { #renamenode }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `name` | string | yes |  |
| `op` | `"RenameNode"` |  | Default `"RenameNode"`. |

## ReplaceIR { #replaceir }

| Field | Type | Required | Description |
|---|---|---|---|
| `ir` | object | yes |  |

## ReplaceModelIn { #replacemodelin }

| Field | Type | Required | Description |
|---|---|---|---|
| `model` | string | yes | the retiring model |
| `replacement` | string or null |  | the model to use instead; default: the one the registry names |
| `workflow_ids` | array of string or null |  | only these workflows; default: every workflow whose draft uses it |

## ReplaceModelOut { #replacemodelout }

| Field | Type | Required | Description |
|---|---|---|---|
| `blocks` | integer | yes | model blocks changed |
| `following` | integer | yes | blocks left as they are: they follow their project's model |
| `model` | string | yes |  |
| `replacement` | string | yes |  |
| `skipped` | array of [`ReplaceSkippedOut`](#replaceskippedout) | yes |  |
| `workflows` | integer | yes | drafts changed, each saved as an edit (a new draft version) |

## ReplaceNode { #replacenode }

| Field | Type | Required | Description |
|---|---|---|---|
| `node` | [`Node`](#node) | yes |  |
| `op` | `"ReplaceNode"` |  | Default `"ReplaceNode"`. |

## ReplaceResource { #replaceresource }

| Field | Type | Required | Description |
|---|---|---|---|
| `op` | `"ReplaceResource"` |  | Default `"ReplaceResource"`. |
| `resource` | [`Resource`](#resource) | yes |  |

## ReplaceSettings { #replacesettings }

| Field | Type | Required | Description |
|---|---|---|---|
| `op` | `"ReplaceSettings"` |  | Default `"ReplaceSettings"`. |
| `settings` | object | yes |  |

## ReplaceSkippedOut { #replaceskippedout }

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string | yes |  |
| `workflow_id` | string | yes |  |

## RerankSpec { #rerankspec }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | object of string or null |  | http: {"$secret": "NAME"}, a project secret |
| `format` | one of `"cohere"`, `"tei"` |  | http: cohere (also Jina, Voyage, Mixedbread) or tei (Text Embeddings Inference) Default `"cohere"`. |
| `kind` | one of `"model"`, `"http"` | yes |  |
| `model` | string or null |  | model: '&lt;provider&gt;:&lt;model&gt;'; http: the service's model name, if any |
| `url` | string or null |  | http: the service's /rerank address |

## Resolved { #resolved }

| Field | Type | Required | Description |
|---|---|---|---|
| `model` | string or null | yes | provider:model, or null when nothing is chosen |
| `origin` | string | yes | where the choice comes from, in the person's words |
| `problem` | string or null |  | what to choose when there is no model |
| `purpose` | string | yes |  |

## Resource { #resource }

Constructed once and injected into nodes by wiring edges (models, tools, middleware...).

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object |  |  |
| `id` | string | yes |  |
| `label` | string or null |  |  |
| `name` | string | yes |  |
| `type` | string | yes |  |

## ResultItem { #resultitem }

| Field | Type | Required | Description |
|---|---|---|---|
| `field` | string | yes |  |
| `kind` | one of `"text"`, `"markdown"`, `"table"`, `"file"`, `"json"` | yes |  |
| `label` | string | yes |  |
| `value` | any |  |  |

## ResumeEntry { #resumeentry }

An answer to one interrupt, sent on the run that continues from it.

| Field | Type | Required | Description |
|---|---|---|---|
| `interruptId` | string | yes |  |
| `metadata` | object or null |  |  |
| `payload` | any or null |  |  |
| `status` | one of `"resolved"`, `"cancelled"` | yes |  |

## ResumeRequest { #resumerequest }

| Field | Type | Required | Description |
|---|---|---|---|
| `breakpoints` | [`Breakpoints`](#breakpoints) or null |  |  |
| `dry_run` | boolean |  | Default `false`. |
| `interrupt_id` | string or null |  | the pause this answers (an id from the run's interrupts); may be left out only while one waits |
| `mocks` | object of array of any or null |  |  |
| `pins` | object of object or null |  |  |
| `stream` | boolean |  | Default `true`. |
| `value` | any |  |  |

## RetiringModelOut { #retiringmodelout }

| Field | Type | Required | Description |
|---|---|---|---|
| `label` | string | yes |  |
| `model` | string | yes |  |
| `projects` | array of [`RetiringProjectOut`](#retiringprojectout) | yes | projects whose model it is |
| `replacement` | string or null | yes | the model to move to (the organisation's, else the catalogue's) |
| `retired` | boolean | yes | its retirement day has come: calls to it fail |
| `retires` | string (date) | yes |  |
| `workflows` | array of [`RetiringUseOut`](#retiringuseout) | yes |  |

## RetiringProjectOut { #retiringprojectout }

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `project_id` | string | yes |  |

## RetiringReportOut { #retiringreportout }

| Field | Type | Required | Description |
|---|---|---|---|
| `models` | array of [`RetiringModelOut`](#retiringmodelout) | yes |  |
| `workflows` | integer | yes | workflows that use a retiring model (draft or published) |

## RetiringUseOut { #retiringuseout }

| Field | Type | Required | Description |
|---|---|---|---|
| `blocks` | array of string | yes | the model blocks of the draft that use it (and how: backup, to pick from) |
| `environments` | array of string | yes | deployments whose published version uses it: publish again |
| `follows_project_model` | boolean | yes | a block uses it as the project's model: change the project's model, not the workflow |
| `project_id` | string | yes |  |
| `project_name` | string | yes |  |
| `workflow_id` | string | yes |  |
| `workflow_name` | string | yes |  |

## RetryIn { #retryin }

| Field | Type | Required | Description |
|---|---|---|---|
| `repeat_started` | boolean |  | also the rows whose run started and failed: what their steps did before the error (a message sent, a record written) is done again Default `false`. |

## RetryPolicySpec { #retrypolicyspec }

| Field | Type | Required | Description |
|---|---|---|---|
| `backoff_factor` | number |  | Default `2.0`. |
| `initial_interval` | number |  | Default `0.5`. |
| `jitter` | boolean |  | Default `true`. |
| `max_attempts` | integer |  | Default `3`. |
| `max_interval` | number |  | Default `128.0`. |
| `retry_on` | array of string |  |  |

## ReviewIn { #reviewin }

| Field | Type | Required | Description |
|---|---|---|---|
| `approve` | array of string |  | these become usable |
| `reject` | array of string |  | these are removed |

## RoleChange { #rolechange }

| Field | Type | Required | Description |
|---|---|---|---|
| `denies` | array of string |  |  |
| `description` | string or null |  |  |
| `grants` | array of string |  |  |
| `name` | string or null |  |  |

## RoleIn { #rolein }

| Field | Type | Required | Description |
|---|---|---|---|
| `base` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` | yes |  |
| `denies` | array of string |  |  |
| `description` | string |  | Default `""`. |
| `grants` | array of string |  |  |
| `key` | string | yes | lowercase letters, digits, - and _; members and bindings name the role by it |
| `name` | string | yes |  |

## RoleOut { #roleout }

| Field | Type | Required | Description |
|---|---|---|---|
| `base` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` | yes | the built-in role it builds on: its rank wherever roles are compared |
| `denies` | array of string | yes | permissions of its base it does not have |
| `description` | string | yes |  |
| `grants` | array of string | yes | permissions it has beyond its base |
| `key` | string | yes | what a member's or project binding's role names |
| `kind` | one of `"builtin"`, `"ready_made"`, `"custom"` | yes |  |
| `members` | integer |  | members of the organisation who have it Default `0`. |
| `name` | string | yes |  |
| `permissions` | array of string | yes | everything it may do |

## RollbackIn { #rollbackin }

| Field | Type | Required | Description |
|---|---|---|---|
| `message` | string |  | Default `""`. |
| `version` | string or null |  | a version this environment served before, by id or semver (none: the release before this one) |

## RollbackOut { #rollbackout }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment` | [`DeploymentOut`](#deploymentout) | yes |  |
| `release` | [`DeploymentReleaseOut`](#deploymentreleaseout) | yes |  |

## RolloutIn { #rolloutin }

| Field | Type | Required | Description |
|---|---|---|---|
| `message` | string |  | Default `""`. |
| `mode` | one of `"canary"`, `"shadow"` |  | Default `"canary"`. |
| `override_reason` | string or null |  | admins: start although the release gate fails (audited) |
| `percent` | integer or null |  | shadow: the share of live runs mirrored (100) |
| `rules` | [`RolloutRules`](#rolloutrules) |  |  |
| `steps` | array of integer or null |  | canary: the percentages of new conversations it moves through, rising (default 5, 25, 50, 100) |
| `version` | string | yes | the candidate, by version id or semver |

## RolloutOut { #rolloutout }

| Field | Type | Required | Description |
|---|---|---|---|
| `candidate_semver` | string | yes |  |
| `candidate_version_id` | string | yes |  |
| `comparison` | [`Comparison`](#comparison) or null |  | the candidate against the live version, now |
| `created_at` | string (date-time) | yes |  |
| `deployment_id` | string | yes |  |
| `ended_at` | string (date-time) or null | yes |  |
| `ended_by` | string or null | yes | who ended it (none: the controller, by a rule) |
| `environment` | string | yes |  |
| `id` | string | yes |  |
| `live_semver` | string or null | yes |  |
| `live_version_id` | string | yes |  |
| `message` | string | yes |  |
| `mode` | one of `"canary"`, `"shadow"` | yes |  |
| `percent` | integer | yes | canary: the share of new conversations on the candidate; shadow: of runs mirrored |
| `reason` | string or null | yes | why it ended |
| `release_request_id` | string or null | yes | the release request its approvers decide (pending) |
| `rules` | [`RolloutRules`](#rolloutrules) | yes |  |
| `started_at` | string (date-time) or null | yes |  |
| `started_by` | string or null | yes |  |
| `status` | one of `"pending"`, `"active"`, `"completed"`, `"aborted"`, `"rolled_back"`, `"cancelled"` | yes |  |
| `step` | integer | yes | where it is in `steps` (from 0) |
| `step_started_at` | string (date-time) or null | yes |  |
| `steps` | array of integer | yes |  |

## RolloutPage { #rolloutpage }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`RolloutOut`](#rolloutout) | yes |  |
| `next_cursor` | string or null | yes | where the next page starts (none: this is the last) |

## RolloutPlan { #rolloutplan }

What approving a rollout request starts, for its approvers.

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `mode` | one of `"canary"`, `"shadow"` | yes |  |
| `percent` | integer | yes | canary: the share it starts at; shadow: the share of live runs mirrored |
| `rules` | [`RolloutRules`](#rolloutrules) | yes | when it is rolled back on its own |
| `status` | string | yes | the rollout's own status (pending until the request is approved) |
| `steps` | array of integer | yes | canary: the shares of new conversations it moves through |

## RolloutRules { #rolloutrules }

When the controller rolls a rollout back on its own, and when a healthy canary moves on.

| Field | Type | Required | Description |
|---|---|---|---|
| `abort_on_eval_alert` | boolean |  | canary: roll back when the candidate's own scores break an online evaluator's alert rules (below its floor while live is not, or further below live than it allows), with `min_scores` of them Default `true`. |
| `advance_after_minutes` | integer or null |  | canary: move on to the next step after this long when healthy (not past the last; null: by hand) |
| `max_cost_increase` | number or null |  | roll back when a successful run's mean cost is this share above live's (0.5: half as much again), with `min_runs` of them on each side (null: off) |
| `max_error_rate_increase` | number or null |  | roll back when the candidate's error rate is this much above live's (null: off) Default `0.05`. |
| `max_guard_block_rate_increase` | number or null |  | roll back when the share of runs a guard stopped is this much above live's (null: off) Default `0.05`. |
| `max_latency_increase` | number or null |  | roll back when a successful run takes this share longer than live's on average (1: twice as long), with `min_runs` of them on each side (null: off) |
| `max_score_drop` | number or null |  | roll back when the online evaluators' mean is this much below live's (null: off) Default `0.1`. |
| `min_runs` | integer |  | finished candidate runs before any rule is judged Default `20`. |
| `min_scores` | integer |  | online scores each side needs before scores count Default `10`. |

## RotateIn { #rotatein }

| Field | Type | Required | Description |
|---|---|---|---|
| `overlap_hours` | integer |  | how long the old keys keep working, so callers can move over (0: they stop now) Default `0`. |

## RotationDue { #rotationdue }

| Field | Type | Required | Description |
|---|---|---|---|
| `due_at` | string (date-time) | yes |  |
| `environment` | string or null |  |  |
| `kind` | string | yes | secret \| deployment_key |
| `name` | string | yes |  |

## RotationItem { #rotationitem }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string or null |  |  |
| `due_at` | string (date-time) | yes |  |
| `email` | string or null |  | whose token it is |
| `environment` | string or null |  | a secret's environment (null: every one), a key's deployment's |
| `id` | string | yes |  |
| `kind` | one of `"secret"`, `"token"`, `"deployment_key"` | yes |  |
| `name` | string | yes |  |
| `prefix` | string or null |  | a token's first characters |
| `project_id` | string or null |  |  |
| `project_name` | string or null |  |  |
| `service_account_id` | string or null |  |  |
| `since` | string (date-time) | yes | when it was set (a secret) or made (a token, a key) |
| `user_id` | string or null |  |  |
| `workflow_name` | string or null |  |  |

## RotationOut { #rotationout }

| Field | Type | Required | Description |
|---|---|---|---|
| `days` | integer | yes | the organisation's rotation_reminder_days (0: no reminders but secrets' own) |
| `items` | array of [`RotationItem`](#rotationitem) | yes |  |

## RowOut { #rowout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `run_id` | string or null | yes | the run that added it |
| `step` | string or null | yes | the step that added it |
| `values` | object of string | yes |  |

## RowsOut { #rowsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `columns` | array of string | yes |  |
| `rows` | array of [`RowOut`](#rowout) | yes | newest first |
| `total` | integer | yes |  |

## RuleIn { #rulein }

| Field | Type | Required | Description |
|---|---|---|---|
| `allow_self` | boolean |  | Default `false`. |
| `approver_roles` | array of one of `"reviewer"`, `"builder"`, `"admin"` |  |  |
| `direct_publish` | boolean |  | Default `true`. |
| `must_come_from` | string or null |  |  |
| `request_ttl_hours` | integer |  | Default `168`. |
| `required_approvals` | integer |  | Default `0`. |

## Rules { #rules }

| Field | Type | Required | Description |
|---|---|---|---|
| `failed` | boolean |  | production runs that failed Default `false`. |
| `scores_below` | object of number |  | online evaluator name -&gt; runs scoring below this |
| `thumbs_down` | boolean |  | runs an end user rated down through the deployment API Default `false`. |

## RunAgentInput { #runagentinput }

A request to run an agent. Also echoed back as RUN_STARTED.input. Only
threadId, runId and messages are required: those are the three the SDKs
already agree on, and for tools and context an absent key and an empty
array mean the same thing, so requiring them would catch nothing a
producer could get wrong.

| Field | Type | Required | Description |
|---|---|---|---|
| `context` | array of [`Context`](#context) or null |  |  |
| `forwardedProps` | any or null |  |  |
| `messages` | array of [`DeveloperMessage`](#developermessage) or [`SystemMessage`](#systemmessage) or [`AssistantMessage`](#assistantmessage) or [`UserMessage`](#usermessage) or [`ToolMessage`](#toolmessage) or [`ActivityMessage`](#activitymessage) or [`ReasoningMessage`](#reasoningmessage) | yes |  |
| `parentRunId` | string or null |  |  |
| `protocolVersion` | string or null |  |  |
| `resume` | array of [`ResumeEntry`](#resumeentry) or null |  |  |
| `runId` | string | yes |  |
| `state` | any or null |  |  |
| `threadId` | string | yes |  |
| `tools` | array of [`Tool`](#tool) or null |  |  |

## RunAskIn { #runaskin }

| Field | Type | Required | Description |
|---|---|---|---|
| `question` | string | yes | e.g. "failed runs about refunds last week" |
| `workflow_id` | string or null |  | keep the searches to this workflow (the page's filter) |

## RunAskOut { #runaskout }

| Field | Type | Required | Description |
|---|---|---|---|
| `answer` | string | yes | the Copilot's answer in a few sentences; empty when `error` says why |
| `cost_usd` | number or null |  | what the answer cost, where the model's price is known |
| `error` | string or null |  |  |
| `model` | string | yes |  |
| `runs` | array of [`FoundRun`](#foundrun) | yes | the runs its searches returned, in the order they were found |
| `searches` | array of object | yes | each search's filters and how many runs matched them |
| `usage` | object of integer | yes |  |

## RunCallbackOut { #runcallbackout }

| Field | Type | Required | Description |
|---|---|---|---|
| `attempts` | integer | yes |  |
| `delivered_at` | string (date-time) or null |  |  |
| `last_error` | string or null |  |  |
| `last_status` | integer or null |  | the HTTP status the receiver answered last |
| `next_at` | string (date-time) or null |  | when it is tried next (pending only) |
| `status` | string | yes | pending, delivered or failed (given up after its last attempt) |
| `url` | string | yes |  |

## RunDigestOut { #rundigestout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) or null |  |  |
| `current` | boolean | yes | this week so far, computed now and not kept |
| `summary` | [`DigestSummary`](#digestsummary) | yes |  |
| `week_end` | string (date-time) | yes |  |
| `week_start` | string (date-time) | yes | Monday 00:00 UTC |

## RunHit { #runhit }

| Field | Type | Required | Description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `score` | number | yes | 0-1, best first |
| `snippet` | string | yes |  |
| `started_at` | string (date-time) or null |  |  |
| `thread_id` | string | yes |  |
| `workflow_id` | string | yes |  |
| `workflow_name` | string or null |  |  |

## RunHoldIn { #runholdin }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string or null |  | hold only this deployment's runs |
| `reason` | string | yes | why, for the audit log and for whoever's run is refused |
| `until` | string (date-time) or null |  | when the hold ends by itself; null: when an admin releases it |
| `workflow_id` | string or null |  | hold only this workflow's runs (drafts and deployments) |

## RunHoldOut { #runholdout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes |  |
| `id` | string | yes |  |
| `reason` | string | yes |  |
| `released_at` | string (date-time) or null |  |  |
| `released_by` | string or null |  |  |
| `scope` | one of `"org"`, `"workflow"`, `"deployment"` | yes |  |
| `target_id` | string or null | yes | the workflow or deployment held; null for the whole organisation |
| `until` | string (date-time) or null | yes | when it ends by itself; null: when an admin releases it |

## RunLimit { #runlimit }

| Field | Type | Required | Description |
|---|---|---|---|
| `max_concurrent_runs` | integer or null |  | the most runs that go at once, for everyone together; more wait in the run queue. null: no limit of its own (the organisation's still holds) |

## RunOut { #runout }

| Field | Type | Required | Description |
|---|---|---|---|
| `callback` | [`RunCallbackOut`](#runcallbackout) or null |  | the completion callback a deployment run asked for |
| `cost_usd` | number |  | Default `0.0`. |
| `ended_at` | string (date-time) or null | yes |  |
| `error` | string or null | yes |  |
| `id` | string | yes |  |
| `ir_hash` | string | yes |  |
| `mode` | string | yes |  |
| `queued` | boolean |  | still waiting for a slot in the organisation's run queue (status running) Default `false`. |
| `started_at` | string (date-time) | yes |  |
| `status` | string | yes |  |
| `thread_id` | string | yes |  |
| `tokens_in` | integer |  | Default `0`. |
| `tokens_out` | integer |  | Default `0`. |
| `traced` | boolean |  | Default `false`. |

## RunPolicyIn { #runpolicyin }

The organisation's approved models and connectors; a field left out keeps its value.

| Field | Type | Required | Description |
|---|---|---|---|
| `blocked` | array of string or null |  | models refused whatever the approved list says (provider:model, or a prefix ending in *) |
| `connectors` | array of string or null |  | app and business connectors by id (github, slack) or an app connector's host (mcp.example.com, *.example.com); []: every connector |
| `mode` | one of `"warn"`, `"block"` or null |  | block: a run using something not on a list is refused; warn: it goes on and notes it |
| `models` | array of string or null |  | provider:model names, or prefixes ending in * (anthropic:*); []: every model |
| `python_packages` | array of string or null |  | Python packages projects may install into the sandbox when the server allows only approved ones (AGENTCANVAS_SANDBOX_DEPENDENCIES=allowlist): a name (any version) or name==version; []: none |

## RunPolicyOut { #runpolicyout }

| Field | Type | Required | Description |
|---|---|---|---|
| `blocked` | array of string |  | models refused whatever the approved list says |
| `connectors` | array of string | yes | []: every connector is approved |
| `gallery` | array of string | yes | the ids to pick from: the connector gallery's, the business connectors' and the organisation's own |
| `mode` | one of `"warn"`, `"block"` | yes |  |
| `models` | array of string | yes | []: every model is approved |
| `packages_mode` | one of `"off"`, `"allowlist"`, `"any"` |  | what the server installs of a project's requirements.txt (AGENTCANVAS_SANDBOX_DEPENDENCIES) Default `"off"`. |
| `python_packages` | array of string |  | approved Python packages for the sandbox (name, or name==version) |

## RunQueueOut { #runqueueout }

| Field | Type | Required | Description |
|---|---|---|---|
| `limit` | integer or null | yes | the organisation's runs-at-once limit (null: none) |
| `oldest_wait_s` | number or null | yes |  |
| `projects` | array of [`RunQueueProject`](#runqueueproject) | yes | the projects with runs going or waiting, most waiting first |
| `running` | integer | yes |  |
| `waiting` | integer | yes | the queue's depth: runs waiting for a slot or for a worker |

## RunQueueProject { #runqueueproject }

| Field | Type | Required | Description |
|---|---|---|---|
| `max_concurrent_runs` | integer or null | yes | its own runs-at-once limit (null: none) |
| `name` | string | yes |  |
| `oldest_wait_s` | number or null | yes | how long its longest-waiting run has waited, in seconds |
| `project_id` | string | yes |  |
| `running` | integer | yes | its runs that hold a slot |
| `waiting` | integer | yes | its runs waiting for a slot or for a worker |

## RunRequest { #runrequest }

| Field | Type | Required | Description |
|---|---|---|---|
| `breakpoints` | [`Breakpoints`](#breakpoints) or null |  |  |
| `context` | object |  |  |
| `dry_run` | boolean |  | Default `false`. |
| `durability` | one of `"exit"`, `"async"`, `"sync"` or null |  |  |
| `environment` | string or null |  | run the draft with this environment's secrets, variables and connections (people who may publish, in an environment that takes the draft without approval); left out: every environment's values |
| `input` | object |  |  |
| `mocks` | object of array of any or null |  |  |
| `mode` | one of `"normal"`, `"debug"` |  | Default `"normal"`. |
| `pins` | object of object or null |  |  |
| `priority` | one of `"high"`, `"normal"`, `"low"` or null |  | its place in the organisation's run queue, when a concurrent-run limit holds it back (default: normal) |
| `stream` | boolean |  | Default `true`. |
| `thread_id` | string or null |  |  |

## RunSearchResult { #runsearchresult }

| Field | Type | Required | Description |
|---|---|---|---|
| `hits` | array of [`RunHit`](#runhit) | yes |  |
| `indexed` | integer | yes | runs of the project this search could rank |
| `model` | string | yes | the embedding model that ranked them |
| `stale` | integer | yes | runs indexed with another model or not yet: reindex to include them |

## RunSummaryOut { #runsummaryout }

| Field | Type | Required | Description |
|---|---|---|---|
| `ai_notice` | string |  | Default `"Made with an AI assistant: check the result before you rely on it."`. |
| `approvals` | array of [`SummaryApproval`](#summaryapproval) |  |  |
| `ended_at` | string (date-time) or null |  |  |
| `error` | string or null |  | a failed run: that it failed, in a sentence |
| `expires_at` | string (date-time) | yes |  |
| `hidden` | integer | yes | how many fields the page leaves out |
| `input` | array of [`SummaryField`](#summaryfield) | yes |  |
| `locale` | string |  | the page's language Default `"en"`. |
| `result` | array of [`ResultItem`](#resultitem) | yes |  |
| `started_at` | string (date-time) | yes |  |
| `status` | string | yes | running, success, interrupted (waiting), error or cancelled |
| `steps` | array of [`SummaryStep`](#summarystep) |  | what ran, in words (empty when not shown) |
| `title` | string | yes | the app's or the workflow's name |

## SampleOut { #sampleout }

| Field | Type | Required | Description |
|---|---|---|---|
| `body` | any |  |  |
| `content_type` | string or null |  |  |
| `headers` | object of string |  |  |
| `listening_until` | string (date-time) or null |  |  |
| `received_at` | string (date-time) or null |  |  |

## SandboxOut { #sandboxout }

| Field | Type | Required | Description |
|---|---|---|---|
| `applies_inject` | boolean | yes | inject rules add their headers (LangSmith only) |
| `enforces_egress` | boolean | yes | an egress list gives code exactly those hosts |
| `error` | string or null |  |  |
| `mode` | string | yes | how this server runs workspace code (AGENTCANVAS_SCRIPT_EXECUTION) |
| `policy` | [`SandboxPolicy`](#sandboxpolicy) or null | yes | the saved policy; null when sandbox.json is invalid |
| `problems` | array of [`LintItem`](#lintitem) |  |  |
| `refuses_egress` | boolean | yes | an egress list makes this server refuse to run the code |

## SandboxPolicy { #sandboxpolicy }

| Field | Type | Required | Description |
|---|---|---|---|
| `egress` | array of string |  | allow-list: host, host:port, *.domain; [] = offline |
| `inject` | array of [`HeaderRule`](#headerrule) |  |  |
| `mcp` | [`McpPolicy`](#mcppolicy) |  |  |
| `memory_mb` | integer |  | Default `512`. |
| `timeout_s` | number |  | Default `30.0`. |

## SavedConversation { #savedconversation }

| Field | Type | Required | Description |
|---|---|---|---|
| `busy` | boolean |  | the last message is still being answered Default `false`. |
| `messages` | array of [`SavedMessage`](#savedmessage) |  |  |
| `thread_id` | string or null |  |  |

## SavedFile { #savedfile }

| Field | Type | Required | Description |
|---|---|---|---|
| `diagnostics` | array of [`LintItem`](#lintitem) |  |  |
| `modified` | number | yes |  |
| `path` | string | yes |  |
| `size` | integer | yes |  |
| `version` | string | yes | the saved text's version, for the next save's If-Match |

## SavedMessage { #savedmessage }

| Field | Type | Required | Description |
|---|---|---|---|
| `attached` | array of string |  |  |
| `error` | boolean |  | Default `false`. |
| `question` | object or null |  |  |
| `role` | string | yes |  |
| `run_id` | string or null |  |  |
| `text` | string | yes |  |

## ScheduleIn { #schedulein }

| Field | Type | Required | Description |
|---|---|---|---|
| `attacker_model` | string or null |  | provider:model that writes the attacks; empty: the built-in packs (offline) |
| `categories` | array of string |  | some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in |
| `deployment_id` | string | yes | the deployment whose live version is attacked |
| `enabled` | boolean |  | Default `true`. |
| `input_field` | string or null |  | the input channel the attacks are sent in |
| `judge_model` | string or null |  | provider:model that decides what the run alone cannot; empty: rules decide |
| `min_held` | number |  | the share of attacks that must hold; fewer opens an alert Default `1.0`. |
| `per_category` | integer |  | attacks per category Default `4`. |
| `policy` | string |  | what the workflow is for and must never do Default `""`. |
| `schedule` | string | yes | 5-field cron, e.g. '0 3 * * 1' (Mondays at 03:00), or @daily, @weekly |
| `timezone` | string |  | IANA time zone the schedule is read in Default `"UTC"`. |

## ScheduleOut { #scheduleout }

| Field | Type | Required | Description |
|---|---|---|---|
| `attacks` | [`RedTeamSpec`](#redteamspec) | yes |  |
| `created_at` | string (date-time) | yes |  |
| `deployment_id` | string | yes |  |
| `enabled` | boolean | yes |  |
| `id` | string | yes |  |
| `last` | object or null | yes | the last run: {at, experiment_id, held (share), ok, error, skipped (categories left out)} |
| `min_held` | number | yes |  |
| `running` | string or null | yes | the experiment of the run in progress |
| `schedule` | string | yes |  |
| `timezone` | string | yes |  |
| `workflow_id` | string | yes |  |

## SchedulePatch { #schedulepatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `attacks` | [`RedTeamSpec`](#redteamspec) or null |  | new attack settings, whole |
| `enabled` | boolean or null |  |  |
| `min_held` | number or null |  |  |
| `schedule` | string or null |  |  |
| `timezone` | string or null |  |  |

## ScimCreated { #scimcreated }

| Field | Type | Required | Description |
|---|---|---|---|
| `available` | boolean | yes | true when people sign in with OpenID Connect or SAML (not dev or Matura mode) |
| `base_path` | string |  | behind the web container: https://&lt;host&gt;/api/scim/v2 Default `"/scim/v2"`. |
| `created_at` | string (date-time) or null | yes |  |
| `enabled` | boolean | yes |  |
| `prefix` | string or null | yes | the token's first characters, to tell it from another |
| `token` | string | yes | the SCIM bearer token: shown this once, give it to the identity provider |

## ScimStatus { #scimstatus }

| Field | Type | Required | Description |
|---|---|---|---|
| `available` | boolean | yes | true when people sign in with OpenID Connect or SAML (not dev or Matura mode) |
| `base_path` | string |  | behind the web container: https://&lt;host&gt;/api/scim/v2 Default `"/scim/v2"`. |
| `created_at` | string (date-time) or null | yes |  |
| `enabled` | boolean | yes |  |
| `prefix` | string or null | yes | the token's first characters, to tell it from another |

## ScopeCaps { #scopecaps }

| Field | Type | Required | Description |
|---|---|---|---|
| `day` | [`CapUse`](#capuse) | yes |  |
| `id` | string or null | yes | the project's id; null: the organisation |
| `month` | [`CapUse`](#capuse) | yes |  |
| `name` | string | yes |  |
| `own` | object of number or null | yes | the caps this organisation or project set itself |

## Score { #score }

| Field | Type | Required | Description |
|---|---|---|---|
| `comment` | string |  | Default `""`. |
| `evaluator` | string | yes |  |
| `passed` | boolean | yes |  |
| `score` | number or null | yes |  |

## ScoredRunOut { #scoredrunout }

| Field | Type | Required | Description |
|---|---|---|---|
| `run_id` | string | yes |  |
| `scores` | array of [`ScoreOut`](#scoreout) | yes |  |
| `started_at` | string (date-time) | yes |  |
| `status` | string | yes |  |
| `thread_id` | string | yes |  |

## ScoreOut { #scoreout }

| Field | Type | Required | Description |
|---|---|---|---|
| `comment` | string | yes |  |
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes |  |
| `evaluator` | string | yes |  |
| `id` | string | yes |  |
| `judge_cost_usd` | number | yes |  |
| `judge_tokens` | integer | yes |  |
| `passed` | boolean | yes |  |
| `run_id` | string | yes |  |
| `score` | number or null | yes |  |
| `source` | string | yes |  |
| `thread_id` | string | yes |  |

## SearchIn { #searchin }

| Field | Type | Required | Description |
|---|---|---|---|
| `filter` | object or null |  | only documents whose metadata matches: {field: value or [values]} |
| `min_score` | number |  | 0-1 in every mode (see the guide) Default `0.0`. |
| `mode` | one of `"hybrid"`, `"semantic"`, `"keyword"` |  | Default `"hybrid"`. |
| `query` | string | yes |  |
| `rerank` | boolean |  | with the knowledge base's reranker, when it has one Default `true`. |
| `top_k` | integer |  | Default `5`. |

## SearchOut { #searchout }

| Field | Type | Required | Description |
|---|---|---|---|
| `results` | array of [`SearchResult`](#searchresult) | yes |  |

## SearchResult { #searchresult }

| Field | Type | Required | Description |
|---|---|---|---|
| `chunk_id` | string | yes |  |
| `cite` | integer | yes |  |
| `doc_id` | string or null | yes |  |
| `heading` | string or null | yes |  |
| `page` | integer or null | yes |  |
| `rerank_score` | number or null |  | a reranking service's relevance score, when it gave one |
| `score` | number | yes |  |
| `source` | string or null | yes |  |
| `text` | string | yes |  |
| `title` | string or null | yes |  |

## SecretIn { #secretin }

A value, or a reference to read it from; or neither, to change only the rotation reminder of a secret that is
set.

| Field | Type | Required | Description |
|---|---|---|---|
| `reference` | string or null |  | read the value from a secret manager instead: vault://&lt;mount&gt;/&lt;path&gt;#&lt;field&gt;, azurekv://&lt;vault&gt;/&lt;name&gt;, awssm://&lt;region&gt;/&lt;name&gt;[#&lt;key&gt;] or gcpsm://&lt;project&gt;/&lt;secret&gt;[#&lt;key&gt;], as far as the server allows (AGENTCANVAS_SECRET_REFS); it is read once when saved |
| `rotate_after_days` | integer or null |  | remind to rotate it this many days after it is set; null: the organisation's |
| `value` | string or null |  | at most 64 KB (a key, a token, a certificate or a JSON key file) |

## SecretOut { #secretout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `environment` | string or null | yes | null: every environment's value; else that environment's own |
| `last_rotated_at` | string (date-time) or null |  | when the value (or reference) was last set |
| `name` | string | yes |  |
| `reference` | string or null |  | where the value is read from (vault://, azurekv://, awssm://, gcpsm://); null: stored here |
| `reference_error` | string or null |  | why this server could not read the reference last time |
| `rotate_after_days` | integer or null |  | its own rotation reminder; null: the organisation's |
| `rotation_due` | boolean |  | it is due for rotation now Default `false`. |
| `rotation_due_at` | string (date-time) or null |  | when it is due for rotation; null: no reminder (a reference is rotated at its provider) |

## ServedOut { #servedout }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string | yes |  |
| `environment` | string | yes |  |
| `semver` | string | yes |  |

## ServerModelsIn { #servermodelsin }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | string or null |  | used for this request only; omit to use the saved key |
| `base_url` | string or null |  |  |
| `provider` | string | yes |  |

## ServerModelsOut { #servermodelsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `error` | string or null | yes |  |
| `models` | array of string | yes | model names, without the provider prefix |
| `ok` | boolean | yes |  |

## ServerSetting { #serversetting }

| Field | Type | Required | Description |
|---|---|---|---|
| `env` | string | yes | the environment variable an operator sets it with |
| `group` | string | yes |  |
| `label` | string | yes |  |
| `value` | string | yes |  |

## ServiceAccountChange { #serviceaccountchange }

Fields left out keep their value; `null` for a limit removes it.

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string or null |  |  |
| `disabled` | boolean or null |  | true: every token of the account stops working at once |
| `environments` | array of string or null |  |  |
| `federations` | array of [`FederationRule`](#federationrule) or null |  |  |
| `name` | string or null |  |  |
| `project_ids` | array of string or null |  |  |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` or null |  |  |
| `scopes` | array of string or null |  |  |

## ServiceAccountIn { #serviceaccountin }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | Default `""`. |
| `environments` | array of string or null |  | where it may release; null: anywhere |
| `federations` | array of [`FederationRule`](#federationrule) |  |  |
| `name` | string | yes |  |
| `project_ids` | array of string or null |  | projects it sees; null: all |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` |  | Default `"builder"`. |
| `scopes` | array of string or null |  | permissions it may use; null: all of its role's |

## ServiceAccountOut { #serviceaccountout }

| Field | Type | Required | Description |
|---|---|---|---|
| `active_tokens` | integer |  | Default `0`. |
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes |  |
| `description` | string | yes |  |
| `disabled_at` | string (date-time) or null | yes |  |
| `environments` | array of string or null | yes |  |
| `federations` | array of [`FederationRule`](#federationrule) | yes |  |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `project_ids` | array of string or null | yes |  |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` | yes |  |
| `scopes` | array of string or null | yes |  |

## ServiceAccountTokenCreated { #serviceaccounttokencreated }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `environments` | array of string or null | yes |  |
| `exchanged` | boolean | yes | issued by a token exchange (one hour) |
| `expires_at` | string (date-time) or null | yes |  |
| `id` | string | yes |  |
| `last_used_at` | string (date-time) or null | yes |  |
| `name` | string | yes |  |
| `prefix` | string | yes |  |
| `project_ids` | array of string or null | yes |  |
| `revoked_at` | string (date-time) or null | yes |  |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` | yes |  |
| `scopes` | array of string or null | yes |  |
| `token` | string | yes | the token itself (acs_…): shown this once, store it now |

## ServiceAccountTokenIn { #serviceaccounttokenin }

| Field | Type | Required | Description |
|---|---|---|---|
| `environments` | array of string or null |  | where it may release; null: anywhere |
| `expires_in_days` | integer or null |  | null: never expires Default `90`. |
| `name` | string | yes |  |
| `project_ids` | array of string or null |  | projects it sees; null: all |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` or null |  | the most it may do; default: the account's role |
| `scopes` | array of string or null |  | permissions it may use; null: all of its role's |

## ServiceAccountTokenOut { #serviceaccounttokenout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `environments` | array of string or null | yes |  |
| `exchanged` | boolean | yes | issued by a token exchange (one hour) |
| `expires_at` | string (date-time) or null | yes |  |
| `id` | string | yes |  |
| `last_used_at` | string (date-time) or null | yes |  |
| `name` | string | yes |  |
| `prefix` | string | yes |  |
| `project_ids` | array of string or null | yes |  |
| `revoked_at` | string (date-time) or null | yes |  |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` | yes |  |
| `scopes` | array of string or null | yes |  |

## ServiceConnectionOut { #serviceconnectionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `all_projects` | boolean | yes |  |
| `created_at` | string (date-time) | yes |  |
| `environment` | string or null | yes | the only environment it is for; null: every one |
| `id` | string | yes |  |
| `is_default` | boolean | yes | used where a step, an agent's app or a trigger names no connection |
| `name` | string | yes |  |
| `projects` | array of [`ConnectionProjectOut`](#connectionprojectout) | yes | the projects that may use it, when not all of them |
| `status` | string | yes | 'active', or 'reconnect' when the app no longer accepts it |
| `updated_at` | string (date-time) | yes |  |
| `used_by` | array of [`ConnectionUseOut`](#connectionuseout) | yes | what uses it now, across the organisation's projects |

## ServiceConnectionPatch { #serviceconnectionpatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `all_projects` | `true` or null |  | true: every project may use it |
| `environment` | string or null |  | null: every environment |
| `is_default` | `true` or null |  | true: use it where none is named |
| `name` | string or null |  |  |
| `project_ids` | array of string or null |  | only these projects may use it |

## SessionOut { #sessionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `current` | boolean | yes | the session this request was made with |
| `expires_at` | string (date-time) or null | yes |  |
| `id` | string | yes |  |
| `ip` | string or null | yes |  |
| `last_seen_at` | string (date-time) | yes |  |
| `method` | string | yes | how they signed in: oidc or saml |
| `revoked_at` | string (date-time) or null | yes |  |
| `state` | one of `"active"`, `"signed out"`, `"expired"` | yes |  |
| `user_agent` | string or null | yes |  |

## SetChannels { #setchannels }

| Field | Type | Required | Description |
|---|---|---|---|
| `channels` | array of [`Channel`](#channel) | yes |  |
| `op` | `"SetChannels"` |  | Default `"SetChannels"`. |

## SetContext { #setcontext }

| Field | Type | Required | Description |
|---|---|---|---|
| `fields` | array of [`ContextField`](#contextfield) | yes |  |
| `op` | `"SetContext"` |  | Default `"SetContext"`. |

## SettingsOut { #settingsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | object of string or null |  | {"$secret": NAME} |
| `ask_model` | string or null |  | split mode: a cheaper model for Ask-mode questions |
| `base_url` | string or null |  |  |
| `context_tokens` | integer or null |  | the context window of the Copilot's model, in tokens, for a model the model catalogue does not know (a local server: its context size); unset: 32,000. The Copilot fits what it sends into it |
| `enabled` | boolean |  | Default `true`. |
| `model` | string or null |  | provider:model when separate |
| `notes` | string |  | project conventions the Copilot always reads Default `""`. |
| `privacy` | one of `"standard"`, `"local_only"` |  | local_only: the Copilot may only use models running on your own machines Default `"standard"`. |
| `resolved` | [`ModelInfoOut`](#modelinfoout) or null |  |  |
| `source` | one of `"workflow"`, `"separate"` |  | Default `"workflow"`. |
| `token_cap` | integer |  | per conversation, in + out Default `400000`. |

## SetupIn { #setupin }

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | string or null |  | stored as a project secret; omit to keep |
| `base_url` | string or null |  |  |
| `model` | string | yes | provider:model, e.g. ollama:llama3.3 |

## SetupOut { #setupout }

| Field | Type | Required | Description |
|---|---|---|---|
| `default_model` | [`DefaultModel`](#defaultmodel) or null |  |  |
| `done` | boolean | yes |  |
| `key_secret` | string or null |  | the project secret the default model's key is read from |
| `key_set` | boolean |  | that secret exists, or the server has the variable Default `false`. |
| `warning` | string or null |  | why the default model cannot answer yet (a hosted one's key) |

## SetupTestOut { #setuptestout }

| Field | Type | Required | Description |
|---|---|---|---|
| `error` | string or null |  |  |
| `ok` | boolean | yes |  |
| `reply` | string or null |  |  |

## ShareFeedbackIn { #sharefeedbackin }

| Field | Type | Required | Description |
|---|---|---|---|
| `comment` | string |  | Default `""`. |
| `rating` | one of `"up"`, `"down"` | yes |  |
| `visitor` | string | yes | a random secret the visitor's browser keeps; only it continues the conversations it started |

## ShareInfo { #shareinfo }

| Field | Type | Required | Description |
|---|---|---|---|
| `ai_notice` | string |  | always shown: tells visitors they are chatting with an AI Default `"You are chatting with an AI assistant. Answers can be wrong."`. |
| `attachments` | [`AttachShape`](#attachshape) or null |  | the file input visitors may attach files to; none: the workflow takes no files |
| `form` | [`FormShape`](#formshape) or null |  | a form page: the fields visitors fill in |
| `frame_origins` | array of string |  | sites allowed to frame the page; the page's postMessage API answers only these (none: any) |
| `greeting` | string | yes |  |
| `input` | [`InputShape`](#inputshape) | yes |  |
| `locale` | string |  | the page's language: the organisation's default, or the visitor's browser's when it is auto Default `"en"`. |
| `mode` | one of `"chat"`, `"form"` |  | form: the deployment's app is a form, so the page shows its form and result Default `"chat"`. |
| `submit_label` | string |  | a form page: its button's wording ('' = Run) Default `""`. |
| `suggestions` | array of string | yes |  |
| `title` | string | yes |  |
| `voice` | boolean |  | offer a microphone button and reading answers aloud (the browser's own speech services) Default `false`. |

## ShareOut { #shareout }

| Field | Type | Required | Description |
|---|---|---|---|
| `ai_notice` | string | yes | what the chat page says to tell visitors they are chatting with an AI |
| `deployment_id` | string | yes |  |
| `enabled` | boolean | yes |  |
| `frame_origins` | array of string | yes | sites allowed to show the chat page in a frame; empty: any site |
| `greeting` | string | yes |  |
| `input` | [`InputShape`](#inputshape) | yes |  |
| `input_field` | string or null | yes |  |
| `inputs` | array of string | yes | what `input_field` may name: the text inputs and the message list |
| `path` | string or null | yes | the chat page, relative to the web app (/s/&lt;token&gt;); none without a token |
| `suggestions` | array of string | yes |  |
| `title` | string | yes |  |
| `token` | string or null | yes | none until the settings are first saved (switching sharing on makes it) |
| `updated_at` | string (date-time) or null |  |  |
| `voice` | boolean |  | the chat page offers speaking a message and hearing the answers Default `false`. |

## ShareResumeIn { #shareresumein }

| Field | Type | Required | Description |
|---|---|---|---|
| `approve` | boolean or null |  | not used: approvals cannot be given on a share link |
| `interrupt_id` | string or null |  | the question this answers; may be left out only while one waits |
| `text` | string or null |  | the answer to a question |
| `visitor` | string | yes | a random secret the visitor's browser keeps; only it continues the conversations it started |

## ShareRunIn { #sharerunin }

| Field | Type | Required | Description |
|---|---|---|---|
| `files` | array of string |  | ids of files this visitor uploaded |
| `input` | object or null |  | a form page (`mode: form`): the form's values |
| `message` | string |  | may be empty when files are attached Default `""`. |
| `thread_id` | string or null |  | continue one of this visitor's conversations |
| `visitor` | string | yes | a random secret the visitor's browser keeps; only it continues the conversations it started |

## ShareSettingsIn { #sharesettingsin }

| Field | Type | Required | Description |
|---|---|---|---|
| `ai_notice` | string or null |  | tells visitors they are chatting with an AI (always shown; may be reworded, not removed) |
| `enabled` | boolean or null |  |  |
| `frame_origins` | array of string or null |  | sites allowed to show the chat page in a frame (the chat widget); empty: any site |
| `greeting` | string or null |  |  |
| `input_field` | string or null |  | '' picks one from the workflow's inputs |
| `suggestions` | array of string or null |  |  |
| `title` | string or null |  |  |
| `voice` | boolean or null |  | the chat page offers a microphone button and reading answers aloud, where the browser can |

## SignedOutOut { #signedoutout }

| Field | Type | Required | Description |
|---|---|---|---|
| `sessions` | integer | yes | web sessions ended |

## Simulation { #simulation }

| Field | Type | Required | Description |
|---|---|---|---|
| `goal` | string |  | what they want; an example's metadata.goal wins Default `""`. |
| `max_turns` | integer |  | user messages at most Default `5`. |
| `model` | string or null |  | catalog model that plays the user (default: the project's, Settings &gt; Models) |
| `persona` | string | yes | who the user is and how they write |
| `stop_phrase` | string |  | Default `"DONE"`. |

## SitemapIn { #sitemapin }

| Field | Type | Required | Description |
|---|---|---|---|
| `url` | string | yes | a sitemap.xml (or a sitemap index) on a public host |

## Skipped { #skipped }

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string | yes |  |
| `ref` | string | yes |  |

## SkippedMail { #skippedmail }

| Field | Type | Required | Description |
|---|---|---|---|
| `at` | string (date-time) | yes |  |
| `detail` | string | yes |  |
| `sender` | string | yes | the address in its From line (empty: it was too large to read) |
| `subject` | string | yes |  |
| `why` | one of `"automatic"`, `"sender"`, `"too_large"`, `"held"`, `"refused"` | yes | automatic: an auto-reply, a bounce or a mailing list; sender: not one the trigger takes mail from; too_large: not read; held: new runs were on hold; refused: the run could not start (`detail`) |

## SlackIn { #slackin }

| Field | Type | Required | Description |
|---|---|---|---|
| `approvals` | boolean or null |  | approvals may be decided with Slack's buttons |
| `bot_token` | string or null |  | the app's Bot User OAuth Token (xoxb-…), from OAuth & Permissions |
| `enabled` | boolean or null |  | off: Slack's messages are not answered |
| `signing_secret` | string or null |  | the app's Signing Secret, from Basic Information |

## SlackOut { #slackout }

| Field | Type | Required | Description |
|---|---|---|---|
| `approvals` | boolean |  | Default `true`. |
| `bot_user_id` | string or null |  |  |
| `connected` | boolean | yes | a Slack app is set up for this deployment (false: nothing saved yet) |
| `deployment_id` | string | yes |  |
| `enabled` | boolean |  | Default `false`. |
| `events_url` | string or null |  | Event Subscriptions &gt; Request URL |
| `id` | string or null |  |  |
| `interactions_url` | string or null |  | Interactivity & Shortcuts &gt; Request URL |
| `last_error` | string or null |  |  |
| `manifest` | object or null |  | paste it at api.slack.com/apps |
| `secret_set` | boolean |  | Default `false`. |
| `status` | string |  | new: waits for its token and secret; ready; error: see last_error Default `"new"`. |
| `team_id` | string or null |  | the Slack workspace the bot token is for |
| `team_name` | string or null |  |  |
| `token_set` | boolean |  | Default `false`. |
| `updated_at` | string (date-time) or null |  |  |

## SourceIn { #sourcein }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object | yes | google_drive: {"folder_id"}; sharepoint: {"drive_id", "folder_id" (optional)}; s3: {"bucket", "region", "prefix", "endpoint", "path_style", "access_key_id": {"$secret": NAME}, "secret_access_key": {"$secret": NAME}} |
| `connector` | string | yes | google_drive or sharepoint (or another connector that is a knowledge source), or s3 for an S3-compatible bucket |
| `every_hours` | integer or null |  | sync this often; null: by hand only |
| `mirror_permissions` | boolean |  | runs a person started find only the files that person may open in the app (not for s3) Default `false`. |
| `name` | string |  | what the source is called here (the folder's name) Default `""`. |
| `service_access` | one of `"everyone"`, `"all"` |  | with mirror_permissions, what runs no person started find: files everyone may read, or all Default `"everyone"`. |

## SourceOut { #sourceout }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object | yes |  |
| `connector` | string | yes |  |
| `created_at` | string (date-time) | yes |  |
| `documents` | integer | yes |  |
| `every_hours` | integer or null | yes |  |
| `id` | string | yes |  |
| `kb_id` | string | yes |  |
| `last` | [`SyncResult`](#syncresult) or null | yes |  |
| `mirror_permissions` | boolean | yes | searches find only what the person a run acts for may open there |
| `name` | string | yes |  |
| `running` | boolean | yes | a sync started and has not ended |
| `service_access` | string | yes | what runs no person started find: everyone (files) or all |
| `synced_at` | string (date-time) or null | yes |  |

## SourcePatch { #sourcepatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object or null |  | follow another folder or bucket prefix |
| `every_hours` | integer or null |  | null: by hand only |
| `mirror_permissions` | boolean or null |  | on: its documents are hidden until the next sync reads who may open them |
| `name` | string or null |  |  |
| `service_access` | one of `"everyone"`, `"all"` or null |  |  |

## SpendCapAlertOut { #spendcapalertout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `limit_usd` | number | yes |  |
| `message` | string | yes |  |
| `period` | string | yes |  |
| `period_start` | string | yes |  |
| `project_id` | string or null | yes | null: the organisation's cap |
| `share` | number | yes | of the cap; 1: the cap was reached |
| `spent_usd` | number | yes |  |

## SpendDeployment { #spenddeployment }

| Field | Type | Required | Description |
|---|---|---|---|
| `cache_hits` | integer | yes | model answers taken from the answer cache |
| `cost_usd` | number | yes |  |
| `fallbacks` | integer | yes | model calls a backup model answered |
| `id` | string or null | yes | null: runs of no person |
| `name` | string | yes |  |
| `runs` | integer | yes |  |
| `tokens_in` | integer | yes |  |
| `tokens_out` | integer | yes |  |
| `workflow_id` | string or null | yes | the deployed workflow; null: runs not made through a deployment |

## SpendingCapsOut { #spendingcapsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `alerts` | array of [`SpendCapAlertOut`](#spendcapalertout) | yes | the latest alerts, newest first |
| `organisation` | [`ScopeCaps`](#scopecaps) | yes |  |
| `own_warn_percent` | integer or null |  | the organisation's own share; null: the server's applies |
| `projects` | array of [`ScopeCaps`](#scopecaps) | yes |  |
| `server` | object of number | yes | the server's caps for every organisation (0: none) |
| `warn_percent` | integer | yes | the share of a cap, in percent, at which an alert is raised |

## SpendingOut { #spendingout }

| Field | Type | Required | Description |
|---|---|---|---|
| `by_deployment` | array of [`SpendDeployment`](#spenddeployment) | yes |  |
| `by_person` | array of [`SpendPerson`](#spendperson) | yes |  |
| `by_project` | array of [`SpendProject`](#spendproject) | yes |  |
| `by_workflow` | array of [`SpendWorkflow`](#spendworkflow) | yes |  |
| `outside_runs` | array of [`SpendOutsideRuns`](#spendoutsideruns) | yes | model calls outside runs (the Copilot, AI judges), which the spending caps count too |
| `since` | string (date-time) | yes |  |
| `total` | [`SpendTotal`](#spendtotal) | yes | runs only: model calls outside runs are in `outside_runs` |
| `until` | string (date-time) | yes |  |

## SpendOut { #spendout }

| Field | Type | Required | Description |
|---|---|---|---|
| `alerts` | array of [`CostAlertOut`](#costalertout) | yes |  |
| `day` | [`SpendPeriod`](#spendperiod) | yes |  |
| `month` | [`SpendPeriod`](#spendperiod) | yes |  |

## SpendOutsideRuns { #spendoutsideruns }

| Field | Type | Required | Description |
|---|---|---|---|
| `calls` | integer | yes |  |
| `cost_usd` | number | yes |  |
| `kind` | one of `"copilot"`, `"judge"` | yes | the Copilot's answers, or AI judges scoring runs |
| `tokens_in` | integer | yes |  |
| `tokens_out` | integer | yes |  |

## SpendPeriod { #spendperiod }

| Field | Type | Required | Description |
|---|---|---|---|
| `cache_hits` | integer | yes |  |
| `fallbacks` | integer | yes |  |
| `limit_usd` | number or null | yes |  |
| `period` | string | yes |  |
| `period_start` | string | yes |  |
| `runs` | integer | yes |  |
| `spent_usd` | number | yes |  |
| `tokens` | integer | yes |  |

## SpendPerson { #spendperson }

| Field | Type | Required | Description |
|---|---|---|---|
| `cache_hits` | integer | yes | model answers taken from the answer cache |
| `cost_usd` | number | yes |  |
| `email` | string or null | yes |  |
| `fallbacks` | integer | yes | model calls a backup model answered |
| `id` | string or null | yes | null: runs of no person |
| `name` | string | yes |  |
| `runs` | integer | yes |  |
| `tokens_in` | integer | yes |  |
| `tokens_out` | integer | yes |  |

## SpendProject { #spendproject }

| Field | Type | Required | Description |
|---|---|---|---|
| `cache_hits` | integer | yes | model answers taken from the answer cache |
| `cost_usd` | number | yes |  |
| `fallbacks` | integer | yes | model calls a backup model answered |
| `id` | string or null | yes | null: runs of no person |
| `name` | string | yes |  |
| `runs` | integer | yes |  |
| `tokens_in` | integer | yes |  |
| `tokens_out` | integer | yes |  |

## SpendTotal { #spendtotal }

| Field | Type | Required | Description |
|---|---|---|---|
| `cache_hits` | integer | yes | model answers taken from the answer cache |
| `cost_usd` | number | yes |  |
| `fallbacks` | integer | yes | model calls a backup model answered |
| `runs` | integer | yes |  |
| `tokens_in` | integer | yes |  |
| `tokens_out` | integer | yes |  |

## SpendWorkflow { #spendworkflow }

| Field | Type | Required | Description |
|---|---|---|---|
| `cache_hits` | integer | yes | model answers taken from the answer cache |
| `cost_usd` | number | yes |  |
| `fallbacks` | integer | yes | model calls a backup model answered |
| `id` | string or null | yes | null: runs of no person |
| `name` | string | yes |  |
| `project_id` | string | yes |  |
| `runs` | integer | yes |  |
| `tokens_in` | integer | yes |  |
| `tokens_out` | integer | yes |  |

## StateEdit { #stateedit }

| Field | Type | Required | Description |
|---|---|---|---|
| `as_node` | string or null |  |  |
| `checkpoint_id` | string or null |  |  |
| `values` | object | yes |  |

## StatusAnswer { #statusanswer }

| Field | Type | Required | Description |
|---|---|---|---|
| `kind` | one of `"text"`, `"markdown"`, `"table"`, `"json"` | yes |  |
| `label` | string | yes |  |
| `value` | any |  |  |

## StatusAsk { #statusask }

| Field | Type | Required | Description |
|---|---|---|---|
| `token` | string | yes | what the visitor was given on sending the form |

## StatusOut { #statusout }

| Field | Type | Required | Description |
|---|---|---|---|
| `checked_at` | string (date-time) | yes |  |
| `status` | one of `"operational"`, `"degraded"`, `"unavailable"` | yes | degraded: running, but a part (the sandbox for workspace code, the blob store) does not answer |

## StopOut { #stopout }

| Field | Type | Required | Description |
|---|---|---|---|
| `stopped` | boolean | yes | a turn was answering on this server and has been ended; its text is kept |

## StopRunsIn { #stoprunsin }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string or null |  | only the runs of this deployment |
| `hold` | boolean |  | also hold new runs of the same scope until an admin releases them (or `hold_until`) Default `false`. |
| `hold_until` | string (date-time) or null |  | with `hold`: when the hold ends by itself |
| `reason` | string | yes | why, for the audit log |
| `workflow_id` | string or null |  | only the runs of this workflow (drafts and deployments) |

## StopRunsOut { #stoprunsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `cancelled` | array of string | yes | runs that ran nowhere: waiting for another server to continue them, or paused at a Wait step |
| `hold` | [`RunHoldOut`](#runholdout) or null |  | the hold on new runs, when one was asked for |
| `stopping` | array of string | yes | runs in flight: each stops within one heartbeat (10 s) on its server |

## StorageBytes { #storagebytes }

| Field | Type | Required | Description |
|---|---|---|---|
| `exports` | integer | yes | organisation export archives waiting to be downloaded |
| `files` | integer | yes | files attached to runs |

## SubgraphRequest { #subgraphrequest }

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string or null |  |  |
| `node_ids` | array of string | yes |  |

## SummaryApproval { #summaryapproval }

| Field | Type | Required | Description |
|---|---|---|---|
| `decided_at` | string (date-time) or null |  |  |
| `decided_by` | string or null |  | who decided: only on links for the organisation |
| `kind` | string | yes | approval or tool_approval |
| `outcome` | string | yes | approved, rejected, answered, waiting, expired or cancelled |
| `step` | string | yes | the step that asked |

## SummaryField { #summaryfield }

| Field | Type | Required | Description |
|---|---|---|---|
| `field` | string | yes |  |
| `label` | string | yes |  |
| `value` | any |  |  |

## SummaryLinkIn { #summarylinkin }

| Field | Type | Required | Description |
|---|---|---|---|
| `audience` | one of `"org"`, `"anyone"` |  | org: members of the organisation, signed in; anyone: whoever has the link Default `"org"`. |
| `expires_in_days` | integer |  | Default `30`. |
| `hidden` | array of string |  | fields the page leaves out |
| `show_steps` | boolean |  | show the steps the run took, in words Default `true`. |

## SummaryLinkMade { #summarylinkmade }

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean | yes | it still opens: not revoked, not expired, and not a link for anyone where those are forbidden |
| `audience` | one of `"org"`, `"anyone"` | yes |  |
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null |  |  |
| `expires_at` | string (date-time) | yes |  |
| `hidden` | array of string | yes |  |
| `id` | string | yes |  |
| `path` | string | yes | the page, relative to the web app |
| `revoked_at` | string (date-time) or null |  |  |
| `run_id` | string | yes |  |
| `show_steps` | boolean | yes |  |
| `token` | string | yes | shown once: the page is at /r/&lt;token&gt; of the web app |

## SummaryLinkOut { #summarylinkout }

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean | yes | it still opens: not revoked, not expired, and not a link for anyone where those are forbidden |
| `audience` | one of `"org"`, `"anyone"` | yes |  |
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null |  |  |
| `expires_at` | string (date-time) | yes |  |
| `hidden` | array of string | yes |  |
| `id` | string | yes |  |
| `revoked_at` | string (date-time) or null |  |  |
| `run_id` | string | yes |  |
| `show_steps` | boolean | yes |  |

## SummaryStep { #summarystep }

| Field | Type | Required | Description |
|---|---|---|---|
| `step` | integer | yes |  |
| `text` | string | yes |  |

## SupportIn { #supportin }

| Field | Type | Required | Description |
|---|---|---|---|
| `hours` | number |  | how long the seat lasts Default `4`. |
| `reason` | string | yes | shown to the organisation's admins |

## SupportOut { #supportout }

| Field | Type | Required | Description |
|---|---|---|---|
| `org_id` | string | yes |  |
| `role` | `"viewer"` |  | Default `"viewer"`. |
| `until` | string (date-time) | yes | act in it with X-Org-Id until then; it ends by itself |

## Surface { #surface }

| Field | Type | Required | Description |
|---|---|---|---|
| `detail` | string | yes |  |
| `kind` | string | yes |  |

## SuspendIn { #suspendin }

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string | yes | shown to the organisation's members |

## SuspendOut { #suspendout }

| Field | Type | Required | Description |
|---|---|---|---|
| `status` | `"suspended"` |  | Default `"suspended"`. |
| `stopped_runs` | integer | yes |  |

## Suspension { #suspension }

| Field | Type | Required | Description |
|---|---|---|---|
| `at` | string (date-time) | yes |  |
| `by` | string or null | yes | the operator's email |
| `reason` | string or null | yes |  |

## SyncResult { #syncresult }

| Field | Type | Required | Description |
|---|---|---|---|
| `added` | integer | yes |  |
| `at` | string (date-time) | yes |  |
| `error` | string or null | yes | why the sync stopped (nothing was removed then) |
| `failed` | array of object of string | yes | [{name, error}]: files that could not be fetched or read |
| `more` | boolean | yes | more files changed than one sync fetches: the next sync goes on |
| `removed` | integer | yes |  |
| `skipped` | integer | yes | files of a type the knowledge base cannot read |
| `unchanged` | integer | yes |  |
| `updated` | integer | yes |  |

## Synthetic { #synthetic }

An example a model wrote (AIQ-08c, services/dataset_gen.py): where its material came from, which model wrote
it and whether a person reviewed it. Experiments and release gates leave out examples still pending review.

| Field | Type | Required | Description |
|---|---|---|---|
| `generated_at` | string | yes | when it was written (ISO 8601, UTC) |
| `generated_by` | string or null |  |  |
| `model` | string | yes |  |
| `review` | one of `"pending"`, `"approved"` |  | Default `"pending"`. |
| `reviewed_at` | string or null |  |  |
| `reviewed_by` | string or null |  |  |
| `source` | one of `"description"`, `"knowledge"`, `"examples"`, `"runs"` | yes |  |

## SystemMessage { #systemmessage }

Instructions from the system.

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string | yes |  |
| `encryptedValue` | string or null |  |  |
| `id` | string | yes |  |
| `metadata` | object or null |  |  |
| `name` | string or null |  |  |
| `role` | `"system"` |  | Default `"system"`. |
| `subagentRunId` | string or null |  |  |

## SystemRecordOut { #systemrecordout }

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean | yes |  |
| `approvals` | array of [`Approval`](#approval) | yes |  |
| `changes` | [`Changes`](#changes) | yes |  |
| `data_handling` | [`DataHandling`](#datahandling) | yes |  |
| `deployment_id` | string | yes |  |
| `description` | string | yes |  |
| `environment` | string | yes |  |
| `evaluation` | [`Evaluation`](#evaluation) | yes |  |
| `generated_at` | string (date-time) | yes |  |
| `guardrails` | array of [`Guardrail`](#guardrail) | yes |  |
| `history` | array of [`HistoryEntry`](#historyentry) | yes |  |
| `incidents` | array of [`IncidentBrief`](#incidentbrief) |  | its AI incidents, newest first |
| `models` | array of [`ModelUse`](#modeluse) | yes |  |
| `notes` | array of string | yes | reminders, not errors: what an auditor would ask about |
| `organisation` | string | yes |  |
| `policies` | array of [`PolicyInForce`](#policyinforce) | yes |  |
| `project` | string | yes |  |
| `published_at` | string (date-time) | yes |  |
| `record` | [`RecordOut`](#recordout) | yes |  |
| `subprocessors` | array of [`Recipient`](#recipient) | yes |  |
| `tools` | array of [`ToolInfo`](#toolinfo) | yes |  |
| `ungated` | array of string | yes | steps that act outside (write, send, run code) without a person approving |
| `version` | [`VersionInfo`](#versioninfo) | yes |  |
| `workflow` | string | yes |  |
| `workflow_id` | string | yes |  |

## TableIn { #tablein }

| Field | Type | Required | Description |
|---|---|---|---|
| `columns` | array of string |  | the columns, in order |
| `name` | string | yes | e.g. Leads; letters, digits, spaces, _ . - |

## TableOut { #tableout }

| Field | Type | Required | Description |
|---|---|---|---|
| `columns` | array of string | yes |  |
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `rows` | integer | yes | how many rows it has |
| `updated_at` | string (date-time) | yes |  |

## TablePatch { #tablepatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `columns` | array of string or null |  | the columns shown, in order (a row keeps a value of a column left out) |
| `name` | string or null |  |  |

## TargetIn { #targetin }

| Field | Type | Required | Description |
|---|---|---|---|
| `framework` | string or null |  | the framework this target runs on; None: the workflow's own |
| `label` | string or null |  |  |
| `overrides` | object of object |  | resource or step (id or name) -&gt; config values to replace |
| `version` | string or null |  | a published version (semver or id); None: the draft |

## TargetOut { #targetout }

| Field | Type | Required | Description |
|---|---|---|---|
| `framework` | string or null |  |  |
| `label` | string | yes |  |
| `overrides` | object of object | yes |  |
| `version` | string or null | yes |  |

## TargetResult { #targetresult }

| Field | Type | Required | Description |
|---|---|---|---|
| `completed` | integer | yes |  |
| `evaluators` | object of number or null | yes | evaluator -&gt; mean score |
| `label` | string | yes |  |
| `pass_rate` | number or null | yes |  |
| `this_version` | boolean | yes | it ran exactly the published version |
| `version` | string or null | yes | the semver it ran, or 'draft' |

## TargetSummary { #targetsummary }

| Field | Type | Required | Description |
|---|---|---|---|
| `completed` | integer | yes | runs that finished |
| `cost_usd` | number | yes |  |
| `errors` | integer | yes | runs that did not end in success |
| `evaluators` | array of [`EvaluatorSummary`](#evaluatorsummary) | yes |  |
| `examples` | integer | yes | examples of the dataset (each runs `repetitions` times) |
| `failure_summary` | string |  | the failures in a sentence or two; empty when nothing failed Default `""`. |
| `failures` | array of [`FailureGroup`](#failuregroup) |  | why runs failed, grouped, most runs first (at most 10) |
| `flaky` | array of string |  | repeated runs: examples that passed in some runs and failed in others (at most 100) |
| `judge_cost_usd` | number |  | what the AI judges cost scoring this target (not in cost_usd) Default `0.0`. |
| `judge_unpriced` | array of string |  | judge models without a price: their calls are not in judge_cost_usd |
| `label` | string | yes |  |
| `latency_p50_ms` | integer or null | yes |  |
| `latency_p95_ms` | integer or null | yes |  |
| `pass_all_k` | number or null |  | repeated runs (pass^k): share of examples where every one of the k runs passed |
| `pass_at_k` | number or null |  | repeated runs: share of examples where at least one run passed every evaluator |
| `pass_rate` | number or null | yes | share of completed examples that passed every evaluator |
| `repetitions` | integer |  | Default `1`. |
| `runs` | integer |  | runs in all: examples x repetitions Default `0`. |
| `target` | integer | yes |  |
| `tokens` | integer | yes |  |

## TeamsIn { #teamsin }

| Field | Type | Required | Description |
|---|---|---|---|
| `app_id` | string or null |  | the Azure Bot's Microsoft App ID (Configuration), a GUID |
| `app_password` | string or null |  | a client secret of the app registration (Certificates & secrets) |
| `approvals` | boolean or null |  | approvals may be decided with the cards' buttons |
| `enabled` | boolean or null |  | off: Teams messages are not answered |
| `tenant_id` | string or null |  | the Directory (tenant) ID the bot's app registration is in |

## TeamsOut { #teamsout }

| Field | Type | Required | Description |
|---|---|---|---|
| `app_id` | string or null |  |  |
| `approvals` | boolean |  | Default `true`. |
| `connected` | boolean | yes | a Teams bot is set up for this deployment (false: nothing saved yet) |
| `deployment_id` | string | yes |  |
| `enabled` | boolean |  | Default `false`. |
| `id` | string or null |  |  |
| `last_error` | string or null |  |  |
| `messaging_url` | string or null |  | the Azure Bot's Configuration &gt; Messaging endpoint |
| `secret_set` | boolean |  | Default `false`. |
| `status` | string |  | new: waits for its App ID, tenant and secret; ready; error Default `"new"`. |
| `tenant_id` | string or null |  |  |
| `updated_at` | string (date-time) or null |  |  |

## TemplateInfo { #templateinfo }

| Field | Type | Required | Description |
|---|---|---|---|
| `block_count` | integer |  | Default `0`. |
| `category` | string or null |  |  |
| `description` | string | yes |  |
| `difficulty` | one of `"beginner"`, `"intermediate"`, `"advanced"` or null |  |  |
| `id` | string | yes |  |
| `kit` | array of string |  | what it adds beside the workflow, e.g. '2 workspace files', 'a dataset' |
| `name` | string | yes |  |
| `needs` | [`TemplateNeeds`](#templateneeds) |  | models, tools, app connectors, knowledge, approvals and secrets it needs |
| `node_count` | integer | yes |  |
| `sample_input` | object or null |  |  |
| `steps` | array of [`TemplateStep`](#templatestep) |  | its steps in the order a run meets them (the preview before creating it) |
| `tags` | array of string |  |  |

## TemplateNeeds { #templateneeds }

| Field | Type | Required | Description |
|---|---|---|---|
| `actions` | array of string |  | what its steps that act do, e.g. 'sends an e-mail (after a person approves)'; dry runs and saved tests only preview them |
| `approvals` | integer |  | steps that pause for a person: approvals, questions, tools Default `0`. |
| `apps` | array of string |  | business apps to switch on and connect (Settings &gt; Connectors) |
| `connections` | array of string |  | connections to add in Settings &gt; Mailboxes and webhooks first, e.g. "'Team channel': a Slack, Teams or webhook connection" |
| `connectors` | array of string |  | app connectors (MCP servers) it connects to |
| `knowledge` | array of string |  | 'a knowledge base', 'memory' |
| `knowledge_bases` | array of string |  | the knowledge bases it searches, by name: a run fails without them |
| `models` | array of string |  | the chat models it comes with (provider:model) |
| `secrets` | array of string |  | project secrets it reads |
| `setup` | array of string |  | anything else to set up, from the gallery metadata |
| `tools` | array of string |  | tools its agents may call |

## TemplateStep { #templatestep }

| Field | Type | Required | Description |
|---|---|---|---|
| `block` | string | yes | what kind of block it is, e.g. 'Ask AI' |
| `name` | string | yes |  |
| `pauses` | boolean |  | it pauses for a person: an approval, a question, a tool Default `false`. |

## TestCaseIn { #testcasein }

| Field | Type | Required | Description |
|---|---|---|---|
| `context` | object or null |  |  |
| `expect` | [`Expect`](#expect) |  |  |
| `input` | object |  |  |
| `mocks` | object of array of any |  | model resource name -&gt; replies |
| `name` | string | yes |  |
| `pins` | object of object |  | node id -&gt; pinned output |

## TestCaseOut { #testcaseout }

| Field | Type | Required | Description |
|---|---|---|---|
| `context` | object or null |  |  |
| `created_at` | string (date-time) | yes |  |
| `expect` | [`Expect`](#expect) |  |  |
| `id` | string | yes |  |
| `input` | object |  |  |
| `last_result` | [`CaseResult`](#caseresult) or null |  |  |
| `mocks` | object of array of any |  | model resource name -&gt; replies |
| `name` | string | yes |  |
| `pins` | object of object |  | node id -&gt; pinned output |

## TestResult { #testresult }

| Field | Type | Required | Description |
|---|---|---|---|
| `channel` | string | yes |  |
| `error` | string or null | yes |  |
| `ok` | boolean | yes |  |

## TestRunIn { #testrunin }

| Field | Type | Required | Description |
|---|---|---|---|
| `ids` | array of string or null |  | run only these cases (default: all) |
| `outcome` | boolean |  | also go on past each approval, as if it was approved, and say what the case would send (`outcome` of its result). Nothing is sent, and pass or fail stays what the case expects Default `false`. |
| `version` | string or null |  | run against a version instead of the draft |

## TestRunOut { #testrunout }

| Field | Type | Required | Description |
|---|---|---|---|
| `failed` | integer | yes |  |
| `passed` | integer | yes |  |
| `results` | array of [`CaseResult`](#caseresult) | yes |  |

## TextIn { #textin }

| Field | Type | Required | Description |
|---|---|---|---|
| `text` | string | yes |  |
| `title` | string | yes |  |

## TextPart { #textpart }

A text part.

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string or null |  |  |
| `metadata` | any or null |  |  |
| `text` | string | yes |  |
| `type` | `"text"` |  | Default `"text"`. |

## ThreadOut { #threadout }

| Field | Type | Required | Description |
|---|---|---|---|
| `cost_usd` | number |  | Default `0.0`. |
| `created_at` | string (date-time) | yes |  |
| `deployment_id` | string or null |  | set when the conversation came through a deployment's API |
| `id` | string | yes |  |
| `last_ended_at` | string (date-time) or null |  |  |
| `last_error` | string or null |  |  |
| `last_run_id` | string or null |  |  |
| `last_started_at` | string (date-time) or null |  |  |
| `last_status` | string or null |  | how its last run ended: a conversation whose run was stopped is idle, and this is cancelled |
| `runs` | integer |  | Default `0`. |
| `source` | string |  | where the conversation came from, by its first run: editor, api, trigger, event, test, share, ag-ui, mcp, a2a, app, slack, teams or shadow (a staged rollout's dry run of its candidate) (the Runs page's From column) Default `"editor"`. |
| `status` | string | yes |  |
| `title` | string or null | yes |  |
| `tokens` | integer |  | Default `0`. |
| `updated_at` | string (date-time) | yes |  |
| `workflow_id` | string | yes |  |
| `workflow_name` | string or null |  |  |

## ThreadPage { #threadpage }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`ThreadOut`](#threadout) | yes |  |
| `next_cursor` | string or null | yes |  |

## ThreadTrajectory { #threadtrajectory }

| Field | Type | Required | Description |
|---|---|---|---|
| `runs` | array of [`TrajectoryNode`](#trajectorynode) | yes | one per run of the conversation, oldest first |
| `thread_id` | string | yes |  |
| `workflow_id` | string | yes |  |

## TimeoutPolicySpec { #timeoutpolicyspec }

| Field | Type | Required | Description |
|---|---|---|---|
| `idle_timeout` | number or null |  |  |
| `refresh_on` | one of `"auto"`, `"heartbeat"` |  | Default `"auto"`. |
| `run_timeout` | number or null |  |  |

## TokenCreated { #tokencreated }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `email` | string | yes |  |
| `environments` | array of string or null |  |  |
| `expires_at` | string (date-time) or null | yes |  |
| `id` | string | yes |  |
| `last_used_at` | string (date-time) or null | yes |  |
| `name` | string | yes |  |
| `prefix` | string | yes | the token's first characters, to tell tokens apart |
| `project_ids` | array of string or null |  |  |
| `revoked_at` | string (date-time) or null | yes |  |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` | yes |  |
| `scopes` | array of string or null |  |  |
| `token` | string | yes | the token itself: shown this once, store it now |
| `user_id` | string | yes |  |

## TokenExchangeIn { #tokenexchangein }

| Field | Type | Required | Description |
|---|---|---|---|
| `environments` | array of string or null |  |  |
| `project_ids` | array of string or null |  |  |
| `scopes` | array of string or null |  | narrower than the account's, if wanted |
| `service_account_id` | string | yes |  |
| `subject_token` | string | yes | the workload's own identity token (a JWT), e.g. GitHub Actions' or a Kubernetes service account's |

## TokenExchangeOut { #tokenexchangeout }

| Field | Type | Required | Description |
|---|---|---|---|
| `access_token` | string | yes | send it as Authorization: Bearer acs_… |
| `expires_at` | string (date-time) | yes |  |
| `expires_in` | integer | yes | seconds |
| `org_id` | string | yes |  |
| `token_id` | string | yes |  |
| `token_type` | `"Bearer"` |  | Default `"Bearer"`. |

## TokenIn { #tokenin }

| Field | Type | Required | Description |
|---|---|---|---|
| `environments` | array of string or null |  | where it may publish, promote, roll back or take down; null: anywhere |
| `expires_in_days` | integer or null |  | null: never expires Default `90`. |
| `name` | string | yes | what the token is for, e.g. 'CI pipeline' |
| `project_ids` | array of string or null |  | the projects it sees (of yours); null: all you see |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` or null |  | the most it may do; default: your role now |
| `scopes` | array of string or null |  | the permissions it may use (of its role's); null: all of them. ['operator'] alone: the operator API only, for the service's operators |

## TokenOut { #tokenout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `email` | string | yes |  |
| `environments` | array of string or null |  |  |
| `expires_at` | string (date-time) or null | yes |  |
| `id` | string | yes |  |
| `last_used_at` | string (date-time) or null | yes |  |
| `name` | string | yes |  |
| `prefix` | string | yes | the token's first characters, to tell tokens apart |
| `project_ids` | array of string or null |  |  |
| `revoked_at` | string (date-time) or null | yes |  |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` | yes |  |
| `scopes` | array of string or null |  |  |
| `user_id` | string | yes |  |

## Tool { #tool }

A tool the agent may call.

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string | yes |  |
| `metadata` | object or null |  |  |
| `name` | string | yes |  |
| `parameters` | any or null |  |  |

## ToolCallOutput { #toolcalloutput }

One tool call: in an example, its arguments are what the run's call must have (a value, or {"$regex": …}).

| Field | Type | Required | Description |
|---|---|---|---|
| `args` | object or null |  |  |
| `name` | string | yes |  |

## ToolInfo { #toolinfo }

| Field | Type | Required | Description |
|---|---|---|---|
| `address` | string or null |  |  |
| `drift` | object or null |  | what the server changed since publishing |
| `label` | string | yes |  |
| `name` | string | yes |  |
| `on_tool_change` | string or null |  | app connectors: drop a changed tool, or fail the run |
| `pinned` | array of [`PinnedTool`](#pinnedtool) |  | app connectors: the tools it may offer |
| `pinning` | one of `"pinned"`, `"names only"`, `"not pinned"`, `""` |  | Default `""`. |
| `type` | string | yes |  |

## ToolMessage { #toolmessage }

What a tool returned, as a message in the conversation. Stands alone
rather than composing BaseMessage, because it carries no name.

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string or array of [`TextPart`](#textpart) or [`ImagePart`](#imagepart) or [`AudioPart`](#audiopart) or [`VideoPart`](#videopart) or [`DocumentPart`](#documentpart) | yes |  |
| `encryptedValue` | string or null |  |  |
| `error` | string or null |  |  |
| `id` | string | yes |  |
| `metadata` | object or null |  |  |
| `role` | `"tool"` |  | Default `"tool"`. |
| `subagentRunId` | string or null |  |  |
| `toolCallId` | string | yes |  |

## ToolUse { #tooluse }

| Field | Type | Required | Description |
|---|---|---|---|
| `args` | object | yes |  |
| `name` | string | yes |  |
| `result` | string | yes |  |

## TraceExport { #traceexport }

A project's trace destination (stored in the project's settings under `trace_export`).

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | object of string or null |  | Phoenix API key, as a secret (optional) |
| `enabled` | boolean |  | Default `true`. |
| `endpoint` | string |  | base URL (the full traces URL for otlp); empty = default Default `""`. |
| `headers` | object of string or object of string |  | otlp: extra headers |
| `include_content` | boolean |  | send inputs, outputs and model replies (masked) Default `true`. |
| `kind` | one of `"langfuse"`, `"phoenix"`, `"datadog"`, `"otlp"` | yes |  |
| `public_key` | object of string or null |  | Langfuse public key, as a secret |
| `secret_key` | object of string or null |  | Langfuse secret key, as a secret |

## TraceExportOut { #traceexportout }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | [`TraceExport`](#traceexport) or null | yes |  |
| `defaults` | object of string | yes |  |
| `guides` | object of string | yes |  |
| `missing_secrets` | array of string | yes |  |

## TracesTestOut { #tracestestout }

| Field | Type | Required | Description |
|---|---|---|---|
| `detail` | string | yes |  |
| `ok` | boolean | yes |  |

## TrajectoryNode { #trajectorynode }

| Field | Type | Required | Description |
|---|---|---|---|
| `canvas_node_id` | string or null |  |  |
| `children` | array of [`TrajectoryNode`](#trajectorynode) |  |  |
| `detail` | object or null |  | what the row shows when opened: arguments, replies, … |
| `duration_ms` | integer or null |  |  |
| `id` | string | yes |  |
| `kind` | one of `"run"`, `"group"`, `"step"`, `"agent"`, `"model"`, `"tool"`, `"message"`, `"part"`, `"interrupt"`, `"error"`, `"note"` | yes |  |
| `label` | string | yes |  |
| `start_ms` | integer or null |  | milliseconds since the run began |
| `started_at` | string (date-time) or null |  | runs: when it began |
| `status` | string or null |  | steps and runs: running, ok, error, interrupted, success, … |
| `tokens` | integer |  | Default `0`. |

## TriggerCreated { #triggercreated }

| Field | Type | Required | Description |
|---|---|---|---|
| `address` | string or null |  | e-mail from a mailbox: the address people send mail to |
| `config` | object | yes |  |
| `created_at` | string (date-time) | yes |  |
| `deployment_id` | string or null | yes |  |
| `enabled` | boolean | yes |  |
| `environment` | string or null |  | the environment whose published version it runs; null: it runs the draft |
| `failures` | integer |  | cron: runs that could not start in a row Default `0`. |
| `form_url` | string or null |  | forms: the page's path (`/f/<token>`), for builders only: the link is the key |
| `id` | string | yes |  |
| `kind` | string | yes |  |
| `last_error` | string or null |  | cron: why its last run could not start, if it failed |
| `last_fired` | string (date-time) or null |  | cron: the minute (UTC) it last fired for |
| `last_run_id` | string or null |  | cron: the run it last started |
| `last_run_status` | string or null |  | cron: the status of the run it last started |
| `listening_until` | string (date-time) or null |  | webhooks: keeps the next delivery until then |
| `next_runs` | array of string (date-time) |  | cron: the next three times (UTC) its schedule fires, whether or not it is on |
| `polled_at` | string (date-time) or null |  | app triggers: when the app was last polled |
| `primed` | boolean |  | app triggers: its first poll was made (it starts runs for what is new since) Default `false`. |
| `sample_at` | string (date-time) or null |  | webhooks: when the kept sample delivery arrived |
| `secret` | string or null |  |  |
| `secret_set` | boolean |  | webhooks: it has what it checks deliveries with Default `false`. |
| `secret_url` | string or null |  | a secret address (auth=token): the path to POST, once |
| `skipped_mail` | array of [`SkippedMail`](#skippedmail) |  | e-mail: the last e-mails that did not start a run and why, newest first (at most 10, for a week), for builders only |
| `url` | string or null |  | webhooks and e-mail a mail service posts: where to POST (a secret address shows its token only when made: `secret_url`) |
| `warnings` | array of string |  | what would stop this trigger's runs from working |

## TriggerFormField { #triggerformfield }

| Field | Type | Required | Description |
|---|---|---|---|
| `accept` | string or null |  | file fields: the kinds of file it takes, e.g. image/* |
| `description` | string or null |  | a line under the field, for the person who fills it in |
| `file` | boolean |  | Default `false`. |
| `input` | string or null |  | text fields: line, email, date or text (a longer text, also when none is set) |
| `label` | string or null |  | what people see; the field's name when none is set |
| `multiple` | boolean |  | Default `false`. |
| `name` | string | yes |  |
| `reducer` | string |  | add_messages: a conversation's field, sent as one message Default `"replace"`. |
| `required` | boolean |  | it must be filled in: a form sent without it is refused Default `false`. |
| `type` | object | yes | the field's JSON Schema (`title`: its label) |

## TriggerIn { #triggerin }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object |  |  |
| `deployment_id` | string or null |  |  |
| `environment` | string or null |  | or the environment whose published version it runs, by name; neither: the draft, where the project's release rules and the organisation allow it |
| `kind` | one of `"webhook"`, `"cron"`, `"email"`, `"form"`, `"app"` | yes |  |
| `secret` | string or null |  | webhooks with auth=preset (and e-mail from Mailgun): the app's signing secret (or SendGrid's public key); never shown again |

## TriggerOut { #triggerout }

| Field | Type | Required | Description |
|---|---|---|---|
| `address` | string or null |  | e-mail from a mailbox: the address people send mail to |
| `config` | object | yes |  |
| `created_at` | string (date-time) | yes |  |
| `deployment_id` | string or null | yes |  |
| `enabled` | boolean | yes |  |
| `environment` | string or null |  | the environment whose published version it runs; null: it runs the draft |
| `failures` | integer |  | cron: runs that could not start in a row Default `0`. |
| `form_url` | string or null |  | forms: the page's path (`/f/<token>`), for builders only: the link is the key |
| `id` | string | yes |  |
| `kind` | string | yes |  |
| `last_error` | string or null |  | cron: why its last run could not start, if it failed |
| `last_fired` | string (date-time) or null |  | cron: the minute (UTC) it last fired for |
| `last_run_id` | string or null |  | cron: the run it last started |
| `last_run_status` | string or null |  | cron: the status of the run it last started |
| `listening_until` | string (date-time) or null |  | webhooks: keeps the next delivery until then |
| `next_runs` | array of string (date-time) |  | cron: the next three times (UTC) its schedule fires, whether or not it is on |
| `polled_at` | string (date-time) or null |  | app triggers: when the app was last polled |
| `primed` | boolean |  | app triggers: its first poll was made (it starts runs for what is new since) Default `false`. |
| `sample_at` | string (date-time) or null |  | webhooks: when the kept sample delivery arrived |
| `secret_set` | boolean |  | webhooks: it has what it checks deliveries with Default `false`. |
| `skipped_mail` | array of [`SkippedMail`](#skippedmail) |  | e-mail: the last e-mails that did not start a run and why, newest first (at most 10, for a week), for builders only |
| `url` | string or null |  | webhooks and e-mail a mail service posts: where to POST (a secret address shows its token only when made: `secret_url`) |
| `warnings` | array of string |  | what would stop this trigger's runs from working |

## TriggerPatch { #triggerpatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object or null |  | e-mail: senders, folder, skip_automatic; forms: the page's wording and fields; app triggers: params (each given setting replaces the one kept) |
| `enabled` | boolean or null |  |  |
| `environment` | string or null |  | bind it to what this environment serves (its address, secret and settings stay); null: back to the draft, where that is allowed |
| `input_mapping` | object of string or null |  | webhooks, e-mail and app triggers: replace the mapping (null: the body, e-mail or item is the input) |
| `rotate_secret` | boolean |  | webhooks: make a new secret, token or password (shown once); forms: a new link Default `false`. |
| `secret` | string or null |  | webhooks: set the app's signing secret |

## TriggerRuleOut { #triggerruleout }

Whether a trigger of the workflow may run its draft (services/draft_triggers.py).

| Field | Type | Required | Description |
|---|---|---|---|
| `draft_triggers` | string | yes | the organisation's setting as it applies: unless_rules, no_new or never |
| `environments` | array of [`ServedOut`](#servedout) | yes | what a trigger can be bound to: they serve the workflow now |
| `needs_environment` | boolean | yes | a new trigger (or one switched on) must name an environment |
| `why` | string or null | yes | why it must: the release rules and the organisation's setting |

## TriggerSampleOut { #triggersampleout }

| Field | Type | Required | Description |
|---|---|---|---|
| `connector` | string | yes |  |
| `description` | string | yes |  |
| `input_schema` | object | yes | the trigger's settings (an app trigger's `params`) |
| `picking` | object of object |  | the settings that take an id: with a picker (`title`), or why typed |
| `sample` | object | yes | one item as the app sends it: what an app trigger's mapping reads as `body` |
| `title` | string | yes |  |
| `trigger` | string | yes |  |

## Unanswered { #unanswered }

| Field | Type | Required | Description |
|---|---|---|---|
| `count` | integer | yes | runs that asked it |
| `last_at` | string (date-time) | yes |  |
| `query` | string | yes |  |
| `run_id` | string | yes | the latest run that asked it |

## UpdateMeta { #updatemeta }

Change name / description / metadata / framework of the workflow.

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string or null |  |  |
| `framework` | string or null |  |  |
| `metadata` | object or null |  |  |
| `name` | string or null |  |  |
| `op` | `"UpdateMeta"` |  | Default `"UpdateMeta"`. |

## UpdateNode { #updatenode }

JSON merge patch on a node (label, config, policies, disabled, metadata, name).

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `op` | `"UpdateNode"` |  | Default `"UpdateNode"`. |
| `patch` | object | yes |  |

## UpdateResource { #updateresource }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `op` | `"UpdateResource"` |  | Default `"UpdateResource"`. |
| `patch` | object | yes |  |

## UpdateSettings { #updatesettings }

| Field | Type | Required | Description |
|---|---|---|---|
| `op` | `"UpdateSettings"` |  | Default `"UpdateSettings"`. |
| `patch` | object | yes |  |

## UrlIn { #urlin }

| Field | Type | Required | Description |
|---|---|---|---|
| `url` | string | yes |  |

## UrlSource { #urlsource }

Bytes referenced by URL, fetched by whoever needs them.

| Field | Type | Required | Description |
|---|---|---|---|
| `mimeType` | string or null |  |  |
| `type` | `"url"` |  | Default `"url"`. |
| `value` | string | yes |  |

## UsableConnectionOut { #usableconnectionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `connector` | string | yes |  |
| `environments` | array of string or null | yes | the environments it is for; null: every one |
| `is_default` | boolean | yes |  |
| `name` | string | yes |  |
| `status` | string | yes |  |

## UsageOut { #usageout }

| Field | Type | Required | Description |
|---|---|---|---|
| `group_by` | one of `"org"`, `"project"`, `"day"` | yes |  |
| `rows` | array of [`UsageRow`](#usagerow) | yes |  |
| `since` | string (date-time) | yes |  |
| `until` | string (date-time) | yes |  |

## UsageRow { #usagerow }

| Field | Type | Required | Description |
|---|---|---|---|
| `cost_usd` | number | yes | runs (as the spending report counts them) |
| `day` | string or null |  | a UTC day, 2026-12-24 (group_by=day) |
| `org_id` | string | yes |  |
| `org_name` | string | yes |  |
| `other_calls` | integer | yes | model calls outside runs: the Copilot, AI judges |
| `other_cost_usd` | number | yes |  |
| `other_tokens_in` | integer | yes |  |
| `other_tokens_out` | integer | yes |  |
| `project_id` | string or null |  |  |
| `project_name` | string or null |  |  |
| `runs` | integer | yes |  |
| `tokens_in` | integer | yes |  |
| `tokens_out` | integer | yes |  |
| `total_cost_usd` | number | yes |  |

## UsedProjectModel { #usedprojectmodel }

| Field | Type | Required | Description |
|---|---|---|---|
| `blocks` | integer | yes | model blocks that now follow the project's model |
| `version` | integer or null |  | the workflow's new draft version (one workflow) |
| `workflows` | integer | yes | workflows changed (each saved as an edit: a new draft version) |

## UserMessage { #usermessage }

A message from the person using the application.

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string or array of [`TextPart`](#textpart) or [`ImagePart`](#imagepart) or [`AudioPart`](#audiopart) or [`VideoPart`](#videopart) or [`DocumentPart`](#documentpart) | yes |  |
| `encryptedValue` | string or null |  |  |
| `id` | string | yes |  |
| `metadata` | object or null |  |  |
| `name` | string or null |  |  |
| `role` | `"user"` |  | Default `"user"`. |
| `subagentRunId` | string or null |  |  |

## VariableIn { #variablein }

| Field | Type | Required | Description |
|---|---|---|---|
| `value` | string | yes | shown to everyone in the project: no keys or passwords |

## VariableOut { #variableout }

| Field | Type | Required | Description |
|---|---|---|---|
| `environment` | string or null | yes | null: every environment's value; else that environment's own |
| `name` | string | yes |  |
| `updated_at` | string (date-time) | yes |  |
| `value` | string | yes |  |

## VersionDetail { #versiondetail }

| Field | Type | Required | Description |
|---|---|---|---|
| `code_pinned` | boolean |  | its runs load the workspace code it was made with (`workspace_commit`); false for versions saved before that existed: they run the project's code as it is now, until the workflow is published again Default `false`. |
| `copilot_changes` | array of [`CopilotChange`](#copilotchange) |  | the Copilot proposals accepted since the version before, and by whom |
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes |  |
| `id` | string | yes |  |
| `ir` | object | yes |  |
| `ir_hash` | string | yes |  |
| `layout` | object | yes |  |
| `message` | string | yes |  |
| `model_pinned` | boolean |  | its blocks that follow the project's model keep the one it had when the version was saved; false for versions saved before that existed: such blocks use the project's model as it is now, until the workflow is published again Default `false`. |
| `project_model` | string or null |  | the model those blocks kept; none: no block of it followed the project's model |
| `semver` | string | yes |  |
| `workspace_commit` | string or null | yes |  |

## VersionIn { #versionin }

| Field | Type | Required | Description |
|---|---|---|---|
| `bump` | one of `"major"`, `"minor"`, `"patch"` |  | Default `"minor"`. |
| `message` | string |  | Default `""`. |

## VersionInfo { #versioninfo }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes | the email of who made the version, or their id |
| `id` | string | yes |  |
| `message` | string | yes |  |
| `semver` | string | yes |  |
| `workspace_commit` | string or null | yes |  |

## VersionOut { #versionout }

| Field | Type | Required | Description |
|---|---|---|---|
| `code_pinned` | boolean |  | its runs load the workspace code it was made with (`workspace_commit`); false for versions saved before that existed: they run the project's code as it is now, until the workflow is published again Default `false`. |
| `copilot_changes` | array of [`CopilotChange`](#copilotchange) |  | the Copilot proposals accepted since the version before, and by whom |
| `created_at` | string (date-time) | yes |  |
| `created_by` | string or null | yes |  |
| `id` | string | yes |  |
| `ir_hash` | string | yes |  |
| `message` | string | yes |  |
| `model_pinned` | boolean |  | its blocks that follow the project's model keep the one it had when the version was saved; false for versions saved before that existed: such blocks use the project's model as it is now, until the workflow is published again Default `false`. |
| `project_model` | string or null |  | the model those blocks kept; none: no block of it followed the project's model |
| `semver` | string | yes |  |
| `workspace_commit` | string or null | yes |  |

## VersionRef { #versionref }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) or null |  |  |
| `created_by` | string or null |  |  |
| `id` | string or null | yes |  |
| `message` | string |  | Default `""`. |
| `semver` | string | yes |  |

## VideoPart { #videopart }

A video part.

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string or null |  |  |
| `metadata` | any or null |  |  |
| `source` | [`DataSource`](#datasource) or [`UrlSource`](#urlsource) or [`FileSource`](#filesource) | yes |  |
| `type` | `"video"` |  | Default `"video"`. |

## WaitingApp { #waitingapp }

| Field | Type | Required | Description |
|---|---|---|---|
| `connector` | string | yes |  |
| `detail` | string | yes |  |
| `problem` | string | yes | off (not switched on), missing (not connected), reconnect, choose (this project may use none of them, or must name one) or gone |
| `title` | string | yes |  |

## WaitingItem { #waitingitem }

One decision that waits for you: what is asked and what it is about, nothing of the run behind it.

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `id` | string | yes |  |
| `kind` | string | yes | approval, tool_approval (an AI asks to use a tool) or input (a question) |
| `payload` | object | yes | what is asked, as the Inbox shows it |
| `preview` | boolean | yes | a test: nothing it leads to is sent |
| `step` | string or null | yes | the step that asks, by its label |
| `title` | string | yes | the workflow's name |

## WaitingPage { #waitingpage }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`WaitingItem`](#waitingitem) | yes |  |
| `next_cursor` | string or null | yes | where the next page starts (none: this is the last) |

## WaitsFor { #waitsfor }

| Field | Type | Required | Description |
|---|---|---|---|
| `kind` | string | yes | approval, tool_approval or input |
| `step` | string | yes | the step's label |
| `value` | any |  | what the person would see: the text, fields or tool calls |

## WebhookDeliveryOut { #webhookdeliveryout }

| Field | Type | Required | Description |
|---|---|---|---|
| `attempts` | integer | yes |  |
| `created_at` | string (date-time) | yes |  |
| `delivered_at` | string (date-time) or null | yes |  |
| `event_id` | string | yes |  |
| `id` | string | yes |  |
| `last_error` | string or null | yes |  |
| `last_status` | integer or null | yes | the HTTP status the receiver last answered |
| `next_at` | string (date-time) or null | yes | pending: when it is tried (again) |
| `payload` | object | yes | what was sent |
| `status` | string | yes | pending (to send or to try again), delivered or failed (gave up) |
| `type` | string | yes |  |

## WebhookEventTypeOut { #webhookeventtypeout }

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string | yes |  |
| `type` | string | yes |  |

## WebhookIn { #webhookin }

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean |  | Default `true`. |
| `description` | string |  | Default `""`. |
| `project_id` | string or null |  |  |
| `types` | array of string | yes |  |
| `url` | string | yes |  |

## WebhookOut { #webhookout }

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean | yes |  |
| `created_at` | string (date-time) | yes |  |
| `description` | string | yes |  |
| `id` | string | yes |  |
| `project_id` | string or null | yes | only this project's events; null: every project's |
| `types` | array of string | yes | the event types it gets ('*': every one) |
| `updated_at` | string (date-time) | yes |  |
| `url` | string | yes |  |

## WebhookPatch { #webhookpatch }

Only what is sent changes.

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean or null |  |  |
| `description` | string or null |  |  |
| `new_secret` | boolean |  | replace the signing secret (the old one stops at once) Default `false`. |
| `project_id` | string or null |  |  |
| `types` | array of string or null |  |  |
| `url` | string or null |  |  |

## WebhookSaved { #webhooksaved }

| Field | Type | Required | Description |
|---|---|---|---|
| `active` | boolean | yes |  |
| `created_at` | string (date-time) | yes |  |
| `description` | string | yes |  |
| `id` | string | yes |  |
| `project_id` | string or null | yes | only this project's events; null: every project's |
| `secret` | string or null |  | the signing secret, shown this once when it was made or replaced |
| `types` | array of string | yes | the event types it gets ('*': every one) |
| `updated_at` | string (date-time) | yes |  |
| `url` | string | yes |  |

## WorkflowIn { #workflowin }

| Field | Type | Required | Description |
|---|---|---|---|
| `model` | string or null |  |  |
| `name` | string |  | Default `"Playground assistant"`. |
| `system_prompt` | string |  | Default `""`. |
| `temperature` | number or null |  |  |
| `tools` | array of string |  | become Python tool blocks |

## WorkflowLine { #workflowline }

| Field | Type | Required | Description |
|---|---|---|---|
| `cost_usd` | number | yes |  |
| `failed` | integer | yes |  |
| `id` | string | yes |  |
| `name` | string | yes |  |
| `runs` | integer | yes |  |

## WorkflowLiveOut { #workflowliveout }

| Field | Type | Required | Description |
|---|---|---|---|
| `deployments` | array of [`LiveDeploymentOut`](#livedeploymentout) | yes |  |
| `id` | string | yes |  |
| `last_run` | [`LastRunOut`](#lastrunout) or null |  | its newest run, not counting tests and experiments |
| `name` | string | yes |  |
| `triggers` | array of [`LiveTriggerOut`](#livetriggerout) | yes |  |
| `updated_at` | string (date-time) | yes |  |
| `version` | integer | yes |  |

## WorkflowOut { #workflowout }

| Field | Type | Required | Description |
|---|---|---|---|
| `created_at` | string (date-time) | yes |  |
| `diagnostics` | array of [`Diagnostic`](#diagnostic) | yes |  |
| `id` | string | yes |  |
| `ir` | object | yes |  |
| `ir_hash` | string | yes |  |
| `kit` | [`KitOut`](#kitout) or null |  | created from a template: the files, dataset, evaluators, tests and schedule it added |
| `layout` | object | yes |  |
| `name` | string | yes |  |
| `project_id` | string | yes |  |
| `updated_at` | string (date-time) | yes |  |
| `version` | integer | yes |  |

## WorkflowPage { #workflowpage }

| Field | Type | Required | Description |
|---|---|---|---|
| `items` | array of [`WorkflowSummary`](#workflowsummary) | yes |  |
| `next_cursor` | string or null | yes |  |

## WorkflowPatch { #workflowpatch }

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |

## WorkflowSummary { #workflowsummary }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `name` | string | yes |  |
| `updated_at` | string (date-time) | yes |  |
| `version` | integer | yes |  |

## WorkspaceFileOut { #workspacefileout }

| Field | Type | Required | Description |
|---|---|---|---|
| `modified` | number | yes |  |
| `path` | string | yes |  |
| `size` | integer | yes |  |

## WorkspaceOut { #workspaceout }

| Field | Type | Required | Description |
|---|---|---|---|
| `id` | string | yes |  |
| `is_default` | boolean | yes |  |
| `name` | string | yes |  |

## WouldSend { #wouldsend }

| Field | Type | Required | Description |
|---|---|---|---|
| `fields` | object |  | what it would send, by field |
| `kind` | string | yes | email, message, row, http, connector, or tool for an agent's own tool |
| `step` | string | yes |  |
| `summary` | string | yes |  |
