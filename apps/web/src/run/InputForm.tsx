/** One input form for a workflow (HELP-10): the Run tab, a new schedule and a new test case all ask for the input the
 * same way — a field per input of the workflow, typed by its data field (see inputForm.ts), or the whole input as JSON
 * for those who want it. What is typed is kept per workflow while the browser tab is open, so the input tried in the
 * Run tab is there when you schedule it or save it as a test, and survives switching panels. */
import { useMemo, useState } from "react";
import { create } from "zustand";
import { msg, useT } from "../i18n";
import type { WF } from "../ir/model";
import { keepRunTab, useRunTab } from "./runTab";
import { buildInput, type Draft, draftsFrom, type FieldKind, initialDrafts, type InputField, inputFields } from "./inputForm";

const KEY = "agentcanvas.inputDrafts";

type Drafts = Record<string, Record<string, Draft>>; // workflow id -> field -> what was typed

function load(): Drafts {
  try {
    const raw = sessionStorage.getItem(KEY);
    const v: unknown = raw ? JSON.parse(raw) : {};
    return v && typeof v === "object" && !Array.isArray(v) ? (v as Drafts) : {};
  } catch {
    return {}; // storage blocked or garbled: start empty
  }
}

/** What was typed in each workflow's input form (the form starts from the sample input for anything not typed). */
export const useInputDrafts = create<{ byWf: Drafts; edit: (wf: string, name: string, d: Draft) => void; replace: (wf: string, d: Record<string, Draft>) => void }>((set, get) => {
  const save = (byWf: Drafts) => {
    set({ byWf });
    try { sessionStorage.setItem(KEY, JSON.stringify(byWf)); } catch { /* storage blocked: kept in memory only */ }
  };
  return {
    byWf: load(),
    edit: (wf, name, d) => save({ ...get().byWf, [wf]: { ...get().byWf[wf], [name]: d } }),
    replace: (wf, d) => save({ ...get().byWf, [wf]: d }),
  };
});

const NO_DRAFTS: Record<string, Draft> = {};

export type InputFormState = {
  /** the input to send, or null when it cannot be read (`problem` says why) */
  input: Record<string, unknown> | null;
  problem: string | null;
  view: React.ReactNode;
};

/** The form (or, `json`, the JSON) for `wf`'s input. `id` keeps two forms on one page apart (the Run tab and a
 * schedule in the Publish drawer). `primary`: the fields shown at once, when the caller knows better than `wf` can
 * tell (an app's form has no steps to read: the server says which, HELP-6). */
export function useInputForm(wf: WF, { json, id = "run", label = "run input", empty, primary }: {
  json: boolean; id?: string; label?: string; empty?: React.ReactNode; primary?: readonly string[];
}): InputFormState {
  const chosen = primary?.join("\n"); // a string: a new array of the same names keeps the fields
  const fields = useMemo(() => {
    const all = inputFields(wf);
    return chosen === undefined ? all : all.map((f) => ({ ...f, primary: chosen.split("\n").includes(f.name) }));
  }, [wf, chosen]);
  const initial = useMemo(() => initialDrafts(wf, fields), [wf, fields]);
  const edited = useInputDrafts((s) => s.byWf[wf.id] ?? NO_DRAFTS);
  const built = buildInput(fields, initial, edited);
  const t = useT();
  // the edited JSON (null: the form's input, until it is edited); the Run tab's is kept while another tab is looked at
  const kept = useRunTab((s) => s.byWf[wf.id]?.json ?? null);
  const [local, setLocal] = useState<string | null>(null);
  const text = id === "run" ? kept : local;
  const setText = (v: string | null) => (id === "run" ? keepRunTab(wf.id, { json: v }) : setLocal(v));
  const [unread, setUnread] = useState<string | null>(null); // JSON that could not become the form's values
  const [wasJson, setWasJson] = useState(json);
  if (json !== wasJson) { // back from JSON: the form takes what the JSON says
    setWasJson(json);
    if (!json && text !== null) {
      try {
        const parsed: unknown = JSON.parse(text || "{}");
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("not an object");
        useInputDrafts.getState().replace(wf.id, draftsFrom(fields, parsed as Record<string, unknown>));
        setText(null);
        setUnread(null);
      } catch {
        setUnread(t("input.unread"));
      }
    }
  }
  let input: Record<string, unknown> | null = built.input;
  let problem: string | null = null;
  if (json) {
    try {
      const parsed: unknown = JSON.parse(text ?? JSON.stringify(built.input));
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error(t("input.notObject", { shape: "{…}" }));
      input = parsed as Record<string, unknown>;
    } catch (e) {
      input = null;
      problem = t("input.notJson", { why: (e as Error).message });
    }
  } else if (Object.keys(built.errors).length > 0) {
    problem = t("form.fixFields");
  }
  const edit = (name: string, d: Draft) => useInputDrafts.getState().edit(wf.id, name, d);
  const main = fields.filter((f) => f.primary);
  const more = fields.filter((f) => !f.primary);
  const field = (f: InputField) => (
    <InputFieldView key={f.name} id={`${id}-field-${f.name}`} f={f} draft={edited[f.name] ?? initial[f.name]}
      error={built.errors[f.name]} onChange={(d) => edit(f.name, d)} />
  );
  const view = json ? (
    <label>
      {t("input.asJson")}
      <textarea className="mono" rows={5} value={text ?? JSON.stringify(built.input, null, 2)} onChange={(e) => setText(e.target.value)} aria-label={label} />
    </label>
  ) : (
    <div className="run-form" data-testid={`${id}-form`}>
      {unread && <p className="warn-text small" role="alert">{unread}</p>}
      {main.map(field)}
      {more.length > 0 && (
        <details className="run-form-more">
          <summary className="small">{t("input.more", { n: more.length })}</summary>
          {more.map(field)}
        </details>
      )}
      {fields.length === 0 && (empty ?? <p className="muted small">{t("input.none")}</p>)}
    </div>
  );
  return { input, problem, view };
}

