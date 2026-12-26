/** One app (HELP-6): its form (or chat), the result of a run, the questions a run asks, and the person's own earlier
 * runs of it. Nothing of the workflow behind it shows: not its steps, state or errors' details. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useParams } from "react-router";
import { apiFetch } from "../api/client";
import type { AppInfo, AppResultOut, AppRunOut, ResultItem } from "../api/generated";
import type { FileRef } from "../ir/files";
import { msg, rich, useT } from "../i18n";
import { Markdown } from "../ui/Markdown";
import { PageHeader } from "../ui/PageHeader";
import { QueryStatus, errorText } from "../ui/QueryStatus";
import { ago } from "../ui/time";
import { AppForm } from "./AppForm";
import { AppIcon } from "./AppIcon";
import { type AppEvent, type AppQuestion, answerApp, downloadResultFile, runApp, uploadAppFile } from "./apps";
import { shareRun } from "./batches";
import { BulkRuns } from "./BulkRuns";
import { ResultView } from "./ResultView";

/** What the page shows of the run it follows: while it runs, then its outcome. */
export interface Outcome {
  runId?: string;
  threadId?: string;
  running: boolean;
  steps: number;
  text: string; // the answer as it is written
  result: ResultItem[];
  answer: string;
  questions: AppQuestion[];
  note: string | null;
  error: string | null;
}

const START: Outcome = { running: true, steps: 0, text: "", result: [], answer: "", questions: [], note: null, error: null };

/** The outcome after one event of an app's run stream. */
export function reduce(o: Outcome, e: AppEvent): Outcome {
  switch (e.type) {
    case "RUN_STARTED": return { ...o, runId: e.runId, threadId: e.threadId };
    case "PROGRESS": return { ...o, steps: e.steps };
    case "TEXT_MESSAGE_CONTENT": return { ...o, text: o.text + e.delta };
    case "RUN_FINISHED":
      return { ...o, running: false, runId: e.runId, threadId: e.threadId, result: e.result ?? [], answer: e.answer ?? "",
        questions: e.questions ?? [], note: e.note ?? null };
    case "RUN_ERROR": return { ...o, running: false, error: e.message };
    default: return o;
  }
}

/** A saved run's result as an outcome. */
export function fromResult(r: AppResultOut): Outcome {
  return {
    runId: r.run_id, threadId: r.thread_id, running: r.status === "running", steps: 0, text: "", result: r.result ?? [],
    answer: r.answer ?? "", questions: (r.questions ?? []) as unknown as AppQuestion[], note: r.note ?? null, error: r.error ?? null,
  };
}

/** What the app said in a conversation: its answer, its question, or why there is none. */
const replyOf = (o: Outcome): string => o.error ?? (o.questions[0]?.question || o.note || o.answer || o.text);

