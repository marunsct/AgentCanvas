/**
 * The connection under the generated operations (hand-written; client.ts and schema.ts are generated).
 *
 * The API's conventions (docs/user-guide/api.md), done here once for every operation:
 * - credentials: `Authorization: Bearer <token>` (a personal token act_…, a service account's acs_…, a deployment
 *   key, or the identity provider's access token), and `X-Org-Id` when the client is made for one organisation;
 * - retries: a request that was not done is sent again (a 429 after its `Retry-After`, a 409
 *   `idempotency-key-in-use`); a 502, 503 or 504, or a network failure, only when that is safe (GET, PUT, DELETE, or
 *   a request with an `Idempotency-Key`);
 * - idempotency keys: every request that creates, starts or releases something carries one (the caller's or a new
 *   UUID), the same on each retry, so the server does it once;
 * - keys in use: a retry that finds the first request still being done waits for that one's answer (as long as the
 *   operation may take, at least 11 minutes; `retry.maxInUseMs` changes it);
 * - timeouts: none unless asked for (`timeoutMs`, the client's or the call's). The client's is stretched for an
 *   operation the server holds while it works (a run waited for, test cases, a publish); the call's is taken as given.
 *   It covers the wait for the answer to start, never a stream's events. Node.js itself gives up on an answer that has
 *   not started after 5 minutes: a keyed request then waits for its first answer as above;
 * - rate limits: `client.rateLimit` is the last answer's `RateLimit-*` headers;
 * - errors: an error answer is an RFC 9457 problem document, thrown as `ApiError`;
 * - pages: `iter…` methods walk a list by `X-Next-Cursor` or `next_cursor`;
 * - events: streaming routes answer an `EventStream` of server-sent events.
 *
 * It uses only `fetch`, `crypto.randomUUID` and web streams: Node.js 22.18+, Deno, Bun and browsers.
 */

export interface Problem {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  errors?: unknown[];
  request_id?: string | null;
  [key: string]: unknown;
}

export interface RateLimit {
  limit: number | null;
  remaining: number | null;
  /** seconds until the window ends */
  reset: number | null;
}

export interface RetryOptions {
  /** retries after the first try (0: never) */
  attempts: number;
  /** the first wait without a Retry-After, in milliseconds; doubled each time, with jitter */
  backoffMs: number;
  maxBackoffMs: number;
  /** the longest Retry-After waited for, in milliseconds; a longer one throws the error instead */
  maxWaitMs: number;
  /** how long a retry waits for the first request with its Idempotency-Key, in milliseconds; the 409 is thrown after
   * that (default: as long as the operation may take, at least 11 minutes) */
  maxInUseMs?: number;
}

export interface ClientOptions {
  /** the API's address, e.g. https://agentcanvas.example.com/api (default: AGENTCANVAS_URL) */
  baseUrl?: string;
  /** a token, or a function that answers one for each request (default: AGENTCANVAS_TOKEN) */
  token?: string | (() => string | Promise<string>);
  /** the organisation to act in (`X-Org-Id`) */
  orgId?: string;
  retry?: Partial<RetryOptions>;
  /** how long to wait for an answer to start, in milliseconds (default: no limit); longer for an operation the server
   * holds while it works */
  timeoutMs?: number;
  /** headers sent with every request */
  headers?: Record<string, string>;
  /** a fetch to use instead of the global one (a proxy, tests) */
  fetch?: typeof fetch;
  /** waits between retries (tests replace it) */
  sleep?: (ms: number) => Promise<void>;
}

/** What every operation takes last. */
export interface CallOptions {
  headers?: Record<string, string>;
  signal?: AbortSignal;
  /** how long one try of this call waits for its answer to start, in milliseconds */
  timeoutMs?: number;
}

/** The options of an operation that takes an `Idempotency-Key` (made for you when left out). */
export interface KeyedOptions extends CallOptions {
  idempotencyKey?: string;
}

type Scalar = string | number | boolean | null | undefined;

interface Spec {
  path?: Record<string, Scalar>;
  query?: Record<string, Scalar | Scalar[]>;
  headers?: Record<string, Scalar>;
  body?: unknown;
  bodyKind?: "json" | "multipart" | "form";
  keyed?: boolean;
  idempotencyKey?: string;
  signal?: AbortSignal;
  timeoutMs?: number;
  /** how long the server may hold the request while it works */
  holdMs?: number;
}

export class ApiError extends Error {
  readonly status: number;
  readonly problem: Problem;
  readonly type: string;
  readonly title: string;
  readonly detail: string;
  readonly errors: unknown[];
  readonly headers: Headers;
  readonly rateLimit: RateLimit | null;
  /** seconds to wait before trying again, from `Retry-After` */
  readonly retryAfter: number | null;