/** A Form / JSON switch for an input form. */
export function InputModeToggle({ json, onChange, label }: { json: boolean; onChange: (json: boolean) => void; label?: string }) {
  const t = useT();
  return (
    <div className="row gap mode-toggle small" role="radiogroup" aria-label={label ?? t("input.mode")}>
      {([[false, t("input.form")], [true, "JSON"]] as const).map(([j, text]) => (
        <button key={text} type="button" role="radio" aria-checked={json === j} className={json === j ? "active" : ""}
          onClick={() => onChange(j)}>{text}</button>
      ))}
    </div>
  );
}

const HINT: Partial<Record<FieldKind, string>> = {
  number: msg("input.hint.number"), integer: msg("input.hint.integer"), lines: msg("input.hint.lines"),
  list: msg("input.hint.list"), object: msg("input.hint.object"), message: msg("input.hint.message"),
};

/** What the browser's date and time box can show: a time with a zone (a sample's) is edited as text. */
const LOCAL_TIME = /^$|^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d{1,3})?)?$/;

/** Beside the name of a field that must be filled in (the field itself tells a screen reader). */
const NEEDED = <span aria-hidden="true"> *</span>;

/** One input field of the form: its name, what it takes, its description (the data field's) and what is wrong with it. */
function InputFieldView({ id, f, draft, error, onChange }: { id: string; f: InputField; draft: Draft; error?: string; onChange: (d: Draft) => void }) {
  const t = useT();
  const help = [f.description && `${id}-help`, error && `${id}-error`].filter(Boolean).join(" ") || undefined;
  const notes = (
    <>
      {f.description && <small id={`${id}-help`} className="muted field-help">{f.description}</small>}
      {error && <small id={`${id}-error`} className="error-text field-help" role="alert">{t("input.mustBe", { what: error })}</small>}
    </>
  );
  if (f.kind === "boolean") {
    return (
      <div className="run-field">
        <label className="row"><input type="checkbox" id={id} required={f.required} checked={draft === true} aria-describedby={help} onChange={(e) => onChange(e.target.checked)} /> {f.label ?? f.name}{f.required && NEEDED}</label>
        {notes}
      </div>
    );
  }
  const value = String(draft);
  const hint = f.options ? (f.kind === "lines" ? t("input.hint.choices", { choices: f.options.join(", ") }) : null) : HINT[f.kind] && t(HINT[f.kind]!);
  const lines = value.split("\n").length;
  const json = f.kind === "list" || f.kind === "object";
  const placeholder = f.kind === "object" && f.properties?.length ? `{ ${f.properties.map((p) => `"${p}": …`).join(", ")} }` : undefined;
  return (
    <div className="run-field">
      <label htmlFor={id}>{f.label ?? f.name}{f.required && NEEDED}{hint && <span className="muted"> · {hint}</span>}</label>
      {f.options && f.kind !== "lines" ? (
        <select id={id} required={f.required} value={value} aria-invalid={Boolean(error) || undefined} aria-describedby={help} onChange={(e) => onChange(e.target.value)}>
          <option value="">{t("input.choose")}</option>
          {f.options.map((o) => <option key={String(o)} value={String(o)}>{String(o)}</option>)}
        </select>
      ) : f.kind === "number" || f.kind === "integer" ? (
        <input id={id} required={f.required} type="number" step={f.kind === "integer" ? 1 : "any"} value={value} aria-invalid={Boolean(error) || undefined}
          aria-describedby={help} onChange={(e) => onChange(e.target.value)} />
      ) : f.kind === "string" && (f.input === "date" || (f.input === "datetime" && LOCAL_TIME.test(value))) ? (
        <input id={id} required={f.required} type={f.input === "date" ? "date" : "datetime-local"} value={value} aria-invalid={Boolean(error) || undefined}
          aria-describedby={help} onChange={(e) => onChange(e.target.value)} />
      ) : f.kind === "string" && f.input && lines === 1 ? (
        <input id={id} required={f.required} type={f.input === "email" ? "email" : "text"} autoComplete={f.input === "email" ? "email" : undefined} value={value}
          aria-describedby={help} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <textarea id={id} required={f.required} className={json ? "mono" : undefined} value={value} placeholder={placeholder} aria-invalid={Boolean(error) || undefined}
          aria-describedby={help} rows={Math.min(8, Math.max(json || f.kind === "lines" ? 3 : 2, lines, Math.ceil(value.length / 48)))}
          onChange={(e) => onChange(e.target.value)} />
      )}
      {notes}
    </div>
  );
}
