/** Project variables (DEV-2): plain settings that differ between environments, such as a CRM's address. Blocks refer
 * to one as {"$var": "NAME"}. The table has a row per variable and a column per environment: type each environment's
 * value in its cell, or leave it empty to use the value for every environment. Values are shown to everyone in the
 * project, so keys and passwords belong in Secrets. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import { PROJECT_ID, useEnvironments } from "../api/queries";
import { useCan } from "../api/session";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import { envQuery } from "./SecretsSettings";

export interface VariableRow { name: string; environment?: string | null; value: string }

const key = (name: string, env: string) => `${name}\u0000${env}`;

/** The changes a row's cells make: PUT for a new or changed value, DELETE for a value emptied. */
export function rowChanges(rows: VariableRow[], name: string, edits: Record<string, string>, envs: string[]) {
  const out: { env: string; value: string | null }[] = [];
  for (const env of ["", ...envs]) {
    const k = key(name, env);
    if (!(k in edits)) continue;
    const kept = rows.find((r) => r.name === name && (r.environment ?? "") === env);
    const typed = edits[k];
    if (typed === (kept?.value ?? "")) continue;
    if (typed === "" && kept) out.push({ env, value: null });
    else if (typed !== "") out.push({ env, value: typed });
  }
  return out;
}

export function VariablesSettings() {
  const qc = useQueryClient();
  const canBuild = useCan("builder");
  const envs = useEnvironments();
  const base = `/projects/${PROJECT_ID}/variables`;
  const list = useQuery({ queryKey: ["variables"], queryFn: () => apiFetch<VariableRow[]>(base) });
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [added, setAdded] = useState<string[]>([]); // names typed in, not saved yet
  const [newName, setNewName] = useState("");
  const rows = list.data ?? [];
  const names = [...new Set([...rows.map((r) => r.name), ...added])].sort();
  const refresh = () => void qc.invalidateQueries({ queryKey: ["variables"] });
  const valueOf = (name: string, env: string) => {
    const k = key(name, env);
    return k in edits ? edits[k] : (rows.find((r) => r.name === name && (r.environment ?? "") === env)?.value ?? "");
  };
  const save = useMutation({
    mutationFn: async (name: string) => {
      for (const c of rowChanges(rows, name, edits, envs)) {
        const url = `${base}/${encodeURIComponent(name)}${envQuery(c.env)}`;
        await (c.value === null ? apiFetch(url, { method: "DELETE" }) : apiFetch(url, { method: "PUT", json: { value: c.value } }));
      }
    },
    onSuccess: (_, name) => {
      toast(`Saved ${name}`);
      setEdits((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !k.startsWith(`${name}\u0000`))));
      setAdded((a) => a.filter((n) => n !== name));
      refresh();
    },
    onError: () => refresh(),
  });
  const remove = useMutation({
    mutationFn: async (name: string) => {
      for (const r of rows.filter((r) => r.name === name)) {
        await apiFetch(`${base}/${encodeURIComponent(name)}${envQuery(r.environment ?? "")}`, { method: "DELETE" });
      }
    },
    onSuccess: (_, name) => { toast(`Deleted ${name}`); setAdded((a) => a.filter((n) => n !== name)); refresh(); },
  });
  return (
    <section className="settings-card variables" aria-label="variables">
      <h2>Variables</h2>
      <p className="muted small">
        Settings that differ between environments, such as the address of your CRM or an account number. Use one in a
        block's settings as <code>{'{"$var": "NAME"}'}</code>. Type a value for every environment, and a different value
        only where an environment needs its own; an empty cell uses the value for every environment. Everyone in the
        project sees these values: keep keys and passwords in Secrets.
      </p>
      <QueryStatus q={list} what="the project's variables" />
      {list.data && names.length === 0 && <p className="empty-state">No variables yet.</p>}
      {names.length > 0 && (
        <table className="table">
          <thead><tr><th>Name</th><th>Every environment</th>{envs.map((e) => <th key={e}>{e}</th>)}<th aria-label="actions" /></tr></thead>
          <tbody>
            {names.map((name) => {
              const changed = rowChanges(rows, name, edits, envs).length > 0;
              return (
                <tr key={name}>
                  <td><code>{name}</code></td>
                  {["", ...envs].map((env) => (
                    <td key={env}>
                      <input aria-label={`${name} ${env || "every environment"}`} value={valueOf(name, env)} disabled={!canBuild}
                        placeholder={env ? "same as every environment" : "value"} autoComplete="off"
                        onChange={(e) => setEdits({ ...edits, [key(name, env)]: e.target.value })} />
                    </td>
                  ))}
                  <td className="actions">{canBuild && (
                    <span className="row gap">
                      <button type="button" className="primary small" aria-label={`save ${name}`} disabled={!changed || save.isPending}
                        onClick={() => save.mutate(name)}>Save</button>
                      <button type="button" className="link small" aria-label={`delete ${name}`} disabled={remove.isPending}
                        onClick={async () => {
                          if (await confirmDialog({ title: `Delete the variable ${name}?`, body: "Its value in every environment goes. Blocks that use it fail until it is set again.", confirm: "Delete", danger: true })) remove.mutate(name);
                        }}>Delete</button>
                    </span>
                  )}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {save.error && <p className="error-text small" role="alert">Could not save the variable: {(save.error as Error).message}</p>}
      {remove.error && <p className="error-text small" role="alert">Could not delete the variable: {(remove.error as Error).message}</p>}
      {canBuild ? (
        <form className="row gap wrap" onSubmit={(e) => {
          e.preventDefault();
          if (newName && !names.includes(newName)) setAdded([...added, newName]);
          setNewName("");
        }}>
          <input placeholder="CRM_URL" value={newName} aria-label="variable name" className="mono" autoComplete="off"
            onChange={(e) => setNewName(e.target.value.toUpperCase().replace(/[^A-Z0-9_]/g, "_"))} />
          <button type="submit" disabled={!newName}>Add a variable</button>
        </form>
      ) : <p className="muted small">Your role can see the variables; a builder or admin can change them.</p>}
    </section>
  );
}
