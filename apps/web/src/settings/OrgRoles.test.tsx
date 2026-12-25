// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PermissionOut, RoleOut } from "../api/generated";

const apiFetch = vi.hoisted(() => vi.fn());
let manage = true;
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../api/session", () => ({ usePermission: () => manage }));
vi.mock("../ui/dialog", () => ({ confirmDialog: vi.fn(async () => true), toast: vi.fn() }));

const { OrgRoles, basePermissions, grantsAndDenies, roleOptions } = await import("./OrgRoles");

afterEach(() => { cleanup(); apiFetch.mockReset(); manage = true; });

const p = (key: string, level: string, admin_only = false): PermissionOut =>
  ({ key, label: key, description: `may ${key}`, level, admin_only }) as PermissionOut;
const PERMS = [p("apps.use", "user"), p("workspace.read", "viewer"), p("inbox.decide", "reviewer"), p("run.start", "builder"),
  p("workflow.edit", "builder"), p("audit.read", "admin"), p("org.settings", "admin", true)];
const role = (key: string, kind: string, base: string, over: Partial<RoleOut> = {}): RoleOut =>
  ({ key, name: key, description: "", kind, base, grants: [], denies: [], permissions: [], members: 0, ...over }) as RoleOut;
const ROLES = [role("viewer", "builtin", "viewer"), role("admin", "builtin", "admin", { members: 1 }),
  role("operator", "custom", "viewer", { name: "Operator", grants: ["run.start"], permissions: ["apps.use", "workspace.read", "run.start"] })];

describe("roles: what a definition grants and denies", () => {
  it("starts from the base role's permissions", () => {
    expect([...basePermissions(PERMS, "viewer")]).toEqual(["apps.use", "workspace.read"]);
    expect(basePermissions(PERMS, "admin").size).toBe(PERMS.length);
  });
  it("keeps only the changes against the base", () => {
    const checked = new Set(["apps.use", "run.start"]);
    expect(grantsAndDenies(PERMS, "viewer", checked)).toEqual({ grants: ["run.start"], denies: ["workspace.read"] });
    expect(grantsAndDenies(PERMS, "viewer", basePermissions(PERMS, "viewer"))).toEqual({ grants: [], denies: [] });
  });
  it("lists every role for a picker, naming a custom role's base", () => {
    expect(roleOptions(ROLES)).toEqual([
      { key: "viewer", label: "viewer" }, { key: "admin", label: "admin" }, { key: "operator", label: "Operator (viewer)" },
    ]);
    expect(roleOptions(undefined).map((r) => r.key)).toEqual(["user", "viewer", "reviewer", "builder", "admin"]);
    expect(roleOptions(undefined, false).map((r) => r.key)).not.toContain("user");
  });
});

async function renderIt() {
  apiFetch.mockImplementation(async (path: string, init?: { method?: string }) => {
    if (init?.method) return role("auditors", "custom", "viewer", { name: "Auditors" });
    return path === "/org/permissions" ? PERMS : ROLES;
  });
  await act(async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><OrgRoles /></QueryClientProvider>);
  });
}

describe("Settings › Organisation › Roles", () => {
  it("defines a role from a base, sending only what changes", async () => {
    await renderIt();
    expect(await screen.findByText("+ run.start")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "New role" }));
    fireEvent.change(screen.getByLabelText("role key"), { target: { value: "auditors" } });
    fireEvent.change(screen.getByLabelText("role name"), { target: { value: "Auditors" } });
    expect((screen.getByLabelText("org.settings") as HTMLInputElement).disabled).toBe(true);  // admins only
    fireEvent.click(screen.getByLabelText("audit.read"));
    fireEvent.click(screen.getByLabelText("apps.use"));
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/roles", { method: "POST", json: {
      name: "Auditors", description: "", grants: ["audit.read"], denies: ["apps.use"], key: "auditors", base: "viewer",
    } });
  });

  it("edits a custom role, keeping its base", async () => {
    await renderIt();
    fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
    expect((screen.getByLabelText("base role") as HTMLSelectElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("run.start"));
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
    expect(apiFetch).toHaveBeenCalledWith("/org/roles/operator", { method: "PUT", json: {
      name: "Operator", description: "", grants: [], denies: [],
    } });
  });

  it("is read-only without the right to manage members", async () => {
    manage = false;
    await renderIt();
    await screen.findByText("+ run.start");
    expect(screen.queryByRole("button", { name: "New role" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  });
});
