// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RegistryServer } from "../api/generated";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("./Canvas", () => ({ addElement: vi.fn() }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn() }));

const { RegistryBrowser, presetFor, blockName, nextStep } = await import("./RegistryBrowser");
const { addElement } = await import("./Canvas");
const { toast } = await import("../ui/dialog");

const server = (over: Partial<RegistryServer> = {}): RegistryServer => ({
  name: "com.paypal.mcp/mcp", title: "PayPal", description: "Payments.", version: "1.0.0", publisher: "com.paypal.mcp",
  own_domain: true, url: "https://mcp.paypal.com/mcp", host: "mcp.paypal.com", headers: [], approved: true, ...over,
});

afterEach(() => { cleanup(); apiFetch.mockReset(); vi.mocked(addElement).mockReset(); vi.mocked(toast).mockReset(); });

function show(onClose = vi.fn()) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <RegistryBrowser onClose={onClose} /></QueryClientProvider>);
  return onClose;
}

describe("the block a registry server becomes", () => {
  it("signs in when the server says so, reads a secret for a key, and is plain otherwise", () => {
    const oauth = presetFor(server(), { auth: "oauth", client: "automatic", ready: true });
    expect(oauth.preset).toEqual({ name: "paypal", config: { transport: "http", url: "https://mcp.paypal.com/mcp", oauth: { identity: "starter" } } });
    const keyed = presetFor(server({ title: "Acme CRM", headers: [{ name: "X-Api-Key", required: true, secret: true }] }), { auth: "header", headers: ["Authorization"] });
    expect(keyed.preset.config?.headers).toEqual({ "X-Api-Key": { $secret: "ACME_CRM_X_API_KEY" }, Authorization: { $secret: "ACME_CRM_AUTHORIZATION" } });
    expect(keyed.secrets).toEqual(["ACME_CRM_X_API_KEY", "ACME_CRM_AUTHORIZATION"]);
    const optional = presetFor(server({ headers: [{ name: "X-Trace", required: false, secret: false }] }), { auth: "none" });
    expect(optional.preset.config).toEqual({ transport: "http", url: "https://mcp.paypal.com/mcp" });
    expect(blockName({ title: "", name: "io.github.x/My-Tool!" })).toBe("my_tool");
    expect(nextStep({ auth: "oauth", ready: false }, [])).toContain("An admin enters");
  });
});

describe("Browse the MCP registry", () => {
  it("lists servers with who published them, and adds one after asking how it signs in", async () => {
    apiFetch.mockImplementation(async (path: string) => {
      if (path.startsWith("/mcp-registry?")) {
        return { mode: "open", policy: "block", source: "registry.modelcontextprotocol.io", next_cursor: null,
          servers: [server(), server({ name: "io.github.eve/pay", title: "Pay clone", publisher: "io.github.eve", own_domain: false, approved: false })] };
      }
      if (path === "/mcp-registry/probe") return { auth: "oauth", client: "automatic", ready: true };
      throw new Error(path);
    });
    const onClose = show();
    const paypal = await screen.findByTestId("registry-com.paypal.mcp/mcp");
    expect(paypal.textContent).toContain("com.paypal.mcp");
    expect(paypal.textContent).toContain("on the publisher's own domain");
    const clone = screen.getByTestId("registry-io.github.eve/pay");
    expect(clone.textContent).toContain("not approved");
    expect((screen.getByRole("button", { name: "Add Pay clone" }) as HTMLButtonElement).disabled).toBe(true); // the list blocks
    fireEvent.click(screen.getByRole("button", { name: "Add PayPal" }));
    await waitFor(() => expect(addElement).toHaveBeenCalledWith("mcp.server", undefined, expect.objectContaining({ name: "paypal" })));
    expect(apiFetch).toHaveBeenCalledWith("/mcp-registry/probe", { method: "POST", json: { url: "https://mcp.paypal.com/mcp" } });
    expect(vi.mocked(toast).mock.calls[0][0]).toContain("Connect");
    expect(onClose).toHaveBeenCalled();
  });

  it("lets a server the list only warns about be added, and says why nothing is listed when off", async () => {
    apiFetch.mockResolvedValueOnce({ mode: "open", policy: "warn", servers: [server({ approved: false })] });
    show();
    const add = await screen.findByRole("button", { name: "Add PayPal" });
    expect((add as HTMLButtonElement).disabled).toBe(false);
    cleanup();
    apiFetch.mockResolvedValueOnce({ mode: "off", reason: "the MCP registry is switched off for this organisation", servers: [] });
    show();
    expect((await screen.findByTestId("registry-reason")).textContent).toContain("switched off");
  });

  it("offers Add anyway when the server cannot be asked", async () => {
    apiFetch.mockImplementation(async (path: string) => {
      if (path.startsWith("/mcp-registry?")) return { mode: "open", policy: "block", servers: [server()] };
      throw new Error("cannot reach mcp.paypal.com");
    });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Add PayPal" }));
    expect((await screen.findByRole("alert")).textContent).toContain("cannot reach");
    fireEvent.click(screen.getByRole("button", { name: "Add anyway" }));
    expect(addElement).toHaveBeenCalledWith("mcp.server", undefined, { name: "paypal", config: { transport: "http", url: "https://mcp.paypal.com/mcp" } });
  });

  it("asks the server again as the search changes, and pages with More", async () => {
    apiFetch.mockImplementation(async (path: string) => {
      const q = new URLSearchParams(path.split("?")[1]);
      if (q.get("cursor") === "c2") return { mode: "open", policy: "block", servers: [server({ name: "com.b/two", title: "Two" })], next_cursor: null };
      return { mode: "open", policy: "block", servers: [server({ name: `com.a/${q.get("search") || "one"}`, title: q.get("search") || "One" })], next_cursor: "c2" };
    });
    show();
    await screen.findByTestId("registry-com.a/one");
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    await screen.findByTestId("registry-com.b/two");
    fireEvent.change(screen.getByLabelText("Search the registry"), { target: { value: "crm" } });
    await screen.findByTestId("registry-com.a/crm", {}, { timeout: 2000 });
    expect(apiFetch).toHaveBeenCalledWith("/mcp-registry?search=crm&cursor=");
  });
});
