import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { normalize } from "../ir/model";
import type { RunEvent } from "./events";

/** What the fake stream delivers before it ends. */
let events: RunEvent[] = [];
vi.mock("./sse", () => ({
  postStream: vi.fn(async (_path: string, _body: unknown, onEvent: (e: RunEvent) => void) => {
    for (const e of events) onEvent(e);
  }),
  getStream: vi.fn(async () => {}),
}));
const apiFetch = vi.hoisted(() => vi.fn(async (_path: string, _init?: object): Promise<unknown> => { throw new TypeError("Failed to fetch"); }));
vi.mock("../api/client", async (original) => ({ ...(await original<typeof import("../api/client")>()), apiFetch }));
vi.stubGlobal("requestAnimationFrame", (fn: () => void) => setTimeout(fn, 0) as unknown as number);
vi.stubGlobal("cancelAnimationFrame", (id: number) => clearTimeout(id));

const { cancelRun, continueRun, editState, forkRun, reattach, resumeRun, showOutcome, startRun, stopWaiting } = await import("./session");
const { ApiError } = await import("../api/client");
const { useRun } = await import("./runStore");
const { useEditor } = await import("../editor/store");
const { getStream, postStream } = await import("./sse");

describe("run stream (W-2)", () => {
  beforeEach(() => useRun.setState({ threadId: "t1", running: false, error: null }));

  it("ends the run when the stream closes without RUN_FINISHED or RUN_ERROR", async () => {
    events = [{ type: "RUN_STARTED", threadId: "t1", workflowId: "wf_1" }]; // then the connection drops
    await continueRun();
    expect(useRun.getState().running).toBe(false); // it used to stay "Running…" until a reload
    expect(useRun.getState().error).toMatch(/Connection lost/);
  });

  it("says nothing when the stream ended the run itself", async () => {
    events = [
      { type: "RUN_STARTED", threadId: "t1", workflowId: "wf_1" },
      { type: "RUN_FINISHED", threadId: "t1", outcome: "success" },
    ];
    await continueRun();
    expect(useRun.getState()).toMatchObject({ running: false, error: null });
  });
});

describe("startRun (W-4)", () => {
  it("starts one server run on a double-click of Run", async () => {
    useEditor.setState({ wf: normalize({ id: "wf_1", name: "w", state: { channels: [] } }), workflowId: null, breakpoints: [] });
    vi.mocked(postStream).mockClear();
    events = [{ type: "RUN_STARTED", threadId: "t1", workflowId: "wf_1" }, { type: "RUN_FINISHED", threadId: "t1", outcome: "success" }];
    await Promise.all([startRun({}), startRun({})]); // the second click lands before the first run's first event
    expect(postStream).toHaveBeenCalledTimes(1);
    expect(useRun.getState().starting).toBe(false);
    await startRun({}); // and Run works again once it has ended
    expect(postStream).toHaveBeenCalledTimes(2);
  });
});

describe("debug aids", () => {
  it("are not sent by a reviewer, who may approve but not debug", async () => {
    const { useMe } = await import("../api/session");
    const { useUi } = await import("../editor/ui");
    const me = useMe.getState().me;
    useEditor.setState({ wf: normalize({ id: "wf_1", name: "w", nodes: [{ id: "n1", type: "core.set", name: "a" }], state: { channels: [] } }),
      pins: { n1: { x: 1 } } });
    useUi.setState({ dryRun: true });
    useMe.setState({ me: { ...me, role: "reviewer" } });
    try {
      useRun.setState({ threadId: "t1", starting: false });
      vi.mocked(postStream).mockClear();
      events = [];
      await resumeRun({ approved: true }, "i1");
      expect(vi.mocked(postStream).mock.calls[0]![1]).toEqual({ value: { approved: true }, interrupt_id: "i1" });
    } finally {
      useMe.setState({ me });
      useUi.setState({ dryRun: false });
      useEditor.setState({ pins: {} });
    }
  });
});

