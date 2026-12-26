/** Settings › Organisation › AI incidents (AIQ-11): the organisation's AI incident register. The server drafts an
 * incident for a high-risk system when it is rolled back, an online evaluator's alert opens or its guards block far more
 * than usual; a draft waits to be opened (it is an incident) or dismissed (it is not). A serious incident is reported
 * to the authority within 15 days and is closed only once it was. Everyone reads it; admins write in it. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { IncidentOut, IncidentPage } from "../api/generated";
import { useCanOrg } from "../api/session";
import { QueryStatus } from "../ui/QueryStatus";

type Status = IncidentOut["status"];
type Severity = IncidentOut["severity"];
const SEVERITIES: Severity[] = ["low", "medium", "high", "critical"];
const SOURCES: Record<IncidentOut["source"], string> = {
  manual: "written down", rollback: "a rollback", eval_alert: "an online evaluator's alert", guard_spike: "a spike of guard blocks",
};
/** Where an incident may go from where it is. */
export function nextStatuses(s: Status): Status[] {
  if (s === "draft") return ["draft", "open", "dismissed"];
  if (s === "open") return ["open", "closed"];
  return [s, "open"];
}
const when = (v: string | null | undefined) => (v ? new Date(v).toLocaleString() : "");
const dayOf = (v: string | null | undefined) => (v ? v.slice(0, 10) : "");

/** Today where the person is, as a date field takes it. */
const today = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
};

