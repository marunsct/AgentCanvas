/** Settings › Connectors, admins (FIX-12): the organisation's service connections to an app. There can be several, each
 * with a name, for every project or some, and for every environment or one; a step, an agent's app or an app trigger
 * chooses one by name, or gets the default. Before one is removed, what uses it is listed. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { ConnectionUseOut, ConnectorTestOut, ServiceConnectionOut } from "../api/generated";
import { useEnvironments } from "../api/queries";
import { t, useT } from "../i18n";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import { BUSINESS_KEY, businessKey, connectApp, statusText, type Status } from "./businessConnectors";
import { USABLE_KEY } from "./ConnectionPicker";

interface Scope { name: string; environment: string; every: boolean; projects: string[] }
const EMPTY: Scope = { name: "", environment: "", every: true, projects: [] };
const listKey = (id: string) => ["service-connections", id];
const path = (id: string, connection?: string) =>
  `/org/connectors/${encodeURIComponent(id)}/connections${connection ? `/${encodeURIComponent(connection)}` : ""}`;

/** One thing that uses a connection, in words. */
export function usedText(u: ConnectionUseOut): string {
  const values = { workflow: u.workflow, project: u.project, environment: u.environment ?? "" };
  if (u.kind === "deployment") return t("connections.use.deployment", values);
  return u.kind === "trigger" ? t("connections.use.trigger", values) : t("connections.use.draft", values);
}

function Uses({ list }: { list: ConnectionUseOut[] }) {
  return (
    <ul className="small">
      {list.map((u) => <li key={`${u.kind}-${u.workflow_id}-${u.environment ?? ""}-${String(u.named)}`}>{usedText(u)}{u.named ? "" : t("connections.use.byDefault")}</li>)}
    </ul>
  );
}

/** The service connections of one app; `first`: what makes the first one, which needs no name. */
export function ServiceConnections({ id, title, auth, first }: { id: string; title: string; auth: string; first: React.ReactNode }) {
  const t = useT();
  const q = useQuery({ queryKey: listKey(id), queryFn: () => apiFetch<ServiceConnectionOut[]>(path(id)) });
  const [adding, setAdding] = useState(false);
  const list = Array.isArray(q.data) ? q.data : [];
  if (q.error) return <QueryStatus q={q} what={t("connections.these")} />;
  if (!list.length) return <>{first}</>;
  return (
    <section className="connect-panel" aria-label={t("connections.heading", { app: title })}>
      <p className="small"><b>{t("connections.heading", { app: title })}</b> {t("connections.about")}</p>
      {list.map((c) => <Row key={c.id} id={id} auth={auth} c={c} others={list.length - 1} />)}
      {adding
        ? <Add id={id} auth={auth} onDone={() => setAdding(false)} />
        : <button type="button" className="small" onClick={() => setAdding(true)}>{t("connections.add")}</button>}
    </section>
  );
}

function useRefresh(id: string) {
  const qc = useQueryClient();
  return () => {
    for (const queryKey of [listKey(id), BUSINESS_KEY, businessKey(id), USABLE_KEY]) void qc.invalidateQueries({ queryKey });
  };
}

/** The key of an app that takes one, sent as the credentials route wants it. */
function KeyFields({ auth, user, setUser, secret, setSecret }: {
  auth: string; user: string; setUser: (v: string) => void; secret: string; setSecret: (v: string) => void;
}) {
  const t = useT();
  const what = auth === "basic" ? t("connections.password") : t("connections.key");
  return (
    <>
      {auth === "basic" && <input aria-label={t("connections.user")} placeholder={t("connections.user")} value={user} autoComplete="off" onChange={(e) => setUser(e.target.value)} required />}
      <input type="password" aria-label={what} placeholder={what} value={secret} autoComplete="new-password" onChange={(e) => setSecret(e.target.value)} required />
    </>
  );
}

const keyOf = (auth: string, user: string, secret: string) =>
  (auth === "basic" ? { username: user.trim(), password: secret } : { api_key: secret.trim() });

