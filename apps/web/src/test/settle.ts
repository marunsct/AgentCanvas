/** Every test file's last act: take away what it rendered and let React finish. Work React had put off (its scheduler
 *  uses setImmediate) otherwise ran after the file's `window` was gone and failed the whole run: "window is not
 *  defined", with every test passed. */
import { afterAll } from "vitest";

const { setImmediate: later } = globalThis as unknown as { setImmediate: (f: () => void) => void }; // the real one, whatever a test does to the clock

export async function settle(): Promise<void> {
  if (typeof document === "undefined") return; // a test without a page
  const { cleanup } = await import("@testing-library/react");
  cleanup();
  for (let i = 0; i < 3; i++) await new Promise<void>((done) => { later(done); });
}

afterAll(settle);