  constructor(status: number, problem: Problem, headers: Headers = new Headers()) {
    const title = problem.title ?? "error";
    super(problem.detail ? `${status} ${title}: ${problem.detail}` : `${status} ${title}`);
    this.name = "ApiError";
    this.status = status;
    this.problem = problem;
    this.type = problem.type ?? "about:blank";
    this.title = problem.title ?? "";
    this.detail = problem.detail ?? "";
    this.errors = problem.errors ?? [];
    this.headers = headers;
    this.rateLimit = rateLimitOf(headers);
    this.retryAfter = retryAfter(headers);
  }

  /** The last part of the problem's type: `not-found`, `idempotency-key-reused`, … */
  get code(): string {
    return withoutTrailingSlashes(this.type).split("/").pop() ?? "";
  }

  static async from(response: Response): Promise<ApiError> {
    const text = await response.text();
    let problem: Problem;
    try {
      const parsed: unknown = JSON.parse(text);
      problem = parsed && typeof parsed === "object" && !Array.isArray(parsed) ? (parsed as Problem) : { detail: text };
    } catch {
      problem = { title: response.statusText, detail: text.slice(0, 500) };
    }
    return new ApiError(response.status, problem, response.headers);
  }
}

/** One server-sent event. A run's events carry JSON: `event.json()`. */
export interface ServerEvent {
  event: string;
  data: string;
  id: string | null;
  retry: number | null;
  json<T = unknown>(): T;
}

/** A streaming route's answer: `for await (const event of stream)`. A run route asked not to stream answers JSON
 * instead: it is in `result`, and there are no events. */
export class EventStream implements AsyncIterable<ServerEvent> {
  readonly response: Response;
  readonly result: unknown;

  constructor(response: Response, result: unknown = undefined) {
    this.response = response;
    this.result = result;
  }

  get runId(): string | null {
    return this.response.headers.get("x-run-id");
  }

  get threadId(): string | null {
    return this.response.headers.get("x-thread-id");
  }

  async *[Symbol.asyncIterator](): AsyncIterator<ServerEvent> {
    if (!this.response.body || this.result !== undefined) return;
    const parser = new SseParser();
    const reader = this.response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += value;
        const lines = buffer.split(/\r\n|\r(?!$)|\n/); // a \r at the end may be half of a \r\n
        buffer = lines.pop() ?? "";
        for (const line of lines) {
          const ev = parser.feed(line);
          if (ev) yield ev;
        }
      }
      for (const line of [buffer.replace(/\r$/, ""), ""]) {
        const ev = parser.feed(line);
        if (ev) yield ev;
      }
    } finally {
      await reader.cancel().catch(() => undefined);
    }
  }

  /** Stop reading (closes the connection). */
  async close(): Promise<void> {
    await this.response.body?.cancel().catch(() => undefined);
  }
}

/** The event-stream format (WHATWG HTML, server-sent events): fields until a blank line, then an event. */
export class SseParser {
  private data: string[] = [];
  private event = "";
  private lastId: string | null = null;
  private retry: number | null = null;

  feed(line: string): ServerEvent | null {
    if (line === "") {
      if (this.data.length === 0) {
        this.event = "";
        return null;
      }
      const data = this.data.join("\n");
      const ev: ServerEvent = {
        event: this.event || "message",
        data,
        id: this.lastId,
        retry: this.retry,
        json: <T>() => JSON.parse(data) as T,
      };
      this.data = [];
      this.event = "";
      return ev;
    }
    if (line.startsWith(":")) return null;
    const colon = line.indexOf(":");
    const name = colon < 0 ? line : line.slice(0, colon);
    let value = colon < 0 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (name === "data") this.data.push(value);
    else if (name === "event") this.event = value;
    else if (name === "id" && !value.includes("\0")) this.lastId = value;
    else if (name === "retry" && /^\d+$/.test(value)) this.retry = Number(value);
    return null;
  }
}

export function retryAfter(headers: Headers): number | null {
  const value = headers.get("retry-after")?.trim();
  if (!value) return null;
  if (/^\d+$/.test(value)) return Number(value);
  const when = Date.parse(value);
  return Number.isNaN(when) ? null : Math.max(0, (when - Date.now()) / 1000);
}

function rateLimitOf(headers: Headers): RateLimit | null {
  const read = (name: string) => {
    const v = headers.get(`ratelimit-${name}`);
    return v !== null && /^-?\d+$/.test(v.trim()) ? Number(v) : null;
  };
  const out = { limit: read("limit"), remaining: read("remaining"), reset: read("reset") };
  return out.limit === null && out.remaining === null && out.reset === null ? null : out;
}