/** Name, projects and environment: for a new connection, and to change one. */
function ScopeFields({ value, onChange }: { value: Scope; onChange: (v: Scope) => void }) {
  const t = useT();
  const envs = useEnvironments();
  const projects = useQuery({ queryKey: ["projects", "all"], queryFn: () => apiFetch<{ id: string; name: string }[]>("/projects"), staleTime: 60_000 });
  const set = (part: Partial<Scope>) => onChange({ ...value, ...part });
  return (
    <>
      <div className="row gap wrap">
        <label className="stack small">
          <span>{t("connections.name")}</span>
          <input aria-label={t("connections.name")} value={value.name} maxLength={100} placeholder={t("connections.namePlaceholder")} required
            onChange={(e) => set({ name: e.target.value })} />
        </label>
        <label className="stack small">
          <span>{t("connections.environment")}</span>
          <select aria-label={t("connections.environment")} value={value.environment} onChange={(e) => set({ environment: e.target.value })}>
            <option value="">{t("connections.everyEnvironment")}</option>
            {[...new Set([...envs, ...(value.environment ? [value.environment] : [])])].map((e) => <option key={e} value={e}>{t("connections.onlyEnvironment", { environment: e })}</option>)}
          </select>
        </label>
        <label className="stack small">
          <span>{t("connections.projects")}</span>
          <select aria-label={t("connections.projects")} value={value.every ? "all" : "some"} onChange={(e) => set({ every: e.target.value === "all" })}>
            <option value="all">{t("connections.everyProject")}</option>
            <option value="some">{t("connections.someProjects")}</option>
          </select>
        </label>
      </div>
      {!value.every && (
        <div className="row gap wrap small" role="group" aria-label={t("connections.someProjects")}>
          {(Array.isArray(projects.data) ? projects.data : []).map((p) => (
            <label key={p.id} className="row gap">
              <input type="checkbox" checked={value.projects.includes(p.id)}
                onChange={(e) => set({ projects: e.target.checked ? [...value.projects, p.id] : value.projects.filter((x) => x !== p.id) })} />
              {p.name}
            </label>
          ))}
        </div>
      )}
    </>
  );
}

function Failed({ error }: { error: unknown }) {
  return error ? <p className="error-text small" role="alert">{(error as Error).message}</p> : null;
}

/** A further connection: its name and scope, then the key, or the app's sign-in. */
function Add({ id, auth, onDone }: { id: string; auth: string; onDone: () => void }) {
  const t = useT();
  const refresh = useRefresh(id);
  const [scope, setScope] = useState<Scope>(EMPTY);
  const [user, setUser] = useState("");
  const [secret, setSecret] = useState("");
  const add = useMutation({
    mutationFn: async () => {
      const about = {
        name: scope.name.trim(), ...(scope.environment ? { environment: scope.environment } : {}),
        ...(scope.every ? {} : { project_ids: scope.projects }),
      };
      if (auth === "oauth2") return connectApp(id, true, about);
      await apiFetch(`/connectors/${encodeURIComponent(id)}/credentials`, { method: "PUT", json: { service: true, ...about, ...keyOf(auth, user, secret) } });
      return true;
    },
    onSuccess: (went) => {
      if (auth === "oauth2" || !went) return; // the sign-in page opens, or the person chose not to go
      toast(t("connections.connected"));
      refresh();
      onDone();
    },
  });
  return (
    <form className="connector-setup" aria-label={t("connections.add")} onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
      <ScopeFields value={scope} onChange={setScope} />
      <div className="row gap wrap">
        {auth !== "oauth2" && <KeyFields auth={auth} user={user} setUser={setUser} secret={secret} setSecret={setSecret} />}
        <button type="submit" disabled={add.isPending || (!scope.every && !scope.projects.length)}>{auth === "oauth2" ? t("connections.signIn") : t("connections.connect")}</button>
        <button type="button" className="link small" onClick={onDone}>{t("connections.cancel")}</button>
      </div>
      <Failed error={add.error} />
    </form>
  );
}

