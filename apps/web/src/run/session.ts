/** Run actions used by the run panel, timeline, explain view and inbox. Events stream into the run store. */
import { apiFetch, ApiError } from "../api/client";
import { errorText } from "../ui/QueryStatus";
import { can } from "../api/session";
import { useEditor } from "../editor/store";
import { useUi } from "../editor/ui";
import type { InterruptInfo, RunEvent, Usage } from "./events";
import { plus, stopped, useRun } from "./runStore";
import { keepRunTab, useRunTab } from "./runTab";
import { getStream, postStream } from "./sse";

/** Most events held back for one frame; a longer queue is applied at once. */
export const BATCH_LIMIT = 500;

/** Apply events once per animation frame: token streams can deliver hundreds of events per second (M4-T3). A
 * hidden tab gets no animation frames, so there a short timer flushes instead: otherwise a run started before
 * switching tabs piled up every event in memory and showed nothing (approvals, the end) until the tab came back. */
export function batcher(apply: (e: RunEvent) => void) {
  let queue: RunEvent[] = [];
  let frame = 0;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const flush = () => {
    if (frame) cancelAnimationFrame(frame);
    if (timer) clearTimeout(timer);
    frame = 0;
    timer = null;
    const items = queue;
    queue = [];
    for (const e of items) apply(e);
  };
  return {
    push(e: RunEvent) {
      queue.push(e);
      if (queue.length >= BATCH_LIMIT) flush();
      else if (typeof document !== "undefined" && document.hidden) timer ??= setTimeout(flush, 100);
      else if (!frame) frame = requestAnimationFrame(flush);
    },
    flush,
  };
}

/** The one run stream the run store listens to; a newer run, or leaving the editor, stops reading it. */
let active: AbortController | null = null;

/** Stop reading the current run's events (the run goes on on the server; reopening the workflow shows it). */
export function stopStreaming(): void {
  active?.abort();
  active = null;
}

/** Waits before following a dropped run stream again: 1, 2, 4, 8, then 15 s; about two minutes in all. */
export const RECONNECT_DELAYS_MS = [1000, 2000, 4000, 8000, 15_000, 15_000, 15_000, 15_000, 15_000, 15_000];
/** How often a run followed on another server (no stream to follow here) is asked how it is going. */
export const POLL_MS = 3000;
/** How long a run is asked about before the panel lets go of it (a run whose server stopped can read "running" until
 * the orphan sweep picks it up): Run and the History rows are usable again, and the panel says where to look. */
export const POLL_FOR_MS = 15 * 60_000;

const LOST_CODE = "connection_lost"; // the steps going on keep their colour: only the panel stopped following
const LOST = "Connection lost — the run goes on on the server. Reopen the workflow to see how it ended.";

/** `ms`, or less when `signal` aborts (then false). */
function sleep(ms: number, signal: AbortSignal): Promise<boolean> {
  return new Promise((resolve) => {
    if (signal.aborted) return resolve(false);
    const done = () => { clearTimeout(t); resolve(!signal.aborted); };
    const t = setTimeout(() => { signal.removeEventListener("abort", done); resolve(true); }, ms);
    signal.addEventListener("abort", done, { once: true });
  });
}

type RunOutLike = { id: string; status: string; error?: string | null; started_at?: string; ended_at?: string | null; tokens_in?: number; tokens_out?: number; cost_usd?: number };

/** The end of a run that streams on another server (or ended before it could be followed again), read from the run and
 * its conversation once the run has finished: the events the stream would have ended with. */
