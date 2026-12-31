// @vitest-environment jsdom
/** Cookie sessions: the API signs the browser in and keeps the session behind an HttpOnly cookie. The page holds no
 * token; it sends the CSRF cookie's value with every call, and signs in, steps up and out at the API's addresses. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { accessToken, csrfToken, initAuth, signInAgain, signInEnabled, signOut, stepUp, switchAccount } =
  await import("./auth");
const { apiFetch } = await import("./client");

const assign = vi.fn();
const path = "/projects/p1?tab=runs";

function clearCookies() {
  for (const c of document.cookie.split(";")) {
    const name = c.split("=")[0].trim();
    if (name) document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
  }
}

beforeEach(() => {
  assign.mockReset();
  sessionStorage.clear();
  clearCookies();
  Object.defineProperty(window, "location", {
    value: { assign, pathname: "/projects/p1", search: "?tab=runs", hash: "", origin: "http://web.test" },
    configurable: true,
  });
});
afterEach(() => vi.unstubAllGlobals());

describe("cookie sessions", () => {
  it("signs in at the API when there is no session yet, coming back to this page", async () => {
    const pending = initAuth({ mode: "oidc", session: "cookie", issuer: "https://idp.test" });
    await Promise.resolve();
    expect(assign).toHaveBeenCalledWith(`/api/v1/auth/login?return_to=${encodeURIComponent(path)}`);
    void pending; // never resolves: the page is navigating away
  });

  it("SAML sign-in is a cookie session too: the API's login address starts it", async () => {
    const pending = initAuth({ mode: "saml", session: "cookie" });
    await Promise.resolve();
    expect(assign).toHaveBeenCalledWith(`/api/v1/auth/login?return_to=${encodeURIComponent(path)}`);
    void pending; // never resolves: the page is navigating away
  });

  it("holds no token, and sends the CSRF value with every call", async () => {
    document.cookie = "ac_csrf=csrf-value; path=/";
    await expect(initAuth({ mode: "oidc", session: "cookie" })).resolves.toBeNull();
    expect(assign).not.toHaveBeenCalled();
    expect(accessToken()).toBeNull();
    expect(csrfToken()).toBe("csrf-value");
    expect(signInEnabled()).toBe(true);
    const fetch = vi.fn(async (_url: string, _init?: RequestInit) => new Response("{}", { headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", fetch);
    await apiFetch("/me/preferences", { method: "PUT", json: { theme: "dark" } });
    const headers = new Headers(fetch.mock.calls[0][1]?.headers);
    expect(headers.get("X-CSRF-Token")).toBe("csrf-value");
    expect(headers.get("Authorization")).toBeNull();
  });

  it("a refused session signs in again once a minute at most, and a step-up asks for a fresh, stronger sign-in", async () => {
    document.cookie = "ac_csrf=v; path=/";
    await initAuth({ mode: "oidc", session: "cookie" });
    expect(signInAgain()).toBe(true);
    expect(assign).toHaveBeenLastCalledWith(`/api/v1/auth/login?return_to=${encodeURIComponent(path)}`);
    expect(signInAgain()).toBe(false); // just did: show the error rather than loop
    sessionStorage.clear();
    expect(stepUp("gold")).toBe(true);
    const url = new URL(assign.mock.lastCall?.[0] as string, "http://web.test");
    expect(url.pathname).toBe("/api/v1/auth/login");
    expect(Object.fromEntries(url.searchParams)).toEqual({ return_to: path, prompt: "login", step: "true", acr_values: "gold" });
  });

  it("someone who signs out moments after signing in is asked to sign in again, not shown an error", async () => {
    void initAuth({ mode: "saml", session: "cookie" }); // signs in, and is back a moment later
    document.cookie = "ac_csrf=v; path=/";
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ redirect: "/" })));
    await signOut();
    clearCookies(); // as the API answers a sign-out
    assign.mockReset();
    void initAuth({ mode: "saml", session: "cookie" });
    await Promise.resolve();
    expect(assign).toHaveBeenCalledWith(`/api/v1/auth/login?return_to=${encodeURIComponent(path)}`);
  });

  it("signing out ends the session at the API and follows it to the provider's sign-out", async () => {
    document.cookie = "ac_csrf=v; path=/";
    await initAuth({ mode: "oidc", session: "cookie" });
    sessionStorage.setItem("agentcanvas.playground:org:usr:prj", "[]");
    const fetch = vi.fn(async (_url: string, _init?: RequestInit) => Response.json({ redirect: "https://idp.test/logout?client_id=web" }));
    vi.stubGlobal("fetch", fetch);
    await signOut();
    expect(fetch.mock.calls[0][0]).toBe("/api/v1/auth/logout");
    expect(fetch.mock.calls[0][1]).toMatchObject({ method: "POST", headers: { "X-CSRF-Token": "v" } });
    expect(assign).toHaveBeenCalledWith("https://idp.test/logout?client_id=web");
    expect(sessionStorage.getItem("agentcanvas.playground:org:usr:prj")).toBeNull();
    await switchAccount();
    expect(assign).toHaveBeenLastCalledWith("/api/v1/auth/login?return_to=%2F&prompt=select_account");
  });
});
