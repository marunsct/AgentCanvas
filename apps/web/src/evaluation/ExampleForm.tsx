/** Add an example to a dataset with one field per workflow input and expected output, instead of typing JSON;
 * "As JSON" stays for nested values. What is typed for a text field stays as typed; for any other it is read as JSON
 * when it is a number, true/false, a list or an object, and as text otherwise. */
import { useState } from "react";
import { useSubmitOnce } from "../ui/useSubmitOnce";

export interface Channel { name: string; io?: string | null; type?: Record<string, unknown> | null }

/** Whether a schema only takes text (or nothing): what is typed for it stays as typed, "42" and "true" too. */
export function isText(schema: unknown): boolean {
  if (!schema || typeof schema !== "object") return false;
  const { type, anyOf } = schema as { type?: unknown; anyOf?: unknown };
  if (Array.isArray(anyOf)) return anyOf.some(isText) && anyOf.every((x) => isText(x) || (x as { type?: unknown } | null)?.type === "null");
  return type === "string";
}

export function readValue(text: string): unknown {
  const t = text.trim();
  if (/^(-?\d+(\.\d+)?|true|false|null|\[.*\]|\{.*\})$/s.test(t)) {
    try { return JSON.parse(t); } catch { /* text after all */ }
  }
  return text;
}

export function collect(values: Record<string, string>, channels: Channel[]): Record<string, unknown> {
  const text = new Set(channels.filter((c) => isText(c.type)).map((c) => c.name));
  return Object.fromEntries(Object.entries(values).filter(([, v]) => v.trim() !== "").map(([k, v]) => [k, text.has(k) ? v : readValue(v)]));
}

export function ExampleForm({ channels, busy, onAdd }: {
  channels: Channel[];
  busy: boolean;
  onAdd: (example: { input: Record<string, unknown>; reference: Record<string, unknown>; split: string }) => Promise<unknown>;
}) {
  const open = channels.filter((c) => c.io !== "private");
  const marked = open.some((c) => c.io === "in" || c.io === "out");
  const ins = marked ? open.filter((c) => c.io !== "out") : open;
  const outs = marked ? open.filter((c) => c.io !== "in") : open;
  const [input, setInput] = useState<Record<string, string>>({});
  const [reference, setReference] = useState<Record<string, string>>({});
  const [json, setJson] = useState(ins.length === 0);
  const [rawIn, setRawIn] = useState("{}");
  const [rawRef, setRawRef] = useState("");
  const [split, setSplit] = useState("");
  const [error, setError] = useState<string | null>(null);
  const submit = async () => {
    setError(null);
    let example: Parameters<typeof onAdd>[0];
    try {
      example = json
        ? { input: JSON.parse(rawIn || "{}"), reference: rawRef.trim() ? JSON.parse(rawRef) : {}, split }
        : { input: collect(input, channels), reference: collect(reference, channels), split };
    } catch (e) {
      setError(`Not valid JSON: ${(e as Error).message}`);
      return;
    }
    await onAdd(example); // refused: the page says why, and what was typed stays
    setReference({});
    setRawRef("");
  };
  const once = useSubmitOnce(submit);
  return (
    <form className="policy-form example-form" aria-label="New example" {...once}>
      {json ? (
        <div className="row gap wrap">
          <input aria-label="example input" placeholder='input, e.g. {"question": "…"}' value={rawIn} onChange={(e) => setRawIn(e.target.value)} />
          <input aria-label="example reference" placeholder='expected output, e.g. {"answer": "…"}' value={rawRef} onChange={(e) => setRawRef(e.target.value)} />
        </div>
      ) : (
        <div className="example-fields">
          <fieldset><legend>Input</legend>
            {ins.map((c) => (
              <label key={c.name}>{c.name}
                <input aria-label={`input ${c.name}`} value={input[c.name] ?? ""} onChange={(e) => setInput({ ...input, [c.name]: e.target.value })} />
              </label>
            ))}
          </fieldset>
          <fieldset><legend>Expected output <span className="muted small">(empty fields are not checked)</span></legend>
            {outs.map((c) => (
              <label key={c.name}>{c.name}
                <input aria-label={`expected ${c.name}`} value={reference[c.name] ?? ""} onChange={(e) => setReference({ ...reference, [c.name]: e.target.value })} />
              </label>
            ))}
          </fieldset>
        </div>
      )}
      <div className="row gap">
        <input aria-label="example split" placeholder="split (e.g. test)" value={split} onChange={(e) => setSplit(e.target.value)} style={{ width: 140 }} />
        <button type="submit" disabled={busy}>Add example</button>
        <label className="row small"><input type="checkbox" checked={json} onChange={(e) => setJson(e.target.checked)} /> As JSON</label>
      </div>
      {error && <p className="error-text small" role="alert">{error}</p>}
    </form>
  );
}
