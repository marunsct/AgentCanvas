// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Command } from "../ir/commands";
import { triage } from "../test/fixtures";

vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "builder" } }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: vi.fn(() => new Promise(() => undefined)) }));

const { useEditor } = await import("../editor/store");
const { WorkflowPanel } = await import("./WorkflowPanel");

afterEach(cleanup);
const budget = (patch: Record<string, unknown>) => ({ op: "UpdateSettings", patch: { budget: patch } }) as Command;

describe("Budget fields (section 6)", () => {
  it("show the budget again when it changes elsewhere, and keep what is being typed", () => {
    useEditor.setState({ wf: triage(), workflowId: null, pending: [], notice: null });
    render(<QueryClientProvider client={new QueryClient()}><WorkflowPanel /></QueryClientProvider>);
    const tokens = screen.getByLabelText("budget Tokens per run") as HTMLInputElement;
    const alerts = screen.getByLabelText("budget alert at percent") as HTMLInputElement;
    fireEvent.change(tokens, { target: { value: "1000" } });
    expect(useEditor.getState().wf!.settings.budget).toMatchObject({ max_tokens: 1000 });
    act(() => useEditor.getState().dispatch([budget({ max_tokens: null, alert_at: [0.5, 0.9] })])); // as undo or redo would
    expect(tokens.value).toBe(""); // it kept showing 1000
    expect(alerts.value).toBe("50, 90");
    const usd = screen.getByLabelText("budget USD per run") as HTMLInputElement;
    fireEvent.change(usd, { target: { value: "0.0" } }); // on the way to 0.05: not a budget yet, and not thrown away
    expect(usd.value).toBe("0.0");
    fireEvent.change(usd, { target: { value: "0.05" } });
    expect(useEditor.getState().wf!.settings.budget).toMatchObject({ max_cost_usd: 0.05 });
  });
});

describe("Workflow settings: node defaults and trace redaction", () => {
  it("sets the defaults every block gets, and clears them again", () => {
    useEditor.setState({ wf: triage(), workflowId: null, pending: [], notice: null });
    render(<QueryClientProvider client={new QueryClient()}><WorkflowPanel /></QueryClientProvider>);
    const [retries, timeout, cache] = ["Retries (max attempts)", "Timeout (seconds)", "Cache TTL (seconds)"].map(
      (l) => screen.getByLabelText(l) as HTMLInputElement,
    );
    fireEvent.change(retries, { target: { value: "4" } });
    fireEvent.change(timeout, { target: { value: "30" } });
    fireEvent.change(cache, { target: { value: "60" } });
    expect(useEditor.getState().wf!.settings.node_defaults).toMatchObject({
      retry: { max_attempts: 4 }, timeout: { run_timeout: 30 }, cache: { ttl: 60 },
    });
    fireEvent.change(retries, { target: { value: "" } });
    expect(useEditor.getState().wf!.settings.node_defaults?.retry).toBeUndefined();
  });

  it("keeps a list of fields out of traces", () => {
    useEditor.setState({ wf: triage(), workflowId: null, pending: [], notice: null });
    render(<QueryClientProvider client={new QueryClient()}><WorkflowPanel /></QueryClientProvider>);
    const box = screen.getByLabelText("trace redact fields") as HTMLInputElement;
    fireEvent.change(box, { target: { value: "email, card_number ,," } });
    expect(useEditor.getState().wf!.settings.trace_redact).toEqual(["email", "card_number"]);
    act(() => useEditor.getState().dispatch([{ op: "UpdateSettings", patch: { trace_redact: [] } }])); // as undo would
    expect(box.value).toBe("");
  });
});

describe("Number settings", () => {
  const open = () => {
    useEditor.setState({ wf: triage(), workflowId: null, pending: [], notice: null });
    render(<QueryClientProvider client={new QueryClient()}><WorkflowPanel /></QueryClientProvider>);
  };
  const type = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
  const settings = () => useEditor.getState().wf!.settings;

  it("can be emptied to type another recursion limit, and show the saved one again when left empty", () => {
    open();
    const limit = screen.getByLabelText("Recursion limit") as HTMLInputElement;
    type(limit, "");
    expect(limit.value).toBe(""); // it snapped back to 50, so typing 100 gave 50100
    expect(settings().recursion_limit ?? 50).toBe(50);
    type(limit, "100");
    expect(settings().recursion_limit).toBe(100);
    type(limit, "");
    fireEvent.blur(limit);
    expect(limit.value).toBe("100");
    type(limit, "20000");
    expect(screen.getByRole("alert").textContent).toBe("Recursion limit must be a whole number from 1 to 10000. It is still 100.");
    expect(settings().recursion_limit).toBe(100);
  });

  it.each([
    ["Retries (max attempts)", "0", "must be a whole number from 1 to 20"], ["Timeout (seconds)", "0", "must be a number above 0"],
    ["Cache TTL (seconds)", "0", "must be a whole number of 1 or more"], ["budget Tokens per run", "1.5", "must be a whole number of 1 or more"],
    ["budget USD per run", "-5", "must be a number above 0"],
  ])("say why %s cannot be %s instead of sending it", (label, value, why) => {
    open();
    const field = screen.getByLabelText(label);
    const before = JSON.stringify(settings());
    type(field, value);
    fireEvent.blur(field);
    expect(screen.getByRole("alert").textContent).toContain(`${why}. It is still not set.`);
    expect(JSON.stringify(settings())).toBe(before); // the server refused the edit in its own words
    type(field, "3");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(JSON.stringify(settings())).not.toBe(before);
  });
});
