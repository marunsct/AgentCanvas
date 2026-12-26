// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const puts: string[] = [];
let confirmed = false;
vi.mock("../api/session", () => ({ can: () => true }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn(), confirmDialog: vi.fn(async () => confirmed) }));
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string }) => {
    if (init?.method === "PUT") { puts.push(path); return { done: true, default_model: null, key_set: false }; }
    if (path === "/model-providers") return [{ id: "anthropic", label: "Anthropic", key_env: "ANTHROPIC_API_KEY", installed: true, local: false, example: "anthropic:claude-haiku-5-5" },
      { id: "llamacpp", label: "llama.cpp server", installed: true, local: true, optional_key_env: "LLAMACPP_API_KEY", example: "llamacpp:<model>" }];
    if (path === "/models") return [{ id: "anthropic:claude-haiku-5-5", provider: "anthropic", label: "Claude Haiku" }];
    if (path.endsWith("/setup")) return { done: false, default_model: null, key_set: false };
    if (path.includes("/model-health")) return { model: null, status: "not_set", detail: "", local: false };
    return [];
  }),
}));

const { SetupPage } = await import("./SetupPage");
afterEach(() => { cleanup(); puts.length = 0; });

describe("Settings › Models", () => {
  it("asks before saving a hosted model with no key typed and none saved", async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><SetupPage /></MemoryRouter></QueryClientProvider>);
    const save = await screen.findByRole("button", { name: "Save" });
    fireEvent.change(screen.getByLabelText("model"), { target: { value: "claude-haiku-5-5" } });
    await act(async () => { fireEvent.click(save); });
    expect(puts).toEqual([]); // declined: nothing saved
    confirmed = true;
    await act(async () => { fireEvent.click(save); });
    await waitFor(() => expect(puts).toHaveLength(1));
  });

  it("asks for a local server's address before its model, which is found there", async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><SetupPage /></MemoryRouter></QueryClientProvider>);
    fireEvent.change(await screen.findByLabelText("provider"), { target: { value: "llamacpp" } });
    const [url, model] = [screen.getByLabelText("base URL"), screen.getByLabelText("model") as HTMLInputElement];
    expect(url.compareDocumentPosition(model) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(model.placeholder).not.toContain("<");
  });
});
