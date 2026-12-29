// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EvaluatorOut } from "../api/generated";

type Init = { method?: string; json?: Record<string, unknown> };
const apiFetch = vi.hoisted(() => vi.fn<(path: string, init?: Init) => Promise<unknown>>());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
const { EvaluatorForm } = await import("./EvaluatorForm");

const kinds = [
  { kind: "exact", label: "Exact match", description: "Equal or not", default_threshold: 1, config_schema: { type: "object", properties: { channel: { type: "string", title: "Channel" } } } },
  { kind: "composite", label: "Combined", description: "Several", default_threshold: 0.5, config_schema: { type: "object", properties: { evaluators: { type: "array", items: { type: "string" }, title: "Evaluators" } } } },
];
const evaluator = (id: string, name: string, kind = "exact", over: object = {}) => ({ id, name, kind, config: {}, threshold: null, ...over }) as unknown as EvaluatorOut;
const onDone = vi.fn();
beforeEach(() => apiFetch.mockImplementation(async (path, init) => (init?.method ? {} : path === "/evaluator-kinds" ? kinds : [])));
afterEach(() => { cleanup(); apiFetch.mockReset(); onDone.mockReset(); });
const show = (props: Partial<Parameters<typeof EvaluatorForm>[0]> = {}) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><EvaluatorForm wfId="wf_1" onDone={onDone} {...props} /></QueryClientProvider>);
const fill = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const submit = () => act(async () => { fireEvent.submit(screen.getByRole("form")); });
const sent = () => apiFetch.mock.calls.filter(([, i]) => i?.method).map(([p, i]) => [i!.method, p, i!.json]);

describe("the evaluator form", () => {
  it("adds one of the kind picked, once, forgetting the settings of the kind picked before", async () => {
    show();
    fireEvent.change(await screen.findByLabelText("Channel"), { target: { value: "out" } });
    fill("evaluator name", "both");
    fill("evaluator kind", "composite");
    fill("threshold", "0.8");
    act(() => { fireEvent.submit(screen.getByRole("form")); fireEvent.submit(screen.getByRole("form")); });
    await act(async () => undefined);
    expect(sent()).toHaveLength(1);
    expect(sent()[0].slice(0, 2)).toEqual(["POST", "/workflows/wf_1/evaluators"]);
    expect(sent()[0][2]).toMatchObject({ name: "both", kind: "composite", threshold: 0.8 });
    expect((sent()[0][2] as { config: object }).config).not.toHaveProperty("channel");
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("refuses a threshold that is not between 0 and 1 before it is sent", async () => {
    show();
    await screen.findByLabelText("Channel");
    fill("evaluator name", "x");
    fill("threshold", "80");
    await submit();
    expect((await screen.findByRole("alert")).textContent).toMatch(/0.*1/);
    expect(sent()).toEqual([]);
    expect(onDone).not.toHaveBeenCalled();
  });

  it("edits one without changing its kind, and combines neither itself nor another combination", async () => {
    show({ editing: evaluator("ev_1", "both", "composite", { threshold: 0, config: { evaluators: ["exact"] } }),
      others: [evaluator("ev_1", "both", "composite"), evaluator("ev_2", "exact"), evaluator("ev_3", "pair", "pairwise"), evaluator("ev_4", "nested", "composite")] });
    await screen.findByLabelText("exact");
    expect(["pair", "nested"].map((n) => screen.queryByLabelText(n))).toEqual([null, null]);
    expect((screen.getByLabelText("evaluator kind") as HTMLSelectElement).disabled).toBe(true);
    expect((screen.getByLabelText("threshold") as HTMLInputElement).value).toBe("0"); // 0 is a threshold, not none
    await submit();
    expect(sent()).toEqual([["PATCH", "/evaluators/ev_1", { config: { evaluators: ["exact"] }, threshold: 0, name: "both" }]]);
  });
});
