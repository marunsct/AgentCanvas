// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import type { WidgetProps } from "@rjsf/utils";
import type { FunctionComponent } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { triage } from "../test/fixtures";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));

const { ChannelWidget, KnowledgeBaseWidget, ModelWidget, WaitDurationWidget, WaitTimeWidget, providerHint } = await import("./widgets");
const { useEditor } = await import("../editor/store");

let bases: { name: string; documents: number }[] = [];
const onChange = vi.fn();
const field = (Widget: FunctionComponent<WidgetProps>, value: unknown, more: object = {}) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>
    <Widget {...({ id: "f", value, onChange, ...more } as unknown as WidgetProps)} />
  </MemoryRouter></QueryClientProvider>,
);
const box = () => document.getElementById("f") as HTMLSelectElement & HTMLInputElement;

beforeEach(() => {
  onChange.mockReset();
  bases = [{ name: "faq", documents: 3 }];
  apiFetch.mockImplementation(async (path: string) => (path.endsWith("/knowledge") ? bases : path.endsWith("/setup") ? { default_model: { model: "ollama:qwen3" } } : []));
  useEditor.setState({ wf: triage(), selected: null, drill: [] });
});
afterEach(cleanup);

describe("a setting that names something", () => {
  it("keeps the name of a data field that is gone in sight, marked, and is empty once nothing is chosen", () => {
    field(ChannelWidget, "gone");
    expect([box().value, box().className]).toEqual(["gone", "invalid"]);
    expect(screen.getByRole("option", { name: "gone (not declared)" })).toBeTruthy();
    fireEvent.change(box(), { target: { value: "" } });
    expect(onChange).toHaveBeenCalledWith(undefined); // not "", which is a name no field has
    cleanup();
    field(ChannelWidget, triage().state.channels[0].name);
    expect(box().className).toBe("");
  });

  it("offers a yes/no field for a person's decision, which a new workflow has none of", () => {
    const wf = triage();
    const ask = { id: "n_ask", type: "core.approval", name: "ask", config: { show: "ticket", output: "" } };
    const wide = { ...wf, nodes: [...wf.nodes, ask], state: { ...wf.state, channels: [{ name: "answer", type: { type: "string" } }] } };
    const dispatch = vi.fn();
    useEditor.setState({ wf: wide as never, dispatch });
    const at = { name: "output", registry: { formContext: { elementId: "n_ask" } } };
    field(ChannelWidget, "answer", at);
    expect(screen.getByRole("status").textContent).toContain("“answer” is not a yes/no field");
    fireEvent.click(screen.getByRole("button", { name: "+ New yes/no field" }));
    expect(dispatch.mock.calls[0][0]).toEqual([{ op: "SetChannels", channels: [
      wide.state.channels[0], { name: "approved", type: { type: "boolean" }, io: "out" },
    ] }]);
    expect(onChange).toHaveBeenCalledWith("approved");
    cleanup();
    field(ChannelWidget, "answer", { ...at, name: "show" }); // what the person reads may be any field
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("does not call a knowledge base missing before the list is read", async () => {
    let answer!: (v: unknown) => void;
    apiFetch.mockImplementation(() => new Promise((r) => { answer = r; }));
    field(KnowledgeBaseWidget, "manuals");
    expect(box().className).toBe("");
    await act(async () => answer(bases));
    expect(await screen.findByRole("option", { name: "manuals (not in this project)" })).toBeTruthy();
    expect(box().className).toBe("invalid");
  });

  it("says where to make the first knowledge base", async () => {
    bases = [];
    field(KnowledgeBaseWidget, undefined);
    expect((await screen.findByRole("link", { name: "Knowledge" })).getAttribute("href")).toBe("/knowledge");
  });
});

describe("a Wait step's settings", () => {
  it("say what they mean, and are taken out when emptied", () => {
    field(WaitDurationWidget, "2h");
    expect(screen.getByTestId("f-said").textContent).toBe("waits 2 hours");
    fireEvent.change(box(), { target: { value: "" } });
    expect(onChange).toHaveBeenCalledWith(undefined);
    cleanup();
    field(WaitTimeWidget, "2999-01-01T09:00", { formContext: { timezone: "Europe/Berlin" } });
    expect(screen.getByTestId("f-said").textContent).toBe("in Europe/Berlin");
    const calendar = screen.getByLabelText<HTMLInputElement>("pick a date and time");
    expect(calendar.value).toBe("2999-01-01T09:00");
    fireEvent.change(calendar, { target: { value: "2999-02-01T10:30" } });
    expect(onChange).toHaveBeenLastCalledWith("2999-02-01T10:30");
    cleanup();
    field(WaitTimeWidget, "{{ state.at }}");
    expect(screen.getByLabelText<HTMLInputElement>("pick a date and time").value).toBe(""); // a template is no date
  });
});

describe("the project's model in every model block", () => {
  const answers = (use: () => unknown) => apiFetch.mockImplementation(async (path: string) =>
    (path.endsWith("/use-project-model") ? use() : path.endsWith("/setup") ? { default_model: { model: "ollama:qwen3" } } : []));

  it("is set on top of the saved edits, and the editor shows the result", async () => {
    const order: string[] = [];
    useEditor.setState({ workflowId: "wf_1", version: 4, selected: "r_fast",
      flush: async () => { order.push("saved"); useEditor.setState({ version: 5 }); }, load: async () => { order.push("loaded"); } });
    answers(() => { order.push("set"); return { blocks: 2 }; });
    field(ModelWidget, "openai:x");
    fireEvent.click(await screen.findByTestId("use-project-model-everywhere"));
    await vi.waitFor(() => expect(order).toEqual(["saved", "set", "loaded"]));
    expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/use-project-model", { method: "POST", version: 5 });
  });

  it("says why it was refused", async () => {
    useEditor.setState({ workflowId: "wf_1", selected: "r_fast", flush: async () => undefined });
    answers(() => { throw new Error("someone else changed it"); });
    field(ModelWidget, "openai:x");
    fireEvent.click(await screen.findByTestId("use-project-model-everywhere"));
    expect(await screen.findByText("someone else changed it")).toBeTruthy();
  });
});

it("a provider's line says what is missing before its models can answer", () => {
  const p = { id: "x", label: "X", module: "m", package: "langchain-x", installed: false, key_env: "X_KEY", base_url_required: true };
  expect(providerHint(p)).toBe("X · not installed on this server (install langchain-x) · key: the project secret or server variable X_KEY · set the Base URL below");
  expect(providerHint({ id: "o", label: "Local", module: "m", package: "p", installed: true, local: true, base_url: "http://localhost:11434" })).toBe("Local · runs on your machine, default http://localhost:11434");
});
