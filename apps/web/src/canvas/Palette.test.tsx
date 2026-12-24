// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const connectors = [
  { id: "github", name: "GitHub", category: "Developer", description: "Repos.", config: { url: "https://x" }, local: false },
  { id: "slack", name: "Slack", category: "Productivity", description: "Chat.", config: { transport: "stdio" }, local: true },
  {
    id: "playwright", name: "Browser", category: "Web", description: "A browser.", config: { transport: "stdio" },
    local: true, sandboxable: true,
  },
];
vi.mock("../api/queries", () => ({
  useNodeTypes: () => ({ data: [], isLoading: false }),
  useWorkspaceCatalog: () => ({ data: undefined }),
  useMcpConnectors: () => ({ data: connectors }),
  useSetup: () => ({ data: undefined }),
}));
vi.mock("./Canvas", () => ({ addElement: vi.fn(), DND_MIME: "x", manifestCache: new Map(), projectModel: { current: null } }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: () => new Promise(() => undefined) }));
const apps = [
  { id: "github", title: "GitHub", category: "Engineering", description: "Issues. More.", org: { enabled: true }, connection: { you: "active" } },
  { id: "slack", title: "Slack", category: "Chat", description: "Messages.", org: { enabled: true }, connection: { you: null } },
  { id: "airtable", title: "Airtable", category: "Data", description: "Tables.", org: { enabled: false }, connection: {} },
];
vi.mock("../settings/businessConnectors", () => ({ useBusinessConnectors: () => ({ data: { enabled: true, connectors: apps } }) }));

const { Palette } = await import("./Palette");
const { addElement } = await import("./Canvas");

afterEach(cleanup);

describe("the connector gallery", () => {
  it("says which connectors start a program and which of those also run in the sandbox", () => {
    render(<Palette />);
    expect(screen.getByTestId("palette-connector-github").textContent).not.toContain("starts a program");
    expect(screen.getByTestId("palette-connector-slack").textContent).toContain("· starts a program");
    expect(screen.getByTestId("palette-connector-slack").textContent).not.toContain("sandbox");
    expect(screen.getByTestId("palette-connector-playwright").textContent).toContain("also in the sandbox");
  });
});

describe("business apps (COMP-3)", () => {
  it("offers each app the organisation switched on as a Business app block with the app chosen", () => {
    render(<Palette />);
    expect(screen.getByTestId("palette-app-github").textContent).toContain("Issues. · plug into an agent's tools");
    expect(screen.getByTestId("palette-app-slack").textContent).toContain("connect your account in Settings");
    expect(screen.queryByTestId("palette-app-airtable")).toBeNull(); // not switched on
    fireEvent.doubleClick(screen.getByTestId("palette-app-slack"));
    expect(addElement).toHaveBeenCalledWith("connector.app", undefined, { name: "slack", config: { connector: "slack" } });
  });
});

describe("the MCP registry", () => {
  it("opens beside the gallery from Browse the MCP registry", async () => {
    const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, queryFn: () => new Promise(() => undefined) } } });
    render(<QueryClientProvider client={client}><Palette /></QueryClientProvider>);
    expect(screen.queryByTestId("registry-browser")).toBeNull();
    fireEvent.click(screen.getByTestId("palette-browse-registry"));
    expect(screen.getByRole("dialog", { name: "Browse the MCP registry" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByTestId("registry-browser")).toBeNull();
  });
});
