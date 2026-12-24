# API reference

Everything the web app does goes through the same HTTP API, and you can call it too: from scripts, CI, or your own
application. This page covers what every call has in common. The endpoints for running a published workflow are in
[Publish and integrate](publish.md#call-a-deployment), API tokens in
[Organisations, roles and policies](accounts.md#api-tokens).

## The full reference

The API is described by an OpenAPI 3.1 document, the reference of every endpoint, its parameters, its answers and
its errors. Get the one of the server you call, so it matches its release:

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

The repository has a Python and a TypeScript client, generated from that document for each release: one method per
endpoint, with the types of every body. They follow the conventions on this page for you: the token, retries with
one `Idempotency-Key` per request, `Retry-After`, the `RateLimit-*` headers, problem documents as errors, page
iterators and server-sent events.

| Client | Where | Needs |
|---|---|---|
| Python, `agentcanvas_client` | `packages/client-python` | Python 3.11+ and httpx |
| TypeScript, `@agentcanvas/client` | `packages/client-ts` | `fetch`: Node.js 22.18+, Deno, Bun or a browser |

They are not on PyPI or npm yet: install from a checkout of the release you run
(`pip install ./packages/client-python`), or copy the package into your project.

For pipelines and terminals there is also a [command line](cli.md), `agentcanvas`, on the Python client.

```python
from agentcanvas_client import ApiError, Client

with Client("https://<your AgentCanvas>/api", token="act_…") as api:  # or AGENTCANVAS_URL, AGENTCANVAS_TOKEN
    for version in api.iter_list_versions("wf_1", limit=50):  # every page
        print(version["semver"], version["message"])
    try:
        result = api.api_run_wait("dep_1", {"input": {"question": "…"}})  # retried safely, with one key
    except ApiError as e:
        print(e.status, e.code, e.detail)  # the problem document
```

```ts
import { AgentCanvasClient } from "@agentcanvas/client";

const api = new AgentCanvasClient({ baseUrl: "https://<your AgentCanvas>/api", token: process.env.AGENTCANVAS_TOKEN });
const stream = await api.apiRunStream("dep_1", { input: { question: "…" } });
for await (const event of stream) console.log(event.json());
```

In CI, a job with its own identity token (GitHub Actions, a Kubernetes service account) needs no stored secret:
`Client.from_workload_identity(service_account_id="sa_…", subject_token=…)` trades it for a one-hour service-account
token ([Service accounts](accounts.md#service-accounts)). Each package's README has the rest.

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
| `/errors/unavailable` | 503 | Something the call needs is not available right now: try again later |
| `/errors/internal` | 500 | A bug on the server: quote `request_id` |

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

Follow `Link` as it is, or send `X-Next-Cursor` as `cursor`. Some of these lists answer every item when you send no
`limit` (an organisation's members, a workflow's test cases), as before. The older page parameters (`before`,
`offset`) still work; the OpenAPI document marks them deprecated, and `cursor` wins when both are sent.

```bash
url="https://<your AgentCanvas>/api/v1/projects/prj_1/events?limit=200"
while [ -n "$url" ]; do
  curl -sS -D headers.txt -H "Authorization: Bearer act_…" "$url" | jq -c '.[]'
  url=$(grep -i '^link:' headers.txt | sed -E 's/.*<([^>]*)>; rel="next".*/\1/' | tr -d '\r')
done
```

## Retries

A call that starts or releases something can be retried safely: send an `Idempotency-Key` header, any unique value
of up to 255 printable characters (a UUID). The server does the request once; a retry with the same key and the
same request (method, address and body) answers the first answer again, with the header
`Idempotency-Replayed: true`. Answers are kept for 24 hours.

| Endpoint | |
|---|---|
| `POST /v1/deployments/{dep_id}/runs`, `.../runs/wait`, `.../threads/{thread_id}/resume` | Start or resume a run of a deployment (not `.../runs/stream`: a stream cannot be answered twice) |
| `POST /v1/hooks/{trigger_id}` and `/v1/hooks/{trigger_id}/{token}` | A webhook delivery (its signature is checked first, every time) |
| `POST /v1/projects/{project_id}/events` | Send an event |
| `POST /v1/workflows/{wf_id}/publish`, `.../promote`, `POST /v1/deployments/{dep_id}/rollback` | Release a version |
| `POST /v1/deployments/{dep_id}/scores/backfill` | Queue a deployment's past runs to be scored by its online evaluators |

- The same key with another request answers `422` (`idempotency-key-reused`): use a new key for a new request.
- While the first request is still being done, a retry answers `409` (`idempotency-key-in-use`) with
  `Retry-After: 1`.
- An answer that is not a success (a `4xx` or `5xx`) is not kept: nothing was done, so a retry runs again.
- Keys belong to the caller: a person or service account, a deployment's key holders (or one person signed in to
  it), a webhook. Nobody else's key matches yours.
- The kept answer is stored encrypted with the organisation's key (it can hold a run's output, or a new deployment
  key). An answer over 1 MB is not kept: a retry then answers `409`; read what the first request made by its id.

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

## Versioning

The API's version is in its addresses: `/v1`. Within `/v1` changes only add: new endpoints, new optional request
fields, new fields in answers, new error `type`s, new headers. Write clients that ignore fields and headers they do
not know, and match errors on `type`.

**Deprecation.** Something that is to go away is first marked `deprecated` in the OpenAPI document (an endpoint, or
a parameter such as `before`) and announced in the changelog; the document says since when (`x-deprecated-since`)
and what replaces it (`x-replaced-by`). A deprecated endpoint answers with the header `Deprecation: @<unix time>`
([RFC 9745](https://www.rfc-editor.org/rfc/rfc9745)), and once the day it stops working is set, with
`Sunset: <date>` ([RFC 8594](https://www.rfc-editor.org/rfc/rfc8594)) and the same date as `x-sunset`. It keeps
working until then, and at least until the release after the one that deprecated it.

**Breaking changes.** A change that cannot be made by adding would come as `/v2`, served alongside `/v1` for at
least one release (see the [support policy](support-policy.md)).