async function followByPolling(runId: string, threadId: string, push: (e: RunEvent) => void, signal: AbortSignal): Promise<boolean> {
  const until = Date.now() + POLL_FOR_MS;
  for (;;) {
    if (Date.now() > until) return false;
    let run: RunOutLike;
    try {
      run = await apiFetch<RunOutLike>(`/runs/${runId}`);
    } catch {
      if (!(await sleep(POLL_MS, signal))) return false; // a blip: ask again
      continue;
    }
    if (signal.aborted) return false;
    if (run.status !== "running") {
      const usage = usageOf(run);
      if (run.status === "error") push({ type: "RUN_ERROR", message: run.error || "The run failed", usage });
      else if (run.status === "cancelled") push({ type: "RUN_ERROR", message: run.error || "Stopped: the run was cancelled", usage });
      else {
        const t = await apiFetch<{ values?: Record<string, unknown>; interrupts?: InterruptInfo[]; next?: string[] }>(`/threads/${threadId}`)
          .catch(() => ({} as { values?: Record<string, unknown>; interrupts?: InterruptInfo[] }));
        if (signal.aborted) return false;
        for (const i of t.interrupts ?? []) push({ type: "CUSTOM", name: "ac.interrupt", value: i as unknown as Record<string, unknown> });
        const outs = new Set(useEditor.getState().wf?.state.channels.filter((c) => (c.io ?? "inout") !== "in" && c.io !== "private").map((c) => c.name));
        const output = Object.fromEntries(Object.entries(t.values ?? {}).filter(([k]) => outs.has(k)));
        push({ type: "RUN_FINISHED", runId, threadId, outcome: run.status === "interrupted" ? "interrupt" : "success", status: run.status, output, usage });
      }
      return true;
    }
    if (!(await sleep(POLL_MS, signal))) return false;
  }
}

async function stream(path: string, body: unknown): Promise<void> {
  const run = useRun.getState();
  stopStreaming();
  const mine = new AbortController();
  active = mine;
  // events of a stream that was stopped (another run, another workflow, A -> Home -> A) are dropped
  let thread: string | null = null;
  const b = batcher((e) => {
    if (active !== mine) return;
    if (e.type === "RUN_STARTED") thread = e.threadId;
    else if (thread && useRun.getState().threadId !== thread) {
      // another thread was opened meanwhile (Runs tab, New conversation): this stream's events belong to the old one
      // and would mix into it, so stop reading (the run goes on on the server)
      stopStreaming();
      useRun.setState({ running: false, reconnecting: false });
      return;
    }
    run.apply(e);
  });
  // what was received, to follow the run again from there when the connection drops (`after=`)
  let runId: string | null = null;
  let threadId: string | null = null;
  let seq = 0;
  let ended = false;
  const push = (e: RunEvent) => {
    if (e.seq !== undefined) {
      if (e.seq <= seq) return; // already applied (a stream followed again repeats nothing, but be sure)
      seq = e.seq;
    }
    if (e.type === "RUN_STARTED") { runId = e.runId ?? null; threadId = e.threadId; }
    if (e.type === "RUN_FINISHED" || e.type === "RUN_ERROR") ended = true;
    b.push(e);
  };
  try {
    try {
      await postStream(path, body, push, mine.signal);
    } catch (e) {
      if (mine.signal.aborted) return;
      if (!runId) { // the run did not start (or we cannot know which run it is)
        push({ type: "RUN_ERROR", message: errorText(e) });
        return;
      }
    }
    // the stream ended without RUN_FINISHED or RUN_ERROR (API restart, proxy idle timeout, a network blip): follow the
    // run again where it stopped; it used to show "Connection lost" with nothing more to do than reopen the workflow
    for (let attempt = 0; !ended && runId && threadId && attempt < RECONNECT_DELAYS_MS.length; attempt++) {
      useRun.setState({ reconnecting: true });
      if (!(await sleep(RECONNECT_DELAYS_MS[attempt], mine.signal))) return;
      const before = seq;
      try {
        await getStream<RunEvent>(`/runs/${runId}/events?after=${seq}`, push, mine.signal);
      } catch (e) {
        if (mine.signal.aborted) return;
        if (e instanceof ApiError && e.status === 404) { // another server runs it, or it ended: read how it went
          if (!(await followByPolling(runId, threadId, push, mine.signal))) return;
          break;
        }
      }
      if (seq > before) attempt = -1; // it was answering: the next drop starts the waits again
    }
  } finally {
    b.flush();
    if (active === mine) {
      active = null;
      useRun.setState({ reconnecting: false });
      // the run could not be followed again: the panel used to stay "Running…" with Run, chat and Stop dead
      if (useRun.getState().running) run.apply({ type: "RUN_ERROR", message: LOST, code: LOST_CODE });
    }
  }
}

