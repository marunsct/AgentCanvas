/** A form trigger's public page (/f/<token>, HELP-4): no sign-in, none of the app around it. It asks for the fields
 * the builder chose with the same input form the Run tab uses (run/InputForm.tsx), files below it, and says thank
 * you once sent. A field people do not see catches robots. */
import { useEffect, useMemo, useState } from "react";
import { setPageLocale, useT } from "../i18n";
import { formatDate } from "../i18n/format";
import { CopyText } from "../release/CopyText";
import { useInputDrafts, useInputForm } from "../run/InputForm";
import { asWorkflow, fileFields, fileValue, type FormInfo, type FormSent, friendly, loadForm, sendForm, statusPath, tokenFromPath } from "./form";

export function FormPage() {
  const t = useT();
  const token = tokenFromPath(location.pathname);
  const [info, setInfo] = useState<FormInfo | null>(null);
  const [gone, setGone] = useState<string | null>(token ? null : friendly(404));
  useEffect(() => {
    if (!token) return;
    // the organisation's language, or the visitor's (HELP-12), before the form shows
    loadForm(token).then(async (i) => { await setPageLocale(i.locale); setInfo(i); }, (e: Error) => setGone(e.message));
  }, [token]);
  useEffect(() => { if (info?.title) document.title = info.title; }, [info?.title]);
  if (gone) return <main className="form-page"><div className="share-gone" role="alert"><h1>{t("form.unavailable")}</h1><p>{gone}</p></div></main>;
  if (!info || !token) return <main className="form-page"><p className="share-loading" role="status">{t("common.loading")}</p></main>;
  return <FormView token={token} info={info} />;
}

function FormView({ token, info }: { token: string; info: FormInfo }) {
  const t = useT();
  const wf = useMemo(() => asWorkflow(token, info), [token, info]);
  const form = useInputForm(wf, { json: false, id: "form", label: "form", empty: <></> });
  const files = fileFields(info);
  const [picked, setPicked] = useState<Record<string, File[]>>({});
  const [website, setWebsite] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<FormSent | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (form.input === null || form.problem) { setError(form.problem ?? t("form.fixFields")); return; }
    setSending(true);
    setError(null);
    try {
      const values: Record<string, unknown> = { ...form.input };
      for (const f of files) {
        const chosen = picked[f.name] ?? [];
        if (!chosen.length) continue;
        const sent = await Promise.all(chosen.map(fileValue));
        values[f.name] = f.multiple ? sent : sent[0];
      }
      setDone(await sendForm(token, values, website));
      useInputDrafts.getState().replace(wf.id, {}); // sent: what was typed is not kept in the tab (a shared computer)
    } catch (err) {
      setError(err instanceof TypeError ? t("common.unreachable") : (err as Error).message);
    } finally {
      setSending(false);
    }
  };
  if (done) {
    return (
      <main className="form-page">
        <h1>{info.title}</h1>
        <p className="form-done" role="status" data-testid="form-done">{done.message}</p>
        {done.status_token && <StatusLink token={done.status_token} until={done.status_until} />}
      </main>
    );
  }
  return (
    <main className="form-page">
      <h1>{info.title}</h1>
      {info.description && <p className="form-description" dir="auto">{info.description}</p>}
      <form onSubmit={(e) => void submit(e)} aria-label={info.title}>
        {form.view}
        {files.map((f) => (
          <div className="run-field" key={f.name}>
            <label htmlFor={`form-file-${f.name}`}>{f.label ?? f.name}{f.required && <span aria-hidden="true"> *</span>}</label>
            <input id={`form-file-${f.name}`} type="file" required={f.required} multiple={Boolean(f.multiple)} accept={f.accept ?? undefined}
              onChange={(e) => setPicked({ ...picked, [f.name]: Array.from(e.target.files ?? []) })} />
            {f.description && <small className="muted field-help">{f.description}</small>}
          </div>
        ))}
        <div className="form-hp" aria-hidden="true">
          {/* i18n-ignore: robots look for this word, people never see it */}
          <label>Website <input tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} name="website" /></label>
        </div>
        {error && <p className="error-text" role="alert">{error}</p>}
        <button type="submit" className="primary" disabled={sending}>{sending ? t("form.sending") : info.submit_label}</button>
      </form>
    </main>
  );
}

/** Where the visitor can come back to: the page is theirs alone, and this is the only time its link is shown. */
function StatusLink({ token, until }: { token: string; until?: string | null }) {
  const t = useT();
  return (
    <section className="form-status-link" aria-label={t("form.status.title")} data-testid="form-status-link">
      <p>{until ? t("form.status.keep", { date: formatDate(until, { dateStyle: "long" }) }) : t("form.status.keepIt")}</p>
      <div className="row gap wrap">
        <a className="button primary" href={statusPath(token)}>{t("form.status.open")}</a>
        <CopyText text={`${location.origin}${statusPath(token)}`} label={t("form.status.link")} />
      </div>
    </section>
  );
}
