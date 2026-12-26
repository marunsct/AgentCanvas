import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: vi.fn() }));
vi.mock("../run/sse", () => ({ postStream: vi.fn() }));
import { apiFetch } from "../api/client";
import { postStream } from "../run/sse";
import { ALLOWED_REAL_RUNS, toolLabel, useCopilot } from "./copilot";

const preview = { id: "wf_1", name: "w", nodes: [{ id: "n_greet", type: "core.llm", name: "greet" }], edges: [], resources: [] };
const conversation = (pending: unknown) => ({
  id: "cpc_1", enabled: true, messages: [], brief: null, proposals: [], pending, usage: {}, token_cap: 1000,
  model: { model: "anthropic:claude-haiku-4-5", origin: "Copilot settings" },
});

describe("Copilot store", () => {
  afterEach(() => vi.mocked(apiFetch).mockReset());

  it("previews an open proposal on the canvas, and not a stale or decided one", async () => {
    const diff = { added: ["n_greet"], changed: [], removed: [] };
    vi.mocked(apiFetch).mockResolvedValueOnce(conversation({ id: "p1", status: "pending", stale: false, diff, preview, summary: "s" }));
    await useCopilot.getState().load("wf_1");
    expect(useCopilot.getState().ghost?.diff.added).toEqual(["n_greet"]);
    expect(useCopilot.getState().ghost?.workflow.nodes[0].id).toBe("n_greet");

    vi.mocked(apiFetch).mockResolvedValueOnce(conversation({ id: "p1", status: "pending", stale: true, summary: "s" }));
    await useCopilot.getState().load("wf_1");
    expect(useCopilot.getState().ghost).toBeNull();
  });

  it("Stop asks the server to end the turn, then closes the stream", async () => {
    let signal: AbortSignal | undefined;
    vi.mocked(postStream).mockImplementation((_path, _body, _onEvent, s) => {
      signal = s;
      return new Promise<void>((_resolve, reject) => s?.addEventListener("abort", () => reject(new Error("aborted"))));
    });
    vi.mocked(apiFetch).mockResolvedValue(conversation(null));
    await useCopilot.getState().load("wf_1");
    const sending = useCopilot.getState().send("what does it do?", "ask");
    await vi.waitFor(() => expect(signal).toBeDefined());
    vi.mocked(apiFetch).mockClear();
    vi.mocked(apiFetch).mockImplementation(async (path) => {
      expect(signal?.aborted).toBe(false); // the server is asked first: the answer is saved before the stream closes
      return (String(path).endsWith("/stop") ? { stopped: true } : conversation(null)) as never;
    });
    useCopilot.getState().stop();
    await sending;
    expect(vi.mocked(apiFetch).mock.calls[0]).toEqual(["/workflows/wf_1/copilot/stop", { method: "POST" }]);
    expect(signal?.aborted).toBe(true);
    expect(useCopilot.getState().busy).toBe(false);
  });

  it("starts one turn on a double-click of Send, even while the edits are being saved", async () => {
    const { useEditor } = await import("../editor/store");
    let saved!: () => void;
    const flush = vi.fn(() => new Promise<void>((r) => { saved = r; }));
    const realFlush = useEditor.getState().flush;
    useEditor.setState({ flush });
    vi.mocked(postStream).mockReset();
    vi.mocked(postStream).mockResolvedValue(undefined);
    vi.mocked(apiFetch).mockResolvedValue(conversation(null));
    try {
      await useCopilot.getState().load("wf_1");
      const first = useCopilot.getState().send("one", "ask");
      const second = useCopilot.getState().send("one", "ask"); // the second click lands while the first flushes
      saved();
      await Promise.all([first, second]);
      expect(postStream).toHaveBeenCalledTimes(1);
      expect(useCopilot.getState().busy).toBe(false);
    } finally {
      useEditor.setState({ flush: realFlush });
    }
  });

  it("keeps the error of a failed answer on screen after the conversation reloads", async () => {
    vi.mocked(postStream).mockReset();
    vi.mocked(apiFetch).mockResolvedValue(conversation(null));
    await useCopilot.getState().load("wf_1");
    vi.mocked(postStream).mockRejectedValueOnce(new Error("The model server did not answer."));
    await useCopilot.getState().send("build it", "build");
    expect(useCopilot.getState().error).toBe("The model server did not answer."); // it was wiped by the reload
    expect(useCopilot.getState().last).toEqual({ text: "build it", mode: "build" }); // so "Try again" can resend it
    expect(useCopilot.getState().resend).toBe(true);

    vi.mocked(postStream).mockImplementationOnce(async (_p, _b, onEvent) => { onEvent({ type: "error", message: "Out of credit." } as never); });
    await useCopilot.getState().send("build it", "build");
    expect(useCopilot.getState().error).toBe("Out of credit."); // an error the model's stream reports, too

    vi.mocked(postStream).mockResolvedValueOnce(undefined);
    await useCopilot.getState().send("again", "build");
    expect(useCopilot.getState().error).toBeNull(); // the next answer starts clean
  });

  it("says the server cannot be reached, not the browser's own words for it", async () => {
    vi.mocked(postStream).mockReset();
    vi.mocked(apiFetch).mockResolvedValue(conversation(null));
    await useCopilot.getState().load("wf_1");
    vi.mocked(postStream).mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await useCopilot.getState().send("build it", "build");
    expect(useCopilot.getState().error).toMatch(/cannot be reached/);
    expect(useCopilot.getState().resend).toBe(true);
  });

  it("allowing real test runs carries the turn on instead of sending the whole request again", async () => {
    vi.mocked(postStream).mockReset();
    vi.mocked(postStream).mockResolvedValue(undefined);
    vi.mocked(apiFetch).mockResolvedValue(conversation(null));
    await useCopilot.getState().load("wf_1");
    await useCopilot.getState().send("Build a greeter and test it with real models", "build");
    await useCopilot.getState().allowRealRuns();
    const [, body] = vi.mocked(postStream).mock.calls[1];
    expect(body).toEqual({ text: ALLOWED_REAL_RUNS, mode: "build", allow_real_runs: true });
  });

  it("names tools in plain words", () => {
    expect(toolLabel("propose_changes")).toBe("Proposed changes");
    expect(toolLabel("export_plan")).toBe("Checked what an export needs");
    expect(toolLabel("something_new")).toBe("something_new");
  });
});
