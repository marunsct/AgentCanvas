// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const sent: [string, string, unknown][] = [];

const CAL = {
  runs: 24, agreement: 0.875, kappa: 0.75, mean_error: 0.1, unscored: 1, split: 2, labels: "annotation",
  queue_id: "aq1", queue: "Triage", criterion: "helpful", model: "anthropic:claude-haiku-4-5", at: "2026-12-24T10:00:00Z",
  confusion: { both_pass: 11, judge_only: 2, people_only: 1, both_fail: 10 }, level: "good", stale: null, min_runs: 20,
  disagreements: [{ run_id: "run_7", thread_id: "thr_7", judge: 0.9, people: 0 }],
};
let judge: Record<string, unknown>;

vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: unknown }) => {
    if (init?.method && init.method !== "GET") {
      sent.push([init.method, path, init.json]);
      if (path.endsWith("/calibrate")) return { ...judge, calibration: CAL };
      return {};
    }
    if (path === "/workflows/wf1/evaluators") return [judge, { id: "evl_r", name: "greets", kind: "regex", config: {}, effective_threshold: 1 }];
    if (path === "/workflows/wf1/annotation-queues") {
      return [{ id: "aq1", name: "Triage", rubric: [{ name: "helpful", scale: 5 }, { name: "on topic", scale: 2 }] }];
    }
    if (path === "/workflows/wf1/gates") {
      return [{ id: "g1", environment: "prod", dataset_id: "ds1", min_scores: {}, evaluators: ["polite", "greets"], judge_min_kappa: 0.6, red_team_min: 0.9, red_team_days: 14 }];
    }
    if (path === "/workflows/wf1/datasets") return [{ id: "ds1", name: "Golden" }];
    if (path === "/workflows/wf1/deployments") return [{ id: "d1", environment: "prod", semver: "1.0.0", active: true }];
    if (path === "/deployments/d1/online-evaluators") {
      return [{ id: "oev1", evaluator: "polite", sampling: 1, filter: { status: null, metadata: {} }, window_minutes: 60, min_samples: 5 }];
    }
    return [];
  }),
}));
vi.mock("../api/session", () => ({ can: () => true }));

const { CalibrateForm, CalibrationBadge, calibrationText } = await import("./Calibration");
const { Gates } = await import("./EvaluationPage");
const { Production } = await import("./Production");

beforeEach(() => {
  sent.length = 0;
  judge = { id: "evl_j", name: "polite", kind: "llm_judge", config: { model: "anthropic:claude-haiku-4-5" }, effective_threshold: 0.7, calibration: null };
});
afterEach(cleanup);

const show = (ui: ReactNode) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter>{ui}</MemoryRouter>
  </QueryClientProvider>,
);

it("says how well an evaluator agrees with people, and when that no longer holds", () => {
  expect(calibrationText(null)).toBe("not calibrated");
  expect(calibrationText(CAL as never)).toBe("κ 0.75 · good");
  expect(calibrationText({ ...CAL, kappa: null, level: "one_sided" } as never)).toBe("κ — · one verdict only");
  show(<CalibrationBadge c={{ ...CAL, stale: "the judge's model changed since it was calibrated" } as never} />);
  const badge = screen.getByTestId("calibration");
  expect(badge.textContent).toBe("κ 0.75 · good · stale");
  expect(badge.className).toContain("warn"); // a stale calibration is not shown as good
  expect(badge.title).toContain("Stale: the judge's model changed");
});

it("calibrates against a queue's criterion and shows how the verdicts crossed", async () => {
  show(<CalibrateForm wfId="wf1" evaluator={judge as never} />);
  fireEvent.change(await screen.findByLabelText("queue criterion"), { target: { value: "aq1\u0000helpful" } });
  fireEvent.change(screen.getByLabelText("runs to score"), { target: { value: "30" } });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Calibrate" })); });
  expect(sent).toEqual([["POST", "/evaluators/evl_j/calibrate", { labels: "annotation", queue_id: "aq1", criterion: "helpful", runs: 30 }]]);
  const result = await screen.findByTestId("calibration-result");
  expect(result.textContent).toContain("24 run(s) labelled by Triage › helpful: agreement 88%");
  expect(result.textContent).toContain("2 run(s) left out: the reviewers split evenly");
  const cells = [...screen.getByTestId("confusion").querySelectorAll("td")].map((td) => td.textContent);
  expect(cells).toEqual(["11", "2", "1", "10"]);
  expect(screen.getByRole("link", { name: /run_7/ }).getAttribute("href")).toBe("/workflows/wf1?thread=thr_7");

  sent.length = 0;
  fireEvent.change(screen.getByLabelText("labels"), { target: { value: "feedback" } });
  expect(screen.queryByLabelText("queue criterion")).toBeNull();
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Calibrate" })); });
  expect(sent).toEqual([["POST", "/evaluators/evl_j/calibrate", { labels: "feedback", runs: 30 }]]);
});

it("shows a gate's judges with their calibration, and saves the minimum kappa", async () => {
  judge = { ...judge, calibration: CAL };
  show(<Gates wfId="wf1" />);
  const cell = await screen.findByTestId("gate-judges");
  expect(cell.textContent).toContain("needs κ ≥ 0.6");
  expect(await screen.findByText("κ 0.75 · good")).toBeTruthy(); // the judge; the regex is no AI judge
  expect(cell.textContent).not.toContain("greets");
  fireEvent.change(screen.getByLabelText("calibrated judges minimum kappa"), { target: { value: "0.7" } });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save gate" })); });
  const [[method, path, body]] = sent;
  expect([method, path, (body as { judge_min_kappa: number }).judge_min_kappa]).toEqual(["PUT", "/workflows/wf1/gates/prod", 0.7]);
  // the form has no red-team inputs: saving keeps the gate's red-team condition instead of clearing it
  expect(body).toMatchObject({ red_team_min: 0.9, red_team_days: 14 });
});

it("shows each online evaluator's calibration on Production", async () => {
  show(<Production wfId="wf1" />);
  await screen.findByTestId("online-evaluators");
  expect((await screen.findByTestId("calibration")).textContent).toBe("not calibrated");
});
