/** The page an Approve or Deny link opens (F-9). Opening it decides nothing: it shows what the link is for, and only
 * the button decides, so a mail scanner or a link preview cannot approve. A link posted to a channel (Slack, a
 * webhook), or one the organisation does not let decide by itself, leads to the item in the Inbox, behind sign-in. */
import { useEffect, useState } from "react";
import { decideByLink, inspectLink, itemOf, type LinkInfo, tokenFromHash } from "./approvalLink";
import { msg, rich, setPageLocale, t as say, useT } from "../i18n";
import { exact } from "../ui/time";

const VERB = { approve: msg("approve.approve"), deny: msg("approve.deny") } as Record<string, string>;
const GONE: Record<string, string> = {
  decided: msg("approve.gone.decided"),
  expired: msg("approve.gone.expired"),
  cancelled: msg("approve.gone.cancelled"),
};

export function ApprovalLinkPage() {
  const t = useT();
  const [token] = useState(() => tokenFromHash());
  const [info, setInfo] = useState<LinkInfo | null>(null);
  const [error, setError] = useState<string | null>(token ? null : t("approve.noToken"));
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  useEffect(() => {
    if (!token) return;
    // the organisation's language, or the reader's (HELP-12)
    inspectLink(token).then(async (i) => { await setPageLocale(i.locale); setInfo(i); }, (e: Error) => setError(e instanceof TypeError ? say("common.unreachable") : e.message));
  }, [token]);
  const item = info?.interrupt_id ?? itemOf(token);
  const inbox = item ? `/inbox?item=${encodeURIComponent(item)}` : "/inbox";
  const decide = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await decideByLink(token, reason.trim() || undefined);
      setDone(out.action === "approve" ? t("approve.approved") : t("approve.denied"));
    } catch (e) {
      setError(e instanceof TypeError ? t("common.unreachable") : (e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const verb = t(VERB[info?.action ?? ""] ?? msg("approve.decide"));
  return (
    <main className="approve-page" data-testid="approve-page">
      <h1>{info ? t("approve.title", { verb }) : t("approve.heading")}</h1>
      {!info && !error && <p className="muted" role="status">{t("common.loading")}</p>}
      {info?.sign_in && (
        <>
          <p data-testid="approve-sign-in">{t("approve.signIn", { why: info.why_sign_in ?? "" })}</p>
          <p><a className="button primary" href={inbox}>{t("approve.openInbox")}</a></p>
        </>
      )}
      {info && !info.sign_in && (
        <>
          <p>{rich("approve.waiting", { workflow: <b>{info.workflow_name}</b>,
            project: <span className="muted">{t("approve.project", { name: info.project_name ?? "" })}</span>, step: <b>{t("approve.step", { step: info.step ?? "" })}</b> })}</p>
          <p className="muted small">{t("approve.deciders", { who: info.deciders ?? "" })}</p>
          {done ? (
            <p className="callout" role="status" data-testid="approve-done">{done}</p>
          ) : info.status !== "pending" ? (
            <p className="callout" data-testid="approve-gone">{GONE[info.status ?? ""] ? t(GONE[info.status ?? ""]) : t("approve.gone.other", { status: info.status ?? "" })}</p>
          ) : (
            <>
              <p className="small">{rich("approve.decideAs", { who: <b>{info.recipient}</b>, until: exact(info.expires_at) })}</p>
              {info.action === "deny" && info.kind === "tool_approval" && (
                <label>{t("approve.reason")}
                  <input aria-label={t("approve.reasonLabel")} value={reason} maxLength={500} placeholder={t("approve.reasonPlaceholder")}
                    onChange={(e) => setReason(e.target.value)} />
                </label>
              )}
              <div className="row gap">
                <button type="button" className={info.action === "approve" ? "primary" : "danger-solid"} disabled={busy}
                  onClick={() => void decide()}>{busy ? t("approve.deciding") : verb}</button>
                <a href={inbox}>{t("approve.inboxInstead")}</a>
              </div>
            </>
          )}
        </>
      )}
      {error && (
        <div role="alert">
          <p className="error-text">{error}</p>
          <p><a href={inbox}>{t("approve.openTheInbox")}</a></p>
        </div>
      )}
    </main>
  );
}
