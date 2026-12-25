import { describe, expect, it } from "vitest";
import type { Command } from "../ir/commands";
import { normalize } from "../ir/model";
import { dependencies, describe as say, lineDiff, preview, settingChanges, shortChange, shortValue, toggle } from "./review";

const base = normalize({
  id: "wf_1", name: "Base",
  nodes: [{ id: "n_old", type: "core.llm", name: "old", label: "Old step", config: {} }],
  edges: [{ id: "e_old", kind: "flow", source: { node: "START" }, target: { node: "n_old" } }],
} as never);

const cmds: Command[] = [
  { op: "AddResource", resource: { id: "r_m", type: "model.chat", name: "model", config: {} } },
  { op: "AddNode", node: { id: "n_greet", type: "core.llm", name: "greet", label: "Greet", config: {} } },
  { op: "Connect", edge: { id: "e_1", kind: "flow", source: { node: "START" }, target: { node: "n_greet" } } },
  { op: "Connect", edge: { id: "w_1", kind: "wiring", source: { node: "r_m" }, target: { node: "n_greet", port: "model" } } },
  { op: "RemoveNode", id: "n_old" },
] as Command[];

describe("reviewing a proposal", () => {
  it("says what each change does, naming steps the proposal itself adds", () => {
    const named = preview(base, cmds, new Set(cmds.keys())).workflow;
    expect(cmds.map((c) => say(c, named))).toEqual([
      "Add “model”", "Add the step “Greet”", "Connect Start to “Greet”", "Connect “model” to “Greet”", "Remove the step “Old step”",
    ]);
  });

  it("knows which changes need which, and keeps the ticks consistent", () => {
    const deps = dependencies(cmds);
    expect(deps).toEqual([[], [], [1], [0, 1], []]);
    const all = new Set([0, 1, 2, 3, 4]);
    const noStep = toggle(all, 1, deps); // unticking the step unticks the wires to it
    expect([...noStep].sort()).toEqual([0, 4]);
    const wire = toggle(new Set<number>(), 3, deps); // ticking a wire ticks what it connects
    expect([...wire].sort()).toEqual([0, 1, 3]);
  });

  it("previews the ticked changes, with removed blocks kept and marked", () => {
    const { workflow, diff } = preview(base, cmds, new Set([1, 2, 4]));
    expect(diff.added.sort()).toEqual(["e_1", "n_greet"]);
    expect(diff.removed.sort()).toEqual(["e_old", "n_old"]);
    expect(workflow.nodes.map((n) => n.id)).toEqual(["n_greet", "n_old"]); // the removed step is still drawn
    expect(preview(base, cmds, new Set()).diff).toEqual({ added: [], changed: [], removed: [] });
  });

  it("treats a field as something a step needs: unticking the fields unticks the steps that use them (C6)", () => {
    const greeter: Command[] = [
      { op: "SetChannels", channels: [{ name: "who", io: "in" }, { name: "greeting", io: "out" }] },
      { op: "AddNode", node: { id: "n_g", type: "core.llm", name: "g", config: { prompt: "Hi {{ state.who }}", output: "greeting" } } },
      { op: "AddNode", node: { id: "n_x", type: "core.passthrough", name: "x", config: {} } },
    ] as Command[];
    const deps = dependencies(greeter);
    expect(deps).toEqual([[], [0], []]);
    expect([...toggle(new Set([0, 1, 2]), 0, deps)]).toEqual([2]);
  });

  it("names what a workflow change does instead of \"Change the layout\" (C5)", () => {
    const meta = (c: Record<string, unknown>) => say({ op: "UpdateMeta", ...c } as Command, base, { crewai: "CrewAI" });
    expect(meta({ name: "Greeter" })).toBe("Rename the workflow to “Greeter”");
    expect(meta({ framework: "crewai" })).toBe("Switch the workflow to CrewAI");
    expect(meta({ description: "Greets", name: "Base" })).toBe("Change the workflow's description");
  });

  it("lists a settings change value by value, before and after (C5)", () => {
    const wf = normalize({ id: "wf_1", name: "B", nodes: [
      { id: "n_a", type: "core.llm", name: "a", config: { prompt: "old prompt", output: "x", temperature: 0.2 } },
    ], edges: [] } as never);
    const change = { op: "UpdateNode", id: "n_a", patch: { config: { prompt: "new prompt", output: "x", temperature: null } } } as Command;
    expect(settingChanges(change, wf)).toEqual([
      { path: "config.prompt", before: "old prompt", after: "new prompt" },
      { path: "config.temperature", before: 0.2, after: null },
    ]);
    expect(shortValue(null)).toBe("(not set)");
    expect(shortValue("a".repeat(100), 10)).toBe("aaaaaaaaa…");
  });

  it("shows where a long text differs, not the beginning both sides share", () => {
    const text = (what: string) => `Hello {{ state.name }}, your request was ${what} by {{ state.approver }}. Thank you for asking us.`;
    const [before, after] = shortChange(text("approved"), text("turned down"));
    expect(before).toMatch(/^….*was approved/);
    expect(after).toMatch(/^….*was turned down/);
    expect(Math.max(before.length, after.length)).toBeLessThanOrEqual(41);
    expect(shortChange("old", "new")).toEqual(["old", "new"]); // short ones whole
    expect(shortChange(null, "x".repeat(60))).toEqual(["(not set)", `${"x".repeat(39)}…`]);
    const long = "word ".repeat(30);
    expect(shortChange(long, `${long}and more`)[1]).toContain("and more"); // added at the end
    expect(shortChange(`One ${long}`, `Two ${long}`)[0]).toMatch(/^One word/); // different from the start: no "…" before
  });

  it("diffs a changed file line by line (C5)", () => {
    expect(lineDiff("a\nb\nc", "a\nB\nc\nd")).toEqual([
      { kind: " ", text: "a" }, { kind: "-", text: "b" }, { kind: "+", text: "B" }, { kind: " ", text: "c" }, { kind: "+", text: "d" },
    ]);
    expect(lineDiff("a\nb", "a\nb\n")).toEqual([{ kind: " ", text: "a" }, { kind: " ", text: "b" }, { kind: "+", text: "" }]);
  });

  it("diffs a long file with a small change instead of showing it whole (AIQ-12)", () => {
    const before = Array.from({ length: 5_000 }, (_, i) => `x = ${i}`).join("\n");
    const lines = lineDiff(before, before.replace("x = 2500\n", "x = 'changed'\n"));
    expect(lines).not.toBeNull();
    expect(lines!.filter((l) => l.kind !== " ").map((l) => `${l.kind}${l.text}`)).toEqual(["-x = 2500", "+x = 'changed'"]);
  });
});
