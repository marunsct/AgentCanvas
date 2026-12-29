/** Copy/paste of canvas selections (M2-T10): nodes and resources with their internal edges, re-identified on paste. */
import { ulid } from "ulid";
import type { Command } from "../ir/commands";
import { allNames, type IREdge, type IRNode, type IRResource, uniqueName, type WF } from "../ir/model";
import type { Layout, Position } from "../api/types";

export interface Clip {
  nodes: IRNode[];
  resources: IRResource[];
  edges: IREdge[];
  positions: Layout;
}

const KEY = "agentcanvas.clipboard"; // forgotten with the session (api/auth.ts)
let memory: Clip | null = null; // when the browser's storage is off or full: this tab still pastes

/** Keep copied blocks for the next paste, in this browser: it outlives a reload and reaches its other tabs. */
export function saveClip(clip: Clip): void {
  memory = clip;
  try {
    localStorage.setItem(KEY, JSON.stringify(clip));
    memory = null; // the storage has it, and a later copy in another tab replaces it
  } catch { /* the copy in memory stays */ }
}

export function loadClip(): Clip | null {
  if (memory) return memory;
  try {
    const kept = JSON.parse(localStorage.getItem(KEY) ?? "null") as Clip | null;
    return kept && [kept.nodes, kept.resources, kept.edges].every(Array.isArray) && kept.positions ? kept : null;
  } catch {
    return null;
  }
}

/** How far to move the pasted blocks so that none lands exactly on a block already there (a second paste did). */
export function freeOffset(clip: Clip, taken: Position[], step = 40): number {
  const at = new Set(taken.map((p) => `${Math.round(p.x)},${Math.round(p.y)}`));
  let offset = step;
  while (Object.values(clip.positions).some((p) => at.has(`${Math.round(p.x + offset)},${Math.round(p.y + offset)}`))) offset += step;
  return offset;
}

export function copySelection(wf: WF, ids: string[], layout: Layout): Clip | null {
  const set = new Set(ids);
  const nodes = wf.nodes.filter((n) => set.has(n.id));
  const resources = wf.resources.filter((r) => set.has(r.id));
  if (!nodes.length && !resources.length) return null;
  const edges = wf.edges.filter((e) => set.has(e.source.node) && set.has(e.target.node));
  const positions = Object.fromEntries(ids.filter((id) => layout[id]).map((id) => [id, layout[id]]));
  return structuredClone({ nodes, resources, edges, positions });
}

/** Commands that paste `clip` into `wf` with fresh ids and unique names, plus the new positions. */
export function pasteCommands(wf: WF, clip: Clip, offset = 40): { commands: Command[]; positions: Layout; ids: string[] } {
  const taken = allNames(wf);
  const idMap = new Map<string, string>();
  const commands: Command[] = [];
  for (const n of clip.nodes) {
    const id = `n_${ulid()}`;
    idMap.set(n.id, id);
    const name = uniqueName(n.name, taken);
    taken.push(name);
    commands.push({ op: "AddNode", node: { ...n, id, name } });
  }
  for (const r of clip.resources) {
    const id = `r_${ulid()}`;
    idMap.set(r.id, id);
    const name = uniqueName(r.name, taken);
    taken.push(name);
    commands.push({ op: "AddResource", resource: { ...r, id, name } });
  }
  for (const e of clip.edges) {
    const source = idMap.get(e.source.node), target = idMap.get(e.target.node);
    if (!source || !target) continue; // from Start or to Finish: select all picks them, and they are not copied
    commands.push({ op: "Connect", edge: { ...e, id: `e_${ulid()}`, source: { ...e.source, node: source }, target: { ...e.target, node: target } } });
  }
  const positions: Layout = {};
  for (const [old, pos] of Object.entries(clip.positions)) {
    const id = idMap.get(old);
    if (id) positions[id] = { x: pos.x + offset, y: pos.y + offset };
  }
  return { commands, positions, ids: [...idMap.values()] };
}
