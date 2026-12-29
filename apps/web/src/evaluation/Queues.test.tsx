// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

let added: string[] = [];
const queue = () => ({
  id: "aq1", workflow_id: "wf1", name: "Triage", rubric: [{ name: "helpful", scale: 5 }], rules: {}, reviewers_per_item: 1,
  progress: { total: added.length, pending: added.length, done: 0 },
});
vi.mock("../api/client", () => ({
  ApiError: class extends Error {},
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: { run_ids: string[] } }) => {
    if (init?.method === "POST") { added = init.json!.run_ids; return added; }
    if (path === "/workflows/wf1/annotation-queues") return [queue()];
    if (path === "/annotation-queues/aq1") return queue();
    if (path.startsWith("/threads")) return { items: [
      { id: "t1", last_run_id: "run_exp", status: "idle", source: "test", title: "An experiment's run" },
      { id: "t2", last_run_id: "run_api", status: "idle", source: "api", title: "A caller's run" },
    ] };
    return [];
  }),
}));
vi.mock("../api/session", () => ({ can: () => true }));

const { Queues } = await import("./Queues");

beforeEach(() => { added = []; });
afterEach(cleanup);

it("offers runs people can review, and counts the ones added at once", async () => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter><Queues wfId="wf1" /></MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Review" }));
  fireEvent.click(await screen.findByLabelText(/A caller's run/));
  expect(screen.queryByText("An experiment's run")).toBeNull(); // no recording: a reviewer saw {} and {}
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Add 1 run" })); });
  expect(added).toEqual(["run_api"]);
  expect(await screen.findByText("0 of 1")).toBeTruthy(); // the queue's own row said "0 of 0" until a reload
});

it("shows a run of the queue that is open, scored on that queue's rubric, without the last one's refusal", async () => {
  const { apiFetch } = await import("../api/client");
  const usual = vi.mocked(apiFetch).getMockImplementation()!;
  const q = (id: string, criterion: string) => ({ ...queue(), id, name: id, rubric: [{ name: criterion, scale: 2 }] });
  const queues: Record<string, ReturnType<typeof q>> = { qa: q("qa", "helpful"), qb: q("qb", "polite") };
  const item = (id: string) => ({ id, run_id: `run_${id}`, thread_id: "t", reason: "failed", run_status: "error", scores: [], annotations: [], input: {}, output: {}, created_at: "2026-12-01T09:00:00Z", reviewed_by_me: false });
  vi.mocked(apiFetch).mockImplementation((async (path: string, init?: { method?: string }) => {
    if (init?.method === "POST") throw new Error("already reviewed");
    if (path === "/workflows/wf1/annotation-queues") return Object.values(queues);
    if (path.includes("/items?")) return path.includes("qa") ? [item("a1"), item("a2")] : [item("b1")];
    if (path.startsWith("/annotation-queues/")) return queues[path.split("/")[2]];
    if (path.startsWith("/annotation-items/")) return item(path.split("/")[2]);
    return path.startsWith("/threads") ? { items: [] } : [];
  }) as never);
  try {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><MemoryRouter><Queues wfId="wf1" /></MemoryRouter></QueryClientProvider>);
    fireEvent.click((await screen.findAllByRole("button", { name: "Review" }))[0]);
    const runs = await screen.findAllByTitle("failed");
    fireEvent.click(runs[0]);
    fireEvent.click(await screen.findByLabelText("yes"));
    fireEvent.click(screen.getByRole("button", { name: "Submit review" }));
    expect(await screen.findByText("already reviewed")).toBeTruthy();
    fireEvent.click(runs[1]);
    expect(await screen.findByText(/Run run_a2/)).toBeTruthy();
    expect(screen.queryByText("already reviewed")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Review" })); // the other queue
    expect(await screen.findByRole("radiogroup", { name: "polite" })).toBeTruthy();
    expect(await screen.findByText(/Run run_b1/)).toBeTruthy(); // was run_a2, to be scored as polite
  } finally { vi.mocked(apiFetch).mockImplementation(usual); }
});
