<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: share

The 10 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/deployments/{dep_id}/share`](#get_share) | `get_share` |
| [`PUT /v1/deployments/{dep_id}/share`](#update_share) | `update_share` |
| [`POST /v1/deployments/{dep_id}/share/regenerate`](#regenerate_share) | `regenerate_share` |
| [`GET /v1/share/{token}`](#share_info) | `share_info` |
| [`GET /v1/share/{token}/conversation`](#share_conversation) | `share_conversation` |
| [`DELETE /v1/share/{token}/conversation`](#share_close_conversation) | `share_close_conversation` |
| [`POST /v1/share/{token}/files`](#share_upload) | `share_upload` |
| [`POST /v1/share/{token}/runs/stream`](#share_run_stream) | `share_run_stream` |
| [`POST /v1/share/{token}/runs/{run_id}/feedback`](#share_feedback) | `share_feedback` |
| [`POST /v1/share/{token}/threads/{thread_id}/resume`](#share_resume) | `share_resume` |

## `GET /v1/deployments/{dep_id}/share` { #get_share }

The deployment's share link and chat page settings (sharing starts switched off). Reading them creates
nothing: the link is made when the settings are first saved.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `get_share`, TypeScript `getShare`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ShareOut`](schemas.md#shareout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/deployments/{dep_id}/share` { #update_share }

Switch the share link on or off and set the chat page's title, greeting, suggested prompts, the input
messages go to and the wording of its AI notice (which cannot be removed).

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `update_share`, TypeScript `updateShare`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ShareSettingsIn`](schemas.md#sharesettingsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `ai_notice` | string or null |  | tells visitors they are chatting with an AI (always shown; may be reworded, not removed) |
| `enabled` | boolean or null |  |  |
| `frame_origins` | array of string or null |  | sites allowed to show the chat page in a frame (the chat widget); empty: any site |
| `greeting` | string or null |  |  |
| `input_field` | string or null |  | '' picks one from the workflow's inputs |
| `suggestions` | array of string or null |  |  |
| `title` | string or null |  |  |
| `voice` | boolean or null |  | the chat page offers a microphone button and reading answers aloud, where the browser can |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ShareOut`](schemas.md#shareout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/share/regenerate` { #regenerate_share }

A new link: the old one, and every conversation started on it, stop working at once.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `regenerate_share`, TypeScript `regenerateShare`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ShareOut`](schemas.md#shareout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/share/{token}` { #share_info }

What a chat page shows before the first message. 404 when the link is off or the deployment unpublished.

- **Sign-in:** the share link's token, in the address
- **Clients:** Python `share_info`, TypeScript `shareInfo`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`ShareInfo`](schemas.md#shareinfo) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/share/{token}/conversation` { #share_conversation }

The visitor's latest open conversation on this link, as they saw it (empty for a new visitor): a reload of the
chat page shows it again and carries on in the same thread. Kept as long as conversations are.

- **Sign-in:** the share link's token, in the address
- **Clients:** Python `share_conversation`, TypeScript `shareConversation`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |
| `x-visitor` | header | string | yes | the visitor's secret (a header, so it stays out of addresses and logs) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`SavedConversation`](schemas.md#savedconversation) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/share/{token}/conversation` { #share_close_conversation }

"New conversation": a reload no longer brings the visitor's earlier conversations back.

- **Sign-in:** the share link's token, in the address
- **Clients:** Python `share_close_conversation`, TypeScript `shareCloseConversation`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |
| `x-visitor` | header | string | yes | the visitor's secret (a header, so it stays out of addresses and logs) |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/share/{token}/files` { #share_upload }

A visitor attaches a file: kept in the deployment's project for the same time as conversations, usable only by
this visitor on this link, and only for the workflow's file input (its media types and the size limit apply).

- **Sign-in:** the share link's token, in the address
- **Clients:** Python `share_upload`, TypeScript `shareUpload`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |

**Body** (`multipart/form-data`, required): [`BodyShareUploadV1ShareTokenFilesPost`](schemas.md#bodyshareuploadv1sharetokenfilespost)

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | string | yes | an image, PDF, .docx or text file |
| `visitor` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`FilesFileOut`](schemas.md#filesfileout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/share/{token}/runs/stream` { #share_run_stream }

Send a visitor's message: starts a conversation (its id comes back in RUN_STARTED and `x-thread-id`) or
continues one of theirs, streaming the answer (SSE).

- **Sign-in:** the share link's token, in the address
- **Clients:** Python `share_run_stream`, TypeScript `shareRunStream`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |

**Body** (`application/json`, required): [`ShareRunIn`](schemas.md#sharerunin)

| Field | Type | Required | Description |
|---|---|---|---|
| `files` | array of string |  | ids of files this visitor uploaded |
| `input` | object or null |  | a form page (`mode: form`): the form's values |
| `message` | string |  | may be empty when files are attached Default `""`. |
| `thread_id` | string or null |  | continue one of this visitor's conversations |
| `visitor` | string | yes | a random secret the visitor's browser keeps; only it continues the conversations it started |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/share/{token}/runs/{run_id}/feedback` { #share_feedback }

A visitor's thumbs up or down on an answer in one of their conversations (a later rating replaces the
earlier one). A thumbs-down puts the run in the annotation queues that ask for them.

- **Sign-in:** the share link's token, in the address
- **Clients:** Python `share_feedback`, TypeScript `shareFeedback`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |
| `run_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ShareFeedbackIn`](schemas.md#sharefeedbackin)

| Field | Type | Required | Description |
|---|---|---|---|
| `comment` | string |  | Default `""`. |
| `rating` | one of `"up"`, `"down"` | yes |  |
| `visitor` | string | yes | a random secret the visitor's browser keeps; only it continues the conversations it started |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/share/{token}/threads/{thread_id}/resume` { #share_resume }

Answer the question a visitor's paused conversation asks, streaming what follows (SSE). Approvals are not
given here: anyone with the link could approve, so they wait for the builders on the Runs page.

- **Sign-in:** the share link's token, in the address
- **Clients:** Python `share_resume`, TypeScript `shareResume`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |
| `thread_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ShareResumeIn`](schemas.md#shareresumein)

| Field | Type | Required | Description |
|---|---|---|---|
| `approve` | boolean or null |  | not used: approvals cannot be given on a share link |
| `interrupt_id` | string or null |  | the question this answers; may be left out only while one waits |
| `text` | string or null |  | the answer to a question |
| `visitor` | string | yes | a random secret the visitor's browser keeps; only it continues the conversations it started |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |
