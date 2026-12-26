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
