import { afterEach, describe, expect, it, vi } from "vitest";
import type { NodeChange } from "@xyflow/react";

vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "builder" } }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: vi.fn(() => new Promise(() => undefined)) }));

const { resetLayoutWorker, tidyLayout } = await import("./layout");
const { positionsToSave } = await import("./Canvas");

const nodes = [{ id: "a", position: { x: 0, y: 0 }, data: {} }, { id: "b", position: { x: 0, y: 0 }, data: {} }];
const edges = [{ id: "e", source: "a", target: "b" }];

afterEach(() => { vi.unstubAllGlobals(); resetLayoutWorker(); });

/** A stand-in Web Worker: answers each layout request the way `answer` says. */
function fakeWorker(answer: (w: { emit: (type: string, data?: unknown) => void }, msg: { id: number; graph: { children: { id: string }[] } }) => void) {
  const posted: unknown[] = [];
  class FakeWorker extends EventTarget {
    constructor(public url: URL, public opts: WorkerOptions) { super(); }
    emit(type: string, data?: unknown) { this.dispatchEvent(Object.assign(new Event(type, { cancelable: true }), { data })); }
    postMessage(msg: { id: number; graph: { children: { id: string }[] } }) { posted.push(msg); setTimeout(() => answer(this, msg), 0); }
    terminate() {}
  }
  vi.stubGlobal("Worker", FakeWorker);
  return posted;
}

describe("Tidy (ELK)", () => {
  it("lays out in a Web Worker, so a big graph does not freeze the page", async () => {
    const posted = fakeWorker((w, msg) => w.emit("message", {
      id: msg.id, result: { children: msg.graph.children.map((c, i) => ({ id: c.id, x: i * 100.4, y: 7 })) },
    }));
    expect(await tidyLayout(nodes, edges)).toEqual({ a: { x: 0, y: 7 }, b: { x: 100, y: 7 } });
    expect(posted).toHaveLength(1);
  });

  it("says why the worker could not lay it out", async () => {
    fakeWorker((w, msg) => w.emit("message", { id: msg.id, error: "bad graph" }));
    await expect(tidyLayout(nodes, edges)).rejects.toThrow("bad graph");
  });

  it("lays out on the page when the worker cannot start, and where there is none", async () => {
    fakeWorker((w) => w.emit("error"));
    const first = await tidyLayout(nodes, edges);
    expect(first.b.x).toBeGreaterThan(first.a.x); // left to right
    vi.unstubAllGlobals();
    resetLayoutWorker();
    expect(typeof Worker).toBe("undefined");
    expect(await tidyLayout(nodes, edges)).toEqual(first);
  }, 30_000);
});

describe("dragging a block", () => {
  const move = (dragging: boolean | undefined): NodeChange => ({ type: "position", id: "a", position: { x: 10.4, y: 5.6 }, dragging });

  it("leaves the editor's layout alone until the block is dropped", () => {
    expect(positionsToSave([move(true)])).toBeNull(); // every mouse move used to rebuild the whole canvas
    expect(positionsToSave([move(false)])).toEqual({ moved: { a: { x: 10, y: 6 } }, persist: true });
    expect(positionsToSave([move(undefined)])).toEqual({ moved: { a: { x: 10, y: 6 } }, persist: false });
    expect(positionsToSave([{ type: "select", id: "a", selected: true }])).toBeNull();
  });
});