/** Pinned outputs and mock models of this viewer (sent with every debug run, M4-T9). Only builders may debug: a
 * reviewer approving a step with Dry run ticked, or with pins left in this browser, was refused with 403. */
export function debugAids(): { pins?: Record<string, unknown>; mocks?: Record<string, unknown[]>; dry_run?: boolean } {
  if (!can("builder")) return {};
  const { wf, pins, mocks } = useEditor.getState();
  const known = new Set(wf?.nodes.map((n) => n.id));
  const models = new Set(wf?.resources.filter((r) => r.type === "model.chat").map((r) => r.name));
  const p = Object.fromEntries(Object.entries(pins).filter(([id]) => known.has(id)));
  const m = Object.fromEntries(Object.entries(mocks).filter(([name]) => models.has(name)));
  return { ...(Object.keys(p).length ? { pins: p } : {}), ...(Object.keys(m).length ? { mocks: m } : {}) , ...(useUi.getState().dryRun ? { dry_run: true } : {}) };
}

/** The breakpoints set in this browser, for a run going on (Continue, an answer, a fork): each is sent with every one of
 * them, or only the first breakpoint of a workflow ever worked. */
function stops(): { breakpoints?: { before: string[] } } {
  const { wf, breakpoints } = useEditor.getState();
  const before = breakpoints.filter((id) => wf?.nodes.some((n) => n.id === id));
  return can("builder") && before.length > 0 ? { breakpoints: { before } } : {};
}

/** Run `body` unless a run is already being started: a double-click on Run, Send, Approve, Continue or Fork sent two
 * requests (`running` only arrives with the first event), and the second one stopped reading the first's stream and
 * showed a false 409. */
async function once(body: () => Promise<void>): Promise<void> {
  if (useRun.getState().starting) return;
  useRun.setState({ starting: true });
  try {
    await body();
  } finally {
    useRun.setState({ starting: false });
  }
}

export async function startRun(input: Record<string, unknown>, opts: { continueThread?: boolean } = {}) {
  const { wf, breakpoints, flush } = useEditor.getState();
  if (!wf) return;
  await once(async () => {
    await flush();
    const run = useRun.getState();
    const threadId = opts.continueThread ? run.threadId ?? undefined : undefined;
    run.reset();
    const aids = debugAids();
    const debug = breakpoints.length > 0 || Object.keys(aids).length > 0;
    run.setInput(threadId ? null : input); // a continued thread's result depends on its history
    await stream(`/workflows/${wf.id}/runs/stream`, {
      input, thread_id: threadId, ...aids,
      ...(debug ? { mode: "debug", breakpoints: { before: breakpoints } } : {}),
    });
  });
}

/** What the paused run took until now: its summary then counts the whole run, not only the part after the pause. */
const soFar = () => ({ usage: useRun.getState().usage, ms: useRun.getState().durationMs ?? 0 });

export async function resumeRun(value: unknown, interruptId?: string) {
  const { threadId } = useRun.getState();
  if (!threadId) return;
  await once(async () => {
    useRun.getState().setInput(null);
    // the Output shown is the paused run's, not a result: with a real model the run goes on for seconds before its
    // first event, and the panel looked finished in between
    useRun.setState({ finalOutput: null, carried: soFar() });
    await stream(`/threads/${threadId}/resume`, { value, interrupt_id: interruptId, ...debugAids(), ...stops() });
  });
}

export async function continueRun() {
  const { threadId } = useRun.getState();
  if (!threadId) return;
  await once(async () => {
    useRun.getState().setInput(null);
    useRun.setState({ finalOutput: null, carried: soFar() }); // as for an answer: the paused run's Output is not this run's
    await stream(`/threads/${threadId}/continue`, { ...debugAids(), ...stops() });
  });
}

/** Stop the run: "Stopping…" shows until it has ended (its RUN_ERROR or RUN_FINISHED). False when it could not be
 * asked to (the reason is among the run's warnings). */
export async function cancelRun(): Promise<boolean> {
  const { runId } = useRun.getState();
  if (!runId) return false;
  useRun.setState({ stopping: true });
  try {
    const { cancelled } = await apiFetch<{ cancelled?: boolean }>(`/runs/${runId}/cancel`, { method: "POST" });
    if (cancelled === false) useRun.setState({ stopping: false }); // it had ended already: its last events are on the way
    return true;
  } catch (e) {
    useRun.setState((s) => ({ stopping: false, warnings: [...s.warnings, `Could not stop the run: ${errorText(e)}`] }));
    return false;
  }
}

