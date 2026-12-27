// @vitest-environment jsdom
/** What is selected on the canvas after an edit, and the editing shortcuts. React Flow is stood in for: the canvas's
 * `nodes` and `onNodesChange` are what these are about. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { type Node, type NodeChange, ReactFlowProvider } from "@xyflow/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { applyAll, type Command } from "../ir/commands";
import type { CanvasData } from "./irToFlow";

const flow: {
  nodes: Node<CanvasData>[]; change: (c: NodeChange[]) => void; press: (e: Partial<MouseEvent>, n: { id: string }) => void; pane: () => void;
} = { nodes: [], change: () => undefined, press: () => undefined, pane: () => undefined };
vi.mock("@xyflow/react", async (original) => ({
  ...(await original<object>()),
  ReactFlow: (p: { nodes: Node<CanvasData>[]; onNodesChange: (c: NodeChange[]) => void; onNodeClick: typeof flow.press; onPaneClick: () => void }) => {
    flow.nodes = p.nodes;
    flow.press = p.onNodeClick;
    flow.pane = p.onPaneClick;
    flow.change = p.onNodesChange;
    return null;
  },
}));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "builder" } }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: vi.fn(() => new Promise(() => undefined)) }));

const { useEditor } = await import("../editor/store");
const { Canvas, addElement, manifestCache } = await import("./Canvas");
const { manifests, triage } = await import("../test/fixtures");

const dispatch = (cmds: Command[]) => useEditor.setState((s) => ({ wf: applyAll(s.wf!, cmds) }));
const press = (key: string, on: Element = document.body) => fireEvent.keyDown(on, { key, ctrlKey: true });
const names = () => useEditor.getState().wf!.nodes.map((n) => n.name);
const selected = () => flow.nodes.filter((n) => n.selected).map((n) => n.data.name).sort();
/** Click a block, or Ctrl-click it: what React Flow tells the canvas. */
const click = (id: string) => act(() => flow.change(flow.nodes.filter((n) => n.selected || n.id === id)
  .map((n) => ({ type: "select", id: n.id, selected: n.id === id }))));
const ctrlClick = (id: string) => act(() => flow.change([{ type: "select", id, selected: !flow.nodes.find((n) => n.id === id)!.selected }]));

beforeEach(() => {
  localStorage.clear();
  manifestCache.clear();
  for (const [t, m] of manifests) manifestCache.set(t, m);
  useEditor.setState({ wf: triage(), dispatch, drill: [], layout: {}, diagnostics: [], selected: null, notice: null, undoStack: [], redoStack: [] });
  render(<QueryClientProvider client={new QueryClient()}><ReactFlowProvider><Canvas /></ReactFlowProvider></QueryClientProvider>);
});
afterEach(cleanup);

describe("the selection", () => {
  it("is the pasted blocks alone, so Delete and a drag leave the originals (T2-6)", () => {
    click("n_cls");
    ctrlClick("n_esc");
    press("c");
    press("v");
    expect(selected()).toEqual(["classify_2", "escalate_2"]); // the originals stayed selected too
    const at = flow.nodes.find((n) => n.data.name === "classify_2")!.position;
    press("v");
    expect(flow.nodes.find((n) => n.data.name === "classify_3")!.position).not.toEqual(at); // it landed on the first copy
  });

  it("tells the side panel what a person clicked, but not while they pick several blocks", async () => {
    const { useUi } = await import("../editor/ui");
    act(() => flow.press({}, { id: "n_cls" }));
    expect(useUi.getState().picked?.id).toBe("n_cls");
    act(() => flow.press({ ctrlKey: true }, { id: "n_esc" }));
    expect(useUi.getState().picked?.id).toBe("n_cls");
    act(() => flow.pane());
    expect(useUi.getState().picked?.id).toBeNull();
  });

  it("leaves the other blocks where they are when one is added and connected", () => {
    const places = () => Object.fromEntries(flow.nodes.filter((n) => n.id !== "END").map((n) => [n.id, n.position]));
    const before = places();
    act(() => addElement("core.agent", { x: 40, y: 900 }, undefined, (id) => [
      { op: "Connect", edge: { id: "e_new", kind: "flow", source: { node: "START" }, target: { node: id } } },
      { op: "Disconnect", id: triage().edges.find((e) => e.source.node === "START")!.id },
    ]));
    expect(places()).toMatchObject(before);
    act(() => addElement("core.agent")); // by double click: under the rest, on top of nothing
    const spots = Object.values(places()).map((p) => `${p.x},${p.y}`);
    expect(new Set(spots).size).toBe(spots.length);
  });

  it("is the added block alone", () => {
    click("n_cls");
    act(() => addElement("core.agent"));
    expect(selected()).toHaveLength(1);
    expect(selected()).not.toContain("classify");
  });

  it("the Inspector follows a block taken out of it with Ctrl-click (T2-12)", () => {
    click("n_cls");
    ctrlClick("n_esc");
    expect(useEditor.getState().selected).toBe("n_esc");
    ctrlClick("n_esc");
    expect(selected()).toEqual(["classify"]);
    expect(useEditor.getState().selected).toBe("n_cls"); // it went on showing, and editing, the other one
    ctrlClick("n_cls");
    expect(useEditor.getState().selected).toBeNull();
  });
});

