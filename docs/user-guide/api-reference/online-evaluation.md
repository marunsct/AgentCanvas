<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: online evaluation

The 9 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/deployments/{dep_id}/online-evaluators`](#list_online) | `list_online` |
| [`POST /v1/deployments/{dep_id}/online-evaluators`](#add_online) | `add_online` |
| [`GET /v1/deployments/{dep_id}/scored-runs`](#scored_runs) | `scored_runs` |
| [`GET /v1/deployments/{dep_id}/scores`](#score_summary) | `score_summary` |
| [`POST /v1/deployments/{dep_id}/scores/backfill`](#backfill_scores) | `backfill_scores` |
| [`PATCH /v1/online-evaluators/{oev_id}`](#update_online) | `update_online` |
| [`DELETE /v1/online-evaluators/{oev_id}`](#delete_online) | `delete_online` |
| [`GET /v1/threads/{thread_id}/scores`](#thread_scores) | `thread_scores` |
| [`GET /v1/workflows/{wf_id}/alerts`](#list_alerts) | `list_alerts` |

## `GET /v1/deployments/{dep_id}/online-evaluators` { #list_online }

List Online

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_online` (every page: `iter_list_online`), TypeScript `listOnline`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`OnlineOut`](schemas.md#onlineout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/online-evaluators` { #add_online }

Score a sample of this deployment's finished runs with one of the workflow's evaluators.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `add_online`, TypeScript `addOnline`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`OnlineIn`](schemas.md#onlinein)

| Field | Type | Required | Description |
|---|---|---|---|
| `alert_below` | number or null |  | alert when the window mean is below |
| `alert_drop` | number or null |  | alert when the window mean is this far below the trailing 7-day mean |
| `evaluator_id` | string | yes |  |
| `filter` | [`FilterIn`](schemas.md#filterin) |  |  |
| `min_samples` | integer |  | scored runs a window needs before rules apply Default `5`. |
| `sampling` | number |  | share of matching runs scored Default `1.0`. |
| `window_minutes` | integer |  | Default `60`. |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`OnlineOut`](schemas.md#onlineout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/scored-runs` { #scored_runs }

The deployment's latest scored runs, newest first, with their scores.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `scored_runs`, TypeScript `scoredRuns`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `limit` | query | integer |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`ScoredRunOut`](schemas.md#scoredrunout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/scores` { #score_summary }

Online scores per evaluator, by hour or day, over the last `days` days.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `score_summary`, TypeScript `scoreSummary`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `bucket` | query | one of `"hour"`, `"day"` |  |  |
| `days` | query | integer |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`BucketOut`](schemas.md#bucketout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/scores/backfill` { #backfill_scores }

Score the deployment's past runs with its online evaluators (one added later, or runs a full backlog left
out): the runs are queued, and workers score them like new ones. Asking again queues only what is neither
scored nor waiting.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `backfill_scores`, TypeScript `backfillScores`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`BackfillIn`](schemas.md#backfillin)

| Field | Type | Required | Description |
|---|---|---|---|
| `days` | integer |  | runs that started in the last this many days Default `7`. |
| `limit` | integer |  | runs looked at, newest first Default `200`. |
| `online_evaluator_ids` | array of string or null |  | only these online evaluators of the deployment (default: all) |
| `sampling` | boolean |  | apply each evaluator's sampling rate; false: score every run Default `true`. |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response Headers: `Idempotency-Replayed`. | [`BackfillOut`](schemas.md#backfillout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/online-evaluators/{oev_id}` { #update_online }

Update Online

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `update_online`, TypeScript `updateOnline`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `oev_id` | path | string | yes |  |

**Body** (`application/json`, required): [`OnlinePatch`](schemas.md#onlinepatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `alert_below` | number or null |  |  |
| `alert_drop` | number or null |  |  |
| `filter` | [`FilterIn`](schemas.md#filterin) or null |  |  |
| `min_samples` | integer or null |  |  |
| `sampling` | number or null |  |  |
| `window_minutes` | integer or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OnlineOut`](schemas.md#onlineout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/online-evaluators/{oev_id}` { #delete_online }

Delete Online

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `delete_online`, TypeScript `deleteOnline`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `oev_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/threads/{thread_id}/scores` { #thread_scores }

Every score given to the thread's runs (online evaluators, feedback, reviewers), oldest first.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `thread_scores` (every page: `iter_thread_scores`), TypeScript `threadScores`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ScoreOut`](schemas.md#scoreout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/alerts` { #list_alerts }

List Alerts

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_alerts` (every page: `iter_list_alerts`), TypeScript `listAlerts`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `state` | query | one of `"open"`, `"all"` |  |  |
| `limit` | query | integer |  | at most this many |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`AlertOut`](schemas.md#alertout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
