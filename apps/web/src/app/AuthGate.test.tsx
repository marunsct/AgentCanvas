// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useMe, type Role } from "../api/session";

vi.mock("../api/auth", async (load) => ({
  ...(await load<typeof import("../api/auth")>()), fetchAuthConfig: async () => ({}), initAuth: async () => null,
}));

const CLOSED = {
  status: 403, code: "organisation_deleting",
  detail: "organisation 'org_a' is suspended: it will be deleted on 2027-01-02. Until then an admin can take the deletion back in Settings > Organisation",
};
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

let calls: string[];
/** The API while the organisation is being deleted: only what an admin may still do answers (deps.py). */
function deleting(role: Role, meRefused = false, me: object = {}) {
  let scheduled = true;
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const what = `${init?.method ?? "GET"} ${String(url).replace("/api/v1", "").split("?")[0]}`;
    calls.push(what);
    if (what === "GET /me" && !meRefused) {
      return json({ id: "usr_a", email: "", org_id: "org_a", role, memberships: { org_a: role }, org_names: { org_a: "Acme" }, ...me });
    }
    if (what === "DELETE /org/deletion") scheduled = false;
    if (what.endsWith(" /org/deletion")) return json({ scheduled, delete_after: scheduled ? "2027-01-02T10:00:00Z" : null });
    if (what === "GET /org/export") return json([]);
    if (what === "GET /org/legal-holds") return json({ items: [], next_cursor: null });
    return json(CLOSED, 403);
  }));
}

const reload = vi.fn();
beforeEach(() => {
  vi.resetModules(); // the start-up is kept for the page load
  Object.defineProperty(window, "location", { value: { reload, assign: vi.fn(), pathname: "/", href: "http://localhost/" }, configurable: true });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); reload.mockReset(); useMe.setState({ loaded: false }); });

async function open() {
  const { AuthGate } = await import("./AuthGate");
  await act(async () => { render(<AuthGate><p>the app</p></AuthGate>); });
}

describe("AuthGate while the organisation is being deleted", () => {
  it("lets an admin take the deletion back after a reload, export and hold, and nothing else", async () => {
    deleting("admin");
    await open();
    expect(await screen.findByRole("heading", { name: "Acme is being deleted" })).toBeTruthy();
    expect((await screen.findByTestId("deletion-scheduled")).textContent).toContain(new Date("2027-01-02T10:00:00Z").toLocaleString());
    expect(screen.getByRole("button", { name: "Export everything" })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Legal holds" })).toBeTruthy();
    expect(screen.queryByText("the app")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Take the deletion back" }));
    fireEvent.click(await screen.findByRole("button", { name: "Take it back" }));
    await vi.waitFor(() => expect(reload).toHaveBeenCalled()); // the app opens again
    expect(calls).toContain("DELETE /org/deletion");
  });

  it("tells everyone else only why, and who can take it back", async () => {
    deleting("builder", true); // the API refuses them even /me
    await open();
    expect((await screen.findByRole("alert")).textContent).toContain("an admin can take the deletion back");
    expect(screen.queryByRole("button", { name: "Take the deletion back" })).toBeNull();
  });

  it("leads an admin who is also the service's operator to the operator console too", async () => {
    deleting("admin", false, { operator: true, org_closed: "it will be deleted" });
    await open();
    expect((await screen.findByRole("link", { name: "Operator console" })).getAttribute("href")).toBe("/operator");
    cleanup();
    vi.resetModules();
    window.location.pathname = "/operator/orgs/org_a";
    await open();
    expect(await screen.findByText("the app")).toBeTruthy(); // the console (App.tsx)
  });
});

describe("AuthGate while an operator suspended the organisation", () => {
  it("lets an operator who works in it through to the console, whatever their role", async () => {
    for (const role of ["user", "builder", "admin"] as const) {
      deleting(role, false, { operator: true, org_closed: "suspended by the operator of this service: a test" });
      vi.stubGlobal("fetch", ((api) => async (url: RequestInfo | URL, init?: RequestInit) =>
        String(url).includes("/me") ? api(url, init) : json({ status: 403, code: "organisation_suspended_by_operator", detail: "suspended" }, 403))(fetch));
      vi.resetModules();
      await open();
      expect(await screen.findByText("the app")).toBeTruthy();
      cleanup();
    }
  });
});

describe("AuthGate without a session", () => {
  it("says so in plain words, and Try again signs in at once", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ detail: "sign in: open /api/v1/auth/login, or send Authorization: Bearer <token>" }, 401)));
    await open();
    expect((await screen.findByRole("alert")).textContent).toContain("You are not signed in.");
    expect(screen.queryByText(/Bearer/)).toBeNull();
    sessionStorage.setItem("agentcanvas.signin.redirected_at", String(Date.now())); // the page redirected moments ago
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(sessionStorage.getItem("agentcanvas.signin.redirected_at")).toBeNull();
    expect(location.assign).toHaveBeenCalledWith("/");
  });
});
