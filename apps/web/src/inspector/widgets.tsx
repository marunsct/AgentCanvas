/** Custom RJSF widgets for AgentCanvas config formats (M2-T7). */
import type { WidgetProps } from "@rjsf/utils";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { useShallow } from "zustand/react/shallow";
import { apiFetch } from "../api/client";
import { PROJECT_ID, useModelHealth, useModelProviders, useSetup } from "../api/queries";
import type { TestOut, UsedProjectModel } from "../api/generated";
import { toast } from "../ui/dialog";
import { useT } from "../i18n";
import { typeLabel } from "../ir/files";
import { innerWorkflow } from "../ir/model";
import { newField } from "./StateDesigner";
import { ModelPicker } from "../ui/ModelPicker";
import { ModelStatus } from "../ui/ModelStatus";
import { useDebounced } from "../ui/useDebounced";
import type { ProviderInfo } from "../api/types";
import { useEditor } from "../editor/store";
import { ConnectorActionWidget, ConnectorWidget } from "./ConnectorFields";
import { ConnectorConnectionWidget } from "../settings/ConnectionPicker";
import { estimateTokens } from "./schema";
import { describeDuration, describeTime } from "./wait";
import { ActionConnectionWidget, DataTableWidget } from "./ActionFields";
import { GuardConnectionWidget } from "./GuardConnectionWidget";
import { type DataField, PromptText } from "./PromptText";
import { SavedPrompt, useLinkedPrompt } from "./SavedPrompt";

function useChannels(): string[] {
  return useEditor(useShallow((s) => s.wf?.state.channels.map((c) => c.name) ?? NONE));
}

const NONE: string[] = [];

export function PromptWidget(props: WidgetProps) {
  const { id, value, onChange, readonly, disabled, name, schema } = props;
  const fields = useDataFields();
  const text = typeof value === "string" ? value : "";
  // a block's prompt setting (not a template's) can follow one of the project's saved prompts (AIQ-10)
  const nodeId = schema.format === "prompt" ? (props.registry.formContext as { elementId?: string } | undefined)?.elementId : undefined;
  const linked = useLinkedPrompt(nodeId, name);
  const saved = nodeId ? <SavedPrompt nodeId={nodeId} field={name} disabled={disabled || readonly} /> : null;
  if (linked) return saved;
  return (
    <>
      <PromptText id={id} value={text} onChange={onChange} fields={fields} disabled={disabled || readonly}
        after={<span className="muted">≈ {estimateTokens(text)} tokens</span>} />
      {saved}
    </>
  );
}

/** The workflow's data fields with what each holds, for the Insert data menu. */
function useDataFields(): DataField[] {
  const channels = useEditor((s) => s.wf?.state.channels);
  return useMemo(() => channels?.map((c) => ({ name: c.name, description: c.description ?? undefined })) ?? [], [channels]);
}

export function ChannelWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly } = props;
  const t = useT();
  const channels = useChannels();
  const known = typeof value !== "string" || !value || channels.includes(value);
  const nodeId = (props.registry?.formContext as { elementId?: string } | undefined)?.elementId;
  const decides = useEditor((s) => props.name === "output" && s.wf?.nodes.find((n) => n.id === nodeId)?.type === "core.approval");
  const chosen = useEditor((s) => s.wf?.state.channels.find((c) => c.name === value));
  const pick = (
    <select id={id} value={typeof value === "string" ? value : ""} disabled={disabled || readonly}
      onChange={(e) => onChange(e.target.value || undefined)} className={known ? "" : "invalid"}>
      <option value="">— choose a data field —</option>
      {!known && <option value={value as string}>{value as string} (not declared)</option>}
      {channels.map((c) => <option key={c} value={c}>{c}</option>)}
    </select>
  );
  if (!decides) return pick;
  // where a person's decision goes: a new workflow has only text fields, and a text field shows "true" as its answer
  const addField = () => {
    const { wf, dispatch } = useEditor.getState();
    if (!wf) return;
    const { field, add } = newField(wf.state.channels, "approved", { type: { type: "boolean" }, io: "out" });
    dispatch([add]);
    onChange(field.name);
  };
  return (
    <>
      {pick}
      {chosen && typeLabel(chosen.type) !== "boolean" && <p className="warn-text small" role="status">{t("inspector.decision.notYesNo", { field: chosen.name })}</p>}
      {!disabled && !readonly && <button type="button" className="link small" onClick={addField}>{t("inspector.decision.newField")}</button>}
    </>
  );
}

export function CelWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly } = props;
  const [error, setError] = useState<string | null>(null);
  const text = typeof value === "string" ? value : "";
  useEffect(() => {
    if (!text) return setError(null);
    // an answer about older text (a slow server) must not land after the answer about the current text
    let live = true;
    const ac = new AbortController();
    const t = setTimeout(() => {
      apiFetch<{ ok: boolean; error?: string | null }>("/expressions/check",
        { method: "POST", json: { kind: "cel", source: text }, signal: ac.signal })
        .then((r) => { if (live) setError(r.ok ? null : r.error ?? "invalid"); })
        .catch(() => { if (live) setError(null); });
    }, 300);
    return () => { live = false; clearTimeout(t); ac.abort(); };
  }, [text]);
  return (
    <div>
      <input id={id} className={`mono${error ? " invalid" : ""}`} value={text} disabled={disabled || readonly}
        placeholder='state.urgency == "high"' onChange={(e) => onChange(e.target.value)} />
      {error && <div className="field-error">{error}</div>}
    </div>
  );
}

/** Where a provider's models get their key or server from, in one line under the model field. */
export function providerHint(p: ProviderInfo): string {
  const parts = [p.label];
  if (!p.installed) parts.push(`not installed on this server (install ${p.package})`);
  if (p.key_env) parts.push(`key: the project secret or server variable ${p.key_env}`);
  if (p.local && p.base_url) parts.push(`runs on your machine, default ${p.base_url}`);
  if (p.optional_key_env) parts.push(`optional key: ${p.optional_key_env}`);
  if (p.base_url_required) parts.push("set the Base URL below");
  if (p.notes) parts.push(p.notes);
  return parts.join(" · ");
}

/** The selected model block (its address and key, for Test connection; whether it follows the project's model). */
function useSelectedModelBlock(): { id: string; config: Record<string, unknown> } | undefined {
  return useEditor(useShallow((s) => {
    const wf = s.wf && s.drill.length ? innerWorkflow(s.wf, s.drill) : s.wf;
    const r = wf?.resources.find((x) => x.id === s.selected);
    return r ? { id: r.id, config: (r.config ?? {}) as Record<string, unknown> } : undefined;
  }));
}

export function ModelWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly } = props;
  const providers = useModelProviders().data ?? [];
  const text = typeof value === "string" ? value : "";
  const block = useSelectedModelBlock();
  const config = block?.config;
  const project = useSetup().data?.default_model;
  const follows = Boolean(config?.use_project_model);
  // a block that follows the project's model runs with it, not with the copy it was saved with: show and test that
  const following = follows && project ? project : null;
  const model = following ? following.model : text;
  const provider = providers.find((p) => p.id === model.split(":")[0]);
  const settled = useDebounced(model, 400); // typed under Other…: asked when the typing pauses, not per key
  const health = useModelHealth(following ? null : settled, settled.includes(":"));
  const test = useMutation({
    mutationFn: () => apiFetch<TestOut>(`/projects/${PROJECT_ID}/model-health/test`, {
      method: "POST",
      json: following
        ? { model: following.model, base_url: following.base_url || null, api_key: following.api_key || null }
        : { model: text, base_url: config?.base_url || null, api_key: config?.api_key || null },
    }),
  });
  const pick = (m: string) => {
    test.reset();
    const dispatch = useEditor.getState().dispatch;
    if (block && m === "" && project) { // follow the project's model: its model, address and key, and the flag
      dispatch([{ op: "UpdateResource", id: block.id, patch: { config: {
        model: project.model, base_url: project.base_url ?? null, api_key: project.api_key ?? null, use_project_model: true,
      } } }]);
    } else if (block && follows) { // a model of its own: it stops following
      dispatch([{ op: "UpdateResource", id: block.id, patch: { config: { model: m || null, use_project_model: null } } }]);
    } else onChange(m || undefined);
  };
  return (
    <>
      <ModelPicker id={id} label="model" value={follows && project ? "" : text} disabled={disabled || readonly} onChange={pick}
        project={project ? `The project's model (${project.model})` : undefined} />
      {follows && <p className="small muted" data-testid="model-follows">Follows the project's model: when it changes in{" "}
        <Link to="/settings/models">Settings › Models</Link>, this block changes with it.</p>}
      {model.includes(":") && (
        <p className="small muted" data-testid="model-provider-hint">
          {provider ? providerHint(provider) : `Unknown provider "${model.split(":")[0]}": AgentCanvas passes it to LangChain's init_chat_model as is.`}
        </p>
      )}
      {model.includes(":") && (
        <div className="row gap wrap small" data-testid="model-block-status">
          <ModelStatus health={health.data} />
          {!readonly && <button type="button" className="small" disabled={test.isPending} onClick={() => test.mutate()}>
            {test.isPending ? "Testing…" : "Test connection"}
          </button>}
        </div>
      )}
      {test.data?.ok && <p className="ok-text small" data-testid="model-test">Connected. The model replied: “{test.data.reply}”</p>}
      {test.data && !test.data.ok && <p className="error-text small" data-testid="model-test">{test.data.error}</p>}
      {test.error && <p className="error-text small">{(test.error as Error).message}</p>}
      {project && !readonly && !disabled && block && <UseProjectModelEverywhere />}
    </>
  );
}

/** "Use the project's model in every model block" of this workflow: saved as one edit on the server (a new version,
 * validated), then the editor loads it. */
function UseProjectModelEverywhere() {
  const qc = useQueryClient();
  const all = useMutation({
    mutationFn: async () => {
      const { flush, workflowId } = useEditor.getState();
      await flush(); // the edits made so far first: the action is an edit on top of them
      const { version } = useEditor.getState();
      const out = await apiFetch<UsedProjectModel>(`/workflows/${workflowId}/use-project-model`, { method: "POST", version });
      if (workflowId) await useEditor.getState().load(workflowId);
      return out;
    },
    onSuccess: (out) => {
      void qc.invalidateQueries({ queryKey: ["workflows"] });
      toast(out.blocks ? `${out.blocks} model block(s) now follow the project's model` : "Every model block follows the project's model already");
    },
  });
  return (
    <p className="small">
      <button type="button" className="link small" disabled={all.isPending} onClick={() => all.mutate()} data-testid="use-project-model-everywhere">
        Use the project's model in every model block of this workflow
      </button>
      {all.error && <span className="error-text"> {(all.error as Error).message}</span>}
    </p>
  );
}

export function MonoWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly, placeholder } = props;
  return <input id={id} className="mono" value={typeof value === "string" ? value : ""} placeholder={placeholder}
    disabled={disabled || readonly} onChange={(e) => onChange(e.target.value)} />;
}

