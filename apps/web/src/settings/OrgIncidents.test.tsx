// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { IncidentOut } from "../api/generated";

const calls: [string, string, unknown][] = [];
let admin = true;
let items: Partial<IncidentOut>[] = [];

vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    calls.push([init?.method ?? "GET", path, init?.json]);
    if (init?.method) return { id: "inc_new" };
    return { items, next_cursor: null };
  }),
}));
vi.mock("../api/session", () => ({ useCanOrg: () => admin }));

const { OrgIncidents, nextStatuses } = await import("./OrgIncidents");

const draft: Partial<IncidentOut> = {
  id: "inc_1", title: "prod rolled back from v1.1.0", status: "draft", severity: "medium", serious: false, source: "rollback",
  environment: "prod", description: "", root_cause: "", actions: "", authority_ref: null, reported_at: null, report_due: null,
  occurred_at: "2026-12-20T10:00:00Z", created_at: "2026-12-20T10:00:00Z", closed_at: null,
};

beforeEach(() => {
  calls.length = 0;
  admin = true;
  items = [draft, { ...draft, id: "inc_2", title: "Wrong refusals", status: "open", serious: true, source: "manual", report_due: "2027-01-04T10:00:00Z" }];
});
afterEach(cleanup);

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><OrgIncidents /></QueryClientProvider>);
}

it("lists the register and warns when a serious incident still has to be reported", async () => {
  show();
  const table = await screen.findByTestId("incidents");
  expect(within(table).getByText("a rollback")).toBeTruthy();
  expect(within(table).getByRole("alert").textContent).toContain("Serious: report it by");
  fireEvent.change(screen.getByLabelText("status filter"), { target: { value: "draft" } });
  await screen.findByTestId("incidents");
  expect(calls.map((c) => c[1])).toContain("/org/incidents?limit=200&status=draft");
});

it("opens a draft and records an incident", async () => {
  show();
  const [edit] = await screen.findAllByRole("button", { name: "Edit" });
  fireEvent.click(edit);
  const form = screen.getByRole("form", { name: "incident" });
  expect([...within(form).getByLabelText("status").querySelectorAll("option")].map((o) => o.textContent)).toEqual(["draft", "open", "dismissed"]);
  fireEvent.change(within(form).getByLabelText("status"), { target: { value: "open" } });
  fireEvent.change(within(form).getByLabelText("root cause"), { target: { value: "a prompt change" } });
  await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Save" })); });
  const [method, path, body] = calls.find((c) => c[0] === "PATCH")!;
  expect([method, path]).toEqual(["PATCH", "/org/incidents/inc_1"]);
  expect(body).toMatchObject({ status: "open", root_cause: "a prompt change", reported_at: null, authority_ref: null });

  fireEvent.change(screen.getByLabelText("incident title"), { target: { value: "Leaked a phone number" } });
  fireEvent.change(screen.getByLabelText("incident severity"), { target: { value: "high" } });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Record" })); });
  expect(calls.find((c) => c[0] === "POST")).toEqual([
    "POST", "/org/incidents", { title: "Leaked a phone number", description: "", severity: "high", serious: false },
  ]);
});

it("does not close a serious incident before it was reported, and is read-only below admin", async () => {
  show();
  const edits = await screen.findAllByRole("button", { name: "Edit" });
  fireEvent.click(edits[1]);
  const form = screen.getByRole("form", { name: "incident" });
  fireEvent.change(within(form).getByLabelText("status"), { target: { value: "closed" } });
  expect(within(form).getByRole("button", { name: "Save" })).toHaveProperty("disabled", true);
  fireEvent.change(within(form).getByLabelText("reported on"), { target: { value: "2027-01-02" } });
  expect(within(form).getByRole("button", { name: "Save" })).toHaveProperty("disabled", false);
  cleanup();

  admin = false;
  show();
  fireEvent.click((await screen.findAllByRole("button", { name: "Details" }))[0]);
  expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  expect(screen.queryByRole("form", { name: "new incident" })).toBeNull();
  expect(nextStatuses("closed")).toEqual(["closed", "open"]);
});

it("says when there is nothing to list, and offers no report date to come", async () => {
  items = [];
  show();
  expect(await screen.findByText("No incident is recorded.")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("status filter"), { target: { value: "closed" } });
  expect(await screen.findByText("No incident is closed.")).toBeTruthy();
  cleanup();
  items = [draft];
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  const date = screen.getByLabelText("reported on") as HTMLInputElement;
  fireEvent.change(date, { target: { value: "2099-01-01" } });
  expect(date.checkValidity()).toBe(false);
});
