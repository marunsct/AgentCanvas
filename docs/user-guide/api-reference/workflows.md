<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: workflows

The 28 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/agent-frameworks`](#list_agent_frameworks) | `list_agent_frameworks` |
| [`GET /v1/projects/{project_id}/workflows`](#list_workflows) | `list_workflows` |
| [`POST /v1/projects/{project_id}/workflows`](#create_workflow) | `create_workflow` |
| [`POST /v1/projects/{project_id}/workflows/agent-spec`](#import_agent_spec) | `import_agent_spec` |
| [`POST /v1/projects/{project_id}/workflows/import`](#import_file) | `import_file` |
| [`GET /v1/workflows/{wf_id}`](#get_workflow) | `get_workflow` |
| [`PUT /v1/workflows/{wf_id}`](#replace_workflow) | `replace_workflow` |
| [`PATCH /v1/workflows/{wf_id}`](#rename_workflow) | `rename_workflow` |
| [`DELETE /v1/workflows/{wf_id}`](#delete_workflow) | `delete_workflow` |
| [`GET /v1/workflows/{wf_id}/agent-spec`](#export_agent_spec) | `export_agent_spec` |
| [`GET /v1/workflows/{wf_id}/agents/{node_id}/code`](#agent_code) | `agent_code` |
| [`GET /v1/workflows/{wf_id}/agents/{node_id}/code.py`](#agent_code_file) | `agent_code_file` |
| [`GET /v1/workflows/{wf_id}/agents/{node_id}/export.zip`](#agent_export) | `agent_export` |
| [`GET /v1/workflows/{wf_id}/blast-radius`](#get_blast_radius) | `get_blast_radius` |
| [`GET /v1/workflows/{wf_id}/bridges`](#list_bridges) | `list_bridges` |
| [`GET /v1/workflows/{wf_id}/bridges/{target}/export.zip`](#bridge_export) | `bridge_export` |
| [`GET /v1/workflows/{wf_id}/code`](#get_code) | `get_code` |
| [`POST /v1/workflows/{wf_id}/commands`](#apply_commands) | `apply_commands` |
| [`POST /v1/workflows/{wf_id}/duplicate`](#duplicate_workflow) | `duplicate_workflow` |
| [`PUT /v1/workflows/{wf_id}/layout`](#set_layout) | `set_layout` |
| [`GET /v1/workflows/{wf_id}/notify-rules`](#get_notify_rules) | `get_notify_rules` |
| [`PUT /v1/workflows/{wf_id}/notify-rules`](#put_notify_rules) | `put_notify_rules` |
| [`POST /v1/workflows/{wf_id}/notify-rules/test`](#test_notify_rule) | `test_notify_rule` |
| [`GET /v1/workflows/{wf_id}/portability`](#get_portability) | `get_portability` |
| [`POST /v1/workflows/{wf_id}/refactor/inline`](#refactor_inline) | `refactor_inline` |
| [`POST /v1/workflows/{wf_id}/refactor/subgraph`](#refactor_to_subgraph) | `refactor_to_subgraph` |
| [`GET /v1/workflows/{wf_id}/spend`](#get_spend) | `get_spend` |
| [`POST /v1/workflows/{wf_id}/validate`](#validate_workflow) | `validate_workflow` |

## `GET /v1/agent-frameworks` { #list_agent_frameworks }

Frameworks an Agent block can be designed for: generated in that framework's own code, and the agent
platforms it can be exported to.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_agent_frameworks`, TypeScript `listAgentFrameworks`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`AgentFrameworkOut`](schemas.md#agentframeworkout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/workflows` { #list_workflows }

List Workflows

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_workflows` (every page: `iter_list_workflows`), TypeScript `listWorkflows`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `next_cursor` in the body

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`WorkflowPage`](schemas.md#workflowpage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/workflows` { #create_workflow }

An empty workflow, or one from a template with what the template brings beside it (`kit`).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `create_workflow`, TypeScript `createWorkflow`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`CreateWorkflow`](schemas.md#createworkflow)

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string |  | Default `"Untitled workflow"`. |
| `template` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`WorkflowOut`](schemas.md#workflowout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/workflows/agent-spec` { #import_agent_spec }

A new workflow from an Open Agent Spec flow or agent.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `import_agent_spec`, TypeScript `importAgentSpec`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`AgentSpecImport`](schemas.md#agentspecimport)

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string or null |  |  |
| `spec` | object | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`AgentSpecImported`](schemas.md#agentspecimported) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/workflows/import` { #import_file }

A new workflow from another builder's file (Langflow, Flowise, n8n or Open Agent Spec) or OpenAI Agents SDK
code, with what changed. The schedules, webhooks and app triggers of an n8n or Flowise file are made with it,
switched off.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `import_file`, TypeScript `importFile`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ImportFile`](schemas.md#importfile)

| Field | Type | Required | Description |
|---|---|---|---|
| `code` | string or null |  | OpenAI Agents SDK Python (an Agent Builder export, or written by hand) |
| `file` | object or null |  | The JSON a Langflow, Flowise, n8n or Agent Spec export downloads |
| `name` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`Imported`](schemas.md#imported) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}` { #get_workflow }

Get Workflow

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_workflow`, TypeScript `getWorkflow`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`WorkflowOut`](schemas.md#workflowout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/workflows/{wf_id}` { #replace_workflow }

Replace Workflow

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `replace_workflow`, TypeScript `replaceWorkflow`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `If-Match` | header | string or null |  |  |

**Body** (`application/json`, required): [`ReplaceIR`](schemas.md#replaceir)

| Field | Type | Required | Description |
|---|---|---|---|
| `ir` | object | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`WorkflowOut`](schemas.md#workflowout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/workflows/{wf_id}` { #rename_workflow }

Rename the workflow (a new draft version; the editor of another tab is told it changed).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `rename_workflow`, TypeScript `renameWorkflow`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`WorkflowPatch`](schemas.md#workflowpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`WorkflowOut`](schemas.md#workflowout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/workflows/{wf_id}` { #delete_workflow }

Delete a workflow with its versions, deployments and conversations, the conversations' saved state too; not
one a legal hold keeps (409).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `delete_workflow`, TypeScript `deleteWorkflow`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/agent-spec` { #export_agent_spec }

The workflow as an Open Agent Spec flow, with what Agent Spec cannot express. A model block that follows the
project's model exports with that model, as the other exports do.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `export_agent_spec`, TypeScript `exportAgentSpec`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`AgentSpecExport`](schemas.md#agentspecexport) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/agents/{node_id}/code` { #agent_code }

An Agent block as a native agent for `framework` (default: the block's engine): the code that runs, with the
project's model where the block's model follows it (as the export).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `agent_code`, TypeScript `agentCode`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `node_id` | path | string | yes |  |
| `framework` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`AgentCodeOut`](schemas.md#agentcodeout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/agents/{node_id}/code.py` { #agent_code_file }

Agent Code File

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `agent_code_file`, TypeScript `agentCodeFile`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `node_id` | path | string | yes |  |
| `framework` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | string (`text/plain`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/agents/{node_id}/export.zip` { #agent_export }

One Agent block as a native project for its framework: runner, pinned packages, README and tests; for Claude
Managed Agents, the files `ant apply` reads with a session runner, `make doctor` and tests.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `agent_export`, TypeScript `agentExport`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `node_id` | path | string | yes |  |
| `framework` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/blast-radius` { #get_blast_radius }

What each step can do to the outside world and whether a human gates it.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_blast_radius`, TypeScript `getBlastRadius`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`BlastRadius`](schemas.md#blastradius) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/bridges` { #list_bridges }

The other frameworks a whole workflow can be exported to through Agent Spec, and what does not carry over.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_bridges`, TypeScript `listBridges`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `version` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`BridgesOut`](schemas.md#bridgesout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/bridges/{target}/export.zip` { #bridge_export }

The workflow as a project for `target` (preview): flow.json, a runner, steps.py, README, GAPS.md and tests.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `bridge_export`, TypeScript `bridgeExport`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `target` | path | string | yes |  |
| `version` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/code` { #get_code }

The workflow's generated code; `?framework=` previews it converted to another installed framework.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_code`, TypeScript `getCode`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `framework` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | string (`text/plain`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/commands` { #apply_commands }

Apply Commands

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `apply_commands`, TypeScript `applyCommands`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `If-Match` | header | string or null |  |  |

**Body** (`application/json`, required): [`CommandBatch`](schemas.md#commandbatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `commands` | array of [`AddNode`](schemas.md#addnode) or [`RemoveNode`](schemas.md#removenode) or [`UpdateNode`](schemas.md#updatenode) or [`ReplaceNode`](schemas.md#replacenode) or [`RenameNode`](schemas.md#renamenode) or [`AddResource`](schemas.md#addresource) or [`RemoveResource`](schemas.md#removeresource) or [`UpdateResource`](schemas.md#updateresource) or [`ReplaceResource`](schemas.md#replaceresource) or [`Connect`](schemas.md#connect) or [`Disconnect`](schemas.md#disconnect) or [`SetChannels`](schemas.md#setchannels) or [`SetContext`](schemas.md#setcontext) or [`UpdateSettings`](schemas.md#updatesettings) or [`ReplaceSettings`](schemas.md#replacesettings) or [`UpdateMeta`](schemas.md#updatemeta) | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`CommandResult`](schemas.md#commandresult) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/duplicate` { #duplicate_workflow }

A copy of the draft and its layout in the same project (not its versions, runs or deployments).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `duplicate_workflow`, TypeScript `duplicateWorkflow`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`DuplicateIn`](schemas.md#duplicatein)

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string or null |  | default: '&lt;name&gt; (copy)' |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`WorkflowOut`](schemas.md#workflowout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/workflows/{wf_id}/layout` { #set_layout }

Set Layout

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `set_layout`, TypeScript `setLayout`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`LayoutUpdate`](schemas.md#layoutupdate)

| Field | Type | Required | Description |
|---|---|---|---|
| `positions` | object of object of number | yes |  |
| `replace` | boolean |  | Default `false`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/notify-rules` { #get_notify_rules }

Where this workflow's results and failure alerts go.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_notify_rules`, TypeScript `getNotifyRules`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`NotifyRulesOut`](schemas.md#notifyrulesout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/workflows/{wf_id}/notify-rules` { #put_notify_rules }

Replace the workflow's rules with these (a rule sent with its `id` keeps its address unless a new one is sent,
and its failure count). A new webhook rule's signing secret is returned this once.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `put_notify_rules`, TypeScript `putNotifyRules`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`NotifyRulesIn`](schemas.md#notifyrulesin)

| Field | Type | Required | Description |
|---|---|---|---|
| `rules` | array of [`NotifyRuleIn`](schemas.md#notifyrulein) | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`NotifyRulesOut`](schemas.md#notifyrulesout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/notify-rules/test` { #test_notify_rule }

Send a sample message to a rule's address now (a saved rule's, by `id`, when no new address is given).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `test_notify_rule`, TypeScript `testNotifyRule`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`NotifyTestIn`](schemas.md#notifytestin)

| Field | Type | Required | Description |
|---|---|---|---|
| `rule` | [`NotifyRuleIn`](schemas.md#notifyrulein) | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`NotifyTestOut`](schemas.md#notifytestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/portability` { #get_portability }

For each installed framework: can this workflow move to it, and which blocks stop or bend it.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_portability`, TypeScript `getPortability`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`PortabilityOut`](schemas.md#portabilityout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/refactor/inline` { #refactor_inline }

Refactor Inline

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `refactor_inline`, TypeScript `refactorInline`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`InlineRequest`](schemas.md#inlinerequest)

| Field | Type | Required | Description |
|---|---|---|---|
| `node_id` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RefactorOut`](schemas.md#refactorout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/refactor/subgraph` { #refactor_to_subgraph }

Refactor To Subgraph

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `refactor_to_subgraph`, TypeScript `refactorToSubgraph`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`SubgraphRequest`](schemas.md#subgraphrequest)

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string or null |  |  |
| `node_ids` | array of string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RefactorOut`](schemas.md#refactorout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/spend` { #get_spend }

What the workflow's runs spent today and this month (UTC), against its day and month budgets, and its latest
cost alerts.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_spend`, TypeScript `getSpend`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SpendOut`](schemas.md#spendout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/validate` { #validate_workflow }

Validate Workflow

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `validate_workflow`, TypeScript `validateWorkflow`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`Diagnostic`](schemas.md#diagnostic) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