const usageOf = (run: RunOutLike) =>
  ({ input_tokens: run.tokens_in ?? 0, output_tokens: run.tokens_out ?? 0, cost_usd: run.cost_usd ?? 0, priced: true });

/** The tokens and time of a run that waits, from its parts: each answer or Continue is a run of its own to the server. */
function tookUntilPause(runs: RunOutLike[]): { usage: Usage | null; durationMs: number | null } {
  let usage: Usage | null = null;
  let ms = 0;
  for (const run of [...runs].reverse()) {
    if (run.status !== "interrupted") break;
    usage = plus(usage, usageOf(run));
    ms += run.started_at && run.ended_at ? Math.max(0, Date.parse(run.ended_at) - Date.parse(run.started_at)) : 0;
  }
  return { usage, durationMs: ms || null };
}

interface ThreadLike {
  status?: string; next?: string[]; interrupts?: InterruptInfo[]; state_available?: boolean; workflow_id?: string;
}

/** Where a conversation stopped, read from the server: the decisions it waits for, or, with none, the steps Continue
 * goes on with (a breakpoint, or a state edit that took a question away). */
async function readPause(threadId: string): Promise<void> {
  const t = await apiFetch<ThreadLike>(`/threads/${threadId}`);
  let interrupts = Array.isArray(t.interrupts) ? t.interrupts : [];
  if (t.state_available === false && t.workflow_id) { // a framework that saves no state: its question is in the Inbox
    const waiting = await apiFetch<(InterruptInfo & { thread_id: string })[]>(`/inbox?workflow_id=${encodeURIComponent(t.workflow_id)}`);
    if (Array.isArray(waiting)) interrupts = waiting.filter((i) => i.thread_id === threadId);
  }
  const next = Array.isArray(t.next) ? t.next : [];
  const s = useRun.getState();
  if (s.threadId !== threadId || s.running || s.starting) return; // another one was opened, or a run began, meanwhile
  const goesOn = interrupts.length === 0 && next.length > 0;
  // a run stopped at a breakpoint keeps its conversation waiting; one whose question an edit took away does not
  useRun.setState({ interrupts, interrupt: interrupts[0] ?? null, next, breakpoint: goesOn, edited: goesOn && t.status !== "interrupted" });
}

/** How the last run of a conversation opened from Runs or History ended, shown as for a run started here: why it failed
 * or stopped (with what that means and "Ask the Copilot why"), the decisions it waits for; opening one used to show
 * nothing. A conversation whose last run still goes on is followed live, with Stop. */
export async function showOutcome(threadId: string): Promise<void> {
  let runs: RunOutLike[];
  try {
    runs = await apiFetch<RunOutLike[]>(`/threads/${threadId}/runs`);
  } catch {
    return; // the Timeline says when it cannot load the conversation
  }
  const last = Array.isArray(runs) ? runs[runs.length - 1] : undefined;
  const s = useRun.getState();
  if (!last || s.threadId !== threadId || s.running || s.starting || s.error) return; // another one, or a run began meanwhile
  if (last.status === "error") useRun.setState({ runId: last.id, error: last.error || "The run failed" });
  else if (last.status === "cancelled") useRun.setState({ runId: last.id, error: last.error || "Stopped: the run was cancelled" });
  else if (last.status === "running") await follow(last.id, threadId);
  else if (last.status === "interrupted") { // its decision cards, or Continue, as at the end of a run here
    useRun.setState({ runId: last.id, ...tookUntilPause(runs) });
    await readPause(threadId).catch(() => undefined); // the Timeline says when the conversation cannot be loaded
  } else useRun.setState({ runId: last.id });
}

/** Follow a run that is going on (opened from Runs or History): its events from the start, here or (on another server)
 * by asking how it is going, with Stop. */
