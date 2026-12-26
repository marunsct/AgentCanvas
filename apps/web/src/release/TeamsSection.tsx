/** Talk to a deployment from Microsoft Teams (HELP-5b): register an Azure Bot whose messaging endpoint is the
 * address this panel gives, paste its App ID, tenant ID and a client secret (never shown again), and download the
 * Teams app to upload in Teams. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiDownload, apiFetch } from "../api/client";
import type { DeploymentOut, TeamsOut } from "../api/generated";
import { msg, rich, useT } from "../i18n";
import { confirmDialog } from "../ui/dialog";
import { CopyText } from "./CopyText";
import { useStaysOpen } from "./useStaysOpen";
import { latestError } from "../settings/latest";

const STATUS: Record<string, string> = {
  new: msg("teams.status.new"),
  ready: msg("teams.status.ready"),
  error: msg("teams.status.error"),
};

export function TeamsSection({ deployment }: { deployment: DeploymentOut }) {
  const t = useT();
  const qc = useQueryClient();
  const key = ["teams-channel", deployment.id];
  const path = `/deployments/${deployment.id}/channels/teams`;
  const teams = useQuery({ queryKey: key, queryFn: () => apiFetch<TeamsOut>(path) });
  const [appId, setAppId] = useState("");
  const [tenantId, setTenantId] = useState("");
  const [secret, setSecret] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => apiFetch<TeamsOut>(path, { method: "PUT", json: body }),
    onSuccess: (out, body) => {
      qc.setQueryData(key, out);
      if ("app_id" in body || "tenant_id" in body || "app_password" in body) {
        setAppId("");
        setTenantId("");
        setSecret("");
        setNote(out.status === "ready" ? t("teams.savedReady") : t("teams.saved"));
      } else if (typeof body.enabled === "boolean") setNote(body.enabled ? t("teams.on") : t("teams.off"));
      else setNote(t("teams.saved"));
    },
  });
  const remove = useMutation({
    mutationFn: () => apiFetch<void>(path, { method: "DELETE" }),
    onSuccess: () => { setNote(t("teams.removed")); void qc.invalidateQueries({ queryKey: key }); },
  });
  const id = `teams-${deployment.id}`;
  const d = teams.data;
  const open = useStaysOpen(!!d?.connected);
  if (teams.isPending) return <p className="muted small" role="status">{t("common.loading")}</p>;
  if (!d) return <p className="error-text small" role="alert">{t("teams.loadFailed", { why: (teams.error as Error)?.message ?? "" })}</p>;
  const status = d.status ?? "new";
  const error = latestError(save, remove);
  const filled = appId.trim() || tenantId.trim() || secret.trim();
  return (
    <details className="connect share-box small" data-section="teams" data-testid={`teams-section-${deployment.environment}`} open={open}>
      {/* i18n-ignore: a product name */}
      <summary>Microsoft Teams</summary>
      <p>
        {rich("teams.intro", { approve: <b>{t("teams.approve")}</b>, deny: <b>{t("teams.deny")}</b> })}
      </p>
      {error && <p className="error-text" role="alert">{error.message}</p>}
      {downloadError && <p className="error-text" role="alert">{downloadError}</p>}
      {note && <p className="muted" role="status">{note}</p>}
      {!d.connected ? (
        <button type="button" data-testid={`${id}-start`} disabled={save.isPending} onClick={() => save.mutate({})}>
          {t("teams.setUp")}
        </button>
      ) : (
        <div className="stack">
          <p data-testid={`${id}-status`}>
            <b>{t(STATUS[status] ?? status)}</b>
            {d.app_id && <> · {t("teams.appId", { id: d.app_id })}</>}
            {d.last_error && <span className="error-text"> · {d.last_error}</span>}
          </p>
          <ol className="stack">
            <li>
              {rich("teams.step.create", {
                portal: <a href="https://portal.azure.com" target="_blank" rel="noreferrer">{t("teams.azure.portal")}</a>,
                bot: <b>{t("teams.azure.bot")}</b>, tenancy: <b>{t("teams.azure.singleTenant")}</b>,
                configuration: <b>{t("teams.azure.configuration")}</b>,
              })}
              {d.messaging_url && <CopyText text={d.messaging_url} label={t("teams.endpoint")} testId={`${id}-endpoint`} />}
              {rich("teams.step.channel", {
                channels: <b>{t("teams.azure.channels")}</b>,
                teams: <b>Microsoft Teams</b>, // i18n-ignore: a product name
              })}
            </li>
            <li>
              {rich("teams.step.paste", {
                app: <b>{t("teams.azure.appId")}</b>, tenant: <b>{t("teams.azure.tenantId")}</b>, value: <b>{t("teams.azure.value")}</b>,
              })}
              <form className="stack" onSubmit={(e) => {
                e.preventDefault();
                const body: Record<string, string> = {};
                if (appId.trim()) body.app_id = appId.trim();
                if (tenantId.trim()) body.tenant_id = tenantId.trim();
                if (secret.trim()) body.app_password = secret.trim();
                if (Object.keys(body).length) save.mutate(body);
              }}>
                <label htmlFor={`${id}-app`}>{d.app_id ? t("teams.field.appSaved") : t("teams.field.app")}</label>
                <input id={`${id}-app`} autoComplete="off" placeholder="00000000-0000-0000-0000-000000000000" value={appId}
                  onChange={(e) => setAppId(e.target.value)} />
                <label htmlFor={`${id}-tenant`}>{d.tenant_id ? t("teams.field.tenantSaved") : t("teams.field.tenant")}</label>
                <input id={`${id}-tenant`} autoComplete="off" placeholder="00000000-0000-0000-0000-000000000000" value={tenantId}
                  onChange={(e) => setTenantId(e.target.value)} />
                <label htmlFor={`${id}-secret`}>{d.secret_set ? t("teams.field.secretSaved") : t("teams.field.secret")}</label>
                <input id={`${id}-secret`} type="password" autoComplete="off" value={secret}
                  onChange={(e) => setSecret(e.target.value)} />
                <button type="submit" disabled={save.isPending || !filled}>{t("common.save")}</button>
              </form>
            </li>
            <li>
              {rich("teams.step.upload", { menu: <b>{t("teams.uploadMenu")}</b> })}{" "}
              <button type="button" className="small" disabled={!d.app_id} data-testid={`${id}-package`}
                onClick={() => {
                  setDownloadError(null);
                  apiDownload(`${path}/package`, "teams-app.zip").catch((e: Error) => setDownloadError(e.message));
                }}>
                {t("teams.download")}
              </button>
            </li>
          </ol>
          <label className="row gap">
            <input type="checkbox" checked={d.enabled} disabled={save.isPending} data-testid={`${id}-enabled`}
              onChange={(e) => save.mutate({ enabled: e.target.checked })} />
            {t("teams.answer")}
          </label>
          <label className="row gap">
            <input type="checkbox" checked={d.approvals ?? true} disabled={save.isPending} data-testid={`${id}-approvals`}
              onChange={(e) => save.mutate({ approvals: e.target.checked })} />
            {t("teams.approvals")}
          </label>
          <div>
            <button type="button" className="small danger" disabled={remove.isPending} data-testid={`${id}-remove`}
              onClick={() => void (async () => {
                if (await confirmDialog({ title: t("teams.removeTitle"), body: t("teams.removeBody"), confirm: t("common.remove"), danger: true })) remove.mutate();
              })()}>
              {t("teams.remove")}
            </button>
          </div>
        </div>
      )}
    </details>
  );
}
