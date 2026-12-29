/** Form triggers' public pages (HELP-4): their talk with the API. No sign-in: the link's token is the capability, so
 * this module never sends the signed-in user's token (it does not use the authenticated client). */
import type { FormInfo, FormSent, FormStatus, TriggerFormField } from "../api/generated";
import type { Channel, WF } from "../ir/model";
import { t } from "../i18n";
import { invalidFields } from "../api/invalid";
import { localeHeaders } from "../api/locale";

export type { FormInfo, FormSent, FormStatus };
export type FormField = TriggerFormField;

const BASE = "/api/v1/forms";
const MAX_FILE_BYTES = 10 * 1024 * 1024; // the server's default upload limit; it says so itself when it is lower

export class FormError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

/** The form's token in a page path like /f/fm_abc (null when the path is not a form's page). */
export function tokenFromPath(path: string): string | null {
  const m = /^\/f\/(fm_[A-Za-z0-9_-]{4,200})\/?$/.exec(path);
  return m ? m[1] : null;
}

export function friendly(status: number, detail?: string): string {
  if (status === 404) return t("form.gone");
  if (status === 429) return t("form.tooMany");
  if (status === 503) return t("form.closed");
  if (status === 422 && detail) return detail;
  return t("common.somethingWrong");
}

async function problem(res: Response): Promise<FormError> {
  const body = (await res.json().catch(() => ({}))) as { detail?: unknown; errors?: unknown };
  return new FormError(res.status, friendly(res.status, invalidFields(body.errors) ?? (typeof body.detail === "string" ? body.detail : undefined)));
}

export async function loadForm(token: string): Promise<FormInfo> {
  const res = await fetch(`${BASE}/${encodeURIComponent(token)}`, { credentials: "omit" });
  if (!res.ok) throw await problem(res);
  return (await res.json()) as FormInfo;
}

/** Send the form; `website` is the field people never see (robots fill it in). */
export async function sendForm(token: string, values: Record<string, unknown>, website = ""): Promise<FormSent> {
  const res = await fetch(`${BASE}/${encodeURIComponent(token)}`, {
    method: "POST", credentials: "omit", headers: { "content-type": "application/json", ...localeHeaders() },
    body: JSON.stringify({ values, website }),
  });
  if (!res.ok) throw await problem(res);
  return (await res.json()) as FormSent;
}

/** A visitor's own page about what they sent. The token is in the fragment: it reaches no server's log, nor another
 * site as the page someone came from. */
export const statusPath = (token: string) => `/f/status#${token}`;

export const statusToken = (hash: string = location.hash): string => hash.replace(/^#/, "").trim();

/** How what a visitor sent is going. */
export async function readStatus(token: string): Promise<FormStatus> {
  const res = await fetch("/api/v1/form-status", {
    method: "POST", credentials: "omit", headers: { "content-type": "application/json" }, body: JSON.stringify({ token }),
  });
  if (res.ok) return (await res.json()) as FormStatus;
  const why = { 404: t("form.status.gone"), 422: t("form.status.gone"), 429: t("form.status.tooMany") }[res.status];
  throw new FormError(res.status, why ?? t("common.somethingWrong"));
}

/** The form's fields as a workflow the shared input form reads (run/InputForm.tsx): every field asked for at once
 * (`io: in`), its label as its schema's title, how a text is typed as its `x-input`,
 * that it must be filled in as its `x-required`. Files are asked for apart (`fileFields`). */
export function asWorkflow(token: string, info: FormInfo): WF {
  const channels = info.fields.filter((f) => !f.file).map((f): Channel => ({
    name: f.name, type: { ...f.type, ...(f.input ? { "x-input": f.input } : {}), ...(f.required ? { "x-required": true } : {}) } as Channel["type"], io: "in",
    ...(f.reducer && f.reducer !== "replace" ? { reducer: f.reducer as Channel["reducer"] } : {}),
    ...(f.description ? { description: f.description } : {}),
  }));
  return { id: `form:${token.slice(0, 12)}`, name: info.title, state: { channels }, nodes: [], edges: [], metadata: {} } as unknown as WF;
}

export const fileFields = (info: FormInfo): FormField[] => info.fields.filter((f) => f.file);

/** A file as the form sends it: its name and bytes (base64). Larger than an upload may be: refused here. */
export async function fileValue(file: File): Promise<{ name: string; data: string }> {
  if (file.size > MAX_FILE_BYTES) throw new FormError(413, t("form.tooLarge", { name: file.name, mb: MAX_FILE_BYTES / (1024 * 1024) }));
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return { name: file.name, data: btoa(binary) };
}
