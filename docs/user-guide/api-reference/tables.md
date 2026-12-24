<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: tables

The 8 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/projects/{project_id}/tables`](#list_tables) | `list_tables` |
| [`POST /v1/projects/{project_id}/tables`](#create_table) | `create_table` |
| [`PATCH /v1/projects/{project_id}/tables/{table_id}`](#update_table) | `update_table` |
| [`DELETE /v1/projects/{project_id}/tables/{table_id}`](#delete_table) | `delete_table` |
| [`GET /v1/projects/{project_id}/tables/{table_id}/csv`](#download_table) | `download_table` |
| [`GET /v1/projects/{project_id}/tables/{table_id}/rows`](#list_table_rows) | `list_table_rows` |
| [`DELETE /v1/projects/{project_id}/tables/{table_id}/rows`](#clear_table_rows) | `clear_table_rows` |
| [`DELETE /v1/projects/{project_id}/tables/{table_id}/rows/{row_id}`](#delete_table_row) | `delete_table_row` |

## `GET /v1/projects/{project_id}/tables` { #list_tables }

The project's tables, by name, with how many rows each has.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_tables` (every page: `iter_list_tables`), TypeScript `listTables`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`TableOut`](schemas.md#tableout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/tables` { #create_table }

Make an empty table (an Add row step also makes the table it names, with its first row).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `create_table`, TypeScript `createTable`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`TableIn`](schemas.md#tablein)

| Field | Type | Required | Description |
|---|---|---|---|
| `columns` | array of string |  | the columns, in order |
| `name` | string | yes | e.g. Leads; letters, digits, spaces, _ . - |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`TableOut`](schemas.md#tableout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/projects/{project_id}/tables/{table_id}` { #update_table }

Rename a table (steps that name the old name make a new one), or change its columns' order and names shown.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `update_table`, TypeScript `updateTable`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `table_id` | path | string | yes |  |

**Body** (`application/json`, required): [`TablePatch`](schemas.md#tablepatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `columns` | array of string or null |  | the columns shown, in order (a row keeps a value of a column left out) |
| `name` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TableOut`](schemas.md#tableout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}/tables/{table_id}` { #delete_table }

Delete a table and its rows.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `delete_table`, TypeScript `deleteTable`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `table_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/tables/{table_id}/csv` { #download_table }

The whole table as a CSV file (opens in Excel and Google Sheets), oldest row first.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `download_table`, TypeScript `downloadTable`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `table_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/tables/{table_id}/rows` { #list_table_rows }

A page of the table's rows, newest first.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_table_rows`, TypeScript `listTableRows`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `table_id` | path | string | yes |  |
| `limit` | query | integer |  |  |
| `offset` | query | integer |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RowsOut`](schemas.md#rowsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}/tables/{table_id}/rows` { #clear_table_rows }

Remove every row of the table (the table and its columns stay).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `clear_table_rows`, TypeScript `clearTableRows`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `table_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}/tables/{table_id}/rows/{row_id}` { #delete_table_row }

Remove one row.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `delete_table_row`, TypeScript `deleteTableRow`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `table_id` | path | string | yes |  |
| `row_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