/** An answer's body: JSON parsed, text as a string, anything else as a Blob; null for none; a redirect's Location. */
async function decode(response: Response): Promise<unknown> {
  if (response.status >= 300 && response.status < 400) return response.headers.get("location");
  if (response.status === 204) return null;
  const kind = (response.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase();
  if (kind === "application/json" || kind.endsWith("+json")) {
    const text = await response.text();
    return text ? JSON.parse(text) : null;
  }
  if (kind.startsWith("text/")) return response.text();
  const blob = await response.blob();
  return blob.size ? blob : null;
}

function env(name: string): string | undefined {
  const proc = (globalThis as { process?: { env?: Record<string, string | undefined> } }).process;
  return proc?.env?.[name] || undefined;
}

const IDEMPOTENT = new Set(["GET", "HEAD", "OPTIONS", "PUT", "DELETE"]);
const SAFE_TO_REPEAT = new Set([502, 503, 504]);
const IN_USE_WAIT_MS = 660_000; // a request lost with its server frees its key after 10 minutes: a retry then does it
const IN_USE_POLL_MS = 5000;
const DEFAULT_RETRY: RetryOptions = { attempts: 3, backoffMs: 500, maxBackoffMs: 8000, maxWaitMs: 60000 };

/** One pass: `/\/+$/` would start again at every slash of a long run. */
function withoutTrailingSlashes(text: string): string {
  let end = text.length;
  while (end > 0 && text[end - 1] === "/") end--;
  return text.slice(0, end);
}

export class BaseClient {
  readonly baseUrl: string;
  token: string | (() => string | Promise<string>) | undefined;
  orgId: string | undefined;
  readonly retry: RetryOptions;
  timeoutMs: number | undefined;
  /** the last answer's rate-limit headers */
  rateLimit: RateLimit | null = null;
  private readonly fetchImpl: typeof fetch;
  private readonly headers: Record<string, string>;
  private readonly sleep: (ms: number) => Promise<void>;

  constructor(options: ClientOptions = {}) {
    const baseUrl = options.baseUrl ?? env("AGENTCANVAS_URL");
    if (!baseUrl) throw new Error("the API's address: pass baseUrl, or set AGENTCANVAS_URL");
    this.baseUrl = withoutTrailingSlashes(baseUrl);
    this.token = options.token ?? env("AGENTCANVAS_TOKEN");
    this.orgId = options.orgId;
    this.retry = { ...DEFAULT_RETRY, ...options.retry };
    this.timeoutMs = options.timeoutMs;
    this.fetchImpl = options.fetch ?? ((input, init) => globalThis.fetch(input, init));
    this.headers = { Accept: "application/json", ...options.headers };
    this.sleep = options.sleep ?? ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
  }

  /** Any route, by its path (`/v1/…`), with the client's credentials, retries and errors. */
  async request<T>(method: string, template: string, spec: Spec = {}): Promise<T> {
    return (await decode(await this.send(method, template, spec))) as T;
  }

  /** Any streaming route, by its path. */
  async stream(method: string, template: string, spec: Spec = {}): Promise<EventStream> {
    const response = await this.send(method, template, spec);
    const kind = (response.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase();
    return kind === "text/event-stream" ? new EventStream(response) : new EventStream(response, await decode(response));
  }

  protected async *paginate<T>(method: string, template: string, spec: Spec, envelope: boolean): AsyncGenerator<T> {
    let cursor: string | null = null;
    for (;;) {
      const query = { ...spec.query, ...(cursor ? { cursor } : {}) };
      const response = await this.send(method, template, { ...spec, query });
      const body = (await response.json()) as T[] | { items: T[]; next_cursor?: string | null };
      const items = envelope ? (body as { items: T[] }).items : (body as T[]);
      cursor = envelope ? ((body as { next_cursor?: string | null }).next_cursor ?? null) : response.headers.get("x-next-cursor");
      yield* items;
      if (!cursor) return;
    }
  }

  private async prepare(method: string, template: string, spec: Spec): Promise<[string, RequestInit]> {
    let path = template;
    for (const [name, value] of Object.entries(spec.path ?? {})) {
      path = path.replace(`{${name}}`, encodeURIComponent(String(value)));
    }
    const url = new URL(this.baseUrl + path);
    for (const [name, value] of Object.entries(spec.query ?? {})) {
      for (const v of Array.isArray(value) ? value : [value]) {
        if (v !== undefined && v !== null) url.searchParams.append(name, String(v));
      }
    }
    const headers = new Headers(this.headers);
    const token = typeof this.token === "function" ? await this.token() : this.token;
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (this.orgId) headers.set("X-Org-Id", this.orgId);
    for (const [name, value] of Object.entries(spec.headers ?? {})) {
      if (value !== undefined && value !== null) headers.set(name, String(value));
    }
    if (spec.keyed) headers.set("Idempotency-Key", spec.idempotencyKey ?? crypto.randomUUID());
    let body: BodyInit | undefined;
    if (spec.body !== undefined && spec.body !== null) {
      if (spec.bodyKind === "multipart") body = spec.body as FormData;
      else if (spec.bodyKind === "form") {
        body = spec.body instanceof URLSearchParams ? spec.body : new URLSearchParams(spec.body as Record<string, string>);
      } else {
        headers.set("Content-Type", "application/json");
        body = JSON.stringify(spec.body);
      }
    }
    return [url.toString(), { method, headers, body, signal: spec.signal, redirect: "manual" }];
  }

  private wait(attempt: number, error: ApiError | unknown, repeatable: boolean): number | null {
    if (attempt >= this.retry.attempts) return null;
    if (error instanceof ApiError) {
      const again =
        error.status === 429 ||
        (SAFE_TO_REPEAT.has(error.status) && repeatable);
      if (!again) return null;
      if (error.retryAfter !== null) {
        const ms = error.retryAfter * 1000;
        return ms <= this.retry.maxWaitMs ? ms : null;
      }
    } else if (!repeatable || (error instanceof DOMException && error.name === "AbortError")) {
      return null; // it may have been done: only a request that is safe to repeat is sent again
    }
    const backoff = Math.min(this.retry.maxBackoffMs, this.retry.backoffMs * 2 ** attempt);
    return backoff * (0.5 + Math.random() / 2);
  }

  /** Milliseconds until the next look at whether the first request with this key is done; null to give up. */
  private inUseWait(waited: number, polls: number, error: ApiError, holdMs: number): number | null {
    if (this.retry.attempts <= 0) return null;
    const longest = this.retry.maxInUseMs ?? Math.max(IN_USE_WAIT_MS, holdMs);
    const backoff = Math.min(IN_USE_POLL_MS, this.retry.backoffMs * 2 ** Math.min(polls, 10));
    const wait = Math.max((error.retryAfter ?? 0) * 1000, backoff);
    return waited + wait <= longest ? wait : null;
  }

  /** One try: `fetch`, given up when its answer has not started in time. */
  private async attempt(url: string, init: RequestInit, spec: Spec): Promise<Response> {
    const timeoutMs = spec.timeoutMs ?? (this.timeoutMs && Math.max(this.timeoutMs, spec.holdMs ?? 0));
    if (!timeoutMs) return this.fetchImpl(url, init);
    const late = new AbortController();
    const timer = setTimeout(
      () => late.abort(new DOMException(`no answer within ${timeoutMs} ms`, "TimeoutError")),
      timeoutMs,
    );
    try {
      const signal = init.signal ? AbortSignal.any([init.signal, late.signal]) : late.signal;
      return await this.fetchImpl(url, { ...init, signal });
    } finally {
      clearTimeout(timer);
    }
  }

  private async send(method: string, template: string, spec: Spec): Promise<Response> {
    // the key is made once, so every retry carries the same one
    const keyed = spec.keyed ? { ...spec, idempotencyKey: spec.idempotencyKey ?? crypto.randomUUID() } : spec;
    const repeatable = IDEMPOTENT.has(method) || Boolean(spec.keyed);
    let attempt = 0;
    let polls = 0;
    let inUse = 0;
    for (;;) {
      const [url, init] = await this.prepare(method, template, keyed);
      let wait: number | null;
      try {
        const response = await this.attempt(url, init, spec);
        this.rateLimit = rateLimitOf(response.headers) ?? this.rateLimit;
        if (response.status < 400) return response;
        const error = await ApiError.from(response);
        if (error.status === 409 && error.code === "idempotency-key-in-use") {
          wait = this.inUseWait(inUse, polls, error, spec.holdMs ?? 0); // the first request still works: wait for it
          if (wait === null) throw error;
          inUse += wait;
          polls += 1;
          await this.sleep(wait);
          continue;
        }
        wait = this.wait(attempt, error, repeatable);
        if (wait === null) throw error;
      } catch (e) {
        if (e instanceof ApiError) throw e;
        wait = this.wait(attempt, e, repeatable);
        if (wait === null) throw e;
      }
      await this.sleep(wait);
      attempt += 1;
    }
  }
}
