/** Project connections for steps that act (HELP-1a): the mail servers Send email steps send through, and how HTTP
 * request steps sign in to a web service. Secrets are write-only: a connection shows which are set, never their values.
 * Test signs in (or calls the test address) without sending anything. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { ActionConnectionOut, ActionConnectionTest } from "../api/generated";
import { PROJECT_ID } from "../api/queries";
import { useCan } from "../api/session";
import { ACTION_CONNECTIONS, useActionConnections } from "../inspector/ActionFields";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";

type Kind = "smtp" | "http_auth";

/** The form's values: every setting as text (port and hosts are converted on save). */
export interface Draft {
  name: string; kind: Kind;
  host: string; port: string; security: string; username: string; from: string;
  scheme: string; header: string; hosts: string; test_url: string;
  secret: string;
}

export const EMPTY: Draft = {
  name: "", kind: "smtp", host: "", port: "587", security: "starttls", username: "", from: "",
  scheme: "bearer", header: "X-API-Key", hosts: "", test_url: "", secret: "",
};

const KIND_LABEL: Record<Kind, string> = { smtp: "E-mail (SMTP server)", http_auth: "Web API sign-in" };
const SCHEMES: Record<string, string> = { bearer: "Bearer token", api_key: "API key in a header", basic: "User name and password" };

/** The draft as the API takes it: only the settings of its kind (and of its sign-in scheme), the secret if typed. */
export function toBody(d: Draft): { name: string; kind: Kind; config: Record<string, unknown>; secret?: Record<string, string> } {
  const config: Record<string, unknown> = {};
  const put = (k: string, v: unknown) => { if (v !== "" && v !== undefined && !(Array.isArray(v) && !v.length)) config[k] = v; };
  let secret: Record<string, string> | undefined;
  if (d.kind === "smtp") {
    put("host", d.host.trim()); put("port", Number(d.port) || undefined); put("security", d.security);
    put("username", d.username.trim()); put("from", d.from.trim());
    if (d.secret) secret = { password: d.secret };
  } else {
    put("scheme", d.scheme); put("hosts", d.hosts.split(/[\s,]+/).map((h) => h.trim().toLowerCase()).filter(Boolean));
    if (d.scheme === "api_key") put("header", d.header.trim());
    if (d.scheme === "basic") put("username", d.username.trim());
    put("test_url", d.test_url.trim());
    if (d.secret) secret = { [d.scheme === "basic" ? "password" : "token"]: d.secret };
  }
  return { name: d.name.trim(), kind: d.kind, config, ...(secret ? { secret } : {}) };
}

/** A kept connection as a draft to change (its secret is never sent back, so it is left empty: empty keeps it). */
export function toDraft(c: ActionConnectionOut): Draft {
  const s = (k: string) => (c.config[k] == null ? "" : String(c.config[k]));
  return {
    ...EMPTY, name: c.name, kind: c.kind as Kind, host: s("host"), port: s("port") || EMPTY.port,
    security: s("security") || EMPTY.security, username: s("username"), from: s("from"), scheme: s("scheme") || EMPTY.scheme,
    header: s("header") || EMPTY.header, hosts: Array.isArray(c.config.hosts) ? (c.config.hosts as string[]).join(", ") : "",
    test_url: s("test_url"),
  };
}

const STATUS: Record<string, string> = { ok: "Tested: works", failed: "Last test failed", untested: "Not tested yet" };

