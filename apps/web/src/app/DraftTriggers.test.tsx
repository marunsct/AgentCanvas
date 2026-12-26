// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async () => [
    { id: "trg_1", kind: "cron", enabled: true, workflow_id: "wf_1", workflow_name: "Report", project_id: "p", project_name: "Sales",
      environments: [{ environment: "prod", deployment_id: "d1", semver: "2.0.0" }] },
    { id: "trg_2", kind: "webhook", enabled: false, workflow_id: "wf_2", workflow_name: "Intake", project_id: "p", project_name: "Sales",
      environments: [] },
  ]),
}));
const builder = vi.hoisted(() => ({ is: true }));
vi.mock("../api/session", () => ({ useCan: () => builder.is, usePermission: () => builder.is }));
const { DraftTriggers } = await import("./DraftTriggers");
afterEach(() => { cleanup(); builder.is = true; });

describe("DraftTriggers (N1)", () => {
  it("lists the triggers that run a draft and binds one with its button", async () => {
    render(<MemoryRouter><QueryClientProvider client={new QueryClient()}><DraftTriggers /></QueryClientProvider></MemoryRouter>);
    expect((await screen.findByText("Report")).getAttribute("href")).toBe("/workflows/wf_1");
    expect(screen.getByText("Publish the workflow first")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Run prod v2.0.0 instead" }));
    const { apiFetch } = await import("../api/client");
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/triggers/trg_1", { method: "PATCH", json: { environment: "prod" } }));
  });

  it("offers no button to someone who may not change triggers", async () => {
    builder.is = false;
    render(<MemoryRouter><QueryClientProvider client={new QueryClient()}><DraftTriggers /></QueryClientProvider></MemoryRouter>);
    expect(await screen.findByText("A builder can choose a published version")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
