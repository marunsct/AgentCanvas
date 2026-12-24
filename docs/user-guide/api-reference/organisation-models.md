<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: organisation models

The 8 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/org/models`](#list_org_models) | `list_org_models` |
| [`PUT /v1/org/models`](#put_org_model) | `put_org_model` |
| [`PUT /v1/org/models/approval`](#put_model_approval) | `put_model_approval` |
| [`GET /v1/org/models/retiring`](#retiring_models_report) | `retiring_models_report` |
| [`POST /v1/org/models/retiring/replace`](#replace_retiring_model) | `replace_retiring_model` |
| [`PUT /v1/org/models/settings`](#put_model_registry_settings) | `put_model_registry_settings` |
| [`GET /v1/org/models/stats`](#org_model_stats) | `org_model_stats` |
| [`DELETE /v1/org/models/{org_model_id}`](#delete_org_model) | `delete_org_model` |

## `GET /v1/org/models` { #list_org_models }

Every model the organisation can use: the catalogue's, as the organisation changed them, and its own; with
prices, dates, regions, and whether each is approved or blocked.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_org_models`, TypeScript `listOrgModels`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OrgModelsOut`](schemas.md#orgmodelsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/models` { #put_org_model }

Add a model of the organisation's own, or set what it says of a catalogue model (admins). The body is the
whole entry: what it leaves out keeps the catalogue's value.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `put_org_model`, TypeScript `putOrgModel`

**Body** (`application/json`, required): [`OrgModelIn`](schemas.md#orgmodelin)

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

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OrgModelOut`](schemas.md#orgmodelout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/models/approval` { #put_model_approval }

Approve or block one model (admins), on the organisation's approved lists. Approving the first model starts a
list: from then on only approved models are allowed. Taking off the last one would approve every model again,
so it is refused (clear the list in Settings &gt; Policies to mean that).

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `put_model_approval`, TypeScript `putModelApproval`

**Body** (`application/json`, required): [`ApprovalIn`](schemas.md#approvalin)

| Field | Type | Required | Description |
|---|---|---|---|
| `approved` | boolean or null |  | true: on the approved list; false: off it; null: unchanged |
| `blocked` | boolean or null |  | true: refused whatever the list says; null: unchanged |
| `model_id` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OrgModelsOut`](schemas.md#orgmodelsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/models/retiring` { #retiring_models_report }

Which workflows of every project use a model that retires (admins): their drafts, their published versions,
and the projects whose model it is; soonest first.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `retiring_models_report`, TypeScript `retiringModelsReport`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RetiringReportOut`](schemas.md#retiringreportout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/models/retiring/replace` { #replace_retiring_model }

Replace a retiring model in the drafts of the organisation's workflows (admins): as their model, a backup
model or one to pick from. Each draft is saved as an edit; what is published changes when it is published
again. Blocks that follow their project's model are left alone.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `replace_retiring_model`, TypeScript `replaceRetiringModel`

**Body** (`application/json`, required): [`ReplaceModelIn`](schemas.md#replacemodelin)

| Field | Type | Required | Description |
|---|---|---|---|
| `model` | string | yes | the retiring model |
| `replacement` | string or null |  | the model to use instead; default: the one the registry names |
| `workflow_ids` | array of string or null |  | only these workflows; default: every workflow whose draft uses it |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ReplaceModelOut`](schemas.md#replacemodelout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/models/settings` { #put_model_registry_settings }

How a model without a price is counted (admins): ignore, price (at `unpriced_price`) or refuse. A field left
out keeps its value.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `put_model_registry_settings`, TypeScript `putModelRegistrySettings`

**Body** (`application/json`, required): [`RegistrySettingsIn`](schemas.md#registrysettingsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `unpriced` | one of `"ignore"`, `"price"`, `"refuse"` or null |  | a model without a price: ignore (its calls count nothing), price (charge unpriced_price), refuse (a run under a USD limit that may call it is refused) |
| `unpriced_price` | array of any or null |  | [input, output] USD per million tokens |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OrgModelsOut`](schemas.md#orgmodelsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/models/stats` { #org_model_stats }

What the organisation measured of each model lately: how many calls its runs made and how long they took,
and how its deployment runs were rated. A model block whose 'Pick by' is fastest compares the times; one whose is
best_quality compares its models' scores within its own workflow, by the same evaluators, not these.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `org_model_stats`, TypeScript `orgModelStats`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ModelMeasuresOut`](schemas.md#modelmeasuresout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/models/{org_model_id}` { #delete_org_model }

Remove the organisation's entry (admins): a catalogue model is as the catalogue has it again, a model of its
own is gone. Its place on the approved or blocked list is left as it is (Settings &gt; Policies shows it).

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `delete_org_model`, TypeScript `deleteOrgModel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `org_model_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
