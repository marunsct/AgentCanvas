/** The canvas (M2-T3…T6): derived from the IR, edits become commands. */
import {
  applyEdgeChanges, applyNodeChanges, Background, Controls, type Connection, type Edge, type EdgeChange, MiniMap,
  type Node, type NodeChange, ReactFlow, useNodesInitialized, useReactFlow, useUpdateNodeInternals,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { type DragEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ulid } from "ulid";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { BlastRadius } from "../api/generated";
import { useManifests } from "../api/queries";
import type { NodeManifest } from "../api/types";
import type { Command } from "../ir/commands";
import { allNames, defaultsFromSchema, innerWorkflow, uniqueName } from "../ir/model";
import { useEditor } from "../editor/store";
import { useCopilot } from "../copilot/copilot";
import { useRun } from "../run/runStore";
import { useThrottled } from "../ui/useThrottled";
import { recallView, rememberView } from "../editor/viewMemory";
import { useUi } from "../editor/ui";
import { QueryStatus } from "../ui/QueryStatus";
import { type Clip, copySelection, freeOffset, loadClip, pasteCommands, saveClip } from "./clipboard";
import { checkConnection, flowPort, nextOrder } from "./connect";
import { fitViewport } from "./fit";
import { isTyping } from "./keys";
import { tidyLayout } from "./layout";
import { baseFlow, type CanvasData, type Flow, sameData, withRun } from "./irToFlow";
import { Frames, frameSelection } from "./Frames";
import { NODE_TYPES } from "./nodes";
import { PortMenu } from "./PortMenu";
import { promptDialog } from "../ui/dialog";

export const DND_MIME = "application/agentcanvas";
const EMPTY: Flow = { nodes: [], edges: [] };
/** From this many elements, React Flow draws only those in view (a large graph stays smooth to pan and drag). */
export const VISIBLE_ONLY_FROM = 150;

/**
 * The positions a batch of React Flow changes gives the editor's layout, and whether to save them (a drop, not a
 * mouse move). While a drag is under way, none: only React Flow moves the node, and the layout (and with it every
 * element derived from the workflow) changes once, when it is dropped, instead of on every mouse move.
 */
export function positionsToSave(changes: NodeChange[]): { moved: Record<string, { x: number; y: number }>; persist: boolean } | null {
  const moved: Record<string, { x: number; y: number }> = {};
  let persist = false;
  for (const c of changes) {
    if (c.type !== "position" || !c.position) continue;
    if (c.dragging) return null;
    moved[c.id] = { x: Math.round(c.position.x), y: Math.round(c.position.y) };
    if (c.dragging === false) persist = true;
  }
  return Object.keys(moved).length ? { moved, persist } : null;
}

/** Click with one of these held adds a block to the selection, or takes it out (Shift-drag on the canvas draws a box). */
const MULTI_SELECT = ["Meta", "Control", "Shift"]; // one array for every render: React Flow listens anew for each
const DELETE_KEYS = ["Backspace", "Delete"];

const positionsOf = (ns: Node[]) => Object.fromEntries(ns.map((n) => [n.id, { x: n.position.x, y: n.position.y }]));

/** Commands that delete these canvas elements (Start and Finish stay). */
function removeCommands(ns: Node<CanvasData>[]): Command[] {
  return ns.flatMap((n): Command[] => (n.data.kind === "node" ? [{ op: "RemoveNode", id: n.id }]
    : n.data.kind === "resource" ? [{ op: "RemoveResource", id: n.id }] : []));
}

/** Copy and cut mean the text selected on the page (a run's output, a problem), not the blocks. A press on a block does
 * not clear such a selection, so it counts only while the keys do not go to the canvas. */
function meansText(target: Element): boolean {
  return !target.closest(".canvas") && window.getSelection()?.isCollapsed === false;
}

export function Canvas() {
  const wf = useEditor((s) => s.wf);
  const layout = useEditor((s) => s.layout);
  const diagnostics = useEditor((s) => s.diagnostics);
  const selected = useEditor((s) => s.selected);
  const hint = useEditor((s) => s.connectHint);
  const { dispatch, select, setPositions, setConnectHint, setFocusNode } = useEditor.getState();
  const status = useRun((s) => s.status);
  const highlight = useRun((s) => s.highlight);
  const output = useThrottled(useRun((s) => s.output), 120); // streamed text: a few redraws a second, not one per token
  const metrics = useRun((s) => s.metrics);
  const breakpoints = useEditor((s) => s.breakpoints);
  const pins = useEditor((s) => s.pins);
  const diff = useUi((s) => s.diff);
  const showBlast = useUi((s) => s.blast);
  const irHash = useEditor((s) => s.irHash);
  const blastQuery = useQuery({
    queryKey: ["blast", wf?.id, irHash], enabled: Boolean(wf && showBlast),
    queryFn: () => apiFetch<BlastRadius>(`/workflows/${wf!.id}/blast-radius`),
  });
  const blast = useMemo(() => {
    if (!showBlast || !blastQuery.data) return null;
    const ungated = new Set(blastQuery.data.ungated ?? []);
    return Object.fromEntries((blastQuery.data.nodes ?? []).map((n) => [
      n.node_id, { effects: [...new Set((n.capabilities ?? []).map((c) => c.effect))], ungated: ungated.has(n.node_id) },
    ]));
  }, [showBlast, blastQuery.data]);
  const manifests = useManifests();
  const rf = useReactFlow();

  const drill = useEditor((s) => s.drill);
  // drill-in (M2-T13): the canvas shows a subgraph's steps read-only, with live status from nested events
  // a Copilot proposal (S14) is previewed in place: the workflow as it would be, new and changed parts marked
  const ghost = useCopilot((s) => s.ghost);
  const copilotBusy = useCopilot((s) => s.busy);
  const view = useMemo(
    () => (ghost && !drill.length ? ghost.workflow : wf && drill.length ? innerWorkflow(wf, drill) : wf),
    [wf, drill, ghost],
  );
  const readOnly = drill.length > 0 || Boolean(ghost);
  const before = useRef(EMPTY); // where the blocks are but for the drag under way: what undoing a move goes back to
  useEffect(() => {
    if (readOnly && !view) useEditor.getState().setDrill([]); // the subgraph was removed or inlined
  }, [readOnly, view]);
  // the workflow's elements change with edits; a run's status, tokens and metrics change several times a second and
  // are laid over them, so streaming no longer rebuilds every element
  const base = useMemo(
    () => (view
      ? baseFlow(view, drill.length ? {} : layout, manifests, readOnly ? [] : diagnostics, readOnly ? null : selected,
        { breakpoints, pins, diff: ghost ? ghost.diff : readOnly ? null : diff, blast: readOnly ? null : blast })
      : EMPTY),
    [view, readOnly, drill, ghost, layout, manifests, diagnostics, selected, breakpoints, pins, diff, blast],
  );
  const derived = useMemo(() => withRun(base, { status, highlight, output, metrics }), [base, status, highlight, output, metrics]);
  before.current = derived;
  const [nodes, setNodes] = useState<Node<CanvasData>[]>(derived.nodes);
  const [edges, setEdges] = useState<Edge[]>(derived.edges);
  const shown = useRef(nodes); // what is on the canvas now, for the handlers below
  shown.current = nodes;
  const pasted = useRef<Set<string> | null>(null); // the blocks of the last paste, selected together as they arrive
  const lastHint = useRef<string | null>(null);
  const initialized = useNodesInitialized();
  const fitted = useRef(false);
  // coming back from the Workspace: the zoom and position you left with (S17)
  const restored = useRef(wf ? recallView(wf.id)?.viewport ?? null : null);

  // every block in view, none of them under the minimap
  const box = useRef<HTMLDivElement>(null);
  const fit = useCallback((padding?: number, duration?: number) => {
    const size = box.current?.getBoundingClientRect();
    const map = box.current?.querySelector(".react-flow__minimap")?.getBoundingClientRect(); // 0 wide where it is hidden
    const rects = rf.getNodes().map((n) => ({ ...n.position, width: n.measured?.width ?? 230, height: n.measured?.height ?? 90 }));
    if (!size?.width || !size.height || !rects.length) return;
    void rf.setViewport(fitViewport(rects, size, map?.width ? map : null, padding), { duration });
  }, [rf]);

  // fit once, after React Flow has measured every node (fitting earlier zooms in on a partial graph)
  useEffect(() => {
    if (initialized && !fitted.current) {
      fitted.current = true;
      if (restored.current) void rf.setViewport(restored.current);
      else fit();
    }
  }, [initialized, rf, fit]);
  // entering or leaving a subgraph shows a different graph: fit it once it is measured
  useEffect(() => {
    if (restored.current) {
      if (!drill.length) return; // the first render keeps the restored position
      restored.current = null;
    }
    const t = setTimeout(() => fit(0.2, 200), 60);
    return () => clearTimeout(t);
  }, [drill, fit]);
  useEffect(() => () => { // leaving the editor (only once the canvas was shown: not React's dev double mount)
    const { workflowId, selected: sel, drill: inside } = useEditor.getState();
    if (fitted.current && workflowId && !inside.length) rememberView(workflowId, { viewport: rf.getViewport(), selected: sel });
  }, [rf]);

  // "Convert to subgraph" (M2-T13): the server computes the refactoring; it lands as ordinary, undoable commands
  useEffect(() => {
    useEditor.getState().setGroup(async () => {
      const st = useEditor.getState();
      if (st.drill.length || !st.wf) return;
      const picked = rf.getNodes().filter((n) => n.selected && n.data.kind === "node").map((n) => n.id);
      const chosen = picked.length ? picked : st.wf.nodes.some((n) => n.id === st.selected) ? [st.selected!] : [];
      if (!chosen.length) {
        st.setNotice({ kind: "info", text: "Select the steps to group first (Ctrl/⌘-click them or drag a selection box)." });
        return;
      }
      const at = st.layout[chosen[0]];
      const cmds = await st.refactor("subgraph", { node_ids: chosen });
      const add = cmds?.find((c) => c.op === "AddNode");
      if (add?.op === "AddNode") {
        if (at) st.setPositions({ [add.node.id]: at }, true);
        st.select(add.node.id);
      }
    });
    return () => useEditor.getState().setGroup(null);
  }, [rf]);

  // "Frame" (layout only): a labelled box around the selected steps and resources
  useEffect(() => {
    useEditor.getState().setFrame(async () => {
      const st = useEditor.getState();
      if (st.drill.length) return;
      const picked = rf.getNodes().filter((n) => n.selected && n.data.kind !== "terminal").map((n) => n.id);
      const chosen = picked.length ? picked : st.selected ? [st.selected] : [];
      if (!chosen.length) {
        st.setNotice({ kind: "info", text: "Select the steps to frame first (Ctrl/⌘-click them or drag a selection box)." });
        return;
      }
      const label = (await promptDialog({ title: "Frame the selected steps", confirm: "Frame", input: { label: "Label", value: "Group", required: true } }))?.trim();
      if (label) frameSelection(chosen, label);
    });
    return () => useEditor.getState().setFrame(null);
  }, [rf]);

  // keep React Flow's measurements and its (multi-)selection when the IR changes. When the editor selected an element
  // the canvas had not (a block just added or pasted), the selection is that alone: with the old one kept beside it,
  // Delete removed both and dragging moved both
  useEffect(() => {
    const want = derived.nodes.find((n) => n.selected)?.id;
    const fresh = !want || shown.current.find((n) => n.id === want)?.selected ? null
      : pasted.current?.has(want) ? pasted.current : new Set([want]);
    setNodes((prev) => {
      const byId = new Map(prev.map((n) => [n.id, n]));
      return derived.nodes.map((n) => {
        const old = byId.get(n.id);
        const selected = fresh ? fresh.has(n.id) : Boolean(old?.selected);
        if (!old) return { ...n, selected };
        return {
          ...n, measured: old.measured, width: old.width, height: old.height, dragging: old.dragging,
          position: old.dragging ? old.position : n.position, // a run's tick mid-drag must not pull the node back
          selected,
          // the same object when nothing in it changed, so the memoised node does not re-render: a status or a
          // streamed token on one node used to redraw every node
          data: sameData(old.data, n.data) ? old.data : n.data,
        };
      });
    });
    setEdges((prev) => {
      const sel = new Set(fresh ? [] : prev.filter((e) => e.selected).map((e) => e.id));
      return derived.edges.map((e) => ({ ...e, selected: sel.has(e.id) }));
    });
  }, [derived]);

  useEffect(() => {
    setFocusNode((id) => {
      const edge = rf.getEdge(id);
      if (edge) { // an arrow (from the Problems dock): select it and show both ends
        setNodes((ns) => ns.map((n) => (n.selected ? { ...n, selected: false } : n)));
        setEdges((es) => es.map((e) => ({ ...e, selected: e.id === id })));
        void rf.fitView({ nodes: [{ id: edge.source }, { id: edge.target }], duration: 300, maxZoom: 1.2 });
        return;
      }
      setNodes((ns) => ns.map((n) => ({ ...n, selected: n.id === id }))); // focusing from elsewhere: only this one
      select(id);
      void rf.fitView({ nodes: [{ id }], duration: 300, maxZoom: 1.2 });
    });
    return () => setFocusNode(null);
  }, [rf, select, setFocusNode]);

  // "Tidy up" (ELK) needs React Flow's measured sizes, so the canvas registers it
  useEffect(() => {
    useEditor.getState().setTidy(async () => {
      const from = positionsOf(rf.getNodes());
      const positions = await tidyLayout(rf.getNodes(), rf.getEdges());
      useEditor.getState().setPositions(positions, true, from);
      requestAnimationFrame(() => fit(undefined, 300));
    });
    return () => useEditor.getState().setTidy(null);
  }, [rf, fit]);

  // copy, cut, paste, duplicate, select all (M2-T10); ignored while typing in a form field
  useEffect(() => {
    const paste = (clip: Clip) => {
      const st = useEditor.getState();
      // a subgraph or a Copilot proposal on show is read-only: pasting went into the top level, out of sight
      if (!st.wf || st.drill.length || useCopilot.getState().ghost) {
        st.setNotice({ kind: "info", text: "Paste works on the workflow itself: leave the subgraph or the Copilot preview first." });
        return;
      }
      const offset = freeOffset(clip, shown.current.map((n) => n.position));
      const { commands, positions, ids } = pasteCommands(st.wf, clip, offset);
      pasted.current = new Set(ids);
      st.dispatch(commands);
      if (useEditor.getState().wf === st.wf) return; // refused, and the notice says why
      st.setPositions(positions, true);
      st.select(ids[0]);
    };
    const onKey = (e: KeyboardEvent) => {
      const target = e.target instanceof Element ? e.target : document.body;
      if (isTyping(target) || target.closest("[role=dialog]")) return;
      if (!(e.metaKey || e.ctrlKey) || e.shiftKey || e.altKey) return;
      const st = useEditor.getState();
      const key = e.key.toLowerCase();
      const picked = shown.current.filter((n) => n.selected);
      const copy = () => {
        const on = useCopilot.getState().ghost?.workflow ?? (st.wf && innerWorkflow(st.wf, st.drill)); // the workflow on show
        return on ? copySelection(on, picked.map((n) => n.id), positionsOf(picked)) : null;
      };
      if ((key === "c" || key === "x") && !meansText(target)) {
        const clip = copy();
        if (!clip) return; // nothing selected: what was copied before stays
        if (key === "x" && (st.drill.length || useCopilot.getState().ghost)) {
          st.setNotice({ kind: "info", text: "Cut works on the workflow itself: leave the subgraph or the Copilot preview first." });
          return;
        }
        saveClip(clip);
        if (key === "x") {
          st.dispatch(removeCommands(picked));
          if (useEditor.getState().wf !== st.wf) st.select(null);
        }
      } else if (key === "v") {
        const clip = loadClip();
        if (clip) paste(clip);
        else st.setNotice({ kind: "info", text: "Nothing to paste yet: select blocks and copy them first (Ctrl/⌘+C)." });
      } else if (key === "d") {
        e.preventDefault(); // the browser's bookmark
        const clip = copy();
        if (clip) paste(clip);
      } else if (key === "a" && (target === document.body || target.closest(".canvas"))) {
        e.preventDefault(); // the page's text
        setNodes((ns) => ns.map((n) => (n.selected ? n : { ...n, selected: true })));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [rf]);

  const onNodesChange = useCallback((changes: NodeChange<Node<CanvasData>>[]) => {
    setNodes((ns) => applyNodeChanges(changes, ns));
    if (useEditor.getState().drill.length) return; // read-only view: nothing is saved
    const picks = changes.filter((c) => c.type === "select");
    if (picks.length) pasted.current = null;
    const terminal = (id: string) => id === "START" || id === "END";
    const on = picks.filter((c) => c.selected);
    if (on.length) select(on.filter((c) => !terminal(c.id)).at(-1)?.id ?? null);
    else if (picks.some((c) => c.id === useEditor.getState().selected)) {
      // Ctrl/⌘-click took out the block the Inspector shows: show another one still selected, or none
      const off = new Set(picks.map((c) => c.id));
      select(shown.current.filter((n) => n.selected && !off.has(n.id) && !terminal(n.id)).at(-1)?.id ?? null);
    }
    const save = positionsToSave(changes);
    if (save) setPositions(save.moved, save.persist, positionsOf(before.current.nodes));
  }, [select, setPositions]);

  const onEdgesChange = useCallback((changes: EdgeChange[]) => setEdges((es) => applyEdgeChanges(changes, es)), []);

  // React Flow error 008: an edge references a handle that was not measured yet (a handle rendered after the
  // node's first measurement). Re-measure both ends a few times instead of leaving the edge invisible (FAQ F-03).
  const updateInternals = useUpdateNodeInternals();
  const remeasured = useRef(new Map<string, number>());
  const onError = useCallback((code: string, message: string) => {
    const edgeId = code === "008" ? /edge id: ([^\s.]+)/.exec(message)?.[1] : undefined;
    const edge = edgeId ? rf.getEdge(edgeId) : undefined;
    const tries = edgeId ? remeasured.current.get(edgeId) ?? 0 : 99;
    if (!edge || tries >= 5) {
      console.warn(`[React Flow ${code}] ${message}`);
      return;
    }
    remeasured.current.set(edgeId!, tries + 1);
    setTimeout(() => updateInternals([edge.source, edge.target]), 50 * (tries + 1));
  }, [rf, updateInternals]);

  const onDelete = useCallback(({ nodes: ns, edges: es }: { nodes: Node<CanvasData>[]; edges: Edge[] }) => {
    if (useEditor.getState().drill.length) return;
    const cmds = removeCommands(ns);
    const removed = new Set(ns.map((n) => n.id));
    for (const e of es) if (!removed.has(e.source) && !removed.has(e.target)) cmds.push({ op: "Disconnect", id: e.id });
    if (cmds.length) dispatch(cmds);
    if (ns.some((n) => n.id === useEditor.getState().selected)) select(null);
  }, [dispatch, select]);

  const isValidConnection = useCallback((c: Connection | Edge) => {
    if (!wf || useEditor.getState().drill.length) return false;
    const v = checkConnection(wf, manifests, c as Connection);
    const next = v.ok ? null : v.reason ?? "not allowed";
    if (next !== lastHint.current) {
      lastHint.current = next;
      setConnectHint(next);
    }
    return v.ok;
  }, [wf, manifests, setConnectHint]);

  const onConnect = useCallback((c: Connection) => {
    if (!wf || useEditor.getState().drill.length) return;
    const v = checkConnection(wf, manifests, c);
    if (!v.ok) return;
    const id = `e_${ulid()}`;
    const edge = v.kind === "wiring"
      ? {
          id, kind: "wiring" as const, source: { node: c.source, port: c.sourceHandle },
          target: { node: c.target, port: c.targetHandle }, order: nextOrder(wf, c.target, c.targetHandle),
        }
      : { id, kind: "flow" as const, target: { node: c.target, port: null }, source: { node: c.source, port: flowPort(c.sourceHandle) } };
    dispatch([{ op: "Connect", edge }]);
  }, [wf, manifests, dispatch]);

  const onDrop = useCallback((ev: DragEvent) => {
    ev.preventDefault();
    const raw = ev.dataTransfer.getData(DND_MIME);
    const [type, presetJson] = raw.split("\n");
    if (!wf || !manifests.has(type)) return;
    const preset = presetJson ? (JSON.parse(presetJson) as Preset) : undefined;
    addElement(type, rf.screenToFlowPosition({ x: ev.clientX, y: ev.clientY }), preset);
  }, [wf, manifests, rf]);

  return (
    <div ref={box} className="canvas" onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = "move"; }} onDrop={onDrop}>
      <ReactFlow
        nodes={nodes} edges={edges} nodeTypes={NODE_TYPES}
        onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onDelete={onDelete}
        onConnect={onConnect} isValidConnection={isValidConnection} onError={onError}
        onConnectEnd={() => { lastHint.current = null; setTimeout(() => setConnectHint(null), 1500); }}
        onNodeClick={(e, n) => { if (!e.ctrlKey && !e.metaKey && !e.shiftKey) useUi.getState().pick(n.id); }}
        onPaneClick={() => { select(null); useUi.getState().pick(null); }}
        onNodeDoubleClick={(_, n) => {
          if (n.data.type === "core.subgraph") useEditor.getState().setDrill([...useEditor.getState().drill, n.id]);
        }}
        nodesDraggable={!readOnly} nodesConnectable={!readOnly}
        onDoubleClick={(e) => {
          if (!(e.target as HTMLElement).classList.contains("react-flow__pane")) return;
          useUi.getState().openPalette(rf.screenToFlowPosition({ x: e.clientX, y: e.clientY }));
        }}
        zoomOnDoubleClick={false} multiSelectionKeyCode={MULTI_SELECT}
        deleteKeyCode={readOnly ? null : DELETE_KEYS} minZoom={0.1} proOptions={{ hideAttribution: false }}
        onlyRenderVisibleElements={nodes.length >= VISIBLE_ONLY_FROM}
      >
        <Frames />
        <Background gap={16} />
        <MiniMap pannable zoomable />
        {/* the button starts React Flow's own fit, which knows no minimap: ours follows it */}
        <Controls onFitView={() => void rf.fitView().then(() => fit())} />
      </ReactFlow>
      <PortMenu />
      {hint && <div className="connect-hint" role="status">✋ {hint}</div>}
      {showBlast && !readOnly && (blastQuery.isLoading || blastQuery.isError) && (
        // a safety view: a failed request must not look like "no effects"
        <div className="blast-status" data-testid="blast-status"><QueryStatus q={blastQuery} what="the blast radius" /></div>
      )}
      {drill.length > 0 && <SubgraphCrumbs />}
      {diff && !ghost && !readOnly && !drill.length && (
        // the colours stay after the Versions tab is closed: say what they mean and how to drop them
        <div className="diff-chip" role="status" data-testid="diff-chip">
          Comparing with v{diff.against} ·{" "}
          <button type="button" className="link small" onClick={() => useUi.getState().setDiff(null)}>Clear</button>
        </div>
      )}
      {ghost && !drill.length && (
        <div className="ghost-banner" role="status" data-testid="ghost-banner">
          <span>Previewing the Copilot's proposal<span className="wide">: green is new, amber is changed</span>.</span>
          <span className="ghost-actions">
            <button type="button" className="primary small" disabled={copilotBusy}
              onClick={() => void useCopilot.getState().accept()}>Accept</button>
            <button type="button" className="small" disabled={copilotBusy}
              onClick={() => void useCopilot.getState().reject()}>Reject</button>
          </span>
        </div>
      )}
      {wf && wf.nodes.length === 0 && !ghost && ( // not over a Copilot preview of the first steps
        <div className="empty-hint">
          Click the dot on the right of <b>▶ Start</b> to pick your first step, or drag a block from the left.
          <br />New to this? Open <b>❓ Help</b> at the top for a two-minute guide.
        </div>
      )}
    </div>
  );
}

/** A palette entry that pre-fills a generic type, e.g. a workspace tool = tool.python with its import path. */
export interface Preset {
  name?: string;
  config?: Record<string, unknown>;
}

/** Where a block added without a place goes: the first step to the right of ▶ Start, anything else under the rest. */
function spotFor(step: boolean, first: boolean, taken: { x: number; y: number }[]) {
  const left = Math.min(...taken.map((p) => p.x));
  return step && first ? { x: left + 260, y: taken[0].y } : { x: left + 260, y: Math.max(...taken.map((p) => p.y)) + 160 };
}

/** Create a node or resource of `type` at `position` (used by drag & drop and the palette's click-to-add). */
export function addElement(
  type: string, position?: { x: number; y: number }, preset?: Preset, link?: (id: string) => Command[],
) {
  const { wf, layout, dispatch, setPositions, select, drill, setNotice } = useEditor.getState();
  const m = manifestCache.get(type);
  if (!wf || !m) return;
  // a subgraph or a Copilot proposal on show is read-only: the block went into the top level, out of sight
  if (drill.length || useCopilot.getState().ghost) {
    setNotice({ kind: "info", text: "Adding blocks works on the workflow itself: leave the subgraph or the Copilot preview first." });
    return;
  }
  const name = uniqueName(preset?.name ?? m.label, allNames(wf));
  const config = {
    ...defaultsFromSchema(m.config_schema as Record<string, unknown>),
    // a new AI model follows the project's model from first-run setup, so it works without filling anything in and
    // changes with it (Settings › Models)
    ...(type === "model.chat" && projectModel.current ? { ...projectModel.current, use_project_model: true } : {}),
    // a new business app block works in a run nobody starts too: as the organisation there, as you in a draft
    ...(type === "connector.app" || type === "connector.action" ? { identity: "auto" } : {}),
    ...preset?.config,
  };
  const cmd: Command = m.kind === "resource"
    ? { op: "AddResource", resource: { id: `r_${ulid()}`, type, name, config } }
    : { op: "AddNode", node: { id: `n_${ulid()}`, type, name, label: m.label, config } };
  const id = cmd.op === "AddResource" ? cmd.resource.id : cmd.op === "AddNode" ? cmd.node.id : "";
  // everything stays where it is on the screen: a block nobody had dragged was laid out anew with every block and
  // arrow added, and jumped. ■ Finish alone still makes room, to the right of the last step.
  const now = Object.fromEntries(baseFlow(wf, layout, manifestCache).nodes.filter((n) => n.id !== "END").map((n) => [n.id, n.position]));
  const at = position ?? spotFor(cmd.op === "AddNode", wf.nodes.length === 0, Object.values(now));
  dispatch([cmd, ...(link?.(id) ?? [])]); // one undo step: the new element and its connection
  setPositions({ ...now, [id]: { x: Math.round(at.x), y: Math.round(at.y) } }, true);
  select(id);
}

/** Manifests by type, filled by the palette once node types are loaded. */
export const manifestCache = new Map<string, NodeManifest>();

/** The project's default model config ({model, base_url?, api_key?}), filled by the palette from first-run setup. */
export const projectModel: { current: Record<string, unknown> | null } = { current: null };

/** Breadcrumb of the drill-in view: Workflow › subgraph › … (click to go back up). */
function SubgraphCrumbs() {
  const wf = useEditor((s) => s.wf);
  const drill = useEditor((s) => s.drill);
  if (!wf) return null;
  const names = drill.map((_, i) => {
    const parent = innerWorkflow(wf, drill.slice(0, i));
    const n = parent?.nodes.find((x) => x.id === drill[i]);
    return n?.label || n?.name || drill[i];
  });
  return (
    <nav className="subgraph-crumbs" aria-label="subgraph path">
      <button type="button" className="link" onClick={() => useEditor.getState().setDrill([])}>Workflow</button>
      {names.map((name, i) => (
        <span key={drill[i]}>
          {" › "}
          {i === names.length - 1
            ? <b>{name}</b>
            : <button type="button" className="link" onClick={() => useEditor.getState().setDrill(drill.slice(0, i + 1))}>{name}</button>}
        </span>
      ))}
      <small className="muted"> · read-only — to edit these steps, inline the subgraph</small>
    </nav>
  );
}
