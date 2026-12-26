// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const admin = vi.hoisted(() => ({ is: true }));
const apiFetch = vi.hoisted(() => vi.fn());
const confirmDialog = vi.hoisted(() => vi.fn(async () => true));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../api/session", () => ({ can: () => admin.is, canOrg: () => admin.is, useCan: () => admin.is, useCanOrg: () => admin.is }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn(), confirmDialog }));

const MODEL = {
  id: "openai:gpt-5-mini", label: "GPT-5 mini", provider: "openai", provider_label: "OpenAI", custom: false, entry_id: null,
  price_in_per_mtok: 0.25, price_out_per_mtok: 2, price_cache_read_per_mtok: null, price_cache_write_per_mtok: null,
  priced_by: "catalogue", context_window: null, vision: true, tools: true, reasoning: true, retires: null, retired: false,
  replacement: null, region: null, zero_retention: null, notes: "", approved: true, approved_by: null, blocked: false,
  blocked_by: null, own: null, updated_at: null,
};
const OWN = {
  ...MODEL, id: "ollama:acme", label: "Acme", provider: "ollama", custom: true, entry_id: "omd_1", priced_by: null,
  price_in_per_mtok: null, price_out_per_mtok: null, region: "eu",
  own: { label: "Acme", region: "eu", price_cache_read_per_mtok: 0.1, notes: "ours" },
};
let page: Record<string, unknown> | null = null;
const PAGE = {
  models: [MODEL, OWN], approval: { listed: false, models: [], blocked: [], mode: "block" },
  settings: { unpriced: "ignore", unpriced_price: null },
};
const STATS = {
  latency_days: 14, quality_days: 30, min_calls: 10, min_scores: 10,
  models: [{ model: "openai:gpt-5-mini", calls: 40, latency_ms: 1234, timed: 40, scores: 20, pass_rate: 0.9, compared: ["fastest", "best_quality"] }],
};
const RETIRING_REPORT = {
  workflows: 2,
  models: [{
    model: "openai:gpt-5-mini", label: "GPT-5 mini", retires: "2027-03-01", retired: false, replacement: "openai:gpt-5.5",
    projects: [{ project_id: "prj_1", name: "Support" }],
    workflows: [
      { workflow_id: "wf_1", workflow_name: "Triage", project_id: "prj_1", project_name: "Support", blocks: ["m", "n (backup)"], follows_project_model: false, environments: ["prod"] },
      { workflow_id: "wf_2", workflow_name: "Old", project_id: "prj_1", project_name: "Support", blocks: [], follows_project_model: false, environments: ["prod"] },
    ],
  }],
};
const calls: { path: string; method?: string; json?: unknown }[] = [];
apiFetch.mockImplementation(async (path: string, init?: { method?: string; json?: unknown }) => {
  calls.push({ path, ...init });
  if (path === "/org/models" && !init?.method) return page ?? PAGE;
  if (path === "/org/models" && init?.method === "PUT") return { ...OWN, ...(init.json as object) };
  if (path === "/org/models/approval" || path === "/org/models/settings") return PAGE;
  if (path === "/org/models/stats") return STATS;
  if (path === "/org/models/retiring") return RETIRING_REPORT;
  if (path === "/org/models/retiring/replace") {
    return { model: "openai:gpt-5-mini", replacement: "openai:gpt-5.5", workflows: 1, blocks: 1, following: 0, skipped: [] };
  }
  throw new Error(`unexpected ${path}`);
});

const { OrgModels, modelBody, modelDraft, NEW_MODEL, measured, draftsToChange } = await import("./OrgModels");

afterEach(() => { cleanup(); calls.length = 0; admin.is = true; confirmDialog.mockClear(); });

