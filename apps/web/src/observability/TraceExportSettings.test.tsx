// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type Init = { method?: string; json?: Record<string, unknown> };
const apiFetch = vi.hoisted(() => vi.fn<(path: string, init?: Init) => Promise<unknown>>());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
const { TraceExportSettings } = await import("./TraceExportSettings");
const { useMe } = await import("../api/session");

const kinds = ["langfuse", "phoenix", "datadog", "otlp"];
const out = (config: unknown, missing: string[] = []) => ({
  config, missing_secrets: missing, defaults: { langfuse: "https://cloud.langfuse.com" }, guides: Object.fromEntries(kinds.map((k) => [k, `about ${k}`])) });
const langfuse = { kind: "langfuse", endpoint: "", public_key: { $secret: "PK" }, secret_key: { $secret: "SK" }, include_content: false };
const as = (role: "admin" | "builder") => useMe.setState((s) => ({ me: { ...s.me, role } }));

/** The server: answers a GET with `config`, and each change with what `change` says. */
function server(config: unknown, change: (init: Init, path: string) => unknown = () => out(config)) {
  apiFetch.mockImplementation(async (path, init) => (init?.method ? change(init, path) : out(config, ["SK"])));
}
const show = async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><TraceExportSettings /></QueryClientProvider>);
  return (await screen.findByLabelText("Destination")) as HTMLSelectElement;
};
const press = (name: string) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
const sent = () => apiFetch.mock.calls.filter(([, i]) => i?.method).map(([, i]) => [i!.method, i!.json]);
const fill = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

beforeEach(() => as("admin"));
afterEach(() => { cleanup(); apiFetch.mockReset(); as("admin"); });

describe("where traces go", () => {
  it("shows what is saved, names a missing secret, and sends only the settings of the destination picked", async () => {
    server(langfuse);
    const kind = await show();
    expect(kind.value).toBe("langfuse");
    expect((screen.getByLabelText(/public key/) as HTMLInputElement).value).toBe("PK");
    expect(screen.getByText("Add these under Secrets: SK")).toBeTruthy();
    fireEvent.change(kind, { target: { value: "phoenix" } });
    expect(screen.queryByText(/Add these under Secrets/)).toBeNull(); // about the other one
    expect(screen.queryByRole("button", { name: "Send a test trace" })).toBeNull(); // not saved yet
    fill("Address", " http://phoenix.example.com ");
    fill(/API key/, " PHX ");
    await press("Save");
    expect(sent()).toEqual([["PUT", { kind: "phoenix", endpoint: "http://phoenix.example.com", include_content: false,
      public_key: null, secret_key: null, api_key: { $secret: "PHX" }, headers: {} }]]);
  });

  it("keeps the headers set through the API, which it does not show", async () => {
    server({ kind: "otlp", endpoint: "https://otel.example.com", headers: { "x-tenant": "a", Authorization: { $secret: "OLD" } } }, (init) => out(init.json));
    await show();
    fill(/Authorization header/, "NEW");
    await press("Save");
    await screen.findByText("Saved");
    fill(/Authorization header/, "");
    await press("Save");
    expect(sent().map(([, json]) => (json as Init["json"])!.headers)).toEqual([{ "x-tenant": "a", Authorization: { $secret: "NEW" } }, { "x-tenant": "a" }]);
  });

  it("says when turning it off failed: traces still leave the server", async () => {
    server(langfuse, () => { throw new Error("the database is away"); });
    fireEvent.change(await show(), { target: { value: "" } });
    await press("Turn off");
    expect((await screen.findByRole("alert")).textContent).toBe("the database is away");
  });

  it("tells a test that was refused from one that arrived", async () => {
    server(langfuse, () => ({ ok: false, detail: "401 from Langfuse" }));
    await show();
    await press("Send a test trace");
    expect((await screen.findByRole("status")).className).toContain("error-text");
  });

  it("can be read, not changed, without the admin role", async () => {
    as("builder");
    server(langfuse);
    expect((await show()).disabled).toBe(true);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(/Only an admin/)).toBeTruthy();
  });

  it("says that the settings could not be read, not nothing", async () => {
    apiFetch.mockRejectedValue(new Error("no such project"));
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><TraceExportSettings /></QueryClientProvider>);
    expect(await screen.findByText(/no such project/)).toBeTruthy();
  });
});
