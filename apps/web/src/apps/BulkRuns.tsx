/** Run an app for every row of a CSV file (HELP-7): upload it, say which column fills which field, start it, follow
 * it, stop it and download its results. The person's own bulk runs only. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { BatchOut, BatchPage, BatchPreview, BatchRowPage } from "../api/generated";
import { Badge, type Tone } from "../ui/Badge";
import { errorText } from "../ui/QueryStatus";
import { ago, exact } from "../ui/time";
import { cancelBatch, chosen, downloadResults, previewBatch, progress, startBatch } from "./batches";
import { asText, cellText } from "./shape";

const STATE: Record<string, { label: string; tone: Tone }> = {
  running: { label: "running", tone: "running" }, done: { label: "finished", tone: "ok" },
  cancelled: { label: "stopped", tone: "warn" },
};
const ROW: Record<string, string> = {
  queued: "to go", running: "running", waiting: "waiting for approval", success: "done", error: "failed", cancelled: "stopped",
};

export function BulkRuns({ appId, onOpen }: { appId: string; onOpen: (runId: string) => void }) {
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

  const pick = async (f: File | null) => {
    setFile(f); setPreview(null); setError(null);
    if (!f) return;
    try {
      const p = await previewBatch(appId, f);
      setPreview(p); setMapping(p.mapping ?? {}); setKey(crypto.randomUUID());
    } catch (e) { setError(errorText(e)); }
  };

  const start = async () => {
    if (!file) return;
    setBusy(true); setError(null);
    try {
      await startBatch(appId, file, chosen(mapping), key);
      setFile(null); setPreview(null);
      void qc.invalidateQueries({ queryKey: ["app-batches", appId] });
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  };

  const filled = Object.keys(chosen(mapping)).length;
  return (
    <section className="app-bulk" aria-label="run for many rows" data-testid="app-bulk">
      <h3>Run for many rows</h3>
      <p className="muted small">
        Upload a CSV file (save the spreadsheet as CSV): its first row names the columns, and each row after it is one
        run. Each row runs as if you filled in the form, a few at a time.
      </p>
      <input type="file" accept=".csv,text/csv" aria-label="CSV file" data-testid="bulk-file"
        onChange={(e) => void pick(e.target.files?.[0] ?? null)} />
      {preview && (
        <div className="app-bulk-map" data-testid="bulk-mapping">
          <p className="small">{preview.rows} {preview.rows === 1 ? "row" : "rows"} in <b>{file?.name}</b>. Which column fills which field?</p>
          <table>
            <thead><tr><th>Field</th><th>Column</th></tr></thead>
            <tbody>
              {preview.fields.map((f) => (
                <tr key={f}>
                  <td><label htmlFor={`bulk-col-${f}`}>{f}</label></td>
                  <td>
                    <select id={`bulk-col-${f}`} value={mapping[f] ?? ""} onChange={(e) => setMapping({ ...mapping, [f]: e.target.value })}>
                      <option value="">(leave empty)</option>
                      {preview.columns.map((c) => <option key={c} value={c}>{c}</option>)}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="row gap">
            <button type="button" className="primary" disabled={busy || filled === 0} onClick={() => void start()} data-testid="bulk-start">
              {busy ? "Starting…" : `Run ${preview.rows} ${preview.rows === 1 ? "time" : "times"}`}
            </button>
            {filled === 0 && <span className="muted small">Choose a column for at least one field.</span>}
          </div>
        </div>
      )}
      {error && <p className="error-text small" role="alert" data-testid="bulk-error">{error}</p>}
      {(list.data?.items ?? []).length > 0 && (
        <ul className="plain app-bulk-list" aria-label="your bulk runs">
          {(list.data?.items ?? []).map((b) => <Batch key={b.id} appId={appId} b={b} onOpen={onOpen}
            onChanged={() => void qc.invalidateQueries({ queryKey: ["app-batches", appId] })} />)}
        </ul>
      )}
    </section>
  );
}

function Batch({ appId, b, onOpen, onChanged }: { appId: string; b: BatchOut; onOpen: (runId: string) => void; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const p = progress(b);
  const state = STATE[b.status] ?? { label: b.status, tone: "neutral" as Tone };
  const act = async (fn: () => Promise<unknown>) => {
    setError(null);
    try { await fn(); onChanged(); } catch (e) { setError(errorText(e)); }
  };
  return (
    <li className="app-bulk-item" data-testid={`bulk-${b.id}`}>
      <div className="row gap">
        <b>{b.name}</b> <Badge tone={state.tone}>{state.label}</Badge>
        <span className="spacer" />
        <span className="muted small" title={exact(b.created_at)}>{ago(b.created_at)}</span>
      </div>
      <progress max={b.total} value={p.done} aria-label="rows finished" />
      <p className="small" data-testid="bulk-progress">{p.label}</p>
      {b.note && <p className="warn-text small" role="status">{b.note}</p>}
      <div className="row gap">
        {b.status === "running" && <button type="button" className="small" onClick={() => void act(() => cancelBatch(appId, b.id))}>Stop</button>}
        <button type="button" className="small" onClick={() => void act(() => downloadResults(appId, b))}>Download results</button>
        <button type="button" className="link small" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide rows" : "Show rows"}</button>
      </div>
      {error && <p className="error-text small" role="alert">{error}</p>}
      {open && <Rows appId={appId} batchId={b.id} live={b.status === "running"} onOpen={onOpen} />}
    </li>
  );
}

function Rows({ appId, batchId, live, onOpen }: { appId: string; batchId: string; live: boolean; onOpen: (runId: string) => void }) {
  const rows = useQuery({
    queryKey: ["app-batch-rows", appId, batchId],
    queryFn: () => apiFetch<BatchRowPage>(`/apps/${encodeURIComponent(appId)}/batches/${encodeURIComponent(batchId)}/rows?limit=100`),
    refetchInterval: live ? 3000 : false,
  });
  const items = rows.data?.items ?? [];
  return (
    <div className="app-bulk-rows">
      <table>
        <thead><tr><th>Row</th><th>Input</th><th>State</th><th>Result</th></tr></thead>
        <tbody>
          {items.map((r) => (
            <tr key={r.position}>
              <td>{r.position}</td>
              <td className="small">{Object.values(r.input).map(cellText).join(" · ").slice(0, 120)}</td>
              <td className="small">{ROW[r.status] ?? r.status}</td>
              <td className="small">
                {r.error ? <span className="error-text">{r.error}</span>
                  : (r.result ?? []).map(asText).join(" · ").slice(0, 160)}
                {r.run_id && r.status !== "queued" && <> <button type="button" className="link small" onClick={() => onOpen(r.run_id!)}>Open</button></>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.data?.next_cursor && <p className="muted small">The first 100 rows. Download the results for every row.</p>}
    </div>
  );
}
