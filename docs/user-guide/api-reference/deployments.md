<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: deployments

The 26 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`DELETE /v1/deployments/{dep_id}`](#unpublish) | `unpublish` |
| [`POST /v1/deployments/{dep_id}/ag-ui`](#api_ag_ui) | `api_ag_ui` |
| [`POST /v1/deployments/{dep_id}/callback-secret`](#rotate_callback_secret) | `rotate_callback_secret` |
| [`POST /v1/deployments/{dep_id}/end-users/erase`](#api_erase_end_user) | `api_erase_end_user` |
| [`POST /v1/deployments/{dep_id}/end-users/export`](#api_export_end_user) | `api_export_end_user` |
| [`POST /v1/deployments/{dep_id}/files`](#api_upload) | `api_upload` |
| [`GET /v1/deployments/{dep_id}/keys`](#list_deployment_keys) | `list_deployment_keys` |
| [`POST /v1/deployments/{dep_id}/keys`](#create_deployment_key) | `create_deployment_key` |
| [`DELETE /v1/deployments/{dep_id}/keys/{key_id}`](#revoke_deployment_key) | `revoke_deployment_key` |
| [`GET /v1/deployments/{dep_id}/limits`](#get_deployment_limits) | `get_deployment_limits` |
| [`PUT /v1/deployments/{dep_id}/limits`](#put_deployment_limits) | `put_deployment_limits` |
| [`GET /v1/deployments/{dep_id}/oauth`](#get_deployment_oauth) | `get_deployment_oauth` |
| [`PUT /v1/deployments/{dep_id}/oauth`](#put_deployment_oauth) | `put_deployment_oauth` |
| [`POST /v1/deployments/{dep_id}/rotate-key`](#rotate_key) | `rotate_key` |
| [`POST /v1/deployments/{dep_id}/runs`](#api_run_start) | `api_run_start` |
| [`POST /v1/deployments/{dep_id}/runs/stream`](#api_run_stream) | `api_run_stream` |
| [`POST /v1/deployments/{dep_id}/runs/wait`](#api_run_wait) | `api_run_wait` |
| [`GET /v1/deployments/{dep_id}/runs/{run_id}`](#api_run_get) | `api_run_get` |
| [`POST /v1/deployments/{dep_id}/runs/{run_id}/cancel`](#api_run_cancel) | `api_run_cancel` |
| [`POST /v1/deployments/{dep_id}/runs/{run_id}/feedback`](#api_feedback) | `api_feedback` |
| [`GET /v1/deployments/{dep_id}/system-record`](#get_system_record) | `get_system_record` |
| [`PUT /v1/deployments/{dep_id}/system-record`](#update_system_record) | `update_system_record` |
| [`GET /v1/deployments/{dep_id}/system-record/export`](#export_system_record) | `export_system_record` |
| [`POST /v1/deployments/{dep_id}/threads/{thread_id}/resume`](#api_resume) | `api_resume` |
| [`GET /v1/workflows/{wf_id}/deployments`](#list_deployments) | `list_deployments` |
| [`POST /v1/workflows/{wf_id}/publish`](#publish) | `publish` |

## `DELETE /v1/deployments/{dep_id}` { #unpublish }

Unpublish

- **Sign-in:** permission `deployment.publish` (built-in roles from builder up)
- **Clients:** Python `unpublish`, TypeScript `unpublish`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/ag-ui` { #api_ag_ui }

Run the published version for an AG-UI client (CopilotKit and others): the request is a `RunAgentInput`, the
answer a stream of AG-UI 1.0 events (SSE). A new `threadId` starts a conversation, a known one continues it;
`resume` entries and tool messages answer what the last run waits for.

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `api_ag_ui`, TypeScript `apiAgUi`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`RunAgentInput`](schemas.md#runagentinput)

| Field | Type | Required | Description |
|---|---|---|---|
| `context` | array of [`Context`](schemas.md#context) or null |  |  |
| `forwardedProps` | any or null |  |  |
| `messages` | array of [`DeveloperMessage`](schemas.md#developermessage) or [`SystemMessage`](schemas.md#systemmessage) or [`AssistantMessage`](schemas.md#assistantmessage) or [`UserMessage`](schemas.md#usermessage) or [`ToolMessage`](schemas.md#toolmessage) or [`ActivityMessage`](schemas.md#activitymessage) or [`ReasoningMessage`](schemas.md#reasoningmessage) | yes |  |
| `parentRunId` | string or null |  |  |
| `protocolVersion` | string or null |  |  |
| `resume` | array of [`ResumeEntry`](schemas.md#resumeentry) or null |  |  |
| `runId` | string | yes |  |
| `state` | any or null |  |  |
| `threadId` | string | yes |  |
| `tools` | array of [`Tool`](schemas.md#tool) or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/callback-secret` { #rotate_callback_secret }

Create the secret that signs this deployment's run callbacks, or replace it (the old one stops signing at
once, also for callbacks still waiting to be delivered). Runs can ask for a callback once it exists.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `rotate_callback_secret`, TypeScript `rotateCallbackSecret`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`CallbackSecretOut`](schemas.md#callbacksecretout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/end-users/erase` { #api_erase_end_user }

Erase one of your end users (GDPR Art. 17), by the `user_id` you sent with their runs: their conversations on
this deployment (with feedback), long-term memories and the files their runs used. Answers the counts; an
end user with nothing left answers zeros. A person signed in with OAuth erases their own.

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `api_erase_end_user`, TypeScript `apiEraseEndUser`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ApiEndUserIn`](schemas.md#apienduserin)

| Field | Type | Required | Description |
|---|---|---|---|
| `user_id` | string or null |  | the `user_id` you sent with their runs; left out by a person signed in with OAuth (their own) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`ErasedEndUserOut`](schemas.md#erasedenduserout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/end-users/export` { #api_export_end_user }

One of your end users' data as JSON (GDPR Art. 15 and 20), by the `user_id` you sent with their runs: their
conversations on this deployment with each run's input, answer and steps, long-term memories and the files their
runs used (names and sizes). A person signed in with OAuth exports their own.

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `api_export_end_user`, TypeScript `apiExportEndUser`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ApiEndUserIn`](schemas.md#apienduserin)

| Field | Type | Required | Description |
|---|---|---|---|
| `user_id` | string or null |  | the `user_id` you sent with their runs; left out by a person signed in with OAuth (their own) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/files` { #api_upload }

Upload a file for the workflow's file input, with the deployment's key: the answer is the reference to
put in the run's input, instead of sending the bytes inline as base64. Its media types and the size limit are the
ones of the file input; only a workflow that has one takes files.

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `api_upload`, TypeScript `apiUpload`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`multipart/form-data`, required): [`BodyApiUploadV1DeploymentsDepIdFilesPost`](schemas.md#bodyapiuploadv1deploymentsdepidfilespost)

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | string | yes | an image, PDF, .docx or text file |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`FilesFileOut`](schemas.md#filesfileout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/keys` { #list_deployment_keys }

The deployment's API keys, newest first, with revoked and expired ones (builders).

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `list_deployment_keys` (every page: `iter_list_deployment_keys`), TypeScript `listDeploymentKeys`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`DeploymentKeyOut`](schemas.md#deploymentkeyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/keys` { #create_deployment_key }

Another key for the deployment, next to the ones that work already (shown once). To replace a key without
downtime: make a new one, move the callers to it, then revoke the old one.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `create_deployment_key`, TypeScript `createDeploymentKey`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`KeyIn`](schemas.md#keyin)

| Field | Type | Required | Description |
|---|---|---|---|
| `expires_in_days` | integer or null |  | null: never expires |
| `name` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`KeyCreated`](schemas.md#keycreated) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/deployments/{dep_id}/keys/{key_id}` { #revoke_deployment_key }

Revoke a key: calls with it are refused at once, on every server.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `revoke_deployment_key`, TypeScript `revokeDeploymentKey`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `key_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/limits` { #get_deployment_limits }

The deployment's limits for each of its end users (null: none): API callers by the `user_id` they pass or the
person signed in with OAuth, and share link visitors.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_deployment_limits`, TypeScript `getDeploymentLimits`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`EndUserLimits`](schemas.md#enduserlimits) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/deployments/{dep_id}/limits` { #put_deployment_limits }

Set the deployment's limits for each end user (every field; null: no limit). A call over one answers 429 with
`Retry-After` before its run starts.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `put_deployment_limits`, TypeScript `putDeploymentLimits`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`EndUserLimits`](schemas.md#enduserlimits)

| Field | Type | Required | Description |
|---|---|---|---|
| `requests_per_minute` | integer or null |  | calls a minute, each end user |
| `runs_per_day` | integer or null |  | runs a UTC day, each end user |
| `usd_per_day` | number or null |  | USD their runs may spend a UTC day, each end user |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`EndUserLimits`](schemas.md#enduserlimits) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/oauth` { #get_deployment_oauth }

Whether people may sign in to the deployment's endpoints and API with OAuth, and the addresses a client and
the identity provider need.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_deployment_oauth`, TypeScript `getDeploymentOauth`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OAuthOut`](schemas.md#oauthout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/deployments/{dep_id}/oauth` { #put_deployment_oauth }

Let people sign in to the deployment's MCP, A2A and AG-UI endpoints and its API with an access token from the
identity provider (OAuth 2.1, the MCP authorization spec), or stop it. The keys keep working either way. Turning it
on checks that the issuer's signing keys can be loaded (502 otherwise).

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `put_deployment_oauth`, TypeScript `putDeploymentOauth`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`OAuthIn`](schemas.md#oauthin)

| Field | Type | Required | Description |
|---|---|---|---|
| `audience` | string or null |  | also accepted as the token's audience besides the endpoint's own address (an identity provider that cannot issue tokens for an address, e.g. api://agentcanvas) |
| `enabled` | boolean | yes | people may sign in to the MCP, A2A and AG-UI endpoints and the deployment API; keys keep working |
| `issuer` | string or null |  | the authorization server (its `iss`); none: the one people sign in with |
| `scopes` | array of string |  | the scopes a token must have, every one (empty: none) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OAuthOut`](schemas.md#oauthout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/rotate-key` { #rotate_key }

A new key; the deployment's other keys stop working at once, or after `overlap_hours`.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `rotate_key`, TypeScript `rotateKey`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`): [`RotateIn`](schemas.md#rotatein) or null

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`KeyOut`](schemas.md#keyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/runs` { #api_run_start }

Start a run of the published version and answer at once (202, `status: running`): read its result later with
`GET .../runs/{run_id}` (its address is in `Location`), from any server.

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `api_run_start`, TypeScript `apiRunStart`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ApiRunIn`](schemas.md#apirunin)

| Field | Type | Required | Description |
|---|---|---|---|
| `callback_url` | string or null |  | an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret |
| `context` | object |  |  |
| `input` | object |  |  |
| `metadata` | object of string |  | labels for this run; online evaluators can filter on them |
| `thread_id` | string or null |  | continue a conversation this deployment started |
| `user_id` | string or null |  | your end user's id; context fields with source 'user' get api:&lt;deployment&gt;:&lt;user_id&gt; |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response Headers: `Idempotency-Replayed`, `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`ApiResult`](schemas.md#apiresult) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/runs/stream` { #api_run_stream }

Run the published version, streaming canonical events (SSE); RUN_FINISHED carries `generated_by`. When a
safety block or an organisation output guard checks the answer, only the steps and the checked outcome stream
(no text, state or tool calls written before the check).

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `api_run_stream`, TypeScript `apiRunStream`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ApiRunIn`](schemas.md#apirunin)

| Field | Type | Required | Description |
|---|---|---|---|
| `callback_url` | string or null |  | an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret |
| `context` | object |  |  |
| `input` | object |  |  |
| `metadata` | object of string |  | labels for this run; online evaluators can filter on them |
| `thread_id` | string or null |  | continue a conversation this deployment started |
| `user_id` | string or null |  | your end user's id; context fields with source 'user' get api:&lt;deployment&gt;:&lt;user_id&gt; |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/runs/wait` { #api_run_wait }

Run the published version and return its final state (or its pending interrupts). After 5 minutes it answers
`status: running`; the result is then read with `GET .../runs/{run_id}`.

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `api_run_wait`, TypeScript `apiRunWait`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ApiRunIn`](schemas.md#apirunin)

| Field | Type | Required | Description |
|---|---|---|---|
| `callback_url` | string or null |  | an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret |
| `context` | object |  |  |
| `input` | object |  |  |
| `metadata` | object of string |  | labels for this run; online evaluators can filter on them |
| `thread_id` | string or null |  | continue a conversation this deployment started |
| `user_id` | string or null |  | your end user's id; context fields with source 'user' get api:&lt;deployment&gt;:&lt;user_id&gt; |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`, `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`ApiResult`](schemas.md#apiresult) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/runs/{run_id}` { #api_run_get }

A run of this deployment: `running` while it works (or waits for a run slot), then its output, the pauses it
waits for, or its error. A paused run stays `interrupted`; once its pause is answered, `continued_as` names the
run that went on: read that one for the final output. Any server answers; a run another deployment made (or,
signed in, another person) is not found.

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `api_run_get`, TypeScript `apiRunGet`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`ApiResult`](schemas.md#apiresult) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/runs/{run_id}/cancel` { #api_run_cancel }

Stop a run of this deployment, wherever it runs. A run that already ended answers `cancelled: false`.

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `api_run_cancel`, TypeScript `apiRunCancel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`CancelOut`](schemas.md#cancelout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/runs/{run_id}/feedback` { #api_feedback }

Your end user's thumbs up or down on a run's answer (a later rating replaces the earlier one). A thumbs-down
puts the run in the annotation queues that ask for them.

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `api_feedback`, TypeScript `apiFeedback`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`FeedbackIn`](schemas.md#feedbackin)

| Field | Type | Required | Description |
|---|---|---|---|
| `comment` | string |  | Default `""`. |
| `rating` | one of `"up"`, `"down"` | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/system-record` { #get_system_record }

The deployment's AI-system record: what people wrote (purpose, owner, risk class, data categories, review
date) with the evidence read now (version and changes, models and subprocessors, tools and pinned fingerprints,
guardrails and policies, approvals, evaluation results, who published it, retention), and reminders (`notes`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_system_record`, TypeScript `getSystemRecord`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SystemRecordOut`](schemas.md#systemrecordout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/deployments/{dep_id}/system-record` { #update_system_record }

Replace what people wrote in the record (every field; leave one empty to clear it). The owner must be a
member, and a risk class needs a rationale. Lowering the risk class, or clearing it, needs the permission to manage
policies (an admin): it lifts what a high-risk system must keep and report. The audit log keeps the risk class (the
one before too, when it changed), owner and review date.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `update_system_record`, TypeScript `updateSystemRecord`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`RecordFields`](schemas.md#recordfields)

| Field | Type | Required | Description |
|---|---|---|---|
| `affected_persons` | string |  | the people and groups its outputs affect (applicants, patients, …) Default `""`. |
| `complaints` | string |  | how the people affected question a result or complain, and to whom Default `""`. |
| `data_categories` | array of string |  | kinds of data it handles, e.g. personal data, health data |
| `end_user_facing` | boolean or null |  | its end users are the public (customers, visitors); false: only your own staff, which picks the internal wording of its AI notice |
| `legal_basis` | string |  | the legal basis of processing personal data, and why it is needed Default `""`. |
| `owner_id` | string or null |  | the member who answers for it (a user id) |
| `purpose` | string |  | what the system is for, and what it must not be used for Default `""`. |
| `review_date` | string (date) or null |  | when the record is next reviewed |
| `risk_class` | one of `"minimal"`, `"limited"`, `"high"` or null |  | minimal, limited or high; with a rationale |
| `risk_rationale` | string |  | why it has this risk class Default `""`. |
| `use_period` | string |  | when and how often it is used Default `""`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SystemRecordOut`](schemas.md#systemrecordout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/system-record/export` { #export_system_record }

The record as a document to hand an auditor or file in your AI inventory: Markdown, or an HTML page that
prints as a PDF. `document` picks a fundamental rights impact assessment (fria) or a data protection impact
assessment (dpia) instead, drafted from the record: what only people can say is marked "To complete". Each
download is in the audit log (`export_system_record`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `export_system_record`, TypeScript `exportSystemRecord`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `format` | query | one of `"markdown"`, `"html"` |  | markdown or html (prints as a PDF) |
| `document` | query | one of `"record"`, `"fria"`, `"dpia"` |  | record; or an assessment drafted from it: fria (AI Act Art. 27), dpia (GDPR Art. 35) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/threads/{thread_id}/resume` { #api_resume }

Answer a pending interrupt (approval, input) of a conversation this deployment started (signed in: one of
your own).

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `api_resume`, TypeScript `apiResume`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `thread_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ApiResumeIn`](schemas.md#apiresumein)

| Field | Type | Required | Description |
|---|---|---|---|
| `callback_url` | string or null |  | an https address sent the run's result (a signed POST) once it ends; needs the deployment's callback secret |
| `interrupt_id` | string or null |  | the pause this answers (an id from the run's interrupts); may be left out only while one waits |
| `value` | any |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`, `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`ApiResult`](schemas.md#apiresult) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/deployments` { #list_deployments }

List Deployments

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_deployments`, TypeScript `listDeployments`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`DeploymentOut`](schemas.md#deploymentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/publish` { #publish }

Pre-publish checklist (validation, policies, secrets, test cases), then pin the draft as a version behind a
key. When the environment's rule asks for approvals, the version is pinned and waits for them (202).

- **Sign-in:** permission `deployment.publish` (built-in roles from builder up)
- **Clients:** Python `publish`, TypeScript `publish`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`PublishIn`](schemas.md#publishin)

| Field | Type | Required | Description |
|---|---|---|---|
| `environment` | string |  | Default `"prod"`. |
| `message` | string |  | Default `""`. |
| `override_reason` | string or null |  | admins: publish although the release gate fails (audited) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`. | [`PublishOut`](schemas.md#publishout) |
| `202` | the environment needs approval: it waits Headers: `Idempotency-Replayed`. | [`ReleasePendingOut`](schemas.md#releasependingout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
