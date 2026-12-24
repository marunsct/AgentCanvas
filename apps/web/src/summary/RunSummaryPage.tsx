/** A run's summary (HELP-7): what it was given, its result, the steps it took in words and its approvals, laid out
 * to read and to print. Nothing of the workflow beyond its steps' names; fields its sender hid are not here. */
import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import { AuthGate } from "../app/AuthGate";
import type { RunSummaryOut } from "../api/generated";
import { ResultView } from "../apps/ResultView";
import { exact } from "../ui/time";
import { GONE, loadPublic, OUTCOME, shown, STATUS, SummaryError, tokenFromPath } from "./summary";

export function RunSummaryPage() {
  const token = tokenFromPath(location.pathname);
  const [state, setState] = useState<RunSummaryOut | "sign-in" | "loading" | SummaryError>("loading");
  useEffect(() => {
    if (!token) { setState(new SummaryError(404, GONE)); return; }
    loadPublic(token).then(setState, (e: unknown) => setState(e instanceof SummaryError ? e : new SummaryError(0, String(e))));
  }, [token]);
  if (state === "loading") return <p className="share-loading" role="status">Loading…</p>;
  if (state instanceof SummaryError) return <p className="share-gone" role="alert" data-testid="summary-gone">{state.message}</p>;
  if (state === "sign-in") {
    return <AuthGate><MemberSummary token={token} /></AuthGate>;
  }
  return <Summary s={state} />;
}

/** A link for the organisation, read signed in. */
function MemberSummary({ token }: { token: string }) {
  const [s, setS] = useState<RunSummaryOut | Error | null>(null);
  useEffect(() => {
    apiFetch<RunSummaryOut>(`/me/run-summaries/${encodeURIComponent(token)}`).then(setS, (e: unknown) =>
      setS(new Error((e as { status?: number }).status === 404 ? GONE : "Something went wrong. Please try again.")));
  }, [token]);
  if (s === null) return <p className="share-loading" role="status">Loading…</p>;
  if (s instanceof Error) return <p className="share-gone" role="alert" data-testid="summary-gone">{s.message}</p>;
  return <Summary s={s} />;
}

export function Summary({ s }: { s: RunSummaryOut }) {
  useEffect(() => { document.title = `${s.title}: run summary`; }, [s.title]);
  const approvals = s.approvals ?? [];
  const steps = s.steps ?? [];
  return (
    <main className="run-summary" data-testid="run-summary">
      <header className="run-summary-head">
        <h1>{s.title}</h1>
        <p>
          <b>{STATUS[s.status] ?? s.status}</b> · started <span title={exact(s.started_at)}>{new Date(s.started_at).toLocaleString()}</span>
          {s.ended_at && <> · ended {new Date(s.ended_at).toLocaleString()}</>}
        </p>
        <p className="muted small" data-testid="summary-ai-notice">{s.ai_notice}</p>
        <button type="button" className="run-summary-print" onClick={() => window.print()}>Print</button>
      </header>
      {s.error && <p className="error-text" role="status">{s.error}</p>}
      {s.input.length > 0 && (
        <section aria-label="what it was given">
          <h2>What it was given</h2>
          <dl className="run-summary-fields">
            {s.input.map((f) => <div key={f.field}><dt>{f.label}</dt><dd>{shown(f.value)}</dd></div>)}
          </dl>
        </section>
      )}
      <section aria-label="result">
        <h2>Result</h2>
        {s.result.length > 0 ? <ResultView items={s.result} />
          : <p className="muted">{s.status === "success" ? "This run gave no result to show." : "No result yet."}</p>}
      </section>
      {approvals.length > 0 && (
        <section aria-label="approvals">
          <h2>Approvals</h2>
          <ul className="run-summary-list">
            {approvals.map((a, i) => (
              <li key={i}>
                <b>{a.step}</b>: {OUTCOME[a.outcome] ?? a.outcome}
                {a.decided_by && <> by {a.decided_by}</>}
                {a.decided_at && <span className="muted"> · {new Date(a.decided_at).toLocaleString()}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {steps.length > 0 && (
        <section aria-label="what it did">
          <h2>What it did</h2>
          <ol className="run-summary-list">{steps.map((st) => <li key={st.step}>{st.text.replace(/^Step \d+: /, "")}</li>)}</ol>
        </section>
      )}
      <footer className="muted small">
        {s.hidden > 0 && <>{s.hidden} {s.hidden === 1 ? "field is" : "fields are"} left out of this summary. </>}
        This link works until {new Date(s.expires_at).toLocaleDateString()}.
      </footer>
    </main>
  );
}
