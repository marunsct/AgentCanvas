/** A prompt or template setting in plain words (HELP-10): the text as typed, an "Insert data" menu that lists the
 * workflow's data fields with what each holds, and a preview where each `{{ state.x }}` reads as a named pill rather
 * than template syntax. The text itself stays a textarea: what is typed is what is saved. */
import { useEffect, useId, useRef, useState } from "react";

export type DataField = { name: string; description?: string };

export type Part = { text: string } | { field: string; path: string[]; raw: string } | { code: string };

const TOKEN = /\{\{[\s\S]*?\}\}|\{%[\s\S]*?%\}/g;
// {{ state.x }}, {{ state.x.y }}, {{ state.x[0].y }}, {{ state.messages[-1].content }}
const FIELD = /^\{\{\s*state\.([A-Za-z_][A-Za-z0-9_]*)((?:\.[A-Za-z_][A-Za-z0-9_]*|\[-?\d+\])*)\s*\}\}$/;

/** The text cut into plain text, data fields (with the part of one used, e.g. ["headline"]) and other template code
 * (a loop, a filter), in order. Pure. */
export function promptParts(text: string): Part[] {
  const out: Part[] = [];
  let at = 0;
  for (const m of text.matchAll(TOKEN)) {
    if (m.index > at) out.push({ text: text.slice(at, m.index) });
    const f = FIELD.exec(m[0]);
    if (f) {
      const path = [...f[2].matchAll(/\.([A-Za-z_][A-Za-z0-9_]*)|\[(-?\d+)\]/g)].map((p) => p[1] ?? describeIndex(Number(p[2])));
      out.push({ field: f[1], path, raw: m[0] });
    } else {
      out.push({ code: m[0] });
    }
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push({ text: text.slice(at) });
  return out;
}

const describeIndex = (i: number) => (i === -1 ? "last" : i >= 0 ? `item ${i + 1}` : `${-i}th from last`);

/** A pill's words: "customer", "report › headline", "messages › last › content". */
export const pillLabel = (p: { field: string; path: string[] }) => [p.field, ...p.path].join(" › ");

export function PromptText({ id, value, onChange, fields, disabled, rows = 5, after }: {
  id: string; value: string; onChange: (text: string) => void; fields: DataField[]; disabled?: boolean; rows?: number;
  after?: React.ReactNode;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const menuId = useId();
  const [open, setOpen] = useState(false);
  const parts = promptParts(value);
  const known = new Set(fields.map((f) => f.name));
  const uses = parts.some((p) => !("text" in p));
  const insert = (name: string) => {
    const el = ref.current;
    const token = `{{ state.${name} }}`;
    const at = el?.selectionStart ?? value.length;
    const end = el?.selectionEnd ?? at;
    onChange(value.slice(0, at) + token + value.slice(end));
    setOpen(false);
    requestAnimationFrame(() => { el?.focus(); el?.setSelectionRange(at + token.length, at + token.length); });
  };
  useEffect(() => {
    if (!open) return;
    const close = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [open]);
  return (
    <div className="prompt-widget">
      <textarea id={id} ref={ref} value={value} rows={rows} disabled={disabled}
        onChange={(e) => onChange(e.target.value)} spellCheck={false} />
      <div className="chips">
        {!disabled && (
          <span className="insert-data">
            <button type="button" className="small" aria-haspopup="menu" aria-expanded={open} aria-controls={menuId}
              onClick={() => setOpen(!open)} disabled={fields.length === 0}
              title={fields.length ? "Put a data field's value into the text where the cursor is" : "This workflow has no data fields yet"}>
              Insert data ▾
            </button>
            {open && (
              <ul className="insert-data-menu" role="menu" id={menuId} aria-label="data fields">
                {fields.map((f) => (
                  <li key={f.name} role="none">
                    <button type="button" role="menuitem" onClick={() => insert(f.name)}>
                      <b>{f.name}</b>{f.description && <span className="muted small"> — {f.description}</span>}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </span>
        )}
        {after}
      </div>
      {uses && (
        <div className="prompt-preview small" data-testid="prompt-preview" aria-label="how it reads">
          {parts.map((p, i) => "text" in p
            ? <span key={i}>{p.text}</span>
            : "field" in p
              ? <span key={i} className={`pill${known.has(p.field) ? "" : " unknown"}`}
                title={known.has(p.field) ? `the value of the data field ${p.field}` : `${p.field} is not a data field of this workflow`}>
                {pillLabel(p)}</span>
              : <code key={i} className="pill code" title="template code">{p.code}</code>)}
        </div>
      )}
    </div>
  );
}