describe("opening another thread during a run", () => {
  it("stops the old stream instead of mixing its events into the new thread", async () => {
    useRun.setState({ threadId: null, running: false, starting: false, error: null });
    vi.mocked(postStream).mockImplementationOnce(async (_p, _b, onEvent) => {
      onEvent({ type: "RUN_STARTED", threadId: "t1", workflowId: "wf_1" });
      await new Promise((r) => setTimeout(r, 5));
      useRun.getState().setThread("t2"); // a History row was clicked
      onEvent({ type: "STEP_STARTED", stepName: "a", canvas_node_id: "n1" });
      onEvent({ type: "RUN_FINISHED", threadId: "t1", outcome: "success", output: { answer: "for t1" } });
    });
    useEditor.setState({ wf: normalize({ id: "wf_1", name: "w", state: { channels: [] } }), breakpoints: [] });
    await startRun({});
    expect(useRun.getState()).toMatchObject({ threadId: "t2", running: false, error: null, finalOutput: null });
    expect(useRun.getState().status).toEqual({});
  });
});

describe("fork", () => {
  it("starts from a clean canvas, not the replaced run's colours, text and costs", async () => {
    useRun.setState({
      threadId: "t1", starting: false, status: { n1: "ok", n2: "error" }, output: { n1: "old answer" },
      metrics: { n1: { tokens: 10, cost: 0.1, priced: true, ms: 5 } },
    });
    events = [{ type: "RUN_STARTED", threadId: "t1", workflowId: "wf_1" }, { type: "STEP_STARTED", stepName: "b", canvas_node_id: "n2" }];
    await forkRun("cp1", {});
    expect(useRun.getState()).toMatchObject({ threadId: "t1", status: { n2: "running" }, output: {}, metrics: {} });
    expect([useRun.getState().status, useRun.getState().output, useRun.getState().metrics]).toEqual([{ n2: "running" }, {}, {}]);
  });
});

describe("approve and continue", () => {
  it("take the paused run's Output away at once, not when the server's first event arrives", async () => {
    for (const act of [() => resumeRun({ approved: true }, "i1"), () => continueRun()]) {
      useRun.setState({ threadId: "t1", running: false, starting: false, finalOutput: { messages: ["paused here"] } });
      let shown: unknown = "unset";
      vi.mocked(postStream).mockImplementationOnce(async () => { shown = useRun.getState().finalOutput; });
      await act();
      expect(shown).toBeNull(); // a real model works for seconds before the first event: it looked finished
    }
  });
});

describe("approve, continue and fork", () => {
  it("send one request on a double-click", async () => {
    useRun.setState({ threadId: "t1", running: false, starting: false });
    events = [{ type: "RUN_STARTED", threadId: "t1", workflowId: "wf_1" }, { type: "RUN_FINISHED", threadId: "t1", outcome: "success" }];
    for (const act of [() => resumeRun({ approved: true }, "i1"), () => continueRun(), () => forkRun("cp1", {})]) {
      vi.mocked(postStream).mockClear();
      await Promise.all([act(), act()]); // the second click lands before the first stream's first event
      expect(postStream).toHaveBeenCalledTimes(1);
      expect(useRun.getState().starting).toBe(false);
    }
  });
});

