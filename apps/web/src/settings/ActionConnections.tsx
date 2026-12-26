/** Project connections for steps that act (HELP-1a, HELP-1b): the mail servers Send email steps send through, how
 * HTTP request steps sign in to a web service, and where Post message and Add row steps post: Slack, Microsoft Teams
 * or any webhook. Secrets (passwords, tokens, webhook addresses) are write-only: a connection shows which are set,
 * never their values. Test signs in (or checks the address) without sending anything. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { ActionConnectionOut, ActionConnectionTest } from "../api/generated";
import { PROJECT_ID, useEnvironments } from "../api/queries";
import { useCan } from "../api/session";
import { ACTION_CONNECTIONS, useActionConnections } from "../inspector/ActionFields";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import { msg, t, useT } from "../i18n";
import { latest } from "./latest";
import { WhichPage } from "./WhichPage";

export type Kind = "smtp" | "imap" | "http_auth" | "slack_webhook" | "slack_bot" | "teams_webhook" | "webhook";

/** The form's values: every setting as text (port and hosts are converted on save). */
export interface Draft {
  name: string; kind: Kind;
  host: string; port: string; security: string; username: string; from: string;
  scheme: string; header: string; hosts: string; test_url: string;
  channel: string; url: string; privateNetwork: boolean;
  secret: string;
  environment: string; // "": every environment's (DEV-2)
}

export const EMPTY: Draft = {
  name: "", kind: "smtp", host: "", port: "587", security: "starttls", username: "", from: "",
  scheme: "bearer", header: "X-API-Key", hosts: "", test_url: "", channel: "", url: "", privateNetwork: false, secret: "",
  environment: "",
};

const KIND_LABEL: Record<Kind, string> = {
  smtp: msg("connection.kind.smtp"), imap: msg("connection.kind.imap"), http_auth: msg("connection.kind.http_auth"),
  slack_webhook: msg("connection.kind.slack_webhook"), slack_bot: msg("connection.kind.slack_bot"),
  teams_webhook: msg("connection.kind.teams_webhook"), webhook: msg("connection.kind.webhook"),
};
/** A connection's kind in words, in the current language (a kind this page does not know: the server's words). */
export const kindLabel = (c: Pick<ActionConnectionOut, "kind" | "kind_label">): string =>
  c.kind in KIND_LABEL ? t(KIND_LABEL[c.kind as Kind]) : c.kind_label;
/** The kinds whose address is their secret. */
const URL_KINDS: Kind[] = ["slack_webhook", "teams_webhook", "webhook"];
/** Where a person finds what a kind of connection needs, in one sentence. */
const HOW: Partial<Record<Kind, string>> = {
  imap: msg("connection.how.imap"), slack_webhook: msg("connection.how.slack_webhook"), slack_bot: msg("connection.how.slack_bot"),
  teams_webhook: msg("connection.how.teams_webhook"), webhook: msg("connection.how.webhook"),
};
const SHAPE = "{title, text, fields, link}"; // what Post message sends to a webhook
const SCHEMES: Record<string, string> = {
  bearer: msg("connection.scheme.bearer"), api_key: msg("connection.scheme.api_key"), basic: msg("connection.scheme.basic"),
};

/** A kind's own defaults when it is picked (a mailbox reads over TLS on 993; mail is sent with STARTTLS on 587). */
export function kindDefaults(kind: Kind): Partial<Draft> {
  if (kind === "imap") return { kind, port: "993", security: "tls" };
  if (kind === "smtp") return { kind, port: "587", security: "starttls" };
  return { kind };
}

const PORTS: Partial<Record<Kind, Record<string, string>>> = { smtp: { starttls: "587", tls: "465", none: "25" }, imap: { tls: "993", starttls: "143" } };

/** Another encryption, with its usual port, unless a port of the person's own is typed. */
export function withSecurity(d: Draft, security: string): Partial<Draft> {
  const usual = PORTS[d.kind] ?? {};
  return !d.port.trim() || Object.values(usual).includes(d.port.trim()) ? { security, port: usual[security] ?? d.port } : { security };
}

