// The generated TypeScript client against scripted answers (a fetch that records each request): the API's
// conventions as the Python client's tests check them against the real API (apps/api/tests/test_client_python.py).
import { createHmac } from "node:crypto";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { AgentCanvasClient, ApiError, SseParser, verifyWebhook, WebhookError, workloadToken, type ServerEvent } from "../src/index.ts";

type Answer = Response | Error;

function scripted(answers: Answer[], options: Partial<ConstructorParameters<typeof AgentCanvasClient>[0]> = {}) {
  const seen: Request[] = [];
  const waits: number[] = [];
  const client = new AgentCanvasClient({
    baseUrl: "https://ac.example/api/",
    token: "act_secret",
    fetch: async (input, init) => {
      seen.push(new Request(input, init));
      const next = answers.shift();
      if (!next) throw new Error("no answer left");
      if (next instanceof Error) throw next;
      return next;
    },
    sleep: async (ms) => void waits.push(ms),
    ...options,
  });
  return { client, seen, waits };
}

const json = (status: number, body: unknown, headers: Record<string, string> = {}) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
const problem = (status: number, code: string, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify({ type: `https://agentcanvas.dev/errors/${code}`, title: code, status, detail: "d" }), {
    status,
    headers: { "content-type": "application/problem+json", ...headers },
  });

describe("requests", () => {
  test("path, query, headers and body are sent as the API reads them", async () => {
    const { client, seen } = scripted([json(200, []), json(200, { id: "wf" })], { orgId: "org_2" });
    await client.listVersions("wf/1", { query: { limit: 5, cursor: null } });
    const url = new URL(seen[0].url);
    expect(url.pathname).toBe("/api/v1/workflows/wf%2F1/versions");
    expect([...url.searchParams]).toEqual([["limit", "5"]]);
    expect(seen[0].headers.get("authorization")).toBe("Bearer act_secret");
    expect(seen[0].headers.get("x-org-id")).toBe("org_2");

    await client.replaceWorkflow("wf", { ir: {} }, { ifMatch: "3" });
    expect(seen[1].method).toBe("PUT");
    expect(seen[1].headers.get("if-match")).toBe("3");
    expect(seen[1].headers.get("content-type")).toBe("application/json");
    expect(await seen[1].json()).toEqual({ ir: {} });
  });

  test("the address's trailing slashes go, in one pass however many there are", () => {
    const slashes = "/".repeat(200_000);
    const started = performance.now();
    expect(new AgentCanvasClient({ baseUrl: `https://ac.example/api${slashes}` }).baseUrl).toBe("https://ac.example/api");
    expect(new AgentCanvasClient({ baseUrl: `https://ac.example/${slashes}x` }).baseUrl).toBe(`https://ac.example/${slashes}x`);
    expect(performance.now() - started).toBeLessThan(1000);
  });

  test("a token can be a function, asked for each request", async () => {
    let n = 0;
    const { client, seen } = scripted([json(200, {}), json(200, {})], { token: () => `acs_${++n}` });
    await client.getWorkflow("a");
    await client.getWorkflow("b");
    expect(seen.map((r) => r.headers.get("authorization"))).toEqual(["Bearer acs_1", "Bearer acs_2"]);
  });

  test("a workload's token is traded once, and again before it ends", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      const subjects: string[] = [];
      let down = false;
      const exchange: typeof fetch = async (_, init) => {
        expect(new Headers(init?.headers).get("authorization")).toBeNull();
        if (down) return problem(400, "invalid");
        subjects.push((JSON.parse(String(init?.body)) as { subject_token: string }).subject_token);
        return json(200, { access_token: `acs_${subjects.length}`, expires_in: 3600 });
      };
      const identity = { service_account_id: "sa_1", subject_token: () => `jwt-${subjects.length + 1}` };
      const token = workloadToken(identity, { baseUrl: "https://ac.example", fetch: exchange });
      expect(await Promise.all([token(), token()])).toEqual(["acs_1", "acs_1"]);
      vi.setSystemTime(Date.now() + 3_400_000);
      expect(await token()).toBe("acs_2");
      expect(subjects).toEqual(["jwt-1", "jwt-2"]);
      down = true;
      vi.setSystemTime(Date.now() + 3_400_000);
      expect(await token()).toBe("acs_2"); // it still works
      vi.setSystemTime(Date.now() + 300_000);
      await expect(token()).rejects.toMatchObject({ status: 400 });
    } finally {
      vi.useRealTimers();
    }
  });

  test("answers that are not JSON", async () => {
    const zip = new Response(new Uint8Array([80, 75, 3, 4]), { headers: { "content-type": "application/zip" } });
    const { client } = scripted([zip, new Response(null, { status: 204 }), new Response(null, { status: 307, headers: { location: "https://trace" } })]);
    const manifest = await client.getManifest("prj");
    expect(manifest).toBeInstanceOf(Blob);
    expect(await client.deleteWorkflow("wf")).toBeNull();
    expect(await client.openTrace("run")).toBe("https://trace");
  });
});

