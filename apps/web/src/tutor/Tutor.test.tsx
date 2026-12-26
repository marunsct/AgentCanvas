// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { WF } from "../ir/model";

vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string) => (path.includes("/setup") ? { done: true, default_model: { model: "ollama:qwen3", base_url: null } } : [])),
}));

const { useEditor } = await import("../editor/store");
const { useRun } = await import("../run/runStore");
const { resumeTarget, startTour, Tutor } = await import("./Tutor");

const empty = { id: "wf_t", name: "t", kind: "workflow", nodes: [], edges: [], resources: [], state: { channels: [] } } as unknown as WF;

afterEach(() => { cleanup(); localStorage.clear(); });

async function renderTutor(wf: WF, start = true) {
  const dispatch = vi.fn();
  useEditor.setState({ wf, dispatch });
  if (start) startTour(wf.id);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter><Tutor /></MemoryRouter></QueryClientProvider>);
  await act(async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 2)); });
  return dispatch;
}

describe("Tutor", () => {
  it("gives an empty workflow the ready-to-run starter with the project's model, once", async () => {
    const dispatch = await renderTutor(empty);
    expect(dispatch).toHaveBeenCalledTimes(1);
    const cmds = dispatch.mock.calls[0][0] as { op: string; resource?: { config: unknown } }[];
    expect(cmds.map((c) => c.op)).toEqual(["SetChannels", "AddNode", "Connect", "Connect", "AddResource", "Connect"]);
    expect(cmds.find((c) => c.op === "AddResource")?.resource?.config).toEqual({ model: "ollama:qwen3", use_project_model: true }); // no null base_url
    expect(screen.getByTestId("tutor-step").textContent).toBe("Run your first workflow");
  });

  it("resumes at the step reached after leaving the editor", async () => {
    const started = { ...empty, nodes: [{ id: "n_ask", type: "core.llm", name: "ask_ai", config: { prompt: "x" } }] } as unknown as WF;
    await renderTutor(started);
    expect(screen.getByTestId("tutor-step").textContent).toBe("Run your first workflow");
    act(() => useRun.setState({ runSeq: useRun.getState().runSeq + 1, error: null })); // the first run finished
    expect(screen.getByTestId("tutor-step").textContent).toBe("Give it another data field");
    cleanup(); // back to Home, then to the workflow again
    await renderTutor(started, false);
    expect(screen.getByTestId("tutor-step").textContent).toBe("Give it another data field");
  });

  it("goes back to the guided build under way, or the one an earlier click made, rather than make another", () => {
    const list = [{ id: "wf_a", name: "Support bot" }, { id: "wf_old", name: "My first workflow" }];
    expect(resumeTarget(list)).toBe("wf_old");
    startTour("wf_a");
    expect(resumeTarget(list)).toBe("wf_a");
    expect(resumeTarget([{ id: "wf_b", name: "other" }])).toBeNull(); // its workflow was deleted
  });

  it("folds to its title bar and back, and stays on the step", async () => {
    await renderTutor(empty);
    expect(screen.getByTestId("tutor").textContent).toContain("Do:");
    fireEvent.click(screen.getByRole("button", { name: "fold the guided build" }));
    expect(screen.getByTestId("tutor").textContent).not.toContain("Do:");
    expect(screen.getByTestId("tutor-step").textContent).toBe("Run your first workflow");
    fireEvent.click(screen.getByRole("button", { name: "unfold the guided build" }));
    expect(screen.getByTestId("tutor").textContent).toContain("Do:");
  });

  it("leaves a workflow that already has blocks as it is", async () => {
    const built = { ...empty, nodes: [{ id: "n1", type: "core.set", name: "s", config: {} }] } as unknown as WF;
    expect(await renderTutor(built)).not.toHaveBeenCalled();
  });
});
