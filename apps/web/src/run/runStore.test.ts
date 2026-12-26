import { describe, expect, it } from "vitest";
import { QUEUED, formatMetrics, plus, reduce, useRun } from "./runStore";

describe("run reducer", () => {
  it("lights nodes up, captures interrupts and the final output", () => {
    let st = useRun.getState();
    const step = (ev: Parameters<typeof reduce>[1]) => { st = { ...st, ...reduce(st, ev) }; };
    step({ type: "RUN_STARTED", threadId: "t1", workflowId: "w", runId: "r1" });
    step({ type: "STEP_STARTED", stepName: "classify", canvas_node_id: "n_cls" });
    expect(st.status.n_cls).toBe("running");
    step({ type: "TEXT_MESSAGE_CONTENT", canvas_node_id: "n_cls", delta: "lo" });
    step({ type: "TEXT_MESSAGE_CONTENT", canvas_node_id: "n_cls", delta: "w" });
    expect(st.output.n_cls).toBe("low");
    step({ type: "STEP_FINISHED", stepName: "classify", canvas_node_id: "n_cls", status: "ok" });
    step({ type: "CUSTOM", name: "ac.interrupt", value: { id: "i1", kind: "approval", canvas_node_id: "n_ok", payload: {} } });
    expect(st.interrupt?.id).toBe("i1");
    step({ type: "RUN_FINISHED", threadId: "t1", outcome: "interrupt", output: { urgency: "low" } });
    expect(st.running).toBe(false);
    expect(st.finalOutput).toEqual({ urgency: "low" });
    expect(st.runId).toBe("r1");
  });

  it("keeps the messages apart that branches of one step stream at the same time", () => {
    let st = useRun.getState();
    for (const [message_id, delta] of [["a", "Safe "], ["b", "Slow "], ["a", "code."], ["b", "query."]]) {
      st = { ...st, ...reduce(st, { type: "TEXT_MESSAGE_CONTENT", canvas_node_id: "n_panel", message_id, delta }) };
    }
    expect(st.output.n_panel).toBe("Safe code.\n\nSlow query.");
  });

  it("adds up the parts of a run that waited in between, and prices the whole only when each part had a price", () => {
    const part = { input_tokens: 10, output_tokens: 5, cost_usd: 0.5, priced: true, cache_hits: 1, fallbacks: 2 };
    expect(plus(part, part)).toEqual({ input_tokens: 20, output_tokens: 10, cost_usd: 1, priced: true, cache_hits: 2, fallbacks: 4 });
    expect(plus(part, { ...part, priced: false })?.priced).toBe(false);
    expect([plus(null, part), plus(part, undefined), plus(null, null)]).toEqual([part, part, null]);
    const before = { ...useRun.getState(), runSeq: 4, carried: { usage: part, ms: 700 } };
    const end = { type: "RUN_FINISHED", threadId: "t1", outcome: "success", usage: part } as const;
    expect(reduce(before, end)).toMatchObject({ durationMs: 700, runSeq: 5, carried: null, usage: { input_tokens: 20 } });
    expect(reduce({ ...before, carried: null }, end).durationMs).toBeNull(); // not told: not "0 ms"
  });

  it("a run that starts leaves nothing of the one before: its end, its edits, Stopping…", () => {
    const before = { ...useRun.getState(), stopping: true, edited: true, breakpoint: true, error: "x", finalOutput: { a: 1 }, route: ["n1"] };
    expect(reduce(before, { type: "RUN_STARTED", threadId: "t1", workflowId: "w", runId: "r1" }))
      .toMatchObject({ running: true, stopping: false, edited: false, breakpoint: false, error: null, finalOutput: null, route: [] });
  });

  it("opening a conversation empties the panel; closing one opens none", () => {
    useRun.setState({ stopping: true, breakpoint: true, error: "x", interrupts: [{ id: "i1" }] as never });
    const { opened } = useRun.getState();
    useRun.getState().setThread("t9");
    expect(useRun.getState()).toMatchObject({ threadId: "t9", stopping: false, breakpoint: false, error: null, interrupts: [], opened: opened + 1 });
    useRun.getState().setThread(null);
    expect(useRun.getState().opened).toBe(opened + 1);
  });

  it("records errors and warnings", () => {
    let st = useRun.getState();
    st = { ...st, ...reduce(st, { type: "CUSTOM", name: "ac.warning", value: { message: "tokens off" } }) };
    st = { ...st, ...reduce(st, { type: "RUN_ERROR", message: "boom" }) };
    expect(st.warnings).toEqual(["tokens off"]);
    expect(st.error).toBe("boom");
  });

  it("shows the step a stopped run was at as stopped, not running for ever", () => {
    const st = { ...useRun.getState(), running: true, status: { a: "ok", b: "running" } as const };
    expect(reduce(st, { type: "RUN_ERROR", message: "cancelled by user" }).status).toEqual({ a: "ok", b: "stopped" });
    // only the connection went: the run goes on; and an answer that was refused leaves its step waiting
    expect(reduce(st, { type: "RUN_ERROR", message: "lost", code: "connection_lost" }).status).toEqual(st.status);
    const waiting = { ...st, running: false, status: { b: "interrupted" } as const };
    expect(reduce(waiting, { type: "RUN_ERROR", message: "409" }).status).toEqual(waiting.status);
  });
});

