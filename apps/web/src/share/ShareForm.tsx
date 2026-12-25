/** A share link's page for a deployment whose app is a form (HELP-6): the form, then the result its app shows. No
 * sign-in, like the chat page; a question the run asks is answered here, an approval waits for the builders. */
import { useRef, useState, type FormEvent } from "react";
import { AppForm } from "../apps/AppForm";
import { ResultView } from "../apps/ResultView";
import type { ResultItem } from "../api/generated";
import { useT } from "../i18n";
import { answerQuestion, defaultAiNotice, sendForm, ShareError, uploadShareFile, type ShareEvent, type ShareInfo, type ShareQuestion } from "./share";

interface Shown { running: boolean; threadId?: string; result: ResultItem[]; answer: string; question?: ShareQuestion; error?: string }

export function ShareForm({ token, info, embed }: { token: string; info: ShareInfo; embed: boolean }) {
  const t = useT();
  const [shown, setShown] = useState<Shown | null>(null);
  const [reply, setReply] = useState("");
  const abort = useRef<AbortController | null>(null);
  const follow = async (start: (on: (e: ShareEvent) => void, signal: AbortSignal) => Promise<void>) => {
    abort.current?.abort();
    const ctl = new AbortController();
    abort.current = ctl;
    let now: Shown = { running: true, result: [], answer: "" };
    setShown(now);
    try {
      await start((e) => {
        if (e.type === "RUN_STARTED") now = { ...now, threadId: e.threadId };
        else if (e.type === "TEXT_MESSAGE_CONTENT") now = { ...now, answer: now.answer + e.delta };
        else if (e.type === "RUN_FINISHED") {
          now = { ...now, running: false, threadId: e.threadId, result: e.result ?? [], answer: e.answer || now.answer, question: e.interrupts[0] };
        } else if (e.type === "RUN_ERROR") now = { ...now, running: false, error: e.message };
        setShown(now);
      }, ctl.signal);
      if (now.running) setShown({ ...now, running: false });
    } catch (e) {
      if (!ctl.signal.aborted) {
        setShown({ ...now, running: false, error: e instanceof ShareError ? e.message : t("common.unreachable") });
      }
    }
  };
  const answer = (e: FormEvent) => {
    e.preventDefault();
    const q = shown?.question;
    const threadId = shown?.threadId;
    if (!q || !threadId || !reply.trim()) return;
    const text = reply.trim();
    setReply("");
    void follow((on, signal) => answerQuestion(token, threadId, q, { text }, on, signal));
  };
  const form = info.form ?? { fields: [], sample: {} };
  const q = shown?.question;
  return (
    <main className={`share-page share-form-page${embed ? " embed" : ""}`} data-testid="share-form-page">
      <header className="share-header"><h1 dir="auto">{info.title}</h1></header>
      {info.greeting && <p className="share-greeting" dir="auto">{info.greeting}</p>}
      <AppForm id={`share:${token}`} title={info.title} form={{ ...form, attachments: info.attachments ?? null }}
        submitLabel={info.submit_label} busy={shown?.running} testId="share-form"
        upload={(f) => uploadShareFile(token, f)}
        onSubmit={(input, files) => void follow((on, signal) => sendForm(token, input, on, signal, files))} />
      <div aria-live="polite">
        {shown?.running && <p className="share-notice" role="status">{t("common.workingOnIt")}</p>}
        {shown?.error && <p className="share-notice error-text" role="alert">{shown.error}</p>}
        {q && (q.kind ?? "input") === "input" && !shown?.running && (
          <form className="app-question" onSubmit={answer}>
            <label htmlFor="share-form-answer">{q.question}</label>
            <textarea id="share-form-answer" rows={2} value={reply} onChange={(e) => setReply(e.target.value)} />
            <button type="submit" className="primary" disabled={!reply.trim()}>{t("common.answer")}</button>
          </form>
        )}
        {q && (q.kind ?? "input") !== "input" && !shown?.running && <p className="share-notice" role="status">{q.question}</p>}
        {shown && !shown.running && !shown.error && !q && <ResultView items={shown.result} answer={shown.answer} />}
      </div>
      <p className="share-foot" data-testid="share-ai-notice">{info.ai_notice?.trim() || defaultAiNotice()}</p>
    </main>
  );
}
