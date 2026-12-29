/** A deployment as an app for your colleagues (HELP-6): switch it on, say how it shows in their Apps gallery and who
 * finds it, pick a form or a chat and the output fields its result shows, and see the form as they will. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { AppSettingsOut, DeploymentOut, LayoutItem } from "../api/generated";
import { AppForm } from "../apps/AppForm";
import { APP_ICONS, AppIcon } from "../apps/AppIcon";
import { msg, rich, useT } from "../i18n";
import { useStaysOpen } from "./useStaysOpen";

type Kind = NonNullable<LayoutItem["kind"]>;
const KINDS: { id: Kind; label: string }[] = [
  { id: "auto", label: msg("appShare.kind.auto") }, { id: "text", label: msg("appShare.kind.text") }, { id: "markdown", label: msg("appShare.kind.markdown") },
  { id: "table", label: msg("appShare.kind.table") }, { id: "file", label: msg("appShare.kind.file") }, { id: "json", label: msg("appShare.kind.json") },
];
const AUDIENCES = [
  { id: "org", label: msg("appShare.audience.org") },
  { id: "project", label: msg("appShare.audience.project") },
  { id: "link", label: msg("appShare.audience.link") },
] as const;

export function AppSection({ deployment }: { deployment: DeploymentOut }) {
  const t = useT();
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
    onMutate: () => setNote(null), // what the last save said
    onSuccess: (out, body) => {
      qc.setQueryData(key, out);
      if ("title" in body) seed(out);
      setNote(typeof body.enabled === "boolean" ? (body.enabled ? t("appShare.on") : t("appShare.off")) : t("appShare.saved"));
      void qc.invalidateQueries({ queryKey: ["apps"] });
    },
  });
  const d = settings.data;
  const open = useStaysOpen(!!d?.enabled);
  const id = `app-${deployment.id}`;
  if (settings.isPending) return <p className="muted small" role="status">{t("common.loading")}</p>;
  if (!d) return <p className="error-text small" role="alert">{t("appShare.loadFailed", { why: (settings.error as Error)?.message ?? "" })}</p>;
  const url = `${location.origin}${d.path}`;
  const saving = "title" in (save.variables ?? {}); // the Save button's: how it went is said there, not above the form
  const outcome = <>
    {save.error && <p className="error-text" role="alert">{(save.error as Error).message}</p>}
    {note && <p className="muted" role="status">{note}</p>}
  </>;
  const chosen = new Map(layout.map((i) => [i.field, i]));
  const toggleField = (field: string, on: boolean) =>
    setLayout((l) => (on ? [...l, { field, label: "", kind: "auto" }] : l.filter((i) => i.field !== field)));
  const editField = (field: string, change: Partial<LayoutItem>) =>
    setLayout((l) => l.map((i) => (i.field === field ? { ...i, ...change } : i)));
  return (
    <details className="connect share-box small" data-section="app" data-testid={`app-section-${deployment.environment}`} open={open}>
      <summary>{t("appShare.title")}</summary>
      <p>
        {rich("appShare.intro", {
          apps: <b>{t("nav.apps")}</b>,
          role: <b>user</b>, // i18n-ignore: a role's name
        })}
      </p>
      {!saving && outcome}
      <label className="row gap">
        <input type="checkbox" checked={d.enabled} disabled={save.isPending} data-testid={`${id}-enabled`}
          onChange={(e) => save.mutate({ enabled: e.target.checked })} />
        {t("appShare.enable")}
      </label>
      {d.enabled && (
        <p>{rich("appShare.address", { link: <a href={d.path} target="_blank" rel="noreferrer" data-testid={`${id}-link`}>{url}</a> })}</p>
      )}
      <form className="stack" onSubmit={(e) => {
        e.preventDefault();
        save.mutate({ ...form, output_layout: layout });
      }}>
        <label htmlFor={`${id}-title`}>{t("common.name")}</label>
        <input id={`${id}-title`} value={form.title} maxLength={120} onChange={(e) => setForm({ ...form, title: e.target.value })} />
        <label htmlFor={`${id}-description`}>{t("appShare.description")}</label>
        <textarea id={`${id}-description`} rows={2} maxLength={1000} value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })} />
        <div className="row gap">
          <label className="stack">{t("appShare.category")}
            <input value={form.category} maxLength={60} placeholder={t("appShare.categoryPlaceholder")} onChange={(e) => setForm({ ...form, category: e.target.value })} />
          </label>
          <label className="stack">{t("appShare.icon")}
            <select value={form.icon} onChange={(e) => setForm({ ...form, icon: e.target.value })} aria-label={t("appShare.iconLabel")}>
              <option value="">{t("appShare.defaultIcon")}</option>
              {Object.keys(APP_ICONS).map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
          <AppIcon name={form.icon} size={22} />
        </div>
        <fieldset>
          <legend>{t("appShare.mode")}</legend>
          <label className="row gap"><input type="radio" name={`${id}-mode`} checked={d.mode === "form"}
            onChange={() => save.mutate({ mode: "form" })} /> {t("appShare.mode.form")}</label>
          <label className="row gap"><input type="radio" name={`${id}-mode`} checked={d.mode === "chat"} disabled={!d.can_chat}
            onChange={() => save.mutate({ mode: "chat" })} /> {d.can_chat ? t("appShare.mode.chat") : t("appShare.mode.noChat")}</label>
        </fieldset>
        <fieldset>
          <legend>{t("appShare.audience")}</legend>
          {AUDIENCES.map((a) => (
            <label key={a.id} className="row gap"><input type="radio" name={`${id}-audience`} checked={d.audience === a.id}
              onChange={() => save.mutate({ audience: a.id })} /> {t(a.label)}</label>
          ))}
        </fieldset>
        {d.mode === "form" && (
          <>
            <label htmlFor={`${id}-submit`}>{t("appShare.button")}</label>
            <input id={`${id}-submit`} value={form.submit_label} maxLength={40} placeholder={t("apps.run")}
              onChange={(e) => setForm({ ...form, submit_label: e.target.value })} />
          </>
        )}
        <fieldset data-testid={`${id}-layout`}>
          <legend>{t("appShare.result")}</legend>
          {d.outputs.length === 0 && <p className="muted">{t("appShare.noOutputs")}</p>}
          {layout.length === 0 && d.outputs.length > 0 && <p className="muted">{t("appShare.everyOutput")}</p>}
          {d.outputs.map((field) => {
            const item = chosen.get(field);
            return (
              <div key={field} className="row gap">
                <label className="row gap"><input type="checkbox" checked={!!item} onChange={(e) => toggleField(field, e.target.checked)} /> {field}</label>
                {item && (
                  <>
                    <input aria-label={t("appShare.fieldLabel", { field })} placeholder={field} value={item.label ?? ""} maxLength={120}
                      onChange={(e) => editField(field, { label: e.target.value })} />
                    <select aria-label={t("appShare.fieldKind", { field })} value={item.kind ?? "auto"} onChange={(e) => editField(field, { kind: e.target.value as Kind })}>
                      {KINDS.map((k) => <option key={k.id} value={k.id}>{t(k.label)}</option>)}
                    </select>
                  </>
                )}
              </div>
            );
          })}
        </fieldset>
        <button type="submit" disabled={save.isPending}>{t("common.save")}</button>
        {saving && outcome}
      </form>
      {d.mode === "form" && (
        <div className="app-preview" data-testid={`${id}-preview`}>
          <p className="menu-heading">{t("appShare.preview")}</p>
          <AppForm id={`preview:${deployment.id}`} title={form.title || d.title} form={d.form} submitLabel={form.submit_label}
            disabled onSubmit={() => undefined} testId={`${id}-preview-form`} />
        </div>
      )}
    </details>
  );
}
