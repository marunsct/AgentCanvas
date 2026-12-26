import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Command } from "../ir/commands";
import { normalize } from "../ir/model";

/** What the fake server was asked, and what it answers per path (a function may wait or throw). */
const asked: { path: string; method: string; json?: unknown }[] = [];
let answers: Record<string, () => unknown> = {};
vi.mock("../api/client", () => {
  class ApiError extends Error {
    constructor(public status: number, message: string) { super(message); }
  }
  return {
    ApiError,
    apiFetch: vi.fn(async (path: string, opts: { method?: string; json?: unknown } = {}) => {
      const method = opts.method ?? "GET";
      asked.push({ path, method, json: opts.json });
      const answer = answers[`${method} ${path}`];
      if (answer) return answer();
      if (path.endsWith("/copilot")) return talk(null);
      if (/^\/workflows\/\w+$/.test(path)) return draft(path.split("/")[2]);
      return {};
    }),
  };
});
vi.mock("../run/sse", () => ({ postStream: vi.fn(), getStream: vi.fn() }));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, ME: { role: "builder" } }));

const { ApiError } = await import("../api/client");
const { postStream } = await import("../run/sse");
const { useEditor } = await import("../editor/store");
const { billedTokens, useCopilot } = await import("./copilot");

const refuse = (status: number, message: string) => () => { throw new ApiError(status, message as never); };
const draft = (id: string) => ({
  id, project_id: "prj_default", version: 7, ir_hash: "h", diagnostics: [], layout: {}, inverse: [],
  ir: { id, name: id, state: { channels: [] }, nodes: [], edges: [] },
});
const talk = (pending: unknown, more: object = {}) => ({ id: "c", enabled: true, messages: [], proposals: [], brief: null, pending, usage: {}, model: {}, ...more });
const node = (id: string) => ({ op: "AddNode", node: { id, type: "core.llm", name: id } }) as Command;
const link = (id: string, from: string, to: string) =>
  ({ op: "Connect", edge: { id, kind: "flow", source: { node: from }, target: { node: to } } }) as Command;
const proposal = { id: "p1", status: "pending", stale: false, summary: "s", base_version: 7, errors: 0,
  commands: [node("n_a"), node("n_b"), link("e1", "n_a", "n_b")], tests: [{ name: "t", input: {} }, { name: "u", input: {} }],
  files: [{ path: "a.py", content: "", before: null }], triggers: [{ kind: "cron", title: "daily" }],
  diff: { added: ["n_a", "n_b"], changed: [], removed: [] }, preview: { id: "wf_a", name: "w" } };

function show(id: string) {
  useEditor.setState({
    workflowId: id, version: 7, pending: [], inflight: false, notice: null, undoStack: [], redoStack: [],
    wf: normalize({ id, name: id, state: { channels: [] }, nodes: [], edges: [] } as never),
  });
}
/** As the editor page does when another workflow is opened. */
async function moveTo(id: string) {
  show(id);
  useCopilot.setState({ workflowId: null, conversation: null, ghost: null, error: null, busy: false, live: null });
  await useCopilot.getState().load(id);
}

beforeEach(async () => {
  answers = {};
  vi.mocked(postStream).mockReset();
  useCopilot.setState({ workflowId: null, busy: false, deciding: false, live: null, error: null, realRuns: false, asking: null, last: null });
  await moveTo("wf_a");
  asked.length = 0;
});

describe("leaving a workflow while the Copilot's proposal is being accepted", () => {
  it("does not bring the old workflow, or its error, onto the one now open", async () => {
    answers["GET /workflows/wf_a/copilot"] = () => talk(proposal);
    await useCopilot.getState().load("wf_a");
    let reject!: () => void;
    answers["POST /workflows/wf_a/copilot/proposals/p1/accept"] = () =>
      new Promise((_, no) => { reject = () => no(new ApiError(409, "changed elsewhere" as never)); });
    const accepting = useCopilot.getState().accept();
    await vi.waitFor(() => expect(reject).toBeDefined());
    await moveTo("wf_b");
    reject();
    await accepting;
    expect(useEditor.getState().workflowId).toBe("wf_b"); // the conflict reloaded wf_a into wf_b's page
    expect(useCopilot.getState()).toMatchObject({ workflowId: "wf_b", error: null, deciding: false });
  });
});

