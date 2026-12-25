/** A document's metadata as people type it: one `field: value` a line; commas make a list. Text that would read as
 * something else (a number, true, a list) is shown in double quotes, so what is saved comes back the same. */
export type MetaValue = string | number | boolean | (string | number | boolean)[];
export type Meta = Record<string, MetaValue>;

const QUOTED = /^"(?:[^"\\]|\\.)*"/;

/** The quoted text at the start of `s` and what follows it; null: none there. */
function quoted(s: string): [string, string] | null {
  const m = QUOTED.exec(s);
  if (!m) return null;
  try {
    return [JSON.parse(m[0]) as string, s.slice(m[0].length)];
  } catch {
    return null;
  }
}

function plain(s: string): string | number | boolean {
  if (s === "true" || s === "false") return s === "true";
  const n = Number(s);
  return s !== "" && Number.isFinite(n) && String(n) === s ? n : s; // "007" and "1.0" stay text
}

/** The items of a value, and whether commas made it a list; null: it cannot be read. */
function items(s: string): { found: (string | number | boolean)[]; list: boolean } | null {
  const found: (string | number | boolean)[] = [];
  let rest = s.trim();
  let list = false;
  while (rest) {
    const q = quoted(rest);
    if (q) {
      found.push(q[0]);
      rest = q[1].trim();
      if (rest && !rest.startsWith(",")) return null;
    } else {
      const end = rest.indexOf(",");
      const word = (end < 0 ? rest : rest.slice(0, end)).trim();
      if (word) found.push(plain(word));
      rest = end < 0 ? "" : rest.slice(end);
    }
    if (rest.startsWith(",")) { list = true; rest = rest.slice(1).trim(); }
  }
  return { found, list };
}

/** What was typed; `wrong`: the number of the first line that is not `field: value`. */
export function parseMeta(text: string): { meta: Meta; wrong?: undefined } | { wrong: number } {
  const out: [string, MetaValue][] = [];
  for (const [i, raw] of text.split("\n").entries()) {
    const line = raw.trim();
    if (!line) continue;
    const q = quoted(line);
    const colon = q ? line.length - q[1].length + q[1].indexOf(":") : line.indexOf(":");
    const name = q ? q[0] : line.slice(0, Math.max(0, colon)).trim();
    const value = (q ? /^\s*:/.test(q[1]) : colon > 0) ? items(line.slice(colon + 1)) : null;
    if (!name || !value?.found.length || out.some(([n]) => n === name)) return { wrong: i + 1 };
    out.push([name, value.list ? value.found : value.found[0]]);
  }
  return { meta: Object.fromEntries(out) };
}

const show = (v: string | number | boolean): string =>
  typeof v !== "string" ? String(v) : v === "" || v !== v.trim() || /[",\n\r]/.test(v) || plain(v) !== v ? JSON.stringify(v) : v;

export function formatMeta(meta: Record<string, unknown> | null | undefined): string {
  return Object.entries((meta ?? {}) as Meta).map(([k, v]) => {
    const name = k !== k.trim() || /[":\n\r]/.test(k) ? JSON.stringify(k) : k;
    return `${name}: ${Array.isArray(v) ? v.map(show).join(", ") + (v.length === 1 ? "," : "") : show(v)}`;
  }).join("\n");
}
