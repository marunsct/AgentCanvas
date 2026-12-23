// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import type { ReleaseRequestOut } from "../api/generated";

const posts: { path: string; json: unknown }[] = [];
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method === "POST") {
      posts.push({ path, json: init.json });
      return { request: {}, deployment: { semver: "1.2.0" } };
    }
    return [];
  }),
}));
const prompt = vi.fn(async () => "fine by me");
vi.mock("../ui/dialog", () => ({ promptDialog: (...a: unknown[]) => prompt(...(a as [])), toast: vi.fn() }));

const { ReleaseRequestCard } = await import("./ApprovalSection");
afterEach(() => { cleanup(); posts.length = 0; });

const REQ = {
  id: "rrq_1", workflow_id: "wf_1", workflow_name: "Greeter", project_id: "prj", project_name: "Default",
  version_id: "ver_2", semver: "1.2.0", environment: "prod", action: "promote", from_environment: "staging",
  status: "pending", requested_by: "usr_bo", requested_by_email: "bo@example.com", message: "", override_reason: "x",
  required_approvals: 1, approver_roles: [], allow_self: false, approvals: [], decided_by: null, decided_at: null,
  decision_comment: null, deployment_id: null, expires_at: "2026-12-31T00:00:00Z", created_at: "2026-12-24T00:00:00Z",
  may_approve: true, why_not: null, may_reject: true, may_withdraw: false,
  evidence: {
    taken_at: "2026-12-24T00:00:00Z", version: { id: "ver_2", semver: "1.2.0" }, live: { id: "ver_1", semver: "1.1.0" },
    diff: { previous: "1.1.0", summary: "1 step changed", changed: ["greet"], breaking: ["output 'out' removed"] },
    checklist: [{ name: "validation", ok: true, detail: "no errors" }],
    gate: { name: "evaluation", ok: true, detail: "overridden by usr_bo: hotfix" }, red_team: null,
    override_reason: "hotfix", gate_failures: ["exact: mean 0.0 (needs 0.9)"],
  },
} as unknown as ReleaseRequestOut;

function show(req: ReleaseRequestOut) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter><ReleaseRequestCard req={req} showWorkflow highlighted /></MemoryRouter>
    </QueryClientProvider>,
  );
}

it("shows the evidence and approves with a comment", async () => {
  show(REQ);
  const ev = screen.getByTestId("release-evidence").textContent ?? "";
  expect(ev).toContain("Against v1.1.0, live in prod: 1 step changed");
  expect(ev).toContain("Changed: greet");
  expect(ev).toContain("Breaking contract changes: output 'out' removed");
  expect(ev).toContain("No red-team run yet.");
  expect(screen.getByTestId("release-override").textContent).toContain("hotfix (exact: mean 0.0 (needs 0.9))");
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Approve" })); });
  expect(posts).toEqual([{ path: "/release-requests/rrq_1/approve", json: { comment: "fine by me" } }]);
});

it("says why the requester cannot approve their own release, and lets them withdraw it", async () => {
  show({ ...REQ, may_approve: false, may_reject: false, may_withdraw: true, why_not: "you asked for this release: someone else approves it" });
  expect((screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByTestId("release-why-not").textContent).toContain("someone else approves it");
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Withdraw" })); });
  expect(posts.map((p) => p.path)).toEqual(["/release-requests/rrq_1/withdraw"]);
});
