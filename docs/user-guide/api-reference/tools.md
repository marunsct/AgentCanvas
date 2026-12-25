<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: tools

The 1 endpoint of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/mcp/inspect`](#inspect_mcp) | `inspect_mcp` |

## `POST /v1/mcp/inspect` { #inspect_mcp }

Inspect Mcp

- **Sign-in:** permission `connections.manage` (built-in roles from builder up)
- **Clients:** Python `inspect_mcp`, TypeScript `inspectMcp`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | query | string | yes | the project whose secrets the server's headers may reference |

**Body** (`application/json`, required): [`McpInspectRequest`](schemas.md#mcpinspectrequest)

| Field | Type | Required | Description |
|---|---|---|---|
| `config` | object | yes |  |
| `name` | string | yes | Resource name (lets dev/test hosts substitute an in-process server) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`McpToolInfo`](schemas.md#mcptoolinfo) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
