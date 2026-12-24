/** Settings › Organisation › Models (AIQ-06a): the organisation's model registry. Every model the organisation can
 * use, with its price, retirement day, replacement, region and whether the provider keeps prompts; models of its own;
 * which are approved or blocked (the same list Settings › Policies shows as text); and how a model without a price is
 * counted. Everyone reads it; admins change it. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { OrgModelOut, OrgModelsOut } from "../api/generated";
import { useCanOrg } from "../api/session";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";

export const ORG_MODELS = ["org-models"] as const;
type Unpriced = "ignore" | "price" | "refuse";

/** A model's entry as the form edits it: text fields, "" for "as the catalogue has it". */
export interface ModelDraft {
  model_id: string; label: string; price_in: string; price_out: string; cache_read: string; cache_write: string;
  context_window: string; retires: string; replacement: string; region: string; zero_retention: Said; notes: string;
  vision: Said; tools: Said; reasoning: Said;
}

/** A yes/no the entry may leave unsaid ("": the catalogue's, or unknown). */
type Said = "" | "yes" | "no";
const said = (v: boolean | null | undefined): Said => (v == null ? "" : v ? "yes" : "no");
const unsaid = (v: Said) => (v === "" ? null : v === "yes");

export const NEW_MODEL: ModelDraft = {
  model_id: "", label: "", price_in: "", price_out: "", cache_read: "", cache_write: "", context_window: "", retires: "",
  replacement: "", region: "", zero_retention: "", notes: "", vision: "", tools: "", reasoning: "",
};

const num = (s: string) => (s.trim() === "" ? null : Number(s));
const text = (s: string) => s.trim() || null;

/** The draft as `PUT /org/models` takes it: the whole entry, null for what the catalogue says. */
export function modelBody(d: ModelDraft) {
  return {
    model_id: d.model_id.trim().toLowerCase(), label: text(d.label), price_in_per_mtok: num(d.price_in),
    price_out_per_mtok: num(d.price_out), price_cache_read_per_mtok: num(d.cache_read),
    price_cache_write_per_mtok: num(d.cache_write), context_window: num(d.context_window), retires: text(d.retires),
    replacement: text(d.replacement), region: text(d.region), zero_retention: unsaid(d.zero_retention),
    vision: unsaid(d.vision), tools: unsaid(d.tools), reasoning: unsaid(d.reasoning), notes: d.notes.trim(),
  };
}

/** A listed model as the form starts from: the organisation's own values only (the catalogue's show as placeholders). */
export function modelDraft(m: OrgModelOut): ModelDraft {
  const own = m.own;
  const s = (v: unknown) => (v != null ? String(v) : "");
  if (!own) return { ...NEW_MODEL, model_id: m.id };
  return {
    model_id: m.id, label: s(own.label), price_in: s(own.price_in_per_mtok), price_out: s(own.price_out_per_mtok),
    cache_read: s(own.price_cache_read_per_mtok), cache_write: s(own.price_cache_write_per_mtok),
    context_window: s(own.context_window), retires: s(own.retires), replacement: s(own.replacement), region: s(own.region),
    zero_retention: said(own.zero_retention), notes: own.notes ?? "", vision: said(own.vision), tools: said(own.tools),
    reasoning: said(own.reasoning),
  };
}

const usd = (v: number | null | undefined) => (v == null ? "—" : `$${v < 1 ? v.toPrecision(2) : v.toFixed(2)}`);

export function status(m: OrgModelOut): string {
  if (m.blocked) return "Blocked";
  return m.approved ? "Approved" : "Not approved";
}

