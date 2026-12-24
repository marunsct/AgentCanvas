<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: evaluators

The 7 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/evaluator-kinds`](#evaluator_kinds) | `evaluator_kinds` |
| [`PATCH /v1/evaluators/{evaluator_id}`](#update_evaluator) | `update_evaluator` |
| [`DELETE /v1/evaluators/{evaluator_id}`](#delete_evaluator) | `delete_evaluator` |
| [`POST /v1/evaluators/{evaluator_id}/calibrate`](#calibrate_evaluator) | `calibrate_evaluator` |
| [`POST /v1/evaluators/{evaluator_id}/try`](#try_evaluator) | `try_evaluator` |
| [`GET /v1/workflows/{wf_id}/evaluators`](#list_evaluators) | `list_evaluators` |
| [`POST /v1/workflows/{wf_id}/evaluators`](#create_evaluator) | `create_evaluator` |

## `GET /v1/evaluator-kinds` { #evaluator_kinds }

Every kind of evaluator with its form: label, what it checks, the schema of its config, its pass mark.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `evaluator_kinds`, TypeScript `evaluatorKinds`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`EvaluatorKindOut`](schemas.md#evaluatorkindout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/evaluators/{evaluator_id}` { #update_evaluator }

Update Evaluator

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `update_evaluator`, TypeScript `updateEvaluator`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `evaluator_id` | path | string | yes |  |

**Body** (`application/json`, required): [`EvaluatorPatch`](schemas.md#evaluatorpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object or null |  |  |
| `name` | string or null |  |  |
| `threshold` | number or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`EvaluatorOut`](schemas.md#evaluatorout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/evaluators/{evaluator_id}` { #delete_evaluator }

Delete Evaluator

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `delete_evaluator`, TypeScript `deleteEvaluator`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `evaluator_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/evaluators/{evaluator_id}/calibrate` { #calibrate_evaluator }

Calibrate the evaluator against people (AIQ-08b): score the newest runs people labelled (a queue's criterion,
or end users' thumbs) with the evaluator as it is saved, and compare the verdicts: agreement, Cohen's kappa, the
confusion counts and the runs they disagreed on most. The result is kept on the evaluator until its settings
change (then it is stale). Each run is one judge call, counted against the spending caps.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `calibrate_evaluator`, TypeScript `calibrateEvaluator`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `evaluator_id` | path | string | yes |  |

**Body** (`application/json`, required): [`CalibrateIn`](schemas.md#calibratein)

| Field | Type | Required | Description |
|---|---|---|---|
| `criterion` | string or null |  | its rubric criterion that matches this evaluator |
| `days` | integer |  | labels given in the last this many days Default `90`. |
| `labels` | one of `"annotation"`, `"feedback"` |  | annotation: reviewers' points on one criterion of a queue; feedback: end users' thumbs up/down Default `"annotation"`. |
| `queue_id` | string or null |  | the annotation queue (labels: annotation) |
| `runs` | integer |  | the newest labelled runs to score (each is one judge call) Default `50`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`EvaluatorOut`](schemas.md#evaluatorout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/evaluators/{evaluator_id}/try` { #try_evaluator }

Score a hand-written observation (input, output, reference, trajectory) without running anything.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `try_evaluator`, TypeScript `tryEvaluator`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `evaluator_id` | path | string | yes |  |

**Body** (`application/json`, required): [`Observation`](schemas.md#observation)

| Field | Type | Required | Description |
|---|---|---|---|
| `acted` | array of object or null |  | a dry run: the calls of tools that change things it recorded instead ({tool, args}) |
| `calls` | array of [`EvaluationToolCall`](schemas.md#evaluationtoolcall) or null |  | the same calls with their arguments (default: the trajectory's names, no arguments) |
| `error` | string or null |  |  |
| `expected_trajectory` | array of string or [`EvaluationToolCall`](schemas.md#evaluationtoolcall) or null |  |  |
| `input` | object |  |  |
| `output` | object |  |  |
| `reference` | object |  |  |
| `status` | string |  | Default `"success"`. |
| `trajectory` | array of string |  | tool calls the run made, in order |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`Score`](schemas.md#score) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/evaluators` { #list_evaluators }

List Evaluators

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_evaluators` (every page: `iter_list_evaluators`), TypeScript `listEvaluators`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`EvaluatorOut`](schemas.md#evaluatorout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/evaluators` { #create_evaluator }

Create Evaluator

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `create_evaluator`, TypeScript `createEvaluator`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`EvaluatorIn`](schemas.md#evaluatorin)

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object |  |  |
| `kind` | one of `"exact"`, `"regex"`, `"json_schema"`, `"llm_judge"`, `"trajectory"`, `"code"`, `"composite"`, `"pairwise"`, `"retrieval"`, `"red_team"`, `"classifier"` | yes |  |
| `name` | string | yes |  |
| `threshold` | number or null |  | passes at score &gt;= threshold |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`EvaluatorOut`](schemas.md#evaluatorout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
