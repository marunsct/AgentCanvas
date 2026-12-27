/** Test-run panel (M4-T1): an input form (or JSON), or chat, debug runs with breakpoints, approvals, continue/stop. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import type { TestCaseIn } from "../api/generated";
import { apiFetch } from "../api/client";
import { can } from "../api/session";
import { useEditor } from "../editor/store";
import { DecisionCard } from "../inbox/DecisionCard";
import { WhoDecides } from "../inbox/WhoDecides";
import type { InboxItem } from "../api/queries";
import type { WF } from "../ir/model";
import { formatMetrics, useRun } from "./runStore";
import { useUi } from "../editor/ui";
import { testCaseFromRun } from "../release/testcases";
import { cancelRun, continueRun, debugAids, resumeRun, startRun, stopWaiting } from "./session";
import { promptDialog } from "../ui/dialog";
import { Markdown } from "../ui/Markdown";
import { nearBottom } from "../ui/useFollowBottom";
import { FilePicker } from "../ui/FilePicker";
import type { FileRef } from "../ir/files";
import { fileFields, uploadProjectFile, withFiles } from "./files";
import { LiveRunNote } from "./LiveRun";
import { RunError } from "./RunError";
import { RunOutput } from "./RunOutput";
import { RunModels } from "./RunModels";
import { useInputForm } from "./InputForm";
import { keepRunTab, type RunMode, useRunTab } from "./runTab";
import { sampleOf, toDraft } from "./inputForm";

/** Open the run's LangSmith trace in a new tab (asks the API for the URL: a plain link carries no sign-in). */
async function openTrace(runId: string) {
  const tab = window.open("", "_blank");
  if (tab) tab.opener = null; // the trace page must not reach back into this tab
  try {
    const { url } = await apiFetch<{ url: string }>(`/runs/${runId}/trace?format=json`);
    if (tab) tab.location.href = url;
    else window.open(url, "_blank", "noreferrer");
  } catch (e) {
    tab?.close();
    useRun.setState((s) => ({ warnings: [...s.warnings, `Could not open the trace: ${(e as Error).message}`] }));
  }
}

interface ChatMessage {
  type?: string;
  content?: unknown;
  tool_calls?: { name: string; args: unknown }[];
  name?: string;
}

const isInput = (c: WF["state"]["channels"][number]) => (c.io ?? "inout") === "inout" || c.io === "in";

/** Whether a chat message reaches the workflow: without a `messages` input the run failed in its first prompt. */
const takesMessages = (wf: WF) => wf.state.channels.some((c) => isInput(c) && c.name === "messages" && c.reducer === "add_messages");

/** Chat mode when `messages` (add_messages) is the only input channel; otherwise the input form. */
export function isChat(wf: WF): boolean {
  return takesMessages(wf) && wf.state.channels.filter(isInput).every((c) => c.name === "messages");
}

export { sampleInput } from "./inputForm";

const NO_FILES: Record<string, FileRef[]> = {};

