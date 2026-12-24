# agentcanvas-client (Python)

A Python client for the AgentCanvas API: one method per endpoint, with the types of every request and answer body.
It is generated from `packages/ir-schema/openapi.json` by `apps/api/scripts/gen_clients.py` (`make clients`, which
`make schema` runs), so each release's client matches that release's API. It needs Python 3.11+ and httpx.

Not on PyPI: install it from the commit your server was built from (Settings › You › About shows it), or from a release
tag once that release has one.

```bash
pip install "agentcanvas-client @ git+https://github.com/marunsct/AgentCanvas.git@<commit>#subdirectory=packages/client-python"
pip install ./packages/client-python        # the same, from a checkout
```

## Use

```python
from agentcanvas_client import ApiError, Client

with Client("https://agentcanvas.example.com/api", token="act_…") as api:
    wf = api.get_workflow("wf_1")
    for version in api.iter_list_versions(wf["id"], limit=50):
        print(version["semver"], version["message"])
```

- **Address and credentials.** `base_url` and `token` default to `AGENTCANVAS_URL` and `AGENTCANVAS_TOKEN`. Through
  the web server the API is under `/api` (`https://host/api`); a server reached directly answers at the root. The
  token is a personal API token (`act_…`), a service account's (`acs_…`), a deployment key (for the deployment
  endpoints) or the identity provider's access token. `org_id=` sends `X-Org-Id`.
- **Names.** A method is named after its endpoint's function on the server: `get_workflow`, `publish`,
  `api_run_wait`, `list_versions`. Path parameters are arguments, the body comes next, query and header parameters
  are keywords (`if_match=`, `limit=`). Each method's docstring names its endpoint.
- **Types.** Bodies are plain dicts, typed as TypedDicts in `agentcanvas_client.models` (`models.WorkflowOut`).
  Fields the server adds later arrive in the dict too.
- **Async.** `AsyncClient` has the same methods as coroutines: `async with AsyncClient(...) as api`.

## What it does for you

- **Retries.** A request that was not done is sent again: a `429` after its `Retry-After`, a `409`
  `idempotency-key-in-use`, a connection that never reached the server. A `502`, `503`, `504` or a connection lost
  after sending is sent again only when that is safe: a GET, PUT or DELETE, or a request with an `Idempotency-Key`.
  `Retry(attempts=3, backoff=0.5, max_backoff=8, max_wait=60)` changes it (`retry=Retry(attempts=0)`: never); a
  `Retry-After` longer than `max_wait` raises at once.
- **Timeouts.** `Client(timeout=30)` is how long an answer is waited for; calls the server holds while it works
  (`api_run_wait`, `run_test_cases`, `publish`, `apply_manifest`…) are waited for as long as they may take, and
  `timeout=` on any call replaces both. A retry that finds the first request still being done waits for that one's
  answer (`Retry(max_in_use=…)`).
- **Idempotency keys.** Every request that creates, starts or releases something (`create_project`, `api_run_wait`,
  `publish`, `promote`, `rollback`, `send_event`, `apply_manifest`…) sends an `Idempotency-Key`: yours
  (`idempotency_key="…"`) or a new UUID, and the same one on each retry, so the server does it once.
- **Rate limits.** `api.rate_limit` is the last answer's `RateLimit-Limit`, `-Remaining` and `-Reset`.
- **Errors.** An error answer raises `ApiError`: `status`, `code` (`not-found`, `idempotency-key-reused`…), `title`,
  `detail`, `errors` (a 422's fields), `retry_after`, and the whole `problem` document.
- **Pages.** Each list that pages has an `iter_…` method that reads every page, `limit` items at a time (by
  `X-Next-Cursor` for lists that answer an array, by `next_cursor` for the others).
- **Events.** Streaming endpoints (`api_run_stream`, `start_run`, `run_events`, …) answer an `EventStream`:

  ```python
  with api.api_run_stream("dep_1", {"input": {"question": "…"}}) as stream:
      for event in stream:
          print(event.json()["type"])
  ```

  A run asked not to stream (`"stream": False`) answers JSON instead, in `stream.result`.
- **Webhooks and callbacks.** `verify_webhook(secret, body, headers)` answers a delivery's JSON once its signature and
  its time are checked, and raises `WebhookError` otherwise:

  ```python
  from agentcanvas_client import WebhookError, verify_webhook

  event = verify_webhook(os.environ["AGENTCANVAS_WEBHOOK_SECRET"], request.body, request.headers)
  ```

  `body` is the request's body as it arrived. A delivery can come twice: keep the `id`s you have seen.
- **Anything else.** `api.request("GET", "/v1/…", query={...})` and `api.stream(...)` call any route with the same
  credentials, retries and errors.

## In CI, without a stored secret

A job with its own identity token (GitHub Actions' OIDC token, a Kubernetes service account's) trades it for a
one-hour token of a service account that trusts it:

```python
api = Client.from_workload_identity(
    "https://agentcanvas.example.com/api", service_account_id="sa_…", subject_token=os.environ["ID_TOKEN"]
)
```

## Working on it

`_sync.py`, `_async.py`, `models.py`, `_version.py` and `pyproject.toml` are generated: change the API (or
`apps/api/scripts/gen_clients.py`) and run `make clients`. `_runtime.py` and `client.py` are written by hand.
`apps/api/tests/test_client_python.py` runs the client against the API in process;
`apps/api/tests/test_generated_clients.py` fails when the committed files are not what the generator writes.
`make lint` type-checks it (pyright, strict).
