/** Copilot state (S14): the conversation, the live answer, and the proposal previewed on the canvas. */
import { create } from "zustand";
import { ApiError, apiFetch } from "../api/client";
import type { ConversationOut } from "../api/generated";
import type * as G from "../ir/generated";
import type { Command } from "../ir/commands";
import { normalize, type WF } from "../ir/model";
import { type CommandResult, useEditor } from "../editor/store";
import { postStream } from "../run/sse";
import { errorText } from "../ui/QueryStatus";
import { dependencies, preview, type ReviewDiff, toggle } from "./review";

/** A conversation's or an answer's tokens; `input_tokens` includes what was read from or written to the prompt cache. */
export type Usage = { input_tokens?: number; output_tokens?: number; cache_read_tokens?: number; cache_write_tokens?: number };

/** The tokens the chat's limit counts: cache reads cost a tenth or less, so they do not use it up (as on the server). */
export function billedTokens(u: Usage | undefined): number {
  return (u?.input_tokens ?? 0) - (u?.cache_read_tokens ?? 0) + (u?.output_tokens ?? 0);
}

export type Mode = "build" | "ask";

export interface Brief {
  goal: string;
  inputs?: string[];
  outputs?: string[];
  steps?: string[];
  tools?: string[];
  success_criteria?: string[];
  open_questions?: string[];
}

export interface ProposalDiff { added: string[]; changed: string[]; removed: string[] }

export interface ProposedTest { name: string; input: Record<string, unknown>; expect?: Record<string, unknown> }

/** What starts the workflow: made when accepted, switched off until the person turns it on. */
export interface ProposedTrigger { kind: string; title: string; config?: Record<string, unknown> }

/** A workspace file the Copilot wrote: written (one commit, credited to whoever accepts) only when accepted. */
export interface ProposedFile { path: string; content: string; before: string | null; used_by?: string[] }

export interface Proposal {
  id: string;
  summary: string;
  commands?: Command[];
  tests?: ProposedTest[];
  notes?: string[];
  files?: ProposedFile[];
  triggers?: ProposedTrigger[];
  base_version: number;
  status: "pending" | "accepted" | "rejected" | "superseded";
  errors: number;
  problems?: { code: string; message: string; node_id?: string }[]; // the first ten errors left, when it was made
  diff?: ProposalDiff;
  preview?: G.Workflow;
  stale?: boolean;
  problem?: string;
}

export interface ChatMessage {
  role: "user" | "assistant"; content: string; proposal_id?: string; mode?: Mode; stopped?: boolean; unchanged?: boolean;
  usage?: Usage; cost_usd?: number | null; model?: string; // an answer's own
  sources?: { page: string; section: string }[]; // the guide sections the answer read
}

export interface Activity { name: string; ok: boolean; error?: string | null; summary?: string | null }

/** One item of the plan the Copilot keeps while it works (Deep Agents' to-do list). */
export interface Todo { content: string; status: "pending" | "in_progress" | "completed" }

/** The answer being streamed: finished paragraphs, the one being written, what it did, its plan. */
export interface Live { text: string[]; streaming: string; activity: Activity[]; todos: Todo[] }

const NO_LIVE: Live = { text: [], streaming: "", activity: [], todos: [] };

/** GET /workflows/{id}/copilot, with the messages, brief and proposals typed (the API's are open objects). */
export type Conversation = Omit<ConversationOut, "messages" | "brief" | "proposals" | "pending" | "usage"> & {
  messages: ChatMessage[];
  brief: Brief | null;
  proposals: Proposal[];
  pending: Proposal | null;
  usage: Usage;
};

type Event =
  | { type: "start"; model: string; origin: string; engine?: string }
  | { type: "text"; text: string }
  | { type: "text_delta"; text: string }
  | { type: "todos"; todos: Todo[] }
  | { type: "permission"; kind: "real_runs"; models: string[] }
  | { type: "tool"; name: string; ok: boolean; error?: string | null; summary?: string | null }
  | { type: "brief"; brief: Brief }
  | { type: "usage" | "done"; usage: Conversation["usage"]; cap: number; cost_usd?: number | null }
  | { type: "proposal"; proposal: Proposal }
  | { type: "error"; message: string };

/** What the canvas draws while a proposal is open: the workflow as it would be, with the changes marked. */
export interface Ghost { workflow: WF; diff: ReviewDiff }

/** What the person keeps of the open proposal: which changes, tests, files and triggers, and whether the notes. */
export interface Selection { changes: Set<number>; tests: Set<number>; notes: boolean; files: Set<number>; triggers: Set<number> }