export function RunPanel() {
  const wf = useEditor((s) => s.wf);
  const nodeName = (id: string) => wf?.nodes.find((n) => n.id === id)?.name ?? id;
  const errors = useEditor((s) => s.diagnostics.filter((d) => d.severity === "error").length);
  const busyEditing = useEditor((s) => s.pending.length > 0 || s.inflight);
  const breakpoints = useEditor((s) => s.breakpoints.length);
  const pinned = useEditor((s) => Object.keys(s.pins).length);
  const mocked = useEditor((s) => Object.keys(s.mocks).length);
  const dryRun = useUi((s) => s.dryRun);
  // not the streamed text: the panel (and the input being typed in) re-rendered on every token
  const run = useRun(useShallow((s) => ({
    running: s.running, starting: s.starting, stopping: s.stopping, reconnecting: s.reconnecting, breakpoint: s.breakpoint, edited: s.edited,
    next: s.next, usage: s.usage, durationMs: s.durationMs, traced: s.traced, runId: s.runId, warnings: s.warnings,
    rubric: s.rubric, finalOutput: s.finalOutput,
  })));
  // a run that ends or pauses brings its answer, or its question, into view: under a long form it was below the fold
  const panel = useRef<HTMLDivElement>(null);
  const was = useRef(run.running);
  useEffect(() => {
    if (was.current && !run.running) panel.current?.querySelector("[data-testid=run-pause], .run-error, [data-testid=run-output]")?.scrollIntoView?.({ block: "nearest" });
    was.current = run.running;
  }, [run.running]);
  const modeOverride = useRunTab((s) => (wf ? s.byWf[wf.id]?.mode : undefined));
  if (!wf) return null;
  const builder = can("builder"); // running needs builder (the API answers 403 otherwise)
  const blocked = run.running || run.starting || errors > 0 || !builder;
  const chats = takesMessages(wf);
  const mode: RunMode = modeOverride && (chats || modeOverride !== "chat") ? modeOverride : isChat(wf) ? "chat" : "form";
  const chat = mode === "chat";
  const modes: [RunMode, string, string][] = [
    ["form", "Form", "A field for each input of the workflow"], ["json", "JSON", "The whole input as JSON"],
    ...(chats ? [["chat", "Chat", "A conversation: each message is a run"] as [RunMode, string, string]] : []),
  ];

  return (
    <div className="panel-body run-panel" ref={panel}>
      <h3>
        Test run{" "}
        {builder && (breakpoints > 0 || pinned > 0 || mocked > 0 || dryRun) && (
          <small className="badge warn" data-testid="debug-badge">
            debug{breakpoints > 0 && ` · ${breakpoints} breakpoint(s)`}{pinned > 0 && ` · ${pinned} pinned`}{mocked > 0 && ` · ${mocked} mocked`}{dryRun && " · dry run"}
          </small>
        )}
      </h3>
      <RunModels wf={wf} />
      <div className="row gap mode-toggle" role="radiogroup" aria-label="input mode">
        {modes.map(([m, label, title]) => (
          <button key={m} type="button" role="radio" aria-checked={mode === m} className={mode === m ? "active" : ""} title={title}
            onClick={() => keepRunTab(wf.id, { mode: m })}>{label}</button>
        ))}
      </div>
      <label className="row small" title="Tools that write, send or execute only record what they would have done">
        <input type="checkbox" checked={dryRun && builder} disabled={!builder}
          onChange={(e) => useUi.getState().setDryRun(e.target.checked)} aria-label="dry run" />
        Dry run (tools that change things are only recorded)
      </label>
      {builder && !dryRun && <LiveRunNote wf={wf} />}
      {chat ? <ChatInput wf={wf} disabled={blocked} /> : <FormInput wf={wf} json={mode === "json"} disabled={blocked || busyEditing} />}
      {errors > 0 && <p className="muted">{errors} problem(s) must be fixed before you can run — see Problems at the bottom; each one says how to fix it.</p>}
      {!builder && <p className="muted small">Your role can look at runs but not start them.</p>}
      <div className="row gap">
        {run.running && builder && (
          <button type="button" disabled={run.stopping} aria-busy={run.stopping || undefined} onClick={() => void cancelRun()}>
            {run.stopping ? "Stopping…" : "■ Stop"}
          </button>
        )}
        {run.breakpoint && !run.running && builder && (
          <button type="button" className="primary" disabled={run.starting} onClick={() => void continueRun()}>⏵ Continue</button>
        )}
      </div>
      {run.reconnecting && run.running && (
        <p className="muted small" role="status" data-testid="run-reconnecting">Connection lost — following the run again…</p>
      )}
      {run.breakpoint && !run.running && (
        <p className="muted">
          {run.edited
            ? <>The state was edited: Continue goes on with {run.next.map(nodeName).join(", ")}.</>
            : <>Paused at a breakpoint before {run.next.map(nodeName).join(", ")}.</>}
        </p>
      )}
      {run.usage && (run.usage.input_tokens + run.usage.output_tokens > 0 || run.durationMs) && (
        <p className="muted small" data-testid="run-usage">
          Run: {formatMetrics({
            tokens: run.usage.input_tokens + run.usage.output_tokens, cost: run.usage.cost_usd, priced: run.usage.priced,
            ms: run.durationMs ?? undefined, cached: run.usage.cache_hits, backups: run.usage.fallbacks,
          })}
          {!run.usage.priced && <span title="a model has no catalog price"> (cost incomplete)</span>}
        </p>
      )}
      {run.traced && run.runId && !run.running && (
        <p className="small"><button type="button" className="link" onClick={() => void openTrace(run.runId!)}>Open trace in LangSmith ↗</button></p>
      )}
      {run.warnings.map((w, i) => <p key={i} className="warn-text">⚠ {w}</p>)}
      {run.rubric.length > 0 && (
        <ul className="rubric small" data-testid="rubric-rounds">
          {run.rubric.map((r) => (
            <li key={`${r.node}-${r.iteration}`} className={r.result === "satisfied" ? "ok-text" : r.result ? "warn-text" : "muted"}>
              Rubric{r.node ? ` (${nodeName(r.node)})` : ""}, round {r.iteration + 1}: {r.result ? r.result.replace(/_/g, " ") : "grading…"}
              {r.result && r.explanation && <span className="muted"> · {r.explanation}</span>}
              {r.gaps.length > 0 && <ul>{r.gaps.map((g) => <li key={g}>{g}</li>)}</ul>}
            </li>
          ))}
        </ul>
      )}
      <RunError />
      <Pauses workflowId={wf.id} onStop={builder ? () => void stopWaiting() : undefined} />
      {/* the answer first: under what every step wrote on the way it was out of sight */}
      {run.finalOutput && !chat && <RunOutput output={run.finalOutput} />}
      {!chat && <StreamedOutput wf={wf} />}
      {builder && <SaveAsTest />}
    </div>
  );
}

