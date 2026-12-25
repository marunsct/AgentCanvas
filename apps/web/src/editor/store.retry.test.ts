// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Command } from "../ir/commands";
import { normalize } from "../ir/model";

/** The commands requests the store made, and how the fake server answers the next ones (in order). */
const posts: { commands: Command[]; version?: number }[] = [];
const answers: ("ok" | "offline" | "502" | "timeout" | "422")[] = [];

const wfOut = (version: number, name: string) => ({
  id: "wf_1", project_id: "prj_default", version, ir_hash: "h", diagnostics: [], layout: {},
  ir: { id: "wf_1", name, state: { channels: [] }, nodes: [], edges: [] },
});

vi.mock("../api/client", () => {
  class ApiError extends Error {
    constructor(public status: number, problem: string | { detail?: string }) { super(typeof problem === "string" ? problem : problem.detail); }
  }
  return {
    ApiError,
    apiFetch: vi.fn(async (_path: string, opts: { method?: string; json?: { commands: Command[] }; version?: number } = {}) => {
      if (opts.method !== "POST") return wfOut(1, "a"); // GET: nothing changed on the server
      posts.push({ commands: opts.json!.commands, version: opts.version });
      const answer = answers.shift() ?? "ok";
      if (answer === "offline") throw new TypeError("Failed to fetch");
      if (answer === "502") throw new ApiError(502, "Bad Gateway");
      if (answer === "timeout") throw new ApiError(0, "The server did not answer within 120 seconds. Try again.");
      if (answer === "422") throw new ApiError(422, "command #0 (UpdateMeta): the name is taken");
      const last = opts.json!.commands.at(-1) as { name?: string };
      return { ...wfOut((opts.version ?? 0) + 1, last.name ?? "saved"), inverse: [{ op: "UpdateMeta", name: "a" }] };
    }),
  };
});
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, ME: { role: "builder" } }));

const { hasUnsavedEdits, isRefusal, retryDelay, useEditor } = await import("./store");
const { ApiError } = await import("../api/client");
const rename = (name: string): Command => ({ op: "UpdateMeta", name }) as Command;
const settle = async () => { for (let i = 0; i < 6; i++) await vi.advanceTimersByTimeAsync(0); };

describe("a save the server never answered (autosave on transient failures)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    posts.length = 0;
    answers.length = 0;
    useEditor.getState().reset();
    useEditor.setState({
      workflowId: "wf_1", version: 1, pending: [], inflight: false, notice: null, unsaved: null, retrying: null,
      undoStack: [], redoStack: [],
      wf: normalize({ id: "wf_1", name: "a", state: { channels: [] }, nodes: [], edges: [] } as never),
    });
  });
  afterEach(() => {
    useEditor.getState().reset();
    vi.useRealTimers();
  });

  it.each(["offline", "502", "timeout"] as const)("keeps the edit queued and sends it again after %s", async (failure) => {
    answers.push(failure);
    useEditor.getState().dispatch([rename("b")]);
    await settle();
    let s = useEditor.getState();
    expect(posts).toHaveLength(1);
    expect(s.pending).toEqual([rename("b")]); // it used to be dropped as "Edit rejected"
    expect(s.wf?.name).toBe("b"); // the canvas keeps showing it
    expect(s.retrying).toMatch(/Your edits are kept in this tab/);
    expect(s.notice).toBeNull();
    expect(s.unsaved).toBeNull();
    expect(hasUnsavedEdits()).toBe(true); // closing the tab still asks
    await vi.advanceTimersByTimeAsync(retryDelay(1));
    await settle();
    s = useEditor.getState();
    expect(posts).toHaveLength(2);
    expect(posts[1]).toEqual({ commands: [rename("b")], version: 1 });
    expect(s).toMatchObject({ pending: [], retrying: null, version: 2, undoStack: [[{ op: "UpdateMeta", name: "a" }]] });
  });

  it("backs off longer after each failure, and edits typed meanwhile wait and follow", async () => {
    answers.push("offline", "offline");
    useEditor.getState().dispatch([rename("b")]);
    await settle();
    useEditor.getState().dispatch([{ op: "UpdateSettings", patch: { recursion_limit: 50 } } as Command]);
    await settle();
    expect(posts).toHaveLength(1); // the new edit waits for the retry instead of hammering the server
    await vi.advanceTimersByTimeAsync(retryDelay(1));
    await settle();
    expect(posts).toHaveLength(2);
    expect(posts[1].commands).toEqual([rename("b")]); // the failed batch is sent again alone
    await vi.advanceTimersByTimeAsync(retryDelay(2) - 1);
    expect(posts).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(1);
    await settle();
    expect(posts.map((p) => p.commands)).toEqual([
      [rename("b")], [rename("b")], [rename("b")], [{ op: "UpdateSettings", patch: { recursion_limit: 50 } }],
    ]);
    expect(useEditor.getState()).toMatchObject({ pending: [], retrying: null, version: 3 });
  });

  it("sends at once when the browser comes back online", async () => {
    answers.push("offline");
    useEditor.getState().dispatch([rename("b")]);
    await settle();
    expect(posts).toHaveLength(1);
    window.dispatchEvent(new Event("online"));
    await settle();
    expect(posts).toHaveLength(2);
    expect(useEditor.getState().retrying).toBeNull();
  });

  it("still treats a 4xx answer as a refusal", async () => {
    answers.push("422");
    useEditor.getState().dispatch([rename("taken")]);
    await settle();
    expect(useEditor.getState()).toMatchObject({ pending: [], retrying: null, unsaved: "Edit rejected: UpdateMeta: the name is taken." });
  });

  it("tells a refusal from a failure to answer", () => {
    expect(isRefusal(new ApiError(422, { detail: "x" }))).toBe(true);
    expect(isRefusal(new ApiError(403, { detail: "x" }))).toBe(true);
    expect(isRefusal(new ApiError(500, { detail: "x" }))).toBe(false);
    expect(isRefusal(new ApiError(503, { detail: "x" }))).toBe(false);
    expect(isRefusal(new ApiError(429, { detail: "x" }))).toBe(false);
    expect(isRefusal(new ApiError(0, { detail: "x" }))).toBe(false);
    expect(isRefusal(new TypeError("Failed to fetch"))).toBe(false);
    expect([1, 2, 3, 6, 7, 20].map(retryDelay)).toEqual([1000, 2000, 4000, 30000, 30000, 30000]);
  });
});
