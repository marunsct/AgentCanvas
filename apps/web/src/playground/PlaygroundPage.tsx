/** Playground (S31): chat with a model and its instructions before building anything; then make it a workflow. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { apiFetch } from "../api/client";
import { postStream } from "../run/sse";
import { Markdown } from "../ui/Markdown";
import { PROJECT_ID, useModelHealth, useModels, useSetup, useWorkspaceCatalog } from "../api/queries";
import { ModelPicker } from "../ui/ModelPicker";
import { ModelStatus } from "../ui/ModelStatus";
import { PageHeader } from "../ui/PageHeader";
import { type Me, useMay, useMe } from "../api/session";
import { useT } from "../i18n";
import { takesTemperature } from "./playground";
import { ErrorWithHelp } from "../run/RunError";

interface ToolCall { name: string; args: Record<string, unknown>; result: string }
interface Turn { role: "user" | "assistant"; content: string; tools?: ToolCall[] }

/** What is kept of the page: the conversation and what it was held with. */
interface Kept {
  turns: Turn[]; draft: string; model: string; system: string; tools: string[]; name: string; temperature: number | null;
}
const NEW: Kept = { turns: [], draft: "", model: "", system: "You are a helpful assistant.", tools: [], name: "My assistant", temperature: null };

/** The conversation without a last message nothing answered (it failed, was stopped, or the page was left): that one
 * goes back into the box, or sending it again would put it in the conversation twice. Pure. */
export function unanswered<T extends { turns: Turn[]; draft: string }>(kept: T): T {
  const last = kept.turns.at(-1);
  return last?.role === "user" ? { ...kept, turns: kept.turns.slice(0, -1), draft: kept.draft || last.content } : kept;
}

// the conversation is kept while the app is open in this tab (moving to another page and back keeps it), for the
// person, organisation and project it was held in: after signing in again as someone else, or in another
// organisation, it is not shown, nor sent to that organisation's model with the next message
const KEY = "agentcanvas.playground";
const keyFor = (me: Me) => `${KEY}:${me.org_id}:${me.id}:${PROJECT_ID}`;
function remembered(key: string): Kept {
  try {
    for (const k of Object.keys(sessionStorage)) if ((k === KEY || k.startsWith(`${KEY}:`)) && k !== key) sessionStorage.removeItem(k);
    const kept = JSON.parse(sessionStorage.getItem(key) ?? "{}") as Partial<Kept> | Turn[];
    return unanswered({ ...NEW, ...(Array.isArray(kept) ? { turns: kept } : kept) }); // a list: the conversation alone, as it was kept at first
  } catch { return NEW; }
}

