<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: server

The 2 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/server/settings`](#server_settings) | `server_settings` |
| [`GET /v1/version`](#server_version) | `server_version` |

## `GET /v1/server/settings` { #server_settings }

The effective server settings an admin may want to know (never a secret's value).

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `server_settings`, TypeScript `serverSettings`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`ServerSetting`](schemas.md#serversetting) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/version` { #server_version }

The release and commit this server runs (Settings &gt; About), for any signed-in user: what support asks for,
with the edition and where to get a licence.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `server_version`, TypeScript `serverVersion`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ReleaseOut`](schemas.md#releaseout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