/** The text each step streams while it runs: the one part of the panel that changes with every token. */
function StreamedOutput({ wf }: { wf: WF }) {
  const output = useRun((s) => s.output);
  if (Object.keys(output).length === 0) return null;
  return (
    <>
      <h4>Streamed output</h4>
      {Object.entries(output).map(([id, text]) => (
        <div key={id} className="stream"><code>{wf.nodes.find((n) => n.id === id)?.name ?? id}</code><Markdown text={text} /></div>
      ))}
    </>
  );
}

/** The run's pauses, each with who may decide it as the Inbox says (E-6): the buttons are off for a pause you may
 * not decide, rather than failing with 403 when pressed. */
export function Pauses({ workflowId, onStop }: { workflowId: string; onStop?: () => void }) {
  const run = useRun(useShallow((s) => ({ interrupts: s.interrupts, running: s.running, starting: s.starting })));
  const wf = useEditor((s) => s.wf);
  const asked = run.interrupts.filter((i) => i.kind !== "timer").map((i) => i.id);
  const inbox = useQuery({
    queryKey: ["inbox", "run", workflowId, asked.join(",")],
    queryFn: () => apiFetch<InboxItem[]>(`/inbox?workflow_id=${encodeURIComponent(workflowId)}`),
    enabled: !run.running && asked.length > 0,
  });
  if (run.running) return null;
  const items = new Map((inbox.data ?? []).map((i) => [i.id, i]));
  return run.interrupts.map((intr) => {
    const item = items.get(intr.id);
    const at = wf?.nodes.find((n) => n.id === intr.canvas_node_id);
    return (
      <div key={intr.id} data-testid="run-pause">
        {item && <WhoDecides item={item} />}
        <DecisionCard intr={intr} step={at?.label ?? at?.name ?? item?.node_label ?? undefined} busy={run.starting || !can("reviewer") || item?.may_decide === false}
          onDecide={(v) => void resumeRun(v, intr.id)} onStop={onStop} />
      </div>
    );
  });
}