export function PlaygroundPage() {
  const setup = useSetup();
  const models = useModels();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const defaultModel = setup.data?.default_model?.model ?? "";
  const key = keyFor(useMe((st) => st.me));
  const t = useT();
  const mayBuild = useMay("workflow.edit");
  const mayRun = useMay("run.start");
  const [start] = useState(() => remembered(key));
  const [model, setModel] = useState(start.model);  // "" = the project's default model
  const health = useModelHealth(model || null, Boolean(model || defaultModel)); // can it answer, before chatting
  const [system, setSystem] = useState(start.system);
  const [turns, setTurns] = useState<Turn[]>(start.turns);
  const [draft, setDraft] = useState(start.draft);
  const [name, setName] = useState(start.name);
  const [temperature, setTemperature] = useState<number | null>(start.temperature); // null = the model's (or project's) own
  const [tools, setTools] = useState<string[]>(start.tools); // import paths of the workspace tools the model may call
  const [keptAs, setKeptAs] = useState(key);
  if (keptAs !== key) { // the session changed under the page
    const own = remembered(key);
    setKeptAs(key);
    setTurns(own.turns);
    setDraft(own.draft);
    setModel(own.model);
    setSystem(own.system);
    setName(own.name);
    setTemperature(own.temperature);
    setTools(own.tools);
  }
  const [live, setLive] = useState("");
  const [liveTools, setLiveTools] = useState<ToolCall[]>([]);
  const catalog = useWorkspaceCatalog();
  const stream = useRef<AbortController | null>(null);
  useEffect(() => () => stream.current?.abort(), []); // leaving the page: the model stopped being asked for nothing
  useEffect(() => {
    const kept: Kept = { turns, draft, model, system, tools, name, temperature };
    try { sessionStorage.setItem(keptAs, JSON.stringify(kept)); } catch { /* not kept */ }
  }, [keptAs, turns, draft, model, system, tools, name, temperature]);
  const chosen = model || undefined;
  const sampling = takesTemperature(models.data, model || defaultModel);
  const temp = sampling && temperature !== null ? temperature : undefined; // sent only when the model takes one
  const conversation = useRef(0); // bumped by Clear: a reply to an earlier conversation is dropped

  // a message nothing answered goes back into the box, to be changed or sent again
  const takeBack = (messages: Turn[], mine: number) => {
    if (mine !== conversation.current) return;
    setTurns(messages.slice(0, -1));
    setDraft((d) => d || messages[messages.length - 1].content);
  };

  const send = useMutation({
    // the answer streams in as it is written; Stop keeps what came so far
    mutationFn: async ({ messages, conversation: mine }: { messages: Turn[]; conversation: number }) => {
      const ctl = (stream.current = new AbortController());
      let reply = "";
      const calls: ToolCall[] = [];
      let failure: Error | null = null;
      try {
        await postStream(`/projects/${PROJECT_ID}/playground/chat/stream`, { messages: messages.map(({ role, content }) => ({ role, content })), system_prompt: system, model: chosen, temperature: temp, tools }, (raw) => {
          const e = raw as unknown as { type: string; text?: string; reply?: string; message?: string } & Partial<ToolCall>;
          if (e.type === "tool") {
            calls.push({ name: e.name ?? "", args: e.args ?? {}, result: e.result ?? "" });
            if (mine === conversation.current) setLiveTools([...calls]);
          }
          if (e.type === "delta" && e.text) { reply += e.text; if (mine === conversation.current) setLive(reply); }
          if (e.type === "error") failure = new Error(e.message ?? "the model call failed");
        }, ctl.signal);
      } catch (err) {
        if (!ctl.signal.aborted) failure = err as Error;
      } finally {
        setLive("");
        setLiveTools([]);
        stream.current = null;
      }
      if ((reply || calls.length) && mine === conversation.current) {
        const content = reply + (ctl.signal.aborted ? " …(stopped)" : "");
        setTurns((t) => [...t, { role: "assistant", content, ...(calls.length ? { tools: calls } : {}) }]);
      } else if (failure || ctl.signal.aborted) takeBack(messages, mine);
      if (failure) throw failure as Error;
    },
  });
  const make = useMutation({
    mutationFn: () => apiFetch<{ id: string }>(`/projects/${PROJECT_ID}/playground/workflow`, {
      method: "POST", json: { name: name.trim() || "My assistant", system_prompt: system, model: chosen, temperature: temp, tools },
    }),
    onSuccess: (wf) => {
      void qc.invalidateQueries({ queryKey: ["workflows"] });
      navigate(`/workflows/${wf.id}`);
    },
  });
  const submit = () => {
    const text = draft.trim();
    if (!text || send.isPending || !mayRun) return;
    const next: Turn[] = [...turns, { role: "user", content: text }];
    setTurns(next);
    setDraft("");
    send.mutate({ messages: next, conversation: conversation.current });
  };

  return (
    <div className="page playground" data-testid="playground">
      <PageHeader title="Playground" description={<>Try a model and its instructions in a chat. When the answers look right, make it a workflow: you get one AI agent
        with these instructions and this model, ready to add tools, approvals and more steps.</>} />
      <div className="playground-grid">
        <section className="stack">
          <label htmlFor="pg-model">Model</label>
          <ModelPicker id="pg-model" label="Model" value={model} onChange={setModel}
            project={defaultModel ? `Project default (${defaultModel})` : "Project default (not set yet)"} />
          <ModelStatus health={health.data} />
          {!defaultModel && !model && setup.data && (
            <p className="small muted">No default model yet: <Link to="/settings/models">choose one</Link> or pick a model above.</p>
          )}
          <label htmlFor="pg-temperature">Temperature</label>
          <div className="row gap">
            <input id="pg-temperature" type="range" min={0} max={2} step={0.1} disabled={!sampling}
              value={temperature ?? 1} aria-valuetext={temperature === null ? "the model's default" : String(temperature)}
              onChange={(e) => setTemperature(Number(e.target.value))} />
            <span className="small" data-testid="pg-temperature-value">{!sampling || temperature === null ? "default" : temperature.toFixed(1)}</span>
            {sampling && temperature !== null && <button type="button" className="small" onClick={() => setTemperature(null)}>Reset</button>}
          </div>
          <p className="small muted">
            {sampling
              ? "Lower answers more predictably, higher more varied. Default: the model's own, or the project's setting."
              : "This model takes no temperature: it always uses its own sampling."}
          </p>
          <ToolPicker tools={catalog.data?.tools ?? []} picked={tools} onChange={setTools} />
          <label htmlFor="pg-system">Instructions</label>
          <textarea id="pg-system" rows={8} value={system} onChange={(e) => setSystem(e.target.value)}
            placeholder="Who the assistant is and how it answers" />
          <label htmlFor="pg-name">Workflow name</label>
          <input id="pg-name" value={name} onChange={(e) => setName(e.target.value)} />
          <button type="button" className="primary" data-testid="pg-make" disabled={make.isPending || !mayBuild}
            aria-describedby={mayBuild ? undefined : "pg-make-refused"} onClick={() => make.mutate()}>
            Make it a workflow</button>
          {!mayBuild && <p id="pg-make-refused" className="small muted">{t("playground.mayNotBuild")}</p>}
          {make.error && <p className="error-text" role="alert">{(make.error as Error).message}</p>}
        </section>
        <section className="chat">
          <div className="chat-log" role="log" aria-live="polite" aria-label="Conversation" data-testid="pg-log">
            {turns.length === 0 && <p className="muted small empty-hint">Write a message to try the model with these instructions.</p>}
            {turns.map((t, i) => (
              <div key={i} className={`bubble ${t.role === "user" ? "human" : "ai"}`}>
                {t.tools && <ToolCalls calls={t.tools} />}
                {t.role === "user" ? t.content : <Markdown text={t.content} />}
              </div>
            ))}
            {send.isPending && (live
              ? <div className="bubble ai">{liveTools.length > 0 && <ToolCalls calls={liveTools} />}<div className="streaming"><Markdown text={live} /></div></div>
              : <div className="bubble ai" aria-label="Writing an answer">{liveTools.length > 0 && <ToolCalls calls={liveTools} />}…</div>)}
          </div>
          {send.error && <ErrorWithHelp error={send.error} />}
          <form className="row gap" onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <label htmlFor="pg-input" className="visually-hidden">Your message</label>
            <input id="pg-input" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Ask something…" />
            {send.isPending
              ? <button type="button" onClick={() => stream.current?.abort()}>■ Stop</button>
              : <button type="submit" className="primary" disabled={!draft.trim() || !mayRun} aria-describedby={mayRun ? undefined : "pg-send-refused"}>Send</button>}
            <button type="button" onClick={() => { conversation.current += 1; setTurns([]); send.reset(); }}
              disabled={turns.length === 0 || send.isPending}>Clear</button>
          </form>
          {!mayRun && <p id="pg-send-refused" className="small muted">{t("playground.mayNotRun")}</p>}
        </section>
      </div>
    </div>
  );
}

