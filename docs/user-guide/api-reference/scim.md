<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: scim

The 15 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /scim/v2/Groups`](#list_groups) | `list_groups` |
| [`POST /scim/v2/Groups`](#create_group) | `create_group` |
| [`GET /scim/v2/Groups/{group_id}`](#get_group) | `get_group` |
| [`PUT /scim/v2/Groups/{group_id}`](#replace_group) | `replace_group` |
| [`PATCH /scim/v2/Groups/{group_id}`](#patch_group) | `patch_group` |
| [`DELETE /scim/v2/Groups/{group_id}`](#delete_group) | `delete_group` |
| [`GET /scim/v2/ResourceTypes`](#resource_types) | `resource_types` |
| [`GET /scim/v2/Schemas`](#schemas) | `schemas` |
| [`GET /scim/v2/ServiceProviderConfig`](#service_provider_config) | `service_provider_config` |
| [`GET /scim/v2/Users`](#list_users) | `list_users` |
| [`POST /scim/v2/Users`](#create_user) | `create_user` |
| [`GET /scim/v2/Users/{user_id}`](#get_user) | `get_user` |
| [`PUT /scim/v2/Users/{user_id}`](#replace_user) | `replace_user` |
| [`PATCH /scim/v2/Users/{user_id}`](#patch_user) | `patch_user` |
| [`DELETE /scim/v2/Users/{user_id}`](#delete_user) | `delete_user` |

## `GET /scim/v2/Groups` { #list_groups }

List Groups

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `list_groups`, TypeScript `listGroups`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `filter` | query | string or null |  |  |
| `startIndex` | query | integer or null |  |  |
| `count` | query | integer or null |  |  |
| `excludedAttributes` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /scim/v2/Groups` { #create_group }

Create Group

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `create_group`, TypeScript `createGroup`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |

## `GET /scim/v2/Groups/{group_id}` { #get_group }

Get Group

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `get_group`, TypeScript `getGroup`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `group_id` | path | string | yes |  |
| `excludedAttributes` | query | string or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /scim/v2/Groups/{group_id}` { #replace_group }

Replace Group

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `replace_group`, TypeScript `replaceGroup`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `group_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /scim/v2/Groups/{group_id}` { #patch_group }

Patch Group

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `patch_group`, TypeScript `patchGroup`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `group_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /scim/v2/Groups/{group_id}` { #delete_group }

Delete Group

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `delete_group`, TypeScript `deleteGroup`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `group_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `GET /scim/v2/ResourceTypes` { #resource_types }

Resource Types

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `resource_types`, TypeScript `resourceTypes`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |

## `GET /scim/v2/Schemas` { #schemas }

Schemas

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `schemas`, TypeScript `schemas`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |

## `GET /scim/v2/ServiceProviderConfig` { #service_provider_config }

Service Provider Config

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `service_provider_config`, TypeScript `serviceProviderConfig`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |

## `GET /scim/v2/Users` { #list_users }

List Users

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `list_users`, TypeScript `listUsers`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `filter` | query | string or null |  |  |
| `startIndex` | query | integer or null |  |  |
| `count` | query | integer or null |  |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /scim/v2/Users` { #create_user }

Create User

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `create_user`, TypeScript `createUser`

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |

## `GET /scim/v2/Users/{user_id}` { #get_user }

Get User

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `get_user`, TypeScript `getUser`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `user_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PUT /scim/v2/Users/{user_id}` { #replace_user }

Replace User

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `replace_user`, TypeScript `replaceUser`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `user_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `PATCH /scim/v2/Users/{user_id}` { #patch_user }

Patch User

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `patch_user`, TypeScript `patchUser`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `user_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response | any |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `DELETE /scim/v2/Users/{user_id}` { #delete_user }

Delete User

- **Sign-in:** the organisation's SCIM token
- **Clients:** Python `delete_user`, TypeScript `deleteUser`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `user_id` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `204` | Successful Response |  |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
