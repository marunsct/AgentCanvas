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
