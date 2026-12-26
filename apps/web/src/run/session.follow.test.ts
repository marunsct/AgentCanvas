import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { normalize } from "../ir/model";
import type { RunEvent } from "./events";

/** Following a run whose stream was lost, asked about on another server, or stopped: the ends that are not a success. */
type Read = (path: string, onEvent: (e: RunEvent) => void, signal: AbortSignal) => Promise<void>;
const post = vi.hoisted(() => vi.fn());
const get = vi.hoisted(() => vi.fn());
const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("./sse", () => ({
  postStream: (path: string, _body: unknown, onEvent: (e: RunEvent) => void, signal: AbortSignal) => post(path, onEvent, signal),
  getStream: get,
}));
vi.mock("../api/client", async (original) => ({ ...(await original<typeof import("../api/client")>()), apiFetch }));
vi.stubGlobal("requestAnimationFrame", (fn: () => void) => setTimeout(fn, 0) as unknown as number);
vi.stubGlobal("cancelAnimationFrame", (id: number) => clearTimeout(id));

const { cancelRun, continueRun, editState, POLL_FOR_MS, POLL_MS, showOutcome, stopStreaming, stopWaiting } = await import("./session");
const { ApiError } = await import("../api/client");
const { useRun } = await import("./runStore");
const { useEditor } = await import("../editor/store");

const run = () => useRun.getState();
const started: RunEvent = { type: "RUN_STARTED", runId: "run_1", threadId: "t1", workflowId: "wf_1", seq: 1 };
const says = (...events: RunEvent[]): Read => async (_p, onEvent) => { for (const e of events) onEvent(e); };
const elsewhere = () => get.mockRejectedValueOnce(new ApiError(404, { detail: "running on another server" }));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  for (const m of [post, get, apiFetch]) m.mockReset();
  useEditor.setState({ wf: normalize({ id: "wf_1", name: "w", state: { channels: [] } }), breakpoints: [] });
  useRun.setState({ threadId: "t1", runId: null, running: false, starting: false, stopping: false, error: null, status: {}, warnings: [], interrupts: [], interrupt: null, finalOutput: null, breakpoint: false });
});
afterEach(() => { stopStreaming(); vi.useRealTimers(); });

async function go(): Promise<void> {
  const done = continueRun();
  await vi.runAllTimersAsync();
  await done;
}

describe("a run that went on on another server", () => {
  beforeEach(() => { post.mockImplementation(says(started, { type: "STEP_STARTED", stepName: "a", canvas_node_id: "n1", seq: 2 })); elsewhere(); });

  it("shows why it failed, with what it used, and its step as stopped", async () => {
    apiFetch.mockResolvedValue({ id: "run_1", status: "error", error: "no key", tokens_in: 5 });
    await go();
    expect(run()).toMatchObject({ running: false, error: "no key", status: { n1: "stopped" }, usage: { input_tokens: 5, output_tokens: 0 } });
  });

  it("says that it was stopped", async () => {
    apiFetch.mockResolvedValue({ id: "run_1", status: "cancelled" });
    await go();
    expect(run().error).toBe("Stopped: the run was cancelled");
  });

  it("asks again after a blip, and shows the question it waits with", async () => {
    const pause = { id: "i1", kind: "approval", canvas_node_id: "n1", payload: {} };
    let asked = 0;
    apiFetch.mockImplementation(async (path: string) => {
      if (path === "/threads/t1") return { values: {}, interrupts: [pause] };
      if (++asked === 1) throw new TypeError("Failed to fetch");
      return { id: "run_1", status: "interrupted" };
    });
    await go();
    expect(run()).toMatchObject({ running: false, error: null, interrupts: [pause] });
  });

  it("says it ended even when its conversation cannot be read", async () => {
    apiFetch.mockImplementation(async (path: string) => {
      if (path === "/runs/run_1") return { id: "run_1", status: "success" };
      throw new ApiError(500, {});
    });
    await go();
    expect(run()).toMatchObject({ running: false, error: null, finalOutput: {} });
  });

  it("is not asked about any more once the editor is left", async () => {
    apiFetch.mockResolvedValue({ id: "run_1", status: "running" });
    const done = continueRun();
    await vi.advanceTimersByTimeAsync(1000 + 2 * POLL_MS);
    const before = apiFetch.mock.calls.length;
    expect(before).toBeGreaterThan(1);
    stopStreaming();
    await vi.advanceTimersByTimeAsync(10 * POLL_MS);
    await done;
    expect(apiFetch.mock.calls.length).toBe(before);
    expect(run().error).toBeNull(); // leaving is not losing the connection
  });
});

