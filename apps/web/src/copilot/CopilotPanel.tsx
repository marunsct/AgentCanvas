/** The Copilot panel (S14): chat about the open workflow; its changes appear on the canvas to accept or reject. */
import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { can, useCan, useMe } from "../api/session";
import { useEditor } from "../editor/store";
import { useQuery } from "@tanstack/react-query";
import { History } from "lucide-react";
import { apiFetch } from "../api/client";
import type { ModelOption, CopilotThreadOut, GuidePageRef } from "../api/generated";
import { useT } from "../i18n";
import { confirmDialog } from "../ui/dialog";
import { Markdown, slug } from "../ui/Markdown";
import { Menu } from "../ui/Menu";
import { errorText } from "../ui/QueryStatus";
import { useFollowBottom } from "../ui/useFollowBottom";
import { billedTokens, type Brief, type ChatMessage, type Conversation, type Mode, type Proposal, type Selection, type Todo, toolLabel, useCopilot } from "./copilot";
import { useFrameworks, useModels } from "../api/queries";
import { describe, lineDiff, preview, settingChanges, shortChange, shortValue } from "./review";

const STARTERS = [
  "Build a workflow that classifies support emails and drafts a reply",
  "Explain what this workflow does",
  "Why did the last run fail?",
  "Fix the problems in this workflow",
  "Write tests for this workflow and run them",
];

function BriefCard({ brief }: { brief: Brief }) {
  const rows: [string, string[] | undefined][] = [
    ["Inputs", brief.inputs], ["Outputs", brief.outputs], ["Steps", brief.steps], ["Tools", brief.tools],
    ["Works when", brief.success_criteria], ["Open questions", brief.open_questions],
  ];
  const questions = brief.open_questions?.length ?? 0;
  // closed until asked for: it stays above the conversation, and a full brief is taller than the panel
  return (
    <details className="copilot-brief" data-testid="copilot-brief" aria-label="Brief">
      <summary>
        <strong>Brief</strong>
        <span className="brief-goal muted">{brief.goal}</span>
        {questions > 0 && <span className="badge small">{questions} open question{questions > 1 ? "s" : ""}</span>}
      </summary>
      <p>{brief.goal}</p>
      {rows.filter(([, v]) => v?.length).map(([k, v]) => (
        <div key={k}><span className="muted small">{k}</span><ul>{v!.map((x) => <li key={x}>{x}</li>)}</ul></div>
      ))}
    </details>
  );
}

/** The person's earlier conversations about this workflow: reopen one, or delete it. */
function Threads({ workflowId, current, busy }: { workflowId: string | null; current: string | null; busy: boolean }) {
  const threads = useQuery({
    queryKey: ["copilot-threads", workflowId, current],
    queryFn: () => apiFetch<CopilotThreadOut[]>(`/workflows/${workflowId}/copilot/threads`),
    enabled: Boolean(workflowId),
  });
  const others = (threads.data ?? []).filter((t) => !t.open);
  return (
    <Menu label={<><History size={14} aria-hidden /> History</>} testId="copilot-history" title="Earlier conversations about this workflow">
      {(close) => (
        <>
          <p className="menu-heading">Earlier conversations</p>
          {threads.isError && <p className="error-text small">Could not list them: {(threads.error as Error).message}</p>}
          {threads.data && others.length === 0 && <p className="muted small" style={{ margin: "4px 10px" }}>None yet. New chat keeps this one here.</p>}
          {others.map((t) => (
            <div key={t.id} className="thread-row">
              <button type="button" role="menuitem" disabled={busy} title={t.title ?? "Untitled"}
                onClick={() => { close(); void useCopilot.getState().openThread(t.id); }}>
                <span className="thread-title">{t.title ?? "Untitled"}</span>
                <small className="muted">{new Date(t.updated_at).toLocaleDateString()} · {t.messages} messages</small>
              </button>
              <button type="button" className="link small" aria-label={`delete conversation ${t.title ?? ""}`} disabled={busy}
                onClick={async () => {
                  close();
                  if (await confirmDialog({ title: "Delete this conversation?", body: t.title ?? undefined, confirm: "Delete", danger: true })) {
                    await useCopilot.getState().deleteThread(t.id);
                    void threads.refetch();
                  }
                }}>×</button>
            </div>
          ))}
        </>
      )}
    </Menu>
  );
}

