/** State designer (FR-STATE-01, M2-T8): channels with type, reducer, storage and visibility. */
import { useEffect, useRef, useState } from "react";
import { useManifests } from "../api/queries";
import type { NodeManifest } from "../api/types";
import { useEditor } from "../editor/store";
import { applyAll, type Command } from "../ir/commands";
import { schemaFor, typeLabel } from "../ir/files";
import { type Channel, nameProblem, type WF } from "../ir/model";

const TYPES = ["string", "number", "integer", "boolean", "array", "object", "file", "image"]; // file, image: G-5
const REDUCERS = ["replace", "append", "add_messages", "sum", "merge"] as const;
const IO = ["inout", "in", "out", "private"] as const;
const NAME = /^[a-z][a-z0-9_]{0,62}$/;
const NO_CHANNELS: Channel[] = [];
/** The conversation of a chat workflow: what an AI agent reads and adds to. */
export const CHAT_FIELD: Channel = { name: "messages", type: { type: "array" }, reducer: "add_messages", storage: "delta" };

/** A new data field and the edit that adds it: called `base`, or `base_2` and so on when that is taken. */
export function newField(channels: Channel[], base?: string, more: Partial<Channel> = {}): { field: Channel; add: Command } {
  let i = base ? 1 : channels.length + 1;
  const name = () => (base ? (i === 1 ? base : `${base}_${i}`) : `field_${i}`);
  while (channels.some((c) => c.name === name())) i++;
  const field = { name: name(), ...more };
  return { field, add: { op: "SetChannels", channels: [...channels, field] } };
}

type Json = Record<string, unknown>;
const isObject = (v: unknown): v is Json => Boolean(v) && typeof v === "object" && !Array.isArray(v);

/**
 * The edits that make the blocks (and the workflow's settings) that use the data field `from` use `to`: every
 * `state.<from>` in their texts (prompts, conditions), every setting that holds a field's name ("Save the reply in")
 * and the fields a Set values step fills. `manifests` say which settings those are.
 */
export function renameStateRefs(wf: WF, from: string, to: string, manifests: Map<string, NodeManifest> = new Map()): Command[] {
  const ref = new RegExp(`\\bstate\\.${from}\\b`, "g"); // names are identifiers: nothing to escape
  const name = (v: string) => (v === from ? to : v);
  const swap = (v: unknown, schema?: Json): unknown => {
    if (typeof v === "string") return schema?.format === "channel" ? name(v) : v.replace(ref, `state.${to}`);
    if (Array.isArray(v)) return v.map((x) => swap(x, schema?.items as Json | undefined));
    if (!isObject(v)) return v;
    const props = schema?.properties as Record<string, Json> | undefined;
    return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, swap(x, props?.[k] ?? (schema?.additionalProperties as Json | undefined))]));
  };
  const changed = <T extends { type: string; config?: unknown }>(el: T) => {
    const m = manifests.get(el.type);
    const before = (el.config ?? {}) as Json;
    let config: Json;
    if (el.type === "core.subgraph") {
      // its steps have data fields of their own; one that is passed in or out has the same name on both sides
      const inner = before.workflow as WF | undefined;
      const passed = [before.inputs, before.outputs].some((l) => Array.isArray(l) && l.includes(from));
      if (!passed || !inner?.state || inner.state.channels.some((c) => c.name === to)) return null;
      const list = (l: unknown) => (Array.isArray(l) ? l.map((x: string) => name(x)) : l);
      const renamed = { ...inner, state: { ...inner.state, channels: inner.state.channels.map((c) => ({ ...c, name: name(c.name) })) } };
      config = { ...before, workflow: applyAll(renamed, renameStateRefs(renamed, from, to, manifests)), inputs: list(before.inputs), outputs: list(before.outputs) };
    } else {
      config = swap(before, m?.config_schema as Json | undefined) as Json;
      for (const key of m?.channel_map_fields ?? []) { // the names are the keys (Set values)
        const map = config[key];
        if (isObject(map) && from in map) config[key] = Object.fromEntries(Object.entries(map).map(([k, x]) => [name(k), x]));
      }
    }
    return JSON.stringify(config) === JSON.stringify(before) ? null : { ...el, config };
  };
  const { input_channels, output_channels, trace_redact } = wf.settings;
  const patch: Json = {};
  for (const [key, list] of Object.entries({ input_channels, output_channels })) if (list?.includes(from)) patch[key] = list.map(name);
  // the old name stays hidden from traces too: it may also be a key inside an app's or a tool's answer
  if (trace_redact?.includes(from) && !trace_redact.includes(to)) patch.trace_redact = [...trace_redact, to];
  return [
    ...wf.nodes.map(changed).filter((n) => n !== null).map((node): Command => ({ op: "ReplaceNode", node })),
    ...wf.resources.map(changed).filter((r) => r !== null).map((resource): Command => ({ op: "ReplaceResource", resource })),
    ...(Object.keys(patch).length ? [{ op: "UpdateSettings", patch } as Command] : []),
  ];
}