export function AppPage() {
  const t = useT();
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const info = useQuery({ queryKey: ["app", id], queryFn: () => apiFetch<AppInfo>(`/apps/${encodeURIComponent(id)}`) });
  const runs = useQuery({ queryKey: ["app-runs", id], queryFn: () => apiFetch<AppRunOut[]>(`/apps/${encodeURIComponent(id)}/runs`) });
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [chat, setChat] = useState<{ role: "you" | "app"; text: string }[]>([]);
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => abort.current?.abort(), []);
  useEffect(() => { if (info.data) document.title = info.data.title; }, [info.data]);

  const follow = async (start: (on: (e: AppEvent) => void, signal: AbortSignal) => Promise<void>, base: Outcome = START) => {
    abort.current?.abort();
    const ctl = new AbortController();
    abort.current = ctl;
    let now = base;
    setOutcome(now);
    try {
      await start((e) => { now = reduce(now, e); setOutcome(now); }, ctl.signal);
      if (now.running && !ctl.signal.aborted) setOutcome({ ...now, running: false, error: t("app.connectionEnded") });
    } catch (e) {
      if (!ctl.signal.aborted) setOutcome({ ...now, running: false, error: errorText(e) });
    } finally {
      void qc.invalidateQueries({ queryKey: ["app-runs", id] });
    }
    return now;
  };

  const submit = (input: Record<string, unknown>, files: FileRef[]) =>
    void follow((on, signal) => runApp(id, { input, files: files.map((f) => f.id) }, on, signal));

  const say = async (text: string) => {
    setChat((c) => [...c, { role: "you", text }]);
    const done = await follow((on, signal) => runApp(id, { message: text, thread_id: outcome?.threadId }, on, signal),
      { ...START, threadId: outcome?.threadId });
    const reply = replyOf(done);
    if (reply) setChat((c) => [...c, { role: "app", text: reply }]);
  };

  const answer = async (q: AppQuestion, text: string) => {
    if (!outcome?.threadId) return;
    const threadId = outcome.threadId;
    if (info.data?.mode === "chat") setChat((c) => [...c, { role: "you", text }]);
    const done = await follow((on, signal) => answerApp(id, threadId, q, text, on, signal), { ...START, threadId });
    if (info.data?.mode === "chat") {
      const reply = replyOf(done);
      if (reply) setChat((c) => [...c, { role: "app", text: reply }]);
    }
  };

  const open = async (run: Pick<AppRunOut, "run_id"> & { title?: string | null }) => {
    abort.current?.abort();
    let found: Outcome;
    try {
      found = fromResult(await apiFetch<AppResultOut>(`/apps/${encodeURIComponent(id)}/runs/${encodeURIComponent(run.run_id)}`));
    } catch (e) {
      found = { ...START, running: false, error: errorText(e) };
    }
    setOutcome(found);
    if (info.data?.mode !== "chat") return;
    // a chat shows its answers in the conversation, which goes on from here
    const reply = replyOf(found);
    setChat([...(run.title ? [{ role: "you" as const, text: run.title }] : []), ...(reply ? [{ role: "app" as const, text: reply }] : [])]);
  };

  if (!info.data) return <div className="page"><QueryStatus q={info} what={t("app.what")} /></div>;
  const app = info.data;
  return (
    <div className="page app-page" data-testid="app-page">
      <PageHeader crumbs={[{ to: "/apps", label: t("nav.apps"), testId: "apps-crumb" }]}
        title={<span className="row gap"><AppIcon name={app.icon} size={22} />{app.title}</span>}
        description={app.description || undefined} />
      <p className="muted small" data-testid="app-ai-notice">{app.ai_notice}</p>
      <div className="app-layout">
        <section className="app-main" aria-label={app.mode === "chat" ? t("app.conversationLabel") : t("app.formLabel")}>
          {app.mode === "chat" ? (
            <ChatBox log={chat} busy={!!outcome?.running} onSay={say} streaming={outcome?.running ? outcome.text : ""}
              onNew={() => { setChat([]); setOutcome(null); }} />
          ) : (
            <AppForm id={app.id} title={app.title} form={app.form} submitLabel={app.submit_label} busy={!!outcome?.running}
              onSubmit={submit} upload={(f) => uploadAppFile(app.id, f)} />
          )}
          {outcome && <OutcomeView appId={app.id} outcome={outcome} chat={app.mode === "chat"} onAnswer={answer} />}
          {app.mode === "form" && <BulkRuns appId={app.id} onOpen={(runId) => void open({ run_id: runId })} />}
        </section>
        <aside className="app-runs" aria-label={t("app.yourRunsLabel")}>
          <h3>{t("app.yourRuns")}</h3>
          <QueryStatus q={runs} what={t("app.yourRunsLabel")} empty={<p className="muted small">{t("app.noneYet")}</p>} />
          <ul className="plain">
            {(runs.data ?? []).map((r) => (
              <li key={r.run_id}>
                <button type="button" className="link small" onClick={() => void open(r)} aria-current={outcome?.runId === r.run_id || undefined}>
                  {r.title || t("app.run")} · <span className={`status-${r.status}`}>{STATUS[r.status] ? t(STATUS[r.status]) : r.status}</span> · {ago(r.started_at)}
                </button>
              </li>
            ))}
          </ul>
        </aside>
      </div>
    </div>
  );
}

const STATUS: Record<string, string> = {
  running: msg("app.status.running"), success: msg("app.status.success"), interrupted: msg("app.status.interrupted"),
  error: msg("app.status.error"), cancelled: msg("app.status.cancelled"),
};

