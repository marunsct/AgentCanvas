/** Reviewing a Copilot proposal change by change (FR-COP-01): what each command does in words, which commands need
 * which (a wire needs the step it connects), and the canvas preview of the ones ticked, removed blocks included. */
import { applyLocal, type Command } from "../ir/commands";
import type { WF } from "../ir/model";
import { lineDiff as diffLines } from "../workspace/diff";

export interface ReviewDiff { added: string[]; changed: string[]; removed: string[] }

const nameOf = (wf: WF, id: string) => {
  const el = [...wf.nodes, ...wf.resources].find((x) => x.id === id);
  return el ? `“${el.label || el.name}”` : id === "START" ? "Start" : id === "END" ? "Finish" : "a step";
};

/** The command in the person's words, read against the workflow it applies to (and the commands before it).
 * `frameworks` names the framework ids (`crewai` → "CrewAI") for a framework switch. */
export function describe(cmd: Command, wf: WF, frameworks: Record<string, string> = {}): string {
  switch (cmd.op) {
    case "AddNode": return `Add the step “${cmd.node.label || cmd.node.name}”`;
    case "RemoveNode": return `Remove the step ${nameOf(wf, cmd.id)}`;
    case "UpdateNode": return `Change the settings of ${nameOf(wf, cmd.id)}`;
    case "ReplaceNode": return `Change the settings of ${nameOf(wf, cmd.node.id)}`;
    case "RenameNode": return `Rename ${nameOf(wf, cmd.id)} to “${cmd.name}”`;
    case "AddResource": return `Add “${cmd.resource.label || cmd.resource.name}”`;
    case "RemoveResource": return `Remove ${nameOf(wf, cmd.id)}`;
    case "UpdateResource": return `Change the settings of ${nameOf(wf, cmd.id)}`;
    case "ReplaceResource": return `Change the settings of ${nameOf(wf, cmd.resource.id)}`;
    case "Connect": return `Connect ${nameOf(wf, cmd.edge.source.node)} to ${nameOf(wf, cmd.edge.target.node)}`;
    case "Disconnect": {
      const e = wf.edges.find((x) => x.id === cmd.id);
      return e ? `Disconnect ${nameOf(wf, e.source.node)} from ${nameOf(wf, e.target.node)}` : "Remove a connection";
    }
    case "SetChannels": return "Change the workflow's fields";
    case "SetContext": return "Change the run context";
    case "UpdateSettings": case "ReplaceSettings": return "Change the workflow's settings";
    case "UpdateMeta": {
      const parts: string[] = [];
      if (cmd.name != null && cmd.name !== wf.name) parts.push(`Rename the workflow to “${cmd.name}”`);
      if (cmd.framework != null && cmd.framework !== wf.framework) {
        parts.push(`Switch the workflow to ${frameworks[cmd.framework] ?? cmd.framework}`);
      }
      if (cmd.description != null && cmd.description !== wf.description) parts.push("Change the workflow's description");
      if (cmd.metadata != null) parts.push("Change the workflow's details");
      return parts.length ? parts.join("; ") : "Keep the workflow's name and framework";
    }
  }
}

/** One setting a change sets: where it is, and its value before and after. */
export interface SettingChange { path: string; before: unknown; after: unknown }

/** What an UpdateNode or UpdateResource changes, setting by setting (the JSON merge patch walked down to its
 * values), with each one's value in `wf` before it; nothing for other commands. */
export function settingChanges(cmd: Command, wf: WF): SettingChange[] {
  if (cmd.op !== "UpdateNode" && cmd.op !== "UpdateResource") return [];
  const target = (cmd.op === "UpdateNode" ? wf.nodes : wf.resources).find((x) => x.id === cmd.id) as unknown;
  const out: SettingChange[] = [];
  const walk = (patch: unknown, before: unknown, path: string[]) => {
    if (patch !== null && typeof patch === "object" && !Array.isArray(patch) && Object.keys(patch).length) {
      for (const [k, v] of Object.entries(patch)) {
        const inner = before !== null && typeof before === "object" ? (before as Record<string, unknown>)[k] : undefined;
        walk(v, inner, [...path, k]);
      }
    } else if (JSON.stringify(patch) !== JSON.stringify(before)) {
      out.push({ path: path.join("."), before, after: patch }); // null: the setting is removed
    }
  };
  walk(cmd.patch, target, []);
  return out;
}

/** A value as one short line for a before/after list. */
export function shortValue(v: unknown, max = 80): string {
  if (v === undefined || v === null) return "(not set)";
  const text = typeof v === "string" ? v : JSON.stringify(v);
  const flat = text.replace(/\s+/g, " ");
  return flat.length > max ? `${flat.slice(0, max - 1)}…` : flat;
}

/** The two sides of a change as short lines that show what differs: a long text is cut around its first difference (a
 * few words before it), not at its start, where both sides read the same. */
