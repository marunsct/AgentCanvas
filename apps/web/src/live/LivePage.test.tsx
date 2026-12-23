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
    expect(card.textContent).toContain("https://x/api/v1/deployments/dep_1/runs/wait");
    expect(card.textContent).toContain("https://x/api/v1/deployments/dep_1/mcp");
    expect(card.textContent).toContain("/s/sh_abc");
    expect(screen.getByTestId("live-trigger-trg_1").textContent).toMatch(/0 9 \* \* \*.*next in 3 hours/);
    expect(screen.getByTestId("live-trigger-trg_1").textContent).toContain("runs v1.2.0");
    expect(card.textContent).toContain("Failed");
  });
});
