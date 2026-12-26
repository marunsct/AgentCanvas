// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { WF } from "../ir/model";

const made: unknown[] = [];
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (_path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method === "POST") { made.push(init.json); return { id: "wf_new" }; }
    return { items: [{ id: "wf_t", name: "Support bot" }] };
  }),
}));

const { useEditor } = await import("../editor/store");
const { useUi } = await import("../editor/ui");
const { tourFor } = await import("../tutor/Tutor");
const { HelpDrawer } = await import("./HelpDrawer");

const empty = { id: "wf_t", name: "t", kind: "workflow", nodes: [], edges: [], resources: [], state: { channels: [] } } as unknown as WF;
const template = { ...empty, nodes: [{ id: "n1", type: "core.set", name: "s", config: {} }] } as unknown as WF;
const Where = () => <p data-testid="where">{useLocation().pathname}</p>;

function drawer(wf: WF) {
  useEditor.setState({ wf });
  act(() => useUi.getState().setHelp(true));
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/workflows/wf_t"]}><HelpDrawer /><Where /></MemoryRouter></QueryClientProvider>);
}
const guideMe = () => act(async () => { fireEvent.click(screen.getByTestId("help-tour")); await new Promise((r) => setTimeout(r, 5)); });

afterEach(() => { cleanup(); localStorage.clear(); made.length = 0; useUi.getState().setHelp(false); });

describe("the beginner guide", () => {
  it("guides through an empty workflow in place", async () => {
    drawer(empty);
    await guideMe();
    expect(tourFor()).toBe("wf_t");
    expect(made).toEqual([]);
    expect(screen.queryByTestId("help-drawer")).toBeNull();
  });

  it("guides through a workflow of its own, not one that is something else already", async () => {
    drawer(template);
    await guideMe();
    expect(made).toEqual([{ name: "My first workflow" }]);
    expect(tourFor()).toBe("wf_new");
    expect(screen.getByTestId("where").textContent).toBe("/workflows/wf_new");
  });

  it("closes on Escape", () => {
    drawer(empty);
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(screen.queryByTestId("help-drawer")).toBeNull();
  });
});
