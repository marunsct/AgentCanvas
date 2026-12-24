/** Talk to a deployment from Slack (HELP-5a): set up a Slack app from the manifest this panel gives, paste the two
 * values Slack then shows (the bot token and the signing secret), and see whether it works. Neither value is ever
 * shown again. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentOut, SlackOut } from "../api/generated";
import { confirmDialog } from "../ui/dialog";
import { CopyText } from "./CopyText";

const STATUS: Record<string, string> = {
  new: "Waiting for the bot token and the signing secret",
  ready: "Ready",
  error: "Not working",
};

export function ChannelsSection({ deployment }: { deployment: DeploymentOut }) {
  const qc = useQueryClient();
  const key = ["slack-channel", deployment.id];
  const path = `/deployments/${deployment.id}/channels/slack`;
  const slack = useQuery({ queryKey: key, queryFn: () => apiFetch<SlackOut>(path) });
  const [token, setToken] = useState("");
  const [secret, setSecret] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => apiFetch<SlackOut>(path, { method: "PUT", json: body }),
    onSuccess: (out, body) => {
      qc.setQueryData(key, out);
      if ("bot_token" in body || "signing_secret" in body) {
        setToken("");
        setSecret("");
        setNote(out.status === "ready" ? "Saved: Slack accepted the token." : "Saved.");
      } else if (typeof body.enabled === "boolean") setNote(body.enabled ? "Slack is on." : "Slack is off: messages are not answered.");
      else setNote("Saved.");
    },
  });
  const remove = useMutation({
    mutationFn: () => apiFetch<void>(path, { method: "DELETE" }),
    onSuccess: () => { setNote("Removed. Remove the app in Slack too."); void qc.invalidateQueries({ queryKey: key }); },
  });
  const id = `slack-${deployment.id}`;
  const d = slack.data;
  if (slack.isPending) return <p className="muted small" role="status">Loading…</p>;
  if (!d) return <p className="error-text small" role="alert">Could not load the Slack settings: {(slack.error as Error)?.message}</p>;
  const error = (save.error ?? remove.error) as Error | null;
  return (
    <details className="connect share-box small" data-testid={`slack-section-${deployment.environment}`} open={d.connected || undefined}>
      <summary>Slack</summary>
      <p>
        People mention the bot in a channel, or write to it, and the answer comes in the thread. Approvals show
        <b> Approve</b> and <b>Deny</b> buttons for the people who may decide.
      </p>
      {error && <p className="error-text" role="alert">{error.message}</p>}
      {note && <p className="muted" role="status">{note}</p>}
      {!d.connected ? (
        <button type="button" data-testid={`${id}-start`} disabled={save.isPending} onClick={() => save.mutate({})}>
          Set up Slack
        </button>
      ) : (
        <div className="stack">
          <p data-testid={`${id}-status`}>
            <b>{STATUS[d.status ?? "new"] ?? d.status}</b>
            {d.team_name && <> · workspace {d.team_name}</>}
            {d.last_error && <span className="error-text"> · {d.last_error}</span>}
          </p>
          <ol className="stack">
            <li>
              At <a href="https://api.slack.com/apps" target="_blank" rel="noreferrer">api.slack.com/apps</a>, press
              <b> Create New App › From a manifest</b>, pick your workspace and paste this manifest:
              {d.manifest && <CopyText text={JSON.stringify(d.manifest, null, 2)} label="manifest" testId={`${id}-manifest`} />}
            </li>
            <li>
              Install the app to your workspace. Then paste its <b>Bot User OAuth Token</b> (OAuth &amp; Permissions) and
              its <b>Signing Secret</b> (Basic Information) here:
              <form className="stack" onSubmit={(e) => {
                e.preventDefault();
                const body: Record<string, string> = {};
                if (token.trim()) body.bot_token = token.trim();
                if (secret.trim()) body.signing_secret = secret.trim();
                if (Object.keys(body).length) save.mutate(body);
              }}>
                <label htmlFor={`${id}-token`}>Bot token{d.token_set && " (saved: paste a new one to replace it)"}</label>
                <input id={`${id}-token`} type="password" autoComplete="off" placeholder="xoxb-…" value={token}
                  onChange={(e) => setToken(e.target.value)} />
                <label htmlFor={`${id}-secret`}>Signing secret{d.secret_set && " (saved: paste a new one to replace it)"}</label>
                <input id={`${id}-secret`} type="password" autoComplete="off" value={secret}
                  onChange={(e) => setSecret(e.target.value)} />
                <button type="submit" disabled={save.isPending || (!token.trim() && !secret.trim())}>Save</button>
              </form>
            </li>
            <li>
              In Slack, open <b>Event Subscriptions</b> and press <b>Retry</b> next to the request URL. The two addresses,
              should you need them:
              {d.events_url && <CopyText text={d.events_url} label="events address" testId={`${id}-events`} />}
              {d.interactions_url && <CopyText text={d.interactions_url} label="interactivity address" />}
            </li>
            <li>Invite the bot to a channel (<code>/invite @your-bot</code>) and mention it.</li>
          </ol>
          <label className="row gap">
            <input type="checkbox" checked={d.enabled} disabled={save.isPending} data-testid={`${id}-enabled`}
              onChange={(e) => save.mutate({ enabled: e.target.checked })} />
            Answer messages from Slack
          </label>
          <label className="row gap">
            <input type="checkbox" checked={d.approvals ?? true} disabled={save.isPending} data-testid={`${id}-approvals`}
              onChange={(e) => save.mutate({ approvals: e.target.checked })} />
            Approvals can be decided in Slack (as the member with the same e-mail address)
          </label>
          <div>
            <button type="button" className="small danger" disabled={remove.isPending} data-testid={`${id}-remove`}
              onClick={() => void (async () => {
                if (await confirmDialog({ title: "Remove Slack?", body: "Its token and secret are deleted and Slack's messages are no longer answered here. Remove the app in Slack too.", confirm: "Remove", danger: true })) remove.mutate();
              })()}>
              Remove Slack
            </button>
          </div>
        </div>
      )}
    </details>
  );
}
