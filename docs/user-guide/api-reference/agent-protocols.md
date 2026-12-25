<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: agent protocols

The 6 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/deployments/{dep_id}/a2a`](#a2a_endpoint) | `a2a_endpoint` |
| [`GET /v1/deployments/{dep_id}/a2a/.well-known/agent-card.json`](#a2a_card) | `a2a_card` |
| [`GET /v1/deployments/{dep_id}/a2a/.well-known/agent.json`](#a2a_card_agent_json) | `a2a_card_agent_json` |
| [`GET /v1/deployments/{dep_id}/mcp`](#mcp_no_stream) | `mcp_no_stream` |
| [`POST /v1/deployments/{dep_id}/mcp`](#mcp_endpoint) | `mcp_endpoint` |
| [`GET /v1/deployments/{dep_id}/mcp/server-card`](#mcp_server_card) | `mcp_server_card` |

## `POST /v1/deployments/{dep_id}/a2a` { #a2a_endpoint }

The deployment as an A2A agent (JSON-RPC): A2A 1.0's methods (`SendMessage`, `GetTask`, …) and 0.3's
(`message/send`, `tasks/get`), told apart by name as the reference SDK does.

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `a2a_endpoint`, TypeScript `a2aEndpoint`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/a2a/.well-known/agent-card.json` { #a2a_card }

The deployment's A2A agent card. Public, as A2A clients read it before they authenticate: it names the
workflow and its input fields; running it needs the key. Cached as A2A 1.0 section 8.6 asks; its shape depends
on `A2A-Version`, so caches keep one per version.

- **Sign-in:** none: public, for discovery
- **Clients:** Python `a2a_card`, TypeScript `a2aCard`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/a2a/.well-known/agent.json` { #a2a_card_agent_json }

The deployment's A2A agent card. Public, as A2A clients read it before they authenticate: it names the
workflow and its input fields; running it needs the key. Cached as A2A 1.0 section 8.6 asks; its shape depends
on `A2A-Version`, so caches keep one per version.

- **Sign-in:** none: public, for discovery
- **Clients:** Python `a2a_card_agent_json`, TypeScript `a2aCardAgentJson`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/mcp` { #mcp_no_stream }

No server-initiated stream: every answer comes back on its POST.

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `mcp_no_stream`, TypeScript `mcpNoStream`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/deployments/{dep_id}/mcp` { #mcp_endpoint }

The deployment as a remote MCP server (Streamable HTTP; every response is a single JSON message).

- **Sign-in:** the deployment's key (`Authorization: Bearer <key>`), or a person signed in with the deployment's own OAuth sign-in
- **Clients:** Python `mcp_endpoint`, TypeScript `mcpEndpoint`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/deployments/{dep_id}/mcp/server-card` { #mcp_server_card }

The deployment's MCP Server Card, at the place the MCP Server Card extension reserves for it
(`<streamable-http-url>/server-card`). Public, like the A2A card: discovery happens before authentication.

- **Sign-in:** none: public, for discovery
- **Clients:** Python `mcp_server_card`, TypeScript `mcpServerCard`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `dep_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |
