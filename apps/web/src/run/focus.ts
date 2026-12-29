/** Where the keyboard is while someone tests a workflow: ▶ Test brings it into the Run tab, and a run that ends or
 * pauses gives it back at what came of it. The button that was pressed (Run, Approve, Send) is off or gone by then, and
 * the browser had put the keyboard at the top of the page. */
import { type RefObject, useEffect, useRef } from "react";

const FIELDS = "input:not([type=checkbox], [type=radio], [type=file], :disabled), textarea:not(:disabled), select:not(:disabled), [contenteditable=true]";

/** Put the keyboard on the Run tab's first field, or its Run button when the workflow takes no input. */
export function intoRunPanel(): void {
  setTimeout(() => {
    const panel = document.querySelector<HTMLElement>(".run-panel");
    const to = panel?.querySelector<HTMLElement>(FIELDS) ?? panel?.querySelector<HTMLElement>("button.primary:not(:disabled)");
    to?.focus();
  }, 0); // the tab is drawn first
}

const lost = (el: Element | null) => el === null || el === document.body || !el.isConnected || el.matches(":disabled");

/** When `busy` ends: scroll to the run's question, error or output, and move the keyboard there if it was in the panel
 * and the person has not gone elsewhere since. A question gets it on its card, not on Approve: a key pressed a moment
 * too late must not approve anything. A chat gets its message box back. */
export function useFocusAfterRun(panel: RefObject<HTMLElement | null>, busy: boolean): void {
  const inside = useRef(false);
  const was = useRef(busy);
  useEffect(() => {
    const note = (e: Event) => { inside.current = panel.current?.contains(e.target as Node) ?? false; };
    document.addEventListener("focusin", note);
    document.addEventListener("pointerdown", note);
    return () => { document.removeEventListener("focusin", note); document.removeEventListener("pointerdown", note); };
  }, [panel]);
  useEffect(() => {
    if (was.current && !busy) {
      const found = panel.current?.querySelector<HTMLElement>("[data-testid=run-pause], .run-error, [data-testid=run-output]");
      found?.scrollIntoView?.({ block: "nearest" });
      const to = found ?? panel.current?.querySelector<HTMLElement>(".chat input:not(:disabled)");
      if (to && inside.current && lost(document.activeElement)) {
        if (to === found) to.tabIndex = -1;
        to.focus({ preventScroll: true });
      }
    }
    was.current = busy;
  }, [panel, busy]);
}
