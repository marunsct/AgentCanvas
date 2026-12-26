/** What a refused request says, in words. A 422 for the request's fields only counts them ("1 invalid field(s)") and
 * lists each as a dotted path with the validator's English message: here they become the field's name and what it
 * must be, in the page's language, the first few when there are many. */
import { t } from "../i18n";

export const SHOWN = 3;

interface Invalid { loc: string; msg: string }

/** The validator's (pydantic's) common messages; one that is not here is shown as it is. */
const REASONS: [RegExp, (m: RegExpMatchArray) => string][] = [
  [/^Field required/, () => t("invalid.missing")],
  [/^Input should be less than or equal to (\S+)$/, (m) => t("invalid.atMost", { n: m[1] })],
  [/^Input should be greater than or equal to (\S+)$/, (m) => t("invalid.atLeast", { n: m[1] })],
  [/^Input should be less than (\S+)$/, (m) => t("invalid.lessThan", { n: m[1] })],
  [/^Input should be greater than (\S+)$/, (m) => t("invalid.moreThan", { n: m[1] })],
  [/^String should have at least (\d+) character/, (m) => (m[1] === "1" ? t("invalid.empty") : t("invalid.minLength", { n: Number(m[1]) }))],
  [/^String should have at most (\d+) character/, (m) => t("invalid.maxLength", { n: Number(m[1]) })],
  [/^\w+ should have at least (\d+) item/, (m) => t("invalid.minItems", { n: Number(m[1]) })],
  [/^\w+ should have at most (\d+) item/, (m) => t("invalid.maxItems", { n: Number(m[1]) })],
  [/^Input should be a valid (?:number|decimal)/, () => t("invalid.number")],
  [/^Input should be a valid integer/, () => t("invalid.integer")],
  [/^Input should be a valid string/, () => t("invalid.text")],
  [/^Input should be a valid boolean/, () => t("invalid.boolean")],
  [/^Input should be a valid (?:list|array)/, () => t("invalid.list")],
  [/^Input should be (?:a valid dictionary|an object)/, () => t("invalid.object")],
  [/^Input should be a valid (?:datetime|date)/, () => t("invalid.date")],
  [/^Input should be ('.*)$/, (m) => t("invalid.oneOf", { list: m[1] })],
  [/^String should match pattern '(.*)'$/, (m) => t("invalid.pattern", { pattern: m[1] })],
  [/^Extra inputs are not permitted/, () => t("invalid.unknown")],
  [/^Value error, (.*)$/s, (m) => m[1]],
];

function reason(msg: string): string {
  for (const [re, say] of REASONS) {
    const m = re.exec(msg);
    if (m) return say(m);
  }
  return msg;
}

// where a value sits in the request, and which of a union's types was tried: not part of the field's name
const PLACES = new Set(["body", "query", "path", "header"]);
const TYPES = new Set(["str", "int", "float", "bool"]);

/** "body.rubric.0.pass_at" → "rubric 1 › pass at". */
function field(loc: string): string {
  const parts = loc.split(".");
  const names: string[] = [];
  for (const [i, p] of parts.entries()) {
    if (!p || (i === 0 && PLACES.has(p)) || (i > 1 && TYPES.has(p)) || /[[(]/.test(p)) continue;
    if (/^\d+$/.test(p) && names.length) names[names.length - 1] += ` ${Number(p) + 1}`;
    else names.push(p.replaceAll("_", " "));
  }
  return names.join(" › ");
}

/** The invalid fields of a problem as one line, or null when it does not list any. */
export function invalidFields(errors: unknown): string | null {
  if (!Array.isArray(errors)) return null;
  const found = errors.filter((e): e is Invalid => typeof e?.loc === "string" && typeof e?.msg === "string");
  if (!found.length || found.length < errors.length) return null;
  // a union reports every type it tried: a field is named once, with the first reason
  const byField = new Map<string, string>();
  for (const e of found) {
    const name = field(e.loc) || t("invalid.request");
    if (!byField.has(name)) byField.set(name, reason(e.msg));
  }
  const lines = [...byField].map(([name, why]) => t("invalid.field", { field: name, why }));
  const rest = lines.length - SHOWN;
  return lines.slice(0, SHOWN).join("; ") + (rest > 0 ? ` ${t("invalid.more", { n: rest })}` : "");
}
