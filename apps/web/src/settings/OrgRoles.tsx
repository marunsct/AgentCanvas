/** Settings › Organisation › Roles (SEC-4): what each role may do, and the organisation's own roles. A custom role
 * starts from a built-in one (its base: the rank it counts as wherever roles are compared) and adds or takes away
 * permissions. Whoever manages members defines them, never with more than they may do themselves (the API checks). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { PermissionOut, RoleOut } from "../api/generated";
import { usePermission, type Role } from "../api/session";
import { confirmDialog, toast } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import { latestError } from "./latest";

const BASES: Role[] = ["user", "viewer", "reviewer", "builder", "admin"];
const RANK: Record<string, number> = { user: 0, viewer: 1, reviewer: 2, builder: 3, admin: 4 };

/** The organisation's roles (built-in, ready-made and its own), for every role picker. */
export function useRoles() {
  return useQuery({ queryKey: ["org-roles"], queryFn: () => apiFetch<RoleOut[]>("/org/roles"), staleTime: 60_000 });
}

/** A role picker's options: every role but the run-only `user` where it makes no sense (a project's members). */
export function roleOptions(roles: RoleOut[] | undefined, withUser = true): { key: string; label: string }[] {
  const found = roles?.length ? roles : BASES.map((k) => ({ key: k, name: k, kind: "builtin", base: k }) as RoleOut);
  return found
    .filter((r) => withUser || r.key !== "user")
    .map((r) => ({ key: r.key, label: r.kind === "builtin" ? r.key : `${r.name} (${r.base})` }));
}

/** The permissions of a built-in base role: every one at or below its rank. */
export function basePermissions(perms: PermissionOut[], base: string): Set<string> {
  return new Set(perms.filter((p) => RANK[p.level] <= RANK[base]).map((p) => p.key));
}

/** What a role with `base` and the permissions `checked` grants and denies. */
export function grantsAndDenies(perms: PermissionOut[], base: string, checked: Set<string>): { grants: string[]; denies: string[] } {
  const have = basePermissions(perms, base);
  return {
    grants: [...checked].filter((k) => !have.has(k)).sort(),
    denies: [...have].filter((k) => !checked.has(k)).sort(),
  };
}

interface Draft { key: string; name: string; description: string; base: string; checked: Set<string>; editing: boolean }

