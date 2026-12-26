/** Settings › Organisation › Environments: what it takes to release into each environment (DEV-1, AIQ-04). An
 * environment without a rule takes releases as before; a rule may ask for approvals (by admins, and the roles it
 * names), take versions only by promotion from another environment, and set when a request expires. Admins change;
 * everyone else reads. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { ReleaseRule } from "../api/generated";
import { toast } from "../ui/dialog";
import { latestError } from "./latest";

type Draft = {
  required_approvals: number; approver_roles: string[]; allow_self: boolean; must_come_from: string;
  direct_publish: boolean; request_ttl_hours: number;
};

const draftOf = (r: ReleaseRule | undefined): Draft => ({
  required_approvals: r?.required_approvals ?? 0, approver_roles: (r?.approver_roles ?? []).filter((x) => x !== "admin"),
  allow_self: r?.allow_self ?? false, must_come_from: r?.must_come_from ?? "", direct_publish: r?.direct_publish ?? true,
  request_ttl_hours: r?.request_ttl_hours ?? 168,
});

function RuleRow({ env, envs, rule, admin }: { env: string; envs: string[]; rule: ReleaseRule | undefined; admin: boolean }) {
  const qc = useQueryClient();
  const [d, setD] = useState<Draft>(draftOf(rule));
  useEffect(() => setD(draftOf(rule)), [rule]);
  const done = (what: string) => { void qc.invalidateQueries({ queryKey: ["environment-rules"] }); toast(what); };
  const save = useMutation({
    mutationFn: () => apiFetch<ReleaseRule>(`/org/environments/${env}/rule`, {
      method: "PUT", json: { ...d, must_come_from: d.must_come_from || null, direct_publish: d.must_come_from ? false : d.direct_publish },
    }),
    onSuccess: () => done(`Saved the rule for ${env}`),
  });
  const remove = useMutation({
    mutationFn: () => apiFetch(`/org/environments/${env}/rule`, { method: "DELETE" }),
    onSuccess: () => done(`${env} takes releases directly again`),
  });
  const role = (r: string, on: boolean) => setD({ ...d, approver_roles: on ? [...d.approver_roles, r] : d.approver_roles.filter((x) => x !== r) });
  const off = !admin;
  return (
    <fieldset className="settings-subcard" data-testid={`rule-${env}`}>
      <legend><code>{env}</code> {rule?.configured ? null : <span className="muted small">(no rule: anyone who may publish releases here)</span>}</legend>
      <label className="row gap">Approvals needed
        <input type="number" min={0} max={5} value={d.required_approvals} disabled={off} style={{ width: 70 }}
          aria-label={`${env} approvals needed`} onChange={(e) => setD({ ...d, required_approvals: Number(e.target.value) })} />
      </label>
      {d.required_approvals > 0 && (
        <>
          <div className="row gap small">Who approves: admins
            {["builder", "reviewer"].map((r) => (
              <label key={r} className="row"><input type="checkbox" checked={d.approver_roles.includes(r)} disabled={off}
                aria-label={`${env} ${r}s approve`} onChange={(e) => role(r, e.target.checked)} /> {r}s</label>
            ))}
          </div>
          <label className="row gap small"><input type="checkbox" checked={d.allow_self} disabled={off}
            aria-label={`${env} self approval`} onChange={(e) => setD({ ...d, allow_self: e.target.checked })} />
            The person who asks may approve their own release (off: four eyes)</label>
          <label className="row gap small">A request expires after
            <input type="number" min={1} max={720} value={d.request_ttl_hours} disabled={off} style={{ width: 80 }}
              aria-label={`${env} request expiry hours`} onChange={(e) => setD({ ...d, request_ttl_hours: Number(e.target.value) })} /> hours</label>
        </>
      )}
      <label className="row gap small">Versions come from
        <select value={d.must_come_from} disabled={off} aria-label={`${env} versions come from`}
          onChange={(e) => setD({ ...d, must_come_from: e.target.value })}>
          <option value="">anywhere</option>
          {envs.filter((e) => e !== env).map((e) => <option key={e} value={e}>{e} (promotion only)</option>)}
          {d.must_come_from && !envs.includes(d.must_come_from) && <option value={d.must_come_from}>{d.must_come_from} (no longer an environment)</option>}
        </select>
      </label>
      {!d.must_come_from && (
        <label className="row gap small"><input type="checkbox" checked={d.direct_publish} disabled={off}
          aria-label={`${env} direct publish`} onChange={(e) => setD({ ...d, direct_publish: e.target.checked })} />
          The draft may be published here directly (off: promoted versions only)</label>
      )}
      {admin && (
        <div className="row gap">
          <button type="button" className="small" disabled={save.isPending} onClick={() => save.mutate()}>Save rule</button>
          {rule?.configured && <button type="button" className="small" disabled={remove.isPending} onClick={() => remove.mutate()}>Remove rule</button>}
        </div>
      )}
      {latestError(save, remove) && <p className="error-text small" role="alert">{latestError(save, remove)!.message}</p>}
    </fieldset>
  );
}

export function EnvironmentRules({ envs, admin }: { envs: string[]; admin: boolean }) {
  const q = useQuery({ queryKey: ["environment-rules"], queryFn: () => apiFetch<ReleaseRule[]>("/org/environment-rules") });
  return (
    <div aria-label="environment rules" data-testid="environment-rules">
      <h4>Release rules</h4>
      <p className="muted small">What it takes to release into each environment. Approvals: a publish or promotion waits, with its
        evidence, until enough other people approve it in the Inbox. Rolling back to a version an environment served before needs no new approval.</p>
      {envs.map((env) => <RuleRow key={env} env={env} envs={envs} admin={admin} rule={(q.data ?? []).find((r) => r.environment === env)} />)}
    </div>
  );
}
