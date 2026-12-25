// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string) => (path.includes("/workflows")
    ? { items: [{ id: "wf_1", name: "Support triage", version: 1, updated_at: "2026-12-01T00:00:00Z" }], next_cursor: null } : [])),
}));
const { EvaluationIndex } = await import("./EvaluationIndex");
afterEach(cleanup);

it("lists each workflow with its evaluation and red team one click away", async () => {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><EvaluationIndex /></MemoryRouter></QueryClientProvider>);
  expect((await screen.findByTestId("evaluate-wf_1")).getAttribute("href")).toBe("/workflows/wf_1/evaluation");
  expect(screen.getByTestId("red-team-wf_1").getAttribute("href")).toBe("/workflows/wf_1/evaluation?tab=experiments&red_team=1");
});
