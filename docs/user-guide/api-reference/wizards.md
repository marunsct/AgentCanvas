<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: wizards

The 4 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/projects/{project_id}/recipes/{recipe_key}/apply`](#apply_recipe) | `apply_recipe` |
| [`GET /v1/recipes`](#list_recipes) | `list_recipes` |
| [`GET /v1/workflows/{wf_id}/go-live`](#get_go_live) | `get_go_live` |
| [`POST /v1/workflows/{wf_id}/go-live/{check_id}/fix`](#fix_go_live) | `fix_go_live` |

## `POST /v1/projects/{project_id}/recipes/{recipe_key}/apply` { #apply_recipe }

Make what the wizard's answers describe: a workflow, its trigger (switched off: the Go-live checklist turns it
on), who hears when it fails, who gets its results, and a saved test with a sample. All of it or nothing.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `apply_recipe`, TypeScript `applyRecipe`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `recipe_key` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ApplyIn`](schemas.md#applyin)

| Field | Type | Required | Description |
|---|---|---|---|
| `answers` | object |  | question id -&gt; answer: a choice's value, text, e-mail addresses, a connection's id, a knowledge base's name, a time (HH:MM), a time zone, or a channel or folder of an app (its id, or an object with the question's `fields`) |
| `name` | string or null |  | the workflow's name (default: the wizard's) |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`RecipeApplied`](schemas.md#recipeapplied) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/recipes` { #list_recipes }

The outcome wizards: what each one does, its plain questions and what applying it makes.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_recipes`, TypeScript `listRecipes`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`RecipeOut`](schemas.md#recipeout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/go-live` { #get_go_live }

What is left before the workflow does its job on its own: each check with why and a fix.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_go_live`, TypeScript `getGoLive`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GoLiveOut`](schemas.md#goliveout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/go-live/{check_id}/fix` { #fix_go_live }

Do a check's one-click fix: `trigger` turns the switched-off triggers on (running the published version),
`alerts` sends failure alerts to you by e-mail, `tests` saves the last good run as a test, `approver_notices`
e-mails the people who may decide (an admin of the organisation: everyone, for every workflow; anyone else:
themselves). Answers the new list.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `fix_go_live`, TypeScript `fixGoLive`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `check_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GoLiveOut`](schemas.md#goliveout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