describe("a dropped run stream", () => {
  const started: RunEvent = { type: "RUN_STARTED", runId: "run_1", threadId: "t1", workflowId: "wf_1", seq: 1 };
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
    useRun.setState({ threadId: "t1", running: false, starting: false, error: null, finalOutput: null });
    vi.mocked(getStream).mockReset();
    apiFetch.mockReset();
  });
  afterEach(() => vi.useRealTimers());

  it("is followed again from the last event it delivered", async () => {
    events = [started, { type: "STEP_STARTED", stepName: "a", canvas_node_id: "n1", seq: 2 }]; // then the connection drops
    vi.mocked(getStream).mockImplementationOnce(async (_path, onEvent) => {
      expect(useRun.getState()).toMatchObject({ running: true, reconnecting: true });
      (onEvent as (e: RunEvent) => void)({ type: "RUN_FINISHED", threadId: "t1", outcome: "success", output: { answer: 42 }, seq: 3 });
    });
    const done = continueRun();
    await vi.runAllTimersAsync();
    await done;
    expect(getStream).toHaveBeenCalledWith("/runs/run_1/events?after=2", expect.any(Function), expect.any(AbortSignal));
    expect(useRun.getState()).toMatchObject({ running: false, reconnecting: false, error: null, finalOutput: { answer: 42 } });
  });

  it("on another server, asks how the run went until it has ended", async () => {
    events = [started];
    vi.mocked(getStream).mockRejectedValueOnce(new ApiError(404, { detail: "run 'run_1' is running on another server" }));
    const status = ["running", "success"];
    apiFetch.mockImplementation(async (path: string) => {
      if (path === "/runs/run_1") return { id: "run_1", status: status.shift(), tokens_in: 3, tokens_out: 4, cost_usd: 0 };
      if (path === "/threads/t1") return { values: { answer: "done", question: "q" }, interrupts: [] };
      throw new Error(path);
    });
    useEditor.setState({ wf: normalize({ id: "wf_1", name: "w", state: { channels: [{ name: "question", io: "in" }, { name: "answer", io: "out" }] } }) });
    const done = continueRun();
    await vi.runAllTimersAsync();
    await done;
    expect(useRun.getState()).toMatchObject({ running: false, error: null, finalOutput: { answer: "done" } });
    expect(useRun.getState().usage).toMatchObject({ input_tokens: 3, output_tokens: 4 });
  });

  it("lets go of a run that reads \"running\" for a quarter of an hour", async () => {
    events = [started];
    vi.mocked(getStream).mockRejectedValueOnce(new ApiError(404, { detail: "running on another server" }));
    apiFetch.mockImplementation(async () => ({ id: "run_1", status: "running" })); // its server stopped: never ends
    const done = continueRun();
    await vi.runAllTimersAsync();
    await done;
    expect(useRun.getState()).toMatchObject({ running: false, reconnecting: false });
    expect(useRun.getState().error).toMatch(/Connection lost/);
  });

  it("gives up after about two minutes and says so", async () => {
    events = [started];
    vi.mocked(getStream).mockRejectedValue(new TypeError("Failed to fetch"));
    const done = continueRun();
    await vi.runAllTimersAsync();
    await done;
    expect(getStream).toHaveBeenCalledTimes(10);
    expect(useRun.getState()).toMatchObject({ running: false, reconnecting: false });
    expect(useRun.getState().error).toMatch(/Connection lost/);
  });
});

describe("a run that cannot be started", () => {
  it("says the API cannot be reached, not \"TypeError: Failed to fetch\"", async () => {
    useRun.setState({ threadId: "t1", running: false, starting: false, error: null });
    vi.mocked(postStream).mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await continueRun();
    expect(useRun.getState().error).toBe("the API cannot be reached — is the server running?");
  });
});

describe("Stop", () => {
  it("shows Stopping… until the run has ended, and says why it could not stop", async () => {
    useRun.setState({ runId: "run_1", running: true, stopping: false, warnings: [] });
    apiFetch.mockResolvedValueOnce({ cancelled: true });
    expect(await cancelRun()).toBe(true);
    expect(useRun.getState().stopping).toBe(true);
    useRun.getState().apply({ type: "RUN_ERROR", message: "Stopped" });
    expect(useRun.getState().stopping).toBe(false);

    useRun.setState({ running: true });
    apiFetch.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await cancelRun()).toBe(false);
    expect(useRun.getState()).toMatchObject({ stopping: false });
    expect(useRun.getState().warnings.at(-1)).toMatch(/Could not stop the run: the API cannot be reached/);
  });
});

