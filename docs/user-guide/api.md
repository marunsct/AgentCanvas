# API reference

Everything the web app does goes through the same HTTP API, and you can call it too: from scripts, CI, or your own
application. This page covers what every call has in common. The endpoints for running a published workflow are in
[Publish and integrate](publish.md#call-a-deployment), API tokens in
[Organisations, roles and policies](accounts.md#api-tokens).

## The full reference

The API is described by an OpenAPI 3.1 document, the reference of every endpoint, its parameters, its answers and
its errors. The [API reference](api-reference/index.md) on this site is made from it: every endpoint by area, with
what signs in to it, its client method and its bodies' fields. Get the document of the server you call, so it
matches its release:

| Where | What |
|---|---|
| `GET /v1/openapi.json` | The server's OpenAPI document, for anyone signed in (a person or an API token), production included |
| `/docs` and `/openapi.json` | The interactive reference and the document without signing in, on development servers only (`AGENTCANVAS_ENV` dev or test, not the hosted edition): staging and production servers turn them off, so they do not map the API for anonymous callers |
| `packages/ir-schema/openapi.json` in the repository | The document of each release, as committed |

```bash
curl -H "Authorization: Bearer act_…" https://<your AgentCanvas>/api/v1/openapi.json -o agentcanvas-openapi.json
```

Open the file in any OpenAPI viewer (Swagger Editor, Redocly, Postman, Insomnia) or generate a client from it
(openapi-generator, orval, openapi-typescript). Settings › You › About shows which release a server runs.

## Client libraries

The repository has a Python client (`agentcanvas_client`, `packages/client-python`) and a TypeScript client
(`@agentcanvas/client`, `packages/client-ts`), generated from that document for each release: one method per
endpoint, with the types of every body. They follow the conventions on this page for you: the token, retries with
one `Idempotency-Key` per request, `Retry-After`, the `RateLimit-*` headers, problem documents as errors, page
iterators and server-sent events.

```python
from agentcanvas_client import Client

with Client("https://<your AgentCanvas>/api", token="act_…") as api:  # or AGENTCANVAS_URL, AGENTCANVAS_TOKEN
    for version in api.iter_list_versions("wf_1", limit=50):  # every page
        print(version["semver"], version["message"])
```

[Client libraries](clients.md) has how to install them and quick starts in both languages, the
[cookbook](cookbook.md) whole tasks, and the [command line](cli.md), `agentcanvas`, is built on the Python client.

## Addresses and sign-in

- **Base address.** Through the web server (every production setup) the API is under `/api/`:
  `https://<your AgentCanvas>/api/v1/...`. A server reached directly (development) answers at `/v1/...`.
- **Sign-in.** Send `Authorization: Bearer <token>`: a personal API token (`act_…`, made under Settings › You ›
  API tokens, with a role no higher than yours), a service account's token (`acs_…`, made by an admin or traded for
  a CI job's own identity token at `POST /v1/auth/token-exchange`, see
  [Service accounts](accounts.md#service-accounts)) or, from a browser, the identity provider's access token. A published
  workflow's endpoints take its deployment key instead ([Publish and integrate](publish.md#call-a-deployment)).
- **Request ids.** Every answer has an `x-request-id` header. Send your own `x-request-id` to tie a call to your logs;
  quote it when you report a problem.
- **Saving a workflow** needs `If-Match` with the version you edited (from the `ETag` of the read): without it the
  answer is `428`, with an older version `409`.

## Errors

Every error answers with a problem document ([RFC 9457](https://www.rfc-editor.org/rfc/rfc9457)), content type
`application/problem+json`; the OpenAPI document calls its schema `Problem`:

```json
{"type": "https://agentcanvas.dev/errors/invalid", "title": "Invalid request", "status": 422,
 "detail": "1 invalid field(s)", "errors": [{"loc": "body.name", "msg": "Input should be a valid string"}]}
```

| Field | Meaning |
|---|---|
| `type` | The kind of error, stable: match on it rather than on `title` or `detail`. It identifies the kind; it is not a page to open |
| `title` | A short summary of the kind |
| `status` | The HTTP status |
| `detail` | What went wrong with this request, in plain words (may change between releases) |
| `errors` | With a `422` for invalid fields: each field's place as a dotted path (`loc`) and the message (`msg`) |
| `request_id` | With a `500`: the request id to quote |
| `retry_after` | With a `429`: the seconds to wait, also in the `Retry-After` header |

| `type` ends with | Status | When |
|---|---|---|
| `/errors/invalid` | 422 | A field is missing or invalid, or holds something the database cannot store |
| `/errors/validation` | 422 | The workflow has errors, listed in the document (publishing, running) |
| `/errors/unauthorized` | 401 | No sign-in, or the token is not valid any more |
| `/errors/forbidden` | 403 | Your role cannot do this (the detail names the role it needs) |
| `/errors/not-found` | 404 | It does not exist, or not in an organisation you belong to |
| `/errors/conflict` | 409 | It conflicts with the current state (an older version, a name already used) |
| `/errors/connection-required` | 409 | An app connection must be signed in first |
| `/errors/precondition-required` | 428 | `If-Match` is missing |
| `/errors/idempotency-key-reused` | 422 | An `Idempotency-Key` sent again with another request ([Retries](#retries)) |
| `/errors/idempotency-key-in-use` | 409 | The request with this `Idempotency-Key` is still being done: retry after `Retry-After` |
| `/errors/rate-limited` | 429 | Too many calls: wait `Retry-After` seconds ([Rate limits](#rate-limits)) |
| `/errors/spending-cap` | 429 | The organisation or project reached a spending cap (`scope`, `period`): runs start again after `Retry-After` seconds, when the day or month ends, or once an admin raises the cap |
| `/errors/upstream` | 502 | A model provider or another service the call needed failed |
| `/errors/unavailable` | 503 | Something the call needs is not available right now, or the server is too busy: try again later, after `Retry-After` seconds when the answer has one |
| `/errors/internal` | 500 | A bug on the server: quote `request_id` |

A caller outside your organisation (a deployment's key or access token, a share page, a form, a webhook, a chat app)
is told less: when new runs are held, a policy or a safety rule refuses the run, a spending cap is reached or the
organisation is closed, the status and `type` are the same, but `detail` is a neutral sentence without the admin's
reason, the rule's name or amounts, and `policies`, `errors` and `hold_id` are left out. The same goes for a run's
`error` and its public streams, which carry no `ac.policy` event and no rule's name. Members read the whole reason in
the editor, on the trigger, on the run and on the Safety page; the server's log has it with the request's id.

Other statuses (`404` for an unknown address, `405`) have `type` `about:blank`.

## Pages

A list is read a page at a time: send `limit` (how many) and, for the next page, `cursor`. A cursor is opaque:
send back the one you were given, never build one; one the server does not know answers `422`.

- **Lists that answer an object** (`GET /v1/projects/{project_id}/workflows`, `GET /v1/threads`, and every list
  added from now on) say where the next page starts in the body: `{"items": [...], "next_cursor": "..."}`;
  `next_cursor` is `null` on the last page.
- **Lists that answer an array** (they did before this convention, and keep doing so for existing clients) say it
  in two headers, absent on the last page:

```http
Link: <https://<your AgentCanvas>/api/v1/workflows/wf_1/versions?limit=50&cursor=ver_9>; rel="next"
X-Next-Cursor: ver_9
```

Follow `Link` as it is, or send `X-Next-Cursor` as `cursor`. Many of these lists answer every item when you send no
`limit` (an organisation's members, a knowledge base's documents), as before; the others answer their usual number and
say where the next page starts (the Inbox: 100). A few lists have no pages: catalogues, lists with one item per
environment, and lists the server keeps short. The older page parameters (`before`,
`offset`) still work; the OpenAPI document marks them deprecated, and `cursor` wins when both are sent.

```bash
url="https://<your AgentCanvas>/api/v1/projects/prj_1/events?limit=200"
while [ -n "$url" ]; do
  curl -sS -D headers.txt -H "Authorization: Bearer act_…" "$url" | jq -c '.[]'
  url=$(grep -i '^link:' headers.txt | sed -E 's/.*<([^>]*)>; rel="next".*/\1/' | tr -d '\r')
done
```

## Retries

A call that creates, starts or releases something can be retried safely: send an `Idempotency-Key` header, any
unique value of up to 255 printable characters (a UUID). The server does the request once; a retry with the same key and the
same request (method, address and body) answers the first answer again, with the header
`Idempotency-Replayed: true`. Answers are kept for 24 hours.

| Endpoint | |
|---|---|
| `POST /v1/deployments/{dep_id}/runs`, `.../runs/wait`, `.../threads/{thread_id}/resume` | Start or resume a run of a deployment (not `.../runs/stream`: a stream cannot be answered twice) |
| `POST /v1/hooks/{trigger_id}` and `/v1/hooks/{trigger_id}/{token}` | A webhook delivery (its signature is checked first, every time) |
| Every signed-in `POST` that answers `201` or `202` | Create something (a project, a workflow, a trigger, a token, a deployment key, a document…) or start something (an experiment, an export) |
| `POST /v1/datasets/{ds_id}/examples` (and `/from-test-cases`, `/from-runs`), `.../import`, `POST /v1/annotation-queues/{aq_id}/items` | Add examples, or runs to label |
| `POST /v1/projects/{project_id}/events` | Send an event |
| `POST /v1/workflows/{wf_id}/publish`, `.../promote`, `POST /v1/deployments/{dep_id}/rollback` | Release a version |
| `POST /v1/projects/{project_id}/manifest/apply` | Apply a project's files |

- The [API reference](api-reference/index.md) says which calls take the header; the others ignore it.
- The same key with another request answers `422` (`idempotency-key-reused`): use a new key for a new request.
- While the first request is still being done, a retry answers `409` (`idempotency-key-in-use`) with
  `Retry-After: 1`.
- An answer that is not a success (a `4xx` or `5xx`) is not kept: nothing was done, so a retry runs again.
- Keys belong to the caller: a person or service account (an API token's limits are part of who calls: a retry with
  a renewed token of the same limits matches), a deployment's key holders (or one person signed in to it), a webhook.
  Nobody else's key matches yours.
- The kept answer is stored encrypted with the organisation's key: it can hold a run's output, or a token or key that
  is shown once. A retry gets that token again, so a lost answer is not a lost key, and the audit log marks the
  entry `replayed`. An answer over 1 MB is not kept: a retry then answers `409`; read what the first request made by its id.

```bash
key=$(uuidgen)
curl -sS -X POST -H "Authorization: Bearer $DEPLOYMENT_KEY" -H "Idempotency-Key: $key" \
  -H "Content-Type: application/json" -d '{"input": {"question": "…"}}' \
  --retry 3 --retry-all-errors "https://<your AgentCanvas>/api/v1/deployments/dep_1/runs/wait"
```

## Rate limits

A deployment's endpoints (its API, MCP, A2A and AG-UI faces) and webhooks are counted per deployment key, per
webhook and per project ([Server settings](server-settings.md), `AGENTCANVAS_RATE_LIMIT_*`; an organisation may set
its own). The server may also limit each API token (`AGENTCANVAS_API_TOKEN_RATE_PER_MINUTE`, off by default).
Every answer to a counted request says where you stand, the tightest of the limits it was counted against:

| Header | Meaning |
|---|---|
| `RateLimit-Limit` | Requests allowed in the window (a minute) |
| `RateLimit-Remaining` | Requests left in it |
| `RateLimit-Reset` | Seconds until the window ends |

Over a limit the answer is `429` (`rate-limited`) with the same headers and `Retry-After`: wait that many seconds.
A refused request is not counted.

## Versioning and deprecation

The API's version is in its addresses: `/v1`. Within `/v1` changes only add:

- new endpoints, new optional request fields and query parameters, new fields in answers;
- new values of an answer's text fields (a run's `status`, an event's `type`) and new error `type`s;
- new headers, and new event types for [event webhooks](events.md).

Write clients that ignore fields, values and headers they do not know, and match errors on `type`. The generated
[clients](clients.md) do.

**What counts as breaking.** Removing or renaming an endpoint, a field or a parameter; making an optional request
field required; changing a field's type or meaning; changing what a status code means. A breaking change comes only
as `/v2`, served alongside `/v1` for at least one release, and `/v1` keeps working for the whole of a major release
line ([support policy](support-policy.md)).

**Deprecation.** Something that is to go away is first marked `deprecated` in the OpenAPI document (an endpoint, or
a parameter such as `before`) and announced in the changelog; the document says since when (`x-deprecated-since`)
and what replaces it (`x-replaced-by`). The [deprecated](api-reference/deprecated.md) page of the API reference
lists everything marked so in this release. A deprecated endpoint answers with the header
`Deprecation: @<unix time>` ([RFC 9745](https://www.rfc-editor.org/rfc/rfc9745)), and once the day it stops working
is set, with `Sunset: <date>` ([RFC 8594](https://www.rfc-editor.org/rfc/rfc8594)) and the same date as
`x-sunset`.

| Step | When |
|---|---|
| Marked deprecated, with what replaces it | in a minor release, announced in its changelog and upgrade notes |
| The replacement works | from that same release, so you can move before anything stops |
| A stop date (`Sunset`) is set | no earlier than the release after the one that deprecated it |
| It stops working | on its `Sunset` date, and only in a new major release: until then `/v1` keeps it |

To find what you still use, look for the `Deprecation` header in your client's logs, or compare the calls you make
with the [deprecated](api-reference/deprecated.md) page when you upgrade.
