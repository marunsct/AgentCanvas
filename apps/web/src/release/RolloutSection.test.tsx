// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DeploymentOut, RolloutOut } from "../api/generated";

class ApiError extends Error {
  constructor(public status: number, public problem: Record<string, unknown>) { super(String(problem.detail ?? status)); }
}
const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError, apiFetch }));
vi.mock("../api/session", () => ({ can: () => true }));
const confirm = vi.hoisted(() => vi.fn(async () => true));
const prompt = vi.hoisted(() => vi.fn(async () => "worse answers"));
vi.mock("../ui/dialog", () => ({ confirmDialog: confirm, promptDialog: prompt, toast: vi.fn() }));

const { RolloutSection } = await import("./RolloutSection");
const { parseSteps, rulesOf, DEFAULT_RULES, describe: say, pct, planText, rulesText } = await import("./rollout");

afterEach(() => { cleanup(); apiFetch.mockReset(); confirm.mockClear(); prompt.mockClear(); breaking = []; });

const DEP = { id: "dep_1", environment: "prod", semver: "1.0.0", version_id: "ver_1", active: true } as DeploymentOut;
const VERSIONS = [
  { id: "ver_2", semver: "1.1.0", message: "shorter answers" },
  { id: "ver_1", semver: "1.0.0", message: "" },
];
const arm = (runs: number, errors: number, score: number | null) => ({
  runs, errors, error_rate: runs ? errors / runs : null, guard_blocked: 0, guard_block_rate: runs ? 0 : null,
  scored: score === null ? 0 : 12, mean_score: score,
});
const ACTIVE = {
  id: "rol_1", deployment_id: "dep_1", environment: "prod", candidate_version_id: "ver_2", candidate_semver: "1.1.0",
  live_version_id: "ver_1", live_semver: "1.0.0", mode: "canary", status: "active", percent: 25, steps: [5, 25, 50, 100],
  step: 1, rules: { min_runs: 20, max_error_rate_increase: 0.05, max_guard_block_rate_increase: 0.05, max_score_drop: 0.1,
    abort_on_eval_alert: true, advance_after_minutes: null, min_scores: 10 },
  reason: null, release_request_id: null, message: "", started_by: "usr_a", started_at: new Date().toISOString(),
  step_started_at: null, ended_by: null, ended_at: null, created_at: new Date().toISOString(),
  comparison: { live: arm(200, 4, 0.82), candidate: arm(40, 1, 0.85), breach: null, judged: true, waiting_for: null, at: new Date().toISOString() },
} as unknown as RolloutOut;
const ENDED = { ...ACTIVE, id: "rol_0", status: "rolled_back", reason: "its error rate was 12 points above live's", comparison: null,
  ended_at: new Date().toISOString() } as unknown as RolloutOut;

let breaking: { severity: string; message: string }[] = [];
/** The API as the panel sees it: `rollout` is the latest (null: none), `history` the list. */
function api(rollout: RolloutOut | null, history: RolloutOut[] = [], post?: (path: string, json: unknown) => unknown) {
  apiFetch.mockImplementation(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method === "POST") return post ? post(path, init.json) : rollout;
    if (path === "/deployments/dep_1/rollout") {
      if (!rollout) throw new ApiError(404, { detail: "this deployment has had no rollout" });
      return rollout;
    }
    if (path.startsWith("/deployments/dep_1/rollouts")) return { items: rollout ? [rollout, ...history] : history, next_cursor: null };
    if (path === "/workflows/wf_1/versions") return VERSIONS;
    if (path === "/workflows/wf_1/versions/ver_1/contract-diff/ver_2") return breaking;
    throw new Error(`unexpected ${path}`);
  });
}

