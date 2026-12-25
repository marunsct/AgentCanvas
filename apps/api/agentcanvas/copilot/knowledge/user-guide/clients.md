# Client libraries

AgentCanvas comes with a Python and a TypeScript client for its [API](api.md). Both are generated from the server's
OpenAPI document for each release, so a client has one method for every endpoint of the release it comes with, and
the types of every body. They follow the [API conventions](api.md) for you: the token, safe retries with an
`Idempotency-Key`, `Retry-After`, the rate-limit headers, problem documents as errors, page by page lists and
server-sent events. The [command line](cli.md) is built on the Python client.

| Client | Where | Needs |
|---|---|---|
| Python, `agentcanvas_client` | `packages/client-python` | Python 3.11 or later and httpx |
| TypeScript, `@agentcanvas/client` | `packages/client-ts` | `fetch`, `crypto.randomUUID` and web streams: Node.js 22 or later, Deno, Bun or a browser. No dependencies |

Every endpoint, with its client method, is in the [API reference](api-reference/index.md). The
[cookbook](cookbook.md) has whole tasks: calling a workflow from your app, streaming, webhooks, CI.

## Install

The clients are not on PyPI or npm. Install them from the commit your server was built from, so the client and the
server match: **Settings › You › About** shows it. If it shows none, take the commit you deployed.

### From a commit

This works today. `<commit>` is the commit's full id.

Python:

```bash
pip install "agentcanvas-client @ git+https://github.com/marunsct/AgentCanvas.git@<commit>#subdirectory=packages/client-python"
```

TypeScript: build the package once, then install the file it makes in your project (keep the file with the project,
or in your own registry):

```bash
git clone https://github.com/marunsct/AgentCanvas.git agentcanvas
git -C agentcanvas checkout <commit>
cd agentcanvas/packages/client-ts && npm install && npm pack      # writes agentcanvas-client-<version>.tgz
cd /path/to/your-project && npm install /path/to/agentcanvas-client-<version>.tgz
```

The file holds JavaScript modules and their type declarations, so plain Node.js, bundlers and `tsc` all take it.

### From a release

These need something that does not exist until the project's owner makes it:

