// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { WF } from "../ir/model";

vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string) => (path.includes("/setup") ? { done: true, default_model: { model: "ollama:qwen3", base_url: null } } : [])),
}));

const { useEditor } = await import("../editor/store");
const { startTour, Tutor } = await import("./Tutor");

const empty = { id: "wf_t", name: "t", kind: "workflow", nodes: [], edges: [], resources: [], state: { channels: [] } } as unknown as WF;

afterEach(() => { cleanup(); sessionStorage.clear(); });

async function renderTutor(wf: WF) {
  const dispatch = vi.fn();
  useEditor.setState({ wf, dispatch });
  startTour(wf.id);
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

  it("leaves a workflow that already has blocks as it is", async () => {
    const built = { ...empty, nodes: [{ id: "n1", type: "core.set", name: "s", config: {} }] } as unknown as WF;
    expect(await renderTutor(built)).not.toHaveBeenCalled();
  });
});