/** The draft as the API takes it: only the settings of its kind (and of its sign-in scheme), the secret if typed. */
export function toBody(d: Draft): { name: string; kind: Kind; config: Record<string, unknown>; secret?: Record<string, string>; environment?: string } {
  const config: Record<string, unknown> = {};
  const put = (k: string, v: unknown) => { if (v !== "" && v !== undefined && !(Array.isArray(v) && !v.length)) config[k] = v; };
  let secret: Record<string, string> | undefined;
  if (d.kind === "smtp") {
    put("host", d.host.trim()); put("port", Number(d.port) || undefined); put("security", d.security);
    put("username", d.username.trim()); put("from", d.from.trim());
    if (d.secret) secret = { password: d.secret };
  } else if (d.kind === "imap") {
    put("host", d.host.trim()); put("port", Number(d.port) || undefined); put("security", d.security);
    put("username", d.username.trim()); put("address", d.from.trim());
    if (d.secret) secret = { password: d.secret };
  } else if (d.kind !== "http_auth") {
    if (d.kind !== "webhook") put("channel", d.channel.trim());
    if (d.kind === "webhook" && d.privateNetwork) put("allow_private_network", true);
    const s: Record<string, string> = {};
    if (URL_KINDS.includes(d.kind) && d.url.trim()) s.url = d.url.trim();
    if ((d.kind === "slack_bot" || d.kind === "webhook") && d.secret) s.token = d.secret;
    if (Object.keys(s).length) secret = s;
  } else {
    put("scheme", d.scheme); put("hosts", d.hosts.split(/[\s,]+/).map((h) => h.trim().toLowerCase()).filter(Boolean));
    if (d.scheme === "api_key") put("header", d.header.trim());
    if (d.scheme === "basic") put("username", d.username.trim());
    put("test_url", d.test_url.trim());
    if (d.secret) secret = { [d.scheme === "basic" ? "password" : "token"]: d.secret };
  }
  return { name: d.name.trim(), kind: d.kind, config, ...(secret ? { secret } : {}), ...(d.environment ? { environment: d.environment } : {}) };
}

/** A kept connection as a draft to change (its secret is never sent back, so it is left empty: empty keeps it). */
export function toDraft(c: ActionConnectionOut): Draft {
  const s = (k: string) => (c.config[k] == null ? "" : String(c.config[k]));
  return {
    ...EMPTY, name: c.name, kind: c.kind as Kind, host: s("host"), port: s("port") || EMPTY.port,
    security: s("security") || EMPTY.security, username: s("username"), from: s(c.kind === "imap" ? "address" : "from"), scheme: s("scheme") || EMPTY.scheme,
    header: s("header") || EMPTY.header, hosts: Array.isArray(c.config.hosts) ? (c.config.hosts as string[]).join(", ") : "",
    test_url: s("test_url"), channel: s("channel"), privateNetwork: c.config.allow_private_network === true,
    environment: c.environment ?? "",
  };
}

/** Where a connection goes, as far as may be shown: its hosts, its channel, or its webhook's host. */
function where(c: ActionConnectionOut): string {
  if (Array.isArray(c.config.hosts)) return (c.config.hosts as string[]).join(", ");
  return [c.config.channel, c.config.host].filter((v) => typeof v === "string" && v).join(" · ");
}

const STATUS: Record<string, string> = {
  ok: msg("connection.status.ok"), failed: msg("connection.status.failed"), untested: msg("connection.status.untested"),
};

