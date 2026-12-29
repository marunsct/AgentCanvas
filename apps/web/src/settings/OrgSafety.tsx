/** Settings › Organisation › Safety (AIQ-02): the organisation's guards, safety checks on every run they cover that
 * no workflow can leave out, the outside checking services they may use (guard connections), and what they decided.
 * Everything is picked from lists: no JSON. Everyone reads; admins add, change, try and delete. Keys are write-only. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { GuardConnectionOut, GuardEventsOut, GuardOptionsOut, GuardTestOut, GuardTryOut, OrgGuardOut, OrgSettingsOut } from "../api/generated";
import { useCanOrg, usePermission } from "../api/session";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import { latest } from "./latest";

export const GUARDS = ["org-guards"] as const;
export const GUARD_CONNECTIONS = ["org-guard-connections"] as const;
const OPTIONS = ["org-guard-options"] as const;
const EVENTS = ["org-guard-events"] as const;

type Stage = "input" | "output" | "tool_result" | "retrieval";
type Provider = "pii" | "injection" | "moderation" | "presidio" | "bedrock" | "azure" | "webhook";
type External = "presidio" | "bedrock" | "azure" | "webhook";
type Action = "block" | "redact" | "flag";
const EXTERNAL: External[] = ["presidio", "bedrock", "azure", "webhook"];

export function useGuardConnections() {
  return useQuery({ queryKey: GUARD_CONNECTIONS, queryFn: () => apiFetch<GuardConnectionOut[]>("/org/guard-connections") });
}

function useOptions() {
  return useQuery({ queryKey: OPTIONS, queryFn: () => apiFetch<GuardOptionsOut>("/org/guards/options"), staleTime: Infinity });
}

/** A guard as the form edits it. */
export interface GuardDraft {
  name: string; description: string; stage: Stage; provider: Provider; connection_id: string;
  types: string[]; strategy: string; categories: string[]; threshold: string;
  action: Action; environments: string[]; projects: string[]; fail_open: boolean; enabled: boolean;
}

export const NEW_GUARD: GuardDraft = {
  name: "", description: "", stage: "output", provider: "pii", connection_id: "", types: [], strategy: "redact", categories: [],
  threshold: "", action: "block", environments: [], projects: [], fail_open: false, enabled: true,
};

/** The draft as the API takes it: only the settings its provider reads. */
export function guardBody(d: GuardDraft) {
  const settings: Record<string, unknown> = {};
  if (d.provider === "pii") {
    if (d.types.length) settings.types = d.types;
    if (d.strategy && d.strategy !== "redact") settings.strategy = d.strategy;
  }
  if (d.provider === "moderation" && d.categories.length) settings.categories = d.categories;
  if ((d.provider === "injection" || d.provider === "moderation") && d.threshold !== "") settings.threshold = Number(d.threshold);
  return {
    name: d.name.trim(), description: d.description.trim(), stage: d.stage, provider: d.provider,
    connection_id: EXTERNAL.includes(d.provider as External) ? d.connection_id || null : null, settings, action: d.action,
    environments: d.environments, projects: d.projects, fail_open: d.fail_open, enabled: d.enabled,
  };
}

export function guardDraft(g: OrgGuardOut): GuardDraft {
  const s = (g.settings ?? {}) as { types?: string[]; strategy?: string; categories?: string[]; threshold?: number };
  return {
    ...NEW_GUARD, name: g.name, description: g.description ?? "", stage: g.stage as Stage, provider: g.provider as Provider,
    connection_id: g.connection_id ?? "", types: s.types ?? [], strategy: s.strategy ?? "redact", categories: s.categories ?? [],
    threshold: s.threshold == null ? "" : String(s.threshold), action: g.action as Action, environments: g.environments ?? [],
    projects: g.projects ?? [], fail_open: Boolean(g.fail_open), enabled: g.enabled !== false,
  };
}

/** Where a guard applies, in a few words. */
function where(g: OrgGuardOut): string {
  const envs = g.environments ?? [];
  const n = (g.projects ?? []).length;
  return `${envs.length ? envs.join(", ") : "everywhere"}${n ? ` · ${n} project${n > 1 ? "s" : ""}` : ""}`;
}

const ACTION_DONE: Record<string, string> = { block: "stops it", redact: "hides what it finds", flag: "notes it" };
const OUTCOME: Record<string, string> = { pass: "Passed", flagged: "Flagged", redacted: "Hidden", blocked: "Stopped", error: "Could not check" };