describe("retries", () => {
  test("a rate-limited run is sent again after Retry-After, with the same Idempotency-Key", async () => {
    const { client, seen, waits } = scripted([
      problem(429, "rate-limited", { "retry-after": "2", "ratelimit-remaining": "0" }),
      problem(409, "idempotency-key-in-use", { "retry-after": "1" }),
      json(200, { status: "success" }, { "ratelimit-limit": "60", "ratelimit-remaining": "59", "ratelimit-reset": "30" }),
    ]);
    expect(await client.apiRunWait("dep_1", { input: {} })).toEqual({ status: "success" });
    const keys = new Set(seen.map((r) => r.headers.get("idempotency-key")));
    expect(seen.length).toBe(3);
    expect(keys.size).toBe(1);
    expect([...keys][0]).toMatch(/^[0-9a-f-]{36}$/);
    expect(waits).toEqual([2000, 1000]);
    expect(client.rateLimit).toEqual({ limit: 60, remaining: 59, reset: 30 });
  });

  test("a run whose connection is lost waits for the first request's answer", async () => {
    const inUse = () => problem(409, "idempotency-key-in-use", { "retry-after": "1" });
    const { client, seen, waits } = scripted([
      new TypeError("fetch failed"), // Node.js gave up on an answer that had not started
      ...Array.from({ length: 8 }, inUse), // more looks than there are retries
      json(200, { status: "success" }),
    ]);
    expect(await client.apiRunWait("dep_1", { input: {} })).toEqual({ status: "success" });
    expect(new Set(seen.map((r) => r.headers.get("idempotency-key"))).size).toBe(1);
    expect(waits.slice(1)).toEqual([1000, 1000, 2000, 4000, 5000, 5000, 5000, 5000]);

    const s = scripted(Array.from({ length: 9 }, inUse), { retry: { maxInUseMs: 3000 } });
    await expect(s.client.publish("wf", {})).rejects.toMatchObject({ status: 409, code: "idempotency-key-in-use" });
    expect(s.seen.length).toBe(3); // 1 s, 1 s, and 2 s more would be too long
    const never = scripted([inUse()], { retry: { attempts: 0 } });
    await expect(never.client.publish("wf", {})).rejects.toMatchObject({ status: 409 });
  });

  test("a timeout is the call's own, or the client's stretched for what the server holds", async () => {
    const slow = (ms: number): typeof fetch => (_, init) =>
      new Promise((resolve, reject) => {
        if (init?.signal?.aborted) return reject(init.signal.reason);
        const timer = setTimeout(() => resolve(json(200, { status: "success" })), ms);
        init?.signal?.addEventListener("abort", () => {
          clearTimeout(timer);
          reject(init.signal?.reason);
        });
      });
    const { client } = scripted([], { fetch: slow(60), timeoutMs: 10, retry: { attempts: 0 } });
    expect(await client.apiRunWait("dep_1", { input: {} })).toEqual({ status: "success" }); // held: waited for
    await expect(client.getWorkflow("wf")).rejects.toMatchObject({ name: "TimeoutError" });
    await expect(client.apiRunWait("dep_1", { input: {} }, { timeoutMs: 10 })).rejects.toMatchObject({ name: "TimeoutError" });
    expect(await client.getWorkflow("wf", { timeoutMs: 1000 })).toEqual({ status: "success" });
    const stop = new AbortController();
    const waiting = client.getWorkflow("wf", { timeoutMs: 1000, signal: stop.signal });
    stop.abort();
    await expect(waiting).rejects.toMatchObject({ name: "AbortError" });
  });

  test("the caller's own key is sent", async () => {
    const { client, seen } = scripted([json(200, {})]);
    await client.publish("wf", {}, { idempotencyKey: "mine" });
    expect(seen[0].headers.get("idempotency-key")).toBe("mine");
  });

  test("only what is safe to repeat is sent again", async () => {
    let s = scripted([problem(503, "unavailable")]);
    await expect(s.client.renameProject("prj", { name: "x" })).rejects.toMatchObject({ status: 503, code: "unavailable" });
    expect(s.seen.length).toBe(1);

    s = scripted([problem(503, "unavailable"), new TypeError("fetch failed"), json(200, { id: "wf" })]);
    expect(await s.client.getWorkflow("wf")).toEqual({ id: "wf" });
    expect(s.seen.length).toBe(3);

    s = scripted([new TypeError("fetch failed")]);
    await expect(s.client.renameProject("prj", { name: "x" })).rejects.toThrow("fetch failed");

    // creating something carries an Idempotency-Key, so it is safe too: sent again with the same one
    s = scripted([problem(503, "unavailable"), json(201, { id: "wf" })]);
    expect(await s.client.createWorkflow("prj", { name: "x" })).toEqual({ id: "wf" });
    const keys = s.seen.map((r) => r.headers.get("idempotency-key"));
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBe(keys[0]);
  });

  test("retries stop at their limit and at a Retry-After longer than the longest wait", async () => {
    let s = scripted(Array.from({ length: 3 }, () => problem(429, "rate-limited", { "retry-after": "1" })), {
      retry: { attempts: 2 },
    });
    const error = await s.client.getWorkflow("wf").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).retryAfter).toBe(1);
    expect(s.seen.length).toBe(3);

    s = scripted([problem(429, "rate-limited", { "retry-after": "3600" })]);
    await expect(s.client.getWorkflow("wf")).rejects.toBeInstanceOf(ApiError);
    expect(s.waits).toEqual([]);
  });

  test("an error that is not a problem document is still an ApiError", async () => {
    const html = () => new Response("<html>bad gateway</html>", { status: 502, headers: { "content-type": "text/html" } });
    const { client } = scripted([html(), html(), html(), html()]);
    await expect(client.getWorkflow("wf")).rejects.toMatchObject({ status: 502, detail: expect.stringContaining("bad gateway") });
  });
});

