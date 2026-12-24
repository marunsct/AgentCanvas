import { describe, expect, it } from "vitest";
import { lineDiff } from "./diff";
import { kindOf, starter } from "./starters";
import { withItemDefaults } from "../ui/rjsfTemplates";

describe("Copilot code diff (S17)", () => {
  it("marks added and removed lines and keeps the rest", () => {
    const d = lineDiff("a\nb\nc\n", "a\nB\nc\nd\n");
    expect(d.map((l) => `${l.kind}:${l.text}`)).toEqual(["same:a", "del:b", "add:B", "same:c", "add:d"]);
    expect(lineDiff("", "x\n")).toEqual([{ kind: "add", text: "x" }]);
    expect(lineDiff("same\n", "same\n")).toEqual([{ kind: "same", text: "same" }]);
  });
});

describe("Copilot code diff on long files (AIQ-12)", () => {
  const file = (n: number) => Array.from({ length: n }, (_, i) => `line ${i}`);

  it("finds a small change in a long file quickly, without showing the whole file as replaced", () => {
    const before = file(20_000);
    const after = [...before];
    after[10_000] = "changed";
    after.splice(15_000, 0, "inserted");
    const started = performance.now();
    const d = lineDiff(before.join("\n") + "\n", after.join("\n") + "\n");
    expect(performance.now() - started).toBeLessThan(1_000);
    const changes = d.filter((l) => l.kind !== "same").map((l) => `${l.kind}:${l.text}`);
    expect(changes).toEqual(["del:line 10000", "add:changed", "add:inserted"]);
    expect(d.length).toBe(20_002);
  });

  it("gives the fewest changes, also when lines repeat", () => {
    const show = (a: string, b: string) => lineDiff(a, b).map((l) => `${l.kind[0]}${l.text}`).join(" ");
    expect(show("a\nb\nc\na\nb\nb\na\n", "c\nb\na\nb\na\nc\n").split(" ").filter((x) => x[0] !== "s")).toHaveLength(5);
    expect(show("x\n", "")).toBe("dx");
    expect(show("a\nb\n", "b\na\n").split(" ").filter((x) => x[0] !== "s")).toHaveLength(2);
    // every line of both sides is there, in order
    const d = lineDiff("a\nb\nc\nd\ne\n", "a\nx\nc\ny\ne\nz\n");
    expect(d.filter((l) => l.kind !== "add").map((l) => l.text)).toEqual(["a", "b", "c", "d", "e"]);
    expect(d.filter((l) => l.kind !== "del").map((l) => l.text)).toEqual(["a", "x", "c", "y", "e", "z"]);
  });

  it("shows a change too big to work out as removed, then added", () => {
    const before = file(3_000), after = file(3_000).map((l) => l + "!");
    const d = lineDiff(before.join("\n"), after.join("\n"));
    expect(d.slice(0, 3_000).every((l) => l.kind === "del") && d.slice(3_000).every((l) => l.kind === "add")).toBe(true);
  });
});

describe("starter code (S17)", () => {
  it("knows the folder of shared and per-workflow files", () => {
    expect(kindOf("scripts/a.py")).toBe("scripts");
    expect(kindOf("flows/wf_x/tools/a.py")).toBe("tools");
    expect(kindOf("flows/wf_x/helpers.py")).toBe("other");
    expect(starter("flows/wf_x/scripts/a.py")).toContain("def run(state: dict) -> dict:");
    expect(starter("tools/look up.py")).toContain("def look_up(query: str) -> str:");
    expect(starter("notes.md")).toBe("");
  });
});

describe("settings forms (S17)", () => {
  it("new list items start empty instead of null", () => {
    const schema = { type: "object", properties: { approve_tools: { type: "array", items: { type: "string" } },
      kinds: { type: "array", items: { type: "string", enum: ["a"] } } } };
    const out = withItemDefaults(schema) as typeof schema & { properties: { approve_tools: { items: { default?: string } }; kinds: { items: { default?: string } } } };
    expect(out.properties.approve_tools.items.default).toBe("");
    expect(out.properties.kinds.items.default).toBeUndefined(); // an enum keeps its own choice
    expect((schema.properties.approve_tools.items as { default?: string }).default).toBeUndefined(); // not mutated
  });
});
