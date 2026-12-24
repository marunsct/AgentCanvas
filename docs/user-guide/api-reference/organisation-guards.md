<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: organisation guards

The 12 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/org/guard-connections`](#list_guard_connections) | `list_guard_connections` |
| [`POST /v1/org/guard-connections`](#create_guard_connection) | `create_guard_connection` |
| [`PATCH /v1/org/guard-connections/{conn_id}`](#update_guard_connection) | `update_guard_connection` |
| [`DELETE /v1/org/guard-connections/{conn_id}`](#delete_guard_connection) | `delete_guard_connection` |
| [`POST /v1/org/guard-connections/{conn_id}/test`](#test_guard_connection) | `test_guard_connection` |
| [`GET /v1/org/guards`](#list_org_guards) | `list_org_guards` |
| [`POST /v1/org/guards`](#create_org_guard) | `create_org_guard` |
| [`GET /v1/org/guards/events`](#org_guard_events) | `org_guard_events` |
| [`GET /v1/org/guards/options`](#org_guard_options) | `org_guard_options` |
| [`PUT /v1/org/guards/{guard_id}`](#replace_org_guard) | `replace_org_guard` |
| [`DELETE /v1/org/guards/{guard_id}`](#delete_org_guard) | `delete_org_guard` |
| [`POST /v1/org/guards/{guard_id}/try`](#try_org_guard) | `try_org_guard` |

## `GET /v1/org/guard-connections` { #list_guard_connections }

The organisation's guard connections, by name (keys are never returned: only which are set).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_guard_connections` (every page: `iter_list_guard_connections`), TypeScript `listGuardConnections`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`GuardConnectionOut`](schemas.md#guardconnectionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/guard-connections` { #create_guard_connection }

Add a guard connection (admins). Its key is kept encrypted with the organisation's data key.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `create_guard_connection`, TypeScript `createGuardConnection`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`GuardConnectionIn`](schemas.md#guardconnectionin)

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object |  | presidio: endpoint, language, entities, score_threshold, strategy (redact\|mask\|hash), allow_private_network. bedrock: region, guardrail_id, guardrail_version. azure: endpoint, check (harm\|prompt_shield), categories, severity (0-7). webhook: url, allow_private_network. All: timeout_s |
| `name` | string | yes | how guards and External safety check blocks name it, e.g. Presidio |
| `provider` | one of `"presidio"`, `"bedrock"`, `"azure"`, `"webhook"` | yes | presidio: a Presidio analyzer; bedrock: an Amazon Bedrock guardrail; azure: an Azure AI Content Safety resource; webhook: your own checking service |
| `secret` | object of string |  | presidio, webhook: token (a bearer token, optional); bedrock: access_key_id and secret_access_key (and session_token), or api_key; azure: key |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`GuardConnectionOut`](schemas.md#guardconnectionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/org/guard-connections/{conn_id}` { #update_guard_connection }

Rename a guard connection, change its settings or set its keys (one left out stays). A change makes it
untested. Changing where it sends text needs its key again: a key must not follow it to another address.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `update_guard_connection`, TypeScript `updateGuardConnection`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `conn_id` | path | string | yes |  |

**Body** (`application/json`, required): [`GuardConnectionPatch`](schemas.md#guardconnectionpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object or null |  | the whole of its settings (replaces them) |
| `name` | string or null |  |  |
| `secret` | object of string or null |  | secrets to set; one left out stays, an empty value removes it |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GuardConnectionOut`](schemas.md#guardconnectionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/guard-connections/{conn_id}` { #delete_guard_connection }

Delete a guard connection no guard uses. External safety check blocks that name it stop their runs until
another has its name.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `delete_guard_connection`, TypeScript `deleteGuardConnection`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `conn_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/guard-connections/{conn_id}/test` { #test_guard_connection }

Send the service a harmless test sentence and check that it answers (admins).

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `test_guard_connection`, TypeScript `testGuardConnection`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `conn_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GuardTestOut`](schemas.md#guardtestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/guards` { #list_org_guards }

The organisation's guards: checked on every run they cover, whatever the workflow says.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_org_guards` (every page: `iter_list_org_guards`), TypeScript `listOrgGuards`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`OrgGuardOut`](schemas.md#orgguardout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/guards` { #create_org_guard }

Add a guard (admins). The next run start on this server checks it.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `create_org_guard`, TypeScript `createOrgGuard`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`OrgGuardIn`](schemas.md#orgguardin)

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | one of `"block"`, `"redact"`, `"flag"` | yes | block: stop it; redact: hide what was found; flag: note it and go on |
| `connection_id` | string or null |  | an outside provider's guard connection |
| `description` | string |  | Default `""`. |
| `enabled` | boolean |  | Default `true`. |
| `environments` | array of string |  | where it applies: deployment environments, and 'draft' for draft runs; []: everywhere |
| `fail_open` | boolean |  | when its service cannot answer: true lets the text through, false (safer) stops it Default `false`. |
| `name` | string | yes | shown when it blocks something, e.g. No customer data in answers |
| `projects` | array of string |  | the projects it applies to; []: all |
| `provider` | one of `"pii"`, `"injection"`, `"moderation"`, `"presidio"`, `"bedrock"`, `"azure"`, `"webhook"` | yes | pii, injection or moderation (built in), or an outside service |
| `settings` | [`GuardSettings`](schemas.md#guardsettings) |  | what a built-in provider looks for |
| `stage` | one of `"input"`, `"output"`, `"tool_result"`, `"retrieval"` | yes | input: what people send in; output: what the AI sends out (its answers, and what steps send); tool_result: what tools give an agent and what steps bring in; retrieval: what knowledge searches find |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`OrgGuardOut`](schemas.md#orgguardout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/guards/events` { #org_guard_events }

What the guards decided: counts by guard, stage and outcome, and the newest decisions (never a checked text).
Kept as long as the organisation keeps conversations.

- **Sign-in:** permission `audit.read` (built-in roles from admin up)
- **Clients:** Python `org_guard_events`, TypeScript `orgGuardEvents`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `days` | query | integer |  | how far back the counts go |
| `outcome` | query | one of `"pass"`, `"flagged"`, `"redacted"`, `"blocked"`, `"error"` or null |  |  |
| `stage` | query | string or null |  |  |
| `limit` | query | integer |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GuardEventsOut`](schemas.md#guardeventsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/guards/options` { #org_guard_options }

The stages, providers, actions and kinds a guard may be set to, for the Safety page's pickers.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `org_guard_options`, TypeScript `orgGuardOptions`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GuardOptionsOut`](schemas.md#guardoptionsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/guards/{guard_id}` { #replace_org_guard }

Change a guard (admins): the whole of it.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `replace_org_guard`, TypeScript `replaceOrgGuard`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `guard_id` | path | string | yes |  |

**Body** (`application/json`, required): [`OrgGuardIn`](schemas.md#orgguardin)

| Field | Type | Required | Description |
|---|---|---|---|
| `action` | one of `"block"`, `"redact"`, `"flag"` | yes | block: stop it; redact: hide what was found; flag: note it and go on |
| `connection_id` | string or null |  | an outside provider's guard connection |
| `description` | string |  | Default `""`. |
| `enabled` | boolean |  | Default `true`. |
| `environments` | array of string |  | where it applies: deployment environments, and 'draft' for draft runs; []: everywhere |
| `fail_open` | boolean |  | when its service cannot answer: true lets the text through, false (safer) stops it Default `false`. |
| `name` | string | yes | shown when it blocks something, e.g. No customer data in answers |
| `projects` | array of string |  | the projects it applies to; []: all |
| `provider` | one of `"pii"`, `"injection"`, `"moderation"`, `"presidio"`, `"bedrock"`, `"azure"`, `"webhook"` | yes | pii, injection or moderation (built in), or an outside service |
| `settings` | [`GuardSettings`](schemas.md#guardsettings) |  | what a built-in provider looks for |
| `stage` | one of `"input"`, `"output"`, `"tool_result"`, `"retrieval"` | yes | input: what people send in; output: what the AI sends out (its answers, and what steps send); tool_result: what tools give an agent and what steps bring in; retrieval: what knowledge searches find |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OrgGuardOut`](schemas.md#orgguardout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/guards/{guard_id}` { #delete_org_guard }

Delete a guard (admins); its past decisions stay on the Safety page.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `delete_org_guard`, TypeScript `deleteOrgGuard`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `guard_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/guards/{guard_id}/try` { #try_org_guard }

Check a sample text with a guard, as it would at its stage (admins): nothing is kept or counted.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `try_org_guard`, TypeScript `tryOrgGuard`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `guard_id` | path | string | yes |  |

**Body** (`application/json`, required): [`GuardTryIn`](schemas.md#guardtryin)

| Field | Type | Required | Description |
|---|---|---|---|
| `text` | string | yes | a sample text to check (not kept) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GuardTryOut`](schemas.md#guardtryout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
