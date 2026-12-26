import { create } from "zustand";
import type { InterruptInfo, RubricRound, RunEvent, Usage } from "./events";

export const QUEUED = "Waiting for a free run slot:";

export type NodeStatus = "idle" | "running" | "ok" | "error" | "interrupted" | "stopped";

export interface NodeMetrics {
  tokens: number;
  cost: number;
  priced: boolean;
  cached?: number; // S26: answers from the model gateway's cache
  backups?: number; // S26: answers from a backup model
  ms: number;
}

const ZERO: NodeMetrics = { tokens: 0, cost: 0, priced: true, ms: 0 };

export interface RunState {
  threadId: string | null;
  runId: string | null;
  status: Record<string, NodeStatus>; // canvas node id -> status
  output: Record<string, string>; // streamed text per node: its messages, a blank line between two
  written: Record<string, { id: string; text: string }[]>; // the messages of `output` (parallel branches write at once)
  interrupts: InterruptInfo[];
  interrupt: InterruptInfo | null; // first pending interrupt (convenience)
  finalOutput: Record<string, unknown> | null;
  warnings: string[];
  rubric: RubricRound[]; // grading rounds of this run's agents, live
  error: string | null;
  running: boolean;
  starting: boolean; // Run or Send was pressed and the run has not started yet (saving the edits, the request)
  stopping: boolean; // Stop was pressed and the run has not ended yet
  reconnecting: boolean; // the run's stream dropped and is being followed again
  opened: number; // increments whenever another conversation is opened (its outcome is then read: session.ts)
  breakpoint: boolean; // paused with no question asked: Continue goes on with `next`
  edited: boolean; // … because its state was edited, not at a breakpoint
  runSeq: number; // increments whenever a run ends (timeline/explain/chat refetch)
  highlight: string[]; // node ids emphasised by the timeline/explain views
  next: string[];
  metrics: Record<string, NodeMetrics>; // canvas node id -> tokens, cost and time of this run
  deltas: Record<string, Record<string, unknown>>; // canvas node id -> last state update it wrote (pin source)
  usage: Usage | null; // run totals
  durationMs: number | null;
  carried: { usage: Usage | null; ms: number } | null; // a paused run going on: what its earlier parts took
  route: string[]; // canvas node ids in the order they started (saved test cases, M6-T9)
  input: Record<string, unknown> | null; // input of a fresh run (null after resume/continue)
  traced: boolean; // the last run went to LangSmith ("Open trace", M6-T6)
  reset: () => void;
  apply: (ev: RunEvent) => void;
  setHighlight: (ids: string[]) => void;
  setThread: (id: string | null) => void;
  setInput: (input: Record<string, unknown> | null) => void;
}

const empty = {
  status: {}, output: {}, written: {} as RunState["written"], interrupts: [], interrupt: null, finalOutput: null, warnings: [], rubric: [] as RubricRound[], error: null, breakpoint: false, edited: false,
  highlight: [], next: [], metrics: {}, usage: null, durationMs: null, carried: null, deltas: {}, route: [] as string[],
  input: null as Record<string, unknown> | null, traced: false,
};

export const useRun = create<RunState>((set) => ({
  threadId: null, runId: null, running: false, starting: false, stopping: false, reconnecting: false, runSeq: 0, opened: 0, ...empty,
  reset: () => set({ ...empty }),
  apply: (ev) => set((s) => reduce(s, ev)),
  setHighlight: (highlight) => set({ highlight }),
  setThread: (threadId) => set((s) => ({ threadId, ...empty, stopping: false, reconnecting: false, opened: threadId ? s.opened + 1 : s.opened })),
  setInput: (input) => set({ input }),
}));

const WAITING = "(waiting) ";

/** The tab's title while a run in this tab waits for a decision (approval, input), or without the mark again. */
export function waitingTitle(title: string, waiting: boolean): string {
  const base = title.startsWith(WAITING) ? title.slice(WAITING.length) : title;
  return waiting ? WAITING + base : base;
}

