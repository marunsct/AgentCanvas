<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: ops

The 3 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /healthz`](#healthz) | `healthz` |
| [`GET /livez`](#livez) | `livez` |
| [`GET /readyz`](#readyz) | `readyz` |

## `GET /healthz` { #healthz }

Liveness probe.

- **Sign-in:** none: public
- **Clients:** Python `healthz`, TypeScript `healthz`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | object of string |

## `GET /livez` { #livez }

Liveness probe answered on the event loop itself, with no dependency: `/healthz` is a plain function,
answered from the thread pool, so it cannot tell a blocked event loop from a full thread pool.

- **Sign-in:** none: public
- **Clients:** Python `livez`, TypeScript `livez`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | object of string |

## `GET /readyz` { #readyz }

Readiness probe: the control database and the run store (checkpoints, memory) answer within 2 s, and the
workspaces folder takes a file. The sandbox service (AGENTCANVAS_SCRIPT_EXECUTION=remote) and the blob store
(AGENTCANVAS_BLOB_STORE fs or s3) are checked too but do not make the server unready: everything but
workspace code (or attached files and exports) still works, and the lists read the database while its
read-only copy (AGENTCANVAS_DATABASE_READ_URL) does not answer; taking every replica out of the load
balancer for it would stop all of that as well; they are listed in `degraded`. `?verbose=1` lists each
check's result.

- **Sign-in:** none: public
- **Clients:** Python `readyz`, TypeScript `readyz`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `verbose` | query | boolean |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `503` | a dependency does not answer |  |
