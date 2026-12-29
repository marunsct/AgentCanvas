import { describe, expect, it } from "vitest";
import type { ExperimentOut, ExperimentResultOut } from "../api/generated";
import { compare, firstDataset, frameworksToCompare, grid, passed, pct } from "./compare";

const result = (example_id: string, target: number, ok: boolean, position = 0): ExperimentResultOut => ({
  id: `exr_${example_id}_${target}`, target, example_id, position, status: "done", run_id: null, thread_id: null,
  run_status: "success", error: null, output: {}, trajectory: [], tokens_in: 0, tokens_out: 0, cost_usd: 0, latency_ms: 1,
  scores: [{ evaluator: "exact", score: ok ? 1 : 0, passed: ok, comment: "" }],
});

const experiment = (mean: number, pass_rate: number): ExperimentOut => ({
  id: "exp", workflow_id: "wf", name: "e", dataset_id: "ds", dataset_version: 1, split: null, targets: [],
  evaluators: ["exact"], concurrency: 1, status: "done", error: null, created_at: "", ended_at: null,
  summary: [{
    target: 0, label: "draft", examples: 2, completed: 2, errors: 0, pass_rate, latency_p50_ms: 1, latency_p95_ms: 1,
    tokens: 0, cost_usd: 0, evaluators: [{ evaluator: "exact", mean, pass_rate, scored: 2 }],
  }],
});

describe("evaluation helpers", () => {
  it("lays results out as examples x targets in dataset order", () => {
    const rows = grid([result("b", 1, true, 1), result("a", 0, false, 0), result("b", 0, true, 1)], 2);
    expect(rows.map((r) => r.exampleId)).toEqual(["a", "b"]);
    expect(rows[0].cells[1]).toBeUndefined();
    expect(passed(rows[1].cells[1])).toBe(true);
    expect(passed({ ...result("c", 0, true), status: "running" })).toBeUndefined();
  });

  it("counts a repeated example as passing only when every run passed", () => {
    const flaky = [result("a", 0, true), { ...result("a", 0, false), repetition: 1 }];
    const c = compare(experiment(1, 1), [result("a", 0, true)], experiment(0.5, 0.5), flaky);
    expect(c.regressed).toEqual(["a"]);
  });

  it("does not take a lost pairwise verdict for a failed example", () => {
    const lost = { ...result("a", 0, true) };
    lost.scores = [...lost.scores, { evaluator: "better", score: 0, passed: false, comment: "the first answer is better" }];
    expect(passed(lost, ["better"])).toBe(true);
    expect(passed(lost)).toBe(false);
    const c = compare(experiment(1, 1), [result("a", 0, true)], { ...experiment(1, 1), pairwise: ["better"] }, [lost]);
    expect(c).toMatchObject({ regressed: [], passRate: { delta: 0 } }); // "Regressed: a" next to an unchanged pass rate
  });

  it("shows the scores and pass rates of both sides, an evaluator of one side only, and no change where one is missing", () => {
    const later = experiment(0.75, 1);
    later.summary[0].evaluators.push({ ...later.summary[0].evaluators[0], evaluator: "judge", mean: 0.4 });
    const c = compare(experiment(0.5, 0.5), [result("a", 0, false), result("b", 0, true)], later,
      [result("a", 0, true), { ...result("b", 0, false), status: "running" }, result("new", 0, false)]);
    expect(c.evaluators).toEqual([{ evaluator: "exact", before: 0.5, after: 0.75, delta: 0.25 }, { evaluator: "judge", before: null, after: 0.4, delta: null }]);
    expect(c.passRate).toEqual({ before: 0.5, after: 1, delta: 0.5 });
    expect([c.improved, c.regressed]).toEqual([["a"], []]); // one still running, and one the baseline did not have, say nothing
  });

  it("keeps each run of a repeated example on its own row", () => {
    const runs = [result("a", 0, true, 0), result("a", 0, false, 0), result("a", 1, true, 0)];
    runs[1] = { ...runs[1], repetition: 1 };
    const rows = grid(runs, 2);
    expect(rows.map((r) => [r.exampleId, r.repetition, r.cells.filter(Boolean).length])).toEqual([["a", 0, 2], ["a", 1, 1]]);
  });

  it("compares two experiments per evaluator and per example", () => {
    const c = compare(
      experiment(0.5, 0.5), [result("a", 0, true), result("b", 0, false)],
      experiment(0.5, 0.5), [result("a", 0, false), result("b", 0, true)],
    );
    expect(c.evaluators).toEqual([{ evaluator: "exact", before: 0.5, after: 0.5, delta: 0 }]);
    expect(c.improved).toEqual(["b"]);
    expect(c.regressed).toEqual(["a"]);
    expect(compare(experiment(0.25, 0), [], experiment(0.75, 1), []).passRate.delta).toBe(1);
  });
});

describe("frameworksToCompare", () => {
  const fws = [{ id: "langchain" }, { id: "openai_agents" }, { id: "echo" }];
  const t = (framework = "") => ({ framework, version: "", changes: [], label: "" });
  const blank = () => ({ version: "", changes: [], label: "" });
  it("adds one target per framework not yet covered, the workflow's own counting as covered, without the demo engine", () => {
    expect(frameworksToCompare(fws, "langchain", [t()], blank).map((x) => x.framework)).toEqual(["openai_agents"]);
    expect(frameworksToCompare(fws, "echo", [t()], blank).map((x) => x.framework)).toEqual(["langchain", "openai_agents"]);
    expect(frameworksToCompare(fws, "openai_agents", [t(), t("langchain")], blank)).toEqual([]);
  });
});

describe("firstDataset", () => {
  it("is not a red-team run's attacks while there is another", () => {
    const attacks = { id: "rt", splits: { jailbreak: 2, off_topic: 2 } }, mine = { id: "mine", splits: { "": 3 } }, empty = { id: "new", splits: {} };
    expect(firstDataset([attacks, mine])?.id).toBe("mine");
    expect(firstDataset([empty, attacks, mine])?.id).toBe("new");
    expect(firstDataset([attacks])?.id).toBe("rt");
    expect(firstDataset(undefined)).toBeUndefined();
  });
});

describe("a rate in percent", () => {
  it("is 100% only when all passed, and 0% only when none did", () => {
    expect([1, 0.996, 0.99996, 0.83, 0.004, 0.0001, 0, null].map(pct)).toEqual(["100%", "99.6%", "99.9%", "83%", "0.4%", "0.1%", "0%", "—"]);
  });
});
