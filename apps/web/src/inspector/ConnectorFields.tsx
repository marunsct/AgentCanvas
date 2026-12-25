/** The inspector's pickers for business app blocks (COMP-3): the app, its actions or action, and the action's fields,
 * from lists, so nobody writes JSON; and a panel with the connection the block will use, with Connect and Test. */
import type { FieldProps, WidgetProps } from "@rjsf/utils";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { useShallow } from "zustand/react/shallow";
import { apiFetch } from "../api/client";
import type { ConnectorTestOut } from "../api/generated";
import { useCanOrg } from "../api/session";
import { useT } from "../i18n";
import { useEditor } from "../editor/store";
import type { IRNode, IRResource } from "../ir/model";
import {
  actionsOf, BUSINESS_KEY, businessKey, connectApp, fieldsOf, statusText, useBusinessConnector, useBusinessConnectors, type Status,
} from "../settings/businessConnectors";
import { NamedConnection } from "../settings/ConnectionPicker";
import { fromAddress, OptionPicker, type Values } from "../settings/OptionPicker";

/** A list field with one more id: the field holds JSON, of texts or of {"id": …} as the action takes them. Pure. */
export function withId(list: string, id: string, ofIds: boolean): string {
  let items: unknown[] = [];
  try { const was: unknown = JSON.parse(list || "[]"); if (Array.isArray(was)) items = was; } catch { /* not a list yet */ }
  const item = ofIds ? { id } : id;
  return JSON.stringify(items.some((x) => JSON.stringify(x) === JSON.stringify(item)) ? items : [...items, item]);
}

/** What the form passes its pickers: the block's chosen app and action. */
export interface ConnectorContext { connector?: string; action?: string; identity?: string; connection?: string }
const context = (props: { registry: { formContext?: unknown } }): ConnectorContext =>
  ((props.registry.formContext ?? {}) as ConnectorContext);

/** The app: the server's business apps and the organisation's own connectors, those switched off marked. */
export function ConnectorWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly } = props;
  const list = useBusinessConnectors();
  const apps = list.data?.connectors ?? [];
  const known = typeof value !== "string" || !value || !list.data || apps.some((c) => c.id === value);
  return (
    <>
      <select id={id} value={typeof value === "string" ? value : ""} disabled={disabled || readonly} aria-label="app"
        className={known ? "" : "invalid"} onChange={(e) => onChange(e.target.value || undefined)}>
        <option value="">— choose an app —</option>
        {!known && <option value={value as string}>{value as string} (not a connector of this server or your organisation)</option>}
        {apps.map((c) => <option key={c.id} value={c.id}>{c.title}{c.custom ? " (your organisation's own)" : ""}{c.org.enabled ? "" : " (not switched on)"}</option>)}
      </select>
      {list.data && !list.data.enabled && <p className="small error-text">Business connectors are switched off on this server.</p>}
    </>
  );
}

/** One action of the chosen app (the step). */
export function ConnectorActionWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly } = props;
  const app = useBusinessConnector(context(props).connector);
  const actions = actionsOf(app.data);
  const known = typeof value !== "string" || !value || !app.data || actions.some((a) => a.name === value);
  const chosen = actions.find((a) => a.name === value);
  if (!context(props).connector) return <p className="small muted">Choose the app first.</p>;
  return (
    <>
      <select id={id} value={typeof value === "string" ? value : ""} disabled={disabled || readonly} aria-label="action"
        className={known ? "" : "invalid"} onChange={(e) => onChange(e.target.value || undefined)}>
        <option value="">— choose an action —</option>
        {!known && <option value={value as string}>{value as string} (not an action of this app)</option>}
        {actions.map((a) => <option key={a.name} value={a.name}>{a.title}{a.effect === "write" ? " (changes something)" : ""}</option>)}
      </select>
      {chosen?.description && <p className="small muted">{chosen.description}</p>}
    </>
  );
}

