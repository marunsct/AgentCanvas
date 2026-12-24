<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: catalog

The 16 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/expressions/check`](#check_expression) | `check_expression` |
| [`GET /v1/frameworks`](#frameworks) | `frameworks` |
| [`GET /v1/ir-schema`](#ir_schema) | `ir_schema` |
| [`GET /v1/mcp-connectors`](#mcp_connectors) | `mcp_connectors` |
| [`GET /v1/mcp-registry`](#browse_registry) | `browse_registry` |
| [`POST /v1/mcp-registry/probe`](#probe_mcp_server) | `probe_mcp_server` |
| [`GET /v1/model-providers`](#model_providers) | `model_providers` |
| [`GET /v1/models`](#models) | `models` |
| [`GET /v1/node-types`](#node_types) | `node_types` |
| [`GET /v1/projects/{project_id}/chat-models`](#chat_models) | `chat_models` |
| [`GET /v1/projects/{project_id}/embedding-models`](#embedding_models) | `embedding_models` |
| [`GET /v1/projects/{project_id}/model-health`](#project_model_health) | `project_model_health` |
| [`POST /v1/projects/{project_id}/model-health/test`](#test_model_block) | `test_model_block` |
| [`POST /v1/projects/{project_id}/use-project-model`](#project_uses_project_model) | `project_uses_project_model` |
| [`GET /v1/templates`](#templates) | `templates` |
| [`POST /v1/workflows/{wf_id}/use-project-model`](#workflow_uses_project_model) | `workflow_uses_project_model` |

## `POST /v1/expressions/check` { #check_expression }

Check Expression

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `check_expression`, TypeScript `checkExpression`

**Body** (`application/json`, required): [`ExpressionCheck`](schemas.md#expressioncheck)

| Field | Type | Required | Description |
|---|---|---|---|
| `kind` | one of `"cel"`, `"template"` | yes |  |
| `source` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ExpressionResult`](schemas.md#expressionresult) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/frameworks` { #frameworks }

The frameworks this server can run workflows on: abilities and which blocks each runs, natively or by
emulation, and whether each one's runtime is set up here. The first one is the default for new workflows.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `frameworks`, TypeScript `frameworks`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`FrameworkOut`](schemas.md#frameworkout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/ir-schema` { #ir_schema }

JSON Schema of the Graph IR (the web app generates its TypeScript types from it).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `ir_schema`, TypeScript `irSchema`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/mcp-connectors` { #mcp_connectors }

The one-click connector gallery: curated MCP servers with their settings and the secrets they need.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `mcp_connectors`, TypeScript `mcpConnectors`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`McpConnector`](schemas.md#mcpconnector) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/mcp-registry` { #browse_registry }

Remote MCP servers from the MCP registry that an App connector block can use, ten minutes old at most. Each
says who published it, where it points and whether the organisation's approved connectors allow it; with the
organisation's registry set to `approved`, only those are listed. Nothing is added by listing it.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `browse_registry`, TypeScript `browseRegistry`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `search` | query | string |  | words in the server's name or description |
| `cursor` | query | string |  | the page after the one that gave this `next_cursor` |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RegistryPage`](schemas.md#registrypage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/mcp-registry/probe` { #probe_mcp_server }

How a remote MCP server signs in, asked of the server itself: none, each person signs in (OAuth: whether
AgentCanvas registers itself or an admin enters a client first), or a key in a header. Sends no credentials.

- **Sign-in:** permission `connections.manage` (built-in roles from builder up)
- **Clients:** Python `probe_mcp_server`, TypeScript `probeMcpServer`

**Body** (`application/json`, required): [`ProbeIn`](schemas.md#probein)

| Field | Type | Required | Description |
|---|---|---|---|
| `url` | string | yes | the remote MCP server's streamable HTTP address |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ProbeOut`](schemas.md#probeout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/model-providers` { #model_providers }

Model providers: the `provider:` prefixes a chat model can use, where each one's key comes from, and whether
this server has its integration installed.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `model_providers`, TypeScript `modelProviders`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`ProviderInfo`](schemas.md#providerinfo) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/models` { #models }

Models

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `models`, TypeScript `models`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`ModelInfo`](schemas.md#modelinfo) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/node-types` { #node_types }

Built-in node types, plus the project's workspace custom nodes when `project_id` is given.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `node_types`, TypeScript `nodeTypes`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`NodeManifest`](schemas.md#nodemanifest) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/chat-models` { #chat_models }

The chat models set up to answer in this project (judges, simulated users, AI blocks): the organisation's own
models among them, and none it does not allow (Settings &gt; Models).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `chat_models`, TypeScript `chatModels`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`ModelOption`](schemas.md#modeloption) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/embedding-models` { #embedding_models }

The embedding models a knowledge base can use here (chat models cannot embed, so they are left out).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `embedding_models`, TypeScript `embeddingModels`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`ModelOption`](schemas.md#modeloption) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/model-health` { #project_model_health }

Whether the project's model (or `model`, at its provider's own address or the project model's) can answer
here now: ready, no_key, unreachable, unknown or not_set. A block's own address is tried with Test connection.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `project_model_health`, TypeScript `projectModelHealth`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `model` | query | string or null |  | another model than the project's |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ModelHealth`](schemas.md#modelhealth) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/model-health/test` { #test_model_block }

Test connection on a model block: one short message with the block's model, address and key (a project
secret it names), as a run would send it. Nothing is saved. A slow answer from a busy local server is reported
as such, not as a failure.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `test_model_block`, TypeScript `testModelBlock`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ModelTestIn`](schemas.md#modeltestin)

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | object of string or null |  | {"$secret": NAME}: the key the block names |
| `base_url` | string or null |  |  |
| `model` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SetupTestOut`](schemas.md#setuptestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/use-project-model` { #project_uses_project_model }

Every model block of every workflow of the project follows the project's model from now on (offered when the
project's model changes). Each workflow is saved as an edit; one edited meanwhile is retried at its new version.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `project_uses_project_model`, TypeScript `projectUsesProjectModel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`UsedProjectModel`](schemas.md#usedprojectmodel) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/templates` { #templates }

The template gallery: each starter template with its category, tags, difficulty and a sample input; on
the hosted service or a server that runs workspace code in a sandbox, not those with a block that runs workspace
code inside the server (E041).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `templates`, TypeScript `templates`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`TemplateInfo`](schemas.md#templateinfo) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/use-project-model` { #workflow_uses_project_model }

Every model block of this workflow follows the project's model (Settings &gt; Models) from now on.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `workflow_uses_project_model`, TypeScript `workflowUsesProjectModel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `If-Match` | header | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`UsedProjectModel`](schemas.md#usedprojectmodel) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
