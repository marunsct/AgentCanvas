/** The environment ladder (DEV-1): each of the organisation's environments in order (dev → staging → prod), the
 * version it serves, what its rule asks, and the moves between them: promote what one serves to the next one
 * unchanged, roll back to what it served before, and its release history. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentOut, DeploymentReleaseOut, DiffOut, PublishOut, ReleasePendingOut, ReleaseRule } from "../api/generated";
import { can } from "../api/session";
import { useT } from "../i18n";
import { confirmDialog, toast } from "../ui/dialog";
import { ago, exact } from "../ui/time";
import { codeSummary } from "./CodeChanges";
import { unpinned } from "./unpinned";

export function ruleText(rule: ReleaseRule | undefined): string[] {
  if (!rule) return [];
  const out: string[] = [];
  const n = rule.required_approvals ?? 0;
  if (n > 0) {
    const roles = ["admin", ...(rule.approver_roles ?? []).filter((r) => r !== "admin")];
    out.push(`needs ${n} approval${n > 1 ? "s" : ""} (${roles.join(", ")}${rule.allow_self ? "" : ", not the requester"})`);
  }
  if (rule.must_come_from) out.push(`only from ${rule.must_come_from}`);
  else if (rule.direct_publish === false) out.push("promoted versions only");
  return out;
}

function History({ dep, onRollback }: { dep: DeploymentOut; onRollback: (version: string) => void }) {
  const t = useT();
  const q = useQuery({ queryKey: ["releases", dep.id], queryFn: () => apiFetch<DeploymentReleaseOut[]>(`/deployments/${dep.id}/releases`) });
  if (q.isPending) return <p className="muted small" role="status">Loading…</p>;
  if (q.isError) return <p className="error-text small" role="alert">Could not load the history: {(q.error as Error).message}</p>;
  if (!q.data.length) return <p className="muted small">No releases recorded yet (published before release history was kept).</p>;
  return (
    <ul className="small" data-testid={`history-${dep.environment}`}>
      {q.data.map((r) => (
        <li key={r.id}>
          <b>v{r.semver}</b> {r.action === "promote" ? `promoted from ${r.from_environment ?? "a version"}` : r.action === "rollback" ? "rolled back" : "published"}
          {r.previous_semver && <> (was v{r.previous_semver})</>} by {r.released_by_email ?? r.released_by ?? "someone"}
          {r.approved_by_emails.length > 0 && <>, approved by {r.approved_by_emails.join(", ")}</>}
          {" "}· <span title={exact(r.created_at)}>{ago(r.created_at)}</span>
          {r.current && <span className="badge">live</span>}
          {unpinned(r) && <> <span className="badge" title={t(unpinned(r)!.text)}>{t(unpinned(r)!.badge)}</span></>}
          {!r.current && r.version_id && r.version_id !== dep.version_id && dep.active && can("builder") && (
            <button type="button" className="link small" onClick={() => onRollback(r.version_id!)}>Roll back to this</button>
          )}
        </li>
      ))}
    </ul>
  );
}

export function EnvironmentLadder({ wfId, environments, deployments }: {
  wfId: string; environments: string[]; deployments: DeploymentOut[];
}) {
  const t = useT();
  const qc = useQueryClient();
  const rules = useQuery({ queryKey: ["environment-rules"], queryFn: () => apiFetch<ReleaseRule[]>("/org/environment-rules") });
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const byEnv = new Map(deployments.map((d) => [d.environment, d]));
  const ruleOf = (env: string) => (rules.data ?? []).find((r) => r.environment === env);
  const refresh = (dep?: string) => {
    void qc.invalidateQueries({ queryKey: ["deployments", wfId] });
    void qc.invalidateQueries({ queryKey: ["release-requests"] });
    if (dep) void qc.invalidateQueries({ queryKey: ["releases", dep] });
    void qc.invalidateQueries({ queryKey: ["live"] });
  };
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const promote = (from: string, to: string) => run(async () => {
    const d = byEnv.get(from), served = byEnv.get(to);
    // what the promotion changes besides the workflow; it is asked for all the same when this cannot be read
    const code = d && served?.active && served.version_id !== d.version_id
      ? await apiFetch<DiffOut>(`/workflows/${wfId}/versions/${served.version_id}/diff/${d.version_id}`).then((x) => codeSummary(x.code), () => "")
      : "";
    if (!(await confirmDialog({
      title: `Promote v${d?.semver} from ${from} to ${to}?`,
      body: `${to} will serve exactly the version ${from} serves now, after the checklist runs against ${to}.${code && ` ${code}`}`,
      confirm: "Promote",
    }))) return;
    const out = await apiFetch<PublishOut | ReleasePendingOut>(`/workflows/${wfId}/promote`, {
      method: "POST", json: { from_environment: from, to_environment: to },
    });
    toast("request" in out ? `Waiting for approval: v${out.request.semver} to ${to}` : `Promoted v${out.deployment.semver} to ${to}`);
    refresh(byEnv.get(to)?.id);
  });
  const rollback = (d: DeploymentOut, version?: string) => run(async () => {
    if (!(await confirmDialog({
      title: `Roll back ${d.environment}?`,
      body: version
        ? `${d.environment} goes back to that version at once. Its keys and links stay.`
        : `${d.environment} goes back to the version it served before v${d.semver}, at once. Its keys and links stay.`,
      confirm: "Roll back", danger: true,
    }))) return;
    const out = await apiFetch<{ deployment: DeploymentOut }>(`/deployments/${d.id}/rollback`, { method: "POST", json: version ? { version } : {} });
    toast(`${d.environment} serves v${out.deployment.semver} again`);
    refresh(d.id);
  });
  return (
    <section aria-label="environments" data-testid="environment-ladder">
      <h4>Environments</h4>
      <ol className="version-list">
        {environments.map((env, i) => {
          const d = byEnv.get(env);
          const live = d?.active ? d : undefined;
          const next = environments[i + 1];
          return (
            <li key={env} data-testid={`ladder-${env}`}>
              <div className="row gap">
                <b>{env}</b>
                {live ? <span>v{live.semver}</span> : <span className="muted small">nothing live</span>}
                {ruleText(ruleOf(env)).map((text) => <span key={text} className="badge">{text}</span>)}
                <span className="spacer" />
                {live && next && can("builder") && (
                  <button type="button" className="small" disabled={busy} onClick={() => void promote(env, next)}>Promote to {next}</button>
                )}
                {live && can("builder") && (
                  <button type="button" className="small" disabled={busy} onClick={() => void rollback(live)}>Roll back</button>
                )}
                {d && (
                  <button type="button" className="link small" aria-expanded={open === env} onClick={() => setOpen(open === env ? null : env)}>History</button>
                )}
              </div>
              {live && unpinned(live) && <p className="warn-text small" data-testid={`unpinned-${env}`}>{t(unpinned(live)!.text)}</p>}
              {d && open === env && <History dep={d} onRollback={(v) => void rollback(d, v)} />}
            </li>
          );
        })}
      </ol>
      {error && <p className="error-text small" role="alert">{error}</p>}
    </section>
  );
}