describe("pages", () => {
  test("the iterators follow X-Next-Cursor and next_cursor", async () => {
    const { client, seen } = scripted([
      json(200, [{ id: 1 }, { id: 2 }], { "x-next-cursor": "c2" }),
      json(200, [{ id: 3 }]),
      json(200, { items: [{ id: "a" }], next_cursor: "n" }),
      json(200, { items: [{ id: "b" }], next_cursor: null }),
    ]);
    const versions: unknown[] = [];
    for await (const v of client.iterListVersions("wf", { query: { limit: 2 } })) versions.push(v.id);
    const workflows: unknown[] = [];
    for await (const w of client.iterListWorkflows("prj", { query: { limit: 1 } })) workflows.push(w.id);
    expect(versions).toEqual([1, 2, 3]);
    expect(workflows).toEqual(["a", "b"]);
    expect(seen.map((r) => new URL(r.url).searchParams.get("cursor"))).toEqual([null, "c2", null, "n"]);
  });
});

describe("events", () => {
  test("an event stream is read event by event", async () => {
    const chunks = [': hello\n\nid: 1\ndata: {"type": "RUN_', 'STARTED"}\r\n\r\nevent: note\ndata: one\ndata: two\n\n', 'data: {"type": "RUN_FINISHED"}'];
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        for (const chunk of chunks) c.enqueue(new TextEncoder().encode(chunk));
        c.close();
      },
    });
    const sse = new Response(body, { headers: { "content-type": "text/event-stream", "x-run-id": "run_1" } });
    const { client } = scripted([sse]);
    const stream = await client.apiRunStream("dep", { input: {} });
    const events: ServerEvent[] = [];
    for await (const ev of stream) events.push(ev);
    expect(stream.runId).toBe("run_1");
    expect(events.map((e) => [e.event, e.id])).toEqual([["message", "1"], ["note", "1"], ["message", "1"]]);
    expect(events[0].json()).toEqual({ type: "RUN_STARTED" });
    expect(events[1].data).toBe("one\ntwo");
    expect(events[2].json<{ type: string }>().type).toBe("RUN_FINISHED");
  });

  test("an event is the same whatever pieces it comes in", async () => {
    const text = 'event: note\r\ndata: {"t": "Zoë\u2028x"}\r\n\r\ndata: one\r\ndata: two\r\n\r\nevent: last\rdata: end\r\r';
    const bytes = new TextEncoder().encode(text);
    for (const size of [1, 2, 7, bytes.length]) {
      const body = new ReadableStream<Uint8Array>({
        start(c) {
          for (let i = 0; i < bytes.length; i += size) c.enqueue(bytes.slice(i, i + size));
          c.close();
        },
      });
      const { client } = scripted([new Response(body, { headers: { "content-type": "text/event-stream" } })]);
      const events: ServerEvent[] = [];
      for await (const ev of await client.apiRunStream("dep", { input: {} })) events.push(ev);
      expect(events.map((e) => [e.event, e.data])).toEqual([["note", '{"t": "Zoë\u2028x"}'], ["message", "one\ntwo"], ["last", "end"]]);
    }
  });

  test("a run asked not to stream answers JSON, kept as the result", async () => {
    const { client } = scripted([json(202, { run_id: "run_2", thread_id: "t" })]);
    const stream = await client.startRun("wf", { input: {}, stream: false });
    expect(stream.result).toEqual({ run_id: "run_2", thread_id: "t" });
    const events: ServerEvent[] = [];
    for await (const ev of stream) events.push(ev);
    expect(events).toEqual([]);
  });

  test("the parser follows the event-stream format", () => {
    const p = new SseParser();
    const lines = ["retry: 1500", "data:no-space", "", "", "id: bad\0id", "data: x", ""];
    const events = lines.map((l) => p.feed(l)).filter((e): e is ServerEvent => e !== null);
    expect(events.map((e) => [e.data, e.retry, e.id])).toEqual([["no-space", 1500, null], ["x", 1500, null]]);
  });
});

