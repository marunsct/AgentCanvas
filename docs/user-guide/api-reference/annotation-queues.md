<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: annotation queues

The 10 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/annotation-items/{item_id}`](#get_item) | `get_item` |
| [`DELETE /v1/annotation-items/{item_id}`](#remove_item) | `remove_item` |
| [`POST /v1/annotation-items/{item_id}/annotations`](#annotate) | `annotate` |
| [`GET /v1/annotation-queues/{aq_id}`](#get_queue) | `get_queue` |
| [`PATCH /v1/annotation-queues/{aq_id}`](#update_queue) | `update_queue` |
| [`DELETE /v1/annotation-queues/{aq_id}`](#delete_queue) | `delete_queue` |
| [`GET /v1/annotation-queues/{aq_id}/items`](#list_items) | `list_items` |
| [`POST /v1/annotation-queues/{aq_id}/items`](#add_items) | `add_items` |
| [`GET /v1/workflows/{wf_id}/annotation-queues`](#list_queues) | `list_queues` |
| [`POST /v1/workflows/{wf_id}/annotation-queues`](#create_queue) | `create_queue` |

## `GET /v1/annotation-items/{item_id}` { #get_item }

The run's input, output and scores, and the reviews so far.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_item`, TypeScript `getItem`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `item_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ItemDetail`](schemas.md#itemdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/annotation-items/{item_id}` { #remove_item }

Remove Item

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `remove_item`, TypeScript `removeItem`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `item_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/annotation-items/{item_id}/annotations` { #annotate }

Score the run on every rubric criterion, with a comment; optionally add it, with a corrected reference, to
one of the workflow's datasets (a new dataset version) in the same step.

- **Sign-in:** permission `annotations.review` (built-in roles from reviewer up)
- **Clients:** Python `annotate`, TypeScript `annotate`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `item_id` | path | string | yes |  |

**Body** (`application/json`, required): [`AnnotateIn`](schemas.md#annotatein)

| Field | Type | Required | Description |
|---|---|---|---|
| `add_to_dataset` | [`AddToDataset`](schemas.md#addtodataset) or null |  |  |
| `comment` | string |  | Default `""`. |
| `scores` | object of number | yes | criterion -&gt; points (1..scale) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ItemDetail`](schemas.md#itemdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/annotation-queues/{aq_id}` { #get_queue }

Get Queue

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_queue`, TypeScript `getQueue`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `aq_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`QueueOut`](schemas.md#queueout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/annotation-queues/{aq_id}` { #update_queue }

The rubric stays as it was created: reviews already given are scored against it.

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `update_queue`, TypeScript `updateQueue`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `aq_id` | path | string | yes |  |

**Body** (`application/json`, required): [`QueuePatch`](schemas.md#queuepatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `instructions` | string or null |  |  |
| `name` | string or null |  |  |
| `reviewers_per_item` | integer or null |  |  |
| `rules` | [`Rules`](schemas.md#rules) or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`QueueOut`](schemas.md#queueout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/annotation-queues/{aq_id}` { #delete_queue }

Delete Queue

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `delete_queue`, TypeScript `deleteQueue`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `aq_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/annotation-queues/{aq_id}/items` { #list_items }

Oldest first, so reviewers work through the queue in order.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_items` (every page: `iter_list_items`), TypeScript `listItems`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `aq_id` | path | string | yes |  |
| `status` | query | one of `"pending"`, `"done"`, `"all"` |  |  |
| `limit` | query | integer |  | at most this many |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ItemOut`](schemas.md#itemout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/annotation-queues/{aq_id}/items` { #add_items }

Add runs of the queue's workflow by hand (runs already in the queue are skipped).

- **Sign-in:** permission `annotations.review` (built-in roles from reviewer up)
- **Clients:** Python `add_items`, TypeScript `addItems`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `aq_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`ItemsIn`](schemas.md#itemsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `run_ids` | array of string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`. | array of [`ItemOut`](schemas.md#itemout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/annotation-queues` { #list_queues }

List Queues

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_queues` (every page: `iter_list_queues`), TypeScript `listQueues`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`QueueOut`](schemas.md#queueout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/annotation-queues` { #create_queue }

Create Queue

- **Sign-in:** permission `eval.manage` (built-in roles from builder up)
- **Clients:** Python `create_queue`, TypeScript `createQueue`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`QueueIn`](schemas.md#queuein)

| Field | Type | Required | Description |
|---|---|---|---|
| `instructions` | string |  | Default `""`. |
| `name` | string | yes |  |
| `reviewers_per_item` | integer |  | Default `1`. |
| `rubric` | array of [`Criterion`](schemas.md#criterion) | yes |  |
| `rules` | [`Rules`](schemas.md#rules) |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`QueueOut`](schemas.md#queueout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
