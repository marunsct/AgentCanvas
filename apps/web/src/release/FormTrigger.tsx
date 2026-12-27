/** Form triggers (HELP-4): a public page, behind a link, that asks for some of the workflow's input fields and starts
 * a run with what is sent. The builder ticks the fields and names them for people; the link is shown to copy or
 * open, and a new link stops the old one. */
import { useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import type { TriggerCreated, TriggerOut } from "../api/generated";
import { useT } from "../i18n";
import type { WF } from "../ir/model";
import { confirmDialog } from "../ui/dialog";
import { type InputField, inputFields } from "../run/inputForm";
import { CopyText } from "./CopyText";

export type FormDraft = {
  title: string; description: string; fields: string[]; labels: Record<string, string>;
  help: Record<string, string>; // a line under a field, for the person who fills it in
  inputs: Record<string, string>; // a text field -> line, email, date or text
  required: string[]; // the fields that must be filled in
  submit_label: string; success_message: string;
  status_page: boolean; // the visitor gets a page that says how it went
  status_fields: string[]; // the output fields it shows once done
};

/** The fields a run of this workflow returns, as the server counts them (ir/contract.py `output_names`). */
const outputsOf = (wf: WF | null | undefined): string[] => {
  const chosen = (wf?.settings as { output_channels?: string[] | null } | undefined)?.output_channels;
  return chosen?.length ? chosen : (wf?.state.channels ?? []).filter((c) => ["out", "inout"].includes(c.io ?? "inout")).map((c) => c.name);
};

/** A new form's settings: the workflow's main input fields, ticked, with no labels of their own yet. The button and the
 * thank-you line are saved in the trigger's config: they stay the server's English defaults, which a form's page shows in
 * its reader's language (api/v1/forms.py). Pure. */
export function draftFor(wf: WF | null, title = ""): FormDraft {
  const fields = wf ? inputFields(wf, true) : [];
  const main = fields.filter((f) => f.primary);
  return {
    title: title || wf?.name || "Form", description: "", fields: (main.length ? main : fields).map((f) => f.name), labels: {}, help: {}, inputs: {}, required: [],
    submit_label: "Send", success_message: "Thank you. We have received your answers.", status_page: false, status_fields: [],
  };
}

/** The draft as the trigger's config: no empty labels, fields in the workflow's order (null: every main field). */
export function configOf(d: FormDraft, all: InputField[]): Record<string, unknown> {
  const order = all.map((f) => f.name);
  const fields = order.length ? order.filter((n) => d.fields.includes(n)) : d.fields;
  const texts = (given: Record<string, string>) =>
    Object.fromEntries(Object.entries(given).map(([k, v]) => [k, v.trim()]).filter(([k, v]) => v && fields.includes(k)));
  return {
    title: d.title.trim() || "Form", description: d.description.trim(), fields: fields.length ? fields : null,
    labels: texts(d.labels), help: texts(d.help), inputs: texts(d.inputs),
    required: fields.filter((n) => d.required.includes(n)),
    submit_label: d.submit_label.trim() || "Send", success_message: d.success_message.trim() || "Thank you.",
    status_page: d.status_page, status_fields: d.status_page ? d.status_fields : [],
  };
}

/** The form's settings from a trigger's config, for editing. Pure. */
export function draftOf(config: Record<string, unknown>, wf: WF | null): FormDraft {
  const base = draftFor(wf);
  const s = (k: string, d: string) => (typeof config[k] === "string" ? (config[k] as string) : d);
  // a form made before it had lines of its own shows the data fields' descriptions: they are here to be reworded
  const shown = Object.fromEntries((wf ? inputFields(wf, true) : []).filter((f) => f.description).map((f) => [f.name, f.description!]));
  return {
    help: config.help && typeof config.help === "object" ? { ...(config.help as Record<string, string>) } : shown,
    inputs: config.inputs && typeof config.inputs === "object" ? { ...(config.inputs as Record<string, string>) } : {},
    required: Array.isArray(config.required) ? (config.required as string[]) : [],
    title: s("title", base.title), description: s("description", ""),
    fields: Array.isArray(config.fields) ? (config.fields as string[]) : base.fields,
    labels: config.labels && typeof config.labels === "object" ? { ...(config.labels as Record<string, string>) } : {},
    submit_label: s("submit_label", base.submit_label), success_message: s("success_message", base.success_message),
    status_page: config.status_page === true, status_fields: Array.isArray(config.status_fields) ? (config.status_fields as string[]) : [],
  };
}

function FormSettings({ draft, onChange, fields, outputs }: {
  draft: FormDraft; onChange: (d: FormDraft) => void; fields: InputField[]; outputs: string[];
}) {
  const t = useT();
  const set = (patch: Partial<FormDraft>) => onChange({ ...draft, ...patch });
  return (
    <div className="form-settings small">
      <label>{t("formTrigger.title")} <input aria-label={t("formTrigger.titleLabel")} value={draft.title} maxLength={120} onChange={(e) => set({ title: e.target.value })} /></label>
      <label>{t("formTrigger.description")}
        <textarea aria-label={t("formTrigger.descriptionLabel")} rows={2} maxLength={2000} value={draft.description} onChange={(e) => set({ description: e.target.value })} />
      </label>
      {fields.length > 0 ? (
        <table aria-label={t("formTrigger.fields")}>
          <thead><tr><th>{t("formTrigger.ask")}</th><th>{t("formTrigger.field")}</th><th>{t("formTrigger.shownAs")}</th><th>{t("formBuilder.required")}</th><th>{t("formBuilder.input")}</th><th>{t("formBuilder.help")}</th></tr></thead>
          <tbody>
            {fields.map((f) => {
              const on = draft.fields.includes(f.name);
              return (
                <tr key={f.name}>
                  <td><input type="checkbox" aria-label={t("formTrigger.askFor", { field: f.name })} checked={on}
                    onChange={() => set({ fields: on ? draft.fields.filter((n) => n !== f.name) : [...draft.fields, f.name] })} /></td>
                  <td><code>{f.name}</code></td>
                  <td><input aria-label={t("formTrigger.labelFor", { field: f.name })} disabled={!on} placeholder={f.name} maxLength={120}
                    value={draft.labels[f.name] ?? ""} onChange={(e) => set({ labels: { ...draft.labels, [f.name]: e.target.value } })} /></td>
                  <td><input type="checkbox" aria-label={t("formBuilder.requiredFor", { field: f.name })} disabled={!on} checked={draft.required.includes(f.name)}
                    onChange={() => set({ required: draft.required.includes(f.name) ? draft.required.filter((n) => n !== f.name) : [...draft.required, f.name] })} /></td>
                  <td>{f.options ? <span className="small">{t("formBuilder.input.choices", { choices: f.options.join(", ") })}</span>
                    : f.input === "date" || f.input === "datetime" ? <span className="small">{t("formBuilder.input.date")}</span> : f.kind === "string" && (
                    <select aria-label={t("formBuilder.inputFor", { field: f.name })} disabled={!on} value={draft.inputs[f.name] ?? "text"}
                      onChange={(e) => set({ inputs: { ...draft.inputs, [f.name]: e.target.value } })}>
                      <option value="line">{t("formBuilder.input.line")}</option>
                      <option value="email">{t("formBuilder.input.email")}</option>
                      <option value="date">{t("formBuilder.input.date")}</option>
                      <option value="text">{t("formBuilder.input.text")}</option>
                    </select>
                  )}</td>
                  <td><input aria-label={t("formBuilder.helpFor", { field: f.name })} disabled={!on} maxLength={500}
                    value={draft.help[f.name] ?? ""} onChange={(e) => set({ help: { ...draft.help, [f.name]: e.target.value } })} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : <p className="muted">{t("formTrigger.openWorkflow")}</p>}
      <div className="row gap wrap">
        <label>{t("formTrigger.button")} <input aria-label={t("formTrigger.buttonLabel")} value={draft.submit_label} maxLength={60} onChange={(e) => set({ submit_label: e.target.value })} size={12} /></label>
        <label className="grow">{t("formTrigger.thanks")}
          <input aria-label={t("formTrigger.thanksLabel")} value={draft.success_message} maxLength={500} onChange={(e) => set({ success_message: e.target.value })} />
        </label>
      </div>
      <label className="row gap">
        <input type="checkbox" checked={draft.status_page} onChange={(e) => set({ status_page: e.target.checked })} />
        {t("formTrigger.status")}
      </label>
      {draft.status_page && (
        <fieldset data-testid="form-status-fields">
          <legend>{t("formTrigger.statusFields")}</legend>
          {outputs.map((name) => {
            const on = draft.status_fields.includes(name);
            return (
              <label key={name} className="row gap">
                <input type="checkbox" checked={on}
                  onChange={() => set({ status_fields: on ? draft.status_fields.filter((n) => n !== name) : [...draft.status_fields, name] })} />
                <code>{name}</code>
              </label>
            );
          })}
          <p className="muted">{t("formTrigger.statusNote")}</p>
        </fieldset>
      )}
    </div>
  );
}

export function NewFormTrigger({ onCreate, wf }: {
  onCreate: (config: Record<string, unknown>) => Promise<boolean | void>; wf?: WF | null;
}) {
  const t = useT();
  const fields = useMemo(() => (wf ? inputFields(wf, true) : []), [wf]);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<FormDraft>(() => draftFor(wf ?? null));
  const none = fields.length > 0 && draft.fields.length === 0;
  if (!open) {
    return (
      <button type="button" className="small" onClick={() => { setDraft(draftFor(wf ?? null)); setOpen(true); }}>
        {t("formTrigger.add")}
      </button>
    );
  }
  return (
    <fieldset className="form-builder">
      <legend className="small">{t("formTrigger.legend")}</legend>
      <FormSettings draft={draft} onChange={setDraft} fields={fields} outputs={outputsOf(wf)} />
      <p className="small muted">{t("formTrigger.note")}</p>
      {none && <p className="small muted">{t("formTrigger.tickOne")}</p>}
      <div className="row gap">
        <button type="button" className="small" disabled={none}
          onClick={() => void onCreate(configOf(draft, fields)).then((ok) => { if (ok !== false) setOpen(false); })}>{t("formTrigger.make")}</button>
        <button type="button" className="link small" onClick={() => setOpen(false)}>{t("common.cancel")}</button>
      </div>
    </fieldset>
  );
}

/** The page's full address. */
export const formLink = (path: string) => `${location.origin}${path}`;

/** A form in the list: its link (to copy or open), its settings, and a new link. */
export function FormRow({ t: trigger, act, onShown, wf }: {
  t: TriggerOut; act: (call: () => Promise<unknown>) => Promise<void>; onShown: (t: TriggerCreated) => void; wf?: WF | null;
}) {
  const t = useT();
  const fields = useMemo(() => (wf ? inputFields(wf, true) : []), [wf]);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<FormDraft>(() => draftOf(trigger.config, wf ?? null));
  const patch = (json: Record<string, unknown>) => act(async () => {
    const out = await apiFetch<TriggerCreated>(`/triggers/${trigger.id}`, { method: "PATCH", json });
    if (out.form_url) onShown(out);
  });
  const rotate = async () => {
    if (!await confirmDialog({
      title: t("formTrigger.newLinkTitle"), body: t("formTrigger.newLinkBody"),
      confirm: t("formTrigger.newLink"), danger: true,
    })) return;
    await patch({ rotate_secret: true });
  };
  return (
    <div className="webhook-row small" data-testid="form-row">
      <div className="row gap wrap">
        <b>{String(trigger.config.title ?? t("formTrigger.untitled"))}</b>
        {trigger.form_url ? (
          <>
            <CopyText text={formLink(trigger.form_url)} label={t("formTrigger.link")} testId="form-link" />
            <a href={trigger.form_url} target="_blank" rel="noreferrer noopener" className="small">{t("formTrigger.open")}</a>
          </>
        ) : <span className="muted">{t("formTrigger.linkHidden")}</span>}
      </div>
      <div className="row gap wrap">
        <button type="button" className="link small" aria-expanded={editing} onClick={() => { setDraft(draftOf(trigger.config, wf ?? null)); setEditing(!editing); }}>{t("formTrigger.edit")}</button>
        <button type="button" className="link small" onClick={() => void rotate()}>{t("formTrigger.newLink")}</button>
      </div>
      {editing && (
        <div>
          <FormSettings draft={draft} onChange={setDraft} fields={fields} outputs={outputsOf(wf)} />
          <button type="button" className="small" onClick={() => void patch({ config: configOf(draft, fields) }).then(() => setEditing(false))}>{t("common.save")}</button>
        </div>
      )}
    </div>
  );
}
