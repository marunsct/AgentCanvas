// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { exampleRun, outcome, selectionProblem, sinceFor } from "./runs";

const thread = (id: string, workflow_id: string) => ({
  id, workflow_id, workflow_name: workflow_id, status: "idle", title: "", runs: 1, created_at: "", updated_at: "",
  last_started_at: "2026-10-29T10:00:00Z", last_ended_at: "2026-10-29T10:00:01Z",
});
const state = { threads: [thread("th1", "wf_a"), thread("th2", "wf_a"), thread("th3", "wf_b")] };
const runs: Record<string, { id: string; status: string }[]> = {
  th1: [{ id: "r1a", status: "success" }, { id: "r1b", status: "error" }], // the last good one is added
  th2: [{ id: "r2", status: "success" }],
  th3: [{ id: "r3", status: "success" }],
};
const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "builder" } }));
apiFetch.mockImplementation(async (path: string) => {
  if (path.startsWith("/threads?")) return { items: state.threads, next_cursor: null };
  if (/^\/threads\/[^/]+\/runs$/.test(path)) return runs[path.split("/")[2]];
  if (path.endsWith("/datasets")) return [{ id: "ds1", name: "golden", examples: 3, version: 1, splits: {} }];
  if (path.includes("/workflows")) return { items: [] };
  return {};
});

const { POLL_MS, RunsPage, refreshEvery } = await import("./RunsPage");

function Address() {
  return <output data-testid="address">{useLocation().search}</output>;
}

afterEach(() => { cleanup(); apiFetch.mockClear(); });

function renderPage(at = "/runs") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[at]}><RunsPage /><Address /></MemoryRouter></QueryClientProvider>);
}

describe("run helpers", () => {
  it("adds a conversation's last run that has a recording", () => {
    expect(exampleRun([{ id: "a", status: "success" }, { id: "b", status: "error" }])).toBe("a");
    expect(exampleRun([{ id: "a", status: "interrupted" }, { id: "b", status: "success" }])).toBe("b");
    expect(exampleRun([{ id: "a", status: "error" }, { id: "b", status: "cancelled" }])).toBeUndefined();
  });
  it("wants conversations of one workflow", () => {
    expect(selectionProblem([])).toMatch(/Pick/);
    expect(selectionProblem(["a", "b"])).toMatch(/different workflows/);
    expect(selectionProblem(["a", "a"])).toBeNull();
  });
});

describe("how a conversation ended", () => {
  it("says stopped, not done, when its last run was cancelled", () => {
    expect(outcome({ status: "idle", last_status: "cancelled" })).toBe("stopped");
    expect(outcome({ status: "idle", last_status: "success" })).toBe("done");
    expect(outcome({ status: "idle" })).toBe("done"); // a server without last_status
    expect(outcome({ status: "error", last_status: "error" })).toBe("error");
  });

  it("can be filtered for stopped ones", async () => {
    state.threads = [{ ...thread("th9", "wf_a"), last_status: "cancelled" } as never];
    renderPage();
    expect((await screen.findByTestId("runs")).textContent).toContain("stopped");
    fireEvent.change(screen.getByLabelText("filter by status"), { target: { value: "stopped" } });
    await vi.waitFor(() => expect(apiFetch.mock.calls.some(([p]) => String(p).includes("status=stopped"))).toBe(true));
    state.threads = [thread("th1", "wf_a"), thread("th2", "wf_a"), thread("th3", "wf_b")];
  });
});

describe("Runs filters", () => {
  it("are in the address: a reload, and Back from a run, keep them", async () => {
    renderPage("/runs?status=error&when=7d");
    await vi.waitFor(() => expect(apiFetch.mock.calls.some(([p]) => /status=error&since=/.test(String(p)))).toBe(true));
    expect((screen.getByLabelText("filter by status") as HTMLSelectElement).value).toBe("error");
    fireEvent.change(screen.getByLabelText("filter by status"), { target: { value: "running" } });
    fireEvent.change(screen.getByLabelText("filter by date"), { target: { value: "" } });
    await vi.waitFor(() => expect(screen.getByTestId("address").textContent).toBe("?status=running"));
  });

  it("not known to this page are left out", async () => {
    renderPage("/runs?status=junk&when=ever");
    await screen.findByTestId("runs");
    expect(apiFetch.mock.calls.some(([p]) => /junk|since=/.test(String(p)))).toBe(false);
  });
});

