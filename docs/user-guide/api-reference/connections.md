<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: connections

The 8 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/connections`](#list_connections) | `list_connections` |
| [`POST /v1/connections/authorize`](#authorize) | `authorize` |
| [`POST /v1/connections/callback`](#callback) | `callback` |
| [`GET /v1/connections/clients`](#list_clients) | `list_clients` |
| [`PUT /v1/connections/clients`](#put_client) | `put_client` |
| [`DELETE /v1/connections/clients`](#delete_client) | `delete_client` |
| [`DELETE /v1/connections/{connection_id}`](#delete_connection) | `delete_connection` |
| [`GET /v1/oauth/client-metadata.json`](#client_metadata) | `client_metadata` |

## `GET /v1/connections` { #list_connections }

Your connections and the organisation's service connections (admins also see everyone's).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_connections` (every page: `iter_list_connections`), TypeScript `listConnections`
- **Pages:** `limit` and `cursor`; the next page's cursor is in `X-Next-Cursor` and `Link` headers

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `limit` | query | integer or null |  | at most this many (default: all of them) |
| `cursor` | query | string or null |  | where the page starts: the previous page's next cursor (opaque) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `Link`, `X-Next-Cursor`. | array of [`ConnectionOut`](schemas.md#connectionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/connections/authorize` { #authorize }

Start signing in to an app connector's server: the address to send the browser to.

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `authorize`, TypeScript `authorize`

**Body** (`application/json`, required): [`AuthorizeIn`](schemas.md#authorizein)

| Field | Type | Required | Description |
|---|---|---|---|
| `return_to` | string |  | the page of this app to come back to Default `"/"`. |
| `server_url` | string | yes | the app connector's server URL |
| `service` | boolean |  | connect the organisation's service identity (admins) instead of you Default `false`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`AuthorizeOut`](schemas.md#authorizeout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/connections/callback` { #callback }

Finish signing in with what the browser brought back from the authorization server.

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `callback`, TypeScript `callback`

**Body** (`application/json`, required): [`CallbackIn`](schemas.md#callbackin)

| Field | Type | Required | Description |
|---|---|---|---|
| `code` | string | yes |  |
| `iss` | string or null |  | the server's issuer, when it sent one |
| `state` | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`CallbackOut`](schemas.md#callbackout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/connections/clients` { #list_clients }

The client credentials this organisation uses to sign in to app connectors' servers (admins).

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_clients`, TypeScript `listClients`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ClientsOut`](schemas.md#clientsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/connections/clients` { #put_client }

Use a client id (and secret) made at the provider, for providers without client ID metadata documents or
dynamic registration (admins). Replaces the registration for that sign-in server.

- **Sign-in:** permission `connections.manage` (built-in roles from builder up)
- **Clients:** Python `put_client`, TypeScript `putClient`

**Body** (`application/json`, required): [`ClientIn`](schemas.md#clientin)

| Field | Type | Required | Description |
|---|---|---|---|
| `client_id` | string | yes |  |
| `client_secret` | string or null |  | for a confidential client; kept encrypted. Left out with the same client id: the saved one stays |
| `server_url` | string | yes | the app connector's server URL; its sign-in server is found |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ClientOut`](schemas.md#clientout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/connections/clients` { #delete_client }

Forget the credentials for a sign-in server (admins); the next sign-in registers again if the server allows.

- **Sign-in:** permission `connections.manage` (built-in roles from builder up)
- **Clients:** Python `delete_client`, TypeScript `deleteClient`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `issuer` | query | string | yes | the sign-in server (as the list shows it) |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/connections/{connection_id}` { #delete_connection }

Disconnect: the server is asked to revoke the tokens, which are deleted (yours; admins also the service's).

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `delete_connection`, TypeScript `deleteConnection`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connection_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/oauth/client-metadata.json` { #client_metadata }

AgentCanvas's Client ID Metadata Document: authorization servers that support them fetch it from here (it is
this address that is the client id). Public by design; 404 unless the server's public https address is set.

- **Sign-in:** none: public
- **Clients:** Python `client_metadata`, TypeScript `clientMetadata`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | object |
