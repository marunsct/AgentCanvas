// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

const github = {
  id: "github", title: "GitHub", description: "", category: "dev", icon: "", docs: null, auth: "oauth2", actions: [],
  triggers: [{ name: "new_issue", title: "New issue in a repository" }], knowledge: false,
  org: { enabled: true, params: {}, has_client: true }, connection: { service: null, you: null },
};
const slack = { ...github, id: "slack", title: "Slack", org: { ...github.org, enabled: false } };
const calls: [string, unknown][] = [];
let polled: unknown = {};
vi.mock("../api/session", () => ({ useCanOrg: () => false }));
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  apiFetch: vi.fn(async (path: string, init?: { json?: unknown; method?: string }) => {
    calls.push([path, init?.json]);
    if (path === "/connectors") return { enabled: true, connectors: [github, slack] };
    if (path.endsWith("/triggers/new_issue/sample")) {
      return {
        connector: "github", trigger: "new_issue", title: "New issue in a repository", description: "An issue is opened.",
        input_schema: { type: "object", properties: { owner: { type: "string" }, repo: { type: "string" } }, required: ["owner", "repo"] },
        picking: { owner: { title: "an owner" }, repo: { title: "a repository", sets: ["owner"] } },
        sample: { id: 1, title: "Something is broken", user: { login: "octocat" } },
      };
    }
    if (path === "/connectors/github/options/new_issue") return { options: [{ id: "website", label: "acme/website", sets: { owner: "acme" } }], cursor: null, needs: [], account: "service", problem: null };
    if (path.endsWith("/poll-now")) return polled;
    return {};
  }),
}));

const { NewAppTrigger, AppRow, paramsOf, pollText, settingsOf, usable } = await import("./AppTrigger");
const { normalize } = await import("../ir/model");

afterEach(() => { cleanup(); calls.length = 0; });

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
const wf = normalize({
  id: "wf_1", name: "Triage", state: { channels: [{ name: "ticket", type: { type: "string" }, io: "in" }] }, nodes: [], edges: [],
});

describe("app triggers (COMP-5)", () => {
  it("offers only the apps an admin switched on, and their settings, required first", () => {
    expect(usable([github, slack] as never).map((c) => c.id)).toEqual(["github"]);
    const schema = { properties: { label: { type: "string" }, n: { type: "integer" }, repo: { type: "string" } }, required: ["repo"] };
    expect(settingsOf(schema).map((s) => s.name)).toEqual(["repo", "label", "n"]);
    expect(paramsOf({ repo: " app ", label: "", n: "5" }, schema)).toEqual({ repo: "app", n: 5 });
  });

  it("lets a person choose the repository, which fills in its owner too (FIX-10)", async () => {
    wrap(<NewAppTrigger onCreate={vi.fn()} wf={wf} />);
    fireEvent.click(await screen.findByRole("button", { name: "Choose a repository…" }));
    fireEvent.click(await screen.findByRole("button", { name: "acme/website" }));
    expect((screen.getByLabelText("setting owner") as HTMLInputElement).value).toBe("acme");
    expect((screen.getByLabelText("setting repo") as HTMLInputElement).value).toBe("website");
    expect(calls.find(([p]) => p.endsWith("/options/new_issue"))![1]).toMatchObject({ field: "repo", identity: "service" });
  });

  it("is made from the app, its event, its settings and a mapping clicked in a sample item", async () => {
    const onCreate = vi.fn(async () => true);
    wrap(<NewAppTrigger onCreate={onCreate} wf={wf} />);
    await screen.findByLabelText("setting owner");
    expect(screen.getByRole("note").textContent).toContain("has no service connection yet");
    const make = screen.getByRole("button", { name: "+ App trigger" }) as HTMLButtonElement;
    expect(make.disabled).toBe(true); // owner and repo are required
    fireEvent.change(screen.getByLabelText("setting owner"), { target: { value: "acme" } });
    fireEvent.change(screen.getByLabelText("setting repo"), { target: { value: "app" } });
    fireEvent.click(screen.getByRole("button", { name: /Choose what fills each field/ }));
    fireEvent.click(await screen.findByTestId("pick-body.title"));
    fireEvent.click(screen.getByRole("button", { name: "Save mapping" }));
    fireEvent.click(make);
    await waitFor(() => expect(onCreate).toHaveBeenCalledWith({
      connector: "github", trigger: "new_issue", params: { owner: "acme", repo: "app" },
      input_mapping: { ticket: "{{ body.title }}" },
    }));
  });

  it("reads the app on demand and says what happened", async () => {
    polled = { polled: true, started: ["run_1", "run_2"], found: 2, primed: false, sample: true, skipped: [], error: null, disabled: false };
    const t = { id: "tr_a", kind: "app", enabled: true, primed: true, polled_at: "2027-01-04T09:00:00Z",
      config: { connector: "github", trigger: "new_issue", params: { owner: "acme", repo: "app" } } } as never;
    wrap(<AppRow t={t} act={async (c) => { await c(); }} wf={wf} apps={[github] as never} />);
    expect(screen.getByTestId("app-row").textContent).toContain("When New issue in a repository in GitHub");
    fireEvent.click(screen.getByRole("button", { name: "Read now" }));
    expect((await screen.findByTestId("app-poll-said")).textContent).toBe("2 new items: runs started.");
    expect(calls).toContainEqual(["/triggers/tr_a/poll-now", undefined]);
  });

  it("puts what a poll did in words", () => {
    const base = { polled: true, started: [], found: 0, primed: false, sample: false, skipped: [], error: null, disabled: false };
    expect(pollText({ ...base, primed: true })).toContain("Items that arrive from now on start runs");
    expect(pollText({ ...base, polled: false, found: 3 })).toContain("Switch the trigger on to start runs");
    expect(pollText({ ...base, error: "GitHub refused the token: connect it again.", disabled: true })).toMatch(/^Switched off:/);
    expect(pollText(base)).toBe("Nothing new.");
  });
});
