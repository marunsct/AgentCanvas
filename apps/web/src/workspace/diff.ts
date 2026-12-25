/** A line diff for showing the Copilot's proposed code (S17, AIQ-12). The lines both ends share are set aside
 * first (most edits touch a few lines of a long file), then Myers' algorithm finds the fewest changes in the rest:
 * time and memory grow with the size of the change, not with the product of the files' lengths. */

export interface DiffLine {
  kind: "same" | "add" | "del";
  text: string;
}

const MAX_EDITS = 2_000; // more changed lines than this: the changed part shows as removed, then added

export function lineDiff(before: string, after: string): DiffLine[] {
  if (before === "") return after === "" ? [] : after.replace(/\n$/, "").split("\n").map((text) => ({ kind: "add", text }));
  const a = before.replace(/\n$/, "").split("\n");
  if (after === "") return a.map((text) => ({ kind: "del", text }));
  const b = after.replace(/\n$/, "").split("\n");
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start++;
  let endA = a.length, endB = b.length;
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) { endA--; endB--; }
  const same = (lines: string[]) => lines.map((text) => ({ kind: "same" as const, text }));
  const middle = myers(a.slice(start, endA), b.slice(start, endB))
    ?? [...a.slice(start, endA).map((text) => ({ kind: "del" as const, text })),
        ...b.slice(start, endB).map((text) => ({ kind: "add" as const, text }))];
  return [...same(a.slice(0, start)), ...middle, ...same(a.slice(endA))];
}

/** The shortest edit script from `a` to `b` (deletions before additions where both fit), or null when it needs more
 * than MAX_EDITS changes. Each round d keeps the furthest point reached on every diagonal k = x - y. */
function myers(a: string[], b: string[]): DiffLine[] | null {
  const n = a.length, m = b.length;
  if (n === 0) return b.map((text) => ({ kind: "add", text }));
  if (m === 0) return a.map((text) => ({ kind: "del", text }));
  const max = Math.min(n + m, MAX_EDITS);
  const off = max + 1;
  const v = new Int32Array(2 * max + 3);
  const rounds: Int32Array[] = []; // rounds[d] = v[-d..d] after round d, to walk back from the end
  for (let d = 0; d <= max; d++) {
    for (let k = -d; k <= d; k += 2) {
      let x = k === -d || (k !== d && v[off + k - 1] < v[off + k + 1]) ? v[off + k + 1] : v[off + k - 1] + 1;
      let y = x - k;
      while (x < n && y < m && a[x] === b[y]) { x++; y++; }
      v[off + k] = x;
      if (x >= n && y >= m) {
        rounds.push(v.slice(off - d, off + d + 1));
        return walkBack(a, b, rounds);
      }
    }
    rounds.push(v.slice(off - d, off + d + 1));
  }
  return null;
}

function walkBack(a: string[], b: string[], rounds: Int32Array[]): DiffLine[] {
  const out: DiffLine[] = [];
  let x = a.length, y = b.length;
  for (let d = rounds.length - 1; d > 0; d--) {
    const prev = rounds[d - 1];
    const at = (k: number) => prev[k + d - 1];
    const k = x - y;
    const down = k === -d || (k !== d && at(k - 1) < at(k + 1)); // an addition (from diagonal k + 1)
    const prevK = down ? k + 1 : k - 1;
    const prevX = at(prevK), prevY = prevX - prevK;
    const fromX = down ? prevX : prevX + 1, fromY = down ? prevY + 1 : prevY;
    while (x > fromX && y > fromY) { out.push({ kind: "same", text: a[--x] }); y--; }
    if (down) out.push({ kind: "add", text: b[prevY] });
    else out.push({ kind: "del", text: a[prevX] });
    x = prevX; y = prevY;
  }
  while (x > 0 && y > 0) { out.push({ kind: "same", text: a[--x] }); y--; }
  return out.reverse();
}
