<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: release gates

The 3 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/workflows/{wf_id}/gates`](#list_gates) | `list_gates` |
| [`PUT /v1/workflows/{wf_id}/gates/{environment}`](#set_gate) | `set_gate` |
| [`DELETE /v1/workflows/{wf_id}/gates/{environment}`](#delete_gate) | `delete_gate` |

## `GET /v1/workflows/{wf_id}/gates` { #list_gates }

List Gates

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_gates`, TypeScript `listGates`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`GateOut`](schemas.md#gateout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/workflows/{wf_id}/gates/{environment}` { #set_gate }

Require an evaluation before publishing to `environment` (admins only). The gate keeps the dataset version
and a copy of the evaluators (with the hash of the code a code evaluator runs) as they are now: save it again to
pick up later changes. With `red_team_min`, a recent red-team run of the exact workflow being published must
have held that share of its attacks too, and covered what `red_team_categories`, `red_team_min_attacks` and
`red_team_judge` ask for; with `judge_min_kappa`, every AI judge it measures with must be calibrated
against people's labels at least that well (POST /evaluators/{id}/calibrate). With `use_lower_bound` the lower end
of each number's 95% interval must reach its minimum, so a handful of examples does not pass by luck.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `set_gate`, TypeScript `setGate`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `environment` | path | string | yes |  |

**Body** (`application/json`, required): [`GateIn`](schemas.md#gatein)

| Field | Type | Required | Description |
|---|---|---|---|
| `dataset_id` | string | yes |  |
| `dataset_version` | integer or null |  | the dataset version to gate on (default: latest) |
| `judge_max_age_days` | integer or null |  | how old that calibration may be, in days (null: any age; left out when the judge condition is new: 180) |
| `judge_min_kappa` | number or null |  | AIQ-08b: every AI judge the gate measures with must be calibrated against people's labels, with its saved settings, on enough runs, with Cohen's kappa at least this (null: no calibration condition) |
| `judge_min_labels` | integer or null |  | on how many labelled runs a judge must have been calibrated (null: 20; left out when the judge condition is new: 40) |
| `max_regression` | number or null |  | largest allowed drop in pass rate against the live version |
| `min_scores` | object of number |  | evaluator name -&gt; minimum mean score (none: each evaluator's threshold) |
| `red_team_categories` | array of string or null |  | attack categories that run must have covered (null: any); one that cannot attack the workflow is not asked for, and the checklist says so (N2) |
| `red_team_days` | integer or null |  | how recent that red-team run must be, in days (default 30) |
| `red_team_judge` | string or null |  | 'any': an AI judge must have decided that run; provider:model: that very judge (null: rules alone will do) |
| `red_team_min` | number or null |  | a red-team run of the exact workflow being published must have held at least this share of its attacks (null: no red-team condition) |
| `red_team_min_attacks` | integer or null |  | how many different attacks must have run and been scored: of each of red_team_categories (at most 10), or in all without them (null: one) |
| `use_lower_bound` | boolean |  | the lower end of the 95% interval must reach each minimum (mean scores, the red team's share, kappa), so too few examples do not pass by luck; false: the estimate itself Default `false`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`GateOut`](schemas.md#gateout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/workflows/{wf_id}/gates/{environment}` { #delete_gate }

Delete Gate

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `delete_gate`, TypeScript `deleteGate`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `environment` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
