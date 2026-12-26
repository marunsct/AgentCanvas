// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { ReactFlowProvider } from "@xyflow/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { applyAll, type Command } from "../ir/commands";
import { manifests, triage } from "../test/fixtures";

vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "builder" } }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: vi.fn(() => new Promise(() => undefined)) }));
vi.mock("../api/queries", async (real) => ({ ...(await real<object>()), useManifests: () => manifests }));
vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });

const { useEditor } = await import("../editor/store");
const { useUi } = await import("../editor/ui");
const { manifestCache } = await import("./Canvas");
const { rememberOpener } = await import("./focus");
const { PortMenu } = await import("./PortMenu");

const dispatch = vi.fn<(c: Command[]) => void>();
beforeEach(() => {
  dispatch.mockClear();
  for (const [t, m] of manifests) manifestCache.set(t, m);
  useEditor.setState({ wf: triage(), dispatch, drill: [], layout: {}, selected: null });
  useUi.setState({ portMenu: null, simple: false });
  render(<QueryClientProvider client={new QueryClient()}><ReactFlowProvider><PortMenu /></ReactFlowProvider></QueryClientProvider>);
});
afterEach(() => { cleanup(); rememberOpener(null); });

const open = (node: string, handle: string, side: "in" | "out") => act(() => useUi.setState({ portMenu: { node, handle, side, x: 10, y: 10 } }));
const menu = () => screen.queryByTestId("port-menu");

describe("what can connect here", () => {
  it("adds the block with its arrow in one step, and closes", () => {
    open("n_ag", "tools", "in");
    const add = within(menu()!).getAllByTestId(/^port-add-/)[0];
    fireEvent.click(add);
    expect(dispatch).toHaveBeenCalledTimes(1);
    const wf = applyAll(triage(), dispatch.mock.calls[0][0]);
    const added = wf.resources.at(-1)!;
    expect(add.dataset.testid).toBe(`port-add-${added.type}`);
    expect(wf.edges.at(-1)).toMatchObject({ kind: "wiring", source: { node: added.id }, target: { node: "n_ag", port: "tools" } });
    expect(menu()).toBeNull();
  });

  it("finds blocks by any of their words and says when none match", () => {
    open("n_ag", "next", "out");
    const all = within(menu()!).getAllByTestId(/^port-add-/).length;
    fireEvent.change(screen.getByLabelText("search blocks"), { target: { value: "  APPROVAL " } });
    const found = within(menu()!).getAllByTestId(/^port-add-/).length;
    expect(found).toBeGreaterThan(0);
    expect(found).toBeLessThan(all);
    fireEvent.change(screen.getByLabelText("search blocks"), { target: { value: "zzz" } });
    expect(screen.getByText("Nothing matches “zzz”.")).toBeTruthy();
  });

  it("closes on Escape and on a click elsewhere, not on one inside", () => {
    open("n_ag", "next", "out");
    fireEvent.pointerDown(screen.getByLabelText("search blocks"));
    expect(menu()).not.toBeNull();
    fireEvent.pointerDown(document.body);
    expect(menu()).toBeNull();
    open("n_ag", "next", "out");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(menu()).toBeNull();
  });

  it("keeps Tab inside, and gives the focus back to the port it was opened from", () => {
    const port = document.body.appendChild(document.createElement("button"));
    rememberOpener(port);
    open("n_ag", "next", "out");
    const items = [...menu()!.querySelectorAll<HTMLElement>("button, input")];
    items.at(-1)!.focus();
    fireEvent.keyDown(items.at(-1)!, { key: "Tab" });
    expect(document.activeElement).toBe(items[0]);
    fireEvent.keyDown(items[0], { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(items.at(-1));
    fireEvent.keyDown(window, { key: "Escape" });
    expect(document.activeElement).toBe(port);
    port.remove();
  });

  it("is not offered inside a subgraph, which is read-only", () => {
    act(() => useEditor.setState({ drill: ["n_sub"] }));
    open("n_ag", "next", "out");
    expect(menu()).toBeNull();
  });
});
