/** Settings › Organisation › Notifications (E-6): who is told that an approval or a question waits. E-mail goes
 * through the server's mail server to the people who may decide; a Slack incoming webhook, a Teams workflow webhook and
 * a signed webhook of the organisation's own get every item. The addresses of Slack and Teams and the signing secret
 * are never shown again. Admins only; a person's own e-mail is Settings › You › My notices (YourNotices.tsx). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { NotificationsOut, NotificationsSaved, TestResult } from "../api/generated";
import { msg, rich, useT } from "../i18n";
import { toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import { CHANNEL } from "./YourNotices";

const EXAMPLE = {
  email: "approvals@example.com", slack: "https://hooks.slack.com/services/…", teams: "https://….logic.azure.com/workflows/…",
  webhook: "https://example.com/approvals",
};

const CODE = {
  host: "AGENTCANVAS_SMTP_HOST", from: "AGENTCANVAS_SMTP_FROM", signature: "X-AgentCanvas-Signature: sha256=…",
  signed: "<X-AgentCanvas-Timestamp>.<body>", actions: "actions",
};

/** What approval links do when none decides by itself. */
const LINKS = { open: msg("notify.actions.open"), off: msg("notify.actions.off") };

export function NotificationSettings() {
  const t = useT();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["org-notifications"], queryFn: () => apiFetch<NotificationsOut>("/org/notifications") });
  const [email, setEmail] = useState(false);
  const [to, setTo] = useState("");
  const [slack, setSlack] = useState("");
  const [teams, setTeams] = useState("");
  const [hook, setHook] = useState("");
  const [digest, setDigest] = useState(false);
  const [actions, setActions] = useState(false);
  const [secret, setSecret] = useState<string | null>(null);
  const [tested, setTested] = useState<TestResult[] | null>(null);
  useEffect(() => {
    if (!q.data) return;
    setEmail(q.data.email.enabled);
    setTo(q.data.email.to.join(", "));
    setHook(q.data.webhook_url ?? "");
    setDigest(Boolean(q.data.digest));
    setActions(Boolean(q.data.actions));
  }, [q.data]);
  const save = useMutation({
    mutationFn: (json: Record<string, unknown>) => apiFetch<NotificationsSaved>("/org/notifications", { method: "PUT", json }),
    onSuccess: (out) => {
      qc.setQueryData(["org-notifications"], out);
      setSlack("");
      setTeams("");
      void qc.invalidateQueries({ queryKey: ["inbox-notices"] });
      if (out.webhook_secret) setSecret(out.webhook_secret);
      toast(t("notify.saved"));
    },
  });
  const test = useMutation({
    mutationFn: () => apiFetch<TestResult[]>("/org/notifications/test", { method: "POST" }),
    onSuccess: setTested,
  });
  if (!q.data) return <section className="settings-card"><h2>{t("notify.title")}</h2><QueryStatus q={q} what={t("notify.what")} /></section>;
  const d = q.data;
  const links = d.approval_links ?? "decide"; // what the server and the organisation's limits let a link do
  const addresses = to.split(/[\s,;]+/).filter(Boolean);
  const changed: Record<string, unknown> = {
    ...(email !== d.email.enabled ? { email } : {}),
    ...(addresses.join(",") !== d.email.to.join(",") ? { email_to: addresses } : {}),
    ...(slack.trim() ? { slack_url: slack.trim() } : {}),
    ...(teams.trim() ? { teams_url: teams.trim() } : {}),
    ...(hook.trim() !== (d.webhook_url ?? "") ? { webhook_url: hook.trim() || null } : {}),
    ...(digest !== Boolean(d.digest) ? { digest } : {}),
    ...(actions !== Boolean(d.actions) ? { actions } : {}),
  };
  return (
    <section className="settings-card" aria-label={t("notify.title")}>
      <h2>{t("notify.title")}</h2>
      <p className="muted small">{t("notify.intro")}</p>

      <h3>{t("notify.channel.email")}</h3>
      {d.email.available ? (
        <>
          <label className="row"><input type="checkbox" checked={email} onChange={(e) => setEmail(e.target.checked)} aria-label={t("notify.email.label")} />
            {t("notify.email.on")}</label>
          <label>{t("notify.email.to")}
            <input aria-label={t("notify.email.toLabel")} value={to} placeholder={EXAMPLE.email} disabled={!email}
              onChange={(e) => setTo(e.target.value)} />
          </label>
        </>
      ) : (
        <p className="muted small" data-testid="no-smtp">{rich("notify.email.none", { host: <code>{CODE.host}</code>, from: <code>{CODE.from}</code> })}</p>
      )}

      <h3>{t("notify.channel.slack")}</h3>
      <p className="muted small">{d.slack ? t("notify.slack.set") : t("notify.slack.none")}</p>
      <div className="row gap">
        <input aria-label={t("notify.slack.label")} type="password" autoComplete="off" value={slack}
          placeholder={EXAMPLE.slack} onChange={(e) => setSlack(e.target.value)} />
        {d.slack && <button type="button" className="link small" disabled={save.isPending} aria-label={t("notify.slack.remove")}
          onClick={() => save.mutate({ slack_url: null })}>{t("common.remove")}</button>}
      </div>

      <h3>{t("notify.channel.teams")}</h3>
      <p className="muted small">{d.teams ? t("notify.teams.set") : t("notify.teams.none")}</p>
      <div className="row gap">
        <input aria-label={t("notify.teams.label")} type="password" autoComplete="off" value={teams}
          placeholder={EXAMPLE.teams} onChange={(e) => setTeams(e.target.value)} />
        {d.teams && <button type="button" className="link small" disabled={save.isPending} aria-label={t("notify.teams.remove")}
          onClick={() => save.mutate({ teams_url: null })}>{t("common.remove")}</button>}
      </div>

      <h3>{t("notify.channel.webhook")}</h3>
      <p className="muted small">
        {rich("notify.webhook.how", { header: <code>{CODE.signature}</code>, signed: <code>{CODE.signed}</code> })}{" "}
        {d.webhook_secret_set ? t("notify.webhook.secretSet") : t("notify.webhook.secretNone")}
      </p>
      <input aria-label={t("notify.webhook.label")} value={hook} placeholder={EXAMPLE.webhook} onChange={(e) => setHook(e.target.value)} />
      {secret && (
        <div className="callout" role="status" aria-label={t("notify.webhook.secretLabel")}>
          <p>{rich("notify.webhook.copyNow", { copy: <strong>{t("notify.webhook.copyStrong")}</strong> })}</p>
          <div className="row gap">
            <code className="mono" data-testid="webhook-secret">{secret}</code>
            <button type="button" onClick={() => void navigator.clipboard?.writeText(secret).then(() => toast(t("result.copied")))}>{t("common.copy")}</button>
            <button type="button" className="link small" onClick={() => setSecret(null)}>{t("notify.webhook.done")}</button>
          </div>
        </div>
      )}

      <h3>{t("notify.actions.title")}</h3>
      <label className="row"><input type="checkbox" checked={actions} onChange={(e) => setActions(e.target.checked)} aria-label={t("notify.actions.label")} />
        {t("notify.actions.on")}</label>
      <p className="muted small" data-testid="approval-links">{links === "decide" ? rich("notify.actions.decide", { setting: <b>{t("limits.approvalLinks")}</b> })
        : t(LINKS[links])}</p>
      {links !== "off" && <p className="muted small">{rich("notify.actions.how", { actions: <code>{CODE.actions}</code> })}</p>}

      <h3>{t("notify.digest.title")}</h3>
      <label className="row"><input type="checkbox" checked={digest} onChange={(e) => setDigest(e.target.checked)} aria-label={t("notify.digest.label")} />
        {t("notify.digest.on")}</label>
      <p className="muted small">{t("notify.digest.how")}</p>

      <div className="row gap">
        <button type="button" className="primary" disabled={save.isPending || !Object.keys(changed).length}
          onClick={() => save.mutate(changed)}>{t("common.save")}</button>
        <button type="button" disabled={test.isPending || !((d.email.enabled && d.email.available) || d.slack || d.teams || d.webhook_url)}
          onClick={() => test.mutate()}>{t("notify.test")}</button>
      </div>
      {save.error && <p className="error-text small" role="alert">{(save.error as Error).message}</p>}
      {tested && (
        <ul className="small" aria-label={t("notify.testResults")}>
          {tested.map((r) => <li key={r.channel}>{r.ok ? t("notify.testSent", { channel: t(CHANNEL[r.channel] ?? r.channel) })
            : t("notify.testFailed", { channel: t(CHANNEL[r.channel] ?? r.channel), error: r.error ?? "" })}</li>)}
        </ul>
      )}
    </section>
  );
}
