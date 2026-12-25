// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const sent: unknown[] = [];
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method === "PUT") { sent.push(init.json); return init.json; }
    if (path === "/org/queue") {
      return {
        limit: 10, running: 4, waiting: 3, oldest_wait_s: 125,
        projects: [
          { project_id: "prj_a", name: "Team A", running: 3, waiting: 3, oldest_wait_s: 125, max_concurrent_runs: 3 },
          { project_id: "prj_b", name: "Team B", running: 1, waiting: 0, oldest_wait_s: null, max_concurrent_runs: null },
        ],
      };
    }
    return { max_concurrent_runs: 2 };
  }),
}));
vi.mock("../api/queries", () => ({ PROJECT_ID: "prj_a", PROJECT_NAME: "Team A" }));
vi.mock("../api/session", () => ({ useCanOrg: () => true }));
vi.mock("../ui/dialog", () => ({ toast: () => {} }));

const { OrgRunQueue, ProjectRunLimit, runLimitOf } = await import("./RunQueue");

afterEach(() => { cleanup(); sent.length = 0; });
const wrap = (node: React.ReactNode) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>
);

describe("the run queue (OPS-4)", () => {
  it("shows each project's runs going and waiting, and its longest wait", async () => {
    render(wrap(<OrgRunQueue />));
    expect((await screen.findByTestId("queue-summary")).textContent).toBe(
      "4 going, 3 waiting, the longest for 2 min (the organisation runs 10 at once)",
    );
    expect(screen.getByText("Team A").closest("tr")?.textContent).toBe("Team A332 min3 at once");
    expect(screen.getByText("Team B").closest("tr")?.textContent).toBe("Team B10–none");
  });

  it("saves the project's own limit, and an emptied one as none", async () => {
    render(wrap(<ProjectRunLimit />));
    const field = await screen.findByLabelText("Runs at once") as HTMLInputElement;
    expect(field.value).toBe("2");
    fireEvent.change(field, { target: { value: "" } });
    await act(async () => { fireEvent.click(screen.getByText("Save")); });
    expect(sent).toEqual([{ max_concurrent_runs: null }]);
  });

  it("reads a typed limit", () => {
    expect(runLimitOf("3")).toBe(3);
    expect(runLimitOf("")).toBeNull();
    expect(runLimitOf("0")).toBeNull();
    expect(runLimitOf("1.5")).toBeNull();
  });
});
