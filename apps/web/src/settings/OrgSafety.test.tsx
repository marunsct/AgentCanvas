// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const admin = vi.hoisted(() => ({ is: true }));
const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../api/session", () => ({ can: () => admin.is, canOrg: () => admin.is, useCan: () => admin.is, useCanOrg: () => admin.is, usePermission: () => admin.is, ME: { role: "admin" } }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn(), confirmDialog: vi.fn(async () => true) }));

const OPTIONS = {
  stages: [{ value: "input", label: "what people send in" }, { value: "output", label: "what the AI sends out" },
    { value: "tool_result", label: "what tools give an agent" }, { value: "retrieval", label: "what knowledge searches find" }],
  providers: [{ value: "pii", label: "Personal data (built in)" }, { value: "moderation", label: "Harmful content (built in)" },
    { value: "presidio", label: "Microsoft Presidio" }],
  actions: [{ value: "block", label: "Stop it" }, { value: "redact", label: "Hide what was found" }, { value: "flag", label: "Note it and go on" }],
  pii_types: [{ value: "email", label: "e-mail address" }, { value: "person_name", label: "name" }],
  pii_defaults: ["email", "phone"], moderation_categories: [{ value: "violence", label: "violence" }],
  azure_categories: ["Hate"], presidio_entities: ["PERSON"], draft: "draft", can_redact: ["pii", "presidio", "bedrock", "webhook"],
};
const CONNECTION = {
  id: "gcn_1", name: "Presidio", provider: "presidio", provider_label: "Microsoft Presidio", config: { endpoint: "https://p.example.com" },
  secrets_set: ["token"], needs: null, status: "ok", status_detail: null, used_by: [], created_at: "", updated_at: "",
};
const saved: { body?: unknown; path?: string } = {};
apiFetch.mockImplementation(async (path: string, init?: { method?: string; json?: unknown }) => {
  if (init?.method === "POST" || init?.method === "PUT" || init?.method === "PATCH") {
    saved.path = path; saved.body = init.json;
    return { id: "ogd_1", ...(init.json as object), provider_label: "x", connection_name: null, created_at: "", updated_at: "" };
  }
  if (path === "/org/guards/options") return OPTIONS;
  if (path === "/org/guards") return [];
  if (path === "/org/guard-connections") return [CONNECTION];
  if (path === "/org/settings") return { offered_environments: ["staging", "production"] };
  if (path === "/projects") return [{ id: "prj_default", name: "Default" }];
  if (path.startsWith("/org/guards/events")) {
    return { since: "", counts: [{ guard: "No e-mail", source: "org", stage: "input", outcome: "blocked", count: 3 }], events: [] };
  }
  throw new Error(`unexpected ${path}`);
});

const { OrgSafety, connectionBody, NEW_CONNECTION } = await import("./OrgSafety");

afterEach(() => { cleanup(); apiFetch.mockClear(); admin.is = true; saved.body = undefined; });

