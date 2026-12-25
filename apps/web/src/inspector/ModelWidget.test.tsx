// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import type { WidgetProps } from "@rjsf/utils";
import { afterEach, describe, expect, it, vi } from "vitest";

const posts: { path: string; json: unknown }[] = [];
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method === "POST") { posts.push({ path, json: init.json }); return { ok: false, error: "MissingKey: model 'anthropic:claude-haiku-5-5' needs ANTHROPIC_API_KEY" }; }
    if (path.endsWith("/setup")) return { done: true, default_model: { model: "ollama:qwen3", base_url: "http://gpu:11434" } };
    if (path.endsWith("/model-health")) return { model: "ollama:qwen3", status: "unreachable", detail: "http://gpu:11434 does not answer", local: true };
    if (path.includes("/model-health")) return { model: "anthropic:claude-haiku-5-5", status: "no_key", detail: "ANTHROPIC_API_KEY is not set", local: false };
    return [];
  }),
}));

const { ModelWidget } = await import("./widgets");
const { useEditor } = await import("../editor/store");
afterEach(() => { cleanup(); posts.length = 0; });

describe("the model block's model", () => {
  it("says whether the model answers here, and tests its connection", async () => {
    const props = { id: "cfg_r_model", value: "anthropic:claude-haiku-5-5", onChange: vi.fn() } as unknown as WidgetProps;
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><ModelWidget {...props} /></MemoryRouter></QueryClientProvider>);
    expect((await screen.findByTestId("model-status")).dataset.status).toBe("no_key");
    fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
    expect((await screen.findByTestId("model-test")).textContent).toContain("needs ANTHROPIC_API_KEY");
    expect(posts[0].json).toEqual({ model: "anthropic:claude-haiku-5-5", base_url: null, api_key: null });
  });
});

describe("following the project's model", () => {
  it("a block that follows it shows so; choosing a model of its own stops following", async () => {
    const dispatch = vi.fn();
    const config = { model: "ollama:qwen3", use_project_model: true };
    useEditor.setState({ wf: { id: "wf", name: "w", nodes: [], edges: [], resources: [{ id: "r_m", type: "model.chat", name: "m", config }], state: { channels: [] } } as never, selected: "r_m", drill: [], dispatch });
    const props = { id: "cfg_r_m_model", value: "ollama:qwen3", onChange: vi.fn() } as unknown as WidgetProps;
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><ModelWidget {...props} /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByTestId("model-follows")).toBeTruthy();
    const select = screen.getByLabelText("model") as HTMLSelectElement;
    await screen.findByText("The project's model (ollama:qwen3)");
    expect(select.value).toBe("");
    expect((await screen.findByTestId("model-status")).dataset.status).toBe("unreachable"); // the project's model, not the copy
    fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
    await screen.findByTestId("model-test");
    expect(posts[0].json).toEqual({ model: "ollama:qwen3", base_url: "http://gpu:11434", api_key: null });
    fireEvent.change(select, { target: { value: "__other" } });
    fireEvent.change(screen.getByLabelText("model (typed)"), { target: { value: "vllm:mine" } });
    expect(dispatch).toHaveBeenLastCalledWith([{ op: "UpdateResource", id: "r_m", patch: { config: { model: "vllm:mine", use_project_model: null } } }]);
  });
});