/** A knowledge base of this project, chosen from the list (a name no knowledge base has stays visible, marked). */
export function KnowledgeBaseWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly } = props;
  const bases = useQuery({ queryKey: ["knowledge", PROJECT_ID], queryFn: () => apiFetch<{ name: string; documents: number }[]>(`/projects/${PROJECT_ID}/knowledge`) });
  const names = (bases.data ?? []).map((b) => b.name);
  const known = typeof value !== "string" || !value || !bases.data || names.includes(value);
  return (
    <>
      <select id={id} value={typeof value === "string" ? value : ""} disabled={disabled || readonly}
        onChange={(e) => onChange(e.target.value || undefined)} className={known ? "" : "invalid"}>
        <option value="">— choose a knowledge base —</option>
        {!known && <option value={value as string}>{value as string} (not in this project)</option>}
        {bases.data?.map((b) => <option key={b.name} value={b.name}>{b.name} ({b.documents} documents)</option>)}
      </select>
      {bases.data && bases.data.length === 0 && <p className="small muted">No knowledge bases yet: add one on the <Link to="/knowledge">Knowledge</Link> page.</p>}
    </>
  );
}

/** A member's email address (who may decide an approval): typed, with the organisation's members suggested. */
export function MemberEmailWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly } = props;
  const members = useQuery({ queryKey: ["members"], queryFn: () => apiFetch<{ email: string }[]>("/org/members") });
  const emails = (members.data ?? []).map((m) => m.email);
  const text = typeof value === "string" ? value : "";
  const known = !text || !members.data || emails.some((e) => e.toLowerCase() === text.trim().toLowerCase());
  return (
    <>
      <input id={id} type="email" list={`${id}_members`} value={text} placeholder="name@example.com"
        className={known ? "" : "invalid"} disabled={disabled || readonly} onChange={(e) => onChange(e.target.value || undefined)} />
      <datalist id={`${id}_members`}>{emails.map((e) => <option key={e} value={e} />)}</datalist>
      {!known && <p className="small muted">Not a member of this organisation: they cannot decide until they join.</p>}
    </>
  );
}

/** A Wait step's duration (`3d`, `2h 30m`, a template): typed, with what it means said under it. */
export function WaitDurationWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly } = props;
  const text = typeof value === "string" ? value : "";
  const said = describeDuration(text);
  return (
    <>
      <input id={id} value={text} placeholder="3d, 2h 30m, PT45M or {{ state.delay }}" spellCheck={false}
        className={said.ok ? "mono" : "mono invalid"} disabled={disabled || readonly}
        onChange={(e) => onChange(e.target.value || undefined)} />
      {said.text && <p className={`small ${said.ok ? "muted" : "error-text"}`} data-testid={`${id}-said`}>{said.text}</p>}
    </>
  );
}

/** A Wait step's time: typed (or a template), or picked from a calendar, with what it means said under it. */
export function WaitTimeWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly, formContext } = props;
  const text = typeof value === "string" ? value : "";
  const timezone = (formContext as { timezone?: string } | undefined)?.timezone;
  const said = describeTime(text, timezone);
  const picked = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(text) ? text : "";
  return (
    <>
      <div className="row gap">
        <input id={id} value={text} placeholder="2026-12-01T09:00 or {{ state.follow_up_at }}" spellCheck={false}
          className={said.ok ? "mono" : "mono invalid"} disabled={disabled || readonly}
          onChange={(e) => onChange(e.target.value || undefined)} />
        <input type="datetime-local" aria-label="pick a date and time" value={picked} disabled={disabled || readonly}
          onChange={(e) => onChange(e.target.value || undefined)} />
      </div>
      {said.text && <p className={`small ${said.ok ? "muted" : "error-text"}`} data-testid={`${id}-said`}>{said.text}</p>}
    </>
  );
}

export const WIDGETS = {
  prompt: PromptWidget, template: PromptWidget, channel: ChannelWidget, cel: CelWidget, model: ModelWidget,
  import_path: MonoWidget, regex: MonoWidget, url_template: MonoWidget, knowledge_base: KnowledgeBaseWidget,
  member_email: MemberEmailWidget, wait_duration: WaitDurationWidget, wait_time: WaitTimeWidget,
  connector: ConnectorWidget, connector_action: ConnectorActionWidget, connector_connection: ConnectorConnectionWidget, action_connection: ActionConnectionWidget,
  data_table: DataTableWidget, guard_connection: GuardConnectionWidget,
};
