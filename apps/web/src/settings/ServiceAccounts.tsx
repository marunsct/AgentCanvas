/** Settings › Organisation › Service accounts (SEC-5): identities that are not people, for CI pipelines and workloads.
 * An account has a role and may be limited to some permissions, projects and environments; its tokens (acs_…) narrow
 * that further. A workload can trade its platform's own identity token (GitHub Actions, Kubernetes) for a one-hour
 * token when the account trusts that provider: no secret to store. Admins only, signed in (the API checks). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { FederationRule, ServiceAccountOut, ServiceAccountTokenCreated, ServiceAccountTokenOut } from "../api/generated";
import type { Role } from "../api/session";
import { confirmDialog, toast } from "../ui/dialog";
import { ShownOnce } from "../ui/ShownOnce";
import { QueryStatus } from "../ui/QueryStatus";
import { latestError } from "./latest";
import { ago } from "../ui/time";
import { tokenState } from "./ApiTokens";
import { describeLimits, NO_LIMITS, TokenLimits, type Limits } from "./tokenLimits";

const ROLES: Role[] = ["user", "viewer", "reviewer", "builder", "admin"];

/** Ready-made trust rules people start from; the pattern still needs their own organisation and repository. */
export const PRESETS: Record<string, FederationRule> = {
  "GitHub Actions": {
    issuer: "https://token.actions.githubusercontent.com", audience: "", subject: "repo:my-org/my-repo:ref:refs/heads/main", claims: {},
  },
  Kubernetes: { issuer: "", audience: "", subject: "system:serviceaccount:my-namespace:my-service-account", claims: {} },
};

/** What is wrong with a trust rule before it is sent (the API checks the same and more), or null. */
export function ruleProblem(r: FederationRule): string | null {
  if (!r.issuer.startsWith("https://")) return "the issuer must be an https address";
  if (!r.audience.trim()) return "say which audience the tokens carry";
  if (!r.subject.trim() || r.subject.trim().startsWith("*")) return "the subject must start with a fixed part";
  return null;
}

/** The command a GitHub Actions job runs to get a token, for the account `id` on the server at `api`. */
export function githubSnippet(id: string, api: string, audience: string): string {
  return [
    "permissions:", "  id-token: write", "steps:", "  - run: |",
    `      ID_TOKEN=$(curl -sH "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=${audience}" | jq -r .value)`,
    `      TOKEN=$(curl -s ${api}/v1/auth/token-exchange -H 'Content-Type: application/json' \\`,
    `        -d "{\\"service_account_id\\": \\"${id}\\", \\"subject_token\\": \\"$ID_TOKEN\\"}" | jq -r .access_token)`,
  ].join("\n");
}