function Plan({ todos }: { todos: Todo[] }) {
  const done = todos.filter((t) => t.status === "completed").length;
  return (
    <div className="copilot-plan" data-testid="copilot-plan" aria-label="The Copilot's plan">
      <div className="small muted">Plan · {done} of {todos.length} done</div>
      <ul>
        {todos.map((t, i) => (
          <li key={i} className={t.status}>
            <span aria-hidden="true">{t.status === "completed" ? "✓" : t.status === "in_progress" ? "▸" : "○"}</span>
            <span>{t.content}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The open proposal: each change with a tick box (unticking a step unticks the wires to it), its tests and notes,
 * and Accept for what is ticked. The canvas shows the ticked changes as they would be. */
function ProposalCard({ pending, busy: answering, canBuild }: { pending: Proposal; busy: boolean; canBuild: boolean }) {
  const deciding = useCopilot((s) => s.deciding);
  const busy = answering || deciding;
  const asked = useRef(false); // "Accept with problems left?" is open: a double-click asked it twice
  const selection = useCopilot((s) => s.selection);
  const wf = useEditor((s) => s.wf);
  const cmds = pending.commands ?? [];
  const named = wf && cmds.length ? preview(wf, cmds, new Set(cmds.keys())).workflow : null;
  const files = pending.files ?? [];
  const triggers = pending.triggers ?? [];
  const t = useT();
  const sel: Selection = selection ?? { changes: new Set(cmds.keys()), tests: new Set((pending.tests ?? []).keys()), notes: true, files: new Set(files.keys()), triggers: new Set(triggers.keys()) };
  const kept = sel.changes.size + sel.tests.size + sel.files.size + sel.triggers.size + (sel.notes && pending.notes?.length ? 1 : 0);
  const partial = sel.changes.size < cmds.length || sel.tests.size < (pending.tests?.length ?? 0) || sel.files.size < files.length || sel.triggers.size < triggers.length;
  const { toggleChange, toggleTest, toggleNotes, toggleFile, toggleTrigger } = useCopilot.getState();
  const { data: frameworks = [] } = useFrameworks();
  const labels = Object.fromEntries(frameworks.map((f) => [f.id, f.label]));
  const problems = pending.problems ?? [];
  const accept = async () => {
    if (pending.errors > 0) {
      if (asked.current) return;
      asked.current = true;
      const yes = await confirmDialog({
        title: `Accept with ${pending.errors} problem${pending.errors > 1 ? "s" : ""} left?`,
        body: "The workflow will not run until they are fixed. You can ask the Copilot to fix them after accepting.",
        confirm: "Accept anyway",
      });
      asked.current = false;
      if (!yes) return;
    }
    await useCopilot.getState().accept();
  };
  return (
    <section className="copilot-proposal" data-testid="copilot-proposal" aria-label="Proposed changes">
      <p><strong>Proposed changes</strong></p>
      <p>{pending.summary}</p>
      {pending.stale
        ? <p className="warn-text small">{pending.problem ?? "The workflow changed since; ask again."}</p>
        : <p className="small muted">
            On the canvas: green is new, amber is changed, red dashed is removed.
            {pending.errors > 0 && ` It still has ${pending.errors} problem${pending.errors > 1 ? "s" : ""}:`}
          </p>}
      {!pending.stale && problems.length > 0 && (
        <ul className="small warn-text proposal-problems" data-testid="copilot-proposal-problems">
          {problems.map((d, i) => <li key={i}><code>{d.code}</code> {d.message}</li>)}
          {pending.errors > problems.length && <li className="muted">and {pending.errors - problems.length} more</li>}
        </ul>
      )}
      {!pending.stale && cmds.length > 0 && named && (
        <details className="change-list" open={cmds.length <= 8}>
          <summary className="small">{sel.changes.size} of {cmds.length} change{cmds.length > 1 ? "s" : ""} kept</summary>
          <ul>
            {cmds.map((c, i) => (
              <li key={i}>
                <label className="row">
                  <input type="checkbox" checked={sel.changes.has(i)} disabled={busy} onChange={() => toggleChange(i)} />
                  <span>{describe(c, c.op === "UpdateMeta" && wf ? wf : named, labels)}</span>
                </label>
                {wf && <SettingChanges changes={settingChanges(c, wf)} />}
              </li>
            ))}
          </ul>
        </details>
      )}
      {Boolean(pending.tests?.length) && (
        <div className="small" data-testid="copilot-proposal-tests">
          Saves tests:
          <ul className="plain">
            {pending.tests!.map((t, i) => (
              <li key={i}><label className="row"><input type="checkbox" checked={sel.tests.has(i)} disabled={busy} onChange={() => toggleTest(i)} /> {t.name}</label></li>
            ))}
          </ul>
        </div>
      )}
      {triggers.length > 0 && (
        <div className="small" data-testid="copilot-proposal-triggers">
          {t("copilot.triggers")}
          <ul className="plain">
            {triggers.map((g, i) => (
              <li key={i}><label className="row"><input type="checkbox" checked={sel.triggers.has(i)} disabled={busy} onChange={() => toggleTrigger(i)} /> {g.title}</label></li>
            ))}
          </ul>
        </div>
      )}
      {files.length > 0 && (
        <div className="small" data-testid="copilot-proposal-files">
          Writes workspace code:
          <ul className="plain files">
            {files.map((f, i) => (
              <li key={f.path}>
                <label className="row"><input type="checkbox" checked={sel.files.has(i)} disabled={busy} onChange={() => toggleFile(i)} />
                  <code>{f.path}</code> <span className="muted">{f.before == null ? "new" : "changed"}</span></label>
                {f.used_by && f.used_by.length > 0 && (
                  <p className="warn-text small">This also changes {f.used_by.join(", ")}, which runs the same file.</p>
                )}
                <FilePreview before={f.before} content={f.content} />
              </li>
            ))}
          </ul>
        </div>
      )}
      {Boolean(pending.notes?.length) && (
        <label className="row small"><input type="checkbox" checked={sel.notes} disabled={busy} onChange={toggleNotes} />
          Add to project notes: {pending.notes!.join("; ")}</label>
      )}
      <div className="row gap proposal-actions">
        <button type="button" className="primary" disabled={busy || pending.stale || !canBuild || kept === 0}
          onClick={() => void accept()}>{partial ? "Accept the ticked changes" : "Accept"}</button>
        <button type="button" disabled={busy} onClick={() => void useCopilot.getState().reject()}>Reject</button>
      </div>
      <p className="small muted">After accepting, Undo (Ctrl/⌘+Z) takes it back in one step.</p>
    </section>
  );
}

/** What a settings change sets, value by value: before → after. */
function SettingChanges({ changes }: { changes: { path: string; before: unknown; after: unknown }[] }) {
  if (!changes.length) return null;
  return (
    <ul className="plain setting-changes small muted" data-testid="copilot-setting-changes">
      {changes.slice(0, 8).map((c) => ({ ...c, short: shortChange(c.before, c.after) })).map((c) => (
        <li key={c.path} title={`${c.path}: ${shortValue(c.before, 2000)} → ${shortValue(c.after, 2000)}`}>
          <code>{c.path.replace(/^config\./, "")}</code>: <s>{c.short[0]}</s> → {c.short[1]}
        </li>
      ))}
      {changes.length > 8 && <li>and {changes.length - 8} more</li>}
    </ul>
  );
}

/** A proposed file: a new one whole, a changed one as the lines it removes and adds (worked out once it is opened,
 * and once per file: the panel renders on every streamed word). */
function FilePreview({ before, content }: { before: string | null; content: string }) {
  const [open, setOpen] = useState(false);
  const lines = useMemo(() => (open && before != null ? lineDiff(before, content) : null), [open, before, content]);
  return (
    <details className="file-preview" onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}>
      <summary className="small">{before != null ? "Show the changes" : "Show the code"}</summary>
      {lines
        ? <pre className="json small file-diff">{lines.map((l, i) => (
            <span key={i} className={l.kind === "+" ? "diff-add" : l.kind === "-" ? "diff-del" : undefined}>{l.kind} {l.text}{"\n"}</span>
          ))}</pre>
        : <pre className="json small">{content}</pre>}
    </details>
  );
}

export function CopilotPanel() {
  const workflowId = useEditor((s) => s.workflowId);
  const { conversation, busy, live, error, resend, last, cost, asking } = useCopilot();
  const [text, setText] = useState("");
  const canBuild = useCan("builder");
  const email = useMe((s) => s.me.email);
  const [mode, setMode] = useState<Mode>(can("builder") ? "build" : "ask");

  useEffect(() => {
    if (workflowId) void useCopilot.getState().load(workflowId).catch((e: unknown) => useCopilot.setState({ error: errorText(e), resend: false }));
  }, [workflowId]);
  const request = useCopilot((s) => s.request);
  useEffect(() => { // "Ask the Copilot" buttons elsewhere in the editor
    if (!request || !conversation || busy) return;
    useCopilot.setState({ request: null });
    setMode(request.mode === "build" && !can("builder") ? "ask" : request.mode);
    void useCopilot.getState().send(request.text, request.mode === "build" && !can("builder") ? "ask" : request.mode);
  }, [request, conversation, busy]);
  const pending = conversation?.pending;
  const { end, onScroll, follow } = useFollowBottom(
    [conversation?.messages.length, live?.text.length, live?.activity.length, live?.streaming.length, live?.todos.length,
     pending?.id, asking, error],
  );

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    const t = text.trim();
    if (!t || busy) return; // typed while it answers: kept in the box until the answer ends
    setText("");
    follow(); // sending: show the answer as it comes, wherever the log was scrolled
    void useCopilot.getState().send(t, mode);
  };

  if (!conversation) return <div className="panel copilot muted" role="status">{error ?? "Loading the Copilot…"}</div>;
  if (!conversation.enabled) return <div className="panel copilot muted">The Copilot is switched off for this project.</div>;
  const used = billedTokens(conversation.usage);

  return (
    <div className="panel copilot" data-testid="copilot-panel">
      <div className="copilot-head row">
        <span className="copilot-title"><span className="copilot-mark" aria-hidden="true">✦</span>Copilot</span>
        <ModelSwitcher workflowId={workflowId ?? ""} model={conversation.model} chosen={conversation.chosen_model ?? null} busy={busy} />
        <span className="spacer" />
        <Threads workflowId={workflowId} current={conversation.id} busy={busy} />
        <button type="button" className="link small" onClick={() => void useCopilot.getState().newChat()} disabled={busy}
          title="Start a new conversation; this one is kept under History">New chat</button>
      </div>
      {conversation.model.problem && (
        <p className="error-text small" data-testid="copilot-model-problem">
          {conversation.model.problem} <Link to="/settings/copilot">Copilot settings</Link>
        </p>
      )}
      {conversation.brief && <BriefCard brief={conversation.brief} />}

      <div className="copilot-log" aria-live="polite" onScroll={onScroll}>
        {conversation.messages.length === 0 && !live && (
          <div className="copilot-empty">
            <div className="copilot-hero">
              <div className="copilot-mark" aria-hidden="true">✦</div>
              <h3>What are we building?</h3>
              <p className="muted small">Describe the workflow you want, or ask about this one. Changes show up on the canvas for you to accept.</p>
            </div>
            {STARTERS.map((s) => (
              <button type="button" key={s} className="chip" onClick={() => setText(s)}>{s}</button>
            ))}
          </div>
        )}
        {conversation.messages.map((m, i) => (
          <div key={i} className={`copilot-turn ${m.role}`}>
            <span className="copilot-avatar" aria-hidden="true">{m.role === "user" ? (email?.[0] ?? "Y").toUpperCase() : "✦"}</span>
            <div className={`copilot-msg ${m.role}`}>
              {m.role === "assistant"
                ? <Markdown text={m.content || (m.proposal_id ? "Proposed changes." : "")} />
                : m.content}
              {m.stopped && <span className="badge small" title="You stopped this answer">stopped</span>}
              {m.unchanged && <p className="muted small" data-testid="copilot-unchanged">No change to the workflow was proposed.</p>}
              {m.role === "assistant" && m.sources && m.sources.length > 0 && <Sources sources={m.sources} />}
              {m.role === "assistant" && m.usage && <AnswerCost m={m} />}
            </div>
          </div>
        ))}
        {live && (
          <div className="copilot-turn assistant">
            <span className="copilot-avatar" aria-hidden="true">✦</span>
            <div className="copilot-msg assistant live" data-testid="copilot-live">
              {live.activity.length > 0 && (
                <div className="copilot-activity">
                  {live.activity.map((a, i) => (
                    <div key={i} className={`small ${a.ok ? "muted" : "warn-text"}`} title={a.ok ? undefined : a.error ?? undefined}>
                      {a.ok ? "✓" : "↻"} {toolLabel(a.name)}{a.summary ? `: ${a.summary}` : ""}{a.ok ? "" : " (did not work yet, trying again)"}
                    </div>
                  ))}
                </div>
              )}
              {live.todos.length > 0 && <Plan todos={live.todos} />}
              {live.text.map((t, i) => <Markdown key={i} text={t} />)}
              {live.streaming && <div className="streaming"><Markdown text={live.streaming} /></div>}
              {!live.streaming && <span className="typing" aria-label="Thinking"><i /><i /><i /> Thinking…</span>}
            </div>
          </div>
        )}
        {/* part of the conversation, not boxes under it: on a laptop they left it a few lines high */}
        {pending && <ProposalCard pending={pending} busy={busy} canBuild={canBuild} />}
        {asking && !busy && (
          <div className="copilot-permission" role="alert" data-testid="copilot-permission">
            <span>The Copilot wants to test the workflow with real models ({asking.join(", ")}), which uses their keys and costs a little.</span>
            <div className="row gap">
              <button type="button" className="primary small" onClick={() => void useCopilot.getState().allowRealRuns()}>Allow in this conversation</button>
              <button type="button" className="small" onClick={() => useCopilot.setState({ asking: null })}>Not now</button>
            </div>
          </div>
        )}
        {error && (
          <div className="copilot-error" role="alert" data-testid="copilot-error">
            <span>{error}</span>
            {resend && last && !busy && <button type="button" className="small" onClick={() => void useCopilot.getState().retry()}>Try again</button>}
          </div>
        )}
        <div ref={end} />
      </div>

      <form className="copilot-input" onSubmit={submit}>
        <textarea aria-label="Message the Copilot" rows={2} value={text}
          placeholder={busy ? "Type your next message; send it when this answer ends"
            : mode === "build" ? "What should this workflow do?" : "Ask about this workflow"}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e); }} />
        <div className="row gap">
          <div className="segmented" role="radiogroup" aria-label="Copilot mode">
            {(["build", "ask"] as Mode[]).map((m) => (
              <button type="button" key={m} role="radio" aria-checked={mode === m} className={mode === m ? "active" : ""}
                disabled={m === "build" && !canBuild} onClick={() => setMode(m)}
                title={m === "build" ? "The Copilot may propose changes" : "Questions only; nothing changes"}>
                {m === "build" ? "Build" : "Ask"}
              </button>
            ))}
          </div>
          <span className="spacer" />
          <span className="small muted" title={`${used.toLocaleString()} tokens of ${conversation.token_cap.toLocaleString()} in this conversation`}>
            {cost != null && cost > 0 ? `$${cost < 0.01 ? cost.toFixed(4) : cost.toFixed(2)} · ` : ""}{Math.round((used / conversation.token_cap) * 100)}% used</span>
          {busy
            ? <button type="button" data-testid="copilot-stop" onClick={() => useCopilot.getState().stop()} title="Stop this answer; what is said so far is kept">■ Stop</button>
            : <button type="submit" className="primary" disabled={!text.trim()}>Send <span aria-hidden="true">↑</span></button>}
        </div>
      </form>
    </div>
  );
}