test("the address and the token come from the environment when not given", () => {
  const env = process.env;
  const saved = { url: env.AGENTCANVAS_URL, token: env.AGENTCANVAS_TOKEN };
  try {
    delete env.AGENTCANVAS_URL;
    expect(() => new AgentCanvasClient({})).toThrow("AGENTCANVAS_URL");
    env.AGENTCANVAS_URL = "https://env.example/api/";
    env.AGENTCANVAS_TOKEN = "acs_from_env";
    const client = new AgentCanvasClient();
    expect([client.baseUrl, client.token]).toEqual(["https://env.example/api", "acs_from_env"]);
  } finally {
    for (const [k, v] of [["AGENTCANVAS_URL", saved.url], ["AGENTCANVAS_TOKEN", saved.token]] as const) {
      if (v === undefined) delete env[k];
      else env[k] = v;
    }
  }
});

describe("verifyWebhook", () => {
  const body = '{"id": "evt_1", "type": "run.failed", "data": {"name": "Zoë"}}';
  const at = 1_800_000_000;
  const sign = (secret: string, stamp: number | string = at, raw = body) =>
    `sha256=${createHmac("sha256", secret).update(`${stamp}.${raw}`).digest("hex")}`;
  const headers = (secret = "whsec_a", stamp: number | string = at) => ({
    "x-agentcanvas-timestamp": String(stamp),
    "x-agentcanvas-signature": sign(secret, stamp),
  });
  const refused = (given: Promise<unknown>) => expect(given).rejects.toBeInstanceOf(WebhookError);

  beforeEach(() => void vi.useFakeTimers({ now: at * 1000, toFake: ["Date"] }));
  afterEach(() => void vi.useRealTimers());

  test("answers what AgentCanvas signed: text or bytes, Headers or Node.js's", async () => {
    const event = { id: "evt_1", type: "run.failed", data: { name: "Zoë" } };
    expect(await verifyWebhook("whsec_a", body, headers())).toEqual(event);
    expect(await verifyWebhook("whsec_a", Buffer.from(body), new Headers(headers()))).toEqual(event);
    expect(await verifyWebhook(["whsec_new", "whsec_a"], body, headers())).toEqual(event); // while the secret changes
    // the value the server's own `sign` gives (apps/api/tests/test_client_python.py has the same)
    expect(sign("whsec_test", at, "{}")).toBe("sha256=482e6337ac5272392d375c6fdc4d52a7e615dc2facedab0ffe155ddfd6a56e66");
  });

  test("refuses another body, secret or time, and a request without a signature", async () => {
    await refused(verifyWebhook("whsec_a", `${body} `, headers()));
    await refused(verifyWebhook("whsec_b", body, headers()));
    await refused(verifyWebhook("whsec_a", body, { ...headers(), "x-agentcanvas-timestamp": String(at + 1) }));
    await refused(verifyWebhook("whsec_a", body, {}));
    await refused(verifyWebhook("whsec_a", body, { ...headers(), "X-AgentCanvas-Signature": "sha256=00" }));
    for (const stamp of ["", "-1", "1e9", "٣", "NaN", "9".repeat(5000)]) {
      await refused(verifyWebhook("whsec_a", body, headers("whsec_a", stamp)));
    }
  });

  test("has a time limit, both ways", async () => {
    for (const off of [-300, 300]) await verifyWebhook("whsec_a", body, headers("whsec_a", at + off));
    for (const off of [-301, 301]) await refused(verifyWebhook("whsec_a", body, headers("whsec_a", at + off)));
    await verifyWebhook("whsec_a", body, headers("whsec_a", at - 500), { tolerance: 600 });
  });

  test("a mistake of the receiver's own is not a refusal", async () => {
    for (const secret of [undefined, "", [], ["whsec_a", ""]]) {
      await expect(verifyWebhook(secret, body, headers(""))).rejects.toBeInstanceOf(TypeError);
    }
    const parsed = JSON.parse(body) as string;
    await expect(verifyWebhook("whsec_a", parsed, headers())).rejects.toBeInstanceOf(TypeError);
  });
});
