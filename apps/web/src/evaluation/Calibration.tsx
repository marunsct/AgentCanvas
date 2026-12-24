/** Judge calibration (AIQ-08b): how often an evaluator agrees with people on the same runs (Cohen's κ), as a badge
 * for the Evaluators, Release gates and Production tabs, and the form that calibrates it against an annotation
 * queue's criterion or end users' thumbs. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { CalibrationOut, EvaluatorOut, QueueOut } from "../api/generated";
import { useT } from "../i18n";
import { QueryStatus, errorText } from "../ui/QueryStatus";
import { pct } from "./compare";

/** The AI judges a gate can require calibrated (a pairwise judge compares two versions: it cannot be). */
export const CALIBRATED_KINDS = ["llm_judge", "classifier"];

const LEVELS: Record<string, [string, string]> = {
  good: ["status-ok", "good"],
  fair: ["warn", "fair"],
  poor: ["err", "poor"],
  one_sided: ["warn", "one verdict only"],
  too_few: ["warn", "too few runs"],
};

export function calibrationText(c: CalibrationOut | null | undefined): string {
  if (!c) return "not calibrated";
  const kappa = c.kappa == null ? "κ —" : `κ ${c.kappa.toFixed(2)}`;
  return `${kappa} · ${LEVELS[c.level]?.[1] ?? c.level}${c.stale ? " · stale" : ""}`;
}

/** An interval as the messages take it. */
const range = ([low, high]: number[]) => ({ low: low.toFixed(2), high: high.toFixed(2) });

function source(c: CalibrationOut): string {
  return c.labels === "feedback" ? "end users' feedback" : `${c.queue ?? "a queue"} › ${c.criterion ?? ""}`;
}

/** One evaluator's agreement with people: green when good, amber when fair, too few runs or stale, red when poor. */
export function CalibrationBadge({ c }: { c?: CalibrationOut | null }) {
  const t = useT();
  if (!c) return <span className="badge" data-testid="calibration" title="Not compared with people's labels yet">not calibrated</span>;
  const cls = c.stale ? "warn" : (LEVELS[c.level]?.[0] ?? "warn");
  const title = [
    c.kappa_interval && t("calibration.interval", range(c.kappa_interval)),
    `${c.runs} run(s) labelled by ${source(c)}; agreement ${pct(c.agreement ?? null)}`,
    c.stale ? `Stale: ${c.stale}` : null,
    `Calibrated ${new Date(c.at).toLocaleString()}`,
  ].filter(Boolean).join(". ");
  return <span className={`badge ${cls}`} data-testid="calibration" title={title}>{calibrationText(c)}</span>;
}

export function CalibrateForm({ wfId, evaluator }: { wfId: string; evaluator: EvaluatorOut }) {
  const qc = useQueryClient();
  const queues = useQuery({ queryKey: ["queues", wfId], queryFn: () => apiFetch<QueueOut[]>(`/workflows/${wfId}/annotation-queues`) });
  const [labels, setLabels] = useState<"annotation" | "feedback">("annotation");
  const [pick, setPick] = useState("");  // "<queue id>\u0000<criterion>"
  const [runs, setRuns] = useState("50");
  const options = (queues.data ?? []).flatMap((q) => q.rubric.map((c) => ({ value: `${q.id}\u0000${c.name}`, label: `${q.name} › ${c.name}` })));
  const chosen = (pick || options[0]?.value || "").split("\u0000");
  const run = useMutation({
    mutationFn: () => apiFetch<EvaluatorOut>(`/evaluators/${evaluator.id}/calibrate`, {
      method: "POST",
      json: labels === "feedback"
        ? { labels, runs: Number(runs) || 50 }
        : { labels, queue_id: chosen[0], criterion: chosen[1], runs: Number(runs) || 50 },
    }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["evaluators", wfId] }),
  });
  const c = run.data?.calibration ?? evaluator.calibration;
  return (
    <div className="policy-form" data-testid="calibrate">
      <p className="small muted">
        Scores the newest runs people labelled with {evaluator.name} as it is saved, and compares the verdicts. Each run is one
        judge call. Cohen's κ is agreement beyond chance: 0.6 or more is good.
      </p>
      <div className="row gap">
        <select aria-label="labels" value={labels} onChange={(e) => setLabels(e.target.value as "annotation" | "feedback")}>
          <option value="annotation">reviewers' scores</option>
          <option value="feedback">end users' thumbs</option>
        </select>
        {labels === "annotation" && (
          <select aria-label="queue criterion" value={pick || options[0]?.value || ""} onChange={(e) => setPick(e.target.value)}>
            {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        )}
        <label className="row small">runs<input aria-label="runs to score" value={runs} onChange={(e) => setRuns(e.target.value)} style={{ width: 50 }} /></label>
        <button type="button" onClick={() => run.mutate()} disabled={run.isPending || (labels === "annotation" && !options.length)}>
          {run.isPending ? "Calibrating…" : "Calibrate"}
        </button>
      </div>
      {labels === "annotation" && <QueryStatus q={queues} what="annotation queues" empty={<p className="small muted">No annotation queue yet: set one up on the Annotation queues tab, or compare with end users' thumbs.</p>} />}
      {run.error && <p role="alert" className="error-text">{errorText(run.error)}</p>}
      {c && <CalibrationResult wfId={wfId} c={c} />}
    </div>
  );
}

export function CalibrationResult({ wfId, c }: { wfId: string; c: CalibrationOut }) {
  const t = useT();
  const n = c.confusion;
  const earlier = c.earlier ?? [];
  return (
    <div data-testid="calibration-result">
      <p className="small">
        <CalibrationBadge c={c} /> {c.runs} run(s) labelled by {source(c)}: agreement {pct(c.agreement ?? null)},
        κ {c.kappa == null ? "undefined (one verdict only)" : c.kappa.toFixed(2)}{c.kappa_interval && ` (${t("calibration.interval", range(c.kappa_interval))})`}, mean difference {c.mean_error ?? "—"}.
        {c.unscored ? ` ${c.unscored} run(s) the evaluator could not score.` : ""}
        {c.split ? ` ${c.split} run(s) left out: the reviewers split evenly.` : ""}
        {c.runs < (c.min_runs ?? 20) ? ` A release gate needs at least ${c.min_runs ?? 20} runs.` : ""}
      </p>
      {earlier.length > 0 && (
        <p className="small muted" data-testid="calibration-earlier">
          {t("calibration.earlier", { n: earlier.length, kappas: earlier.map((e) => (e.kappa == null ? "—" : e.kappa.toFixed(2))).join(", ") })}
        </p>
      )}
      {c.stale && <p className="small error-text">Stale: {c.stale}. Calibrate it again.</p>}
      <table className="table small" data-testid="confusion">
        <thead><tr><th /><th>People pass</th><th>People fail</th></tr></thead>
        <tbody>
          <tr><th>Judge passes</th><td>{n.both_pass}</td><td>{n.judge_only}</td></tr>
          <tr><th>Judge fails</th><td>{n.people_only}</td><td>{n.both_fail}</td></tr>
        </tbody>
      </table>
      {(c.disagreements?.length ?? 0) > 0 && (
        <p className="small">
          Where they disagreed most:{" "}
          {c.disagreements?.map((d) => (
            <Link key={d.run_id} className="small" to={`/workflows/${wfId}?thread=${d.thread_id}`} title={`judge ${d.judge}, people ${d.people}`}>
              {d.run_id}{" "}
            </Link>
          ))}
        </p>
      )}
    </div>
  );
}
