/** Staged rollouts (AIQ-03) in words and in the API's terms: shared by the Publish drawer's panel (RolloutSection) and
 * the Inbox's release requests (ApprovalSection). */
import type { RolloutOut, RolloutRules } from "../api/generated";
import { t } from "../i18n";

/** "5, 25, 50, 100" as rising percentages, or why not. */
export function parseSteps(text: string): number[] | string {
  const parts = text.split(/[\s,%]+/).filter(Boolean);
  if (!parts.length) return "Give at least one step, e.g. 5, 25, 50, 100.";
  const steps = parts.map(Number);
  if (steps.some((n) => !Number.isInteger(n) || n < 1 || n > 100)) return "Each step is a whole percentage from 1 to 100.";
  if (steps.some((n, i) => i > 0 && n <= steps[i - 1])) return "Steps rise: each is larger than the one before.";
  if (steps.length > 10) return "At most 10 steps.";
  return steps;
}

/** A share as people read it: 0.05 → "5 %"; none → "–". */
export function pct(rate: number | null | undefined): string {
  return rate == null ? "–" : `${Math.round(rate * 1000) / 10} %`;
}

export interface RulesForm {
  min_runs: string; error_points: string; guard_points: string; score_drop: string; cost_more: string; time_more: string; abort_on_eval_alert: boolean;
  advance_after_minutes: string;
}

export const DEFAULT_RULES: RulesForm = {
  min_runs: "20", error_points: "5", guard_points: "5", score_drop: "0.1", cost_more: "", time_more: "", abort_on_eval_alert: true, advance_after_minutes: "",
};

/** The rules as the API takes them: points are percentage points (5 → 0.05); an empty box turns that rule off. */
export function rulesOf(f: RulesForm): RolloutRules {
  const num = (t: string) => (t.trim() === "" || !Number.isFinite(Number(t)) ? null : Number(t));
  const points = (t: string) => { const n = num(t); return n === null ? null : Math.round(n * 100) / 10_000; };
  const minutes = num(f.advance_after_minutes);
  return {
    min_runs: Math.max(1, Math.floor(num(f.min_runs) ?? 20)),
    max_error_rate_increase: points(f.error_points),
    max_guard_block_rate_increase: points(f.guard_points),
    max_score_drop: num(f.score_drop),
    max_cost_increase: points(f.cost_more),
    max_latency_increase: points(f.time_more),
    abort_on_eval_alert: f.abort_on_eval_alert,
    advance_after_minutes: minutes === null || minutes < 1 ? null : Math.floor(minutes),
  };
}

/** What a rollout does now, in a sentence. */
export function describe(ro: RolloutOut): string {
  if (ro.mode === "shadow") return `shadow: ${ro.percent} % of v${ro.live_semver ?? "?"}'s runs run again on v${ro.candidate_semver}, unseen`;
  return `canary: ${ro.percent} % of new conversations get v${ro.candidate_semver} (step ${ro.step + 1} of ${ro.steps.length}: ${ro.steps.join(" → ")} %)`;
}

/** The rules, in words. */
export function rulesText(r: RolloutRules, mode: string): string {
  const parts = [
    r.max_error_rate_increase != null && `its error rate is ${pct(r.max_error_rate_increase)} above live's`,
    r.max_guard_block_rate_increase != null && `guards stop ${pct(r.max_guard_block_rate_increase)} more of its runs`,
    r.max_score_drop != null && `its mean online score is ${r.max_score_drop} lower`,
    r.max_cost_increase != null && t("rollout.costRule", { more: pct(r.max_cost_increase) }),
    r.max_latency_increase != null && t("rollout.timeRule", { more: pct(r.max_latency_increase) }),
    mode === "canary" && r.abort_on_eval_alert !== false && "its own scores break an online evaluator's alert rules",
  ].filter(Boolean);
  const when = parts.length ? `Rolled back on its own, after ${r.min_runs ?? 20} finished runs, when ${parts.join(", or ")}.` : "No rule rolls it back.";
  return r.advance_after_minutes ? `${when} Moves to its next step by itself after ${r.advance_after_minutes} min when healthy.` : when;
}

/** What approving a rollout's release request starts, in a sentence. */
export function planText(p: { mode: string; steps: number[]; percent: number }, semver: string, live: string | null): string {
  const keeps = live ? `v${live} keeps serving the rest` : "the live version keeps serving the rest";
  if (p.mode === "shadow") return `Approving starts a shadow rollout: ${p.percent} % of live runs run again on v${semver} as dry runs nobody sees; ${keeps}.`;
  const [first, ...rest] = p.steps;
  return `Approving starts a canary rollout: ${first ?? p.percent} % of new conversations get v${semver} first${rest.length ? `, then ${rest.join(", ")} %` : ""}; ${keeps}. Someone completes it to release the version.`;
}
