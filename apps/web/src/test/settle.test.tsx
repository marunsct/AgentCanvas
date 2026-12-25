// @vitest-environment jsdom
import { render } from "@testing-library/react";
import { useEffect, useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { settle } from "./settle";

type Listener = (e: Error) => void;
/** Node's `process`, whose types the web app does without. */
const { process } = globalThis as unknown as { process: {
  listeners(event: string): Listener[]; removeAllListeners(event: string): void;
  on(event: string, l: Listener): void; removeListener(event: string, l: Listener): void;
} };

let set: (n: number) => void = () => undefined;
function Late() {
  const [n, s] = useState(0);
  useEffect(() => { set = s; }, []);
  return <p>{n}</p>;
}

afterEach(() => { vi.unstubAllGlobals(); });

/** A test file that ends while React has work left, then loses its page as vitest takes it away. */
async function ends(first: () => Promise<void>): Promise<string[]> {
  const said: string[] = [];
  const caught = (e: Error) => { said.push(e.message); };
  const others = process.listeners("uncaughtException");
  process.removeAllListeners("uncaughtException");
  process.on("uncaughtException", caught);
  const { window } = globalThis;
  try {
    render(<Late />);
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", false);
    set(1);
    await first();
    Reflect.deleteProperty(globalThis, "window");
    await new Promise((done) => { setTimeout(done, 20); });
  } finally {
    globalThis.window = window;
    process.removeListener("uncaughtException", caught);
    for (const l of others) process.on("uncaughtException", l);
  }
  return said;
}

it("lets React finish before a test file loses its page", async () => {
  expect(await ends(async () => undefined)).toEqual(["window is not defined"]); // what failed whole runs
  expect(await ends(settle)).toEqual([]);
});
