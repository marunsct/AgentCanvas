// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { WF } from "../ir/model";

vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string) => {
    if (path.endsWith("/setup")) return { done: true, default_model: { model: "ollama:qwen3" } };
    if (path.endsWith("/model-health")) return { model: "ollama:qwen3", status: "unreachable", detail: "http://localhost:11434 does not answer" };
    if (path.includes("/model-health?model=")) return { model: "openai:gpt-5.2", status: "ready", detail: "OPENAI_API_KEY is set" };
    return [];
  }),
}));

const { RunModels, runModels } = await import("./RunModels");
afterEach(cleanup);

const wf = (resources: { config: Record<string, unknown> }[]) =>
  ({ id: "wf", name: "w", nodes: [], edges: [], state: { channels: [] },
    resources: resources.map((r, i) => ({ id: `r${i}`, type: "model.chat", name: `m${i}`, ...r })) }) as unknown as WF;

describe("the models a run uses", () => {
  it("are the project's model for blocks that follow it, then each model of its own, once each", () => {
    const w = wf([
      { config: { model: "openai:gpt-5.2" } },
      { config: { model: "anthropic:claude-haiku-5-5", use_project_model: true } }, // a stale copy
      { config: { model: "openai:gpt-5.2" } },
      { config: {} },
    ]);
    expect(runModels(w, "ollama:qwen3")).toEqual([{ model: "ollama:qwen3", project: true }, { model: "openai:gpt-5.2", project: false }]);
    // no project model: the block's own copy is what runs
    expect(runModels(w, null).map((m) => m.model)).toEqual(["openai:gpt-5.2", "anthropic:claude-haiku-5-5"]);
  });

  it("say before a run whether each answers", async () => {
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
      <RunModels wf={wf([{ config: { model: "x:y", use_project_model: true } }, { config: { model: "openai:gpt-5.2" } }])} />
    </MemoryRouter></QueryClientProvider>);
    await screen.findByText("ollama:qwen3"); // once the project's model is known
    await waitFor(() => expect(screen.getAllByTestId("model-status")).toHaveLength(2));
    const [project, own] = screen.getAllByTestId("run-model");
    expect(project.textContent).toContain("ollama:qwen3");
    expect(project.querySelector<HTMLElement>("[data-testid=model-status]")?.dataset.status).toBe("unreachable");
    expect(own.querySelector<HTMLElement>("[data-testid=model-status]")?.dataset.status).toBe("ready");
  });
});
