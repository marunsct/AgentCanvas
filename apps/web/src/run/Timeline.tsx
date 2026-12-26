/** Timeline (M4-T5…T7): one tick per checkpoint; inspect state, edit it, or fork a new branch from it. */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import { useEditor } from "../editor/store";
import { lineageAt } from "./lineage";
import { useRun } from "./runStore";
import { editState, forkRun } from "./session";
import { QueryStatus } from "../ui/QueryStatus";
import { toast } from "../ui/dialog";
import type { ScoreOut } from "../api/generated";
import { ScoreBadge } from "../evaluation/ScoreBadge";
import { noHistory, TrajectoryView } from "./TrajectoryView";
import { RunError } from "./RunError";

export interface Checkpoint {
  checkpoint_id: string;
  parent_checkpoint_id: string | null;
  step: number | null;
  source: string | null;
  next: string[];
  writes: Record<string, unknown> | null;
  created_at: string | null;
}

/** The state saved at one checkpoint: read only for the tick picked, since each holds the whole conversation. */
interface CheckpointState {
  checkpoint_id: string;
  values: Record<string, unknown>;
}

const HISTORY_LIMIT = 200;

export function Timeline() {
  const wf = useEditor((s) => s.wf);
  const threadId = useRun((s) => s.threadId);
  const runSeq = useRun((s) => s.runSeq);
  const running = useRun((s) => s.running || s.starting); // starting: a fork was pressed and has not begun
  const setHighlight = useRun((s) => s.setHighlight);
  const history = useQuery({
    queryKey: ["history", threadId, runSeq],
    queryFn: () => apiFetch<Checkpoint[]>(`/threads/${threadId}/history?limit=${HISTORY_LIMIT}`),
    enabled: Boolean(threadId),
    // a run ending (runSeq) refetches: keep the ticks, and the checkpoint being edited, on screen meanwhile
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[1] === threadId ? keepPreviousData(prev) : undefined),
  });
  const ticks = useMemo(() => [...(history.data ?? [])].reverse(), [history.data]);
  const [selected, setSelected] = useState<string | null>(null);
  const index = ticks.findIndex((t) => t.checkpoint_id === selected);
  const cp = index >= 0 ? ticks[index] : undefined;
  const [draft, setDraft] = useState("");
  const unsupported = noHistory(history.error);
  const [chosen, setView] = useState<"checkpoints" | "trajectory">("checkpoints");
  const view = unsupported ? "trajectory" : chosen;
  // keyed on the checkpoint, not the object: a refetch hands back a new one and used to wipe what was being typed
  const cpId = cp?.checkpoint_id;
  const state = useQuery({
    queryKey: ["checkpoint", threadId, cpId],
    queryFn: () => apiFetch<CheckpointState>(`/threads/${threadId}/checkpoints/${cpId}`),
    enabled: Boolean(threadId && cpId),
    staleTime: Infinity, // a checkpoint never changes once saved
  });
  const values = state.data?.values;
  useEffect(() => setDraft(values ? JSON.stringify(values, null, 2) : ""), [cpId, values]);
  useEffect(() => () => setHighlight([]), [setHighlight]);

  if (!threadId) return <p className="muted pad">Run the workflow to see its timeline.</p>;
  const name = (id: string) => wf?.nodes.find((n) => n.id === id)?.name ?? id;
  // the node whose step produced this checkpoint: the previous checkpoint's single `next` node
  const producer = index > 0 && ticks[index - 1].next.length === 1 ? ticks[index - 1].next[0] : undefined;
  let parsed: Record<string, unknown> | null = null;
  try {
    parsed = draft ? (JSON.parse(draft) as Record<string, unknown>) : null;
  } catch {
    parsed = null;
  }
  const changed = (): Record<string, unknown> | undefined => {
    if (!parsed || !values) return undefined;
    const out = Object.fromEntries(Object.entries(parsed).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(values[k])));
    return Object.keys(out).length ? out : undefined;
  };

  const views = (
    <div className="toolbar-group" role="group" aria-label="Timeline view">
      {(["checkpoints", "trajectory"] as const).map((v) => (
        <button type="button" key={v} className={view === v ? "active" : ""} aria-pressed={view === v} disabled={v === "checkpoints" && unsupported !== null} onClick={() => setView(v)}
          title={v === "trajectory" ? "What each step, agent and helper did, as a tree with times" : "Every saved state: inspect, edit, fork"}>
          {v === "trajectory" ? "Trajectory" : "Checkpoints"}
        </button>
      ))}
    </div>
  );
  if (view === "trajectory") {
    return (
      <div className="timeline" data-testid="timeline">
        <div className="row gap"><ThreadScores threadId={threadId} runSeq={runSeq} /><span className="spacer" />{views}</div>
        <RunError compact />
        {unsupported && <p className="muted small">{unsupported}</p>}
        <TrajectoryView threadId={threadId} runSeq={runSeq} onPick={(id) => setHighlight([id])} />
      </div>
    );
  }

  return (
    <div className="timeline" data-testid="timeline">
      <div className="row gap"><ThreadScores threadId={threadId} runSeq={runSeq} /><span className="spacer" />{views}</div>
      <RunError compact />
      <div className="ticks" role="listbox" aria-label="checkpoints">
        {history.data?.length === HISTORY_LIMIT && <small className="muted" title="Older checkpoints are kept but not listed here">Showing the last {HISTORY_LIMIT} checkpoints</small>}
        {ticks.map((t, i) => (
          <button type="button" role="option" key={t.checkpoint_id} aria-selected={t.checkpoint_id === selected}
            className={`tick${t.checkpoint_id === selected ? " active" : ""}`}
            title={`${t.source ?? ""} · ${t.created_at ?? ""}`}
            onClick={() => { setSelected(t.checkpoint_id); setHighlight(t.next); }}>
            <b>{t.step ?? i}</b>
            <span>{t.next.length ? `→ ${t.next.map(name).join(", ")}` : "end"}</span>
          </button>
        ))}
        {history.isFetching && <span className="muted">…</span>}
        {history.isError && <QueryStatus q={history} what="the history" />}
      </div>
      {cp && (
        <div className="checkpoint">
          <div className="row gap">
            <small className="muted">checkpoint {cp.checkpoint_id.slice(0, 13)}… · step {cp.step} · {cp.source}</small>
            <span className="spacer" />
            <SaveEdit disabled={running || !parsed || !changed()} onSave={() => editState(cp.checkpoint_id, changed() ?? {}, producer)} />
            <button type="button" className="primary" disabled={running || (draft !== "" && !parsed)}
              onClick={() => void forkRun(cp.checkpoint_id, { values: changed(), asNode: changed() ? producer : undefined })}>
              ⑂ Fork from here
            </button>
            <button type="button" disabled={running || (draft !== "" && !parsed)} title="continue in a new thread; this one stays unchanged"
              onClick={() => void forkRun(cp.checkpoint_id, { values: changed(), asNode: changed() ? producer : undefined, copy: true })}>
              Fork to new thread
            </button>
          </div>
          {state.isError && <QueryStatus q={state} what="this checkpoint's state" />}
          <textarea className={`mono${draft && !parsed ? " invalid" : ""}`} rows={5} value={draft}
            placeholder={state.isPending ? "Loading…" : undefined}
            onChange={(e) => setDraft(e.target.value)} aria-label="checkpoint state" />
          <Lineage ticks={ticks} index={index} name={name} onPick={(id) => setHighlight([id])} />
        </div>
      )}
    </div>
  );
}

