/** What an approval shows and sends back: the value as the run holds it (text, a number, an object, a list…). Kept
 * apart from the components so the rule "nothing edited, nothing sent; edited, the same type" has one home. */

export type Fields = Record<string, unknown>;

/** Stands for a field whose text is not a value yet (a number with letters in it): Approve waits for it. */
export const NOT_YET = Symbol("not a value yet");

export const isFields = (v: unknown): v is Fields => typeof v === "object" && v !== null && !Array.isArray(v);

/** Nothing to read: no value, an empty text, list or object. */
export const isEmpty = (v: unknown) =>
  v === null || v === undefined || (typeof v === "string" ? !v.trim() : typeof v === "object" && Object.keys(v).length === 0);

export const ready = (v: unknown): boolean =>
  v !== NOT_YET && (typeof v !== "object" || v === null || Object.values(v).every(ready));

/** Whether two values are the same to a reader of JSON. A text box writes line ends as \n, whatever the text had. */
export const same = (a: unknown, b: unknown): boolean =>
  typeof a === "string" && typeof b === "string" ? unix(a) === unix(b) : JSON.stringify(a) === JSON.stringify(b);

const unix = (s: string) => s.replace(/\r\n?/g, "\n");

/** A text box's new text, with the line ends the original used. */
export const withLineEnds = (typed: string, original: string) =>
  unix(typed) === unix(original) ? original : original.includes("\r\n") ? unix(typed).replace(/\n/g, "\r\n") : typed;

/** A number as someone types it, or NOT_YET: never "" as 0, nor "0x10" as 16. */
export const toNumber = (text: string): number | typeof NOT_YET =>
  /^\s*[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?\s*$/i.test(text) && Number.isFinite(Number(text)) ? Number(text) : NOT_YET;

/** "cost_eur" → "Cost eur", "dueDate" → "Due date": a field's name as a label. A name with spaces stays as it is. */
export function fieldLabel(name: string): string {
  if (/\s/.test(name.trim())) return name;
  const words = name.replace(/[_-]+/g, " ").replace(/([a-z\d])([A-Z])(?=[a-z])/g, (_, a: string, b: string) => `${a} ${b.toLowerCase()}`).trim();
  return words ? words[0].toUpperCase() + words.slice(1) : name;
}

/** The answer to a question with no form: a JSON object or list is sent as one, anything else as the text typed (1.50
 * became 1.5, null no answer, and a long number lost its last digits when all of it was read as JSON). */
export function typedAnswer(text: string): unknown {
  const p = /^\s*[[{]/.test(text) ? parseJson(text) : null;
  return p?.ok ? p.value : text;
}

export function parseJson(text: string): { ok: true; value: unknown } | { ok: false } {
  try {
    return { ok: true, value: JSON.parse(text) };
  } catch {
    return { ok: false };
  }
}