export function OrgModels() {
  const qc = useQueryClient();
  const admin = useCanOrg("admin");
  const q = useQuery({ queryKey: ORG_MODELS, queryFn: () => apiFetch<OrgModelsOut>("/org/models") });
  const [filter, setFilter] = useState("");
  const [draft, setDraft] = useState<ModelDraft | null>(null);
  const [editing, setEditing] = useState<OrgModelOut | null>(null);
  const refresh = () => void qc.invalidateQueries({ queryKey: ORG_MODELS });
  const page = (out: OrgModelsOut) => { qc.setQueryData(ORG_MODELS, out); void qc.invalidateQueries({ queryKey: ["run-policy"] }); };
  const save = useMutation({
    mutationFn: (d: ModelDraft) => apiFetch<OrgModelOut>("/org/models", { method: "PUT", json: modelBody(d) }),
    onSuccess: (m) => { toast(`Saved ${m.label}`); setDraft(null); setEditing(null); refresh(); },
  });
  const remove = useMutation({
    mutationFn: (m: OrgModelOut) => apiFetch(`/org/models/${m.entry_id}`, { method: "DELETE" }),
    onSuccess: (_, m) => { toast(m.custom ? `Removed ${m.label}` : `${m.label} is as the catalogue has it again`); setDraft(null); setEditing(null); refresh(); },
  });
  const approval = useMutation({
    mutationFn: (body: { model_id: string; approved?: boolean; blocked?: boolean }) =>
      apiFetch<OrgModelsOut>("/org/models/approval", { method: "PUT", json: body }),
    onSuccess: page,
  });
  if (!q.data) return <section className="settings-card"><h2>Models</h2><QueryStatus q={q} what="the organisation's models" /></section>;
  const { approval: lists } = q.data;
  const needle = filter.trim().toLowerCase();
  const shown = q.data.models.filter((m) => !needle || m.id.includes(needle) || m.label.toLowerCase().includes(needle));
  const approve = async (m: OrgModelOut, on: boolean) => {
    if (on && !lists.listed && !(await confirmDialog({
      title: `Start an approved list with ${m.label}?`,
      body: "From then on, runs, the Copilot and AI judges may use only approved models. Approve the others you use too.",
      confirm: "Approve",
    }))) return;
    approval.mutate({ model_id: m.id, approved: on });
  };
  const edit = (m: OrgModelOut | null) => { setEditing(m); setDraft(m ? modelDraft(m) : { ...NEW_MODEL }); save.reset(); };
  return (
    <>
      <section className="settings-card" aria-label="the organisation's models">
        <h2>Models</h2>
        <p className="muted small">
          The models your organisation uses, as it knows them: its own prices (a USD budget and the spending caps count
          every call), the day it stops using a model and what to move to, where a model serves requests and whether the
          provider keeps prompts (policies can require either). Add your own models too: a fine-tune or a model on your own servers.
        </p>
        <p className="small" data-testid="approval-summary">
          {lists.listed
            ? <>Only approved models are allowed ({lists.models.length} {lists.models.length === 1 ? "entry" : "entries"}). </>
            : <>No approved list: every model is allowed. </>}
          {lists.blocked.length > 0 && <>{lists.blocked.length} blocked. </>}
          A run that uses another is {lists.mode === "block" ? "refused" : "noted and goes on"}.{" "}
          <Link to="/settings/policies">Edit the lists as text in Policies</Link>
        </p>
        <label className="stack"><span className="small">Find a model</span>
          <input type="search" aria-label="find a model" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="claude, gpt, ollama…" />
        </label>
        <table className="table">
          <thead><tr><th>Model</th><th>Per 1M tokens in / out</th><th>Retires</th><th>Region</th><th>Status</th><th aria-label="actions" /></tr></thead>
          <tbody>
            {shown.map((m) => (
              <tr key={m.id} className={m.blocked || m.retired ? "muted" : ""}>
                <td>{m.label}{m.custom && <span className="badge small"> your own</span>}<br /><code className="small">{m.id}</code></td>
                <td>{usd(m.price_in_per_mtok)} / {usd(m.price_out_per_mtok)}
                  {m.priced_by === "organisation" && <span className="muted small"> (yours)</span>}
                  {m.priced_by == null && <span className="muted small"> no price</span>}</td>
                <td>{m.retires ?? "—"}{m.replacement && <span className="muted small"> → {m.replacement}</span>}</td>
                <td>{m.region ?? "—"}{m.zero_retention && <span className="muted small"> · keeps no prompts</span>}</td>
                <td>{status(m)}{m.approved_by && m.approved_by !== m.id && <span className="muted small"> by {m.approved_by}</span>}</td>
                <td className="actions">{admin && (
                  <span className="row gap">
                    {!m.blocked && (!m.approved || !lists.listed) && (
                      <button type="button" className="link small" aria-label={`approve ${m.id}`} disabled={approval.isPending}
                        onClick={() => void approve(m, true)}>Approve</button>
                    )}
                    {lists.listed && m.approved_by === m.id && (
                      <button type="button" className="link small" aria-label={`unapprove ${m.id}`} disabled={approval.isPending}
                        onClick={() => void approve(m, false)}>Unapprove</button>
                    )}
                    <button type="button" className="link small" aria-label={`${m.blocked ? "unblock" : "block"} ${m.id}`} disabled={approval.isPending}
                      onClick={() => approval.mutate({ model_id: m.id, blocked: !m.blocked })}>{m.blocked ? "Unblock" : "Block"}</button>
                    <button type="button" className="link small" aria-label={`edit ${m.id}`} onClick={() => edit(m)}>Edit</button>
                  </span>
                )}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {shown.length === 0 && <p className="empty-state">No model matches “{filter}”.</p>}
        {approval.error && <p className="error-text small" role="alert">{(approval.error as Error).message}</p>}
        {!admin && <p className="muted small">Your role can see the models; an admin can approve, block, price and add them.</p>}
        {admin && !draft && <button type="button" className="primary" onClick={() => edit(null)}>Add a model of your own</button>}
        {admin && draft && (
          <ModelForm draft={draft} setDraft={setDraft} editing={editing} pending={save.isPending || remove.isPending}
            onSave={() => save.mutate(draft)} onCancel={() => { setDraft(null); setEditing(null); }}
            onRemove={editing?.entry_id ? async () => {
              const what = editing.custom ? `Remove ${editing.label}?` : `Forget what you set for ${editing.label}?`;
              if (await confirmDialog({ title: what, body: editing.custom ? "Workflows that use it are no longer priced or checked by it." : "Its catalogue price and dates apply again.", confirm: "Remove", danger: true })) remove.mutate(editing);
            } : undefined} />
        )}
        {(save.error || remove.error) && <p className="error-text small" role="alert">Could not save: {((save.error ?? remove.error) as Error).message}</p>}
      </section>
      <UnpricedSettings data={q.data} admin={admin} onSaved={page} />
    </>
  );
}

export function ModelForm({ draft, setDraft, editing, pending, onSave, onCancel, onRemove }: {
  draft: ModelDraft; setDraft: (d: ModelDraft) => void; editing: OrgModelOut | null; pending: boolean;
  onSave: () => void; onCancel: () => void; onRemove?: () => void;
}) {
  const set = (part: Partial<ModelDraft>) => setDraft({ ...draft, ...part });
  const was = (v: unknown) => (editing && v != null ? `catalogue: ${String(v)}` : "");
  const catalogue = editing && !editing.custom ? editing : null;
  return (
    <form className="stack gap" aria-label="model" onSubmit={(e) => { e.preventDefault(); onSave(); }}>
      <h3>{editing ? editing.label : "A model of your own"}</h3>
      {!editing && (
        <label className="stack"><span>Model</span>
          <input aria-label="model id" required value={draft.model_id} placeholder="ollama:acme-support or openai:ft:gpt-5-mini:acme"
            onChange={(e) => set({ model_id: e.target.value })} />
          <span className="muted small">provider:model, as an AI model block names it</span>
        </label>
      )}
      {(!editing || editing.custom) && (
        <label className="stack"><span>Name</span><input aria-label="label" value={draft.label} onChange={(e) => set({ label: e.target.value })} /></label>
      )}
      <div className="row gap wrap">
        <label className="stack"><span>Input, USD per 1M tokens</span>
          <input aria-label="input price" type="number" min="0" step="any" value={draft.price_in}
            placeholder={catalogue ? was(catalogue.price_in_per_mtok) : "0 for your own hardware"} onChange={(e) => set({ price_in: e.target.value })} /></label>
        <label className="stack"><span>Output, USD per 1M tokens</span>
          <input aria-label="output price" type="number" min="0" step="any" value={draft.price_out}
            placeholder={catalogue ? was(catalogue.price_out_per_mtok) : ""} onChange={(e) => set({ price_out: e.target.value })} /></label>
        <label className="stack"><span>Cached input read</span>
          <input aria-label="cache read price" type="number" min="0" step="any" value={draft.cache_read} onChange={(e) => set({ cache_read: e.target.value })} /></label>
        <label className="stack"><span>Cached input written</span>
          <input aria-label="cache write price" type="number" min="0" step="any" value={draft.cache_write} onChange={(e) => set({ cache_write: e.target.value })} /></label>
      </div>
      <div className="row gap wrap">
        <label className="stack"><span>Stop using it on</span>
          <input aria-label="retires" type="date" value={draft.retires} onChange={(e) => set({ retires: e.target.value })} /></label>
        <label className="stack"><span>Move to</span>
          <input aria-label="replacement" value={draft.replacement} placeholder="provider:model" onChange={(e) => set({ replacement: e.target.value })} /></label>
        <label className="stack"><span>Region</span>
          <input aria-label="region" value={draft.region} placeholder="eu, us-east-1…" onChange={(e) => set({ region: e.target.value })} /></label>
        <label className="stack"><span>Provider keeps prompts</span>
          <select aria-label="zero retention" value={draft.zero_retention} onChange={(e) => set({ zero_retention: e.target.value as Said })}>
            <option value="">Not said</option><option value="yes">No: zero retention</option><option value="no">Yes</option>
          </select></label>
        {(!editing || editing.custom) && (
          <>
            <label className="stack"><span>Context window (tokens)</span>
              <input aria-label="context window" type="number" min="1" value={draft.context_window} onChange={(e) => set({ context_window: e.target.value })} /></label>
            {(["vision", "tools", "reasoning"] as const).map((k) => (
              <label key={k} className="stack"><span>{{ vision: "Sees images", tools: "Calls tools", reasoning: "Reasons" }[k]}</span>
                <select aria-label={k} value={draft[k]} onChange={(e) => set({ [k]: e.target.value as Said })}>
                  <option value="">Not said</option><option value="yes">Yes</option><option value="no">No</option>
                </select></label>
            ))}
          </>
        )}
      </div>
      <label className="stack"><span>Notes</span><textarea aria-label="notes" rows={2} value={draft.notes} onChange={(e) => set({ notes: e.target.value })} /></label>
      <p className="muted small">Leave a field empty to keep the catalogue's value. Give both prices, or neither.</p>
      <div className="row gap">
        <button type="submit" className="primary" disabled={pending}>Save</button>
        <button type="button" onClick={onCancel}>Cancel</button>
        {onRemove && <button type="button" className="danger" disabled={pending} onClick={onRemove}>{editing?.custom ? "Remove the model" : "Forget what you set"}</button>}
      </div>
    </form>
  );
}

function UnpricedSettings({ data, admin, onSaved }: { data: OrgModelsOut; admin: boolean; onSaved: (o: OrgModelsOut) => void }) {
  const [mode, setMode] = useState<Unpriced>(data.settings.unpriced as Unpriced);
  const [price, setPrice] = useState<[string, string]>(
    data.settings.unpriced_price ? [String(data.settings.unpriced_price[0]), String(data.settings.unpriced_price[1])] : ["", ""],
  );
  const save = useMutation({
    mutationFn: () => apiFetch<OrgModelsOut>("/org/models/settings", {
      method: "PUT",
      json: { unpriced: mode, unpriced_price: price[0] !== "" && price[1] !== "" ? [Number(price[0]), Number(price[1])] : null },
    }),
    onSuccess: (out) => { onSaved(out); toast("Saved how models without a price are counted"); },
  });
  const unpriced = data.models.filter((m) => m.priced_by == null).length;
  return (
    <section className="settings-card" aria-label="models without a price">
      <h2>Models without a price</h2>
      <p className="muted small">
        {unpriced} of the listed models have no price, and local models never do until you give them one. A cost budget and
        the spending caps cannot see what their calls cost unless you choose otherwise here.
      </p>
      <form className="stack gap" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <select aria-label="a model without a price" value={mode} disabled={!admin} onChange={(e) => setMode(e.target.value as Unpriced)}>
          <option value="ignore">Count nothing for it (as before)</option>
          <option value="price">Charge it a price of its own</option>
          <option value="refuse">Refuse a run under a cost limit that may call it</option>
        </select>
        {mode === "price" && (
          <div className="row gap">
            <label className="stack"><span>Input, USD per 1M tokens</span>
              <input aria-label="fallback input price" type="number" min="0" step="any" required value={price[0]} disabled={!admin}
                onChange={(e) => setPrice([e.target.value, price[1]])} /></label>
            <label className="stack"><span>Output, USD per 1M tokens</span>
              <input aria-label="fallback output price" type="number" min="0" step="any" required value={price[1]} disabled={!admin}
                onChange={(e) => setPrice([price[0], e.target.value])} /></label>
          </div>
        )}
        {mode === "refuse" && <p className="muted small">Copilot answers and AI judges with such a model are refused too while a spending cap applies.</p>}
        {admin && <button type="submit" className="primary" disabled={save.isPending}>Save</button>}
        {save.error && <p className="error-text small" role="alert">{(save.error as Error).message}</p>}
      </form>
    </section>
  );
}
