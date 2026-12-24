<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: presence

The 4 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/workflows/{wf_id}/presence`](#here) | `here` |
| [`POST /v1/workflows/{wf_id}/presence`](#heartbeat) | `heartbeat` |
| [`GET /v1/workflows/{wf_id}/presence/stream`](#presence_stream) | `presence_stream` |
| [`DELETE /v1/workflows/{wf_id}/presence/{session_id}`](#leave) | `leave` |

## `GET /v1/workflows/{wf_id}/presence` { #here }

Here

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `here`, TypeScript `here`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`Here`](schemas.md#here) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/presence` { #heartbeat }

This editor tab is here (every few seconds, and when its selection or version changes). Answers with
everyone who is. Any role can be present: viewers watch too.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `heartbeat`, TypeScript `heartbeat`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`Beat`](schemas.md#beat)

| Field | Type | Required | Description |
|---|---|---|---|
| `selected` | string or null |  | the block (node or resource id) selected |
| `session` | string | yes | one per editor tab |
| `version` | integer or null |  | the workflow version this tab has |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`Here`](schemas.md#here) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/presence/stream` { #presence_stream }

Server-Sent Events: `{"peers": [...]}` now and whenever someone arrives, leaves or changes their selection.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `presence_stream`, TypeScript `presenceStream`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/workflows/{wf_id}/presence/{session_id}` { #leave }

This tab closed.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `leave`, TypeScript `leave`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `session_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