interface CopilotState {
  workflowId: string | null;
  conversation: Conversation | null;
  busy: boolean;
  live: Live | null; // the answer being streamed
  deciding: boolean; // a proposal is being accepted or rejected: a second press (panel or canvas) does nothing
  error: string | null;
  resend: boolean; // the error is a message that got no answer: sending it again is the way on
  last: { text: string; mode: Mode } | null; // the last message sent, for Retry
  realRuns: boolean; // the person allowed test runs that call real models, for this conversation
  asking: string[] | null; // models the Copilot wanted to run for real, waiting for the person's yes
  allowRealRuns: () => Promise<void>;
  cost: number | null; // what this conversation has cost, when the model's price is known
  ghost: Ghost | null;
  selection: Selection | null;
  toggleChange: (i: number) => void;
  toggleTest: (i: number) => void;
  toggleFile: (i: number) => void;
  toggleTrigger: (i: number) => void;
  toggleNotes: () => void;
  request: { text: string; mode: Mode } | null; // "Ask the Copilot" from elsewhere in the editor (S15)
  askFor: (text: string, mode: Mode) => void;
  /** Fetch the conversation. A reload clears the last error, unless `keepError`: the reloads that follow a failed
   * answer or a refused Accept must not wipe the error they have just reported. */
  load: (workflowId: string, keepError?: boolean) => Promise<void>;
  send: (text: string, mode: Mode) => Promise<void>;
  stop: () => void;
  retry: () => Promise<void>;
  accept: () => Promise<void>;
  reject: () => Promise<void>;
  newChat: () => Promise<void>;
  openThread: (id: string) => Promise<void>;
  deleteThread: (id: string) => Promise<void>;
}

const TOOL_LABELS: Record<string, string> = {
  get_workflow: "Read the workflow",
  find_blocks: "Looked for blocks",
  get_block: "Read a block's settings",
  get_template: "Read a template",
  set_brief: "Wrote the brief",
  propose_changes: "Proposed changes",
  get_problems: "Checked the problems",
  list_runs: "Looked at recent runs",
  get_run: "Read a run",
  search_guide: "Searched the guide",
  list_models: "Looked at the models",
  run_test: "Ran a test",
  reproduce_run: "Reran a past run",
  propose_tests: "Proposed tests",
  propose_triggers: "Proposed what starts it",
  list_connections: "Looked at the connections",
  list_apps: "Looked at the business apps",
  save_note: "Proposed a note",
  write_todos: "Updated its plan",
  task: "Asked a helper",
  read_file: "Read a file",
  list_workspace_files: "Looked at the workspace",
  read_workspace_file: "Read workspace code",
  propose_file: "Wrote code",
  list_secrets: "Looked at the secrets",
  list_knowledge_bases: "Looked at the knowledge bases",
  export_plan: "Checked what an export needs",
  read_skill: "Read a how-to",
};
export const toolLabel = (name: string) => TOOL_LABELS[name] ?? name;

function ghostOf(p: Proposal | null, sel?: Selection | null): Ghost | null {
  if (!p || p.status !== "pending" || p.stale || !p.preview || !p.diff) return null;
  const wf = useEditor.getState().wf;
  if (!wf || !p.commands) return { workflow: normalize(p.preview), diff: { ...p.diff, removed: p.diff.removed ?? [] } };
  // drawn from the draft as it is now, with the ticked changes, so the canvas shows what Accept would do
  return preview(wf, p.commands, sel?.changes ?? new Set(p.commands.keys()));
}

function allOf(p: Proposal | null): Selection | null {
  if (!p || p.status !== "pending" || p.stale) return null;
  return { changes: new Set((p.commands ?? []).keys()), tests: new Set((p.tests ?? []).keys()), notes: true, files: new Set((p.files ?? []).keys()), triggers: new Set((p.triggers ?? []).keys()) };
}

export const ALLOWED_REAL_RUNS = "You may run tests that call real models in this conversation. Carry on.";

/** The Copilot answer being read; leaving the editor stops reading it (the server finishes the turn). */
let copilotStream: AbortController | null = null;

export function stopCopilotStream(): void {
  copilotStream?.abort();
  copilotStream = null;
}

/** Do something to the open workflow's conversations; what it is refused for is said in the panel. */
async function told(what: string, act: (workflowId: string) => Promise<void>): Promise<void> {
  const { workflowId } = useCopilot.getState();
  if (!workflowId) return;
  try {
    await act(workflowId);
  } catch (e) {
    if (useCopilot.getState().workflowId === workflowId) useCopilot.setState({ error: `Could not ${what}: ${errorText(e)}`, resend: false });
  }
}

