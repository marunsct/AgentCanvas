/** A deployment as an app for your colleagues (HELP-6): switch it on, say how it shows in their Apps gallery and who
 * finds it, pick a form or a chat and the output fields its result shows, and see the form as they will. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { AppSettingsOut, DeploymentOut, LayoutItem } from "../api/generated";
import { AppForm } from "../apps/AppForm";
import { APP_ICONS, AppIcon } from "../apps/AppIcon";

type Kind = NonNullable<LayoutItem["kind"]>;
const KINDS: { id: Kind; label: string }[] = [
  { id: "auto", label: "Pick by the value" }, { id: "text", label: "Text" }, { id: "markdown", label: "Formatted text" },
  { id: "table", label: "Table" }, { id: "file", label: "File to download" }, { id: "json", label: "Data (JSON)" },
];
const AUDIENCES = [
  { id: "org", label: "Everyone in the organisation" },
  { id: "project", label: "The members of this project" },
  { id: "link", label: "Only people I send the link to (in the organisation)" },
] as const;

export function AppSection({ deployment }: { deployment: DeploymentOut }) {
  const qc = useQueryClient();
  const key = ["app-settings", deployment.id];
  const settings = useQuery({ queryKey: key, queryFn: () => apiFetch<AppSettingsOut>(`/deployments/${deployment.id}/app`) });
  const [form, setForm] = useState({ title: "", description: "", icon: "", category: "", submit_label: "" });
  const [layout, setLayout] = useState<LayoutItem[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const seeded = useRef<string | null>(null);
  const seed = (d: AppSettingsOut) => {
    setForm({ title: d.title, description: d.description, icon: d.icon, category: d.category, submit_label: d.submit_label });
    setLayout(d.output_layout);
  };
  useEffect(() => { // once per deployment, so a refetch does not wipe what is being typed
    if (!settings.data || seeded.current === deployment.id) return;
    seeded.current = deployment.id;
    seed(settings.data);
  }, [settings.data, deployment.id]);
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => apiFetch<AppSettingsOut>(`/deployments/${deployment.id}/app`, { method: "PUT", json: body }),
    onSuccess: (out, body) => {
      qc.setQueryData(key, out);
      if ("title" in body) seed(out);
      setNote(typeof body.enabled === "boolean" ? (body.enabled ? "The app is on." : "The app is off.") : "Saved.");
      void qc.invalidateQueries({ queryKey: ["apps"] });
    },
  });
  const d = settings.data;
  const id = `app-${deployment.id}`;
  if (settings.isPending) return <p className="muted small" role="status">Loading…</p>;
  if (!d) return <p className="error-text small" role="alert">Could not load the app settings: {(settings.error as Error)?.message}</p>;
  const url = `${location.origin}${d.path}`;
  const chosen = new Map(layout.map((i) => [i.field, i]));
  const toggleField = (field: string, on: boolean) =>
    setLayout((l) => (on ? [...l, { field, label: "", kind: "auto" }] : l.filter((i) => i.field !== field)));
  const editField = (field: string, change: Partial<LayoutItem>) =>
    setLayout((l) => l.map((i) => (i.field === field ? { ...i, ...change } : i)));
  return (
    <details className="connect share-box small" data-testid={`app-section-${deployment.environment}`} open={d.enabled || undefined}>
      <summary>An app for your colleagues</summary>
      <p>
        People in your organisation open it from <b>Apps</b> and run it without being able to change it. Give people
        the <b>user</b> role to let them use apps and nothing else.
      </p>
      {save.error && <p className="error-text" role="alert">{(save.error as Error).message}</p>}
      {note && <p className="muted" role="status">{note}</p>}
      <label className="row gap">
        <input type="checkbox" checked={d.enabled} disabled={save.isPending} data-testid={`${id}-enabled`}
          onChange={(e) => save.mutate({ enabled: e.target.checked })} />
        Show it as an app
      </label>
      {d.enabled && (
        <p>Its address: <a href={d.path} target="_blank" rel="noreferrer" data-testid={`${id}-link`}>{url}</a></p>
      )}
      <form className="stack" onSubmit={(e) => {
        e.preventDefault();
        save.mutate({ ...form, output_layout: layout });
      }}>
        <label htmlFor={`${id}-title`}>Name</label>
        <input id={`${id}-title`} value={form.title} maxLength={120} onChange={(e) => setForm({ ...form, title: e.target.value })} />
        <label htmlFor={`${id}-description`}>What it does, in a sentence</label>
        <textarea id={`${id}-description`} rows={2} maxLength={1000} value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })} />
        <div className="row gap">
          <label className="stack">Category
            <input value={form.category} maxLength={60} placeholder="e.g. Support" onChange={(e) => setForm({ ...form, category: e.target.value })} />
          </label>
          <label className="stack">Icon
            <select value={form.icon} onChange={(e) => setForm({ ...form, icon: e.target.value })} aria-label="icon">
              <option value="">Default</option>
              {Object.keys(APP_ICONS).map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
          <AppIcon name={form.icon} size={22} />
        </div>
        <fieldset>
          <legend>It is</legend>
          <label className="row gap"><input type="radio" name={`${id}-mode`} checked={d.mode === "form"}
            onChange={() => save.mutate({ mode: "form" })} /> a form: people fill it in and get a result</label>
          <label className="row gap"><input type="radio" name={`${id}-mode`} checked={d.mode === "chat"} disabled={!d.can_chat}
            onChange={() => save.mutate({ mode: "chat" })} /> a chat{!d.can_chat && " (the workflow has no text input)"}</label>
        </fieldset>
        <fieldset>
          <legend>Who finds it</legend>
          {AUDIENCES.map((a) => (
            <label key={a.id} className="row gap"><input type="radio" name={`${id}-audience`} checked={d.audience === a.id}
              onChange={() => save.mutate({ audience: a.id })} /> {a.label}</label>
          ))}
        </fieldset>
        {d.mode === "form" && (
          <>
            <label htmlFor={`${id}-submit`}>Button</label>
            <input id={`${id}-submit`} value={form.submit_label} maxLength={40} placeholder="Run"
              onChange={(e) => setForm({ ...form, submit_label: e.target.value })} />
          </>
        )}
        <fieldset data-testid={`${id}-layout`}>
          <legend>The result shows</legend>
          {d.outputs.length === 0 && <p className="muted">The workflow has no output fields.</p>}
          {layout.length === 0 && d.outputs.length > 0 && <p className="muted">Every output field (pick some to choose).</p>}
          {d.outputs.map((field) => {
            const item = chosen.get(field);
            return (
              <div key={field} className="row gap">
                <label className="row gap"><input type="checkbox" checked={!!item} onChange={(e) => toggleField(field, e.target.checked)} /> {field}</label>
                {item && (
                  <>
                    <input aria-label={`${field} label`} placeholder={field} value={item.label ?? ""} maxLength={120}
                      onChange={(e) => editField(field, { label: e.target.value })} />
                    <select aria-label={`${field} shown as`} value={item.kind ?? "auto"} onChange={(e) => editField(field, { kind: e.target.value as Kind })}>
                      {KINDS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
                    </select>
                  </>
                )}
              </div>
            );
          })}
        </fieldset>
        <button type="submit" disabled={save.isPending}>Save</button>
      </form>
      {d.mode === "form" && (
        <div className="app-preview" data-testid={`${id}-preview`}>
          <p className="menu-heading">Preview: what people fill in</p>
          <AppForm id={`preview:${deployment.id}`} title={form.title || d.title} form={d.form} submitLabel={form.submit_label}
            disabled onSubmit={() => undefined} testId={`${id}-preview-form`} />
        </div>
      )}
    </details>
  );
}
