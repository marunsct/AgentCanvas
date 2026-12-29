<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: triggers

The 13 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/hooks/{trigger_id}`](#webhook) | `webhook` |
| [`POST /v1/hooks/{trigger_id}/{token}`](#webhook_token) | `webhook_token` |
| [`GET /v1/org/draft-triggers`](#list_draft_triggers) | `list_draft_triggers` |
| [`PATCH /v1/triggers/{trigger_id}`](#enable_trigger) | `enable_trigger` |
| [`DELETE /v1/triggers/{trigger_id}`](#delete_trigger) | `delete_trigger` |
| [`POST /v1/triggers/{trigger_id}/listen`](#listen_trigger) | `listen_trigger` |
| [`POST /v1/triggers/{trigger_id}/poll-now`](#poll_trigger_now) | `poll_trigger_now` |
| [`GET /v1/triggers/{trigger_id}/sample`](#trigger_sample) | `trigger_sample` |
| [`GET /v1/webhook-presets`](#webhook_presets) | `webhook_presets` |
| [`GET /v1/webhook-push-triggers`](#webhook_push_triggers) | `webhook_push_triggers` |
| [`GET /v1/workflows/{wf_id}/trigger-rule`](#trigger_rule) | `trigger_rule` |
| [`GET /v1/workflows/{wf_id}/triggers`](#list_triggers) | `list_triggers` |
| [`POST /v1/workflows/{wf_id}/triggers`](#create_trigger) | `create_trigger` |

## `POST /v1/hooks/{trigger_id}` { #webhook }

Start a run from a webhook delivery signed by AgentCanvas's signature or by the sending app's own (401 on a
bad, stale or missing signature, before anything else happens). A delivery already received starts nothing: 409,
or, for an app that takes that for a failure and sends it again, 200 with `duplicate: true`. Mailgun and Postmark
take only 200 for received, so that is what they get instead of 202.

- **Sign-in:** the webhook's signature, or the token in its address
- **Clients:** Python `webhook`, TypeScript `webhook`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `trigger_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response Headers: `Idempotency-Replayed`, `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/hooks/{trigger_id}/{token}` { #webhook_token }

Start a run from a delivery to a webhook's secret address: anyone with the address may call it, so keep it
like a password (401 for a wrong one, the same as an unknown trigger).

- **Sign-in:** the webhook's signature, or the token in its address
- **Clients:** Python `webhook_token`, TypeScript `webhookToken`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `trigger_id` | path | string | yes |  |
| `token` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response Headers: `Idempotency-Replayed`, `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/draft-triggers` { #list_draft_triggers }

The organisation's triggers that run a draft instead of what an environment serves, past release gates,
approvals and environment policies, in the projects you see. `PATCH /triggers/{id}` with `environment` binds one.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_draft_triggers`, TypeScript `listDraftTriggers`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`DraftTriggerOut`](schemas.md#drafttriggerout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/triggers/{trigger_id}` { #enable_trigger }

Switch a trigger on or off; for a webhook, set the app's signing secret, make a new secret (shown in this
answer only), or change its input mapping; for an e-mail trigger, its mapping and which mail it takes; for a
form, its page, or a new link (the old one stops working).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `enable_trigger`, TypeScript `enableTrigger`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `trigger_id` | path | string | yes |  |

**Body** (`application/json`, required): [`TriggerPatch`](schemas.md#triggerpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object or null |  | e-mail: senders, folder, skip_automatic; forms: the page's wording and fields; app triggers: params (each given setting replaces the one kept) |
| `enabled` | boolean or null |  |  |
| `environment` | string or null |  | bind it to what this environment serves (its address, secret and settings stay); null: back to the draft, where that is allowed |
| `input_mapping` | object of string or null |  | webhooks, e-mail and app triggers: replace the mapping (null: the body, e-mail or item is the input) |
| `rotate_secret` | boolean |  | webhooks: make a new secret, token or password (shown once); forms: a new link Default `false`. |
| `secret` | string or null |  | webhooks: set the app's signing secret |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TriggerCreated`](schemas.md#triggercreated) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/triggers/{trigger_id}` { #delete_trigger }

Delete Trigger

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `delete_trigger`, TypeScript `deleteTrigger`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `trigger_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/triggers/{trigger_id}/listen` { #listen_trigger }

Keep the webhook's next delivery, or the next e-mail, (for ten minutes) as a sample instead of running it, or
stop listening.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `listen_trigger`, TypeScript `listenTrigger`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `trigger_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ListenIn`](schemas.md#listenin)

| Field | Type | Required | Description |
|---|---|---|---|
| `on` | boolean |  | Default `true`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TriggerOut`](schemas.md#triggerout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/triggers/{trigger_id}/poll-now` { #poll_trigger_now }

An app trigger: poll its app now instead of waiting for the next poll (409 within seconds of the last). A
switched-off trigger only fetches what the app has now and keeps the newest item as its sample, for mapping.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `poll_trigger_now`, TypeScript `pollTriggerNow`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `trigger_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`PollNowOut`](schemas.md#pollnowout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/triggers/{trigger_id}/sample` { #trigger_sample }

The delivery "Listen" kept (for a day), and whether it is still listening.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `trigger_sample`, TypeScript `triggerSample`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `trigger_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SampleOut`](schemas.md#sampleout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/webhook-presets` { #webhook_presets }

The apps whose own webhook signatures a webhook trigger can check (auth=preset), with how to set each up.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `webhook_presets`, TypeScript `webhookPresets`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`PresetOut`](schemas.md#presetout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/webhook-push-triggers` { #webhook_push_triggers }

The app triggers that can be instant: the app calls a webhook (`config.source`) instead of being read about
once a minute. Whoever sets it up pastes the address at the app; nothing is registered there for you.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `webhook_push_triggers`, TypeScript `webhookPushTriggers`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`PushTriggerOut`](schemas.md#pushtriggerout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/trigger-rule` { #trigger_rule }

Whether a trigger of this workflow may run its draft, and the environments one can be bound to.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `trigger_rule`, TypeScript `triggerRule`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TriggerRuleOut`](schemas.md#triggerruleout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/workflows/{wf_id}/triggers` { #list_triggers }

List Triggers

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_triggers` (every page: `iter_list_triggers`), TypeScript `listTriggers`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`TriggerOut`](schemas.md#triggerout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/triggers` { #create_trigger }

Make a trigger. A webhook's secret (AgentCanvas's signing secret, a secret address's token, Postmark's
password) is in this answer only.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `create_trigger`, TypeScript `createTrigger`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`TriggerIn`](schemas.md#triggerin)

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object |  |  |
| `deployment_id` | string or null |  |  |
| `environment` | string or null |  | or the environment whose published version it runs, by name; neither: the draft, where the project's release rules and the organisation allow it |
| `kind` | one of `"webhook"`, `"cron"`, `"email"`, `"form"`, `"app"` | yes |  |
| `secret` | string or null |  | webhooks with auth=preset (and e-mail from Mailgun): the app's signing secret (or SendGrid's public key); never shown again |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`TriggerCreated`](schemas.md#triggercreated) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
