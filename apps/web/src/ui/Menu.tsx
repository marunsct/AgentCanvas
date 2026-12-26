/** A button that opens a menu below it. The menu is fixed-positioned: the top bars clip what overflows them. It closes
 * on Escape, on a click outside, and when an item calls `close`. By keyboard: opening it goes to its first item, the
 * arrow keys, Home and End move between items, and Escape goes back to the button. */
import { useEffect, useLayoutEffect, useRef, useState } from "react";

/** The items the arrow keys move between: those shown (a narrow window shows more of the top bar's). */
const items = (list: HTMLElement | null) =>
  [...(list?.querySelectorAll<HTMLElement>("[role^=menuitem]:not([disabled])") ?? [])].filter((el) => getComputedStyle(el).display !== "none");

export function Menu({ label, title, testId, className = "", align = "right", children }: {
  label: React.ReactNode;
  title?: string;
  testId?: string;
  className?: string;
  align?: "left" | "right";
  children: (close: () => void) => React.ReactNode;
}) {
  const [at, setAt] = useState<{ top: number; left?: number; right?: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const byKey = useRef(false); // opened by keyboard: start in the list (a click leaves the focus where it was)
  useLayoutEffect(() => { // a menu opened near the window's right edge moves left until it fits
    const el = list.current;
    if (at?.left === undefined || !el) return;
    const fit = () => {
      const r = el.getBoundingClientRect();
      if (r.right > window.innerWidth - 8) setAt({ top: at.top, left: Math.max(8, window.innerWidth - 8 - r.width) });
    };
    fit();
    if (typeof ResizeObserver === "undefined") return;
    const grown = new ResizeObserver(fit); // and again when a list that was still loading makes it wider
    grown.observe(el);
    return () => grown.disconnect();
  }, [at]);
  const open = Boolean(at);
  useEffect(() => { if (open && byKey.current) items(list.current)[0]?.focus(); }, [open]);
  useEffect(() => {
    if (!at) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setAt(null);
    };
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", close);
    return () => { window.removeEventListener("mousedown", close); window.removeEventListener("keydown", close); };
  }, [at]);
  return (
    <div ref={box} className={`menu ${className}`} onKeyDown={(e) => {
      if (!at) return;
      const button = box.current?.querySelector("button");
      const all = items(list.current);
      const now = all.indexOf(document.activeElement as HTMLElement);
      if (e.key === "Escape") button?.focus();
      else if (now >= 0 || document.activeElement === button) { // in a select or a text box the keys are its own
        const to = { ArrowDown: (now + 1) % all.length, ArrowUp: now <= 0 ? all.length - 1 : now - 1, Home: 0, End: all.length - 1 }[e.key];
        if (to !== undefined) { e.preventDefault(); all[to]?.focus(); }
      }
    }}>
      <button type="button" aria-haspopup="menu" aria-expanded={Boolean(at)} data-testid={testId} title={title}
        onClick={(e) => {
          byKey.current = e.detail === 0;
          const r = e.currentTarget.getBoundingClientRect();
          setAt(at ? null : align === "right"
            ? { top: r.bottom + 4, right: Math.max(8, window.innerWidth - r.right) }
            : { top: r.bottom + 4, left: Math.max(8, r.left) });
        }}>{label}</button>
      {at && <div ref={list} className="menu-list" role="menu" style={at}>{children(() => setAt(null))}</div>}
    </div>
  );
}
