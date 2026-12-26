// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { WorkflowLive } from "../app/live";

let live: WorkflowLive[] = [];
vi.mock("../api/client", () => ({ apiFetch: vi.fn(async () => live) }));

const { LivePage } = await import("./LivePage");

afterEach(() => { cleanup(); live = []; });

function renderLive() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter><LivePage /></MemoryRouter></QueryClientProvider>);
}

const base = { version: 3, updated_at: "2026-12-20T10:00:00Z", deployments: [], triggers: [], last_run: null };

describe("LivePage", () => {
  it("says nothing is live when no workflow is published or triggered", async () => {
    live = [{ ...base, id: "wf_a", name: "Quiet" }];
    renderLive();
    expect(await screen.findByTestId("live-empty")).toBeTruthy();
    expect(screen.getByTestId("live-empty").textContent).toContain("choose Publish in its top bar"); // not the old Versions tab
    expect(screen.queryByText("Quiet")).toBeNull();
  });

  it("lists each live workflow's deployment addresses, share link and schedule", async () => {
    live = [
      { ...base, id: "wf_q", name: "Quiet" },
      {
        ...base, id: "wf_b", name: "Support bot",
        deployments: [{
          id: "dep_1", environment: "prod", semver: "1.2.0", active: true, created_at: "2026-12-01T00:00:00Z",
          draft_changed: true, api_url: "https://x/api/v1/deployments/dep_1", mcp_url: "https://x/api/v1/deployments/dep_1/mcp",
          a2a_url: "https://x/api/v1/deployments/dep_1/a2a", share_path: "/s/sh_abc",
        }],
        triggers: [{ id: "trg_1", kind: "cron", enabled: true, deployment_id: "dep_1", schedule: "0 9 * * *", timezone: "UTC",
          next_run: new Date(Date.now() + 3 * 3_600_000).toISOString(), failures: 0 }],
        last_run: { status: "error", started_at: "2026-12-22T10:00:00Z", error: "boom" },
      },
    ];
    renderLive();
    const card = await screen.findByTestId("live-wf_b");
    expect(screen.queryByTestId("live-wf_q")).toBeNull();
    expect(card.textContent).toContain("Live 1.2.0 · edited");
    expect(screen.getByTestId("live-go-live-wf_b").getAttribute("href")).toBe("/workflows/wf_b/go-live");
    expect(card.textContent).toContain("https://x/api/v1/deployments/dep_1/runs/wait");
    expect(card.textContent).toContain("https://x/api/v1/deployments/dep_1/mcp");
    expect(card.textContent).toContain("/s/sh_abc");
    expect(screen.getByTestId("live-trigger-trg_1").textContent).toMatch(/0 9 \* \* \*.*next in 3 hours/);
    expect(screen.getByTestId("live-trigger-trg_1").textContent).toContain("runs v1.2.0");
    expect(card.textContent).toContain("Failed");
    expect(screen.queryByTestId("live-drift-dep_1")).toBeNull();
  });

  it("names what each trigger is, and says when it starts nothing", async () => {
    live = [{
      ...base, id: "wf_f", name: "Expenses",
      deployments: [{
        id: "dep_3", environment: "staging", semver: "1.0.0", active: false, created_at: "2026-12-01T00:00:00Z",
        draft_changed: false, api_url: "https://x/a", mcp_url: "https://x/m", a2a_url: "https://x/2", share_path: null,
      }],
      triggers: [{ id: "trg_f", kind: "form", enabled: true, deployment_id: "dep_3", failures: 0 }],
    }];
    renderLive();
    const row = await screen.findByTestId("live-trigger-trg_f");
    expect(row.textContent).toContain("Form");
    expect(row.textContent).not.toContain("Webhook");
    expect(row.textContent).toContain("starts nothing: staging is unpublished");
  });

  it("says when a published version breaks the organisation's policies as they are now", async () => {
    live = [{
      ...base, id: "wf_d", name: "Drifted",
      deployments: [{
        id: "dep_2", environment: "prod", semver: "1.0.0", active: true, created_at: "2026-12-01T00:00:00Z",
        draft_changed: false, api_url: "https://x/a", mcp_url: "https://x/m", a2a_url: "https://x/2", share_path: null,
        policy_drift: [{ policy: "Approved models", mode: "block", message: "'m' uses the model 'openai:gpt-5'" }],
      }],
    }];
    renderLive();
    const note = await screen.findByTestId("live-drift-dep_2");
    expect(note.textContent).toContain("its runs are refused");
    expect(note.textContent).toContain("“Approved models”");
  });

  it("says when a published version still follows the workspace's code", async () => {
    const dep = {
      environment: "prod", semver: "1.0.0", active: true, created_at: "2026-12-01T00:00:00Z", draft_changed: false,
      api_url: "https://x/a", mcp_url: "https://x/m", a2a_url: "https://x/2", share_path: null,
    };
    live = [{ ...base, id: "wf_u", name: "Older", deployments: [{ ...dep, id: "dep_3", runs_live_code: true }, { ...dep, id: "dep_4", runs_live_code: false }] }];
    renderLive();
    expect((await screen.findByTestId("live-unpinned-dep_3")).textContent).toContain("Publish the workflow again to pin it");
    expect(screen.queryByTestId("live-unpinned-dep_4")).toBeNull();
  });
});
