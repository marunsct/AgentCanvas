<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: AI incidents

The 4 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/org/incidents`](#list_incidents) | `list_incidents` |
| [`POST /v1/org/incidents`](#create_incident) | `create_incident` |
| [`GET /v1/org/incidents/{incident_id}`](#get_incident) | `get_incident` |
| [`PATCH /v1/org/incidents/{incident_id}`](#update_incident) | `update_incident` |

## `GET /v1/org/incidents` { #list_incidents }

The register, newest first; filtered by status or deployment.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_incidents` (every page: `iter_list_incidents`), TypeScript `listIncidents`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `next_cursor` in the body

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `status` | query | one of `"draft"`, `"open"`, `"closed"`, `"dismissed"` or null |  |  |
| `deployment_id` | query | string or null |  |  |
| `limit` | query | integer |  |  |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`IncidentPage`](schemas.md#incidentpage) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/incidents` { #create_incident }

Write an incident down (it is open at once).

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `create_incident`, TypeScript `createIncident`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`IncidentIn`](schemas.md#incidentin)

| Field | Type | Required | Description |
|---|---|---|---|
| `deployment_id` | string or null |  | the AI system (deployment) it is about |
| `description` | string |  | Default `""`. |
| `occurred_at` | string (date-time) or null |  | when it happened (default: now) |
| `serious` | boolean |  | a serious incident (harm to health, safety or fundamental rights, to property or the environment, or a disruption of critical infrastructure): reported to the authority within 15 days Default `false`. |
| `severity` | one of `"low"`, `"medium"`, `"high"`, `"critical"` |  | Default `"medium"`. |
| `title` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`IncidentOut`](schemas.md#incidentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/incidents/{incident_id}` { #get_incident }

Get Incident

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_incident`, TypeScript `getIncident`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `incident_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`IncidentOut`](schemas.md#incidentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/org/incidents/{incident_id}` { #update_incident }

Open or dismiss a draft, close an incident (or open it again), and record what was found and done. A serious
incident is closed only once it was reported (`reported_at`).

- **Sign-in:** permission `policies.manage` (built-in roles from admin up)
- **Clients:** Python `update_incident`, TypeScript `updateIncident`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `incident_id` | path | string | yes |  |

**Body** (`application/json`, required): [`IncidentPatch`](schemas.md#incidentpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `actions` | string or null |  | what was done about it |
| `authority_ref` | string or null |  | the authority's reference |
| `description` | string or null |  |  |
| `occurred_at` | string (date-time) or null |  |  |
| `reported_at` | string (date-time) or null |  | when it was reported to the authority |
| `root_cause` | string or null |  |  |
| `serious` | boolean or null |  |  |
| `severity` | one of `"low"`, `"medium"`, `"high"`, `"critical"` or null |  |  |
| `status` | one of `"draft"`, `"open"`, `"closed"`, `"dismissed"` or null |  |  |
| `title` | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`IncidentOut`](schemas.md#incidentout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
