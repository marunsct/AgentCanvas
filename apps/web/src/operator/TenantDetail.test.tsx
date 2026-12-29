// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { OrgDetail } from "../api/generated";
import { useMe } from "../api/session";

const apiFetch = vi.hoisted(() => vi.fn());
const dialogs = vi.hoisted(() => ({ prompt: vi.fn(), confirm: vi.fn(), toast: vi.fn() }));
const mode = vi.hoisted(() => ({ matura: false, signIn: true }));
vi.mock("../api/client", () => ({ API_BASE: "/api/v1", apiFetch, ApiError: class extends Error {} }));
vi.mock("../api/auth", () => ({ maturaMode: () => mode.matura, signInEnabled: () => mode.signIn }));
vi.mock("../ui/dialog", () => ({ promptDialog: dialogs.prompt, confirmDialog: dialogs.confirm, toast: dialogs.toast }));

const { TenantDetail, CEILINGS, toQuotas } = await import("./TenantDetail");

const ME = { id: "usr_ops", email: "ops@example.com", org_id: "org_ops", role: "user" as const, memberships: { org_ops: "user" as const }, operator: true };

function detail(over: Partial<OrgDetail> = {}): OrgDetail {
  return {
    id: "org_acme", name: "Acme", status: "active", created_at: "2026-11-01T00:00:00Z", members: 1, projects: 1,
    members_list: [{ user_id: "usr_carol", email: "carol@acme.example", role: "admin", custom_role: null, accepted: true, deactivated: false, support_until: null }],
    projects_list: [{ id: "prj_1", name: "Default project", created_at: "2026-11-01T00:00:00Z" }],
    runs_30d: 42, running: 2, queued: 3, oldest_queued_seconds: 17, spend_today_usd: 1.5, spend_month_usd: 12.25,
    storage_bytes: { files: 2048, exports: 0 }, quotas: { max_concurrent_runs: 5 }, limits: { max_concurrent_runs: 5, max_run_seconds: 21600 },
    suspended: null, delete_after: null, ...over,
  };
}

/** The API: GET answers `org` (changed by each test as the server would), anything else `answer`. */
function serve(org: () => OrgDetail, answer: unknown = {}) {
  apiFetch.mockImplementation(async (_path: string, init?: { method?: string }) => (init?.method ? answer : org()));
}

afterEach(() => { cleanup(); apiFetch.mockReset(); Object.values(dialogs).forEach((f) => f.mockReset()); mode.matura = false; mode.signIn = true; });

