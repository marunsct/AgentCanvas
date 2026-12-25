<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: projects

The 14 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/projects`](#list_projects) | `list_projects` |
| [`POST /v1/projects`](#create_project) | `create_project` |
| [`PATCH /v1/projects/{project_id}`](#rename_project) | `rename_project` |
| [`DELETE /v1/projects/{project_id}`](#delete_project) | `delete_project` |
| [`GET /v1/projects/{project_id}/live`](#project_live) | `project_live` |
| [`GET /v1/projects/{project_id}/members`](#list_project_members) | `list_project_members` |
| [`PUT /v1/projects/{project_id}/members`](#put_project_member) | `put_project_member` |
| [`DELETE /v1/projects/{project_id}/members/{member_id}`](#delete_project_member) | `delete_project_member` |
| [`GET /v1/projects/{project_id}/model-defaults`](#get_model_defaults) | `get_model_defaults` |
| [`PUT /v1/projects/{project_id}/model-defaults`](#put_model_defaults) | `put_model_defaults` |
| [`GET /v1/projects/{project_id}/spending-caps`](#get_spending_caps) | `get_spending_caps` |
| [`PUT /v1/projects/{project_id}/spending-caps`](#put_spending_caps) | `put_spending_caps` |
| [`PUT /v1/projects/{project_id}/workspace`](#set_project_workspace) | `set_project_workspace` |
| [`GET /v1/workspaces`](#list_workspaces) | `list_workspaces` |

## `GET /v1/projects` { #list_projects }

The projects you see (all of the organisation's, unless its projects are private), with your role in each; a
page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_projects` (every page: `iter_list_projects`), TypeScript `listProjects`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `workspace_id` | query | string or null |  | only the projects in this Matura workspace |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ProjectOut`](schemas.md#projectout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects` { #create_project }

A new project in the caller's organisation (409 when the name is taken there), optionally in one of its
Matura workspaces (422 when that is not an active workspace of the organisation). With the organisation's projects
private, whoever creates one becomes its admin (else they could not see it).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `create_project`, TypeScript `createProject`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ProjectIn`](schemas.md#projectin)

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `workspace_id` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`ProjectOut`](schemas.md#projectout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/projects/{project_id}` { #rename_project }

Rename a project (409 when another project of the organisation has the name).

- **Sign-in:** permission `projects.manage` (built-in roles from admin up)
- **Clients:** Python `rename_project`, TypeScript `renameProject`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ProjectRenameIn`](schemas.md#projectrenamein)

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ProjectOut`](schemas.md#projectout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}` { #delete_project }

Delete a project with everything in it: workflows and their versions, deployments (their endpoints stop
answering), runs, datasets, knowledge, secrets and the workspace's code. An organisation keeps at least one
project (409 for the last one), and none a legal hold keeps (409). Admins only.

- **Sign-in:** permission `projects.manage` (built-in roles from admin up)
- **Clients:** Python `delete_project`, TypeScript `deleteProject`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/live` { #project_live }

Every workflow of the project, newest change first, with its deployments (version, addresses, share link),
triggers (next and last run of a schedule, a webhook's address) and last run.
Reads a definition only of a published version saved before versions kept their workspace files and model.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `project_live` (every page: `iter_project_live`), TypeScript `projectLive`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`WorkflowLiveOut`](schemas.md#workflowliveout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/members` { #list_project_members }

The people and SCIM groups bound to the project, with their role there. Organisation admins are admins of every
project without being listed.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_project_members` (every page: `iter_list_project_members`), TypeScript `listProjectMembers`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ProjectMemberOut`](schemas.md#projectmemberout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/members` { #put_project_member }

Add a member of the organisation, or one of its SCIM groups, to the project with a role, or change that role
(project admins and organisation admins). The role may be above their organisation role: it applies here only.

- **Sign-in:** permission `members.manage` (built-in roles from admin up)
- **Clients:** Python `put_project_member`, TypeScript `putProjectMember`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ProjectMemberIn`](schemas.md#projectmemberin)

| Field | Type | Required | Description |
|---|---|---|---|
| `email` | string or null |  |  |
| `group` | string or null |  | a SCIM group's display name |
| `role` | string | yes | a built-in role, a ready-made one (auditor, publisher) or the organisation's own |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ProjectMemberOut`](schemas.md#projectmemberout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/projects/{project_id}/members/{member_id}` { #delete_project_member }

Take a person or group out of the project. With the organisation's projects private, they no longer see it
(unless another binding, or being an organisation admin, still lets them).

- **Sign-in:** permission `members.manage` (built-in roles from admin up)
- **Clients:** Python `delete_project_member`, TypeScript `deleteProjectMember`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `member_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/model-defaults` { #get_model_defaults }

The project's models by purpose: chat, judges, simulated users, embeddings, and why each is what it is.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_model_defaults`, TypeScript `getModelDefaults`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ModelDefaultsOut`](schemas.md#modeldefaultsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/model-defaults` { #put_model_defaults }

Put Model Defaults

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `put_model_defaults`, TypeScript `putModelDefaults`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ModelDefaultsIn`](schemas.md#modeldefaultsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `embedding` | string or null |  |  |
| `judge` | string or null |  |  |
| `simulated_user` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ModelDefaultsOut`](schemas.md#modeldefaultsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/spending-caps` { #get_spending_caps }

The project's spending caps, the organisation's that bind it too, and what the project spent today and this
month (UTC), as the caps count it (project admins and organisation admins).

- **Sign-in:** permission `spending.read` (built-in roles from admin up)
- **Clients:** Python `get_spending_caps`, TypeScript `getSpendingCaps`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ProjectCapsOut`](schemas.md#projectcapsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/spending-caps` { #put_spending_caps }

Cap what the project spends a UTC day and a calendar month, in USD (project admins and organisation admins). A
field left out keeps its value, null removes the cap. Never above the organisation's cap, which binds the project
as well; at a cap, the project's new runs are refused (429) and its runs in flight stop.

- **Sign-in:** permission `spending.manage` (built-in roles from admin up)
- **Clients:** Python `put_spending_caps`, TypeScript `putSpendingCaps`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ProjectCaps`](schemas.md#projectcaps)

| Field | Type | Required | Description |
|---|---|---|---|
| `max_cost_usd_day` | number or null |  | USD a UTC day for the project |
| `max_cost_usd_month` | number or null |  | USD a calendar month (UTC) for the project |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ProjectCaps`](schemas.md#projectcaps) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/projects/{project_id}/workspace` { #set_project_workspace }

Move a project into a Matura workspace, or out of one with `workspace_id: null`. Admins only.

- **Sign-in:** permission `projects.manage` (built-in roles from admin up)
- **Clients:** Python `set_project_workspace`, TypeScript `setProjectWorkspace`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ProjectWorkspaceIn`](schemas.md#projectworkspacein)

| Field | Type | Required | Description |
|---|---|---|---|
| `workspace_id` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ProjectOut`](schemas.md#projectout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workspaces` { #list_workspaces }

The organisation's Matura workspaces, the default one first (Matura mode; empty otherwise). Workspaces are
made and named in Matura; projects can be placed in one to group them.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_workspaces`, TypeScript `listWorkspaces`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`WorkspaceOut`](schemas.md#workspaceout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
