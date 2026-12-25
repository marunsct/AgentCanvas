<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: operator

The 10 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/operator/orgs`](#operator_list_orgs) | `operator_list_orgs` |
| [`POST /v1/operator/orgs`](#operator_create_org) | `operator_create_org` |
| [`GET /v1/operator/orgs/{org_id}`](#operator_read_org) | `operator_read_org` |
| [`PUT /v1/operator/orgs/{org_id}/quotas`](#operator_set_quotas) | `operator_set_quotas` |
| [`POST /v1/operator/orgs/{org_id}/resume`](#operator_resume_org) | `operator_resume_org` |
| [`POST /v1/operator/orgs/{org_id}/support-access`](#operator_grant_support) | `operator_grant_support` |
| [`DELETE /v1/operator/orgs/{org_id}/support-access`](#operator_end_support) | `operator_end_support` |
| [`POST /v1/operator/orgs/{org_id}/suspend`](#operator_suspend_org) | `operator_suspend_org` |
| [`GET /v1/operator/usage`](#operator_usage) | `operator_usage` |
| [`GET /v1/status`](#service_status) | `service_status` |

## `GET /v1/operator/orgs` { #operator_list_orgs }

Every organisation on this server, oldest first, a page at a time (the next page's cursor: `X-Next-Cursor`,
`Link`).

- **Sign-in:** an operator of the service: an operator's own API token with the scope `operator`
- **Clients:** Python `operator_list_orgs` (every page: `iter_operator_list_orgs`), TypeScript `operatorListOrgs`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `q` | query | string or null |  | part of a name or id |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |
| `offset` | query | integer |  | **Deprecated.** organisations to skip: use `cursor` |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`OrgSummary`](schemas.md#orgsummary) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/operator/orgs` { #operator_create_org }

A new organisation, with a default project and, given an email, its first admin invited.

- **Sign-in:** an operator of the service: an operator's own API token with the scope `operator`
- **Clients:** Python `operator_create_org`, TypeScript `operatorCreateOrg`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`OrgIn`](schemas.md#orgin)

| Field | Type | Required | Description |
|---|---|---|---|
| `admin_email` | string or null |  | invited as its first admin: they join at their first verified sign-in |
| `name` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`OrgSummary`](schemas.md#orgsummary) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/operator/orgs/{org_id}` { #operator_read_org }

One organisation: members, projects, runs, spending, storage, quotas and status.

- **Sign-in:** an operator of the service: an operator's own API token with the scope `operator`
- **Clients:** Python `operator_read_org`, TypeScript `operatorReadOrg`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `org_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OrgDetail`](schemas.md#orgdetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/operator/orgs/{org_id}/quotas` { #operator_set_quotas }

Replace the operator's ceilings for the organisation: concurrent runs, run time, spending a day and a month,
rate limits, actions a run, token lifetime, session timeouts. Each below the server's own (when it has one); the
organisation's own values are cut to them at once, and it cannot set more.

- **Sign-in:** an operator of the service: an operator's own API token with the scope `operator`
- **Clients:** Python `operator_set_quotas`, TypeScript `operatorSetQuotas`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `org_id` | path | string | yes |  |

**Body** (`application/json`, required): [`OperatorQuotas`](schemas.md#operatorquotas)

| Field | Type | Required | Description |
|---|---|---|---|
| `max_actions_per_run` | integer or null |  | the most actions (e-mails sent, web requests) one run may make |
| `max_concurrent_runs` | integer or null |  | runs in flight at once; past it runs wait in a queue by priority |
| `max_cost_usd_day` | number or null |  | USD a UTC day for the whole organisation; past it runs stop |
| `max_cost_usd_month` | number or null |  | USD a calendar month (UTC) for the whole organisation |
| `max_run_seconds` | integer or null |  | the longest a run may take, in seconds, when its workflow's budget sets no time limit |
| `max_token_days` | integer or null |  | the longest an API token may live, in days; none may never expire |
| `rate_limit_per_deployment` | integer or null |  | calls a minute, each deployment |
| `rate_limit_per_project` | integer or null |  | runs a minute per project |
| `rate_limit_per_share_client` | integer or null |  | messages a minute per share-link visitor |
| `rate_limit_per_webhook` | integer or null |  | calls a minute per webhook |
| `session_idle_minutes` | integer or null |  | a web sign-in nobody used for this many minutes ends (cookie sessions) |
| `session_max_hours` | integer or null |  | every web sign-in ends this many hours after it started (cookie sessions) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`QuotasOut`](schemas.md#quotasout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/operator/orgs/{org_id}/resume` { #operator_resume_org }

Open a suspended organisation again (runs that were stopped stay stopped).

- **Sign-in:** an operator of the service: an operator's own API token with the scope `operator`
- **Clients:** Python `operator_resume_org`, TypeScript `operatorResumeOrg`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `org_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/operator/orgs/{org_id}/support-access` { #operator_grant_support }

A viewer seat for you in the organisation, for `hours` (at most 72): its admins see it among the members, with
the reason, and may remove it. Then act in it with `X-Org-Id`; API tokens do not work with it, so one cannot
ask for it either.

- **Sign-in:** an operator of the service: an operator's own API token with the scope `operator`
- **Clients:** Python `operator_grant_support`, TypeScript `operatorGrantSupport`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `org_id` | path | string | yes |  |
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`SupportIn`](schemas.md#supportin)

| Field | Type | Required | Description |
|---|---|---|---|
| `hours` | number |  | how long the seat lasts Default `4`. |
| `reason` | string | yes | shown to the organisation's admins |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`SupportOut`](schemas.md#supportout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/operator/orgs/{org_id}/support-access` { #operator_end_support }

End your support access now.

- **Sign-in:** an operator of the service: an operator's own API token with the scope `operator`
- **Clients:** Python `operator_end_support`, TypeScript `operatorEndSupport`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `org_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/operator/orgs/{org_id}/suspend` { #operator_suspend_org }

Suspend the organisation: every sign-in, API token, deployment key, share link, webhook and run start is
refused (`organisation_suspended_by_operator`, with the reason), and its runs stop. Nothing is deleted.

- **Sign-in:** an operator of the service: an operator's own API token with the scope `operator`
- **Clients:** Python `operator_suspend_org`, TypeScript `operatorSuspendOrg`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `org_id` | path | string | yes |  |

**Body** (`application/json`, required): [`SuspendIn`](schemas.md#suspendin)

| Field | Type | Required | Description |
|---|---|---|---|
| `reason` | string | yes | shown to the organisation's members |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`SuspendOut`](schemas.md#suspendout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/operator/usage` { #operator_usage }

What every organisation's runs and other model calls cost, for chargeback: per organisation, project or UTC
day, counted as each organisation's spending report counts (`GET /v1/org/spending`). Read from the database's
read-only copy when there is one (AGENTCANVAS_DATABASE_READ_URL).

- **Sign-in:** an operator of the service: an operator's own API token with the scope `operator`
- **Clients:** Python `operator_usage`, TypeScript `operatorUsage`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `since` | query | string (date-time) or null |  | from this time (default: the first of this month, UTC) |
| `until` | query | string (date-time) or null |  | up to this time (default: now) |
| `group_by` | query | one of `"org"`, `"project"`, `"day"` |  |  |
| `org_id` | query | string or null |  | one organisation only |
| `format` | query | one of `"json"`, `"csv"` |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`UsageOut`](schemas.md#usageout); any (`text/csv`) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/status` { #service_status }

The service's status, for a status page or a monitor: anyone may ask, and the answer says nothing else (no
version, no names). Worked out at most every few seconds whoever asks.

- **Sign-in:** none: public
- **Clients:** Python `service_status`, TypeScript `serviceStatus`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`StatusOut`](schemas.md#statusout) |
