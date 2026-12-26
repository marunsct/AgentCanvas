/** A template before it becomes a workflow: what it does, its steps in run order, and what it needs (a model, tools,
 * app connectors, knowledge, people who approve, secrets) — then "Use this template". */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { KnowledgeBaseOut, ModelHealth } from "../api/generated";
import { PROJECT_ID } from "../api/queries";
import type { TemplateInfo } from "../api/types";
import { categoryOf } from "./gallery";
import { ModelGate } from "./ModelGate";

/** The lines of "What it needs", each a label and what to know about it. Pure. */
export function needsLines(t: Pick<TemplateInfo, "needs" | "kit" | "sample_input">, defaultModel: string | null): { label: string; text: string; to?: string }[] {
  const n = t.needs ?? {};
  const own = n.models ?? [];
  const out: { label: string; text: string; to?: string }[] = [];
  if (own.length) {
    out.push(defaultModel
      ? { label: "Model", text: `your project's model, ${defaultModel} (in place of ${own.join(", ")})`, to: "/settings/models" }
      : { label: "Model", text: `${own.join(", ")} — a key for ${providers(own)}, or set up your own model`, to: "/settings/models" });
  }
  if (n.tools?.length) out.push({ label: "Tools", text: n.tools.join(", ") });
  if (n.connectors?.length) out.push({ label: "App connectors", text: `${n.connectors.join(", ")} — set their addresses on the block` });
  if (n.knowledge?.includes("a knowledge base")) out.push({ label: "Knowledge", text: "a knowledge base with your documents", to: "/knowledge" });
  if (n.knowledge?.includes("memory")) out.push({ label: "Memory", text: "remembers facts per user between runs", to: "/memory" });
  if (n.approvals) out.push({ label: "People", text: `${n.approvals} step${n.approvals === 1 ? "" : "s"} wait for a person to approve or answer (Run tab or Inbox)` });
  if (n.secrets?.length) out.push({ label: "Secrets", text: n.secrets.join(", "), to: "/settings/secrets" });
  if (n.actions?.length) out.push({ label: "Does", text: `${sentence(n.actions)} — dry runs and saved tests only show what it would do` });
  if (n.connections?.length) out.push({ label: "Set up first", text: n.connections.join("; "), to: "/settings/action-connections" });
  if (n.apps?.length) out.push({ label: "Business apps", text: `${n.apps.join(", ")} — switched on and connected in Settings › Connectors`, to: "/settings/connectors" });
  if (n.setup?.length) out.push({ label: "Also", text: n.setup.join("; ") });
  if (t.kit?.length) out.push({ label: "Also adds", text: t.kit.join(", ") });
  if (t.sample_input) out.push({ label: "Sample input", text: "included, to try it right away" });
  return out;
}

/** "sends an e-mail and adds a row" from ["sends an e-mail", "adds a row"], with a capital first letter. */
const sentence = (parts: string[]) => {
  const text = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : parts[0];
  return text[0].toUpperCase() + text.slice(1);
};

/** The card's one line about what a template needs set up before it can do its real work (null: nothing). */
export function setupNote(t: Pick<TemplateInfo, "needs">): string | null {
  const n = t.needs ?? {};
  const named = (n.connections ?? []).map((c) => c.match(/^'([^']+)': (.+)$/)).filter((m) => m !== null)
    .map((m) => `${m[2].replace(/^an? /, "")} (${m[1]})`);
  const parts = [...named, ...(n.apps?.length ? [`${n.apps.join(" and ")} connected`] : [])];
  if (parts.length) return `Needs ${parts.join(", ")}`;
  return n.actions?.length ? `${sentence(n.actions.map((a) => a.replace(/ \(after a person approves\)$/, "")))}` : null;
}

const providers = (models: string[]) => [...new Set(models.map((m) => m.split(":")[0]))].join(" and ");

export function TemplatePreview({ template: t, defaultModel, ready, health, busy, error, onUse, onClose }: {
  template: TemplateInfo; defaultModel: string | null; ready: boolean | undefined; health?: ModelHealth; busy: boolean; error?: Error | null;
  onUse: () => void; onClose: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [anyway, setAnyway] = useState(false);
  useEffect(() => {
    const before = document.activeElement;
    // the button is at the end: going to it must not scroll a long preview's title and steps out of sight
    const find = (what: string) => box.current?.querySelector<HTMLElement>(what);
    (find("button.primary, a.primary") ?? find("button"))?.focus({ preventScroll: true });
    return () => { if (before instanceof HTMLElement) before.focus(); };
  }, []);
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") { e.stopPropagation(); onClose(); }
    if (e.key !== "Tab" || !box.current) return; // keep focus inside the dialog
    const all = [...box.current.querySelectorAll<HTMLElement>("a, button")].filter((el) => !el.hasAttribute("disabled"));
    const [first, last] = [all[0], all[all.length - 1]];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  const steps = t.steps ?? [];
  // a knowledge base it searches that the project does not have: its first run fails, so it is said here, not there
  const bases = t.needs?.knowledge_bases ?? [];
  const kbs = useQuery({
    queryKey: ["knowledge", PROJECT_ID], enabled: bases.length > 0,
    queryFn: () => apiFetch<KnowledgeBaseOut[]>(`/projects/${PROJECT_ID}/knowledge`),
  });
  const lacking = kbs.data ? bases.filter((b) => !kbs.data.some((k) => k.name === b)) : [];
  const lines = needsLines(t, defaultModel);
  const gated = ready === false && !anyway && (t.needs?.models?.length ?? 0) > 0;
  return (
    <div className="dialog-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} className="dialog template-preview" role="dialog" aria-modal="true" aria-labelledby="tpl-title"
        onKeyDown={onKey} data-testid="template-preview">
        <span className="card-kicker">{categoryOf(t)}{t.difficulty ? ` · ${t.difficulty}` : ""}</span>
        <h2 id="tpl-title">{t.name}</h2>
        <p className="dialog-body">{t.description}</p>
        {steps.length > 0 && (
          <>
            <h3>Steps</h3>
            <ol className="tpl-steps" data-testid="template-steps">
              <li className="muted">▶ Start</li>
              {steps.map((s, i) => (
                <li key={i}><b>{s.name}</b> <span className="muted small">{s.block}</span>{s.pauses && <span className="badge warn">asks a person</span>}</li>
              ))}
              <li className="muted">■ Finish</li>
            </ol>
          </>
        )}
        {lines.length > 0 && (
          <>
            <h3>What it needs</h3>
            <dl className="tpl-needs" data-testid="template-needs">
              {lines.map((l) => (
                <div key={l.label}><dt>{l.label}</dt><dd>{l.text}{l.to && <> · <Link to={l.to}>open</Link></>}</dd></div>
              ))}
            </dl>
          </>
        )}
        {lacking.length > 0 && (
          <p className="warn-text small" role="note" data-testid="template-no-knowledge">
            This project has no knowledge base named “{lacking.join("”, “")}” yet, and a run stops without it. Make one, or load
            the sample, on the <Link to="/knowledge">Knowledge page</Link>; or choose another in the search step.
          </p>
        )}
        {gated
          ? <ModelGate what="This template" health={health} anyway="Use it anyway" onCancel={onClose} stay
              onAnyway={() => { setAnyway(true); onUse(); }} />
          : (
            <div className="dialog-actions">
              {error && <p className="error-text small" role="alert">{error.message}</p>}
              <button type="button" className="cancel" onClick={onClose}>Cancel</button>
              <button type="button" className="primary" disabled={busy} onClick={onUse} data-testid="use-template">Use this template</button>
            </div>
          )}
      </div>
    </div>
  );
}
