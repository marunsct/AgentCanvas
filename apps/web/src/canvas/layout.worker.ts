/** Auto-layout off the page's thread (canvas/layout.ts): ELK lays out a big graph for seconds, and the page used to
 * freeze meanwhile. Answers `{ id, graph }` with `{ id, result }` or `{ id, error }`. */
import type { ElkNode } from "elkjs/lib/elk-api";
import ELK from "elkjs/lib/elk.bundled.js";

const elk = new ELK();
const scope = self as unknown as { onmessage: ((e: MessageEvent) => void) | null; postMessage: (m: unknown) => void };
// set after ELK is made: loading its engine in a worker also points `onmessage` at ELK's own protocol
scope.onmessage = (e: MessageEvent<{ id: number; graph: ElkNode }>) => {
  const { id, graph } = e.data;
  elk.layout(graph).then(
    (result) => scope.postMessage({ id, result }),
    (err: unknown) => scope.postMessage({ id, error: err instanceof Error ? err.message : String(err) }),
  );
};
