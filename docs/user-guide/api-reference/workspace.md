<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: workspace

The 10 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/projects/{project_id}/files`](#list_files) | `list_files` |
| [`POST /v1/projects/{project_id}/files-move`](#move_file) | `move_file` |
| [`GET /v1/projects/{project_id}/files/{path}`](#read_file) | `read_file` |
| [`PUT /v1/projects/{project_id}/files/{path}`](#save_file) | `save_file` |
| [`DELETE /v1/projects/{project_id}/files/{path}`](#delete_file) | `delete_file` |
| [`GET /v1/projects/{project_id}/sandbox`](#get_sandbox) | `get_sandbox` |
| [`PUT /v1/projects/{project_id}/sandbox`](#put_sandbox) | `put_sandbox` |
| [`POST /v1/projects/{project_id}/scripts`](#new_script) | `new_script` |
| [`GET /v1/projects/{project_id}/workflow-files/{wf_id}`](#list_workflow_files) | `list_workflow_files` |
| [`GET /v1/projects/{project_id}/workspace/catalog`](#workspace_catalog) | `workspace_catalog` |

## `GET /v1/projects/{project_id}/files` { #list_files }

List Files

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_files` (every page: `iter_list_files`), TypeScript `listFiles`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`WorkspaceFileOut`](schemas.md#workspacefileout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/files-move` { #move_file }

Rename or move a file. Blocks and workflows that name it by its old import path stop finding it.

- **Sign-in:** permission `code.edit` (built-in roles from builder up)
- **Clients:** Python `move_file`, TypeScript `moveFile`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`FileMove`](schemas.md#filemove)

| Field | Type | Required | Description |
|---|---|---|---|
| `path` | string | yes | the file to move |
| `to` | string | yes | its new path (a new name, or another folder) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`WorkspaceFileOut`](schemas.md#workspacefileout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/files/{path}` { #read_file }

Read File

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `read_file`, TypeScript `readFile`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `path` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`FileContent`](schemas.md#filecontent) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/files/{path}` { #save_file }

Save a file. With If-Match, a file changed (or deleted) since that version is refused with 409 and its current
`version`, rather than silently undoing the other change. With `If-None-Match: *` the file must be new: one that
is there already is refused with 409, its `path` and `version`. Without either the save is unconditional.

- **Sign-in:** permission `code.edit` (built-in roles from builder up)
- **Clients:** Python `save_file`, TypeScript `saveFile`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `path` | path | string | yes |  |
| `If-Match` | header | string or null |  | the `version` the edit started from |
| `If-None-Match` | header | string or null |  | `*`: only make a new file |

**Body** (`application/json`, required): [`FileSave`](schemas.md#filesave)

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SavedFile`](schemas.md#savedfile) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}/files/{path}` { #delete_file }

Delete File

- **Sign-in:** permission `code.edit` (built-in roles from builder up)
- **Clients:** Python `delete_file`, TypeScript `deleteFile`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `path` | path | string | yes |  |
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/sandbox` { #get_sandbox }

The project's sandbox policy (`sandbox.json`) and what this server does with it.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_sandbox`, TypeScript `getSandbox`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SandboxOut`](schemas.md#sandboxout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/sandbox` { #put_sandbox }

Save the sandbox policy as `sandbox.json` (the same checks as the file: hostnames, secrets, limits). A body
without `mcp` keeps the file's app connector limits (a form that does not show them leaves them as they are).

- **Sign-in:** permission `code.edit` (built-in roles from builder up)
- **Clients:** Python `put_sandbox`, TypeScript `putSandbox`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`SandboxPolicy`](schemas.md#sandboxpolicy)

| Field | Type | Required | Description |
|---|---|---|---|
| `egress` | array of string |  | allow-list: host, host:port, *.domain; [] = offline |
| `inject` | array of [`HeaderRule`](schemas.md#headerrule) |  |  |
| `mcp` | [`McpPolicy`](schemas.md#mcppolicy) |  |  |
| `memory_mb` | integer |  | Default `512`. |
| `timeout_s` | number |  | Default `30.0`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SandboxOut`](schemas.md#sandboxout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/scripts` { #new_script }

Scaffold `scripts/<name>.py` for a Script node, or `flows/<workflow>/scripts/<name>.py`
with `workflow_id`; returns its import path.

- **Sign-in:** permission `code.edit` (built-in roles from builder up)
- **Clients:** Python `new_script`, TypeScript `newScript`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`NewScript`](schemas.md#newscript)

| Field | Type | Required | Description |
|---|---|---|---|
| `language` | one of `"python"`, `"javascript"` |  | javascript: a .mjs file (Node.js) Default `"python"`. |
| `name` | string | yes |  |
| `workflow_id` | string or null |  | create it in this workflow's own folder |
| `writes` | array of string |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/workflow-files/{wf_id}` { #list_workflow_files }

One workflow's view of the workspace: its own folder (created on first use) and the shared code, without
other workflows' folders.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_workflow_files`, TypeScript `listWorkflowFiles`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`FilesOut`](schemas.md#filesout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/workspace/catalog` { #workspace_catalog }

What the workspace contributes to the palette: tools, custom nodes, scripts, event handlers (AST scan).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `workspace_catalog`, TypeScript `workspaceCatalog`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `workflow_id` | query | string or null |  | only shared code and this workflow's own |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`CatalogOut`](schemas.md#catalogout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