describe("a reload while a run goes on, or waits", () => {
  it("opens that run again, until it has ended", async () => {
    apiFetch.mockReset();
    apiFetch.mockImplementation(async (path: string) => path === "/threads/t7/runs" ? [{ id: "run_l", status: "running" }] : {});
    vi.mocked(getStream).mockImplementationOnce(async (_p, onEvent) => { onEvent({ type: "RUN_FINISHED", threadId: "t7", outcome: "success", output: { out: "x" } } as never); });
    useEditor.setState({ workflowId: "wf_r" });
    useRun.setState({ threadId: "t7", running: true, starting: false, interrupts: [], breakpoint: false });
    // the page is left: the editor opens the workflow anew, with no run
    useEditor.setState({ workflowId: null });
    useRun.getState().setThread(null);
    useRun.setState({ runId: null, running: false });
    reattach("wf_r");
    useEditor.setState({ workflowId: "wf_r" });
    await vi.waitFor(() => expect(useRun.getState()).toMatchObject({ threadId: "t7", runId: "run_l", running: false, finalOutput: { out: "x" } }));
    useRun.getState().setThread(null);
    reattach("wf_r");
    expect(useRun.getState().threadId).toBeNull(); // it ended: nothing to come back to
    useEditor.setState({ workflowId: null });
  });
});

describe("opening a conversation from Runs or History", () => {
  beforeEach(() => { apiFetch.mockReset(); useRun.setState({ running: false, starting: false }); });

  it("shows why its last run failed", async () => {
    apiFetch.mockImplementation(async (path: string) => path === "/threads/t9/runs"
      ? [{ id: "run_a", status: "success" }, { id: "run_b", status: "error", error: "AnthropicConnectionError: Connection error." }]
      : {});
    useRun.getState().setThread("t9"); // what the editor does for ?thread=, and a History row
    await vi.waitFor(() => expect(useRun.getState().error).toBe("AnthropicConnectionError: Connection error."));
    expect(useRun.getState().runId).toBe("run_b");
  });

  it("shows the decisions a waiting run asks for", async () => {
    const pause = { id: "int_1", kind: "approval", canvas_node_id: "n1", payload: {} };
    apiFetch.mockImplementation(async (path: string) => path === "/threads/t8/runs" ? [{ id: "run_c", status: "interrupted" }] : { interrupts: [pause] });
    useRun.setState({ threadId: "t8", error: null, interrupts: [] });
    await showOutcome("t8");
    expect(useRun.getState()).toMatchObject({ error: null, interrupts: [pause], runId: "run_c" });
  });

  it("offers Continue on a run paused at a breakpoint", async () => {
    apiFetch.mockImplementation(async (path: string) => path === "/threads/t7/runs"
      ? [{ id: "run_d", status: "interrupted" }] : { status: "interrupted", interrupts: [], next: ["n2"] });
    useRun.setState({ threadId: "t7", error: null, interrupts: [], breakpoint: false, next: [] });
    await showOutcome("t7");
    expect(useRun.getState()).toMatchObject({ breakpoint: true, edited: false, next: ["n2"], runId: "run_d" });
  });

  it("finds the question of a framework that saves no state in the Inbox", async () => {
    const mine = { id: "int_2", kind: "approval", canvas_node_id: "n1", payload: {}, thread_id: "t6" };
    apiFetch.mockImplementation(async (path: string) => path === "/threads/t6/runs" ? [{ id: "run_e", status: "interrupted" }]
      : path.startsWith("/inbox?workflow_id=wf_1") ? [{ ...mine, id: "int_3", thread_id: "other" }, mine]
        : { status: "interrupted", workflow_id: "wf_1", state_available: false, interrupts: [], next: [] });
    useRun.setState({ threadId: "t6", error: null, interrupts: [], breakpoint: false, next: [] });
    await showOutcome("t6");
    expect(useRun.getState()).toMatchObject({ interrupts: [mine], breakpoint: false });
  });

  it("shows nothing when another one was opened meanwhile", async () => {
    apiFetch.mockResolvedValue([{ id: "run_b", status: "error", error: "boom" }]);
    useRun.setState({ threadId: "other", error: null });
    await showOutcome("t9");
    expect(useRun.getState().error).toBeNull();
  });
});

