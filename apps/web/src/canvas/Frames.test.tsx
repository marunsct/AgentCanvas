// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Command } from "../ir/commands";
import { triage } from "../test/fixtures";

vi.mock("@xyflow/react", async (real) => ({
  ...(await real<object>()), ViewportPortal: ({ children }: { children: React.ReactNode }) => children,
  useNodes: () => [{ id: "n_cls", position: { x: 100, y: 100 }, measured: { width: 200, height: 60 } }],
}));
const { useEditor } = await import("../editor/store");
const { Frames, frameSelection } = await import("./Frames");
const { DialogHost } = await import("../ui/dialog");

const dispatch = vi.fn<(c: Command[]) => void>();
const group = (id: string, label: string, members: string[]) => ({ id, label, color: "#2563eb", members });
const withGroups = (...groups: object[]) => ({ ...triage(), metadata: { owner: "ada", groups } });
const labels = () => ((dispatch.mock.calls.at(-1)![0][0] as unknown as { metadata: { groups: { label: string }[] } }).metadata.groups).map((g) => g.label);
afterEach(() => { cleanup(); dispatch.mockClear(); });

describe("frames on the canvas", () => {
  it("renames one without undoing what changed while the question stood open", async () => {
    useEditor.setState({ wf: withGroups(group("g1", "Intake", ["n_cls"])), dispatch, drill: [] });
    render(<><DialogHost /><Frames /></>);
    fireEvent.doubleClick(screen.getByText("Intake"));
    const box = await screen.findByLabelText("Label");
    act(() => useEditor.setState({ wf: withGroups(group("g1", "Intake", ["n_cls"]), group("g2", "Added by a teammate", ["n_ag"])) }));
    fireEvent.change(box, { target: { value: " Triage " } });
    fireEvent.click(screen.getByRole("button", { name: "Rename" }));
    await waitFor(() => expect(dispatch).toHaveBeenCalled());
    expect(labels()).toEqual(["Triage", "Added by a teammate"]);
  });

  it("draws no frame whose steps are not on show, and removes only the one asked", () => {
    useEditor.setState({ wf: withGroups(group("g1", "Intake", ["n_cls"]), group("g2", "Elsewhere", ["n_ag"])), dispatch, drill: [] });
    render(<Frames />);
    expect(screen.queryByText("Elsewhere")).toBeNull();
    fireEvent.click(screen.getByLabelText("remove frame Intake"));
    expect(dispatch.mock.calls[0][0]).toMatchObject([{ op: "UpdateMeta", metadata: { owner: "ada" } }]);
    expect(labels()).toEqual(["Elsewhere"]);
  });

  it("frames a selection, and nothing when nothing is selected", () => {
    useEditor.setState({ wf: triage(), dispatch, drill: [] });
    expect(frameSelection([], "x")).toBe(false);
    expect(dispatch).not.toHaveBeenCalled();
    expect(frameSelection(["n_cls"], "New")).toBe(true);
    expect(labels()).toEqual(["New"]);
  });
});
