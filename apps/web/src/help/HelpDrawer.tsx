/** The beginner guide: what an agentic workflow is, the words on the canvas, and a first build — no AI knowledge assumed. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router";
import { apiFetch } from "../api/client";
import { PROJECT_ID } from "../api/queries";
import { useCopilot } from "../copilot/copilot";
import { useEditor } from "../editor/store";
import { useUi } from "../editor/ui";
import { NextSteps } from "../guide/NextSteps";
import { guidedWorkflow } from "../tutor/start";
import { startTour, tourFor } from "../tutor/Tutor";

const SEEN = "agentcanvas.helpSeen";

function seen(): boolean {
  try { return localStorage.getItem(SEEN) === "1"; } catch { return true; } // no storage: don't pop up every time
}

/** Open the guide by itself once, the first time someone opens an empty workflow, unless the guided build or the
 * Copilot is about to fill it (both start from an empty workflow): the guide would cover the card or the chat. */
export function useFirstVisitHelp() {
  const wfId = useEditor((s) => s.wf?.id);
  const empty = useEditor((s) => Boolean(s.wf && s.wf.nodes.length === 0 && s.wf.resources.length === 0));
  const asked = useRef(Boolean(useCopilot.getState().request)); // Home's "Build it with the Copilot" sent one
  useEffect(() => {
    if (!empty || !wfId || seen()) return;
    if (asked.current || useCopilot.getState().request || tourFor() === wfId) return;
    useUi.getState().setHelp(true);
  }, [empty, wfId]);
}

function dismiss() {
  try { localStorage.setItem(SEEN, "1"); } catch { /* ignore */ }
  useUi.getState().setHelp(false);
}

export function HelpDrawer() {
  const open = useUi((s) => s.help);
  const wf = useEditor((s) => s.wf);
  const navigate = useNavigate();
  const qc = useQueryClient();
  useEffect(() => { // Escape closes it, unless a dialog or menu over it is what Escape is for
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented && !document.querySelector("[role=dialog], [role=menu]")) dismiss();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
  // the guided build says "this workflow is ready: Start → Ask AI → Finish": in a workflow that is something else it
  // was wrong from the first step on, so it opens its own
  const elsewhere = useMutation({
    mutationFn: async () => guidedWorkflow((await apiFetch<{ items: { id: string; name: string }[] }>(`/projects/${PROJECT_ID}/workflows`)).items),
    onSuccess: (id) => {
      startTour(id);
      dismiss();
      void qc.invalidateQueries({ queryKey: ["workflows"] });
      navigate(`/workflows/${id}`);
    },
  });
  if (!open) return null;
  const tour = () => {
    if (!wf) return;
    if (tourFor() !== wf.id && (wf.nodes.length || wf.resources.length)) { elsewhere.mutate(); return; }
    startTour(wf.id);
    dismiss();
  };
  return (
    <aside className="help-drawer" aria-label="beginner guide" data-testid="help-drawer">
      <div className="row gap">
        <h3>Welcome! Here is how this works</h3>
        <button type="button" className="link help-close" onClick={dismiss} aria-label="close the guide">✕</button>
      </div>

      <h4>What you are building</h4>
      <p>
        A <b>workflow</b> is a recipe that a computer follows, one step at a time. Some steps use <b>AI</b> to read,
        write or decide; others ask a <b>person</b>, call a web service, or tidy up data. An <b>agentic</b> workflow
        is one where an AI can also decide what to do next and use tools on its own.
      </p>
      <p className="muted small">Example: read a customer email → AI decides if it is urgent → urgent ones go to a person
        for approval → AI drafts a reply.</p>

      <h4>The words you will see</h4>
      <dl>
        <dt>Block / step</dt>
        <dd>A box on the canvas that does one thing, like <i>Ask AI</i> or <i>Ask for approval</i>. Drag them in from the left.</dd>
        <dt>▶ Start and ■ Finish</dt>
        <dd>Every run begins at Start and ends at Finish. Steps in between run in the order of the arrows.</dd>
        <dt>Arrows (grey)</dt>
        <dd>Decide what runs next. Drag from the dot on the right of a block to the dot on the top-left of the next one.</dd>
        <dt>AI model</dt>
        <dd>The AI “brain” (Claude, GPT, Gemini, a local model…). AI steps need one plugged into their <i>model</i> input.</dd>
        <dt>Add-ons (dashed outline)</dt>
        <dd>Things that plug into a step instead of running on their own: AI models, tools, limits, safety checks.
          They connect with coloured, dashed lines.</dd>
        <dt>Data fields</dt>
        <dd>The workflow's notepad: named boxes like <code>question</code> and <code>answer</code> that steps read from
          and write to. Click empty canvas to add them in the panel on the right. In text you write, put one in with
          <b>Insert data</b>: it shows as a named pill.</dd>
        <dt>Agent</dt>
        <dd>An AI that works in a loop: it thinks, uses a tool, looks at the result, and repeats until the job is done.</dd>
        <dt>Tool</dt>
        <dd>Something an agent can use, such as calling a web service or running a Python function.</dd>
        <dt>Run</dt>
        <dd>Trying the workflow with some input. Open the <b>Run</b> tab (or press <b>▶ Test</b>).</dd>
      </dl>

      <h4>Build your first workflow (5 steps)</h4>
      <ol>
        <li>Click empty canvas. In the right panel press <b>+ Data field</b> twice and name the fields <code>question</code> and <code>answer</code>.</li>
        <li>Click the dot on the right of <b>▶ Start</b> and choose <b>Ask AI</b>. It is added and connected for you.</li>
        <li>In the right panel, write the instructions, e.g. <i>Answer simply:</i>, press <b>Insert data</b> and pick <code>question</code>, and set <i>Save the reply in</i> to <code>answer</code>.</li>
        <li>Click the coloured square marked <i>model</i> on the Ask AI block and choose <b>AI model</b>. Then click the Ask AI block's right-hand dot and choose <b>Finish</b>.</li>
        <li>Open the <b>Run</b> tab, type <i>What is an AI agent?</i> in the <b>question</b> box and press <b>▶ Run</b>.</li>
      </ol>

      <h4>Make it do real work</h4>
      <NextSteps compact onPublish={(tab) => { dismiss(); useUi.getState().setPublish(tab); }} />

      <h4>Getting unstuck</h4>
      <ul>
        <li><b>Hover</b> over any dot on a block to see what it is for.</li>
        <li><b>Click</b> a dot to see everything that can connect to it, and add it in one click.</li>
        <li>A red <b>⛔</b> on a block means something is missing. The <b>Problems</b> list at the bottom says what happened and how to fix it; click a problem to jump to the block.</li>
        <li>If an arrow refuses to connect, a message at the bottom of the canvas explains why.</li>
        <li>Made a mistake? <b>↶</b> (or Ctrl/⌘+Z) undoes it. Everything saves automatically.</li>
        <li>Prefer to start from a working example? The home page has ready-made templates.</li>
      </ul>

      <div className="row gap">
        <button type="button" className="primary" onClick={tour} disabled={elsewhere.isPending} data-testid="help-tour">Guide me step by step</button>
        <button type="button" onClick={dismiss}>Got it</button>
      </div>
      {elsewhere.error && <p className="error-text small" role="alert">{(elsewhere.error as Error).message}</p>}
      <p className="muted small">You can reopen this guide any time with <b>❓ Help</b> at the top.</p>
    </aside>
  );
}