function Row({ id, auth, c, others }: { id: string; auth: string; c: ServiceConnectionOut; others: number }) {
  const t = useT();
  const refresh = useRefresh(id);
  const [open, setOpen] = useState<"edit" | "key" | null>(null);
  const [scope, setScope] = useState<Scope>(EMPTY);
  const [user, setUser] = useState("");
  const [secret, setSecret] = useState("");
  const patch = useMutation({
    mutationFn: (json: Record<string, unknown>) => apiFetch(path(id, c.id), { method: "PATCH", json }),
    onSuccess: () => { toast(t("connections.saved")); setOpen(null); refresh(); },
  });
  const reconnect = useMutation({
    mutationFn: async () => {
      if (auth === "oauth2") { await connectApp(id, true, { connection_id: c.id }); return; }
      await apiFetch(`/connectors/${encodeURIComponent(id)}/credentials`, { method: "PUT", json: { service: true, connection_id: c.id, ...keyOf(auth, user, secret) } });
      toast(t("connections.connected"));
      setUser(""); setSecret(""); setOpen(null); refresh();
    },
  });
  const test = useMutation({
    mutationFn: () => apiFetch<ConnectorTestOut>(`/connectors/${encodeURIComponent(id)}/test`, { method: "POST", json: { service: true, connection_id: c.id } }),
    onSettled: refresh,
  });
  const remove = useMutation({
    mutationFn: () => apiFetch(path(id, c.id), { method: "DELETE" }),
    onSuccess: () => { toast(t("connections.removed", { name: c.name })); refresh(); },
  });
  const askRemove = async () => {
    const body = (
      <>
        <p>{t("connections.remove.what")}</p>
        {c.used_by.length > 0 && <><p>{t("connections.remove.usedBy", { n: c.used_by.length })}</p><Uses list={c.used_by} /></>}
        {c.used_by.some((u) => u.named) && <p>{t("connections.remove.named")}</p>}
        {c.is_default && others > 0 && <p>{t("connections.remove.default", { n: others })}</p>}
      </>
    );
    if (await confirmDialog({ title: t("connections.remove.title", { name: c.name }), body, confirm: t("connections.remove.confirm"), danger: true })) remove.mutate();
  };
  const save = () => {
    const json: Record<string, unknown> = {};
    if (scope.name.trim() !== c.name) json.name = scope.name.trim();
    if (scope.environment !== (c.environment ?? "")) json.environment = scope.environment || null;
    if (scope.every) { if (!c.all_projects) json.all_projects = true; } else json.project_ids = scope.projects;
    patch.mutate(json);
  };
  const status = c.status as Status;
  return (
    <div className="connector-row" data-testid={`connection-${c.id}`}>
      <div className="row gap wrap small">
        <b>{c.name}</b>
        <span className={`badge ${status === "active" ? "ok" : "warn"}`}>{statusText(status)}</span>
        {c.is_default && others > 0 && <span className="badge" title={t("connections.defaultHelp")}>{t("connections.default")}</span>}
        <span className="muted">
          {c.all_projects ? t("connections.everyProject") : c.projects.length ? c.projects.map((p) => p.name).join(", ") : t("connections.noProject")}
          {" · "}{c.environment ? t("connections.onlyEnvironment", { environment: c.environment }) : t("connections.everyEnvironment")}
        </span>
      </div>
      {c.used_by.length > 0
        ? <details className="small"><summary>{t("connections.usedBy", { n: c.used_by.length })}</summary><Uses list={c.used_by} /></details>
        : <p className="small muted">{t("connections.unused")}</p>}
      <div className="row gap wrap">
        <button type="button" className="link small" disabled={reconnect.isPending} aria-label={t("connections.reconnectLabel", { name: c.name })}
          onClick={() => { if (auth === "oauth2") reconnect.mutate(); else setOpen(open === "key" ? null : "key"); }}>
          {auth === "oauth2" ? t("connections.reconnect") : t("connections.newKey")}
        </button>
        <button type="button" className="link small" disabled={test.isPending} aria-label={t("connections.testLabel", { name: c.name })} onClick={() => test.mutate()}>{t("connections.test")}</button>
        <button type="button" className="link small" aria-expanded={open === "edit"} aria-label={t("connections.editLabel", { name: c.name })} onClick={() => {
          setScope({ name: c.name, environment: c.environment ?? "", every: c.all_projects, projects: c.projects.map((p) => p.id) });
          setOpen(open === "edit" ? null : "edit");
        }}>{t("connections.edit")}</button>
        {!c.is_default && <button type="button" className="link small" disabled={patch.isPending} aria-label={t("connections.makeDefaultLabel", { name: c.name })} onClick={() => patch.mutate({ is_default: true })}>{t("connections.makeDefault")}</button>}
        <button type="button" className="link small danger" disabled={remove.isPending} aria-label={t("connections.removeLabel", { name: c.name })} onClick={() => void askRemove()}>{t("connections.remove.confirm")}</button>
      </div>
      {open === "key" && (
        <form className="row gap wrap" aria-label={t("connections.reconnectLabel", { name: c.name })} onSubmit={(e) => { e.preventDefault(); reconnect.mutate(); }}>
          <KeyFields auth={auth} user={user} setUser={setUser} secret={secret} setSecret={setSecret} />
          <button type="submit" disabled={reconnect.isPending}>{t("connections.replace")}</button>
        </form>
      )}
      {open === "edit" && (
        <form className="connector-setup" aria-label={t("connections.editLabel", { name: c.name })} onSubmit={(e) => { e.preventDefault(); save(); }}>
          <ScopeFields value={scope} onChange={setScope} />
          <p className="small muted">{t("connections.scopeHelp")}</p>
          <div className="row gap">
            <button type="submit" disabled={patch.isPending || (!scope.every && !scope.projects.length)}>{t("connections.save")}</button>
            <button type="button" className="link small" onClick={() => setOpen(null)}>{t("connections.cancel")}</button>
          </div>
        </form>
      )}
      {test.data && (
        <p className={`small ${test.data.ok ? "" : "error-text"}`} role="status">
          {test.data.ok ? t("connections.works", { detail: test.data.detail }) : t("connections.failed", { detail: test.data.detail })}
        </p>
      )}
      <Failed error={patch.error ?? reconnect.error ?? test.error ?? remove.error} />
    </div>
  );
}