describe("Runs date filter", () => {
  it("turns a choice into the since the API takes", () => {
    const now = new Date("2026-10-29T12:00:00Z");
    expect(sinceFor("", now)).toBeUndefined();
    expect(sinceFor("24h", now)).toBe("2026-10-28T12:00:00.000Z");
    expect(sinceFor("7d", now)).toBe("2026-10-22T12:00:00.000Z");
    expect(sinceFor("30d", now)).toBe("2026-09-29T12:00:00.000Z");
  });

  it("asks the server only for conversations since then", async () => {
    renderPage();
    await screen.findByLabelText("select conversation th1");
    expect(apiFetch.mock.calls.some(([p]) => String(p).startsWith("/threads?") && String(p).includes("since="))).toBe(false);
    apiFetch.mockClear();
    await act(async () => { fireEvent.change(screen.getByLabelText("filter by date"), { target: { value: "7d" } }); });
    const asked = apiFetch.mock.calls.map(([p]) => String(p)).find((p) => p.startsWith("/threads?"))!;
    const since = new URL(asked, "http://x").searchParams.get("since")!;
    const days = (Date.now() - new Date(since).getTime()) / 86_400_000;
    expect(days).toBeGreaterThan(6.99);
    expect(days).toBeLessThan(7.01);
  });
});

describe("RunsPage: add runs as dataset examples", () => {
  it("sends the last finished run of each chosen conversation to the chosen dataset", async () => {
    renderPage();
    fireEvent.click(await screen.findByLabelText("select conversation th1"));
    fireEvent.click(screen.getByLabelText("select conversation th2"));
    await screen.findByRole("option", { name: /golden/ });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Add these runs as examples" })); });
    expect(apiFetch).toHaveBeenCalledWith("/datasets/ds1/examples/from-runs", { method: "POST", json: { run_ids: ["r1a", "r2"] } });
    expect(screen.queryByLabelText("add to a dataset")).toBeNull(); // the selection is cleared once added
  });

  it("says when the chosen conversations belong to different workflows", async () => {
    renderPage();
    fireEvent.click(await screen.findByLabelText("select conversation th1"));
    fireEvent.click(screen.getByLabelText("select conversation th3"));
    expect(screen.getByText(/different workflows/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add these runs as examples" })).toBeNull();
  });
});

describe("RunsPage freshness", () => {
  const page = (...status: string[]) => ({ items: status.map((s, i) => ({ ...thread(`t${i}`, "wf_a"), status: s })), next_cursor: null });

  it("reads the list again every few seconds only while a conversation is running", () => {
    expect(refreshEvery([page("idle", "error")])).toBe(false);
    expect(refreshEvery([page("idle"), page("running")])).toBe(POLL_MS);
    expect(refreshEvery(undefined)).toBe(false);
  });

  it("has a Refresh button that reads the list again", async () => {
    renderPage();
    await screen.findByLabelText("select conversation th1");
    apiFetch.mockClear();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "refresh the runs" })); });
    expect(apiFetch.mock.calls.some(([p]) => String(p).startsWith("/threads?"))).toBe(true);
  });

  it("says how to fix a failed conversation's error", async () => {
    const before = state.threads;
    state.threads = [{ ...thread("th9", "wf_a"), status: "error", last_error: "AnthropicConnectionError: Connection error." } as typeof before[number]];
    try {
      renderPage();
      expect((await screen.findByTestId("error-fix")).textContent).toMatch(/^How to fix: /);
    } finally {
      state.threads = before;
    }
  });
});

it("does not say that a test which ended at a question waits for a person: it is in nobody's Inbox", async () => {
  const before = state.threads;
  const asked = (id: string, source: string) => ({ ...thread(id, "wf_a"), status: "interrupted", source });
  state.threads = [asked("t1", "test"), asked("t2", "form")];
  try {
    renderPage();
    expect(await screen.findAllByText("ended at a question")).toHaveLength(1);
    expect(screen.getAllByText("waiting for a person").filter((e) => e.tagName !== "OPTION")).toHaveLength(1);
  } finally {
    state.threads = before;
  }
});
