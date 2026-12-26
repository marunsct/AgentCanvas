import { describe, expect, it } from "vitest";
import { fitViewport, type Rect } from "./fit";

const size = { width: 700, height: 500 };
const map = { width: 200, height: 150 };
const grid = (cols: number, rows: number): Rect[] =>
  Array.from({ length: cols * rows }, (_, i) => ({ x: (i % cols) * 260, y: Math.floor(i / cols) * 130, width: 230, height: 90 }));
const drawn = (rects: Rect[], shown: typeof map | null) => {
  const v = fitViewport(rects, size, shown);
  return { zoom: v.zoom, rects: rects.map((r) => ({ left: r.x * v.zoom + v.x, top: r.y * v.zoom + v.y, right: (r.x + r.width) * v.zoom + v.x, bottom: (r.y + r.height) * v.zoom + v.y })) };
};

describe("fitViewport (T2-I7)", () => {
  it.each([["wide", grid(20, 9)], ["tall", grid(4, 30)], ["square", grid(8, 12)]])("draws no block of a large %s workflow under the minimap", (_, rects) => {
    const { rects: r } = drawn(rects, map);
    expect(r.filter((b) => b.right > size.width - map.width && b.bottom > size.height - map.height)).toEqual([]);
    expect(Math.min(...r.map((b) => Math.min(b.left, b.top)))).toBeGreaterThanOrEqual(0);
    expect(Math.max(...r.map((b) => b.right))).toBeLessThanOrEqual(size.width);
    expect(Math.max(...r.map((b) => b.bottom))).toBeLessThanOrEqual(size.height);
  });

  it("keeps the usual fit when nothing is in the minimap's way, or there is none", () => {
    expect(drawn(grid(3, 1), map)).toEqual(drawn(grid(3, 1), null));
  });
});