export function shortChange(before: unknown, after: unknown, max = 40): [string, string] {
  const [a, b] = [shortValue(before, Infinity), shortValue(after, Infinity)];
  if (typeof before !== typeof after || (a.length <= max && b.length <= max)) return [shortValue(before, max), shortValue(after, max)];
  let same = 0;
  while (same < Math.min(a.length, b.length) && a[same] === b[same]) same++;
  let start = Math.max(0, same - Math.floor(max / 3));
  if (start > 0) { // from the beginning of a word, when one is near
    const space = a.slice(start, same).indexOf(" ");
    if (space >= 0) start += space + 1;
  }
  const cut = (text: string) => (start > 0 ? "…" : "") + shortValue(text.slice(start), max);
  return [cut(a), cut(b)];
}

/** A line diff of a changed file: each line kept (" "), removed ("-") or added ("+"). A very long file comes back
 * as null (shown whole instead). The work grows with the size of the change (workspace/diff.ts), so a long file
 * with a small change is quick. */
export function lineDiff(before: string, after: string, maxLines = 20_000): { kind: " " | "-" | "+"; text: string }[] | null {
  if (before.split("\n").length > maxLines || after.split("\n").length > maxLines) return null;
  const sign = { same: " ", del: "-", add: "+" } as const;
  // the Copilot's files: a last line without a newline is still a line (`a\nb` and `a\nb\n` differ by one)
  return diffLines(before + "\n", after + "\n").map((l) => ({ kind: sign[l.kind], text: l.text }));
}

const CHANNEL = "channel:"; // the workflow's fields share the id space below under this prefix

function creates(cmd: Command): string[] {
  if (cmd.op === "AddNode") return [cmd.node.id];
  if (cmd.op === "AddResource") return [cmd.resource.id];
  if (cmd.op === "Connect") return [cmd.edge.id];
  if (cmd.op === "SetChannels") return cmd.channels.map((c) => CHANNEL + c.name);
  return [];
}

function uses(cmd: Command, channels: string[]): string[] {
  const ids: string[] = [];
  if (cmd.op === "Connect") ids.push(cmd.edge.source.node, cmd.edge.target.node);
  else if (cmd.op === "ReplaceNode") ids.push(cmd.node.id);
  else if (cmd.op === "ReplaceResource") ids.push(cmd.resource.id);
  else if ("id" in cmd && typeof cmd.id === "string") ids.push(cmd.id);
  if (["AddNode", "UpdateNode", "ReplaceNode", "AddResource", "UpdateResource", "ReplaceResource"].includes(cmd.op)) {
    // a step that reads or writes a field (`{{ state.who }}`, "output": "greeting") needs the change that adds it
    const text = JSON.stringify(cmd);
    for (const name of channels) {
      if (new RegExp(`(^|[^\\w])${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}($|[^\\w])`).test(text)) ids.push(CHANNEL + name);
    }
  }
  return ids;
}

/** For each command, the earlier commands it needs (the ones that create what it refers to: a block, a wire's
 * ends, a field it reads or writes). */
export function dependencies(cmds: Command[]): number[][] {
  const madeBy = new Map<string, number>();
  return cmds.map((cmd, i) => {
    const channels = [...madeBy.keys()].filter((k) => k.startsWith(CHANNEL)).map((k) => k.slice(CHANNEL.length));
    const needs = [...new Set(uses(cmd, channels).map((id) => madeBy.get(id)).filter((j): j is number => j !== undefined))];
    for (const id of creates(cmd)) madeBy.set(id, i);
    return needs;
  });
}

/** Tick or untick command `i`: ticking also ticks what it needs; unticking also unticks what needs it. */
export function toggle(selected: Set<number>, i: number, deps: number[][]): Set<number> {
  const next = new Set(selected);
  if (next.has(i)) {
    const drop = (j: number) => {
      next.delete(j);
      deps.forEach((d, k) => { if (d.includes(j) && next.has(k)) drop(k); });
    };
    drop(i);
  } else {
    const add = (j: number) => { next.add(j); deps[j].forEach((d) => { if (!next.has(d)) add(d); }); };
    add(i);
  }
  return next;
}

/** The workflow as the ticked commands would leave it, with what they remove kept (and marked) so the canvas can
 * show it; and the ids each kind of change touches. Commands that no longer apply are skipped. */
export function preview(before: WF, cmds: Command[], selected: Set<number>): { workflow: WF; diff: ReviewDiff } {
  let after = before;
  cmds.forEach((cmd, i) => {
    if (!selected.has(i)) return;
    try { after = applyLocal(after, cmd); } catch { /* stale: the server refuses it on accept */ }
  });
  const key = (x: unknown) => JSON.stringify(x);
  const items = (wf: WF) => new Map([...wf.nodes, ...wf.resources, ...wf.edges].map((x) => [x.id, key(x)]));
  const a = items(before), b = items(after);
  const diff: ReviewDiff = {
    added: [...b.keys()].filter((id) => !a.has(id)),
    changed: [...b.keys()].filter((id) => a.has(id) && a.get(id) !== b.get(id)),
    removed: [...a.keys()].filter((id) => !b.has(id)),
  };
  const gone = new Set(diff.removed);
  const workflow: WF = {
    ...after,
    nodes: [...after.nodes, ...before.nodes.filter((n) => gone.has(n.id))],
    resources: [...after.resources, ...before.resources.filter((r) => gone.has(r.id))],
    edges: [...after.edges, ...before.edges.filter((e) => gone.has(e.id))],
  };
  return { workflow, diff };
}
