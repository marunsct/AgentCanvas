<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: inbox

The 5 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/approval-links/decision`](#decide_by_link) | `decide_by_link` |
| [`POST /v1/approval-links/inspect`](#inspect_approval_link) | `inspect_approval_link` |
| [`GET /v1/inbox/notices`](#inbox_notices) | `inbox_notices` |
| [`GET /v1/waiting`](#waiting) | `waiting` |
| [`POST /v1/waiting/{waiting_id}/decision`](#decide_mine) | `decide_mine` |

## `POST /v1/approval-links/decision` { #decide_by_link }

Approve or deny with a link sent to one person, as that person: the same checks as the Inbox (their role in
the project, who the step names, approving your own runs). Decides once.

- **Sign-in:** the approval link's token, in the body
- **Clients:** Python `decide_by_link`, TypeScript `decideByLink`

**Body** (`application/json`, required): [`LinkDecision`](schemas.md#linkdecision)

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string or null |  | a denied tool call: the reason the agent reads |
| `token` | string | yes | the link's token (after `#` in its address) |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/approval-links/inspect` { #inspect_approval_link }

What a link is for, and whether it can decide by itself. Changes nothing (it is a POST so the token stays out
of the address): opening a link never decides.

- **Sign-in:** the approval link's token, in the body
- **Clients:** Python `inspect_approval_link`, TypeScript `inspectApprovalLink`

**Body** (`application/json`, required): [`LinkIn`](schemas.md#linkin)

| Field | Type | Required | Description |
|---|---|---|---|
| `token` | string | yes | the link's token (after `#` in its address) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`LinkOut`](schemas.md#linkout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/inbox/notices` { #inbox_notices }

Whether anybody is told when something waits for you: by the organisation, or because you asked.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `inbox_notices`, TypeScript `inboxNotices`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`InboxNotices`](schemas.md#inboxnotices) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/waiting` { #waiting }

The decisions a workflow's step names you for, by your address or a group you are in, newest first. Only what
you may decide now: what waits for others is not listed, nor how much of it there is.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `waiting` (every page: `iter_waiting`), TypeScript `waiting`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer |  | at most this many |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`WaitingItem`](schemas.md#waitingitem) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/waiting/{waiting_id}/decision` { #decide_mine }

Decide one of your items, as the Inbox does (`POST /inbox/{id}/decision`), without the run's id or result.
One that is not yours, no longer waits or never existed is not found, in the same words.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `decide_mine`, TypeScript `decideMine`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `waiting_id` | path | string | yes |  |

**Body** (`application/json`, required): [`Decision`](schemas.md#decision)

| Field | Type | Required | Description |
|---|---|---|---|
| `value` | any | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`Decided`](schemas.md#decided) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