- **The release's files**: the GitHub release of `v1.2.3` holds each client, ready to install: for Python,
  `pip install ./agentcanvas_client-1.2.3-py3-none-any.whl`; for TypeScript,
  `npm install ./agentcanvas-client-1.2.3.tgz`. [Check them](releases.md#verify-a-release-before-you-install-it)
  first.
- **A release tag** (`v1.2.3`): once your server's release has one, write it in place of `<commit>` above.
- **PyPI and npm**: once the packages are published there, `pip install agentcanvas-client==<version>` and
  `npm install @agentcanvas/client@<version>`. Until then nothing under these names comes
  from this project: do not install them.

## Which token

| You call | Send |
|---|---|
| A published workflow (`/v1/deployments/{id}/runs…`, its MCP, A2A and AG-UI faces) | The deployment's key ([Deployment keys](publish.md#deployment-keys)) |
| Anything else, as yourself | A personal API token, `act_…` (**Settings › You › API tokens**) |
| Anything else, from a service or CI | A service account's token, `acs_…`, or a one-hour one traded for the job's own identity token ([below](#in-ci-without-a-stored-secret)) |

A token never acts beyond the role and the limits it was made with ([API tokens](accounts.md#api-tokens)). Both
clients read `AGENTCANVAS_URL` and `AGENTCANVAS_TOKEN` when you pass no address or token. Through the web server
the API's address ends in `/api` (`https://agentcanvas.example.com/api`).

## Python

```python
from agentcanvas_client import ApiError, Client

with Client("https://agentcanvas.example.com/api", token="act_…") as api:
    me = api.me()
    for project in api.iter_list_projects(limit=100):          # every page
        print(project["id"], project["name"])
    try:
        api.get_workflow("wf_does_not_exist")
    except ApiError as e:
        print(e.status, e.code, e.detail)                       # 404 not-found …
```

- A method is named after its endpoint on the server (`get_workflow`, `publish`, `api_run_wait`); the
  [API reference](api-reference/index.md) names it under each endpoint. Path parameters come first, in the order
  of the address, then the body; query and header parameters are keywords (`limit=`, `if_match=`).
- Bodies are plain dicts, typed as TypedDicts in `agentcanvas_client.models` (`models.WorkflowOut`): your editor
  completes them, and fields a later server adds arrive in the dict too.
- `org_id="org_…"` acts in another of your organisations.

`AsyncClient` has the same methods as coroutines, and `iter_…` methods are async iterators:

```python
import asyncio
from agentcanvas_client import AsyncClient

async def main() -> None:
    async with AsyncClient("https://agentcanvas.example.com/api", token="act_…") as api:
        async for thread in api.iter_list_threads(workflow_id="wf_1", limit=100):
            print(thread["id"], thread["status"], thread["cost_usd"])

asyncio.run(main())
```

## TypeScript

```ts
import { AgentCanvasClient, ApiError } from "@agentcanvas/client";

const api = new AgentCanvasClient({
  baseUrl: "https://agentcanvas.example.com/api",
  token: process.env.AGENTCANVAS_TOKEN,        // or a function that answers a fresh token for each request
});

const wf = await api.getWorkflow("wf_1");
for await (const version of api.iterListVersions(wf.id, { query: { limit: 50 } })) {
  console.log(version.semver, version.message);
}
try {
  await api.getWorkflow("wf_does_not_exist");
} catch (e) {
  if (e instanceof ApiError) console.log(e.status, e.code, e.detail);   // 404 not-found …
}
```

Methods are the Python names in camelCase (`getWorkflow`, `apiRunWait`). Path parameters are arguments, the body
comes next, and the last argument holds `query`, header parameters (`ifMatch`), `idempotencyKey`, `headers` and an
AbortSignal (`signal`). Every body type is exported: `import type { WorkflowOut } from "@agentcanvas/client"`.

In a browser, never put a deployment key or an API token in the page's code: call AgentCanvas from your server, or
[share the workflow as an app or a chat widget](publish.md#share-as-an-app-or-a-chat-widget) instead.

## What the clients do for you

| | Python | TypeScript |
|---|---|---|
| **Retries.** A `429` after its `Retry-After` and a `409` `idempotency-key-in-use`, always. A `502`, `503`, `504` or a lost connection only when a retry is safe: a GET, PUT or DELETE, or a request with an `Idempotency-Key` (Python also sends again any request whose connection never reached the server) | `retry=Retry(attempts=3, backoff=0.5, max_backoff=8, max_wait=60)`; `Retry(attempts=0)`: never | `retry: { attempts, backoffMs, maxBackoffMs, maxWaitMs }` |
| **Timeouts.** An answer is waited for longer where the server works before it answers: a run waited for (`runs/wait`), test cases, a publish, a manifest applied ([below](#long-calls)) | 30 seconds otherwise: `Client(timeout=60)`; `timeout=` on any call | no limit unless you set one: `timeoutMs` for the client or on any call |
| **Idempotency keys.** Every request that creates, starts or releases something sends one, the same on each retry, so the server does it once ([Retries](api.md#retries)) | yours with `idempotency_key="…"`, or a new UUID | `idempotencyKey`, or a new UUID |
| **Rate limits.** The last answer's `RateLimit-*` headers | `api.rate_limit` | `api.rateLimit` |
| **Errors.** An error answer raises with its [problem document](api.md#errors) | `ApiError`: `status`, `code`, `title`, `detail`, `errors`, `retry_after`, `problem` | `ApiError`: `status`, `code`, `type`, `title`, `detail`, `errors`, `retryAfter`, `problem` |
| **Pages.** Each list that pages has a method that reads every page ([Pages](api.md#pages)) | `iter_list_…` | `iterList…`, an async generator |
| **Events.** Streaming endpoints answer an event stream; each event has `event`, `data`, `id` and `json()` | `with api.api_run_stream(…) as stream: for event in stream` | `for await (const event of await api.apiRunStream(…))` |
| **Webhooks.** An [event webhook](events.md) or a [run's callback](publish.md#be-called-back-when-a-run-ends): its JSON, once the signature and the time are checked | `verify_webhook(secret, body, headers)`; `WebhookError` | `await verifyWebhook(secret, body, headers)`; `WebhookError` |
| **Anything else.** Any route, with the same credentials, retries and errors | `api.request("GET", "/v1/…", query={…})`, `api.stream(…)` | `api.request("GET", "/v1/…", { query })`, `api.stream(…)` |

### Long calls

Some calls answer only once the work is done: `api_run_wait` within 5 minutes, `run_test_cases` and `publish` after
every test case has run. The clients know which calls these are and wait as long as the server may take (each
method's documentation says how long). `timeout=` (`timeoutMs` in TypeScript) on a call replaces that, for each try:

```python
result = api.api_run_wait("dep_…", {"input": {"question": "…"}}, timeout=60)
```

When the answer to a request with an `Idempotency-Key` is lost (the timeout passed, or the connection dropped), the
client sends it again and waits for the first request's answer: the work is done once, and you get its result. It
waits up to 11 minutes, or as long as the call may take; `Retry(max_in_use=…)` (`maxInUseMs`) changes that, and
`Retry(attempts=0)` (`attempts: 0`) never sends anything again.

Node.js closes a request whose answer has not started after 5 minutes. A publish still gives you its result, as
above. For test cases that take longer, start an experiment instead, or pass a `fetch` with a longer limit.

A stream also says which run it is: `stream.run_id` and `stream.thread_id` in Python, `stream.runId` and
`stream.threadId` in TypeScript (from the `x-run-id` and `x-thread-id` headers).

## In CI, without a stored secret

A job that has its own identity token (GitHub Actions' OIDC token, a Kubernetes service account's projected token)
trades it at `POST /v1/auth/token-exchange` for a one-hour token of a service account that trusts it
([Service accounts](accounts.md#service-accounts)). Nothing secret is stored in the CI system.

```python
import os
from agentcanvas_client import Client

api = Client.from_workload_identity(
    "https://agentcanvas.example.com/api",
    service_account_id="sa_…",
    subject_token=os.environ["ID_TOKEN"],   # the job's identity token, or a function that answers a current one
    scopes=["deployment.publish"],          # optional: narrower than the account's own
)
```

```ts
import { AgentCanvasClient, workloadToken } from "@agentcanvas/client";

const baseUrl = "https://agentcanvas.example.com/api";
const token = workloadToken({ service_account_id: "sa_…", subject_token: process.env.ID_TOKEN! }, { baseUrl });
const api = new AgentCanvasClient({ baseUrl, token });
```

Both clients trade again before the hour ends. Identity tokens end too (GitHub's after a few minutes), so a process
that works for longer than an hour gives `subject_token` as a function that answers a current one, for example by
reading the file Kubernetes keeps fresh:

```python
subject_token=lambda: open("/var/run/secrets/agentcanvas/token").read().strip()
```

The server trades an identity token once: two clients in one job share one client (or its token), or each asks the
platform for an identity token of its own.

Any other token that is renewed works the same way: `token` may be a function, asked before each request.

The [command line](cli.md#in-ci-without-a-stored-secret) and the [GitHub Action](ci.md#github-actions) do this by
themselves.

## Versions

A client's version is the release it was generated from (`agentcanvas_client.__version__`, `VERSION` in
TypeScript). Within `/v1` the API only adds ([Versioning and deprecation](api.md#versioning-and-deprecation)), so
a client keeps working with later servers; it just does not have their new endpoints as methods (call them with
`request`). Methods of deprecated endpoints say so in their documentation.
