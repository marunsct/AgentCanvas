// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const calls: { path: string; init?: { method?: string; json?: Record<string, unknown> } }[] = [];
let admin = true;
let enabled = true;

const summary = (id: string, title: string, auth: string, over: Record<string, unknown> = {}) => ({
  id, title, auth, description: `${title} things.`, category: "Apps", icon: "x", docs: null, knowledge: false, triggers: [],
  actions: [{ name: "list", title: "List", effect: "read" }, { name: "post", title: "Post", effect: "write" }],
  org: { enabled, params: {}, has_client: false }, connection: { you: null, service: null }, ...over,
});
const detail = (id: string, title: string, auth: string, over: Record<string, unknown> = {}) => ({
  ...summary(id, title, auth, over), scopes: auth === "oauth2" ? ["chat:write", "channels:read"] : [], auth_help: "Make an app at the provider with the scopes listed here.", allowed_hosts: [`api.${id}.test`],
  redirect_uri: auth === "oauth2" ? "https://canvas.test/v1/connections/callback" : null, trigger_details: [],
  action_details: [{ name: "list", title: "List", effect: "read", description: "Lists them." }],
  params: id === "airtable" ? [{ name: "base", title: "Base", description: "Your base", example: "app123", required: true }] : [],
});

vi.mock("../api/session", () => ({ useCanOrg: () => admin }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn(), confirmDialog: vi.fn(async () => true) }));
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: Record<string, unknown> }) => {
    calls.push({ path, init });
    if (path === "/connectors") return { enabled: true, connectors: [summary("slack", "Slack", "oauth2"), summary("airtable", "Airtable", "api_key", { connection: { you: "active", service: null } }), summary("pets", "Petstore", "api_key", { custom: true })] };
    if (path === "/connectors/pets") return detail("pets", "Petstore", "api_key", { custom: true });
    if (path === "/org/connectors/from-openapi") return { connector: detail("pets", "Petstore", "api_key", { custom: true }), warnings: ["the key goes in the address"], skipped: ["PUT /photo: its body is image/png"] };
    if (path === "/connectors/slack") return detail("slack", "Slack", "oauth2");
    if (path === "/connectors/airtable") return detail("airtable", "Airtable", "api_key", { connection: { you: "active", service: null } });
    if (path === "/connectors/slack/authorize") return { authorization_url: "https://slack.test/oauth?state=s", host: "slack.com", issuer_host: "slack.com" };
    if (path.endsWith("/test")) return { ok: false, detail: "the app refused the key" };
    return {};
  }),
}));

const { ConnectorsSettings } = await import("./ConnectorsSettings");
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ConnectorsSettings /></MemoryRouter></QueryClientProvider>);

beforeEach(() => { calls.length = 0; admin = true; enabled = true; });
afterEach(cleanup);

