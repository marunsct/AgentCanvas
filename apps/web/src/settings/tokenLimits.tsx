/** What an API token or a service account is confined to (SEC-5): some permissions of its role, some projects, some
 * environments. Each limit is off (null: everything the role allows) until ticked; the API refuses a limit beyond
 * what the role, the maker or the service account may. */
import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { apiFetch } from "../api/client";
import type { OrgSettingsOut, PermissionOut } from "../api/generated";
import { basePermissions } from "./OrgRoles";

export interface Limits { scopes: string[] | null; project_ids: string[] | null; environments: string[] | null }
export const NO_LIMITS: Limits = { scopes: null, project_ids: null, environments: null };

/** The permissions a token of `role` may be scoped to, in the API's order. */
export function scopeChoices(perms: PermissionOut[], role: string): PermissionOut[] {
  const have = basePermissions(perms, role);
  return perms.filter((p) => have.has(p.key));
}

/** `list` with `key` ticked or not. */
export function toggled(list: string[], key: string, on: boolean): string[] {
  return on ? [...new Set([...list, key])] : list.filter((k) => k !== key);
}

/** One line about a token's or an account's limits, e.g. "2 permissions · 1 project · staging". */
export function describeLimits(l: Partial<Limits>, names: Record<string, string> = {}): string {
  const parts: string[] = [];
  if (l.scopes) parts.push(l.scopes.length === 1 ? (names[l.scopes[0]] ?? l.scopes[0]) : `${l.scopes.length} permissions`);
  if (l.project_ids) parts.push(l.project_ids.length === 1 ? "1 project" : `${l.project_ids.length} projects`);
  if (l.environments) parts.push(l.environments.join(", ") || "no environment");
  return parts.length ? parts.join(" · ") : "everything its role may";
}

export function useLimitChoices() {
  const perms = useQuery({ queryKey: ["org-permissions"], queryFn: () => apiFetch<PermissionOut[]>("/org/permissions"), staleTime: 300_000 });
  const projects = useQuery({ queryKey: ["projects", "all"], queryFn: () => apiFetch<{ id: string; name: string }[]>("/projects"), staleTime: 60_000 });
  const settings = useQuery({ queryKey: ["org-settings"], queryFn: () => apiFetch<OrgSettingsOut>("/org/settings") });
  return { perms: perms.data ?? [], projects: projects.data ?? [], environments: settings.data?.offered_environments ?? [] };
}

interface Props { value: Limits; onChange: (l: Limits) => void; role: string; label: string; extraScopes?: { key: string; label: string }[] }

/** The three limits, folded away: most tokens need none. */
export function TokenLimits({ value, onChange, role, label, extraScopes = [] }: Props) {
  const { perms, projects, environments } = useLimitChoices();
  const set = (patch: Partial<Limits>) => onChange({ ...value, ...patch });
  // a lower role takes its permissions' boxes away: one still ticked could not be unticked, and the API refuses it
  const may = perms.length ? new Set([...scopeChoices(perms, role), ...extraScopes].map((s) => s.key)) : null;
  const kept = may && value.scopes?.filter((k) => may.has(k));
  const lost = Boolean(kept && kept.length < value.scopes!.length);
  useEffect(() => { if (lost) set({ scopes: kept! }); }); // eslint-disable-line react-hooks/exhaustive-deps -- settles in one step
  const group = (
    what: "scopes" | "project_ids" | "environments", title: string, options: { key: string; label: string; hint?: string }[],
  ) => {
    const chosen = value[what];
    return (
      <fieldset className="stack-sm" aria-label={`${label}: ${title}`}>
        <label className="row">
          <input type="checkbox" checked={chosen !== null} aria-label={`${label}: limit ${title}`}
            onChange={(e) => set({ [what]: e.target.checked ? [] : null })} />
          <span>Only these {title}</span>
        </label>
        {chosen !== null && (
          <div className="row gap wrap">
            {options.length === 0 && <span className="muted small">None to choose from.</span>}
            {options.map((o) => (
              <label key={o.key} className="row small" title={o.hint}>
                <input type="checkbox" checked={chosen.includes(o.key)} aria-label={`${label}: ${o.label}`}
                  onChange={(e) => set({ [what]: toggled(chosen, o.key, e.target.checked) })} />
                {o.label}
              </label>
            ))}
          </div>
        )}
      </fieldset>
    );
  };
  return (
    <details className="token-limits">
      <summary>Limit what it can do <span className="muted small">({describeLimits(value)})</span></summary>
      {group("scopes", "permissions", [
        ...scopeChoices(perms, role).map((p) => ({ key: p.key, label: p.label, hint: p.description })),
        ...extraScopes,
      ])}
      {group("project_ids", "projects", projects.map((p) => ({ key: p.id, label: p.name })))}
      {group("environments", "environments", environments.map((e) => ({ key: e, label: e })))}
    </details>
  );
}