export function StateDesigner() {
  const channels = useEditor((s) => s.wf?.state.channels ?? NO_CHANNELS);
  const dispatch = useEditor((s) => s.dispatch);
  const manifests = useManifests();
  // a renamed channel the blocks still refer to by its old name: offer to update them
  const [renamed, setRenamed] = useState<{ from: string; to: string; count: number } | null>(null);
  const commit = (next: Channel[], debounceMs = 0) => dispatch([{ op: "SetChannels", channels: next }], { debounceMs });
  const rename = (i: number, to: string) => {
    const from = channels[i].name;
    edit(i, { name: to });
    const wf = useEditor.getState().wf;
    const count = wf ? renameStateRefs(wf, from, to, manifests).length : 0;
    setRenamed(count ? { from, to, count } : null);
  };
  const updateRefs = () => {
    const wf = useEditor.getState().wf;
    if (wf && renamed) dispatch(renameStateRefs(wf, renamed.from, renamed.to, manifests));
    setRenamed(null);
  };
  const edit = (i: number, patch: Partial<Channel>, debounceMs = 0) => {
    const next = channels.map((c, j) => (j === i ? { ...c, ...patch } : c));
    if (patch.reducer && !["append", "add_messages"].includes(patch.reducer)) next[i] = { ...next[i], storage: "full" };
    if (next.every((c) => NAME.test(c.name))) commit(next, debounceMs);
  };
  const [added, setAdded] = useState<string | null>(null); // its name is a stand-in: selected, to type over
  const addNew = () => {
    const { field, add } = newField(channels);
    setAdded(field.name);
    dispatch([add]);
  };
  const add = (c: Channel) => {
    if (channels.some((x) => x.name === c.name)) return;
    commit([...channels, c]);
  };

  return (
    <section className="state-designer">
      <h4>Data fields</h4>
      <table>
        <thead><tr><th>name</th><th>type</th><th title="what happens when a step writes a field that already has a value (the reducer): replace it, add to a list, …">when written again</th><th>storage</th><th title="in: run input; out: shown as the result; inout: both; private: neither">in / out</th><th /></tr></thead>
        <tbody>
          {channels.map((c, i) => (
            <tr key={`${i}-${c.name}`}>
              <td><ChannelName value={c.name} fresh={c.name === added} taken={channels.filter((_, j) => j !== i).map((x) => x.name)}
                onCommit={(name) => rename(i, name)} /></td>
              <td>
                <select aria-label={`${c.name} type`} value={typeLabel(c.type)} onChange={(e) => edit(i, { type: schemaFor(e.target.value) })}
                  title="file and image: a person attaches one in the Run tab or on the share page">
                  {TYPES.map((t) => <option key={t}>{t}</option>)}
                </select>
              </td>
              <td>
                <select aria-label={`${c.name} reducer`} value={c.reducer ?? "replace"} onChange={(e) => edit(i, { reducer: e.target.value as Channel["reducer"] })}>
                  {REDUCERS.map((r) => <option key={r}>{r}</option>)}
                </select>
              </td>
              <td>
                <select aria-label={`${c.name} storage`} value={c.storage ?? "full"} title="delta = LangGraph DeltaChannel (for fields that grow by adding, like a chat)"
                  disabled={!["append", "add_messages"].includes(c.reducer ?? "replace")}
                  onChange={(e) => edit(i, { storage: e.target.value as Channel["storage"] })}>
                  <option>full</option><option>delta</option>
                </select>
              </td>
              <td>
                <select aria-label={`${c.name} input or output`} value={c.io ?? "inout"} onChange={(e) => edit(i, { io: e.target.value as Channel["io"] })}>
                  {IO.map((x) => <option key={x}>{x}</option>)}
                </select>
              </td>
              <td><button type="button" className="icon-btn" aria-label={`remove ${c.name}`}
                onClick={() => commit(channels.filter((_, j) => j !== i))}>✕</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {renamed && (
        <p className="small" role="status" data-testid="rename-refs">
          {renamed.count === 1 ? "1 place still uses" : `${renamed.count} places still use`} the old name <code>{renamed.from}</code>.{" "}
          <button type="button" className="link" onClick={updateRefs}>Update {renamed.count === 1 ? "it" : "them"} to {renamed.to}</button>{" "}
          <button type="button" className="link" onClick={() => setRenamed(null)}>Leave as is</button>
        </p>
      )}
      <div className="row gap">
        <button type="button" onClick={addNew}>+ Data field</button>
        <button type="button" title="messages with add_messages (chat workflows)"
          onClick={() => add(CHAT_FIELD)}>
          + Chat preset
        </button>
      </div>
    </section>
  );
}

/** A data field name that cannot be used says why and stays for fixing (it used to be dropped on blur). */
function ChannelName({ value, fresh, taken, onCommit }: { value: string; fresh?: boolean; taken: string[]; onCommit: (v: string) => void }) {
  const [problem, setProblem] = useState<string | null>(null);
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => { if (fresh) { box.current?.focus(); box.current?.select(); } }, [fresh]);
  return (
    <>
      <input ref={box} className="mono" defaultValue={value} aria-label="data field name" aria-invalid={Boolean(problem)}
        onChange={() => setProblem(null)}
        onBlur={(e) => {
          const v = e.target.value;
          const p = v === value ? null : nameProblem(v, taken, "data field");
          setProblem(p);
          if (!p && v !== value) onCommit(v);
        }}
        onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
      {problem && <div className="field-error" role="alert">{problem}</div>}
    </>
  );
}
