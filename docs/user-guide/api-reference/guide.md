<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: guide

The 3 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/guide`](#list_guide) | `list_guide` |
| [`GET /v1/guide/search`](#search_guide) | `search_guide` |
| [`GET /v1/guide/{page}`](#guide_page) | `guide_page` |

## `GET /v1/guide` { #list_guide }

The guide's pages, the introduction first.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_guide`, TypeScript `listGuide`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`GuidePageRef`](schemas.md#guidepageref) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/guide/search` { #search_guide }

The sections that best match the words of `q`, best first (the search the Copilot uses).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `search_guide`, TypeScript `searchGuide`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `q` | query | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`GuideHit`](schemas.md#guidehit) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/guide/{page}` { #guide_page }

Guide Page

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `guide_page`, TypeScript `guidePage`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `page` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GuidePage`](schemas.md#guidepage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
