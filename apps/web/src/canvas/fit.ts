/** Where "fit" puts the workflow: all of it in view, and none of it under the minimap. Pure. */
import { type FitViewOptions, getViewportForBounds, type Viewport } from "@xyflow/react";

export interface Rect { x: number; y: number; width: number; height: number }

const MIN_ZOOM = 0.1;
const MAX_ZOOM = 1;
const GAP = 24; // px kept free around the minimap

/** Whether a block drawn with `v` reaches into the bottom right corner of `size` that the minimap takes. */
function underMap(rects: Rect[], v: Viewport, size: { width: number; height: number }, map: { width: number; height: number }): boolean {
  const left = size.width - map.width - GAP, top = size.height - map.height - GAP;
  return rects.some((r) => (r.x + r.width) * v.zoom + v.x > left && (r.y + r.height) * v.zoom + v.y > top);
}

/**
 * The viewport that shows every block of `rects` on a canvas of `size`. When the usual one leaves a block under the
 * minimap (`map`: its size, null when it is not shown), the room beside it or above it is used, whichever draws the
 * workflow larger.
 */
export function fitViewport(
  rects: Rect[], size: { width: number; height: number }, map: { width: number; height: number } | null, padding = 0.15,
): Viewport {
  const x = Math.min(...rects.map((r) => r.x)), y = Math.min(...rects.map((r) => r.y));
  const bounds = {
    x, y, width: Math.max(...rects.map((r) => r.x + r.width)) - x, height: Math.max(...rects.map((r) => r.y + r.height)) - y,
  };
  const at = (p: NonNullable<FitViewOptions["padding"]>) => getViewportForBounds(bounds, size.width, size.height, MIN_ZOOM, MAX_ZOOM, p);
  const usual = at(padding);
  if (!map || !underMap(rects, usual, size, map)) return usual;
  const beside = at({ x: padding, y: padding, right: `${map.width + GAP}px` });
  const above = at({ x: padding, y: padding, bottom: `${map.height + GAP}px` });
  return beside.zoom > above.zoom ? beside : above;
}
