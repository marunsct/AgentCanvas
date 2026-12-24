<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: action connections

The 5 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/projects/{project_id}/action-connections`](#list_action_connections) | `list_action_connections` |
| [`POST /v1/projects/{project_id}/action-connections`](#create_action_connection) | `create_action_connection` |
| [`PATCH /v1/projects/{project_id}/action-connections/{conn_id}`](#update_action_connection) | `update_action_connection` |
| [`DELETE /v1/projects/{project_id}/action-connections/{conn_id}`](#delete_action_connection) | `delete_action_connection` |
| [`POST /v1/projects/{project_id}/action-connections/{conn_id}/test`](#test_action_connection) | `test_action_connection` |

## `GET /v1/projects/{project_id}/action-connections` { #list_action_connections }

The project's action connections, by name (secrets are never returned: only which are set).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_action_connections` (every page: `iter_list_action_connections`), TypeScript `listActionConnections`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ActionConnectionOut`](schemas.md#actionconnectionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/action-connections` { #create_action_connection }

Add a connection. Its secret is kept encrypted with the organisation's data key.

- **Sign-in:** permission `connections.manage` (built-in roles from builder up)
- **Clients:** Python `create_action_connection`, TypeScript `createActionConnection`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ActionConnectionIn`](schemas.md#actionconnectionin)

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object |  | smtp: host, port, security (starttls\|tls\|none), username, from. http_auth: scheme (bearer\|api_key\|basic), hosts (where the key may be sent), header (api_key), username (basic), test_url. slack_webhook, teams_webhook: channel (shown only). slack_bot: channel (where steps post unless they say). webhook: allow_private_network. imap: host, port, security (tls\|starttls), username, address (where people send mail; the user name when it is an address). The host of a webhook's address is kept as host. |
| `environment` | string or null |  | the environment this is the connection of (e.g. prod), replacing every environment's of the same name there; null: every environment's |
| `kind` | one of `"smtp"`, `"http_auth"`, `"slack_webhook"`, `"slack_bot"`, `"teams_webhook"`, `"webhook"`, `"imap"` | yes | smtp: an e-mail server; http_auth: how to sign in to a web API; slack_webhook: a Slack incoming webhook; slack_bot: a Slack app's bot token; teams_webhook: a Teams workflow webhook; webhook: any address that takes messages and rows as JSON (Zapier, Make, Power Automate…); imap: a mailbox e-mail triggers read |
| `name` | string | yes | how steps name it, e.g. Support mailbox |
| `secret` | object of string |  | smtp: password; http_auth: token (bearer, api_key) or password (basic); slack_webhook, teams_webhook: url; slack_bot: token (xoxb-…); webhook: url and an optional token (sent as a bearer token); imap: password |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`ActionConnectionOut`](schemas.md#actionconnectionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/projects/{project_id}/action-connections/{conn_id}` { #update_action_connection }

Rename a connection, change its settings or set its secrets (one left out stays). A change makes it untested.

- **Sign-in:** permission `connections.manage` (built-in roles from builder up)
- **Clients:** Python `update_action_connection`, TypeScript `updateActionConnection`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `conn_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ActionConnectionPatch`](schemas.md#actionconnectionpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object or null |  | the whole of its settings (replaces them) |
| `name` | string or null |  |  |
| `secret` | object of string or null |  | secrets to set; one left out stays as it is, an empty value removes it |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ActionConnectionOut`](schemas.md#actionconnectionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}/action-connections/{conn_id}` { #delete_action_connection }

Delete a connection: steps that name it stop working until another has its name.

- **Sign-in:** permission `connections.manage` (built-in roles from builder up)
- **Clients:** Python `delete_action_connection`, TypeScript `deleteActionConnection`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `conn_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/action-connections/{conn_id}/test` { #test_action_connection }

Try the connection without sending anything: sign in to the mail server, call the API's test address, ask Slack
who a bot token is, send a Slack webhook an empty message (which it refuses without posting), or check a webhook's
address.

- **Sign-in:** permission `connections.manage` (built-in roles from builder up)
- **Clients:** Python `test_action_connection`, TypeScript `testActionConnection`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `conn_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ActionConnectionTest`](schemas.md#actionconnectiontest) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
