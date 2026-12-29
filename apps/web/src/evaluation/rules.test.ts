import { describe, expect, it } from "vitest";
import { numberIn, pairs, scoresBelow } from "./rules";

describe("typed rules", () => {
  it("are read, or refused with what is wrong: never left out", () => {
    expect(pairs("tier=gold, url=a=b ,", "=", "tier=gold")).toEqual([["tier", "gold"], ["url", "a=b"]]);
    expect(pairs(" ", "=", "tier=gold")).toEqual([]);
    expect(() => pairs("tier:gold", "=", "tier=gold")).toThrow("“tier:gold” cannot be read: write it like tier=gold");
    expect(scoresBelow("polite < 0.7", ["polite"])).toEqual({ polite: 0.7 });
    expect(() => scoresBelow("polite below 0.7", ["polite"])).toThrow("“polite below 0.7” cannot be read");
    expect(() => scoresBelow("polite < 7", ["polite"])).toThrow("polite must be a number from 0 to 1");
    expect(() => scoresBelow("polit < 0.7", ["polite"])).toThrow("this workflow has no evaluator named “polit”");
    expect(scoresBelow("polite < 0,7, exact<0.5", ["polite", "exact"])).toEqual({ polite: 0.7, exact: 0.5 });
    expect(numberIn("0,7", "alert below", 0, 1)).toBe(0.7);
    expect(() => numberIn("1,000,5", "alert below", 0, 1)).toThrow("must be a number");
    expect(numberIn("", "alert below", 0, 1)).toBeNull();
    expect(() => numberIn("abc", "alert below", 0, 1)).toThrow("alert below must be a number from 0 to 1");
  });
});
