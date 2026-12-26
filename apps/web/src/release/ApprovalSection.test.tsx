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
const notice = vi.fn();
vi.mock("../ui/dialog", () => ({ noticeDialog: (...a: unknown[]) => notice(...a), promptDialog: (...a: unknown[]) => prompt(...(a as [])), toast: vi.fn() }));

const { CheckList, ReleaseRequestCard } = await import("./ApprovalSection");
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
  return render(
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

it("shows the approvers which workspace files change", async () => {
  const code = { added: 0, changed: 1, removed: 0, files: [{ path: "tools/crm.py", change: "changed" }] };
  show({ ...REQ, evidence: { ...REQ.evidence, diff: { ...REQ.evidence.diff, code } } } as ReleaseRequestOut);
  expect(screen.getByTestId("release-evidence").textContent).toContain("Workspace files0 added, 1 changed, 0 removed.");
  expect(screen.getByText("tools/crm.py")).toBeTruthy();
});

it("says why the requester cannot approve their own release, and lets them withdraw it", async () => {
  show({ ...REQ, may_approve: false, may_reject: false, may_withdraw: true, why_not: "you asked for this release: someone else approves it" });
  expect((screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByTestId("release-why-not").textContent).toContain("someone else approves it");
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Withdraw" })); });
  expect(posts.map((p) => p.path)).toEqual(["/release-requests/rrq_1/withdraw"]);
});

it("a staged rollout's request says what approving it starts, not that the version goes live", async () => {
  const { toast } = await import("../ui/dialog");
  const rollout = {
    ...REQ, action: "rollout", from_environment: null, override_reason: null,
    evidence: { ...REQ.evidence, override_reason: null },
    rollout: { id: "rol_1", mode: "canary", steps: [5, 25, 100], percent: 5, status: "pending",
      rules: { min_runs: 20, max_error_rate_increase: 0.05, max_guard_block_rate_increase: null, max_score_drop: null,
        abort_on_eval_alert: true, advance_after_minutes: null } },
  } as unknown as ReleaseRequestOut;
  const { apiFetch } = await import("../api/client");
  vi.mocked(apiFetch).mockImplementationOnce(async (path: string, init?: { json?: unknown }) => {
    posts.push({ path, json: init?.json });
    return { request: { ...rollout, status: "approved" }, deployment: null };
  });
  show(rollout);
  expect(screen.getByText("staged rollout: canary")).toBeTruthy();
  const said = screen.getByTestId("release-rollout").textContent ?? "";
  expect(said).toContain("Approving starts a canary rollout: 5 % of new conversations get v1.2.0 first, then 25, 100 %");
  expect(said).toContain("v1.1.0 keeps serving the rest");
  expect(said).toContain("after 20 finished runs, when its error rate is 5 % above live's, or its own scores break an online evaluator's alert rules");
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Approve" })); });
  expect(prompt).toHaveBeenLastCalledWith(expect.objectContaining({ body: expect.stringContaining("the staged rollout starts at once") }));
  expect(toast).toHaveBeenLastCalledWith("Approved: the rollout of v1.2.0 to prod has started");
});

it("a checklist never shows a breaking change as a plain pass", () => {
  render(<CheckList testId="checks" checks={[
    { name: "tests", ok: true, detail: "1/1 test case(s) pass", items: [] },
    { name: "contract", ok: true, detail: "1 breaking change(s) vs v1.0.0", items: ["output field 'out' was removed"] },
  ]} />);
  const [tests, contract] = [...screen.getByTestId("checks").children].map((li) => li.textContent ?? "");
  expect(tests).toContain("✅ tests");
  expect(contract).toContain("⚠️ contract");
});

it("shows the approver the key the release made: nobody else gets to see it", async () => {
  const { apiFetch } = await import("../api/client");
  vi.mocked(apiFetch).mockResolvedValueOnce({ request: { status: "approved" }, deployment: { semver: "1.2.0" }, api_key: "ac_live_first" });
  show(REQ);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Approve" })); });
  const [asked] = notice.mock.lastCall as [{ title: string; body: React.ReactNode }];
  expect(asked.title).toBe("The API key of prod");
  expect(render(<>{asked.body}</>).getByTestId("release-key").textContent).toContain("ac_live_first");
});

it("says when a request expires, a week ahead", () => {
  const { container } = show({ ...REQ, created_at: new Date().toISOString(), expires_at: "2099-03-05T12:00:00Z" });
  const said = container.querySelector("header")!.textContent ?? "";
  expect(said).toMatch(/expires .*2099/);
});