describe("usage and latency (M4-T11)", () => {
  it("adds up tokens, cost and time per node, and keeps run totals", () => {
    let s = { ...useRun.getState() };
    const step = (e: Parameters<typeof reduce>[1]) => { s = { ...s, ...reduce(s, e) }; };
    step({ type: "RUN_STARTED", threadId: "t", workflowId: "w" });
    step({ type: "CUSTOM", name: "ac.usage", value: { canvas_node_id: "n1", input_tokens: 900, output_tokens: 300, cost_usd: 0.002 } });
    step({ type: "CUSTOM", name: "ac.usage", value: { canvas_node_id: "n1", input_tokens: 10, output_tokens: 5, cost_usd: null } });
    step({ type: "STEP_FINISHED", stepName: "a", canvas_node_id: "n1", status: "ok", duration_ms: 850 });
    step({ type: "STEP_FINISHED", stepName: "a", canvas_node_id: "n1", status: "ok", duration_ms: 400 });
    expect(s.metrics.n1).toEqual({ tokens: 1215, cost: 0.002, priced: false, ms: 1250 });
    expect(formatMetrics(s.metrics.n1)).toBe("1.2k tok · $0.0020+ · 1.3 s");
    step({ type: "RUN_FINISHED", threadId: "t", outcome: "success", duration_ms: 2000,
      usage: { input_tokens: 910, output_tokens: 305, cost_usd: 0.002, priced: false } });
    expect(s.usage?.priced).toBe(false);
    expect(formatMetrics({ tokens: 12, cost: 0, priced: false, ms: 0 })).toBe("12 tok");
  });
});

describe("model gateway and cost alerts (S26)", () => {
  it("counts cached and backup answers per node and shows cost alerts as warnings", () => {
    let s = { ...useRun.getState() };
    const step = (e: Parameters<typeof reduce>[1]) => { s = { ...s, ...reduce(s, e) }; };
    step({ type: "RUN_STARTED", threadId: "t", workflowId: "w" });
    step({ type: "CUSTOM", name: "ac.usage", value: { canvas_node_id: "n1", input_tokens: 0, output_tokens: 0, cost_usd: 0, cached: true, failed: [] } });
    step({ type: "CUSTOM", name: "ac.usage", value: { canvas_node_id: "n1", input_tokens: 10, output_tokens: 5, cost_usd: 0.001 } });
    step({ type: "CUSTOM", name: "ac.usage", value: { canvas_node_id: "n1", input_tokens: 0, output_tokens: 0, cost_usd: 0, cached: false,
      failed: [{ model: "openai:gpt-5-mini", error: "down" }] } });
    expect(s.metrics.n1).toMatchObject({ tokens: 15, cached: 1, backups: 1 });
    expect(formatMetrics(s.metrics.n1)).toBe("15 tok · $0.0010 · 1 cached · 1 by backup model");
    step({ type: "CUSTOM", name: "ac.cost_alert", value: { message: "g used 80% of its day budget: 0.8 of 1 USD" } });
    expect(s.warnings).toEqual(["g used 80% of its day budget: 0.8 of 1 USD"]);
  });
});

