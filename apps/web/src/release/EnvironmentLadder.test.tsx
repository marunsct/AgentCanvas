// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { DeploymentOut } from "../api/generated";

const posts: { path: string; json: unknown }[] = [];
let answer: unknown = { deployment: { semver: "1.0.0" } };
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method === "POST") {
      posts.push({ path, json: init.json });
      return answer;
    }
    if (path === "/org/environment-rules") return [{ environment: "prod", required_approvals: 1, approver_roles: [], allow_self: false, must_come_from: "staging", direct_publish: false, configured: true }];
    if (path.includes("/diff/")) return { summary: "", code: { added: 0, changed: 1, removed: 0, files: [{ path: "tools/crm.py", change: "changed" }] } };
    if (path.endsWith("/releases")) return [
      { id: "rel_2", version_id: "ver_2", semver: "1.1.0", action: "publish", current: true, approved_by_emails: [], created_at: "2026-12-24T00:00:00Z" },
      { id: "rel_1", version_id: "ver_1", semver: "1.0.0", action: "publish", current: false, runs_live_code: true, approved_by_emails: [], created_at: "2026-12-23T00:00:00Z" },
    ];
    return [];
  }),
}));
vi.mock("../api/session", () => ({ can: () => true }));
const toast = vi.fn();
vi.mock("../ui/dialog", () => ({ confirmDialog: vi.fn(async () => true), toast: (m: string) => toast(m) }));

const { EnvironmentLadder } = await import("./EnvironmentLadder");
afterEach(() => { cleanup(); posts.length = 0; toast.mockReset(); });

const STAGING = { id: "dep_s", environment: "staging", version_id: "ver_2", semver: "1.1.0", active: true } as DeploymentOut;

function show(deployments = [STAGING]) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <EnvironmentLadder wfId="wf_1" environments={["dev", "staging", "prod"]} deployments={deployments} />
    </QueryClientProvider>,
  );
}

it("shows each environment's version and rule, and promotes what staging serves to prod", async () => {
  show();
  expect(screen.getByTestId("ladder-dev").textContent).toContain("nothing live");
  expect(screen.getByTestId("ladder-staging").textContent).toContain("v1.1.0");
  expect(await screen.findByText("needs 1 approval (admin, not the requester)")).toBeTruthy();
  expect(screen.getByText("only from staging")).toBeTruthy();
  answer = { request: { semver: "1.1.0" }, checklist: [] };  // prod asks for approval: it waits
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Promote to prod" })); });
  expect(posts).toEqual([{ path: "/workflows/wf_1/promote", json: { from_environment: "staging", to_environment: "prod" } }]);
  expect(toast).toHaveBeenCalledWith("Waiting for approval: v1.1.0 to prod");
});

it("rolls back to the release before, or to one picked from the history", async () => {
  show();
  answer = { deployment: { semver: "1.0.0" } };
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Roll back" })); });
  expect(posts).toEqual([{ path: "/deployments/dep_s/rollback", json: {} }]);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "History" })); });
  await act(async () => { fireEvent.click(await screen.findByRole("button", { name: "Roll back to this" })); });
  expect(posts[1]).toEqual({ path: "/deployments/dep_s/rollback", json: { version: "ver_1" } });
});

it("names the workspace files a promotion changes, and marks versions whose code is not pinned", async () => {
  const { confirmDialog } = await import("../ui/dialog");
  show([STAGING, { ...STAGING, id: "dep_p", environment: "prod", version_id: "ver_1", semver: "1.0.0", runs_live_code: true }]);
  expect(screen.getByTestId("unpinned-prod").textContent).toContain("Publish the workflow again to pin it");
  expect(screen.queryByTestId("unpinned-staging")).toBeNull();
  answer = { deployment: { semver: "1.1.0" } };
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Promote to prod" })); });
  expect(vi.mocked(confirmDialog)).toHaveBeenLastCalledWith(expect.objectContaining({ body: expect.stringContaining("1 workspace file changes: tools/crm.py.") }));
  await act(async () => { fireEvent.click(screen.getAllByRole("button", { name: "History" })[0]); });
  expect(await screen.findByText("code not pinned")).toBeTruthy();
  cleanup(); // one sentence, whatever is not pinned
  show([{ ...STAGING, id: "dep_p", environment: "prod", runs_live_code: true, follows_project_model: true }, { ...STAGING, follows_project_model: true }]);
  expect(screen.getByTestId("unpinned-prod").textContent).toContain("code and the project's model as they are now");
  expect(screen.getByTestId("unpinned-staging").textContent).toContain("follows the project's model as it is now");
});
