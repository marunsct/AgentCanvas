/** Policies (FR-X-19): organisation rules over every workflow, written as CEL. The editor flags breaches and
 * publishing refuses them. Everyone can read them; admins add, switch off and delete. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type * as G from "../api/generated";
import { maturaMode } from "../api/auth";
import { canOrg, orgPortalUrl } from "../api/session";
import { latestError } from "../settings/latest";
import { QueryStatus } from "../ui/QueryStatus";
import { ApprovedLists } from "./ApprovedLists";
import { DraftTriggers } from "./DraftTriggers";
import { PolicyBlocking, useBlockingPreview } from "./PolicyBlocking";
import { rich } from "../i18n";
import { confirmDialog, toast } from "../ui/dialog";

/** The form: every field of a policy, filled in. */
type PolicyIn = Required<G.PolicyIn>;
type Scope = PolicyIn["scope"];

const EMPTY: PolicyIn = {
  name: "", description: "", scope: "node", match: "true", require: "", severity: "error", environments: [], enabled: true,
  runtime: "block",
};

const RUNTIME: Record<PolicyIn["runtime"], string> = {
  block: "refuses runs that break it", warn: "runs note it", off: "editor and publishing only",
};

// starting points for the two rules most organisations want first
const EXAMPLES: PolicyIn[] = [
  {
    ...EMPTY, name: "Writes need approval", description: "a person approves every external write",
    require: 'node.effects.all(e, e.effect != "external_write" || e.gated)',
  },
  {
    ...EMPTY, name: "Approved models in prod", scope: "resource", match: 'resource.type == "model.chat"',
    require: 'resource.config.model in ["anthropic:claude-sonnet-5-5"]', environments: ["prod"],
  },
];

/** Where the policy counts: the organisation's environments and the runs of a draft. A name the policy has and the
 * organisation does not (removed since) stays until it is unticked. */
