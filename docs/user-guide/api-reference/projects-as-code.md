<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: projects as code

The 5 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/projects/import`](#import_project) | `import_project` |
| [`POST /v1/projects/import/plan`](#plan_import) | `plan_import` |
| [`GET /v1/projects/{project_id}/manifest`](#get_manifest) | `get_manifest` |
| [`POST /v1/projects/{project_id}/manifest/apply`](#apply_manifest) | `apply_manifest` |
| [`POST /v1/projects/{project_id}/manifest/plan`](#plan_manifest) | `plan_manifest` |

## `POST /v1/projects/import` { #import_project }

A new project made from a manifest (409 when its name is taken). Everything apply would create is created;
what apply leaves (secrets' values, releases) is listed in `skipped`. When something fails, the new project is
deleted again and the error says what.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `import_project`, TypeScript `importProject`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ManifestImportIn`](schemas.md#manifestimportin)

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | or the manifest's zip, base64 |
| `files` | object of string or null |  | path -&gt; text, as in the downloaded manifest |
| `name` | string or null |  | default: the manifest's project name |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`ManifestImportOut`](schemas.md#manifestimportout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/import/plan` { #plan_import }

What a new project made from these files would hold, item by item, with what import would leave and why (a
secret's value, a release). Makes nothing.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `plan_import`, TypeScript `planImport`

**Body** (`application/json`, required): [`ManifestFilesIn`](schemas.md#manifestfilesin)

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | or the manifest's zip, base64 |
| `files` | object of string or null |  | path -&gt; text, as in the downloaded manifest |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ManifestImportPlanOut`](schemas.md#manifestimportplanout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/manifest` { #get_manifest }

The project as files: agentcanvas.yaml (variables, secret names, connections, deployment pins, the organisation
library version it pins), per workflow its draft, layout, tests, triggers, gates, datasets, evaluators and online
evaluators, its prompts, knowledge bases (settings and sources, not documents) and workspace code; the
organisation's policies for those who manage them. Never a secret's value, a connection's or a trigger's secret,
token or address.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_manifest`, TypeScript `getManifest`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `format` | query | one of `"zip"`, `"json"` |  | zip (a download) or json ({files: {path: text}}) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | the manifest: a zip, or with ?format=json its files as path -&gt; text | object; any (`application/zip`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/manifest/apply` { #apply_manifest }

Do what the plan with `plan_hash` said (409 when planning the same files now gives another plan: plan again
and review it). Each change needs its own permission (gates and policies an admin's, datasets and evaluators
evaluation's, …): 403 before anything changes. Stops at the first failure, saying what was already done.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `apply_manifest`, TypeScript `applyManifest`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ManifestApplyIn`](schemas.md#manifestapplyin)

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | or the manifest's zip, base64 |
| `files` | object of string or null |  | path -&gt; text, as in the downloaded manifest |
| `plan_hash` | string | yes | the hash of the plan that was reviewed |
| `prune` | boolean |  | also delete what the files leave out (secrets never) Default `false`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`. | [`ManifestApplyOut`](schemas.md#manifestapplyout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/manifest/plan` { #plan_manifest }

What applying these files would change, item by item, with what apply would leave and why. Changes nothing:
anyone who may read the project may plan.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `plan_manifest`, TypeScript `planManifest`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ManifestPlanIn`](schemas.md#manifestplanin)

| Field | Type | Required | Description |
|---|---|---|---|
| `archive` | string or null |  | or the manifest's zip, base64 |
| `files` | object of string or null |  | path -&gt; text, as in the downloaded manifest |
| `prune` | boolean |  | also delete what the files leave out (secrets never) Default `false`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ManifestPlanOut`](schemas.md#manifestplanout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
