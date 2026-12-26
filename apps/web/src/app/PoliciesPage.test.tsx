// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const admin = vi.hoisted(() => ({ is: true }));
const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../api/auth", () => ({ maturaMode: () => false }));
vi.mock("../api/session", () => ({ canOrg: () => admin.is, orgPortalUrl: () => null }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn(), confirmDialog: vi.fn() }));
vi.mock("./ApprovedLists", () => ({ ApprovedLists: () => null }));
vi.mock("./DraftTriggers", () => ({ DraftTriggers: () => null }));
const { PoliciesPage } = await import("./PoliciesPage");

const policy = (id: string, extra: object = {}) => ({
  id, name: `Rule ${id}`, description: "", scope: "workflow", match: "true", require: "false", severity: "error", environments: [],
  enabled: true, runtime: "warn", created_at: "2026-10-01T12:00:00Z", runtime_since: "2026-12-24T12:00:00Z", missing_environments: [], ...extra,
});
const POLICIES = [
  policy("old"), policy("fine"), policy("soft", { severity: "warning" }), policy("new", { runtime: "block" }), policy("off", { enabled: false }),
];
const PREVIEW = {
  checked: 7, complete: true,
  policies: [
    { policy_id: "old", total: 22, refuses: [
      { workflow_id: "wf_1", workflow_name: "Report", project_id: "p", project_name: "Sales", environment: "prod", message: "Writes need approval" },
      { workflow_id: "wf_1", workflow_name: "Report", project_id: "p", project_name: "Sales", environment: null, message: "Writes need approval" },
    ] },
    { policy_id: "fine", total: 0, refuses: [] }, { policy_id: "soft", total: 0, refuses: [] },
  ],
};

async function show() {
  await act(async () => {
    render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PoliciesPage /></QueryClientProvider></MemoryRouter>);
  });
  await screen.findByText("Rule old");
}

beforeEach(() => {
  apiFetch.mockImplementation(async (path: string) =>
    path === "/org/settings" ? { offered_environments: ["dev", "prod"] } : path.endsWith("/blocking-preview") ? PREVIEW : POLICIES);
});
afterEach(() => { cleanup(); apiFetch.mockReset(); admin.is = true; });

describe("Settings › Policies: policies that only warn at run start", () => {
  it("says since when, and what blocking would refuse now", async () => {
    await show();
    const old = within(await screen.findByTestId("blocking-old"));
    expect(old.getByText(`Only warns at run start, since ${new Date("2026-12-24T12:00:00Z").toLocaleDateString()}.`)).toBeTruthy();
    expect(await old.findByText(/Blocking would now refuse runs of 22 drafts and live deployments/)).toBeTruthy();
    expect(old.getAllByRole("link", { name: "Report" })).toHaveLength(2);
    expect(old.getByText("Sales · prod · Writes need approval")).toBeTruthy();
    expect(old.getByText("Sales · draft · Writes need approval")).toBeTruthy();
    expect(old.getByText("and 20 more")).toBeTruthy();
    expect(screen.getByTestId("blocking-fine").textContent).toContain("Blocking would refuse no run now");
    // a policy at warning severity never refuses; one that blocks already, or is off, has nothing to say
    expect(within(screen.getByTestId("blocking-soft")).queryByRole("button")).toBeNull();
    expect(screen.queryByTestId("blocking-new")).toBeNull();
    expect(screen.queryByTestId("blocking-off")).toBeNull();
  });

  it("blocks with one click, and never by itself", async () => {
    await show();
    const button = within(await screen.findByTestId("blocking-old")).getByRole("button", { name: "Block from now on" });
    expect(apiFetch.mock.calls.every(([, init]) => init === undefined)).toBe(true);
    await act(async () => { fireEvent.click(button); });
    const [path, init] = apiFetch.mock.calls.find(([, i]) => i !== undefined)!;
    expect(path).toBe("/org/policies/old");
    expect(init).toMatchObject({ method: "PUT", json: { name: "Rule old", require: "false", enabled: true, runtime: "block" } });
  });

  it("asks for no preview without a policy that warns, nor for someone who cannot manage them", async () => {
    admin.is = false;
    await show();
    expect(screen.queryByTestId("blocking-old")).toBeNull();
    cleanup();
    admin.is = true;
    apiFetch.mockImplementation(async (path: string) => (path === "/org/settings" ? { offered_environments: [] } : [policy("old", { runtime: "block" })]));
    await show();
    expect(apiFetch.mock.calls.some(([p]) => String(p).endsWith("/blocking-preview"))).toBe(false);
  });
});

describe("Settings › Policies: the environments of a policy", () => {
  it("are ticked from the organisation's own, so two of them are two", async () => {
    await show();
    const form = within(screen.getByRole("form", { name: "New policy" }));
    fireEvent.change(form.getByLabelText("policy name"), { target: { value: "Two places" } });
    fireEvent.change(form.getByLabelText("require"), { target: { value: "true" } });
    fireEvent.click(await form.findByRole("checkbox", { name: "dev" }));
    fireEvent.click(form.getByRole("checkbox", { name: "prod" }));
    expect(form.getByRole("checkbox", { name: "draft" })).toBeTruthy();
    await act(async () => { fireEvent.click(form.getByRole("button", { name: "Add policy" })); });
    const [, init] = apiFetch.mock.calls.find(([, i]) => i?.method === "POST")!;
    expect(init.json.environments).toEqual(["dev", "prod"]);
  });

  it("says plainly when a policy names one the organisation does not have", async () => {
    const gone = policy("old", { runtime: "block", environments: ["moon"], missing_environments: ["moon"] });
    const part = policy("part", { runtime: "block", environments: ["prod", "moon"], missing_environments: ["moon"] });
    apiFetch.mockImplementation(async (path: string) => (path === "/org/settings" ? { offered_environments: ["dev", "prod"] } : [gone, part]));
    await show();
    expect(screen.getByTestId("missing-old").textContent).toBe("This policy protects nothing: the organisation has no environment “moon”.");
    expect(screen.getByTestId("missing-part").textContent).toContain("Checks nothing in part of what it names");
    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
    expect((await screen.findByRole("checkbox", { name: /^moon/ }) as HTMLInputElement).checked).toBe(true); // can be unticked
  });
});

it("tells someone who is not an admin who changes the policies, and offers them nothing to change", async () => {
  admin.is = false;
  await show();
  expect(screen.getByText(/an admin can add, change and delete them/)).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});
