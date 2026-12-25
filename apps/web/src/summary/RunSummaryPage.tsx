/** A run's summary (HELP-7): what it was given, its result, the steps it took in words and its approvals, laid out
 * to read and to print. Nothing of the workflow beyond its steps' names; fields its sender hid are not here. */
import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import { AuthGate } from "../app/AuthGate";
import type { RunSummaryOut } from "../api/generated";
import { ResultView } from "../apps/ResultView";
import { rich, setPageLocale, useT } from "../i18n";
import { formatDate, formatDateTime } from "../i18n/format";
import { exact } from "../ui/time";
import { gone, loadPublic, OUTCOME, shown, STATUS, SummaryError, tokenFromPath } from "./summary";

export function RunSummaryPage() {
  const t = useT();
  const token = tokenFromPath(location.pathname);
  const [state, setState] = useState<RunSummaryOut | "sign-in" | "loading" | SummaryError>("loading");
  useEffect(() => {
    if (!token) { setState(new SummaryError(404, gone())); return; }
    // the organisation's language, or the reader's (HELP-12); a member's own choice wins once signed in
    loadPublic(token).then(async (s) => { if (s !== "sign-in") await setPageLocale(s.locale); setState(s); },
      (e: unknown) => setState(e instanceof SummaryError ? e : new SummaryError(0, String(e))));
  }, [token]);
  if (state === "loading") return <p className="share-loading" role="status">{t("common.loading")}</p>;
  if (state instanceof SummaryError) return <p className="share-gone" role="alert" data-testid="summary-gone">{state.message}</p>;
  if (state === "sign-in") {
    return <AuthGate><MemberSummary token={token} /></AuthGate>;
  }
  return <Summary s={state} />;
}

/** A link for the organisation, read signed in. */
function MemberSummary({ token }: { token: string }) {
  const t = useT();
  const [s, setS] = useState<RunSummaryOut | Error | null>(null);
  useEffect(() => {
    apiFetch<RunSummaryOut>(`/me/run-summaries/${encodeURIComponent(token)}`).then(setS, (e: unknown) =>
      setS(new Error((e as { status?: number }).status === 404 ? gone() : t("common.somethingWrong"))));
  }, [token, t]);
  if (s === null) return <p className="share-loading" role="status">{t("common.loading")}</p>;
  if (s instanceof Error) return <p className="share-gone" role="alert" data-testid="summary-gone">{s.message}</p>;
  return <Summary s={s} />;
}

export function Summary({ s }: { s: RunSummaryOut }) {
  const t = useT();
  useEffect(() => { document.title = t("summary.docTitle", { title: s.title }); }, [s.title, t]);
  const approvals = s.approvals ?? [];
  const steps = s.steps ?? [];
  return (
    <main className="run-summary" data-testid="run-summary">
      <header className="run-summary-head">
        <h1>{s.title}</h1>
        <p>
          {rich("summary.started", { status: <b>{STATUS[s.status] ? t(STATUS[s.status]) : s.status}</b>,
            when: <span title={exact(s.started_at)}>{formatDateTime(s.started_at)}</span> })}
          {s.ended_at && t("summary.ended", { when: formatDateTime(s.ended_at) })}
        </p>
        <p className="muted small" data-testid="summary-ai-notice">{s.ai_notice}</p>
        <button type="button" className="run-summary-print" onClick={() => window.print()}>{t("summary.print")}</button>
      </header>
      {s.error && <p className="error-text" role="status">{s.error}</p>}
      {s.input.length > 0 && (
        <section aria-label={t("summary.givenLabel")}>
          <h2>{t("summary.given")}</h2>
          <dl className="run-summary-fields">
            {s.input.map((f) => <div key={f.field}><dt>{f.label}</dt><dd>{shown(f.value)}</dd></div>)}
          </dl>
        </section>
      )}
      <section aria-label={t("summary.resultLabel")}>
        <h2>{t("common.result")}</h2>
        {s.result.length > 0 ? <ResultView items={s.result} />
          : <p className="muted">{s.status === "success" ? t("summary.noResult") : t("summary.noResultYet")}</p>}
      </section>
      {approvals.length > 0 && (
        <section aria-label={t("summary.approvalsLabel")}>
          <h2>{t("summary.approvals")}</h2>
          <ul className="run-summary-list">
            {approvals.map((a, i) => (
              <li key={i}>
                <b>{a.step}</b>: {OUTCOME[a.outcome] ? t(OUTCOME[a.outcome]) : a.outcome}
                {a.decided_by && t("summary.decidedBy", { who: a.decided_by })}
                {a.decided_at && <span className="muted"> · {formatDateTime(a.decided_at)}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {steps.length > 0 && (
        <section aria-label={t("summary.didLabel")}>
          <h2>{t("summary.did")}</h2>
          <ol className="run-summary-list">{steps.map((st) => <li key={st.step}>{st.text.replace(/^Step \d+: /, "")}</li>)}</ol>
        </section>
      )}
      <footer className="muted small">
        {s.hidden > 0 && t("summary.hidden", { n: s.hidden })}
        {t("summary.until", { date: formatDate(s.expires_at) })}
      </footer>
    </main>
  );
}