export function OrgRoles() {
  const qc = useQueryClient();
  const manage = usePermission("members.manage");
  const roles = useRoles();
  const perms = useQuery({ queryKey: ["org-permissions"], queryFn: () => apiFetch<PermissionOut[]>("/org/permissions"), staleTime: 300_000 });
  const [draft, setDraft] = useState<Draft | null>(null);
  const done = async (what: string) => { setDraft(null); await qc.invalidateQueries({ queryKey: ["org-roles"] }); toast(what); };
  const save = useMutation({
    mutationFn: (d: Draft) => {
      const body = { name: d.name, description: d.description, ...grantsAndDenies(perms.data ?? [], d.base, d.checked) };
      return d.editing
        ? apiFetch<RoleOut>(`/org/roles/${encodeURIComponent(d.key)}`, { method: "PUT", json: body })
        : apiFetch<RoleOut>("/org/roles", { method: "POST", json: { ...body, key: d.key, base: d.base } });
    },
    onSuccess: (r) => done(`Saved the role ${r.name}`),
  });
  const remove = useMutation({
    mutationFn: (key: string) => apiFetch(`/org/roles/${encodeURIComponent(key)}`, { method: "DELETE" }),
    onSuccess: () => done("Deleted the role"),
  });
  const start = (r?: RoleOut) => setDraft(r
    ? { key: r.key, name: r.name, description: r.description, base: r.base, checked: new Set(r.permissions), editing: true }
    : { key: "", name: "", description: "", base: "viewer", checked: basePermissions(perms.data ?? [], "viewer"), editing: false });
  const label = new Map((perms.data ?? []).map((p) => [p.key, p.label]));
  const error = latestError(save, remove);
  return (
    <section className="settings-card" aria-label="Roles">
      <h2>Roles</h2>
      <p className="muted small">
        What each role may do. A custom role starts from a built-in one and adds or takes away permissions; it counts
        as its base role wherever roles are compared (API tokens, a project's members, groups from your identity
        provider). Nobody can give a role that may do more than they may.
      </p>
      <QueryStatus q={roles} what="the roles" />
      {roles.data && (
        <table className="table" data-testid="org-roles">
          <thead><tr><th>Role</th><th>Based on</th><th>Members</th><th>May do</th><th aria-label="actions" /></tr></thead>
          <tbody>
            {roles.data.map((r) => (
              <tr key={r.key} data-testid={`role-${r.key}`}>
                <td><b>{r.name}</b>{r.kind === "ready_made" && <span className="badge"> ready-made</span>}
                  {r.description && <div className="muted small">{r.description}</div>}</td>
                <td>{r.kind === "builtin" ? "" : r.base}</td>
                <td>{r.members}</td>
                <td className="small">
                  {r.kind === "builtin"
                    ? `${r.permissions.length} permissions`
                    : [...r.grants.map((k) => `+ ${label.get(k) ?? k}`), ...r.denies.map((k) => `− ${label.get(k) ?? k}`)].join(", ") || "as its base"}
                </td>
                <td>{manage && r.kind === "custom" && (
                  <>
                    <button type="button" className="link small" onClick={() => start(r)}>Edit</button>{" "}
                    <button type="button" className="link small" disabled={remove.isPending || (r.members ?? 0) > 0}
                      title={(r.members ?? 0) > 0 ? "Give its members another role first" : undefined}
                      onClick={async () => { if (await confirmDialog({ title: `Delete the role ${r.name}?`, confirm: "Delete", danger: true })) remove.mutate(r.key); }}>
                      Delete
                    </button>
                  </>
                )}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {manage && !draft && <button type="button" onClick={() => start()} disabled={!perms.data}>New role</button>}
      {!manage && <p className="muted small">Only someone who manages members defines roles.</p>}
      {draft && perms.data && (
        <form className="stack" aria-label={draft.editing ? `Edit ${draft.name}` : "New role"}
          onSubmit={(e) => { e.preventDefault(); save.mutate(draft); }}>
          <h3>{draft.editing ? `Edit ${draft.name}` : "New role"}</h3>
          {!draft.editing && (
            <label>Key <input required pattern="[a-z][a-z0-9_\-]{1,39}" value={draft.key} aria-label="role key"
              placeholder="operator" onChange={(e) => setDraft({ ...draft, key: e.target.value.trim() })} />
              <span className="muted small"> what members' roles name: lowercase letters, digits, - and _</span></label>
          )}
          <label>Name <input required value={draft.name} aria-label="role name" maxLength={100}
            onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></label>
          <label>Description <input value={draft.description} aria-label="role description" maxLength={500}
            onChange={(e) => setDraft({ ...draft, description: e.target.value })} /></label>
          <label>Based on{" "}
            <select value={draft.base} disabled={draft.editing} aria-label="base role"
              onChange={(e) => setDraft({ ...draft, base: e.target.value, checked: basePermissions(perms.data ?? [], e.target.value) })}>
              {BASES.map((b) => <option key={b} value={b}>{b}</option>)}
            </select>
          </label>
          <fieldset>
            <legend>May do</legend>
            {perms.data.map((p) => (
              <label key={p.key} className="row small" title={p.description}>
                <input type="checkbox" aria-label={p.label} checked={draft.checked.has(p.key)}
                  disabled={p.admin_only && draft.base !== "admin"}
                  onChange={(e) => {
                    const checked = new Set(draft.checked);
                    if (e.target.checked) checked.add(p.key); else checked.delete(p.key);
                    setDraft({ ...draft, checked });
                  }} />
                {p.label} <span className="muted">— {p.description}{p.admin_only && draft.base !== "admin" ? " (admins only)" : ""}</span>
              </label>
            ))}
          </fieldset>
          <div className="row gap">
            <button type="submit" className="primary" disabled={save.isPending}>Save</button>
            <button type="button" onClick={() => setDraft(null)}>Cancel</button>
          </div>
        </form>
      )}
      {error && <p className="error-text small" role="alert">{error.message}</p>}
    </section>
  );
}