function renderIt() {
  useMe.setState({ me: ME, loaded: true });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/operator/orgs/org_acme"]}>
        <Routes><Route path="/operator/orgs/:id" element={<TenantDetail />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the operator console › one organisation", () => {
  it("shows what it uses", async () => {
    serve(() => detail());
    renderIt();
    expect(await screen.findByTestId("figure-Runs, last 30 days")).toBeTruthy();
    expect(apiFetch).toHaveBeenCalledWith("/operator/orgs/org_acme");
    expect(screen.getByTestId("figure-Runs, last 30 days").textContent).toBe("42");
    expect(screen.getByTestId("figure-Waiting for a slot").textContent).toContain("the oldest for 17 s");
    expect(screen.getByTestId("figure-Spent this month").textContent).toBe("$12.25");
    expect(screen.getByTestId("figure-Attached files").textContent).toBe("2.0 KB");
    expect(screen.getByTestId("operator-members").textContent).toContain("carol@acme.example");
    expect(screen.getByRole("link", { name: "Usage" }).getAttribute("href")).toBe("/operator/usage?org_id=org_acme");
  });

  it("replaces the ceilings with all of them, none where left empty", async () => {
    serve(() => detail(), { quotas: {}, limits: {} });
    renderIt();
    const runs = await screen.findByLabelText("Runs at once") as HTMLInputElement;
    expect(runs.value).toBe("5");
    expect(screen.getByTestId("limit-max_concurrent_runs").textContent).toBe("5 at once");
    expect((screen.getByRole("button", { name: "Save ceilings" }) as HTMLButtonElement).disabled).toBe(true); // nothing changed
    fireEvent.change(runs, { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Spending a day"), { target: { value: "25.5" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save ceilings" })); });
    const body = Object.fromEntries(CEILINGS.map(({ key }) => [key, key === "max_cost_usd_day" ? 25.5 : null]));
    expect(apiFetch).toHaveBeenCalledWith("/operator/orgs/org_acme/quotas", { method: "PUT", json: body });
    expect(Object.keys(body)).toHaveLength(12); // every ceiling the API takes
  });

  it("suspends with a reason its members read, and resumes after asking", async () => {
    let org = detail();
    serve(() => org, { status: "suspended", stopped_runs: 2 });
    renderIt();
    dialogs.prompt.mockResolvedValueOnce("  unpaid invoice ");
    const suspend = await screen.findByRole("button", { name: "Suspend…" });
    org = detail({ status: "suspended", suspended: { at: "2026-12-24T10:00:00Z", by: "ops@example.com", reason: "unpaid invoice" } });
    await act(async () => { fireEvent.click(suspend); });
    expect(apiFetch).toHaveBeenCalledWith("/operator/orgs/org_acme/suspend", { method: "POST", json: { reason: "unpaid invoice" } });
    expect(dialogs.toast).toHaveBeenCalledWith("Suspended; 2 runs stopped");
    await waitFor(() => expect(screen.getByTestId("suspended").textContent).toContain("unpaid invoice"));
    dialogs.confirm.mockResolvedValueOnce(false);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Resume" })); });
    expect(apiFetch).not.toHaveBeenCalledWith("/operator/orgs/org_acme/resume", { method: "POST" });
    dialogs.confirm.mockResolvedValueOnce(true);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Resume" })); });
    expect(apiFetch).toHaveBeenCalledWith("/operator/orgs/org_acme/resume", { method: "POST" });
  });

  it("says that the operator's own organisation closes for them too, and starts the page over", async () => {
    const reload = vi.fn();
    Object.defineProperty(window, "location", { value: { reload, href: "http://localhost/" }, configurable: true });
    serve(() => detail({ id: "org_ops" }), { status: "suspended", stopped_runs: 0 });
    renderIt();
    dialogs.prompt.mockResolvedValueOnce("a test");
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Suspend…" })); });
    expect(dialogs.prompt.mock.calls[0][0].body).toContain("You work in this organisation yourself");
    await waitFor(() => expect(reload).toHaveBeenCalled());
    cleanup();
    serve(() => detail());
    renderIt();
    dialogs.prompt.mockResolvedValueOnce(null);
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Suspend…" })); });
    expect(dialogs.prompt.mock.calls[1][0].body).not.toContain("yourself");
  });

  it("does not suspend when the reason is left out", async () => {
    serve(() => detail());
    renderIt();
    dialogs.prompt.mockResolvedValueOnce(null);
    await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Suspend…" })); });
    expect(apiFetch).toHaveBeenCalledTimes(1); // only the read
  });

  it("takes support access for some hours with a reason, opens the organisation, and ends it", async () => {
    let org = detail();
    serve(() => org, { org_id: "org_acme", role: "viewer", until: "2026-12-24T14:00:00Z" });
    renderIt();
    const take = await screen.findByRole("button", { name: "Take support access" }) as HTMLButtonElement;
    expect(take.disabled).toBe(true); // a reason is needed
    fireEvent.change(screen.getByLabelText("hours"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("reason, shown to its admins"), { target: { value: "ticket 4711" } });
    org = detail({ members_list: [...detail().members_list,
      { user_id: "usr_ops", email: "ops@example.com", role: "viewer", custom_role: null, accepted: true, deactivated: false, support_until: "2026-12-24T14:00:00Z" }] });
    await act(async () => { fireEvent.click(take); });
    expect(apiFetch).toHaveBeenCalledWith("/operator/orgs/org_acme/support-access", { method: "POST", json: { hours: 2, reason: "ticket 4711" } });
    expect(await screen.findByTestId("support-seat")).toBeTruthy();
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Work in this organisation" })); });
    expect(apiFetch).toHaveBeenCalledWith("/me", { headers: { "X-Org-Id": "org_acme" } });
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
    vi.unstubAllGlobals();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "End support access" })); });
    expect(apiFetch).toHaveBeenCalledWith("/operator/orgs/org_acme/support-access", { method: "DELETE" });
  });

  it("says how to act in it where the app cannot move there (Matura sign-in names its organisation)", async () => {
    mode.matura = true;
    serve(() => detail({ members_list: [{ user_id: "usr_ops", email: "ops@example.com", role: "viewer", custom_role: null, accepted: true, deactivated: false, support_until: "2026-12-24T14:00:00Z" }] }));
    renderIt();
    expect(await screen.findByTestId("support-seat")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Work in this organisation" })).toBeNull();
    expect(screen.getByText(/X-Org-Id/)).toBeTruthy();
  });

  it("sends a number for each ceiling typed, null for the rest", () => {
    expect(toQuotas({ max_run_seconds: " 600 ", max_token_days: "" })).toMatchObject({ max_run_seconds: 600, max_token_days: null, session_max_hours: null });
  });
});
