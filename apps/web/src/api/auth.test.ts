// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { accessToken, fetchAuthConfig, initAuth, maturaMode, portalUrl, signInAgain, signInEnabled, type AuthConfig } from "./auth";
import { apiFetch, authFetch } from "./client";
import * as dialog from "../ui/dialog";

// the identity provider, for the tests that get as far as it
const idp = vi.hoisted(() => ({
  stored: null as { access_token: string; expired: boolean } | null,
  redirects: [] as unknown[],
  removed: 0,
  callback: async (): Promise<unknown> => null,
  down: null as Error | null,
}));

vi.mock("oidc-client-ts", () => ({
  WebStorageStateStore: class {},
  UserManager: class {
    events = { addUserLoaded: () => {}, addUserUnloaded: () => {} };
    getUser = async () => idp.stored;
    signinRedirect = async (args: unknown) => {
      if (idp.down) throw idp.down;
      idp.redirects.push(args);
    };
    signinCallback = () => idp.callback();
    removeUser = async () => { idp.removed++; idp.stored = null; };
  },
}));

afterEach(() => vi.unstubAllGlobals());

describe("sign-in", () => {
  it("dev mode needs no sign-in and sends no token", async () => {
    expect(await initAuth({ mode: "dev" })).toBeNull();
    expect(accessToken()).toBeNull();
    const fetchMock = vi.fn(async () => new Response("[]", { headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    await apiFetch("/projects");
    const headers = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].headers as Headers;
    expect(headers.has("Authorization")).toBe(false);
  });

  it("refuses an OIDC configuration without a client", async () => {
    await expect(initAuth({ mode: "oidc", issuer: "https://idp.test" })).rejects.toThrow(/no OIDC client/);
  });

  it("Matura mode signs in like OIDC and knows its portal", async () => {
    await expect(initAuth({ mode: "matura", issuer: "https://matura.test/realms/matura", portal_url: "https://portal.test" }))
      .rejects.toThrow(/no OIDC client/);
    expect(maturaMode()).toBe(true);
    expect(portalUrl()).toBe("https://portal.test");
    expect(await initAuth({ mode: "dev" })).toBeNull();
    expect(maturaMode()).toBe(false);
    expect(portalUrl()).toBeNull();
  });

  it("dev mode never redirects on 401 and does not retry", async () => {
    expect(signInEnabled()).toBe(false);
    expect(signInAgain()).toBe(false);
    const fetchMock = vi.fn(async () => new Response("{}", { status: 401 }));
    vi.stubGlobal("fetch", fetchMock);
    expect((await authFetch("/api/v1/me")).status).toBe(401);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

const ACME = "0b6f7c1e-3d4a-4f2b-9c8d-1a2b3c4d5e6f";
const MATURA: AuthConfig = {
  mode: "matura", issuer: "https://matura.test/realms/matura", client_id: "agentcanvas", audience: "agentcanvas",
  tenant_param: "matura_tenant",
};

/** A stored session whose access token is for the organisation given (a JWT's shape; nothing here verifies it). */
function session(tid: string, tenant: string, expired = false) {
  const payload = btoa(JSON.stringify({ tid, tenant })).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  return { access_token: `e30.${payload}.sig`, expired };
}

const here = () => location.pathname + location.search + location.hash;

/** Load the app at `path`: "app" when it goes on, "redirect" when the browser is sent to sign in. */
async function open(path: string, cfg: AuthConfig = MATURA): Promise<"app" | "redirect"> {
  history.replaceState(null, "", path);
  const before = idp.redirects.length;
  let done = false;
  void initAuth(cfg).then(() => { done = true; });
  await vi.waitFor(() => expect(done || idp.redirects.length > before).toBe(true));
  return done ? "app" : "redirect";
}

const asked = (org: string, state: string) => ({ state, extraQueryParams: { audience: "agentcanvas", matura_tenant: org } });

describe("an address that names an organisation (?matura_tenant=)", () => {
  beforeEach(() => {
    sessionStorage.clear();
    history.replaceState(null, "", "/");
    Object.assign(idp, { stored: null, redirects: [], removed: 0, callback: async () => null });
  });

  it("without a session, signs in to that organisation and comes back without the parameter", async () => {
    expect(await open("/runs?status=failed&matura_tenant=acme#top")).toBe("redirect");
    expect(idp.redirects).toEqual([asked("acme", "/runs?status=failed#top")]);
    expect(here()).toBe("/runs?status=failed#top");
  });

  it.each([["address name", "acme"], ["id", ACME], ["id in capitals", ACME.toUpperCase()]])(
    "goes on with a session already for it, named by %s, and tidies the address", async (_how, value) => {
      idp.stored = session(ACME, "acme");
      sessionStorage.setItem("agentcanvas.view.wf_1", "{}");
      expect(await open(`/?matura_tenant=${value}`)).toBe("app");
      expect(here()).toBe("/");
      expect(idp.redirects).toEqual([]);
      expect(idp.removed).toBe(0);
      expect(sessionStorage.getItem("agentcanvas.view.wf_1")).toBe("{}");
      expect(accessToken()).toBe(idp.stored.access_token);
    });

  it("switches from another organisation, forgetting what the tab kept for it", async () => {
    idp.stored = session(ACME, "acme");
    sessionStorage.setItem("agentcanvas.playground:org:usr:prj", "[]");
    expect(await open("/?matura_tenant=globex")).toBe("redirect");
    expect(idp.redirects).toEqual([asked("globex", "/")]);
    expect(idp.removed).toBe(1);
    expect(sessionStorage.getItem("agentcanvas.playground:org:usr:prj")).toBeNull();
  });

  it("switches when the session's token cannot be read", async () => {
    idp.stored = { access_token: "opaque", expired: false };
    expect(await open("/?matura_tenant=acme")).toBe("redirect");
    expect(idp.redirects).toEqual([asked("acme", "/")]);
  });

  it("an expired session for it signs in to it again and keeps what the tab holds", async () => {
    idp.stored = session(ACME, "acme", true);
    sessionStorage.setItem("agentcanvas.view.wf_1", "{}");
    expect(await open("/?matura_tenant=acme")).toBe("redirect");
    expect(idp.redirects).toEqual([asked("acme", "/")]);
    expect(idp.removed).toBe(0);
    expect(sessionStorage.getItem("agentcanvas.view.wf_1")).toBe("{}");
  });

  it.each([
    "", "@choose", "@last", "Acme", "acme%20corp", "acme%26prompt%3Dnone", "https%3A%2F%2Fevil.test", "..%2Fadmin",
    "a".repeat(64),
  ])("ignores the value %j and drops it", async (value) => {
    idp.stored = session(ACME, "acme");
    expect(await open(`/?matura_tenant=${value}`)).toBe("app");
    expect(here()).toBe("/");
    expect(idp.redirects).toEqual([]);
    expect(idp.removed).toBe(0);
  });

  it("without a session, a bad value is not passed on to the sign-in or kept in the address to come back to", async () => {
    expect(await open("/?matura_tenant=%40choose")).toBe("redirect");
    expect(idp.redirects).toEqual([{ state: "/" }]);
  });

  it("never comes back to an address another site could be read from", async () => {
    expect(await open(`${location.origin}//evil.test/x?matura_tenant=acme`)).toBe("redirect");
    expect(idp.redirects).toEqual([asked("acme", "/evil.test/x")]);
  });

  it("refused by Matura: the same link does not ask for it again at once", async () => {
    expect(await open("/?matura_tenant=globex")).toBe("redirect");
    idp.callback = async () => { throw new Error("not_a_member"); };
    history.replaceState(null, "", "/auth/callback?error=access_denied&error_description=not_a_member");
    await expect(initAuth(MATURA)).rejects.toThrow("not_a_member");
    // "Try again" goes to "/": an ordinary sign-in, naming no organisation
    expect(await open("/")).toBe("redirect");
    expect(idp.redirects[1]).toEqual({ state: "/" });
    // the link again: still an ordinary sign-in without a session, and the app as it is with one
    expect(await open("/?matura_tenant=globex")).toBe("redirect");
    expect(idp.redirects[2]).toEqual({ state: "/" });
    idp.stored = session(ACME, "acme");
    expect(await open("/?matura_tenant=globex")).toBe("app");
    expect(here()).toBe("/");
    expect(idp.redirects).toHaveLength(3);
    // another organisation is asked for as usual
    expect(await open("/?matura_tenant=initech")).toBe("redirect");
    expect(idp.redirects[3]).toEqual(asked("initech", "/"));
  });

  it("after a sign-in that worked, the same link switches again", async () => {
    expect(await open("/?matura_tenant=globex")).toBe("redirect");
    const signedIn = { ...session("11111111-2222-3333-4444-555555555555", "globex"), state: "/" };
    idp.callback = async () => signedIn;
    history.replaceState(null, "", "/auth/callback?code=c&state=s");
    expect(await initAuth(MATURA)).toBe("/");
    idp.stored = session(ACME, "acme"); // switched back with the organisation picker
    expect(await open("/?matura_tenant=globex")).toBe("redirect");
    expect(idp.redirects[1]).toEqual(asked("globex", "/"));
  });

  it("uses the parameter name the API gives", async () => {
    expect(await open("/?org=acme", { ...MATURA, tenant_param: "org" })).toBe("redirect");
    expect(idp.redirects).toEqual([{ state: "/", extraQueryParams: { audience: "agentcanvas", org: "acme" } }]);
  });

  it("is left alone outside Matura mode", async () => {
    idp.stored = session(ACME, "acme");
    expect(await open("/?matura_tenant=globex", { ...MATURA, mode: "oidc" })).toBe("app");
    expect(here()).toBe("/?matura_tenant=globex");
    expect(idp.redirects).toEqual([]);
  });
});

describe("coming back from the sign-in", () => {
  const cfg: AuthConfig = { mode: "oidc", issuer: "https://idp.test", client_id: "web" };
  const back = async (state: unknown) => {
    history.replaceState(null, "", "/auth/callback?code=c&state=s");
    idp.callback = async () => ({ access_token: "t", expired: false, state });
    try { return await initAuth(cfg); } finally { idp.callback = async () => null; history.replaceState(null, "", "/"); }
  };

  it("opens the page the person was on, and only a page of this app", async () => {
    expect(await back("/w/wf_1?tab=runs")).toBe("/w/wf_1?tab=runs");
    expect(await back("https://evil.example.com/")).toBe("/");
    expect(await back(undefined)).toBe("/");
    expect(accessToken()).toBe("t");
  });
});

describe("the sign-in configuration", () => {
  it("that cannot be loaded says so, instead of being read as one", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 502 })));
    await expect(fetchAuthConfig()).rejects.toThrow("cannot load the sign-in configuration (HTTP 502)");
    vi.stubGlobal("fetch", vi.fn(async () => new Response('{"mode":"dev"}')));
    expect(await fetchAuthConfig()).toEqual({ mode: "dev" });
  });
});

describe("a sign-in server that is down", () => {
  it("says that the sign-in server does not answer, and keeps any other error", async () => {
    const cfg: AuthConfig = { mode: "oidc", issuer: "https://idp.test:6002/realms/a", client_id: "web" };
    idp.stored = null;
    sessionStorage.clear();
    try {
      idp.down = new TypeError("Failed to fetch");
      await expect(initAuth(cfg)).rejects.toThrow("The sign-in server (idp.test:6002) does not answer");
      idp.down = new Error("invalid_client");
      await expect(initAuth(cfg)).rejects.toThrow("invalid_client");
    } finally {
      idp.down = null;
    }
  });

  it("tells someone whose session ended while it is down, and tries again when asked (it was only a console error)", async () => {
    const said: string[] = [];
    const asked = vi.spyOn(dialog, "confirmDialog").mockImplementation(async (d) => { said.push(String(d.body)); idp.down = null; return true; });
    idp.stored = { access_token: "t", expired: false };
    idp.redirects.length = 0;
    sessionStorage.clear();
    try {
      await initAuth({ mode: "oidc", issuer: "https://idp.test:6002/realms/a", client_id: "web" });
      idp.down = new TypeError("Failed to fetch");
      expect(signInAgain()).toBe(true);
      await vi.waitFor(() => expect(idp.redirects).toHaveLength(1));
      expect(said).toEqual([expect.stringContaining("The sign-in server (idp.test:6002) does not answer")]);
    } finally {
      idp.down = null;
      idp.stored = null;
      asked.mockRestore();
    }
  });
});