describe("breakpoints", () => {
  it("are sent when the run goes on too, not only when it starts", async () => {
    useEditor.setState({ wf: normalize({ id: "wf_1", name: "w", nodes: [{ id: "n1", type: "core.set", name: "a" }], state: { channels: [] } }),
      breakpoints: ["n1", "n_deleted"] });
    try {
      events = [{ type: "RUN_STARTED", threadId: "t1", workflowId: "wf_1" }, { type: "RUN_FINISHED", threadId: "t1", outcome: "success" }];
      for (const act of [() => resumeRun({ approved: true }, "i1"), () => continueRun(), () => forkRun("cp1", {})]) {
        useRun.setState({ threadId: "t1", running: false, starting: false });
        vi.mocked(postStream).mockClear();
        await act();
        expect(vi.mocked(postStream).mock.calls[0]![1]).toMatchObject({ breakpoints: { before: ["n1"] } });
      }
    } finally {
      useEditor.setState({ breakpoints: [] });
    }
  });
});

describe("a state edit while a question waits", () => {
  it("takes the question away and offers Continue", async () => {
    const pause = { id: "int_1", kind: "approval" as const, canvas_node_id: "n_ok", payload: {} };
    useRun.setState({ threadId: "t1", running: false, starting: false, interrupts: [pause], interrupt: pause, breakpoint: false, next: [] });
    apiFetch.mockReset();
    apiFetch.mockImplementation(async (path: string) => path === "/threads/t1/state"
      ? { checkpoint_id: "cp2", withdrawn: ["int_1"] } : { status: "idle", interrupts: [], next: ["n_ok"] });
    await editState("cp1", { x: 1 });
    expect(useRun.getState()).toMatchObject({ interrupts: [], interrupt: null, breakpoint: true, edited: true, next: ["n_ok"] });
  });
});

describe("the summary of a run that paused", () => {
  const used = (n: number) => ({ input_tokens: n, output_tokens: 0, cost_usd: 0.5, priced: true });

  it("counts the whole run after an approval, not only the part after it", async () => {
    useRun.setState({ threadId: "t1", running: false, starting: false, usage: used(599), durationMs: 4000,
      metrics: { n1: { tokens: 599, cost: 0.5, priced: true, ms: 4000 } } });
    events = [{ type: "RUN_STARTED", threadId: "t1", workflowId: "wf_1" }, { type: "RUN_FINISHED", threadId: "t1", outcome: "success", usage: used(1), duration_ms: 6 }];
    await resumeRun({ approved: true }, "i1");
    expect(useRun.getState()).toMatchObject({ usage: { input_tokens: 600, cost_usd: 1 }, durationMs: 4006 });
    expect(useRun.getState().metrics.n1.tokens).toBe(599); // the cards of the first part keep theirs
    useRun.getState().reset();
    await startRun({}); // a new run starts from nothing
    expect(useRun.getState()).toMatchObject({ usage: { input_tokens: 1 }, durationMs: 6 });
  });

  it("is read from its parts when it is opened again", async () => {
    const part = (status: string, tokens_in: number, s: number) => ({ id: `r${s}`, status, tokens_in,
      started_at: `2026-12-26T10:00:0${s}Z`, ended_at: `2026-12-26T10:00:0${s + 1}Z` });
    apiFetch.mockReset();
    apiFetch.mockImplementation(async (path: string) => path === "/threads/t5/runs"
      ? [part("success", 7, 1), part("interrupted", 10, 2), part("interrupted", 20, 4)] : { status: "interrupted", next: ["n2"], interrupts: [] });
    useRun.setState({ threadId: "t5", error: null, running: false, starting: false, usage: null, durationMs: null });
    await showOutcome("t5");
    expect(useRun.getState()).toMatchObject({ usage: { input_tokens: 30 }, durationMs: 2000 });
  });
});

describe("a stopped wait", () => {
  it("shows its step as stopped, not still waiting", async () => {
    apiFetch.mockReset();
    apiFetch.mockResolvedValue({ cancelled: true });
    useRun.setState({ runId: "run_1", status: { n1: "ok", n2: "interrupted" } });
    await stopWaiting();
    expect(useRun.getState().status).toEqual({ n1: "ok", n2: "stopped" });
  });
});
