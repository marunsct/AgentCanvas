/** Who is signed in and their role in the current organisation (M7-T3), loaded once at startup, and their role in the
 * project the app works in (E-10), known once the project is chosen. */
import { create } from "zustand";
import { portalUrl } from "./auth";
import { apiFetch } from "./client";
import type { MeOut } from "./generated";
import { applyPreferences } from "./preferences";
import { setLocale, storedLocale } from "../i18n";

/** The built-in roles, weakest first (SEC-4): `user` only runs the apps shared with them. A custom role has one of
 * them as its base (`custom_role` on /me); what it may do is `permissions`. */
export type Role = "user" | "viewer" | "reviewer" | "builder" | "admin";
const RANK: Record<Role, number> = { user: 0, viewer: 1, reviewer: 2, builder: 3, admin: 4 };

/** GET /me with the roles narrowed (the API types them as strings), and the role in the current project. */
export type Me = Omit<MeOut, "role" | "memberships"> & {
  role: Role;
  memberships: Record<string, Role>;
  /** the role in the current project (E-10): it can differ from `role`, the organisation's */
  project_role?: Role;
  /** what they may do in the current project, from the API (a custom role may have more or less than its base) */
  project_permissions?: string[];
};

// dev-mode default until `loadMe` answers (and in unit tests)
const DEFAULT_ME: Me = { id: "usr_dev", email: "", org_id: "org_default", role: "admin", memberships: {} };

/** The session as state: components that must redraw when the user, organisation or role changes use `useMe`. */
export const useMe = create<{ me: Me; loaded: boolean }>(() => ({ me: DEFAULT_ME, loaded: false }));

/** The current session for code outside React (a live binding to the store's value; read-only). */
export let ME: Me = DEFAULT_ME;
useMe.subscribe((s) => { ME = s.me; });

export async function loadMe(): Promise<Me> {
  const me = await apiFetch<Me>("/me");
  // the language before the first page draws (HELP-12): the person's choice, else the organisation's default
  await setLocale(storedLocale() ?? me.locale);
  useMe.setState({ me, loaded: true });
  void applyPreferences(me.preferences);
  return me;
}

/** Whether only the operator console is open to them: an operator (OPS-7a) of an organisation that is closed, by
 * their own suspension or its deletion. The API refuses everything else. */
export function consoleOnly(me: Me): boolean {
  return Boolean(me.operator && me.org_closed);
}

/** The role that counts for what is in the current project: the project's, else the organisation's. */
export function projectRole(me: Me): Role {
  return me.project_role ?? me.role;
}

/** Remember the role in the project just chosen, and what it may do there. */
export function setProjectRole(role: Role | null | undefined, permissions?: string[] | null): void {
  useMe.setState((s) => ({ me: { ...s.me, project_role: role ?? undefined, project_permissions: permissions ?? undefined } }));
}

/** Whether they may do what `permission` covers in the current project; redraws when that changes. Unknown (dev
 * mode's first moment, unit tests): yes, the API checks every call. */
export function useMay(permission: string): boolean {
  return useMe((s) => s.me.project_permissions?.includes(permission) ?? true);
}

/** Remember the organisation's new name, for the places that show it (the Settings rail, the menus). */
export function setOrgName(name: string): void {
  useMe.setState((s) => ({ me: { ...s.me, org_names: { ...s.me.org_names, [s.me.org_id]: name } } }));
}

/** `can`, for components: redraws when the role changes. */
export function useCan(role: Role): boolean {
  return RANK[useMe((s) => projectRole(s.me))] >= RANK[role];
}

/** Whether the signed-in user's role in the current project is at least `role` (the API enforces the same rule). */
export function can(role: Role): boolean {
  return RANK[projectRole(ME)] >= RANK[role];
}

/** `canOrg`, for components: for the organisation's own pages (members, security, spending, audit log...). */
export function useCanOrg(role: Role): boolean {
  return RANK[useMe((s) => s.me.role)] >= RANK[role];
}

/** Whether the signed-in user's role in the organisation is at least `role`. */
export function canOrg(role: Role): boolean {
  return RANK[ME.role] >= RANK[role];
}

/** Whether the organisation role may do what `permission` covers (`GET /org/permissions`): a custom role may have
 * permissions above its base, or lack some of it. Before /me answers (dev mode, unit tests): admins may. */
export function hasPermission(me: Me, permission: string): boolean {
  return me.permissions ? me.permissions.includes(permission) : me.role === "admin";
}

/** Someone who only runs the apps shared with them (the `user` role, or a custom role without reading): the app
 * shows them Apps and nothing else (HELP-6). */
export function isRunOnly(me: Me): boolean {
  return !hasPermission(me, "workspace.read") && (me.permissions ? me.permissions.includes("apps.use") : me.role === "user");
}

/** `isRunOnly` for the signed-in person, outside React. */
export function runOnly(): boolean {
  return isRunOnly(ME);
}

/** `isRunOnly`, for components. */
export function useRunOnly(): boolean {
  return isRunOnly(useMe((s) => s.me));
}

/** Whether they only run apps here too: not when the current project gives them a role that reads its workflows. */
export function useAppsOnly(): boolean {
  return useMe((s) => isRunOnly(s.me) && !(s.me.project_permissions ?? []).includes("workspace.read"));
}

/** `hasPermission`, for components. */
export function usePermission(permission: string): boolean {
  return hasPermission(useMe((s) => s.me), permission);
}

/** A page of the current organisation in Matura's customer portal (`members`, or "" for its overview with SSO and
 * security settings); null outside Matura mode or when the API knows no portal. */
export function orgPortalUrl(page = ""): string | null {
  const base = portalUrl();
  if (base === null) return null;
  return (ME.portal_url ?? `${base.replace(/\/?$/, "/")}t/${encodeURIComponent(ME.org_id)}/`) + page;
}
