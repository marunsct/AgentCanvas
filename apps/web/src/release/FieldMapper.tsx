/** Click-to-map (HELP-3): the delivery "Listen for a test delivery" caught is shown as a tree; pick one of the workflow's
 * input fields, click a value in the tree, and that field is filled from it in every delivery. The mapping is kept as
 * templates (`{{ body.customer.name }}`), which "Edit as text" shows for anything a click cannot say. */
import { useMemo, useState } from "react";
import { t, useT } from "../i18n";

export type Mapping = Record<string, string>;

// names Jinja reads as a dict's own methods (`body.items` is the method, not the key): these go in brackets
const DICT_METHODS = new Set(["items", "keys", "values", "get", "pop", "popitem", "update", "copy", "clear", "setdefault", "fromkeys"]);

/** The template that reads `path` from the delivery (`body.customer.name`, `body.lines[0]["unit-price"]`). */
export function templateFor(path: (string | number)[], root = "body"): string {
  const parts = path.map((p) =>
    typeof p === "number" ? `[${p}]`
      : /^[A-Za-z_][A-Za-z0-9_]*$/.test(p) && !DICT_METHODS.has(p) ? `.${p}`
        : `[${JSON.stringify(p)}]`);
  return `{{ ${root}${parts.join("")} }}`;
}

/** The path a template made by `templateFor` reads, or null for any other template (an "Edit as text" one). */
export function pathOf(template: string): string | null {
  const m = /^\{\{\s*((?:body|headers)(?:\.[A-Za-z_][A-Za-z0-9_]*|\[\s*(?:\d+|"(?:[^"\\]|\\.)*")\s*\])*)\s*\}\}$/.exec(template.trim());
  return m ? m[1] : null;
}

function preview(v: unknown): string {
  if (v === null) return "null";
  if (typeof v === "string") return v.length > 60 ? `“${v.slice(0, 60)}…”` : `“${v}”`;
  if (Array.isArray(v)) return t("mapper.list", { n: v.length });
  if (typeof v === "object") return t("mapper.fields", { n: Object.keys(v as object).length });
  return String(v);
}

function Node({ name, value, path, onPick, bound, depth }: {
  name: string; value: unknown; path: (string | number)[]; onPick: (p: (string | number)[]) => void;
  bound: Map<string, string>; depth: number;
}) {
  const t = useT();
  const [open, setOpen] = useState(depth < 2);
  const branch = value !== null && typeof value === "object";
  const tpl = templateFor(path);
  const usedBy = bound.get(tpl);
  return (
    <li>
      <span className="row gap">
        {branch && (
          <button type="button" className="link small" aria-expanded={open} aria-label={open ? t("mapper.collapse", { name }) : t("mapper.expand", { name })}
            onClick={() => setOpen(!open)}>{open ? "▾" : "▸"}</button>
        )}
        <button type="button" className="link small mapper-value" data-testid={`pick-${pathOf(tpl)}`}
          title={t("mapper.use", { template: tpl })} onClick={() => onPick(path)}>
          <b>{name}</b> <span className="muted">{preview(value)}</span>
        </button>
        {usedBy && <span className="badge ok small">→ {usedBy}</span>}
      </span>
      {branch && open && (
        <ul className="mapper-tree">
          {(Array.isArray(value) ? value.map((v, i) => [i, v] as const) : Object.entries(value as object)).map(([k, v]) => (
            <Node key={String(k)} name={String(k)} value={v} path={[...path, k]} onPick={onPick} bound={bound} depth={depth + 1} />
          ))}
        </ul>
      )}
    </li>
  );
}

export function FieldMapper({ sample, fields, mapping, onSave }: {
  sample: unknown; fields: string[]; mapping: Mapping | null; onSave: (m: Mapping | null) => Promise<void> | void;
}) {
  const t = useT();
  const [draft, setDraft] = useState<Mapping>(mapping ?? {});
  const names = useMemo(() => [...new Set([...fields, ...Object.keys(draft)])], [fields, draft]);
  const [target, setTarget] = useState(fields[0] ?? "");
  const [other, setOther] = useState("");
  const [raw, setRaw] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const bound = useMemo(() => new Map(Object.entries(draft).map(([f, tpl]) => [tpl.trim(), f])), [draft]);
  const field = target === "__other" ? other.trim() : target;
  const pick = (path: (string | number)[]) => {
    if (!field) { setError(t("mapper.chooseFirst")); return; }
    setError(null);
    setDraft({ ...draft, [field]: templateFor(path) });
  };
  const save = async () => {
    let next: Mapping | null = draft;
    if (raw !== null) {
      try {
        const parsed = JSON.parse(raw || "null") as unknown;
        if (parsed !== null && (typeof parsed !== "object" || Array.isArray(parsed) || Object.values(parsed).some((v) => typeof v !== "string"))) {
          throw new Error(t("mapper.shape"));
        }
        next = parsed as Mapping | null;
      } catch (e) {
        setError(t("mapper.invalid", { why: (e as Error).message }));
        return;
      }
    }
    setError(null);
    await onSave(next && Object.keys(next).length ? next : null);
  };
  return (
    <div className="field-mapper" data-testid="field-mapper">
      <p className="small muted">
        {t("mapper.intro")}
      </p>
      <div className="row gap wrap small">
        <label className="row gap">{t("mapper.fill")}
          <select aria-label={t("mapper.target")} value={target} onChange={(e) => setTarget(e.target.value)}>
            {names.map((n) => <option key={n} value={n}>{n}</option>)}
            <option value="__other">{t("mapper.other")}</option>
          </select>
        </label>
        {target === "__other" && (
          <input aria-label={t("mapper.fieldName")} placeholder={t("mapper.fieldName")} value={other} onChange={(e) => setOther(e.target.value)} size={14} />
        )}
        <span className="muted">{t("mapper.withValue")}</span>
      </div>
      <ul className="mapper-tree" aria-label={t("mapper.delivery")}>
        <Node name="body" value={sample} path={[]} onPick={pick} bound={bound} depth={0} />
      </ul>
      {Object.keys(draft).length > 0 && (
        <ul className="small" aria-label={t("mapper.mapped")}>
          {Object.entries(draft).map(([f, tpl]) => (
            <li key={f} className="row gap">
              <b>{f}</b> ← <code>{pathOf(tpl) ?? tpl}</code>
              <button type="button" className="link small" aria-label={t("mapper.unmap", { name: f })}
                onClick={() => { const { [f]: _, ...rest } = draft; setDraft(rest); }}>✕</button>
            </li>
          ))}
        </ul>
      )}
      <div className="row gap">
        <button type="button" className="small" onClick={() => void save()}>{t("mapper.save")}</button>
        <button type="button" className="link small" aria-pressed={raw !== null}
          onClick={() => {
            if (raw === null) { setRaw(JSON.stringify(Object.keys(draft).length ? draft : null, null, 2)); return; }
            try { // what was typed carries over when it is a mapping; otherwise it is dropped
              const parsed = JSON.parse(raw || "null") as unknown;
              if (parsed === null) setDraft({});
              else if (typeof parsed === "object" && !Array.isArray(parsed)) setDraft(parsed as Mapping);
            } catch { /* not JSON: the clicked mapping stays */ }
            setRaw(null);
          }}>
          {raw === null ? t("mapper.asText") : t("mapper.asClicks")}
        </button>
      </div>
      {raw !== null && (
        <textarea className="mono small" aria-label={t("mapper.text")} rows={6} value={raw} onChange={(e) => setRaw(e.target.value)} />
      )}
      {error && <p className="error-text small" role="alert">{error}</p>}
    </div>
  );
}
