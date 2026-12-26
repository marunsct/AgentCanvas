// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const builder = vi.hoisted(() => ({ is: true }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: vi.fn(async () => ({ enabled: true, source: "workflow", token_cap: 400000 })) }));
vi.mock("../api/queries", () => ({ PROJECT_ID: "prj_default", useModels: () => ({}), useSecretNames: () => ({}) }));
vi.mock("../api/session", () => ({ useCan: () => builder.is }));

const { CopilotSettings } = await import("./CopilotSettings");
afterEach(() => { cleanup(); builder.is = true; });

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><CopilotSettings /></QueryClientProvider>);

describe("Settings › Copilot", () => {
  it("is read-only below builder, and says who can change it", async () => {
    show();
    expect((await screen.findByLabelText(/Turn on the Copilot/)).matches(":disabled")).toBe(false);
    expect(screen.getByRole("button", { name: "Save Copilot settings" })).toBeTruthy();
    cleanup();
    builder.is = false;
    show();
    expect(await screen.findByText(/a builder or admin can change them/)).toBeTruthy();
    for (const field of [screen.getByLabelText(/Turn on the Copilot/), screen.getByLabelText(/Project notes/), screen.getByLabelText(/Token limit/)]) {
      expect(field.matches(":disabled")).toBe(true);
    }
    expect(screen.queryByRole("button", { name: "Save Copilot settings" })).toBeNull();
  });
});
