/** A prompt setting's link to one of the project's saved prompts (AIQ-10). Unlinked, a menu offers the saved prompts;
 * linking copies the prompt's newest text into the block (its own text, the fallback) and names the prompt with the
 * label "latest". Linked, it shows the prompt and the label the block follows, the version that label points at now
 * (what test runs use) and that publishing copies it in; Unlink keeps the block's own text. */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { PromptDetail, PromptPage, PromptVersionOut } from "../api/generated";
import { useEditor } from "../editor/store";
import { findElement, type IRNode } from "../ir/model";
import { promptsBase } from "../settings/PromptsSettings";

export interface PromptLink { name: string; label?: string; version?: number | null }

/** The block's link for `field`, if any. Pure. */
export function linkOf(node: IRNode | undefined, field: string): PromptLink | undefined {
  const all = (node as { prompts?: Record<string, PromptLink> } | undefined)?.prompts;
  return all?.[field];
}

/** The version a label points at in a prompt (undefined: the prompt has no such label). Pure. */
export function versionOf(p: Pick<PromptDetail, "latest" | "labels">, label: string): number | undefined {
  return label === "latest" ? p.latest : p.labels[label];
}

export function useLinkedPrompt(nodeId: string | undefined, field: string) {
  return useEditor((s) => (s.wf && nodeId ? linkOf(findElement(s.wf, nodeId) as IRNode | undefined, field) : undefined));
}

export function SavedPrompt({ nodeId, field, disabled }: { nodeId: string; field: string; disabled?: boolean }) {
  const link = useLinkedPrompt(nodeId, field);
  const [choosing, setChoosing] = useState(false);
  if (link) return <LinkedPrompt nodeId={nodeId} field={field} link={link} disabled={disabled} />;
  if (disabled) return null;
  if (!choosing) {
    return (
      <div className="saved-prompt">
        <button type="button" className="link small" onClick={() => setChoosing(true)}
          title="Take the text from one of the project's saved prompts (Settings › Prompts)">Use a saved prompt…</button>
      </div>
    );
  }
  return <PromptChooser nodeId={nodeId} field={field} onClose={() => setChoosing(false)} />;
}

function PromptChooser({ nodeId, field, onClose }: { nodeId: string; field: string; onClose: () => void }) {
  const dispatch = useEditor((s) => s.dispatch);
  const list = useQuery({ queryKey: ["prompts"], queryFn: () => apiFetch<PromptPage>(`${promptsBase()}?limit=500`) });
  const items = list.data?.items ?? [];
  return (
    <div className="saved-prompt">
      {list.data && items.length === 0 ? (
        <span className="muted small">No saved prompts yet: add one in <Link to="/settings/prompts">Settings › Prompts</Link>.</span>
      ) : (
        <select aria-label={`use a saved prompt for ${field}`} value="" onChange={async (e) => {
          const name = e.target.value;
          if (!name) return;
          const p = await apiFetch<PromptDetail>(`${promptsBase()}/${encodeURIComponent(name)}`);
          dispatch([{ op: "UpdateNode", id: nodeId, patch: { prompts: { [field]: { name, label: "latest" } }, config: { [field]: p.text } } }]);
          onClose();
        }}>
          <option value="">Choose a saved prompt…</option>
          {items.map((p) => <option key={p.name} value={p.name}>{p.name}{p.description ? ` · ${p.description}` : ""}</option>)}
        </select>
      )}
      <button type="button" className="link small" onClick={onClose}>Cancel</button>
    </div>
  );
}

function LinkedPrompt({ nodeId, field, link, disabled }: { nodeId: string; field: string; link: PromptLink; disabled?: boolean }) {
  const dispatch = useEditor((s) => s.dispatch);
  const detail = useQuery({
    queryKey: ["prompts", link.name],
    queryFn: () => apiFetch<PromptDetail>(`${promptsBase()}/${encodeURIComponent(link.name)}`),
  });
  const label = link.label ?? "latest";
  const number = detail.data ? versionOf(detail.data, label) : undefined;
  const version = useQuery({
    queryKey: ["prompts", link.name, "version", number], enabled: number !== undefined,
    queryFn: () => apiFetch<PromptVersionOut>(`${promptsBase()}/${encodeURIComponent(link.name)}/versions/${number}`),
  });
  const patch = (p: Record<string, unknown>) => dispatch([{ op: "UpdateNode", id: nodeId, patch: p }]);
  const labels = detail.data ? ["latest", ...Object.keys(detail.data.labels).sort()] : ["latest"];
  if (!labels.includes(label)) labels.push(label);
  return (
    <div className="saved-prompt" aria-label="saved prompt">
      <span>From the saved prompt <Link to="/settings/prompts"><code>{link.name}</code></Link></span>
      <select aria-label="prompt label" value={label} disabled={disabled}
        onChange={(e) => patch({ prompts: { [field]: { label: e.target.value } } })}>
        {labels.map((l) => <option key={l} value={l}>{l}</option>)}
      </select>
      {!disabled && (
        <button type="button" className="link small" onClick={() => patch({ prompts: { [field]: null } })}
          title="Keep the block's own text and stop following the saved prompt">Unlink</button>
      )}
      <p className="muted small" role="note">
        {detail.isError ? "This prompt is not in the project: runs use the block's own text, and publishing is refused."
          : number === undefined ? (detail.data ? `The prompt has no label ${label}: runs use the block's own text.` : "")
            : `Test runs use version ${number}; publishing copies it into the workflow.`}
      </p>
      {version.data && <pre className="mono small prompt-text" aria-label="the saved prompt's text">{version.data.text}</pre>}
    </div>
  );
}
