// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Command } from "../ir/commands";
import { normalize } from "../ir/model";

/** What the store asked of the server, and what it answers (a function may wait or throw). */
const asked: { path: string; method: string; json?: Record<string, unknown>; version?: number }[] = [];
let answer: (path: string, method: string) => unknown = () => undefined;
let builder = true;
const out = (id: string, version = 1, ir: object = {}) => ({
  id, project_id: "prj_default", version, ir_hash: "h", diagnostics: [], inverse: [], layout: { n1: { x: 0, y: 0 } },
  ir: { id, name: id, nodes: [{ id: "n1", type: "core.llm", name: "one" }, { id: "n2", type: "core.llm", name: "two" }], ...ir },
});
vi.mock("../api/client", () => {
  class ApiError extends Error {
    constructor(public status: number, message: string) { super(message); }
  }
  return {
    ApiError,
    apiFetch: vi.fn(async (path: string, opts: { method?: string; json?: Record<string, unknown>; version?: number } = {}) => {
      const method = opts.method ?? "GET";
      asked.push({ path, method, json: opts.json, version: opts.version });
      return await answer(path, method) ?? (path.endsWith("/layout") ? {} : out(path.split("/")[2], (opts.version ?? 0) + 1));
    }),
  };
});
vi.mock("../api/session", () => ({ can: () => builder, canOrg: () => true, setProjectRole: () => {}, ME: { role: "viewer" } }));
const followProject = vi.hoisted(() => vi.fn(() => false));
vi.mock("../api/queries", () => ({ PROJECT_ID: "prj_default", followProject }));

const { ApiError } = await import("../api/client");
const { coalesce, hasUnsavedEdits, useEditor } = await import("./store");
const ed = () => useEditor.getState();
const patch = (id: string, p: object): Command => ({ op: "UpdateNode", id, patch: p }) as Command;
const sent = (end: string) => asked.filter((r) => r.path.endsWith(end) && r.method !== "GET");

beforeEach(async () => {
  vi.useFakeTimers();
  localStorage.clear();
  builder = true;
  answer = () => undefined;
  ed().reset();
  await ed().load("wf_1");
  asked.length = 0;
});
afterEach(async () => {
  await vi.runAllTimersAsync(); // nothing of one test is saved in the next
  vi.useRealTimers();
});

describe("moving blocks", () => {
  it("saves a row of moves once, and one undo takes a move back where the others stay", async () => {
    ed().setPositions({ n1: { x: 50, y: 0 } }, true, { n1: { x: 0, y: 0 } });
    ed().setPositions({ n2: { x: 9, y: 9 } }, true);
    expect(hasUnsavedEdits()).toBe(true);
    await vi.advanceTimersByTimeAsync(400);
    expect(sent("/layout").map((r) => r.json)).toEqual([{ positions: { n1: { x: 50, y: 0 }, n2: { x: 9, y: 9 } } }]);
    expect(hasUnsavedEdits()).toBe(false);
    ed().undo();
    expect(ed().layout).toMatchObject({ n1: { x: 0, y: 0 }, n2: { x: 9, y: 9 } });
    ed().redo();
    expect(ed().layout.n1).toEqual({ x: 50, y: 0 });
    expect([ed().undoStack.length, ed().redoStack.length]).toEqual([1, 0]);
  });

  it("waits for a new block to be saved first, since the server drops the place of a block it does not know", async () => {
    let saved!: () => void;
    answer = (path) => (path.endsWith("/commands") ? new Promise((r) => { saved = () => r(out("wf_1", 2)); }) : undefined);
    ed().dispatch([{ op: "AddNode", node: { id: "n3", type: "core.llm", name: "three" } } as Command]);
    ed().setPositions({ n3: { x: 5, y: 5 } }, true);
    await vi.advanceTimersByTimeAsync(1000);
    expect(sent("/layout")).toEqual([]);
    saved();
    await vi.advanceTimersByTimeAsync(200);
    expect(sent("/layout")).toHaveLength(1);
  });

  it("says when the places could not be saved, unless another workflow is open by then", async () => {
    answer = (path) => { if (path.endsWith("/layout")) throw new Error("down"); };
    ed().setPositions({ n1: { x: 1, y: 1 } }, true);
    await vi.advanceTimersByTimeAsync(500);
    expect(ed().notice).toEqual({ kind: "error", text: "Positions not saved: down" });
  });

  it("keeps the last moves when another workflow is opened at once, and does not mix them into it", async () => {
    ed().setPositions({ n1: { x: 7, y: 7 } }, true);
    ed().reset();
    await ed().load("wf_2");
    await vi.advanceTimersByTimeAsync(1000);
    expect(sent("/layout").map((r) => r.path)).toEqual(["/workflows/wf_1/layout"]);
    expect(ed().layout.n1).toEqual({ x: 0, y: 0 });
  });

  it("by someone who may only look are not sent", async () => {
    builder = false;
    ed().setPositions({ n1: { x: 7, y: 7 } }, true, { n1: { x: 0, y: 0 } });
    ed().dispatch([patch("n1", { name: "x" })]);
    await vi.advanceTimersByTimeAsync(1000);
    expect(asked).toEqual([]);
    expect(ed().wf?.nodes[0].name).toBe("one");
    expect(ed().notice?.text).toBe("View only: your role (viewer) cannot edit workflows.");
    expect(await ed().refactor("subgraph", {})).toBeNull();
  });
});

