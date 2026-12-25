// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const thread = { id: "th_1", workflow_id: "wf_1", status: "error", title: "Ticket run", runs: 1, created_at: "", updated_at: "",
  last_error: "AnthropicConnectionError: Connection error.", last_started_at: null, last_ended_at: null };
const apiFetch = vi.fn(async (path: string): Promise<unknown> => (path.startsWith("/threads?") ? { items: [thread], next_cursor: null } : []));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: (p: string) => apiFetch(p) }));

const { RunHistory } = await import("./RunHistory");
const { useRun } = await import("./runStore");
const { useEditor } = await import("../editor/store");
const { useUi } = await import("../editor/ui");

beforeEach(() => {
  useEditor.setState({ workflowId: "wf_1" });
  useRun.setState({ threadId: null, running: false, starting: false });
});
afterEach(cleanup);

function mount() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><RunHistory /></QueryClientProvider>);
}

describe("the editor's History tab", () => {
  it("opens a run from the keyboard: each row has a button, not only a clickable row", async () => {
    mount();
    const open = await screen.findByRole("button", { name: "Ticket run" });
    open.focus();
    expect(document.activeElement).toBe(open);
    fireEvent.click(open); // what Enter or Space does on a button
    expect(useRun.getState().threadId).toBe("th_1");
    expect(useUi.getState().dock).toBe("timeline");
    expect(screen.getByTestId("error-fix").textContent).toMatch(/^How to fix: /);
  });

  it("opens nothing while a run is going on", async () => {
    useRun.setState({ running: true });
    mount();
    expect(((await screen.findByRole("button", { name: "Ticket run" })) as HTMLButtonElement).disabled).toBe(true);
  });
});