describe("another workflow opened while the Copilot is asked something", () => {
  it("does not get the conversation that answers late", async () => {
    let late!: () => void;
    answers["GET /workflows/wf_a/copilot"] = () => new Promise((r) => { late = () => r(talk(proposal)); });
    const loading = useCopilot.getState().load("wf_a");
    await vi.waitFor(() => expect(late).toBeDefined());
    await moveTo("wf_b");
    late();
    await loading;
    expect(useCopilot.getState()).toMatchObject({ workflowId: "wf_b", ghost: null, conversation: { pending: null } });
    await useCopilot.getState().load("wf_a"); // asked for by something of the page left behind
    expect(useCopilot.getState().workflowId).toBe("wf_b");
  });

  it("does not get the message that waited for the edits to be saved", async () => {
    const flush = useEditor.getState().flush;
    let saved!: () => void;
    useEditor.setState({ flush: () => new Promise<void>((r) => { saved = r; }) });
    try {
      const sending = useCopilot.getState().send("make it", "build");
      await moveTo("wf_b");
      saved();
      await sending;
    } finally { useEditor.setState({ flush }); }
    expect(postStream).not.toHaveBeenCalled();
    expect(useCopilot.getState()).toMatchObject({ busy: false, conversation: { messages: [] } });
  });

  it("keeps its own proposal when the other one's is accepted", async () => {
    answers["GET /workflows/wf_a/copilot"] = () => talk(proposal);
    answers["GET /workflows/wf_b/copilot"] = () => talk({ ...proposal, id: "p2" });
    await useCopilot.getState().load("wf_a");
    let done!: () => void;
    answers["POST /workflows/wf_a/copilot/proposals/p1/accept"] = () => new Promise((r) => { done = () => r({ workflow: null }); });
    const accepting = useCopilot.getState().accept();
    await vi.waitFor(() => expect(done).toBeDefined());
    await moveTo("wf_b");
    done();
    await accepting;
    expect(useCopilot.getState()).toMatchObject({ workflowId: "wf_b", conversation: { pending: { id: "p2" } }, deciding: false });
    expect(useCopilot.getState().selection).not.toBeNull();
  });
});

describe("the permission to test on real models", () => {
  it("outlives the deletion of another conversation, not of its own", async () => {
    useCopilot.setState({ realRuns: true });
    await useCopilot.getState().deleteThread("c_other");
    expect(useCopilot.getState().realRuns).toBe(true);
    await useCopilot.getState().deleteThread("c");
    expect(useCopilot.getState().realRuns).toBe(false);
  });

  it("is for the conversation it was given in, not for the next one opened", async () => {
    useCopilot.setState({ realRuns: true, asking: ["openai:gpt"] });
    await useCopilot.getState().openThread("c2");
    expect(useCopilot.getState()).toMatchObject({ realRuns: false, asking: null });
    vi.mocked(postStream).mockResolvedValue(undefined);
    await useCopilot.getState().send("test it", "build");
    expect(vi.mocked(postStream).mock.calls[0]![1]).toMatchObject({ allow_real_runs: false });
  });

  it("ends with a new conversation, and with the workflow", async () => {
    useCopilot.setState({ realRuns: true, asking: ["m"] });
    await useCopilot.getState().newChat();
    expect(asked[0]).toMatchObject({ path: "/workflows/wf_a/copilot", method: "DELETE" });
    expect(useCopilot.getState()).toMatchObject({ realRuns: false, asking: null });
    useCopilot.setState({ realRuns: true, asking: ["m"] });
    await moveTo("wf_b");
    expect(useCopilot.getState()).toMatchObject({ realRuns: false, asking: null });
  });
});

describe("conversations", () => {
  it.each([
    ["DELETE /workflows/wf_a/copilot", () => useCopilot.getState().newChat(), "Could not start a new chat: no longer there"],
    ["POST /workflows/wf_a/copilot/threads/c2/open", () => useCopilot.getState().openThread("c2"), "Could not open the conversation: no longer there"],
    ["DELETE /workflows/wf_a/copilot/threads/c2", () => useCopilot.getState().deleteThread("c2"), "Could not delete the conversation: no longer there"],
  ])("say why nothing happened: %s", async (path, act, said) => {
    answers[path] = refuse(404, "no longer there");
    await act();
    expect(useCopilot.getState()).toMatchObject({ error: said, resend: false, conversation: { id: "c" } });
  });
});