function EnvironmentChecks({ offered, chosen, onChange }: { offered: string[]; chosen: string[]; onChange: (v: string[]) => void }) {
  const known = [...offered, "draft"];
  return (
    <fieldset className="stack">
      <legend>Environments (none ticked: always, also in the editor)</legend>
      <div className="row gap wrap">
        {[...new Set([...known, ...chosen])].map((e) => (
          <label key={e} className="row gap small fit">
            <input type="checkbox" checked={chosen.includes(e)}
              onChange={(ev) => onChange(ev.target.checked ? [...chosen, e] : chosen.filter((x) => x !== e))} />
            {e}{offered.length > 0 && !known.includes(e) && <span className="muted"> (not on the organisation's list)</span>}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function PoliciesPage() {
  const qc = useQueryClient();
  const policies = useQuery({ queryKey: ["policies"], queryFn: () => apiFetch<G.PolicyOut[]>("/org/policies") });
  const [draft, setDraft] = useState<PolicyIn>(EMPTY);
  const [editing, setEditing] = useState<string | null>(null); // the policy the form edits; null = a new one
  const settings = useQuery({ queryKey: ["org-settings"], queryFn: () => apiFetch<G.OrgSettingsOut>("/org/settings") });
  const done = () => void qc.invalidateQueries({ queryKey: ["policies"] });
  const create = useMutation({
    mutationFn: (body: PolicyIn) => apiFetch<G.PolicyOut>("/org/policies", { method: "POST", json: body }),
    onSuccess: () => { setDraft(EMPTY); done(); },
  });
  const update = useMutation({
    mutationFn: ({ id, ...body }: PolicyIn & { id: string }) => apiFetch<G.PolicyOut>(`/org/policies/${id}`, { method: "PUT", json: body }),
    onSuccess: (_, sent) => { if (sent.id === editing) { setEditing(null); setDraft(EMPTY); toast(`Saved ${sent.name}`); } done(); },
  });
  const remove = useMutation({
    mutationFn: (id: string) => apiFetch(`/org/policies/${id}`, { method: "DELETE" }),
    onSuccess: done,
  });
  const admin = canOrg("admin");
  const warns = (p: G.PolicyOut) => p.enabled && p.runtime === "warn";
  const preview = useBlockingPreview(admin && !!policies.data?.some((p) => warns(p) && p.severity === "error"));
  const error = latestError(create, update, remove);
  const edit = (patch: Partial<PolicyIn>) => setDraft((d) => ({ ...d, ...patch }));
  const portal = orgPortalUrl();
  return (
    <section className="settings-card policies">
      <h2>Policies</h2>
      <p className="muted small">Rules every workflow in this organisation is checked against in the editor, when it is published, and whenever a run starts (schedules, webhooks and deployments included).</p>
      {maturaMode() && (
        <p className="muted" data-testid="org-settings-in-matura">
          Sign-in, single sign-on, security and member settings of this organisation are in Matura
          {portal ? <>: <a href={portal} target="_blank" rel="noreferrer" data-testid="portal-link">open its settings</a></> : "."}
        </p>
      )}
      <p className="small muted">
        Each policy checks every step, resource or workflow its <b>match</b> picks and requires <b>require</b> to hold.
        Policies for named environments block publishing there and show as warnings in the editor.{" "}
        {rich("policies.draftEnvironment", { draft: <code>draft</code> })}{" "}
        Names: <code>node</code> (<code>type</code>, <code>config</code>, <code>effects</code>, <code>ungated</code>,{" "}
        <code>models</code>, <code>tools</code>), <code>resource</code>, <code>workflow</code>, <code>env</code>.
      </p>
      {!admin && <p className="muted small">Your role can see the policies; an admin can add, change and delete them.</p>}
      {admin && (
        <form className="policy-form" aria-label={editing ? "Edit policy" : "New policy"}
          onSubmit={(e) => { e.preventDefault(); if (editing) update.mutate({ ...draft, id: editing }); else create.mutate(draft); }}>
          <div className="row gap small">
            Start from:
            {EXAMPLES.map((x) => <button key={x.name} type="button" className="link small" onClick={() => setDraft(x)}>{x.name}</button>)}
          </div>
          <label>Name
            <input required aria-label="policy name" value={draft.name} onChange={(e) => edit({ name: e.target.value })} />
          </label>
          <div className="policy-choices">
            <label>Checks
              <select aria-label="scope" value={draft.scope} onChange={(e) => edit({ scope: e.target.value as Scope })}>
                <option value="node">each step</option><option value="resource">each resource</option><option value="workflow">the workflow</option>
              </select>
            </label>
            <label>A breach is
              <select aria-label="severity" value={draft.severity} onChange={(e) => edit({ severity: e.target.value as PolicyIn["severity"] })}>
                <option value="error">an error</option><option value="warning">a warning</option>
              </select>
            </label>
            <label>When a run starts
              <select aria-label="when a run starts" value={draft.runtime}
                onChange={(e) => edit({ runtime: e.target.value as PolicyIn["runtime"] })}>
                <option value="block">refuse the run</option><option value="warn">let it run and note it</option>
                <option value="off">do nothing</option>
              </select>
            </label>
          </div>
          <EnvironmentChecks offered={settings.data?.offered_environments ?? []} chosen={draft.environments}
            onChange={(environments) => edit({ environments })} />
          <label><span>Match: which of them it checks (CEL; <code>true</code>: all)</span>
            <input className="mono" aria-label="match" value={draft.match} onChange={(e) => edit({ match: e.target.value })} />
          </label>
          <label>Require: what must hold (CEL)
            <input className="mono" required aria-label="require" value={draft.require} onChange={(e) => edit({ require: e.target.value })} />
          </label>
          <label>What it means (shown with every breach)
            <input aria-label="description" value={draft.description} onChange={(e) => edit({ description: e.target.value })} />
          </label>
          <div className="row gap">
            <button type="submit" className="primary" disabled={create.isPending || update.isPending}>{editing ? "Save policy" : "Add policy"}</button>
            {editing && <button type="button" onClick={() => { setEditing(null); setDraft(EMPTY); update.reset(); create.reset(); remove.reset(); }}>Cancel</button>}
          </div>
        </form>
      )}
      {error && <p className="error-text" role="alert">{error.message}</p>}
      <QueryStatus q={policies} what="policies" />
      {policies.data?.length === 0 && <p className="muted">No policies yet.</p>}
      <table className="table policies" data-testid="policies">
        <tbody>
          {(policies.data ?? []).map((p) => (
            <tr key={p.id}>
              <td>
                <b>{p.name}</b> <span className="muted small">{p.enabled ? "" : "off · "}{p.severity}{p.environments.length ? ` · ${p.environments.join(", ")}` : ""} · {RUNTIME[p.runtime]}</span>
                {p.description && <div className="small">{p.description}</div>}
                <div className="small muted"><code>{p.scope}</code>{p.match !== "true" && <> where <code>{p.match}</code></>}: <code>{p.require}</code></div>
                {p.missing_environments.length > 0 && (
                  <div className="error-text small" role="note" data-testid={`missing-${p.id}`}>
                    {p.missing_environments.length === p.environments.length ? "This policy protects nothing: " : "Checks nothing in part of what it names: "}
                    the organisation has no environment {p.missing_environments.map((e) => `“${e}”`).join(", ")}.
                  </div>
                )}
                {admin && warns(p) && (
                  <PolicyBlocking policy={p} preview={preview} busy={update.isPending} onBlock={() => update.mutate({ ...p, runtime: "block" })} />
                )}
              </td>
              <td>
                {admin
                  ? <button type="button" className="link small" disabled={update.isPending}
                      onClick={() => update.mutate({ ...p, enabled: !p.enabled })}>{p.enabled ? "Switch off" : "Switch on"}</button>
                  : !p.enabled && <span className="muted small">off</span>}
              </td>
              <td className="row gap">{admin && (<>
                <button type="button" className="link small" onClick={() => {
                  const { id: _id, created_at: _at, runtime_since: _since, missing_environments: _missing, ...body } = p;
                  setDraft(body);
                  setEditing(p.id);
                }}>Edit</button>
                <button type="button" className="link small" onClick={async () => { if (await confirmDialog({ title: `Delete the policy ${p.name}?`, confirm: "Delete", danger: true })) remove.mutate(p.id); }}>Delete</button>
              </>)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <DraftTriggers />
      <ApprovedLists />
    </section>
  );
}
