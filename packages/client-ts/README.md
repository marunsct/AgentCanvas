# @agentcanvas/client (TypeScript)

A TypeScript client for the AgentCanvas API: one method per endpoint, with the types of every request and answer
body. It is generated from `packages/ir-schema/openapi.json` by `apps/api/scripts/gen_clients.py` (`make clients`,
which `make schema` runs), so each release's client matches that release's API. It has no dependencies: it needs
`fetch`, `crypto.randomUUID` and web streams (Node.js 22+, Deno, Bun, browsers).

Not on npm: build the package from a checkout of the commit your server was built from (Settings › You › About shows
it), and install the file.
It holds JavaScript modules and their type declarations, so plain Node.js, bundlers and `tsc` all take it.

```bash
git clone https://github.com/marunsct/AgentCanvas.git agentcanvas && git -C agentcanvas checkout <commit>
cd agentcanvas/packages/client-ts && npm install && npm pack      # writes agentcanvas-client-<version>.tgz
cd your-project && npm install /path/to/agentcanvas-client-<version>.tgz
```

## Use

```ts
import { AgentCanvasClient, ApiError } from "@agentcanvas/client";

const api = new AgentCanvasClient({ baseUrl: "https://agentcanvas.example.com/api", token: "act_…" });
const wf = await api.getWorkflow("wf_1");
for await (const version of api.iterListVersions(wf.id, { query: { limit: 50 } })) {
  console.log(version.semver, version.message);
}
```

- **Address and credentials.** `baseUrl` and `token` default to `AGENTCANVAS_URL` and `AGENTCANVAS_TOKEN` where
  there is a `process.env`. `token` can be a function, asked before each request (a token that renews). `orgId`
  sends `X-Org-Id`.
- **Names.** A method is named after its endpoint's function on the server, in camelCase: `getWorkflow`,
  `publish`, `apiRunWait`. Path parameters are arguments, the body comes next, and the last argument holds the
  `query`, header parameters (`ifMatch`), `idempotencyKey`, `headers` and an AbortSignal (`signal`).
- **Types.** Every body type is exported (`import type { WorkflowOut } from "@agentcanvas/client"`).

## What it does for you

- **Retries**: a `429` after its `Retry-After`, a `409` `idempotency-key-in-use`; a `502`, `503`, `504` or a
  network failure only for a GET, PUT or DELETE or a request with an `Idempotency-Key`. `retry: { attempts,
  backoffMs, maxBackoffMs, maxWaitMs, maxInUseMs }` changes it. A retry that finds the first request still being done
  waits for that one's answer.
- **Timeouts**: none unless you set `timeoutMs`, for the client (stretched for calls the server holds while it
  works, such as `apiRunWait` and `publish`) or on a call (taken as given).
- **Idempotency keys**: every request that creates, starts or releases something sends one (yours or a new UUID), the
  same on each retry.
- **Rate limits**: `api.rateLimit` is the last answer's `RateLimit-*` headers.
- **Errors**: an error answer throws `ApiError` (`status`, `code`, `title`, `detail`, `errors`, `retryAfter`,
  `problem`).
- **Pages**: each list that pages has an `iter…` method, an async generator over every item.
- **Events**: streaming endpoints answer an `EventStream`, an async iterable of server-sent events:

  ```ts
  const stream = await api.apiRunStream("dep_1", { input: { question: "…" } });
  for await (const event of stream) console.log(event.json());
  ```

  A run asked not to stream answers JSON instead, in `stream.result`.
- **Webhooks and callbacks**: `verifyWebhook(secret, body, headers)` answers a delivery's JSON once its signature and
  its time are checked, and throws `WebhookError` otherwise:

  ```ts
  const event = await verifyWebhook(process.env.AGENTCANVAS_WEBHOOK_SECRET, await request.text(), request.headers);
  ```

  `body` is the request's body as it arrived (`express.raw`, not `express.json`). A delivery can come twice: keep the
  `id`s you have seen.
- **Anything else**: `api.request("GET", "/v1/…", { query })` and `api.stream(...)` call any route.

## Working on it

`src/client.ts`, `src/schema.ts` and `package.json` are generated: change the API (or
`apps/api/scripts/gen_clients.py`) and run `make clients`. `src/runtime.ts`, `src/identity.ts`, `src/webhooks.ts`
and `src/index.ts` are written by hand. `npm run build` (`tsc -p tsconfig.build.json`) writes `dist/`, which `npm pack` runs first;
`test/package.test.ts` packs it and installs it in a plain Node.js project.
The checks use the web app's TypeScript and Vitest (`cd apps/web && pnpm install` first):

```bash
cd apps/web && pnpm exec tsc -p ../../packages/client-ts && pnpm exec vitest run --root ../../packages/client-ts
```

## Publishing

The package is `private`, so `npm publish` refuses it until the owner decides to publish. Then: take the `private`
line out of `ts_files` in `apps/api/scripts/gen_clients.py` and run `make clients`; from the release's checkout run
`npm install && npm publish --access public` here, signed in to npm as the owner of the `@agentcanvas` scope. The
package states no licence yet: that is the owner's to add first.