describe("opening workflows", () => {
  it("shows the one asked for last, whichever answers first", async () => {
    let slow!: () => void;
    answer = (path) => (path === "/workflows/wf_a" ? new Promise((r) => { slow = () => r(out("wf_a")); }) : undefined);
    const a = ed().load("wf_a");
    await ed().load("wf_b");
    slow();
    await a;
    expect(ed().workflowId).toBe("wf_b");
  });

  it("goes to the project of a workflow of another one, instead of showing it with this project's blocks", async () => {
    answer = () => ({ ...out("wf_9"), project_id: "prj_other" });
    followProject.mockReturnValueOnce(true); // the page is loading again in that project
    await ed().load("wf_9");
    expect(ed().workflowId).toBe("wf_1");
    await ed().load("wf_9"); // it cannot be followed (storage blocked): shown all the same
    expect(ed().workflowId).toBe("wf_9");
  });

  it("forgets undo steps of another version, and keeps them for the same one", async () => {
    useEditor.setState({ version: 4, undoStack: [[patch("n1", {})]], redoStack: [[patch("n1", {})]] });
    answer = () => out("wf_1", 4);
    await ed().load("wf_1", { keepEdits: true });
    expect([ed().undoStack.length, ed().redoStack.length]).toEqual([1, 1]);
    answer = () => out("wf_1", 5);
    await ed().load("wf_1");
    expect([ed().undoStack.length, ed().redoStack.length]).toEqual([0, 0]);
  });
});

describe("leaving the page", () => {
  const leave = () => { const e = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented; };
  it("asks only while an edit is not saved", async () => {
    expect(leave()).toBe(false);
    ed().dispatch([patch("n1", { label: "x" })], { debounceMs: 400 });
    expect(leave()).toBe(true);
    await vi.advanceTimersByTimeAsync(400);
    expect(leave()).toBe(false);
  });
});

describe("what is kept in this browser for a workflow", () => {
  it("comes back with it: breakpoints, pinned outputs and stand-in replies", async () => {
    ed().toggleBreakpoint("n1");
    ed().toggleBreakpoint("n2");
    ed().toggleBreakpoint("n1");
    ed().setPin("n1", { a: 1 });
    ed().setPin("n2", { b: 1 });
    ed().setPin("n2", null);
    ed().setMock("gpt", ["hi"]);
    ed().setMock("other", ["x"]);
    ed().setMock("other", []);
    ed().reset();
    await ed().load("wf_2");
    expect(ed()).toMatchObject({ breakpoints: [], pins: {}, mocks: {} }); // another workflow has its own
    await ed().load("wf_1");
    expect([ed().breakpoints, ed().pins, ed().mocks]).toEqual([["n2"], { n1: { a: 1 } }, { gpt: ["hi"] }]);
  });

  it("starts empty when it cannot be read", async () => {
    localStorage.setItem("agentcanvas.pins.wf_1", "{oops");
    await ed().load("wf_1");
    expect(ed().pins).toEqual({});
  });
});

describe("a change the server saved for this editor (the Copilot's Accept)", () => {
  it("is one undo step, with the edits typed meanwhile on top", () => {
    useEditor.setState({ redoStack: [[patch("n1", {})]] });
    ed().dispatch([patch("n1", { label: "typed" })], { debounceMs: 400 });
    ed().adopt("wf_1", { ...out("wf_1", 5), inverse: [patch("n2", {})] } as never);
    expect(ed()).toMatchObject({ version: 5, undoStack: [[patch("n2", {})]], redoStack: [] });
    expect(ed().wf?.nodes[0].label).toBe("typed");
  });

  it("is shown even when an edit typed meanwhile no longer fits, and says so", async () => {
    ed().dispatch([patch("n2", { label: "typed" })], { debounceMs: 400 });
    ed().adopt("wf_1", { ...out("wf_1", 5, { nodes: [{ id: "n1", type: "core.llm", name: "one" }] }), inverse: [] } as never);
    expect(ed().version).toBe(5);
    expect(ed().wf?.nodes.map((n) => n.id)).toEqual(["n1"]);
    expect(ed().notice).toMatchObject({ kind: "error" });
    await vi.advanceTimersByTimeAsync(1000);
    expect(sent("/commands")).toEqual([]); // the edit is of a block that is gone
  });

  it("does not replace another workflow opened meanwhile", () => {
    ed().adopt("wf_other", out("wf_other", 9) as never);
    expect(ed()).toMatchObject({ workflowId: "wf_1", version: 1 });
  });
});

describe("a refactoring", () => {
  it("is computed from the saved workflow, then made as an edit", async () => {
    answer = (path) => (path.endsWith("/refactor/inline") ? { commands: [patch("n1", { label: "inlined" })] } : undefined);
    ed().dispatch([patch("n1", { label: "typed" })], { debounceMs: 400 });
    await ed().refactor("inline", { node: "n1" });
    expect(asked.map((r) => r.path)).toEqual(["/workflows/wf_1/commands", "/workflows/wf_1/refactor/inline"]);
    expect(ed().wf?.nodes[0].label).toBe("inlined");
  });

  it("says why it was refused", async () => {
    answer = (path) => { if (path.includes("/refactor/")) throw new ApiError(422, "pick connected steps" as never); };
    expect(await ed().refactor("subgraph", {})).toBeNull();
    expect(ed().notice).toEqual({ kind: "error", text: "pick connected steps" });
  });
});

describe("typing in a form", () => {
  it("is one command per block, unless one patch cannot say both", () => {
    const typed = [patch("n1", { config: { a: 1 } }), patch("n1", { config: { b: null } })].reduce(coalesce, [] as Command[]);
    expect(typed).toEqual([patch("n1", { config: { a: 1, b: null } })]);
    expect(coalesce(typed, patch("n2", {}))).toHaveLength(2);
    // removed, then set to an object: merged into the old value it would bring the old keys back
    expect([patch("n1", { config: { m: null } }), patch("n1", { config: { m: { x: 1 } } })].reduce(coalesce, [] as Command[])).toHaveLength(2);
  });
});
