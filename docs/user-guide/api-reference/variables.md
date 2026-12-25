<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: variables

The 3 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/projects/{project_id}/variables`](#list_variables) | `list_variables` |
| [`PUT /v1/projects/{project_id}/variables/{name}`](#put_variable) | `put_variable` |
| [`DELETE /v1/projects/{project_id}/variables/{name}`](#delete_variable) | `delete_variable` |

## `GET /v1/projects/{project_id}/variables` { #list_variables }

The project's variables: each value for every environment and each environment's own, by name.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_variables` (every page: `iter_list_variables`), TypeScript `listVariables`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`VariableOut`](schemas.md#variableout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/variables/{name}` { #put_variable }

Set a variable's value for every environment, or (with `environment`) that environment's own.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `put_variable`, TypeScript `putVariable`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `name` | path | string | yes | an UPPER_SNAKE_CASE name, e.g. CRM_URL |
| `environment` | query | string or null |  | the environment whose own value this is (e.g. prod); left out: the value for every environment |

**Body** (`application/json`, required): [`VariableIn`](schemas.md#variablein)

| Field | Type | Required | Description |
|---|---|---|---|
| `value` | string | yes | shown to everyone in the project: no keys or passwords |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`VariableOut`](schemas.md#variableout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}/variables/{name}` { #delete_variable }

Delete a variable's value for every environment, or (with `environment`) that environment's own.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `delete_variable`, TypeScript `deleteVariable`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `name` | path | string | yes | an UPPER_SNAKE_CASE name, e.g. CRM_URL |
| `environment` | query | string or null |  | the environment whose own value this is (e.g. prod); left out: the value for every environment |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
