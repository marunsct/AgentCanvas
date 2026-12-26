// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
const setOrgName = vi.hoisted(() => vi.fn());
vi.mock("../api/session", () => ({ useCan: () => true, useCanOrg: () => true, setOrgName }));
vi.mock("./EnvironmentRules", () => ({ EnvironmentRules: () => null }));
vi.mock("./SsoGroups", () => ({ SsoGroups: () => null }));
vi.mock("./ScimSettings", () => ({ ScimSettings: () => null }));

const { OrgSettings } = await import("./OrgSettings");
const { OrgLimits } = await import("./OrgLimits");

afterEach(() => { cleanup(); apiFetch.mockReset(); });

describe("Settings › Organisation › General", () => {
  it("saving one card keeps what is typed and not saved in the other, both ways", async () => {
    let stored = { name: "Acme", name_editable: true, retention_days: null as number | null, effective_retention_days: 90,
      environments: null, offered_environments: ["dev", "prod"], limits: { own: {} as Record<string, unknown>, server: {}, effective: {} } };
    apiFetch.mockImplementation(async (_path: string, init?: { json?: { limits?: object; name?: string; retention_days?: number | null } }) => {
      const { limits, ...rest } = init?.json ?? {};
      stored = { ...stored, ...rest, limits: { ...stored.limits, own: { ...stored.limits.own, ...limits } } };
      return structuredClone(stored);
    });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><OrgSettings /><OrgLimits /></QueryClientProvider>);
    const name = await screen.findByLabelText("organisation name") as HTMLInputElement;
    const runs = screen.getByLabelText("Runs at once") as HTMLInputElement;
    const press = (label: string) => act(async () => { fireEvent.click(screen.getByRole("button", { name: label })); });

    fireEvent.change(name, { target: { value: "Acme Ltd" } });
    fireEvent.change(runs, { target: { value: "4" } });
    await press("Save limits");
    expect(name.value).toBe("Acme Ltd");
    fireEvent.change(runs, { target: { value: "7" } });
    await press("Save");
    expect(stored.name).toBe("Acme Ltd");
    expect(setOrgName).toHaveBeenCalledWith("Acme Ltd"); // the rail and the menus show it without a reload
    expect(runs.value).toBe("7");
    expect(stored.limits.own).toEqual({ max_concurrent_runs: 4 });
  });
});
