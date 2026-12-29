import { describe, expect, it } from "vitest";
import { expiryChoices, tokenRoles, tokenState } from "./ApiTokens";
import { describeLimits, NO_LIMITS, scopeChoices, toggled } from "./tokenLimits";

describe("API tokens", () => {
  it("offers roles up to the person's own", () => {
    expect(tokenRoles("user")).toEqual(["user"]);
    expect(tokenRoles("viewer")).toEqual(["user", "viewer"]);
    expect(tokenRoles("builder")).toEqual(["user", "viewer", "reviewer", "builder"]);
    expect(tokenRoles("admin")).toHaveLength(5);
  });

  it("tells active, expired and revoked tokens apart", () => {
    const now = Date.parse("2026-10-29T12:00:00Z");
    expect(tokenState({ revoked_at: null, expires_at: null }, now)).toBe("active");
    expect(tokenState({ revoked_at: null, expires_at: "2026-10-30T00:00:00Z" }, now)).toBe("active");
    expect(tokenState({ revoked_at: null, expires_at: "2026-10-29T11:59:59Z" }, now)).toBe("expired");
    expect(tokenState({ revoked_at: "2026-10-28T00:00:00Z", expires_at: null }, now)).toBe("revoked");
  });
});

describe("token lifetimes", () => {
  it("offers only lifetimes within the organisation's longest", () => {
    expect(expiryChoices(0).map(([, n]) => n)).toEqual([30, 90, 365, null]); // no cap: as before
    expect(expiryChoices(90).map(([, n]) => n)).toEqual([30, 90]);
    expect(expiryChoices(60)).toEqual([["30 days", 30], ["60 days", 60]]);
    expect(expiryChoices(7)).toEqual([["7 days", 7]]);
  });
});

describe("what a token is limited to", () => {
  it("is said in one line, also for a limit with nothing ticked yet", () => {
    expect(describeLimits(NO_LIMITS)).toBe("everything its role may");
    expect(describeLimits({ scopes: ["runs.start"], project_ids: ["p1"], environments: ["dev", "prod"] }, { "runs.start": "Start runs" }))
      .toBe("Start runs · 1 project · dev, prod");
    expect(describeLimits({ scopes: ["a", "b"], project_ids: ["p1", "p2"] })).toBe("2 permissions · 2 projects");
    expect(describeLimits({ scopes: [], project_ids: [], environments: [] })).toBe("0 permissions · 0 projects · no environment"); // ended in " · "
  });

  it("offers a role's own permissions, and ticks each once", () => {
    const perms = [{ key: "a", level: "viewer" }, { key: "b", level: "admin" }].map((p) => ({ label: p.key, description: "", ...p }));
    expect(scopeChoices(perms as never, "viewer").map((p) => p.key)).toEqual(["a"]);
    expect(toggled(["a"], "a", true)).toEqual(["a"]);
    expect(toggled(["a", "b"], "a", false)).toEqual(["b"]);
  });
});