// someone working in another tab sees that the run they started is waiting for them
if (typeof document !== "undefined") {
  useRun.subscribe((s) => {
    const title = waitingTitle(document.title, s.interrupts.length > 0 && !s.running);
    if (title !== document.title) document.title = title;
  });
}

/** The warnings without the "waiting for a free run slot" line, which is current only until the run starts or ends. */
const unqueued = (w: string[]) => (w.some((x) => x.startsWith(QUEUED)) ? w.filter((x) => !x.startsWith(QUEUED)) : w);

/** The steps' colours once their run ended early: one that was going, or waited, is stopped (it stayed "running"). */
export function stopped(status: Record<string, NodeStatus>): Record<string, NodeStatus> {
  return Object.fromEntries(Object.entries(status).map(([id, st]) => [id, st === "running" || st === "interrupted" ? "stopped" : st]));
}

/** The tokens and cost of two parts of a run (an approval, a breakpoint or a wait between them). */
export function plus(a: Usage | null | undefined, b: Usage | null | undefined): Usage | null {
  if (!a || !b) return a ?? b ?? null;
  return {
    input_tokens: a.input_tokens + b.input_tokens, output_tokens: a.output_tokens + b.output_tokens, cost_usd: a.cost_usd + b.cost_usd,
    priced: a.priced && b.priced, cache_hits: (a.cache_hits ?? 0) + (b.cache_hits ?? 0), fallbacks: (a.fallbacks ?? 0) + (b.fallbacks ?? 0),
  };
}

/** Text streamed by a step, added to the message it belongs to. */
function write(s: RunState, node: string, id: string, delta: string): Partial<RunState> {
  const before = s.written[node] ?? [];
  const known = before.some((m) => m.id === id);
  const messages = known ? before.map((m) => (m.id === id ? { id, text: m.text + delta } : m)) : [...before, { id, text: delta }];
  return { written: { ...s.written, [node]: messages }, output: { ...s.output, [node]: messages.map((m) => m.text).join("\n\n") } };
}

