/** IR (+ layout, manifests, diagnostics, run status) -> React Flow nodes and edges. Pure; unit-tested. */
import type { Edge, Node } from "@xyflow/react";
import type { Diagnostic, Layout, NodeManifest } from "../api/types";
import { outputPort, routesOf, type IRNode, type IRResource, type WF } from "../ir/model";
import { formatMetrics, type NodeMetrics, type NodeStatus } from "../run/runStore";
import { type FrameworkBadge, frameworkBadge } from "./frameworks";

export type ElementKind = "node" | "resource" | "terminal";

export interface CanvasData extends Record<string, unknown> {
  kind: ElementKind;
  label: string;
  name: string;
  type: string;
  manifest?: NodeManifest;
  routes?: string[];
  errors: number;
  warnings: number;
  status: NodeStatus;
  disabled: boolean;
  breakpoint?: boolean;
  highlight?: boolean;
  preview?: string; // tail of the streamed tokens (M4-T3)
  metrics?: string; // "1.2k tok · $0.003 · 850 ms" for the last run (M4-T11)
  pinned?: boolean; // debug runs replay a pinned output (M4-T9)
  diff?: "added" | "changed" | "removed"; // compared with a saved version (M6-T1), or a proposal's preview
  blast?: { effects: string[]; ungated: boolean }; // blast-radius overlay (FR-X-02)
  framework?: FrameworkBadge; // agents from other frameworks, remote (A2A) and MCP agents (S16)
}

export interface FlowExtras {
  highlight?: string[];
  breakpoints?: string[];
  output?: Record<string, string>;
  metrics?: Record<string, NodeMetrics>;
  pins?: Record<string, unknown>;
  diff?: { added: string[]; changed: string[]; removed?: string[] } | null;
  blast?: Record<string, { effects: string[]; ungated: boolean }> | null;
}

export const PORT_COLORS: Record<string, string> = {
  ChatModel: "#2563eb", Tool: "#6b7280", Middleware: "#db2777", Backend: "#0d9488", Subagent: "#7c3aed",
  Schema: "#ca8a04", Store: "#0891b2", Retriever: "#16a34a", Embeddings: "#9333ea", Flow: "var(--flow)",
};

const COL_W = 260;
const ROW_H = 130;

/** The last autoPositions() answer: it is O(nodes × edges), and the canvas recomputes ~8 times a second while streaming. */
let lastAuto: { nodes: WF["nodes"]; edges: WF["edges"]; resources: WF["resources"]; out: Layout } | null = null;

/** Default positions for elements without a saved layout: columns by distance from START. */
function autoPositions(wf: WF): Layout {
  if (lastAuto && lastAuto.nodes === wf.nodes && lastAuto.edges === wf.edges && lastAuto.resources === wf.resources) return lastAuto.out;
  const out = computeAutoPositions(wf);
  lastAuto = { nodes: wf.nodes, edges: wf.edges, resources: wf.resources, out };
  return out;
}

function computeAutoPositions(wf: WF): Layout {
  const depth = new Map<string, number>([["START", 0]]);
  const flow = wf.edges.filter((e) => e.kind === "flow");
  for (let changed = true, guard = 0; changed && guard < wf.nodes.length + 2; guard++) {
    changed = false;
    for (const e of flow) {
      const d = depth.get(e.source.node);
      if (d !== undefined && !depth.has(e.target.node)) {
        depth.set(e.target.node, d + 1);
        changed = true;
      }
    }
  }
  const maxDepth = Math.max(1, ...[...depth.entries()].filter(([k]) => k !== "END").map(([, v]) => v));
  depth.set("END", maxDepth + 1);
  const rows = new Map<number, number>();
  const out: Layout = {};
  const place = (id: string, col: number) => {
    const row = rows.get(col) ?? 0;
    rows.set(col, row + 1);
    out[id] = { x: col * COL_W, y: row * ROW_H };
  };
  place("START", 0);
  wf.nodes.forEach((n) => place(n.id, depth.get(n.id) ?? 1));
  place("END", depth.get("END") ?? maxDepth + 1);
  const consumers = new Map<string, string>(); // resource id -> the first node it is wired into
  for (const e of wf.edges) if (e.kind === "wiring" && !consumers.has(e.source.node)) consumers.set(e.source.node, e.target.node);
  wf.resources.forEach((r, i) => {
    const consumer = consumers.get(r.id);
    const base = consumer ? out[consumer] : undefined;
    out[r.id] = base ? { x: base.x - 40 + (i % 3) * 30, y: base.y + ROW_H * 1.6 + (i % 2) * 50 } : { x: i * 200, y: ROW_H * 4 };
  });
  return out;
}