export const useCopilot = create<CopilotState>((set, get) => ({
  workflowId: null,
  conversation: null,
  busy: false,
  live: null,
  deciding: false,
  error: null,
  resend: false,
  last: null,
  cost: null,
  realRuns: false,
  asking: null,
  allowRealRuns: async () => {
    set({ realRuns: true, asking: null });
    // a short answer the Copilot carries on from (its open proposal carries over), instead of sending the whole
    // request again, which repeated the turn's work and its cost
    await get().send(ALLOWED_REAL_RUNS, get().last?.mode ?? "build");
  },
  ghost: null,
  selection: null,
  request: null,
  toggleChange: (i) => {
    const { conversation, selection } = get();
    const p = conversation?.pending;
    if (!p?.commands || !selection) return;
    const changes = toggle(selection.changes, i, dependencies(p.commands));
    const next = { ...selection, changes };
    set({ selection: next, ghost: ghostOf(p, next) });
  },
  toggleTest: (i) => {
    const selection = get().selection;
    if (!selection) return;
    const tests = new Set(selection.tests);
    if (tests.has(i)) tests.delete(i); else tests.add(i);
    set({ selection: { ...selection, tests } });
  },
  toggleFile: (i) => {
    const selection = get().selection;
    if (!selection) return;
    const files = new Set(selection.files);
    if (files.has(i)) files.delete(i); else files.add(i);
    set({ selection: { ...selection, files } });
  },
  toggleTrigger: (i) => {
    const selection = get().selection;
    if (!selection) return;
    const triggers = new Set(selection.triggers);
    if (triggers.has(i)) triggers.delete(i); else triggers.add(i);
    set({ selection: { ...selection, triggers } });
  },
  toggleNotes: () => {
    const selection = get().selection;
    if (selection) set({ selection: { ...selection, notes: !selection.notes } });
  },
  askFor: (text, mode) => set({ request: { text, mode } }),

  load: async (workflowId, keepError = false) => {
    const open = useEditor.getState().workflowId;
    if (open && open !== workflowId) return; // a late answer about a workflow the editor has left
    set({ workflowId, ...(keepError ? {} : { error: null }), ...(get().workflowId !== workflowId ? { cost: null, realRuns: false, asking: null } : {}) });
    const conversation = await apiFetch<Conversation>(`/workflows/${workflowId}/copilot`);
    if (get().workflowId !== workflowId) return;
    const selection = allOf(conversation.pending);
    set({ conversation, selection, ghost: ghostOf(conversation.pending, selection), cost: conversation.cost_usd ?? null });
  },

  send: async (text, mode) => {
    const { workflowId, busy } = get();
    if (!workflowId || busy || !text.trim()) return;
    set({ busy: true }); // before the flush: a second Send while the edits were saved started a second turn
    try {
      await useEditor.getState().flush(); // the Copilot reads the saved draft
    } catch (e) {
      set({ busy: false, error: errorText(e), resend: true, last: { text, mode } });
      return;
    }
    if (get().workflowId !== workflowId) return; // another workflow was opened meanwhile
    const conv = get().conversation;
    set({
      busy: true, error: null, ghost: null, live: NO_LIVE, last: { text, mode },
      conversation: conv && { ...conv, messages: [...conv.messages, { role: "user", content: text, mode }] },
    });
    const onEvent = (raw: unknown) => {
      if (get().workflowId !== workflowId) return; // the editor moved to another workflow meanwhile
      const e = raw as Event;
      const live = get().live ?? NO_LIVE;
      const c = get().conversation;
      switch (e.type) {
        case "text_delta": set({ live: { ...live, streaming: live.streaming + e.text } }); break;
        case "text": set({ live: { ...live, text: [...live.text, e.text], streaming: "" } }); break;
        case "todos": set({ live: { ...live, todos: e.todos } }); break;
        case "permission": set({ asking: e.models }); break;
        case "tool": set({ live: { ...live, activity: [...live.activity, e] } }); break;
        case "brief": if (c) set({ conversation: { ...c, brief: e.brief } }); break;
        case "usage": case "done": if (c) set({ conversation: { ...c, usage: e.usage }, cost: e.cost_usd ?? get().cost }); break;
        case "proposal": { const selection = allOf(e.proposal); set({ selection, ghost: ghostOf(e.proposal, selection) }); break; }
        case "error": set({ error: e.message, resend: true }); break;
      }
    };
    copilotStream?.abort();
    const mine = (copilotStream = new AbortController());
    try {
      await postStream(`/workflows/${workflowId}/copilot/messages`, { text, mode, allow_real_runs: get().realRuns }, onEvent as never, mine.signal);
    } catch (e) {
      if (get().workflowId === workflowId && !mine.signal.aborted) set({ error: errorText(e), resend: true });
    } finally {
      if (copilotStream === mine) copilotStream = null;
      if (get().workflowId === workflowId) {
        // after Stop the server saves the part already said as the connection closes: give it a moment
        if (mine.signal.aborted) await new Promise((r) => setTimeout(r, 400));
        set({ busy: false, live: null });
        await get().load(workflowId, true).catch(() => undefined);
      }
    }
  },

  stop: () => {
    // the server ends the turn (so the model stops spending tokens) and keeps what was said so far, marked as
    // stopped; the stream then ends by itself and the reload in send() shows it. Closing the stream is the fallback
    // when the server cannot be asked, or answers from another replica.
    const workflowId = get().workflowId;
    if (!workflowId || !copilotStream) return;
    apiFetch(`/workflows/${workflowId}/copilot/stop`, { method: "POST" })
      .catch(() => undefined)
      .finally(stopCopilotStream);
  },

  retry: async () => {
    const last = get().last;
    if (last) await get().send(last.text, last.mode);
  },

  accept: async () => {
    const { conversation, workflowId, selection, deciding } = get();
    const p = conversation?.pending;
    if (!p || !workflowId || deciding) return;
    const editor = useEditor.getState();
    if (editor.workflowId !== workflowId) return;
    const keep = selection ?? allOf(p)!;
    const sorted = (s: Set<number>) => [...s].sort((a, b) => a - b);
    set({ deciding: true }); // a second press was refused as a change by someone else, though the first had gone through
    try {
      await editor.flush(); // earlier edits first: the server applies the proposal to the draft as it is saved
    } catch (e) {
      set({ deciding: false, error: `Could not accept: ${errorText(e)}`, resend: false });
      return;
    }
    // one request: the ticked changes, tests, notes and files are saved together, or nothing is (a refused file
    // used to leave the canvas changed and the proposal stuck open)
    try {
      const out = await apiFetch<{ workflow: CommandResult | null }>(`/workflows/${workflowId}/copilot/proposals/${p.id}/accept`, {
        method: "POST", version: useEditor.getState().version,
        json: { commands: sorted(keep.changes), tests: sorted(keep.tests), notes: keep.notes, files: sorted(keep.files), triggers: sorted(keep.triggers) },
      });
      if (out.workflow) useEditor.getState().adopt(workflowId, out.workflow);
      const { conversation: c, workflowId: open } = get();
      if (open === workflowId) set({ ghost: null, selection: null, conversation: c && { ...c, pending: null } });
    } catch (e) {
      if (get().workflowId !== workflowId) { // another workflow was opened meanwhile: the reload below put this one in its place
        set({ deciding: false });
        return;
      }
      set({ error: `Could not accept: ${errorText(e)}`, resend: false }); // the proposal stays open, nothing was saved
      // the draft changed elsewhere: load the latest, so Accept can be pressed again on it
      if (e instanceof ApiError && e.status === 409) await useEditor.getState().load(workflowId).catch(() => undefined);
    }
    await get().load(workflowId, true).catch(() => undefined); // until it is shown as decided, a press is the same one
    set({ deciding: false });
  },

  reject: async () => {
    const { conversation, workflowId, deciding } = get();
    const p = conversation?.pending;
    if (!p || !workflowId || deciding) return;
    set({ deciding: true, ghost: null, selection: null });
    try {
      await apiFetch(`/workflows/${workflowId}/copilot/proposals/${p.id}`, { method: "POST", json: { status: "rejected" } });
      await get().load(workflowId);
    } catch (e) {
      if (get().workflowId !== workflowId) return; // another workflow was opened meanwhile
      set({ error: `Could not reject: ${errorText(e)}`, resend: false });
      await get().load(workflowId, true).catch(() => undefined); // still open: back on the canvas
    } finally {
      set({ deciding: false });
    }
  },

  openThread: (id) => told("open the conversation", async (workflowId) => {
    await apiFetch(`/workflows/${workflowId}/copilot/threads/${id}/open`, { method: "POST" });
    // the yes to real models was for the conversation it was given in
    set({ ghost: null, selection: null, error: null, cost: null, realRuns: false, asking: null });
    await get().load(workflowId);
  }),

  deleteThread: (id) => told("delete the conversation", async (workflowId) => {
    await apiFetch(`/workflows/${workflowId}/copilot/threads/${id}`, { method: "DELETE" });
    if (get().conversation?.id === id) set({ realRuns: false, asking: null });
    await get().load(workflowId);
  }),

  newChat: () => told("start a new chat", async (workflowId) => {
    await apiFetch(`/workflows/${workflowId}/copilot`, { method: "DELETE" });
    set({ ghost: null, error: null, cost: null, realRuns: false, asking: null });
    await get().load(workflowId);
  }),
}));