/** "Written by" per channel at the selected checkpoint (FR-X-18); clicking a writer highlights it. */
function Lineage({ ticks, index, name, onPick }: {
  ticks: Checkpoint[]; index: number; name: (id: string) => string; onPick: (id: string) => void;
}) {
  const lineage = useMemo(() => lineageAt(ticks, index), [ticks, index]);
  const channels = Object.keys(lineage).sort();
  if (!channels.length) return null;
  return (
    <div className="lineage" aria-label="data field lineage">
      <small className="muted">Written by</small>
      <ul>
        {channels.map((ch) => {
          const w = lineage[ch];
          return (
            <li key={ch} data-testid={`lineage-${ch}`}>
              <code>{ch}</code> ←{" "}
              {w.writer === "input"
                ? <span>run input</span>
                : <button type="button" className="link" onClick={() => onPick(w.writer)}>{name(w.writer)}</button>}
              <small className="muted"> · step {w.step ?? "?"}</small>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** Scores the thread's runs were given (online evaluators, S13): shown above the checkpoints when there are any. */
function ThreadScores({ threadId, runSeq }: { threadId: string; runSeq: number }) {
  const scores = useQuery({ queryKey: ["thread-scores", threadId, runSeq], queryFn: () => apiFetch<ScoreOut[]>(`/threads/${threadId}/scores`) });
  if (!scores.data?.length) return null;
  return (
    <div className="row gap small" data-testid="thread-scores">
      <span className="muted">Scores</span>
      {scores.data.map((s) => <ScoreBadge key={s.id} s={s} />)}
    </div>
  );
}

/** "Save edit" on a checkpoint: busy while it saves, a notice when it is saved, the reason when it is not (it used to
 * say nothing either way). */
export function SaveEdit({ disabled, onSave }: { disabled: boolean; onSave: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await onSave();
      toast(useRun.getState().breakpoint ? "Saved the edit. ⏵ Continue in the Run tab goes on from it." : "Saved the edit to this checkpoint.");
    } catch (e) {
      setError(`Not saved: ${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      {error && <span className="error-text small" role="alert">{error}</span>}
      <button type="button" disabled={disabled || busy} onClick={() => void save()}>{busy ? "Saving…" : "Save edit"}</button>
    </>
  );
}
