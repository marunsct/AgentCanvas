/** Project secrets (M5-T6): write-only values that configs reference as {"$secret": "NAME"} and scripts as
 * secret("NAME"). Values are never shown again; a secret can be replaced or deleted. A secret has a value for every
 * environment and may have its own value in an environment (DEV-2): the table shows, per name, which are set. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import { PROJECT_ID, useEnvironments } from "../api/queries";
import { useCan } from "../api/session";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";

/** Queries whose answer depends on the project's secrets (a key set or deleted). */
export const SECRET_DEPENDENT = ["secrets", "chat-models", "embedding-models", "copilot-models", "model-health", "setup"];

interface SecretRow { name: string; environment?: string | null }

/** The query string that names an environment's own value ("" for every environment's). */
export function envQuery(env: string): string {
  return env ? `?environment=${encodeURIComponent(env)}` : "";
}

export function SecretsSettings() {
  const qc = useQueryClient();
  const canBuild = useCan("builder");
  const envs = useEnvironments();
  const base = `/projects/${PROJECT_ID}/secrets`;
  const list = useQuery({ queryKey: ["secrets"], queryFn: () => apiFetch<SecretRow[]>(base) });
  const [name, setName] = useState("");
  const [env, setEnv] = useState(""); // "": every environment
  const [value, setValue] = useState("");
  // a provider's key decides which models are set up here: every list of them, and whether they answer, is stale
  const refresh = () => { for (const key of SECRET_DEPENDENT) void qc.invalidateQueries({ queryKey: [key] }); };
  const has = (n: string, e: string) => list.data?.some((s) => s.name === n && (s.environment ?? "") === e) ?? false;
  const exists = has(name, env);
  const names = [...new Set((list.data ?? []).map((s) => s.name))];
  const where = (e: string) => (e ? ` in ${e}` : "");
  const save = useMutation({
    mutationFn: () => apiFetch(`${base}/${encodeURIComponent(name)}${envQuery(env)}`, { method: "PUT", json: { value } }),
    onSuccess: () => { toast(`${exists ? "Replaced" : "Saved"} ${name}${where(env)}`); setName(""); setValue(""); refresh(); },
  });
  const remove = useMutation({
    mutationFn: ({ n, e }: { n: string; e: string }) => apiFetch(`${base}/${encodeURIComponent(n)}${envQuery(e)}`, { method: "DELETE" }),
    onSuccess: (_, { n, e }) => { toast(`Deleted ${n}${where(e)}`); refresh(); },
  });
  const cell = (n: string, e: string) => {
    if (!has(n, e)) {
      return canBuild
        ? <button type="button" className="link small muted" aria-label={`set secret ${n}${where(e)}`} onClick={() => { setName(n); setEnv(e); setValue(""); }}>
            {e ? "same as every environment · set its own" : "not set · set it"}
          </button>
        : <span className="muted small">{e ? "same as every environment" : "not set"}</span>;
    }
    return (
      <span className="row gap">
        <span className="muted">set · hidden</span>
        {canBuild && <>
          <button type="button" className="link small" aria-label={`replace secret ${n}${where(e)}`} onClick={() => { setName(n); setEnv(e); setValue(""); }}>Replace</button>
          <button type="button" className="link small" aria-label={`delete secret ${n}${where(e)}`} disabled={remove.isPending}
            onClick={async () => {
              const body = e ? `Runs in ${e} use the value for every environment again.` : "Blocks and scripts that use it will fail until it is set again (except in environments with their own value).";
              if (await confirmDialog({ title: `Delete the secret ${n}${where(e)}?`, body, confirm: "Delete", danger: true })) remove.mutate({ n, e });
            }}>Delete</button>
        </>}
      </span>
    );
  };
  return (
    <section className="settings-card secrets" aria-label="secrets">
      <h2>Secrets</h2>
      <p className="muted small">
        API keys and passwords your workflows use. Values are stored encrypted and never shown again. Use one in a block's
        configuration as <code>{'{"$secret": "NAME"}'}</code>, or as <code>secret("NAME")</code> in a script. A secret can
        have its own value in an environment: a deployment there uses it instead of the value for every environment.
      </p>
      <QueryStatus q={list} what="the project's secrets" />
      {list.data && list.data.length === 0 && <p className="empty-state">No secrets yet.</p>}
      {list.data && list.data.length > 0 && (
        <table className="table">
          <thead><tr><th>Name</th><th>Every environment</th>{envs.map((e) => <th key={e}>{e}</th>)}</tr></thead>
          <tbody>
            {names.map((n) => (
              <tr key={n}>
                <td><code>{n}</code></td>
                <td>{cell(n, "")}</td>
                {envs.map((e) => <td key={e}>{cell(n, e)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {remove.error && <p className="error-text small" role="alert">Could not delete the secret: {(remove.error as Error).message}</p>}
      {canBuild ? (
        <form className="row gap wrap" onSubmit={(e) => { e.preventDefault(); if (name && value) save.mutate(); }}>
          <input placeholder="OPENAI_API_KEY" value={name} aria-label="secret name" className="mono" autoComplete="off"
            onChange={(e) => setName(e.target.value.toUpperCase().replace(/[^A-Z0-9_]/g, "_"))} />
          <select aria-label="secret environment" value={env} onChange={(e) => setEnv(e.target.value)}>
            <option value="">Every environment</option>
            {envs.map((e) => <option key={e} value={e}>Only {e}</option>)}
          </select>
          <input type="password" placeholder="value (write-only)" value={value} aria-label="secret value" autoComplete="new-password"
            onChange={(e) => setValue(e.target.value)} />
          <button type="submit" className="primary" disabled={!name || !value || save.isPending}>{exists ? "Replace secret" : "Save secret"}</button>
        </form>
      ) : <p className="muted small">Your role can see which secrets exist; a builder or admin can add, replace or delete them.</p>}
      {save.error && <p className="error-text small" role="alert">Could not save the secret: {(save.error as Error).message}</p>}
    </section>
  );
}
