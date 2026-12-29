// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
const apiDownload = vi.hoisted(() => vi.fn());
const lacks = vi.hoisted(() => new Set<string>());
const dialog = vi.hoisted(() => ({ promptDialog: vi.fn(), confirmDialog: vi.fn(), toast: vi.fn() }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch, apiDownload }));
vi.mock("../api/auth", () => ({ maturaMode: () => false }));
vi.mock("../api/session", () => ({
  useCan: () => true, useCanOrg: () => true, usePermission: (p: string) => !lacks.has(p), orgPortalUrl: () => null,
  useMe: (pick: (s: unknown) => unknown) => pick({ me: { id: "usr_me" } }),
}));
vi.mock("../ui/dialog", () => dialog);

const { MembersPage } = await import("./MembersPage");

afterEach(() => { cleanup(); lacks.clear(); apiFetch.mockReset(); apiDownload.mockReset(); for (const f of Object.values(dialog)) f.mockReset(); });

const ana = { user_id: "usr_ana", email: "ana@example.com", display_name: "Ana", role: "builder", invited: false, accepted: true, deactivated: false };

async function renderIt() {
  apiFetch.mockImplementation(async (path: string, init?: { method?: string; json?: { email: string; role: string } }) =>
    path !== "/org/members" ? { account_erased: true }
      : init?.method === "PUT" ? { ...ana, user_id: "usr_new", display_name: null, ...init.json, invited: !init.json!.email.startsWith("known"), accepted: true }
        : [ana]);
  await act(async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><MembersPage /></QueryClientProvider>);
  });
}

describe("Members: data-subject requests", () => {
  it("erases a member with the reason, and their conversations when asked", async () => {
    await renderIt();
    dialog.promptDialog.mockResolvedValue(" DSAR 42 ");
    dialog.confirmDialog.mockResolvedValue(true);
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Erase…" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/members/usr_ana/erase", { method: "POST", json: { reason: "DSAR 42", conversations: true } });
    expect(dialog.toast).toHaveBeenCalledWith("Erased");
  });

  it("does nothing without a reason", async () => {
    await renderIt();
    dialog.promptDialog.mockResolvedValue(null);
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Erase…" })); });
    expect(apiFetch).not.toHaveBeenCalledWith(expect.stringContaining("/erase"), expect.anything());
  });

  it("offers neither export nor erase to who manages members only", async () => {
    lacks.add("data.export");
    await renderIt();
    expect(await screen.findByRole("button", { name: "Remove" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Export data" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Erase…" })).toBeNull();
  });

  it("downloads a member's data", async () => {
    await renderIt();
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Export data" })); });
    expect(apiDownload).toHaveBeenCalledWith("/org/members/usr_ana/export", "agentcanvas-usr_ana.json");
  });
});

describe("Members: signing someone out", () => {
  it("signs a member out everywhere after asking, and says how many sessions ended", async () => {
    await renderIt();
    apiFetch.mockImplementation(async (path: string) => (path === "/org/members" ? [ana] : { sessions: 2 }));
    dialog.confirmDialog.mockResolvedValue(true);
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Sign out" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/members/usr_ana/sign-out", { method: "POST" });
    expect(dialog.toast).toHaveBeenCalledWith("Signed out of 2 sessions");
  });

  it("does nothing when the admin thinks better of it", async () => {
    await renderIt();
    dialog.confirmDialog.mockResolvedValue(false);
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Sign out" })); });
    expect(apiFetch).not.toHaveBeenCalledWith(expect.stringContaining("/sign-out"), expect.anything());
  });
});

describe("Members: inviting", () => {
  const invite = async (email: string, role: string) => {
    fireEvent.change(await screen.findByLabelText("email"), { target: { value: email } });
    fireEvent.change(screen.getByLabelText("role"), { target: { value: role } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Invite" })); });
  };
  const sent = () => apiFetch.mock.calls.filter(([, init]) => init?.method === "PUT").map(([, init]) => init.json);

  it("asks before it changes the role of someone who is already here", async () => {
    await renderIt();
    await screen.findByText("Ana");
    dialog.confirmDialog.mockResolvedValue(false);
    await invite("Ana@example.com", "admin");
    expect(dialog.confirmDialog.mock.calls[0][0]).toMatchObject({ title: "ana@example.com is already a member", body: "Their role is builder. Change it to admin?" });
    expect(sent()).toEqual([]);
    dialog.confirmDialog.mockResolvedValue(true);
    await invite("Ana@example.com", "admin");
    expect(sent()).toEqual([{ email: "Ana@example.com", role: "admin" }]);
  });

  it("says when nothing would change, and invites someone new without asking", async () => {
    await renderIt();
    await screen.findByText("Ana");
    await invite("ana@example.com", "builder");
    expect(dialog.toast).toHaveBeenCalledWith("ana@example.com is already here as builder", "info");
    expect(sent()).toEqual([]);
    await invite("bo@example.com", "viewer");
    expect(sent()).toEqual([{ email: "bo@example.com", role: "viewer" }]);
    const said = await screen.findByTestId("invited"); // it stays: the address in it is to be passed on
    expect(said.textContent).toContain("bo@example.com is invited as viewer. No e-mail was sent: pass this address on to them.");
    expect(said.querySelector("code")?.textContent).toBe(`${location.origin}/`);
    await invite("known@example.com", "viewer"); // has an account here already
    expect(screen.getByTestId("invited").textContent).toContain("known@example.com is a member now, as viewer. No e-mail was sent");
    expect(dialog.confirmDialog).not.toHaveBeenCalled();
    // an address without a domain name is a typing mistake
    const box = screen.getByLabelText("email") as HTMLInputElement;
    fireEvent.change(box, { target: { value: "a@b" } });
    expect(box.checkValidity()).toBe(false);
  });
});
