/** The environment ladder (DEV-1): each of the organisation's environments in order (dev → staging → prod), the
 * version it serves, what its rule asks, and the moves between them: promote what one serves to the next one
 * unchanged, roll back to what it served before, and its release history. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, apiFetch } from "../api/client";
import type { Check, DeploymentOut, DeploymentReleaseOut, DiffOut, PublishOut, ReleasePendingOut, ReleaseRule } from "../api/generated";
import { can } from "../api/session";
import { rich, t, useT } from "../i18n";
import { confirmDialog, promptDialog, toast } from "../ui/dialog";
import { ago, exact } from "../ui/time";
import { CheckList, onlyGateFailed } from "./ApprovalSection";
import { BreakingList, breakingChanges } from "./Breaking";
import { codeSummary } from "./CodeChanges";
import { goLiveKey } from "./GoLive";
import { unpinned } from "./unpinned";

export function ruleText(rule: ReleaseRule | undefined): string[] {
  if (!rule) return [];
  const out: string[] = [];
  const n = rule.required_approvals ?? 0;
  if (n > 0) {
    const roles = ["admin", ...(rule.approver_roles ?? []).filter((r) => r !== "admin")];
    const values = { n, roles: roles.join(", ") };
    out.push(rule.allow_self ? t("ladder.needs", values) : t("ladder.needsOther", values));
  }
  if (rule.must_come_from) out.push(t("ladder.onlyFrom", { environment: rule.must_come_from }));
  else if (rule.direct_publish === false) out.push(t("ladder.promotedOnly"));
  return out;
}

function History({ dep, onRollback }: { dep: DeploymentOut; onRollback: (version: string) => void }) {
  const t = useT();
  const q = useQuery({ queryKey: ["releases", dep.id], queryFn: () => apiFetch<DeploymentReleaseOut[]>(`/deployments/${dep.id}/releases`) });
  if (q.isPending) return <p className="muted small" role="status">{t("common.loading")}</p>;
  if (q.isError) return <p className="error-text small" role="alert">{t("ladder.historyFailed", { why: (q.error as Error).message })}</p>;
  if (!q.data.length) return <p className="muted small">{t("ladder.noHistory")}</p>;
  return (
    <ul className="small" data-testid={`history-${dep.environment}`}>
      {q.data.map((r) => (
        <li key={r.id}>
          {rich("ladder.release", {
            version: <b>v{r.semver}</b>, // i18n-ignore: a version number
            action: r.action === "promote" && !r.from_environment ? "promoteAny" : r.action, from: r.from_environment ?? "",
            previous: r.previous_semver || "none", who: r.released_by_email ?? r.released_by ?? t("ladder.someone"),
            approvers: r.approved_by_emails.join(", ") || "none",
            when: <span title={exact(r.created_at)}>{ago(r.created_at)}</span>,
          })}
          {r.current && <span className="badge">{t("ladder.live")}</span>}
          {unpinned(r) && <> <span className="badge" title={t(unpinned(r)!.text)}>{t(unpinned(r)!.badge)}</span></>}
          {!r.current && r.version_id && r.version_id !== dep.version_id && dep.active && can("builder") && (
            <button type="button" className="link small" onClick={() => onRollback(r.version_id!)}>{t("ladder.rollbackTo")}</button>
          )}
        </li>
      ))}
    </ul>
  );
}

export function EnvironmentLadder({ wfId, environments, deployments, onNewKey }: {
  wfId: string; environments: string[]; deployments: DeploymentOut[];
  onNewKey: (deployment: string, key: string) => void; // an environment's first release makes its key, shown once
}) {
  const t = useT();
  const qc = useQueryClient();
  const rules = useQuery({ queryKey: ["environment-rules"], queryFn: () => apiFetch<ReleaseRule[]>("/org/environment-rules") });
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refused, setRefused] = useState<{ from: string; to: string; checks: Check[] } | null>(null); // a promotion's checklist
  const byEnv = new Map(deployments.map((d) => [d.environment, d]));
  const ruleOf = (env: string) => (rules.data ?? []).find((r) => r.environment === env);
  const refresh = (dep?: string) => {
    void qc.invalidateQueries({ queryKey: ["deployments", wfId] });
    void qc.invalidateQueries({ queryKey: ["release-requests"] });
    if (dep) void qc.invalidateQueries({ queryKey: ["releases", dep] });
    void qc.invalidateQueries({ queryKey: ["live"] });
    void qc.invalidateQueries({ queryKey: goLiveKey(wfId) }); // what is published, and what starts it
    void qc.invalidateQueries({ queryKey: ["triggers", wfId] }); // the version each one runs
  };
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setRefused(null);
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  /** `reason`: an admin promotes over a failed release gate; the promotion itself was agreed to before. */
  const promote = (from: string, to: string, reason?: string) => run(async () => {
    const d = byEnv.get(from), served = byEnv.get(to);
    // what the promotion changes besides the workflow; it is asked for all the same when this cannot be read
    const replaces = d && served?.active && served.version_id !== d.version_id;
    const code = replaces
      ? await apiFetch<DiffOut>(`/workflows/${wfId}/versions/${served.version_id}/diff/${d.version_id}`).then((x) => codeSummary(x.code), () => "")
      : "";
    const breaking = replaces ? await breakingChanges(wfId, served.version_id, d.version_id) : [];
    const text = `${t("ladder.promoteBody", { from, to })}${code && ` ${code}`}`;
    if (!reason && !(await confirmDialog({
      title: t("ladder.promoteTitle", { version: d?.semver ?? "", from, to }),
      body: breaking.length ? <><p>{text}</p><BreakingList changes={breaking} environment={to} version={served?.semver ?? ""} /></> : text,
      confirm: breaking.length ? t("ladder.promoteBreaking") : t("ladder.promote"), danger: breaking.length > 0,
    }))) return;
    const out = await apiFetch<PublishOut | ReleasePendingOut>(`/workflows/${wfId}/promote`, {
      method: "POST", json: { from_environment: from, to_environment: to, override_reason: reason },
    }).catch((e: unknown) => {
      const checks = e instanceof ApiError ? (e.problem.checklist as Check[] | undefined) : undefined;
      if (checks) setRefused({ from, to, checks });
      throw e;
    });
    toast("request" in out ? t("ladder.waiting", { version: out.request.semver, to }) : t("ladder.promoted", { version: out.deployment.semver, to }));
    if (!("request" in out) && out.api_key) onNewKey(out.deployment.id, out.api_key);
    refresh(byEnv.get(to)?.id);
  });
  const rollback = (d: DeploymentOut, version?: string) => run(async () => {
    if (!(await confirmDialog({
      title: t("ladder.rollbackTitle", { environment: d.environment }),
      body: version
        ? t("ladder.rollbackToBody", { environment: d.environment })
        : t("ladder.rollbackBody", { environment: d.environment, version: d.semver }),
      confirm: t("ladder.rollback"), danger: true,
    }))) return;
    const out = await apiFetch<{ deployment: DeploymentOut }>(`/deployments/${d.id}/rollback`, { method: "POST", json: version ? { version } : {} });
    toast(t("ladder.rolledBack", { environment: d.environment, version: out.deployment.semver }));
    refresh(d.id);
  });
  return (
    <section aria-label={t("ladder.label")} data-testid="environment-ladder">
      <h4>{t("ladder.title")}</h4>
      <ol className="version-list">
        {environments.map((env, i) => {
          const d = byEnv.get(env);
          const live = d?.active ? d : undefined;
          const next = environments[i + 1];
          return (
            <li key={env} data-testid={`ladder-${env}`}>
              <div className="row gap">
                <b>{env}</b>
                {/* i18n-ignore: a version number */}
                {live ? <span>v{live.semver}</span> : <span className="muted small">{t("ladder.nothingLive")}</span>}
                {ruleText(ruleOf(env)).map((text) => <span key={text} className="badge">{text}</span>)}
                <span className="spacer" />
                {live && next && can("builder") && (
                  <button type="button" className="small" disabled={busy} onClick={() => void promote(env, next)}>{t("ladder.promoteTo", { environment: next })}</button>
                )}
                {live && can("builder") && (
                  <button type="button" className="small" disabled={busy} onClick={() => void rollback(live)}>{t("ladder.rollback")}</button>
                )}
                {d && (
                  <button type="button" className="link small" aria-expanded={open === env} onClick={() => setOpen(open === env ? null : env)}>{t("ladder.history")}</button>
                )}
              </div>
              {live && unpinned(live) && <p className="warn-text small" data-testid={`unpinned-${env}`}>{t(unpinned(live)!.text)}</p>}
              {d && open === env && <History dep={d} onRollback={(v) => void rollback(d, v)} />}
            </li>
          );
        })}
      </ol>
      {error && <p className="error-text small" role="alert">{error}</p>}
      {refused && can("admin") && onlyGateFailed(refused.checks) && (
        <button type="button" className="small danger" disabled={busy} onClick={async () => {
          const reason = await promptDialog({
            title: t("ladder.anyway.title"), body: t("publish.anyway.body"), confirm: t("ladder.anyway.confirm"), danger: true,
            input: { label: t("publish.anyway.reason"), required: true },
          });
          if (reason?.trim()) void promote(refused.from, refused.to, reason.trim());
        }}>{t("ladder.anyway.button")}</button>
      )}
      {refused && <CheckList checks={refused.checks} testId="promote-checklist" />}
    </section>
  );
}