function OutcomeView({ appId, outcome, chat, onAnswer }: {
  appId: string; outcome: Outcome; chat: boolean; onAnswer: (q: AppQuestion, text: string) => void;
}) {
  const t = useT();
  const [reply, setReply] = useState("");
  if (outcome.running) {
    return (
      <div className="app-outcome" role="status" data-testid="app-running">
        <p className="muted">{outcome.steps > 0 ? t("app.workingStep", { step: outcome.steps }) : t("common.workingOnIt")}</p>
        {!chat && outcome.text && <Markdown text={outcome.text} />}
      </div>
    );
  }
  if (outcome.error) return <p className="error-text app-outcome" role="alert" data-testid="app-error">{outcome.error}</p>;
  const q = outcome.questions[0];
  if (q) {
    return (
      <form className="app-outcome app-question" data-testid="app-question" onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (reply.trim()) { onAnswer(q, reply.trim()); setReply(""); }
      }}>
        <label htmlFor="app-answer">{q.question}</label>
        <textarea id="app-answer" rows={3} value={reply} onChange={(e) => setReply(e.target.value)} />
        <button type="submit" className="primary" disabled={!reply.trim()}>{t("common.answer")}</button>
      </form>
    );
  }
  if (outcome.note) return <p className="muted app-outcome" role="status" data-testid="app-note">{outcome.note}</p>;
  if (chat) return null; // the conversation shows the answer
  return (
    <div className="app-outcome">
      <h3>{t("common.result")}</h3>
      <ResultView items={outcome.result} answer={outcome.answer || outcome.text}
        onDownload={outcome.runId ? (f) => downloadResultFile(appId, outcome.runId!, f) : undefined} />
      <p className="muted small">{t("app.madeByAi")}</p>
      {outcome.runId && <ShareSummary appId={appId} runId={outcome.runId} />}
    </div>
  );
}

function ChatBox({ log, busy, streaming, onSay, onNew }: {
  log: { role: "you" | "app"; text: string }[]; busy: boolean; streaming: string; onSay: (text: string) => void; onNew: () => void;
}) {
  const t = useT();
  const [draft, setDraft] = useState("");
  return (
    <div className="app-chat" data-testid="app-chat">
      <ol className="plain app-chat-log" aria-live="polite">
        {log.map((m, i) => (
          <li key={i} className={`app-chat-${m.role}`}><b className="small muted">{m.role === "you" ? t("app.you") : t("app.app")}</b>
            {m.role === "app" ? <Markdown text={m.text} /> : <p>{m.text}</p>}</li>
        ))}
        {busy && streaming && <li className="app-chat-app"><b className="small muted">{t("app.app")}</b><Markdown text={streaming} /></li>}
      </ol>
      <form className="row gap" onSubmit={(e) => {
        e.preventDefault();
        const text = draft.trim();
        if (text && !busy) { onSay(text); setDraft(""); }
      }}>
        <textarea aria-label={t("app.message")} rows={2} value={draft} onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
        <button type="submit" className="primary" disabled={busy || !draft.trim()}>{t("common.send")}</button>
        {log.length > 0 && <button type="button" onClick={onNew} disabled={busy}>{t("common.newConversation")}</button>}
      </form>
    </div>
  );
}

/** A link to this run's summary page (HELP-7), for colleagues in the organisation: they sign in to open it. */
function ShareSummary({ appId, runId }: { appId: string; runId: string }) {
  const t = useT();
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setUrl(null); setError(null); }, [runId]);
  const make = async () => {
    setError(null);
    try {
      const made = await shareRun(appId, runId);
      setUrl(`${location.origin}${made.path}`);
    } catch (e) { setError(errorText(e)); }
  };
  if (url) {
    return (
      <p className="small" data-testid="app-share-url">
        {rich("app.summaryLink", { link: <a href={url} target="_blank" rel="noreferrer">{url}</a> })}{" "}
        <button type="button" className="link small" onClick={() => void navigator.clipboard?.writeText(url)}>{t("common.copy")}</button>
      </p>
    );
  }
  return (
    <p className="small">
      <button type="button" className="link small" onClick={() => void make()} data-testid="app-share">{t("app.shareSummary")}</button>
      {error && <span className="error-text small" role="alert"> {error}</span>}
    </p>
  );
}
