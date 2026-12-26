/** Settings › Organisation › Connectors (COMP-3): the business apps this server ships, and the organisation's own
 * made from an OpenAPI document (COMP-9). An admin switches an app on and gives its settings and, for an app that
 * signs in with OAuth, the client id and secret of the app made at the provider. Everyone connects their own account (sign in, or an API key), tests it, and sees when it needs
 * reconnecting; an admin also connects the organisation's service account, which schedules and webhooks use. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useT } from "../i18n";
import { WhichPage } from "./WhichPage";
import { apiFetch } from "../api/client";
import type { ConnectorConnectionState, ConnectorSummary, ConnectorTestOut, FromOpenAPIOut } from "../api/generated";
import { useCanOrg } from "../api/session";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import {
  actionsOf, BUSINESS_KEY, businessKey, connectApp, statusText, useBusinessConnector, useBusinessConnectors, type Status,
} from "./businessConnectors";
import { latestError } from "./latest";
import { ServiceConnections } from "./ServiceConnections";

export function ConnectorsSettings() {
  const t = useT();
  const list = useBusinessConnectors();
  const admin = useCanOrg("admin");
  const [open, setOpen] = useState<string | null>(null);
  return (
    <section className="settings-card" aria-label={t("settings.nav.connectors")}>
      <h2>{t("settings.nav.connectors")}</h2>
      <p className="muted small">
        Business apps that workflows can read from and act in, with the <b>Business app</b> block (an agent's tools) and the
        <b> Do something in an app</b> step. {admin
          ? "Switch an app on for the organisation and give what it needs; then each person connects their own account."
          : "An admin switches an app on; then you connect your own account here."}
      </p>
      <WhichPage here="connectors" />
      <QueryStatus q={list} what="the connectors" />
      {list.data && !list.data.enabled && (
        <p className="empty-state">Business connectors are switched off on this server (<code>AGENTCANVAS_CONNECTORS_ENABLED</code>).</p>
      )}
      {list.data?.connectors.map((c) => (
        <ConnectorRow key={c.id} c={c} admin={admin} open={open === c.id} onToggle={() => setOpen(open === c.id ? null : c.id)} />
      ))}
      {admin && list.data?.enabled && <FromOpenAPI onMade={setOpen} />}
    </section>
  );
}

function Badge({ status }: { status: Status }) {
  return <span className={`badge ${status === "active" ? "ok" : "warn"}`}>{statusText(status)}</span>;
}

function ConnectorRow({ c, admin, open, onToggle }: { c: ConnectorSummary; admin: boolean; open: boolean; onToggle: () => void }) {
  const writes = actionsOf(c).filter((a) => a.effect === "write").length;
  const label = open ? "Close" : c.org.enabled ? "Connect and test" : admin ? "Set up" : "Details";
  return (
    <div className="connector-row" data-testid={`connector-${c.id}`}>
      <div className="row gap wrap">
        <b>{c.title}</b>
        {c.custom && <span className="badge" title="Made by your organisation from an OpenAPI document">your own</span>}
        <span className={`badge ${c.org.enabled ? "ok" : ""}`}>{c.org.enabled ? "on" : "off"}</span>
        {c.org.enabled && <span className="small">You: <Badge status={c.connection.you as Status} /></span>}
        {c.org.enabled && <span className="small">Service: <Badge status={c.connection.service as Status} /></span>}
        <button type="button" className="link small" aria-expanded={open} aria-label={`${label}: ${c.title}`} onClick={onToggle}>
          {label}
        </button>
      </div>
      <p className="muted small">
        {c.description} {actionsOf(c).length} actions{writes ? `, ${writes} that change something` : ""}.
      </p>
      {open && <ConnectorDetailPanel id={c.id} admin={admin} />}
    </div>
  );
}

function ConnectorDetailPanel({ id, admin }: { id: string; admin: boolean }) {
  const detail = useBusinessConnector(id);
  const c = detail.data;
  return (
    <div className="connector-detail">
      <QueryStatus q={detail} what="the app" />
      {c && admin && <OrgSetup id={id} c={c} />}
      {c && admin && c.custom && <RemoveOwn id={id} title={c.title} />}
      {c && !c.org.enabled && !admin && <p className="small">An admin has not switched {c.title} on for this organisation yet.</p>}
      {c && c.org.enabled && (
        <>
          <Connection id={id} title={c.title} auth={c.auth} state={c.connection} service={false} help={c.auth_help} />
          {admin && (
            <ServiceConnections id={id} title={c.title} auth={c.auth}
              first={<Connection id={id} title={c.title} auth={c.auth} state={c.connection} service />} />
          )}
        </>
      )}
      {c && (
        <details>
          <summary className="small">What it can do</summary>
          <ul className="small">
            {actionsOf(c).map((a) => <li key={a.name}><b>{a.title}</b>{a.effect === "write" ? " (changes something: asks a person first by default)" : ""}{a.description ? `: ${a.description}` : ""}</li>)}
          </ul>
          <p className="muted small">It only reaches {c.allowed_hosts.join(", ")}.{c.docs ? <> <a href={c.docs} target="_blank" rel="noreferrer">The app's API documentation</a>.</> : null}</p>
        </details>
      )}
    </div>
  );
}

/** Admins: switch the app on, its settings, and the OAuth app's client id and secret. */
function OrgSetup({ id, c }: { id: string; c: NonNullable<ReturnType<typeof useBusinessConnector>["data"]> }) {
  const qc = useQueryClient();
  const [params, setParams] = useState<Record<string, string>>(c.org.params);
  const [clientId, setClientId] = useState("");
  const [secret, setSecret] = useState("");
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => apiFetch(`/org/connectors/${encodeURIComponent(id)}`, { method: "PUT", json: body }),
    onSuccess: () => {
      toast("Saved");
      setClientId(""); setSecret("");
      void qc.invalidateQueries({ queryKey: BUSINESS_KEY });
      void qc.invalidateQueries({ queryKey: businessKey(id) });
    },
  });
  const oauth = c.auth === "oauth2";
  const typed = Object.fromEntries(Object.entries(params).filter(([, v]) => v.trim()).map(([k, v]) => [k, v.trim()]));
  const client = oauth && clientId.trim() ? { client_id: clientId.trim(), ...(secret ? { client_secret: secret } : {}) } : {};
  // switching on takes along what is typed and not saved: the app may need it to be switched on at all
  const unsaved = { ...(JSON.stringify(typed) === JSON.stringify(c.org.params) ? {} : { params: typed }), ...client };
  return (
    <form className="connector-setup" aria-label={`${c.title} set-up`} onSubmit={(e) => {
      e.preventDefault();
      save.mutate({ ...(c.params.length ? { params: typed } : {}), ...client });
    }}>
      <label className="row gap">
        <input type="checkbox" checked={c.org.enabled} disabled={save.isPending} aria-label={`${c.title} switched on`}
          onChange={(e) => save.mutate({ enabled: e.target.checked, ...(e.target.checked ? unsaved : {}) })} />
        Switched on for this organisation
      </label>
      {c.params.map((p) => (
        <label key={p.name}>
          {p.title}{p.required ? " *" : ""}
          <input className="mono" aria-label={p.title} value={params[p.name] ?? ""} placeholder={p.example}
            onChange={(e) => setParams({ ...params, [p.name]: e.target.value })} />
          {p.description && <small className="muted">{p.description}</small>}
        </label>
      ))}
      {oauth && (
        <>
          <p className="small">
            Sign-in: {c.org.has_client ? <span className="badge ok">client entered</span> : <span className="badge warn">no client yet</span>}{" "}
            {c.auth_help} Register <code>{c.redirect_uri}</code> as its redirect address.
          </p>
          {c.scopes.length > 0 && (
            <div className="small">
              <p>Scopes to add there:</p>
              <ul aria-label={`Scopes ${c.title} needs`} className="connector-scopes">
                {c.scopes.map((s) => <li key={s}><code>{s}</code></li>)}
              </ul>
            </div>
          )}
          <div className="row gap wrap">
            <input aria-label="client id" placeholder={c.org.has_client ? "client id (to replace it)" : "client id"} value={clientId}
              autoComplete="off" onChange={(e) => setClientId(e.target.value)} />
            <input type="password" aria-label="client secret" placeholder="client secret" value={secret}
              autoComplete="new-password" onChange={(e) => setSecret(e.target.value)} />
          </div>
        </>
      )}
      {(c.params.length > 0 || oauth) && <button type="submit" disabled={save.isPending}>Save</button>}
      {save.error && <p className="error-text small" role="alert">{(save.error as Error).message}</p>}
    </form>
  );
}

