/** What a run gave, to be read: each output field as text (Markdown, a list, labelled fields) with a Copy button, a
 * conversation by its last answer; the whole output as JSON is one click below. */
import { useState } from "react";
import { isEmpty } from "../inbox/value";
import { ValueView } from "../inbox/ValueView";
import { toast } from "../ui/dialog";

/** The text of a message, whatever its shape (plain text, or a list of parts). */
function messageText(m: unknown): string | null {
  const content = (m as { content?: unknown } | null)?.content;
  if (typeof content === "string") return content;
  if (!Array.isArray(content)) return null;
  const parts = content.map((p) => (typeof p === "string" ? p : (p as { text?: unknown } | null)?.text)).filter((p) => typeof p === "string");
  return parts.length ? parts.join("\n") : null;
}

const isMessage = (v: unknown) => typeof v === "object" && v !== null && "content" in v && ("type" in v || "role" in v);

/** An output field as it is shown: a conversation as its last answer (the rest is in the JSON). */
export function readable(value: unknown): unknown {
  if (!Array.isArray(value) || !value.length || !value.every(isMessage)) return value;
  const answers = value.filter((m) => ["ai", "assistant"].includes(String((m as { type?: string; role?: string }).type ?? (m as { role?: string }).role)));
  return [...answers].reverse().map(messageText).find((t) => t?.trim()) ?? messageText(value[value.length - 1]) ?? "";
}

const asText = (v: unknown) => (typeof v === "string" ? v : JSON.stringify(v, null, 2));

export function CopyButton({ text, label }: { text: string; label: string }) {
  const copy = () => navigator.clipboard.writeText(text).then(() => toast("Copied."), () => toast("Could not copy: select the text instead."));
  return <button type="button" className="link small" aria-label={label} onClick={() => void copy()}>Copy</button>;
}

export function RunOutput({ output }: { output: Record<string, unknown> }) {
  const [json, setJson] = useState(false);
  const fields = Object.entries(output).map(([name, v]) => [name, readable(v)] as const).filter(([, v]) => !isEmpty(v));
  const whole = JSON.stringify(output, null, 2);
  return (
    <div className="run-output" data-testid="run-output">
      <h4>Output</h4>
      {fields.length === 0 && <p className="muted small">The run ended without a value in its output fields.</p>}
      {fields.map(([name, v]) => (
        <section key={name} className="run-output-field" aria-label={name}>
          <div className="row gap"><code>{name}</code><span className="spacer" /><CopyButton text={asText(v)} label={`Copy ${name}`} /></div>
          <div className="value-view"><ValueView value={v} /></div>
        </section>
      ))}
      <details open={json} onToggle={(e) => setJson(e.currentTarget.open)}>
        <summary className="small">As JSON</summary>
        <div className="row gap"><span className="spacer" /><CopyButton text={whole} label="Copy the output as JSON" /></div>
        <pre className="json wrap" data-testid="run-output-json">{whole}</pre>
      </details>
    </div>
  );
}