/** The run's input: the workflow's input form, or (JSON) the whole input as text (run/InputForm.tsx, shared with a
 * new schedule and a new test case); switching keeps what was typed, and so does leaving the tab. */
function FormInput({ wf, disabled, json }: { wf: WF; disabled: boolean; json: boolean }) {
  const files = useMemo(() => fileFields(wf), [wf]);
  const form = useInputForm(wf, {
    json, empty: files.length === 0 ? <p className="muted small">This workflow takes no input: press Run.</p> : <></>,
  });
  const threadId = useRun((s) => s.threadId);
  const cont = useRunTab((s) => s.byWf[wf.id]?.cont ?? false) && threadId !== null;
  const attached = useRunTab((s) => s.byWf[wf.id]?.files ?? NO_FILES);
  const busy = useRun((s) => s.running || s.starting);
  const invalid = !json && form.problem !== null;
  const start = () => {
    if (form.input === null) {
      useRun.getState().apply({ type: "RUN_ERROR", message: "input is not valid JSON" });
      return;
    }
    if (invalid) return;
    void startRun(withFiles(form.input, files, attached), { continueThread: cont });
  };
  return (
    <>
      {form.view}
      {files.map((f) => (
        <FilePicker key={f.name} label={f.name} accept={f.accept} multiple={f.multiple} disabled={disabled}
          value={attached[f.name] ?? []} upload={(file) => uploadProjectFile(file, f.accept)}
          onChange={(v) => keepRunTab(wf.id, { files: { ...useRunTab.getState().byWf[wf.id]?.files, [f.name]: v } })} />
      ))}
      <label className="row">
        <input type="checkbox" checked={cont} disabled={!threadId} onChange={(e) => keepRunTab(wf.id, { cont: e.target.checked })} />
        continue thread <code>{threadId ?? "—"}</code>
      </label>
      <button type="button" className="primary" onClick={start} disabled={disabled || invalid}
        title={invalid ? "Fix the fields marked in red first" : undefined}>{busy ? "Running…" : "▶ Run"}</button>
    </>
  );
}

/** The sample's message (a template's), offered as the first message of a new conversation. */
function sampleMessage(wf: WF): string {
  const messages = sampleOf(wf).messages;
  return messages === undefined ? "" : String(toDraft({ name: "messages", kind: "message", primary: true }, messages));
}

export function ChatInput({ wf, disabled }: { wf: WF; disabled: boolean }) {
  const threadId = useRun((s) => s.threadId);
  const runSeq = useRun((s) => s.runSeq);
  const busy = useRun((s) => s.running || s.starting);
  const running = useRun((s) => s.running);
  const typed = useRunTab((s) => s.byWf[wf.id]?.chat);
  const [first] = useState(() => (threadId ? "" : sampleMessage(wf)));
  const text = typed ?? first;
  const setText = (chat: string) => keepRunTab(wf.id, { chat });
  const thread = useQuery({
    queryKey: ["thread", threadId, runSeq],
    queryFn: () => apiFetch<{ values: { messages?: ChatMessage[] } }>(`/threads/${threadId}`),
    enabled: Boolean(threadId),
    // the same conversation refetched after a run: keep it on screen meanwhile
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[1] === threadId ? keepPreviousData(prev) : undefined),
  });
  const messages = thread.data?.values.messages ?? [];
  const humans = messages.filter((m) => m.type === "human").length;
  // the message just sent, shown at once: the conversation only has it once the run has stored it
  const [sent, setSent] = useState<{ text: string; humans: number } | null>(null);
  const pending = sent && humans <= sent.humans ? sent.text : null;
  // the log follows its newest message until the reader scrolls up; only the log moves, not the panel (the box to type
  // in is under it)
  const log = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const toEnd = useCallback(() => {
    if (following.current && log.current) log.current.scrollTop = log.current.scrollHeight;
  }, []);
  useEffect(toEnd, [toEnd, messages.length, pending]);
  const send = () => {
    if (!text.trim()) return;
    following.current = true;
    const content = text.trim();
    setText("");
    setSent({ text: content, humans: threadId ? humans : 0 });
    void startRun({ messages: [{ role: "user", content }] }, { continueThread: true });
  };
  // during a run, a new conversation stops it first: it used to go on unseen, with no Stop left to press
  const fresh = async () => {
    if (busy && !(await cancelRun())) return; // not started yet, or it could not be stopped (the panel says why)
    setSent(null);
    useRun.getState().setThread(null);
  };
  return (
    <div className="chat" data-testid="chat">
      <div className="chat-log" ref={log} onScroll={(e) => { following.current = nearBottom(e.currentTarget); }}>
        {messages.length === 0 && !pending && <p className="muted">Send a message to start a conversation with “{wf.name}”.</p>}
        {messages.map((m, i) => <ChatBubble key={i} m={m} />)}
        {pending && <div className="bubble human" data-testid="chat-sent">{pending}</div>}
        <StreamingBubbles onGrow={toEnd} />
      </div>
      <form className="row gap" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Message…" aria-label="chat message" disabled={disabled} />
        <button type="submit" className="primary" disabled={disabled}>Send</button>
      </form>
      <button type="button" className="link small" onClick={() => void fresh()} disabled={busy && !running}
        title={busy ? "The run going on now is stopped first" : undefined}>
        {busy ? "Stop and start a new conversation" : "New conversation"}
      </button>
    </div>
  );
}

