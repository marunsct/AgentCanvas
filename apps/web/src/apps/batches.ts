/** Bulk runs of an app (HELP-7): a CSV file or an Excel sheet, one run a row, and links to one run's summary page. Everything here is
 * under `/apps/{id}`, so the run-only `user` role may use it; each person sees only their own bulk runs. */
import { t } from "../i18n";
import { API_BASE, apiDownload, apiFetch, authFetch, failed } from "../api/client";
import type { BatchOut, BatchPreview, SummaryLinkMade } from "../api/generated";

const path = (id: string) => `/apps/${encodeURIComponent(id)}`;

function form(file: File, extra: Record<string, string> = {}): FormData {
  const f = new FormData();
  f.append("file", file);
  for (const [k, v] of Object.entries(extra)) f.append(k, v);
  return f;
}

async function post<T>(url: string, body: FormData, headers: HeadersInit = {}): Promise<T> {
  const res = await authFetch(`${API_BASE}${url}`, { method: "POST", body, headers });
  if (!res.ok) throw await failed(res);
  return (await res.json()) as T;
}

/** What a file would run: its columns, rows and which column fills which field. Starts nothing. `sheet`: which of an
 * Excel workbook's (else its first). */
export function previewBatch(id: string, file: File, sheet?: string): Promise<BatchPreview> {
  return post(`${path(id)}/batches/preview`, form(file, sheet ? { sheet } : {}));
}

/** Start the bulk run. A retry of the same click (a dropped connection) starts it once: the key goes with it. */
export function startBatch(id: string, file: File, mapping: Record<string, string>, key: string, sheet?: string | null): Promise<BatchOut> {
  return post(`${path(id)}/batches`, form(file, { mapping: JSON.stringify(mapping), ...(sheet ? { sheet } : {}) }), { "Idempotency-Key": key });
}

export function cancelBatch(id: string, batchId: string): Promise<BatchOut> {
  return apiFetch<BatchOut>(`${path(id)}/batches/${encodeURIComponent(batchId)}/cancel`, { method: "POST" });
}

/** Run the failed rows again, in the same bulk run. `repeatStarted`: also those whose run failed on the way, which may do
 * again what they did before the error. */
export function retryBatch(id: string, batchId: string, repeatStarted: boolean): Promise<BatchOut> {
  return apiFetch<BatchOut>(`${path(id)}/batches/${encodeURIComponent(batchId)}/retry`, { method: "POST", json: { repeat_started: repeatStarted } });
}

export type FileKind = "csv" | "xlsx";

/** The kind of file someone who uploaded `name` most likely wants back. */
export const kindOf = (name: string): FileKind => (/\.xls[xm]$/i.test(name) ? "xlsx" : "csv");

export function downloadResults(id: string, b: BatchOut, kind: FileKind): Promise<void> {
  return apiDownload(`${path(id)}/batches/${encodeURIComponent(b.id)}/results?format=${kind}`, resultsName(b.name, kind));
}

/** A link to one of the person's runs' summary page, for their organisation. */
export function shareRun(id: string, runId: string): Promise<SummaryLinkMade> {
  return apiFetch<SummaryLinkMade>(`${path(id)}/runs/${encodeURIComponent(runId)}/summary-links`, { method: "POST", json: {} });
}

export function resultsName(name: string, kind: FileKind = "csv"): string {
  return `${(name.replace(/\.[^.]*$/, "") || "rows").slice(0, 100)} results.${kind}`;
}

/** How far a bulk run is, in words and as a share of its rows (rows that ended, failed or wait count as done). */
export function progress(b: Pick<BatchOut, "counts" | "total" | "status">): { done: number; label: string } {
  const c = b.counts ?? {};
  const n = (k: string) => c[k] ?? 0;
  const done = n("success") + n("error") + n("cancelled") + n("waiting");
  const parts = [
    n("success") && t("bulk.count.success", { n: n("success") }), n("running") && t("bulk.count.running", { n: n("running") }),
    n("waiting") && t("bulk.count.waiting", { n: n("waiting") }), n("error") && t("bulk.count.error", { n: n("error") }),
    n("queued") && t("bulk.count.queued", { n: n("queued") }), n("cancelled") && t("bulk.count.cancelled", { n: n("cancelled") }),
  ].filter(Boolean);
  return { done, label: t("bulk.progress", { parts: parts.join(" · ") || t("bulk.nothingYet"), total: b.total }) };
}

/** Field -> column, with "not filled" dropped. */
export function chosen(mapping: Record<string, string>): Record<string, string> {
  return Object.fromEntries(Object.entries(mapping).filter(([, column]) => column));
}
