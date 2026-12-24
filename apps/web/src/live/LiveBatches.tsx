/** Live (HELP-7): the bulk runs of the project's apps, whoever started them: how far each is, why its rows wait, and
 * a way to stop one or download its results. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiDownload, apiFetch } from "../api/client";
import type { BatchOut, BatchPage } from "../api/generated";
import { PROJECT_ID } from "../api/queries";
import { kindOf, progress, resultsName } from "../apps/batches";
import { Badge } from "../ui/Badge";
import { errorText } from "../ui/QueryStatus";
import { ago, exact } from "../ui/time";

export function LiveBatches() {
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ["live-batches", PROJECT_ID],
    queryFn: () => apiFetch<BatchPage>(`/projects/${PROJECT_ID}/batches?limit=10`),
    refetchInterval: (q) => ((q.state.data?.items ?? []).some((b) => b.status === "running") ? 5000 : false),
  });
  const items = list.data?.items ?? [];
  if (!items.length) return null;
  return (
    <section className="live-card" aria-label="bulk runs" data-testid="live-batches">
      <div className="row gap live-card-head"><h2>Bulk runs</h2><span className="muted small">CSV files run through the project's apps</span></div>
      <ul className="live-list">
        {items.map((b) => <LiveBatch key={b.id} b={b} onChanged={() => void qc.invalidateQueries({ queryKey: ["live-batches", PROJECT_ID] })} />)}
      </ul>
    </section>
  );
}

function LiveBatch({ b, onChanged }: { b: BatchOut; onChanged: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const p = progress(b);
  const act = async (fn: () => Promise<unknown>) => {
    setError(null);
    try { await fn(); onChanged(); } catch (e) { setError(errorText(e)); }
  };
  const path = `/batches/${encodeURIComponent(b.id)}`;
  return (
    <li className="live-item" data-testid={`live-batch-${b.id}`}>
      <div className="row gap">
        <b>{b.title}</b> <span className="muted small">{b.name}</span>
        <Badge tone={b.status === "running" ? "running" : b.status === "done" ? "ok" : "warn"}>
          {b.status === "running" ? "running" : b.status === "done" ? "finished" : "stopped"}
        </Badge>
        <span className="spacer" />
        <span className="muted small" title={exact(b.created_at)}>started {ago(b.created_at)}</span>
      </div>
      <p className="small">{p.label}</p>
      {b.note && <p className="warn-text small" role="status">{b.note}</p>}
      <div className="row gap">
        {b.status === "running" && (
          <button type="button" className="small" onClick={() => void act(() => apiFetch(`${path}/cancel`, { method: "POST" }))}>Stop</button>
        )}
        <button type="button" className="small" onClick={() => void act(() => apiDownload(`${path}/results?format=${kindOf(b.name)}`, resultsName(b.name, kindOf(b.name))))}>Download results</button>
      </div>
      {error && <p className="error-text small" role="alert">{error}</p>}
    </li>
  );
}
