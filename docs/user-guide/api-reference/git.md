<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: git

The 6 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/git/hosts`](#hosts) | `hosts` |
| [`GET /v1/workflows/{wf_id}/git`](#get_link) | `get_link` |
| [`PUT /v1/workflows/{wf_id}/git`](#connect) | `connect` |
| [`DELETE /v1/workflows/{wf_id}/git`](#disconnect) | `disconnect` |
| [`POST /v1/workflows/{wf_id}/git/pull`](#pull) | `pull` |
| [`POST /v1/workflows/{wf_id}/git/push`](#push) | `push` |

## `GET /v1/git/hosts` { #hosts }

The Git hosts a workflow can be connected to, and whether this organisation can use the server's GitHub App.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `hosts`, TypeScript `hosts`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GitHostsOut`](schemas.md#githostsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/git` { #get_link }

The workflow's Git connection (null when it has none).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_link`, TypeScript `getLink`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GitLinkOut`](schemas.md#gitlinkout) or null |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/workflows/{wf_id}/git` { #connect }

Connect the workflow to a branch of a Git repository (or change where it is connected to). With `auth: app`
the server's GitHub App must be offered to the organisation and registered on the link's host.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `connect`, TypeScript `connect`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`GitLinkIn`](schemas.md#gitlinkin)

| Field | Type | Required | Description |
|---|---|---|---|
| `auth` | one of `"pat"`, `"app"` |  | pat: a token in a project secret; app: the server's GitHub App (GitHub) Default `"pat"`. |
| `auto` | one of `"off"`, `"publish"`, `"version"` |  | open or update the pull request on every publish, every version, or never Default `"publish"`. |
| `branch` | string | yes | the branch the pull requests come from |
| `folder` | string |  | where the workflow goes in the repository ('' = the root) Default `""`. |
| `host` | string |  | a self-managed server's https address (GitHub Enterprise Server, GitLab, Azure DevOps Server); '' = the provider's cloud Default `""`. |
| `provider` | one of `"github"`, `"gitlab"`, `"bitbucket"`, `"azure"` |  | the Git host Default `"github"`. |
| `repo` | string | yes | owner/name (GitLab: group/…/project; Azure DevOps: organisation/project/repository) |
| `target` | one of `"local"`, `"server"`, `"kubernetes"`, `"cloudrun"`, `"aws"`, `"azure"` |  | Default `"local"`. |
| `token_secret` | string or null |  | project secret holding the token (default: GITHUB_TOKEN, GITLAB_TOKEN, BITBUCKET_TOKEN or AZURE_DEVOPS_TOKEN) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GitLinkOut`](schemas.md#gitlinkout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/workflows/{wf_id}/git` { #disconnect }

Forget the connection (the branch and its pull requests stay on the Git host).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `disconnect`, TypeScript `disconnect`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/git/pull` { #pull }

Import the workflow on the branch into the draft. Refused (409) when the draft and the branch both changed
since the last sync, unless `overwrite`; save a version first to keep the draft.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `pull`, TypeScript `pull`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`PullIn`](schemas.md#pullin)

| Field | Type | Required | Description |
|---|---|---|---|
| `overwrite` | boolean |  | replace the draft even though it changed since the last sync Default `false`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PullOut`](schemas.md#pullout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/git/push` { #push }

Commit a version (or the draft) to the branch and open or update the pull request: its description is the
workflow's diff against the default branch, and a CI file runs the export's tests.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `push`, TypeScript `push`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`GitsyncPushIn`](schemas.md#gitsyncpushin)

| Field | Type | Required | Description |
|---|---|---|---|
| `message` | string or null |  | the commit message |
| `overwrite` | boolean |  | replace changes made on the branch since the last sync Default `false`. |
| `version` | string or null |  | a version's semver; the draft when left out |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PushOut`](schemas.md#pushout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
