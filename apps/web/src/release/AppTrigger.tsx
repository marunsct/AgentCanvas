/** App triggers (COMP-5): "When something happens in an app" — a new e-mail, row, issue or deal in an app the
 * organisation connected (Settings › Connectors) starts a run. The app is read about once a minute with the
 * organisation's service connection; the first read only notes where the app is. Which field of the new item fills
 * each input field is clicked in a sample item (the app's own once the trigger has read it, else the connector's
 * example), with the same mapper as webhooks. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import type { ConnectorSummary, PollNowOut, SampleOut, TriggerOut, TriggerSampleOut } from "../api/generated";
import type { WF } from "../ir/model";
import { inputFields } from "../run/inputForm";
import { useBusinessConnectors } from "../settings/businessConnectors";
import { fromAddress, OptionPicker, type Pickings } from "../settings/OptionPicker";
import { ConnectionSelect } from "../settings/ConnectionPicker";
import { FieldMapper, type Mapping } from "./FieldMapper";
import { type How, HowOften, instantConfig, InstantSteps, useInstant } from "./InstantTrigger";

interface TriggerInfo { name: string; title: string }
interface Prop { type?: string; description?: string; enum?: unknown[] }

const triggersOf = (c: ConnectorSummary | undefined): TriggerInfo[] => ((c?.triggers ?? []) as unknown as TriggerInfo[]);

/** The connectors that can start runs here: switched on by an admin, with at least one trigger. Pure. */
export function usable(list: ConnectorSummary[] | undefined): ConnectorSummary[] {
  return (list ?? []).filter((c) => c.org.enabled && triggersOf(c).length > 0);
}

/** The settings a trigger asks for (its input schema's properties), required ones first. Pure. */
export function settingsOf(schema: Record<string, unknown> | undefined): { name: string; prop: Prop; required: boolean }[] {
  const props = (schema?.properties ?? {}) as Record<string, Prop>;
  const required = new Set((schema?.required ?? []) as string[]);
  return Object.entries(props)
    .map(([name, prop]) => ({ name, prop, required: required.has(name) }))
    .sort((a, b) => Number(b.required) - Number(a.required));
}

/** The settings as sent: empty ones left out, numbers and true/false as such. Pure. */
export function paramsOf(values: Record<string, string>, schema: Record<string, unknown> | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const { name, prop } of settingsOf(schema)) {
    const v = (values[name] ?? "").trim();
    if (!v) continue;
    out[name] = prop.type === "integer" || prop.type === "number" ? Number(v) : prop.type === "boolean" ? v === "true" : v;
  }
  return out;
}

const useTriggerSample = (connector: string, trigger: string) => useQuery({
  queryKey: ["connector-trigger", connector, trigger],
  enabled: Boolean(connector && trigger),
  queryFn: () => apiFetch<TriggerSampleOut>(`/connectors/${encodeURIComponent(connector)}/triggers/${encodeURIComponent(trigger)}/sample`),
  staleTime: Infinity,
});

/** The settings, with a list to choose from where one takes the id of something in the app (read as the trigger reads
 * the app: with the organisation's connection, or for a builder with their own). Also the wizards'. */
export function Settings({ connector, trigger, picking, schema, values, connection, onChange }: {
  connector: string; trigger: string; picking: Pickings | undefined; schema: Record<string, unknown> | undefined; values: Record<string, string>; connection?: string; onChange: (v: Record<string, string>) => void;
}) {
  const fields = settingsOf(schema);
  if (!fields.length) return null;
  return (
    <div className="row gap wrap small" aria-label="the app trigger's settings">
      {fields.map(({ name, prop, required }) => (
        <div key={name}>
        <label className="row gap" title={prop.description}>
          {name}{required ? " *" : ""}
          {Array.isArray(prop.enum)
            ? (
              <select aria-label={`setting ${name}`} value={values[name] ?? ""} onChange={(e) => onChange({ ...values, [name]: e.target.value })}>
                <option value="">—</option>
                {prop.enum.map((o) => <option key={String(o)} value={String(o)}>{String(o)}</option>)}
              </select>
            )
            : <input aria-label={`setting ${name}`} value={values[name] ?? ""} placeholder={prop.description ?? ""} size={14}
              onChange={(e) => onChange({ ...values, [name]: fromAddress(e.target.value, picking?.[name]) })} />}
        </label>
        {picking?.[name] && (
          <OptionPicker connector={connector} owner={trigger} field={name} picking={picking[name]} values={values} identity="service" connection={connection}
            onPick={(patch) => onChange({ ...values, ...Object.fromEntries(Object.entries(patch).filter(([k]) => fields.some((f) => f.name === k))) })} />
        )}
        </div>
      ))}
    </div>
  );
}

