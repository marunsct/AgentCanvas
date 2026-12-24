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
const PAGE = {
  models: [MODEL, OWN], approval: { listed: false, models: [], blocked: [], mode: "block" },
  settings: { unpriced: "ignore", unpriced_price: null },
};
const calls: { path: string; method?: string; json?: unknown }[] = [];
apiFetch.mockImplementation(async (path: string, init?: { method?: string; json?: unknown }) => {
  calls.push({ path, ...init });
  if (path === "/org/models" && !init?.method) return PAGE;
  if (path === "/org/models" && init?.method === "PUT") return { ...OWN, ...(init.json as object) };
  if (path === "/org/models/approval" || path === "/org/models/settings") return PAGE;
  throw new Error(`unexpected ${path}`);
});

const { OrgModels, modelBody, modelDraft, NEW_MODEL } = await import("./OrgModels");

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

  it("shows the registry read-only to a role that cannot change it", async () => {
    admin.is = false;
    renderIt();
    expect(await screen.findByText("GPT-5 mini")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add a model of your own" })).toBeNull();
    expect(screen.queryByRole("button", { name: "approve openai:gpt-5-mini" })).toBeNull();
  });
});
