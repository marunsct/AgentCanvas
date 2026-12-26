// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

let spaces = ["prefs/ada"];
const admin = { is: true };
const apiFetch = vi.fn(async (path: string): Promise<unknown> => {
  if (path.startsWith("/memory/namespaces")) return spaces.map((s) => ({ namespace: s, parts: s.split("/") }));
  if (path.includes("/workflows")) return { items: [{ id: "wf_01", name: "Support triage" }], next_cursor: null };
  return [];
});
vi.mock("../api/client", () => ({ apiFetch }));
vi.mock("../api/session", () => ({ useCan: () => true, can: () => true, useCanOrg: () => admin.is }));

const { MemoryPage, SEARCH_DELAY_MS } = await import("./MemoryPage");

afterEach(() => { spaces = ["prefs/ada"]; admin.is = true; cleanup(); apiFetch.mockClear(); vi.useRealTimers(); });

const searches = () => apiFetch.mock.calls.map(([p]) => p).filter((p) => p.startsWith("/memory/items"));

describe("MemoryPage", () => {
  it("searches once the typing pauses, not on every key", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><MemoryRouter><MemoryPage /></MemoryRouter></QueryClientProvider>);
    const box = await screen.findByLabelText("search memories");
    expect(searches()).toEqual(["/memory/items?namespace=prefs%2Fada"]);
    vi.useFakeTimers();
    for (const typed of ["t", "te", "tea"]) {
      fireEvent.change(box, { target: { value: typed } });
      await act(async () => { vi.advanceTimersByTime(100); });
    }
    expect(searches()).toHaveLength(1); // still typing
    await act(async () => { vi.advanceTimersByTime(SEARCH_DELAY_MS); });
    vi.useRealTimers();
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
    expect(searches()).toEqual(["/memory/items?namespace=prefs%2Fada", "/memory/items?namespace=prefs%2Fada&q=tea"]);
  });

  const show = () => render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><MemoryPage /></MemoryRouter></QueryClientProvider>);

  it("names the workflow a space belongs to, and keeps the id of one it does not know", async () => {
    spaces = ["memories/workflow/wf_01", "memories/workflow/wf_02"];
    show();
    expect((await screen.findByRole("button", { name: "memories/workflow/Support triage" })).title).toBe("memories/workflow/wf_01");
    expect(screen.getByRole("button", { name: "memories/workflow/wf_02" })).toBeTruthy();
    expect(searches()).toEqual(["/memory/items?namespace=memories%2Fworkflow%2Fwf_01"]); // still asked for by its id
  });

  it("tells someone who sees only their own memories that others may be there", async () => {
    spaces = [];
    admin.is = false;
    show();
    expect((await screen.findByTestId("memory-empty")).textContent).toContain("shown to administrators");
    cleanup();
    admin.is = true;
    show();
    expect((await screen.findByTestId("memory-empty")).textContent).toContain("Nothing has been remembered yet");
  });

  it("wraps a long value instead of widening the page (Tables, the Workspace and an app's result too)", async () => {
    const fs = await import("node:fs" as string); // jsdom lays nothing out: the rules that keep it inside
    const css: string = fs.readFileSync("src/styles.css", "utf8");
    for (const layout of ["memory-layout", "workspace-layout"]) {
      const columns = [...css.matchAll(new RegExp(`\\.${layout} \\{[^}]*grid-template-columns: ([^;}]+)`, "g"))].map((m) => m[1].trim());
      expect(columns).toEqual(["260px minmax(0, 1fr)", "minmax(0, 1fr)"]); // a plain 1fr grows with its content
    }
    expect(css).toMatch(/\.memory-table pre \{[^}]*overflow-wrap: anywhere/);
    expect(css).toMatch(/\.app-result, \.app-chat-log \{ overflow-wrap: anywhere/);
  });
});