export type Flow = { nodes: Node<CanvasData>[]; edges: Edge[] };

/** What a run lays over the canvas: each element's status, its streamed text and metrics, the highlighted ones. */
export interface RunOverlay {
  status?: Record<string, NodeStatus>;
  highlight?: string[];
  output?: Record<string, string>;
  metrics?: Record<string, NodeMetrics>;
}

export function irToFlow(
  wf: WF,
  layout: Layout,
  manifests: Map<string, NodeManifest>,
  diagnostics: Diagnostic[] = [],
  status: Record<string, NodeStatus> = {},
  selected: string | null = null,
  extras: FlowExtras = {},
): Flow {
  const { highlight, output, metrics, ...rest } = extras;
  return withRun(baseFlow(wf, layout, manifests, diagnostics, selected, rest), { status, highlight, output, metrics });
}

/** The canvas as the workflow, its layout and the editor's choices make it, with no run on it: the canvas keeps it
 * while a run streams (`withRun` is what changes then), rather than rebuilding every element several times a second. */
export function baseFlow(
  wf: WF,
  layout: Layout,
  manifests: Map<string, NodeManifest>,
  diagnostics: Diagnostic[] = [],
  selected: string | null = null,
  extras: Omit<FlowExtras, "highlight" | "output" | "metrics"> = {},
): Flow {
  const bp = new Set(extras.breakpoints ?? []);
  const added = new Set(extras.diff?.added ?? []);
  const changed = new Set(extras.diff?.changed ?? []);
  const removed = new Set(extras.diff?.removed ?? []);
  const auto = autoPositions(wf);
  const placed = (id: string) => layout[id] ?? auto[id] ?? { x: 0, y: 0 };
  // START/END without a saved position sit left/right of whatever the user placed, never on top of it
  const steps = wf.nodes.map((n) => placed(n.id));
  const terminalPos = (id: "START" | "END") => {
    if (layout[id] || steps.length === 0) return placed(id);
    const xs = steps.map((p) => p.x);
    const y = Math.min(...steps.map((p) => p.y));
    return id === "START" ? { x: Math.min(...xs) - 240, y } : { x: Math.max(...xs) + 300, y };
  };
  const pos = (id: string) => (id === "START" || id === "END" ? terminalPos(id) : placed(id));
  const counts = new Map<string, { error: number; warning: number }>(); // diagnostics by element, counted once
  for (const d of diagnostics) {
    if (!d.node_id || (d.severity !== "error" && d.severity !== "warning")) continue;
    const c = counts.get(d.node_id) ?? { error: 0, warning: 0 };
    c[d.severity] += 1;
    counts.set(d.node_id, c);
  }
  const resources = new Map(wf.resources.map((r) => [r.id, r]));

  const element = (el: IRNode | IRResource, kind: "node" | "resource"): Node<CanvasData> => {
    const manifest = manifests.get(el.type);
    return {
      id: el.id,
      type: kind === "node" ? "widget" : "resource",
      position: pos(el.id),
      selected: el.id === selected,
      data: {
        kind, manifest, type: el.type, name: el.name, label: el.label || manifest?.label || el.name,
        routes: kind === "node" && manifest?.dynamic_outputs === "routes" ? routesOf(el as IRNode) : undefined,
        errors: counts.get(el.id)?.error ?? 0, warnings: counts.get(el.id)?.warning ?? 0, status: "idle",
        disabled: kind === "node" && Boolean((el as IRNode).disabled),
        breakpoint: bp.has(el.id), highlight: false, pinned: Boolean(extras.pins?.[el.id]),
        preview: undefined,
        metrics: undefined,
        diff: added.has(el.id) ? "added" : changed.has(el.id) ? "changed" : removed.has(el.id) ? "removed" : undefined,
        blast: extras.blast?.[el.id],
        framework: kind === "node" ? frameworkBadge(el.type, (el as IRNode).config) : undefined,
      },
    };
  };
  const terminal = (id: "START" | "END"): Node<CanvasData> => ({
    id, type: "terminal", position: pos(id), deletable: false, selected: false,
    data: { kind: "terminal", label: id, name: id, type: id, errors: 0, warnings: 0, status: "idle", disabled: false },
  });

  const nodes = [terminal("START"), ...wf.nodes.map((n) => element(n, "node")), terminal("END"),
    ...wf.resources.map((r) => element(r, "resource"))];

  const edges: Edge[] = wf.edges.map((e) => {
    if (e.kind === "wiring") {
      const src = resources.get(e.source.node);
      const out = outputPort(manifests.get(src?.type ?? ""), e.source.port);
      const color = PORT_COLORS[out?.type ?? ""] ?? "#8b5cf6";
      return {
        id: e.id, source: e.source.node, target: e.target.node, sourceHandle: out?.name ?? e.source.port ?? null,
        targetHandle: e.target.port ?? null, className: `edge-wiring${removed.has(e.id) ? " edge-removed" : ""}`, data: { kind: "wiring" },
        style: { stroke: color, strokeDasharray: "5 4", strokeWidth: 1.5 },
      };
    }
    const port = e.source.port ?? undefined;
    const route = port?.startsWith("route:") ? port.slice(6) : port; // route name, or a named output (each/empty)
    return {
      id: e.id, source: e.source.node, target: e.target.node, sourceHandle: e.source.port ?? "next", targetHandle: "in",
      label: route, className: `edge-flow${removed.has(e.id) ? " edge-removed" : ""}`, animated: false, data: { kind: e.kind },
      style: { strokeWidth: 2, stroke: "var(--flow)" },
    };
  });
  return { nodes, edges };
}

