import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./client", () => ({ apiFetch: vi.fn() }));
vi.mock("./auth", () => ({ portalUrl: () => null }));

import { apiFetch } from "./client";
import { can, hasPermission, isRunOnly, loadMe, ME, useMe, type Me } from "./session";

describe("session state", () => {
  beforeEach(() => vi.mocked(apiFetch).mockReset());

  it("starts as the dev admin until /me answers", () => {
    expect(useMe.getState().loaded).toBe(false);
    expect(can("admin")).toBe(true);
  });

  it("loadMe updates the store and the ME binding together", async () => {
    vi.mocked(apiFetch).mockResolvedValue({ id: "u1", email: "a@b.c", org_id: "o1", role: "viewer", memberships: {} });
    await loadMe();
    expect(useMe.getState().loaded).toBe(true);
    expect(ME.id).toBe("u1");
    expect(can("builder")).toBe(false);
    expect(can("viewer")).toBe(true);
  });

  it("subscribers hear about a role change", async () => {
    const seen: string[] = [];
    const off = useMe.subscribe((s) => seen.push(s.me.role));
    vi.mocked(apiFetch).mockResolvedValue({ id: "u1", email: "", org_id: "o2", role: "builder", memberships: {} });
    await loadMe();
    off();
    expect(seen).toEqual(["builder"]);
  });
});

describe("what an organisation role may do", () => {
  const me = (role: string, permissions?: string[]) => ({ id: "u", email: "", org_id: "o", role, memberships: {}, permissions }) as unknown as Me;

  it("is what /me lists; without a list only admins may", () => {
    expect(hasPermission(me("viewer", ["audit.read"]), "audit.read")).toBe(true);
    expect(hasPermission(me("admin", ["audit.read"]), "members.manage")).toBe(false); // a custom role that lacks it
    expect([hasPermission(me("admin"), "audit.read"), hasPermission(me("builder"), "audit.read")]).toEqual([true, false]);
  });

  it("someone who may run apps and not read the workspace sees the apps only", () => {
    expect(isRunOnly(me("viewer", ["apps.use"]))).toBe(true);
    expect(isRunOnly(me("viewer", ["apps.use", "workspace.read"]))).toBe(false);
    expect(isRunOnly(me("viewer", []))).toBe(false);
    expect([isRunOnly(me("user")), isRunOnly(me("viewer")), isRunOnly(me("admin"))]).toEqual([true, false, false]);
  });
});
