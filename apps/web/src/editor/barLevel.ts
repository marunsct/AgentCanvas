/** How much of the editor's top bar has to move into its More menu for the rest to fit the window. */
import { useEffect, useLayoutEffect, useState } from "react";

/** What leaves the bar at each level, in this order: the canvas tools, Evaluate, Simple/Full, the Inbox, Undo/Redo. */
export const IN_MORE = { tools: 1, evaluate: 2, mode: 3, inbox: 4, history: 5 } as const;
const MAX = 5;

const overflows = (el: HTMLElement) => el.scrollWidth > el.clientWidth;

/**
 * The level at which `bar` fits: measured, since its content varies (the workflow's name, "Not saved — retrying",
 * the people here, the Inbox's count). It rises one step at a time before the browser paints, and starts again from
 * 0 when the bar's width changes; content that shrinks does not lower it, so buttons do not jump about.
 */
export function useBarLevel(bar: HTMLElement | null): number {
  const [level, setLevel] = useState(0);
  useLayoutEffect(() => {
    if (bar && level < MAX && overflows(bar)) setLevel(level + 1);
  }, [bar, level]);
  useEffect(() => {
    if (!bar) return;
    let width = bar.clientWidth;
    const resized = new ResizeObserver(() => {
      if (bar.clientWidth === width) return;
      width = bar.clientWidth;
      setLevel(overflows(bar) ? (l) => Math.min(MAX, l + 1) : 0);
    });
    const changed = new MutationObserver(() => { if (overflows(bar)) setLevel((l) => Math.min(MAX, l + 1)); });
    resized.observe(bar);
    changed.observe(bar, { childList: true, subtree: true, characterData: true });
    return () => { resized.disconnect(); changed.disconnect(); };
  }, [bar]);
  return level;
}
