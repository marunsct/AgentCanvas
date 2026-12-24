/** An outcome wizard's answers (HELP-8): which questions are asked, what each starts with, and what is sent. Pure. */
import type { RecipeQuestion } from "../../api/generated";

export type Answers = Record<string, string>;

/** Whether `q` is asked, given the answers so far (its `when`: each named answer is one of the values). */
export function asked(q: RecipeQuestion, answers: Answers): boolean {
  return Object.entries(q.when ?? {}).every(([id, wanted]) => (Array.isArray(wanted) ? wanted : [wanted]).includes(answers[id] ?? ""));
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
    else if (Array.isArray(d)) out[q.id] = d.join(", ");
    else if (d != null) out[q.id] = String(d);
    else if (q.kind === "choice" && q.options?.length) out[q.id] = q.options[0].value;
    else out[q.id] = "";
  }
  return out;
}

/** The answers as the API takes them: only the questions asked, without empty ones. */
export function toBody(questions: RecipeQuestion[], answers: Answers): Record<string, string> {
  const out: Record<string, string> = {};
  for (const q of questions) {
    const v = (answers[q.id] ?? "").trim();
    if (asked(q, answers) && v) out[q.id] = v;
  }
  return out;
}

/** The first required question asked and still empty (the Create button says it), or null. */
export function missing(questions: RecipeQuestion[], answers: Answers): RecipeQuestion | null {
  return questions.find((q) => q.required !== false && asked(q, answers) && !(answers[q.id] ?? "").trim()) ?? null;
}

/** A form's link (`/f/…`, a page of the app) or an API path (`/v1/hooks/…`) as the full address to share or paste. */
export function fullUrl(path: string, origin: string, apiBase: string): string {
  return path.startsWith("/v1/") ? `${origin}${apiBase}${path.replace(/^\/v1/, "")}` : `${origin}${path}`;
}
