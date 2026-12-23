/** Tabs that a keyboard and a screen reader can use (WAI-ARIA tabs): each tab names the panel it shows, the panel
 * names its tab (only the selected tab's panel exists, so only it points at one), only the selected tab is in the Tab order, and the arrow keys, Home and End move between tabs (the
 * tab reached is shown at once). */
import type { KeyboardEvent, ReactNode } from "react";

export interface TabItem<T extends string> { id: T; label: ReactNode; testId?: string }

export const tabId = (prefix: string, id: string) => `${prefix}-tab-${id}`;
export const panelId = (prefix: string, id: string) => `${prefix}-panel-${id}`;

export function TabList<T extends string>({ tabs, value, onChange, prefix, label, className = "tabs" }: {
  tabs: TabItem<T>[]; value: T; onChange: (id: T) => void; prefix: string; label: string; className?: string;
}) {
  const onKey = (e: KeyboardEvent<HTMLElement>) => {
    const i = tabs.findIndex((t) => t.id === value);
    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[e.key];
    if (to === undefined || !tabs.length) return;
    e.preventDefault();
    const next = tabs[(to + tabs.length) % tabs.length];
    onChange(next.id);
    // focus follows: the list re-renders with the new tab selected, then the browser can move to it
    requestAnimationFrame(() => document.getElementById(tabId(prefix, next.id))?.focus());
  };
  return (
    <nav className={className} role="tablist" aria-label={label} onKeyDown={onKey}>
      {tabs.map((t) => (
        <button type="button" role="tab" key={t.id} id={tabId(prefix, t.id)} aria-controls={value === t.id ? panelId(prefix, t.id) : undefined}
          aria-selected={value === t.id} tabIndex={value === t.id ? 0 : -1} className={value === t.id ? "active" : ""}
          data-testid={t.testId} onClick={() => onChange(t.id)}>{t.label}</button>
      ))}
    </nav>
  );
}

/** The panel of the selected tab. */
export function TabPanel({ prefix, id, children, className }: { prefix: string; id: string; children: ReactNode; className?: string }) {
  return (
    <div role="tabpanel" id={panelId(prefix, id)} aria-labelledby={tabId(prefix, id)} className={className}>
      {children}
    </div>
  );
}
