/** Editing what someone approves (N6): text in a text box, an object field by field, each keeping its type; the value
 * as JSON only behind "Edit as JSON". */
import { useState } from "react";
import { useT } from "../i18n";
import { ValueView } from "./ValueView";
import { fieldLabel, isFields, NOT_YET, parseJson, toNumber, withLineEnds } from "./value";

/** `value`: what the run asked, or the edit so far; `original`: what the run asked. */
export function ValueEditor({ original, onChange, label }: {
  original: unknown; onChange: (value: unknown) => void; label: string;
}) {
  const t = useT();
  const [draft, setDraft] = useState<unknown>(original);
  const [json, setJson] = useState<string | null>(null);
  const change = (v: unknown) => { setDraft(v); onChange(v); };
  const parsed = json === null ? null : parseJson(json);
  // a text, a number or a yes/no has nothing JSON would add, and text switched to JSON would only gain quotes
  const structured = typeof original === "object";
  return (
    <div className="value-editor">
      {json === null ? <Edit value={draft} original={original} onChange={change} label={label} /> : (
        <textarea className={`mono${parsed?.ok ? "" : " invalid"}`} rows={8} value={json} spellCheck={false}
          aria-label={t("inbox.value.jsonLabel", { label })} aria-invalid={!parsed?.ok}
          onChange={(e) => {
            setJson(e.target.value);
            const p = parseJson(e.target.value);
            change(p.ok ? p.value : NOT_YET);
          }} />
      )}
      {json !== null && !parsed?.ok && <p className="error-text small" role="alert">{t("inbox.value.badJson")}</p>}
      {structured && (json === null
        ? <button type="button" className="link small" disabled={hasGap(draft)}
            onClick={() => setJson(JSON.stringify(draft ?? null, null, 2))}>{t("inbox.value.asJson")}</button>
        : <button type="button" className="link small" disabled={!parsed?.ok} onClick={() => setJson(null)}>{t("inbox.value.asFields")}</button>)}
    </div>
  );
}

const hasGap = (v: unknown): boolean => v === NOT_YET || (typeof v === "object" && v !== null && Object.values(v).some(hasGap));

function Edit({ value, original, onChange, label }: {
  value: unknown; original: unknown; onChange: (value: unknown) => void; label: string;
}) {
  const t = useT();
  if (typeof value === "string") {
    const was = typeof original === "string" ? original : value;
    const rows = Math.min(16, Math.max(1, value.split("\n").length + (value.length > 80 ? 2 : 0)));
    return <textarea rows={rows} value={value} aria-label={label} onChange={(e) => onChange(withLineEnds(e.target.value, was))} />;
  }
  if (typeof value === "number" || value === NOT_YET) return <NumberEdit value={value} onChange={onChange} label={label} />;
  if (typeof value === "boolean") {
    return <label className="row gap"><input type="checkbox" checked={value} aria-label={label} onChange={(e) => onChange(e.target.checked)} />{t("common.yes")}</label>;
  }
  if (Array.isArray(value)) {
    const was = Array.isArray(original) ? original as unknown[] : [];
    return (
      <ol className="value-list">
        {value.map((v, i) => (
          <li key={i}><Edit value={v} original={was[i]} label={t("inbox.value.item", { label, n: i + 1 })}
            onChange={(next) => onChange(value.map((x: unknown, j) => (j === i ? next : x)))} /></li>
        ))}
      </ol>
    );
  }
  if (isFields(value)) {
    const was = isFields(original) ? original : {};
    return (
      <div className="value-fields" role="group" aria-label={label}>
        {Object.entries(value).map(([name, v]) => (
          <div key={name}>
            <span title={name}>{fieldLabel(name)}</span>
            <Edit value={v} original={was[name]} label={fieldLabel(name)}
              onChange={(next) => onChange(Object.fromEntries(Object.entries(value).map(([k, x]) => [k, k === name ? next : x])))} />
          </div>
        ))}
      </div>
    );
  }
  return <ValueView value={value} />; // no value: only JSON can say what it should become
}

function NumberEdit({ value, onChange, label }: { value: number | typeof NOT_YET; onChange: (v: unknown) => void; label: string }) {
  const t = useT();
  const [text, setText] = useState(value === NOT_YET ? "" : String(value));
  const bad = toNumber(text) === NOT_YET;
  return (
    <>
      <input inputMode="decimal" value={text} aria-label={label} aria-invalid={bad} className={bad ? "invalid" : undefined}
        onChange={(e) => { setText(e.target.value); onChange(toNumber(e.target.value)); }} />
      {bad && <span className="error-text small" role="alert">{t("inbox.value.badNumber")}</span>}
    </>
  );
}