/** The actions an agent may take (the Business app block): ticked from the app's list; none ticked = all of them. */
export function ConnectorActionsField(props: FieldProps) {
  const { formData, onChange, disabled, readonly, schema, fieldPathId } = props;
  const app = useBusinessConnector(context(props).connector);
  const chosen = Array.isArray(formData) ? (formData as string[]) : [];
  const actions = actionsOf(app.data);
  const set = (next: string[]) => onChange(next.length ? next : undefined, fieldPathId.path);
  return (
    <fieldset className="schema-field connector-actions" id={fieldPathId.$id}>
      <legend>{schema.title ?? "Actions"}</legend>
      {!context(props).connector && <p className="small muted">Choose the app first.</p>}
      {actions.map((a) => (
        <label key={a.name} className="row gap">
          <input type="checkbox" checked={chosen.includes(a.name)} disabled={disabled || readonly}
            onChange={(e) => set(e.target.checked ? [...chosen, a.name] : chosen.filter((x) => x !== a.name))} />
          <span>{a.title}{a.effect === "write" && <small className="muted"> · changes something{a.opt_in ? ", only when ticked" : ""}</small>}</span>
        </label>
      ))}
      {chosen.filter((n) => app.data && !actions.some((a) => a.name === n)).map((n) => (
        <label key={n} className="row gap error-text small">
          <input type="checkbox" checked disabled={disabled || readonly} onChange={() => set(chosen.filter((x) => x !== n))} />
          {n} (not an action of this app)
        </label>
      ))}
      {app.data && <p className="small muted">{chosen.length ? `${chosen.length} of ${actions.length} actions` : actions.some((a) => a.opt_in) ? "None ticked: the agent may take every action, except those marked “only when ticked”." : "None ticked: the agent may take every action."}</p>}
    </fieldset>
  );
}

function useChannels(): string[] {
  return useEditor(useShallow((s) => s.wf?.state.channels.map((c) => c.name) ?? NONE));
}
const NONE: string[] = [];

/** The action's fields (the step): one input each, required ones first, with the data fields to insert. */
export function ConnectorArgsField(props: FieldProps) {
  const { formData, onChange, disabled, readonly, schema, fieldPathId } = props;
  const { connector, action, identity, connection } = context(props);
  const app = useBusinessConnector(connector);
  const channels = useChannels();
  const values = (formData && typeof formData === "object" ? formData : {}) as Record<string, string>;
  const chosen = actionsOf(app.data).find((a) => a.name === action);
  const fields = fieldsOf(chosen);
  const picking = chosen?.picking ?? {};
  const [focus, setFocus] = useState<string | null>(null);
  const set = (name: string, v: string) => {
    const next = { ...values };
    if (v === "") delete next[name]; else next[name] = v;
    onChange(next, fieldPathId.path);
  };
  // what was picked, with the fields it fills in (a workbook's drive) and those chosen on the way to it, if the action has them
  const picked = (f: { name: string; type: string; ofIds?: boolean }, patch: Values) => {
    const next = { ...values };
    for (const [name, v] of Object.entries(patch)) if (fields.some((x) => x.name === name)) next[name] = v;
    if (f.type === "array") next[f.name] = withId(values[f.name] ?? "", patch[f.name], Boolean(f.ofIds));
    onChange(next, fieldPathId.path);
  };
  const extra = Object.keys(values).filter((k) => app.data && !fields.some((f) => f.name === k));
  return (
    <fieldset className="schema-field connector-args" id={fieldPathId.$id}>
      <legend>{schema.title ?? "Fields"}</legend>
      {!action && <p className="small muted">Choose the action first.</p>}
      {fields.map((f) => {
        const id = `${fieldPathId.$id}_${f.name}`;
        return (
          <div key={f.name} className="connector-arg">
          <label htmlFor={id}>
            {f.title}{f.required ? " *" : ""}
            <input id={id} value={values[f.name] ?? ""} disabled={disabled || readonly} spellCheck={false}
              placeholder={f.type === "string" ? "" : f.type === "array" ? '["a", "b"] or {{ state.list }}' : `${f.type} or {{ state.field }}`}
              className={f.required && !values[f.name] ? "invalid" : ""} onFocus={() => setFocus(f.name)}
              onChange={(e) => set(f.name, fromAddress(e.target.value, picking[f.name]))} />
            {f.description && <small className="muted">{f.description}</small>}
            {picking[f.name]?.typed && <small className="muted">{picking[f.name].typed}.</small>}
          </label>
          {connector && action && picking[f.name] && (
            <OptionPicker connector={connector} owner={action} field={f.name} picking={picking[f.name]} values={values}
              identity={identity} connection={connection} disabled={disabled || readonly} onPick={(patch) => picked(f, patch)} />
          )}
          </div>
        );
      })}
      {focus && channels.length > 0 && !(disabled || readonly) && (
        <div className="chips" aria-label="insert data">
          {channels.map((c) => (
            <button type="button" key={c} className="chip" title={`insert {{ state.${c} }}`}
              onMouseDown={(e) => e.preventDefault()} onClick={() => set(focus, `${values[focus] ?? ""}{{ state.${c} }}`)}>{c}</button>
          ))}
        </div>
      )}
      {extra.map((k) => (
        <p key={k} className="small error-text">
          {k}: not a field of this action.{" "}
          {!(disabled || readonly) && <button type="button" className="link small" onClick={() => set(k, "")}>Remove</button>}
        </p>
      ))}
      {schema.description && <p className="small muted">{schema.description}</p>}
    </fieldset>
  );
}

