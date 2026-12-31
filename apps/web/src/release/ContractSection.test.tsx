// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: vi.fn(async () => { throw new Error("the server is away"); }) }));
const { ContractSection } = await import("./ContractSection");
afterEach(cleanup);

it("says that the contract could not be read: the section was missing without a word", async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ContractSection wfId="wf_1" against={null} /></QueryClientProvider>);
  expect((await screen.findByRole("alert")).textContent).toContain("the server is away");
});
