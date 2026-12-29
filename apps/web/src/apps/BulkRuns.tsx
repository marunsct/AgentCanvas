/** Run an app for every row of a CSV file or Excel sheet (HELP-7): upload it, say which column fills which field, start it, follow
 * it, stop it and download its results. The person's own bulk runs only. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { BatchOut, BatchPage, BatchPreview, BatchRowPage } from "../api/generated";
import { useCan } from "../api/session";
import { msg, rich, useT } from "../i18n";
import { Badge, type Tone } from "../ui/Badge";
import { confirmDialog } from "../ui/dialog";
import { errorText } from "../ui/QueryStatus";
import { ago, exact } from "../ui/time";
import { cancelBatch, chosen, downloadResults, kindOf, previewBatch, progress, retryBatch, startBatch } from "./batches";
import { asText, cellText } from "./shape";

// labels are message keys
const STATE: Record<string, { label: string; tone: Tone }> = {
  running: { label: msg("bulk.state.running"), tone: "running" }, done: { label: msg("bulk.state.done"), tone: "ok" },
  cancelled: { label: msg("bulk.state.cancelled"), tone: "warn" },
};
const ROW: Record<string, string> = {
  queued: msg("bulk.row.queued"), running: msg("bulk.row.running"), waiting: msg("bulk.row.waiting"), success: msg("bulk.row.success"),
  error: msg("bulk.row.error"), cancelled: msg("bulk.row.cancelled"),
};

const ACCEPT = ".csv,text/csv,.xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

export function BulkRuns({ appId, onOpen }: { appId: string; onOpen: (runId: string) => void }) {
  const t = useT();
  const qc = useQueryClient();
  const base = `/apps/${encodeURIComponent(appId)}/batches`;
  const list = useQuery({
    queryKey: ["app-batches", appId],
    queryFn: () => apiFetch<BatchPage>(base),
    refetchInterval: (q) => ((q.state.data?.items ?? []).some((b) => b.status === "running") ? 3000 : false),
  });
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<BatchPreview | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [key, setKey] = useState(() => crypto.randomUUID());

  const pick = async (f: File | null, sheet?: string) => {
    setFile(f); setError(null);
    if (!sheet) setPreview(null);
    if (!f) return;
    try {
      const p = await previewBatch(appId, f, sheet);
      setPreview(p); setMapping(p.mapping ?? {}); setKey(crypto.randomUUID());
    } catch (e) { setError(errorText(e)); }
  };

  const start = async () => {
    if (!file) return;
    setBusy(true); setError(null);
    try {
      await startBatch(appId, file, chosen(mapping), key, preview?.sheet);
      setFile(null); setPreview(null);
      void qc.invalidateQueries({ queryKey: ["app-batches", appId] });
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  };

  const filled = Object.keys(chosen(mapping)).length;
  return (
    <section className="app-bulk" aria-label={t("bulk.label")} data-testid="app-bulk">
      <h3>{t("bulk.title")}</h3>
      <p className="muted small">{t("bulk.help")}</p>
      <input type="file" accept={ACCEPT} aria-label={t("bulk.file")} data-testid="bulk-file"
        onChange={(e) => void pick(e.target.files?.[0] ?? null)} />
      {preview && (
        <div className="app-bulk-map" data-testid="bulk-mapping">
          <p className="small">{rich("bulk.rowsIn", { n: preview.rows, file: <b>{file?.name}</b> })}</p>
          {(preview.sheets?.length ?? 0) > 1 && (
            <p className="small">
              <label htmlFor="bulk-sheet">{t("bulk.sheet")}</label>{" "}
              <select id="bulk-sheet" value={preview.sheet ?? ""} onChange={(e) => void pick(file, e.target.value)}>
                {preview.sheets!.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </p>
          )}
          <table>
            <thead><tr><th>{t("bulk.field")}</th><th>{t("bulk.column")}</th></tr></thead>
            <tbody>
              {preview.fields.map((f) => (
                <tr key={f}>
                  <td><label htmlFor={`bulk-col-${f}`}>{f}</label></td>
                  <td>
                    <select id={`bulk-col-${f}`} value={mapping[f] ?? ""} onChange={(e) => setMapping({ ...mapping, [f]: e.target.value })}>
                      <option value="">{t("bulk.leaveEmpty")}</option>
                      {preview.columns.map((c) => <option key={c} value={c}>{c}</option>)}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="row gap">
            <button type="button" className="primary" disabled={busy || filled === 0} onClick={() => void start()} data-testid="bulk-start">
              {busy ? t("bulk.starting") : t("bulk.run", { n: preview.rows })}
            </button>
            {filled === 0 && <span className="muted small">{t("bulk.chooseColumn")}</span>}
          </div>
        </div>
      )}
      {error && <p className="error-text small" role="alert" data-testid="bulk-error">{error}</p>}
      {(list.data?.items ?? []).length > 0 && (
        <ul className="plain app-bulk-list" aria-label={t("bulk.yours")}>
          {(list.data?.items ?? []).map((b) => <Batch key={b.id} appId={appId} b={b} onOpen={onOpen}
            onChanged={() => void qc.invalidateQueries({ queryKey: ["app-batches", appId] })} />)}
        </ul>
      )}
    </section>
  );
}

function Batch({ appId, b, onOpen, onChanged }: { appId: string; b: BatchOut; onOpen: (runId: string) => void; onChanged: () => void }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const p = progress(b);
  const kind = kindOf(b.name); // back as the kind of file it came as, or as the other one
  const other = kind === "csv" ? "xlsx" : "csv";
  const canDecide = useCan("reviewer"); // else the Inbox is not theirs to open
  const state = STATE[b.status] ?? { label: b.status, tone: "neutral" as Tone };
  const act = async (fn: () => Promise<unknown>) => {
    setError(null);
    try { await fn(); onChanged(); } catch (e) { setError(errorText(e)); }
  };
  const failed = b.status === "running" ? 0 : (b.counts?.error ?? 0);
  const fresh = Math.min(b.never_started ?? 0, failed); // failed, and did nothing
  const started = failed - fresh;
  const retry = async () => {
    const body = <>{t("bulk.retryStarted", { n: started })}{fresh > 0 && <> {t("bulk.retryFresh", { n: fresh })}</>}</>;
    if (started > 0 && !(await confirmDialog({ title: t("bulk.retryAsk"), body, confirm: t("bulk.retryAll"), danger: true }))) return;
    await act(() => retryBatch(appId, b.id, started > 0));
  };
  return (
    <li className="app-bulk-item" data-testid={`bulk-${b.id}`}>
      <div className="row gap">
        <b>{b.name}</b> <Badge tone={state.tone}>{STATE[b.status] ? t(state.label) : state.label}</Badge>
        <span className="spacer" />
        <span className="muted small" title={exact(b.created_at)}>{ago(b.created_at)}</span>
      </div>
      <progress max={b.total} value={p.done} aria-label={t("bulk.finished")} />
      <p className="small" data-testid="bulk-progress">{p.label}</p>
      {(b.counts?.waiting ?? 0) > 0 && (
        <p className="small" data-testid="bulk-waiting">
          {canDecide
            ? <Link to={`/inbox?batch=${encodeURIComponent(b.id)}`}>{t("bulk.decide", { n: b.counts!.waiting })}</Link>
            : <span className="muted">{t("bulk.othersDecide", { n: b.counts!.waiting })}</span>}
        </p>
      )}
      {b.note && <p className="warn-text small" role="status">{b.note}</p>}
      <div className="row gap">
        {b.status === "running" && <button type="button" className="small" onClick={() => void act(() => cancelBatch(appId, b.id))}>{t("bulk.stop")}</button>}
        {failed > 0 && <button type="button" className="small" onClick={() => void retry()}>{t("bulk.retry", { n: failed })}</button>}
        {fresh > 0 && started > 0 && (
          <button type="button" className="link small" onClick={() => void act(() => retryBatch(appId, b.id, false))}>{t("bulk.retryOnlyFresh", { n: fresh })}</button>
        )}
        <button type="button" className="small" onClick={() => void act(() => downloadResults(appId, b, kind))}>{t("bulk.download")}</button>
        <button type="button" className="link small" onClick={() => void act(() => downloadResults(appId, b, other))}>{other === "xlsx" ? t("bulk.asExcel") : t("bulk.asCsv")}</button>
        <button type="button" className="link small" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? t("bulk.hideRows") : t("bulk.showRows")}</button>
      </div>
      {error && <p className="error-text small" role="alert">{error}</p>}
      {open && <Rows appId={appId} batchId={b.id} live={b.status === "running"} onOpen={onOpen} />}
    </li>
  );
}

function Rows({ appId, batchId, live, onOpen }: { appId: string; batchId: string; live: boolean; onOpen: (runId: string) => void }) {
  const t = useT();
  const rows = useQuery({
    queryKey: ["app-batch-rows", appId, batchId],
    queryFn: () => apiFetch<BatchRowPage>(`/apps/${encodeURIComponent(appId)}/batches/${encodeURIComponent(batchId)}/rows?limit=100`),
    refetchInterval: live ? 3000 : false,
  });
  const items = rows.data?.items ?? [];
  return (
    <div className="app-bulk-rows">
      <table>
        <thead><tr><th>{t("bulk.row")}</th><th>{t("bulk.input")}</th><th>{t("bulk.state")}</th><th>{t("common.result")}</th></tr></thead>
        <tbody>
          {items.map((r) => (
            <tr key={r.position}>
              <td>{r.position}</td>
              <td className="small">{Object.values(r.input).map(cellText).join(" · ").slice(0, 120)}</td>
              <td className="small">{ROW[r.status] ? t(ROW[r.status]) : r.status}</td>
              <td className="small">
                {r.error ? <span className="error-text">{r.error}</span>
                  : (r.result ?? []).map(asText).join(" · ").slice(0, 160)}
                {r.run_id && r.status !== "queued" && <> <button type="button" className="link small" onClick={() => onOpen(r.run_id!)}>{t("bulk.open")}</button></>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.data?.next_cursor && <p className="muted small">{t("bulk.first100")}</p>}
    </div>
  );
}