/** The workspace tools the model may call in this chat (they run for real: the page says so). */
function ToolPicker({ tools, picked, onChange }: {
  tools: { name: string; import_path: string; description: string }[]; picked: string[]; onChange: (p: string[]) => void;
}) {
  if (tools.length === 0) return null;
  return (
    <fieldset className="pg-tools" data-testid="pg-tools">
      <legend>Tools</legend>
      {tools.map((t) => (
        <label key={t.import_path} className="row gap small" title={t.description}>
          <input type="checkbox" checked={picked.includes(t.import_path)}
            onChange={(e) => onChange(e.target.checked ? [...picked, t.import_path] : picked.filter((p) => p !== t.import_path))} />
          <span>{t.name}{t.description && <span className="muted"> · {t.description}</span>}</span>
        </label>
      ))}
      <p className="small muted">Picked tools run for real, with the workspace's code. A workflow made from this chat gets them as Python tool blocks.</p>
    </fieldset>
  );
}

/** What the model called, and what came back, above its answer. */
function ToolCalls({ calls }: { calls: ToolCall[] }) {
  return (
    <div className="pg-calls" data-testid="pg-calls">
      {calls.map((c, i) => (
        <details key={i}>
          <summary>Called <code>{c.name}</code></summary>
          <pre className="small">{JSON.stringify(c.args)}{"\n→ "}{c.result}</pre>
        </details>
      ))}
    </div>
  );
}
