<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: secrets

The 3 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/projects/{project_id}/secrets`](#list_secrets) | `list_secrets` |
| [`PUT /v1/projects/{project_id}/secrets/{name}`](#put_secret) | `put_secret` |
| [`DELETE /v1/projects/{project_id}/secrets/{name}`](#delete_secret) | `delete_secret` |

## `GET /v1/projects/{project_id}/secrets` { #list_secrets }

List Secrets

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_secrets` (every page: `iter_list_secrets`), TypeScript `listSecrets`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`SecretOut`](schemas.md#secretout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/secrets/{name}` { #put_secret }

Put Secret

- **Sign-in:** permission `secrets.manage` (built-in roles from builder up)
- **Clients:** Python `put_secret`, TypeScript `putSecret`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `name` | path | string | yes | a variable-safe name |
| `environment` | query | string or null |  | the environment whose own value this is (e.g. prod); left out: the value for every environment |

**Body** (`application/json`, required): [`SecretIn`](schemas.md#secretin)

| Field | Type | Required | Description |
|---|---|---|---|
| `reference` | string or null |  | read the value from a secret manager instead: vault://&lt;mount&gt;/&lt;path&gt;#&lt;field&gt;, azurekv://&lt;vault&gt;/&lt;name&gt;, awssm://&lt;region&gt;/&lt;name&gt;[#&lt;key&gt;] or gcpsm://&lt;project&gt;/&lt;secret&gt;[#&lt;key&gt;], as far as the server allows (AGENTCANVAS_SECRET_REFS); it is read once when saved |
| `rotate_after_days` | integer or null |  | remind to rotate it this many days after it is set; null: the organisation's |
| `value` | string or null |  | at most 64 KB (a key, a token, a certificate or a JSON key file) |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}/secrets/{name}` { #delete_secret }

Delete Secret

- **Sign-in:** permission `secrets.manage` (built-in roles from builder up)
- **Clients:** Python `delete_secret`, TypeScript `deleteSecret`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `name` | path | string | yes | a variable-safe name |
| `environment` | query | string or null |  | the environment whose own value this is (e.g. prod); left out: the value for every environment |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
