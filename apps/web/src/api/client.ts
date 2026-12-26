/** Thin fetch wrapper for the AgentCanvas API: JSON in/out, If-Match versions, problem+json errors. */
import { currentLocale, t } from "../i18n";
import { accessToken, CSRF_HEADER, csrfToken, renew, signInAgain, stepUp, tokenExpired } from "./auth";
import { invalidFields } from "./invalid";

export interface Problem {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  errors?: unknown[];
  [k: string]: unknown;
}

export class ApiError extends Error {
  constructor(public status: number, public problem: Problem) {
    super(invalidFields(problem.errors) ?? problem.detail ?? problem.title ?? `HTTP ${status}`);
  }
}

export const API_BASE = "/api/v1";
/** `READER` in the API's agentcanvas/i18n. */
export const LOCALE_HEADER = "X-AgentCanvas-Locale";

/** Headers with the signed-in user's bearer token (none in dev mode), or with cookie sessions the CSRF value that
 * every change must carry (the session cookie itself goes with the request). */
export function withAuth(init?: HeadersInit): Headers {
  const headers = new Headers(init);
  const token = accessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const csrf = csrfToken();
  if (csrf && !headers.has(CSRF_HEADER)) headers.set(CSRF_HEADER, csrf);
  // the page's language, for what the server says on the way (why it refused something): English unless said
  const locale = currentLocale();
  if (locale !== "en" && locale !== "pseudo") headers.set(LOCALE_HEADER, locale);
  return headers;
}

/** The problem type of a 401 that asks for a stronger (multi-factor) sign-in, not a fresh token. */
export const MFA_REQUIRED = "https://agentcanvas.dev/errors/mfa-required";

/** Whether a 401 says the sign-in was not strong enough (RFC 9470), so renewing the same session would not help. */
export function wantsStepUp(res: Response): boolean {
  return res.status === 401 && (res.headers.get("www-authenticate") ?? "").includes("insufficient_user_authentication");
}

/** A 401 that renewing could not fix means the session ended: sign in again (see `signInAgain`; no-op in dev mode).
 * One that asks for multi-factor sign-in signs in again with it (`stepUp`). */
export async function failed(res: Response): Promise<ApiError> {
  const problem = (await res.json().catch(() => ({}))) as Problem;
  if (res.status === 401 && problem.type === MFA_REQUIRED) stepUp(typeof problem.acr_values === "string" ? problem.acr_values : null);
  else if (res.status === 401) signInAgain();
  return new ApiError(res.status, problem);
}

/** `fetch` with the bearer token; on 401 renew the token once without leaving the page and retry (not when the API
 * asks for a stronger sign-in: a renewed token would not be). A token known to have expired is renewed before
 * sending, rather than spending a request on a certain 401. */
export async function authFetch(url: string, init: RequestInit = {}): Promise<Response> {
  if (tokenExpired()) await renew();
  const res = await reach(url, init);
  if (res.status !== 401 || wantsStepUp(res) || !(await renew())) return res;
  return reach(url, init);
}

/** `fetch`, with a lost connection in the page's words: many places show an error's message as it is, and the
 * browser's own ("Failed to fetch", "Load failed") tells nobody anything. Still a TypeError, as `fetch` throws. */
async function reach(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, { ...init, headers: withAuth(init.headers) });
  } catch (e) {
    throw e instanceof TypeError ? new TypeError(t("status.unreachable"), { cause: e }) : e;
  }
}

/** How long a plain (non-streaming) call may take before the page stops waiting: a server that never answers must
 * end in an error the person can see, not a spinner for ever. Exports and uploads can be slow, hence generous. */
export const REQUEST_TIMEOUT_MS = 120_000;
/** For calls that read a lot before they answer (knowledge uploads, web pages and sitemaps: extracting, splitting and
 * embedding every document): `timeoutMs` for them. */
export const SLOW_REQUEST_TIMEOUT_MS = 10 * 60_000;

export async function apiFetch<T>(
  path: string, init: RequestInit & { version?: number; json?: unknown; timeoutMs?: number } = {},
): Promise<T> {
  const { timeoutMs = REQUEST_TIMEOUT_MS, json, version, ...rest } = init;
  const headers = new Headers(rest.headers);
  if (json !== undefined) headers.set("content-type", "application/json");
  if (version !== undefined) headers.set("If-Match", `"${version}"`);
  const timeout = AbortSignal.timeout(timeoutMs);
  try {
    const res = await authFetch(`${API_BASE}${path}`, {
      ...rest,
      headers,
      body: json !== undefined ? JSON.stringify(json) : rest.body,
      signal: rest.signal ? AbortSignal.any([rest.signal, timeout]) : timeout,
    });
    if (!res.ok) throw await failed(res);
    if (res.status === 204) return undefined as T;
    const type = res.headers.get("content-type") ?? "";
    if (type.includes("html")) {  // nginx or a proxy answering an API path with the app's own page: never data
      throw new ApiError(res.status, {
        title: "Not the API",
        detail: "The server answered with a web page instead of data. Is /api forwarded to the AgentCanvas API?",
      });
    }
    return (type.includes("json") ? await res.json() : await res.text()) as T;
  } catch (e) {
    if (timeout.aborted && !rest.signal?.aborted && !(e instanceof ApiError)) {
      throw new ApiError(0, { title: "No answer", detail: `The server did not answer within ${Math.round(timeoutMs / 1000)} seconds. Try again.` });
    }
    throw e;
  }
}

/** The file's name in a `Content-Disposition`: `filename*` is the real one ("Umsätze.csv", percent-encoded UTF-8) when
 * the plain `filename` beside it could only be ASCII ("Umsatze.csv"). Null when the header names none. */
export function downloadName(header: string | null): string | null {
  const real = /filename\*=UTF-8''([^;]+)/i.exec(header ?? "")?.[1];
  if (real) {
    try { return decodeURIComponent(real.trim()); } catch { /* garbled: the plain one */ }
  }
  return /filename="?([^";]+)"?/.exec(header ?? "")?.[1] ?? null;
}

/** Download a file the API serves (a plain link would not carry the bearer token); `json` makes it a POST with
 * that body, for exports that take options. */
export async function apiDownload(path: string, fallbackName: string, json?: unknown): Promise<void> {
  const res = await authFetch(`${API_BASE}${path}`, json === undefined ? {} : {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(json),
  });
  if (!res.ok) throw await failed(res);
  const name = downloadName(res.headers.get("content-disposition")) ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
