<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: connectors

The 16 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/connectors`](#list_connectors) | `list_connectors` |
| [`GET /v1/connectors/{connector_id}`](#get_connector) | `get_connector` |
| [`POST /v1/connectors/{connector_id}/actions/{action}/try`](#try_action) | `try_action` |
| [`POST /v1/connectors/{connector_id}/authorize`](#authorize_connector) | `authorize_connector` |
| [`GET /v1/connectors/{connector_id}/browse`](#browse_connector) | `browse_connector` |
| [`PUT /v1/connectors/{connector_id}/credentials`](#put_credentials) | `put_credentials` |
| [`POST /v1/connectors/{connector_id}/options/{action}`](#connector_options) | `connector_options` |
| [`POST /v1/connectors/{connector_id}/test`](#test_connector) | `test_connector` |
| [`GET /v1/connectors/{connector_id}/triggers/{trigger_name}/sample`](#connector_trigger_sample) | `connector_trigger_sample` |
| [`POST /v1/org/connectors/from-openapi`](#connector_from_openapi) | `connector_from_openapi` |
| [`PUT /v1/org/connectors/{connector_id}`](#put_org_connector) | `put_org_connector` |
| [`DELETE /v1/org/connectors/{connector_id}`](#delete_org_connector) | `delete_org_connector` |
| [`GET /v1/org/connectors/{connector_id}/connections`](#list_service_connections) | `list_service_connections` |
| [`PATCH /v1/org/connectors/{connector_id}/connections/{connection_id}`](#update_service_connection) | `update_service_connection` |
| [`DELETE /v1/org/connectors/{connector_id}/connections/{connection_id}`](#delete_service_connection) | `delete_service_connection` |
| [`GET /v1/projects/{project_id}/connector-connections`](#usable_connections) | `usable_connections` |

## `GET /v1/connectors` { #list_connectors }

The business connectors this server ships, with this organisation's set-up and your connection to each.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `list_connectors`, TypeScript `listConnectors`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ConnectorCatalogueOut`](schemas.md#connectorcatalogueout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/connectors/{connector_id}` { #get_connector }

One connector: its actions and triggers, settings, sign-in, and this organisation's set-up.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `get_connector`, TypeScript `getConnector`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ConnectorDetail`](schemas.md#connectordetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/connectors/{connector_id}/actions/{action}/try` { #try_action }

Try an action while building: the request it would send, and with `send` its result. A write action is
really carried out when sent.

- **Sign-in:** permission `connections.manage` (built-in roles from builder up)
- **Clients:** Python `try_action`, TypeScript `tryAction`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |
| `action` | path | string | yes |  |

**Body** (`application/json`, required): [`ConnectorTryIn`](schemas.md#connectortryin)

| Field | Type | Required | Description |
|---|---|---|---|
| `args` | object |  |  |
| `connection_id` | string or null |  | with `service`: which service connection; left out: the default one |
| `send` | boolean |  | false: show the request without sending it; true: send it Default `false`. |
| `service` | boolean |  | sign with the service connection (admins) instead of yours Default `false`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ConnectorTryOut`](schemas.md#connectortryout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/connectors/{connector_id}/authorize` { #authorize_connector }

Start signing in to an OAuth connector's provider: the address to send the browser to. It comes back
through `POST /connections/callback`.

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `authorize_connector`, TypeScript `authorizeConnector`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ConnectorConnectIn`](schemas.md#connectorconnectin)

| Field | Type | Required | Description |
|---|---|---|---|
| `connection_id` | string or null |  | reconnect this one, keeping its name and scope |
| `environment` | string or null |  | a new one: for this environment only |
| `name` | string or null |  | a new one of this name; left out (and no `connection_id`): the default one |
| `project_ids` | array of string or null |  | a new one: for these projects only; left out: for every project |
| `return_to` | string |  | the page of this app to come back to Default `"/"`. |
| `service` | boolean |  | connect the organisation's service identity (admins) instead of you Default `false`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`AuthorizeOut`](schemas.md#authorizeout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/connectors/{connector_id}/browse` { #browse_connector }

The folders inside the folder `path` (left out: the top level, My Drive for Google Drive), as the organisation's
service connection sees them: to pick the folder a knowledge source follows. Admins only, as it is their
connection.

- **Sign-in:** permission `knowledge.manage` (built-in roles from builder up)
- **Clients:** Python `browse_connector`, TypeScript `browseConnector`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |
| `path` | query | string or null |  |  |
| `project_id` | query | string or null |  | the knowledge base's project: with the connection it may use |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`FolderOut`](schemas.md#folderout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/connectors/{connector_id}/credentials` { #put_credentials }

Connect a connector that takes a key (or a user name and password): yours, or (admins) the organisation's
service connection. Kept encrypted; never shown again.

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `put_credentials`, TypeScript `putCredentials`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ConnectorCredentialsIn`](schemas.md#connectorcredentialsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `api_key` | string or null |  | for a connector that takes a key |
| `connection_id` | string or null |  | reconnect this one, keeping its name and scope |
| `environment` | string or null |  | a new one: for this environment only |
| `name` | string or null |  | a new one of this name; left out (and no `connection_id`): the default one |
| `password` | string or null |  |  |
| `project_ids` | array of string or null |  | a new one: for these projects only; left out: for every project |
| `service` | boolean |  | the organisation's service identity (admins) instead of you Default `false`. |
| `username` | string or null |  | for a connector that takes a user name |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ConnectorConnectionState`](schemas.md#connectorconnectionstate) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/connectors/{connector_id}/options/{action}` { #connector_options }

What a field of an action or trigger (`action`: its name) may be, a page at a time, from the app itself.

- **Sign-in:** permission `workflow.edit` (built-in roles from builder up)
- **Clients:** Python `connector_options`, TypeScript `connectorOptions`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |
| `action` | path | string | yes |  |

**Body** (`application/json`, required): [`OptionsIn`](schemas.md#optionsin)

| Field | Type | Required | Description |
|---|---|---|---|
| `connection` | string or null |  | the organisation's connection the step names; none: the default one |
| `cursor` | string or null |  | the next page, from the answer before |
| `field` | string | yes | the field to fill in, e.g. channel |
| `folder` | string or null |  | look inside this folder (an option with `folder`) |
| `identity` | one of `"starter"`, `"service"`, `"auto"` |  | the connection the step will use (its *Acts as*); the service connection is admins' Default `"starter"`. |
| `project_id` | string or null |  | the step's project: which of the organisation's connections it may use |
| `search` | string or null |  | only options with these words |
| `values` | object |  | the other fields as filled in so far (the team of a channel) |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`OptionsOut`](schemas.md#optionsout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/connectors/{connector_id}/test` { #test_connector }

Check a connection works, with the connector's own read-only test call: yours, or (admins) the service's.

- **Sign-in:** any signed-in person or token, for themselves
- **Clients:** Python `test_connector`, TypeScript `testConnector`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ConnectorTestIn`](schemas.md#connectortestin)

| Field | Type | Required | Description |
|---|---|---|---|
| `connection_id` | string or null |  | with `service`: which service connection; left out: the default one |
| `service` | boolean |  | Default `false`. |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ConnectorTestOut`](schemas.md#connectortestout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/connectors/{connector_id}/triggers/{trigger_name}/sample` { #connector_trigger_sample }

A connector trigger's settings and one item as its app sends it (from the connector's manifest, no call to the
app), to pick which of its fields fill a workflow's input before any real item arrived. A trigger's own newest
item is `GET /triggers/{trigger_id}/sample` once it polled.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `connector_trigger_sample`, TypeScript `connectorTriggerSample`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |
| `trigger_name` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`TriggerSampleOut`](schemas.md#triggersampleout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/org/connectors/from-openapi` { #connector_from_openapi }

Make the organisation's own connector from an OpenAPI document (admins): each operation becomes an action, its
security scheme the sign-in, its server the one host it may call. It starts switched off: review its actions,
then switch it on as any connector (`PUT /org/connectors/{id}`).

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `connector_from_openapi`, TypeScript `connectorFromOpenapi`
- **Retries:** takes an `Idempotency-Key` ([Retries](../api.md#retries))

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `Idempotency-Key` | header | string or null |  | any unique value (a UUID): a retry with the same key and request is done once, and answers the first answer again (`Idempotency-Replayed: true`) for 24 hours |

**Body** (`application/json`, required): [`FromOpenAPIIn`](schemas.md#fromopenapiin)

| Field | Type | Required | Description |
|---|---|---|---|
| `document` | object or string or null |  | the OpenAPI 3.0 or 3.1 document, as a JSON object or as JSON or YAML text |
| `id` | string | yes | the new connector's id: lower-case letters, digits and _ |
| `operations` | array of string or null |  | keep only these operations (operationId); all of them when left out |
| `replace` | boolean |  | replace the organisation's own connector of this id Default `false`. |
| `server` | string or null |  | the API's address, when the document's is not it |
| `test` | string or null |  | the GET operation that checks a connection |
| `title` | string or null |  | its name; the document's title when left out |
| `url` | string or null |  | or: the https address to read the document from |

| Answer | Meaning | Body |
|---|---|---|
| `201` | Successful Response Headers: `Idempotency-Replayed`. | [`FromOpenAPIOut`](schemas.md#fromopenapiout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /v1/org/connectors/{connector_id}` { #put_org_connector }

Switch a connector on or off for the organisation, give its settings and (OAuth) the provider app's client id
and secret (admins). The client credentials are used for this connector only.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `put_org_connector`, TypeScript `putOrgConnector`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |

**Body** (`application/json`, required): [`OrgConnectorIn`](schemas.md#orgconnectorin)

| Field | Type | Required | Description |
|---|---|---|---|
| `client_id` | string or null |  | OAuth: the client id of the provider's app |
| `client_secret` | string or null |  | OAuth: kept encrypted; left out with the same client id, the old one stays |
| `enabled` | boolean or null |  |  |
| `params` | object of string or null |  | the connector's settings; replaces them all |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ConnectorDetail`](schemas.md#connectordetail) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/connectors/{connector_id}` { #delete_org_connector }

Remove the organisation's own connector (admins), with every connection to it and its OAuth client's claim
on it. A connector AgentCanvas ships is switched off instead (`PUT /org/connectors/{id}`).

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `delete_org_connector`, TypeScript `deleteOrgConnector`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/org/connectors/{connector_id}/connections` { #list_service_connections }

The organisation's service connections to an app (admins): which projects and environment each is for, and the
workflows and app triggers that use each now. The default one comes first.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `list_service_connections`, TypeScript `listServiceConnections`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`ServiceConnectionOut`](schemas.md#serviceconnectionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /v1/org/connectors/{connector_id}/connections/{connection_id}` { #update_service_connection }

Rename a service connection, choose which projects or environment may use it, or make it the default (admins).
409 when the name is taken, or something chooses the connection by its name. A workflow that names it and may no
longer use it is refused at its next run.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `update_service_connection`, TypeScript `updateServiceConnection`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |
| `connection_id` | path | string | yes |  |

**Body** (`application/json`, required): [`ServiceConnectionPatch`](schemas.md#serviceconnectionpatch)

| Field | Type | Required | Description |
|---|---|---|---|
| `all_projects` | `true` or null |  | true: every project may use it |
| `environment` | string or null |  | null: every environment |
| `is_default` | `true` or null |  | true: use it where none is named |
| `name` | string or null |  |  |
| `project_ids` | array of string or null |  | only these projects may use it |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | [`ServiceConnectionOut`](schemas.md#serviceconnectionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /v1/org/connectors/{connector_id}/connections/{connection_id}` { #delete_service_connection }

Remove a service connection (admins): the app is asked to revoke its tokens, which are deleted. What names it
is refused at its next run; what named none uses another connection when only one is left.

- **Sign-in:** permission `org.settings` (built-in roles from admin up)
- **Clients:** Python `delete_service_connection`, TypeScript `deleteServiceConnection`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `connector_id` | path | string | yes |  |
| `connection_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /v1/projects/{project_id}/connector-connections` { #usable_connections }

The organisation's service connections this project may use, by app and name: what a step, an agent's app block
and an app trigger choose from.

- **Sign-in:** permission `workspace.read` (built-in roles from viewer up)
- **Clients:** Python `usable_connections`, TypeScript `usableConnections`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `project_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | array of [`UsableConnectionOut`](schemas.md#usableconnectionout) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
