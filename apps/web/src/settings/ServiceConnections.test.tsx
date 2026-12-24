// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ServiceConnectionOut, UsableConnectionOut } from "../api/generated";

const calls: { path: string; method: string; json?: unknown }[] = [];
let list: ServiceConnectionOut[] = [];
let usable: UsableConnectionOut[] = [];
let asked: { title: string; body: React.ReactNode } | null = null;
const conn = (id: string, name: string, over: Partial<ServiceConnectionOut> = {}): ServiceConnectionOut => ({
  id, name, environment: null, is_default: false, status: "active", all_projects: true, projects: [],
  created_at: "2027-01-04T09:00:00Z", updated_at: "2027-01-04T09:00:00Z", used_by: [], ...over,
});
const use = { project_id: "prj_a", project: "Support", workflow_id: "wf_1", workflow: "Triage", environment: "prod" };

vi.mock("../ui/dialog", () => ({
  toast: vi.fn(), confirmDialog: vi.fn(async (q: { title: string; body: React.ReactNode }) => { asked = q; return true; }),
}));
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    calls.push({ path, method: init?.method ?? "GET", json: init?.json });
    if (path === "/projects") return [{ id: "prj_a", name: "Support" }, { id: "prj_b", name: "Sales" }];
    if (path === "/org/settings") return { offered_environments: ["dev", "prod"] };
    if (path === "/org/connectors/gmail/connections") return list;
    if (path.endsWith("/connector-connections")) return usable;
    if (path.endsWith("/authorize")) return { authorization_url: "https://accounts.test/o", host: "google.com", issuer_host: "google.com" };
    if (path.endsWith("/test")) return { ok: true, detail: "support@acme.test" };
    return {};
  }),
}));

const { ServiceConnections } = await import("./ServiceConnections");
const { ConnectionSelect, NamedConnection } = await import("./ConnectionPicker");
const wrap = (node: React.ReactNode) => render(
  <MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider></MemoryRouter>);
const show = (auth: string) => wrap(<ServiceConnections id="gmail" title="Gmail" auth={auth} first={<p>the first one</p>} />);
const sent = (method: string) => calls.filter((c) => c.method === method);

