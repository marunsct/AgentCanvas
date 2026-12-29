/** Guided build (FR-X-24): the steps of the first-run tutorial, each checked against the real workflow. Pure. */
import type { Command } from "../ir/commands";
import type { WF } from "../ir/model";

export interface TutorRun {
  finished: boolean; // some run of this tour reached RUN_FINISHED
  interrupted: boolean; // some run of this tour paused for a human
}

export interface TutorStep {
  id: string;
  title: string;
  concept: string; // the idea this step teaches, in one or two sentences
  todo: string; // what to do on the canvas
  done: (wf: WF, run: TutorRun) => boolean;
}

const nodesOf = (wf: WF, type: string) => wf.nodes.filter((n) => n.type === type);
/** Steps reachable from `id` along flow edges (`id` included). */
function reachable(wf: WF, id: string): Set<string> {
  const seen = new Set([id]);
  const queue = [id];
  while (queue.length) {
    const at = queue.shift()!;
    for (const e of wf.edges) {
      if (e.kind === "flow" && e.source.node === at && !seen.has(e.target.node)) {
        seen.add(e.target.node);
        queue.push(e.target.node);
      }
    }
  }
  return seen;
}
/** True when `id` lies on a connected flow path from START to END. */
const onRunPath = (wf: WF, id: string) => reachable(wf, "START").has(id) && reachable(wf, id).has("END");

/** True when a run also goes past `id`: the arrow it was put in place of is still there, so what follows it runs twice
 * (the AI answered twice and approval was asked twice). Arrows from one dot run side by side; from another of the
 * step's dots they are another path. */
function bypassed(wf: WF, id: string): boolean {
  const after = reachable(wf, id);
  const flows = wf.edges.filter((e) => e.kind === "flow");
  return flows.some((into) => into.target.node === id && flows.some((e) => e.target.node !== id && after.has(e.target.node)
    && e.source.node === into.source.node && (e.source.port ?? "") === (into.source.port ?? "")));
}

export const STARTER_PROMPT = "Answer briefly: {{ state.question }}";
/** The starter's model when the project has none (setup skipped, "Continue anyway"): the one the templates come with,
 * for a server with a key of its own. */
export const FALLBACK_MODEL = { model: "anthropic:claude-haiku-5-5" };

/** The workflow a guided build starts from, as editor commands (one undo step): ▶ Start → Ask AI → ■ Finish with
 * `question` in and `answer` out, and an AI model plugged in — following the project's model from setup, when it has
 * one (as a block added on the canvas does). */
export function starterCommands(model: Record<string, unknown> | null): Command[] {
  return [
    { op: "SetChannels", channels: [
      { name: "question", io: "in", description: "What to ask" }, { name: "answer", io: "out", description: "The AI's reply" },
    ] },
    { op: "AddNode", node: { id: "n_ask", type: "core.llm", name: "ask_ai", label: "Ask AI", config: { prompt: STARTER_PROMPT, output: "answer" } } },
    { op: "Connect", edge: { id: "e_start", kind: "flow", source: { node: "START" }, target: { node: "n_ask" } } },
    { op: "Connect", edge: { id: "e_end", kind: "flow", source: { node: "n_ask" }, target: { node: "END" } } },
    { op: "AddResource", resource: { id: "r_model", type: "model.chat", name: "model", config: model ? { ...model, use_project_model: true } : FALLBACK_MODEL } },
    { op: "Connect", edge: { id: "w_model", kind: "wiring", source: { node: "r_model" }, target: { node: "n_ask", port: "model" } } },
  ];
}

/** The guided build: a first result in the first step (the starter workflow is ready to run), then data fields,
 * paths and a person in the loop. */
export const STEPS: TutorStep[] = [
  {
    id: "run",
    title: "Run your first workflow",
    concept: "This workflow is ready: ▶ Start → Ask AI → ■ Finish, with an AI model plugged in. A run tries it with real input; every step is saved as it happens, so you can look back at (and replay) any point in the Timeline below.",
    todo: "Open the Run tab, type a question (for example: What is a graph?) and press ▶ Run.",
    done: (_wf, run) => run.finished,
  },
  {
    id: "state",
    title: "Give it another data field",
    concept: "question and answer are data fields: named boxes every step can read and write. The Ask AI step's instructions use them through Insert data, which writes {{ state.<field> }} and shows it as a pill.",
    todo: "Click empty canvas and open the data fields above the run's result. Press “+ Data field” and name the field tone. Then click Ask AI and add {{ state.tone }} to its instructions, e.g. Answer in a {{ state.tone }} tone: {{ state.question }}.",
    done: (wf) => wf.state.channels.some((c) => c.name === "tone")
      && nodesOf(wf, "core.llm").some((n) => String(n.config?.prompt ?? "").includes("state.tone")),
  },
  {
    id: "route",
    title: "Choose a path",
    concept: "A “Choose a path” step sends each run down one of several paths by a rule, such as state.tone == \"formal\". Arrows from its outputs decide where each path goes.",
    todo: "Drag “Choose a path” from the left onto the canvas. Connect ▶ Start to it, and its default output to Ask AI. Then click the old arrow from ▶ Start to Ask AI and press Delete: with both arrows, Ask AI would run twice.",
    done: (wf) => nodesOf(wf, "core.router").some((n) => onRunPath(wf, n.id) && !bypassed(wf, n.id)),
  },
  {
    id: "approval",
    title: "Put a human in the loop",
    concept: "An “Ask for approval” step pauses the run until a person approves or rejects in the Run tab or the Inbox; the run then continues exactly where it stopped.",
    todo: "Add a data field named approved, as you did with tone. Put an “Ask for approval” step between Ask AI and Finish (connect Ask AI to it and it to Finish, and delete the old arrow from Ask AI to Finish). In its settings choose answer under “What the person reviews” and approved under “Save the decision in”. Then run again (fill in tone in the Run tab, e.g. friendly) and approve it.",
    done: (wf, run) => nodesOf(wf, "core.approval").some((n) => onRunPath(wf, n.id) && !bypassed(wf, n.id)) && run.interrupted,
  },
];

/** Whether the workflow has everything the guided build adds to it: a guided build started again needs a fresh one. */
export const built = (wf: WF): boolean => STEPS.every((s) => s.done(wf, { finished: true, interrupted: true }));

/** Index of the first step that is not done yet (STEPS.length when the tour is complete). */
export function currentStep(wf: WF, run: TutorRun): number {
  const i = STEPS.findIndex((s) => !s.done(wf, run));
  return i === -1 ? STEPS.length : i;
}
