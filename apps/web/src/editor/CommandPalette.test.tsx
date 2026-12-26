// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const types = ["core.set", "core.map", "core.subgraph"].map((type) => ({ type, label: `Block ${type}`, category: "Flow control" }));
vi.mock("../api/queries", async (original) => ({ ...(await original<object>()), useNodeTypes: () => ({ data: types }) }));
vi.mock("../canvas/Canvas", () => ({ addElement: vi.fn() }));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, useMe: () => "", ME: { role: "builder" } }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: vi.fn(() => new Promise(() => undefined)) }));

const { CommandPalette } = await import("./CommandPalette");
const { useUi } = await import("./ui");
const { useEditor } = await import("./store");

function Where() {
  const l = useLocation();
  return <p data-testid="where">{l.pathname + l.search}</p>;
}

function open() {
  useEditor.setState({ wf: { id: "wf_1", name: "w", nodes: [], edges: [], resources: [], state: { channels: [] } } as never });
  act(() => useUi.setState({ paletteOpen: true, paletteAt: null }));
  render(<MemoryRouter><Routes><Route path="*" element={<><Where /><CommandPalette onRun={() => undefined} onCopilot={() => undefined} /></>} /></Routes></MemoryRouter>);
}
const choose = (text: string) => {
  fireEvent.change(screen.getByLabelText("Search commands"), { target: { value: text } });
  fireEvent.keyDown(screen.getByLabelText("Search commands"), { key: "Enter" });
};

afterEach(() => { cleanup(); useUi.getState().setPublish(null); useUi.setState({ simple: false }); });

describe("the command palette leads to", () => {
  it("this workflow's evaluation and red team", () => {
    open();
    choose("red team");
    expect(screen.getByTestId("where").textContent).toBe("/workflows/wf_1/evaluation?tab=experiments&red_team=1");
  });

  it("Publish, its triggers and its results and alerts", () => {
    open();
    choose("failure alerts");
    expect(useUi.getState().publish).toBe("notify");
    act(() => useUi.setState({ paletteOpen: true }));
    choose("webhook");
    expect(useUi.getState().publish).toBe("triggers");
  });

  it("the connections and business apps the steps that act need", () => {
    open();
    choose("HubSpot");
    expect(screen.getByTestId("where").textContent).toBe("/settings/connectors");
  });
});

describe("the command palette on a workflow just opened (T2-2)", () => {
  it("runs what the canvas registers after the palette was first drawn", () => {
    useEditor.setState({ tidy: null, focusNode: null, group: null });
    open();
    act(() => useUi.setState({ paletteOpen: false }));
    const wf = { id: "wf_1", name: "w", nodes: [{ id: "n_s3", type: "core.set", name: "s3", config: {} }], edges: [], resources: [], state: { channels: [] } };
    act(() => useEditor.setState({ wf: wf as never }));
    const tidy = vi.fn(async () => undefined), group = vi.fn(async () => undefined), focusNode = vi.fn();
    act(() => useEditor.setState({ tidy, focusNode, group }));
    for (const command of ["Tidy up", "Go to s3", "Convert selection"]) {
      act(() => useUi.setState({ paletteOpen: true }));
      choose(command);
    }
    expect(tidy).toHaveBeenCalled(); // nothing happened until a block had been selected
    expect(focusNode).toHaveBeenCalledWith("n_s3");
    expect(group).toHaveBeenCalled();
  });
});

describe("the blocks the command palette offers", () => {
  const offered = (text: string) => {
    fireEvent.change(screen.getByLabelText("Search commands"), { target: { value: text } });
    return screen.getAllByRole("option").map((o) => o.textContent);
  };

  it("are the palette's: no empty group of steps, and in Simple mode only its blocks (T2-5, T2-15)", () => {
    open();
    expect(offered("add block").join()).toContain("core.set");
    expect(offered("add block").join()).not.toContain("core.subgraph");
    expect(offered("add block").join()).toContain("core.map");
    act(() => useUi.setState({ simple: true }));
    expect(offered("add block").join()).not.toContain("core.map");
    expect(offered("subgraph").join()).not.toContain("Convert selection"); // Simple mode's More has no ⧉ Subgraph either
  });
});

describe("the command palette and the keyboard", () => {
  it("keeps Tab inside and gives the focus back when it closes: Tab walked the page behind it", async () => {
    const opener = document.body.appendChild(document.createElement("button"));
    opener.focus();
    open();
    const box = screen.getByLabelText("Search commands");
    await vi.waitFor(() => expect(document.activeElement).toBe(box));
    expect(fireEvent.keyDown(box, { key: "Tab" })).toBe(false); // prevented
    act(() => { fireEvent.keyDown(box, { key: "Escape" }); });
    expect(document.activeElement).toBe(opener);
    opener.remove();
  });
});
