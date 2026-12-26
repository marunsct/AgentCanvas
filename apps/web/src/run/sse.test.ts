import { afterEach, describe, expect, it, vi } from "vitest";
import { getStream, parseMessage, postStream } from "./sse";

describe("parseMessage", () => {
  it("reads every data line and skips a malformed one instead of ending the stream", () => {
    const msg = 'event: x\r\ndata: {"type":"RUN_STARTED"}\ndata: {not json\ndata:{"type":"RUN_FINISHED"}';
    expect(parseMessage(msg)).toEqual([{ type: "RUN_STARTED" }, { type: "RUN_FINISHED" }]);
  });
});

describe("postStream", () => {
  afterEach(() => vi.unstubAllGlobals());

  const reply = (...chunks: string[]) => new Response(new ReadableStream({
    start(c) { for (const x of chunks) c.enqueue(new TextEncoder().encode(x)); c.close(); },
  }), { status: 200 });

  it("delivers events split across chunks, and the last one when the connection closes without a blank line", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => reply('data: {"type":"RUN_STA', 'RTED"}\n\ndata: {"type":"RUN_', 'FINISHED"}')));
    const seen: string[] = [];
    await postStream("/x", {}, (e) => seen.push(e.type));
    expect(seen).toEqual(["RUN_STARTED", "RUN_FINISHED"]);
  });

  it("turns a non-2xx answer into an ApiError carrying the problem", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ title: "Not found", status: 404 }), { status: 404 })));
    await expect(postStream("/x", {}, () => undefined)).rejects.toMatchObject({ status: 404, problem: { title: "Not found" } });
  });

  it("survives an answer that is not JSON at all (a proxy's error page)", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>502 Bad Gateway</html>", { status: 502 })));
    await expect(postStream("/x", {}, () => undefined)).rejects.toMatchObject({ status: 502 });
  });
});

describe.each([["postStream", (on: (e: unknown) => void, signal?: AbortSignal) => postStream("/x", {}, on, signal)],
  ["getStream", (on: (e: unknown) => void, signal?: AbortSignal) => getStream("/x", on, signal)]])("%s", (_name, read) => {
  afterEach(() => vi.unstubAllGlobals());
  const encoded = new TextEncoder().encode('data: {"type":"A","text":"Grüße 👋"}\r\n\r\ndata: {"type":"B"}\n\n');

  it("reads the same whatever pieces the network makes of it, letters cut in two included", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(new ReadableStream({ start(c) { for (const b of encoded) c.enqueue(new Uint8Array([b])); c.close(); } }))));
    const seen: unknown[] = [];
    await read((e) => seen.push(e));
    expect(seen).toEqual([{ type: "A", text: "Grüße 👋" }, { type: "B" }]);
  });

  it("stops at once when given up, closes the connection and tells nothing more", async () => {
    let source!: ReadableStreamDefaultController<Uint8Array>;
    const cancel = vi.fn();
    vi.stubGlobal("fetch", vi.fn(async () => new Response(new ReadableStream({ start(c) { source = c; c.enqueue(encoded); }, cancel }))));
    const ctrl = new AbortController();
    const seen: unknown[] = [];
    let first!: () => void;
    const started = new Promise<void>((r) => { first = r; });
    const reading = read((e) => { seen.push(e); first(); }, ctrl.signal);
    await started;
    ctrl.abort();
    await reading;
    expect(seen).toHaveLength(2);
    await vi.waitFor(() => expect(cancel).toHaveBeenCalled());
    expect(() => source.enqueue(encoded)).toThrow();
  });

  it("fails when the connection breaks in the middle, so that the caller can come back to it", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => {
      let n = 0;
      return new Response(new ReadableStream({ pull(c) { if (n++) c.error(new TypeError("network error")); else c.enqueue(encoded); } }));
    }));
    const seen: unknown[] = [];
    await expect(read((e) => seen.push(e))).rejects.toBeInstanceOf(TypeError);
    expect(seen).toHaveLength(2);
  });

  it("throws a refusal with its status", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "no" }), { status: 403 })));
    await expect(read(() => undefined)).rejects.toMatchObject({ status: 403, message: "no" });
  });
});
