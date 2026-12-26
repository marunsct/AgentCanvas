/** The Run tab's input form: one field per input channel of the workflow, typed by the channel's JSON Schema, first
 * filled with the workflow's sample input (a template's) and kept in step with later changes to its state. Each
 * field is edited as text (or a checkbox) and turned into the run's input when Run is pressed. */
import { t } from "../i18n";
import { isFileSchema } from "../ir/files";
import type { Channel, WF } from "../ir/model";

export type FieldKind = "string" | "number" | "integer" | "boolean" | "list" | "lines" | "object" | "message";

export interface InputField {
  name: string;
  kind: FieldKind; // lines: a list of texts, one per line; list: any other list, as JSON; message: a conversation's first message
  label?: string; // what people see instead of the name: the data field's schema `title` (a form trigger's labels)
  description?: string;
  input?: "line" | "email"; // a short text in a one-line box, an e-mail address in one of its own (a form trigger's)
  required?: boolean; // a form that must have it (the page marks it; the server refuses it empty)
  primary: boolean; // shown at once; the others are behind "More fields" and sent only once filled in
  properties?: string[]; // an object's property names (the placeholder of its JSON)
}

/** A field's text as the form edits it (a checkbox's state for a yes/no field). */
export type Draft = string | boolean;

const isInput = (c: Channel) => (c.io ?? "inout") === "inout" || c.io === "in";
const schemaOf = (c: Channel) => (c.type ?? {}) as { type?: string; title?: string; items?: { type?: string }; properties?: Record<string, unknown>; "x-input"?: string; "x-required"?: boolean };

/** The workflow's sample input (`metadata.sample_input`, kept from its template), or {}. */
export function sampleOf(wf: WF): Record<string, unknown> {
  const s = wf.metadata?.sample_input;
  return s && typeof s === "object" && !Array.isArray(s) ? (s as Record<string, unknown>) : {};
}

function kindOf(c: Channel, sample: unknown): FieldKind {
  if (c.reducer === "add_messages") return "message";
  const s = schemaOf(c);
  switch (s.type) {
    case "number": return "number";
    case "integer": return "integer";
    case "boolean": return "boolean";
    case "object": return "object";
    case "array": {
      const texts = s.items?.type === "string" || (!s.items?.type && (sample === undefined || (Array.isArray(sample) && sample.every((x) => typeof x === "string"))));
      return texts ? "lines" : "list";
    }
    default: return "string";
  }
}

/** Fields a block's text reads (`state.tone`, `state["tone"]`) that no block writes (its outputs, a Set values
 * block's keys): only the run's input can fill them in, so the form shows and sends them (the guided build adds
 * `tone` to a prompt, then runs again). */
export function readOnlyFromInput(wf: WF): Set<string> {
  const read = new Set<string>();
  const written = new Set<string>();
  const walk = (v: unknown) => {
    if (typeof v === "string") {
      for (const m of v.matchAll(/\bstate(?:\.([A-Za-z_]\w*)|\[\s*["']([^"']+)["']\s*\])/g)) read.add(m[1] ?? m[2]);
    } else if (Array.isArray(v)) v.forEach(walk);
    else if (v && typeof v === "object") Object.values(v).forEach(walk);
  };
  for (const n of wf.nodes) {
    const config = (n.config ?? {}) as Record<string, unknown>;
    walk(config);
    for (const [key, v] of Object.entries(config)) {
      if (key.endsWith("output") && typeof v === "string") written.add(v); // output, flag_output, report_output, …
      else if ((key === "writes" || key === "outputs") && Array.isArray(v)) for (const x of v) if (typeof x === "string") written.add(x);
    }
    if (n.type === "core.set" && config.values && typeof config.values === "object") {
      for (const k of Object.keys(config.values)) written.add(k);
    }
  }
  return new Set([...read].filter((name) => !written.has(name)));
}

/** The form's fields: the input channels, in channel order; file fields only with `files` (the Run tab attaches them
 * below its form, a form trigger's page asks for them among the others). The ones the sample
 * fills in, the ones only read (`io: in`) and the ones a block reads that no block writes come first; when there are
 * none, the first four. */
