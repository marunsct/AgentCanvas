/** Staged rollouts (AIQ-03) in words and in the API's terms: shared by the Publish drawer's panel (RolloutSection) and
 * the Inbox's release requests (ApprovalSection). */
import type { RolloutOut, RolloutRules } from "../api/generated";
import { t } from "../i18n";

/** "5, 25, 50, 100" as rising percentages, or why not. */
export function parseSteps(text: string): number[] | string {
  const parts = text.split(/[\s,%]+/).filter(Boolean);
  if (!parts.length) return t("rollout.steps.none");
  const steps = parts.map(Number);
  if (steps.some((n) => !Number.isInteger(n) || n < 1 || n > 100)) return t("rollout.steps.whole");
  if (steps.some((n, i) => i > 0 && n <= steps[i - 1])) return t("rollout.steps.rise");
  if (steps.length > 10) return t("rollout.steps.tooMany");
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
  const num = (s: string) => (s.trim() === "" || !Number.isFinite(Number(s)) ? null : Number(s));
  const points = (s: string) => { const n = num(s); return n === null ? null : Math.round(n * 100) / 10_000; };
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
  if (ro.mode === "shadow") return t("rollout.nowShadow", { percent: ro.percent, live: ro.live_semver ?? "?", candidate: ro.candidate_semver });
  return t("rollout.nowCanary", {
    percent: ro.percent, candidate: ro.candidate_semver, step: ro.step + 1, total: ro.steps.length, steps: ro.steps.join(" → "),
  });
}

/** The rules, in words. */
export function rulesText(r: RolloutRules, mode: string): string {
  const parts = [
    r.max_error_rate_increase != null && t("rollout.rule.errors", { points: pct(r.max_error_rate_increase) }),
    r.max_guard_block_rate_increase != null && t("rollout.rule.guards", { points: pct(r.max_guard_block_rate_increase) }),
    r.max_score_drop != null && t("rollout.rule.score", { drop: r.max_score_drop }),
    r.max_cost_increase != null && t("rollout.costRule", { more: pct(r.max_cost_increase) }),
    r.max_latency_increase != null && t("rollout.timeRule", { more: pct(r.max_latency_increase) }),
    mode === "canary" && r.abort_on_eval_alert !== false && t("rollout.rule.alert"),
  ].filter(Boolean);
  const when = parts.length ? t("rollout.rule.when", { n: r.min_runs ?? 20, rules: parts.join(t("rollout.rule.or")) }) : t("rollout.rule.none");
  return r.advance_after_minutes ? `${when} ${t("rollout.rule.advance", { n: r.advance_after_minutes })}` : when;
}

/** What approving a rollout's release request starts, in a sentence. */
export function planText(p: { mode: string; steps: number[]; percent: number }, semver: string, live: string | null): string {
  const keeps = live ? t("rollout.plan.keeps", { version: live }) : t("rollout.plan.keepsLive");
  if (p.mode === "shadow") return t("rollout.plan.shadow", { percent: p.percent, version: semver, keeps });
  const [first, ...rest] = p.steps;
  return t("rollout.plan.canary", { percent: first ?? p.percent, version: semver, rest: rest.length ? rest.join(", ") : "none", keeps });
}
