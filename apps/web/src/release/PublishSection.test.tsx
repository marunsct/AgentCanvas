// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const posts: string[] = [];
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  ApiError: class extends Error {},
  apiFetch: vi.fn(async (path: string, init?: { method?: string }) => {
    if (init?.method === "POST") {
      posts.push(path);
      if (path.endsWith("/publish")) return { request: { semver: "1.1.0", required_approvals: 1, environment: "prod" }, checklist: [{ name: "tests", ok: true, detail: "1/1 test case(s) pass" }] };
      return { callback_secret: "whsec_shown_once" };
    }
    if (path.endsWith("/deployments")) return [{ id: "d1", environment: "prod", semver: "1.0.0", active: true, key_prefix: "ac_x" }];
    if (path === "/org/settings") return { offered_environments: ["prod"] };
    return [];
  }),
}));
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true, useCan: () => true, useCanOrg: () => true, ME: { role: "builder" } }));
vi.mock("./ConnectSection", () => ({ ConnectSection: () => null }));
vi.mock("./DeploymentOAuth", () => ({ DeploymentOAuth: () => null }));
vi.mock("./SystemRecordSection", () => ({ SystemRecordSection: () => null }));
vi.mock("./EnvironmentLadder", () => ({ EnvironmentLadder: () => null }));
vi.mock("./ApprovalSection", async (orig) => ({ ...(await orig<object>()), ApprovalSection: () => null }));
vi.mock("../editor/store", () => ({ useEditor: { getState: () => ({ flush: async () => undefined }) } }));
const answer = vi.fn(async () => true);
vi.mock("../ui/dialog", () => ({ confirmDialog: (...a: unknown[]) => answer(...(a as [])), promptDialog: vi.fn() }));

const { PublishSection } = await import("./PublishSection");
afterEach(cleanup);

it("creates a deployment's callback secret after asking, and shows it once", async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PublishSection wfId="wf_1" />
    </QueryClientProvider>,
  );
  const button = await screen.findByRole("button", { name: "Callback secret" });
  answer.mockResolvedValueOnce(false);
  await act(async () => { fireEvent.click(button); });
  expect(posts).toEqual([]); // the person said no: the secret in use keeps signing
  await act(async () => { fireEvent.click(button); });
  expect(posts).toEqual(["/deployments/d1/callback-secret"]);
  expect((await screen.findByTestId("callback-secret")).textContent).toContain("whsec_shown_once");
});

it("a publish the environment's rule holds for approval says it waits, with its checklist", async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PublishSection wfId="wf_1" />
    </QueryClientProvider>,
  );
  await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Publish to prod" })); });
  expect((await screen.findByTestId("publish-waiting")).textContent).toContain("v1.1.0 waits for 1 approval(s) before it goes live in prod");
  expect(screen.getByTestId("publish-checklist").textContent).toContain("1/1 test case(s) pass");
  expect(screen.queryByTestId("api-key")).toBeNull();
});
