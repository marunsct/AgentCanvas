<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: events

The 3 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/projects/{project_id}/events`](#event_log) | `event_log` |
| [`POST /v1/projects/{project_id}/events`](#send_event) | `send_event` |
| [`POST /v1/projects/{project_id}/events/dry-run`](#dry_run) | `dry_run` |

## `GET /v1/projects/{project_id}/events` { #event_log }

The project's events, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`, `Link`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `event_log` (every page: `iter_event_log`), TypeScript `eventLog`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |
| `before` | query | string or null |  | **Deprecated.** the id of the last event of the previous page: use `cursor` |
| `type` | query | string or null |  | only events of this type |
| `status` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`EventLogOut`](schemas.md#eventlogout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/events` { #send_event }

Deliver an event: matching handlers run and the actions they record are performed.

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `send_event`, TypeScript `sendEvent`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`EventIn`](schemas.md#eventin)

| Field | Type | Required | Description |
|---|---|---|---|
| `data` | object |  |  |
| `type` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`. | object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/events/dry-run` { #dry_run }

Replay an event against the handlers and show what they *would* do — nothing is started or logged.

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `dry_run`, TypeScript `dryRun`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`EventIn`](schemas.md#eventin)

| Field | Type | Required | Description |
|---|---|---|---|
| `data` | object |  |  |
| `type` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
