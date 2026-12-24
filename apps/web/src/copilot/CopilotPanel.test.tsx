// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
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
});
