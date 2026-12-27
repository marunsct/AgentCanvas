// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { normalize, type Channel } from "../ir/model";

const apiFetch = vi.fn(async () => ({ values: { messages: [] } }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: (...a: unknown[]) => apiFetch(...(a as [])) }));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "admin" } }));
const session = vi.hoisted(() => ({
  startRun: vi.fn(async (_input: Record<string, unknown>, _opts?: object) => {}), cancelRun: vi.fn(async () => true),
  debugAids: () => ({}), continueRun: vi.fn(), resumeRun: vi.fn(), stopWaiting: vi.fn(),
}));
vi.mock("./session", () => session);
// counts the input form's renders: it must not re-render for each streamed token
const built = vi.hoisted(() => ({ count: 0 }));
vi.mock("./inputForm", async (original) => {
  const m = await original<typeof import("./inputForm")>();
  return { ...m, buildInput: (...a: Parameters<typeof m.buildInput>) => { built.count++; return m.buildInput(...a); } };
});

const { RunPanel } = await import("./RunPanel");
const { useRun } = await import("./runStore");
const { useEditor } = await import("../editor/store");
const { useUi } = await import("../editor/ui");
const { keepRunTab, useRunTab } = await import("./runTab");
const { useInputDrafts } = await import("./InputForm");

const brief = (channels: Channel[]) => normalize({
  id: "wf_1", name: "brief", metadata: { sample_input: { question: "Which energy grows fastest?", topics: ["solar", "wind"] } },
  state: { channels },
});
const CHANNELS: Channel[] = [
  { name: "question", type: { type: "string" }, io: "in", description: "What the brief should answer" },
  { name: "topics", type: { type: "array" }, io: "in" },
];

function mount() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><RunPanel /></QueryClientProvider>);
}

beforeEach(() => {
  useEditor.setState({ wf: brief(CHANNELS), diagnostics: [], pending: [], inflight: false, breakpoints: [], pins: {}, mocks: {} });
  useRun.setState({ threadId: null, runId: null, running: false, starting: false, stopping: false, error: null, output: {}, finalOutput: null, warnings: [] });
  session.startRun.mockClear();
  useRunTab.setState({ byWf: {} });
  useInputDrafts.setState({ byWf: {} }); // what an earlier test typed
});
afterEach(cleanup);

