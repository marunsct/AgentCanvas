// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { BatchOut } from "../api/generated";

const calls: { path: string; init?: RequestInit }[] = [];
let items: BatchOut[] = [];
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: RequestInit) => {
    calls.push({ path, init });
    return path.includes("/batches?") ? { items, next_cursor: null } : {};
  }),
  apiDownload: vi.fn(),
}));

const { LiveBatches } = await import("./LiveBatches");

afterEach(() => { cleanup(); calls.length = 0; items = []; });

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><LiveBatches /></QueryClientProvider>);
}

const batch: BatchOut = {
  id: "bat_9", app_id: "dep_1", title: "Greeter", name: "march.csv", status: "running", total: 10, concurrency: 4,
  counts: { success: 6, error: 1, running: 3 }, created_at: "2026-12-24T10:00:00Z", started_by: "usr_2",
};

describe("Live bulk runs", () => {
  it("shows nothing when the project has no bulk runs", async () => {
    const { container } = show();
    await waitFor(() => expect(calls.length).toBe(1));
    expect(container.textContent).toBe("");
  });

  it("lists every bulk run of the project's apps and stops one through the builder's route", async () => {
    items = [batch];
    show();
    const row = await screen.findByTestId("live-batch-bat_9");
    expect(row.textContent).toContain("Greeter");
    expect(row.textContent).toContain("6 done · 3 running · 1 failed (of 10)");
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/batches/bat_9/cancel" && c.init?.method === "POST")).toBe(true));
  });
});