export function OrgIncidents() {
  const admin = useCanOrg("admin");
  const [status, setStatus] = useState<"" | Status>("");
  const key = ["incidents", status];
  const q = useQuery({
    queryKey: key,
    queryFn: () => apiFetch<IncidentPage>(`/org/incidents?limit=200${status ? `&status=${status}` : ""}`),
  });
  const [open, setOpen] = useState<string | null>(null);
  const items = q.data?.items ?? [];
  return (
    <section className="settings-card" aria-label="AI incidents">
      <h2>AI incidents</h2>
      <p className="muted small">
        What went wrong with an AI system, what was found and what was done. For a system whose record says it is high
        risk, the server drafts one when it is rolled back, when an online evaluator's alert opens and when its guards block
        far more than usual: open the draft if it is an incident, dismiss it if not. A serious incident (harm to people's
        health, safety or rights, to property or the environment, or to critical infrastructure) is reported to the market
        surveillance authority within 15 days, and is closed once it was.
      </p>
      <label className="row gap small">Show
        <select aria-label="status filter" value={status} onChange={(e) => setStatus(e.target.value as "" | Status)}>
          <option value="">all</option>
          {(["draft", "open", "closed", "dismissed"] as Status[]).map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
      </label>
      <QueryStatus q={q} what="incidents" />
      {q.data && items.length === 0 && <p className="empty-state">{status ? `No incident is ${status}.` : "No incident is recorded."}</p>}
      {items.length > 0 && (
        <table className="table small" data-testid="incidents">
          <thead><tr><th>Occurred</th><th>Incident</th><th>Status</th><th>Severity</th><th>Raised by</th><th /></tr></thead>
          <tbody>
            {items.map((i) => (
              <tr key={i.id} className={i.status === "draft" ? "attention" : undefined}>
                <td>{when(i.occurred_at)}</td>
                <td>
                  {i.title}{i.environment ? <span className="muted"> · {i.environment}</span> : null}
                  {i.report_due && <div className="error-text" role="alert">Serious: report it by {new Date(i.report_due).toLocaleDateString()}</div>}
                </td>
                <td>{i.status}</td>
                <td>{i.severity}{i.serious ? ", serious" : ""}</td>
                <td>{SOURCES[i.source]}</td>
                <td><button type="button" className="link small" onClick={() => setOpen(open === i.id ? null : i.id)}>{open === i.id ? "Close" : admin ? "Edit" : "Details"}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {items.filter((i) => i.id === open).map((i) => <IncidentForm key={i.id} incident={i} admin={admin} onDone={() => setOpen(null)} />)}
      {admin ? <NewIncident /> : <p className="muted small">Your role can read the register; an admin writes in it.</p>}
    </section>
  );
}

function NewIncident() {
  const qc = useQueryClient();
  const [form, setForm] = useState({ title: "", description: "", severity: "medium" as Severity, serious: false });
  const add = useMutation({
    mutationFn: () => apiFetch<IncidentOut>("/org/incidents", { method: "POST", json: form }),
    onSuccess: () => { setForm({ title: "", description: "", severity: "medium", serious: false }); void qc.invalidateQueries({ queryKey: ["incidents"] }); },
  });
  return (
    <form className="stack gap" aria-label="new incident" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
      <h3>Record an incident</h3>
      <input aria-label="incident title" required maxLength={200} placeholder="What happened, in a line" value={form.title}
        onChange={(e) => setForm({ ...form, title: e.target.value })} />
      <textarea aria-label="incident description" maxLength={10000} placeholder="Who or what it affected, how it was noticed" value={form.description}
        onChange={(e) => setForm({ ...form, description: e.target.value })} />
      <div className="row gap wrap">
        <select aria-label="incident severity" value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value as Severity })}>
          {SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <label className="row gap"><input type="checkbox" checked={form.serious} onChange={(e) => setForm({ ...form, serious: e.target.checked })} />Serious incident</label>
        <button type="submit" className="primary" disabled={add.isPending || !form.title.trim()}>Record</button>
      </div>
      {add.error && <p className="error-text small" role="alert">{(add.error as Error).message}</p>}
    </form>
  );
}

function IncidentForm({ incident, admin, onDone }: { incident: IncidentOut; admin: boolean; onDone: () => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({
    status: incident.status, severity: incident.severity, serious: incident.serious, description: incident.description,
    root_cause: incident.root_cause, actions: incident.actions, reported_at: dayOf(incident.reported_at),
    authority_ref: incident.authority_ref ?? "",
  });
  const set = (part: Partial<typeof form>) => setForm({ ...form, ...part });
  const save = useMutation({
    mutationFn: () => apiFetch<IncidentOut>(`/org/incidents/${incident.id}`, {
      method: "PATCH",
      json: { ...form, reported_at: form.reported_at ? `${form.reported_at}T12:00:00Z` : null, authority_ref: form.authority_ref.trim() || null },
    }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["incidents"] }); onDone(); },
  });
  const closingUnreported = form.status === "closed" && form.serious && !form.reported_at;
  return (
    <form className="stack gap" aria-label="incident" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <h3>{incident.title}</h3>
      <p className="muted small">
        Raised by {SOURCES[incident.source]} on {when(incident.created_at)}{incident.closed_at ? `; closed ${when(incident.closed_at)}` : ""}.
      </p>
      <fieldset disabled={!admin || save.isPending} className="stack gap">
        <div className="row gap wrap">
          <label className="stack"><span>Status</span>
            <select aria-label="status" value={form.status} onChange={(e) => set({ status: e.target.value as Status })}>
              {nextStatuses(incident.status).map((s) => <option key={s} value={s}>{s}</option>)}
            </select></label>
          <label className="stack"><span>Severity</span>
            <select aria-label="severity" value={form.severity} onChange={(e) => set({ severity: e.target.value as Severity })}>
              {SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select></label>
          <label className="row gap"><input type="checkbox" aria-label="serious" checked={form.serious} onChange={(e) => set({ serious: e.target.checked })} />Serious incident</label>
        </div>
        <label className="stack"><span>What happened</span>
          <textarea aria-label="description" value={form.description} maxLength={10000} onChange={(e) => set({ description: e.target.value })} /></label>
        <label className="stack"><span>Root cause</span>
          <textarea aria-label="root cause" value={form.root_cause} maxLength={10000} onChange={(e) => set({ root_cause: e.target.value })} /></label>
        <label className="stack"><span>What was done</span>
          <textarea aria-label="actions" value={form.actions} maxLength={10000} onChange={(e) => set({ actions: e.target.value })} /></label>
        <div className="row gap wrap">
          <label className="stack"><span>Reported to the authority on</span>
            <input aria-label="reported on" type="date" max={today()} value={form.reported_at} onChange={(e) => set({ reported_at: e.target.value })} /></label>
          <label className="stack"><span>Their reference</span>
            <input aria-label="authority reference" maxLength={200} value={form.authority_ref} onChange={(e) => set({ authority_ref: e.target.value })} /></label>
        </div>
      </fieldset>
      {closingUnreported && <p className="error-text small">Say when it was reported before closing a serious incident.</p>}
      {admin && <div className="row gap"><button type="submit" className="primary" disabled={save.isPending || closingUnreported}>Save</button></div>}
      {save.error && <p className="error-text small" role="alert">{(save.error as Error).message}</p>}
    </form>
  );
}
