/** The operator console › one organisation (OPS-7b): what it is and uses, the operator's ceilings for it, suspending
 * and resuming it, and support access (a viewer seat that ends by itself). Each call is in its audit log. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { maturaMode, signInEnabled } from "../api/auth";
import { apiFetch } from "../api/client";
import type { OrgDetail, QuotasOut, SupportOut, SuspendOut } from "../api/generated";
import { useMe } from "../api/session";
import { ROWS, shown } from "../settings/OrgLimits";
import { confirmDialog, promptDialog, toast } from "../ui/dialog";
import { PageHeader } from "../ui/PageHeader";
import { QueryStatus } from "../ui/QueryStatus";
import { actIn, bytes, usd } from "./api";
import { StatusBadge } from "./OperatorPage";
import { useT } from "../i18n";
import { latestError } from "../settings/latest";

/** The operator's ceilings, in the order and words of the organisation's own Limits page (settings/OrgLimits.tsx),
 * with the spending caps after the run limits. Same keys as the API's OperatorQuotas. */
const CEILING_KEYS = [
  "max_concurrent_runs", "max_run_seconds", "max_cost_usd_day", "max_cost_usd_month", "max_actions_per_run",
  "rate_limit_per_deployment", "rate_limit_per_webhook", "rate_limit_per_project", "rate_limit_per_share_client",
  "max_token_days", "session_idle_minutes", "session_max_hours",
] as const;
const COSTS: Record<string, { label: string; unit: string }> = {
  max_cost_usd_day: { label: "Spending a day", unit: "USD a UTC day, runs and other model calls" },
  max_cost_usd_month: { label: "Spending a month", unit: "USD a calendar month" },
};
export const CEILINGS = CEILING_KEYS.map((key) => {
  const row = ROWS.find((r) => r.key === key);
  return { key, label: row?.label ?? COSTS[key].label, unit: row?.unit ?? COSTS[key].unit };
});

type Draft = Record<string, string>;
const toDraft = (quotas: Record<string, number>): Draft => Object.fromEntries(CEILINGS.map(({ key }) => [key, quotas[key] == null ? "" : String(quotas[key])]));
/** The PUT body: every ceiling, null where none (the body replaces the earlier ceilings). */
export const toQuotas = (draft: Draft): Record<string, number | null> =>
  Object.fromEntries(CEILINGS.map(({ key }) => [key, draft[key]?.trim() ? Number(draft[key]) : null]));

export function TenantDetail() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const key = ["operator", "org", id];
  const org = useQuery({ queryKey: key, queryFn: () => apiFetch<OrgDetail>(`/operator/orgs/${encodeURIComponent(id)}`) });
  const refresh = () => { void qc.invalidateQueries({ queryKey: key }); void qc.invalidateQueries({ queryKey: ["operator", "orgs"] }); };
  const d = org.data;
  return (
    <>
      <PageHeader title={d ? <>{d.name} <StatusBadge status={d.status} /></> : "Organisation"}
        crumbs={[{ to: "/operator", label: "Organisations" }]}
        description={d && <><code>{d.id}</code> · since {new Date(d.created_at).toLocaleDateString()}</>}
        actions={d && <Link className="button" to={`/operator/usage?org_id=${encodeURIComponent(d.id)}`}>Usage</Link>} />
      <QueryStatus q={org} what="the organisation" />
      {d && (
        <>
          <Suspension org={d} done={refresh} />
          <Figures org={d} />
          <Quotas org={d} done={refresh} />
          <Support org={d} done={refresh} />
          <People org={d} />
        </>
      )}
    </>
  );
}

function Figures({ org }: { org: OrgDetail }) {
  const items: [string, string, string?][] = [
    ["Members", String(org.members)],
    ["Projects", String(org.projects)],
    ["Runs, last 30 days", String(org.runs_30d)],
    ["Running now", String(org.running)],
    ["Waiting for a slot", String(org.queued), org.oldest_queued_seconds != null ? `the oldest for ${org.oldest_queued_seconds} s` : undefined],
    ["Spent today (UTC)", usd(org.spend_today_usd)],
    ["Spent this month", usd(org.spend_month_usd)],
    ["Attached files", bytes(org.storage_bytes.files)],
    ["Export archives", bytes(org.storage_bytes.exports)],
  ];
  return (
    <section className="settings-card" aria-label="Use">
      <h2>Use</h2>
      <dl className="operator-figures">
        {items.map(([label, value, note]) => (
          <div key={label}><dt className="muted small">{label}</dt><dd data-testid={`figure-${label}`}>{value}{note && <div className="muted small">{note}</div>}</dd></div>
        ))}
      </dl>
    </section>
  );
}

