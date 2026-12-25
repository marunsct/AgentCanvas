<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: tokens

The 5 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/me/tokens`](#my_tokens) | `my_tokens` |
| [`POST /v1/me/tokens`](#create_token) | `create_token` |
| [`DELETE /v1/me/tokens/{token_id}`](#revoke_my_token) | `revoke_my_token` |
| [`GET /v1/org/tokens`](#org_tokens) | `org_tokens` |
| [`DELETE /v1/org/tokens/{token_id}`](#revoke_org_token) | `revoke_org_token` |

## `GET /v1/me/tokens` { #my_tokens }

Your API tokens in this organisation, newest first (revoked ones too, marked); a page at a time with `limit`
and `cursor` (`X-Next-Cursor`, `Link`).

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `my_tokens` (every page: `iter_my_tokens`), TypeScript `myTokens`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer or null |  | at most this many (default: every token) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`TokenOut`](schemas.md#tokenout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/me/tokens` { #create_token }

Make an API token that acts as you in this organisation (`Authorization: Bearer act_…`).

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `create_token`, TypeScript `createToken`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`TokenIn`](schemas.md#tokenin)

| Field | Type | Required | Description |
|---|---|---|---|
| `environments` | array of string or null |  | where it may publish, promote, roll back or take down; null: anywhere |
| `expires_in_days` | integer or null |  | null: never expires Default `90`. |
| `name` | string | yes | what the token is for, e.g. 'CI pipeline' |
| `project_ids` | array of string or null |  | the projects it sees (of yours); null: all you see |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` or null |  | the most it may do; default: your role now |
| `scopes` | array of string or null |  | the permissions it may use (of its role's); null: all of them. ['operator'] alone: the operator API only, for the service's operators |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`TokenCreated`](schemas.md#tokencreated) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/me/tokens/{token_id}` { #revoke_my_token }

Revoke one of your tokens: it stops working at once.

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `revoke_my_token`, TypeScript `revokeMyToken`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/tokens` { #org_tokens }

Every member's API tokens in this organisation (admins); a page at a time with `limit` and `cursor`
(`X-Next-Cursor`, `Link`).

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `org_tokens` (every page: `iter_org_tokens`), TypeScript `orgTokens`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer or null |  | at most this many (default: every token) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`TokenOut`](schemas.md#tokenout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/tokens/{token_id}` { #revoke_org_token }

Revoke any member's token (admins), e.g. one that leaked.

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `revoke_org_token`, TypeScript `revokeOrgToken`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
