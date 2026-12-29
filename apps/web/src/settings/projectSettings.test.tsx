// @vitest-environment jsdom
/** Settings that had no test of their own: the sandbox, the models by purpose, SCIM and single sign-on groups. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { OrgSettingsOut } from "../api/generated";

type Init = { method?: string; json?: Record<string, unknown> };
const apiFetch = vi.hoisted(() => vi.fn<(path: string, init?: Init) => Promise<unknown>>());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
const { SandboxSettings } = await import("./SandboxSettings");
const { ModelDefaults } = await import("./ModelDefaults");
const { ScimSettings, scimBaseUrl } = await import("./ScimSettings");
const { rowsToRoles, SsoGroups } = await import("./SsoGroups");
const { DialogHost } = await import("../ui/dialog");
const { useMe } = await import("../api/session");

const as = (role: "admin" | "builder" | "viewer") => useMe.setState((s) => ({ me: { ...s.me, role } }));
let read: (path: string) => unknown;
let change: (path: string, init: Init) => unknown;
beforeEach(() => {
  as("admin");
  change = () => ({});
  apiFetch.mockImplementation(async (path, init) => (init?.method ? change(path, init) : read(path)));
});
afterEach(() => { cleanup(); apiFetch.mockReset(); as("admin"); });

const show = (ui: ReactNode) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><DialogHost />{ui}</MemoryRouter></QueryClientProvider>);
const press = (name: string | RegExp) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
const answer = async (name: string) => { const ask = await screen.findByRole("dialog"); await act(async () => { fireEvent.click(within(ask).getByRole("button", { name })); }); };
const sent = () => apiFetch.mock.calls.filter(([, i]) => i?.method).map(([p, i]) => [i!.method, p, i!.json]);
const fill = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("the sandbox", () => {
  const sandbox = (over: object = {}) => ({ mode: "docker", enforces_egress: true, applies_inject: false, refuses_egress: false, error: null, problems: [],
    policy: { egress: ["api.example.com"], timeout_s: 20, memory_mb: 256, inject: [{}] }, ...over });

  it("takes a host as pasted, once, and keeps the rules it does not show", async () => {
    read = () => sandbox();
    change = () => sandbox();
    show(<SandboxSettings />);
    await screen.findByText("api.example.com");
    for (const pasted of ["https://files.example.com/a/b", "files.example.com"]) { fill("host to allow", pasted); await press("Allow host"); }
    await press("remove api.example.com");
    fill(/Memory/, "1024");
    await press("Save sandbox settings");
    expect(sent()[0][2]).toEqual({ egress: ["files.example.com"], timeout_s: 20, memory_mb: 1024, inject: [{}] });
    expect(screen.getByText(/1 header rule\(s\)/)).toBeTruthy();
  });

  it("saves a host that was typed but not added yet: Save dropped it without a word", async () => {
    read = () => sandbox();
    change = () => sandbox();
    show(<SandboxSettings />);
    await screen.findByText("api.example.com");
    fill("host to allow", "https://files.example.com/a");
    await press("Save sandbox settings");
    expect((sent()[0][2] as Init["json"])!.egress).toEqual(["api.example.com", "files.example.com"]);
    expect((screen.getByLabelText("host to allow") as HTMLInputElement).value).toBe("");
  });

  it("offers no network where the server cannot hold code to the list, and lets a list be removed", async () => {
    read = () => sandbox({ mode: "subprocess", enforces_egress: false, refuses_egress: true });
    change = read;
    show(<SandboxSettings />);
    expect((await screen.findByTestId("egress-not-enforced")).textContent).toMatch(/refuses to run code while the list is there/);
    expect(screen.queryByLabelText("host to allow")).toBeNull();
    await press("Remove the list");
    await press("Save sandbox settings");
    expect((sent()[0][2] as Init["json"])!.egress).toEqual([]);
  });

  it("can be read by a viewer, and says a broken file will be replaced", async () => {
    as("viewer");
    read = () => sandbox({ error: "bad JSON", policy: null, problems: [{ code: "E700", message: "no such host" }] });
    show(<SandboxSettings />);
    expect((await screen.findByRole("alert")).textContent).toContain("bad JSON");
    expect((screen.getByLabelText(/Memory/) as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByLabelText("sandbox problems").textContent).toBe("E700: no such host");
  });
});

describe("models by purpose", () => {
  const out = { defaults: { judge: "openai:gpt-x", embedding: "builtin" }, resolved: [
    { purpose: "chat", model: "openai:gpt-x", origin: "the project" }, { purpose: "judge", model: null, origin: "", problem: "no key for OpenAI" }] };

  it("saves only what was chosen: the built-in embedding and an empty box are no choice", async () => {
    read = (path) => (path.endsWith("/model-defaults") ? out : []);
    change = () => out;
    show(<ModelDefaults />);
    expect(await screen.findByText("no key for OpenAI")).toBeTruthy();
    await waitFor(() => expect((screen.getByLabelText("default model for Judge evaluators") as HTMLSelectElement).value).toBe("openai:gpt-x"));
    await press("Save default models");
    expect(sent()).toEqual([["PUT", expect.stringMatching(/model-defaults$/), { judge: "openai:gpt-x", simulated_user: null, embedding: null }]]);
  });

  it("cannot be changed by a viewer", async () => {
    as("viewer");
    read = (path) => (path.endsWith("/model-defaults") ? out : []);
    show(<ModelDefaults />);
    await screen.findByText(/a builder or admin can change them/);
    expect(screen.queryByRole("button", { name: "Save default models" })).toBeNull();
  });
});

describe("provisioning (SCIM)", () => {
  it("asks before it replaces a token in use or switches off, not before the first one", async () => {
    let on = false;
    read = () => ({ available: true, enabled: on, prefix: "scim_ab", created_at: null, base_path: "/scim/v2" });
    change = () => { on = true; return { token: "scim_secret" }; };
    show(<ScimSettings />);
    fireEvent.click(await screen.findByRole("button", { name: "Create token" }));
    expect((await screen.findByTestId("new-scim-token")).textContent).toBe("scim_secret");
    fireEvent.click(await screen.findByRole("button", { name: "Replace token" }));
    await answer("Cancel");
    expect(sent()).toHaveLength(1);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    change = () => { on = false; return null; };
    await press("Switch off");
    await answer("Switch off");
    expect(sent()[1].slice(0, 2)).toEqual(["DELETE", "/org/scim/token"]);
    await screen.findByText(/^Off\./);
    expect(screen.queryByTestId("new-scim-token")).toBeNull(); // it no longer works
  });

  it("is an admin's, where the server has it", async () => {
    read = () => ({ available: false, enabled: false });
    show(<ScimSettings />);
    await waitFor(() => expect(apiFetch).toHaveBeenCalled());
    expect(screen.queryByRole("heading")).toBeNull();
    apiFetch.mockClear();
    cleanup();
    as("builder");
    show(<ScimSettings />);
    expect(apiFetch).not.toHaveBeenCalled();
    expect(scimBaseUrl("https://ac.example.com/", "/scim/v2")).toBe("https://ac.example.com/api/scim/v2");
  });
});

describe("single sign-on groups", () => {
  const data = (sso_groups: unknown, sso_groups_editable = true) => ({ sso_groups, sso_groups_editable }) as unknown as OrgSettingsOut;

  it("sends the table without blank rows, the last role of a repeated group, and nothing when it is empty", async () => {
    expect(rowsToRoles([{ group: " eng ", role: "viewer" }, { group: "", role: "admin" }, { group: "eng", role: "builder" }])).toEqual({ eng: "builder" });
    show(<SsoGroups data={data({ claim: "roles", unmatched: "remove", roles: { ops: "admin" } })} admin />);
    await press("Add group");
    fill("group 2", "eng");
    fill("role of group 2", "builder");
    await press("Save groups");
    await press("remove group 2");
    await press("remove group 1");
    await press("Save groups");
    expect(sent().map(([, , json]) => (json as Init["json"])!.sso_groups)).toEqual([{ claim: "roles", unmatched: "remove", roles: { ops: "admin", eng: "builder" } }, null]);
  });

  it("is shown only where people sign in that way, and changed only by an admin", () => {
    show(<SsoGroups data={data(null, false)} admin />);
    expect(screen.queryByRole("heading")).toBeNull();
    cleanup();
    show(<SsoGroups data={data({ roles: { ops: "admin" } })} admin={false} />);
    expect((screen.getByLabelText("group 1") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole("button")).toBeNull();
  });
});
