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
const fixtures: { catalog: unknown; nodeTypes: unknown[] } = { catalog: undefined, nodeTypes: [] };
vi.mock("../api/queries", () => ({
  useNodeTypes: () => ({ data: fixtures.nodeTypes, isLoading: false }),
  useWorkspaceCatalog: () => ({ data: fixtures.catalog }),
  useMcpConnectors: () => ({ data: connectors }),
  useSetup: () => ({ data: undefined }),
}));
vi.mock("./Canvas", () => ({ addElement: vi.fn(), DND_MIME: "x", manifestCache: new Map(), projectModel: { current: null } }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: () => new Promise(() => undefined) }));
const apps = [
  { id: "github", title: "GitHub", category: "Engineering", description: "Issues. More.", org: { enabled: true }, connection: { you: "active" } },
  { id: "slack", title: "Slack", category: "Chat", description: "Messages.", org: { enabled: true }, connection: { you: null } },
  { id: "pets", title: "Petstore", category: "Your organisation", description: "Pets.", custom: true, org: { enabled: true }, connection: { you: "active" } },
  { id: "herds", title: "Herds", category: "Your organisation", description: "Herds.", custom: true, org: { enabled: false }, connection: {} },
  { id: "airtable", title: "Airtable", category: "Data", description: "Tables.", org: { enabled: false }, connection: {} },
];
vi.mock("../settings/businessConnectors", () => ({ useBusinessConnectors: () => ({ data: { enabled: true, connectors: apps } }) }));

const { MemoryRouter } = await import("react-router");
const { Palette } = await import("./Palette");
const { useUi } = await import("../editor/ui");
const { addElement } = await import("./Canvas");

afterEach(() => { cleanup(); fixtures.catalog = undefined; fixtures.nodeTypes = []; });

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

  it("offers the organisation's own connectors too, marked, once they are switched on", () => {
    render(<Palette />);
    expect(screen.getByTestId("palette-app-pets").textContent).toContain("Pets. · your organisation's own · plug into an agent's tools");
    expect(screen.getByTestId("palette-app-github").textContent).not.toContain("your organisation's own");
    expect(screen.queryByTestId("palette-app-herds")).toBeNull(); // not switched on
    fireEvent.doubleClick(screen.getByTestId("palette-app-pets"));
    expect(addElement).toHaveBeenCalledWith("connector.app", undefined, { name: "pets", config: { connector: "pets" } });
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

describe("the organisation library (DEV-9b)", () => {
  it("lists the pinned version's blocks, tools and scripts in their own section, apart from the project's code", () => {
    fixtures.catalog = {
      tools: [
        { name: "lookup", import_path: "org.tools.crm:lookup", description: "", workflow: null, library: true },
        { name: "mine", import_path: "tools.mine:mine", description: "", workflow: null },
      ],
      scripts: [{ name: "tidy", import_path: "org.scripts.tidy:run", description: "", workflow: null, library: true }],
      nodes: ["org.acme.enrich"], handlers: [], problems: [], schemas: [],
    };
    fixtures.nodeTypes = [{
      type: "org.acme.enrich", kind: "runtime", label: "Enrich", category: "Organisation library", description: "Adds a suffix.",
      provenance: "workspace", outputs: [], inputs: [], config_schema: {},
    }];
    render(<Palette />);
    const section = screen.getByTestId("palette-library");
    expect(section.textContent).toContain("Organisation library");
    expect(section.textContent).toContain("Enrich");
    expect(screen.getByTestId("palette-lib-lookup").textContent).toContain("organisation library tool");
    expect(screen.getByTestId("palette-lib-tidy").textContent).toContain("organisation library script");
    expect(screen.queryByTestId("palette-ws-lookup")).toBeNull(); // not among the project's own code
    expect(screen.getAllByText("Organisation library")).toHaveLength(1); // one section, not one per kind
    fireEvent.doubleClick(screen.getByTestId("palette-lib-tidy"));
    expect(addElement).toHaveBeenCalledWith("core.script", undefined, { name: "tidy", config: { import_path: "org.scripts.tidy:run" } });
  });
});

describe("a search that finds no block (T2-I6)", () => {
  const search = (text: string) => {
    fireEvent.change(screen.getByLabelText("Search blocks"), { target: { value: text } });
    return screen.queryByTestId("palette-nothing")?.textContent;
  };
  const block = (type: string, label: string) => ({ type, kind: "runtime", label, category: "Flow control", description: "", outputs: [], inputs: [], config_schema: {} });
  afterEach(() => useUi.setState({ simple: false }));

  it("says so and where apps are switched on, instead of an empty column", () => {
    fixtures.nodeTypes = [block("core.map", "Repeat for each item"), block("core.subgraph", "Group of steps")];
    render(<MemoryRouter><Palette /></MemoryRouter>);
    expect(search("repeat")).toBeUndefined();
    expect(search("slack")).toBeUndefined(); // an app that is switched on
    expect(search("gmail")).toMatch(/No block matches “gmail”.*Settings › Connectors/);
    expect(screen.getByRole("link", { name: "Settings › Connectors" }).getAttribute("href")).toBe("/settings/connectors");
    expect(search("group of")).toMatch(/select them on the canvas and pick ⧉ Subgraph/); // T2-5: not a block to add
  });

  it("names the blocks Simple mode hides", () => {
    fixtures.nodeTypes = [block("core.map", "Repeat for each item")];
    useUi.setState({ simple: true });
    render(<MemoryRouter><Palette /></MemoryRouter>);
    expect(search("repeat")).toMatch(/One block is hidden in Simple mode/);
  });
});