/** Suspend (everything refused, runs stopped, nothing deleted) or resume. For the organisation the operator works in
 * the page starts over: suspended, only this console is left of the app; resumed, all of it is back. */
function Suspension({ org, done: refresh }: { org: OrgDetail; done: () => void }) {
  const t = useT();
  const own = useMe((s) => s.me.org_id === org.id);
  const done = () => { if (own) location.reload(); else refresh(); };
  const suspend = useMutation({
    mutationFn: (reason: string) => apiFetch<SuspendOut>(`/operator/orgs/${encodeURIComponent(org.id)}/suspend`, { method: "POST", json: { reason } }),
    onSuccess: (out) => { done(); toast(`Suspended${out.stopped_runs ? `; ${out.stopped_runs} run${out.stopped_runs > 1 ? "s" : ""} stopped` : ""}`); },
  });
  const resume = useMutation({
    mutationFn: () => apiFetch(`/operator/orgs/${encodeURIComponent(org.id)}/resume`, { method: "POST" }),
    onSuccess: () => { done(); toast("Resumed"); },
  });
  const askSuspend = async () => {
    const reason = (await promptDialog({
      title: `Suspend ${org.name}?`,
      body: "Every sign-in, API token, deployment key, share link and webhook is refused at once, schedules and events start no runs, and its runs in flight stop. Nothing is deleted. Its members read the reason; only an operator can resume it."
        + (own ? ` ${t("operator.suspendOwn")}` : ""),
      confirm: "Suspend", danger: true, input: { label: "Reason, shown to its members", required: true },
    }))?.trim();
    if (reason) suspend.mutate(reason.slice(0, 500));
  };
  const askResume = async () => {
    if (await confirmDialog({ title: `Resume ${org.name}?`, body: "Its members can sign in and its runs start again. Runs the suspension stopped stay stopped.", confirm: "Resume" })) resume.mutate();
  };
  const error = latestError(suspend, resume);
  return (
    <section className="settings-card" aria-label="Suspension">
      <h2>Status</h2>
      {org.suspended ? (
        <div className="notice error" data-testid="suspended">
          <p><b>Suspended</b> {new Date(org.suspended.at).toLocaleString()}{org.suspended.by && <> by {org.suspended.by}</>}.</p>
          {org.suspended.reason && <p>Reason: {org.suspended.reason}</p>}
        </div>
      ) : <p className="muted small">Not suspended.</p>}
      {org.delete_after && (
        <p className="notice" data-testid="deleting">Its admin asked for its deletion: it happens {new Date(org.delete_after).toLocaleString()} unless they take it back.</p>
      )}
      <div className="row gap">
        {org.suspended
          ? <button type="button" disabled={resume.isPending} onClick={() => void askResume()}>Resume</button>
          : org.status !== "deleted" && <button type="button" className="danger" disabled={suspend.isPending} onClick={() => void askSuspend()}>Suspend…</button>}
      </div>
      {error && <p className="error-text small" role="alert">{error.message}</p>}
    </section>
  );
}

/** The operator's ceilings, below the server's: the lowest of the server's, the operator's and the organisation's own
 * applies. */
