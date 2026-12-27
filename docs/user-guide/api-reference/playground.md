<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: playground

The 3 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/projects/{project_id}/playground/chat`](#chat) | `chat` |
| [`POST /v1/projects/{project_id}/playground/chat/stream`](#chat_stream) | `chat_stream` |
| [`POST /v1/projects/{project_id}/playground/workflow`](#make_workflow) | `make_workflow` |

## `POST /v1/projects/{project_id}/playground/chat` { #chat }

One answer from the model to the conversation so far (nothing is saved).

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `chat`, TypeScript `chat`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ChatIn`](schemas.md#chatin)

| Field | Type | Required | Description |
|---|---|---|---|
| `messages` | array of [`Message`](schemas.md#message) | yes |  |
| `model` | string or null |  | provider:model; omitted: the project's default |
| `system_prompt` | string |  | Default `""`. |
| `temperature` | number or null |  |  |
| `tools` | array of string |  | workspace tools the model may call, by `import_path` (GET .../workspace/catalog) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ChatOut`](schemas.md#chatout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/playground/chat/stream` { #chat_stream }

The answer as it is generated, as server-sent events: `delta` {text} pieces, then `done` {reply, model,
usage}, or `error` {message}. Nothing is saved. With `tools` the model answers in whole after its tool calls:
a `tool` {name, args, result} event for each call, then the answer as one `delta`.

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `chat_stream`, TypeScript `chatStream`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ChatIn`](schemas.md#chatin)

| Field | Type | Required | Description |
|---|---|---|---|
| `messages` | array of [`Message`](schemas.md#message) | yes |  |
| `model` | string or null |  | provider:model; omitted: the project's default |
| `system_prompt` | string |  | Default `""`. |
| `temperature` | number or null |  |  |
| `tools` | array of string |  | workspace tools the model may call, by `import_path` (GET .../workspace/catalog) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/playground/workflow` { #make_workflow }

A workflow with one agent step that has the playground's instructions, model and tools.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `make_workflow`, TypeScript `makeWorkflow`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`WorkflowIn`](schemas.md#workflowin)

| Field | Type | Required | Description |
|---|---|---|---|
| `model` | string or null |  |  |
| `name` | string |  | Default `"Playground assistant"`. |
| `system_prompt` | string |  | Default `""`. |
| `temperature` | number or null |  |  |
| `tools` | array of string |  | become Python tool blocks |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`WorkflowOut`](schemas.md#workflowout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
