/** Talk to a deployment from Slack (HELP-5a): set up a Slack app from the manifest this panel gives, paste the two
 * values Slack then shows (the bot token and the signing secret), and see whether it works. Neither value is ever
 * shown again. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentOut, SlackOut } from "../api/generated";
import { msg, rich, useT } from "../i18n";
import { confirmDialog } from "../ui/dialog";
import { CopyText } from "./CopyText";
import { useStaysOpen } from "./useStaysOpen";
import { latestError } from "../settings/latest";

const STATUS: Record<string, string> = {
  new: msg("channels.status.new"),
  ready: msg("channels.status.ready"),
  error: msg("channels.status.error"),
};
/** What Slack's own pages call these things: English in every language. */
const SLACK = {
  create: "Create New App › From a manifest", token: "Bot User OAuth Token", tokenPage: "OAuth & Permissions",
  secret: "Signing Secret", secretPage: "Basic Information", events: "Event Subscriptions", retry: "Retry",
  invite: "/invite @your-bot",
};

export function ChannelsSection({ deployment }: { deployment: DeploymentOut }) {
  const t = useT();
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
        setNote(out.status === "ready" ? t("channels.savedReady") : t("channels.saved"));
      } else if (typeof body.enabled === "boolean") setNote(body.enabled ? t("channels.on") : t("channels.off"));
      else setNote(t("channels.saved"));
    },
  });
  const remove = useMutation({
    mutationFn: () => apiFetch<void>(path, { method: "DELETE" }),
    onSuccess: () => { setNote(t("channels.removed")); void qc.invalidateQueries({ queryKey: key }); },
  });
  const id = `slack-${deployment.id}`;
  const d = slack.data;
  const open = useStaysOpen(!!d?.connected);
  if (slack.isPending) return <p className="muted small" role="status">{t("common.loading")}</p>;
  if (!d) return <p className="error-text small" role="alert">{t("channels.loadFailed", { why: (slack.error as Error)?.message ?? "" })}</p>;
  const status = d.status ?? "new";
  const error = latestError(save, remove);
  return (
    <details className="connect share-box small" data-section="slack" data-testid={`slack-section-${deployment.environment}`} open={open}>
      {/* i18n-ignore: a product name */}
      <summary>Slack</summary>
      <p>
        {rich("channels.intro", { approve: <b>{t("channels.approve")}</b>, deny: <b>{t("channels.deny")}</b> })}
      </p>
      {error && <p className="error-text" role="alert">{error.message}</p>}
      {note && <p className="muted" role="status">{note}</p>}
      {!d.connected ? (
        <button type="button" data-testid={`${id}-start`} disabled={save.isPending} onClick={() => save.mutate({})}>
          {t("channels.setUp")}
        </button>
      ) : (
        <div className="stack">
          <p data-testid={`${id}-status`}>
            <b>{t(STATUS[status] ?? status)}</b>
            {d.team_name && <> · {t("channels.workspace", { name: d.team_name })}</>}
            {d.last_error && <span className="error-text"> · {d.last_error}</span>}
          </p>
          <ol className="stack">
            <li>
              {rich("channels.step.create", {
                // i18n-ignore: an address
                link: <a href="https://api.slack.com/apps" target="_blank" rel="noreferrer">api.slack.com/apps</a>,
                create: <b>{SLACK.create}</b>,
              })}
              {d.manifest && <CopyText text={JSON.stringify(d.manifest, null, 2)} label={t("channels.manifest")} testId={`${id}-manifest`} />}
            </li>
            <li>
              {rich("channels.step.paste", {
                token: <b>{SLACK.token}</b>, tokenPage: SLACK.tokenPage, secret: <b>{SLACK.secret}</b>, secretPage: SLACK.secretPage,
              })}
              <form className="stack" onSubmit={(e) => {
                e.preventDefault();
                const body: Record<string, string> = {};
                if (token.trim()) body.bot_token = token.trim();
                if (secret.trim()) body.signing_secret = secret.trim();
                if (Object.keys(body).length) save.mutate(body);
              }}>
                <label htmlFor={`${id}-token`}>{d.token_set ? t("channels.tokenSaved") : t("channels.token")}</label>
                <input id={`${id}-token`} type="password" autoComplete="off" value={token}
                  placeholder="xoxb-…" // i18n-ignore: how a token begins
                  onChange={(e) => setToken(e.target.value)} />
                <label htmlFor={`${id}-secret`}>{d.secret_set ? t("channels.secretSaved") : t("channels.secret")}</label>
                <input id={`${id}-secret`} type="password" autoComplete="off" value={secret}
                  onChange={(e) => setSecret(e.target.value)} />
                <button type="submit" disabled={save.isPending || (!token.trim() && !secret.trim())}>{t("common.save")}</button>
              </form>
            </li>
            <li>
              {rich("channels.step.events", { events: <b>{SLACK.events}</b>, retry: <b>{SLACK.retry}</b> })}
              {d.events_url && <CopyText text={d.events_url} label={t("channels.eventsAddress")} testId={`${id}-events`} />}
              {d.interactions_url && <CopyText text={d.interactions_url} label={t("channels.interactivityAddress")} />}
            </li>
            <li>{rich("channels.step.invite", { command: <code>{SLACK.invite}</code> })}</li>
          </ol>
          <label className="row gap">
            <input type="checkbox" checked={d.enabled} disabled={save.isPending} data-testid={`${id}-enabled`}
              onChange={(e) => save.mutate({ enabled: e.target.checked })} />
            {t("channels.answer")}
          </label>
          <label className="row gap">
            <input type="checkbox" checked={d.approvals ?? true} disabled={save.isPending} data-testid={`${id}-approvals`}
              onChange={(e) => save.mutate({ approvals: e.target.checked })} />
            {t("channels.approvals")}
          </label>
          <div>
            <button type="button" className="small danger" disabled={remove.isPending} data-testid={`${id}-remove`}
              onClick={() => void (async () => {
                if (await confirmDialog({ title: t("channels.removeTitle"), body: t("channels.removeBody"), confirm: t("common.remove"), danger: true })) remove.mutate();
              })()}>
              {t("channels.remove")}
            </button>
          </div>
        </div>
      )}
    </details>
  );
}
