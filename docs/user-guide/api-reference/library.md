<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: library

The 6 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/org/library`](#list_library_versions) | `list_library_versions` |
| [`GET /v1/org/library/{library_tag}`](#get_library_version) | `get_library_version` |
| [`DELETE /v1/org/library/{library_tag}`](#delete_library_version) | `delete_library_version` |
| [`GET /v1/projects/{project_id}/library`](#get_library_pin) | `get_library_pin` |
| [`PUT /v1/projects/{project_id}/library`](#pin_library) | `pin_library` |
| [`POST /v1/projects/{project_id}/library/versions`](#publish_library_version) | `publish_library_version` |

## `GET /v1/org/library` { #list_library_versions }

The organisation library's versions, newest first, with the blocks, tools and scripts each one offers.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_library_versions` (every page: `iter_list_library_versions`), TypeScript `listLibraryVersions`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `next_cursor` in the body

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`LibraryPage`](schemas.md#librarypage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/library/{library_tag}` { #get_library_version }

One version with its files' text: read the code before pinning it.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_library_version`, TypeScript `getLibraryVersion`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `library_tag` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`LibraryVersionFiles`](schemas.md#libraryversionfiles) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/library/{library_tag}` { #delete_library_version }

Remove a version from the library (one published by mistake). Projects that pinned it keep their copy and run
as before; they can no longer pin it again.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `delete_library_version`, TypeScript `deleteLibraryVersion`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `library_tag` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/library` { #get_library_pin }

Which version of the organisation library this project pins, what it offers, and whether a newer one is out.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_library_pin`, TypeScript `getLibraryPin`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`LibraryPinOut`](schemas.md#librarypinout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/library` { #pin_library }

Pin a version of the organisation library in this project: its files replace the workspace's `org/` folder as
one commit (null: the folder goes). Workflows then use its blocks, tools and scripts; they keep this version's code
until another one is pinned.

- **Sign-in:** permission `code.edit` (built-in roles from builder up)
- **Clients:** Python `pin_library`, TypeScript `pinLibrary`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`LibraryPinIn`](schemas.md#librarypinin)

| Field | Type | Required | Description |
|---|---|---|---|
| `tag` | string or null | yes | the version to pin; null: pin none (the org/ copy is removed) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`LibraryPinOut`](schemas.md#librarypinout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/library/versions` { #publish_library_version }

Publish a new version of the organisation library: the base version's files, with this project's `paths` and
the `files` given added or replaced and `remove` left out. Library code imports the library (`org.…`) or its
neighbours relatively, never a project's own code; a version is never changed after. Projects keep the version
they pin until someone pins this one there.

- **Sign-in:** permission `library.publish` (built-in roles from builder up)
- **Clients:** Python `publish_library_version`, TypeScript `publishLibraryVersion`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`LibraryPublishIn`](schemas.md#librarypublishin)

| Field | Type | Required | Description |
|---|---|---|---|
| `base` | string or null |  | start from this version's files ('latest': the newest version; null: from no files) Default `"latest"`. |
| `files` | object of string |  | library files to add or replace, by their path in the library (text) |
| `message` | string |  | what changed, shown with the version Default `""`. |
| `paths` | array of string |  | files of this project's workspace to add or replace, by their path there (tools/, nodes/ or scripts/, or a workflow's own flows/&lt;workflow&gt;/tools/ …): they keep their path inside the library |
| `remove` | array of string |  | library files the new version leaves out |
| `tag` | string | yes | the new version's tag, e.g. v3 or 2.1.0 (used once) |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`LibraryVersionOut`](schemas.md#libraryversionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
