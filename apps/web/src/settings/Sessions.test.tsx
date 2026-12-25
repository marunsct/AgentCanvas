// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
const auth = vi.hoisted(() => ({ cookieSessions: vi.fn(() => true), signOut: vi.fn(async () => {}) }));
const dialog = vi.hoisted(() => ({ confirmDialog: vi.fn(), toast: vi.fn() }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../api/auth", () => auth);
vi.mock("../ui/dialog", () => dialog);

const { Sessions, deviceName } = await import("./Sessions");

afterEach(() => {
  cleanup(); apiFetch.mockReset(); auth.signOut.mockClear(); auth.cookieSessions.mockReturnValue(true);
  for (const f of Object.values(dialog)) f.mockReset();
});

const now = new Date().toISOString();
const FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0";
const CHROME_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36";
const row = (id: string, over: Record<string, unknown> = {}) => ({
  id, method: "oidc", ip: "203.0.113.7", user_agent: FIREFOX, created_at: now, last_seen_at: now, expires_at: null,
  revoked_at: null, state: "active", current: false, ...over,
});

async function renderIt(rows: unknown[]) {
  apiFetch.mockImplementation(async (path: string, init?: { method?: string }) =>
    path === "/me/sessions" && !init?.method ? rows : { sessions: 1 });
  await act(async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><Sessions /></QueryClientProvider>);
  });
}

describe("Settings › Sessions", () => {
  it("names browsers in a few words", () => {
    expect(deviceName(FIREFOX)).toBe("Firefox on Linux");
    expect(deviceName(CHROME_MAC)).toBe("Chrome on macOS");
    expect(deviceName(null)).toBe("Unknown browser");
  });

  it("lists the sessions, marks this browser, and ends another one", async () => {
    await renderIt([row("ses_here", { current: true, user_agent: CHROME_MAC }), row("ses_old")]);
    expect(await screen.findByText("this browser", { exact: false })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "end the session of Chrome on macOS" })).toBeNull(); // not this one
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "end the session of Firefox on Linux" })); });
    expect(apiFetch).toHaveBeenCalledWith("/me/sessions/ses_old", { method: "DELETE" });
  });

  it("signs out everywhere, this browser too, after asking", async () => {
    await renderIt([row("ses_here", { current: true })]);
    dialog.confirmDialog.mockResolvedValue(true);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Sign out everywhere" })); });
    expect(apiFetch).toHaveBeenCalledWith("/me/sessions", { method: "DELETE" });
    expect(auth.signOut).toHaveBeenCalled();
  });

  it("signs the other sessions out and keeps this one", async () => {
    await renderIt([row("ses_here", { current: true })]);
    dialog.confirmDialog.mockResolvedValue(true);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Sign out other sessions" })); });
    expect(apiFetch).toHaveBeenCalledWith("/me/sessions?others=true", { method: "DELETE" });
    expect(auth.signOut).not.toHaveBeenCalled();
  });

  it("in token sessions lists none but still offers signing out everywhere", async () => {
    auth.cookieSessions.mockReturnValue(false);
    await renderIt([]);
    expect(screen.getByText(/leaves sessions to your identity provider/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Sign out other sessions" })).toBeNull();
    expect(screen.getByRole("button", { name: "Sign out everywhere" })).toBeTruthy();
  });
});
