<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: runs

The 32 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/apps/{app_id}/runs/{app_run_id}/summary-links`](#list_app_summary_links) | `list_app_summary_links` |
| [`POST /v1/apps/{app_id}/runs/{app_run_id}/summary-links`](#create_app_summary_link) | `create_app_summary_link` |
| [`DELETE /v1/apps/{app_id}/runs/{app_run_id}/summary-links/{link_id}`](#revoke_app_summary_link) | `revoke_app_summary_link` |
| [`GET /v1/inbox`](#inbox) | `inbox` |
| [`POST /v1/inbox/{interrupt_id}/decision`](#decide) | `decide` |
| [`GET /v1/me/run-summaries/{token}`](#read_member_run_summary) | `read_member_run_summary` |
| [`GET /v1/projects/{project_id}/run-digests`](#list_digests) | `list_digests` |
| [`GET /v1/projects/{project_id}/run-digests/current`](#current_digest) | `current_digest` |
| [`GET /v1/projects/{project_id}/runs/search`](#search_runs) | `search_runs` |
| [`POST /v1/projects/{project_id}/runs/search/index`](#index_runs) | `index_runs` |
| [`GET /v1/run-summaries/{token}`](#read_run_summary) | `read_run_summary` |
| [`GET /v1/runs/{run_id}`](#get_run) | `get_run` |
| [`POST /v1/runs/{run_id}/cancel`](#cancel_run) | `cancel_run` |
| [`GET /v1/runs/{run_id}/events`](#run_events) | `run_events` |
| [`GET /v1/runs/{run_id}/summary-links`](#list_summary_links) | `list_summary_links` |
| [`POST /v1/runs/{run_id}/summary-links`](#create_summary_link) | `create_summary_link` |
| [`DELETE /v1/runs/{run_id}/summary-links/{link_id}`](#revoke_summary_link) | `revoke_summary_link` |
| [`GET /v1/runs/{run_id}/trace`](#open_trace) | `open_trace` |
| [`GET /v1/threads`](#list_threads) | `list_threads` |
| [`GET /v1/threads/{thread_id}`](#get_thread) | `get_thread` |
| [`DELETE /v1/threads/{thread_id}`](#delete_thread) | `delete_thread` |
| [`GET /v1/threads/{thread_id}/checkpoints/{checkpoint_id}`](#thread_checkpoint) | `thread_checkpoint` |
| [`POST /v1/threads/{thread_id}/continue`](#continue_thread) | `continue_thread` |
| [`GET /v1/threads/{thread_id}/explain`](#explain_thread) | `explain_thread` |
| [`POST /v1/threads/{thread_id}/fork`](#fork_thread) | `fork_thread` |
| [`GET /v1/threads/{thread_id}/history`](#thread_history) | `thread_history` |
| [`POST /v1/threads/{thread_id}/resume`](#resume_thread) | `resume_thread` |
| [`GET /v1/threads/{thread_id}/runs`](#thread_runs) | `thread_runs` |
| [`POST /v1/threads/{thread_id}/state`](#edit_state) | `edit_state` |
| [`GET /v1/threads/{thread_id}/trajectory`](#thread_trajectory) | `thread_trajectory` |
| [`POST /v1/workflows/{wf_id}/inbox/decisions`](#decide_together) | `decide_together` |
| [`POST /v1/workflows/{wf_id}/runs/stream`](#start_run) | `start_run` |

## `GET /v1/apps/{app_id}/runs/{app_run_id}/summary-links` { #list_app_summary_links }

The summary links of one of your runs of this app.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `list_app_summary_links`, TypeScript `listAppSummaryLinks`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `app_run_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`SummaryLinkOut`](schemas.md#summarylinkout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/apps/{app_id}/runs/{app_run_id}/summary-links` { #create_app_summary_link }

A link to the summary of one of your runs of this app, for members of your organisation (signed in).

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `create_app_summary_link`, TypeScript `createAppSummaryLink`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `app_run_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`SummaryLinkIn`](schemas.md#summarylinkin)

| Field | Type | Required | Description |
|---|---|---|---|
| `audience` | one of `"org"`, `"anyone"` |  | org: members of the organisation, signed in; anyone: whoever has the link Default `"org"`. |
| `expires_in_days` | integer |  | Default `30`. |
| `hidden` | array of string |  | fields the page leaves out |
| `show_steps` | boolean |  | show the steps the run took, in words Default `true`. |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`SummaryLinkMade`](schemas.md#summarylinkmade) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/apps/{app_id}/runs/{app_run_id}/summary-links/{link_id}` { #revoke_app_summary_link }

Revoke a summary link of one of your runs of this app.

- **Sign-in:** permission `apps.use` (built-in roles from user up)
- **Clients:** Python `revoke_app_summary_link`, TypeScript `revokeAppSummaryLink`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `app_id` | path | string | yes |  |
| `app_run_id` | path | string | yes |  |
| `link_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/inbox` { #inbox }

What waits for a person (or was decided, expired, or withdrawn because the conversation moved past it), of
the projects the caller sees, with whether they may decide each: by their role in its project.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `inbox` (every page: `iter_inbox`), TypeScript `inbox`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `status` | query | one of `"pending"`, `"decided"`, `"expired"`, `"withdrawn"` |  |  |
| `workflow_id` | query | string or null |  |  |
| `batch_id` | query | string or null |  | only the rows of this bulk run |
| `limit` | query | integer |  | at most this many |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`InterruptOut`](schemas.md#interruptout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/inbox/{interrupt_id}/decision` { #decide }

Decide

- **Sign-in:** permission `inbox.decide` (built-in roles from reviewer up)
- **Clients:** Python `decide`, TypeScript `decide`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `interrupt_id` | path | string | yes |  |
| `stream` | query | boolean |  |  |

**Body** (`application/json`, required): [`Decision`](schemas.md#decision)

| Field | Type | Required | Description |
|---|---|---|---|
| `value` | any | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/me/run-summaries/{token}` { #read_member_run_summary }

A run's summary page for a signed-in member of the run's organisation (any link); another organisation's
link answers the same 404 as an unknown one.

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `read_member_run_summary`, TypeScript `readMemberRunSummary`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunSummaryOut`](schemas.md#runsummaryout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/run-digests` { #list_digests }

The project's weekly run digests, newest first. One is made each Monday for the week before, when the
project had runs in it.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_digests` (every page: `iter_list_digests`), TypeScript `listDigests`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `limit` | query | integer |  | at most this many |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`RunDigestOut`](schemas.md#rundigestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/run-digests/current` { #current_digest }

This week so far (since Monday 00:00 UTC), computed now and not kept.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `current_digest`, TypeScript `currentDigest`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunDigestOut`](schemas.md#rundigestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/runs/search` { #search_runs }

Find conversations by meaning: the project's runs ranked against `q` with its embedding model, the
best run of each conversation first. `stale` counts runs not in the index yet (`POST …/runs/search/index`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `search_runs`, TypeScript `searchRuns`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |
| `q` | query | string | yes | what to find: "customers asking for a refund" |
| `workflow_id` | query | string or null |  |  |
| `mode` | query | one of `"hybrid"`, `"semantic"`, `"keyword"` |  |  |
| `limit` | query | integer |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunSearchResult`](schemas.md#runsearchresult) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/projects/{project_id}/runs/search/index` { #index_runs }

Index the project's runs that are not in the search index (from before it, or made with another embedding
model), newest first, at most 2000 a call.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `index_runs`, TypeScript `indexRuns`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | object of integer |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/run-summaries/{token}` { #read_run_summary }

A run's summary page, for a link for anyone (no sign-in). A link for the organisation answers 401: sign in
and read `GET /v1/me/run-summaries/{token}`. Revoked, expired and unknown links answer the same 404, and so does
every link for anyone where the organisation switched them off.

- **Sign-in:** the link's token, in the address
- **Clients:** Python `read_run_summary`, TypeScript `readRunSummary`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`RunSummaryOut`](schemas.md#runsummaryout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/runs/{run_id}` { #get_run }

Get Run

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_run`, TypeScript `getRun`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RunOut`](schemas.md#runout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/runs/{run_id}/cancel` { #cancel_run }

Stop a run. One running on this instance stops now. Requests are spread over the replicas, so the run may be
running on another one: it is marked in the database and that instance stops it at its next heartbeat
(`pending`, within `AGENTCANVAS_HANDOVER_INTERVAL_S`). A run paused at a Wait step is cancelled at once.

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `cancel_run`, TypeScript `cancelRun`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response Headers: `Idempotency-Replayed`. | object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/runs/{run_id}/events` { #run_events }

Follow a run's events, live, from after `after`. The server running a run keeps them; with the shared run
event stream (AGENTCANVAS_RUN_EVENTS=shared, or a worker tier) every server streams every run, and a run that
ended is followed for AGENTCANVAS_RUN_EVENTS_KEEP_S. Without it, on another server this answers 404 with the
conversation to read instead (`GET /v1/threads/{id}`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `run_events`, TypeScript `runEvents`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |
| `after` | query | integer |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/runs/{run_id}/summary-links` { #list_summary_links }

The run's summary links, newest first (their tokens are not kept, so not shown).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_summary_links`, TypeScript `listSummaryLinks`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`SummaryLinkOut`](schemas.md#summarylinkout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/runs/{run_id}/summary-links` { #create_summary_link }

A link to the run's summary page: its input, result, steps in words and approvals, without the fields you
hide. For the organisation (signed in) unless `audience` is anyone, which needs the permission to manage the
project's deployments and an organisation that allows such links. The token is shown once.

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `create_summary_link`, TypeScript `createSummaryLink`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`SummaryLinkIn`](schemas.md#summarylinkin)

| Field | Type | Required | Description |
|---|---|---|---|
| `audience` | one of `"org"`, `"anyone"` |  | org: members of the organisation, signed in; anyone: whoever has the link Default `"org"`. |
| `expires_in_days` | integer |  | Default `30`. |
| `hidden` | array of string |  | fields the page leaves out |
| `show_steps` | boolean |  | show the steps the run took, in words Default `true`. |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`SummaryLinkMade`](schemas.md#summarylinkmade) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/runs/{run_id}/summary-links/{link_id}` { #revoke_summary_link }

Revoke a summary link: it opens nothing from now on.

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `revoke_summary_link`, TypeScript `revokeSummaryLink`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |
| `link_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/runs/{run_id}/trace` { #open_trace }

Redirect to the run's LangSmith trace. The web app asks for `format=json`: a browser link
cannot carry the sign-in token.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `open_trace`, TypeScript `openTrace`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `run_id` | path | string | yes |  |
| `format` | query | one of `"redirect"`, `"json"` |  | json: return {url} instead of redirecting |

| Answer | Meaning | Body |
|---|---|---|
| `307` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/threads` { #list_threads }

Conversations (threads) newest first, each with its workflow's name and a summary of its runs: of the projects
the caller sees. Read from the database's read-only copy when there is one (AGENTCANVAS_DATABASE_READ_URL).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_threads` (every page: `iter_list_threads`), TypeScript `listThreads`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `next_cursor` in the body

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `workflow_id` | query | string or null |  |  |
| `project_id` | query | string or null |  | only this project's conversations |
| `status` | query | string or null |  | idle, running, interrupted or error; of the idle ones, `done` or `stopped` (their last run was cancelled) |
| `since` | query | string (date-time) or null |  | only conversations that began at or after this time (UTC) |
| `until` | query | string (date-time) or null |  | only conversations that began before this time (UTC) |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ThreadPage`](schemas.md#threadpage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/threads/{thread_id}` { #get_thread }

Get Thread

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_thread`, TypeScript `getThread`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/threads/{thread_id}` { #delete_thread }

Delete a conversation. Its run, if one is going, is stopped first: it writes its last checkpoint and status as
it stops, and deleting under it would leave that state behind. A run on another replica is asked to stop through
its row and stops at that replica's next heartbeat; this waits for it, or answers 409 if it did not stop. A
conversation a legal hold keeps is not deleted (409).

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `delete_thread`, TypeScript `deleteThread`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/threads/{thread_id}/checkpoints/{checkpoint_id}` { #thread_checkpoint }

The state saved at one checkpoint: the Timeline lists checkpoints without it and reads the one picked.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `thread_checkpoint`, TypeScript `threadCheckpoint`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |
| `checkpoint_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/threads/{thread_id}/continue` { #continue_thread }

Continue after a breakpoint (input None), as far as the next one of `breakpoints`.

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `continue_thread`, TypeScript `continueThread`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |
| `stream` | query | boolean |  |  |

**Body** (`application/json`): [`DebugOptions`](schemas.md#debugoptions) or null

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/threads/{thread_id}/explain` { #explain_thread }

Explain mode: what ran at each super-step, what it wrote and why routers chose their route.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `explain_thread`, TypeScript `explainThread`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |
| `limit` | query | integer |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/threads/{thread_id}/fork` { #fork_thread }

Time travel: continue from a past checkpoint, optionally after editing it.

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `fork_thread`, TypeScript `forkThread`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ForkRequest`](schemas.md#forkrequest)

| Field | Type | Required | Description |
|---|---|---|---|
| `as_node` | string or null |  |  |
| `breakpoints` | [`Breakpoints`](schemas.md#breakpoints) or null |  |  |
| `checkpoint_id` | string | yes |  |
| `dry_run` | boolean |  | Default `false`. |
| `mocks` | object of array of any or null |  |  |
| `mode` | one of `"branch"`, `"copy"` |  | Default `"branch"`. |
| `pins` | object of object or null |  |  |
| `stream` | boolean |  | Default `true`. |
| `values` | object or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/threads/{thread_id}/history` { #thread_history }

The states the conversation went through, newest first. The cursor is a checkpoint's id.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `thread_history` (every page: `iter_thread_history`), TypeScript `threadHistory`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |
| `include_values` | query | boolean |  |  |
| `limit` | query | integer |  | at most this many |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/threads/{thread_id}/resume` { #resume_thread }

Resume Thread

- **Sign-in:** permission `inbox.decide` (built-in roles from reviewer up)
- **Clients:** Python `resume_thread`, TypeScript `resumeThread`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ResumeRequest`](schemas.md#resumerequest)

| Field | Type | Required | Description |
|---|---|---|---|
| `breakpoints` | [`Breakpoints`](schemas.md#breakpoints) or null |  |  |
| `dry_run` | boolean |  | Default `false`. |
| `interrupt_id` | string or null |  | the pause this answers (an id from the run's interrupts); may be left out only while one waits |
| `mocks` | object of array of any or null |  |  |
| `pins` | object of object or null |  |  |
| `stream` | boolean |  | Default `true`. |
| `value` | any |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/threads/{thread_id}/runs` { #thread_runs }

Thread Runs

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `thread_runs` (every page: `iter_thread_runs`), TypeScript `threadRuns`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`RunOut`](schemas.md#runout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/threads/{thread_id}/state` { #edit_state }

Edit the conversation's state (a new checkpoint). A question it was waiting at is then no longer asked: its
Inbox item is withdrawn (`withdrawn` lists them), and Continue runs the step again, which asks anew.

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `edit_state`, TypeScript `editState`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |

**Body** (`application/json`, required): [`StateEdit`](schemas.md#stateedit)

| Field | Type | Required | Description |
|---|---|---|---|
| `as_node` | string or null |  |  |
| `checkpoint_id` | string or null |  |  |
| `values` | object | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | object |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/threads/{thread_id}/trajectory` { #thread_trajectory }

The conversation as a tree: each run's steps, helper agents, model replies, tool calls and framework
parts, with times and tokens. A run still going on shows what it did so far.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `thread_trajectory`, TypeScript `threadTrajectory`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `thread_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ThreadTrajectory`](schemas.md#threadtrajectory) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/inbox/decisions` { #decide_together }

Approve or reject several waiting items of one approval step. Each is checked and decided on its own, exactly
as `POST /inbox/{id}/decision` does (who the step names, four eyes, whether it still waits), and has its own
`decide` entry in the audit log: one that is refused is reported in its result and holds back none of the others.

- **Sign-in:** permission `inbox.decide` (built-in roles from reviewer up)
- **Clients:** Python `decide_together`, TypeScript `decideTogether`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`DecideTogether`](schemas.md#decidetogether)

| Field | Type | Required | Description |
|---|---|---|---|
| `decision` | one of `"approve"`, `"reject"` | yes | approve each as asked, without edits, or reject each |
| `interrupt_ids` | array of string | yes | the waiting items: all of one approval step |
| `message` | string |  | why they are rejected, told to the agent (tool calls only) Default `""`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`DecidedTogether`](schemas.md#decidedtogether) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/runs/stream` { #start_run }

Start Run

- **Sign-in:** permission `run.start` (built-in roles from builder up)
- **Clients:** Python `start_run`, TypeScript `startRun`
- **Answers** server-sent events (`text/event-stream`): the clients read them as a stream

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |

**Body** (`application/json`, required): [`RunRequest`](schemas.md#runrequest)

| Field | Type | Required | Description |
|---|---|---|---|
| `breakpoints` | [`Breakpoints`](schemas.md#breakpoints) or null |  |  |
| `context` | object |  |  |
| `dry_run` | boolean |  | Default `false`. |
| `durability` | one of `"exit"`, `"async"`, `"sync"` or null |  |  |
| `environment` | string or null |  | run the draft with this environment's secrets, variables and connections (people who may publish, in an environment that takes the draft without approval); left out: every environment's values |
| `input` | object |  |  |
| `mocks` | object of array of any or null |  |  |
| `mode` | one of `"normal"`, `"debug"` |  | Default `"normal"`. |
| `pins` | object of object or null |  |  |
| `priority` | one of `"high"`, `"normal"`, `"low"` or null |  | its place in the organisation's run queue, when a concurrent-run limit holds it back (default: normal) |
| `stream` | boolean |  | Default `true`. |
| `thread_id` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | server-sent events |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