describe("the editing shortcuts (T2-I3, T2-I4)", () => {
  it("cut takes the blocks away and paste brings them back", () => {
    click("n_esc");
    press("x");
    expect(names()).not.toContain("escalate");
    expect(useEditor.getState().selected).toBeNull();
    press("v");
    expect(names()).toContain("escalate");
  });

  it("duplicate leaves what was copied alone", () => {
    click("n_esc");
    press("c");
    click("n_cls");
    press("d");
    expect(names()).toContain("classify_2");
    press("v");
    expect(names()).toContain("escalate_2");
  });

  it("select all takes every block, from the canvas only", () => {
    const button = document.body.appendChild(document.createElement("button"));
    press("a", button);
    expect(selected()).toEqual([]); // the page's text there
    button.remove();
    press("a");
    expect(selected()).toHaveLength(flow.nodes.length);
  });

  it("copies the text selected in a panel, unless the keys go to the canvas", () => {
    const text = document.body.appendChild(document.createElement("p"));
    text.textContent = "a run's answer";
    window.getSelection()!.selectAllChildren(text);
    click("n_esc");
    press("x");
    expect(names()).toContain("escalate");
    press("x", document.querySelector(".canvas")!); // a block was clicked since: the old selection is still there
    expect(names()).not.toContain("escalate");
    window.getSelection()!.removeAllRanges();
    text.remove();
  });

  it("does nothing while a field or a code editor has the keys, and paste says when there is nothing to paste", () => {
    const code = document.body.appendChild(document.createElement("div"));
    code.setAttribute("contenteditable", "true");
    click("n_cls");
    press("x", code);
    code.remove();
    expect(names()).toContain("classify");
    press("v");
    expect(useEditor.getState().notice?.text).toMatch(/Nothing to paste/);
  });
});

describe("moving blocks (T2-I2)", () => {
  const drag = (id: string, x: number, y: number) => act(() => {
    flow.change([{ type: "position", id, position: { x: x - 5, y }, dragging: true }]);
    flow.change([{ type: "position", id, position: { x, y }, dragging: false }]);
  });
  const at = (id: string) => flow.nodes.find((n) => n.id === id)!.position;

  it("is undone and redone, one step a move", async () => {
    const home = at("n_cls");
    drag("n_cls", 900, 40);
    await act(async () => undefined);
    expect(at("n_cls")).toEqual({ x: 900, y: 40 });
    act(() => useEditor.getState().undo());
    expect(at("n_cls")).toEqual(home); // Ctrl+Z took back the edit before the move
    expect(useEditor.getState().undoStack).toEqual([]);
    act(() => useEditor.getState().redo());
    expect(at("n_cls")).toEqual({ x: 900, y: 40 });
    act(() => useEditor.getState().undo());
    expect(at("n_cls")).toEqual(home);
  });
});
