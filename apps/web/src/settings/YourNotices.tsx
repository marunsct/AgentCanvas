/** Who hears that something waits in the Inbox (N5), for the person: Settings › You › My notices, and the Inbox's
 * offer when nobody would be told. Anyone may ask for their own e-mail; the organisation's channels are an admin's. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { InboxNotices } from "../api/generated";
import { msg, useT } from "../i18n";
import { toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";

export const CHANNEL: Record<string, string> = {
  email: msg("notify.channel.email"), slack: msg("notify.channel.slack"), teams: msg("notify.channel.teams"), webhook: msg("notify.channel.webhook"),
};
const KEY = ["inbox-notices"];
const useNotices = () => useQuery({ queryKey: KEY, queryFn: () => apiFetch<InboxNotices>("/inbox/notices") });

function useAsk() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (on: boolean) => apiFetch("/me/preferences", { method: "PUT", json: { approval_email: on } }),
    onSuccess: (_, on) => qc.setQueryData<InboxNotices>(KEY, (d) => d && { ...d, mine: on }),
  });
}

export function YourNotices() {
  const t = useT();
  const q = useNotices();
  const ask = useAsk();
  const d = q.data;
  return (
    <section className="settings-card" aria-label={t("notify.mine.title")}>
      <h2>{t("notify.mine.title")}</h2>
      <p className="muted small">{t("notify.mine.intro")}</p>
      <QueryStatus q={q} what={t("notify.mine.what")} />
      {d && (
        <>
          <label className="row">
            <input type="checkbox" checked={d.mine} disabled={ask.isPending || (!d.mine && (!d.mail || !d.address))} onChange={(e) => ask.mutate(e.target.checked)} />
            {t("notify.mine.ask")}
          </label>
          <p className="muted small" data-testid="your-notices-why">
            {!d.mail ? t("notify.mine.noMail") : !d.address ? t("notify.mine.noAddress") : t("notify.mine.address", { address: d.address })}
          </p>
          <p className="muted small" data-testid="your-notices-org">
            {d.organisation.length > 0
              ? t("notify.mine.org", { channels: d.organisation.map((c) => t(CHANNEL[c] ?? c)).join(", ") })
              : t("notify.mine.orgNone")}{" "}
            {d.may_set_organisation && <Link to="/settings/notifications">{t("notify.mine.orgSet")}</Link>}
          </p>
          {ask.error && <p className="error-text small" role="alert">{(ask.error as Error).message}</p>}
        </>
      )}
    </section>
  );
}

/** In the Inbox: shown only while nobody would be told that something waits, and this person could be. */
export function NoticeOffer() {
  const t = useT();
  const d = useNotices().data;
  const ask = useAsk();
  if (!d?.mail || !d.address || d.mine || !Array.isArray(d.organisation) || d.organisation.length > 0) return null;
  return (
    <p className="callout small" data-testid="notice-offer">
      {t("notify.offer.text")}{" "}
      <button type="button" className="small" disabled={ask.isPending}
        onClick={() => ask.mutate(true, { onSuccess: () => toast(t("notify.offer.done")) })}>{t("notify.offer.button")}</button>
      {ask.error && <span className="error-text" role="alert"> {(ask.error as Error).message}</span>}
    </p>
  );
}
