<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: files

The 2 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/projects/{project_id}/uploads`](#upload_file) | `upload_file` |
| [`GET /v1/projects/{project_id}/uploads/{file_id}`](#download_file) | `download_file` |

## `POST /v1/projects/{project_id}/uploads` { #upload_file }

Upload a file for a run's file field (10 MB at most by default). Its type is read from its content.

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `upload_file`, TypeScript `uploadFile`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `accept` | query | string or null |  | refuse other media types, e.g. image/* |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`multipart/form-data`, required): [`BodyUploadFileV1ProjectsProjectIdUploadsPost`](schemas.md#bodyuploadfilev1projectsprojectiduploadspost)

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | string | yes | an image (PNG, JPEG, GIF, WebP), a PDF, a .docx or a text file |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`FilesFileOut`](schemas.md#filesfileout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/uploads/{file_id}` { #download_file }

The file's bytes, as a download.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `download_file`, TypeScript `downloadFile`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `file_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any (`application/octet-stream`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