/** `flow` with a run laid over it. Elements the run does not touch keep their objects, so the canvas can tell at a
 * glance that they did not change. */
export function withRun(flow: Flow, run: RunOverlay): Flow {
  const status = run.status ?? {};
  const hl = new Set(run.highlight ?? []);
  const nodes = flow.nodes.map((n) => {
    if (n.data.kind === "terminal") return n;
    const st = status[n.id] ?? "idle", h = hl.has(n.id), out = run.output?.[n.id], m = run.metrics?.[n.id];
    if (st === "idle" && !h && !out && !m) return n;
    return {
      ...n,
      data: { ...n.data, status: st, highlight: h, preview: out ? out.slice(-120) : undefined, metrics: m ? formatMetrics(m) || undefined : undefined },
    };
  });
  const edges = flow.edges.map((e) => {
    if ((e.data as { kind?: string } | undefined)?.kind === "wiring") return e;
    const active = status[e.source] === "ok" && ["running", "ok", "interrupted"].includes(status[e.target] ?? "");
    return active ? { ...e, animated: true, style: { ...e.style, stroke: "#22c55e" } } : e;
  });
  return { nodes, edges };
}

/** Equal for the canvas: the same values, with arrays and plain objects compared by their contents. */
export function sameData(a: unknown, b: unknown): boolean {
  if (Object.is(a, b)) return true;
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => sameData(x, b[i]));
  if (!a || !b || typeof a !== "object" || typeof b !== "object" || Array.isArray(a) || Array.isArray(b)) return false;
  if (Object.getPrototypeOf(a) !== Object.prototype || Object.getPrototypeOf(b) !== Object.prototype) return false;
  const ka = Object.keys(a), kb = Object.keys(b);
  return ka.length === kb.length && ka.every((k) => sameData((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k]));
}