function renderIt() {
  render(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><OrgModels /></QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("Settings › Organisation › Models", () => {
  it("lists the models with their price and status, and says no approved list is kept", async () => {
    renderIt();
    expect(await screen.findByText("GPT-5 mini")).toBeTruthy();
    expect(screen.getByTestId("approval-summary").textContent).toContain("every model is allowed");
    expect(screen.getAllByText("Approved").length).toBe(2);
    expect(document.querySelector(".badge")?.textContent).toContain("your own");
  });

  it("asks before the first approval starts a list, then approves on the one list", async () => {
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "approve openai:gpt-5-mini" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/org/models/approval")).toBe(true));
    expect(confirmDialog).toHaveBeenCalledOnce();
    expect(calls.find((c) => c.path === "/org/models/approval")?.json).toEqual({ model_id: "openai:gpt-5-mini", approved: true });
  });

  it("adds a model of the organisation's own with numbers, not text", async () => {
    renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Add a model of your own" }));
    fireEvent.change(screen.getByLabelText("model id"), { target: { value: "Ollama:Support" } });
    fireEvent.change(screen.getByLabelText("input price"), { target: { value: "0" } });
    fireEvent.change(screen.getByLabelText("output price"), { target: { value: "0" } });
    fireEvent.change(screen.getByLabelText("zero retention"), { target: { value: "yes" } });
    fireEvent.click(within(screen.getByRole("form", { name: "model" })).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT" && c.path === "/org/models")).toBe(true));
    const body = calls.find((c) => c.method === "PUT" && c.path === "/org/models")?.json as Record<string, unknown>;
    expect(body).toMatchObject({ model_id: "ollama:support", price_in_per_mtok: 0, price_out_per_mtok: 0, zero_retention: true, region: null });
  });

  it("edits from the organisation's own values, keeping what the form does not show", () => {
    const d = modelDraft(OWN as never);
    expect(d.cache_read).toBe("0.1");
    expect(modelBody(d)).toMatchObject({ model_id: "ollama:acme", label: "Acme", region: "eu", price_cache_read_per_mtok: 0.1, notes: "ours" });
    expect(modelDraft(MODEL as never)).toEqual({ ...NEW_MODEL, model_id: "openai:gpt-5-mini" });
  });

  it("charging models without a price needs the price", async () => {
    renderIt();
    fireEvent.change(await screen.findByLabelText("a model without a price"), { target: { value: "price" } });
    fireEvent.change(screen.getByLabelText("fallback input price"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("fallback output price"), { target: { value: "3" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" }).at(-1)!);
    await waitFor(() => expect(calls.some((c) => c.path === "/org/models/settings")).toBe(true));
    expect(calls.find((c) => c.path === "/org/models/settings")?.json).toEqual({ unpriced: "price", unpriced_price: [1, 3] });
  });

  it("in the enterprise profile, uncounted calls cannot be chosen, and it says why", async () => {
    page = { ...PAGE, settings: { unpriced: "refuse", unpriced_price: null }, ignore_allowed: false };
    renderIt();
    const choice = await screen.findByLabelText("a model without a price");
    expect([...choice.querySelectorAll("option")].map((o) => o.value)).toEqual(["price", "refuse"]);
    expect(screen.getByText(/counts every model call/)).toBeTruthy();
    page = null;
  });

  it("shows the registry read-only to a role that cannot change it", async () => {
    admin.is = false;
    renderIt();
    expect(await screen.findByText("GPT-5 mini")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add a model of your own" })).toBeNull();
    expect(screen.queryByRole("button", { name: "approve openai:gpt-5-mini" })).toBeNull();
    expect(screen.queryByRole("region", { name: "retiring models" })).toBeNull();
    expect(calls.some((c) => c.path === "/org/models/retiring")).toBe(false);  // it names every project's workflows
  });

  it("shows what runs measured of each model", async () => {
    renderIt();
    await waitFor(() => expect(screen.getByTestId("measured-openai:gpt-5-mini").textContent).toBe("1.2 s a call · 90% passed"));
    expect(screen.getByTestId("measured-ollama:acme").textContent).toBe("—");
    expect(measured({ model: "x", calls: 3, latency_ms: 420, timed: 3, scores: 0, pass_rate: null, compared: [] })).toBe("420 ms a call");
  });

  it("lists the workflows that use a retiring model and replaces it in their drafts after asking", async () => {
    renderIt();
    const section = await screen.findByRole("region", { name: "retiring models" });
    expect(within(section).getByTestId("retiring-summary").textContent).toContain("2 workflows use a model that retires");
    expect(within(section).getByText("Triage")).toBeTruthy();
    expect(within(section).getByText("m, n (backup)")).toBeTruthy();
    expect(within(section).getAllByText("prod: publish again").length).toBe(2);
    expect(within(section).getByText(/The model of Support/)).toBeTruthy();
    expect(draftsToChange(RETIRING_REPORT.models[0] as never)).toBe(1);  // the other only in its published version
    fireEvent.click(within(section).getByRole("button", { name: "Replace with openai:gpt-5.5 in 1 draft" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/org/models/retiring/replace")).toBe(true));
    expect(confirmDialog).toHaveBeenCalledOnce();
    expect(calls.find((c) => c.path === "/org/models/retiring/replace")?.json).toEqual({ model: "openai:gpt-5-mini", replacement: "openai:gpt-5.5" });
  });

  it("replaces nothing when the admin says no", async () => {
    confirmDialog.mockImplementationOnce(async () => false);
    renderIt();
    const section = await screen.findByRole("region", { name: "retiring models" });
    fireEvent.click(within(section).getByRole("button", { name: /Replace with/ }));
    await waitFor(() => expect(confirmDialog).toHaveBeenCalledOnce());
    expect(calls.some((c) => c.path === "/org/models/retiring/replace")).toBe(false);
  });

  it("opens a model's form under its row, with the focus in it", async () => {
    renderIt();
    const button = await screen.findByRole("button", { name: "edit openai:gpt-5-mini" });
    fireEvent.click(button);
    const form = screen.getByRole("form", { name: "model" });
    expect(button.closest("tr")!.nextElementSibling!.contains(form)).toBe(true);
    expect(form.contains(document.activeElement)).toBe(true);
    // filtered away, its row is gone: the form stays, with what was typed
    fireEvent.change(screen.getByLabelText("input price"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("find a model"), { target: { value: "acme" } });
    expect((screen.getByLabelText("input price") as HTMLInputElement).value).toBe("3");
    // a model of one's own: at the end, where its button was
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Add a model of your own" }));
    expect(document.activeElement).toBe(screen.getByLabelText("model id"));
  });
});