describe("a stream that keeps dropping", () => {
  it("starts its waits again whenever it delivered something, and applies nothing twice", async () => {
    post.mockImplementation(says(started, { type: "TEXT_MESSAGE_CONTENT", canvas_node_id: "n1", message_id: "m", delta: "a", seq: 2 }));
    let n = 2;
    get.mockImplementation(async (path: string, onEvent: (e: RunEvent) => void) => {
      expect(path).toBe(`/runs/run_1/events?after=${n}`);
      onEvent({ type: "TEXT_MESSAGE_CONTENT", canvas_node_id: "n1", message_id: "m", delta: "again", seq: n }); // repeated by the server
      if (n === 16) onEvent({ type: "RUN_FINISHED", threadId: "t1", outcome: "success", seq: 17 }); // more drops than there are waits
      else onEvent({ type: "TEXT_MESSAGE_CONTENT", canvas_node_id: "n1", message_id: "m", delta: "b", seq: ++n });
    });
    await go();
    expect(run()).toMatchObject({ running: false, error: null, output: { n1: `a${"b".repeat(14)}` } });
  });

  it("asks for the stream again after a server error, rather than only how the run is going", async () => {
    post.mockImplementation(says(started));
    get.mockRejectedValueOnce(new ApiError(502, { detail: "bad gateway" }));
    get.mockImplementationOnce(says({ type: "RUN_FINISHED", threadId: "t1", outcome: "success", seq: 2 }));
    await go();
    expect(run()).toMatchObject({ running: false, error: null });
    expect(get).toHaveBeenCalledTimes(2);
    expect(apiFetch).not.toHaveBeenCalledWith("/runs/run_1");
  });

  it("leaves the colours of the steps alone when only the connection went", async () => {
    post.mockImplementation(says(started, { type: "STEP_STARTED", stepName: "a", canvas_node_id: "n1", seq: 2 }));
    get.mockRejectedValue(new TypeError("Failed to fetch"));
    await go();
    expect(run()).toMatchObject({ status: { n1: "running" }, running: false });
    expect(run().error).toMatch(/Connection lost/);
  });

  it("whose run never began is told as it is, without following anything", async () => {
    post.mockRejectedValue(new ApiError(409, { detail: "this conversation is busy" }));
    await go();
    expect(run()).toMatchObject({ error: "this conversation is busy", running: false, starting: false });
    expect(get).not.toHaveBeenCalled();
  });
});

describe("Stop", () => {
  it("does nothing without a run, and ends 'Stopping…' for one that had ended by itself", async () => {
    expect(await cancelRun()).toBe(false);
    expect(apiFetch).not.toHaveBeenCalled();
    useRun.setState({ runId: "run_1", running: true });
    apiFetch.mockResolvedValueOnce({ cancelled: false });
    expect(await cancelRun()).toBe(true);
    expect(run().stopping).toBe(false);
  });

  it("of a wait says when there was nothing left to stop, and why it failed", async () => {
    useRun.setState({ runId: "run_1", status: { n1: "interrupted" }, interrupts: [{ id: "i1" } as never] });
    apiFetch.mockRejectedValueOnce(new ApiError(403, { detail: "not yours" }));
    await stopWaiting();
    expect(run()).toMatchObject({ interrupts: [{ id: "i1" }], error: null, warnings: ["Could not stop the wait: not yours"] });
    apiFetch.mockResolvedValueOnce({ cancelled: false });
    await stopWaiting();
    expect(run()).toMatchObject({ interrupts: [], error: "This run is no longer waiting" });
  });
});

