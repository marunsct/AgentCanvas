import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Command } from "../ir/commands";
import { normalize } from "../ir/model";

const requests: { path: string; method: string; json?: unknown; version?: number }[] = [];
let refuse: { status: number; message: string } | null = null;
const wfOut = (version: number) => ({
  id: "wf_1", project_id: "prj_default", version, ir_hash: "h", diagnostics: [], layout: {},
  inverse: [{ op: "UpdateMeta", name: "a" }],
  ir: { id: "wf_1", name: "proposed", state: { channels: [] }, nodes: [], edges: [] },
});

vi.mock("../api/client", () => {
  class ApiError extends Error {
    constructor(public status: number, message: string) { super(message); }
  }
  return {
    ApiError,
    apiFetch: vi.fn(async (path: string, opts: { method?: string; json?: unknown; version?: number } = {}) => {
      const method = opts.method ?? "GET";
      requests.push({ path, method, json: opts.json, version: opts.version });
      if (path.endsWith("/accept")) {
        if (refuse) throw new ApiError(refuse.status, refuse.message);
        return { workflow: wfOut((opts.version ?? 0) + 1) };
      }
      if (path === "/workflows/wf_1") return wfOut(7);
      if (path.endsWith("/copilot")) return { id: "c", enabled: true, messages: [], proposals: [], pending: null, usage: {}, model: {} };
      return {};
    }),
  };
});
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, ME: { role: "builder" } }));

const { useEditor } = await import("../editor/store");
const { useCopilot } = await import("./copilot");

function open() {
  useEditor.setState({
    workflowId: "wf_1", version: 1, pending: [], inflight: false, notice: null, undoStack: [], redoStack: [],
    wf: normalize({ id: "wf_1", name: "a", state: { channels: [] }, nodes: [], edges: [] } as never),
  });
  const commands = [{ op: "UpdateMeta", name: "proposed" } as Command, { op: "UpdateMeta", description: "d" } as Command];
  useCopilot.setState({
    workflowId: "wf_1", error: null, selection: { changes: new Set([0]), tests: new Set(), notes: true, files: new Set(), triggers: new Set([1]) },
    conversation: { pending: { id: "p1", status: "pending", stale: false, commands } } as never,
  });
}

describe("accepting a Copilot proposal (C4: all or nothing)", () => {
  beforeEach(() => { requests.length = 0; refuse = null; });

  it("sends the ticked changes in one request and shows the saved draft as one undo step", async () => {
    open();
    await useCopilot.getState().accept();
    expect(requests.filter((r) => r.method === "POST")).toEqual([expect.objectContaining({
      path: "/workflows/wf_1/copilot/proposals/p1/accept", version: 1,
      json: { commands: [0], tests: [], notes: true, files: [], triggers: [1] },
    })]); // the editor no longer saves the commands itself before recording the decision
    const editor = useEditor.getState();
    expect(editor.version).toBe(2);
    expect(editor.wf?.name).toBe("proposed");
    expect(editor.undoStack).toEqual([[{ op: "UpdateMeta", name: "a" }]]);
    expect(useCopilot.getState().error).toBeNull();
  });

  it("leaves the canvas as it was when the server refuses, and loads the latest draft after a conflict", async () => {
    open();
    refuse = { status: 409, message: "scripts/x.py changed since the proposal" };
    await useCopilot.getState().accept();
    expect(useCopilot.getState().error).toContain("changed since the proposal");
    expect(useEditor.getState().version).toBe(7); // reloaded, so Accept can be pressed again on the latest
    expect(useEditor.getState().undoStack).toEqual([]);
    expect(useCopilot.getState().resend).toBe(false); // nothing to send again: that would ask the model once more
  });

  it("takes a double press of Accept, in the panel or on the canvas, as one", async () => {
    open();
    await Promise.all([useCopilot.getState().accept(), useCopilot.getState().accept(), useCopilot.getState().reject()]);
    expect(requests.filter((r) => r.method === "POST").map((r) => r.path)).toEqual(["/workflows/wf_1/copilot/proposals/p1/accept"]);
    expect(useCopilot.getState().error).toBeNull(); // the second was refused: "modified by someone else"
    expect(useCopilot.getState().deciding).toBe(false); // the next proposal can be accepted
    expect(useCopilot.getState().conversation?.pending).toBeNull();
  });
});