function Account({ a }: { a: ServiceAccountOut }) {
  const qc = useQueryClient();
  const path = `/org/service-accounts/${encodeURIComponent(a.id)}`;
  const tokens = useQuery({ queryKey: ["service-account-tokens", a.id], queryFn: () => apiFetch<ServiceAccountTokenOut[]>(`${path}/tokens`) });
  const [name, setName] = useState("");
  const [limits, setLimits] = useState<Limits>(NO_LIMITS);
  const [made, setMade] = useState<ServiceAccountTokenCreated | null>(null);
  const [rule, setRule] = useState<FederationRule | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["service-accounts"] }).then(() => qc.invalidateQueries({ queryKey: ["service-account-tokens", a.id] }));
  const change = useMutation({
    mutationFn: (body: Record<string, unknown>) => apiFetch<ServiceAccountOut>(path, { method: "PATCH", json: body }),
    // pending until the account is read again: the trusted providers are sent as one list, and a second change made
    // from the old one brought back a provider just removed
    onSuccess: () => { toast("Saved the service account"); setRule(null); return refresh(); },
  });
  const create = useMutation({
    mutationFn: () => apiFetch<ServiceAccountTokenCreated>(`${path}/tokens`, { method: "POST", json: { name: name.trim(), ...limits } }),
    onSuccess: (t) => { setMade(t); setName(""); setLimits(NO_LIMITS); void refresh(); },
  });
  const revoke = useMutation({
    mutationFn: (id: string) => apiFetch(`${path}/tokens/${encodeURIComponent(id)}`, { method: "DELETE" }),
    onSuccess: () => { toast("Revoked the token"); void refresh(); },
  });
  const remove = useMutation({
    mutationFn: () => apiFetch(path, { method: "DELETE" }), onSuccess: () => { toast("Deleted the service account"); void refresh(); },
  });
  const problem = rule ? ruleProblem(rule) : null;
  const error = latestError(change, create, revoke, remove);
  return (
    <details className="settings-card" aria-label={`service account ${a.name}`}>
      <summary>
        <strong>{a.name}</strong> <span className="muted small">{a.role} · {describeLimits(a)} · {a.active_tokens ?? 0} active token(s)
          {a.disabled_at ? " · disabled" : ""}</span>
      </summary>
      {a.description && <p className="muted small">{a.description}</p>}
      <p className="small">Id: <code>{a.id}</code></p>
      <div className="row gap">
        <button type="button" onClick={() => change.mutate({ disabled: !a.disabled_at })} disabled={change.isPending}>
          {a.disabled_at ? "Enable" : "Disable"}
        </button>
        <button type="button" className="danger" disabled={remove.isPending} onClick={() => void confirmDialog({
          title: `Delete "${a.name}"?`, body: "Its tokens stop working at once. What it did stays in the audit log.", confirm: "Delete", danger: true,
        }).then((ok) => { if (ok) remove.mutate(); })}>Delete</button>
      </div>

      <h4>Tokens</h4>
      {made && (
        <ShownOnce value={made.token} label="new token" valueTestId="new-service-token" onDone={() => setMade(null)}>
          <strong>Copy the new token now.</strong>
        </ShownOnce>
      )}
      <form className="row gap wrap" onSubmit={(e) => { e.preventDefault(); if (name.trim()) create.mutate(); }}>
        <input placeholder="What it is for, e.g. release pipeline" value={name} maxLength={100} aria-label={`${a.name}: token name`}
          onChange={(e) => setName(e.target.value)} />
        <button type="submit" className="primary" disabled={!name.trim() || create.isPending}>Create token</button>
      </form>
      <TokenLimits value={limits} onChange={setLimits} role={a.role} label={`${a.name} token`} />
      <QueryStatus q={tokens} what="the account's tokens" />
      {tokens.data && tokens.data.length > 0 && (
        <table className="table" aria-label={`${a.name} tokens`}>
          <thead><tr><th>Name</th><th>Token</th><th>Limits</th><th>Expires</th><th>Last used</th><th aria-label="actions" /></tr></thead>
          <tbody>
            {tokens.data.map((t) => {
              const state = tokenState(t);
              return (
                <tr key={t.id} className={state === "active" ? "" : "muted"}>
                  <td>{t.name}{t.exchanged && <span className="muted small"> (exchanged)</span>}</td>
                  <td><code>{t.prefix}…</code></td>
                  <td className="small">{describeLimits(t)}</td>
                  <td>{state !== "active" ? state : t.expires_at ? new Date(t.expires_at).toLocaleString() : "never"}</td>
                  <td>{t.last_used_at ? ago(t.last_used_at) : "never"}</td>
                  <td className="actions">{state === "active" && (
                    <button type="button" className="link small" aria-label={`revoke ${t.name}`} onClick={() => void confirmDialog({
                      title: `Revoke "${t.name}"?`, body: "Scripts that use it stop working at once.", confirm: "Revoke", danger: true,
                    }).then((yes) => { if (yes) revoke.mutate(t.id); })}>Revoke</button>
                  )}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}

      <h4>Trusted identity providers</h4>
      <p className="muted small">
        A workload signed in by one of these trades its own identity token for a one-hour token of this account at{" "}
        <code>POST /v1/auth/token-exchange</code>: nothing to store in CI. <code>*</code> in a pattern is any run of characters.
      </p>
      {a.federations.length === 0 && <p className="empty-state">None yet.</p>}
      <ul className="stack-sm">
        {a.federations.map((f, i) => (
          <li key={`${f.issuer}-${f.subject}-${i}`} className="row gap wrap small">
            <code>{f.issuer}</code> <span>audience <code>{f.audience}</code></span> <span>subject <code>{f.subject}</code></span>
            {Object.entries(f.claims ?? {}).map(([k, v]) => <span key={k}>{k} <code>{v}</code></span>)}
            <button type="button" className="link small" aria-label={`remove ${f.subject}`} disabled={change.isPending}
              onClick={() => change.mutate({ federations: a.federations.filter((_, j) => j !== i) })}>Remove</button>
          </li>
        ))}
      </ul>
      {a.federations.some((f) => f.issuer === PRESETS["GitHub Actions"].issuer) && (
        <pre className="mono small" aria-label="GitHub Actions example">
          {githubSnippet(a.id, window.location.origin + "/api", a.federations.find((f) => f.issuer === PRESETS["GitHub Actions"].issuer)?.audience ?? "")}
        </pre>
      )}
      {rule ? (
        <form className="stack-sm" aria-label={`${a.name}: new trusted provider`}
          onSubmit={(e) => { e.preventDefault(); if (!problem) change.mutate({ federations: [...a.federations, rule] }); }}>
          {(["issuer", "audience", "subject"] as const).map((k) => (
            <label key={k} className="row gap">{k}
              <input value={rule[k]} aria-label={`rule ${k}`} onChange={(e) => setRule({ ...rule, [k]: e.target.value })} />
            </label>
          ))}
          {problem && <p className="muted small">{problem}</p>}
          <div className="row gap">
            <button type="submit" className="primary" disabled={!!problem || change.isPending}>Trust it</button>
            <button type="button" className="link" onClick={() => { setRule(null); change.reset(); }}>Cancel</button>
          </div>
        </form>
      ) : (
        <div className="row gap">
          {Object.entries(PRESETS).map(([label, preset]) => (
            <button key={label} type="button" onClick={() => setRule({ ...preset, audience: preset.audience || window.location.origin })}>
              Trust {label}
            </button>
          ))}
        </div>
      )}
      {error && <p className="error-text small" role="alert">{error.message}</p>}
    </details>
  );
}

export function ServiceAccounts() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["service-accounts"], queryFn: () => apiFetch<ServiceAccountOut[]>("/org/service-accounts") });
  const [name, setName] = useState("");
  const [role, setRole] = useState<Role>("builder");
  const [limits, setLimits] = useState<Limits>(NO_LIMITS);
  const create = useMutation({
    mutationFn: () => apiFetch<ServiceAccountOut>("/org/service-accounts", { method: "POST", json: { name: name.trim(), role, ...limits } }),
    onSuccess: () => { toast("Created the service account"); setName(""); setLimits(NO_LIMITS); void qc.invalidateQueries({ queryKey: ["service-accounts"] }); },
  });
  return (
    <section className="settings-card" aria-label="Service accounts">
      <h2>Service accounts</h2>
      <p className="muted small">
        For CI pipelines, the command line on a build server and workloads: an identity that is not a person, so it
        keeps working when people leave. It is never a member or a seat. Its tokens (<code>acs_…</code>) act with at most
        its role and limits, and stop at once when you disable it.
      </p>
      <form className="row gap wrap" onSubmit={(e) => { e.preventDefault(); if (name.trim()) create.mutate(); }}>
        <input placeholder="Name, e.g. release-pipeline" value={name} maxLength={100} aria-label="service account name"
          onChange={(e) => setName(e.target.value)} />
        <label className="row">Role
          <select aria-label="service account role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
          </select>
        </label>
        <button type="submit" className="primary" disabled={!name.trim() || create.isPending}>Create service account</button>
      </form>
      <TokenLimits value={limits} onChange={setLimits} role={role} label="new service account" />
      {create.error && <p className="error-text small" role="alert">Could not create it: {(create.error as Error).message}</p>}
      <QueryStatus q={list} what="the service accounts" />
      {list.data && list.data.length === 0 && <p className="empty-state">No service accounts yet.</p>}
      {list.data?.map((a) => <Account key={a.id} a={a} />)}
    </section>
  );
}
