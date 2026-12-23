/** Auto-layout (M2-T11): ELK layered, left to right, using React Flow's measured node sizes. ELK runs in a Web
 * Worker (layout.worker.ts) so a big graph does not freeze the page; where there is no worker (tests, a browser that
 * refuses it) it runs on the page, as before. */
import type { Edge, Node } from "@xyflow/react";
import type { ELK, ElkNode } from "elkjs/lib/elk-api";

let elk: Promise<ELK> | null = null;

/** ELK is large (~1.5 MB): loaded on the first "Tidy", not with the editor. */
function engine(): Promise<ELK> {
  elk ??= import("elkjs/lib/elk.bundled.js").then(({ default: Elk }) => new Elk());
  return elk;
}

type Pending = { graph: ElkNode; resolve: (n: ElkNode) => void; reject: (e: Error) => void };
let worker: Worker | null | undefined; // undefined: not started yet; null: none (the page lays out itself)
let seq = 0;
const pending = new Map<number, Pending>();

function onPage(p: Pending) {
  engine().then((e) => e.layout(p.graph)).then(p.resolve, p.reject);
}

function layoutWorker(): Worker | null {
  if (worker !== undefined) return worker;
  try {
    worker = typeof Worker === "undefined" ? null : new Worker(new URL("./layout.worker.ts", import.meta.url), { type: "module" });
  } catch {
    worker = null;
  }
  worker?.addEventListener("message", (e: MessageEvent<{ id: number; result?: ElkNode; error?: string }>) => {
    const p = pending.get(e.data.id);
    if (!p) return;
    pending.delete(e.data.id);
    if (e.data.error !== undefined) p.reject(new Error(e.data.error));
    else p.resolve(e.data.result!);
  });
  worker?.addEventListener("error", (e) => {
    // the worker could not start (blocked, failed to load): lay out on the page from now on, the waiting ones too
    e.preventDefault();
    worker?.terminate();
    worker = null;
    const waiting = [...pending.values()];
    pending.clear();
    waiting.forEach(onPage);
  });
  return worker;
}

function layout(graph: ElkNode): Promise<ElkNode> {
  return new Promise((resolve, reject) => {
    const p = { graph, resolve, reject };
    const w = layoutWorker();
    if (!w) return onPage(p);
    const id = ++seq;
    pending.set(id, p);
    w.postMessage({ id, graph });
  });
}

/** Tests only: forget the worker, so the next layout starts (or skips) one again. */
export function resetLayoutWorker() {
  worker?.terminate();
  worker = undefined;
  pending.clear();
}

export async function tidyLayout(nodes: Node[], edges: Edge[]): Promise<Record<string, { x: number; y: number }>> {
  const res = await layout({
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "RIGHT",
      "elk.spacing.nodeNode": "40",
      "elk.layered.spacing.nodeNodeBetweenLayers": "90",
      "elk.layered.nodePlacement.strategy": "BRANDES_KOEPF",
    },
    children: nodes.map((n) => ({ id: n.id, width: n.measured?.width ?? 230, height: n.measured?.height ?? 80 })),
    edges: edges.map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] })),
  });
  return Object.fromEntries((res.children ?? []).map((c) => [c.id, { x: Math.round(c.x ?? 0), y: Math.round(c.y ?? 0) }]));
}