describe("an answer as it streams", () => {
  const answer = (events: object[], then?: () => Promise<void>) =>
    vi.mocked(postStream).mockImplementation(async (_p, _b, onEvent) => {
      for (const e of events) onEvent(e as never);
      await then?.();
    });

  it("builds up the text, the plan, what it did, the brief and the proposal", async () => {
    let seen: ReturnType<typeof useCopilot.getState> | null = null;
    answer([
      { type: "todos", todos: [{ content: "read", status: "in_progress" }] },
      { type: "text_delta", text: "Hel" }, { type: "text_delta", text: "lo" }, { type: "text", text: "Hello." },
      { type: "text_delta", text: "Ne" }, { type: "tool", name: "get_run", ok: false, error: "gone" },
      { type: "brief", brief: { goal: "greet" } }, { type: "permission", kind: "real_runs", models: ["m1"] },
      { type: "usage", usage: { input_tokens: 5 }, cap: 10, cost_usd: 0.25 }, { type: "done", usage: { input_tokens: 9 }, cap: 10 },
      { type: "proposal", proposal },
    ], async () => { seen = useCopilot.getState(); });
    await useCopilot.getState().send("make it", "build");
    expect(seen!.live).toEqual({ text: ["Hello."], streaming: "Ne", todos: [{ content: "read", status: "in_progress" }],
      activity: [{ type: "tool", name: "get_run", ok: false, error: "gone" }] });
    expect(seen!.conversation).toMatchObject({ brief: { goal: "greet" }, usage: { input_tokens: 9 }, messages: [{ role: "user", content: "make it" }] });
    expect(seen!).toMatchObject({ asking: ["m1"], cost: 0.25 }); // an end without a price keeps the last one known
    expect(seen!.ghost?.diff.added).toEqual(["n_a", "n_b", "e1"]);
    expect(useCopilot.getState()).toMatchObject({ busy: false, live: null });
  });

  it("an error among the events stays on screen and can be sent again as it was", async () => {
    answer([{ type: "error", message: "The model is overloaded" }]);
    await useCopilot.getState().send("make it", "ask");
    expect(useCopilot.getState()).toMatchObject({ error: "The model is overloaded", resend: true });
    answer([]);
    await useCopilot.getState().retry();
    expect(vi.mocked(postStream).mock.calls[1]![1]).toMatchObject({ text: "make it", mode: "ask" });
    expect(useCopilot.getState().error).toBeNull();
  });

  it("does not reach the workflow opened meanwhile", async () => {
    let more!: (e: object) => void;
    let end!: () => void;
    vi.mocked(postStream).mockImplementation((_p, _b, onEvent) => { more = onEvent as never; return new Promise((r) => { end = r; }); });
    const sending = useCopilot.getState().send("make it", "build");
    await vi.waitFor(() => expect(more).toBeDefined());
    await moveTo("wf_b");
    more({ type: "text", text: "for wf_a" });
    more({ type: "proposal", proposal });
    end();
    await sending;
    expect(useCopilot.getState()).toMatchObject({ workflowId: "wf_b", live: null, ghost: null, busy: false });
  });

  it("is not asked for when the person's edits cannot be saved first, nor for an empty message", async () => {
    const flush = useEditor.getState().flush;
    useEditor.setState({ flush: async () => { throw new TypeError("Failed to fetch"); } });
    try {
      await useCopilot.getState().send("make it", "build");
    } finally { useEditor.setState({ flush }); }
    await useCopilot.getState().send("   ", "build");
    expect(postStream).not.toHaveBeenCalled();
    expect(useCopilot.getState()).toMatchObject({ busy: false, resend: true, last: { text: "make it", mode: "build" } });
  });
});

describe("what is kept of a proposal", () => {
  beforeEach(async () => {
    answers["GET /workflows/wf_a/copilot"] = () => talk(proposal);
    await useCopilot.getState().load("wf_a");
  });

  it("follows the ticks: a step takes its arrow with it, and the canvas shows what is left", () => {
    const s = useCopilot.getState();
    s.toggleChange(0);
    expect([...useCopilot.getState().selection!.changes]).toEqual([1]);
    expect(useCopilot.getState().ghost?.diff.added).toEqual(["n_b"]);
    s.toggleChange(2); // the arrow brings the step it needs
    expect([...useCopilot.getState().selection!.changes].sort()).toEqual([0, 1, 2]);
  });

  it("sends what stayed ticked, in order", async () => {
    const s = useCopilot.getState();
    s.toggleTest(0); s.toggleTest(1); s.toggleTest(0); // off, off, on again
    s.toggleFile(0); s.toggleTrigger(0); s.toggleNotes();
    s.toggleChange(0); s.toggleChange(2);
    await s.accept();
    expect(asked.find((r) => r.path.endsWith("/accept"))?.json).toEqual({ commands: [0, 1, 2], tests: [0], notes: false, files: [], triggers: [] });
  });

  it("comes back on the canvas, with the reason, when it could not be rejected", async () => {
    answers["POST /workflows/wf_a/copilot/proposals/p1"] = refuse(500, "down");
    await useCopilot.getState().reject();
    expect(useCopilot.getState().error).toMatch(/^Could not reject: /);
    expect(useCopilot.getState().ghost).not.toBeNull();
    expect(useCopilot.getState().deciding).toBe(false);
  });

  it("is gone once rejected, asked once for a double click", async () => {
    answers["POST /workflows/wf_a/copilot/proposals/p1"] = () => { answers["GET /workflows/wf_a/copilot"] = () => talk(null); return {}; };
    await Promise.all([useCopilot.getState().reject(), useCopilot.getState().reject()]);
    expect(asked.filter((r) => r.path.endsWith("/p1")).map((r) => r.json)).toEqual([{ status: "rejected" }]);
    expect(useCopilot.getState()).toMatchObject({ ghost: null, selection: null, error: null });
  });

  it("is not accepted over edits that could not be saved", async () => {
    const flush = useEditor.getState().flush;
    useEditor.setState({ flush: async () => { throw new Error("offline"); } });
    try { await useCopilot.getState().accept(); } finally { useEditor.setState({ flush }); }
    expect(asked.some((r) => r.path.endsWith("/accept"))).toBe(false);
    expect(useCopilot.getState()).toMatchObject({ error: "Could not accept: offline", deciding: false, resend: false }); // no "Try again" that sends a message
  });
});

describe("tokens that use up the chat's limit", () => {
  it("leave out what was read from the prompt cache", () => {
    expect(billedTokens({ input_tokens: 100, cache_read_tokens: 80, output_tokens: 7 })).toBe(27);
    expect(billedTokens(undefined)).toBe(0);
  });
});
