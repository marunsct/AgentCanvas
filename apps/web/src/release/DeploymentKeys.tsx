/** A deployment's API keys (E-8): several at once, each named and optionally expiring, so a key is replaced
 * without downtime (add the new one, move the callers, revoke the old one). A key is shown once, when made; the
 * list says when each was last used. Builders only. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentKeyOut, DeploymentOut, KeyCreated } from "../api/generated";
import { msg, useT } from "../i18n";
import { formatDateTime } from "../i18n/format";
import { tokenState } from "../settings/ApiTokens";
import { confirmDialog, toast } from "../ui/dialog";
import { ago, exact } from "../ui/time";

const EXPIRY: [string, number | null][] = [
  [msg("keys.expiry.never"), null], [msg("keys.expiry.30"), 30], [msg("keys.expiry.90"), 90], [msg("keys.expiry.365"), 365],
];
const STATE = { active: msg("keys.state.active"), revoked: msg("keys.state.revoked"), expired: msg("keys.state.expired") };

export function DeploymentKeys({ deployment, onNewKey }: { deployment: DeploymentOut; onNewKey: (key: string) => void }) {
  const t = useT();
  const qc = useQueryClient();
  const queryKey = ["deployment-keys", deployment.id];
  const keys = useQuery({ queryKey, queryFn: () => apiFetch<DeploymentKeyOut[]>(`/deployments/${deployment.id}/keys`) });
  const [name, setName] = useState("");
  const [days, setDays] = useState<number | null>(null);
  const [showOld, setShowOld] = useState(false);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey });
    void qc.invalidateQueries({ queryKey: ["deployments"] });
  };
  const create = useMutation({
    mutationFn: () => apiFetch<KeyCreated>(`/deployments/${deployment.id}/keys`, { method: "POST", json: { name: name.trim(), expires_in_days: days } }),
    onSuccess: (k) => { onNewKey(k.api_key); setName(""); refresh(); },
  });
  const revoke = useMutation({
    mutationFn: (id: string) => apiFetch(`/deployments/${deployment.id}/keys/${encodeURIComponent(id)}`, { method: "DELETE" }),
    onSuccess: () => { toast(t("keys.revoked")); refresh(); },
  });
  const ask = async (k: DeploymentKeyOut) => {
    if (await confirmDialog({ title: t("keys.revokeTitle", { name: k.name }), body: t("keys.revokeBody"), confirm: t("keys.revoke"), danger: true })) {
      revoke.mutate(k.id);
    }
  };
  const all = keys.data ?? [];
  const working = all.filter((k) => tokenState(k) === "active");
  const shown = showOld ? all : working;
  return (
    <details className="deployment-keys" data-testid={`keys-${deployment.environment}`}>
      <summary>{t("keys.title", { n: working.length })}</summary>
      {keys.error && <p className="error-text small" role="alert">{t("keys.loadFailed", { why: (keys.error as Error).message })}</p>}
      {shown.length > 0 && (
        <table className="table small" aria-label={t("keys.tableLabel", { environment: deployment.environment })}>
          <thead><tr><th>{t("common.name")}</th><th>{t("keys.key")}</th><th>{t("keys.expires")}</th><th>{t("keys.lastUsed")}</th><th aria-label={t("keys.actions")} /></tr></thead>
          <tbody>
            {shown.map((k) => {
              const state = tokenState(k);
              return (
                <tr key={k.id} className={state === "active" ? "" : "muted"}>
                  <td>{k.name}</td>
                  <td><code>{k.prefix}…</code></td>
                  <td title={k.expires_at ? exact(k.expires_at) : undefined}>
                    {state !== "active" ? t(STATE[state]) : k.expires_at ? formatDateTime(k.expires_at) : t("keys.neverExpires")}
                  </td>
                  <td>{k.last_used_at ? ago(k.last_used_at) : t("keys.neverUsed")}</td>
                  <td className="actions">{state === "active" && (
                    <button type="button" className="link small" aria-label={t("keys.revokeLabel", { name: k.name })} disabled={revoke.isPending}
                      onClick={() => void ask(k)}>{t("keys.revoke")}</button>
                  )}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {all.length > working.length && (
        <button type="button" className="link small" onClick={() => setShowOld((v) => !v)}>
          {showOld ? t("keys.hideOld") : t("keys.showOld", { n: all.length - working.length })}
        </button>
      )}
      <form className="row gap wrap" onSubmit={(e) => { e.preventDefault(); if (name.trim()) create.mutate(); }}>
        <input placeholder={t("keys.namePlaceholder")} value={name} maxLength={100} aria-label={t("keys.nameLabel")}
          onChange={(e) => setName(e.target.value)} />
        <label className="row small">{t("keys.expires")}
          <select aria-label={t("keys.expiryLabel")} value={days ?? ""} onChange={(e) => setDays(e.target.value ? Number(e.target.value) : null)}>
            {EXPIRY.map(([label, n]) => <option key={label} value={n ?? ""}>{t(label)}</option>)}
          </select>
        </label>
        <button type="submit" className="small" disabled={!name.trim() || create.isPending}>{t("keys.add")}</button>
      </form>
      {create.error && <p className="error-text small" role="alert">{t("keys.addFailed", { why: (create.error as Error).message })}</p>}
      {revoke.error && <p className="error-text small" role="alert">{t("keys.revokeFailed", { why: (revoke.error as Error).message })}</p>}
    </details>
  );
}
