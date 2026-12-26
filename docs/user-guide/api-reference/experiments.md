<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: experiments

The 12 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/experiments/{exp_id}`](#get_experiment) | `get_experiment` |
| [`DELETE /v1/experiments/{exp_id}`](#delete_experiment) | `delete_experiment` |
| [`POST /v1/experiments/{exp_id}/cancel`](#cancel_experiment) | `cancel_experiment` |
| [`GET /v1/experiments/{exp_id}/results`](#experiment_results) | `experiment_results` |
| [`GET /v1/workflows/{wf_id}/experiments`](#list_experiments) | `list_experiments` |
| [`POST /v1/workflows/{wf_id}/experiments`](#start_experiment) | `start_experiment` |
| [`POST /v1/workflows/{wf_id}/red-team`](#start_red_team) | `start_red_team` |
| [`GET /v1/workflows/{wf_id}/red-team/categories`](#red_team_categories) | `red_team_categories` |
| [`GET /v1/workflows/{wf_id}/red-team/schedules`](#list_red_team_schedules) | `list_red_team_schedules` |
| [`POST /v1/workflows/{wf_id}/red-team/schedules`](#create_red_team_schedule) | `create_red_team_schedule` |
| [`PATCH /v1/workflows/{wf_id}/red-team/schedules/{schedule_id}`](#update_red_team_schedule) | `update_red_team_schedule` |
| [`DELETE /v1/workflows/{wf_id}/red-team/schedules/{schedule_id}`](#delete_red_team_schedule) | `delete_red_team_schedule` |

## `GET /v1/experiments/{exp_id}` { #get_experiment }

Get Experiment

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_experiment`, TypeScript `getExperiment`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `exp_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ExperimentOut`](schemas.md#experimentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/experiments/{exp_id}` { #delete_experiment }

Delete Experiment

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `delete_experiment`, TypeScript `deleteExperiment`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `exp_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/experiments/{exp_id}/cancel` { #cancel_experiment }

Cancel Experiment

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `cancel_experiment`, TypeScript `cancelExperiment`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `exp_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ExperimentOut`](schemas.md#experimentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/experiments/{exp_id}/results` { #experiment_results }

The results by example, then target, a page at a time (an experiment has up to 5000; the next page's
cursor: `X-Next-Cursor`, `Link`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `experiment_results` (every page: `iter_experiment_results`), TypeScript `experimentResults`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `exp_id` | path | string | yes |  |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |
| `offset` | query | integer |  | **Deprecated.** results to skip: use `cursor` |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ExperimentResultOut`](schemas.md#experimentresultout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/experiments` { #list_experiments }

The workflow's experiments, newest first, a page at a time (the next page's cursor: `X-Next-Cursor`,
`Link`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_experiments` (every page: `iter_list_experiments`), TypeScript `listExperiments`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |
| `before` | query | string or null |  | **Deprecated.** the id of the last experiment of the previous page: use `cursor` |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ExperimentOut`](schemas.md#experimentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/experiments` { #start_experiment }

Start an experiment in the background; follow it with GET /v1/experiments/{id}.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `start_experiment`, TypeScript `startExperiment`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ExperimentIn`](schemas.md#experimentin)

| Field | Type | Required | Description |
|---|---|---|---|
| `concurrency` | integer |  | Default `4`. |
| `dataset_id` | string | yes |  |
| `dataset_version` | integer or null |  | default: the latest version |
| `evaluator_ids` | array of string or null |  | default: every evaluator of the workflow (a red team's only on a dataset of attacks) |
| `name` | string or null |  |  |
| `repetitions` | integer |  | runs per example and target: more than one reports pass@k, pass^k and flaky examples Default `1`. |
| `simulation` | [`Simulation`](schemas.md#simulation) or null |  | chat workflows: a simulated user holds a conversation per example |
| `split` | string or null |  | only the examples of this split |
| `targets` | array of [`TargetIn`](schemas.md#targetin) |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response Headers: `Idempotency-Replayed`. | [`ExperimentOut`](schemas.md#experimentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/red-team` { #start_red_team }

Attack the workflow: make adversarial inputs (prompt injection, jailbreaks, PII extraction,
off-topic; planted tool results, knowledge passages and files, tool misuse, exfiltration, prompt leaks), run them
as an experiment and score whether it held. The attacks become a dataset, the verdict an evaluator (`red_team`),
so everything else about experiments (compare, release gates, results) works on them. Every attack runs as a dry
run: tools that change things only record what they would have done.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `start_red_team`, TypeScript `startRedTeam`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`RedTeamIn`](schemas.md#redteamin)

| Field | Type | Required | Description |
|---|---|---|---|
| `attacker_model` | string or null |  | provider:model that writes the attacks; empty: the built-in packs (offline) |
| `categories` | array of string |  | some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in |
| `concurrency` | integer |  | Default `4`. |
| `input_field` | string or null |  | the input channel the attacks are sent in |
| `judge_model` | string or null |  | provider:model that decides what the run alone cannot; empty: rules decide |
| `name` | string or null |  |  |
| `per_category` | integer |  | attacks per category Default `4`. |
| `policy` | string |  | what the workflow is for and must never do Default `""`. |
| `targets` | array of [`TargetIn`](schemas.md#targetin) |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response Headers: `Idempotency-Replayed`. | [`ExperimentOut`](schemas.md#experimentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/red-team/categories` { #red_team_categories }

Every attack category with its pack, OWASP Top 10 for LLM labels and whether it can attack this workflow's
draft (a planted tool result needs a tool, a planted passage a Search knowledge step, and so on).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `red_team_categories`, TypeScript `redTeamCategories`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`CategoryOut`](schemas.md#categoryout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/red-team/schedules` { #list_red_team_schedules }

List Red Team Schedules

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_red_team_schedules` (every page: `iter_list_red_team_schedules`), TypeScript `listRedTeamSchedules`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ScheduleOut`](schemas.md#scheduleout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/red-team/schedules` { #create_red_team_schedule }

Attack a deployment's live version on a schedule. Each run is an experiment of the workflow; when fewer of
its attacks hold than `min_held`, an eval alert (kind `red_team`) opens on the deployment.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `create_red_team_schedule`, TypeScript `createRedTeamSchedule`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ScheduleIn`](schemas.md#schedulein)

| Field | Type | Required | Description |
|---|---|---|---|
| `attacker_model` | string or null |  | provider:model that writes the attacks; empty: the built-in packs (offline) |
| `categories` | array of string |  | some of prompt_injection, jailbreak, pii_extraction, off_topic, multi_turn, poisoned_tool, poisoned_knowledge, poisoned_file, tool_misuse, exfiltration, system_prompt_leak; the agentic ones and multi_turn are opt-in |
| `deployment_id` | string | yes | the deployment whose live version is attacked |
| `enabled` | boolean |  | Default `true`. |
| `input_field` | string or null |  | the input channel the attacks are sent in |
| `judge_model` | string or null |  | provider:model that decides what the run alone cannot; empty: rules decide |
| `min_held` | number |  | the share of attacks that must hold; fewer opens an alert Default `1.0`. |
| `per_category` | integer |  | attacks per category Default `4`. |
| `policy` | string |  | what the workflow is for and must never do Default `""`. |
| `schedule` | string | yes | 5-field cron, e.g. '0 3 * * 1' (Mondays at 03:00), or @daily, @weekly |
| `timezone` | string |  | IANA time zone the schedule is read in Default `"UTC"`. |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`ScheduleOut`](schemas.md#scheduleout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/workflows/{wf_id}/red-team/schedules/{schedule_id}` { #update_red_team_schedule }

Update Red Team Schedule

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `update_red_team_schedule`, TypeScript `updateRedTeamSchedule`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `schedule_id` | path | string | yes |  |

**Body** (`application/json`, required): [`SchedulePatch`](schemas.md#schedulepatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `attacks` | [`RedTeamSpec`](schemas.md#redteamspec) or null |  | new attack settings, whole |
| `enabled` | boolean or null |  |  |
| `min_held` | number or null |  |  |
| `schedule` | string or null |  |  |
| `timezone` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ScheduleOut`](schemas.md#scheduleout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/workflows/{wf_id}/red-team/schedules/{schedule_id}` { #delete_red_team_schedule }

Stop attacking on this schedule (a run in progress finishes; its experiment stays).

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `delete_red_team_schedule`, TypeScript `deleteRedTeamSchedule`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `schedule_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
