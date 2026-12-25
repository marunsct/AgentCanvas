<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: memory

The 4 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/memory/items`](#items) | `items` |
| [`DELETE /v1/memory/items`](#delete_item) | `delete_item` |
| [`GET /v1/memory/namespaces`](#namespaces) | `namespaces` |
| [`DELETE /v1/memory/namespaces`](#erase) | `erase` |

## `GET /v1/memory/items` { #items }

Items

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `items` (every page: `iter_items`), TypeScript `items`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `namespace` | query | string | yes |  |
| `q` | query | string or null |  |  |
| `limit` | query | integer |  | at most this many |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`MemoryItem`](schemas.md#memoryitem) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/memory/items` { #delete_item }

Delete one memory. Refused (409 `legal-hold`) while a legal hold keeps its namespace.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `delete_item`, TypeScript `deleteItem`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `namespace` | query | string | yes |  |
| `key` | query | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/memory/namespaces` { #namespaces }

Namespaces

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `namespaces` (every page: `iter_namespaces`), TypeScript `namespaces`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `prefix` | query | string |  |  |
| `limit` | query | integer |  | at most this many |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`NamespaceOut`](schemas.md#namespaceout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/memory/namespaces` { #erase }

Delete every memory under a namespace prefix (e.g. all of one user's memories). Refused (409 `legal-hold`)
while a legal hold keeps any namespace under it: the whole organisation, or a member or end user it names.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `erase`, TypeScript `erase`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `namespace` | query | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
