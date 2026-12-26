// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn(async (_path: string, _init?: { method?: string; json?: unknown }) => [] as unknown);
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: (p: string, i?: { method?: string; json?: unknown }) => apiFetch(p, i) }));
vi.mock("../api/session", () => ({ useCan: () => true, can: () => true }));

const { TestsPanel } = await import("./TestsPanel");
const { useEditor } = await import("../editor/store");
const { useInputDrafts } = await import("../run/InputForm");
const { normalize } = await import("../ir/model");

afterEach(cleanup);

it("runs the tests against a saved version, or the draft", async () => {
  apiFetch.mockImplementation(async (path) => path.endsWith("/versions") ? [{ id: "ver_2", semver: "1.1.0" }]
    : path.endsWith("/run") ? { passed: 1, failed: 0 } : [{ id: "tc1", name: "greets", last_result: null }]);
  useEditor.setState({ wf: normalize({ id: "wf_1", name: "triage", state: { channels: [] } }), flush: async () => undefined });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><TestsPanel /></QueryClientProvider>);
  const pick = await screen.findByLabelText("run the tests against");
  fireEvent.click(await screen.findByRole("button", { name: "▶ Run tests" }));
  await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/test-cases/run", { method: "POST", json: {} }));
  await screen.findByTestId("test-summary");
  fireEvent.change(pick, { target: { value: "ver_2" } });
  expect(screen.queryByTestId("test-summary")).toBeNull(); // that was the draft's
  fireEvent.click(screen.getByRole("button", { name: "▶ Run tests" }));
  await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/test-cases/run", { method: "POST", json: { version: "ver_2" } }));
  apiFetch.mockImplementation(async () => []);
});

describe("a new test case (HELP-10)", () => {
  it("is typed in the workflow's input form, filled with what the Run tab tried, and says what the run must do", async () => {
    useInputDrafts.setState({ byWf: { wf_1: { ticket: "The site is down" } } });
    useEditor.setState({ wf: normalize({ id: "wf_1", name: "triage", state: { channels: [{ name: "ticket", type: { type: "string" }, io: "in" }] } }) });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><TestsPanel /></QueryClientProvider>);
    fireEvent.click(screen.getByText("+ New test case from an input"));
    const add = screen.getByRole("button", { name: "Add test case" }) as HTMLButtonElement;
    expect(add.disabled).toBe(true); // no name yet
    fireEvent.change(screen.getByLabelText("test case name"), { target: { value: "outage waits for a manager" } });
    expect((screen.getByLabelText(/^ticket/) as HTMLTextAreaElement).value).toBe("The site is down");
    fireEvent.change(screen.getByLabelText("what the run must do"), { target: { value: "interrupted" } });
    fireEvent.click(add);
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/test-cases", {
      method: "POST", json: { name: "outage waits for a manager", input: { ticket: "The site is down" }, expect: { status: "interrupted" } },
    }));
  });
});

describe("Record as test", () => {
  it("records a run of this workflow once for a double click", async () => {
    apiFetch.mockClear();
    useEditor.setState({ wf: normalize({ id: "wf_1", name: "triage" }) });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><TestsPanel /></QueryClientProvider>);
    fireEvent.change(screen.getByLabelText("record run id"), { target: { value: " run_abcdef123 " } });
    const button = screen.getByRole("button", { name: "Record as test" });
    fireEvent.click(button, { detail: 1 });
    fireEvent.click(button, { detail: 2 });
    const posts = () => apiFetch.mock.calls.filter(([, init]) => init?.method === "POST");
    await waitFor(() => expect(posts()).toEqual([["/runs/run_abcdef123/test-case", { method: "POST", json: { name: "recorded def123", workflow_id: "wf_1" } }]]));
  });
});
