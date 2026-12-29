// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { FieldProps } from "@rjsf/utils";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
const { SecretRefField } = await import("./SecretRefField");

afterEach(() => { cleanup(); apiFetch.mockReset(); });

function field(formData: unknown, onChange = vi.fn()) {
  const props = { fieldPathId: { $id: "root_key", path: ["api_key"] }, formData, onChange, schema: { title: "API key" } } as unknown as FieldProps;
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><SecretRefField {...props} /></MemoryRouter>
    </QueryClientProvider>,
  );
  return onChange;
}

describe("a field that names a secret", () => {
  it("offers the project's secrets once each, and leads to where a missing one is added", async () => {
    apiFetch.mockResolvedValue([{ name: "OPENAI_API_KEY" }, { name: "OPENAI_API_KEY", environment: "prod" }]);
    field({ $secret: "OPNAI_KEY" });
    expect((await screen.findByRole("link")).getAttribute("href")).toBe("/settings/secrets");
    expect(screen.getByText(/No project secret named OPNAI_KEY/)).toBeTruthy();
    expect([...document.querySelectorAll("option")].map((o) => o.value)).toEqual(["OPENAI_API_KEY"]);
  });

  it("does not call a secret missing before the list is there, or when it cannot be read", async () => {
    apiFetch.mockRejectedValue(new Error("no"));
    field({ $secret: "OPENAI_API_KEY" });
    expect(screen.queryByText(/No project secret/)).toBeNull();
    await waitFor(() => expect(apiFetch).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r));
    expect(screen.queryByText(/No project secret/)).toBeNull();
  });

  it("stores a reference, and nothing when emptied", () => {
    apiFetch.mockResolvedValue([]);
    const onChange = field({ $secret: "A" });
    fireEvent.change(screen.getByRole("combobox"), { target: { value: " KEY " } });
    fireEvent.change(screen.getByRole("combobox"), { target: { value: " " } });
    expect(onChange.mock.calls).toEqual([[{ $secret: "KEY" }, ["api_key"]], [undefined, ["api_key"]]]);
  });
});