export function NewAppTrigger({ onCreate, wf }: {
  onCreate: (config: Record<string, unknown>, kind?: "webhook") => Promise<boolean | void>; wf?: WF | null;
}) {
  const catalogue = useBusinessConnectors();
  const apps = usable(catalogue.data?.connectors);
  const [connector, setConnector] = useState("");
  const chosen = apps.find((c) => c.id === connector) ?? apps[0];
  const [trigger, setTrigger] = useState("");
  const event = triggersOf(chosen).find((t) => t.name === trigger) ?? triggersOf(chosen)[0];
  const info = useTriggerSample(chosen?.id ?? "", event?.name ?? "");
  const [values, setValues] = useState<Record<string, string>>({});
  const [mapping, setMapping] = useState<Mapping | null>(null);
  const [mappingOpen, setMappingOpen] = useState(false);
  const [connection, setConnection] = useState("");
  const [how, setHow] = useState<How>("poll");
  const instant = useInstant(chosen?.id, event?.name);
  const push = how === "push" ? instant : null; // an app that cannot call us is read, whatever was chosen for another
  const fields = useMemo(() => (wf ? inputFields(wf).map((f) => f.name) : []), [wf]);
  if (catalogue.data && !catalogue.data.enabled) return null; // business connectors are off on this server
  const schema = info.data?.input_schema as Record<string, unknown> | undefined;
  const missing = settingsOf(schema).filter((s) => s.required && !(values[s.name] ?? "").trim()).map((s) => s.name);
  const service = chosen?.connection.service;
  const blocker = !chosen ? "No app is switched on yet" : missing.length ? `Fill in ${missing.join(", ")}` : null;
  const create = async () => {
    if (!chosen || !event) return;
    const params = paramsOf(values, schema);
    const made = push ? await onCreate(instantConfig(push, params, mapping), "webhook") : await onCreate({
      connector: chosen.id, trigger: event.name, params, input_mapping: mapping, ...(connection ? { connection } : {}),
    });
    if (made !== false) { setValues({}); setMapping(null); setMappingOpen(false); }
  };
  return (
    <fieldset className="app-trigger-builder" data-testid="new-app-trigger">
      <legend className="small">When something happens in an app: each new item starts a run</legend>
      {catalogue.data && apps.length === 0 && (
        <p className="small muted">No app is switched on yet: an admin switches one on and connects it under <a href="/settings/connectors">Settings › Connectors</a>.</p>
      )}
      {chosen && (
        <>
          <div className="row gap wrap small">
            <label className="row gap">App
              <select aria-label="app" value={chosen.id} onChange={(e) => { setConnector(e.target.value); setConnection(""); setTrigger(""); setValues({}); setMapping(null); }}>
                {apps.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
              </select>
            </label>
            <label className="row gap">When
              <select aria-label="app event" value={event?.name ?? ""} onChange={(e) => { setTrigger(e.target.value); setValues({}); setMapping(null); }}>
                {triggersOf(chosen).map((t) => <option key={t.name} value={t.name}>{t.title}</option>)}
              </select>
            </label>
          </div>
          {info.data?.description && <p className="small muted">{info.data.description}</p>}
          <Settings connector={chosen.id} trigger={event?.name ?? ""} picking={info.data?.picking as Pickings | undefined} schema={schema} values={values}
            connection={push ? "" : connection} onChange={setValues} />
          {instant && <HowOften how={how} onChange={setHow} />}
          {push && <InstantSteps instant={push} app={chosen.title} />}
          {!push && <ConnectionSelect connector={chosen.id} value={connection} onChange={(name) => setConnection(name ?? "")} />}
          {!push && service !== "active" && !connection && (
            <p className="small warn-text" role="note">
              ⚠ {chosen.title} {service === "reconnect" ? "needs Reconnect" : "has no service connection yet"}: an admin
              connects it under Settings › Connectors (“Connect for the organisation”). Until then the trigger cannot read it.
            </p>
          )}
          {!push && <p className="small muted">It reads {chosen.title} about once a minute with the organisation’s connection. What is there now never starts a run: only what arrives after.</p>}
          <button type="button" className="link small" aria-expanded={mappingOpen} onClick={() => setMappingOpen(!mappingOpen)}>
            Choose what fills each field{mapping ? ` (${Object.keys(mapping).length} chosen)` : ""}
          </button>
          {mappingOpen && info.data && (
            <FieldMapper sample={info.data.sample} fields={fields} mapping={mapping}
              onSave={(m) => { setMapping(m); setMappingOpen(false); }} />
          )}
        </>
      )}
      {blocker && chosen && <p className="small muted">{blocker}</p>}
      <button type="button" className="small" disabled={Boolean(blocker)} onClick={() => void create()}>+ App trigger</button>
    </fieldset>
  );
}

/** What a poll did, in words. Pure. */
export function pollText(out: PollNowOut): string {
  if (out.error) return out.disabled ? `Switched off: ${out.error}` : `Could not read the app: ${out.error}`;
  if (!out.polled) return out.found ? `The app has ${out.found} item${out.found === 1 ? "" : "s"} now: the newest is kept as the sample. Switch the trigger on to start runs.` : "The app has nothing yet.";
  if (out.primed) return "First read: it noted where the app is. Items that arrive from now on start runs.";
  const started = out.started?.length ?? 0;
  const skipped = out.skipped?.length ? ` ${out.skipped.length} not run: ${out.skipped[0]}` : "";
  return (started ? `${started} new item${started === 1 ? "" : "s"}: ${started === 1 ? "a run" : "runs"} started.` : "Nothing new.") + skipped;
}

/** An app trigger in the list: its app and event, when it last read the app, "Read now" and the field mapper. */
export function AppRow({ t, act, wf, apps }: {
  t: TriggerOut; act: (call: () => Promise<unknown>) => Promise<void>; wf?: WF | null; apps?: ConnectorSummary[];
}) {
  const connector = String(t.config.connector ?? "");
  const trigger = String(t.config.trigger ?? "");
  const app = apps?.find((c) => c.id === connector);
  const event = triggersOf(app).find((x) => x.name === trigger);
  const info = useTriggerSample(connector, trigger);
  const own = useQuery({
    queryKey: ["trigger-sample", t.id], enabled: Boolean(t.sample_at),
    queryFn: () => apiFetch<SampleOut>(`/triggers/${t.id}/sample`),
  });
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const fields = useMemo(() => (wf ? inputFields(wf).map((f) => f.name) : []), [wf]);
  const params = Object.entries((t.config.params ?? {}) as Record<string, unknown>);
  const sample = own.data?.received_at ? own.data.body : info.data?.sample;
  const readNow = () => act(async () => {
    setSaid(null);
    const out = await apiFetch<PollNowOut>(`/triggers/${t.id}/poll-now`, { method: "POST" });
    setSaid(pollText(out));
    void qc.invalidateQueries({ queryKey: ["trigger-sample", t.id] });
  });
  return (
    <div className="webhook-row small" data-testid="app-row">
      <div className="row gap wrap">
        <span>When <b>{event?.title ?? trigger}</b> in <b>{app?.title ?? connector}</b></span>
        {typeof t.config.connection === "string" && <span className="muted">· {t.config.connection}</span>}
        {params.length > 0 && <span className="muted">· {params.map(([k, v]) => `${k} ${String(v)}`).join(", ")}</span>}
      </div>
      <p className="muted">
        {t.polled_at ? `Last read ${new Date(t.polled_at).toLocaleString()}.` : "Not read yet."}{" "}
        {t.primed ? "New items start runs." : "Its first read only notes where the app is."}
      </p>
      <div className="row gap wrap">
        <button type="button" className="link small" onClick={() => void readNow()}>{t.enabled ? "Read now" : "Fetch a sample"}</button>
        <button type="button" className="link small" aria-expanded={editing} onClick={() => setEditing(!editing)}>Choose what fills each field</button>
        <ConnectionSelect connector={connector} value={String(t.config.connection ?? "")}
          onChange={(name) => void act(() => apiFetch(`/triggers/${t.id}`, { method: "PATCH", json: { connection: name ?? null } }))} />
      </div>
      {said && <p className="muted" role="status" data-testid="app-poll-said">{said}</p>}
      {editing && sample !== undefined && (
        <>
          <p className="muted">{own.data?.received_at ? "From the newest item it read." : "From an example item (read the app to see a real one)."}</p>
          <FieldMapper sample={sample} fields={fields} mapping={(t.config.input_mapping as Mapping | null) ?? null}
            onSave={(m) => act(() => apiFetch(`/triggers/${t.id}`, { method: "PATCH", json: { input_mapping: m } })).then(() => setEditing(false))} />
        </>
      )}
    </div>
  );
}
