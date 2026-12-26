/** Add or edit an evaluator with a form per kind (built from the kind's config schema, GET /evaluator-kinds)
 * instead of typing its config as JSON. */
import Form from "@rjsf/core";
import type { RJSFSchema, UiSchema } from "@rjsf/utils";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import type { EvaluatorKindOut, EvaluatorOut } from "../api/generated";
import { JsonSchemaField } from "../inspector/JsonSchemaField";
import { toast } from "../ui/dialog";
import { useSubmitOnce } from "../ui/useSubmitOnce";
import { BUTTON_TEMPLATES, withItemDefaults } from "../ui/rjsfTemplates";
import { validator } from "../ui/validator";
import { numberIn } from "./rules";

/** Pydantic writes an optional field as anyOf [X, null]: a form wants X (left empty means null). */
export function formSchema(schema: unknown): RJSFSchema {
  const walk = (s: unknown): unknown => {
    if (Array.isArray(s)) return s.map(walk);
    if (!s || typeof s !== "object") return s;
    const o = s as Record<string, unknown>;
    if (Array.isArray(o.anyOf)) {
      const real = o.anyOf.filter((x) => !(x && typeof x === "object" && (x as { type?: string }).type === "null"));
      if (real.length === 1) {
        const { anyOf: _drop, ...rest } = o;
        return walk({ ...(real[0] as object), ...rest });
      }
    }
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(o)) out[k] = walk(v);
    if (out.default === null) delete out.default;
    return out;
  };
  return withItemDefaults(walk(schema)) as RJSFSchema;
}

/** The form for one kind's settings: without the config class's name and comment on top (the kind says what it does),
 * with the workflow's fields to pick from and, for a composite, the evaluators it can combine. */
export function kindForm(schema: unknown, fields: string[], combinable: string[]): { schema: RJSFSchema; ui: UiSchema } {
  const { title: _title, description: _description, ...form } = formSchema(schema);
  const props = { ...form.properties } as Record<string, RJSFSchema>;
  const ui: UiSchema = { "ui:submitButtonOptions": { norender: true } };
  for (const long of ["rubric", "question", "policy"]) if (props[long]) ui[long] = { "ui:widget": "textarea" };
  if (props.channel) props.channel = { ...props.channel, examples: fields };
  if (props.channels) props.channels = { ...props.channels, items: { ...(props.channels.items as RJSFSchema), examples: fields } };
  if (props.schema) ui.schema = { "ui:field": "json_schema" };
  if (props.evaluators) {
    props.evaluators = { ...props.evaluators, uniqueItems: true, items: { type: "string", enum: combinable } };
    ui.evaluators = { "ui:widget": "checkboxes" };
  }
  return { schema: { ...form, properties: props }, ui };
}

export function useEvaluatorKinds() {
  return useQuery({ queryKey: ["evaluator-kinds"], queryFn: () => apiFetch<EvaluatorKindOut[]>("/evaluator-kinds"), staleTime: Infinity });
}

const FIELDS = { json_schema: JsonSchemaField };

/** `fields`: the workflow's output fields; `others`: its evaluators. */
export function EvaluatorForm({ wfId, editing, fields = [], others = [], onDone }: {
  wfId: string; editing?: EvaluatorOut; fields?: string[]; others?: EvaluatorOut[]; onDone: () => void;
}) {
  const qc = useQueryClient();
  const kinds = useEvaluatorKinds();
  const [name, setName] = useState(editing?.name ?? "");
  const [kind, setKind] = useState<string>(editing?.kind ?? "exact");
  const [config, setConfig] = useState<Record<string, unknown>>((editing?.config as Record<string, unknown>) ?? {});
  const [threshold, setThreshold] = useState(editing?.threshold != null ? String(editing.threshold) : "");
  const current = kinds.data?.find((k) => k.kind === kind);
  const form = useMemo(() => current && kindForm(current.config_schema, fields,
    others.filter((e) => e.id !== editing?.id && e.kind !== "composite" && e.kind !== "pairwise").map((e) => e.name)),
  [current, fields, others, editing?.id]);
  const save = useMutation({
    mutationFn: () => {
      const body = { config, threshold: numberIn(threshold, "pass at", 0, 1) };
      return editing
        ? apiFetch<EvaluatorOut>(`/evaluators/${editing.id}`, { method: "PATCH", json: { ...body, name } })
        : apiFetch<EvaluatorOut>(`/workflows/${wfId}/evaluators`, { method: "POST", json: { ...body, name, kind } });
    },
    onSuccess: () => {
      toast(editing ? `Saved ${name}` : `Added ${name}`);
      void qc.invalidateQueries({ queryKey: ["evaluators", wfId] });
      onDone();
    },
  });
  const once = useSubmitOnce(() => save.mutateAsync());
  return (
    <form className="policy-form evaluator-form" aria-label={editing ? "Edit evaluator" : "New evaluator"} {...once}>
      <div className="row gap wrap">
        <input required placeholder="Evaluator name" aria-label="evaluator name" value={name} onChange={(e) => setName(e.target.value)} />
        <select aria-label="evaluator kind" value={kind} disabled={Boolean(editing)}
          onChange={(e) => { setKind(e.target.value); setConfig({}); }}>
          {kinds.data?.map((k) => <option key={k.kind} value={k.kind}>{k.label}</option>)}
        </select>
        <input aria-label="threshold" placeholder={`pass at ${current?.default_threshold ?? 1}`} value={threshold} inputMode="decimal"
          onChange={(e) => setThreshold(e.target.value)} style={{ width: 130 }} title="the score (0 to 1) at which a result passes" />
      </div>
      {current && <p className="muted small">{current.description}</p>}
      {form && (
        <Form key={kind} tagName="div" schema={form.schema} validator={validator} formData={config} fields={FIELDS}
          templates={{ ButtonTemplates: BUTTON_TEMPLATES }} uiSchema={form.ui}
          onChange={(e) => setConfig((e.formData ?? {}) as Record<string, unknown>)} />
      )}
      {kinds.isError && <p className="error-text small">Could not load the evaluator kinds: {(kinds.error as Error).message}</p>}
      <div className="row gap">
        <button type="submit" className="primary" disabled={save.isPending || !name.trim()}>{editing ? "Save evaluator" : "Add evaluator"}</button>
        <button type="button" onClick={onDone}>Cancel</button>
      </div>
      {save.error && <p role="alert" className="error-text">{(save.error as Error).message}</p>}
    </form>
  );
}
