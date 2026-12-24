<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: releases

The 17 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/deployments/{dep_id}/releases`](#list_releases) | `list_releases` |
| [`POST /v1/deployments/{dep_id}/rollback`](#rollback) | `rollback` |
| [`GET /v1/deployments/{dep_id}/rollout`](#get_rollout) | `get_rollout` |
| [`POST /v1/deployments/{dep_id}/rollout`](#start_rollout) | `start_rollout` |
| [`POST /v1/deployments/{dep_id}/rollout/abort`](#abort_rollout) | `abort_rollout` |
| [`POST /v1/deployments/{dep_id}/rollout/advance`](#advance_rollout) | `advance_rollout` |
| [`GET /v1/deployments/{dep_id}/rollouts`](#list_rollouts) | `list_rollouts` |
| [`GET /v1/org/environment-rules`](#list_rules) | `list_rules` |
| [`GET /v1/org/environments/{name}/rule`](#get_rule) | `get_rule` |
| [`PUT /v1/org/environments/{name}/rule`](#set_rule) | `set_rule` |
| [`DELETE /v1/org/environments/{name}/rule`](#delete_rule) | `delete_rule` |
| [`GET /v1/release-requests`](#list_release_requests) | `list_release_requests` |
| [`GET /v1/release-requests/{req_id}`](#get_release_request) | `get_release_request` |
| [`POST /v1/release-requests/{req_id}/approve`](#approve_release) | `approve_release` |
| [`POST /v1/release-requests/{req_id}/reject`](#reject_release) | `reject_release` |
| [`POST /v1/release-requests/{req_id}/withdraw`](#withdraw_release) | `withdraw_release` |
| [`POST /v1/workflows/{wf_id}/promote`](#promote) | `promote` |

## `GET /v1/deployments/{dep_id}/releases` { #list_releases }

The deployment's releases (publish, promote, rollback), newest first; a page at a time with `limit` and
`cursor` (`X-Next-Cursor`, `Link`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_releases` (every page: `iter_list_releases`), TypeScript `listReleases`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`DeploymentReleaseOut`](schemas.md#deploymentreleaseout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/rollback` { #rollback }

Point the deployment back at a version it served before (by default the release before this one), in one
call: its keys, share link and endpoints stay. No new approval (the version was released here before); the quick
checks run (validation, policies, secrets). Where a release rule or gate protects the environment, only to one of
the last 5 versions it served, or one it served in the last 30 days: promote an older one.

- **Sign-in:** permission `deployment.publish` (built-in roles from builder up)
- **Clients:** Python `rollback`, TypeScript `rollback`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`): [`RollbackIn`](schemas.md#rollbackin) or null

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`. | [`RollbackOut`](schemas.md#rollbackout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/rollout` { #get_rollout }

The deployment's latest rollout, with how its candidate compares with the live version now.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_rollout`, TypeScript `getRollout`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RolloutOut`](schemas.md#rolloutout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/rollout` { #start_rollout }

Try a version on part of the deployment's traffic before it serves everyone: `canary` sends a share of new
conversations to it, moving through `steps`; `shadow` runs a share of live runs again on it as dry runs nobody
sees. The version is checked like a promotion (the environment's rule, policies, secrets, tests, release gate).
Where the rule asks for approvals, the rollout waits (`status: pending`) for its release request to be approved.

- **Sign-in:** permission `deployment.publish` (built-in roles from builder up)
- **Clients:** Python `start_rollout`, TypeScript `startRollout`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`RolloutIn`](schemas.md#rolloutin)

| Field | Type | Required | Description |
|---|---|---|---|
| `message` | string |  | Default `""`. |
| `mode` | one of `"canary"`, `"shadow"` |  | Default `"canary"`. |
| `override_reason` | string or null |  | admins: start although the release gate fails (audited) |
| `percent` | integer or null |  | shadow: the share of live runs mirrored (100) |
| `rules` | [`RolloutRules`](schemas.md#rolloutrules) |  |  |
| `steps` | array of integer or null |  | canary: the percentages of new conversations it moves through, rising (default 5, 25, 50, 100) |
| `version` | string | yes | the candidate, by version id or semver |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`RolloutOut`](schemas.md#rolloutout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/rollout/abort` { #abort_rollout }

Stop the rollout: new conversations get the live version again (it never stopped serving), and shadow runs
stop. Conversations that began on the candidate continue on the live version when it can resume them. A pending
rollout's release request is withdrawn with it.

- **Sign-in:** permission `deployment.publish` (built-in roles from builder up)
- **Clients:** Python `abort_rollout`, TypeScript `abortRollout`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`): [`AbortIn`](schemas.md#abortin) or null

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RolloutOut`](schemas.md#rolloutout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/rollout/advance` { #advance_rollout }

Move a canary to its next step; at its last step (and for a shadow rollout) complete it: the candidate is
released to the deployment and serves everyone (the quick checks run once more; a rollout an environment's
approvers approved is released with their approvals).

- **Sign-in:** permission `deployment.publish` (built-in roles from builder up)
- **Clients:** Python `advance_rollout`, TypeScript `advanceRollout`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

**Body** (`application/json`): [`AdvanceIn`](schemas.md#advancein) or null

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RolloutOut`](schemas.md#rolloutout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/rollouts` { #list_rollouts }

The deployment's rollouts, newest first (without comparisons), a page at a time.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_rollouts` (every page: `iter_list_rollouts`), TypeScript `listRollouts`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `next_cursor` in the body

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`RolloutPage`](schemas.md#rolloutpage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/environment-rules` { #list_rules }

The organisation's environment rules (an environment without one takes releases as before).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_rules`, TypeScript `listRules`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`ReleaseRule`](schemas.md#releaserule) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/environments/{name}/rule` { #get_rule }

An environment's rule (`configured` false: the defaults, no approval needed).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_rule`, TypeScript `getRule`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `name` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ReleaseRule`](schemas.md#releaserule) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/environments/{name}/rule` { #set_rule }

Set what it takes to release into an environment (admins). Requests already waiting keep the rule they were
asked under.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `set_rule`, TypeScript `setRule`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `name` | path | string | yes |  |

**Body** (`application/json`, required): [`RuleIn`](schemas.md#rulein)

| Field | Type | Required | Description |
|---|---|---|---|
| `allow_self` | boolean |  | Default `false`. |
| `approver_roles` | array of one of `"reviewer"`, `"builder"`, `"admin"` |  |  |
| `direct_publish` | boolean |  | Default `true`. |
| `must_come_from` | string or null |  |  |
| `request_ttl_hours` | integer |  | Default `168`. |
| `required_approvals` | integer |  | Default `0`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ReleaseRule`](schemas.md#releaserule) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/environments/{name}/rule` { #delete_rule }

Remove an environment's rule: releasing there goes back to publishing directly.

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `delete_rule`, TypeScript `deleteRule`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `name` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/release-requests` { #list_release_requests }

Release requests in the projects the caller sees, newest first; each says whether the caller may approve it.
The Inbox shows the pending ones. A page at a time with `limit` and `cursor` (`X-Next-Cursor`, `Link`).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_release_requests` (every page: `iter_list_release_requests`), TypeScript `listReleaseRequests`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `status` | query | one of `"pending"`, `"approved"`, `"rejected"`, `"withdrawn"`, `"expired"` or null |  |  |
| `workflow_id` | query | string or null |  |  |
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ReleaseRequestOut`](schemas.md#releaserequestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/release-requests/{req_id}` { #get_release_request }

Get Release Request

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_release_request`, TypeScript `getReleaseRequest`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `req_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ReleaseRequestOut`](schemas.md#releaserequestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/release-requests/{req_id}/approve` { #approve_release }

Approve a release (admins, or the roles the environment's rule names; not the requester unless the rule allows
it). The last approval needed releases the pinned version, after the quick checks run once more.

- **Sign-in:** permission `deployment.approve` (built-in roles from reviewer up)
- **Clients:** Python `approve_release`, TypeScript `approveRelease`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `req_id` | path | string | yes |  |

**Body** (`application/json`): [`DecisionIn`](schemas.md#decisionin) or null

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ApproveOut`](schemas.md#approveout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/release-requests/{req_id}/reject` { #reject_release }

Turn a release down (its approvers): it does not go live.

- **Sign-in:** permission `deployment.approve` (built-in roles from reviewer up)
- **Clients:** Python `reject_release`, TypeScript `rejectRelease`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `req_id` | path | string | yes |  |

**Body** (`application/json`): [`DecisionIn`](schemas.md#decisionin) or null

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ReleaseRequestOut`](schemas.md#releaserequestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/release-requests/{req_id}/withdraw` { #withdraw_release }

Take a release request back (the person who asked, or an admin).

- **Sign-in:** permission `deployment.publish` (built-in roles from builder up)
- **Clients:** Python `withdraw_release`, TypeScript `withdrawRelease`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `req_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ReleaseRequestOut`](schemas.md#releaserequestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/workflows/{wf_id}/promote` { #promote }

Release a version another environment serves (or a version by id or semver) to `to_environment`, unchanged:
the same version id, checked against the target (its policies, secrets, tests, contract and release gate). When
the target's rule asks for approvals it waits for them (202).

- **Sign-in:** permission `deployment.publish` (built-in roles from builder up)
- **Clients:** Python `promote`, TypeScript `promote`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `wf_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`PromoteIn`](schemas.md#promotein)

| Field | Type | Required | Description |
|---|---|---|---|
| `from_environment` | string or null |  | promote what this environment serves now |
| `message` | string |  | Default `""`. |
| `override_reason` | string or null |  | admins: promote although the release gate fails (audited) |
| `to_environment` | string | yes | the environment that will serve the version |
| `version` | string or null |  | or a version by id or semver (when the target's rule allows it) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Idempotency-Replayed`. | [`PublishOut`](schemas.md#publishout) |
| `202` | the environment needs approval: it waits Headers: `Idempotency-Replayed`. | [`ReleasePendingOut`](schemas.md#releasependingout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
