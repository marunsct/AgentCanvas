<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: deprecated

What the API still answers but is to go away, with what replaces it. The rules are in the [deprecation policy](../api.md#versioning-and-deprecation).

## Endpoints

None: every endpoint of this release is current.

## Parameters

| Endpoint | Parameter | What to use |
|---|---|---|
| [`GET /v1/datasets/{ds_id}/versions`](datasets.md#list_dataset_versions) | `before` | only versions numbered below this one (the next page): use `cursor` |
| [`GET /v1/experiments/{exp_id}/results`](experiments.md#experiment_results) | `offset` | results to skip: use `cursor` |
| [`GET /v1/operator/orgs`](operator.md#operator_list_orgs) | `offset` | organisations to skip: use `cursor` |
| [`GET /v1/org/audit`](organisation.md#audit_log) | `before` | page: entries older than this id; use `cursor` |
| [`GET /v1/org/webhooks/{hook_id}/deliveries`](organisation.md#list_deliveries) | `before` | page: deliveries made before this time; use `cursor` |
| [`GET /v1/projects/{project_id}/events`](events.md#event_log) | `before` | the id of the last event of the previous page: use `cursor` |
| [`GET /v1/workflows/{wf_id}/experiments`](experiments.md#list_experiments) | `before` | the id of the last experiment of the previous page: use `cursor` |
| [`GET /v1/workflows/{wf_id}/versions`](versions.md#list_versions) | `before` | the id of the last version of the previous page: use `cursor` |