export function ActionConnections() {
  const t = useT();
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
    onSuccess: (c) => { toast(editing ? t("connection.saved", { name: c.name }) : t("connection.added", { name: c.name })); setDraft(null); setEditing(null); refresh(); },
  });
  const test = useMutation({
    mutationFn: (c: ActionConnectionOut) => apiFetch<ActionConnectionTest>(`${base}/${c.id}/test`, { method: "POST" }),
    onSuccess: (r, c) => { toast(r.ok ? t("connection.works", { name: c.name }) : t("connection.testSaid", { name: c.name, error: r.error ?? "" })); refresh(); },
  });
  const remove = useMutation({
    mutationFn: (c: ActionConnectionOut) => apiFetch(`${base}/${c.id}`, { method: "DELETE" }),
    onSuccess: (_, c) => { toast(t("connection.deleted", { name: c.name })); refresh(); },
  });
  const clear = () => { save.reset(); test.reset(); remove.reset(); };
  const edit = (c: ActionConnectionOut | null) => { setEditing(c); setDraft(c ? toDraft(c) : { ...EMPTY }); clear(); };
  const last = latest(save, test, remove);
  return (
    <section className="settings-card" aria-label={t("connection.list")}>
      <h2>{t("settings.nav.action-connections")}</h2>
      <p className="muted small">
        {t("connection.intro")}
      </p>
      <WhichPage here="mail" />
      <QueryStatus q={list} what={t("connection.what")} />
      {list.data && list.data.length === 0 && <p className="empty-state">{t("connection.none")}</p>}
      {list.data && list.data.length > 0 && (
        <table className="table">
          <thead><tr><th>{t("common.name")}</th><th>{t("connection.environment")}</th><th>{t("connection.kindTitle")}</th><th>{t("connection.status")}</th><th aria-label={t("connection.actions")} /></tr></thead>
          <tbody>
            {list.data.map((c) => (
              <tr key={c.id}>
                <td>{c.name}</td>
                <td className={c.environment ? "" : "muted"}>{c.environment ?? t("connection.everyEnvironment")}</td>
                <td>{kindLabel(c)}{where(c) ? <span className="muted small"> · {where(c)}</span> : null}</td>
                <td className={c.needs || c.status === "failed" ? "error-text" : c.status === "ok" ? "" : "muted"}
                  title={c.status_detail ?? undefined}>{c.needs ?? (STATUS[c.status] ? t(STATUS[c.status]) : c.status)}{c.status === "failed" && c.status_detail ? `: ${c.status_detail}` : ""}</td>
                <td className="actions">{canBuild && (
                  <span className="row gap">
                    <button type="button" className="link small" aria-label={t("connection.testOne", { name: c.name })} disabled={test.isPending} onClick={() => test.mutate(c)}>{t("connection.test")}</button>
                    <button type="button" className="link small" aria-label={t("connection.editOne", { name: c.name })} onClick={() => edit(c)}>{t("connection.edit")}</button>
                    <button type="button" className="link small" aria-label={t("connection.deleteOne", { name: c.name })} disabled={remove.isPending}
                      onClick={async () => {
                        if (await confirmDialog({ title: t("connection.deleteTitle", { name: c.name }), body: t("connection.deleteBody"), confirm: t("connection.delete"), danger: true })) remove.mutate(c);
                      }}>{t("connection.delete")}</button>
                  </span>
                )}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {last === test && test.error && <p className="error-text small" role="alert">{t("connection.testFailed", { why: (test.error as Error).message })}</p>}
      {last === remove && remove.error && <p className="error-text small" role="alert">{t("connection.deleteFailed", { why: (remove.error as Error).message })}</p>}
      {!canBuild && <p className="muted small">{t("connection.readOnly")}</p>}
      {canBuild && !draft && <button type="button" className="primary" onClick={() => edit(null)}>{t("connection.add")}</button>}
      {canBuild && draft && (
        <ConnectionForm draft={draft} setDraft={setDraft} editing={editing} pending={save.isPending}
          onSave={() => save.mutate(draft)} onCancel={() => { setDraft(null); setEditing(null); clear(); }} />
      )}
      {last === save && save.error && <p className="error-text small" role="alert">{t("connection.saveFailed", { why: (save.error as Error).message })}</p>}
    </section>
  );
}

/** A connection's settings; `kinds`: only these kinds are offered (an outcome wizard's question asks for one kind). */
export function ConnectionForm({ draft, setDraft, editing, pending, onSave, onCancel, kinds }: {
  draft: Draft; setDraft: (d: Draft) => void; editing: ActionConnectionOut | null; pending: boolean; onSave: () => void; onCancel: () => void;
  kinds?: Kind[];
}) {
  const t = useT();
  const envs = useEnvironments();
  const set = (part: Partial<Draft>) => setDraft({ ...draft, ...part });
  const text = (k: keyof Draft, label: string, placeholder = "", type = "text") => (
    <label className="stack">
      <span>{label}</span>
      <input type={type} aria-label={label} value={String(draft[k])} placeholder={placeholder} autoComplete="off"
        onChange={(e) => set({ [k]: e.target.value })} />
    </label>
  );
  const how = HOW[draft.kind];
  const kept = (k: string) => Boolean(editing?.secrets_set.includes(k));
  const keptSecret = Boolean(editing?.secrets_set.some((k) => k !== "url"));
  const secretLabel = draft.kind === "smtp" || draft.kind === "imap" ? t("connection.password") : draft.kind === "slack_bot" ? t("connection.botToken")
    : draft.kind === "webhook" ? t("connection.tokenOptional") : draft.scheme === "basic" ? t("connection.password") : draft.scheme === "api_key" ? t("connection.apiKey") : t("connection.token");
  const messaging = draft.kind !== "smtp" && draft.kind !== "imap" && draft.kind !== "http_auth";
  const secretField = (k: keyof Draft, label: string, placeholder = "") => (
    <label className="stack">
      <span>{label}</span>
      <input type="password" aria-label={label} value={String(draft[k])} placeholder={placeholder} autoComplete="off"
        onChange={(e) => set({ [k]: e.target.value })} />
    </label>
  );
  const box = useRef<HTMLDivElement>(null);
  const canSave = Boolean(draft.name.trim()) && !pending;
  const submit = () => {
    if (!canSave) return;
    const wrong = box.current?.querySelector<HTMLInputElement>("input:invalid"); // an e-mail address that is none
    if (wrong) wrong.reportValidity(); else onSave();
  };
  // not a <form>: a wizard shows this inside its own, and a browser answers a form in a form by reloading the page
  return (
    <div ref={box} className="stack gap" role="form" aria-label={t("connection.form")} onKeyDown={(e) => {
      if (e.key !== "Enter" || e.nativeEvent.isComposing || !(e.target instanceof HTMLInputElement)) return;
      e.preventDefault(); // Enter saves this, not the wizard around it
      submit();
    }}>
      <div className="row gap wrap">
        {text("name", t("common.name"), t("connection.nameExample"))}
        <label className="stack">
          <span>{t("connection.kindTitle")}</span>
          <select aria-label={t("connection.kindTitle")} value={draft.kind} disabled={Boolean(editing)} onChange={(e) => set(kindDefaults(e.target.value as Kind))}>
            {(kinds ?? (Object.keys(KIND_LABEL) as Kind[])).map((k) => <option key={k} value={k}>{t(KIND_LABEL[k])}</option>)}
          </select>
        </label>
        <label className="stack">
          <span>{t("connection.environment")}</span>
          <select aria-label={t("connection.environment")} value={draft.environment} disabled={Boolean(editing)} onChange={(e) => set({ environment: e.target.value })}>
            <option value="">{t("connection.everyEnvironment")}</option>
            {envs.map((e) => <option key={e} value={e}>{t("connection.onlyEnvironment", { environment: e })}</option>)}
          </select>
        </label>
      </div>
      {messaging ? (
        <div className="stack gap">
          {how && <p className="muted small">{t(how, { shape: SHAPE })}</p>}
          <div className="row gap wrap">
            {URL_KINDS.includes(draft.kind) && secretField("url", kept("url") ? t("connection.keep", { label: t("connection.address") }) : t("connection.address"),
              draft.kind === "slack_webhook" ? "https://hooks.slack.com/services/…" : "https://…")}
            {draft.kind !== "webhook" && text("channel", draft.kind === "slack_bot" ? t("connection.channel") : t("connection.channelShown"), "#support")}
          </div>
          {draft.kind === "webhook" && (
            <label className="row gap small">
              <input type="checkbox" checked={draft.privateNetwork} onChange={(e) => set({ privateNetwork: e.target.checked })} />
              {t("connection.private")}
            </label>
          )}
        </div>
      ) : draft.kind === "imap" ? (
        <div className="stack gap">
          {how && <p className="muted small">{t(how)}</p>}
          <div className="row gap wrap">
            {text("host", t("connection.server"), "imap.example.com")}
            {text("port", t("connection.port"), "993")}
            <label className="stack">
              <span>{t("connection.encryption")}</span>
              <select aria-label={t("connection.encryption")} value={draft.security} onChange={(e) => set(withSecurity(draft, e.target.value))}>
                <option value="tls">{t("connection.tls", { port: "993" })}</option>
                <option value="starttls">{t("connection.starttls", { port: "143" })}</option>
              </select>
            </label>
            {text("username", t("connection.user"), "support@example.com")}
            {text("from", t("connection.ownAddress"), "support@example.com", "email")}
          </div>
        </div>
      ) : draft.kind === "smtp" ? (
        <div className="row gap wrap">
          {text("host", t("connection.server"), "smtp.example.com")}
          {text("port", t("connection.port"), "587")}
          <label className="stack">
            <span>{t("connection.encryption")}</span>
            <select aria-label={t("connection.encryption")} value={draft.security} onChange={(e) => set(withSecurity(draft, e.target.value))}>
              <option value="starttls">{t("connection.starttls", { port: "587" })}</option>
              <option value="tls">{t("connection.tls", { port: "465" })}</option>
              <option value="none">{t("connection.noTls")}</option>
            </select>
          </label>
          {text("username", t("connection.user"), "support@example.com")}
          {text("from", t("connection.sendAs"), "support@example.com", "email")}
        </div>
      ) : (
        <div className="row gap wrap">
          <label className="stack">
            <span>{t("connection.signInWith")}</span>
            <select aria-label={t("connection.signInWith")} value={draft.scheme} onChange={(e) => set({ scheme: e.target.value })}>
              {Object.entries(SCHEMES).map(([k, v]) => <option key={k} value={k}>{t(v)}</option>)}
            </select>
          </label>
          {draft.scheme === "api_key" && text("header", t("connection.header"), "X-API-Key")}
          {draft.scheme === "basic" && text("username", t("connection.user"))}
          {text("hosts", t("connection.hosts"), "api.example.com")}
          {text("test_url", t("connection.testAddress"), "https://api.example.com/me")}
        </div>
      )}
      {(!messaging || draft.kind === "slack_bot" || draft.kind === "webhook") &&
        text("secret", keptSecret ? t("connection.keep", { label: secretLabel }) : secretLabel, draft.kind === "slack_bot" ? "xoxb-…" : "", "password")}
      {draft.kind === "http_auth" && (
        <p className="muted small">{t("connection.keyOnly")}</p>
      )}
      <div className="row gap">
        <button type="button" className="primary" disabled={!canSave} onClick={submit}>{editing ? t("common.save") : t("connection.addThis")}</button>
        <button type="button" onClick={onCancel}>{t("common.cancel")}</button>
      </div>
    </div>
  );
}