/** One connection (yours, or the organisation's service account): its state, Connect or a key, and Test. */
function Connection({ id, title, auth, state, service, help }: {
  id: string; title: string; auth: string; state: ConnectorConnectionState; service: boolean; help?: string;
}) {
  const qc = useQueryClient();
  const status = (service ? state.service : state.you) as Status;
  const who = service ? "The organisation's service account" : "Your account";
  const [key, setKey] = useState("");
  const [user, setUser] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const refresh = () => { void qc.invalidateQueries({ queryKey: BUSINESS_KEY }); void qc.invalidateQueries({ queryKey: businessKey(id) }); };
  const credentials = useMutation({
    mutationFn: () => apiFetch(`/connectors/${encodeURIComponent(id)}/credentials`, {
      method: "PUT", json: auth === "basic" ? { service, username: user.trim(), password: key } : { service, api_key: key.trim() },
    }),
    onMutate: () => setError(null),
    onSuccess: () => { toast("Connected"); setKey(""); setUser(""); refresh(); },
  });
  const test = useMutation({
    mutationFn: () => apiFetch<ConnectorTestOut>(`/connectors/${encodeURIComponent(id)}/test`, { method: "POST", json: { service } }),
    onMutate: () => setError(null),
    onSettled: refresh,
  });
  const failed = error ?? latestError(credentials, test)?.message;
  const signIn = async () => {
    setBusy(true); setError(null); test.reset();
    try { if (!(await connectApp(id, service))) setBusy(false); } catch (e) { setError((e as Error).message); setBusy(false); }
  };
  const label = service ? `${title} service account` : `your ${title} account`;
  return (
    <div className="connect-panel" aria-label={label}>
      <p className="small"><b>{who}</b> <Badge status={status} />{service && " Schedules, webhooks and deployments use it."}</p>
      {auth === "oauth2" && (
        <button type="button" disabled={busy} onClick={() => void signIn()}>
          {busy ? "Opening the sign-in…" : status ? `Reconnect ${label}` : `Connect ${label}`}
        </button>
      )}
      {auth !== "oauth2" && help && <p className="small muted">{help}</p>}
      {auth !== "oauth2" && (
        <form className="row gap wrap" onSubmit={(e) => { e.preventDefault(); credentials.mutate(); }}>
          {auth === "basic" && <input aria-label={`${label} user name`} placeholder="user name" value={user} autoComplete="off" onChange={(e) => setUser(e.target.value)} required />}
          <input type="password" aria-label={`${label} ${auth === "basic" ? "password" : "API key"}`} placeholder={auth === "basic" ? "password" : "API key"}
            value={key} autoComplete="new-password" onChange={(e) => setKey(e.target.value)} required />
          <button type="submit" disabled={credentials.isPending}>{status ? "Replace" : "Connect"}</button>
        </form>
      )}
      {status && <button type="button" className="link small" disabled={test.isPending} onClick={() => test.mutate()}>Test {label}</button>}
      {test.data && <p className={`small ${test.data.ok ? "" : "error-text"}`} role="status">{test.data.ok ? "Works: " : "Failed: "}{test.data.detail}</p>}
      {failed && <p className="error-text small" role="alert">{failed}</p>}
    </div>
  );
}