async function follow(runId: string, threadId: string): Promise<void> {
  stopStreaming();
  const mine = new AbortController();
  active = mine;
  useRun.setState({ runId, running: true });
  const b = batcher((e) => {
    if (active !== mine) return;
    if (useRun.getState().threadId !== threadId) { stopStreaming(); useRun.setState({ running: false }); return; }
    useRun.getState().apply(e);
  });
  let ended = false;
  const push = (e: RunEvent) => { if (e.type === "RUN_FINISHED" || e.type === "RUN_ERROR") ended = true; b.push(e); };
  try {
    await getStream<RunEvent>(`/runs/${runId}/events?after=0`, push, mine.signal).catch(() => undefined);
    // refused (it runs on another server), or cut before the run's end (a proxy's idle timeout, an API restart)
    if (!ended && !mine.signal.aborted) await followByPolling(runId, threadId, push, mine.signal);
  } finally {
    b.flush();
    if (active === mine) {
      active = null;
      if (!ended && useRun.getState().running) useRun.setState({ running: false }); // the Timeline shows where it got to
    }
  }
}

// a run that goes on or waits is remembered in this browser tab: after a reload the panel said nothing about it, and
// starting it again was the only thing left to do
useRun.subscribe((s, prev) => {
  if (s.running === prev.running && s.threadId === prev.threadId && s.interrupts === prev.interrupts && s.breakpoint === prev.breakpoint) return;
  const { workflowId } = useEditor.getState();
  if (!workflowId) return; // the editor is opening a workflow: what is remembered is about to be read
  const live = s.threadId && (s.running || s.interrupts.length > 0 || s.breakpoint) ? s.threadId : null;
  if ((useRunTab.getState().byWf[workflowId]?.live ?? null) !== live) keepRunTab(workflowId, { live });
});

/** Open the run that went on, or waited, in this browser tab when the page was left. */
export function reattach(workflowId: string): void {
  const live = useRunTab.getState().byWf[workflowId]?.live;
  if (live) useRun.getState().setThread(live);
}

// a conversation opened from Runs, History or a link (`setThread`): say how its last run ended
useRun.subscribe((s, prev) => {
  if (s.opened !== prev.opened && s.threadId) void showOutcome(s.threadId);
});

/** Stop a run paused at a Wait step: the wait is cancelled and so is the run (nothing wakes it later). */
export async function stopWaiting() {
  const { runId } = useRun.getState();
  if (!runId) return;
  try {
    const { cancelled } = await apiFetch<{ cancelled: boolean }>(`/runs/${runId}/cancel`, { method: "POST" });
    useRun.setState((s) => ({ interrupts: [], interrupt: null, status: stopped(s.status), error: cancelled ? "Stopped: the run's wait was cancelled" : "This run is no longer waiting" }));
  } catch (e) {
    useRun.setState((s) => ({ warnings: [...s.warnings, `Could not stop the wait: ${(e as Error).message}`] }));
  }
}

export async function forkRun(checkpointId: string, opts: { values?: Record<string, unknown>; asNode?: string; copy?: boolean }) {
  const { threadId } = useRun.getState();
  if (!threadId) return;
  await once(() => {
    // a fork replays from an earlier checkpoint: the node colours, streamed text and costs of the run it replaces
    // would otherwise stay on the canvas next to the new branch's
    useRun.getState().reset();
    return stream(`/threads/${threadId}/fork`, {
      checkpoint_id: checkpointId, values: opts.values, as_node: opts.asNode, mode: opts.copy ? "copy" : "branch",
      ...debugAids(), ...stops(),
    });
  });
}

export async function editState(checkpointId: string | undefined, values: Record<string, unknown>, asNode?: string) {
  const { threadId } = useRun.getState();
  if (!threadId) return;
  const { withdrawn } = (await apiFetch<{ withdrawn?: string[] } | undefined>(`/threads/${threadId}/state`, {
    method: "POST", json: { values, as_node: asNode, checkpoint_id: checkpointId },
  })) ?? {};
  // the question the run waited with is no longer asked: its card stayed, refused every answer, and nothing led on
  useRun.setState((s) => {
    const interrupts = s.interrupts.filter((i) => !withdrawn?.includes(i.id));
    return { runSeq: s.runSeq + 1, interrupts, interrupt: interrupts[0] ?? null };
  });
  await readPause(threadId).catch(() => undefined); // saved all the same; opening the conversation again reads it
}
