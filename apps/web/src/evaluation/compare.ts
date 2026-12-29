/** Pure helpers for the Evaluation page: the results grid and the comparison of two experiments. */
import type { ExperimentOut, ExperimentResultOut } from "../api/generated";
import { CATEGORIES } from "./RedTeam";

export interface GridRow {
  key: string; // the example, and which run of it when an experiment repeats its examples
  exampleId: string;
  position: number;
  repetition: number;
  cells: (ExperimentResultOut | undefined)[]; // one per target
}

/** Examples (each run of an example, when repeated) x targets, in dataset order. */
export function grid(results: ExperimentResultOut[], targets: number): GridRow[] {
  const rows = new Map<string, GridRow>();
  for (const r of results) {
    const repetition = r.repetition ?? 0;
    const key = `${r.example_id}:${repetition}`;
    const row = rows.get(key) ?? { key, exampleId: r.example_id, position: r.position, repetition, cells: Array(targets).fill(undefined) };
    row.cells[r.target] = r;
    rows.set(key, row);
  }
  return [...rows.values()].sort((a, b) => a.position - b.position || a.repetition - b.repetition);
}

/** Whether a finished result passed every evaluator (undefined while it runs). A `pairwise` judge says which of two
 * answers is better, not whether this one is right: it does not count, as on the server. */
export function passed(r: ExperimentResultOut | undefined, pairwise: readonly string[] = []): boolean | undefined {
  if (!r || r.status !== "done") return undefined;
  return r.scores.every((s) => s.passed || pairwise.includes(s.evaluator));
}

export interface EvaluatorDelta { evaluator: string; before: number | null; after: number | null; delta: number | null }
export interface Comparison {
  evaluators: EvaluatorDelta[];
  passRate: { before: number | null; after: number | null; delta: number | null };
  improved: string[]; // example ids that failed in the baseline and pass now
  regressed: string[];
}

const diff = (a: number | null | undefined, b: number | null | undefined) =>
  a == null || b == null ? null : Math.round((b - a) * 10000) / 10000;

/** `after` against the baseline `before`, comparing one target of each (the first by default). */
export function compare(
  before: ExperimentOut, beforeResults: ExperimentResultOut[],
  after: ExperimentOut, afterResults: ExperimentResultOut[],
  targets: [number, number] = [0, 0],
): Comparison {
  const a = before.summary[targets[0]];
  const b = after.summary[targets[1]];
  const names = [...new Set([...(a?.evaluators ?? []), ...(b?.evaluators ?? [])].map((e) => e.evaluator))];
  const mean = (s: typeof a, name: string) => s?.evaluators.find((e) => e.evaluator === name)?.mean ?? null;
  // an example passes when every run of it did (an experiment may run each example several times); unknown while any runs
  const outcome = (exp: ExperimentOut, rs: ExperimentResultOut[], t: number) => {
    const out = new Map<string, boolean | undefined>();
    for (const r of rs.filter((x) => x.target === t)) {
      const p = passed(r, exp.pairwise);
      const seen = out.has(r.example_id) ? out.get(r.example_id) : true;
      out.set(r.example_id, seen === undefined || p === undefined ? undefined : seen && p);
    }
    return out;
  };
  const was = outcome(before, beforeResults, targets[0]);
  const now = outcome(after, afterResults, targets[1]);
  const improved: string[] = [];
  const regressed: string[] = [];
  for (const [id, p] of now) {
    const q = was.get(id);
    if (p === undefined || q === undefined) continue;
    if (p && !q) improved.push(id);
    if (!p && q) regressed.push(id);
  }
  return {
    evaluators: names.map((n) => ({ evaluator: n, before: mean(a, n), after: mean(b, n), delta: diff(mean(a, n), mean(b, n)) })),
    passRate: { before: a?.pass_rate ?? null, after: b?.pass_rate ?? null, delta: diff(a?.pass_rate, b?.pass_rate) },
    improved,
    regressed,
  };
}

/** "0.83" / "—" */
export const fmt = (v: number | null | undefined, digits = 2) => (v == null ? "—" : v.toFixed(digits));
/** Whole percents, but never 100% while one failed, nor 0% while one passed. */
export const pct = (v: number | null | undefined) => {
  if (v == null) return "—";
  const whole = Math.round(v * 100);
  if ((whole === 100 && v < 1) || (whole === 0 && v > 0)) return `${Math.min(99.9, Math.max(0.1, Math.round(v * 1000) / 10))}%`;
  return `${whole}%`;
};

/** The dataset offered first: the newest that is not a red-team run's attacks (every example's split is the category
 * it attacks with), so the attacks one run leaves behind do not become the default everywhere. */
export function firstDataset<T extends { splits: Record<string, number> }>(datasets: T[] = []): T | undefined {
  const attacks = (d: T) => {
    const splits = Object.keys(d.splits);
    return splits.length > 0 && splits.every((s) => s in CATEGORIES);
  };
  return datasets.find((d) => !attacks(d)) ?? datasets[0];
}

/** The most targets the API takes in one experiment. */
export const MAX_TARGETS = 10;

/** Convert and compare (S25): one target per installed framework the experiment does not run on yet. Not the demo
 * engine (echo): it calls no model, and it would take a real framework's place. */
export function frameworksToCompare<T extends { framework: string }>(
  frameworks: { id: string }[], own: string, targets: T[], blank: () => Omit<T, "framework">,
): T[] {
  const covered = new Set(["echo", ...targets.map((t) => t.framework || own)]);
  return frameworks.filter((f) => !covered.has(f.id)).map((f) => ({ ...blank(), framework: f.id }) as T);
}
