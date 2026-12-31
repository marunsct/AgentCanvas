// @vitest-environment jsdom
/** Testing a workflow with the keyboard and a screen reader: what the run does is said, and the keyboard goes on from
 * where it was. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { normalize } from "../ir/model";

vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: vi.fn(async () => []) }));
vi.mock("../api/session", async (original) => ({ ...(await original<object>()), can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true }));

const { RunPanel } = await import("./RunPanel");
const { useRun } = await import("./runStore");
const { useEditor } = await import("../editor/store");
const { useRunTab } = await import("./runTab");

const pause = { id: "int_1", kind: "approval" as const, canvas_node_id: "n_ok", payload: { value: 1 } };
const set = (state: object) => act(async () => { useRun.setState(state); });
/** What a browser does when the button that has the keyboard is switched off (jsdom leaves it there). */
const drop = () => act(async () => { (document.activeElement as HTMLElement).blur(); });
const status = () => screen.getByTestId("run-status").textContent;

beforeEach(() => {
  useEditor.setState({ wf: normalize({ id: "wf_1", name: "w", state: { channels: [{ name: "who", type: { type: "string" }, io: "in" }] } }), diagnostics: [], pending: [], inflight: false });
  useRun.setState({ threadId: null, runId: null, running: false, starting: false, stopping: false, error: null, output: {}, interrupts: [], finalOutput: null, warnings: [] });
  useRunTab.setState({ byWf: {} });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><RunPanel /><button type="button">elsewhere</button></QueryClientProvider>);
});
afterEach(cleanup);

describe("a test run", () => {
  it("is announced as it starts, waits, goes on, finishes and fails", async () => {
    expect(screen.getByTestId("run-status").getAttribute("role")).toBe("status");
    expect(status()).toBe("");
    await set({ running: true });
    expect(status()).toBe("The run is going.");
    await set({ running: false, interrupts: [pause] });
    expect(status()).toBe("The run waits for your answer.");
    await set({ running: false, interrupts: [], finalOutput: { out: "Hello" } });
    expect(status()).toBe("The run finished. Its output is below.");
    await set({ finalOutput: null, error: "budget exceeded" });
    expect(status()).toBe("The run failed.");
  });

  it("gives the keyboard back at the question, then at the output", async () => {
    screen.getByRole("button", { name: "▶ Run" }).focus();
    await set({ running: true });
    await drop();
    await set({ running: false, interrupts: [pause] });
    const card = await screen.findByTestId("run-pause");
    expect(document.activeElement).toBe(card); // the card, not Approve: a late Enter approves nothing
    screen.getByRole("button", { name: "Approve" }).focus();
    await set({ running: true, interrupts: [] }); // the card and its button are gone
    await set({ running: false, finalOutput: { out: "Hello" } });
    expect(document.activeElement).toBe(screen.getByTestId("run-output"));
  });

  it("leaves the keyboard with whoever went elsewhere meanwhile", async () => {
    screen.getByRole("button", { name: "▶ Run" }).focus();
    await set({ running: true });
    screen.getByRole("button", { name: "elsewhere" }).focus();
    await set({ running: false, finalOutput: { out: "Hello" } });
    expect(document.activeElement?.textContent).toBe("elsewhere");
    fireEvent.pointerDown(document.body); // clicked on the page: nothing has the keyboard, and the panel does not take it
    (document.activeElement as HTMLElement).blur();
    await set({ running: true });
    await set({ running: false });
    expect(document.activeElement).toBe(document.body);
  });
});

describe("▶ Test pressed with a key", () => {
  it("brings the keyboard to the run's first field; a click leaves it", async () => {
    const { EditorActions } = await import("../editor/EditorPage");
    const router = createMemoryRouter([{ path: "/", element: <EditorActions onTab={() => {}} /> }]);
    render(<QueryClientProvider client={new QueryClient()}><RouterProvider router={router} /></QueryClientProvider>);
    const test = screen.getByRole("button", { name: "▶ Test" });
    fireEvent.click(test, { detail: 1 });
    await new Promise((r) => setTimeout(r, 5));
    expect(document.activeElement).toBe(document.body);
    fireEvent.click(test, { detail: 0 });
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText(/^who/)));
  });
});
