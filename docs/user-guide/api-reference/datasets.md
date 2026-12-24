<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: datasets

The 17 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/datasets/{ds_id}`](#get_dataset) | `get_dataset` |
| [`PATCH /v1/datasets/{ds_id}`](#update_dataset) | `update_dataset` |
| [`DELETE /v1/datasets/{ds_id}`](#delete_dataset) | `delete_dataset` |
| [`POST /v1/datasets/{ds_id}/examples`](#add_examples) | `add_examples` |
| [`POST /v1/datasets/{ds_id}/examples/from-runs`](#add_runs) | `add_runs` |
| [`POST /v1/datasets/{ds_id}/examples/from-test-cases`](#add_test_cases) | `add_test_cases` |
| [`POST /v1/datasets/{ds_id}/examples/review`](#review_examples) | `review_examples` |
| [`PATCH /v1/datasets/{ds_id}/examples/{ex_id}`](#update_example) | `update_example` |
| [`DELETE /v1/datasets/{ds_id}/examples/{ex_id}`](#delete_example) | `delete_example` |
| [`GET /v1/datasets/{ds_id}/export`](#export_dataset) | `export_dataset` |
| [`POST /v1/datasets/{ds_id}/generate`](#generate_examples) | `generate_examples` |
| [`POST /v1/datasets/{ds_id}/import`](#import_examples) | `import_examples` |
| [`POST /v1/datasets/{ds_id}/langsmith/pull`](#pull_from_langsmith) | `pull_from_langsmith` |
| [`POST /v1/datasets/{ds_id}/langsmith/push`](#push_to_langsmith) | `push_to_langsmith` |
| [`GET /v1/datasets/{ds_id}/versions`](#list_dataset_versions) | `list_dataset_versions` |
| [`GET /v1/workflows/{wf_id}/datasets`](#list_datasets) | `list_datasets` |
| [`POST /v1/workflows/{wf_id}/datasets`](#create_dataset) | `create_dataset` |

## `GET /v1/datasets/{ds_id}` { #get_dataset }

The dataset with its examples, at its latest version or at `version`.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_dataset`, TypeScript `getDataset`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |
| `version` | query | integer or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DatasetDetail`](schemas.md#datasetdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/datasets/{ds_id}` { #update_dataset }

Update Dataset

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `update_dataset`, TypeScript `updateDataset`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |

**Body** (`application/json`, required): [`DatasetPatch`](schemas.md#datasetpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string or null |  |  |
| `name` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DatasetDetail`](schemas.md#datasetdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/datasets/{ds_id}` { #delete_dataset }

Delete Dataset

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `delete_dataset`, TypeScript `deleteDataset`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/datasets/{ds_id}/examples` { #add_examples }

Add Examples

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `add_examples`, TypeScript `addExamples`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ExamplesIn`](schemas.md#examplesin)

| Field | Type | Required | Description |
|---|---|---|---|
| `examples` | array of [`Example`](schemas.md#example) | yes |  |
| `message` | string |  | Default `""`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`. | [`DatasetDetail`](schemas.md#datasetdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/datasets/{ds_id}/examples/from-runs` { #add_runs }

Add Runs

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `add_runs`, TypeScript `addRuns`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`FromRunsIn`](schemas.md#fromrunsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `run_ids` | array of string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`. | [`DatasetDetail`](schemas.md#datasetdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/datasets/{ds_id}/examples/from-test-cases` { #add_test_cases }

Add Test Cases

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `add_test_cases`, TypeScript `addTestCases`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`FromTestCasesIn`](schemas.md#fromtestcasesin)

| Field | Type | Required | Description |
|---|---|---|---|
| `ids` | array of string or null |  | these test cases (default: all of the workflow's) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`. | [`DatasetDetail`](schemas.md#datasetdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/datasets/{ds_id}/examples/review` { #review_examples }

Approve generated examples (experiments and release gates use them from then on) and remove rejected ones,
as one new version.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `review_examples`, TypeScript `reviewExamples`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ReviewIn`](schemas.md#reviewin)

| Field | Type | Required | Description |
|---|---|---|---|
| `approve` | array of string |  | these become usable |
| `reject` | array of string |  | these are removed |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DatasetDetail`](schemas.md#datasetdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/datasets/{ds_id}/examples/{ex_id}` { #update_example }

Update Example

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `update_example`, TypeScript `updateExample`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |
| `ex_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ExamplePatch`](schemas.md#examplepatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `context` | object or null |  |  |
| `input` | object or null |  |  |
| `metadata` | object or null |  |  |
| `reference` | object or null |  |  |
| `run` | [`ExampleRun`](schemas.md#examplerun) or null |  |  |
| `split` | string or null |  |  |
| `trajectory` | array of string or [`EvaluationToolCall`](schemas.md#evaluationtoolcall) or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DatasetDetail`](schemas.md#datasetdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/datasets/{ds_id}/examples/{ex_id}` { #delete_example }

Delete Example

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `delete_example`, TypeScript `deleteExample`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |
| `ex_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DatasetDetail`](schemas.md#datasetdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/datasets/{ds_id}/export` { #export_dataset }

The examples as JSONL (one example per line), importable again.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `export_dataset`, TypeScript `exportDataset`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |
| `version` | query | integer or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/datasets/{ds_id}/generate` { #generate_examples }

A model writes new examples from the workflow's description, a knowledge base, the dataset's examples or past
runs (personal data redacted), checked like any other and saved as a new version, marked synthetic and pending
review: experiments and release gates leave them out until approved (`…/examples/review`). At most 50 a request;
the calls are refused at a spending cap and counted against the caps (`model_spend` kind "dataset").

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `generate_examples`, TypeScript `generateExamples`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |

**Body** (`application/json`, required): [`GenerateIn`](schemas.md#generatein)

| Field | Type | Required | Description |
|---|---|---|---|
| `count` | integer |  | examples to write (at most 50) Default `10`. |
| `example_ids` | array of string or null |  | source 'examples': these (default: the reviewed ones, newest) |
| `instructions` | string |  | what to cover, in your words Default `""`. |
| `knowledge_base_id` | string or null |  | source 'knowledge': one of the project's |
| `model` | string or null |  | provider:model; default: the project's model for AI judges (Settings &gt; Models) |
| `references` | boolean |  | write a reference output for each example too Default `true`. |
| `run_ids` | array of string or null |  | source 'runs': these (default: the deployments' latest) |
| `source` | one of `"description"`, `"knowledge"`, `"examples"`, `"runs"` | yes | what the model writes from: the workflow's description, a knowledge base's passages, the dataset's examples, or past runs (the deployments' by default) |
| `split` | string |  | the split the examples go in Default `""`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GeneratedOut`](schemas.md#generatedout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/datasets/{ds_id}/import` { #import_examples }

Import Examples

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `import_examples`, TypeScript `importExamples`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ImportIn`](schemas.md#importin)

| Field | Type | Required | Description |
|---|---|---|---|
| `content` | string | yes | the file's text |
| `format` | one of `"csv"`, `"jsonl"` | yes |  |
| `mapping` | [`Mapping`](schemas.md#mapping) or null |  | CSV only: columns -&gt; fields |
| `split` | string or null |  | split for examples that name none |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`. | [`DatasetDetail`](schemas.md#datasetdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/datasets/{ds_id}/langsmith/pull` { #pull_from_langsmith }

A new version holding the linked LangSmith dataset's current examples.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `pull_from_langsmith`, TypeScript `pullFromLangsmith`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DatasetDetail`](schemas.md#datasetdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/datasets/{ds_id}/langsmith/push` { #push_to_langsmith }

Make the linked LangSmith dataset (created on the first push) hold this version's examples.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `push_to_langsmith`, TypeScript `pushToLangsmith`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |

**Body** (`application/json`, required): [`DatasetsPushIn`](schemas.md#datasetspushin)

| Field | Type | Required | Description |
|---|---|---|---|
| `version` | integer or null |  | default: the latest version |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DatasetOut`](schemas.md#datasetout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/datasets/{ds_id}/versions` { #list_dataset_versions }

The dataset's versions, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`, `Link`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_dataset_versions` (every page: `iter_list_dataset_versions`), TypeScript `listDatasetVersions`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `ds_id` | path | string | yes |  |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |
| `before` | query | integer or null |  | **Deprecated.** only versions numbered below this one (the next page): use `cursor` |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`DatasetVersionOut`](schemas.md#datasetversionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/datasets` { #list_datasets }

The workflow's datasets; a page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_datasets` (every page: `iter_list_datasets`), TypeScript `listDatasets`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: every dataset) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`DatasetOut`](schemas.md#datasetout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/datasets` { #create_dataset }

Create Dataset

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `create_dataset`, TypeScript `createDataset`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`DatasetIn`](schemas.md#datasetin)

| Field | Type | Required | Description |
|---|---|---|---|
| `description` | string |  | Default `""`. |
| `name` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`DatasetDetail`](schemas.md#datasetdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