/** Under a business app block: whose connection its runs use, its state, and Connect / Test (or where to set it up). */
export function BusinessAppPanel({ element }: { element: IRNode | IRResource }) {
  const cfg = (element.config ?? {}) as { connector?: string; identity?: string; connection?: string };
  const t = useT();
  const auto = cfg.identity === "auto";
  const admin = useCanOrg("admin");
  // a block that chooses by itself needs the organisation's connection once it runs by itself: that one is shown
  const service = cfg.identity === "service" || (auto && admin);
  const qc = useQueryClient();
  const app = useBusinessConnector(cfg.connector);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const test = useMutation({
    mutationFn: () => apiFetch<ConnectorTestOut>(`/connectors/${encodeURIComponent(cfg.connector ?? "")}/test`, { method: "POST", json: { service } }),
    onSettled: () => { void qc.invalidateQueries({ queryKey: BUSINESS_KEY }); void qc.invalidateQueries({ queryKey: businessKey(cfg.connector ?? "") }); },
  });
  if (!cfg.connector || !app.data) return null;
  const c = app.data;
  const status = (service ? c.connection.service : c.connection.you) as Status;
  const may = !service || admin;
  const signIn = async () => {
    setBusy(true); setError(null);
    try { if (!(await connectApp(c.id, service))) setBusy(false); } catch (e) { setError((e as Error).message); setBusy(false); }
  };
  return (
    <div className="connect-panel" aria-label="Connection" data-testid="business-app-connection">
      <p className="small">
        {auto ? t("connector.identity.auto") : service
          ? "Runs use the organisation's service account, which an admin connects (schedules, webhooks and deployments need it)."
          : "Runs use the account of the person who starts them."}
      </p>
      {!c.org.enabled ? (
        <p className="small"><span className="badge warn">not switched on</span> {admin ? "Switch it on" : "An admin switches it on"} in{" "}
          <Link to="/settings/connectors">Settings › Connectors</Link>.</p>
      ) : service && cfg.connection ? (
        <NamedConnection connector={c.id} title={c.title} name={cfg.connection} />
      ) : (
        <>
          <p className="small"><span className={`badge ${status === "active" ? "ok" : "warn"}`}>{statusText(status)}</span>{" "}
            {service ? "service account" : "your account"} at {c.title}</p>
          {auto && !service && (
            <p className="small" data-testid="auto-service-state">
              <span className={`badge ${c.connection.service === "active" ? "ok" : "warn"}`}>{statusText(c.connection.service as Status)}</span>{" "}
              {t("connector.identity.service", { app: c.title })}
              {c.connection.service !== "active" && <> {t("connector.identity.askAdmin")}</>}
            </p>
          )}
          {may && c.auth === "oauth2" && (
            <button type="button" disabled={busy} onClick={() => void signIn()}>
              {busy ? "Opening the sign-in…" : status ? "Connect again" : service ? "Connect the service account" : "Connect"}
            </button>
          )}
          {may && c.auth !== "oauth2" && !status && <p className="small">Enter the key in <Link to="/settings/connectors">Settings › Connectors</Link>.</p>}
          {!may && <p className="muted small">An admin connects the service account.</p>}
          {status && <button type="button" className="link small" disabled={test.isPending} onClick={() => test.mutate()}>Test the connection</button>}
          {test.data && <p className={`small ${test.data.ok ? "" : "error-text"}`} role="status">{test.data.ok ? "Works: " : "Failed: "}{test.data.detail}</p>}
        </>
      )}
      {(error || test.error) && <p className="error-text small" role="alert">{error ?? (test.error as Error).message}</p>}
    </div>
  );
}
