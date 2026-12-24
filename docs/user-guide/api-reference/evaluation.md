<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: evaluation

The 1 endpoint of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/workflows/{wf_id}/finetune-export`](#finetune_export) | `finetune_export` |

## `POST /v1/workflows/{wf_id}/finetune-export` { #finetune_export }

Training examples as JSONL (G-10): accepted runs (scored by people, or by online evaluators if asked, with no
thumbs-down) or a dataset's examples, in OpenAI's chat fine-tuning format or plain messages. It carries run
content: builders only, and the export is audited.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `finetune_export`, TypeScript `finetuneExport`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `preview` | query | boolean |  | count the examples and say what was left out, without the file |

**Body** (`application/json`, required): [`FinetuneIn`](schemas.md#finetunein)

| Field | Type | Required | Description |
|---|---|---|---|
| `dataset_id` | string or null |  | dataset: which one |
| `dataset_version` | integer or null |  | dataset: default the latest |
| `format` | one of `"openai"`, `"messages"` |  | OpenAI chat fine-tuning, or generic messages Default `"openai"`. |
| `include_online` | boolean |  | runs: online evaluators' scores count as well Default `false`. |
| `limit` | integer |  | Default `1000`. |
| `min_score` | number |  | runs: the mean human score a run needs Default `0.8`. |
| `run_ids` | array of string or null |  | runs only: these runs, not all |
| `source` | one of `"runs"`, `"dataset"` |  | accepted runs of the workflow, or a dataset Default `"runs"`. |
| `split` | string or null |  | dataset: only this split |
| `system` | string or null |  | the system message; default the workflow's own prompt |

| Answer | Meaning | Body |
|---|---|---|
| `200` | the JSONL file, unless preview | [`FinetunePreview`](schemas.md#finetunepreview); any (`application/x-ndjson`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