export function ActionConnections() {
  const qc = useQueryClient();
  const canBuild = useCan("builder");
  const base = `/projects/${PROJECT_ID}/action-connections`;
  const list = useActionConnections();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [editing, setEditing] = useState<ActionConnectionOut | null>(null);
  const refresh = () => void qc.invalidateQueries({ queryKey: ACTION_CONNECTIONS });
  const save = useMutation({
    mutationFn: (d: Draft) => {
      const body = toBody(d);
      return editing
        ? apiFetch<ActionConnectionOut>(`${base}/${editing.id}`, { method: "PATCH", json: { name: body.name, config: body.config, ...(body.secret ? { secret: body.secret } : {}) } })
        : apiFetch<ActionConnectionOut>(base, { method: "POST", json: body });
    },
    onSuccess: (c) => { toast(editing ? `Saved ${c.name}` : `Added ${c.name}`); setDraft(null); setEditing(null); refresh(); },
  });
  const test = useMutation({
    mutationFn: (c: ActionConnectionOut) => apiFetch<ActionConnectionTest>(`${base}/${c.id}/test`, { method: "POST" }),
    onSuccess: (r, c) => { toast(r.ok ? `${c.name} works` : `${c.name}: ${r.error}`); refresh(); },
  });
  const remove = useMutation({
    mutationFn: (c: ActionConnectionOut) => apiFetch(`${base}/${c.id}`, { method: "DELETE" }),
    onSuccess: (_, c) => { toast(`Deleted ${c.name}`); refresh(); },
  });
  const edit = (c: ActionConnectionOut | null) => { setEditing(c); setDraft(c ? toDraft(c) : { ...EMPTY }); save.reset(); };
  return (
    <section className="settings-card" aria-label="connections">
      <h2>Connections</h2>
      <p className="muted small">
        Where the Send email and HTTP request steps send from: a mail server, or how to sign in to a web service. Keys
        and passwords are stored encrypted and never shown again. Test runs never use them: they only say what they
        would send.
      </p>
      <QueryStatus q={list} what="the project's connections" />
      {list.data && list.data.length === 0 && <p className="empty-state">No connections yet. A Send email step without one uses the server's mail server, if it has one.</p>}
      {list.data && list.data.length > 0 && (
        <table className="table">
          <thead><tr><th>Name</th><th>Kind</th><th>Status</th><th aria-label="actions" /></tr></thead>
          <tbody>
            {list.data.map((c) => (
              <tr key={c.id}>
                <td>{c.name}</td>
                <td>{c.kind_label}{Array.isArray(c.config.hosts) ? <span className="muted small"> · {(c.config.hosts as string[]).join(", ")}</span> : null}</td>
                <td className={c.needs || c.status === "failed" ? "error-text" : c.status === "ok" ? "" : "muted"}
                  title={c.status_detail ?? undefined}>{c.needs ?? STATUS[c.status] ?? c.status}{c.status === "failed" && c.status_detail ? `: ${c.status_detail}` : ""}</td>
                <td className="actions">{canBuild && (
                  <span className="row gap">
                    <button type="button" className="link small" aria-label={`test ${c.name}`} disabled={test.isPending} onClick={() => test.mutate(c)}>Test</button>
                    <button type="button" className="link small" aria-label={`edit ${c.name}`} onClick={() => edit(c)}>Edit</button>
                    <button type="button" className="link small" aria-label={`delete ${c.name}`} disabled={remove.isPending}
                      onClick={async () => {
                        if (await confirmDialog({ title: `Delete the connection ${c.name}?`, body: "Steps that use it will fail until it is added again.", confirm: "Delete", danger: true })) remove.mutate(c);
                      }}>Delete</button>
                  </span>
                )}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {test.error && <p className="error-text small" role="alert">Could not test the connection: {(test.error as Error).message}</p>}
      {remove.error && <p className="error-text small" role="alert">Could not delete the connection: {(remove.error as Error).message}</p>}
      {!canBuild && <p className="muted small">Your role can see the connections; a builder or admin can add, test, change or delete them.</p>}
      {canBuild && !draft && <button type="button" className="primary" onClick={() => edit(null)}>Add a connection</button>}
      {canBuild && draft && (
        <ConnectionForm draft={draft} setDraft={setDraft} editing={editing} pending={save.isPending}
          onSave={() => save.mutate(draft)} onCancel={() => { setDraft(null); setEditing(null); }} />
      )}
      {save.error && <p className="error-text small" role="alert">Could not save the connection: {(save.error as Error).message}</p>}
    </section>
  );
}

function ConnectionForm({ draft, setDraft, editing, pending, onSave, onCancel }: {
  draft: Draft; setDraft: (d: Draft) => void; editing: ActionConnectionOut | null; pending: boolean; onSave: () => void; onCancel: () => void;
}) {
  const set = (part: Partial<Draft>) => setDraft({ ...draft, ...part });
  const text = (k: keyof Draft, label: string, placeholder = "", type = "text") => (
    <label className="stack">
      <span>{label}</span>
      <input type={type} aria-label={label} value={draft[k]} placeholder={placeholder} autoComplete="off"
        onChange={(e) => set({ [k]: e.target.value })} />
    </label>
  );
  const keptSecret = Boolean(editing?.secrets_set.length);
  const secretLabel = draft.kind === "smtp" ? "Password" : draft.scheme === "basic" ? "Password" : draft.scheme === "api_key" ? "API key" : "Token";
  return (
    <form className="stack gap" aria-label="connection" onSubmit={(e) => { e.preventDefault(); onSave(); }}>
      <div className="row gap wrap">
        {text("name", "Name", "Support mailbox")}
        <label className="stack">
          <span>Kind</span>
          <select aria-label="Kind" value={draft.kind} disabled={Boolean(editing)} onChange={(e) => set({ kind: e.target.value as Kind })}>
            {(Object.keys(KIND_LABEL) as Kind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
          </select>
        </label>
      </div>
      {draft.kind === "smtp" ? (
        <div className="row gap wrap">
          {text("host", "Mail server", "smtp.example.com")}
          {text("port", "Port", "587")}
          <label className="stack">
            <span>Encryption</span>
            <select aria-label="Encryption" value={draft.security} onChange={(e) => set({ security: e.target.value })}>
              <option value="starttls">STARTTLS (port 587)</option>
              <option value="tls">TLS (port 465)</option>
              <option value="none">None (only without a password)</option>
            </select>
          </label>
          {text("username", "User name", "support@example.com")}
          {text("from", "Send as", "support@example.com", "email")}
        </div>
      ) : (
        <div className="row gap wrap">
          <label className="stack">
            <span>Sign in with</span>
            <select aria-label="Sign in with" value={draft.scheme} onChange={(e) => set({ scheme: e.target.value })}>
              {Object.entries(SCHEMES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          {draft.scheme === "api_key" && text("header", "Header", "X-API-Key")}
          {draft.scheme === "basic" && text("username", "User name")}
          {text("hosts", "Only for these hosts", "api.example.com")}
          {text("test_url", "Test address (optional)", "https://api.example.com/me")}
        </div>
      )}
      {text("secret", keptSecret ? `${secretLabel} (leave empty to keep it)` : secretLabel, "", "password")}
      {draft.kind === "http_auth" && (
        <p className="muted small">The key is sent only to the hosts listed (and their subdomains), never to another address a step names.</p>
      )}
      <div className="row gap">
        <button type="submit" className="primary" disabled={!draft.name.trim() || pending}>{editing ? "Save" : "Add connection"}</button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
