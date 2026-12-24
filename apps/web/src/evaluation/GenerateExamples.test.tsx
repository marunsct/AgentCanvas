import { describe, expect, it } from "vitest";
import { generateBody, MAX_GENERATE, NEW_GENERATE, reportLine } from "./GenerateExamples";

describe("generate examples", () => {
  it("builds the request, keeping the count in the API's range and leaving empty fields out", () => {
    expect(generateBody(NEW_GENERATE)).toEqual({ source: "description", count: 10, references: true });
    expect(generateBody({ ...NEW_GENERATE, count: "500", model: " openai:gpt-5-mini ", instructions: " edge cases " })).toEqual({
      source: "description", count: MAX_GENERATE, references: true, model: "openai:gpt-5-mini", instructions: "edge cases",
    });
    expect(generateBody({ ...NEW_GENERATE, count: "x" }).count).toBe(10);
    expect(generateBody({ ...NEW_GENERATE, count: "0" }).count).toBe(10);
  });

  it("names the knowledge base only for that source", () => {
    expect(generateBody({ ...NEW_GENERATE, source: "knowledge", kb: "kb_1" }).knowledge_base_id).toBe("kb_1");
    expect(generateBody({ ...NEW_GENERATE, source: "runs", kb: "kb_1" })).not.toHaveProperty("knowledge_base_id");
  });

  it("says what a generation did in one line", () => {
    const base = { source: "description" as const, model: "m", requested: 10, added: 10, dropped: 0, calls: 1, cost_usd: 0 };
    expect(reportLine(base)).toBe("Added 10 of 10 · 1 call");
    expect(reportLine({ ...base, added: 8, dropped: 2, calls: 2, cost_usd: 0.00312, stopped: "a spending cap was reached" }))
      .toBe("Added 8 of 10 · 2 unusable · 2 calls · $0.0031 — a spending cap was reached");
  });
});
