<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: prompts

The 13 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/projects/{project_id}/prompts`](#list_prompts) | `list_prompts` |
| [`POST /v1/projects/{project_id}/prompts`](#create_prompt) | `create_prompt` |
| [`GET /v1/projects/{project_id}/prompts/{prompt_name}`](#get_prompt) | `get_prompt` |
| [`PATCH /v1/projects/{project_id}/prompts/{prompt_name}`](#update_prompt) | `update_prompt` |
| [`DELETE /v1/projects/{project_id}/prompts/{prompt_name}`](#delete_prompt) | `delete_prompt` |
| [`GET /v1/projects/{project_id}/prompts/{prompt_name}/diff`](#diff_prompt_versions) | `diff_prompt_versions` |
| [`PUT /v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}`](#set_prompt_label) | `set_prompt_label` |
| [`DELETE /v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}`](#delete_prompt_label) | `delete_prompt_label` |
| [`GET /v1/projects/{project_id}/prompts/{prompt_name}/usage`](#prompt_usage) | `prompt_usage` |
| [`GET /v1/projects/{project_id}/prompts/{prompt_name}/versions`](#list_prompt_versions) | `list_prompt_versions` |
| [`POST /v1/projects/{project_id}/prompts/{prompt_name}/versions`](#add_prompt_version) | `add_prompt_version` |
| [`GET /v1/projects/{project_id}/prompts/{prompt_name}/versions/{version}`](#get_prompt_version) | `get_prompt_version` |
| [`POST /v1/workflows/{wf_id}/prompts/sync`](#sync_prompts) | `sync_prompts` |

## `GET /v1/projects/{project_id}/prompts` { #list_prompts }

The project's saved prompts, by name.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_prompts` (every page: `iter_list_prompts`), TypeScript `listPrompts`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `next_cursor` in the body

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PromptPage`](schemas.md#promptpage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/prompts` { #create_prompt }

Save a new prompt with its first version.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `create_prompt`, TypeScript `createPrompt`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`PromptIn`](schemas.md#promptin)

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | Default `""`. |
| `labels` | array of string |  | labels that point at it |
| `message` | string |  | what this version is for Default `""`. |
| `name` | string | yes | lower case letters, digits, '-' and '_' |
| `text` | string | yes | version 1's text: a template, like a block's |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`PromptDetail`](schemas.md#promptdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/prompts/{prompt_name}` { #get_prompt }

A prompt, with its newest version's text.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_prompt`, TypeScript `getPrompt`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `prompt_name` | path | string | yes | the prompt's name, e.g. support-triage |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PromptDetail`](schemas.md#promptdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/projects/{project_id}/prompts/{prompt_name}` { #update_prompt }

Change a prompt's description (its text changes by saving a version).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `update_prompt`, TypeScript `updatePrompt`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `prompt_name` | path | string | yes | the prompt's name, e.g. support-triage |

**Body** (`application/json`, required): [`PromptPatch`](schemas.md#promptpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PromptOut`](schemas.md#promptout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}/prompts/{prompt_name}` { #delete_prompt }

Delete a prompt and all its versions; refused (409) while a workflow's draft names it. Published versions
keep their own copy of its text.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `delete_prompt`, TypeScript `deletePrompt`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `prompt_name` | path | string | yes | the prompt's name, e.g. support-triage |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/prompts/{prompt_name}/diff` { #diff_prompt_versions }

What changed from version a to version b.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `diff_prompt_versions`, TypeScript `diffPromptVersions`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `prompt_name` | path | string | yes | the prompt's name, e.g. support-triage |
| `a` | query | integer | yes | the older version |
| `b` | query | integer | yes | the newer version |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PromptDiffOut`](schemas.md#promptdiffout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}` { #set_prompt_label }

Point a label at a version (a new label, or one moved: a rollback is moving it back).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `set_prompt_label`, TypeScript `setPromptLabel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `prompt_name` | path | string | yes | the prompt's name, e.g. support-triage |
| `label` | path | string | yes | a label, e.g. production ('latest' is not one: it moves alone) |

**Body** (`application/json`, required): [`PromptLabelIn`](schemas.md#promptlabelin)

| Field | Type | Required | Description |
|---|---|---|---|
| `version` | integer | yes | the version the label points at from now on |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PromptOut`](schemas.md#promptout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}/prompts/{prompt_name}/labels/{label}` { #delete_prompt_label }

Remove a label. Blocks that name it fall back to their own text (W133) until it is set again.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `delete_prompt_label`, TypeScript `deletePromptLabel`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `prompt_name` | path | string | yes | the prompt's name, e.g. support-triage |
| `label` | path | string | yes | a label, e.g. production ('latest' is not one: it moves alone) |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/prompts/{prompt_name}/usage` { #prompt_usage }

Where the prompt is used: workflows' drafts that name it, and live deployments published with its text.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `prompt_usage`, TypeScript `promptUsage`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `prompt_name` | path | string | yes | the prompt's name, e.g. support-triage |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PromptUsageOut`](schemas.md#promptusageout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/prompts/{prompt_name}/versions` { #list_prompt_versions }

A prompt's versions, newest first, with their text.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_prompt_versions` (every page: `iter_list_prompt_versions`), TypeScript `listPromptVersions`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `next_cursor` in the body

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `prompt_name` | path | string | yes | the prompt's name, e.g. support-triage |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PromptVersionPage`](schemas.md#promptversionpage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/prompts/{prompt_name}/versions` { #add_prompt_version }

Save the prompt's next version (409 when its text is the newest version's), moving `labels` to it. Drafts
whose blocks follow 'latest' or a moved label use it in their next test run; published versions do not change.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `add_prompt_version`, TypeScript `addPromptVersion`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `prompt_name` | path | string | yes | the prompt's name, e.g. support-triage |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`PromptVersionIn`](schemas.md#promptversionin)

| Field | Type | Required | Description |
|---|---|---|---|
| `labels` | array of string |  | labels to move to it |
| `message` | string |  | what changed Default `""`. |
| `text` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`PromptVersionOut`](schemas.md#promptversionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/prompts/{prompt_name}/versions/{version}` { #get_prompt_version }

Get Prompt Version

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_prompt_version`, TypeScript `getPromptVersion`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `prompt_name` | path | string | yes | the prompt's name, e.g. support-triage |
| `version` | path | integer | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PromptVersionOut`](schemas.md#promptversionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/prompts/sync` { #sync_prompts }

Copy into the draft's blocks the text their saved prompts' labels point at now, and note those versions: what
saving a version or publishing does first. An edit of the draft like any other.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `sync_prompts`, TypeScript `syncPrompts`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PromptSyncOut`](schemas.md#promptsyncout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