/** Admins: remove the organisation's own connector, with everyone's connections to it. */
function RemoveOwn({ id, title }: { id: string; title: string }) {
  const qc = useQueryClient();
  const remove = useMutation({
    mutationFn: () => apiFetch(`/org/connectors/${encodeURIComponent(id)}`, { method: "DELETE" }),
    onSuccess: () => { toast(`Removed ${title}`); void qc.invalidateQueries({ queryKey: BUSINESS_KEY }); },
  });
  return (
    <p className="small">
      <button type="button" className="link danger" disabled={remove.isPending} onClick={async () => {
        if (await confirmDialog({ title: `Remove ${title}?`, body: "Everyone's connection to it is removed too; workflows using it stop working.", confirm: "Remove", danger: true })) remove.mutate();
      }}>Remove {title}</button>
      {remove.error && <span className="error-text" role="alert"> {(remove.error as Error).message}</span>}
    </p>
  );
}

/** Admins: the organisation's own connector from an OpenAPI document (its address, or the document pasted). It is
 * made switched off: the admin reviews its actions and hosts, then switches it on like any other. */
function FromOpenAPI({ onMade }: { onMade: (id: string) => void }) {
  const qc = useQueryClient();
  const [id, setId] = useState("");
  const [source, setSource] = useState("");
  const [operations, setOperations] = useState("");
  const make = useMutation({
    mutationFn: () => {
      const text = source.trim();
      const ops = operations.split(",").map((o) => o.trim()).filter(Boolean);
      const body: Record<string, unknown> = { id: id.trim(), ...(/^https?:\/\/\S+$/i.test(text) ? { url: text } : { document: text }) };
      if (ops.length) body.operations = ops;
      return apiFetch<FromOpenAPIOut>("/org/connectors/from-openapi", { method: "POST", json: body });
    },
    onSuccess: (out) => {
      toast(`Made ${out.connector.title}: review it, then switch it on`);
      void qc.invalidateQueries({ queryKey: BUSINESS_KEY });
      onMade(out.connector.id);
    },
  });
  return (
    <details className="connector-row">
      <summary>Add your own from an OpenAPI document</summary>
      <form className="connector-setup" aria-label="Connector from an OpenAPI document" onSubmit={(e) => { e.preventDefault(); make.mutate(); }}>
        <p className="muted small">
          Each operation becomes an action, the document's sign-in the connector's, and its https server the one host it may
          reach. It is made switched off, for you to review.
        </p>
        <label>Id<input className="mono" aria-label="connector id" placeholder="my_api" value={id} required pattern="[a-z][a-z0-9_]{1,40}"
          onChange={(e) => setId(e.target.value)} /></label>
        <label>The document's https address, or the document (JSON or YAML)
          <textarea className="mono" aria-label="OpenAPI document or address" rows={4} value={source} required
            placeholder="https://api.example.com/openapi.json" onChange={(e) => setSource(e.target.value)} /></label>
        <label>Only these operations (operationIds, comma-separated; all when empty)
          <input className="mono" aria-label="operations" value={operations} onChange={(e) => setOperations(e.target.value)} /></label>
        <button type="submit" disabled={make.isPending}>{make.isPending ? "Reading the document…" : "Make the connector"}</button>
        {make.error && <p className="error-text small" role="alert">{(make.error as Error).message}</p>}
        {make.data && (make.data.warnings.length > 0 || make.data.skipped.length > 0) && (
          <ul className="small" aria-label="what to review">
            {make.data.warnings.map((w) => <li key={`w${w}`}>{w}</li>)}
            {make.data.skipped.map((w) => <li key={`s${w}`}>Left out: {w}</li>)}
          </ul>
        )}
      </form>
    </details>
  );
}
