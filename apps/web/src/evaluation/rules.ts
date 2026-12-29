/** What people type into the Evaluation page's rules, read or refused: a rule that cannot be read must not be left out
 * without a word (it was saved as "every run", or with no alert). */
import { t } from "../i18n";

/** A number between `min` and `max`; null when the field is empty. */
export function numberIn(text: string, what: string, min: number, max: number): number | null {
  if (!text.trim()) return null;
  const n = Number(text.trim().replace(/^(-?\d*),(\d+)$/, "$1.$2")); // 0,7 is how many people write it
  if (!Number.isFinite(n) || n < min || n > max) throw new Error(t("rule.between", { what, min, max }));
  return n;
}

/** "tier=gold, region=eu" → the pairs around `sign`; `example` shows how one is written. */
export function pairs(text: string, sign: string, example: string): [string, string][] {
  return text.split(",").map((p) => p.trim()).filter(Boolean).map((p) => {
    const at = p.indexOf(sign);
    const name = p.slice(0, at).trim(), value = p.slice(at + sign.length).trim();
    if (at < 0 || !name || !value) throw new Error(t("rule.pair", { text: p, example }));
    return [name, value];
  });
}

/** "polite < 0.7" → { polite: 0.7 }, for evaluators the workflow has. */
export function scoresBelow(text: string, evaluators: string[]): Record<string, number> {
  const points = text.replace(/(<\s*\d*),(\d)/g, "$1.$2"); // the comma of 0,7 is none between two rules
  return Object.fromEntries(pairs(points, "<", "polite < 0.7").map(([name, value]) => {
    if (!evaluators.includes(name)) throw new Error(t("rule.noEvaluator", { name }));
    return [name, numberIn(value, name, 0, 1)!];
  }));
}