function Quotas({ org, done }: { org: OrgDetail; done: () => void }) {
  const [draft, setDraft] = useState<Draft>(() => toDraft(org.quotas));
  useEffect(() => setDraft(toDraft(org.quotas)), [org.quotas]);
  const save = useMutation({
    mutationFn: () => apiFetch<QuotasOut>(`/operator/orgs/${encodeURIComponent(org.id)}/quotas`, { method: "PUT", json: toQuotas(draft) }),
    onSuccess: () => { done(); toast("Saved the ceilings"); },
  });
  const changed = JSON.stringify(toQuotas(draft)) !== JSON.stringify(toQuotas(toDraft(org.quotas)));
  return (
    <section className="settings-card" aria-label="Quotas">
      <h2>Quotas</h2>
      <p className="muted small">
        Your ceilings for this organisation, each at most the server's own. What applies is the lowest of the server's,
        yours and the organisation's own, on every server within 15 seconds; its admins see yours and cannot set more.
        Empty: no ceiling of yours.
      </p>
      <div className="table-scroll">
        <table className="table org-limits">
          <thead><tr><th>Limit</th><th>Your ceiling</th><th>Applies now</th></tr></thead>
          <tbody>
            {CEILINGS.map(({ key, label, unit }) => (
              <tr key={key}>
                <td>{label}</td>
                <td>
                  <span className="row gap">
                    <input type="number" aria-label={label} placeholder="none" min={key.startsWith("max_cost_usd_") ? 0 : 1}
                      step={key.startsWith("max_cost_usd_") ? "0.01" : "1"} value={draft[key] ?? ""} style={{ width: 130 }}
                      onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} />
                    <span className="muted small">{unit}</span>
                  </span>
                </td>
                <td data-testid={`limit-${key}`}>{key in org.limits ? shown(key, org.limits[key]) : "no limit"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button type="button" className="primary" disabled={save.isPending || !changed} onClick={() => save.mutate()}>Save ceilings</button>
      {save.error && <p className="error-text small" role="alert">Could not save: {(save.error as Error).message}</p>}
    </section>
  );
}

/** A viewer seat for the operator, for a few hours: its admins see it, with the reason. */
function Support({ org, done }: { org: OrgDetail; done: () => void }) {
  const me = useMe((s) => s.me);
  const [hours, setHours] = useState("4");
  const [reason, setReason] = useState("");
  const seat = org.members_list.find((m) => m.user_id === me.id && m.support_until);
  const member = org.members_list.find((m) => m.user_id === me.id && !m.support_until);
  const grant = useMutation({
    mutationFn: () => apiFetch<SupportOut>(`/operator/orgs/${encodeURIComponent(org.id)}/support-access`, {
      method: "POST", json: { hours: Number(hours), reason: reason.trim() } }),
    onSuccess: (out) => { setReason(""); done(); toast(`Support access until ${new Date(out.until).toLocaleString()}`); },
  });
  const end = useMutation({
    mutationFn: () => apiFetch(`/operator/orgs/${encodeURIComponent(org.id)}/support-access`, { method: "DELETE" }),
    onSuccess: () => { done(); toast("Support access ended"); },
  });
  const open = useMutation({ mutationFn: () => actIn(org.id) });
  const canOpen = signInEnabled() && !maturaMode();
  const error = latestError(grant, end, open);
  return (
    <section className="settings-card" aria-label="Support access">
      <h2>Support access</h2>
      <p className="muted small">
        A viewer seat for you in this organisation, for at most 72 hours: you see what its members see, and change
        nothing. Its admins see the seat on their Members page with your reason, and can remove it; it ends by itself.
      </p>
      {member ? (
        <p className="muted small">You are already a member here ({member.role}): no seat is needed.</p>
      ) : seat?.support_until ? (
        <>
          <p data-testid="support-seat">You have support access until <b>{new Date(seat.support_until).toLocaleString()}</b>.</p>
          <div className="row gap wrap">
            {canOpen && me.org_id !== org.id && (
              <button type="button" className="primary" disabled={open.isPending} onClick={() => open.mutate()}>Work in this organisation</button>
            )}
            <button type="button" disabled={end.isPending} onClick={() => end.mutate()}>End support access</button>
          </div>
          {!canOpen && <p className="muted small">Act in it with the <code>X-Org-Id</code> header{maturaMode() ? " (Matura sign-in names its own organisation)" : ""}.</p>}
        </>
      ) : (
        <form className="row gap wrap" onSubmit={(e) => { e.preventDefault(); if (reason.trim()) grant.mutate(); }}>
          <label className="row gap">Hours
            <input type="number" aria-label="hours" min={1} max={72} step={1} required value={hours} onChange={(e) => setHours(e.target.value)} style={{ width: 80 }} />
          </label>
          <input aria-label="reason, shown to its admins" placeholder="Reason, e.g. ticket 4711" required maxLength={500}
            value={reason} onChange={(e) => setReason(e.target.value)} style={{ minWidth: 260 }} />
          <button type="submit" disabled={grant.isPending || !reason.trim() || !(Number(hours) > 0 && Number(hours) <= 72)}>Take support access</button>
        </form>
      )}
      {error && <p className="error-text small" role="alert">{error.message}</p>}
    </section>
  );
}

function People({ org }: { org: OrgDetail }) {
  return (
    <section className="settings-card" aria-label="Members and projects">
      <h2>Members</h2>
      <div className="table-scroll">
        <table className="table" data-testid="operator-members">
          <thead><tr><th>Email</th><th>Role</th><th>State</th></tr></thead>
          <tbody>
            {org.members_list.map((m) => (
              <tr key={m.user_id}>
                <td>{m.email}</td>
                <td>{m.custom_role ? `${m.custom_role} (${m.role})` : m.role}</td>
                <td>
                  {m.support_until ? <span className="badge warn" title={`until ${new Date(m.support_until).toLocaleString()}`}>support access</span>
                    : m.deactivated ? <span className="badge err">deactivated</span>
                    : m.accepted ? <span className="badge ok">member</span> : <span className="badge warn">invited</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h2>Projects</h2>
      {org.projects_list.length === 0 ? <p className="muted small">None.</p> : (
        <ul data-testid="operator-projects">
          {org.projects_list.map((p) => <li key={p.id}>{p.name} <span className="muted small"><code>{p.id}</code></span></li>)}
        </ul>
      )}
    </section>
  );
}
