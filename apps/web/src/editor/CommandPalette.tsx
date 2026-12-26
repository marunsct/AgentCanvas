/** Command palette (M2-T12): ⌘/Ctrl+K or double-click the canvas. Add widgets, run, tidy, jump to nodes. */
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { useNodeTypes } from "../api/queries";
import { addElement } from "../canvas/Canvas";
import { useRun } from "../run/runStore";
import { useEditor } from "./store";
import { useCopilot } from "../copilot/copilot";
import { can } from "../api/session";
import { paletteTypes } from "./simple";
import { useUi } from "./ui";

interface Item {
  id: string;
  label: string;
  hint: string;
  run: () => void;
}

export function CommandPalette({ onRun, onCopilot }: { onRun: () => void; onCopilot: () => void }) {
  const open = useUi((s) => s.paletteOpen);
  const at = useUi((s) => s.paletteAt);
  const simple = useUi((s) => s.simple);
  const close = useUi((s) => s.closePalette);
  const { data: types } = useNodeTypes();
  const wf = useEditor((s) => s.wf);
  const selected = useEditor((s) => s.selected);
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [cursor, setCursor] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  const items = useMemo<Item[]>(() => {
    const st = useEditor.getState; // read when a command runs: the canvas registers tidy, group and focusNode later
    const add = paletteTypes(types ?? [], simple).map((m) => ({
      id: `add:${m.type}`, label: `Add ${m.label}`, hint: m.category, run: () => addElement(m.type, at ?? undefined),
    }));
    if (at) return add; // double-click: only "add here"
    const actions: Item[] = [
      { id: "run", label: "Run workflow", hint: "action", run: onRun },
      { id: "copilot", label: "Open the Copilot", hint: "assistant", run: onCopilot },
      { id: "tidy", label: "Tidy up layout", hint: "action", run: () => void st().tidy?.() },
      ...(simple ? [] : [{ id: "group", label: "Convert selection to subgraph", hint: "Ctrl/⌘+G", run: () => void st().group?.() }]),
      { id: "undo", label: "Undo", hint: "Ctrl/⌘+Z", run: () => st().undo() },
      { id: "redo", label: "Redo", hint: "Ctrl/⌘+Shift+Z", run: () => st().redo() },
      { id: "inbox", label: "Open inbox", hint: "navigate", run: () => navigate("/inbox") },
      // Publish and what follows it, then checking answers, then what the steps that act need
      { id: "publish", label: "Publish…", hint: "publish", run: () => useUi.getState().setPublish("api") },
      { id: "triggers", label: "Start it from a webhook or a schedule", hint: "publish", run: () => useUi.getState().setPublish("triggers") },
      { id: "notify", label: "Send results and failure alerts", hint: "publish", run: () => useUi.getState().setPublish("notify") },
      ...(wf ? [
        { id: "evaluate", label: "Evaluate this workflow (datasets, experiments)", hint: "navigate", run: () => navigate(`/workflows/${wf.id}/evaluation`) },
        { id: "red-team", label: "Red team this workflow", hint: "navigate", run: () => navigate(`/workflows/${wf.id}/evaluation?tab=experiments&red_team=1`) },
      ] : []),
      { id: "connections", label: "Mailboxes and webhooks: mail server, web APIs, Slack, Teams", hint: "settings", run: () => navigate("/settings/action-connections") },
      { id: "connectors", label: "Business apps: Gmail, Sheets, Drive, Jira, HubSpot, Slack, GitHub", hint: "settings", run: () => navigate("/settings/connectors") },
      { id: "tables", label: "Open Tables (the rows steps write)", hint: "navigate", run: () => navigate("/tables") },
      { id: "reset-run", label: "Clear run overlay", hint: "action", run: () => useRun.getState().setThread(null) },
    ];
    if (selected && wf?.nodes.some((n) => n.id === selected)) {
      actions.unshift({ id: "bp", label: "Toggle breakpoint on selection", hint: "debug", run: () => st().toggleBreakpoint(selected) });
    }
    const go = (wf?.nodes ?? []).map((n) => ({
      id: `go:${n.id}`, label: `Go to ${n.label || n.name}`, hint: n.type, run: () => st().focusNode?.(n.id),
    }));
    return [...actions, ...add, ...go];
  }, [types, simple, wf, selected, at, onRun, onCopilot, navigate]);

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return items;
    const found = items.filter((i) => `${i.label} ${i.hint}`.toLowerCase().includes(needle));
    // anything typed can go to the Copilot as a question or a request (last, so commands win)
    const ask: Item = {
      id: "ask", label: `Ask the Copilot: ${q.trim()}`, hint: "assistant",
      run: () => { onCopilot(); useCopilot.getState().askFor(q.trim(), can("builder") ? "build" : "ask"); },
    };
    return at ? found : [...found, ask];
  }, [items, q, at, onCopilot]);

  useEffect(() => {
    if (!open) return;
    const before = document.activeElement;
    setQ("");
    setCursor(0);
    setTimeout(() => input.current?.focus(), 0);
    return () => { // back to where the keyboard was, unless the command moved it
      if (before instanceof HTMLElement && before.isConnected && (!document.activeElement || document.activeElement === document.body)) before.focus({ preventScroll: true });
    };
  }, [open]);

  if (!open) return null;
  const shown = filtered.slice(0, 12); // the cursor stays on these: Enter used to run a match below them, unseen
  const choose = (i: Item | undefined) => {
    if (!i) return;
    close();
    i.run();
  };
  return (
    <div className="palette-overlay" onMouseDown={close}>
      <div className="command-palette" role="dialog" aria-modal="true" aria-label="Command palette" onMouseDown={(e) => e.stopPropagation()}>
        <input ref={input} value={q} placeholder={at ? "Add a block here…" : "Type a command or block…"}
          aria-label="Search commands" role="combobox" aria-expanded aria-controls="palette-options"
          aria-activedescendant={shown[cursor] ? `palette-${shown[cursor].id}` : undefined}
          onChange={(e) => { setQ(e.target.value); setCursor(0); }}
          onKeyDown={(e) => {
            if (e.key === "Escape") close();
            if (e.key === "Tab") e.preventDefault(); // the box is the only stop in here: Tab walked the page behind it
            if (e.key === "ArrowDown") { e.preventDefault(); setCursor((c) => Math.max(0, Math.min(c + 1, shown.length - 1))); }
            if (e.key === "ArrowUp") { e.preventDefault(); setCursor((c) => Math.max(c - 1, 0)); }
            if (e.key === "Enter" && !e.nativeEvent.isComposing) choose(shown[cursor]);
          }} />
        <ul id="palette-options" role="listbox" aria-label="Commands">
          {shown.map((i, k) => (
            <li key={i.id} id={`palette-${i.id}`} role="option" aria-selected={k === cursor} className={k === cursor ? "active" : ""}
              onMouseEnter={() => setCursor(k)} onClick={() => choose(i)}>
              {i.label} <small className="muted">{i.hint}</small>
            </li>
          ))}
          {filtered.length === 0 && <li className="muted">No matches</li>}
        </ul>
      </div>
    </div>
  );
}