describe("Settings › Connectors", () => {
  it("lets an admin switch an app on and enter its OAuth client, never showing the secret", async () => {
    enabled = false;
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Set up: Slack" }));
    expect(await screen.findByText("https://canvas.test/v1/connections/callback")).toBeTruthy();
    // the help says "the scopes listed here": they are
    expect([...screen.getByRole("list", { name: "Scopes Slack needs" }).querySelectorAll("li")].map((li) => li.textContent)).toEqual(["chat:write", "channels:read"]);
    fireEvent.click(screen.getByLabelText("Slack switched on"));
    await waitFor(() => expect(calls.find((c) => c.init?.method === "PUT")?.init?.json).toEqual({ enabled: true }));
    fireEvent.change(screen.getByLabelText("client id"), { target: { value: "cid" } });
    fireEvent.change(screen.getByLabelText("client secret"), { target: { value: "shh" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.filter((c) => c.path === "/org/connectors/slack").at(-1)?.init?.json).toEqual({ client_id: "cid", client_secret: "shh" }));
    expect(document.body.textContent).not.toContain("shh");
  });

  it("switches an app on with the settings typed and not saved yet", async () => {
    enabled = false;
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Set up: Airtable" }));
    fireEvent.change(await screen.findByLabelText("Base"), { target: { value: " app42 " } });
    fireEvent.click(screen.getByLabelText("Airtable switched on"));
    await waitFor(() => expect(calls.find((c) => c.init?.method === "PUT")?.init?.json).toEqual({ enabled: true, params: { base: "app42" } }));
  });

  it("sends an http address as an address, so that the server says it must be https", async () => {
    show();
    fireEvent.change(await screen.findByLabelText("connector id"), { target: { value: "pets" } });
    fireEvent.change(screen.getByLabelText("OpenAPI document or address"), { target: { value: "http://pets.test/openapi.json" } });
    fireEvent.click(screen.getByRole("button", { name: "Make the connector" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/org/connectors/from-openapi")?.init?.json).toEqual({ id: "pets", url: "http://pets.test/openapi.json" }));
  });

  it("saves an app's settings", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Connect and test: Airtable" }));
    fireEvent.change(await screen.findByLabelText("Base"), { target: { value: " app9 " } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/org/connectors/airtable")?.init?.json).toEqual({ params: { base: "app9" } }));
  });

  it("lets a member connect with a sign-in, and says when an app is not switched on", async () => {
    admin = false;
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign, pathname: "/settings/connectors", search: "" });
    show();
    expect((await screen.findByTestId("connector-slack")).textContent).toContain("You: not connected");
    fireEvent.click(screen.getByRole("button", { name: "Connect and test: Slack" }));
    expect(screen.queryByLabelText("Slack switched on")).toBeNull(); // members cannot switch it on
    fireEvent.click(await screen.findByRole("button", { name: "Connect your Slack account" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://slack.test/oauth?state=s"));
    expect(calls.find((c) => c.path === "/connectors/slack/authorize")?.init?.json).toEqual({ service: false, return_to: "/settings/connectors" });
    expect(screen.queryByRole("button", { name: /service account/ })).toBeNull(); // the service account is an admin's
    vi.unstubAllGlobals();
  });

  it("lets an admin make the organisation's own connector from an OpenAPI address or document, and remove it", async () => {
    show();
    expect((await screen.findByTestId("connector-pets")).textContent).toContain("your own");
    expect(screen.getByTestId("connector-slack").textContent).not.toContain("your own");
    fireEvent.change(screen.getByLabelText("connector id"), { target: { value: "pets" } });
    fireEvent.change(screen.getByLabelText("OpenAPI document or address"), { target: { value: " https://pets.test/openapi.json " } });
    fireEvent.change(screen.getByLabelText("operations"), { target: { value: "listPets, createPet," } });
    fireEvent.click(screen.getByRole("button", { name: "Make the connector" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/org/connectors/from-openapi")?.init?.json).toEqual({
      id: "pets", url: "https://pets.test/openapi.json", operations: ["listPets", "createPet"] }));
    expect((await screen.findByLabelText("what to review")).textContent).toContain("Left out: PUT /photo");
    fireEvent.change(screen.getByLabelText("OpenAPI document or address"), { target: { value: "openapi: 3.1.0" } });
    fireEvent.change(screen.getByLabelText("operations"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Make the connector" }));
    await waitFor(() => expect(calls.filter((c) => c.path === "/org/connectors/from-openapi").at(-1)?.init?.json).toEqual({ id: "pets", document: "openapi: 3.1.0" }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove Petstore" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/org/connectors/pets" && c.init?.method === "DELETE")).toBeTruthy());
  });

  it("does not offer members the import or removal", async () => {
    admin = false;
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Connect and test: Petstore" }));
    await screen.findByText(/has not switched Petstore on|What it can do/);
    expect(screen.queryByLabelText("connector id")).toBeNull();
    expect(screen.queryByRole("button", { name: "Remove Petstore" })).toBeNull();
  });

  it("says where to make an API key, and with what", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Connect and test: Airtable" }));
    expect(await screen.findAllByText(/Make an app at the provider/)).toHaveLength(1);
  });

  it("takes an API key, and a test says what went wrong", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Connect and test: Airtable" }));
    fireEvent.change(await screen.findByLabelText("your Airtable account API key"), { target: { value: " pat_1 " } });
    fireEvent.click(screen.getAllByRole("button", { name: "Replace" })[0]);
    await waitFor(() => expect(calls.find((c) => c.path === "/connectors/airtable/credentials")?.init?.json).toEqual({ service: false, api_key: "pat_1" }));
    fireEvent.click(screen.getByRole("button", { name: "Test your Airtable account" }));
    expect((await screen.findByRole("status")).textContent).toBe("Failed: the app refused the key");
  });
});
