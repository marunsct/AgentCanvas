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
    if (path.includes("/model-health")) return { model: "anthropic:claude-haiku-5-5", status: "no_key", detail: "ANTHROPIC_API_KEY is not set", local: false };
    return [];
  }),
}));

const { ModelWidget } = await import("./widgets");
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
