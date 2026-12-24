// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/queries", async (original) => ({ ...(await original<object>()), useNodeTypes: () => ({ data: [] }) }));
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

afterEach(() => { cleanup(); useUi.getState().setPublish(null); });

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
