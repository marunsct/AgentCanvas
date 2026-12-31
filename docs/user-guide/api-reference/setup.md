<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: setup

The 6 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/projects/{project_id}/setup`](#get_setup) | `get_setup` |
| [`PUT /v1/projects/{project_id}/setup`](#put_setup) | `put_setup` |
| [`GET /v1/projects/{project_id}/setup/reach`](#model_reach) | `model_reach` |
| [`POST /v1/projects/{project_id}/setup/server-models`](#server_models) | `server_models` |
| [`POST /v1/projects/{project_id}/setup/skip`](#skip_setup) | `skip_setup` |
| [`POST /v1/projects/{project_id}/setup/test`](#test_model) | `test_model` |

## `GET /v1/projects/{project_id}/setup` { #get_setup }

Get Setup

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_setup`, TypeScript `getSetup`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SetupOut`](schemas.md#setupout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/setup` { #put_setup }

Save the default model (and its key as a project secret, for which the caller must be allowed to manage
secrets) and mark setup as done. A model the organisation does not allow (Settings &gt; Models) is refused. Drafts
whose blocks follow the project's model use it from their next run; published versions keep the model they were
saved with (`GET .../setup/reach` lists them).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `put_setup`, TypeScript `putSetup`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`SetupIn`](schemas.md#setupin)

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | string or null |  | stored as a project secret; omit to keep |
| `base_url` | string or null |  |  |
| `model` | string | yes | provider:model, e.g. ollama:llama3.3 |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SetupOut`](schemas.md#setupout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/setup/reach` { #model_reach }

What a change of the project's model reaches: how many drafts follow it, and the live deployments with blocks
that did, with the model each version kept (`current` false: publish the workflow again to use the project's
model as it is now).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `model_reach`, TypeScript `modelReach`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ModelReach`](schemas.md#modelreach) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/setup/server-models` { #server_models }

The models a local server (Ollama, LM Studio, vLLM, llama.cpp) or an OpenAI-compatible API offers, read from
its model list (`/api/tags` for Ollama, `/models` otherwise), so the model name can be picked instead of typed.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `server_models`, TypeScript `serverModels`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ServerModelsIn`](schemas.md#servermodelsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | string or null |  | used for this request only; omit to use the saved key |
| `base_url` | string or null |  |  |
| `provider` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ServerModelsOut`](schemas.md#servermodelsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/setup/skip` { #skip_setup }

Hide the setup prompt without choosing a model (templates keep their own models).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `skip_setup`, TypeScript `skipSetup`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SetupOut`](schemas.md#setupout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/setup/test` { #test_model }

Send one short message to the model with these settings (nothing is saved). Errors say the error's class,
the HTTP status and a hint, never the server's answer.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `test_model`, TypeScript `testModel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`SetupIn`](schemas.md#setupin)

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | string or null |  | stored as a project secret; omit to keep |
| `base_url` | string or null |  |  |
| `model` | string | yes | provider:model, e.g. ollama:llama3.3 |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SetupTestOut`](schemas.md#setuptestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