beforeEach(() => { calls.length = 0; list = []; usable = []; asked = null; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("the organisation's connections to an app (FIX-12)", () => {
  it("shows what makes the first one while there is none", async () => {
    show("api_key");
    expect(await screen.findByText("the first one")).toBeTruthy();
  });

  it("adds a further one with a name, for some projects and one environment", async () => {
    list = [conn("c1", "Default", { is_default: true })];
    show("api_key");
    fireEvent.click(await screen.findByRole("button", { name: "Add another connection" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: " Sales " } });
    await screen.findByRole("option", { name: "Only prod" });
    fireEvent.change(screen.getByLabelText("Environment"), { target: { value: "prod" } });
    fireEvent.change(screen.getByLabelText("Projects"), { target: { value: "some" } });
    fireEvent.change(screen.getByLabelText("API key"), { target: { value: "k-1" } });
    const connect = screen.getByRole("button", { name: "Connect" }) as HTMLButtonElement;
    expect(connect.disabled).toBe(true); // no project chosen yet: nobody could use it
    fireEvent.click(await screen.findByLabelText("Sales"));
    fireEvent.click(connect);
    await waitFor(() => expect(sent("PUT")).toEqual([{ path: "/connectors/gmail/credentials", method: "PUT",
      json: { service: true, name: "Sales", environment: "prod", project_ids: ["prj_b"], api_key: "k-1" } }]));
  });

  it("signs in for a new one, and again for the very one that expired", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign, pathname: "/settings/connectors", search: "" });
    list = [conn("c1", "Default", { is_default: true }), conn("c2", "Sales", { status: "reconnect" })];
    show("oauth2");
    fireEvent.click(await screen.findByRole("button", { name: "Reconnect Sales" }));
    await waitFor(() => expect(sent("POST").at(-1)?.json).toEqual({ service: true, connection_id: "c2", return_to: "/settings/connectors" }));
    fireEvent.click(screen.getByRole("button", { name: "Add another connection" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Support" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in at the app" }));
    await waitFor(() => expect(sent("POST").at(-1)?.json).toEqual({ service: true, name: "Support", return_to: "/settings/connectors" }));
  });

  it("changes only what was changed, makes another the default, and tests that one", async () => {
    list = [conn("c1", "Default", { is_default: true }), conn("c2", "Sales", { all_projects: false, projects: [{ id: "prj_b", name: "Sales" }] })];
    show("api_key");
    const row = within(await screen.findByTestId("connection-c2"));
    fireEvent.click(row.getByRole("button", { name: "Change Sales" }));
    fireEvent.change(row.getByLabelText("Projects"), { target: { value: "all" } });
    fireEvent.click(row.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent("PATCH").at(-1)).toEqual({ path: "/org/connectors/gmail/connections/c2", method: "PATCH", json: { all_projects: true } }));
    fireEvent.click(row.getByRole("button", { name: "Make Sales the default" }));
    await waitFor(() => expect(sent("PATCH").at(-1)?.json).toEqual({ is_default: true }));
    fireEvent.click(row.getByRole("button", { name: "Test Sales" }));
    expect((await row.findByRole("status")).textContent).toBe("Works: support@acme.test");
    expect(sent("POST").at(-1)?.json).toEqual({ service: true, connection_id: "c2" });
  });

  it("lists what uses a connection before it is removed", async () => {
    list = [conn("c1", "Default", { is_default: true, used_by: [
      { ...use, kind: "deployment", named: true }, { ...use, kind: "trigger", workflow: "Inbox", named: false }] }), conn("c2", "Sales")];
    show("api_key");
    fireEvent.click(await screen.findByRole("button", { name: "Remove Default" }));
    await waitFor(() => expect(sent("DELETE")).toEqual([{ path: "/org/connectors/gmail/connections/c1", method: "DELETE", json: undefined }]));
    expect(asked?.title).toBe("Remove the connection “Default”?");
    const { container } = render(<>{asked?.body}</>);
    expect(container.textContent).toContain("Triage, published to prod (Support)");
    expect(container.textContent).toContain("Inbox, an app trigger (Support) (names none: gets the default)");
    expect(container.textContent).toContain("What chooses it by name is refused");
    expect(container.textContent).toContain("then uses the one that is left");
  });
});

describe("choosing a connection by name", () => {
  const u = (name: string, over: Partial<UsableConnectionOut> = {}): UsableConnectionOut =>
    ({ connector: "gmail", name, environments: null, is_default: false, status: "active", ...over });

  it("offers nothing while there is one, and the names once there are more", async () => {
    usable = [u("Default", { is_default: true })];
    const { container } = wrap(<ConnectionSelect connector="gmail" value="" onChange={vi.fn()} />);
    await waitFor(() => expect(calls.length).toBe(1));
    expect(container.querySelector("select")).toBeNull();
    cleanup();
    usable = [u("Default", { is_default: true }), u("Sales", { environments: ["prod"] }), { ...u("Other app"), connector: "slack" }];
    const onChange = vi.fn();
    wrap(<ConnectionSelect connector="gmail" value="" onChange={onChange} />);
    const select = await screen.findByLabelText("service connection");
    expect([...select.querySelectorAll("option")].map((o) => o.textContent)).toEqual(["The default one", "Default · default", "Sales (prod only)"]);
    fireEvent.change(select, { target: { value: "Sales" } });
    expect(onChange).toHaveBeenCalledWith("Sales");
  });

  it("says when the one that is named may not be used here", async () => {
    usable = [u("Default", { is_default: true })];
    wrap(<><ConnectionSelect connector="gmail" value="Gone" onChange={vi.fn()} /><NamedConnection connector="gmail" title="Gmail" name="Gone" /></>);
    expect(await screen.findByRole("option", { name: "Gone (not one this project may use)" })).toBeTruthy();
    expect(screen.getByRole("note").textContent).toContain("This project may not use a connection “Gone” to Gmail");
  });
});
