/** Guided build (FR-X-24): a card that teaches one concept per step and advances when the canvas shows it done. It
 * starts on a ready-to-run workflow: an empty one gets the starter (Start → Ask AI → Finish with the project's model). */
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useSetup } from "../api/queries";
import { useEditor } from "../editor/store";
import { useUi } from "../editor/ui";
import { NextSteps } from "../guide/NextSteps";
import { useRun } from "../run/runStore";
import { currentStep, starterCommands, STEPS, type TutorRun } from "./steps";

// the workflow the tour runs on, and what its runs have shown so far: kept in the browser, so leaving the editor
// (or closing the tab) and coming back resumes the step reached, rather than starting over at "Run it"
const KEY = "agentcanvas.tour";
const SEEN = "agentcanvas.tour.seen";

export function startTour(workflowId: string) {
  try {
    if (localStorage.getItem(KEY) !== workflowId) localStorage.removeItem(SEEN); // another workflow: from the start
    localStorage.setItem(KEY, workflowId);
  } catch { /* storage unavailable: the tour just won't persist */ }
  window.dispatchEvent(new Event(TOUR_EVENT));
}

const TOUR_EVENT = "agentcanvas:tour"; // a tour started while the editor is open (from the beginner guide)

/** The workflow the guided build runs on, if one is under way. */
export function tourFor(): string | null {
  try { return localStorage.getItem(KEY); } catch { return null; }
}

function seenFor(workflowId: string | null): TutorRun {
  try {
    const kept = JSON.parse(localStorage.getItem(SEEN) ?? "null") as (TutorRun & { id: string }) | null;
    if (kept && kept.id === workflowId) return { finished: Boolean(kept.finished), interrupted: Boolean(kept.interrupted) };
  } catch { /* nothing kept */ }
  return { finished: false, interrupted: false };
}

function keepSeen(workflowId: string, seen: TutorRun) {
  try { localStorage.setItem(SEEN, JSON.stringify({ id: workflowId, ...seen })); } catch { /* ignore */ }
}

/** Where "Start the guided build" goes: the guided build under way (its workflow still exists), or the workflow an
 * earlier one made, rather than another "My first workflow" each time. */
export function resumeTarget(workflows: { id: string; name: string }[]): string | null {
  const now = tourFor();
  if (now && workflows.some((w) => w.id === now)) return now;
  return workflows.find((w) => w.name === TOUR_NAME)?.id ?? null;
}

export const TOUR_NAME = "My first workflow";

export function Tutor() {
  const wf = useEditor((s) => s.wf);
  const [active, setActive] = useState(() => tourFor());
  const finishedSeq = useRun((s) => s.runSeq);
  const [startSeq] = useState(() => useRun.getState().runSeq); // runSeq is cumulative: count only runs after mount
  const interrupts = useRun((s) => s.interrupts.length);
  const error = useRun((s) => s.error);
  const [seen, setSeen] = useState<TutorRun>(() => seenFor(active));
  useEffect(() => { setSeen(seenFor(active)); }, [active]); // another tour started: what it has shown
  useEffect(() => { if (active && (seen.finished || seen.interrupted)) keepSeen(active, seen); }, [active, seen]);
  const [folded, setFolded] = useState(false); // to its title bar, to leave the palette its room
  const setup = useSetup();
  const seeded = useRef<string | null>(null); // the workflow the starter was considered for (once each)
  const setupKnown = Boolean(setup.data) || setup.isError;
  useEffect(() => { // the tour's workflow is empty: give it the starter, ready to run, with the project's model
    if (!wf || active !== wf.id || seeded.current === wf.id || !setupKnown) return;
    seeded.current = wf.id;
    if (wf.nodes.length || wf.resources.length || wf.state.channels.length) return;
    const dm = setup.data?.default_model;
    const model = dm ? Object.fromEntries(Object.entries(dm).filter(([, v]) => v != null)) : null;
    useEditor.getState().dispatch(starterCommands(model));
  }, [wf, active, setupKnown, setup.data]);
  useEffect(() => {
    const on = () => setActive(tourFor());
    window.addEventListener(TOUR_EVENT, on);
    return () => window.removeEventListener(TOUR_EVENT, on);
  }, []);
  // only runs of the tour's own workflow count (the editor stays open when another workflow is opened in it)
  const tourId = useRef(active);
  tourId.current = active;
  useEffect(() => {
    if (finishedSeq > startSeq && !error && useEditor.getState().wf?.id === tourId.current) setSeen((s) => ({ ...s, finished: true }));
  }, [finishedSeq, startSeq, error]);
  useEffect(() => {
    if (interrupts > 0 && useEditor.getState().wf?.id === tourId.current) setSeen((s) => ({ ...s, interrupted: true }));
  }, [interrupts]);
  if (!wf || active !== wf.id) return null;
  const i = currentStep(wf, seen);
  const close = () => {
    try { localStorage.removeItem(KEY); localStorage.removeItem(SEEN); } catch { /* ignore */ }
    setActive(null);
  };

  if (i >= STEPS.length) {
    return (
      <aside className="tutor" aria-label="guided build" data-testid="tutor">
        <h4>🎉 You built a human-in-the-loop agent workflow</h4>
        <p className="small">Runs, data fields, paths and a person in the loop — the whole model. Next, make it do real work:</p>
        <NextSteps compact onPublish={(tab) => useUi.getState().setPublish(tab)} />
        <p className="small muted">Or try a template, save a run as a test case, or publish it with Publish in the top bar.</p>
        <div className="row gap"><Link to="/" className="small">Templates</Link><span className="spacer" /><button type="button" className="small" onClick={close}>Close</button></div>
      </aside>
    );
  }
  const step = STEPS[i];
  return (
    <aside className="tutor" aria-label="guided build" data-testid="tutor">
      <div className="row gap">
        <small className="muted">Guided build · step {i + 1} of {STEPS.length}</small>
        <span className="spacer" />
        <button type="button" className="link small" onClick={() => setFolded(!folded)} aria-expanded={!folded}
          aria-label={folded ? "unfold the guided build" : "fold the guided build"} title={folded ? "Show the step" : "Fold to this bar"}>
          {folded ? "▴" : "▾"}</button>
        <button type="button" className="link small" onClick={close} aria-label="close the guided build">✕</button>
      </div>
      <div className="tutor-progress" aria-hidden="true">
        {STEPS.map((s, k) => <span key={s.id} className={k < i ? "done" : k === i ? "now" : ""} />)}
      </div>
      <h4 data-testid="tutor-step">{step.title}</h4>
      {!folded && <>
        <p className="small">{step.concept}</p>
        <p className="small"><b>Do:</b> {step.todo}</p>
      </>}
    </aside>
  );
}
