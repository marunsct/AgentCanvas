/** Choose a chat model: first the ones set up to answer here (a key, or a local server that lists them), then the
 * catalogue's that need a key or a server first, and "Other…" for any provider:model typed in. Optionally "the
 * project's model" as the first choice (value ""). Used on the model block and in the Playground. Once typed in,
 * the box stays open even when the text becomes a listed model's id (it used to close mid-word). */
import { useState } from "react";
import { useChatModels, useModels } from "../api/queries";

const OTHER = "__other";

export function ModelPicker({ id, value, onChange, label, disabled, project }: {
  id?: string;
  value: string; // provider:model, or "" for the project's model
  onChange: (model: string) => void;
  label: string;
  disabled?: boolean;
  project?: string; // the label of the "project's model" choice; omitted: there is none
}) {
  const ready = useChatModels();
  const catalog = useModels();
  const [typing, setTyping] = useState(false);
  const readyIds = new Set((ready.data ?? []).map((m) => m.id));
  const needsSetup = (catalog.data ?? []).filter((m) => m.provider !== "fake" && !readyIds.has(m.id));
  const listed = value === "" ? project !== undefined : readyIds.has(value) || needsSetup.some((m) => m.id === value);
  // while the lists load nothing is "listed" yet: the typed box waits for them rather than flash open and shut
  const loading = ready.isPending || catalog.isPending;
  const other = typing || (!loading && !listed);
  return (
    <>
      <select id={id} aria-label={label} disabled={disabled} value={other ? OTHER : value}
        onChange={(e) => {
          if (e.target.value === OTHER) { setTyping(true); return; }
          setTyping(false);
          onChange(e.target.value);
        }}>
        {project !== undefined && <option value="">{project}</option>}
        {loading && !listed && value && <option value={value}>{value}</option>}
        <optgroup label="Set up here">
          {(ready.data ?? []).map((m) => <option key={m.id} value={m.id} title={m.id}>{m.label} · {m.provider}</option>)}
          {ready.isPending && <option disabled value="__loading">Checking which models are set up…</option>}
          {ready.data?.length === 0 && <option disabled value="__none">None yet: add a key or start a local server</option>}
        </optgroup>
        {needsSetup.length > 0 && (
          <optgroup label="Needs a key or a server first">
            {needsSetup.map((m) => <option key={m.id} value={m.id} title={m.id}>{m.label} ({m.id}) · not set up</option>)}
          </optgroup>
        )}
        <option value={OTHER}>Other… (type provider:model)</option>
      </select>
      {other && (
        <input className="mono" aria-label={`${label} (typed)`} value={value} disabled={disabled} placeholder="provider:model"
          onChange={(e) => { setTyping(true); onChange(e.target.value); }} />
      )}
    </>
  );
}
