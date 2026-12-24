<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: forms

The 2 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`GET /v1/forms/{token}`](#get_form) | `get_form` |
| [`POST /v1/forms/{token}`](#submit_form) | `submit_form` |

## `GET /v1/forms/{token}` { #get_form }

What a form asks for: its title, wording and fields (each with its label and type).

- **Sign-in:** the form link's token, in the address
- **Clients:** Python `get_form`, TypeScript `getForm`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`FormInfo`](schemas.md#forminfo) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

## `POST /v1/forms/{token}` { #submit_form }

Send a form: its fields start a run of the workflow (the answer says only that it was received).

- **Sign-in:** the form link's token, in the address
- **Clients:** Python `submit_form`, TypeScript `submitForm`

| Parameter | In | Type | Required | Description |
|---|---|---|---|---|
| `token` | path | string | yes |  |

**Body** (`application/json`, required): [`FormSubmit`](schemas.md#formsubmit)

| Field | Type | Required | Description |
|---|---|---|---|
| `values` | object |  | field -&gt; value; files as [{name, data}] |
| `website` | string |  | leave empty: a field people do not see Default `""`. |

| Answer | Meaning | Body |
|---|---|---|
| `202` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`FormSent`](schemas.md#formsent) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |
