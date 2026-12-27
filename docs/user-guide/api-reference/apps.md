<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: apps

The 22 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/apps`](#list_apps) | `list_apps` |
| [`GET /v1/apps/{app_id}`](#get_app_info) | `get_app_info` |
| [`GET /v1/apps/{app_id}/batches`](#list_batches) | `list_batches` |
| [`POST /v1/apps/{app_id}/batches`](#start_batch) | `start_batch` |
| [`POST /v1/apps/{app_id}/batches/preview`](#preview_batch) | `preview_batch` |
| [`GET /v1/apps/{app_id}/batches/{app_batch_id}`](#get_batch) | `get_batch` |
| [`POST /v1/apps/{app_id}/batches/{app_batch_id}/cancel`](#cancel_batch) | `cancel_batch` |
| [`GET /v1/apps/{app_id}/batches/{app_batch_id}/results`](#get_batch_results) | `get_batch_results` |
| [`POST /v1/apps/{app_id}/batches/{app_batch_id}/retry`](#retry_batch) | `retry_batch` |
| [`GET /v1/apps/{app_id}/batches/{app_batch_id}/rows`](#list_batch_rows) | `list_batch_rows` |
| [`POST /v1/apps/{app_id}/files`](#app_upload) | `app_upload` |
| [`GET /v1/apps/{app_id}/runs`](#list_app_runs) | `list_app_runs` |
| [`POST /v1/apps/{app_id}/runs/stream`](#app_run_stream) | `app_run_stream` |
| [`GET /v1/apps/{app_id}/runs/{app_run_id}`](#get_app_run) | `get_app_run` |
| [`GET /v1/apps/{app_id}/runs/{app_run_id}/files/{file_id}`](#get_app_run_file) | `get_app_run_file` |
| [`POST /v1/apps/{app_id}/threads/{app_thread_id}/resume`](#app_resume) | `app_resume` |
| [`GET /v1/batches/{batch_id}`](#get_project_batch) | `get_project_batch` |
| [`POST /v1/batches/{batch_id}/cancel`](#cancel_project_batch) | `cancel_project_batch` |
| [`GET /v1/batches/{batch_id}/results`](#get_project_batch_results) | `get_project_batch_results` |
| [`GET /v1/deployments/{dep_id}/app`](#get_app) | `get_app` |
| [`PUT /v1/deployments/{dep_id}/app`](#put_app) | `put_app` |
| [`GET /v1/projects/{project_id}/batches`](#list_project_batches) | `list_project_batches` |

## `GET /v1/apps` { #list_apps }

The apps shared with you: those of your organisation for everyone, and those of the projects you see.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `list_apps` (every page: `iter_list_apps`), TypeScript `listApps`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`AppCard`](schemas.md#appcard) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/apps/{app_id}` { #get_app_info }

What an app's page shows before it runs: its form (or chat), and how its result shows. Nothing of the
workflow's steps.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `get_app_info`, TypeScript `getAppInfo`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`AppInfo`](schemas.md#appinfo) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/apps/{app_id}/batches` { #list_batches }

Your bulk runs of this app, newest first: nobody else's.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `list_batches` (every page: `iter_list_batches`), TypeScript `listBatches`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `next_cursor` in the body

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`BatchPage`](schemas.md#batchpage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/apps/{app_id}/batches` { #start_batch }

Run the app once for every row of a CSV file or of an Excel workbook's sheet, a few rows at a time. Each row's
run is yours as the app's end user: the organisation's policies and holds, the app's limits and your own
limits hold for each. Every row is checked before any starts (422 lists the first problems).

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `start_batch`, TypeScript `startBatch`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`multipart/form-data`, required): [`BodyStartBatchV1AppsAppIdBatchesPost`](schemas.md#bodystartbatchv1appsappidbatchespost)

| Field | Type | Required | Description |
|---|---|---|---|
| `concurrency` | integer or null |  | rows at once (at most the server's) |
| `file` | string | yes | a CSV file or an Excel workbook (.xlsx): its first row names the columns, each next is a run |
| `mapping` | string or null |  | JSON: field -&gt; column, e.g. {"email": "E-mail address"} |
| `sheet` | string or null |  | which sheet of an Excel workbook (default: its first not hidden) |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`BatchOut`](schemas.md#batchout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/apps/{app_id}/batches/preview` { #preview_batch }

What a CSV file or an Excel workbook's sheet would run: its columns, how many rows, its first rows and which
column would fill which of the app's fields (columns named like a field). Starts nothing.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `preview_batch`, TypeScript `previewBatch`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |

**Body** (`multipart/form-data`, required): [`BodyPreviewBatchV1AppsAppIdBatchesPreviewPost`](schemas.md#bodypreviewbatchv1appsappidbatchespreviewpost)

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | string | yes | a CSV file or an Excel workbook (.xlsx): its first row names the columns, each next is a run |
| `sheet` | string or null |  | which sheet of an Excel workbook (default: its first not hidden) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`BatchPreview`](schemas.md#batchpreview) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/apps/{app_id}/batches/{app_batch_id}` { #get_batch }

One of your bulk runs: how far it is, and why its rows wait if they do.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `get_batch`, TypeScript `getBatch`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `app_batch_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`BatchOut`](schemas.md#batchout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/apps/{app_id}/batches/{app_batch_id}/cancel` { #cancel_batch }

Stop one of your bulk runs: no more rows start, and the rows running now stop. Rows waiting for an approval
stay in the Inbox.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `cancel_batch`, TypeScript `cancelBatch`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `app_batch_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`BatchOut`](schemas.md#batchout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/apps/{app_id}/batches/{app_batch_id}/results` { #get_batch_results }

The results of one of your bulk runs as a CSV file or an Excel workbook: a line a row, with its state, its
input and its result (as it is now: rows decided later show their result once they have one).

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `get_batch_results`, TypeScript `getBatchResults`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `app_batch_id` | path | string | yes |  |
| `format` | query | one of `"csv"`, `"xlsx"` |  | a CSV file or an Excel workbook |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any (`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`); any (`text/csv`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/apps/{app_id}/batches/{app_batch_id}/retry` { #retry_batch }

Run the failed rows of one of your ended bulk runs again, in the same bulk run and with the app as it is now;
the other rows keep their results. Rows whose run never started are always repeated. Rows whose run failed on the
way are only repeated with `repeat_started`, since nobody can tell what they did before the error; when there are
no others the answer is 409 and says so. 409 too while the bulk run is running, or when no row failed.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `retry_batch`, TypeScript `retryBatch`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `app_batch_id` | path | string | yes |  |

**Body** (`application/json`): [`RetryIn`](schemas.md#retryin) or null

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`BatchOut`](schemas.md#batchout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/apps/{app_id}/batches/{app_batch_id}/rows` { #list_batch_rows }

The rows of one of your bulk runs, in the file's order: each one's state, input and result. Open a row's run
with `GET /v1/apps/{app_id}/runs/{run_id}`.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `list_batch_rows` (every page: `iter_list_batch_rows`), TypeScript `listBatchRows`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `next_cursor` in the body

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `app_batch_id` | path | string | yes |  |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`BatchRowPage`](schemas.md#batchrowpage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/apps/{app_id}/files` { #app_upload }

Attach a file to the app's file input: only your own runs of this app may use it (its media types and the
size limit are the input's).

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `app_upload`, TypeScript `appUpload`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`multipart/form-data`, required): [`BodyAppUploadV1AppsAppIdFilesPost`](schemas.md#bodyappuploadv1appsappidfilespost)

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | string | yes | an image, PDF, .docx or text file |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`FilesFileOut`](schemas.md#filesfileout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/apps/{app_id}/runs` { #list_app_runs }

Your own runs of this app, newest first: nobody else's.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `list_app_runs` (every page: `iter_list_app_runs`), TypeScript `listAppRuns`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `limit` | query | integer |  | at most this many |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`AppRunOut`](schemas.md#apprunout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/apps/{app_id}/runs/stream` { #app_run_stream }

Run the app: a form's values (`input`), or a chat's message (`message`, `thread_id` to go on with one of your
conversations), streaming what you see of it (SSE). The run checks the organisation's policies and holds, its
guards, and the deployment's limits, yours included as its end user.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `app_run_stream`, TypeScript `appRunStream`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |

**Body** (`application/json`, required): [`AppRunIn`](schemas.md#apprunin)

| Field | Type | Required | Description |
|---|---|---|---|
| `files` | array of string |  | ids of files you uploaded to this app |
| `input` | object |  | a form app: the form's values |
| `message` | string or null |  | a chat app: the message |
| `thread_id` | string or null |  | a chat app: continue one of your conversations |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/apps/{app_id}/runs/{app_run_id}` { #get_app_run }

One of your runs of this app: running, its result, or what it waits for. Another person's is not found.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `get_app_run`, TypeScript `getAppRun`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `app_run_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`AppResultOut`](schemas.md#appresultout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/apps/{app_id}/runs/{app_run_id}/files/{file_id}` { #get_app_run_file }

A file the result of one of your runs shows, as a download. Any other file is not found.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `get_app_run_file`, TypeScript `getAppRunFile`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `app_run_id` | path | string | yes |  |
| `file_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any (`application/octet-stream`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/apps/{app_id}/threads/{app_thread_id}/resume` { #app_resume }

Answer the question one of your runs of this app asks, streaming what follows (SSE). Approvals are not given
here: they wait for the people who decide them (Inbox).

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `app_resume`, TypeScript `appResume`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `app_thread_id` | path | string | yes |  |

**Body** (`application/json`, required): [`AppResumeIn`](schemas.md#appresumein)

| Field | Type | Required | Description |
|---|---|---|---|
| `interrupt_id` | string or null |  | the question this answers |
| `text` | string | yes | the answer |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/batches/{batch_id}` { #get_project_batch }

One bulk run of the project's apps.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_project_batch`, TypeScript `getProjectBatch`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `batch_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`BatchOut`](schemas.md#batchout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/batches/{batch_id}/cancel` { #cancel_project_batch }

Stop a bulk run of the project's apps (whoever started it): no more rows start, and the rows running now
stop.

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `cancel_project_batch`, TypeScript `cancelProjectBatch`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `batch_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`BatchOut`](schemas.md#batchout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/batches/{batch_id}/results` { #get_project_batch_results }

A bulk run's results as a CSV file or an Excel workbook, as its starter downloads them.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_project_batch_results`, TypeScript `getProjectBatchResults`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `batch_id` | path | string | yes |  |
| `format` | query | one of `"csv"`, `"xlsx"` |  | a CSV file or an Excel workbook |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any (`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`); any (`text/csv`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/app` { #get_app }

The deployment's app settings (an app starts switched off; reading them creates nothing).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_app`, TypeScript `getApp`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`AppSettingsOut`](schemas.md#appsettingsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/deployments/{dep_id}/app` { #put_app }

Switch the deployment's app on or off and set how it shows in the gallery, who finds it, whether it is a form
or a chat, and how its result shows.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `put_app`, TypeScript `putApp`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`AppSettingsIn`](schemas.md#appsettingsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `audience` | one of `"org"`, `"project"`, `"link"` or null |  |  |
| `category` | string or null |  |  |
| `description` | string or null |  |  |
| `enabled` | boolean or null |  |  |
| `icon` | string or null |  |  |
| `mode` | one of `"form"`, `"chat"` or null |  |  |
| `output_layout` | array of [`LayoutItem`](schemas.md#layoutitem) or null |  |  |
| `submit_label` | string or null |  |  |
| `title` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`AppSettingsOut`](schemas.md#appsettingsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/batches` { #list_project_batches }

Every bulk run of the project's apps, newest first: who started it, how far it is, why it waits.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_project_batches` (every page: `iter_list_project_batches`), TypeScript `listProjectBatches`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `next_cursor` in the body

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`BatchPage`](schemas.md#batchpage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
