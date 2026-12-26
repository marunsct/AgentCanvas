/** Saved prompts (AIQ-10): the project's prompts, each with numbered versions that never change and labels
 * (production, staging …) that point at a version. A block's prompt setting can take one by name and label: test runs
 * of the draft use the version the label points at, and publishing copies that text into the block, so what is live
 * changes only when it is published again. Here: the list, a prompt's versions, its labels, a diff of two versions
 * and where it is used. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type {
  PromptDetail, PromptDiffOut, PromptOut, PromptPage, PromptUsageOut, PromptVersionOut, PromptVersionPage,
} from "../api/generated";
import { PROJECT_ID } from "../api/queries";
import { useCan } from "../api/session";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import { useUnsaved } from "./useUnsaved";

export const promptsBase = () => `/projects/${PROJECT_ID}/prompts`;
const NAME = /^[a-z0-9][a-z0-9_-]{0,62}$/;
const LABEL = /^[a-z][a-z0-9-]{0,30}$/;

/** A diff line's kind, for its colour: added, removed, a header, or unchanged. */
export function lineKind(line: string): "add" | "del" | "head" | "same" {
  if (line.startsWith("+++") || line.startsWith("---") || line.startsWith("@@")) return "head";
  if (line.startsWith("+")) return "add";
  if (line.startsWith("-")) return "del";
  return "same";
}

