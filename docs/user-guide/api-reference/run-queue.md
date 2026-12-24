<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: run queue

The 5 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/deployments/{dep_id}/run-limit`](#get_deployment_run_limit) | `get_deployment_run_limit` |
| [`PUT /v1/deployments/{dep_id}/run-limit`](#put_deployment_run_limit) | `put_deployment_run_limit` |
| [`GET /v1/org/queue`](#org_queue) | `org_queue` |
| [`GET /v1/projects/{project_id}/run-limit`](#get_project_run_limit) | `get_project_run_limit` |
| [`PUT /v1/projects/{project_id}/run-limit`](#put_project_run_limit) | `put_project_run_limit` |

## `GET /v1/deployments/{dep_id}/run-limit` { #get_deployment_run_limit }

The deployment's own runs-at-once limit, for everyone together (null: none).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_deployment_run_limit`, TypeScript `getDeploymentRunLimit`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunLimit`](schemas.md#runlimit) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/deployments/{dep_id}/run-limit` { #put_deployment_run_limit }

Set the most of the deployment's runs that go at once, for everyone together (null: none). Never above the
organisation's limit. Its runs past it wait in the run queue; the project's own limit still holds.

- **Sign-in:** permission `deployment.manage` (built-in roles from builder up)
- **Clients:** Python `put_deployment_run_limit`, TypeScript `putDeploymentRunLimit`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`, required): [`RunLimit`](schemas.md#runlimit)

| Field | Type | Required | Description |
|---|---|---|---|
| `max_concurrent_runs` | integer or null |  | the most runs that go at once, for everyone together; more wait in the run queue. null: no limit of its own (the organisation's still holds) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunLimit`](schemas.md#runlimit) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/queue` { #org_queue }

The organisation's run queue now: how many runs go and wait, and the longest wait, per project. A project's
runs past its own limit, or the organisation's, wait; slots go round the projects (oldest first in each).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `org_queue`, TypeScript `orgQueue`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunQueueOut`](schemas.md#runqueueout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/run-limit` { #get_project_run_limit }

The project's own runs-at-once limit (null: none).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_project_run_limit`, TypeScript `getProjectRunLimit`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunLimit`](schemas.md#runlimit) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/run-limit` { #put_project_run_limit }

Set the most of the project's runs that go at once (project admins and organisation admins; null: none).
Never above the organisation's limit. Its runs past it wait in the run queue, and other projects' runs go by.

- **Sign-in:** permission `projects.manage` (built-in roles from admin up)
- **Clients:** Python `put_project_run_limit`, TypeScript `putProjectRunLimit`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`RunLimit`](schemas.md#runlimit)

| Field | Type | Required | Description |
|---|---|---|---|
| `max_concurrent_runs` | integer or null |  | the most runs that go at once, for everyone together; more wait in the run queue. null: no limit of its own (the organisation's still holds) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunLimit`](schemas.md#runlimit) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
