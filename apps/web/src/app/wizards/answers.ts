/** An outcome wizard's answers (HELP-8): which questions are asked, what each starts with, and what is sent. Pure. */
import type { ConnectorSummary, QuestionOut as RecipeQuestion } from "../../api/generated";

export type Answers = Record<string, string>;

/** Whether `q` is asked, given the answers so far (its `when`: each named answer is one of the values, "*" any). */
export function asked(q: RecipeQuestion, answers: Answers): boolean {
  return Object.entries(q.when ?? {}).every(([id, wanted]) => {
    const allowed = Array.isArray(wanted) ? wanted : [wanted];
    return allowed.includes(answers[id] ?? "") || (allowed[0] === "*" && Boolean(answers[id]));
  });
}

/** The browser's time zone (a schedule's default), or UTC. */
export function browserZone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; } catch { return "UTC"; }
}

/** What each question starts with: its default; a time zone the browser's; "who hears when it stops working" the
 * person's own address; a choice its first option. */
export function initial(questions: RecipeQuestion[], email: string): Answers {
  const out: Answers = {};
  for (const q of questions) {
    const d = q.default;
    if (q.kind === "timezone") out[q.id] = typeof d === "string" && d !== "UTC" ? d : browserZone();
    else if (q.kind === "emails" && q.id === "alert_to" && email) out[q.id] = email;
    else if (d != null) out[q.id] = d;
    else if (q.kind === "choice" && q.options?.length) out[q.id] = q.options[0].value;
    else out[q.id] = "";
  }
  return out;
}

/** An app the organisation can use now: switched on, and connected for the runs nobody starts. */
export const ready = (c: ConnectorSummary | undefined): boolean => Boolean(c?.org.enabled && c.connection.service === "active");

/** The choices worth starting from: an app the organisation has connected already, before one that must be set up. */
export function suggested(questions: RecipeQuestion[], apps: ConnectorSummary[]): Answers {
  const out: Answers = {};
  const works = (id: string | null | undefined) => ready(apps.find((c) => c.id === id));
  for (const q of questions) {
    if (works(q.options?.find((o) => o.value === q.default)?.connector)) continue;
    const found = q.options?.find((o) => o.connector && works(o.connector));
    if (found) out[q.id] = found.value;
  }
  return out;
}

/** What was chosen in an app (`item`), kept as text among the other answers: {field: id, …, label: its name}. */
export function itemOf(value: string | undefined): Record<string, string> {
  if (!value) return {};
  try { return JSON.parse(value) as Record<string, string>; } catch { return {}; }
}

const filled = (q: RecipeQuestion, answers: Answers): boolean => {
  const v = answers[q.id] ?? "";
  if (q.kind !== "item") return Boolean(v.trim());
  const item = itemOf(v);
  return (q.fields ?? []).every((f) => item[f]?.trim());
};

/** The answers as the API takes them: only the questions asked, without empty ones. */
export function toBody(questions: RecipeQuestion[], answers: Answers): Record<string, string | Record<string, string>> {
  const out: Record<string, string | Record<string, string>> = {};
  for (const q of questions) {
    const v = (answers[q.id] ?? "").trim();
    if (asked(q, answers) && filled(q, answers)) out[q.id] = q.kind === "item" ? itemOf(v) : v;
  }
  return out;
}

/** The first required question asked and still empty (the Create button says it), or null. */
export function missing(questions: RecipeQuestion[], answers: Answers): RecipeQuestion | null {
  return questions.find((q) => q.required !== false && asked(q, answers) && !filled(q, answers)) ?? null;
}

/** A form's link (`/f/…`, a page of the app) or an API path (`/v1/hooks/…`) as the full address to share or paste. */
export function fullUrl(path: string, origin: string, apiBase: string): string {
  return path.startsWith("/v1/") ? `${origin}${apiBase}${path.replace(/^\/v1/, "")}` : `${origin}${path}`;
}
