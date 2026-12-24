<!-- Generated from packages/ir-schema/openapi.json by apps/api/scripts/gen_api_reference.py (make schema). Do not edit. -->

# API reference: forms

The 3 endpoints of this area, as the server of this release describes them. What every call has in common (addresses, sign-in, errors, pages, retries, rate limits) is in [API conventions](../api.md); the [index](index.md) lists the other areas.

| Endpoint | Python client |
|---|---|
| [`POST /v1/form-status`](#read_form_status) | `read_form_status` |
| [`GET /v1/forms/{token}`](#get_form) | `get_form` |
| [`POST /v1/forms/{token}`](#submit_form) | `submit_form` |

## `POST /v1/form-status` { #read_form_status }

How a sent form is going, for the visitor who sent it: waiting, done, not accepted or stopped, and once it is
done the output fields the form's builder chose for this page. Nothing else of the run. The token is in the body,
so no access log keeps it. An unknown, changed or expired one, and one of a form whose status page was switched
off or that was deleted, answer the same 404.

- **Sign-in:** its own, as the description says (not a person's or service account's token)
- **Clients:** Python `read_form_status`, TypeScript `readFormStatus`

**Body** (`application/json`, required): [`StatusAsk`](schemas.md#statusask)

| Field | Type | Required | Description |
|---|---|---|---|
| `token` | string | yes | what the visitor was given on sending the form |

| Answer | Meaning | Body |
|---|---|---|
| `200` | Successful Response Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`. | [`FormStatus`](schemas.md#formstatus) |
| `422` | Invalid request | [`Problem`](schemas.md#problem) (`application/problem+json`) |
| `429` | Too many requests: wait `Retry-After` seconds (a problem document) Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. | [`Problem`](schemas.md#problem) (`application/problem+json`) |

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