function renderIt() {
  render(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><OrgSafety /></QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("Settings › Organisation › Safety", () => {
  it("asks for what the guards decided only for who may read it", async () => {
    renderIt();
    expect(await screen.findByRole("region", { name: "guard decisions" })).toBeTruthy();
    cleanup(); apiFetch.mockClear();
    admin.is = false;
    renderIt();
    expect(await screen.findByText(/Your role can see the guards/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: "guard decisions" })).toBeNull();
    expect(apiFetch.mock.calls.some(([p]) => String(p).startsWith("/org/guards/events"))).toBe(false);
  });

  it("adds a guard from pickers, no JSON", async () => {
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Add a guard" }));
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "No e-mail" } });
    fireEvent.change(screen.getByLabelText("Checks"), { target: { value: "input" } });
    fireEvent.click(screen.getByLabelText("e-mail address"));
    fireEvent.click(screen.getByLabelText("Hide what was found"));
    await waitFor(() => expect(screen.getByLabelText("staging")).toBeTruthy());
    fireEvent.click(screen.getByLabelText("production"));
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Add guard" })); });
    expect(saved.path).toBe("/org/guards");
    expect(saved.body).toEqual({
      name: "No e-mail", description: "", stage: "input", provider: "pii", connection_id: null, settings: { types: ["email"] },
      action: "redact", environments: ["production"], projects: [], fail_open: false, enabled: true,
    });
  });

  it("an outside service needs its connection, and a check that cannot hide what it finds cannot redact", async () => {
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Add a guard" }));
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Names" } });
    fireEvent.change(screen.getByLabelText("With"), { target: { value: "moderation" } });
    expect((screen.getByLabelText(/Hide what was found/) as HTMLInputElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("With"), { target: { value: "presidio" } });
    const add = screen.getByRole("button", { name: "Add guard" }) as HTMLButtonElement;
    expect(add.disabled).toBe(true);
    await waitFor(() => expect(screen.getByRole("option", { name: "Presidio" })).toBeTruthy());
    fireEvent.change(screen.getByLabelText("Connection"), { target: { value: "gcn_1" } });
    fireEvent.click(screen.getByText(/Let the text through/));
    await act(async () => { fireEvent.click(add); });
    expect(saved.body).toMatchObject({ provider: "presidio", connection_id: "gcn_1", settings: {}, fail_open: true });
  });

  it("shows the guard connections without their keys, and counts decisions by guard", async () => {
    renderIt();
    expect(await screen.findByText("Tested: works")).toBeTruthy();
    expect((await screen.findByTestId("count-No e-mail-blocked")).textContent).toBe("3");
  });

  it("keeps the choice of what to list where nothing was decided that way", async () => {
    const usual = apiFetch.getMockImplementation()!;
    const event = { id: "e1", at: "2026-12-01T09:00:00Z", guard: "No e-mail", source: "org", stage: "input", outcome: "blocked", categories: [], run_id: null };
    apiFetch.mockImplementation(async (path: string, init?: object) => (path.startsWith("/org/guards/events")
      ? { since: "", counts: [], events: path.includes("outcome=error") ? [] : [event] } : usual(path, init)));
    try {
      renderIt();
      fireEvent.change(await screen.findByLabelText("Show"), { target: { value: "error" } });
      expect(await screen.findByText("None of these in the last seven days.")).toBeTruthy();
      fireEvent.change(screen.getByLabelText("Show"), { target: { value: "" } }); // was gone, until the page was loaded again
      expect(await screen.findByRole("cell", { name: "No e-mail" })).toBeTruthy();
    } finally { apiFetch.mockImplementation(usual); }
  });

  it("does not show what one guard said of a text under another guard's name", async () => {
    const usual = apiFetch.getMockImplementation()!;
    const guard = (id: string, name: string) => ({ id, name, stage: "output", provider: "pii", provider_label: "x", action: "block", enabled: true });
    apiFetch.mockImplementation(async (path: string, init?: object) => (path === "/org/guards" ? [guard("g1", "First"), guard("g2", "Second")]
      : path.endsWith("/try") ? { outcome: "pass", categories: [], reasons: [], text: "" } : usual(path, init)));
    try {
      renderIt();
      fireEvent.click(await screen.findByRole("button", { name: "try First" }));
      fireEvent.change(screen.getByLabelText("sample text"), { target: { value: "hello" } });
      fireEvent.click(screen.getByRole("button", { name: "Check it" }));
      expect(await screen.findByText("Passed", { selector: "strong" })).toBeTruthy();
      fireEvent.click(screen.getByRole("button", { name: "try Second" }));
      expect(screen.getByRole("form", { name: "try Second" })).toBeTruthy();
      expect(screen.queryByText("Passed", { selector: "strong" })).toBeNull();
    } finally { apiFetch.mockImplementation(usual); }
  });

  it("sends only the service's settings and the keys typed", () => {
    const bedrock = connectionBody({ ...NEW_CONNECTION, name: "AWS", provider: "bedrock", guardrail_id: "gr1", access_key_id: "AKID", secret_access_key: "S" });
    expect(bedrock).toEqual({
      name: "AWS", provider: "bedrock", config: { region: "us-east-1", guardrail_id: "gr1", guardrail_version: "DRAFT" },
      secret: { access_key_id: "AKID", secret_access_key: "S" },
    });
    const hook = connectionBody({ ...NEW_CONNECTION, name: "Ours", provider: "webhook", url: " https://c.example.com ", privateNetwork: true, timeout: "10" });
    expect(hook).toEqual({ name: "Ours", provider: "webhook", config: { url: "https://c.example.com", allow_private_network: true, timeout_s: 10 }, secret: {} });
  });

  it("a member who is not an admin only reads", async () => {
    admin.is = false;
    renderIt();
    expect(await screen.findByText(/an admin can add, change or delete them/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add a guard" })).toBeNull();
  });
});
