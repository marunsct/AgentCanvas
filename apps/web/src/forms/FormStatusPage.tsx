/** How a sent form is going (/f/status#<token>, LAST-H): the visitor's own page, no sign-in, none of the app around it.
 * It says waiting, done, not accepted or stopped, and once done the answer the form's builder shows; the server sends
 * nothing else. While it waits it asks again by itself, as long as someone is looking. */
import { useCallback, useEffect, useState } from "react";
import { ResultView } from "../apps/ResultView";
import { msg, setPageLocale, useT } from "../i18n";
import { formatDate } from "../i18n/format";
import { FormError, type FormStatus, readStatus, statusToken } from "./form";

const EVERY_MS = 30_000;
const SAYS: Record<FormStatus["state"], { title: string; text: string }> = {
  waiting: { title: msg("form.status.waiting"), text: msg("form.status.waitingText") },
  done: { title: msg("form.status.done"), text: msg("form.status.doneText") },
  declined: { title: msg("form.status.declined"), text: msg("form.status.declinedText") },
  stopped: { title: msg("form.status.stopped"), text: msg("form.status.stoppedText") },
};

export function FormStatusPage() {
  const t = useT();
  const [token] = useState(() => statusToken());
  const [found, setFound] = useState<FormStatus | null>(null);
  const [error, setError] = useState<FormError | null>(null);
  const load = useCallback(async () => {
    try {
      const s = await readStatus(token);
      await setPageLocale(s.locale ?? "en");
      setFound(s);
      setError(null);
    } catch (e) {
      setError(e instanceof FormError ? e : new FormError(0, t("common.somethingWrong")));
    }
  }, [token, t]);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- once: `load` changes with the page's language
  useEffect(() => { void load(); }, [token]);
  const waiting = found?.state === "waiting" && error?.status !== 404;
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => { if (document.visibilityState === "visible") void load(); }, EVERY_MS);
    return () => clearInterval(timer);
  }, [waiting, load]);
  useEffect(() => { if (found?.title) document.title = found.title; }, [found?.title]);
  if (error && (!found || error.status === 404)) {
    return (
      <main className="form-page">
        <div className="share-gone" role="alert"><h1>{t("form.status.title")}</h1><p>{error.message}</p></div>
      </main>
    );
  }
  if (!found) return <main className="form-page"><p className="share-loading" role="status">{t("common.loading")}</p></main>;
  const says = SAYS[found.state];
  const day = (at: string) => formatDate(at, { dateStyle: "long" });
  return (
    <main className="form-page">
      <h1>{found.title}</h1>
      <div className="form-done" role="status" data-testid="form-status" data-state={found.state}>
        <b>{t(says.title)}</b>
        <p>{t(says.text)}</p>
      </div>
      {found.answer.length > 0 && (
        <>
          <ResultView items={found.answer.map((a, i) => ({ ...a, field: String(i) }))} />
          <p className="small muted">{t("app.madeByAi")}</p>
        </>
      )}
      <p className="small muted">{t("form.status.dates", { sent: day(found.sent_at), until: day(found.until) })}</p>
      {error && <p className="error-text small" role="alert">{error.message}</p>}
      {waiting && <button type="button" className="small" onClick={() => void load()}>{t("form.status.again")}</button>}
    </main>
  );
}
