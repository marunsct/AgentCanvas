/** Keyboard activation shared by palette items and port handles: Enter or Space, like a button. */
import type { KeyboardEvent } from "react";

export function isActivate(e: Pick<KeyboardEvent, "key">): boolean {
  return e.key === "Enter" || e.key === " ";
}

/** Run `fn` on Enter/Space and keep the page from scrolling or React Flow from handling the key. */
export function onActivate(fn: () => void) {
  return (e: KeyboardEvent) => {
    if (!isActivate(e)) return;
    e.preventDefault();
    e.stopPropagation();
    fn();
  };
}

/** The key press belongs to a field or a code editor: the editor's shortcuts leave it alone. */
export function isTyping(target: EventTarget | null): boolean {
  return target instanceof Element && Boolean(target.closest("input, textarea, select, .code-view, [contenteditable]"));
}