describe("the run input form", () => {
  it("is filled with the template's sample input and runs it", () => {
    mount();
    expect((screen.getByLabelText(/^question/) as HTMLTextAreaElement).value).toBe("Which energy grows fastest?");
    expect(screen.getByText("What the brief should answer")).toBeTruthy(); // the state field's description is its help
    expect((screen.getByLabelText(/^topics/) as HTMLTextAreaElement).value).toBe("solar\nwind");
    fireEvent.change(screen.getByLabelText(/^topics/), { target: { value: "tea\ncoffee\n" } });
    fireEvent.click(screen.getByRole("button", { name: "▶ Run" }));
    expect(session.startRun).toHaveBeenCalledWith({ question: "Which energy grows fastest?", topics: ["tea", "coffee"] }, { continueThread: false });
  });

  it("shows the result above what the steps wrote on the way", () => {
    useRun.setState({ finalOutput: { answer: "42" }, output: { n1: "First I thought a lot." } });
    mount();
    const steps = screen.getByRole("heading", { name: "Streamed output" });
    expect(screen.getByTestId("run-output").compareDocumentPosition(steps)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("brings the result, or the question of a paused run, into view when the run stops", () => {
    const seen: string[] = [];
    Element.prototype.scrollIntoView = function (this: Element) { seen.push(this.getAttribute("data-testid") ?? ""); }; // jsdom has none
    useRun.setState({ running: true, interrupts: [] });
    mount();
    expect(seen).toEqual([]);
    act(() => useRun.setState({ running: false, finalOutput: { out: "x" } }));
    act(() => useRun.setState({ running: true, finalOutput: null }));
    act(() => useRun.setState({ running: false, interrupts: [{ id: "i1", kind: "approval", canvas_node_id: null, payload: {} }] }));
    expect(seen).toEqual(["run-output", "run-pause"]);
    useRun.setState({ interrupts: [] });
    delete (Element.prototype as Partial<Element>).scrollIntoView;
  });

  it("offers Chat only where a message reaches the workflow", () => {
    keepRunTab("wf_1", { mode: "chat" }); // left from before its messages field was removed
    mount();
    expect(screen.queryByRole("radio", { name: "Chat" })).toBeNull(); // it failed in the first prompt
    expect(screen.getByLabelText(/^question/)).toBeTruthy();
    cleanup();
    useEditor.setState({ wf: brief([...CHANNELS, { name: "messages", reducer: "add_messages" }]) });
    mount();
    expect((screen.getByRole("radio", { name: "Chat" }) as HTMLInputElement).getAttribute("aria-checked")).toBe("true");
  });

  it("keeps what was typed when switching to JSON and back", () => {
    mount();
    fireEvent.change(screen.getByLabelText(/^question/), { target: { value: "Hot drinks?" } });
    fireEvent.click(screen.getByRole("radio", { name: "JSON" }));
    const json = screen.getByLabelText("run input") as HTMLTextAreaElement;
    expect(JSON.parse(json.value)).toEqual({ question: "Hot drinks?", topics: ["solar", "wind"] });
    fireEvent.change(json, { target: { value: JSON.stringify({ question: "Cold drinks?", topics: ["juice"] }) } });
    fireEvent.click(screen.getByRole("radio", { name: "Form" }));
    expect((screen.getByLabelText(/^question/) as HTMLTextAreaElement).value).toBe("Cold drinks?");
    expect((screen.getByLabelText(/^topics/) as HTMLTextAreaElement).value).toBe("juice");
  });

  it("keeps what was typed when the Run tab is closed and opened again (HELP-10)", () => {
    mount();
    fireEvent.change(screen.getByLabelText(/^question/), { target: { value: "Is wind cheaper than coal?" } });
    cleanup();
    mount();
    expect((screen.getByLabelText(/^question/) as HTMLTextAreaElement).value).toBe("Is wind cheaper than coal?");
    expect(JSON.parse(sessionStorage.getItem("agentcanvas.inputDrafts") ?? "{}").wf_1.question).toBe("Is wind cheaper than coal?");
  });

  it("keeps the mode, the edited JSON, the files and an unsent message while another tab is looked at", () => {
    const file = { kind: "file", id: "f_1", name: "bill.pdf", media_type: "application/pdf", size: 10 };
    useEditor.setState({ wf: brief([...CHANNELS, { name: "messages", reducer: "add_messages" }, { name: "bill", type: { type: "object", format: "file" }, io: "in" }]) });
    mount();
    fireEvent.click(screen.getByRole("radio", { name: "JSON" }));
    fireEvent.change(screen.getByLabelText("run input"), { target: { value: '{"question": "half' } });
    act(() => keepRunTab("wf_1", { files: { bill: [file as never] } }));
    cleanup();
    mount();
    expect((screen.getByLabelText("run input") as HTMLTextAreaElement).value).toBe('{"question": "half');
    expect(screen.getByText(/bill\.pdf/)).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "Chat" }));
    fireEvent.change(screen.getByLabelText("chat message"), { target: { value: "not sent yet" } });
    cleanup();
    mount();
    expect((screen.getByLabelText("chat message") as HTMLInputElement).value).toBe("not sent yet");
  });

  it("follows a state field added after it was shown", () => {
    mount();
    act(() => useEditor.setState({ wf: brief([...CHANNELS, { name: "audience", io: "in", description: "Who reads it" }]) }));
    expect(screen.getByLabelText(/^audience/)).toBeTruthy();
  });

  it("does not run with a field it cannot read", () => {
    useEditor.setState({ wf: brief([...CHANNELS, { name: "depth", type: { type: "integer" }, io: "in" }]) });
    mount();
    fireEvent.change(screen.getByLabelText(/^depth/), { target: { value: "2.5" } });
    expect(screen.getByRole("alert").textContent).toBe("Must be a whole number.");
    expect((screen.getByRole("button", { name: "▶ Run" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("is not drawn again for each streamed token", () => {
    useRun.setState({ running: true, runId: "run_1" });
    mount();
    const before = built.count;
    act(() => {
      for (let i = 0; i < 20; i++) useRun.getState().apply({ type: "TEXT_MESSAGE_CONTENT", canvas_node_id: "n1", delta: "tok " });
    });
    expect(screen.getByText(/tok tok/)).toBeTruthy(); // the streamed text shows
    expect(built.count).toBe(before);
  });
});

describe("Stop", () => {
  it("says Stopping… until the run has ended", () => {
    useRun.setState({ running: true, runId: "run_1" });
    mount();
    act(() => useRun.setState({ stopping: true })); // what cancelRun sets
    const stop = screen.getByRole("button", { name: "Stopping…" }) as HTMLButtonElement;
    expect(stop.disabled).toBe(true);
    act(() => useRun.getState().apply({ type: "RUN_ERROR", message: "Stopped" }));
    expect(screen.queryByRole("button", { name: /Stop/ })).toBeNull();
    expect(useRun.getState().stopping).toBe(false);
  });
});

describe("New conversation during a run", () => {
  it("stops the run first instead of leaving it going on without a Stop", async () => {
    useEditor.setState({ wf: normalize({ id: "wf_1", name: "chat", state: { channels: [{ name: "messages", reducer: "add_messages" }] } }) });
    useRun.setState({ threadId: "t1", running: true, runId: "run_1" });
    mount();
    session.cancelRun.mockClear();
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Stop and start a new conversation" })));
    expect(session.cancelRun).toHaveBeenCalledTimes(1);
    expect(useRun.getState().threadId).toBeNull();
  });

  it("keeps the conversation when the run could not be stopped", async () => {
    useEditor.setState({ wf: normalize({ id: "wf_1", name: "chat", state: { channels: [{ name: "messages", reducer: "add_messages" }] } }) });
    useRun.setState({ threadId: "t1", running: true, runId: "run_1" });
    session.cancelRun.mockResolvedValueOnce(false);
    mount();
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Stop and start a new conversation" })));
    expect(useRun.getState().threadId).toBe("t1");
  });
});

describe("a run of a workflow that acts", () => {
  const acting = { nodes: [
    { node_id: "n_1", name: "send_reply", capabilities: [{ effect: "message_send", source: "send_reply", gated: true }] },
    { node_id: "n_2", name: "draft", capabilities: [{ effect: "spend", source: "draft", gated: false }] },
  ] };
  beforeEach(() => {
    apiFetch.mockImplementation((async (path: string) => (path.endsWith("/blast-radius") ? acting : { values: { messages: [] } })) as never);
    const wf = brief(CHANNELS);
    useEditor.setState({ wf: { ...wf, nodes: [{ id: "n_1", type: "action.email", name: "send_reply", label: "Send reply" }] as never } });
  });
  afterEach(() => { useUi.setState({ dryRun: false }); apiFetch.mockImplementation(async () => ({ values: { messages: [] } })); });

  it("says so beside Dry run, naming the steps that send, until Dry run is ticked", async () => {
    mount();
    expect((await screen.findByTestId("live-run")).textContent)
      .toBe("This run is real: “Send reply” can send or change things outside. Tick Dry run to only see what it would do.");
    fireEvent.click(screen.getByLabelText("dry run"));
    expect(screen.queryByTestId("live-run")).toBeNull();
  });

  it("says nothing when the only one is pinned: it is replayed", async () => {
    useEditor.setState({ pins: { n_1: { sent: true } } });
    mount();
    await vi.waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/blast-radius"));
    await act(async () => {});
    expect(screen.queryByTestId("live-run")).toBeNull();
  });
});