/** Pure reducer (unit-tested): how each canonical event changes the canvas. */
export function reduce(s: RunState, ev: RunEvent): Partial<RunState> {
  switch (ev.type) {
    case "RUN_STARTED":
      return { threadId: ev.threadId, runId: ev.runId ?? null, running: true, stopping: false, error: null, interrupt: null, interrupts: [], rubric: [],
        breakpoint: false, edited: false, finalOutput: null, metrics: s.carried ? s.metrics : {}, usage: null, durationMs: null, route: [] };
    case "STEP_STARTED":
      return {
        warnings: unqueued(s.warnings),
        status: { ...s.status, [ev.canvas_node_id]: "running" },
        route: s.route.includes(ev.canvas_node_id) ? s.route : [...s.route, ev.canvas_node_id],
      };
    case "STEP_FINISHED": {
      const m = s.metrics[ev.canvas_node_id] ?? ZERO; // a node that runs several times (loops, map) adds up
      return {
        status: { ...s.status, [ev.canvas_node_id]: ev.status },
        metrics: { ...s.metrics, [ev.canvas_node_id]: { ...m, ms: m.ms + (ev.duration_ms ?? 0) } },
      };
    }
    case "STATE_DELTA":
      if (!ev.canvas_node_id) return {};
      return { deltas: { ...s.deltas, [ev.canvas_node_id]: ev.delta } };
    case "TEXT_MESSAGE_CONTENT":
      if (!ev.canvas_node_id) return {};
      return write(s, ev.canvas_node_id, ev.message_id ?? "", ev.delta);
    case "CUSTOM":
      if (ev.name === "ac.interrupt" && typeof ev.value.id === "string") {
        const intr = ev.value as unknown as InterruptInfo;
        const interrupts = [...s.interrupts.filter((i) => i.id !== intr.id), intr];
        return { interrupts, interrupt: interrupts[0] };
      }
      if (ev.name === "ac.warning" || ev.name === "ac.cost_alert") return { warnings: [...s.warnings, String(ev.value.message ?? "")] };
      if (ev.name === "ac.queued") { // past a runs-at-once limit (the organisation's, its project's, its deployment's or this server's): one line, kept current
        const place = Number(ev.value.position ?? 1);
        const who = ev.value.server ? "this server" : ev.value.project ? "this project"
          : ev.value.deployment ? "this deployment" : "this organisation";
        const line = `${QUEUED} ${place === 1 ? "next in line" : `${place} in line`} (${who} runs ${String(ev.value.limit)} at once)`;
        return { warnings: [...s.warnings.filter((w) => !w.startsWith(QUEUED)), line] };
      }
      if (ev.name === "ac.rubric") {
        const v = ev.value;
        const node = ev.canvas_node_id ?? null;
        const iteration = Number(v.iteration ?? 0);
        const rest = s.rubric.filter((r) => !(r.node === node && r.iteration === iteration));
        const criteria = Array.isArray(v.criteria) ? (v.criteria as { name?: string; passed?: boolean; gap?: string }[]) : [];
        const round: RubricRound = {
          node, iteration, result: v.phase === "end" ? String(v.result ?? "") : null, explanation: String(v.explanation ?? ""),
          gaps: criteria.filter((c) => !c.passed).map((c) => `${c.name}: ${c.gap ?? ""}`),
        };
        return { rubric: [...rest, round] };
      }
      if (ev.name === "ac.usage" && typeof ev.value.canvas_node_id === "string") {
        const id = ev.value.canvas_node_id;
        const m = s.metrics[id] ?? ZERO;
        const cost = typeof ev.value.cost_usd === "number" ? ev.value.cost_usd : null;
        const tokens = Number(ev.value.input_tokens ?? 0) + Number(ev.value.output_tokens ?? 0);
        // S26: what the model gateway did: answered from its cache, or through a backup model
        const gateway: Partial<NodeMetrics> = {};
        if (ev.value.cached) gateway.cached = (m.cached ?? 0) + 1;
        if (Array.isArray(ev.value.failed) && ev.value.failed.length) gateway.backups = (m.backups ?? 0) + 1;
        return {
          metrics: { ...s.metrics, [id]: { ...m, tokens: m.tokens + tokens, cost: m.cost + (cost ?? 0), priced: m.priced && cost !== null,
            ...gateway } },
        };
      }
      return {};
    case "RUN_FINISHED":
      // a queued run can end before its first step (stopped while it waited, over budget at admission)
      return { running: false, stopping: false, warnings: unqueued(s.warnings), finalOutput: ev.output ?? null, breakpoint: Boolean(ev.breakpoint), next: ev.next ?? [],
        runSeq: s.runSeq + 1, usage: plus(s.carried?.usage, ev.usage), carried: null,
        durationMs: ev.duration_ms === undefined && !s.carried ? null : (ev.duration_ms ?? 0) + (s.carried?.ms ?? 0), traced: Boolean(ev.traced) };
    case "RUN_ERROR":
      return { running: false, stopping: false, warnings: unqueued(s.warnings), error: ev.message,
        // not when the run never began (an answer refused: its step still waits), nor when only the connection went
        status: s.running && ev.code !== "connection_lost" ? stopped(s.status) : s.status, runSeq: s.runSeq + 1, usage: plus(s.carried?.usage, ev.usage) ?? s.usage, carried: null };
    default:
      return {};
  }
}

/** "1.2k tok · $0.0031 · 850 ms" (cost omitted when no model had a price). */
export function formatMetrics(m: { tokens: number; cost: number; priced: boolean; ms?: number; cached?: number; backups?: number }): string {
  const parts: string[] = [];
  if (m.tokens) parts.push(`${m.tokens >= 1000 ? `${(m.tokens / 1000).toFixed(1)}k` : m.tokens} tok`);
  if (m.tokens && (m.cost > 0 || m.priced)) parts.push(`$${m.cost < 0.01 ? m.cost.toFixed(4) : m.cost.toFixed(2)}${m.priced ? "" : "+"}`);
  if (m.ms) parts.push(m.ms >= 1000 ? `${(m.ms / 1000).toFixed(1)} s` : `${m.ms} ms`);
  if (m.cached) parts.push(`${m.cached} cached`);
  if (m.backups) parts.push(`${m.backups} by backup model`);
  return parts.join(" · ");
}
