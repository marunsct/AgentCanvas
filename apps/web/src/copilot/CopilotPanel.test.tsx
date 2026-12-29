// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn(async (..._args: unknown[]) => [] as unknown);
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../run/sse", () => ({ postStream: vi.fn() }));

const { CopilotPanel } = await import("./CopilotPanel");
const { useCopilot } = await import("./copilot");

afterEach(cleanup);

const conversation = {
  id: "cpc_1", enabled: true, messages: [{ role: "user", content: "build it" }], brief: null, proposals: [],
  pending: null, usage: {}, token_cap: 1000, model: { model: "anthropic:claude-haiku-4-5", origin: "Copilot settings" },
  pack_tokens: 1, chosen_model: null, cost_usd: null,
};

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter><CopilotPanel /></MemoryRouter></QueryClientProvider>);
}

describe("CopilotPanel (AIQ-12)", () => {
  it("lets the person type the next message while the Copilot answers, and sends it only after", () => {
    const send = vi.fn(async () => undefined);
    useCopilot.setState({ conversation: conversation as never, busy: true, send } as never);
    show();
    const box = screen.getByLabelText("Message the Copilot") as HTMLTextAreaElement;
    expect(box.disabled).toBe(false);
    expect(box.placeholder).toMatch(/send it when this answer ends/);
    fireEvent.change(box, { target: { value: "then add a test" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(send).not.toHaveBeenCalled(); // still answering: the text stays in the box
    expect(box.value).toBe("then add a test");
    expect(screen.getByTestId("copilot-stop")).toBeTruthy();
  });

  it("shows what a proposal starts the workflow with, and leaves out what is unticked", () => {
    const pending = { id: "p_1", summary: "Greet tickets", commands: [], base_version: 1, status: "pending", errors: 0,
      triggers: [{ kind: "app", title: "Zendesk: New ticket" }, { kind: "cron", title: "On a schedule: 0 8 * * 1 (UTC)" }] };
    const selection = { changes: new Set(), tests: new Set(), notes: true, files: new Set(), triggers: new Set([0, 1]) };
    useCopilot.setState({ conversation: { ...conversation, pending } as never, selection: selection as never, busy: false } as never);
    show();
    expect(screen.getByTestId("copilot-proposal-triggers").textContent).toContain("switched off until you turn it on");
    fireEvent.click(screen.getByLabelText("On a schedule: 0 8 * * 1 (UTC)"));
    expect([...useCopilot.getState().selection!.triggers]).toEqual([0]);
    expect(screen.getByRole("button", { name: "Accept the ticked changes" })).toBeTruthy();
  });

  it("keeps the proposal, the question and an error inside the conversation, so they never squeeze it", () => {
    const pending = { id: "p_2", summary: "Add a step", commands: [], base_version: 1, status: "pending", errors: 0 };
    useCopilot.setState({ conversation: { ...conversation, pending } as never, selection: null, busy: false,
      asking: ["openai:gpt-5.5"], error: "it stopped" } as never);
    show();
    const log = document.querySelector(".copilot-log")!;
    for (const id of ["copilot-proposal", "copilot-permission", "copilot-error"]) expect(log.contains(screen.getByTestId(id))).toBe(true);
    useCopilot.setState({ asking: null, error: null } as never);
  });

  it("says when an answer proposed nothing, and which other workflow a file belongs to", () => {
    const pending = { id: "p_4", summary: "Parse", commands: [], base_version: 1, status: "pending", errors: 0,
      files: [{ path: "scripts/parse.py", content: "b", before: "a", used_by: ["Old invoices"] }] };
    const messages = [{ role: "assistant", content: "Done, accept the proposal.", unchanged: true }];
    const selection = { changes: new Set(), tests: new Set(), notes: true, files: new Set([0]), triggers: new Set() };
    useCopilot.setState({ conversation: { ...conversation, messages, pending } as never, selection: selection as never, busy: false } as never);
    show();
    expect(screen.getByTestId("copilot-unchanged").textContent).toBe("No change to the workflow was proposed.");
    expect(screen.getByTestId("copilot-proposal-files").textContent).toContain("This also changes Old invoices");
  });

  it("offers Try again only for a message that got no answer", () => {
    const failed = { busy: false, last: { text: "build it", mode: "build" }, conversation: conversation as never };
    useCopilot.setState({ ...failed, error: "Could not accept: it changed", resend: false } as never);
    show();
    expect(screen.getByTestId("copilot-error").textContent).toBe("Could not accept: it changed");
    act(() => useCopilot.setState({ error: "The model server did not answer.", resend: true } as never));
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
    useCopilot.setState({ error: null, resend: false, last: null } as never);
  });

  it("holds Accept while the proposal is being accepted", () => {
    const pending = { id: "p_3", summary: "Add a step", commands: [], notes: ["n"], base_version: 1, status: "pending", errors: 0 };
    useCopilot.setState({ conversation: { ...conversation, pending } as never, selection: null, busy: false, deciding: true } as never);
    show();
    expect((screen.getByRole("button", { name: "Accept" }) as HTMLButtonElement).disabled).toBe(true);
    act(() => useCopilot.setState({ deciding: false } as never));
    expect((screen.getByRole("button", { name: "Accept" }) as HTMLButtonElement).disabled).toBe(false);
  });
});
