/** The operator console › usage and chargeback (OPS-7b): what every organisation's runs and other model calls cost,
 * per organisation, project or UTC day, as each organisation's spending report counts them; shown here and
 * downloaded as CSV (`GET /v1/operator/usage`). */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { apiDownload } from "../api/client";
import type { UsageRow } from "../api/generated";
import { PageHeader } from "../ui/PageHeader";
import { QueryStatus } from "../ui/QueryStatus";
import { fetchUsage, type GroupBy, type Period, thisMonth, usageQuery, usd } from "./api";

const GROUPS: { value: GroupBy; label: string }[] = [
  { value: "org", label: "Organisation" },
  { value: "project", label: "Project" },
  { value: "day", label: "Organisation and day" },
];

/** The rows added up, for the table's last line. */
export function totals(rows: UsageRow[]) {
  const sum = (k: keyof UsageRow) => rows.reduce((t, r) => t + (Number(r[k]) || 0), 0);
  return { runs: sum("runs"), tokens: sum("tokens_in") + sum("tokens_out"), cost: sum("cost_usd"), otherCalls: sum("other_calls"),
    otherCost: sum("other_cost_usd"), total: sum("total_cost_usd") };
}

export function UsageExport() {
  const [params, setParams] = useSearchParams();
  const orgId = params.get("org_id");
  const [draft, setDraft] = useState<Period>(() => thisMonth());
  const [groupBy, setGroupBy] = useState<GroupBy>("org");
  const [asked, setAsked] = useState<{ period: Period; groupBy: GroupBy }>(() => ({ period: draft, groupBy }));
  const usage = useQuery({
    queryKey: ["operator", "usage", asked, orgId],
    queryFn: () => fetchUsage(asked.period, asked.groupBy, orgId),
  });
  const download = useMutation({
    mutationFn: () => apiDownload(usageQuery(draft, groupBy, orgId, "csv"), `usage-${groupBy}-${draft.since}-${draft.until}.csv`),
  });
  const badPeriod = !draft.since || !draft.until || draft.since > draft.until;
  const rows = usage.data?.rows ?? [];
  const t = totals(rows);
  const shown = asked.groupBy;
  return (
    <>
      <PageHeader title="Usage and chargeback"
        description="Runs, tokens and their cost, and model calls outside runs (the Copilot, AI judges), counted as each organisation's spending report counts them. Costs come from the model catalog's prices." />
      <section className="settings-card" aria-label="Usage">
        <form className="row gap wrap" onSubmit={(e) => { e.preventDefault(); if (!badPeriod) setAsked({ period: draft, groupBy }); }}>
          <label className="row gap">From <input type="date" aria-label="from" required value={draft.since} max={draft.until}
            onChange={(e) => setDraft({ ...draft, since: e.target.value })} /></label>
          <label className="row gap">to <input type="date" aria-label="to" required value={draft.until} min={draft.since}
            onChange={(e) => setDraft({ ...draft, until: e.target.value })} /></label>
          <select aria-label="per" value={groupBy} onChange={(e) => setGroupBy(e.target.value as GroupBy)}>
            {GROUPS.map((g) => <option key={g.value} value={g.value}>Per {g.label.toLowerCase()}</option>)}
          </select>
          <button type="submit" disabled={badPeriod}>Show</button>
          <button type="button" className="primary" disabled={badPeriod || download.isPending} onClick={() => download.mutate()}>
            {download.isPending ? "Downloading…" : "Download CSV"}
          </button>
        </form>
        <p className="muted small">
          Whole UTC days, both included; at most 400 days at a time.{" "}
          {orgId
            ? <>One organisation only: <code>{orgId}</code> <button type="button" className="small" onClick={() => { params.delete("org_id"); setParams(params); }}>Every organisation</button></>
            : "Every organisation."}
        </p>
        {download.error && <p className="error-text small" role="alert">Could not download: {(download.error as Error).message}</p>}
        <QueryStatus q={usage} what="the usage" />
        {usage.data && rows.length === 0 && <p className="empty-state">Nothing was used in this period.</p>}
        {rows.length > 0 && (
          <div className="table-scroll">
            <table className="table" data-testid="operator-usage">
              <thead>
                <tr>
                  <th>Organisation</th>{shown === "project" && <th>Project</th>}{shown === "day" && <th>Day</th>}
                  <th>Runs</th><th>Tokens</th><th>Runs' cost</th><th>Other calls</th><th>Their cost</th><th>Total</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={`${r.org_id} ${r.project_id ?? ""} ${r.day ?? ""}`}>
                    <td><Link to={`/operator/orgs/${encodeURIComponent(r.org_id)}`}>{r.org_name}</Link></td>
                    {shown === "project" && <td>{r.project_name ?? <span className="muted">none</span>}</td>}
                    {shown === "day" && <td>{r.day}</td>}
                    <td>{r.runs}</td>
                    <td>{(r.tokens_in + r.tokens_out).toLocaleString()}</td>
                    <td>{usd(r.cost_usd)}</td>
                    <td>{r.other_calls}</td>
                    <td>{usd(r.other_cost_usd)}</td>
                    <td><b>{usd(r.total_cost_usd)}</b></td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr data-testid="usage-total">
                  <th colSpan={shown === "org" ? 1 : 2}>Total</th>
                  <td>{t.runs}</td><td>{t.tokens.toLocaleString()}</td><td>{usd(t.cost)}</td><td>{t.otherCalls}</td>
                  <td>{usd(t.otherCost)}</td><td><b>{usd(t.total)}</b></td>
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
