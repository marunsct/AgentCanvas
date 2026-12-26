<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: versions

The 16 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/runs/{run_id}/test-case`](#test_case_from_run) | `test_case_from_run` |
| [`GET /v1/workflows/{wf_id}/contract`](#get_contract) | `get_contract` |
| [`GET /v1/workflows/{wf_id}/export.zip`](#export_zip) | `export_zip` |
| [`GET /v1/workflows/{wf_id}/export/plan`](#export_plan) | `export_plan` |
| [`POST /v1/workflows/{wf_id}/github`](#push_to_github) | `push_to_github` |
| [`GET /v1/workflows/{wf_id}/test-cases`](#list_test_cases) | `list_test_cases` |
| [`POST /v1/workflows/{wf_id}/test-cases`](#add_test_case) | `add_test_case` |
| [`POST /v1/workflows/{wf_id}/test-cases/run`](#run_test_cases) | `run_test_cases` |
| [`DELETE /v1/workflows/{wf_id}/test-cases/{case_id}`](#delete_test_case) | `delete_test_case` |
| [`GET /v1/workflows/{wf_id}/versions`](#list_versions) | `list_versions` |
| [`POST /v1/workflows/{wf_id}/versions`](#create_version) | `create_version` |
| [`GET /v1/workflows/{wf_id}/versions/{a}/contract-diff/{b}`](#contract_diff) | `contract_diff` |
| [`GET /v1/workflows/{wf_id}/versions/{a}/diff/{b}`](#diff_versions) | `diff_versions` |
| [`GET /v1/workflows/{wf_id}/versions/{a}/diff/{b}/files/{path}`](#diff_version_file) | `diff_version_file` |
| [`GET /v1/workflows/{wf_id}/versions/{ref}`](#get_version) | `get_version` |
| [`POST /v1/workflows/{wf_id}/versions/{ref}/restore`](#restore_version) | `restore_version` |

## `POST /v1/runs/{run_id}/test-case` { #test_case_from_run }

Record/replay: a run (e.g. from production) becomes a regression test replaying its model replies.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `test_case_from_run`, TypeScript `testCaseFromRun`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`FromRunIn`](schemas.md#fromrunin)

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `workflow_id` | string or null |  | the workflow the test case is meant for: a run of another one is refused |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`TestCaseOut`](schemas.md#testcaseout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/contract` { #get_contract }

What callers depend on: input/output fields, required context, pause points, and where it is exposed.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_contract`, TypeScript `getContract`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `version` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ContractOut`](schemas.md#contractout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/export.zip` { #export_zip }

The workflow (draft, or `?version=`) as a deployable project of its framework (or `?framework=`), with the
deploy kit for `target`, for every framework but the Echo demo engine.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `export_zip`, TypeScript `exportZip`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `version` | query | string or null |  |  |
| `target` | query | one of `"local"`, `"server"`, `"kubernetes"`, `"cloudrun"`, `"aws"`, `"azure"` |  |  |
| `framework` | query | string or null |  | another installed framework to export the workflow for |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/export/plan` { #export_plan }

What deploying the export to `target` will need, for any framework, before downloading it.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `export_plan`, TypeScript `exportPlan`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `target` | query | one of `"local"`, `"server"`, `"kubernetes"`, `"cloudrun"`, `"aws"`, `"azure"` |  |  |
| `version` | query | string or null |  |  |
| `framework` | query | string or null |  | another installed framework to export the workflow for |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ExportPlanOut`](schemas.md#exportplanout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/github` { #push_to_github }

Push the export (as `export.zip` would download it) to a Git repository as one commit: any Git host, GitHub
by default.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `push_to_github`, TypeScript `pushToGithub`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`GitHubPushIn`](schemas.md#githubpushin)

| Field | Type | Required | Description |
|---|---|---|---|
| `branch` | string | yes | created from the default branch if it is new |
| `folder` | string |  | where the export goes in the repository ('' = the root) Default `""`. |
| `host` | string |  | a self-managed server's https address ('' = the cloud) Default `""`. |
| `message` | string or null |  | the commit message |
| `provider` | one of `"github"`, `"gitlab"`, `"bitbucket"`, `"azure"` |  | the Git host Default `"github"`. |
| `repo` | string | yes | owner/name of the repository |
| `target` | one of `"local"`, `"server"`, `"kubernetes"`, `"cloudrun"`, `"aws"`, `"azure"` |  | Default `"local"`. |
| `token_secret` | string or null |  | project secret (default: GITHUB_TOKEN, GITLAB_TOKEN, BITBUCKET_TOKEN or AZURE_DEVOPS_TOKEN) |
| `version` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GitHubPushOut`](schemas.md#githubpushout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/test-cases` { #list_test_cases }

The workflow's test cases; a page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_test_cases` (every page: `iter_list_test_cases`), TypeScript `listTestCases`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`TestCaseOut`](schemas.md#testcaseout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/test-cases` { #add_test_case }

Save an input and what the run must produce (typically from a finished run: "Save as test case").

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `add_test_case`, TypeScript `addTestCase`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`TestCaseIn`](schemas.md#testcasein)

| Field | Type | Required | Description |
|---|---|---|---|
| `context` | object or null |  |  |
| `expect` | [`Expect`](schemas.md#expect) |  |  |
| `input` | object |  |  |
| `mocks` | object of array of any |  | model resource name -&gt; replies |
| `name` | string | yes |  |
| `pins` | object of object |  | node id -&gt; pinned output |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`TestCaseOut`](schemas.md#testcaseout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/test-cases/run` { #run_test_cases }

Run the saved cases against the draft (or a version) and report pass/fail per case.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `run_test_cases`, TypeScript `runTestCases`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`TestRunIn`](schemas.md#testrunin)

| Field | Type | Required | Description |
|---|---|---|---|
| `ids` | array of string or null |  | run only these cases (default: all) |
| `outcome` | boolean |  | also go on past each approval, as if it was approved, and say what the case would send (`outcome` of its result). Nothing is sent, and pass or fail stays what the case expects Default `false`. |
| `version` | string or null |  | run against a version instead of the draft |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TestRunOut`](schemas.md#testrunout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/workflows/{wf_id}/test-cases/{case_id}` { #delete_test_case }

Delete Test Case

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `delete_test_case`, TypeScript `deleteTestCase`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `case_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/versions` { #list_versions }

The workflow's versions, newest first; a page at a time with `limit` and `cursor` (the next page's cursor:
`X-Next-Cursor`, `Link`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_versions` (every page: `iter_list_versions`), TypeScript `listVersions`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: every version) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |
| `before` | query | string or null |  | **Deprecated.** the id of the last version of the previous page: use `cursor` |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`VersionOut`](schemas.md#versionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/versions` { #create_version }

Snapshot the draft IR, layout and workspace commit as the next semver (409 when nothing changed). Blocks that
take a saved prompt get the text its label points at now first, so the version holds it.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `create_version`, TypeScript `createVersion`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`VersionIn`](schemas.md#versionin)

| Field | Type | Required | Description |
|---|---|---|---|
| `bump` | one of `"major"`, `"minor"`, `"patch"` |  | Default `"minor"`. |
| `message` | string |  | Default `""`. |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`VersionOut`](schemas.md#versionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/versions/{a}/contract-diff/{b}` { #contract_diff }

Contract changes from `a` to `b` (version or `draft`); `breaking` ones affect existing callers.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `contract_diff`, TypeScript `contractDiff`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `a` | path | string | yes |  |
| `b` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`ContractChange`](schemas.md#contractchange) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/versions/{a}/diff/{b}` { #diff_versions }

What changed from `a` to `b` (version id, semver or `draft`): elements added/removed/changed, per field, and
the workspace files that differ between them.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `diff_versions`, TypeScript `diffVersions`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `a` | path | string | yes |  |
| `b` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DiffOut`](schemas.md#diffout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/versions/{a}/diff/{b}/files/{path}` { #diff_version_file }

One workspace file as `a` runs it and as `b` does (see the diff's `code`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `diff_version_file`, TypeScript `diffVersionFile`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `a` | path | string | yes |  |
| `b` | path | string | yes |  |
| `path` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`CodeFileDiff`](schemas.md#codefilediff) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/versions/{ref}` { #get_version }

Get Version

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_version`, TypeScript `getVersion`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `ref` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`VersionDetail`](schemas.md#versiondetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/versions/{ref}/restore` { #restore_version }

Replace the draft by a version (an ordinary edit: the version itself never changes). Blocks that followed the
project's model in the draft it was saved from follow it again.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `restore_version`, TypeScript `restoreVersion`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `ref` | path | string | yes |  |
| `If-Match` | header | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`WorkflowOut`](schemas.md#workflowout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