export function OrgSafety() {
  const decisions = usePermission("audit.read"); // which runs a guard stopped: the API gives it to who reads the audit log
  return (
    <>
      <OrgGuards />
      <GuardConnections />
      {decisions && <GuardDecisions />}
    </>
  );
}

function OrgGuards() {
  const qc = useQueryClient();
  const admin = useCanOrg("admin");
  const list = useQuery({ queryKey: GUARDS, queryFn: () => apiFetch<OrgGuardOut[]>("/org/guards") });
  const options = useOptions();
  const [draft, setDraft] = useState<GuardDraft | null>(null);
  const [editing, setEditing] = useState<OrgGuardOut | null>(null);
  const [trying, setTrying] = useState<OrgGuardOut | null>(null);
  const refresh = () => void qc.invalidateQueries({ queryKey: GUARDS });
  const save = useMutation({
    mutationFn: (d: GuardDraft) => editing
      ? apiFetch<OrgGuardOut>(`/org/guards/${editing.id}`, { method: "PUT", json: guardBody(d) })
      : apiFetch<OrgGuardOut>("/org/guards", { method: "POST", json: guardBody(d) }),
    onSuccess: (g) => { toast(editing ? `Saved ${g.name}` : `Added ${g.name}`); setDraft(null); setEditing(null); refresh(); },
  });
  const remove = useMutation({
    mutationFn: (g: OrgGuardOut) => apiFetch(`/org/guards/${g.id}`, { method: "DELETE" }),
    onSuccess: (_, g) => { toast(`Deleted ${g.name}`); refresh(); },
  });
  const clear = () => { save.reset(); remove.reset(); };
  const edit = (g: OrgGuardOut | null) => { setEditing(g); setDraft(g ? guardDraft(g) : { ...NEW_GUARD }); clear(); };
  const last = latest(save, remove);
  const stageLabel = (s: string) => options.data?.stages.find((x) => x.value === s)?.label ?? s;
  return (
    <section className="settings-card" aria-label="guards">
      <h2>Guards</h2>
      <p className="muted small">
        Safety checks on every run they cover, whatever the workflow says: on what people send in, what the AI sends out
        (its answers, and what steps e-mail, post or send to web services), what tools give an agent, what steps
        bring in from apps, web services and other agents, and what knowledge searches find. A guard that stops a run names itself; it never shows the text it checked.
      </p>
      <QueryStatus q={list} what="the organisation's guards" />
      {list.data && list.data.length === 0 && <p className="empty-state">No guards yet: runs are checked only by the safety blocks in their workflows.</p>}
      {list.data && list.data.length > 0 && (
        <table className="table">
          <thead><tr><th>Name</th><th>Checks</th><th>With</th><th>Where</th><th aria-label="actions" /></tr></thead>
          <tbody>
            {list.data.map((g) => (
              <tr key={g.id} className={g.enabled ? "" : "muted"}>
                <td>{g.name}{!g.enabled && <span className="muted small"> (off)</span>}</td>
                <td>{stageLabel(g.stage)}, {ACTION_DONE[g.action] ?? g.action}</td>
                <td>{g.provider_label}{g.connection_name ? <span className="muted small"> · {g.connection_name}</span> : null}
                  {g.fail_open && <span className="muted small"> · lets text through when it cannot check</span>}</td>
                <td>{where(g)}</td>
                <td className="actions">{admin && (
                  <span className="row gap">
                    <button type="button" className="link small" aria-label={`try ${g.name}`} onClick={() => setTrying(trying?.id === g.id ? null : g)}>Try</button>
                    <button type="button" className="link small" aria-label={`edit ${g.name}`} onClick={() => edit(g)}>Edit</button>
                    <button type="button" className="link small" aria-label={`delete ${g.name}`} disabled={remove.isPending}
                      onClick={async () => {
                        if (await confirmDialog({ title: `Delete the guard ${g.name}?`, body: "Runs are no longer checked by it. Its past decisions stay listed.", confirm: "Delete", danger: true })) remove.mutate(g);
                      }}>Delete</button>
                  </span>
                )}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {trying && <TryGuard key={trying.id} guard={trying} />}
      {last === remove && remove.error && <p className="error-text small" role="alert">Could not delete the guard: {(remove.error as Error).message}</p>}
      {!admin && <p className="muted small">Your role can see the guards; an admin can add, change or delete them.</p>}
      {admin && !draft && <button type="button" className="primary" onClick={() => edit(null)}>Add a guard</button>}
      {admin && draft && options.data && (
        <GuardForm draft={draft} setDraft={setDraft} options={options.data} editing={Boolean(editing)} pending={save.isPending}
          onSave={() => save.mutate(draft)} onCancel={() => { setDraft(null); setEditing(null); clear(); }} />
      )}
      {last === save && save.error && <p className="error-text small" role="alert">Could not save the guard: {(save.error as Error).message}</p>}
    </section>
  );
}

function toggle(list: string[], value: string, on: boolean): string[] {
  return on ? [...list.filter((v) => v !== value), value] : list.filter((v) => v !== value);
}

function Checks({ label, choices, chosen, onChange }: {
  label: string; choices: { value: string; label: string }[]; chosen: string[]; onChange: (v: string[]) => void;
}) {
  return (
    <fieldset className="stack">
      <legend>{label}</legend>
      <div className="row gap wrap">
        {choices.map((c) => (
          <label key={c.value} className="row gap small">
            <input type="checkbox" aria-label={c.label} checked={chosen.includes(c.value)}
              onChange={(e) => onChange(toggle(chosen, c.value, e.target.checked))} />
            {c.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function GuardForm({ draft, setDraft, options, editing, pending, onSave, onCancel }: {
  draft: GuardDraft; setDraft: (d: GuardDraft) => void; options: GuardOptionsOut; editing: boolean; pending: boolean;
  onSave: () => void; onCancel: () => void;
}) {
  const set = (part: Partial<GuardDraft>) => setDraft({ ...draft, ...part });
  const connections = useGuardConnections();
  const settings = useQuery({ queryKey: ["org-settings"], queryFn: () => apiFetch<OrgSettingsOut>("/org/settings") });
  const projects = useQuery({ queryKey: ["projects", "all"], queryFn: () => apiFetch<{ id: string; name: string }[]>("/projects") });
  const external = EXTERNAL.includes(draft.provider as External);
  const usable = (connections.data ?? []).filter((c) => c.provider === draft.provider);
  const canRedact = options.can_redact.includes(draft.provider);
  const envs = [options.draft, ...(settings.data?.offered_environments ?? [])];
  const pickProvider = (provider: Provider) => set({
    provider, connection_id: "", action: draft.action === "redact" && !options.can_redact.includes(provider) ? "block" : draft.action,
  });
  return (
    <form className="stack gap" aria-label="guard" onSubmit={(e) => { e.preventDefault(); onSave(); }}>
      <div className="row gap wrap">
        <label className="stack"><span>Name</span>
          <input aria-label="Name" value={draft.name} maxLength={100} placeholder="No customer data in answers" onChange={(e) => set({ name: e.target.value })} />
        </label>
        <label className="stack"><span>Checks</span>
          <select aria-label="Checks" value={draft.stage} onChange={(e) => set({ stage: e.target.value as Stage })}>
            {options.stages.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
        </label>
        <label className="stack"><span>With</span>
          <select aria-label="With" value={draft.provider} onChange={(e) => pickProvider(e.target.value as Provider)}>
            {options.providers.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
          </select>
        </label>
        {external && (
          <label className="stack"><span>Connection</span>
            <select aria-label="Connection" value={draft.connection_id} onChange={(e) => set({ connection_id: e.target.value })}>
              <option value="">— choose —</option>
              {usable.map((c) => <option key={c.id} value={c.id}>{c.name}{c.needs ? ` (${c.needs})` : ""}</option>)}
            </select>
          </label>
        )}
      </div>
      {external && connections.data && usable.length === 0 && (
        <p className="muted small">No connection to this service yet: add one under Guard connections below.</p>
      )}
      {draft.provider === "pii" && (
        <>
          <Checks label="What to look for" choices={options.pii_types} chosen={draft.types} onChange={(types) => set({ types })} />
          {!draft.types.length && <p className="muted small">None ticked: the usual six ({options.pii_defaults.join(", ")}).</p>}
          {draft.action === "redact" && (
            <label className="stack"><span>How to hide it</span>
              <select aria-label="How to hide it" value={draft.strategy} onChange={(e) => set({ strategy: e.target.value })}>
                <option value="redact">Replace with its kind, e.g. [REDACTED_EMAIL]</option>
                <option value="mask">Mask all but the end</option>
                <option value="hash">Replace with a short fingerprint</option>
              </select>
            </label>
          )}
        </>
      )}
      {draft.provider === "moderation" && (
        <Checks label="What to look for (none ticked: all)" choices={options.moderation_categories} chosen={draft.categories}
          onChange={(categories) => set({ categories })} />
      )}
      {(draft.provider === "injection" || draft.provider === "moderation") && (
        <label className="stack"><span>How sure before it acts</span>
          <select aria-label="How sure" value={draft.threshold} onChange={(e) => set({ threshold: e.target.value })}>
            <option value="">Usual (0.5)</option>
            <option value="0.3">Cautious: acts on weaker signs (0.3)</option>
            <option value="0.7">Relaxed: acts only when quite sure (0.7)</option>
          </select>
        </label>
      )}
      <fieldset className="stack">
        <legend>When it finds something</legend>
        <div className="radio-list" role="radiogroup" aria-label="When it finds something">
          {options.actions.map((a) => (
            <label key={a.value} className="row gap">
              <input type="radio" name="guard-action" value={a.value} checked={draft.action === a.value}
                disabled={a.value === "redact" && !canRedact} onChange={() => set({ action: a.value as Action })} />
              {a.label}{a.value === "redact" && !canRedact ? " (this check cannot hide what it finds)" : ""}
            </label>
          ))}
        </div>
      </fieldset>
      <Checks label="Where it applies (none ticked: everywhere)" chosen={draft.environments}
        choices={envs.map((e) => ({ value: e, label: e === options.draft ? "Draft runs (the editor)" : e }))}
        onChange={(environments) => set({ environments })} />
      {projects.data && projects.data.length > 1 && (
        <Checks label="Projects (none ticked: all)" chosen={draft.projects} choices={projects.data.map((p) => ({ value: p.id, label: p.name }))}
          onChange={(projects) => set({ projects })} />
      )}
      {external && (
        <label className="row gap small">
          <input type="checkbox" checked={draft.fail_open} onChange={(e) => set({ fail_open: e.target.checked })} />
          Let the text through when the service cannot answer (otherwise it is stopped: safer)
        </label>
      )}
      <label className="row gap small">
        <input type="checkbox" checked={draft.enabled} onChange={(e) => set({ enabled: e.target.checked })} />
        On
      </label>
      <div className="row gap">
        <button type="submit" className="primary" disabled={!draft.name.trim() || (external && !draft.connection_id) || pending}>
          {editing ? "Save" : "Add guard"}
        </button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function TryGuard({ guard }: { guard: OrgGuardOut }) {
  const [text, setText] = useState("");
  const run = useMutation({ mutationFn: () => apiFetch<GuardTryOut>(`/org/guards/${guard.id}/try`, { method: "POST", json: { text } }) });
  const r = run.data;
  return (
    <form className="stack gap" aria-label={`try ${guard.name}`} onSubmit={(e) => { e.preventDefault(); run.mutate(); }}>
      <label className="stack"><span>A sample text for {guard.name} (not kept)</span>
        <textarea aria-label="sample text" rows={3} value={text} maxLength={20000} onChange={(e) => setText(e.target.value)} />
      </label>
      <div className="row gap"><button type="submit" disabled={!text.trim() || run.isPending}>Check it</button></div>
      {r && (
        <div className="small" role="status">
          <strong>{OUTCOME[r.outcome] ?? r.outcome}</strong>{r.categories.length ? `: ${r.categories.join(", ")}` : ""}
          {r.reasons.length > 0 && <span className="muted"> ({r.reasons.join("; ")})</span>}
          {r.outcome === "redacted" && <pre className="code-block">{r.text}</pre>}
        </div>
      )}
      {run.error && <p className="error-text small" role="alert">{(run.error as Error).message}</p>}
    </form>
  );
}

// ------------------------------------------------------------------------------------------- connections ---
/** A guard connection as the form edits it: every setting as text. */
export interface ConnectionDraft {
  name: string; provider: External; endpoint: string; url: string; region: string; guardrail_id: string; guardrail_version: string;
  language: string; entities: string[]; score_threshold: string; strategy: string; check: string; severity: string;
  categories: string[]; privateNetwork: boolean; timeout: string; bedrockAuth: "keys" | "api_key";
  token: string; key: string; access_key_id: string; secret_access_key: string; session_token: string; api_key: string;
}

export const NEW_CONNECTION: ConnectionDraft = {
  name: "", provider: "presidio", endpoint: "", url: "", region: "us-east-1", guardrail_id: "", guardrail_version: "DRAFT",
  language: "en", entities: [], score_threshold: "", strategy: "redact", check: "harm", severity: "2", categories: [],
  privateNetwork: false, timeout: "", bedrockAuth: "keys", token: "", key: "", access_key_id: "", secret_access_key: "",
  session_token: "", api_key: "",
};

const PROVIDER_LABEL: Record<External, string> = {
  presidio: "Microsoft Presidio", bedrock: "Amazon Bedrock Guardrails", azure: "Azure AI Content Safety", webhook: "Your own checking service (webhook)",
};
const HOW: Record<External, string> = {
  presidio: "The address of a Presidio analyzer your organisation runs (e.g. https://presidio.example.com). It finds personal data; hiding it happens here.",
  bedrock: "A guardrail made in the AWS console (Amazon Bedrock › Guardrails): its id and version, and keys of a user allowed bedrock:ApplyGuardrail.",
  azure: "An Azure AI Content Safety resource: its endpoint (https://<name>.cognitiveservices.azure.com) and one of its keys.",
  webhook: "Any address that takes {text, stage} by POST and answers {flagged, categories, reasons, text}.",
};

/** The draft as the API takes it: only its provider's settings, and only the secrets typed. */
export function connectionBody(d: ConnectionDraft) {
  const config: Record<string, unknown> = {};
  const put = (k: string, v: unknown) => { if (v !== "" && v !== undefined && !(Array.isArray(v) && !v.length)) config[k] = v; };
  const secret: Record<string, string> = {};
  const keep = (k: keyof ConnectionDraft, as: string) => { const v = String(d[k]).trim(); if (v) secret[as] = v; };
  if (d.provider === "presidio") {
    put("endpoint", d.endpoint.trim()); put("language", d.language.trim()); put("entities", d.entities);
    put("score_threshold", d.score_threshold === "" ? undefined : Number(d.score_threshold));
    put("strategy", d.strategy === "redact" ? undefined : d.strategy); keep("token", "token");
  } else if (d.provider === "bedrock") {
    put("region", d.region.trim()); put("guardrail_id", d.guardrail_id.trim()); put("guardrail_version", d.guardrail_version.trim());
    if (d.bedrockAuth === "api_key") keep("api_key", "api_key");
    else { keep("access_key_id", "access_key_id"); keep("secret_access_key", "secret_access_key"); keep("session_token", "session_token"); }
  } else if (d.provider === "azure") {
    put("endpoint", d.endpoint.trim()); put("check", d.check); put("severity", Number(d.severity));
    if (d.check === "harm") put("categories", d.categories);
    keep("key", "key");
  } else {
    put("url", d.url.trim()); keep("token", "token");
  }
  if (d.privateNetwork && (d.provider === "presidio" || d.provider === "webhook")) config.allow_private_network = true;
  put("timeout_s", d.timeout === "" ? undefined : Number(d.timeout));
  return { name: d.name.trim(), provider: d.provider, config, secret };
}

export function connectionDraft(c: GuardConnectionOut): ConnectionDraft {
  const s = (k: string, fallback = "") => (c.config[k] == null ? fallback : String(c.config[k]));
  const list = (k: string) => (Array.isArray(c.config[k]) ? (c.config[k] as string[]) : []);
  return {
    ...NEW_CONNECTION, name: c.name, provider: c.provider as External, endpoint: s("endpoint"), url: s("url"), region: s("region", "us-east-1"),
    guardrail_id: s("guardrail_id"), guardrail_version: s("guardrail_version", "DRAFT"), language: s("language", "en"), entities: list("entities"),
    score_threshold: s("score_threshold"), strategy: s("strategy", "redact"), check: s("check", "harm"), severity: s("severity", "2"),
    categories: list("categories"), privateNetwork: c.config.allow_private_network === true, timeout: s("timeout_s"),
    bedrockAuth: c.secrets_set.includes("api_key") ? "api_key" : "keys",
  };
}

const STATUS: Record<string, string> = { ok: "Tested: works", failed: "Last test failed", untested: "Not tested yet" };

function GuardConnections() {
  const qc = useQueryClient();
  const admin = useCanOrg("admin");
  const list = useGuardConnections();
  const [draft, setDraft] = useState<ConnectionDraft | null>(null);
  const [editing, setEditing] = useState<GuardConnectionOut | null>(null);
  const refresh = () => { void qc.invalidateQueries({ queryKey: GUARD_CONNECTIONS }); void qc.invalidateQueries({ queryKey: GUARDS }); };
  const save = useMutation({
    mutationFn: (d: ConnectionDraft) => {
      const body = connectionBody(d);
      return editing
        ? apiFetch<GuardConnectionOut>(`/org/guard-connections/${editing.id}`, { method: "PATCH", json: { name: body.name, config: body.config, ...(Object.keys(body.secret).length ? { secret: body.secret } : {}) } })
        : apiFetch<GuardConnectionOut>("/org/guard-connections", { method: "POST", json: body });
    },
    onSuccess: (c) => { toast(editing ? `Saved ${c.name}` : `Added ${c.name}`); setDraft(null); setEditing(null); refresh(); },
  });
  const test = useMutation({
    mutationFn: (c: GuardConnectionOut) => apiFetch<GuardTestOut>(`/org/guard-connections/${c.id}/test`, { method: "POST" }),
    onSuccess: (r, c) => { toast(r.ok ? `${c.name} works (${r.latency_ms} ms)` : `${c.name}: ${r.error}`); refresh(); },
  });
  const remove = useMutation({
    mutationFn: (c: GuardConnectionOut) => apiFetch(`/org/guard-connections/${c.id}`, { method: "DELETE" }),
    onSuccess: (_, c) => { toast(`Deleted ${c.name}`); refresh(); },
  });
  const clear = () => { save.reset(); test.reset(); remove.reset(); };
  const edit = (c: GuardConnectionOut | null) => { setEditing(c); setDraft(c ? connectionDraft(c) : { ...NEW_CONNECTION }); clear(); };
  const last = latest(save, test, remove);
  return (
    <section className="settings-card" aria-label="guard connections">
      <h2>Guard connections</h2>
      <p className="muted small">
        Outside services that check text: Microsoft Presidio, Amazon Bedrock Guardrails, Azure AI Content Safety, or your
        own. Guards and External safety check blocks use them by name. Keys are stored encrypted and never shown again.
      </p>
      <QueryStatus q={list} what="the guard connections" />
      {list.data && list.data.length === 0 && <p className="empty-state">No guard connections: the built-in checks need none.</p>}
      {list.data && list.data.length > 0 && (
        <table className="table">
          <thead><tr><th>Name</th><th>Service</th><th>Status</th><th>Used by</th><th aria-label="actions" /></tr></thead>
          <tbody>
            {list.data.map((c) => (
              <tr key={c.id}>
                <td>{c.name}</td>
                <td>{c.provider_label}</td>
                <td className={c.needs || c.status === "failed" ? "error-text" : c.status === "ok" ? "" : "muted"}>
                  {c.needs ?? STATUS[c.status] ?? c.status}{c.status === "failed" && c.status_detail ? `: ${c.status_detail}` : ""}
                </td>
                <td>{c.used_by.length ? c.used_by.join(", ") : <span className="muted">—</span>}</td>
                <td className="actions">{admin && (
                  <span className="row gap">
                    <button type="button" className="link small" aria-label={`test ${c.name}`} disabled={test.isPending} onClick={() => test.mutate(c)}>Test</button>
                    <button type="button" className="link small" aria-label={`edit ${c.name}`} onClick={() => edit(c)}>Edit</button>
                    <button type="button" className="link small" aria-label={`delete ${c.name}`} disabled={remove.isPending || c.used_by.length > 0}
                      title={c.used_by.length ? "A guard uses it" : undefined}
                      onClick={async () => {
                        if (await confirmDialog({ title: `Delete the connection ${c.name}?`, body: "External safety check blocks that name it will stop their runs until another has its name.", confirm: "Delete", danger: true })) remove.mutate(c);
                      }}>Delete</button>
                  </span>
                )}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {last === remove && remove.error && <p className="error-text small" role="alert">Could not delete the connection: {(remove.error as Error).message}</p>}
      {last === test && test.error && <p className="error-text small" role="alert">Could not test the connection: {(test.error as Error).message}</p>}
      {admin && !draft && <button type="button" onClick={() => edit(null)}>Add a guard connection</button>}
      {admin && draft && (
        <ConnectionForm draft={draft} setDraft={setDraft} editing={editing} pending={save.isPending}
          onSave={() => save.mutate(draft)} onCancel={() => { setDraft(null); setEditing(null); clear(); }} />
      )}
      {last === save && save.error && <p className="error-text small" role="alert">Could not save the connection: {(save.error as Error).message}</p>}
    </section>
  );
}

function ConnectionForm({ draft, setDraft, editing, pending, onSave, onCancel }: {
  draft: ConnectionDraft; setDraft: (d: ConnectionDraft) => void; editing: GuardConnectionOut | null; pending: boolean;
  onSave: () => void; onCancel: () => void;
}) {
  const options = useOptions();
  const set = (part: Partial<ConnectionDraft>) => setDraft({ ...draft, ...part });
  const text = (k: keyof ConnectionDraft, label: string, placeholder = "") => (
    <label className="stack"><span>{label}</span>
      <input aria-label={label} value={String(draft[k])} placeholder={placeholder} autoComplete="off" onChange={(e) => set({ [k]: e.target.value })} />
    </label>
  );
  const secret = (k: keyof ConnectionDraft, as: string, label: string) => {
    const kept = Boolean(editing?.secrets_set.includes(as));
    const shown = kept ? `${label} (leave empty to keep it)` : label;
    return (
      <label className="stack"><span>{shown}</span>
        <input type="password" aria-label={label} value={String(draft[k])} autoComplete="off" onChange={(e) => set({ [k]: e.target.value })} />
      </label>
    );
  };
  const p = draft.provider;
  return (
    <form className="stack gap" aria-label="guard connection" onSubmit={(e) => { e.preventDefault(); onSave(); }}>
      <div className="row gap wrap">
        {text("name", "Name", "Presidio")}
        <label className="stack"><span>Service</span>
          <select aria-label="Service" value={p} disabled={Boolean(editing)} onChange={(e) => set({ provider: e.target.value as External })}>
            {EXTERNAL.map((k) => <option key={k} value={k}>{PROVIDER_LABEL[k]}</option>)}
          </select>
        </label>
      </div>
      <p className="muted small">{HOW[p]}</p>
      {p === "presidio" && (
        <>
          <div className="row gap wrap">
            {text("endpoint", "Address", "https://presidio.example.com")}
            <label className="stack"><span>Language</span>
              <select aria-label="Language" value={draft.language} onChange={(e) => set({ language: e.target.value })}>
                {["en", "de", "es", "fr", "it", "nl", "pt"].map((l) => <option key={l} value={l}>{l}</option>)}
              </select>
            </label>
            <label className="stack"><span>How to hide it</span>
              <select aria-label="How to hide it" value={draft.strategy} onChange={(e) => set({ strategy: e.target.value })}>
                <option value="redact">Replace with its kind</option><option value="mask">Mask all but the end</option><option value="hash">A short fingerprint</option>
              </select>
            </label>
            <label className="stack"><span>How sure</span>
              <select aria-label="How sure" value={draft.score_threshold} onChange={(e) => set({ score_threshold: e.target.value })}>
                <option value="">Usual (0.5)</option><option value="0.3">Cautious (0.3)</option><option value="0.8">Only when quite sure (0.8)</option>
              </select>
            </label>
          </div>
          {options.data && (
            <Checks label="What to look for (none ticked: all Presidio finds)" chosen={draft.entities}
              choices={options.data.presidio_entities.map((e) => ({ value: e, label: e }))} onChange={(entities) => set({ entities })} />
          )}
          {secret("token", "token", "Token (optional)")}
        </>
      )}
      {p === "bedrock" && (
        <>
          <div className="row gap wrap">
            {text("region", "Region", "us-east-1")}
            {text("guardrail_id", "Guardrail id", "abc123def456")}
            {text("guardrail_version", "Version", "DRAFT")}
          </div>
          <div className="radio-list" role="radiogroup" aria-label="Sign in with">
            <label className="row gap"><input type="radio" name="bedrock-auth" checked={draft.bedrockAuth === "keys"} onChange={() => set({ bedrockAuth: "keys" })} /> Access keys</label>
            <label className="row gap"><input type="radio" name="bedrock-auth" checked={draft.bedrockAuth === "api_key"} onChange={() => set({ bedrockAuth: "api_key" })} /> A Bedrock API key</label>
          </div>
          {draft.bedrockAuth === "keys" ? (
            <div className="row gap wrap">
              {secret("access_key_id", "access_key_id", "Access key id")}
              {secret("secret_access_key", "secret_access_key", "Secret access key")}
              {secret("session_token", "session_token", "Session token (optional)")}
            </div>
          ) : secret("api_key", "api_key", "API key")}
        </>
      )}
      {p === "azure" && (
        <>
          <div className="row gap wrap">
            {text("endpoint", "Endpoint", "https://<name>.cognitiveservices.azure.com")}
            <label className="stack"><span>Check for</span>
              <select aria-label="Check for" value={draft.check} onChange={(e) => set({ check: e.target.value })}>
                <option value="harm">Harmful content</option><option value="prompt_shield">Prompt attacks (Prompt Shields)</option>
              </select>
            </label>
            {draft.check === "harm" && (
              <label className="stack"><span>Stop from severity</span>
                <select aria-label="Stop from severity" value={draft.severity} onChange={(e) => set({ severity: e.target.value })}>
                  <option value="2">Low (2)</option><option value="4">Medium (4)</option><option value="6">High (6)</option>
                </select>
              </label>
            )}
          </div>
          {draft.check === "harm" && options.data && (
            <Checks label="Categories (none ticked: all)" chosen={draft.categories}
              choices={options.data.azure_categories.map((c) => ({ value: c, label: c }))} onChange={(categories) => set({ categories })} />
          )}
          {secret("key", "key", "Key")}
        </>
      )}
      {p === "webhook" && (
        <>
          {text("url", "Address", "https://checks.example.com/guard")}
          {secret("token", "token", "Token (optional)")}
        </>
      )}
      <div className="row gap wrap">
        <label className="stack"><span>Wait at most</span>
          <select aria-label="Wait at most" value={draft.timeout} onChange={(e) => set({ timeout: e.target.value })}>
            <option value="">5 seconds</option><option value="2">2 seconds</option><option value="10">10 seconds</option><option value="30">30 seconds</option>
          </select>
        </label>
      </div>
      {(p === "presidio" || p === "webhook") && (
        <label className="row gap small">
          <input type="checkbox" checked={draft.privateNetwork} onChange={(e) => set({ privateNetwork: e.target.checked })} />
          May reach the company network (a private address; never in the hosted edition)
        </label>
      )}
      <div className="row gap">
        <button type="submit" className="primary" disabled={!draft.name.trim() || pending}>{editing ? "Save" : "Add connection"}</button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

// --------------------------------------------------------------------------------------------- decisions ---
function GuardDecisions() {
  const [outcome, setOutcome] = useState("");
  const q = useQuery({
    queryKey: [...EVENTS, outcome],
    queryFn: () => apiFetch<GuardEventsOut>(`/org/guards/events?days=7&limit=50${outcome ? `&outcome=${outcome}` : ""}`),
  });
  const totals = new Map<string, Record<string, number>>();
  for (const c of q.data?.counts ?? []) {
    const row = totals.get(c.guard) ?? {};
    row[c.outcome] = (row[c.outcome] ?? 0) + c.count;
    totals.set(c.guard, row);
  }
  return (
    <section className="settings-card" aria-label="guard decisions">
      <h2>What the guards decided</h2>
      <p className="muted small">The last seven days, by guard and safety block. The texts they checked are never kept.</p>
      <QueryStatus q={q} what="the guards' decisions" />
      {q.data && totals.size === 0 && <p className="empty-state">Nothing checked in the last seven days.</p>}
      {totals.size > 0 && (
        <table className="table" aria-label="decision counts">
          <thead><tr><th>Guard</th>{Object.keys(OUTCOME).map((o) => <th key={o}>{OUTCOME[o]}</th>)}</tr></thead>
          <tbody>
            {[...totals.entries()].map(([guard, row]) => (
              <tr key={guard}><td>{guard}</td>{Object.keys(OUTCOME).map((o) => <td key={o} data-testid={`count-${guard}-${o}`}>{row[o] ?? 0}</td>)}</tr>
            ))}
          </tbody>
        </table>
      )}
      {(outcome || (q.data && q.data.events.length > 0)) && (
        <>
          <h3>Latest</h3>
          <label className="row gap small">Show
            <select aria-label="Show" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
              <option value="">every decision</option>
              {Object.entries(OUTCOME).map(([k, v]) => <option key={k} value={k}>{v.toLowerCase()}</option>)}
            </select>
          </label>
          {q.data?.events.length === 0 && <p className="muted small">None of these in the last seven days.</p>}
          {q.data && q.data.events.length > 0 && <table className="table" aria-label="latest decisions">
            <thead><tr><th>When</th><th>Guard</th><th>Checked</th><th>Outcome</th><th>Found</th><th>Run</th></tr></thead>
            <tbody>
              {q.data.events.map((e) => (
                <tr key={e.id}>
                  <td>{new Date(e.at).toLocaleString()}</td>
                  <td>{e.guard}{e.source === "block" && <span className="muted small"> (block)</span>}</td>
                  <td>{e.stage}</td>
                  <td className={e.outcome === "blocked" || e.outcome === "error" ? "error-text" : ""}>{OUTCOME[e.outcome] ?? e.outcome}</td>
                  <td>{e.categories.join(", ") || <span className="muted">—</span>}</td>
                  <td>{e.run_id ? <code className="small">{e.run_id}</code> : <span className="muted">refused</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>}
        </>
      )}
    </section>
  );
}