export function PromptsSettings() {
  const canBuild = useCan("builder");
  const list = useQuery({ queryKey: ["prompts"], queryFn: () => apiFetch<PromptPage>(`${promptsBase()}?limit=500`) });
  const [open, setOpen] = useState<string | null>(null);
  const items: PromptOut[] = list.data?.items ?? [];
  const [edited, setEdited] = useState(false); // the open prompt's text
  const [started, setStarted] = useState(false); // a new prompt's
  useUnsaved(edited || started, "Discard your prompt text?");
  const show = async (name: string | null) => {
    if (!edited || await confirmDialog({
      title: `Discard your changes to ${open}?`, body: "They are not saved as a version yet.", confirm: "Discard changes", cancel: "Keep editing", danger: true,
    })) setOpen(name);
  };
  return (
    <section className="settings-card prompts" aria-label="prompts">
      <h2>Prompts</h2>
      <p className="muted small">
        Instructions for AI steps and agents, saved once and used by any workflow of the project. Each save is a new
        version; a label such as <code>production</code> points at the version blocks should use. Test runs use the
        version a label points at now; publishing copies that text into the workflow, so what is live only changes
        when you publish again.
      </p>
      <QueryStatus q={list} what="the project's prompts" />
      {list.data && items.length === 0 && <p className="empty-state">No saved prompts yet.</p>}
      {items.length > 0 && (
        <table className="table">
          <thead><tr><th>Name</th><th>Description</th><th>Newest</th><th>Labels</th><th aria-label="actions" /></tr></thead>
          <tbody>
            {items.map((p) => (
              <tr key={p.name} className={open === p.name ? "selected" : ""}>
                <td><code>{p.name}</code></td>
                <td className="muted">{p.description}</td>
                <td>v{p.latest}</td>
                <td>{Object.entries(p.labels).map(([l, v]) => <span key={l} className="chip">{l} → v{v}</span>)}</td>
                <td className="actions">
                  <button type="button" className="link small" aria-label={`open ${p.name}`}
                    onClick={() => void show(open === p.name ? null : p.name)}>{open === p.name ? "Close" : "Open"}</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {open && <PromptPanel key={open} name={open} canBuild={canBuild} onGone={() => setOpen(null)} onEdited={setEdited} />}
      {canBuild ? <NewPrompt onMade={(name) => { if (!edited) setOpen(name); }} onStarted={setStarted} /> : <p className="muted small">Your role can see the prompts; a builder or admin can change them.</p>}
    </section>
  );
}

function NewPrompt({ onMade, onStarted }: { onMade: (name: string) => void; onStarted: (yes: boolean) => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [description, setDescription] = useState("");
  useEffect(() => { onStarted(Boolean(text.trim())); }, [text, onStarted]);
  const make = useMutation({
    mutationFn: () => apiFetch<PromptDetail>(promptsBase(), { method: "POST", json: { name, text, description } }),
    onSuccess: (p) => {
      toast(`Saved ${p.name}`);
      setName(""); setText(""); setDescription("");
      void qc.invalidateQueries({ queryKey: ["prompts"] });
      onMade(p.name);
    },
  });
  return (
    <form className="stack gap" aria-label="new prompt" onSubmit={(e) => { e.preventDefault(); make.mutate(); }}>
      <h3>New prompt</h3>
      <div className="row gap wrap">
        <input aria-label="prompt name" placeholder="support-triage" className="mono" value={name} autoComplete="off"
          onChange={(e) => setName(e.target.value.toLowerCase().replace(/[^a-z0-9_-]/g, "-"))} />
        <input aria-label="prompt description" placeholder="What it is for (optional)" value={description}
          onChange={(e) => setDescription(e.target.value)} />
      </div>
      <textarea aria-label="prompt text" rows={5} value={text} spellCheck={false}
        placeholder="Sort this ticket by urgency: {{ state.ticket }}" onChange={(e) => setText(e.target.value)} />
      <div className="row gap">
        <button type="submit" className="primary" disabled={!NAME.test(name) || !text.trim() || make.isPending}>Save prompt</button>
      </div>
      {make.error && <p className="error-text small" role="alert">Could not save the prompt: {(make.error as Error).message}</p>}
    </form>
  );
}

function PromptPanel({ name, canBuild, onGone, onEdited }: {
  name: string; canBuild: boolean; onGone: () => void; onEdited: (yes: boolean) => void;
}) {
  const qc = useQueryClient();
  const base = `${promptsBase()}/${encodeURIComponent(name)}`;
  const detail = useQuery({ queryKey: ["prompts", name], queryFn: () => apiFetch<PromptDetail>(base) });
  const versions = useQuery({
    queryKey: ["prompts", name, "versions"],
    queryFn: () => apiFetch<PromptVersionPage>(`${base}/versions?limit=200`),
  });
  const usage = useQuery({ queryKey: ["prompts", name, "usage"], queryFn: () => apiFetch<PromptUsageOut>(`${base}/usage`) });
  const [draft, setDraft] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [shown, setShown] = useState<number | null>(null);
  const [label, setLabel] = useState("");
  const [labelVersion, setLabelVersion] = useState<number | "">("");
  const [diff, setDiff] = useState<{ a: number; b: number } | null>(null);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["prompts"] });
  const text = draft ?? detail.data?.text ?? "";
  const edited = draft !== null && draft !== detail.data?.text;
  useEffect(() => { onEdited(edited); return () => onEdited(false); }, [edited, onEdited]);
  const all: PromptVersionOut[] = versions.data?.items ?? [];
  const save = useMutation({
    mutationFn: () => apiFetch<PromptVersionOut>(`${base}/versions`, { method: "POST", json: { text, message } }),
    onSuccess: (v) => { toast(`Saved version ${v.number} of ${name}`); setDraft(null); setMessage(""); refresh(); },
  });
  const point = useMutation({
    mutationFn: ({ l, v }: { l: string; v: number }) =>
      apiFetch(`${base}/labels/${encodeURIComponent(l)}`, { method: "PUT", json: { version: v } }),
    onSuccess: (_, { l, v }) => { toast(`${l} now points at version ${v}`); setLabel(""); setLabelVersion(""); refresh(); },
  });
  const unlabel = useMutation({
    mutationFn: (l: string) => apiFetch(`${base}/labels/${encodeURIComponent(l)}`, { method: "DELETE" }),
    onSuccess: () => refresh(),
  });
  const remove = useMutation({
    mutationFn: () => apiFetch(base, { method: "DELETE" }),
    onSuccess: () => {
      toast(`Deleted ${name}`);
      onGone();
      void qc.invalidateQueries({ queryKey: ["prompts"], exact: true });
      void qc.invalidateQueries({ queryKey: ["prompts", name], refetchType: "none" }); // gone: asking again answers 404
    },
  });
  const lines = useQuery({
    queryKey: ["prompts", name, "diff", diff?.a, diff?.b],
    queryFn: () => apiFetch<PromptDiffOut>(`${base}/diff?a=${diff?.a}&b=${diff?.b}`),
    enabled: diff !== null,
  });
  const p = detail.data;
  const viewing = shown === null ? null : all.find((v) => v.number === shown);
  return (
    <div className="prompt-panel stack gap" aria-label={`prompt ${name}`}>
      <QueryStatus q={detail} what="the prompt" />
      {p && (
        <>
          <h3><code>{p.name}</code> <span className="muted small">newest: v{p.latest}</span></h3>
          {p.description && <p className="muted small">{p.description}</p>}
          <label className="stack">
            <span>{canBuild ? "Text (saving makes a new version)" : "Text of the newest version"}</span>
            <textarea aria-label={`${name} text`} rows={8} value={text} disabled={!canBuild} spellCheck={false}
              onChange={(e) => setDraft(e.target.value)} />
          </label>
          {canBuild && (
            <div className="row gap wrap">
              <input aria-label="what changed" placeholder="What changed (optional)" value={message}
                onChange={(e) => setMessage(e.target.value)} />
              <button type="button" className="primary" disabled={!edited || !text.trim() || save.isPending}
                onClick={() => save.mutate()}>Save version {p.latest + 1}</button>
            </div>
          )}
          {save.error && <p className="error-text small" role="alert">Could not save the version: {(save.error as Error).message}</p>}

          <h4>Labels</h4>
          <p className="muted small">Blocks that name a label use the version it points at. Moving a label back is a rollback for test runs; publish again to change what is live.</p>
          <ul className="plain">
            <li><span className="chip">latest</span> → v{p.latest} <span className="muted small">(always the newest)</span></li>
            {Object.entries(p.labels).map(([l, v]) => (
              <li key={l}><span className="chip">{l}</span> → v{v}{canBuild && (
                <button type="button" className="link small" aria-label={`remove label ${l}`}
                  onClick={async () => {
                    if (await confirmDialog({ title: `Remove the label ${l}?`, body: "Blocks that name it use their own text until it is set again, and cannot be published.", confirm: "Remove", danger: true })) unlabel.mutate(l);
                  }}>Remove</button>
              )}</li>
            ))}
          </ul>
          {unlabel.error && <p className="error-text small" role="alert">Could not remove the label: {(unlabel.error as Error).message}</p>}
          {canBuild && (
            <form className="row gap wrap" aria-label="point a label" onSubmit={(e) => {
              e.preventDefault();
              if (LABEL.test(label) && label !== "latest" && labelVersion !== "") point.mutate({ l: label, v: labelVersion });
            }}>
              <input aria-label="label" placeholder="production" className="mono" value={label}
                onChange={(e) => setLabel(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-"))} />
              <select aria-label="label version" value={labelVersion} onChange={(e) => setLabelVersion(e.target.value ? Number(e.target.value) : "")}>
                <option value="">— version —</option>
                {all.map((v) => <option key={v.number} value={v.number}>v{v.number}{v.message ? ` · ${v.message}` : ""}</option>)}
              </select>
              <button type="submit" disabled={!LABEL.test(label) || label === "latest" || labelVersion === "" || point.isPending}>Point the label</button>
            </form>
          )}
          {point.error && <p className="error-text small" role="alert">Could not move the label: {(point.error as Error).message}</p>}

          <h4>Versions</h4>
          <QueryStatus q={versions} what="the versions" />
          <table className="table">
            <thead><tr><th>Version</th><th>What changed</th><th>Labels</th><th>Saved</th><th aria-label="actions" /></tr></thead>
            <tbody>
              {all.map((v) => (
                <tr key={v.number}>
                  <td>v{v.number}</td>
                  <td className="muted">{v.message}</td>
                  <td>{v.labels.map((l) => <span key={l} className="chip">{l}</span>)}</td>
                  <td className="muted small">{new Date(v.created_at).toLocaleString()}</td>
                  <td className="actions">
                    <span className="row gap">
                      <button type="button" className="link small" aria-label={`show v${v.number}`}
                        onClick={() => setShown(shown === v.number ? null : v.number)}>Show</button>
                      {v.number > 1 && (
                        <button type="button" className="link small" aria-label={`compare v${v.number - 1} and v${v.number}`}
                          onClick={() => setDiff({ a: v.number - 1, b: v.number })}>Changes</button>
                      )}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {viewing && <pre className="mono small prompt-text" aria-label={`text of v${viewing.number}`}>{viewing.text}</pre>}
          {diff && (
            <div aria-label="changes">
              <p className="small">Changes from v{diff.a} to v{diff.b}</p>
              <QueryStatus q={lines} what="the changes" />
              {lines.data && (lines.data.lines.length === 0
                ? <p className="muted small">The same text.</p>
                : <pre className="mono small prompt-text diff">{lines.data.lines.map((l, i) => <div key={i} className={`diff-${lineKind(l)}`}>{l}</div>)}</pre>)}
            </div>
          )}

          <h4>Where it is used</h4>
          <QueryStatus q={usage} what="where it is used" />
          {usage.data && usage.data.drafts.length === 0 && usage.data.deployments.length === 0 && <p className="muted small">No workflow uses it yet.</p>}
          <ul className="plain">
            {usage.data?.drafts.map((d) => (
              <li key={d.workflow_id}>
                <Link to={`/workflows/${d.workflow_id}`}>{d.workflow_name}</Link> (draft):{" "}
                {d.blocks.map((b) => `${b.block} (${b.label})`).join(", ")}
              </li>
            ))}
            {usage.data?.deployments.map((d) => (
              <li key={d.deployment_id}>
                {d.workflow_name} v{d.semver} in {d.environment}: published with version {d.versions.join(", ")}
              </li>
            ))}
          </ul>
          {canBuild && (
            <div className="row gap">
              <button type="button" className="link danger small" aria-label={`delete ${name}`} disabled={remove.isPending}
                onClick={async () => {
                  if (await confirmDialog({ title: `Delete the prompt ${name}?`, body: "Every version goes. Published workflows keep their own copy of the text.", confirm: "Delete", danger: true })) remove.mutate();
                }}>Delete prompt</button>
            </div>
          )}
          {remove.error && <p className="error-text small" role="alert">Could not delete the prompt: {(remove.error as Error).message}</p>}
        </>
      )}
    </div>
  );
}
