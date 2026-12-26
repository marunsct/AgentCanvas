// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, it, vi } from "vitest";

const { ApiError } = vi.hoisted(() => ({ ApiError: class extends Error { constructor(public status: number, m: string) { super(m); } } }));
vi.mock("../api/client", () => ({
  ApiError,
  apiFetch: vi.fn(async (path: string) => {
    if (path === "/workflows/wf_1") return { name: "Mine" };
    throw new ApiError(path.endsWith("wf_down") ? 503 : 404, "no");
  }),
}));
const { KnownWorkflow } = await import("./KnownWorkflow");

afterEach(cleanup);

const at = (id: string) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[`/workflows/${id}/evaluation`]}>
      <Routes><Route path="/workflows/:id/evaluation" element={<KnownWorkflow><p>the page</p></KnownWorkflow>} /></Routes>
    </MemoryRouter>
  </QueryClientProvider>,
);

it("shows a workflow's page only when there is such a workflow", async () => {
  at("wf_nope");
  expect((await screen.findByTestId("not-found")).textContent).toContain("Workflow not found");
  expect(screen.queryByText("the page")).toBeNull();
  cleanup();
  for (const id of ["wf_1", "wf_down"]) { // a server that is down is the page's to say
    at(id);
    await new Promise((r) => setTimeout(r, 5));
    expect(screen.getByText("the page")).toBeTruthy();
    cleanup();
  }
});