describe("a conversation opened from Runs", () => {
  it("whose last run was stopped says so; one that ended well shows no error", async () => {
    apiFetch.mockResolvedValueOnce([{ id: "run_x", status: "cancelled" }]);
    await showOutcome("t1");
    expect(run()).toMatchObject({ runId: "run_x", error: "Stopped: the run was cancelled" });
    useRun.setState({ error: null });
    apiFetch.mockResolvedValueOnce([{ id: "run_y", status: "success" }]);
    await showOutcome("t1");
    expect(run()).toMatchObject({ runId: "run_y", error: null });
  });

  it("is followed while its run goes on, until another one is opened", async () => {
    apiFetch.mockImplementation(async (path: string) => (path === "/threads/t1/runs" ? [{ id: "run_g", status: "running" }] : []));
    let deliver!: (e: RunEvent) => void;
    let end!: () => void;
    get.mockImplementation((_p: string, onEvent: (e: RunEvent) => void) => { deliver = onEvent; return new Promise<void>((r) => { end = r; }); });
    const showing = showOutcome("t1");
    await vi.waitFor(() => expect(deliver).toBeDefined());
    deliver({ type: "STEP_STARTED", stepName: "a", canvas_node_id: "n1" });
    await vi.runAllTimersAsync();
    expect(run()).toMatchObject({ runId: "run_g", running: true, status: { n1: "running" } });
    useRun.setState({ threadId: "t2", status: {} });
    deliver({ type: "STEP_FINISHED", stepName: "a", canvas_node_id: "n1", status: "ok" } as RunEvent);
    await vi.runAllTimersAsync();
    end();
    await showing;
    expect(run()).toMatchObject({ running: false, status: {} });
  });

  it("is still followed when its stream is cut while the run goes on", async () => {
    let status = "running";
    apiFetch.mockImplementation(async (path: string) => {
      if (path === "/threads/t1/runs") return [{ id: "run_g", status: "running" }];
      if (path === "/runs/run_g") return { id: "run_g", status };
      return { values: {}, interrupts: [] };
    });
    get.mockImplementation(says({ type: "STEP_STARTED", stepName: "a", canvas_node_id: "n1" })); // then a proxy closes it: no end
    const showing = showOutcome("t1");
    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(run()).toMatchObject({ running: true, runId: "run_g" }); // the panel said nothing was running, and Stop was gone
    status = "success";
    await vi.advanceTimersByTimeAsync(POLL_MS);
    await showing;
    expect(run()).toMatchObject({ running: false, error: null });
  });

  it("lets go of the panel when the run reads as running for ever (its server is gone)", async () => {
    apiFetch.mockImplementation(async (path: string) => (path === "/threads/t1/runs" ? [{ id: "run_g", status: "running" }] : { id: "run_g", status: "running" }));
    elsewhere();
    const showing = showOutcome("t1");
    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(run().running).toBe(true);
    await vi.advanceTimersByTimeAsync(POLL_FOR_MS + POLL_MS);
    await showing;
    expect(run().running).toBe(false); // Run can be pressed again
  });

  it("whose runs cannot be read is left as it is", async () => {
    apiFetch.mockRejectedValue(new TypeError("Failed to fetch"));
    await showOutcome("t1");
    expect(run()).toMatchObject({ runId: null, error: null });
  });
});

describe("a state edit", () => {
  it("keeps the questions it did not withdraw, even when the conversation cannot be read again", async () => {
    useRun.setState({ interrupts: [{ id: "i1" }, { id: "i2" }] as never, runSeq: 3 });
    apiFetch.mockResolvedValueOnce({ withdrawn: ["i1"] }).mockRejectedValue(new TypeError("Failed to fetch"));
    await editState(undefined, { x: 1 }, "n1");
    expect(apiFetch.mock.calls[0]).toEqual(["/threads/t1/state", { method: "POST", json: { values: { x: 1 }, as_node: "n1", checkpoint_id: undefined } }]);
    expect(run()).toMatchObject({ interrupts: [{ id: "i2" }], interrupt: { id: "i2" }, runSeq: 4 });
  });

  it("that is refused says so to its form and changes nothing", async () => {
    useRun.setState({ interrupts: [{ id: "i1" }] as never });
    apiFetch.mockRejectedValue(new ApiError(422, { detail: "x must be a number" }));
    await expect(editState("cp", {})).rejects.toThrow("x must be a number");
    expect(run().interrupts).toHaveLength(1);
  });
});
