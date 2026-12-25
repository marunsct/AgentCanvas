<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: packs

The 7 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/gallery`](#list_gallery) | `list_gallery` |
| [`GET /v1/gallery/{gallery_item_id}/pack`](#download_gallery_pack) | `download_gallery_pack` |
| [`POST /v1/org/gallery`](#add_gallery_item) | `add_gallery_item` |
| [`DELETE /v1/org/gallery/{gallery_item_id}`](#delete_gallery_item) | `delete_gallery_item` |
| [`POST /v1/projects/{project_id}/packs/import`](#import_pack) | `import_pack` |
| [`POST /v1/projects/{project_id}/packs/inspect`](#inspect_pack) | `inspect_pack` |
| [`GET /v1/workflows/{wf_id}/pack`](#export_pack) | `export_pack` |

## `GET /v1/gallery` { #list_gallery }

The organisation's own packs, then the ones that come with the server or, when it names a public gallery, that
one's: a public gallery that cannot be read just now leaves the organisation's list as it is and says why.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_gallery`, TypeScript `listGallery`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GalleryOut`](schemas.md#galleryout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/gallery/{gallery_item_id}/pack` { #download_gallery_pack }

One of the organisation's gallery packs, as the file it was added as.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `download_gallery_pack`, TypeScript `downloadGalleryPack`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `gallery_item_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | the pack file (.acpack) | any (`application/zip`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/gallery` { #add_gallery_item }

Add a pack to the organisation's gallery, made from one of its workflows or uploaded; everyone in the
organisation may then import it. A name and version are added once (remove the old one to replace it).

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `add_gallery_item`, TypeScript `addGalleryItem`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `workflow_id` | query | string or null |  | make the pack from this workflow (else send `archive`) |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`GalleryAddIn`](schemas.md#galleryaddin)

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | a pack file, base64 (without workflow_id) |
| `meta` | [`PackMeta`](schemas.md#packmeta) |  | with workflow_id: what the pack says about itself |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`GalleryEntry`](schemas.md#galleryentry) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/gallery/{gallery_item_id}` { #delete_gallery_item }

Remove a pack from the organisation's gallery (workflows made from it stay).

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `delete_gallery_item`, TypeScript `deleteGalleryItem`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `gallery_item_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/packs/import` { #import_pack }

A new workflow from a pack, with what it brings: its workspace files (a file the project has already is kept),
dataset, evaluators, saved tests and schedules (switched off). Nothing runs. A pack with code needs
`accept_code` (and the permission to change the project's code).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `import_pack`, TypeScript `importPack`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`PackImportIn`](schemas.md#packimportin)

| Field | Type | Required | Description |
|---|---|---|---|
| `accept_code` | boolean |  | the pack's code was reviewed (`code` in the preview): needed when it brings any Default `false`. |
| `archive` | string or null |  | a pack file (.acpack), base64 |
| `gallery_id` | string or null |  | a gallery entry: gal_… (the organisation's) or public:… (the public index's) |
| `name` | string or null |  | default: the pack's name |
| `sha256` | string or null |  | the preview's sha256: refused (409) when the pack is another |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`PackImported`](schemas.md#packimported) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/packs/inspect` { #inspect_pack }

What a pack holds and needs, its code to review, and which of its files the project already has (those are
kept); changes nothing.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `inspect_pack`, TypeScript `inspectPack`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`PackSource`](schemas.md#packsource)

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | a pack file (.acpack), base64 |
| `gallery_id` | string or null |  | a gallery entry: gal_… (the organisation's) or public:… (the public index's) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PackPreview`](schemas.md#packpreview) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/pack` { #export_pack }

The workflow as a pack: its draft, the workspace code and data files it uses, its dataset, evaluators, saved
tests and schedules, what it needs and a README. Secret values never go in a pack.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `export_pack`, TypeScript `exportPack`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `name` | query | string or null |  | default: the workflow's name |
| `version` | query | string |  |  |
| `author` | query | string |  |  |
| `licence` | query | string |  | an SPDX identifier (MIT, Apache-2.0) or a few words |
| `description` | query | string or null |  | default: the workflow's description |
| `category` | query | string or null |  |  |
| `tags` | query | array of string |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | the pack file (.acpack) | any (`application/zip`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