/** The replies being streamed: only they change with every token, not the message being typed. */
function StreamingBubbles({ onGrow }: { onGrow: () => void }) {
  const running = useRun((s) => s.running);
  const output = useRun((s) => s.output);
  useEffect(onGrow, [onGrow, output]);
  if (!running) return null;
  return Object.values(output).map((t, i) => <div key={`s${i}`} className="bubble ai streaming">{t}</div>);
}

function ChatBubble({ m }: { m: ChatMessage }) {
  const role = m.type === "human" ? "human" : m.type === "tool" ? "tool" : "ai";
  const content = typeof m.content === "string" ? m.content : JSON.stringify(m.content);
  return (
    <div className={`bubble ${role}`}>
      {m.tool_calls?.map((c, i) => <code key={i} className="tool-call">🔧 {c.name}({JSON.stringify(c.args)})</code>)}
      {role === "tool" && <small className="muted">{m.name} → </small>}
      {content}
    </div>
  );
}

/** "Save as test case" (M6-T9): this input must keep producing this status, route and output. */
export function SaveAsTest() {
  const wf = useEditor((s) => s.wf);
  // only what a test case is made of: the whole store changes on every streamed token
  const run = useRun(useShallow((s) => ({
    input: s.input, finalOutput: s.finalOutput, route: s.route, interrupts: s.interrupts, error: s.error, running: s.running,
  })));
  const qc = useQueryClient();
  const [asking, setAsking] = useState(false);
  const save = useMutation({
    mutationFn: (body: TestCaseIn) => apiFetch(`/workflows/${wf?.id}/test-cases`, { method: "POST", json: body }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["test-cases", wf?.id] }),
  });
  if (!wf) return null;
  const draft = testCaseFromRun(wf, run, debugAids(), "");
  if (!draft) return null;
  const ask = async () => {
    if (asking || save.isPending) return;
    setAsking(true);
    try {
      const name = (await promptDialog({ title: "Save as test case", body: "This input must keep producing this status, route and output.", confirm: "Save", input: { label: "Name", value: `case ${new Date().toLocaleTimeString()}`, required: true } }))?.trim();
      if (name) save.mutate({ ...draft, name });
    } finally {
      setAsking(false);
    }
  };
  return (
    <p className="row gap">
      <button type="button" disabled={asking || save.isPending} onClick={() => void ask()}>
        {save.isPending ? "Saving…" : "Save as test case"}
      </button>
      {save.isSuccess && <span className="muted small" role="status">saved “{save.variables.name}”</span>}
      {save.isError && <span className="error-text small" role="alert">Could not save the test case: {(save.error as Error).message}</span>}
    </p>
  );
}
