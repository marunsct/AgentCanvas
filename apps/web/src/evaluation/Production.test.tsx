// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const posts: [string, unknown][] = [];
let builder = true;
let online: unknown[] = [];

vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method === "POST") {
      posts.push([path, init.json]);
      return { queued: 3, already: 2, unmatched: 0, dropped: 0, backlog: 3 };
    }
    if (path === "/workflows/wf1/deployments") return [{ id: "d1", environment: "prod", semver: "1.0.0", active: true }];
    if (path === "/deployments/d1/online-evaluators") return online;
    return [];
  }),
}));
vi.mock("../api/session", () => ({ can: () => builder }));

const { Production } = await import("./Production");

beforeEach(() => {
  posts.length = 0;
  builder = true;
  online = [{ id: "oev1", evaluator: "greets", sampling: 1, filter: { status: null, metadata: {} }, window_minutes: 60, min_samples: 5 }];
});
afterEach(cleanup);

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter><Production wfId="wf1" /></MemoryRouter></QueryClientProvider>);
}

it("queues the last week's unscored runs and says how many", async () => {
  show();
  await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Score past runs" })); });
  expect(posts).toEqual([["/deployments/d1/scores/backfill", { days: 7 }]]);
  expect((await screen.findByTestId("backfill")).textContent).toContain(
    "3 runs of the last 7 days queued to be scored, 2 scored or waiting already.",
  );
});

it("offers it only to builders, and only once an evaluator scores the deployment", async () => {
  builder = false;
  show();
  expect(await screen.findByText("greets")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Score past runs" })).toBeNull();
  cleanup();
  builder = true;
  online = [];
  show();
  expect(await screen.findByText("No online evaluators: production runs are not scored.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Score past runs" })).toBeNull();
});
