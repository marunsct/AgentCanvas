/** The editor's "More" menu: the other pages of a workflow and, in Full mode, the less frequent canvas tools, so that
 * the top bar fits a laptop window. It opens below the bar (the bar itself clips what overflows it). On a narrower
 * window it also holds what no longer fits on the bar itself (barLevel.ts), so nothing is out of reach. */
import { type KeyboardEvent as ReactKeyboardEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { IN_MORE } from "./barLevel";
import { useEditor } from "./store";
import { useUi } from "./ui";

/** Whether there is something to undo and redo. */
export function useHistory(): { canUndo: boolean; canRedo: boolean } {
  // an edit still being saved can be undone too: the press waits for the save (its step joins the stack then)
  const canUndo = useEditor((s) => s.undoStack.length > 0 || s.pending.length > 0 || s.inflight);
  const canRedo = useEditor((s) => s.redoStack.length > 0);
  return { canUndo, canRedo };
}

export function MoreMenu({ wfId, blast, simple, level = 0, pending = 0, canBuild = true }: {
  wfId: string; blast: boolean; simple: boolean; level?: number; pending?: number; canBuild?: boolean;
}) {
  const { canUndo, canRedo } = useHistory();
  const [at, setAt] = useState<{ top: number; right: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const open = Boolean(at);
  useEffect(() => {
    if (!open) return;
    list.current?.querySelector<HTMLElement>("[role^=menuitem]")?.focus(); // the keyboard lands in the menu
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) {
        setAt(null);
        if (e instanceof KeyboardEvent) trigger.current?.focus(); // and goes back where it came from
      }
    };
    window.addEventListener("mousedown", close, true); // on its way down: the canvas keeps its presses to itself
    window.addEventListener("keydown", close);
    return () => { window.removeEventListener("mousedown", close, true); window.removeEventListener("keydown", close); };
  }, [open]);
  const done = () => setAt(null);
  // arrow keys, Home and End move between the items; Tab leaves the menu and closes it
  const onKey = (e: ReactKeyboardEvent) => {
    const items = [...(list.current?.querySelectorAll<HTMLElement>("[role^=menuitem]") ?? [])];
    const i = items.indexOf(document.activeElement as HTMLElement);
    const to = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: items.length - 1 }[e.key];
    if (e.key === "Tab") done();
    if (to === undefined || !items.length) return;
    e.preventDefault();
    items[(to + items.length) % items.length].focus();
  };
  return (
    <div ref={box} className="more-menu">
      <button ref={trigger} type="button" aria-haspopup="menu" aria-expanded={open} data-testid="more-menu"
        title={simple ? "Workspace, Knowledge and Memory" : "Workspace, Knowledge, Memory and more canvas tools"}
        onClick={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          setAt(at ? null : { top: r.bottom + 4, right: Math.max(8, window.innerWidth - r.right) });
        }}>More{level >= IN_MORE.inbox && pending > 0 && <> <span className="badge warn">{pending}</span></>} ▾</button>
      {at && (
        <div ref={list} className="more-menu-list" role="menu" style={{ top: at.top, right: at.right }} onKeyDown={onKey}>
          {level >= IN_MORE.history && <>
            <button type="button" role="menuitem" disabled={!canBuild || !canUndo} onClick={() => { useEditor.getState().undo(); done(); }}
              title="Undo (Ctrl/⌘+Z)">↶ Undo</button>
            <button type="button" role="menuitem" disabled={!canBuild || !canRedo} onClick={() => { useEditor.getState().redo(); done(); }}
              title="Redo (Ctrl/⌘+Shift+Z, or Ctrl+Y)">↷ Redo</button>
          </>}
          {level >= IN_MORE.inbox && (
            <Link role="menuitem" to="/inbox" data-testid="inbox-link" onClick={done}>
              Inbox{pending > 0 && <> <span className="badge warn">{pending}</span></>}</Link>
          )}
          {level >= IN_MORE.evaluate && (
            <Link role="menuitem" to={`/workflows/${wfId}/evaluation`} data-testid="evaluation-link" onClick={done}
              title="Datasets, evaluators and experiments: check this workflow's answers before you publish">Evaluate</Link>
          )}
          {level >= IN_MORE.tools && <>
            <button type="button" role="menuitem" onClick={() => { done(); useUi.getState().openPalette(); }}
              title="Command palette (Ctrl/⌘+K)">⌘K Commands</button>
            <button type="button" role="menuitem" onClick={() => { void useEditor.getState().tidy?.(); done(); }}
              title="Auto-layout (ELK)">Tidy</button>
          </>}
          {level >= IN_MORE.mode && <>
            <button type="button" role="menuitemradio" aria-checked={simple} className={simple ? "active" : ""} data-testid="simple-toggle"
              onClick={() => { useUi.getState().setSimple(true); done(); }}
              title="Only the blocks and panels a first workflow needs">{simple ? "✓ " : ""}Simple mode</button>
            <button type="button" role="menuitemradio" aria-checked={!simple} className={simple ? "" : "active"} data-testid="full-toggle"
              onClick={() => { useUi.getState().setSimple(false); done(); }}
              title="Every block, panel and tool">{simple ? "" : "✓ "}Full mode</button>
          </>}
          {level > 0 && <hr />}
          <Link role="menuitem" to={`/workflows/${wfId}/workspace`} data-testid="workspace-link" onClick={done}
            title="This workflow's code (scripts, tools, custom blocks) and the project's shared code">Workspace</Link>
          <Link role="menuitem" to="/knowledge" data-testid="knowledge-link" onClick={done}>Knowledge</Link>
          <Link role="menuitem" to="/memory" data-testid="memory-link" onClick={done}>Memory</Link>
          {!simple && <>
          <hr />
          <button type="button" role="menuitemcheckbox" aria-checked={blast} className={blast ? "active" : ""}
            onClick={() => { useUi.getState().toggleBlast(); done(); }}
            title="Show what each step can do to the outside world, and whether a human approves it first">
            {blast ? "✓ " : ""}Blast radius</button>
          <button type="button" role="menuitem" onClick={() => { void useEditor.getState().group?.(); done(); }}
            title="Turn the selected steps into one subgraph step (Ctrl/⌘+G)">⧉ Subgraph</button>
          <button type="button" role="menuitem" onClick={() => { useEditor.getState().frame?.(); done(); }}
            title="Draw a labelled frame around the selected steps (layout only — nothing changes at run time)">▭ Frame</button>
          </>}
        </div>
      )}
    </div>
  );
}