function show() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><RolloutSection deployment={DEP} wfId="wf_1" /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Publish › Staged rollout", () => {
  it("reads steps and rules as the API takes them", () => {
    expect(parseSteps("5, 25 50%,100")).toEqual([5, 25, 50, 100]);
    expect(parseSteps("25, 5")).toMatch(/rise/);
    expect(parseSteps("0, 101")).toMatch(/1 to 100/);
    expect(parseSteps(" ")).toMatch(/at least one/);
    expect(rulesOf(DEFAULT_RULES)).toEqual({ min_runs: 20, max_error_rate_increase: 0.05, max_guard_block_rate_increase: 0.05,
      max_score_drop: 0.1, max_cost_increase: null, max_latency_increase: null, abort_on_eval_alert: true, advance_after_minutes: null });
    const asked = rulesOf({ ...DEFAULT_RULES, cost_more: "50", time_more: "100" });
    expect(asked).toMatchObject({ max_cost_increase: 0.5, max_latency_increase: 1 });
    expect(rulesText(asked, "shadow")).toContain("a run costs 50 % more than live's, or a run takes 100 % longer than live's");
    expect(rulesOf({ ...DEFAULT_RULES, error_points: "", advance_after_minutes: "30" })).toMatchObject({
      max_error_rate_increase: null, advance_after_minutes: 30 }); // an empty box turns the rule off
    expect(pct(0.125)).toBe("12.5 %");
    expect(say(ACTIVE)).toBe("canary: 25 % of new conversations get v1.1.0 (step 2 of 4: 5 → 25 → 50 → 100 %)");
    expect(planText({ mode: "canary", steps: [5, 50, 100], percent: 5 }, "1.1.0", "1.0.0")).toBe(
      "Approving starts a canary rollout: 5 % of new conversations get v1.1.0 first, then 50, 100 %; v1.0.0 keeps serving the rest. Someone completes it to release the version.");
  });

  it("says when there is too little data to judge", async () => {
    const cmp = { ...ACTIVE.comparison!, candidate: { ...arm(40, 1, 0.85), error_interval: [0.0044, 0.1288] }, waiting_for: "4 of 10 online scores of the candidate" };
    api({ ...ACTIVE, comparison: cmp } as RolloutOut);
    show();
    expect((await screen.findByTestId("rollout-waiting")).textContent).toBe(
      "No rule is broken so far, but there is too little data to judge them all: 4 of 10 online scores of the candidate. It does not move on by itself until then.");
    expect(screen.getByTestId("rollout-stats").textContent).toContain("2.5 % (1) · 0.4 % to 12.9 %");
    expect(screen.queryByText("Healthy so far.")).toBeNull();
  });

  it("starts a canary of another version with its steps and rules", async () => {
    api(null, [], () => ({ ...ACTIVE, percent: 5, step: 0 }));
    show();
    const form = await screen.findByTestId("rollout-form");
    const version = within(form).getByLabelText("Version to roll out") as HTMLSelectElement;
    expect([...version.options].map((o) => o.value)).toEqual(["ver_2"]); // not the version live here
    fireEvent.change(within(form).getByLabelText("Steps (%)"), { target: { value: "10, 100" } });
    fireEvent.change(within(form).getByLabelText("After runs"), { target: { value: "50" } });
    fireEvent.change(within(form).getByLabelText("Score drop"), { target: { value: "" } });
    fireEvent.change(within(form).getByLabelText("Cost up (%)"), { target: { value: "50" } });
    await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Start rollout" })); });
    const [path, init] = apiFetch.mock.calls.find(([, i]) => i?.method === "POST")!;
    expect(path).toBe("/deployments/dep_1/rollout");
    expect(init.json).toMatchObject({ version: "ver_2", mode: "canary", steps: [10, 100],
      rules: { min_runs: 50, max_score_drop: null, max_error_rate_increase: 0.05, max_cost_increase: 0.5, max_latency_increase: null } });
  });

  it("starts a shadow rollout with its share of runs, and refuses steps that do not rise", async () => {
    api(null, [], () => ({ ...ACTIVE, mode: "shadow", percent: 20, steps: [20], step: 0 }));
    show();
    const form = await screen.findByTestId("rollout-form");
    fireEvent.change(within(form).getByLabelText("Steps (%)"), { target: { value: "50, 20" } });
    await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Start rollout" })); });
    expect(within(form).getByRole("alert").textContent).toMatch(/Steps rise/);
    expect(apiFetch.mock.calls.some(([, i]) => i?.method === "POST")).toBe(false);
    fireEvent.click(within(form).getByLabelText("Shadow"));
    fireEvent.change(within(form).getByLabelText("Share of runs (%)"), { target: { value: "20" } });
    await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Start rollout" })); });
    const [, init] = apiFetch.mock.calls.find(([, i]) => i?.method === "POST")!;
    expect(init.json).toMatchObject({ mode: "shadow", percent: 20 });
    expect(init.json.steps).toBeUndefined();
  });

  it("shows a failed checklist when the start is refused", async () => {
    api(null, [], () => { throw new ApiError(422, { detail: "the release gate fails", checklist: [{ name: "evaluation", ok: false, detail: "68% < 80%" }] }); });
    show();
    const form = await screen.findByTestId("rollout-form");
    await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Start rollout" })); });
    expect((await screen.findByTestId("rollout-checklist")).textContent).toContain("68% < 80%");
    expect(screen.getByRole("button", { name: "Start anyway…" })).toBeTruthy(); // an admin may override the gate
  });

  it("asks before a canary that breaks callers, and starts nothing on no", async () => {
    api(null, [], () => ACTIVE);
    breaking = [{ severity: "breaking", message: "output field 'out' was removed" }];
    show();
    const form = await screen.findByTestId("rollout-form");
    confirm.mockResolvedValueOnce(false);
    await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Start rollout" })); });
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(apiFetch.mock.calls.some(([, i]) => i?.method === "POST")).toBe(false);
  });

  it("shows a running canary against live, moves it on and stops it", async () => {
    api(ACTIVE, [ACTIVE, ENDED], (path) => (path.endsWith("/advance") ? { ...ACTIVE, step: 2, percent: 50 } : { ...ACTIVE, status: "aborted" }));
    show();
    const current = await screen.findByTestId("rollout-current");
    expect(current.textContent).toContain("step 2 of 4");
    const stats = within(current).getByTestId("rollout-stats");
    expect(stats.textContent).toContain("Live v1.0.0");
    expect(stats.textContent).toContain("2.5 % (1)"); // the candidate's error rate
    expect(stats.textContent).toContain("0.85 (12 scores)");
    expect(current.textContent).toContain("Healthy so far");
    await act(async () => { fireEvent.click(within(current).getByRole("button", { name: "Move to 50 %" })); });
    expect(confirm).not.toHaveBeenCalled(); // not the last step: nothing is released yet
    expect(apiFetch).toHaveBeenCalledWith("/deployments/dep_1/rollout/advance", { method: "POST", json: {} });
    await act(async () => { fireEvent.click(within(current).getByRole("button", { name: "Stop rollout" })); });
    expect(apiFetch).toHaveBeenCalledWith("/deployments/dep_1/rollout/abort", { method: "POST", json: { reason: "worse answers" } });
    const history = screen.getByTestId("rollout-history"); // the rollouts before, not the running one
    expect(history.textContent).toContain("rolled back");
    expect(history.textContent).toContain("12 points above");
    expect(within(history).getAllByRole("listitem")).toHaveLength(1);
  });

  it("asks before the last step releases the candidate, and says when a rule is broken", async () => {
    const last = { ...ACTIVE, step: 3, percent: 100,
      comparison: { ...ACTIVE.comparison!, breach: "its error rate is 9 points above live's" } } as RolloutOut;
    api(last, [last], () => ({ ...last, status: "completed" }));
    show();
    const current = await screen.findByTestId("rollout-current");
    expect(within(current).getByTestId("rollout-breach").textContent).toContain("9 points above");
    confirm.mockResolvedValueOnce(false);
    await act(async () => { fireEvent.click(within(current).getByRole("button", { name: "Complete: release v1.1.0" })); });
    expect(apiFetch.mock.calls.some(([, i]) => i?.method === "POST")).toBe(false); // they said no
    await act(async () => { fireEvent.click(within(current).getByRole("button", { name: "Complete: release v1.1.0" })); });
    expect(apiFetch).toHaveBeenCalledWith("/deployments/dep_1/rollout/advance", { method: "POST", json: {} });
  });

  it("a rollout waiting for approval links to its request and cannot be moved on", async () => {
    const pending = { ...ACTIVE, status: "pending", started_at: null, release_request_id: "rrq_1", comparison: null } as unknown as RolloutOut;
    api(pending, [pending]);
    show();
    const current = await screen.findByTestId("rollout-current");
    expect(within(current).getByRole("link", { name: "see it in the Inbox" }).getAttribute("href")).toBe("/inbox?release=rrq_1");
    expect((within(current).getByRole("button", { name: "Move to 50 %" }) as HTMLButtonElement).disabled).toBe(true);
    expect(within(current).getByRole("button", { name: "Withdraw" })).toBeTruthy();
  });

  it("says a rollout needs another version when only the live one exists", async () => {
    api(null);
    apiFetch.mockImplementation(async (path: string) => {
      if (path === "/deployments/dep_1/rollout") throw new ApiError(404, {});
      if (path === "/workflows/wf_1/versions") return [VERSIONS[1]];
      return { items: [], next_cursor: null };
    });
    show();
    expect((await screen.findByTestId("rollout-no-version")).textContent).toMatch(/Save another version/);
    // the latest rollout is not asked for when there was none: its 404 showed as an error in the browser's console
    expect(apiFetch.mock.calls.map(([path]) => path)).not.toContain("/deployments/dep_1/rollout");
  });
});
