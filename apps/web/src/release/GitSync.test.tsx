// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const link: Record<string, string | number | null> = {
  repo: "acme/agents", branch: "agentcanvas/support", folder: "agents/support", token_secret: "GITHUB_TOKEN", target: "local",
  auto: "publish", pr_number: 7, pr_url: "https://github.com/acme/agents/pull/7", last_version: "v1.2.0", last_error: null,
};
const HOSTS = [
  { id: "github", label: "GitHub", self_managed: true, token_secret: "GITHUB_TOKEN", repo_hint: "owner/name" },
  { id: "gitlab", label: "GitLab", self_managed: true, token_secret: "GITLAB_TOKEN", repo_hint: "group/project" },
  { id: "bitbucket", label: "Bitbucket", self_managed: false, token_secret: "BITBUCKET_TOKEN", repo_hint: "workspace/repository" },
  { id: "azure", label: "Azure DevOps", self_managed: true, token_secret: "AZURE_DEVOPS_TOKEN", repo_hint: "organisation/project/repository" },
];
const state = {
  link: link as typeof link | null, pull: "conflict" as "conflict" | "applied", app: false,
  sent: null as Record<string, unknown> | null,
};
const calls: string[] = [];

vi.mock("../api/client", () => {
  class ApiError extends Error {
    constructor(public status: number, public problem: { detail?: string }) { super(problem.detail); }
  }
  return {
    API_BASE: "/api/v1",
    ApiError,
    apiFetch: vi.fn(async (path: string, init: { method?: string; json?: { overwrite?: boolean } } = {}) => {
      calls.push(`${init.method ?? "GET"} ${path}${init.json?.overwrite ? " overwrite" : ""}`);
      if (path === "/git/hosts") return { hosts: HOSTS, github_app: state.app, github_app_host: "" };
      if (init.method === "PUT") state.sent = init.json as Record<string, unknown>;
      if (path.endsWith("/git") && !init.method) return state.link;
      if (path.endsWith("/git/pull")) {
        if (state.pull === "conflict" && !init.json?.overwrite) throw new ApiError(409, { detail: "the draft and the branch have both changed" });
        return { outcome: "applied", version: 4, summary: "1 step changed" };
      }
      if (path.endsWith("/git/push")) {
        return { pr_url: link.pr_url, pr_number: 7, pr_created: false, changed: true, note: null };
      }
      return state.link;
    }),
  };
});
vi.mock("../api/session", () => ({ can: () => true, canOrg: () => true }));
vi.mock("../editor/store", () => ({ useEditor: { getState: () => ({ flush: async () => undefined, load: async () => undefined }) } }));

const { GitSync } = await import("./GitSync");

afterEach(() => { cleanup(); calls.length = 0; state.link = link; state.pull = "conflict"; state.app = false; state.sent = null; });
const mount = () => render(
  <QueryClientProvider client={new QueryClient()}><GitSync wfId="wf_1" version="1.2.0" target="local" /></QueryClientProvider>,
);

describe("Git round trip (G-14)", () => {
  it("connects a workflow to a branch", async () => {
    state.link = null;
    mount();
    fireEvent.change(await screen.findByLabelText("Repository"), { target: { value: "acme/agents" } });
    fireEvent.click(screen.getByTestId("git-connect"));
    await waitFor(() => expect(calls).toContain("PUT /workflows/wf_1/git"));
  });

  it("opens a pull request for the chosen version and links it", async () => {
    mount();
    expect((await screen.findByTestId("git-pr")).getAttribute("href")).toBe(link.pr_url);
    fireEvent.click(screen.getByTestId("git-push"));
    expect((await screen.findByTestId("git-pushed")).textContent).toContain("pull request #7");
    expect(screen.getByTestId("git-push").textContent).toContain("v1.2.0");
  });

  it("asks before replacing the draft when both sides changed", async () => {
    mount();
    fireEvent.click(await screen.findByTestId("git-pull"));
    expect((await screen.findByTestId("git-conflict")).textContent).toContain("both changed");
    expect(calls).not.toContain("POST /workflows/wf_1/git/pull overwrite");
    fireEvent.click(screen.getByRole("button", { name: /Import anyway/ }));
    expect((await screen.findByTestId("git-pulled")).textContent).toContain("1 step changed");
    expect(calls).toContain("POST /workflows/wf_1/git/pull overwrite");
  });

  it("connects to a self-managed GitLab with its own token secret", async () => {
    state.link = null;
    mount();
    const pick = await screen.findByLabelText("Git host");
    await waitFor(() => expect(screen.getAllByRole("option").length).toBeGreaterThanOrEqual(4));
    fireEvent.change(pick, { target: { value: "bitbucket" } });
    expect(screen.queryByLabelText(/Server address/)).toBeNull();  // Bitbucket Cloud only
    expect(screen.getByTestId("git-secret").textContent).toBe("BITBUCKET_TOKEN");
    fireEvent.change(pick, { target: { value: "gitlab" } });
    expect(screen.getByTestId("git-secret").textContent).toBe("GITLAB_TOKEN");
    expect(screen.getByLabelText("Repository").getAttribute("placeholder")).toBe("group/project");
    fireEvent.change(screen.getByLabelText(/Server address \(empty: gitlab.com\)/), { target: { value: "https://git.acme.dev" } });
    fireEvent.change(screen.getByLabelText("Repository"), { target: { value: "acme/platform/agents" } });
    fireEvent.click(screen.getByTestId("git-connect"));
    await waitFor(() => expect(state.sent).toMatchObject({ provider: "gitlab", host: "https://git.acme.dev", auth: "pat", repo: "acme/platform/agents" }));
  });

  it("offers the server's GitHub App on its own host only", async () => {
    state.link = null;
    state.app = true;
    mount();
    const signIn = await screen.findByLabelText("Sign in with");
    fireEvent.change(signIn, { target: { value: "app" } });
    expect(screen.queryByTestId("git-secret")).toBeNull();
    fireEvent.change(screen.getByLabelText(/Server address/), { target: { value: "https://ghe.acme.dev" } });
    expect((screen.getByLabelText("Sign in with") as HTMLSelectElement).disabled).toBe(true);  // the App is github.com's
    fireEvent.change(screen.getByLabelText(/Server address/), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Repository"), { target: { value: "acme/agents" } });
    fireEvent.click(screen.getByTestId("git-connect"));
    await waitFor(() => expect(state.sent).toMatchObject({ provider: "github", host: "", auth: "app" }));
  });

  it("says which host a connection is on", async () => {
    state.link = { ...link, provider: "azure", host: "https://ado.acme.dev/tfs", repo: "Default/Platform/agents" };
    mount();
    await waitFor(() => expect(screen.getByTestId("git-where").textContent).toBe("Azure DevOps at https://ado.acme.dev/tfs"));
  });

  it("shows why the last sync failed", async () => {
    state.link = { ...link, last_error: "GitHub did not accept the token" };
    mount();
    expect((await screen.findByTestId("git-last-error")).textContent).toContain("did not accept the token");
  });
});
