/** Talk to a deployment from Microsoft Teams (HELP-5b): register an Azure Bot whose messaging endpoint is the
 * address this panel gives, paste its App ID, tenant ID and a client secret (never shown again), and download the
 * Teams app to upload in Teams. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiDownload, apiFetch } from "../api/client";
import type { DeploymentOut, TeamsOut } from "../api/generated";
import { confirmDialog } from "../ui/dialog";
import { CopyText } from "./CopyText";

const STATUS: Record<string, string> = {
  new: "Waiting for the App ID, the tenant ID and the client secret",
  ready: "Ready",
  error: "Not working",
};

export function TeamsSection({ deployment }: { deployment: DeploymentOut }) {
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
        setNote(out.status === "ready" ? "Saved: Microsoft signed the bot in." : "Saved.");
      } else if (typeof body.enabled === "boolean") setNote(body.enabled ? "Teams is on." : "Teams is off: messages are not answered.");
      else setNote("Saved.");
    },
  });
  const remove = useMutation({
    mutationFn: () => apiFetch<void>(path, { method: "DELETE" }),
    onSuccess: () => { setNote("Removed. Remove the app in Teams and the Azure Bot too."); void qc.invalidateQueries({ queryKey: key }); },
  });
  const id = `teams-${deployment.id}`;
  const d = teams.data;
  if (teams.isPending) return <p className="muted small" role="status">Loading…</p>;
  if (!d) return <p className="error-text small" role="alert">Could not load the Teams settings: {(teams.error as Error)?.message}</p>;
  const error = (save.error ?? remove.error) as Error | null;
  const filled = appId.trim() || tenantId.trim() || secret.trim();
  return (
    <details className="connect share-box small" data-testid={`teams-section-${deployment.environment}`} open={d.connected || undefined}>
      <summary>Microsoft Teams</summary>
      <p>
        People write to the bot, or mention it in a channel or a chat, and the answer comes in the same place.
        Approvals show <b>Approve</b> and <b>Deny</b> on a card for the people who may decide.
      </p>
      {error && <p className="error-text" role="alert">{error.message}</p>}
      {downloadError && <p className="error-text" role="alert">{downloadError}</p>}
      {note && <p className="muted" role="status">{note}</p>}
      {!d.connected ? (
        <button type="button" data-testid={`${id}-start`} disabled={save.isPending} onClick={() => save.mutate({})}>
          Set up Teams
        </button>
      ) : (
        <div className="stack">
          <p data-testid={`${id}-status`}>
            <b>{STATUS[d.status ?? "new"] ?? d.status}</b>
            {d.app_id && <> · App ID {d.app_id}</>}
            {d.last_error && <span className="error-text"> · {d.last_error}</span>}
          </p>
          <ol className="stack">
            <li>
              In the <a href="https://portal.azure.com" target="_blank" rel="noreferrer">Azure portal</a>, create an
              <b> Azure Bot</b> (<b>Single Tenant</b>). Under <b>Configuration</b>, paste this messaging endpoint:
              {d.messaging_url && <CopyText text={d.messaging_url} label="messaging endpoint" testId={`${id}-endpoint`} />}
              Then, under <b>Channels</b>, add <b>Microsoft Teams</b>.
            </li>
            <li>
              Paste the bot's <b>Microsoft App ID</b> and <b>App Tenant ID</b> (Configuration) and a new client secret's
              <b> Value</b> (Manage Password › Certificates &amp; secrets) here:
              <form className="stack" onSubmit={(e) => {
                e.preventDefault();
                const body: Record<string, string> = {};
                if (appId.trim()) body.app_id = appId.trim();
                if (tenantId.trim()) body.tenant_id = tenantId.trim();
                if (secret.trim()) body.app_password = secret.trim();
                if (Object.keys(body).length) save.mutate(body);
              }}>
                <label htmlFor={`${id}-app`}>Microsoft App ID{d.app_id && " (saved: paste another to replace it)"}</label>
                <input id={`${id}-app`} autoComplete="off" placeholder="00000000-0000-0000-0000-000000000000" value={appId}
                  onChange={(e) => setAppId(e.target.value)} />
                <label htmlFor={`${id}-tenant`}>Tenant ID{d.tenant_id && " (saved)"}</label>
                <input id={`${id}-tenant`} autoComplete="off" placeholder="00000000-0000-0000-0000-000000000000" value={tenantId}
                  onChange={(e) => setTenantId(e.target.value)} />
                <label htmlFor={`${id}-secret`}>Client secret{d.secret_set && " (saved: paste a new one to replace it)"}</label>
                <input id={`${id}-secret`} type="password" autoComplete="off" value={secret}
                  onChange={(e) => setSecret(e.target.value)} />
                <button type="submit" disabled={save.isPending || !filled}>Save</button>
              </form>
            </li>
            <li>
              Download the Teams app and upload it in Teams (<b>Apps › Manage your apps › Upload an app</b>), or ask your
              Teams admin to.{" "}
              <button type="button" className="small" disabled={!d.app_id} data-testid={`${id}-package`}
                onClick={() => {
                  setDownloadError(null);
                  apiDownload(`${path}/package`, "teams-app.zip").catch((e: Error) => setDownloadError(e.message));
                }}>
                Download the Teams app
              </button>
            </li>
          </ol>
          <label className="row gap">
            <input type="checkbox" checked={d.enabled} disabled={save.isPending} data-testid={`${id}-enabled`}
              onChange={(e) => save.mutate({ enabled: e.target.checked })} />
            Answer messages from Teams
          </label>
          <label className="row gap">
            <input type="checkbox" checked={d.approvals ?? true} disabled={save.isPending} data-testid={`${id}-approvals`}
              onChange={(e) => save.mutate({ approvals: e.target.checked })} />
            Approvals can be decided in Teams (as the member with the same e-mail address)
          </label>
          <div>
            <button type="button" className="small danger" disabled={remove.isPending} data-testid={`${id}-remove`}
              onClick={() => void (async () => {
                if (await confirmDialog({ title: "Remove Teams?", body: "Its client secret is deleted and Teams messages are no longer answered here. Remove the app in Teams and the Azure Bot too.", confirm: "Remove", danger: true })) remove.mutate();
              })()}>
              Remove Teams
            </button>
          </div>
        </div>
      )}
    </details>
  );
}
