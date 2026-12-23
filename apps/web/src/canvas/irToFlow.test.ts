import { describe, expect, it } from "vitest";
import { manifests, triage } from "../test/fixtures";
import { irToFlow, sameData } from "./irToFlow";

describe("irToFlow", () => {
  it("creates START/END, one node per IR node and resource, with typed handles", () => {
    const { nodes, edges } = irToFlow(triage(), {}, manifests);
    expect(nodes).toHaveLength(2 + 6 + 3);
    expect(nodes.find((n) => n.id === "n_rt")?.data.routes).toEqual(["high", "normal"]);
    const route = edges.find((e) => e.id === "e3")!;
    expect([route.sourceHandle, route.targetHandle, route.label]).toEqual(["route:high", "in", "high"]);
    const wire = edges.find((e) => e.id === "w1")!;
    expect([wire.sourceHandle, wire.targetHandle]).toEqual(["model", "model"]);
  });

  it("uses saved positions and diagnostics/status badges", () => {
    const { nodes } = irToFlow(triage(), { n_cls: { x: 5, y: 7 } }, manifests,
      [{ code: "E001", severity: "error", message: "x", node_id: "n_cls" }], { n_cls: "running" });
    const cls = nodes.find((n) => n.id === "n_cls")!;
    expect(cls.position).toEqual({ x: 5, y: 7 });
    expect([cls.data.errors, cls.data.status]).toEqual([1, "running"]);
  });

  it("tells the canvas which nodes did not change, so only those that did re-render (W-9)", () => {
    const wf = triage();
    const before = irToFlow(wf, {}, manifests, [], { n_cls: "running" });
    const after = irToFlow(wf, {}, manifests, [], { n_cls: "ok" }, null, { output: { n_ag: "Hel" } });
    const changed = after.nodes.filter((n) => !sameData(before.nodes.find((b) => b.id === n.id)!.data, n.data)).map((n) => n.id);
    expect(changed).toEqual(["n_cls", "n_ag"]); // the rest keep their data object (a new one every time made memo useless)
    expect(after.nodes.find((n) => n.id === "n_rt")!.position).toEqual(before.nodes.find((n) => n.id === "n_rt")!.position);
  });
});

describe("sameData", () => {
  it("compares arrays and plain objects by their contents", () => {
    expect(sameData({ a: [1, { b: "x" }], c: undefined }, { a: [1, { b: "x" }], c: undefined })).toBe(true);
    expect(sameData({ a: [1, 2] }, { a: [1, 3] })).toBe(false);
    expect(sameData({ a: 1 }, { a: 1, b: 2 })).toBe(false);
    expect(sameData([1], { 0: 1 })).toBe(false);
  });
});

describe("a run laid over the canvas", () => {
  it("keeps the objects of the elements the run does not touch", async () => {
    const { baseFlow, withRun } = await import("./irToFlow");
    const base = baseFlow(triage(), {}, manifests);
    const live = withRun(base, { status: { n_cls: "running" }, output: { n_cls: "hel" } });
    const cls = live.nodes.find((n) => n.id === "n_cls")!;
    expect(cls.data).toMatchObject({ status: "running", preview: "hel" });
    for (const n of live.nodes.filter((x) => x.id !== "n_cls")) expect(n).toBe(base.nodes.find((b) => b.id === n.id)); // not rebuilt
    expect(withRun(base, {}).nodes.every((n, i) => n === base.nodes[i])).toBe(true);
    expect(base.nodes.find((n) => n.id === "n_cls")!.data.status).toBe("idle"); // the base is left as it was
  });

  it("is the same as building it in one go", () => {
    const once = irToFlow(triage(), {}, manifests, [], { n_cls: "ok", n_rt: "running" }, null, { highlight: ["n_cls"] });
    const edge = (s: string, t: string) => once.edges.find((e) => e.source === s && e.target === t);
    expect(edge("n_cls", "n_rt")).toMatchObject({ animated: true, style: { stroke: "#22c55e", strokeWidth: 2 } }); // the run went this way
    expect(edge("n_rt", "n_esc")).toMatchObject({ animated: false, style: { stroke: "var(--flow)" } });
    expect(once.nodes.find((n) => n.id === "n_cls")!.data).toMatchObject({ status: "ok", highlight: true });
    expect(once.nodes.find((n) => n.id === "n_esc")!.data).toMatchObject({ status: "idle", highlight: false });
  });
});
