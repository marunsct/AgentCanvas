/** What an app shows (HELP-6), without talking to the API: its form as the shared input form reads it, and its
 * result's values as text. The public share page uses these too, so nothing here may need a sign-in. */
import type { AppInfo, FormShape, ResultItem } from "../api/generated";
import type { FileRef } from "../ir/files";
import type { WF } from "../ir/model";

/** The app's form as the shared input form (run/InputForm.tsx) reads a workflow: its input fields and sample, no
 * steps. The form's drafts are kept under the app's own key, apart from the editor's. */
export function formWorkflow(app: Pick<AppInfo, "id" | "title" | "form">): WF {
  const form: FormShape = app.form;
  return {
    id: `app:${app.id}`, name: app.title, nodes: [], edges: [],
    state: { channels: (form.fields ?? []).map((f) => ({
      name: f.name, type: f.type, io: f.io, reducer: f.reducer ?? "replace", description: f.description ?? undefined,
    })) },
    metadata: { sample_input: form.sample ?? {} },
  } as unknown as WF;
}

/** The fields the app says come first (the server reads the workflow's steps to know; the form has none). */
export function primaryFields(form: FormShape): string[] {
  return (form.fields ?? []).filter((f) => f.primary).map((f) => f.name);
}

/** A result value as plain text, for the Copy button. */
export function asText(item: ResultItem): string {
  const v = item.value as unknown;
  if (typeof v === "string") return v;
  if (item.kind === "table" && Array.isArray(v)) {
    const rows = v as Record<string, unknown>[];
    const cols = tableColumns(rows);
    return [cols.join("\t"), ...rows.map((r) => cols.map((c) => cellText(r[c])).join("\t"))].join("\n");
  }
  return JSON.stringify(v, null, 2);
}

/** The columns of a table result: every key of its rows, in the order they first appear. */
export function tableColumns(rows: Record<string, unknown>[]): string[] {
  const cols: string[] = [];
  for (const r of rows) for (const k of Object.keys(r ?? {})) if (!cols.includes(k)) cols.push(k);
  return cols;
}

export function cellText(v: unknown): string {
  if (v === null || v === undefined) return "";
  return typeof v === "string" ? v : typeof v === "number" || typeof v === "boolean" ? String(v) : JSON.stringify(v);
}

/** The file references in a file result (one, or a list). */
export function fileRefs(value: unknown): FileRef[] {
  const isRef = (x: unknown): x is FileRef => !!x && typeof x === "object" && (x as FileRef).kind === "file" && typeof (x as FileRef).id === "string";
  if (isRef(value)) return [value];
  return Array.isArray(value) ? value.filter(isRef) : [];
}

/** The gallery's categories, in order of first appearance ("" last, as "Other"). */
export function categories(apps: { category: string }[]): string[] {
  const seen = [...new Set(apps.map((a) => a.category.trim()))];
  return [...seen.filter(Boolean), ...(seen.includes("") ? [""] : [])];
}
