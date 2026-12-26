// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, ME: { role: "builder" } }));
const apiFetch = vi.fn();
vi.mock("../api/client", async (original) => ({ ...(await original<object>()), apiFetch }));

const { ApiError } = await import("../api/client");
const { useEditor } = await import("../editor/store");
const { CodePanel } = await import("./CodePanel");
afterEach(cleanup);
const show = (error: Error) => {
  apiFetch.mockRejectedValue(error);
  useEditor.setState({ workflowId: "wf_1", irHash: "h" });
  render(<QueryClientProvider client={new QueryClient()}><CodePanel /></QueryClientProvider>);
};

it("lists what is wrong with the workflow when that is why there is no code", async () => {
  show(new ApiError(422, { detail: "E001 …", errors: [{ code: "E001", message: "'ask' needs a ChatModel" }] }));
  expect(await screen.findByText(/once the workflow has no errors/)).toBeTruthy();
  expect(screen.getByText(/needs a ChatModel/)).toBeTruthy();
});

it("says what failed when the server could not make the code, and offers to try again", async () => {
  show(new ApiError(500, { title: "Internal error" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/Internal error/);
  expect(screen.queryByText(/once the workflow has no errors/)).toBeNull(); // it blamed the workflow
  expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
});
