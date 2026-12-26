/** The home page's workflow list as data: find by name, filter by when it changed, sort, and cut into pages. */
import { msg } from "../i18n";

export const PAGE_SIZE = 25;
export type Sort = "updated" | "name";
export type Changed = "any" | "week" | "month" | "older";
export const CHANGED: { id: Changed; label: string }[] = [ // the labels' keys in the catalogue
  { id: "any", label: msg("workflows.changedAny") },
  { id: "week", label: msg("workflows.changedWeek") },
  { id: "month", label: msg("workflows.changedMonth") },
  { id: "older", label: msg("workflows.changedOlder") },
];

type Row = { name: string; updated_at: string };
const DAY = 86_400_000;

export function listPage<T extends Row>(all: T[], { q, changed, sort, page, now = Date.now(), size = PAGE_SIZE }: {
  q: string; changed: Changed; sort: Sort; page: number; now?: number; size?: number;
}) {
  const needle = q.trim().toLowerCase();
  const age = (w: T) => now - new Date(w.updated_at).getTime();
  const found = all.filter((w) => (!needle || w.name.toLowerCase().includes(needle))
    && (changed === "any" || (changed === "week" ? age(w) <= 7 * DAY : changed === "month" ? age(w) <= 30 * DAY : age(w) > 30 * DAY)));
  const sorted = [...found].sort((a, b) => (sort === "name" ? a.name.localeCompare(b.name)
    : new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()));
  const pages = Math.max(1, Math.ceil(sorted.length / size));
  const current = Math.min(Math.max(1, page), pages); // a filter that shrinks the list never leaves an empty page
  const start = (current - 1) * size;
  return { rows: sorted.slice(start, start + size), page: current, pages, total: sorted.length,
    from: sorted.length ? start + 1 : 0, to: Math.min(start + size, sorted.length) };
}

/** What is searched, sorted and shown, as the address keeps it: only what differs from the list as it opens. */
export function listParams(q: string, sort: Sort, changed: Changed, page: number): string {
  const out = new URLSearchParams();
  if (q.trim()) out.set("q", q.trim());
  if (sort !== "updated") out.set("sort", sort);
  if (changed !== "any") out.set("changed", changed);
  if (page > 1) out.set("page", String(page));
  return out.toString();
}

/** Page numbers to show: all of them when few, else the first, the last and the ones around the current page. */
export function pageNumbers(page: number, pages: number): (number | "…")[] {
  if (pages <= 7) return Array.from({ length: pages }, (_, i) => i + 1);
  const near = [page - 1, page, page + 1].filter((n) => n > 1 && n < pages);
  const out: (number | "…")[] = [1];
  if (near[0] > 2) out.push("…");
  out.push(...near);
  if (near[near.length - 1] < pages - 1) out.push("…");
  out.push(pages);
  return out;
}
