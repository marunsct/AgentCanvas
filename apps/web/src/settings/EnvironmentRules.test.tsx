// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const puts: { path: string; json: unknown }[] = [];
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method === "PUT") {
      puts.push({ path, json: init.json });
      return {};
    }
    return [{ environment: "prod", required_approvals: 0, approver_roles: [], allow_self: false, must_come_from: null, direct_publish: true, request_ttl_hours: 168, configured: true }];
  }),
}));
vi.mock("../ui/dialog", () => ({ toast: vi.fn() }));

const { apiFetch } = await import("../api/client");
const { EnvironmentRules } = await import("./EnvironmentRules");
afterEach(cleanup);

it("an admin asks for an approval by builders and promotion from staging", async () => {
  render(<QueryClientProvider client={new QueryClient()}><EnvironmentRules envs={["dev", "staging", "prod"]} admin /></QueryClientProvider>);
  const n = await screen.findByLabelText("prod approvals needed");
  fireEvent.change(n, { target: { value: "1" } });
  fireEvent.click(screen.getByLabelText("prod builders approve"));
  fireEvent.change(screen.getByLabelText("prod versions come from"), { target: { value: "staging" } });
  expect(screen.queryByLabelText("prod direct publish")).toBeNull(); // from staging: never the draft
  await act(async () => { fireEvent.click(screen.getAllByRole("button", { name: "Save rule" })[2]); });
  expect(puts).toEqual([{ path: "/org/environments/prod/rule", json: {
    required_approvals: 1, approver_roles: ["builder"], allow_self: false, must_come_from: "staging", direct_publish: false, request_ttl_hours: 168,
  } }]);
});

it("everyone else reads the rules", async () => {
  render(<QueryClientProvider client={new QueryClient()}><EnvironmentRules envs={["prod"]} admin={false} /></QueryClientProvider>);
  expect((await screen.findByLabelText("prod approvals needed") as HTMLInputElement).disabled).toBe(true);
  expect(screen.queryByRole("button", { name: "Save rule" })).toBeNull();
});

it("a rule that names an environment that is gone does not read as anywhere", async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce([{ environment: "prod", required_approvals: 0, approver_roles: [], allow_self: false, must_come_from: "dev", direct_publish: false, request_ttl_hours: 168, configured: true }]);
  render(<QueryClientProvider client={new QueryClient()}><EnvironmentRules envs={["staging", "prod"]} admin /></QueryClientProvider>);
  const from = await screen.findByLabelText("prod versions come from") as HTMLSelectElement;
  await vi.waitFor(() => expect(from.selectedOptions[0].textContent).toBe("dev (no longer an environment)"));
});