export function inputFields(wf: WF, files = false): InputField[] {
  const sample = sampleOf(wf);
  const channels = wf.state.channels.filter((c) => isInput(c) && (files || !isFileSchema(c.type)));
  const needed = readOnlyFromInput(wf);
  const main = new Set(channels.filter((c) => c.name in sample || c.io === "in" || needed.has(c.name)).map((c) => c.name));
  if (main.size === 0) for (const c of channels.filter((c) => c.reducer !== "add_messages").slice(0, 4)) main.add(c.name);
  return channels.map((c) => {
    const props = schemaOf(c).properties;
    const title = schemaOf(c).title;
    const input = schemaOf(c)["x-input"];
    return {
      name: c.name, kind: kindOf(c, sample[c.name]), description: c.description ?? undefined, primary: main.has(c.name),
      ...(typeof title === "string" && title.trim() ? { label: title.trim() } : {}),
      ...(input === "line" || input === "email" ? { input } : {}),
      ...(schemaOf(c)["x-required"] === true ? { required: true } : {}),
      ...(props && typeof props === "object" ? { properties: Object.keys(props) } : {}),
    };
  });
}

/** A value as the form shows it. */
export function toDraft(f: InputField, value: unknown): Draft {
  if (f.kind === "boolean") return value === true;
  if (value === undefined || value === null) return "";
  switch (f.kind) {
    case "lines": return Array.isArray(value) ? value.map(String).join("\n") : String(value);
    case "list": case "object": return JSON.stringify(value, null, 2);
    case "message": {
      const said = Array.isArray(value) ? value[value.length - 1] : value;
      const content = said && typeof said === "object" ? (said as { content?: unknown }).content : said;
      return typeof content === "string" ? content : JSON.stringify(content ?? "");
    }
    default: return typeof value === "string" ? value : JSON.stringify(value);
  }
}

/** A field's text as a value, `{}` when it is left empty (then it is not sent), or why it cannot be read. */
export function fromDraft(f: InputField, draft: Draft): { value?: unknown; error?: string } {
  if (f.kind === "boolean") return { value: draft === true };
  const text = String(draft);
  switch (f.kind) {
    case "string": return { value: text };
    case "number": case "integer": {
      if (!text.trim()) return {};
      const n = Number(text);
      if (!Number.isFinite(n)) return { error: t("input.error.number") };
      return f.kind === "integer" && !Number.isInteger(n) ? { error: t("input.error.integer") } : { value: n };
    }
    case "lines": return { value: text.split("\n").map((l) => l.trim()).filter(Boolean) };
    case "message": return text.trim() ? { value: [{ role: "user", content: text.trim() }] } : {};
    case "list": case "object": {
      if (!text.trim()) return { value: f.kind === "list" ? [] : {} };
      try {
        const v: unknown = JSON.parse(text);
        const ok = f.kind === "list" ? Array.isArray(v) : v !== null && typeof v === "object" && !Array.isArray(v);
        return ok ? { value: v } : { error: f.kind === "list" ? t("input.error.list", { shape: "[ … ]" }) : t("input.error.object", { shape: "{ … }" }) };
      } catch {
        return { error: t("input.error.json") };
      }
    }
  }
}

const EMPTY: Record<FieldKind, Draft> = { string: "", number: "", integer: "", boolean: false, list: "[]", lines: "", object: "{}", message: "" };

/** What each field shows before it is edited: the sample's value, or empty. */
export function initialDrafts(wf: WF, fields = inputFields(wf)): Record<string, Draft> {
  const sample = sampleOf(wf);
  return Object.fromEntries(fields.map((f) => [f.name, f.name in sample ? toDraft(f, sample[f.name]) : EMPTY[f.kind]]));
}

/** The run's input from the form: the main fields always (as the JSON input always had them), the others once they
 * were edited; with the fields whose text cannot be read. Edits of fields the workflow no longer has are left out. */
export function buildInput(fields: InputField[], initial: Record<string, Draft>, edited: Record<string, Draft>): {
  input: Record<string, unknown>; errors: Record<string, string>;
} {
  const input: Record<string, unknown> = {};
  const errors: Record<string, string> = {};
  for (const f of fields) {
    if (!f.primary && !(f.name in edited)) continue;
    const { value, error } = fromDraft(f, edited[f.name] ?? initial[f.name] ?? EMPTY[f.kind]);
    if (error) errors[f.name] = error;
    else if (value !== undefined) input[f.name] = value;
  }
  return { input, errors };
}

/** The form's edits from a JSON input (switching back from JSON): every field the JSON names, as text. */
export function draftsFrom(fields: InputField[], input: Record<string, unknown>): Record<string, Draft> {
  return Object.fromEntries(fields.filter((f) => f.name in input).map((f) => [f.name, toDraft(f, input[f.name])]));
}

/** A starter input as JSON: the input form's first values (the workflow's sample input, else typed empty values). */
export function sampleInput(wf: WF): string {
  const fields = inputFields(wf);
  return JSON.stringify(buildInput(fields, initialDrafts(wf, fields), {}).input, null, 2);
}
