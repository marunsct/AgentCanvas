<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: trace export

The 4 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/projects/{project_id}/trace-export`](#get_trace_export) | `get_trace_export` |
| [`PUT /v1/projects/{project_id}/trace-export`](#put_trace_export) | `put_trace_export` |
| [`DELETE /v1/projects/{project_id}/trace-export`](#delete_trace_export) | `delete_trace_export` |
| [`POST /v1/projects/{project_id}/trace-export/test`](#test_trace_export) | `test_trace_export` |

## `GET /v1/projects/{project_id}/trace-export` { #get_trace_export }

Get Trace Export

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_trace_export`, TypeScript `getTraceExport`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TraceExportOut`](schemas.md#traceexportout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/trace-export` { #put_trace_export }

Send this project's runs to Langfuse, Phoenix, Datadog or an OTLP endpoint (admins: traces leave the
server, with inputs and outputs unless `include_content` is off).

- **Sign-in:** permission `data.export` (built-in roles from admin up)
- **Clients:** Python `put_trace_export`, TypeScript `putTraceExport`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`TraceExport`](schemas.md#traceexport)

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | object of string or null |  | Phoenix API key, as a secret (optional) |
| `enabled` | boolean |  | Default `true`. |
| `endpoint` | string |  | base URL (the full traces URL for otlp); empty = default Default `""`. |
| `headers` | object of string or object of string |  | otlp: extra headers |
| `include_content` | boolean |  | send inputs, outputs and model replies (masked) Default `true`. |
| `kind` | one of `"langfuse"`, `"phoenix"`, `"datadog"`, `"otlp"` | yes |  |
| `public_key` | object of string or null |  | Langfuse public key, as a secret |
| `secret_key` | object of string or null |  | Langfuse secret key, as a secret |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TraceExportOut`](schemas.md#traceexportout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}/trace-export` { #delete_trace_export }

Delete Trace Export

- **Sign-in:** permission `data.export` (built-in roles from admin up)
- **Clients:** Python `delete_trace_export`, TypeScript `deleteTraceExport`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TraceExportOut`](schemas.md#traceexportout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/trace-export/test` { #test_trace_export }

Send one test span to the saved destination now.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `test_trace_export`, TypeScript `testTraceExport`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TracesTestOut`](schemas.md#tracestestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
