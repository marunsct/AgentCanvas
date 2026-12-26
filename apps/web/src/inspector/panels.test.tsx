// @vitest-environment jsdom
/** The inspector's small panels: a connector's sign-in, a script's file, a subgraph, a guard connection, pins and mocks. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { FieldProps, WidgetProps } from "@rjsf/utils";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { IRNode, IRResource } from "../ir/model";

type Init = { method?: string; json?: Record<string, unknown> };
const apiFetch = vi.hoisted(() => vi.fn<(path: string, init?: Init) => Promise<unknown>>());
class ApiError extends Error { constructor(public status: number, public problem: object) { super("refused"); } }
vi.mock("../api/client", () => ({ ApiError, apiFetch }));
const { ConnectPanel } = await import("./ConnectPanel");
const { ScriptPanel } = await import("./ScriptPanel");
const { SubgraphField } = await import("./SubgraphField");
const { GuardConnectionWidget } = await import("./GuardConnectionWidget");
const { MockPanel, PinPanel } = await import("./DebugAids");
const { useEditor } = await import("../editor/store");
const { useRun } = await import("../run/runStore");
const { useMe } = await import("../api/session");

const as = (role: "admin" | "builder") => useMe.setState((s) => ({ me: { ...s.me, role } }));
const show = (ui: ReactNode) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
const press = (name: string | RegExp) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
const dispatch = vi.fn();
beforeEach(() => { as("admin"); useEditor.setState({ dispatch, workflowId: "wf_1", drill: [], selected: null, pins: {}, mocks: {} }); });
afterEach(() => { cleanup(); apiFetch.mockReset(); dispatch.mockReset(); as("admin"); });

describe("an app connector that signs in", () => {
  const resource = (identity?: string, url = "https://mcp.example.com/") => ({ id: "r1", type: "mcp.server", name: "crm", config: { url, oauth: { identity } } }) as unknown as IRResource;
  const connection = (owner: string, status = "active") => ({ resource: "https://mcp.example.com/", owner, status, host: "mcp.example.com" });

  it("shows the person's own connection, not the organisation's", async () => {
    apiFetch.mockResolvedValue([connection("service")]);
    show(<ConnectPanel resource={resource()} />);
    await waitFor(() => expect(apiFetch).toHaveBeenCalled());
    expect(screen.getByText(/You have not connected this app yet/)).toBeTruthy();
    cleanup();
    apiFetch.mockResolvedValue([connection("you", "expired")]);
    show(<ConnectPanel resource={resource()} />);
    expect(await screen.findByText("expired")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Connect again" })).toBeTruthy();
  });

  it("lets only an admin connect the service account", async () => {
    as("builder");
    apiFetch.mockResolvedValue([]);
    show(<ConnectPanel resource={resource("service")} />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(/An admin connects/)).toBeTruthy();
  });

  it("can be tried again after the sign-in could not start, and needs an address", async () => {
    apiFetch.mockImplementation(async (path) => { if (path.endsWith("/authorize")) throw new Error("no sign-in there"); return []; });
    show(<ConnectPanel resource={resource()} />);
    await press("Connect");
    expect((await screen.findByRole("alert")).textContent).toBe("no sign-in there");
    expect((screen.getByRole("button", { name: "Connect" }) as HTMLButtonElement).disabled).toBe(false);
    cleanup();
    show(<ConnectPanel resource={resource(undefined, "mcp.example")} />);
    expect(screen.getByText(/Enter the server URL/)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("a script's file", () => {
  const node = (config: object) => ({ id: "n1", type: "core.script", name: "count", config }) as unknown as IRNode;

  it("is made in the block's language and named in its settings; one that is there already is used", async () => {
    apiFetch.mockResolvedValue({ import_path: "flows.wf.scripts.count:count" });
    show(<ScriptPanel node={node({ language: "javascript", writes: ["n"] })} />);
    await press(/count\.mjs/);
    expect(apiFetch.mock.calls[0][1]!.json).toEqual({ name: "count", writes: ["n"], workflow_id: "wf_1", language: "javascript" });
    apiFetch.mockRejectedValue(new ApiError(409, { import_path: "scripts.count:count" }));
    await press(/count\.mjs/);
    expect(dispatch.mock.calls.map(([c]) => c[0].patch.config.import_path)).toEqual(["flows.wf.scripts.count:count", "scripts.count:count"]);
    apiFetch.mockRejectedValue(new ApiError(422, {}));
    await press(/count\.mjs/);
    expect(await screen.findByText("refused")).toBeTruthy();
    expect(dispatch).toHaveBeenCalledTimes(2);
  });

  it("is opened in the workflow's Workspace once it is there", () => {
    show(<ScriptPanel node={node({ import_path: "flows.wf.scripts.count:count" })} />);
    expect(screen.getByTestId("open-script").getAttribute("href")).toBe("/workflows/wf_1/workspace?file=flows%2Fwf%2Fscripts%2Fcount.py");
  });
});

describe("a subgraph", () => {
  const field = <SubgraphField {...({ schema: { title: "Workflow" }, formData: { nodes: [{}, {}], resources: [{}] } } as unknown as FieldProps)} />;

  it("opens one level deeper, and is put back only from the top level", () => {
    const setDrill = vi.fn();
    useEditor.setState({ selected: "n_in", drill: ["n_out"], setDrill });
    show(field);
    expect(screen.getByText(/2 step\(s\), 1 resource\(s\) inside/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    expect(setDrill).toHaveBeenCalledWith(["n_out", "n_in"]);
    expect((screen.getByRole("button", { name: "Inline steps" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("a guard connection", () => {
  const widget = (value: unknown, onChange = vi.fn()) => { show(<GuardConnectionWidget {...({ id: "g", value, onChange } as unknown as WidgetProps)} />); return onChange; };

  it("keeps a name the organisation does not have, marked, and says what one lacks", async () => {
    apiFetch.mockResolvedValue([{ id: "1", name: "Presidio", provider_label: "Presidio", status: "failed", needs: "it needs a token" }]);
    const onChange = widget("Old");
    expect(await screen.findByRole("option", { name: /Old \(not one of/ })).toBeTruthy();
    expect(screen.getByRole("option", { name: /last test failed/ })).toBeTruthy();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "" } });
    expect(onChange).toHaveBeenCalledWith(undefined);
    cleanup();
    widget("Presidio");
    expect(await screen.findByText("it needs a token")).toBeTruthy();
  });
});

describe("debug aids", () => {
  it("pins what a block last gave and lets it go; a router cannot be pinned", () => {
    const setPin = vi.fn();
    useEditor.setState({ setPin });
    useRun.setState({ deltas: { n1: { out: "x" } } });
    const node = (type: string) => ({ id: "n1", type, name: "a" }) as unknown as IRNode;
    show(<PinPanel node={node("core.router")} />);
    expect(screen.queryByRole("group")).toBeNull();
    cleanup();
    show(<PinPanel node={node("core.llm")} />);
    fireEvent.click(screen.getByRole("button", { name: /Pin last output/ }));
    act(() => useEditor.setState({ pins: { n1: { out: "x" } } }));
    fireEvent.click(screen.getByRole("button", { name: "Unpin" }));
    expect(setPin.mock.calls).toEqual([["n1", { out: "x" }], ["n1", null]]);
  });

  it("stores the mock replies when the box is left, tool calls as JSON", () => {
    const setMock = vi.fn();
    useEditor.setState({ setMock, mocks: { gpt: ["low", { tool_calls: [] } as never] } });
    show(<MockPanel resource={{ id: "r1", type: "model.chat", name: "gpt" } as unknown as IRResource} />);
    const box = screen.getByLabelText("mock replies") as HTMLTextAreaElement;
    expect(box.value).toBe('low\n{"tool_calls":[]}');
    fireEvent.change(box, { target: { value: 'high\n\n{"a": 1}\n{broken' } });
    expect(setMock).not.toHaveBeenCalled();
    fireEvent.blur(box);
    expect(setMock).toHaveBeenCalledWith("gpt", ["high", { a: 1 }, "{broken"]);
  });
});
