// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string) => {
    if (path === "/models") return [{ id: "anthropic:claude-haiku-5-5", label: "Claude Haiku 5.5", provider: "anthropic" }, { id: "fake:scripted", label: "x", provider: "fake" }];
    if (path.endsWith("/chat-models")) return [{ id: "lmstudio:qwen3", label: "qwen3", provider: "LM Studio (local)", local: true }];
    return [];
  }),
}));

const { ModelPicker } = await import("./ModelPicker");
afterEach(cleanup);

function show(value: string, onChange = vi.fn(), project?: string) {
  render(<QueryClientProvider client={new QueryClient()}><ModelPicker label="model" value={value} onChange={onChange} project={project} /></QueryClientProvider>);
  return onChange;
}

describe("ModelPicker", () => {
  it("offers the models set up here first, then the ones that need a key, then Other…", async () => {
    show("lmstudio:qwen3", vi.fn(), "the project's model");
    await waitFor(() => expect(document.querySelectorAll("optgroup").length).toBe(2)); // both lists in
    expect(screen.getAllByRole("option").length).toBe(4);
    const groups = [...document.querySelectorAll("optgroup")].map((g) => [g.label, [...g.querySelectorAll("option")].map((o) => o.value)]);
    expect(groups).toEqual([["Set up here", ["lmstudio:qwen3"]], ["Needs a key or a server first", ["anthropic:claude-haiku-5-5"]]]);
    expect(screen.getByLabelText("model")).toHaveProperty("value", "lmstudio:qwen3");
    expect(screen.queryByLabelText("model (typed)")).toBeNull();
  });

  it("a model in no list is typed under Other…", async () => {
    const onChange = show("vllm:my-own");
    expect(await screen.findByLabelText("model (typed)")).toHaveProperty("value", "vllm:my-own");
    fireEvent.change(screen.getByLabelText("model (typed)"), { target: { value: "vllm:other" } });
    expect(onChange).toHaveBeenCalledWith("vllm:other");
  });

  it("keeps the typed box open when the text becomes a listed model's id", async () => {
    function Typed() {
      const [v, setV] = useState("lmstudio:qwen");
      return <ModelPicker label="model" value={v} onChange={setV} />;
    }
    render(<QueryClientProvider client={new QueryClient()}><Typed /></QueryClientProvider>);
    const box = await screen.findByLabelText("model (typed)");
    fireEvent.change(box, { target: { value: "lmstudio:qwen3" } }); // now the id of a model set up here
    expect(screen.getByLabelText("model (typed)")).toHaveProperty("value", "lmstudio:qwen3");
  });

  it("does not open the typed box while the lists load", () => {
    show("lmstudio:qwen3");
    expect(screen.queryByLabelText("model (typed)")).toBeNull(); // before either list answers
    expect(screen.getByLabelText("model")).toHaveProperty("value", "lmstudio:qwen3");
  });
});
