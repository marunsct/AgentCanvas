import { describe, expect, it } from "vitest";
import type { PermissionOut } from "../api/generated";
import { githubSnippet, PRESETS, ruleProblem } from "./ServiceAccounts";
import { describeLimits, scopeChoices, toggled } from "./tokenLimits";

const perm = (key: string, level: PermissionOut["level"]): PermissionOut =>
  ({ key, level, label: key, description: "", admin_only: false });

describe("service accounts", () => {
  it("refuses trust rules the API would refuse", () => {
    const github = { ...PRESETS["GitHub Actions"], audience: "https://agentcanvas.example" };
    expect(ruleProblem(github)).toBeNull();
    expect(ruleProblem({ ...github, issuer: "http://token.actions.githubusercontent.com" })).toMatch(/https/);
    expect(ruleProblem({ ...github, audience: " " })).toMatch(/audience/);
    expect(ruleProblem({ ...github, subject: "*:ref:refs/heads/main" })).toMatch(/fixed part/);
  });

  it("shows a GitHub Actions job how to trade its token", () => {
    const snippet = githubSnippet("sa_1", "https://ac.example/api", "https://ac.example");
    expect(snippet).toContain("id-token: write");
    expect(snippet).toContain("https://ac.example/api/v1/auth/token-exchange");
    expect(snippet).toContain('\\"service_account_id\\": \\"sa_1\\"');
  });
});

describe("token limits", () => {
  const perms = [perm("workspace.read", "viewer"), perm("workflow.edit", "builder"), perm("members.manage", "admin")];

  it("offers only the permissions the role has", () => {
    expect(scopeChoices(perms, "viewer").map((p) => p.key)).toEqual(["workspace.read"]);
    expect(scopeChoices(perms, "builder").map((p) => p.key)).toEqual(["workspace.read", "workflow.edit"]);
  });

  it("ticks and unticks", () => {
    expect(toggled(["a"], "b", true)).toEqual(["a", "b"]);
    expect(toggled(["a", "b"], "a", false)).toEqual(["b"]);
    expect(toggled(["a"], "a", true)).toEqual(["a"]);
  });

  it("says in a few words what a token is limited to", () => {
    expect(describeLimits({ scopes: null, project_ids: null, environments: null })).toBe("everything its role may");
    expect(describeLimits({ scopes: ["workspace.read"] }, { "workspace.read": "Read" })).toBe("Read");
    expect(describeLimits({ scopes: ["a", "b"], project_ids: ["p"], environments: ["staging"] })).toBe("2 permissions · 1 project · staging");
  });
});
