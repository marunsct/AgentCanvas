<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: service accounts

The 9 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/auth/token-exchange`](#token_exchange) | `token_exchange` |
| [`GET /v1/org/service-accounts`](#list_service_accounts) | `list_service_accounts` |
| [`POST /v1/org/service-accounts`](#create_service_account) | `create_service_account` |
| [`GET /v1/org/service-accounts/{sa_id}`](#get_service_account) | `get_service_account` |
| [`PATCH /v1/org/service-accounts/{sa_id}`](#update_service_account) | `update_service_account` |
| [`DELETE /v1/org/service-accounts/{sa_id}`](#delete_service_account) | `delete_service_account` |
| [`GET /v1/org/service-accounts/{sa_id}/tokens`](#list_service_account_tokens) | `list_service_account_tokens` |
| [`POST /v1/org/service-accounts/{sa_id}/tokens`](#create_service_account_token) | `create_service_account_token` |
| [`DELETE /v1/org/service-accounts/{sa_id}/tokens/{token_id}`](#revoke_service_account_token) | `revoke_service_account_token` |

## `POST /v1/auth/token-exchange` { #token_exchange }

Trade a workload's own identity token (GitHub Actions' OIDC token, a Kubernetes service account's) for a
one-hour token of a service account that trusts it. No sign-in: the identity token is the credential. Every
exchange is in the organisation's audit log, with the token's issuer and subject. An identity token is traded
once: ask the platform for a new one for the next exchange.

- **Sign-in:** the workload's own identity token, in the body
- **Clients:** Python `token_exchange`, TypeScript `tokenExchange`

**Body** (`application/json`, required): [`TokenExchangeIn`](schemas.md#tokenexchangein)

| Field | Type | Required | Description |
|---|---|---|---|
| `environments` | array of string or null |  |  |
| `project_ids` | array of string or null |  |  |
| `scopes` | array of string or null |  | narrower than the account's, if wanted |
| `service_account_id` | string | yes |  |
| `subject_token` | string | yes | the workload's own identity token (a JWT), e.g. GitHub Actions' or a Kubernetes service account's |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TokenExchangeOut`](schemas.md#tokenexchangeout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/service-accounts` { #list_service_accounts }

The organisation's service accounts, by name (admins).

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `list_service_accounts` (every page: `iter_list_service_accounts`), TypeScript `listServiceAccounts`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ServiceAccountOut`](schemas.md#serviceaccountout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/service-accounts` { #create_service_account }

A service account: an identity for CI and workloads with a role, and optionally the permissions, projects and
environments it is confined to, and the outside identity tokens it trusts. Nobody gives one more than they have.

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `create_service_account`, TypeScript `createServiceAccount`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ServiceAccountIn`](schemas.md#serviceaccountin)

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | Default `""`. |
| `environments` | array of string or null |  | where it may release; null: anywhere |
| `federations` | array of [`FederationRule`](schemas.md#federationrule) |  |  |
| `name` | string | yes |  |
| `project_ids` | array of string or null |  | projects it sees; null: all |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` |  | Default `"builder"`. |
| `scopes` | array of string or null |  | permissions it may use; null: all of its role's |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`ServiceAccountOut`](schemas.md#serviceaccountout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/service-accounts/{sa_id}` { #get_service_account }

Get Service Account

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `get_service_account`, TypeScript `getServiceAccount`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `sa_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ServiceAccountOut`](schemas.md#serviceaccountout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/org/service-accounts/{sa_id}` { #update_service_account }

Change an account; its tokens follow at once (a narrower role, scope or project list applies to them too).

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `update_service_account`, TypeScript `updateServiceAccount`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `sa_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ServiceAccountChange`](schemas.md#serviceaccountchange)

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string or null |  |  |
| `disabled` | boolean or null |  | true: every token of the account stops working at once |
| `environments` | array of string or null |  |  |
| `federations` | array of [`FederationRule`](schemas.md#federationrule) or null |  |  |
| `name` | string or null |  |  |
| `project_ids` | array of string or null |  |  |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` or null |  |  |
| `scopes` | array of string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ServiceAccountOut`](schemas.md#serviceaccountout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/service-accounts/{sa_id}` { #delete_service_account }

Delete an account and its tokens (they stop at once). What it did stays attributed to it.

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `delete_service_account`, TypeScript `deleteServiceAccount`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `sa_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/service-accounts/{sa_id}/tokens` { #list_service_account_tokens }

The account's tokens, newest first: revoked, expired and exchanged ones too.

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `list_service_account_tokens` (every page: `iter_list_service_account_tokens`), TypeScript `listServiceAccountTokens`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `sa_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ServiceAccountTokenOut`](schemas.md#serviceaccounttokenout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/service-accounts/{sa_id}/tokens` { #create_service_account_token }

A token of the account (`Authorization: Bearer acs_…`), within the account's role and limits.

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `create_service_account_token`, TypeScript `createServiceAccountToken`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `sa_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ServiceAccountTokenIn`](schemas.md#serviceaccounttokenin)

| Field | Type | Required | Description |
|---|---|---|---|
| `environments` | array of string or null |  | where it may release; null: anywhere |
| `expires_in_days` | integer or null |  | null: never expires Default `90`. |
| `name` | string | yes |  |
| `project_ids` | array of string or null |  | projects it sees; null: all |
| `role` | one of `"admin"`, `"builder"`, `"reviewer"`, `"viewer"`, `"user"` or null |  | the most it may do; default: the account's role |
| `scopes` | array of string or null |  | permissions it may use; null: all of its role's |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`ServiceAccountTokenCreated`](schemas.md#serviceaccounttokencreated) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/service-accounts/{sa_id}/tokens/{token_id}` { #revoke_service_account_token }

Revoke one of the account's tokens: it stops working at once.

- **Sign-in:** permission `tokens.manage` (built-in roles from admin up)
- **Clients:** Python `revoke_service_account_token`, TypeScript `revokeServiceAccountToken`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `sa_id` | path | string | yes |  |
| `token_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
