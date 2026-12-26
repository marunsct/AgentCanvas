// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AppInfo, AppResultOut } from "../api/generated";
import { AppPage, fromResult, reduce, type Outcome } from "./AppPage";
import type { AppEvent } from "./apps";

const info: AppInfo = {
  id: "dep_1", title: "Greeter", description: "Says hello.", icon: "sparkles", category: "", mode: "form", environment: "prod",
  submit_label: "Greet", ai_notice: "You are using an AI assistant.", output_layout: [], chat: null,
  form: { fields: [{ name: "who", type: { type: "string" }, io: "inout", primary: true }], sample: {}, attachments: null },
};
const sent: { path: string; body: unknown }[] = [];
let script: AppEvent[] = [];
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string) => (path.endsWith("/runs") ? [] : path === "/apps/dep_1" ? info : {})),
  apiDownload: vi.fn(), authFetch: vi.fn(), failed: vi.fn(), API_BASE: "/api/v1",
}));
const reads = vi.mocked((await import("../api/client")).apiFetch);
vi.mock("../run/sse", () => ({
  postStream: vi.fn(async (path: string, body: unknown, on: (e: AppEvent) => void) => {
    sent.push({ path, body });
    for (const e of script) on(e);
  }),
}));

afterEach(() => { cleanup(); sent.length = 0; sessionStorage.clear(); });

it("names the tab after the app, and gives the name back when it is left", async () => {
  page();
  await waitFor(() => expect(document.title).toBe("Greeter · AgentCanvas"));
  cleanup();
  expect(document.title).toBe("AgentCanvas");
});

function page() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/apps/dep_1"]}><Routes><Route path="/apps/:id" element={<AppPage />} /></Routes></MemoryRouter>
    </QueryClientProvider>,
  );
}

const START: Outcome = { running: true, steps: 0, text: "", result: [], answer: "", questions: [], note: null, error: null };

describe("an app's page (HELP-6)", () => {
  it("follows a run's events to its result", () => {
    let o = reduce(START, { type: "RUN_STARTED", runId: "r1", threadId: "t1" });
    o = reduce(o, { type: "PROGRESS", steps: 2 });
    o = reduce(o, { type: "TEXT_MESSAGE_CONTENT", delta: "Hel" });
    expect([o.runId, o.steps, o.text, o.running]).toEqual(["r1", 2, "Hel", true]);
    o = reduce(o, { type: "RUN_FINISHED", runId: "r1", threadId: "t1", status: "success", answer: "Hello", questions: [], waiting: null, note: null,
      result: [{ field: "out", label: "Out", kind: "text", value: "Hello" as never }] });
    expect(o.running).toBe(false);
    expect(o.result[0].label).toBe("Out");
    expect(reduce(START, { type: "RUN_ERROR", message: "No." }).error).toBe("No.");
    const saved = fromResult({ run_id: "r1", thread_id: "t1", status: "interrupted", questions: [{ id: "i1", question: "Name?" }] } as AppResultOut);
    expect(saved.questions[0].question).toBe("Name?");
  });

  it("fills in the form, runs it and shows the result, nothing of the workflow", async () => {
    script = [
      { type: "RUN_STARTED", runId: "r1", threadId: "t1" },
      { type: "RUN_FINISHED", runId: "r1", threadId: "t1", status: "success", answer: "", questions: [], waiting: null, note: null,
        result: [{ field: "out", label: "Greeting", kind: "text", value: "Hello Ada" as never }] },
    ];
    page();
    expect(await screen.findByText("Says hello.")).toBeTruthy();
    expect(screen.getByTestId("app-ai-notice").textContent).toContain("AI");
    fireEvent.change(screen.getByLabelText("who"), { target: { value: "Ada" } });
    await act(async () => { fireEvent.click(screen.getByTestId("app-form-submit")); });
    await waitFor(() => expect(screen.getByTestId("app-result").textContent).toContain("Hello Ada"));
    expect(sent[0]).toEqual({ path: "/apps/dep_1/runs/stream", body: { input: { who: "Ada" }, files: [] } });
    expect(screen.getByText("Greeting")).toBeTruthy();
  });

  it("asks the person a run's question and sends their answer", async () => {
    script = [
      { type: "RUN_STARTED", runId: "r1", threadId: "t1" },
      { type: "RUN_FINISHED", runId: "r1", threadId: "t1", status: "interrupted", answer: "", result: [], waiting: null, note: null,
        questions: [{ id: "i1", question: "What should I call you?" }] },
    ];
    page();
    await screen.findByText("Says hello.");
    await act(async () => { fireEvent.click(screen.getByTestId("app-form-submit")); });
    const box = await screen.findByLabelText("What should I call you?");
    script = [{ type: "RUN_FINISHED", runId: "r2", threadId: "t1", status: "success", answer: "Hi Ace", questions: [], waiting: null, note: null, result: [] }];
    fireEvent.change(box, { target: { value: "Ace" } });
    await act(async () => { fireEvent.click(screen.getByText("Answer")); });
    expect(sent[1]).toEqual({ path: "/apps/dep_1/threads/t1/resume", body: { interrupt_id: "i1", text: "Ace" } });
    await waitFor(() => expect(screen.getByTestId("app-result").textContent).toContain("Hi Ace"));
  });

  it("shows an old conversation of a chat app again, and goes on with it", async () => {
    const usual = reads.getMockImplementation()!;
    reads.mockImplementation((async (path: string) =>
      path.endsWith("/runs/r_old") ? { run_id: "r_old", thread_id: "t_old", status: "success", answer: "We open at nine.", questions: [], result: [], waiting: null, note: null }
        : path.endsWith("/runs") ? [{ run_id: "r_old", title: "When do you open?", status: "success", started_at: "2026-12-26T09:00:00Z" }]
          : { ...info, mode: "chat", form: null, chat: { field: "messages" } }) as never);
    page();
    fireEvent.click(await screen.findByRole("button", { name: /When do you open/ }));
    await waitFor(() => expect(screen.getByTestId("app-chat").textContent).toContain("We open at nine."));
    expect(screen.getByTestId("app-chat").textContent).toContain("When do you open?");
    script = [{ type: "RUN_FINISHED", runId: "r2", threadId: "t_old", status: "success", answer: "At six.", questions: [], waiting: null, note: null, result: [] }];
    const box = screen.getByTestId("app-chat").querySelector("textarea")!;
    fireEvent.change(box, { target: { value: "And close?" } });
    await act(async () => { fireEvent.submit(box.closest("form")!); });
    expect(sent[0]).toEqual({ path: "/apps/dep_1/runs/stream", body: { message: "And close?", thread_id: "t_old" } });
    await waitFor(() => expect(screen.getByTestId("app-chat").textContent).toMatch(/We open at nine\..*And close\?.*At six\./));
    reads.mockImplementation(usual);
  });

  it("says an approval is waiting instead of showing a result", async () => {
    script = [{ type: "RUN_FINISHED", runId: "r1", threadId: "t1", status: "interrupted", answer: "", result: [], questions: [],
      waiting: "approval", note: "This needs approval before it can continue." }];
    page();
    await screen.findByText("Says hello.");
    await act(async () => { fireEvent.click(screen.getByTestId("app-form-submit")); });
    expect((await screen.findByTestId("app-note")).textContent).toContain("approval");
    expect(screen.queryByTestId("app-result")).toBeNull();
  });
});