describe("rubric rounds", () => {
  it("shows each grading round live and keeps its verdict", () => {
    const s = useRun.getState();
    s.reset();
    const step = (ev: Parameters<typeof s.apply>[0]) => useRun.getState().apply(ev);
    step({ type: "CUSTOM", name: "ac.rubric", canvas_node_id: "agent", value: { phase: "start", iteration: 0 } });
    expect(useRun.getState().rubric).toEqual([{ node: "agent", iteration: 0, result: null, explanation: "", gaps: [] }]);
    step({
      type: "CUSTOM", name: "ac.rubric", canvas_node_id: "agent",
      value: { phase: "end", iteration: 0, result: "needs_revision", explanation: "no city", criteria: [{ name: "city", passed: false, gap: "name it" }] },
    });
    step({ type: "CUSTOM", name: "ac.rubric", canvas_node_id: "agent", value: { phase: "end", iteration: 1, result: "satisfied", criteria: [] } });
    expect(useRun.getState().rubric.map((r) => [r.iteration, r.result, r.gaps])).toEqual([[0, "needs_revision", ["city: name it"]], [1, "satisfied", []]]);
  });
});

describe("the run queue (F-5)", () => {
  it("shows the run's place while it waits, one line kept current, gone once it starts", () => {
    let st = useRun.getState();
    const step = (ev: Parameters<typeof reduce>[1]) => { st = { ...st, ...reduce(st, ev) }; };
    step({ type: "CUSTOM", name: "ac.queued", value: { position: 3, limit: 2 } });
    expect(st.warnings).toEqual([`${QUEUED} 3 in line (this organisation runs 2 at once)`]);
    step({ type: "CUSTOM", name: "ac.queued", value: { position: 1, limit: 2 } });
    expect(st.warnings).toEqual([`${QUEUED} next in line (this organisation runs 2 at once)`]);
    step({ type: "STEP_STARTED", stepName: "first", canvas_node_id: "n1" });
    expect(st.warnings).toEqual([]);
  });

  it("says when the server's own limit holds the run, not the organisation's", () => {
    let st = useRun.getState();
    const step = (ev: Parameters<typeof reduce>[1]) => { st = { ...st, ...reduce(st, ev) }; };
    step({ type: "CUSTOM", name: "ac.queued", value: { position: 2, limit: 8, server: true } });
    expect(st.warnings).toEqual([`${QUEUED} 2 in line (this server runs 8 at once)`]);
  });

  it("says when its project's or deployment's own limit holds the run", () => {
    let st = useRun.getState();
    const step = (ev: Parameters<typeof reduce>[1]) => { st = { ...st, ...reduce(st, ev) }; };
    step({ type: "CUSTOM", name: "ac.queued", value: { position: 1, limit: 2, project: true } });
    expect(st.warnings).toEqual([`${QUEUED} next in line (this project runs 2 at once)`]);
    step({ type: "CUSTOM", name: "ac.queued", value: { position: 2, limit: 1, deployment: true } });
    expect(st.warnings).toEqual([`${QUEUED} 2 in line (this deployment runs 1 at once)`]);
  });

  it.each([
    ["stopped while it waits", { type: "RUN_ERROR", message: "cancelled by user" }],
    ["finished without a step", { type: "RUN_FINISHED", threadId: "t", outcome: "success" }],
  ] as const)("drops the waiting line when the run ends before its first step (%s)", (_, end) => {
    let st = useRun.getState();
    const step = (ev: Parameters<typeof reduce>[1]) => { st = { ...st, ...reduce(st, ev) }; };
    step({ type: "CUSTOM", name: "ac.warning", value: { message: "kept" } });
    step({ type: "CUSTOM", name: "ac.queued", value: { position: 3, limit: 2 } });
    step(end);
    expect(st.warnings).toEqual(["kept"]);
  });
});