/** What one answer used, under it: tokens, and dollars when the model's price is known. */
function AnswerCost({ m }: { m: ChatMessage }) {
  const tokens = (m.usage?.input_tokens ?? 0) + (m.usage?.output_tokens ?? 0);
  const usd = m.cost_usd;
  return (
    <div className="copilot-cost small muted" data-testid="answer-cost"
      title={`${(m.usage?.input_tokens ?? 0).toLocaleString()} in${m.usage?.cache_read_tokens ? ` (${m.usage.cache_read_tokens.toLocaleString()} from the cache)` : ""}, ${(m.usage?.output_tokens ?? 0).toLocaleString()} out${m.model ? ` on ${m.model}` : ""}`}>
      {tokens.toLocaleString()} tokens{usd != null && usd > 0 ? ` · $${usd < 0.01 ? usd.toFixed(4) : usd.toFixed(2)}` : ""}
    </div>
  );
}

/** "From: Guide › Models › Local models": the guide sections an answer read, each opening in the app's guide. */
function Sources({ sources }: { sources: { page: string; section: string }[] }) {
  const pages = useQuery({ queryKey: ["guide"], queryFn: () => apiFetch<GuidePageRef[]>("/guide"), staleTime: Infinity });
  const title = (page: string) => (Array.isArray(pages.data) ? pages.data : []).find((p) => p.page === page)?.title
    ?? page.replace(/-/g, " ").replace(/^./, (c) => c.toUpperCase());
  return (
    <div className="copilot-sources small" data-testid="answer-sources">
      From:{" "}
      {sources.map((s, i) => {
        const top = s.section === title(s.page) || s.section === s.page;
        return (
          <span key={i}>{i > 0 && " · "}
            <Link to={`/guide/${s.page}${top ? "" : `#${slug(s.section)}`}`}>Guide › {title(s.page)}{top ? "" : ` › ${s.section}`}</Link>
          </span>
        );
      })}
    </div>
  );
}

/** The model of this conversation: the project's choice, or another one for this chat (the server checks the
 * project's policies and privacy setting). "New chat" goes back to the project's. */
function ModelSwitcher({ workflowId, model, chosen, busy }: {
  workflowId: string; model: Conversation["model"]; chosen: string | null; busy: boolean;
}) {
  const models = useModels();
  const label = (models.data ?? []).find((m) => m.id === model.model)?.label
    ?? model.model?.slice(model.model.indexOf(":") + 1) ?? "No model yet";
  const title = model.origin ? `${model.model} (${model.origin})` : undefined;
  if (!can("builder")) return <span className="model-chip" title={title}>{label}</span>;
  const pick = async (id: string | null) => {
    try {
      await apiFetch(`/workflows/${workflowId}/copilot/model`, { method: "PUT", json: { model: id } });
      await useCopilot.getState().load(workflowId);
    } catch (e) {
      useCopilot.setState({ error: `Could not switch the model: ${errorText(e)}`, resend: false });
    }
  };
  return (
    <Menu testId="copilot-model" className="model-switch" align="left" title={title ? `${title}: switch for this chat` : "Choose a model for this chat"}
      label={<span className="model-chip">{label}{chosen ? " · this chat" : ""} ▾</span>}>
      {(close) => <ModelChoices workflowId={workflowId} chosen={chosen} busy={busy} close={close} pick={pick} />}
    </Menu>
  );
}

/** The models the chat can switch to: only those set up to answer here (a key, or a local server that lists them),
 * fetched when the menu opens, and a way to set up more. */
function ModelChoices({ workflowId, chosen, busy, close, pick }: {
  workflowId: string; chosen: string | null; busy: boolean; close: () => void; pick: (id: string | null) => Promise<void>;
}) {
  const ready = useQuery({
    queryKey: ["copilot-models", workflowId], staleTime: 30_000,
    queryFn: () => apiFetch<ModelOption[]>(`/workflows/${workflowId}/copilot/models`),
  });
  const choose = (id: string | null) => { close(); void pick(id); };
  const missing = chosen && ready.data && !ready.data.some((m) => m.id === chosen);
  return (
    <>
      <p className="menu-heading">Model for this chat</p>
      <button type="button" role="menuitemradio" aria-checked={!chosen} disabled={busy} onClick={() => choose(null)}>The project's choice</button>
      {ready.isPending && <p className="menu-note muted small" role="status">Checking which models are set up…</p>}
      {ready.error && <p className="menu-note error-text small">Could not list the models: {(ready.error as Error).message}</p>}
      {(ready.data ?? []).map((m) => (
        <button type="button" role="menuitemradio" key={m.id} aria-checked={chosen === m.id} disabled={busy}
          title={m.id} onClick={() => choose(m.id)}>
          <span className="model-name">{m.label}</span><span className="muted small">{m.provider}</span>
        </button>
      ))}
      {missing && (
        <button type="button" role="menuitemradio" aria-checked disabled title={chosen}>
          <span className="model-name">{chosen.slice(chosen.indexOf(":") + 1)}</span><span className="warn-text small">not set up now</span>
        </button>
      )}
      {ready.data?.length === 0 && <p className="menu-note muted small">No other model is set up yet.</p>}
      <hr />
      <Link role="menuitem" to="/settings/models" data-testid="copilot-model-setup" onClick={close}>Set up more models…</Link>
    </>
  );
}
